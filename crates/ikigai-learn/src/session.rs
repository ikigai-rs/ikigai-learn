//! Sessions of a class, their occurrences and the class schedule.
//!
//! A session is an atom the class's teachers write: its kind, its first start as a wall time
//! in its zone, its length, presenter, meeting reference, and an RFC 5545 recurrence rule (with
//! skipped dates) or none. Every occurrence is expanded by the shared recurrence resource,
//! `urn:tz:expand` (ikigai-tz), issued through the kernel: this module never expands or places
//! a wall time itself, so an occurrence is DST-correct in the session's zone by that resource's
//! rule. A session without a rule is expanded as a rule with one occurrence, so it is placed by
//! the same resource. Occurrences and the schedule are compositions, never stored.

use futures::lock::Mutex;
use std::{collections::BTreeSet, sync::Arc};

use chrono::{DateTime, Duration, NaiveDate, NaiveDateTime};
use ikigai_core::{
    ActionSpec, ArgRef, ArgSpec, AsyncFnEndpoint, Description, EndpointSpace, Error, Exact,
    FailureClass, Invocation, Iri, ReprType, Representation, Request, Result, UriTemplate, Verb,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::{class, release::is_segment};

const JSON: &str = "application/json";
const STORE_READ: &str = "urn:iki:learn:session:storage:operation:name:read";
const STORE_LIST: &str = "urn:iki:learn:session:storage:operation:name:list";
const STORE_WRITE: &str = "urn:iki:learn:session:storage:operation:name:write";
/// The shared recurrence resource every occurrence is expanded through.
pub const EXPAND: &str = "urn:tz:expand";
/// Sessions live beside their class's file, under the class directory.
const STORE_DIR: &str = "class";
const MAX_CONTENT_BYTES: usize = 16 * 1024;
const MISSING: &str = "Check the class and session address and try again.";
const NO_OCCURRENCE: &str =
    "This session does not meet on that date. Check the class schedule for its dates.";
const CORRUPT: &str = "Ask the host to repair the stored session.";
const INVALID_BODY: &str = "Supply session JSON with a kind, start, duration in minutes, time zone, presenter, meeting, and rule.";
const BAD_ID: &str = "Use class and session IDs with lowercase letters, digits, and hyphens.";
const BAD_DATE: &str = "Use a date such as 2026-12-01 for a session occurrence.";
const BAD_RULE: &str = "Use an RFC 5545 recurrence rule such as FREQ=WEEKLY;BYDAY=TU;COUNT=10, with UNTIL in UTC ending in Z.";
const BAD_EXPANSION: &str = "Ask the host to mount the shared recurrence resource, urn:tz:expand.";
const BAD_OPERATION: &str = "Use an operation advertised for this session address.";
const WRITE_DENIED: &str = "Use the teacher permission for this class to edit its sessions.";
const WRITE_FAMILY: &str = "urn:cap:learn:class:write:id:*";

/// What a session is for.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "kebab-case")]
pub enum Kind {
    Lecture,
    Lab,
    Review,
    OfficeHours,
}

/// The replaceable fields of a session.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Session {
    pub kind: Kind,
    /// The first start, a wall time in `time_zone`: `2026-12-01T18:00`.
    pub start: String,
    pub duration_minutes: u32,
    pub time_zone: String,
    /// A teacher ID from the class's teachers.
    pub presenter: String,
    /// A reference to the meeting resource, or none. Never a host link.
    pub meeting: Option<String>,
    /// An RFC 5545 RRULE value, or none for a single meeting.
    pub rule: Option<String>,
    /// Skipped dates or date-times (RFC 5545 EXDATE), in `time_zone`.
    #[serde(default)]
    pub exdates: Vec<String>,
}

/// The session atom.
pub fn name(class_id: &str, id: &str) -> String {
    format!("{}:session:id:{id}", class::name(class_id))
}

/// One occurrence of a session, on a local date in the session's zone.
pub fn occurrence_name(class_id: &str, id: &str, date: &str) -> String {
    format!("{}:date:{date}", name(class_id, id))
}

