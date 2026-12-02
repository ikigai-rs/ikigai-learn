//! Teacher profiles and their HTML face. A host provisions a gonk person binding before the
//! teacher writes the first profile. The binding is not part of the writable profile body.
//! The page composes the profile with a class catalog source, not with live availability.

use std::fmt::Write as _;
use std::sync::Arc;

use htmlescape::{encode_attribute as attr, encode_minimal as html};
use ikigai_core::{
    ActionSpec, ArgRef, ArgSpec, AsyncFnEndpoint, Description, EndpointSpace, Error, Exact,
    FailureClass, Invocation, Iri, ReprType, Representation, Request, Result, Verb,
};
use serde::{Deserialize, Serialize};

use crate::release::is_segment;

const PREFIX: &str = "urn:iki:learn:teacher:id:";
const PERSISTENT: &str = "https://iriref.org/learn/teacher/id/";
const PERSON: &str = "urn:iki:gonk:person:id:";
const WRITE: &str = "urn:cap:learn:teacher:write:id:";
const JSON: &str = "application/json";
const HTML: &str = "text/html";
const MISSING: &str = "Check the teacher profile address and try again.";
const CORRUPT: &str = "Ask the host to repair the stored teacher profile.";
const BAD_CLASSES: &str = "Ask the host to repair the teacher's class listing.";
const WRITE_DENIED: &str = "Sign in as the bound teacher with permission to edit this profile.";
const MAX_CONTENT_BYTES: usize = 64 * 1024;
const INVALID_PROFILE: &str = "Supply a JSON profile with a display name, bio, topics, links, time zone, and publication setting.";

/// The legacy class catalog provider's read capability, delegated to the profile page.
pub const CAP_CLASS_LIST: &str = "urn:cap:learn:class:list";

/// The fields a teacher can replace. No person or class membership can be submitted here.
#[derive(Debug, Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Profile {
    pub display_name: String,
    pub bio: String,
    /// Optional host-served image under `/assets/`. Never a remote image or a fetch target.
    pub photo_asset: Option<String>,
    pub topics: Vec<String>,
    pub links: Vec<Link>,
    pub time_zone: String,
    pub public: bool,
}

/// A labeled external link. Only HTTPS links without credentials are accepted.
#[derive(Debug, Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Link {
    pub label: String,
    pub href: String,
}

/// One entry in the class catalog's composition for a teacher.
#[derive(Debug, Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClassListing {
    pub id: String,
    pub title: String,
    pub visibility: Visibility,
}

/// Only listed classes are shown on the public face, even when the teacher is public.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum Visibility {
    Listed,
    Unlisted,
    Private,
}

/// Atom name. Supply an opaque teacher id that passes `release::is_segment`.
pub fn name(id: &str) -> String {
    format!("{PREFIX}{id}")
}

/// HTML form name.
pub fn page_name(id: &str) -> String {
    format!("{PREFIX}{id}:form:name:page")
}

/// The stable public name, served as an alias of the HTML face on a wired host.
pub fn persistent_iri(id: &str) -> String {
    format!("{PERSISTENT}{id}")
}

/// The host's private binding file, containing the authenticated gonk person IRI as UTF-8.
pub fn person_path(id: &str) -> String {
    format!("teacher/{id}/person.txt")
}

/// The teacher's editable atom, stored as JSON.
pub fn profile_path(id: &str) -> String {
    format!("teacher/{id}/profile.json")
}

/// The catalog source. Its JSON array of `ClassListing` values is scoped to this teacher.
pub fn class_list_name(id: &str) -> String {
    format!("urn:iki:learn:class:teacher:id:{id}")
}

/// The grant to give the authenticated gonk person who may write this teacher's profile.
/// It grants no direct filesystem access.
pub fn writer_scope(id: &str) -> String {
    format!("{WRITE}{id}")
}

/// Kernel delegations for a provisioned teacher. Install with `Kernel::with_grants`.
/// These are endpoint grants, never caller grants. Use the same IDs as in [`space`].
pub fn grants(id: &str) -> [(String, Vec<String>); 2] {
    let read = || {
        vec![
            format!("urn:cap:fs:read:{}", person_path(id)),
            format!("urn:cap:fs:read:{}", profile_path(id)),
            CAP_CLASS_LIST.into(),
        ]
    };
    let mut edit = read();
    edit.push(format!("urn:cap:fs:write:{}", profile_path(id)));
    [(name(id), edit), (persistent_iri(id), read())]
}

