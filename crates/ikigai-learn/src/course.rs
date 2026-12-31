//! Stage W1: a course release built by Lectern at a git tag, served as `urn:iki:learn:` names.
//!
//! `tools/build_release.py` runs Lectern in CI at the tag and writes a self-contained release
//! directory. Every name here is a composition over that directory's files, read through the
//! kernel (`urn:file:`, from ikigai-fs or ikigai-repo at the tag) and narrowed to read the
//! release store ([`fs_read`]), so each answer is cacheable and hangs from the golden threads
//! of the files it read. Nothing here stores.
//!
//! This is the course's content, not a learner's record: its capability,
//! [`CAP_COURSE_READ`], is its own, and the sharing capability of [`crate::release`] does
//! not read it.
//!
//! | Name | File read | Answer |
//! |---|---|---|
//! | `urn:iki:learn:course:id:{c}:release:id:{r}` | `{r}/course/{c}/manifest.toml` | JSON: modules, each an ordered list of unit names |
//! | `urn:iki:learn:unit:name:{u}:release:id:{r}` | `{r}/unit/{u}/unit.toml`, `assembled.md` or `sections.json` | JSON: the source kind, its theme, its forms and its slides or sections |
//! | `urn:iki:learn:unit:name:{u}:release:id:{r}:form:name:{f}` | `slides/index.html`, `outline.md`, or the chapter's page | the face itself |
//! | `urn:iki:learn:unit:name:{u}:release:id:{r}:part:number:{n}` | the page of the unit's `n`th range, from 2 | the page itself |
//! | `urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}` | `{r}/unit/{u}/assembled.md` | JSON: the source file and slide number, and the HTML face |
//! | `urn:iki:learn:section:unit:name:{u}:release:id:{r}:anchor:name:{a}` | `{r}/unit/{u}/sections.json` | JSON: the source file and heading, and the HTML face |
use ikigai_core::{
    ArgSpec, AsyncFnEndpoint, Description, EndpointSpace, Error, FailureClass, Invocation, Iri,
    ReprType, Representation, Result, UriTemplate, Verb,
};
use serde::Deserialize;
use serde_json::json;

const XSD: &str = "http://www.w3.org/2001/XMLSchema#";
const JSON: &str = "application/json";

/// The capability a caller holds to read a course release's names. Course content, so it is
/// not [`crate::release::CAP_RELEASE_READ`], which reads a learner's shared record.
pub const CAP_COURSE_READ: &str = "urn:cap:learn:course:read";

/// The course release template.
pub const COURSE_TEMPLATE: &str = "urn:iki:learn:course:id:{c}:release:id:{r}";
/// The unit-at-a-release template.
pub const UNIT_TEMPLATE: &str = "urn:iki:learn:unit:name:{u}:release:id:{r}";
/// A face of a unit's build.
pub const FORM_TEMPLATE: &str = "urn:iki:learn:unit:name:{u}:release:id:{r}:form:name:{f}";
/// Page `n` (from 2) of a chapter unit that lists several ranges, each its own page. Its first
/// page is the `page` form.
pub const PART_TEMPLATE: &str = "urn:iki:learn:unit:name:{u}:release:id:{r}:part:number:{n}";
/// One slide of a unit at a release.
pub const SLIDE_TEMPLATE: &str = "urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}";
/// One section of a chapter unit at a release: a heading anchor in the chapter (or in the
/// unit's range of it).
pub const SECTION_TEMPLATE: &str =
    "urn:iki:learn:section:unit:name:{u}:release:id:{r}:anchor:name:{a}";

/// The manifest format this module reads (`course.toml`'s `format` line).
pub const MANIFEST_FORMAT: &str = "urn:iki:learn:manifest:v1";

/// A unit's declared source kind.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SourceKind {
    /// A Lectern deck, built by `lectern build` and `lectern assemble`. Cited by slide.
    LecternDeck,
    /// One chapter of an mdBook book, or a range of it between two heading anchors, built
    /// by a pinned `mdbook build`. Cited by section.
    MdbookChapter,
}