/// The IDs of a class's sessions, in stable order.
pub fn list_name(class_id: &str) -> String {
    format!("{}:session", class::name(class_id))
}

/// The class's occurrences in time order and any problems with individual sessions.
pub fn schedule_name(class_id: &str) -> String {
    format!("{}:schedule", class::name(class_id))
}

/// The atom's path under the kernel-mounted file space.
pub fn path(class_id: &str, id: &str) -> String {
    format!("{STORE_DIR}/{class_id}/session/{id}.json")
}

/// The storage doors' delegations, installed with `Kernel::with_grants` beside [space]. As
/// with [`class::grants`], each covers the whole class directory, never one file per ID.
pub fn grants() -> [(String, Vec<String>); 3] {
    [
        (
            STORE_READ.into(),
            vec![format!("urn:cap:fs:read:{STORE_DIR}")],
        ),
        (
            STORE_LIST.into(),
            vec![format!("urn:cap:fs:read:{STORE_DIR}")],
        ),
        (
            STORE_WRITE.into(),
            vec![
                format!("urn:cap:fs:write:{STORE_DIR}"),
                format!("urn:cap:fs:delete:{STORE_DIR}"),
                format!("urn:cap:fs:read:{STORE_DIR}"),
            ],
        ),
    ]
}

fn invalid(field: &str, sentence: &str) -> Error {
    Error::InvalidArgument {
        name: field.into(),
        detail: sentence.into(),
    }
}

fn corrupt() -> Error {
    Error::Endpoint(CORRUPT.into())
}

fn iri(value: String) -> Result<Iri> {
    Iri::parse(value).map_err(|_| corrupt())
}

fn json(body: &impl Serialize) -> Result<Representation> {
    let bytes = serde_json::to_vec(body).map_err(|_| corrupt())?;
    Ok(Representation::new(ReprType::new(JSON), bytes))
}

fn wall_time(value: &str) -> Option<NaiveDateTime> {
    ["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"]
        .iter()
        .find_map(|format| NaiveDateTime::parse_from_str(value, format).ok())
        .filter(|_| value.len() <= 19)
}

fn control(value: &str) -> bool {
    value.chars().any(char::is_control)
}

impl Session {
    /// The checks that need nothing but the session. The rule itself is checked by the shared
    /// recurrence resource when the session is written.
    fn validate(&self) -> Result<()> {
        if wall_time(&self.start).is_none() {
            return Err(invalid(
                "start",
                "Use a start wall time in the session's time zone, such as 2026-12-01T18:00.",
            ));
        }
        if !(1..=24 * 60).contains(&self.duration_minutes) {
            return Err(invalid(
                "duration_minutes",
                "Use a duration from 1 to 1,440 minutes.",
            ));
        }
        if self.time_zone.len() > 128 || self.time_zone.parse::<chrono_tz::Tz>().is_err() {
            return Err(invalid(
                "time_zone",
                "Use an IANA time zone such as America/Los_Angeles.",
            ));
        }
        if !is_segment(&self.presenter) {
            return Err(invalid(
                "presenter",
                "Use the presenter's teacher ID with lowercase letters, digits, and hyphens.",
            ));
        }
        if let Some(meeting) = &self.meeting {
            if meeting.len() > 2_048 || Iri::parse(meeting.as_str()).is_err() {
                return Err(invalid(
                    "meeting",
                    "Use the absolute address of the meeting, or null for none.",
                ));
            }
        }
        if let Some(rule) = &self.rule {
            let upper = rule.to_ascii_uppercase();
            let parts: Vec<&str> = upper
                .trim_start_matches("RRULE:")
                .split(';')
                .map(str::trim)
                .collect();
            let sub_daily = parts.iter().any(|part| {
                matches!(*part, "FREQ=HOURLY" | "FREQ=MINUTELY" | "FREQ=SECONDLY")
                    || ["BYHOUR=", "BYMINUTE=", "BYSECOND="]
                        .iter()
                        .any(|by| part.starts_with(by))
            });
            if rule.len() > 512 || control(rule) {
                return Err(invalid("rule", BAD_RULE));
            }
            if sub_daily {
                return Err(invalid(
                    "rule",
                    "Use a rule that meets at most once a day; add another session for a second time of day.",
                ));
            }
        }
        if self.exdates.len() > 366
            || self
                .exdates
                .iter()
                .any(|date| date.len() > 32 || date.contains(',') || control(date))
        {
            return Err(invalid(
                "exdates",
                "List no more than 366 skipped dates, each a date such as 2026-12-24.",
            ));
        }
        Ok(())
    }
}

