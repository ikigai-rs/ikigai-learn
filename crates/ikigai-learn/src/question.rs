//! Questions and exercises written inline as directives, lifted to resources at a release.
//!
//! One directive syntax serves a Lectern deck and an mdBook chapter: an HTML comment, so a
//! renderer without the card plugin builds the unit unchanged and shows nothing.
//!
//! ```text
//! <!-- @question id=why-test kind=choice
//! prompt: Which helps you remember more a week later?
//! option a: Rereading the chapter
//! option b: Testing yourself on it
//! -->
//! ```
//!
//! The first line holds `@question` and its attributes: `id` (a key, unique in its unit and
//! in its page), `kind` (`choice`, `short` or `exercise`), and for an exercise `minutes` (a
//! positive whole number) and `check` (a comma-separated list of `script` and `self`; `person`
//! is reserved and refused). Each later line is a field, `name: value`: `prompt` (required),
//! `option ID` (a choice's options, two or more), and `predict` (an exercise's prediction,
//! asked before the task). A line that starts with whitespace continues the field above it.
//! A directive never holds a key: an `answer` or `key` field, or a `@key` directive, is
//! refused, since keys live under the course's sealed path ([`crate::key`]).
//!
//! The lift reads the unit's built files at a release, through the kernel: a deck's
//! `assembled.md` (each directive's provenance is its slide and that slide's source file) and
//! a chapter's page (its provenance is the section heading above it). The builder cuts a
//! chapter range's page to the range, so a directive belongs to the unit whose range holds it.
//!
//! | Name | Answer |
//! |---|---|
//! | `urn:iki:learn:question:unit:name:{u}:release:id:{r}:id:{q}` | JSON: the question's kind, prompt, options or exercise fields, its card and its provenance |
use ikigai_core::{Error, Invocation, Representation, Result};
use serde_json::{json, Value};

/// One question at a release.
pub const QUESTION_TEMPLATE: &str = "urn:iki:learn:question:unit:name:{u}:release:id:{r}:id:{q}";

/// A question's kind.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    /// Pick one of the options.
    Choice,
    /// Write a short answer.
    Short,
    /// Do a task, perhaps after writing a prediction. Its checks are ledger #4150's.
    Exercise,
}

impl Kind {
    /// The kind's name, as the directive writes it.
    pub fn as_str(self) -> &'static str {
        match self {
            Kind::Choice => "choice",
            Kind::Short => "short",
            Kind::Exercise => "exercise",
        }
    }
}

/// How an exercise's answer is checked.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Check {
    /// A program compares the answer (ledger #4150's sandbox).
    Script,
    /// The learner compares their answer with the key, which opens to them only after they
    /// hand in.
    SelfCheck,
}

impl Check {
    /// The check's name, as the directive writes it.
    pub fn as_str(self) -> &'static str {
        match self {
            Check::Script => "script",
            Check::SelfCheck => "self",
        }
    }
}

/// One option of a choice question.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Choice {
    /// The option's id, a key.
    pub id: String,
    /// What the option says.
    pub text: String,
}

/// One directive, parsed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Question {
    /// The question's id, unique in its unit.
    pub id: String,
    /// Its kind.
    pub kind: Kind,
    /// What it asks.
    pub prompt: String,
    /// A choice's options, in order; empty for any other kind.
    pub options: Vec<Choice>,
    /// An exercise's own time, in minutes. It never counts toward the unit's reading time.
    pub minutes: Option<u32>,
    /// An exercise's checks, in the order written.
    pub checks: Vec<Check>,
    /// An exercise's prediction, which the card asks for before the task.
    pub predict: Option<String>,
    /// The 1-based line of the file read where the directive starts.
    pub line: usize,
}

/// A directive the parser refuses: the unit, the line and what to change.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DirectiveError {
    /// The unit's name.
    pub unit: String,
    /// The 1-based line where the directive starts (or the offending field's line).
    pub line: usize,
    /// What is wrong and what to change, as a sentence.
    pub message: String,
}

impl std::fmt::Display for DirectiveError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "Unit `{}`, line {}: {}",
            self.unit, self.line, self.message
        )
    }
}

impl std::error::Error for DirectiveError {}