impl SourceKind {
    /// Parse a kind as the builder writes it in `unit.toml`.
    pub fn parse(kind: &str) -> Option<Self> {
        match kind {
            "lectern-deck" => Some(SourceKind::LecternDeck),
            "mdbook-chapter" => Some(SourceKind::MdbookChapter),
            _ => None,
        }
    }

    /// The kind's name.
    pub fn as_str(self) -> &'static str {
        match self {
            SourceKind::LecternDeck => "lectern-deck",
            SourceKind::MdbookChapter => "mdbook-chapter",
        }
    }

    /// The forms this kind builds: `(form, file under the unit's directory, media type)`.
    /// A `handout` (the PDF) is optional and never built in CI, so it is not listed. A
    /// chapter's `page` has no fixed file: it is the path `unit.toml` names, so its file is
    /// empty here.
    pub fn forms(self) -> &'static [(&'static str, &'static str, &'static str)] {
        match self {
            SourceKind::LecternDeck => &[
                ("slides", "slides/index.html", "text/html"),
                ("outline", "outline.md", "text/markdown"),
                // Lectern's outline is already a heading-structured transcript (notes as
                // prose, diagrams as their description): the design note's finding.
                ("transcript", "outline.md", "text/markdown"),
            ],
            // The chapter page is its own transcript: prose, headings and alt text, already.
            SourceKind::MdbookChapter => &[("page", "", "text/html")],
        }
    }

    fn form_names(self) -> String {
        let names: Vec<_> = self.forms().iter().map(|(f, _, _)| *f).collect();
        match names.as_slice() {
            [one] => one.to_string(),
            [init @ .., last] => format!("{} or {last}", init.join(", ")),
            [] => String::new(),
        }
    }
}

/// One slide of an assembled deck: its 1-based number and where it came from.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Slide {
    /// 1-based, matching Lectern's range grammar.
    pub number: usize,
    /// The source file, relative to the deck, from the slide's first `@from`.
    pub source: Option<String>,
    /// The slide's number within its source file.
    pub source_slide: Option<usize>,
}

/// Split `lectern assemble` output into slides, as Lectern does: on lines that are exactly
/// `---` once trimmed, outside fenced code. Each slide's provenance is its first
/// `<!-- @from PATH slide=N -->` comment; an include inside a slide adds a later one, which
/// does not name the slide.
///
/// ```
/// let slides = ikigai_learn::course::slides(
///     "<!-- @from a.md slide=1 -->\n# A\n---\n<!-- @from b.md slide=2 -->\n```\n---\n```\n",
/// );
/// assert_eq!(slides.len(), 2);
/// assert_eq!(slides[1].source.as_deref(), Some("b.md"));
/// assert_eq!(slides[1].source_slide, Some(2));
/// ```
pub fn slides(assembled: &str) -> Vec<Slide> {
    let mut out = Vec::new();
    let mut current: Option<(String, usize)> = None;
    let push = |current: &mut Option<(String, usize)>, out: &mut Vec<Slide>| {
        let (source, source_slide) = match current.take() {
            Some((s, n)) => (Some(s), Some(n)),
            None => (None, None),
        };
        out.push(Slide {
            number: out.len() + 1,
            source,
            source_slide,
        });
    };
    for (line, part) in split_slides(assembled) {
        match part {
            Part::Break => push(&mut current, &mut out),
            Part::Text if current.is_none() => current = from_comment(line),
            _ => {}
        }
    }
    push(&mut current, &mut out);
    out
}

/// What one line of an assembled deck is to the slide split.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Part {
    /// A `---` line outside fenced code: the next slide starts after it.
    Break,
    /// A line outside fenced code.
    Text,
    /// A fence marker, or a line inside fenced code.
    Code,
}

/// Each line of an assembled deck with what it is to the slide split: Lectern's own split,
/// on lines that are exactly `---` once trimmed, outside fenced code.
fn split_slides(assembled: &str) -> impl Iterator<Item = (&str, Part)> {
    let mut fence: Option<(char, usize)> = None;
    assembled.split('\n').map(move |line| {
        let part = match fence {
            None => {
                if let Some(marker) = fence_marker(line) {
                    fence = Some((marker.0, marker.1));
                    Part::Code
                } else if line.trim() == "---" {
                    Part::Break
                } else {
                    Part::Text
                }
            }
            Some((ch, len)) => {
                if let Some((c, l, info)) = fence_marker(line) {
                    if c == ch && l >= len && info.trim().is_empty() {
                        fence = None;
                    }
                }
                Part::Code
            }
        };
        (line, part)
    })
}