/// The instants of a session's occurrences in `[from, until)`, as RFC 3339 strings in the
/// session's zone, from the shared recurrence resource.
async fn expand(
    inv: &Invocation<'_>,
    session: &Session,
    from: &str,
    until: &str,
) -> Result<Vec<String>> {
    let rule = session.rule.as_deref().unwrap_or("FREQ=DAILY;COUNT=1");
    let mut request = Request::new(Verb::Source, iri(EXPAND.into())?)
        .with_arg("rule", ArgRef::Inline(rule.as_bytes().to_vec()))
        .with_arg("start", ArgRef::Inline(session.start.as_bytes().to_vec()))
        .with_arg(
            "zone",
            ArgRef::Inline(session.time_zone.as_bytes().to_vec()),
        )
        .with_arg("from", ArgRef::Inline(from.as_bytes().to_vec()))
        .with_arg("until", ArgRef::Inline(until.as_bytes().to_vec()));
    if !session.exdates.is_empty() {
        request = request.with_arg(
            "exdate",
            ArgRef::Inline(session.exdates.join(",").into_bytes()),
        );
    }
    let rep = inv.issue(request).await.map_err(|error| match error {
        Error::InvalidArgument { name, .. } if name == "exdate" => invalid(
            "exdates",
            "List skipped dates such as 2026-12-24, or date-times such as 2026-12-24T18:00.",
        ),
        Error::InvalidArgument { name, detail } if name == "until" => {
            Error::InvalidArgument { name, detail }
        }
        Error::InvalidArgument { .. } => invalid("rule", BAD_RULE),
        Error::NotFound(_) => Error::Endpoint(BAD_EXPANSION.into()),
        other => other,
    })?;
    let body = String::from_utf8(rep.bytes).map_err(|_| Error::Endpoint(BAD_EXPANSION.into()))?;
    Ok(body
        .lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .map(str::to_owned)
        .collect())
}

/// One occurrence, as the occurrence and schedule reads answer it.
#[derive(Serialize)]
struct Occurrence<'a> {
    id: String,
    session: String,
    class: String,
    kind: Kind,
    start: String,
    end: String,
    time_zone: &'a str,
    presenter: &'a str,
    meeting: Option<&'a str>,
}

fn occurrence<'a>(
    class_id: &str,
    id: &str,
    session: &'a Session,
    start: String,
) -> Result<Occurrence<'a>> {
    let at =
        DateTime::parse_from_rfc3339(&start).map_err(|_| Error::Endpoint(BAD_EXPANSION.into()))?;
    let end = at + Duration::minutes(i64::from(session.duration_minutes));
    Ok(Occurrence {
        id: occurrence_name(
            class_id,
            id,
            &at.date_naive().format("%Y-%m-%d").to_string(),
        ),
        session: name(class_id, id),
        class: class::name(class_id),
        kind: session.kind,
        start,
        end: end.to_rfc3339(),
        time_zone: &session.time_zone,
        presenter: &session.presenter,
        meeting: session.meeting.as_deref(),
    })
}

#[derive(Serialize, Deserialize)]
struct Atom {
    id: String,
    class: String,
    #[serde(flatten)]
    session: Session,
}