/// A directive found in a file, with the line it starts on and its body lines.
struct Raw<'a> {
    line: usize,
    head: &'a str,
    fields: Vec<(usize, &'a str)>,
}

/// Every `<!-- @question … -->` and `<!-- @key … -->` comment in `text`, outside fenced code.
fn raw_directives(text: &str) -> Vec<Raw<'_>> {
    let lines: Vec<&str> = text.split('\n').collect();
    let mut out = Vec::new();
    let mut fence: Option<(char, usize)> = None;
    let mut i = 0;
    while i < lines.len() {
        let line = lines[i];
        if let Some((ch, len)) = fence {
            if let Some((c, l, rest)) = fence_marker(line) {
                if c == ch && l >= len && rest.trim().is_empty() {
                    fence = None;
                }
            }
            i += 1;
            continue;
        }
        if let Some((c, l, _)) = fence_marker(line) {
            fence = Some((c, l));
            i += 1;
            continue;
        }
        let trimmed = line.trim_start();
        let Some(after) = trimmed.strip_prefix("<!--") else {
            i += 1;
            continue;
        };
        let after = after.trim_start();
        if !(after.starts_with("@question") || after.starts_with("@key")) {
            i += 1;
            continue;
        }
        let start = i + 1;
        // The comment runs to the first line holding `-->`.
        let mut body: Vec<(usize, &str)> = Vec::new();
        let head;
        if let Some((h, _)) = after.split_once("-->") {
            head = h.trim_end();
        } else {
            head = after.trim_end();
            i += 1;
            while i < lines.len() {
                let l = lines[i];
                if let Some((before, _)) = l.split_once("-->") {
                    if !before.trim().is_empty() {
                        body.push((i + 1, before.trim_end()));
                    }
                    break;
                }
                body.push((i + 1, l.trim_end_matches('\r')));
                i += 1;
            }
        }
        out.push(Raw {
            line: start,
            head,
            fields: body,
        });
        i += 1;
    }
    out
}

fn fence_marker(line: &str) -> Option<(char, usize, &str)> {
    let indent = line.len() - line.trim_start_matches(' ').len();
    if indent > 3 {
        return None;
    }
    let rest = &line[indent..];
    let ch = rest.chars().next().filter(|c| *c == '`' || *c == '~')?;
    let run = rest.len() - rest.trim_start_matches(ch).len();
    (run >= 3).then(|| (ch, run, &rest[run..]))
}

/// Parse every directive in one unit's text, in order. `unit` names the unit in a refusal.
///
/// ```
/// let qs = ikigai_learn::question::parse(
///     "intro",
///     "# Hi\n<!-- @question id=q1 kind=short\nprompt: Name one technique.\n-->\n",
/// ).unwrap();
/// assert_eq!(qs[0].id, "q1");
/// assert_eq!(qs[0].prompt, "Name one technique.");
/// assert_eq!(qs[0].line, 2);
/// ```
pub fn parse(unit: &str, text: &str) -> std::result::Result<Vec<Question>, DirectiveError> {
    let mut out: Vec<Question> = Vec::new();
    for raw in raw_directives(text) {
        let q = parse_one(unit, &raw)?;
        if let Some(first) = out.iter().find(|o| o.id == q.id) {
            return Err(DirectiveError {
                unit: unit.into(),
                line: q.line,
                message: format!(
                    "the question id `{}` is already used on line {}: give each question in a \
                     unit, and in a page, its own id.",
                    q.id, first.line
                ),
            });
        }
        out.push(q);
    }
    Ok(out)
}

