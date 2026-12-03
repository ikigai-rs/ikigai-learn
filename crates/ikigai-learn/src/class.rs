//! Class offerings and capability-filtered listings over kernel-backed atoms.

use std::{collections::BTreeSet, fmt::Write as _, sync::Arc};

use htmlescape::{encode_attribute as attr, encode_minimal as html};
use ikigai_core::{
    ActionSpec, ArgRef, ArgSpec, AsyncFnEndpoint, Description, EndpointSpace, Error, Exact,
    FailureClass, Invocation, Iri, ReprType, Representation, Request, Result, UriTemplate, Verb,
};
use serde::{Deserialize, Serialize};

use crate::{
    course::is_key as is_course_key,
    release::{is_segment, millis_of},
    teacher::{self, ClassListing, Visibility},
};

const JSON: &str = "application/json";
const HTML: &str = "text/html";
const MISSING: &str = "Check the class address and try again.";
const CORRUPT: &str = "Ask the host to repair the stored class.";
const INVALID_BODY: &str = "Supply class JSON with a title, course release, teachers, policy, dates, time zone, terms, and layers.";
const NO_CLOCK: &str = "Ask the host to configure a clock for the class catalog.";
const MAX_CONTENT_BYTES: usize = 64 * 1024;
const STORE_READ: &str = "urn:iki:learn:class:storage:operation:name:read";
const STORE_WRITE: &str = "urn:iki:learn:class:storage:operation:name:write";
/// The directory every class file lives under, relative to the file space.
const STORE_DIR: &str = "class";
const BAD_OPERATION: &str = "Use an operation advertised for this class address.";
const WRITE_FAMILY: &str = "urn:cap:learn:class:write:id:*";
const WRITE_DENIED: &str = "Use the teacher permission for this class to edit it.";
const BAD_CLASS_ID: &str = "Use a class ID with lowercase letters, digits, and hyphens.";

/// Listed classes whose window includes the kernel's current time.
pub const CATALOG: &str = "urn:iki:learn:catalog";

/// Replaceable class fields. References are data, not resources this module dereferences.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Class {
    pub title: String,
    pub course_release: String,
    pub teachers: Vec<String>,
    pub pacing: Pacing,
    pub enrollment_policy: EnrollmentPolicy,
    pub access_basis: AccessBasis,
    pub capacity: Capacity,
    pub visibility: Audience,
    pub start: String,
    pub end: String,
    pub time_zone: String,
    pub terms: String,
    pub layers: Vec<String>,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum Pacing {
    SelfPaced,
    Cohort,
    Hybrid,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "kebab-case", deny_unknown_fields)]
pub enum EnrollmentPolicy {
    Open {},
    Invitation {},
    Approval {},
    Group { group: String },
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum AccessBasis {
    Free,
    BoughtSingly,
    OrganizationSeat,
    Contract,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "kebab-case", deny_unknown_fields)]
pub enum Capacity {
    Unlimited {},
    Limited { seats: u32, waitlist: bool },
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "kebab-case", deny_unknown_fields)]
pub enum Audience {
    Listed {},
    Unlisted {},
    Private { group: String },
}

impl Audience {
    fn listing(&self) -> Visibility {
        match self {
            Self::Listed { .. } => Visibility::Listed,
            Self::Unlisted { .. } => Visibility::Unlisted,
            Self::Private { .. } => Visibility::Private,
        }
    }
}

/// The class atom.
pub fn name(id: &str) -> String {
    format!("urn:iki:learn:class:id:{id}")
}

/// The HTML face of the atom.
pub fn page_name(id: &str) -> String {
    format!("{}:form:name:page", name(id))
}

/// A stable alias of the HTML page on a wired host.
pub fn persistent_iri(id: &str) -> String {
    format!("https://iriref.org/learn/class/id/{id}")
}

/// The atom's path under the kernel-mounted file space.
pub fn path(id: &str) -> String {
    format!("{STORE_DIR}/{id}/class.json")
}

pub fn by_course_name(id: &str) -> String {
    format!("urn:iki:learn:class:course:id:{id}")
}

pub fn by_teacher_name(id: &str) -> String {
    teacher::class_list_name(id)
}