/// The 1-based slide that 1-based `line` of `assembled.md` is on, split as [`slides`] splits.
pub(crate) fn slide_of_line(assembled: &str, line: usize) -> usize {
    1 + split_slides(assembled)
        .take(line.saturating_sub(1))
        .filter(|(_, p)| *p == Part::Break)
        .count()
}

/// A fence marker: up to three spaces, then three or more backticks or tildes. A backtick
/// run followed by text holding a backtick is inline code (CommonMark 4.5), never a fence.
pub(crate) fn fence_marker(line: &str) -> Option<(char, usize, &str)> {
    let indent = line.len() - line.trim_start_matches(' ').len();
    if indent > 3 {
        return None;
    }
    let rest = &line[indent..];
    let ch = rest.chars().next().filter(|c| *c == '`' || *c == '~')?;
    let run = rest.len() - rest.trim_start_matches(ch).len();
    let after = &rest[run..];
    if ch == '`' && after.contains('`') {
        return None;
    }
    (run >= 3).then_some((ch, run, after))
}

/// `<!-- @from PATH slide=N -->`, as `lectern assemble` writes it.
fn from_comment(line: &str) -> Option<(String, usize)> {
    let inner = line
        .trim()
        .strip_prefix("<!--")?
        .strip_suffix("-->")?
        .trim();
    let rest = inner.strip_prefix("@from ")?;
    let (path, slide) = rest.rsplit_once(" slide=")?;
    Some((path.trim().to_string(), slide.trim().parse().ok()?))
}

/// The file scope a reader holds over the store the releases are mounted under: read, under
/// `store`, and nothing else. Every door declares it and every file read is narrowed to it.
///
/// ```
/// assert_eq!(ikigai_learn::course::fs_read("releases"), "urn:cap:fs:read:releases");
/// ```
pub fn fs_read(store: &str) -> String {
    format!("urn:cap:fs:read:{}", store.trim_end_matches('/'))
}

/// The published grant of a course reader over the releases under `urn:file:{store}/`:
/// [`CAP_COURSE_READ`] and [`fs_read`]`(store)`, nothing else. A host mints exactly this, and
/// the tests run under exactly this.
///
/// ```
/// assert_eq!(
///     ikigai_learn::course::reader_grant("release"),
///     ["urn:cap:learn:course:read", "urn:cap:fs:read:release"],
/// );
/// ```
pub fn reader_grant(store: &str) -> Vec<String> {
    vec![CAP_COURSE_READ.to_string(), fs_read(store)]
}