/// The class atom, read under the caller: a class the caller cannot read is NotFound, so
/// its sessions are too.
async fn class_atom(inv: &Invocation<'_>, class_id: &str) -> Result<Value> {
    let rep = inv
        .source(&iri(class::name(class_id))?)
        .await
        .map_err(|error| match error {
            Error::NotFound(_) => Error::NotFound(MISSING.into()),
            other => other,
        })?;
    serde_json::from_slice(&rep.bytes).map_err(|_| corrupt())
}

async fn save(inv: &Invocation<'_>, class_id: &str, id: &str) -> Result<Representation> {
    let content = inv.inline_arg("content")?;
    if content.len() > MAX_CONTENT_BYTES {
        return Err(invalid(
            "content",
            "Keep the session JSON at or below 16 KiB (16,384 bytes).",
        ));
    }
    let session: Session =
        serde_json::from_slice(content).map_err(|_| invalid("content", INVALID_BODY))?;
    session.validate()?;
    let class = class_atom(inv, class_id).await?;
    let teachers = class["teachers"].as_array().ok_or_else(corrupt)?;
    if !teachers
        .iter()
        .any(|t| t.as_str() == Some(&session.presenter))
    {
        return Err(invalid(
            "presenter",
            "Choose a presenter from the class's teachers.",
        ));
    }
    // The shared resource checks the rule, start and skipped dates: a day's window from the
    // first start is enough for it to parse and build the whole rule.
    let first = wall_time(&session.start).ok_or_else(corrupt)?;
    let day = |t: NaiveDateTime| t.format("%Y-%m-%dT%H:%M:%S").to_string();
    expand(inv, &session, &day(first), &day(first + Duration::days(1))).await?;
    let from = class["start"].as_str().ok_or_else(corrupt)?;
    let until = class["end"].as_str().ok_or_else(corrupt)?;
    expand(inv, &session, from, until).await.map_err(|e| match e {
        Error::InvalidArgument { name, .. } if name == "until" => invalid("rule", "A session's rule may have at most 1,000 meetings within the class dates; shorten the rule or class dates."),
        other => other,
    })?;
    let create = inv.request.args.contains_key("if-none-match");
    if create && inv.inline_str("if-none-match")? != "*" {
        return Err(invalid(
            "if-none-match",
            "Use * to create a session only when its ID is available.",
        ));
    }
    let ids = list_files(inv, class_id).await?;
    if !ids.iter().any(|existing| existing == id) && ids.len() >= 200 {
        return Err(invalid(
            "content",
            "A class may have at most 200 sessions; delete a session before adding another.",
        ));
    }
    let mut request = Request::new(Verb::Sink, iri(format!("urn:file:{}", path(class_id, id)))?)
        .with_arg("content", ArgRef::Inline(json(&session)?.bytes));
    if create {
        request = request.with_arg("if-none-match", ArgRef::Inline(b"*".to_vec()));
    }
    inv.issue_granted(request)
        .await
        .map_err(|error| match error {
            Error::Conflict(_) if create => {
                Error::Conflict("This session ID is in use. Choose another ID.".into())
            }
            other => other,
        })?;
    json(&Atom {
        id: name(class_id, id),
        class: class::name(class_id),
        session,
    })
}

async fn read(inv: &Invocation<'_>, class_id: &str, id: &str) -> Result<Representation> {
    // Visibility follows the class, under the caller's own authority.
    class_atom(inv, class_id).await?;
    let rep = inv
        .source_granted(&iri(format!("urn:file:{}", path(class_id, id)))?)
        .await
        .map_err(|error| match error {
            Error::NotFound(_) => Error::NotFound(MISSING.into()),
            other => other,
        })?;
    let session: Session = serde_json::from_slice(&rep.bytes).map_err(|_| corrupt())?;
    session.validate().map_err(|_| corrupt())?;
    Ok(json(&Atom {
        id: name(class_id, id),
        class: class::name(class_id),
        session,
    })?
    .cacheable())
}