fn parse_one(unit: &str, raw: &Raw<'_>) -> std::result::Result<Question, DirectiveError> {
    let refuse = |line: usize, message: String| DirectiveError {
        unit: unit.into(),
        line,
        message,
    };
    let line = raw.line;
    let head = raw.head;
    if head.starts_with("@key") {
        return Err(refuse(
            line,
            "a `@key` directive puts an answer key in the unit's source, which every renderer \
             reads: remove it and put the key in the unit's file under the course's sealed path."
                .into(),
        ));
    }
    let attrs = head.strip_prefix("@question").unwrap_or("");
    if !attrs.is_empty() && !attrs.starts_with(char::is_whitespace) {
        return Err(refuse(
            line,
            "the directive must start `@question` followed by a space and its attributes: write \
             `<!-- @question id=… kind=… -->`."
                .into(),
        ));
    }
    let (mut id, mut kind, mut minutes, mut checks) = (None, None, None, None);
    for attr in attrs.split_whitespace() {
        let Some((name, value)) = attr.split_once('=') else {
            return Err(refuse(
                line,
                format!("the attribute `{attr}` has no value: write it as `name=value`."),
            ));
        };
        let slot = match name {
            "id" => &mut id,
            "kind" => &mut kind,
            "minutes" => &mut minutes,
            "check" => &mut checks,
            "answer" | "key" => {
                return Err(refuse(
                    line,
                    format!(
                        "the attribute `{name}` puts an answer key in the unit's source: remove \
                         it and put the key in the unit's file under the course's sealed path."
                    ),
                ))
            }
            other => {
                return Err(refuse(
                    line,
                    format!(
                        "the attribute `{other}` is not one a question has: use id, kind, and \
                         for an exercise minutes and check."
                    ),
                ))
            }
        };
        if slot.is_some() {
            return Err(refuse(
                line,
                format!("the attribute `{name}` is given twice: give it once."),
            ));
        }
        *slot = Some(value);
    }
    let id = id.ok_or_else(|| {
        refuse(
            line,
            "the question has no id: add `id=` with a name of letters, digits, dots, hyphens \
             and underscores."
                .into(),
        )
    })?;
    if !crate::course::is_key(id) {
        return Err(refuse(
            line,
            format!(
                "the question id `{id}` is not a key: use letters, digits, dots, hyphens and \
                 underscores, starting with a letter or digit."
            ),
        ));
    }
    let kind = match kind {
        Some("choice") => Kind::Choice,
        Some("short") => Kind::Short,
        Some("exercise") => Kind::Exercise,
        Some(other) => {
            return Err(refuse(
                line,
                format!(
                    "the question `{id}` has kind `{other}`: use `choice`, `short` or `exercise`."
                ),
            ))
        }
        None => {
            return Err(refuse(
                line,
                format!(
                    "the question `{id}` has no kind: add `kind=choice`, `kind=short` or \
                     `kind=exercise`."
                ),
            ))
        }
    };
    if kind != Kind::Exercise && (minutes.is_some() || checks.is_some()) {
        return Err(refuse(
            line,
            format!(
                "the question `{id}` is a {} question, and only an exercise has minutes or a \
                 check: remove them, or make it `kind=exercise`.",
                kind.as_str()
            ),
        ));
    }
    let minutes = match minutes {
        None if kind == Kind::Exercise => {
            return Err(refuse(
                line,
                format!(
                    "the exercise `{id}` does not state its time: add `minutes=` with the whole \
                     minutes it takes."
                ),
            ))
        }
        None => None,
        Some(m) => Some(
            m.parse::<u32>()
                .ok()
                .filter(|n| *n >= 1 && m.bytes().all(|b| b.is_ascii_digit()))
                .ok_or_else(|| {
                    refuse(
                        line,
                        format!(
                            "the exercise `{id}` has minutes `{m}`: use a whole number of \
                             minutes, 1 or more."
                        ),
                    )
                })?,
        ),
    };
    let mut parsed_checks = Vec::new();
    for c in checks.map(|c| c.split(',').collect()).unwrap_or(Vec::new()) {
        let check = match c {
            "script" => Check::Script,
            "self" => Check::SelfCheck,
            "person" => {
                return Err(refuse(
                    line,
                    format!(
                        "the exercise `{id}` asks for a `person` check, which is reserved and not \
                         built yet: use `script` or `self`."
                    ),
                ))
            }
            other => {
                return Err(refuse(
                    line,
                    format!(
                        "the exercise `{id}` has check `{other}`: use `script`, `self` or both, \
                         as `check=script,self`."
                    ),
                ))
            }
        };
        if parsed_checks.contains(&check) {
            return Err(refuse(
                line,
                format!("the exercise `{id}` names the check `{c}` twice: name it once."),
            ));
        }
        parsed_checks.push(check);
    }

    let mut prompt: Option<(usize, String)> = None;
    let mut predict: Option<(usize, String)> = None;
    let mut options: Vec<Choice> = Vec::new();
    // Which field a continuation line extends: 0 prompt, 1 predict, 2 the last option.
    let mut last: Option<u8> = None;
    for (n, text) in &raw.fields {
        if text.trim().is_empty() {
            last = None;
            continue;
        }
        if text.starts_with(char::is_whitespace) {
            let more = text.trim();
            match last {
                Some(0) => push_word(&mut prompt.as_mut().unwrap().1, more),
                Some(1) => push_word(&mut predict.as_mut().unwrap().1, more),
                Some(_) => push_word(&mut options.last_mut().unwrap().text, more),
                None => {
                    return Err(refuse(
                        *n,
                        format!(
                            "in the question `{id}`, this indented line continues no field: \
                             start it with `prompt:`, `option ID:` or `predict:`, or join it to \
                             the line above."
                        ),
                    ))
                }
            }
            continue;
        }
        let Some((name, value)) = text.split_once(':') else {
            return Err(refuse(
                *n,
                format!(
                    "in the question `{id}`, the line `{}` is not a field: write `prompt: …`, \
                     `option ID: …` or `predict: …`.",
                    text.trim()
                ),
            ));
        };
        let (name, value) = (name.trim(), value.trim().to_string());
        if value.is_empty() {
            return Err(refuse(
                *n,
                format!("in the question `{id}`, the field `{name}` is empty: say what it shows."),
            ));
        }
        let mut words = name.split_whitespace();
        match (words.next(), words.next(), words.next()) {
            (Some("prompt"), None, _) => {
                if prompt.is_some() {
                    return Err(refuse(
                        *n,
                        format!("the question `{id}` has two prompts: give it one."),
                    ));
                }
                prompt = Some((*n, value));
                last = Some(0);
            }
            (Some("predict"), None, _) => {
                if kind != Kind::Exercise {
                    return Err(refuse(
                        *n,
                        format!(
                            "the question `{id}` is a {} question, and only an exercise asks \
                             for a prediction: remove it, or make it `kind=exercise`.",
                            kind.as_str()
                        ),
                    ));
                }
                if predict.is_some() {
                    return Err(refuse(
                        *n,
                        format!("the exercise `{id}` asks for two predictions: ask for one."),
                    ));
                }
                predict = Some((*n, value));
                last = Some(1);
            }
            (Some("option"), Some(o), None) => {
                if kind != Kind::Choice {
                    return Err(refuse(
                        *n,
                        format!(
                            "the question `{id}` is a {} question, and only a choice has options: \
                             remove them, or make it `kind=choice`.",
                            kind.as_str()
                        ),
                    ));
                }
                if !crate::course::is_key(o) {
                    return Err(refuse(
                        *n,
                        format!(
                            "in the question `{id}`, the option id `{o}` is not a key: use \
                             letters, digits, dots, hyphens and underscores."
                        ),
                    ));
                }
                if options.iter().any(|c| c.id == o) {
                    return Err(refuse(
                        *n,
                        format!("the question `{id}` has two options `{o}`: give each its own id."),
                    ));
                }
                options.push(Choice {
                    id: o.into(),
                    text: value,
                });
                last = Some(2);
            }
            (Some("answer" | "key" | "correct" | "solution"), ..) => {
                return Err(refuse(
                    *n,
                    format!(
                        "the question `{id}` has a `{name}` field, which puts its key in the \
                         unit's source: remove it and put the key in the unit's file under the \
                         course's sealed path."
                    ),
                ))
            }
            _ => {
                return Err(refuse(
                    *n,
                    format!(
                        "in the question `{id}`, `{name}` is not a field: use `prompt`, \
                         `option ID` or `predict`."
                    ),
                ))
            }
        }
    }
    let Some((_, prompt)) = prompt else {
        return Err(refuse(
            line,
            format!("the question `{id}` has no prompt: add a `prompt:` line saying what it asks."),
        ));
    };
    if kind == Kind::Choice && options.len() < 2 {
        return Err(refuse(
            line,
            format!(
                "the choice question `{id}` has {} option{}: give it two or more `option ID:` \
                 lines.",
                options.len(),
                if options.len() == 1 { "" } else { "s" }
            ),
        ));
    }
    Ok(Question {
        id: id.into(),
        kind,
        prompt,
        options,
        minutes,
        checks: parsed_checks,
        predict: predict.map(|(_, p)| p),
        line,
    })
}