/// The course release names, reading built releases under `urn:file:{store}/`.
///
/// The host mounts a file space holding the builder's output at `store` and names this
/// space itself (it depends on `store`). A reader holds [`reader_grant`]`(store)`; the
/// kernel refuses a caller missing either scope before a door runs.
pub fn space(store: &str) -> EndpointSpace {
    let store = store.trim_end_matches('/').to_string();
    let template = |t: &str| UriTemplate::parse(t).expect("the templates are valid");
    use std::sync::Arc;
    let mut space = EndpointSpace::new();
    macro_rules! pair {
        ($new:expr, $old:expr, $endpoint:expr) => {{
            let endpoint: Arc<dyn ikigai_core::Endpoint> = Arc::new($endpoint);
            space = space
                .bind_arc(template($new), endpoint.clone())
                .bind_arc(template($old), endpoint);
        }};
    }
    pair!(
        COURSE_TEMPLATE,
        "urn:learn:course:name:{c}:release:{r}",
        endpoint(
            "learn-course",
            "A course release: its manifest at a git tag",
            "JSON: the course's modules in order, each an ordered list of unit names at \
                 the release. NotFound when the course or the release is not built.",
            &[("c", "the course's name"), ("r", "the release: a git tag")],
            &store,
            course,
        )
    );
    pair!(
        FORM_TEMPLATE,
        "urn:learn:unit:name:{u}:release:{r}:form:{f}",
        endpoint(
            "learn-form",
            "A face of a unit's build at a release",
            "The face itself: a deck's `slides` (Lectern's reveal HTML), `outline` or \
                 `transcript` (Markdown), or a chapter's `page` (mdBook's HTML). NotFound for \
                 a form the unit's kind does not build.",
            &[
                ("u", "the unit's name"),
                ("r", "the release: a git tag"),
                ("f", "the form: slides, outline or transcript, or page"),
            ],
            &store,
            form,
        )
    );
    // Bound before the unit's own template, whose `{r}` would otherwise take the rest.
    space = space.bind(
        template(PART_TEMPLATE),
        endpoint(
            "learn-part",
            "One page of a chapter unit that lists several ranges",
            "The page itself: mdBook's HTML for the unit's `n`th range, with plain previous and \
                 next links to the unit's other pages and its place (\"Part 2 of 3\") in its \
                 text. The first page is the `page` form. NotFound for page 1, past the last \
                 page, and for a deck.",
            &[
                ("u", "the unit's name"),
                ("r", "the release: a git tag"),
                ("n", "the page's number, from 2"),
            ],
            &store,
            part,
        ),
    );
    pair!(
        UNIT_TEMPLATE,
        "urn:learn:unit:name:{u}:release:{r}",
        endpoint(
            "learn-unit",
            "A unit at a release",
            "JSON: the unit's source kind, its theme, what built it (the Lectern commit, or \
                 the mdBook version), its forms, and its slides or sections in order. NotFound \
                 when the unit is not in the release.",
            &[("u", "the unit's name"), ("r", "the release: a git tag")],
            &store,
            unit,
        )
    );
    space = space.bind(
        template(SECTION_TEMPLATE),
        endpoint(
            "learn-section",
            "One section of a chapter unit at a release",
            "JSON: the section's heading anchor, its heading and level, the chapter source file \
                 it came from, and its HTML face: the page form plus `#{a}`. NotFound for an \
                 anchor outside the unit's chapter or range, and for a deck (cite its slides).",
            &[
                ("u", "the unit's name"),
                ("r", "the release: a git tag"),
                ("a", "the heading anchor"),
            ],
            &store,
            section,
        ),
    );
    space = space.bind(
        template(crate::question::QUESTION_TEMPLATE),
        endpoint(
            "learn-question",
            "One question or exercise of a unit at a release",
            "JSON: the question's kind, prompt and options (or an exercise's minutes, checks \
                 and prediction), its card, and its provenance: the slide or section it sits \
                 in. Never its key. NotFound for an id the unit does not declare.",
            &[
                ("u", "the unit's name"),
                ("r", "the release: a git tag"),
                ("q", "the question's id"),
            ],
            &store,
            |inv, store| Box::pin(crate::question::question(inv, store)),
        ),
    );
    pair!(
        SLIDE_TEMPLATE,
        "urn:learn:slide:unit:{u}:release:{r}:number:{n}",
        endpoint(
            "learn-slide",
            "One slide of a unit at a release",
            "JSON: the slide's source file and its number in that file (from the first \
                 `@from` in the slide), and its HTML face: the slides form plus `#/{n-1}`. \
                 NotFound past the last slide.",
            &[
                ("u", "the unit's name"),
                ("n", "the slide's number, from 1"),
                ("r", "the release: a git tag"),
            ],
            &store,
            slide,
        )
    );
    space
}

type Handler = for<'a> fn(
    &'a Invocation<'_>,
    &'a str,
) -> std::pin::Pin<
    Box<dyn std::future::Future<Output = Result<Representation>> + Send + 'a>,
>;

fn binding(name: &str, summary: &str) -> ArgSpec {
    let class = if name == "n" {
        "positiveInteger"
    } else {
        "string"
    };
    ArgSpec::new(name)
        .summary(summary)
        .class(format!("{XSD}{class}"))
        .binding()
}