/// The session atom, read through the kernel under the caller.
async fn source_session(inv: &Invocation<'_>, class_id: &str, id: &str) -> Result<Session> {
    let rep = inv.source(&iri(name(class_id, id))?).await?;
    let Atom { session, .. } = serde_json::from_slice(&rep.bytes).map_err(|_| corrupt())?;
    Ok(session)
}

fn unsupported(inv: &Invocation<'_>) -> Error {
    inv.nothing_written();
    Error::Unsupported {
        verb: Some(inv.request.verb),
        detail: BAD_OPERATION.into(),
    }
}

type Classes = Arc<BTreeSet<String>>;

fn arg<'a>(inv: &'a Invocation<'_>, name: &str) -> Result<&'a str> {
    let value = std::str::from_utf8(inv.inline_arg(name)?).map_err(|_| invalid(name, BAD_ID))?;
    if is_segment(value) {
        Ok(value)
    } else {
        Err(invalid(name, BAD_ID))
    }
}

fn provisioned<'a>(inv: &'a Invocation<'_>, classes: &Classes) -> Result<(&'a str, &'a str)> {
    let class_id = arg(inv, "class")?;
    let id = arg(inv, "id")?;
    if matches!(inv.request.verb, Verb::Sink | Verb::Delete) {
        require_writer(inv, class_id)?;
    }
    if !classes.contains(class_id) {
        return Err(Error::NotFound(MISSING.into()));
    }
    Ok((class_id, id))
}

fn require_writer(inv: &Invocation<'_>, class_id: &str) -> Result<()> {
    if !inv.capability.allows(&class::writer_scope(class_id)) {
        inv.nothing_written();
        return Err(Error::Denied(WRITE_DENIED.into()));
    }
    Ok(())
}

async fn forward(inv: &Invocation<'_>) -> Result<Representation> {
    let class_id = inv.bindings.get("class").unwrap_or_default();
    let id = inv.bindings.get("id").unwrap_or_default();
    let (target, content) = match inv.request.verb {
        Verb::Source => (STORE_READ, None),
        Verb::Sink => {
            require_writer(inv, class_id)?;
            (STORE_WRITE, Some(inv.inline_arg("content")?))
        }
        Verb::Delete => {
            require_writer(inv, class_id)?;
            (STORE_WRITE, None)
        }
        _ => return Err(unsupported(inv)),
    };
    let mut request = Request::new(inv.request.verb, iri(target.into())?)
        .with_arg("class", ArgRef::Inline(class_id.as_bytes().to_vec()))
        .with_arg("id", ArgRef::Inline(id.as_bytes().to_vec()));
    if let Some(content) = content {
        request = request.with_arg("content", ArgRef::Inline(content.to_vec()));
    }
    if inv.request.args.contains_key("if-none-match") {
        request = request.with_arg(
            "if-none-match",
            ArgRef::Inline(inv.inline_arg("if-none-match")?.to_vec()),
        );
    }
    inv.issue(request).await
}

async fn list_files(inv: &Invocation<'_>, class_id: &str) -> Result<Vec<String>> {
    let dir = iri(format!("urn:file:class/{class_id}/session"))?;
    let rep = match inv.source_granted(&dir).await {
        Ok(rep) => rep,
        Err(Error::NotFound(_)) => return Ok(Vec::new()),
        Err(e) => return Err(e),
    };
    let listing = std::str::from_utf8(&rep.bytes).map_err(|_| corrupt())?;
    let mut ids: Vec<String> = listing
        .lines()
        .filter_map(|line| line.strip_suffix(".json"))
        .filter(|id| is_segment(id))
        .map(str::to_owned)
        .collect();
    ids.sort_unstable();
    Ok(ids)
}

async fn list(inv: &Invocation<'_>) -> Result<Representation> {
    if inv.request.verb != Verb::Source {
        return Err(unsupported(inv));
    }
    let class_id = inv.bindings.get("class").unwrap_or_default();
    if !is_segment(class_id) {
        return Err(invalid("class", BAD_ID));
    }
    class_atom(inv, class_id).await?;
    inv.issue(
        Request::new(Verb::Source, iri(STORE_LIST.into())?)
            .with_arg("class", ArgRef::Inline(class_id.as_bytes().to_vec())),
    )
    .await
}