fn invalid(field: &str, detail: &str) -> Error {
    Error::InvalidArgument {
        name: field.into(),
        detail: detail.into(),
    }
}

fn text_label(text: &str) -> bool {
    !text.trim().is_empty() && !text.chars().any(char::is_control)
}

impl Profile {
    fn validate(&self) -> Result<()> {
        if self.display_name.chars().count() > 200 {
            return Err(invalid(
                "display_name",
                "Use no more than 200 characters for the display name.",
            ));
        }
        if self.bio.chars().count() > 10_000 {
            return Err(invalid(
                "bio",
                "Use no more than 10,000 characters for the bio.",
            ));
        }
        if self.topics.len() > 32 {
            return Err(invalid("topics", "List no more than 32 topics."));
        }
        if self.topics.iter().any(|topic| topic.chars().count() > 100) {
            return Err(invalid(
                "topics",
                "Use no more than 100 characters per topic.",
            ));
        }
        if self.links.len() > 16 {
            return Err(invalid("links", "List no more than 16 links."));
        }
        if self
            .links
            .iter()
            .any(|link| link.label.chars().count() > 200)
        {
            return Err(invalid(
                "links",
                "Use no more than 200 characters per link label.",
            ));
        }
        if self
            .links
            .iter()
            .any(|link| link.href.chars().count() > 2_048)
        {
            return Err(invalid(
                "links",
                "Use no more than 2,048 characters per link address.",
            ));
        }
        if self
            .photo_asset
            .as_deref()
            .is_some_and(|path| path.chars().count() > 256)
        {
            return Err(invalid(
                "photo_asset",
                "Use no more than 256 characters for the photo asset path.",
            ));
        }
        if !text_label(&self.display_name) {
            return Err(invalid(
                "display_name",
                "Enter a display name without control characters.",
            ));
        }
        if self
            .bio
            .chars()
            .any(|c| c.is_control() && !matches!(c, '\n' | '\r' | '\t'))
        {
            return Err(invalid("bio", "Remove control characters from the bio."));
        }
        if self.topics.iter().any(|topic| !text_label(topic)) {
            return Err(invalid(
                "topics",
                "Enter nonempty topics without control characters.",
            ));
        }
        if self.time_zone.parse::<chrono_tz::Tz>().is_err() {
            return Err(invalid(
                "time_zone",
                "Use an IANA time zone such as America/Los_Angeles.",
            ));
        }
        if self
            .photo_asset
            .as_deref()
            .is_some_and(|path| !photo_path(path))
        {
            return Err(invalid(
                "photo_asset",
                "Use a local image path under /assets/.",
            ));
        }
        if self.links.iter().any(|link| {
            !text_label(&link.label)
                || !link.href.starts_with("https://")
                || link
                    .href
                    .chars()
                    .any(|c| c.is_control() || c.is_whitespace())
                || url::Url::parse(&link.href).map_or(true, |url| {
                    !url.username().is_empty() || url.password().is_some()
                })
        }) {
            return Err(invalid(
                "links",
                "Use labeled HTTPS links without credentials.",
            ));
        }
        Ok(())
    }
}

fn photo_path(path: &str) -> bool {
    path.strip_prefix("/assets/").is_some_and(|rest| {
        rest.split('/').all(|segment| {
            !segment.is_empty()
                && !segment.starts_with('.')
                && segment
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
        })
    })
}

fn iri(s: String) -> Result<Iri> {
    Iri::parse(s).map_err(|_| Error::Endpoint(CORRUPT.into()))
}

async fn read(inv: &Invocation<'_>, path: &str) -> Result<Representation> {
    inv.source_granted(&iri(format!("urn:file:{path}"))?)
        .await
        .map_err(|e| match e {
            Error::NotFound(_) => Error::NotFound(MISSING.into()),
            other => other,
        })
}

async fn person_of(inv: &Invocation<'_>, id: &str) -> Result<String> {
    let rep = read(inv, &person_path(id)).await?;
    let text = std::str::from_utf8(&rep.bytes)
        .map_err(|_| Error::Endpoint(CORRUPT.into()))?
        .trim_end_matches(['\r', '\n']);
    if !text.strip_prefix(PERSON).is_some_and(|key| {
        key.len() == 12
            && key
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"-_".contains(&b))
    }) {
        return Err(Error::Endpoint(CORRUPT.into()));
    }
    Ok(text.into())
}

fn json(body: &impl Serialize) -> Result<Representation> {
    let bytes = serde_json::to_vec(body).map_err(|_| Error::Endpoint(CORRUPT.into()))?;
    Ok(Representation::new(ReprType::new(JSON), bytes))
}