fn endpoint(
    name: &'static str,
    title: &str,
    summary: &str,
    inputs: &[(&str, &str)],
    store: &str,
    handler: Handler,
) -> AsyncFnEndpoint {
    let mut d = Description::new(name)
        .title(title)
        .summary(summary)
        .verb(Verb::Source)
        .verb(Verb::Meta)
        .requires(CAP_COURSE_READ)
        .requires(fs_read(store))
        .fails(FailureClass::Permanent)
        .fails(FailureClass::Unknown);
    for (n, s) in inputs {
        d = d.input(binding(n, s));
    }
    d = if name == "learn-form" {
        d.output("text/html").output("text/markdown")
    } else if name == "learn-part" {
        d.output("text/html")
    } else {
        d.output(JSON)
    };
    let store = store.to_string();
    AsyncFnEndpoint::new(name, move |inv| {
        let store = store.clone();
        Box::pin(async move { handler(inv, &store).await })
    })
    .with_description(d)
}

pub(crate) fn is_key(value: &str) -> bool {
    !value.is_empty()
        && !value.contains("..")
        && value
            .chars()
            .next()
            .is_some_and(|c| c.is_ascii_alphanumeric())
        && value
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_'))
}

/// A key bound from the request: a name that is also one path segment of the store.
pub(crate) fn key<'a>(inv: &'a Invocation<'_>, var: &str) -> Result<&'a str> {
    let value = inv
        .bindings
        .get(var)
        .ok_or_else(|| Error::MissingArgument(var.into()))?;
    if is_key(value) {
        Ok(value)
    } else {
        Err(Error::InvalidArgument {
            name: var.to_string(),
            detail: format!(
                "`{value}` is not a name this module accepts: use letters, digits, dots, \
                 hyphens and underscores, starting with a letter or digit, with no `..`"
            ),
        })
    }
}

/// Read one file of a release through the kernel, narrowed to read under the store and
/// nothing else.
pub(crate) async fn read(inv: &Invocation<'_>, store: &str, path: &str) -> Result<String> {
    let iri = Iri::parse(format!("urn:file:{store}/{path}"))
        .map_err(|e| Error::Endpoint(format!("a release path is not an IRI: {e}")))?;
    let repr = inv
        .source_attenuated(&iri, [fs_read(store)])
        .await
        .map_err(|e| match e {
            Error::NotFound(_) => Error::NotFound(format!(
                "`{}` is not in any built release",
                inv.request.target
            )),
            other => other,
        })?;
    String::from_utf8(repr.bytes)
        .map_err(|_| Error::Endpoint(format!("`{path}` in the release is not UTF-8")))
}

pub(crate) fn json_repr(value: serde_json::Value) -> Representation {
    Representation::new(ReprType::new(JSON), value.to_string().into_bytes()).cacheable()
}

fn unit_iri(u: &str, r: &str) -> String {
    format!("urn:iki:learn:unit:name:{u}:release:id:{r}")
}

#[derive(Deserialize)]
struct Manifest {
    format: String,
    name: String,
    title: Option<String>,
    #[serde(default)]
    module: Vec<Module>,
}

#[derive(Deserialize)]
struct Module {
    name: String,
    title: Option<String>,
    #[serde(default)]
    units: Vec<String>,
}

#[derive(Deserialize)]
pub(crate) struct UnitFile {
    kind: String,
    lectern: Option<String>,
    mdbook: Option<String>,
    theme: Option<String>,
    pub(crate) chapter: Option<String>,
    pub(crate) page: Option<String>,
    from: Option<String>,
    to: Option<String>,
    /// The unit's other pages, in order, one per range after the first. A release built
    /// before units listed ranges has none.
    #[serde(default)]
    part: Vec<PartFile>,
}

/// One page of a chapter unit after its first, as the builder writes it in `unit.toml`.
#[derive(Deserialize)]
struct PartFile {
    number: usize,
    chapter: Option<String>,
    page: Option<String>,
}