async fn occurrence_on(inv: &Invocation<'_>) -> Result<Representation> {
    if inv.request.verb != Verb::Source {
        return Err(unsupported(inv));
    }
    let class_id = inv.bindings.get("class").unwrap_or_default();
    let id = inv.bindings.get("id").unwrap_or_default();
    let raw = inv.bindings.get("date").unwrap_or_default();
    let date = NaiveDate::parse_from_str(raw, "%Y-%m-%d")
        .ok()
        .filter(|d| d.format("%Y-%m-%d").to_string() == raw)
        .ok_or_else(|| invalid("date", BAD_DATE))?;
    let session = source_session(inv, class_id, id).await?;
    let next = date.succ_opt().ok_or_else(|| invalid("date", BAD_DATE))?;
    let local = |d: NaiveDate| format!("{}T00:00:00", d.format("%Y-%m-%d"));
    let found = expand(inv, &session, &local(date), &local(next)).await?;
    let start = found
        .into_iter()
        .next()
        .ok_or_else(|| Error::NotFound(NO_OCCURRENCE.into()))?;
    Ok(json(&occurrence(class_id, id, &session, start)?)?.cacheable())
}

#[derive(Serialize)]
struct Schedule<'a> {
    occurrences: Vec<Occurrence<'a>>,
    problems: Vec<Problem>,
}

#[derive(Serialize)]
struct Problem {
    session: String,
    error: String,
}

async fn schedule(inv: &Invocation<'_>) -> Result<Representation> {
    if inv.request.verb != Verb::Source {
        return Err(unsupported(inv));
    }
    let class_id = inv.bindings.get("class").unwrap_or_default();
    let class = class_atom(inv, class_id).await?;
    let from = class["start"].as_str().ok_or_else(corrupt)?;
    let until = class["end"].as_str().ok_or_else(corrupt)?;
    let listing = inv.source(&iri(list_name(class_id))?).await?;
    let ids: Vec<String> = serde_json::from_slice(&listing.bytes).map_err(|_| corrupt())?;
    let mut sessions = Vec::new();
    let mut problems = Vec::new();
    for id in &ids {
        match source_session(inv, class_id, id).await {
            Ok(session) => sessions.push((id.as_str(), session)),
            // A concurrent delete can leave a name in the listing. Only the session
            // reader's own damage diagnostic is recoverable among endpoint failures.
            Err(Error::NotFound(_)) => continue,
            Err(Error::Endpoint(error)) if error == CORRUPT => problems.push(Problem {
                session: name(class_id, id),
                error,
            }),
            Err(error) => return Err(error),
        }
    }
    let mut rows = Vec::new();
    for (id, session) in &sessions {
        let starts = match expand(inv, session, from, until).await {
            Ok(starts) => starts,
            Err(Error::InvalidArgument {
                name: field,
                detail,
            }) => {
                let error = match field.as_str() {
                    "until" => "This session's rule has more than 1,000 meetings within the class dates; shorten the rule or class dates.".into(),
                    "rule" | "exdates" => detail,
                    _ => return Err(Error::InvalidArgument { name: field, detail }),
                };
                problems.push(Problem {
                    session: name(class_id, id),
                    error,
                });
                continue;
            }
            Err(error) => return Err(error),
        };
        for start in starts {
            let row = occurrence(class_id, id, session, start)?;
            let instant = DateTime::parse_from_rfc3339(&row.start)
                .map_err(|_| Error::Endpoint(BAD_EXPANSION.into()))?;
            rows.push((instant, row));
        }
    }
    rows.sort_by(|(a, x), (b, y)| a.cmp(b).then_with(|| x.session.cmp(&y.session)));
    problems.sort_unstable_by(|a, b| a.session.cmp(&b.session));
    json(&Schedule {
        occurrences: rows.into_iter().map(|(_, row)| row).collect(),
        problems,
    })
}