#[derive(Serialize)]
struct Atom<'a> {
    id: String,
    persistent_iri: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    person: Option<&'a str>,
    #[serde(flatten)]
    profile: &'a Profile,
}

fn atom(id: &str, profile: &Profile, person: Option<&str>) -> Result<Representation> {
    json(&Atom {
        id: name(id),
        persistent_iri: persistent_iri(id),
        person,
        profile,
    })
}

async fn save(inv: &Invocation<'_>, id: &str, person: &str) -> Result<Representation> {
    if inv.capability.principal() != Some(person) {
        return Err(Error::Denied(WRITE_DENIED.into()));
    }
    let content = inv.inline_arg("content")?;
    if content.len() > MAX_CONTENT_BYTES {
        return Err(invalid(
            "content",
            "Keep the profile JSON at or below 64 KiB (65,536 bytes).",
        ));
    }
    let profile: Profile =
        serde_json::from_slice(content).map_err(|_| invalid("content", INVALID_PROFILE))?;
    profile.validate()?;
    let body = json(&profile)?;
    inv.issue_granted(
        Request::new(Verb::Sink, iri(format!("urn:file:{}", profile_path(id)))?)
            .with_arg("content", ArgRef::Inline(body.bytes)),
    )
    .await?;
    atom(id, &profile, Some(person))
}

async fn classes(
    inv: &Invocation<'_>,
    id: &str,
    owner: bool,
    caller_scoped_classes: bool,
) -> Result<Option<Vec<ClassListing>>> {
    let target = iri(class_list_name(id))?;
    let result = if caller_scoped_classes {
        inv.source(&target).await
    } else {
        inv.source_granted(&target).await
    };
    let rep = match result {
        Ok(rep) => rep,
        Err(Error::Unresolved(_) | Error::NotFound(_)) => return Ok(None),
        Err(e) => return Err(e),
    };
    let mut rows: Vec<ClassListing> =
        serde_json::from_slice(&rep.bytes).map_err(|_| Error::Endpoint(BAD_CLASSES.into()))?;
    rows.retain(|row| owner || row.visibility == Visibility::Listed);
    rows.sort_unstable_by(|a, b| a.id.cmp(&b.id));
    if rows
        .iter()
        .any(|row| !is_segment(&row.id) || !text_label(&row.title))
        || rows.windows(2).any(|pair| pair[0].id == pair[1].id)
    {
        return Err(Error::Endpoint(BAD_CLASSES.into()));
    }
    Ok(Some(rows))
}

fn render(id: &str, profile: &Profile, classes: Option<Vec<ClassListing>>) -> Representation {
    let name = html(&profile.display_name);
    let canonical = attr(&persistent_iri(id));
    let mut page = format!(
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">\n\
         <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n\
         <meta name=\"referrer\" content=\"no-referrer\">\n\
         <title>{name} — Teacher profile</title>\n\
         <link rel=\"canonical\" href=\"{canonical}\"></head>\n\
         <body><main style=\"overflow-wrap:anywhere\"><h1>{name}</h1>\n"
    );
    if let Some(photo) = &profile.photo_asset {
        // The adjacent heading already identifies the person.
        writeln!(
            page,
            "<img src=\"{}\" alt=\"\" style=\"max-width:100%;height:auto\">",
            attr(photo)
        )
        .unwrap();
    }
    if !profile.public {
        page.push_str("<p>This profile is private.</p>\n");
    }
    for paragraph in profile.bio.split("\n\n").filter(|p| !p.trim().is_empty()) {
        writeln!(page, "<p>{}</p>", html(paragraph)).unwrap();
    }
    writeln!(
        page,
        "<dl><dt>Time zone</dt><dd>{}</dd></dl>",
        html(&profile.time_zone)
    )
    .unwrap();
    if !profile.topics.is_empty() {
        page.push_str("<h2>Topics</h2>\n<ul>\n");
        for topic in &profile.topics {
            writeln!(page, "<li>{}</li>", html(topic)).unwrap();
        }
        page.push_str("</ul>\n");
    }
    if !profile.links.is_empty() {
        page.push_str("<h2>Links</h2>\n<ul>\n");
        for link in &profile.links {
            writeln!(
                page,
                "<li><a href=\"{}\">{}</a></li>",
                attr(&link.href),
                html(&link.label)
            )
            .unwrap();
        }
        page.push_str("</ul>\n");
    }
    page.push_str("<h2>Classes</h2>\n");
    match classes {
        None => page.push_str("<p>Class listings are not available.</p>\n"),
        Some(rows) if rows.is_empty() => page.push_str("<p>No classes to show.</p>\n"),
        Some(rows) => {
            page.push_str("<ul>\n");
            for row in rows {
                writeln!(
                    page,
                    "<li><a href=\"{}\">{}</a></li>",
                    attr(&crate::class::persistent_iri(&row.id)),
                    html(&row.title),
                )
                .unwrap();
            }
            page.push_str("</ul>\n");
        }
    }
    page.push_str("</main></body></html>\n");
    Representation::new(
        ReprType::new(HTML).with_param("charset", "utf-8"),
        page.into_bytes(),
    )
    .cacheable()
}