fn push_word(into: &mut String, more: &str) {
    into.push(' ');
    into.push_str(more);
}

impl Question {
    /// The card a renderer shows: its kind, any prediction (before the task), the prompt and
    /// the options. Never a key, never an expected answer. `text` is the card as plain text,
    /// one line per part, in reading order. The README's card contract and
    /// `docs/card-vectors.json` pin it.
    pub fn card(&self) -> Value {
        let label = match (self.kind, self.minutes) {
            (Kind::Exercise, Some(1)) => "Exercise, about 1 minute".to_string(),
            (Kind::Exercise, Some(m)) => format!("Exercise, about {m} minutes"),
            (Kind::Choice, _) => "Question: choose one".into(),
            _ => "Question: write a short answer".into(),
        };
        let mut lines = vec![label.clone()];
        if let Some(p) = &self.predict {
            lines.push(format!("First, predict: {p}"));
        }
        lines.push(self.prompt.clone());
        for o in &self.options {
            lines.push(format!("{}. {}", o.id, o.text));
        }
        json!({
            "kind": self.kind.as_str(),
            "label": label,
            "predict": self.predict,
            "prompt": self.prompt,
            "options": self.options.iter().map(|o| json!({"id": o.id, "text": o.text})).collect::<Vec<_>>(),
            "minutes": self.minutes,
            "text": lines.join("\n"),
        })
    }
}