fn description(id: &str, title: &str) -> Description {
    Description::new(id)
        .title(title)
        .verb(Verb::Source)
        .verb(Verb::Meta)
        .output(JSON)
        .fails(FailureClass::Permanent)
        .fails(FailureClass::Unknown)
}

fn string_arg(name: &str, summary: &str) -> ArgSpec {
    ArgSpec::new(name)
        .summary(summary)
        .class("http://www.w3.org/2001/XMLSchema#string")
}

fn editing() -> ActionSpec {
    ActionSpec::new(Verb::Sink)
        .summary("Create or replace the session under its class's exact teacher permission.")
        .requires(WRITE_FAMILY)
        .input(string_arg("content", "The session fields as JSON."))
        .input(
            string_arg(
                "if-none-match",
                "Use * to create only if the ID is available.",
            )
            .optional(),
        )
        .output(JSON)
        .fails(FailureClass::Permanent)
        .fails(FailureClass::Unknown)
}

fn deleting() -> ActionSpec {
    ActionSpec::new(Verb::Delete)
        .summary("Delete the session under its class's exact teacher permission and return its name as plain text.")
        .output("text/plain")
        .requires(WRITE_FAMILY)
        .fails(FailureClass::Permanent)
        .fails(FailureClass::Unknown)
}

fn template(shape: &str) -> UriTemplate {
    UriTemplate::parse(shape).expect("session resource template")
}

/// Each legacy `(class, session)` pair serves every session of its class, including new IDs.
/// Install the [grants], and mount this space before [`class::space`] so the class
/// template does not answer a session's longer address. The host also mounts the shared
/// recurrence resource, `urn:tz:expand` (`ikigai_tz::space`).
pub fn space<'a>(pairs: impl IntoIterator<Item = (&'a str, &'a str)>) -> Result<EndpointSpace> {
    let pairs: BTreeSet<(String, String)> = pairs
        .into_iter()
        .map(|(k, s)| (k.to_owned(), s.to_owned()))
        .collect();
    if pairs.iter().any(|(k, s)| !is_segment(k) || !is_segment(s)) {
        return Err(invalid("id", BAD_ID));
    }
    let classes = Arc::new(pairs.into_iter().map(|(class, _)| class).collect());
    mount_classes(classes)
}

/// Mount sessions for the served class IDs.
pub fn space_for_classes<'a>(ids: impl IntoIterator<Item = &'a str>) -> Result<EndpointSpace> {
    let ids: BTreeSet<String> = ids.into_iter().map(str::to_owned).collect();
    if ids.iter().any(|id| !is_segment(id)) {
        return Err(invalid("class", BAD_ID));
    }
    mount_classes(Arc::new(ids))
}