impl UnitFile {
    /// Every page of a chapter unit in order, each with its chapter source: the `page`, then
    /// each part's. A page path that is not a chain of keys is dropped.
    pub(crate) fn pages(&self) -> Vec<(usize, Option<&str>, Option<&str>)> {
        fn usable(p: &Option<String>) -> Option<&str> {
            p.as_deref().filter(|p| p.split('/').all(is_key))
        }
        std::iter::once((1, usable(&self.page), self.chapter.as_deref()))
            .chain(
                self.part
                    .iter()
                    .map(|p| (p.number, usable(&p.page), p.chapter.as_deref())),
            )
            .collect()
    }
}

fn part_iri(u: &str, r: &str, n: usize) -> String {
    format!("{}:part:number:{n}", unit_iri(u, r))
}

/// The HTML face of page `n` of a chapter unit: the `page` form for the first.
fn page_iri(u: &str, r: &str, n: usize) -> String {
    if n <= 1 {
        format!("{}:form:name:page", unit_iri(u, r))
    } else {
        part_iri(u, r, n)
    }
}

/// One heading of a chapter unit, as the builder writes it in `sections.json`.
#[derive(Deserialize)]
struct Section {
    anchor: String,
    level: u8,
    heading: String,
    source: String,
    /// The page that holds it, from 2; absent on the first page.
    #[serde(default)]
    part: Option<usize>,
}

async fn sections(inv: &Invocation<'_>, store: &str, u: &str, r: &str) -> Result<Vec<Section>> {
    let text = read(inv, store, &format!("{r}/unit/{u}/sections.json")).await?;
    serde_json::from_str(&text).map_err(|e| malformed("sections.json", e))
}

fn malformed(what: &str, e: impl std::fmt::Display) -> Error {
    Error::Endpoint(format!("the release's {what} is malformed: {e}"))
}

fn course<'a>(
    inv: &'a Invocation<'_>,
    store: &'a str,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<Representation>> + Send + 'a>> {
    Box::pin(async move {
        let (c, r) = (key(inv, "c")?, key(inv, "r")?);
        let text = read(inv, store, &format!("{r}/course/{c}/manifest.toml")).await?;
        let manifest: Manifest = toml::from_str(&text).map_err(|e| malformed("manifest", e))?;
        if (manifest.format != MANIFEST_FORMAT && manifest.format != "urn:learn:manifest:v1")
            || manifest.name != c
        {
            return Err(malformed("manifest", "its format or name does not match"));
        }
        let modules: Vec<_> = manifest
            .module
            .iter()
            .map(|m| {
                json!({
                    "name": m.name,
                    "title": m.title,
                    "units": m.units.iter().map(|u| unit_iri(u, r)).collect::<Vec<_>>(),
                })
            })
            .collect();
        Ok(json_repr(json!({
            "@id": format!("urn:iki:learn:course:id:{c}:release:id:{r}"),
            "course": c,
            "release": r,
            "title": manifest.title,
            "modules": modules,
        })))
    })
}

pub(crate) async fn unit_kind(
    inv: &Invocation<'_>,
    store: &str,
    u: &str,
    r: &str,
) -> Result<(SourceKind, UnitFile)> {
    let text = read(inv, store, &format!("{r}/unit/{u}/unit.toml")).await?;
    let file: UnitFile = toml::from_str(&text).map_err(|e| malformed("unit.toml", e))?;
    let kind = SourceKind::parse(&file.kind)
        .ok_or_else(|| malformed("unit.toml", format!("unknown source kind `{}`", file.kind)))?;
    Ok((kind, file))
}