/// Read one private or unlisted class. The host authorizes eligible readers.
pub fn reader_scope(id: &str) -> String {
    format!("urn:cap:learn:class:read:id:{id}")
}

/// Read and replace one class. The host grants this to that class's teachers.
pub fn writer_scope(id: &str) -> String {
    format!("urn:cap:learn:class:write:id:{id}")
}

/// The storage endpoints' delegations, not caller grants. Install them with
/// `Kernel::with_grants` beside [space].
///
/// Each grant covers the whole class storage directory, never one file per ID: the kernel
/// publishes every delegation's scopes in `urn:kernel:catalog` to anyone holding
/// `urn:cap:kernel:inspect`, so a per-ID scope would disclose every provisioned class,
/// private ones included. The doors still reach only provisioned IDs: [space] refuses any
/// other ID before it issues a delegated read or write.
pub fn grants() -> [(String, Vec<String>); 2] {
    [
        (
            STORE_READ.into(),
            vec![format!("urn:cap:fs:read:{STORE_DIR}")],
        ),
        (
            STORE_WRITE.into(),
            vec![format!("urn:cap:fs:write:{STORE_DIR}")],
        ),
    ]
}

fn invalid(field: &str, sentence: &str) -> Error {
    Error::InvalidArgument {
        name: field.into(),
        detail: sentence.into(),
    }
}

fn release_keys(iri: &str) -> Option<(&str, &str)> {
    let (course, release) = iri
        .strip_prefix("urn:iki:learn:course:id:")?
        .split_once(":release:id:")?;
    (is_course_key(course) && is_course_key(release)).then_some((course, release))
}

fn distinct(values: &[String]) -> bool {
    values.iter().collect::<BTreeSet<_>>().len() == values.len()
}

fn bounded(field: &str, len: usize, max: usize, sentence: &str) -> Result<()> {
    if len > max {
        Err(invalid(field, sentence))
    } else {
        Ok(())
    }
}

impl Class {
    fn validate(&self) -> Result<()> {
        bounded(
            "title",
            self.title.chars().count(),
            200,
            "Use no more than 200 characters for the class title.",
        )?;
        if self.title.trim().is_empty() || self.title.chars().any(char::is_control) {
            return Err(invalid(
                "title",
                "Enter a class title without control characters.",
            ));
        }
        bounded(
            "course_release",
            self.course_release.len(),
            512,
            "Use no more than 512 bytes for the course release address.",
        )?;
        if release_keys(&self.course_release).is_none() {
            return Err(invalid(
                "course_release",
                "Use a keyed learn course release address.",
            ));
        }
        bounded(
            "teachers",
            self.teachers.len(),
            32,
            "List no more than 32 teachers.",
        )?;
        if self.teachers.is_empty()
            || !distinct(&self.teachers)
            || !self.teachers.iter().all(|id| is_segment(id))
        {
            return Err(invalid("teachers", "List at least one distinct teacher ID using lowercase letters, digits, and hyphens."));
        }
        if let EnrollmentPolicy::Group { group } = &self.enrollment_policy {
            bounded(
                "enrollment_policy",
                group.len(),
                256,
                "Use no more than 256 bytes for the enrollment group address.",
            )?;
            if Iri::parse(group.as_str()).is_err() {
                return Err(invalid(
                    "enrollment_policy",
                    "Use the absolute address of the gonk enrollment group.",
                ));
            }
        }
        if let Audience::Private { group } = &self.visibility {
            bounded(
                "visibility",
                group.len(),
                256,
                "Use no more than 256 bytes for the private audience group address.",
            )?;
            if Iri::parse(group.as_str()).is_err() {
                return Err(invalid(
                    "visibility",
                    "Use the absolute address of the gonk audience group.",
                ));
            }
        }
        if matches!(self.capacity, Capacity::Limited { seats: 0, .. }) {
            return Err(invalid(
                "capacity",
                "Enter at least one seat for limited capacity.",
            ));
        }
        let start = window_time(
            "start",
            &self.start,
            "Use a UTC start such as 2026-11-26T12:00:00Z.",
        )?;
        let end = window_time(
            "end",
            &self.end,
            "Use a UTC end such as 2026-11-26T13:00:00Z.",
        )?;
        if end <= start {
            return Err(invalid("end", "Set the class end after its start."));
        }
        bounded(
            "time_zone",
            self.time_zone.len(),
            128,
            "Use no more than 128 bytes for the time zone.",
        )?;
        if self.time_zone.parse::<chrono_tz::Tz>().is_err() {
            return Err(invalid(
                "time_zone",
                "Use an IANA time zone such as America/Los_Angeles.",
            ));
        }
        bounded(
            "terms",
            self.terms.chars().count(),
            10_000,
            "Use no more than 10,000 characters for the class terms.",
        )?;
        if self.terms.trim().is_empty()
            || self
                .terms
                .chars()
                .any(|c| c.is_control() && !matches!(c, '\n' | '\r' | '\t'))
        {
            return Err(invalid("terms", "Enter class terms that explain what is shared, with whom, and when, without control characters."));
        }
        bounded(
            "layers",
            self.layers.len(),
            32,
            "List no more than 32 layers.",
        )?;
        for layer in &self.layers {
            bounded(
                "layers",
                layer.len(),
                2_048,
                "Use no more than 2,048 bytes per layer address.",
            )?;
        }
        if !distinct(&self.layers)
            || !self
                .layers
                .iter()
                .all(|layer| Iri::parse(layer.as_str()).is_ok())
        {
            return Err(invalid(
                "layers",
                "List distinct layers by their absolute addresses.",
            ));
        }
        Ok(())
    }
}