fn mount_classes(classes: Classes) -> Result<EndpointSpace> {
    // Serialize the directory count and mutation within this mount. Multiple hosts sharing
    // a directory must route writes through the same mount to enforce the 200-session cap.
    let lock = Arc::new(Mutex::new(()));
    let keys = || {
        [
            string_arg("class", "The class ID."),
            string_arg("id", "The session ID."),
        ]
    };
    let read_classes = classes.clone();
    let store_read = AsyncFnEndpoint::new("learn-session-storage-read", move |inv| {
        let classes = read_classes.clone();
        Box::pin(async move {
            if inv.request.verb != Verb::Source {
                return Err(unsupported(inv));
            }
            let (class_id, id) = provisioned(inv, &classes)?;
            read(inv, class_id, id).await
        })
    })
    .with_description(keys().into_iter().fold(
        description("learn-session-storage-read", "Read session storage"),
        Description::input,
    ));
    let write_classes = classes.clone();
    let store_write = AsyncFnEndpoint::new("learn-session-storage-write", move |inv| {
        let classes = write_classes.clone();
        let lock = lock.clone();
        Box::pin(async move {
            if !matches!(inv.request.verb, Verb::Sink | Verb::Delete) {
                return Err(unsupported(inv));
            }
            let (class_id, id) = provisioned(inv, &classes)?;
            let _guard = lock.lock().await;
            if inv.request.verb == Verb::Delete {
                class_atom(inv, class_id).await?;
                inv.issue_granted(Request::new(
                    Verb::Delete,
                    iri(format!("urn:file:{}", path(class_id, id)))?,
                ))
                .await
                .map_err(|error| match error {
                    Error::NotFound(_) => {
                        Error::NotFound("There is no such session. Check the session ID.".into())
                    }
                    other => other,
                })?;
                Ok(Representation::new(
                    ReprType::new("text/plain").with_param("charset", "utf-8"),
                    name(class_id, id).into_bytes(),
                ))
            } else {
                save(inv, class_id, id).await
            }
        })
    })
    .with_description(
        Description::new("learn-session-storage-write")
            .title("Write session storage")
            .verb(Verb::Meta)
            .action(keys().into_iter().fold(editing(), ActionSpec::input))
            .action(keys().into_iter().fold(deleting(), ActionSpec::input)),
    );
    let bound = || keys().map(ArgSpec::binding);
    let atom = AsyncFnEndpoint::new("learn-session", |inv| Box::pin(forward(inv)))
        .with_description(
            bound()
                .into_iter()
                .fold(
                    description("learn-session", "Class session"),
                    Description::input,
                )
                .action(bound().into_iter().fold(editing(), ActionSpec::input))
                .action(bound().into_iter().fold(deleting(), ActionSpec::input)),
        );
    let occurrence = AsyncFnEndpoint::new("learn-session-occurrence", |inv| {
        Box::pin(occurrence_on(inv))
    })
    .with_description(
        bound()
            .into_iter()
            .chain([string_arg("date", "The local date, such as 2026-12-01.").binding()])
            .fold(
                description("learn-session-occurrence", "Session occurrence"),
                Description::input,
            ),
    );
    let list_classes = classes;
    let store_list = AsyncFnEndpoint::new("learn-session-storage-list", move |inv| {
        let classes = list_classes.clone();
        Box::pin(async move {
            if inv.request.verb != Verb::Source {
                return Err(unsupported(inv));
            }
            let id = arg(inv, "class")?;
            if !classes.contains(id) {
                return Err(Error::NotFound(MISSING.into()));
            }
            class_atom(inv, id).await?;
            json(&list_files(inv, id).await?)
        })
    })
    .with_description(
        description("learn-session-storage-list", "List session storage")
            .input(string_arg("class", "The class ID.")),
    );
    let list_door = AsyncFnEndpoint::new("learn-class-sessions", |inv| Box::pin(list(inv)))
        .with_description(
            description("learn-class-sessions", "Class session IDs")
                .input(string_arg("class", "The class ID.").binding()),
        );
    let schedule_door = AsyncFnEndpoint::new("learn-class-schedule", |inv| Box::pin(schedule(inv)))
        .with_description(
            description("learn-class-schedule", "Class schedule")
                .summary("The schedule always includes an occurrences array of meetings in start order and a problems array with a session name and error for each problem.")
                .input(string_arg("class", "The class ID.").binding()),
        );
    Ok(EndpointSpace::new()
        .bind(Exact::new(STORE_READ), store_read)
        .bind(Exact::new(STORE_LIST), store_list)
        .bind(
            template("urn:iki:learn:class:id:{class}:session"),
            list_door,
        )
        .bind(Exact::new(STORE_WRITE), store_write)
        .bind(
            template("urn:iki:learn:class:id:{class}:session:id:{id}:date:{date}"),
            occurrence,
        )
        .bind(
            template("urn:iki:learn:class:id:{class}:session:id:{id}"),
            atom,
        )
        .bind(
            template("urn:iki:learn:class:id:{class}:schedule"),
            schedule_door,
        ))
}