fn unit<'a>(
    inv: &'a Invocation<'_>,
    store: &'a str,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<Representation>> + Send + 'a>> {
    Box::pin(async move {
        let (u, r) = (key(inv, "u")?, key(inv, "r")?);
        let (kind, file) = unit_kind(inv, store, u, r).await?;
        let base = unit_iri(u, r);
        let forms: serde_json::Map<_, _> = kind
            .forms()
            .iter()
            .map(|(f, _, _)| (f.to_string(), json!(format!("{base}:form:name:{f}"))))
            .collect();
        let mut body = json!({
            "@id": base,
            "unit": u,
            "release": r,
            "kind": kind.as_str(),
            "theme": file.theme,
            "forms": forms,
        });
        match kind {
            SourceKind::LecternDeck => {
                let assembled = read(inv, store, &format!("{r}/unit/{u}/assembled.md")).await?;
                let slides: Vec<_> = slides(&assembled)
                    .iter()
                    .map(|s| {
                        format!(
                            "urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{}",
                            s.number
                        )
                    })
                    .collect();
                body["lectern"] = json!(file.lectern);
                body["slides"] = json!(slides);
            }
            SourceKind::MdbookChapter => {
                let sections: Vec<_> = sections(inv, store, u, r)
                    .await?
                    .iter()
                    .map(|s| section_iri(u, r, &s.anchor))
                    .collect();
                body["mdbook"] = json!(file.mdbook);
                body["chapter"] = json!(file.chapter);
                body["range"] = if file.from.is_some() || file.to.is_some() {
                    json!({ "from": file.from, "to": file.to })
                } else {
                    serde_json::Value::Null
                };
                body["sections"] = json!(sections);
                let pages: Vec<_> = file
                    .pages()
                    .iter()
                    .map(|(n, _, _)| page_iri(u, r, *n))
                    .collect();
                body["pages"] = json!(pages);
            }
        }
        let questions: Vec<_> = crate::question::lift(inv, store, u, r, kind, &file.pages())
            .await?
            .iter()
            .map(|(q, _)| crate::question::question_iri(u, r, &q.id))
            .collect();
        body["questions"] = json!(questions);
        Ok(json_repr(body))
    })
}

fn form<'a>(
    inv: &'a Invocation<'_>,
    store: &'a str,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<Representation>> + Send + 'a>> {
    Box::pin(async move {
        let (u, r, f) = (key(inv, "u")?, key(inv, "r")?, key(inv, "f")?);
        let (kind, file) = unit_kind(inv, store, u, r).await?;
        let Some((_, path, media)) = kind.forms().iter().find(|(name, _, _)| *name == f) else {
            return Err(Error::NotFound(format!(
                "a {} unit has no form `{f}`: ask for {}",
                kind.as_str(),
                kind.form_names()
            )));
        };
        let path = if path.is_empty() {
            let page = file
                .page
                .filter(|p| p.split('/').all(is_key))
                .ok_or_else(|| malformed("unit.toml", "a chapter unit names no usable page"))?;
            page
        } else {
            path.to_string()
        };
        let body = read(inv, store, &format!("{r}/unit/{u}/{path}")).await?;
        Ok(Representation::new(
            ReprType::new(*media).with_param("charset", "utf-8"),
            body.into_bytes(),
        )
        .cacheable())
    })
}

fn slide<'a>(
    inv: &'a Invocation<'_>,
    store: &'a str,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<Representation>> + Send + 'a>> {
    Box::pin(async move {
        let (u, r) = (key(inv, "u")?, key(inv, "r")?);
        let raw = inv.bindings.get("n").unwrap_or("");
        let n: usize = raw
            .parse()
            .ok()
            .filter(|n| *n >= 1 && raw.bytes().all(|b| b.is_ascii_digit()) && !raw.starts_with('0'))
            .ok_or_else(|| Error::InvalidArgument {
                name: "n".into(),
                detail: format!("`{raw}` is not a slide number: slides are numbered from 1"),
            })?;
        let assembled = read(inv, store, &format!("{r}/unit/{u}/assembled.md")).await?;
        let all = slides(&assembled);
        let Some(s) = all.get(n - 1) else {
            return Err(Error::NotFound(format!(
                "unit `{u}` at release `{r}` has {} slides, so there is no slide {n}",
                all.len()
            )));
        };
        Ok(json_repr(json!({
            "@id": format!("urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}"),
            "unit": unit_iri(u, r),
            "number": n,
            "source": s.source,
            "sourceSlide": s.source_slide,
            "html": format!("{}:form:name:slides#/{}", unit_iri(u, r), n - 1),
        })))
    })
}