fn window_time(field: &str, value: &str, sentence: &str) -> Result<u64> {
    // Require a four-digit year and second precision before shared UTC parsing.
    if value.len() != 20 {
        return Err(invalid(field, sentence));
    }
    millis_of(value).ok_or_else(|| invalid(field, sentence))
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

#[derive(Serialize, Deserialize)]
struct Atom {
    id: String,
    persistent_iri: String,
    #[serde(flatten)]
    class: Class,
}

fn atom(id: &str, class: Class) -> Result<Representation> {
    json(&Atom {
        id: name(id),
        persistent_iri: persistent_iri(id),
        class,
    })
}

async fn save(inv: &Invocation<'_>, id: &str) -> Result<Representation> {
    let content = inv.inline_arg("content")?;
    bounded(
        "content",
        content.len(),
        MAX_CONTENT_BYTES,
        "Keep the class JSON at or below 64 KiB (65,536 bytes).",
    )?;
    let class: Class =
        serde_json::from_slice(content).map_err(|_| invalid("content", INVALID_BODY))?;
    class.validate()?;
    inv.issue_granted(
        Request::new(Verb::Sink, iri(format!("urn:file:{}", path(id)))?)
            .with_arg("content", ArgRef::Inline(json(&class)?.bytes)),
    )
    .await?;
    atom(id, class)
}

async fn read(inv: &Invocation<'_>, id: &str) -> Result<Representation> {
    let rep = inv
        .source_granted(&iri(format!("urn:file:{}", path(id)))?)
        .await
        .map_err(|error| match error {
            Error::NotFound(_) => Error::NotFound(MISSING.into()),
            other => other,
        })?;
    let entitled =
        inv.capability.allows(&reader_scope(id)) || inv.capability.allows(&writer_scope(id));
    let class: Class = serde_json::from_slice(&rep.bytes).map_err(|_| {
        if entitled {
            corrupt()
        } else {
            Error::NotFound(MISSING.into())
        }
    })?;
    if !entitled && !matches!(class.visibility, Audience::Listed { .. }) {
        return Err(Error::NotFound(MISSING.into()));
    }
    class.validate().map_err(|_| corrupt())?;
    Ok(atom(id, class)?.cacheable())
}

fn unsupported(inv: &Invocation<'_>) -> Error {
    inv.nothing_written();
    Error::Unsupported {
        verb: Some(inv.request.verb),
        detail: BAD_OPERATION.into(),
    }
}

fn provisioned_id<'a>(inv: &'a Invocation<'_>, ids: &BTreeSet<String>) -> Result<&'a str> {
    let id = std::str::from_utf8(inv.inline_arg("id")?).map_err(|_| invalid("id", BAD_CLASS_ID))?;
    if !is_segment(id) {
        return Err(invalid("id", BAD_CLASS_ID));
    }
    if inv.request.verb == Verb::Sink {
        require_writer(inv, id)?;
    }
    if !ids.contains(id) {
        return Err(Error::NotFound(MISSING.into()));
    }
    Ok(id)
}

fn require_writer(inv: &Invocation<'_>, id: &str) -> Result<()> {
    if !inv.capability.allows(&writer_scope(id)) {
        inv.nothing_written();
        return Err(Error::Denied(WRITE_DENIED.into()));
    }
    Ok(())
}

// No delegation at the public template. Both storage doors independently
// enforce per-class authorization under the original caller.
async fn forward(inv: &Invocation<'_>) -> Result<Representation> {
    let id = inv.bindings.get("id").unwrap_or_default();
    let (target, content) = match inv.request.verb {
        Verb::Source => (STORE_READ, None),
        Verb::Sink => {
            require_writer(inv, id)?;
            let content = inv.inline_arg("content")?;
            bounded(
                "content",
                content.len(),
                MAX_CONTENT_BYTES,
                "Keep the class JSON at or below 64 KiB (65,536 bytes).",
            )?;
            (STORE_WRITE, Some(content))
        }
        _ => return Err(unsupported(inv)),
    };
    let mut request = Request::new(inv.request.verb, iri(target.into())?)
        .with_arg("id", ArgRef::Inline(id.as_bytes().to_vec()));
    if let Some(content) = content {
        request = request.with_arg("content", ArgRef::Inline(content.to_vec()));
    }
    inv.issue(request).await
}

fn render(id: &str, class: &Class) -> Representation {
    let title = html(&class.title);
    let canonical = attr(&persistent_iri(id));
    let mut page = format!(
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\n\
         <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n\
         <meta name=\"referrer\" content=\"no-referrer\">\n\
         <title>{title} — Class</title>\n<link rel=\"canonical\" href=\"{canonical}\"></head>\n\
         <body><main style=\"overflow-wrap:anywhere\"><h1>{title}</h1>\n<dl>\n"
    );
    let pacing = match class.pacing {
        Pacing::SelfPaced => "Self-paced",
        Pacing::Cohort => "Cohort",
        Pacing::Hybrid => "Hybrid",
    };
    let enrollment = match class.enrollment_policy {
        EnrollmentPolicy::Open { .. } => "Open",
        EnrollmentPolicy::Invitation { .. } => "By invitation",
        EnrollmentPolicy::Approval { .. } => "Requires approval",
        EnrollmentPolicy::Group { .. } => "Group members only",
    };
    let access = match class.access_basis {
        AccessBasis::Free => "Free",
        AccessBasis::BoughtSingly => "Individual purchase",
        AccessBasis::OrganizationSeat => "Organization seat",
        AccessBasis::Contract => "Contract",
    };
    let capacity = match class.capacity {
        Capacity::Unlimited { .. } => "Unlimited".to_owned(),
        Capacity::Limited { seats, waitlist } => format!(
            "{seats} {} ({})",
            if seats == 1 { "seat" } else { "seats" },
            if waitlist {
                "with a waitlist"
            } else {
                "without a waitlist"
            },
        ),
    };
    let visibility = match class.visibility {
        Audience::Listed { .. } => "Listed",
        Audience::Unlisted { .. } => "Unlisted",
        Audience::Private { .. } => "Private to a group",
    };
    for (label, value) in [
        ("Course release", class.course_release.as_str()),
        ("Pacing", pacing),
        ("Enrollment policy", enrollment),
        ("Access basis", access),
        ("Capacity", &capacity),
        ("Visibility", visibility),
        ("Start (UTC)", &class.start),
        ("End (UTC)", &class.end),
        ("Class time zone", &class.time_zone),
    ] {
        writeln!(page, "<dt>{label}</dt><dd>{}</dd>", html(value)).unwrap();
    }
    page.push_str("</dl>\n<h2>Teachers</h2>\n<ul>\n");
    for teacher in &class.teachers {
        writeln!(page, "<li>{}</li>", html(teacher)).unwrap();
    }
    page.push_str("</ul>\n<h2>Terms</h2>\n");
    let terms = class.terms.replace("\r\n", "\n").replace('\r', "\n");
    for paragraph in terms.split("\n\n").map(str::trim).filter(|p| !p.is_empty()) {
        writeln!(
            page,
            "<p style=\"white-space:pre-wrap\">{}</p>",
            html(paragraph)
        )
        .unwrap();
    }
    if !class.layers.is_empty() {
        page.push_str("<h2>Layers</h2>\n<ul>\n");
        for layer in &class.layers {
            writeln!(page, "<li>{}</li>", html(layer)).unwrap();
        }
        page.push_str("</ul>\n");
    }
    page.push_str("</main></body></html>\n");
    Representation::new(
        ReprType::new(HTML).with_param("charset", "utf-8"),
        page.into_bytes(),
    )
    .cacheable()
}

#[derive(Clone, Copy)]
enum Listing {
    Course,
    Teacher,
    Catalog,
}

async fn list(
    inv: &Invocation<'_>,
    ids: &BTreeSet<String>,
    listing: Listing,
) -> Result<Representation> {
    if inv.request.verb != Verb::Source {
        return Err(unsupported(inv));
    }
    let key = inv.bindings.get("id").unwrap_or_default();
    let now = match listing {
        Listing::Course if !is_course_key(key) => {
            return Err(invalid(
                "id",
                "Use a course ID with letters, digits, dots, underscores, and hyphens.",
            ));
        }
        Listing::Teacher if !is_segment(key) => {
            return Err(invalid(
                "id",
                "Use a teacher ID with lowercase letters, digits, and hyphens.",
            ));
        }
        // The catalog content changes as classes start and end, so it reads live time.
        Listing::Catalog => Some(
            inv.now()
                .ok_or_else(|| Error::Endpoint(NO_CLOCK.into()))?
                .as_millis(),
        ),
        _ => None,
    };
    let mut rows = Vec::new();
    for id in ids {
        let rep = match inv.source(&iri(name(id))?).await {
            Ok(rep) => rep,
            Err(Error::NotFound(_)) => continue,
            Err(error) => return Err(error),
        };
        let Atom { class, .. } = serde_json::from_slice(&rep.bytes).map_err(|_| corrupt())?;
        let visibility = class.visibility.listing();
        let include = match listing {
            Listing::Course => {
                release_keys(&class.course_release).is_some_and(|(course, _)| course == key)
            }
            Listing::Teacher => class.teachers.iter().any(|teacher| teacher == key),
            Listing::Catalog => {
                let time = |value| millis_of(value).ok_or_else(corrupt);
                let now = now.expect("catalog reads the clock");
                visibility == Visibility::Listed
                    && time(&class.start)? <= now
                    && now < time(&class.end)?
            }
        };
        if include {
            rows.push(ClassListing {
                id: id.clone(),
                title: class.title,
                visibility,
            });
        }
    }
    let rep = json(&rows)?;
    Ok(if now.is_some() { rep } else { rep.cacheable() })
}

fn description(id: &str, title: &str, media: &str) -> Description {
    Description::new(id)
        .title(title)
        .verb(Verb::Source)
        .verb(Verb::Meta)
        .output(media)
        .fails(FailureClass::Permanent)
        .fails(FailureClass::Unknown)
}

fn template(shape: &str) -> UriTemplate {
    UriTemplate::parse(shape).expect("class resource template")
}

fn class_id_arg() -> ArgSpec {
    ArgSpec::new("id")
        .summary("The class ID.")
        .class("http://www.w3.org/2001/XMLSchema#string")
}

fn editing() -> ActionSpec {
    ActionSpec::new(Verb::Sink)
        .summary("Replace the class under its exact teacher permission.")
        .requires(WRITE_FAMILY)
        .input(
            ArgSpec::new("content")
                .summary("The editable class fields as JSON.")
                .class("http://www.w3.org/2001/XMLSchema#string"),
        )
        .output(JSON)
        .fails(FailureClass::Permanent)
        .fails(FailureClass::Unknown)
}

/// Mount the class doors and compositions for provisioned IDs. Install the
/// [grants]. Adding IDs requires remounting the space; the grants do not change.
pub fn space<'a>(ids: impl IntoIterator<Item = &'a str>) -> Result<EndpointSpace> {
    let ids: BTreeSet<String> = ids.into_iter().map(str::to_owned).collect();
    if ids.iter().any(|id| !is_segment(id)) {
        return Err(invalid("id", BAD_CLASS_ID));
    }
    let ids = Arc::new(ids);
    // Separate read and write targets so a storage Sink cuts only the written
    // file's dependency, never the shared source thread of every class.
    let read_ids = ids.clone();
    let store_read = AsyncFnEndpoint::new("learn-class-storage-read", move |inv| {
        let ids = read_ids.clone();
        Box::pin(async move {
            if inv.request.verb != Verb::Source {
                return Err(unsupported(inv));
            }
            read(inv, provisioned_id(inv, &ids)?).await
        })
    })
    .with_description(
        description("learn-class-storage-read", "Read class storage", JSON).input(class_id_arg()),
    );
    let write_ids = ids.clone();
    let store_write = AsyncFnEndpoint::new("learn-class-storage-write", move |inv| {
        let ids = write_ids.clone();
        Box::pin(async move {
            if inv.request.verb != Verb::Sink {
                return Err(unsupported(inv));
            }
            save(inv, provisioned_id(inv, &ids)?).await
        })
    })
    .with_description(
        Description::new("learn-class-storage-write")
            .title("Write class storage")
            .verb(Verb::Meta)
            .action(editing().input(class_id_arg())),
    );
    let atom = AsyncFnEndpoint::new("learn-class", |inv| Box::pin(forward(inv))).with_description(
        description("learn-class", "Class offering", JSON)
            .input(class_id_arg().binding())
            .action(editing().input(class_id_arg().binding())),
    );
    let page = Arc::new(
        AsyncFnEndpoint::new("learn-class-page", |inv| {
            Box::pin(async move {
                if inv.request.verb != Verb::Source {
                    return Err(unsupported(inv));
                }
                let id = inv.bindings.get("id").unwrap_or_default();
                let rep = inv.source(&iri(name(id))?).await?;
                let Atom { class, .. } =
                    serde_json::from_slice(&rep.bytes).map_err(|_| corrupt())?;
                Ok(render(id, &class))
            })
        })
        .with_description(
            description("learn-class-page", "Class offering page", HTML)
                .input(class_id_arg().binding()),
        ),
    );

    fn listing_door(
        ids: Arc<BTreeSet<String>>,
        listing: Listing,
        id: &'static str,
        title: &str,
    ) -> AsyncFnEndpoint {
        let mut desc = description(id, title, JSON);
        if !matches!(listing, Listing::Catalog) {
            desc = desc.input(
                ArgSpec::new("id")
                    .summary("The course or teacher ID.")
                    .class("http://www.w3.org/2001/XMLSchema#string")
                    .binding(),
            );
        }
        AsyncFnEndpoint::new(id, move |inv| {
            let ids = ids.clone();
            Box::pin(async move { list(inv, &ids, listing).await })
        })
        .with_description(desc)
    }

    Ok(EndpointSpace::new()
        .bind(Exact::new(STORE_READ), store_read)
        .bind(Exact::new(STORE_WRITE), store_write)
        .bind_arc(
            template("urn:iki:learn:class:id:{id}:form:name:page"),
            page.clone(),
        )
        .bind_arc(template("https://iriref.org/learn/class/id/{id}"), page)
        .bind(template("urn:iki:learn:class:id:{id}"), atom)
        .bind(
            template("urn:iki:learn:class:course:id:{id}"),
            listing_door(
                ids.clone(),
                Listing::Course,
                "learn-class-course",
                "Classes by course",
            ),
        )
        .bind(
            template("urn:iki:learn:class:teacher:id:{id}"),
            listing_door(
                ids.clone(),
                Listing::Teacher,
                "learn-class-teacher",
                "Classes by teacher",
            ),
        )
        .bind(
            Exact::new(CATALOG),
            listing_door(ids, Listing::Catalog, "learn-catalog", "Class catalog"),
        ))
}