async fn answer(
    inv: &Invocation<'_>,
    id: &str,
    page: bool,
    caller_scoped_classes: bool,
) -> Result<Representation> {
    let writing = inv.request.verb == Verb::Sink;
    let person = person_of(inv, id).await?;
    if writing {
        return save(inv, id, &person).await;
    }
    let rep = read(inv, &profile_path(id)).await?;
    let profile: Profile =
        serde_json::from_slice(&rep.bytes).map_err(|_| Error::Endpoint(CORRUPT.into()))?;
    let owner = inv.capability.principal() == Some(&person);
    if !profile.public && !owner {
        return Err(Error::NotFound(MISSING.into()));
    }
    profile
        .validate()
        .map_err(|_| Error::Endpoint(CORRUPT.into()))?;
    if page {
        let classes = classes(inv, id, owner, caller_scoped_classes).await?;
        Ok(render(id, &profile, classes))
    } else {
        Ok(atom(id, &profile, owner.then_some(person.as_str()))?.cacheable())
    }
}

/// A host-mounted space with exact bindings for each provisioned teacher's atom, page and
/// persistent alias. The kernel can delegate backing-store access only to exact bindings.
/// Install the corresponding [`grants`] before serving this space.
pub fn space<'a>(ids: impl IntoIterator<Item = &'a str>) -> Result<EndpointSpace> {
    build_space(ids, false)
}

/// The teacher space for hosts using [crate::class::space]. The profile reads
/// class listings under the caller's capability, not the legacy provider grant.
pub fn space_with_class_catalog<'a>(
    ids: impl IntoIterator<Item = &'a str>,
) -> Result<EndpointSpace> {
    build_space(ids, true)
}

fn build_space<'a>(
    ids: impl IntoIterator<Item = &'a str>,
    caller_scoped_classes: bool,
) -> Result<EndpointSpace> {
    let description = |id: &str, title: &str, media: &str| {
        Description::new(id)
            .title(title)
            .verb(Verb::Source)
            .verb(Verb::Meta)
            .output(media)
            .fails(FailureClass::Permanent)
            .fails(FailureClass::Unknown)
    };
    let mut space = EndpointSpace::new();
    for id in ids {
        if !is_segment(id) {
            return Err(invalid(
                "t",
                "Use a teacher ID with lowercase letters, digits, and hyphens.",
            ));
        }
        let atom_id = id.to_owned();
        let page_id = id.to_owned();
        let profile = AsyncFnEndpoint::new("learn-teacher", move |inv| {
            let id = atom_id.clone();
            Box::pin(async move { answer(inv, &id, false, caller_scoped_classes).await })
        })
        .with_description(
            description("learn-teacher", "Teacher profile", JSON).action(
                ActionSpec::new(Verb::Sink)
                    .summary("Replace this profile as its bound gonk person.")
                    .requires(writer_scope(id))
                    .input(
                        ArgSpec::new("content")
                            .summary("The editable fields as JSON.")
                            .class("http://www.w3.org/2001/XMLSchema#string"),
                    )
                    .output(JSON)
                    .fails(FailureClass::Permanent)
                    .fails(FailureClass::Unknown),
            ),
        );
        let page = Arc::new(
            AsyncFnEndpoint::new("learn-teacher-page", move |inv| {
                let id = page_id.clone();
                Box::pin(async move { answer(inv, &id, true, caller_scoped_classes).await })
            })
            .with_description(description(
                "learn-teacher-page",
                "Teacher profile page",
                HTML,
            )),
        );
        space = space
            .bind(Exact::new(name(id)), profile)
            .bind_arc(Exact::new(page_name(id)), page.clone())
            .bind_arc(Exact::new(persistent_iri(id)), page);
    }
    Ok(space)
}