/// Where a directive sits in the built unit.
pub(crate) enum Place {
    /// A deck: the slide number, and that slide's source file and number in it.
    Slide(usize, Option<String>, Option<usize>),
    /// A chapter: the anchor of the section heading above it, if any, and the chapter file.
    Section(Option<String>, Option<String>),
}

/// The slide a line of `assembled.md` is on, as [`crate::course::slides`] splits it.
pub(crate) fn slide_of_line(assembled: &str, line: usize) -> usize {
    let mut fence: Option<(char, usize)> = None;
    let mut slide = 1;
    for (i, l) in assembled.split('\n').enumerate() {
        if i + 1 >= line {
            break;
        }
        match fence {
            None => {
                if let Some((c, n, _)) = fence_marker(l) {
                    fence = Some((c, n));
                } else if l.trim() == "---" {
                    slide += 1;
                }
            }
            Some((ch, len)) => {
                if let Some((c, n, rest)) = fence_marker(l) {
                    if c == ch && n >= len && rest.trim().is_empty() {
                        fence = None;
                    }
                }
            }
        }
    }
    slide
}

/// The anchor of the last `<hN id="…">` before `line` of a chapter page.
pub(crate) fn section_of_line(page: &str, line: usize) -> Option<String> {
    let mut anchor = None;
    for (i, l) in page.split('\n').enumerate() {
        if i + 1 >= line {
            break;
        }
        let mut rest = l;
        while let Some(at) = rest.find("<h") {
            rest = &rest[at + 2..];
            let level = rest.chars().next();
            if !level.is_some_and(|c| ('1'..='6').contains(&c)) {
                continue;
            }
            let tag = rest.split('>').next().unwrap_or("");
            if let Some(id) = tag.split("id=\"").nth(1).and_then(|s| s.split('"').next()) {
                anchor = Some(id.to_string());
            }
        }
    }
    anchor
}

/// The body of a chapter page that holds the unit: its `<main>`, which the builder cuts to
/// the unit's range. Lines are counted from the start of the page.
pub(crate) fn main_of_page(page: &str) -> (usize, &str) {
    let start = page.find("<main").unwrap_or(0);
    let end = page[start..]
        .find("</main>")
        .map(|e| start + e)
        .unwrap_or(page.len());
    let offset = page[..start].matches('\n').count();
    (offset, &page[start..end])
}

pub(crate) fn question_iri(u: &str, r: &str, q: &str) -> String {
    format!("urn:iki:learn:question:unit:name:{u}:release:id:{r}:id:{q}")
}