fn part<'a>(
    inv: &'a Invocation<'_>,
    store: &'a str,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<Representation>> + Send + 'a>> {
    Box::pin(async move {
        let (u, r) = (key(inv, "u")?, key(inv, "r")?);
        let raw = inv.bindings.get("n").unwrap_or("");
        let n: usize = raw
            .parse()
            .ok()
            .filter(|n| *n >= 1 && raw.bytes().all(|b| b.is_ascii_digit()) && !raw.starts_with('0'))
            .ok_or_else(|| Error::InvalidArgument {
                name: "n".into(),
                detail: format!("`{raw}` is not a page number: pages are numbered from 1"),
            })?;
        let (kind, file) = unit_kind(inv, store, u, r).await?;
        if kind != SourceKind::MdbookChapter {
            return Err(Error::NotFound(format!(
                "unit `{u}` at release `{r}` is a {} and has no pages: ask for its forms",
                kind.as_str()
            )));
        }
        if n == 1 {
            return Err(Error::NotFound(format!(
                "the first page of unit `{u}` at release `{r}` is its page form: ask for {}",
                page_iri(u, r, 1)
            )));
        }
        let pages = file.pages();
        let Some((_, path, _)) = pages.iter().find(|(number, _, _)| *number == n) else {
            return Err(Error::NotFound(format!(
                "unit `{u}` at release `{r}` has {} page{}, so there is no page {n}",
                pages.len(),
                if pages.len() == 1 { "" } else { "s" }
            )));
        };
        let path = path.ok_or_else(|| malformed("unit.toml", "a part names no usable page"))?;
        let body = read(inv, store, &format!("{r}/unit/{u}/{path}")).await?;
        Ok(Representation::new(
            ReprType::new("text/html").with_param("charset", "utf-8"),
            body.into_bytes(),
        )
        .cacheable())
    })
}

fn section_iri(u: &str, r: &str, a: &str) -> String {
    format!("urn:iki:learn:section:unit:name:{u}:release:id:{r}:anchor:name:{a}")
}

fn section<'a>(
    inv: &'a Invocation<'_>,
    store: &'a str,
) -> std::pin::Pin<Box<dyn std::future::Future<Output = Result<Representation>> + Send + 'a>> {
    Box::pin(async move {
        let (u, r, a) = (key(inv, "u")?, key(inv, "r")?, key(inv, "a")?);
        let (kind, _) = unit_kind(inv, store, u, r).await?;
        if kind != SourceKind::MdbookChapter {
            return Err(Error::NotFound(format!(
                "unit `{u}` at release `{r}` is a {} and has slides, not sections: cite its slides",
                kind.as_str()
            )));
        }
        let all = sections(inv, store, u, r).await?;
        let Some(s) = all.iter().find(|s| s.anchor == a) else {
            return Err(Error::NotFound(format!(
                "unit `{u}` at release `{r}` has no section anchored `{a}`: its sections are {}",
                all.iter()
                    .map(|s| format!("`{}`", s.anchor))
                    .collect::<Vec<_>>()
                    .join(", ")
            )));
        };
        Ok(json_repr(json!({
            "@id": section_iri(u, r, a),
            "unit": unit_iri(u, r),
            "anchor": a,
            "level": s.level,
            "heading": s.heading,
            "source": s.source,
            "html": format!("{}#{a}", page_iri(u, r, s.part.unwrap_or(1))),
        })))
    })
}

#[cfg(test)]
mod tests {
    use super::Manifest;

    /// The builder copies `course.toml` as `manifest.toml`, book tables included: a book's
    /// `published` and `linked` addresses (ledger #5509) are the builder's, and the manifest
    /// view reads past them.
    #[test]
    fn manifest_accepts_book_tables() {
        let text = r#"
format = "urn:iki:learn:manifest:v1"
name = "test"

[[module]]
name = "reading"
units = ["lesson"]

[unit.lesson]
kind = "mdbook-chapter"
path = "books/learning"
chapter = "lesson.md"

[book."books/learning"]
published = "https://books.example/v1/"
linked = ["https://books.example/v1/gonk/", "https://books.example/v1/toolbox/"]
"#;
        let manifest: Manifest = toml::from_str(text).expect("a manifest with linked parses");
        assert_eq!(manifest.name, "test");
        assert_eq!(manifest.module[0].units, ["lesson"]);
    }
}