/// The JSON a question resource answers.
pub(crate) fn resource(u: &str, r: &str, q: &Question, place: Place) -> Value {
    let unit = format!("urn:iki:learn:unit:name:{u}:release:id:{r}");
    let provenance = match place {
        Place::Slide(n, file, source_slide) => json!({
            "file": file,
            "slide": format!("urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}"),
            "sourceSlide": source_slide,
        }),
        Place::Section(anchor, file) => json!({
            "file": file,
            "section": anchor.map(|a| format!(
                "urn:iki:learn:section:unit:name:{u}:release:id:{r}:anchor:name:{a}"
            )),
        }),
    };
    let mut body = json!({
        "@id": question_iri(u, r, &q.id),
        "unit": unit,
        "id": q.id,
        "kind": q.kind.as_str(),
        "prompt": q.prompt,
        "options": q.options.iter().map(|o| json!({"id": o.id, "text": o.text})).collect::<Vec<_>>(),
        "provenance": provenance,
        "card": q.card(),
        "key": {
            "sealed": true,
            "capabilityTemplate": "urn:cap:learn:key:read:course:id:{c}",
        },
    });
    if q.kind == Kind::Exercise {
        body["minutes"] = json!(q.minutes);
        body["countsTowardUnitTime"] = json!(false);
        body["predict"] = json!(q.predict);
        body["checks"] = json!(q.checks.iter().map(|c| c.as_str()).collect::<Vec<_>>());
        if q.checks.contains(&Check::SelfCheck) {
            // The declaration only: a later item opens one key to one learner after they
            // hand in. Nothing here opens it.
            body["key"]["selfCheckOpens"] = json!("after-hand-in");
        }
    }
    body
}

/// Every question of unit `u` at release `r`, with where each sits, read through the kernel.
pub(crate) async fn lift(
    inv: &Invocation<'_>,
    store: &str,
    u: &str,
    r: &str,
    kind: crate::course::SourceKind,
    page: Option<&str>,
    chapter: Option<&str>,
) -> Result<Vec<(Question, Place)>> {
    use crate::course::{read, SourceKind};
    let refused =
        |e: DirectiveError| Error::Endpoint(format!("the release has a malformed question: {e}"));
    match kind {
        SourceKind::LecternDeck => {
            let assembled = read(inv, store, &format!("{r}/unit/{u}/assembled.md")).await?;
            let slides = crate::course::slides(&assembled);
            Ok(parse(u, &assembled)
                .map_err(refused)?
                .into_iter()
                .map(|q| {
                    let n = slide_of_line(&assembled, q.line);
                    let s = slides.get(n - 1);
                    let place = Place::Slide(
                        n,
                        s.and_then(|s| s.source.clone()),
                        s.and_then(|s| s.source_slide),
                    );
                    (q, place)
                })
                .collect())
        }
        SourceKind::MdbookChapter => {
            let page_path = page.ok_or_else(|| {
                Error::Endpoint("the release's unit.toml names no usable page".into())
            })?;
            let html = read(inv, store, &format!("{r}/unit/{u}/{page_path}")).await?;
            let (offset, main) = main_of_page(&html);
            Ok(parse(u, main)
                .map_err(refused)?
                .into_iter()
                .map(|mut q| {
                    q.line += offset;
                    let anchor = section_of_line(&html, q.line);
                    (q, Place::Section(anchor, chapter.map(str::to_string)))
                })
                .collect())
        }
    }
}

pub(crate) async fn question(inv: &Invocation<'_>, store: &str) -> Result<Representation> {
    use crate::course::{json_repr, key, unit_kind};
    let (u, r, q) = (key(inv, "u")?, key(inv, "r")?, key(inv, "q")?);
    let (kind, file) = unit_kind(inv, store, u, r).await?;
    let page = file
        .page
        .as_deref()
        .filter(|p| p.split('/').all(crate::course::is_key));
    let all = lift(inv, store, u, r, kind, page, file.chapter.as_deref()).await?;
    let ids: Vec<String> = all.iter().map(|(q, _)| format!("`{}`", q.id)).collect();
    let Some((found, place)) = all.into_iter().find(|(x, _)| x.id == q) else {
        return Err(Error::NotFound(if ids.is_empty() {
            format!("unit `{u}` at release `{r}` has no questions")
        } else {
            format!(
                "unit `{u}` at release `{r}` has no question `{q}`: its questions are {}",
                ids.join(", ")
            )
        }));
    };
    Ok(json_repr(resource(u, r, &found, place)))
}
