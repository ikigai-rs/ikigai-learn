//! An mdBook preprocessor that shows each question directive as a card.
//!
//! mdBook runs it before rendering: it reads `[context, book]` as JSON on standard input and
//! writes the book back on standard output, and answers `supports <renderer>` by its exit
//! status. Each chapter's directives are read by `ikigai_learn::question::parse`, the
//! library's own parser, and each card is `Question::card()`, the README's card contract.
//!
//! **The directive stays.** The card is added after the directive's closing `-->`, never in
//! its place: the release builder and the lift read the directive from the built page, so a
//! chapter built with the card declares the same questions as one built without it.
//!
//! **A card's text is plain text.** Every part of it is escaped for HTML, and the characters
//! Markdown reads (`*`, `_`, a backtick, `|`, `\`, `[`, `]`, `~`, `#`, `!`) are written as
//! character references too, so a prompt shows exactly the characters its author wrote. The
//! card is one HTML block with no blank line in it, which CommonMark passes through whole.
//!
//! **Markup**: a `<section>` region labeled (`aria-label`) by the card's label, the
//! prediction and prompt as paragraphs, a choice's options as a real `<ol>` list, no inputs
//! and no script. Colors are mdBook's own theme variables (`--fg` on `--quote-bg`, with a
//! `--quote-border` edge), so each of mdBook's themes colors it.
//!
//! A directive in a fenced example gives no card. A malformed directive stops the build with
//! the contract's sentence, the chapter's file and the line.
#![forbid(unsafe_code)]

use ikigai_learn::question::{self, DirectiveError, Question};
use serde_json::Value;

/// The renderers a card is written for: it is HTML.
pub fn supports(renderer: &str) -> bool {
    renderer == "html"
}

/// A directive the preprocessor refuses, with the chapter file it is in.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Refusal {
    /// The chapter's source file, relative to the book's `src`, or its name.
    pub file: String,
    /// The parser's refusal: the line and the contract's sentence.
    pub error: DirectiveError,
}

impl std::fmt::Display for Refusal {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "{}, line {}: {}",
            self.file, self.error.line, self.error.message
        )
    }
}

impl std::error::Error for Refusal {}

/// Escape a card's plain text for HTML, and for Markdown where it is read as Markdown.
pub fn escape(text: &str) -> String {
    let mut out = String::with_capacity(text.len());
    let mut buf = [0u8; 4];
    for c in text.chars() {
        match c {
            '*' | '_' | '`' | '|' | '\\' | '[' | ']' | '~' | '#' | '!' | '\'' => {
                out.push_str(&format!("&#{};", c as u32))
            }
            // A line break would end the HTML block: keep it as a reference.
            '\n' => out.push_str("&#10;"),
            '\r' => out.push_str("&#13;"),
            c => out.push_str(&htmlescape::encode_minimal(c.encode_utf8(&mut buf))),
        }
    }
    out
}

/// The card's HTML: one block, no blank line, no input and no script.
pub fn card_html(q: &Question) -> String {
    let card = q.card();
    let text = |k: &str| card[k].as_str().unwrap_or_default().to_string();
    let label = escape(&text("label"));
    // The label is an attribute and never an id: mdBook's print page holds every chapter, and
    // a question's id is its own only within one.
    let mut html = format!(
        "<section class=\"ikigai-card\" aria-label=\"{label}\" style=\"color: var(--fg); \
         background-color: var(--quote-bg); border-inline-start: 4px solid var(--quote-border); \
         padding: 0.5em 1em; margin: 1em 0;\">\n\
         <p class=\"ikigai-card-label\"><strong>{label}</strong></p>\n"
    );
    if let Some(p) = card["predict"].as_str() {
        html.push_str(&format!(
            "<p class=\"ikigai-card-predict\">First, predict: {}</p>\n",
            escape(p)
        ));
    }
    html.push_str(&format!(
        "<p class=\"ikigai-card-prompt\">{}</p>\n",
        escape(&text("prompt"))
    ));
    let options = card["options"].as_array().cloned().unwrap_or_default();
    if !options.is_empty() {
        // `role="list"` keeps the list a list where `list-style: none` would drop it.
        html.push_str(
            "<ol class=\"ikigai-card-options\" role=\"list\" style=\"list-style: none; \
             padding-left: 0;\">\n",
        );
        for o in &options {
            html.push_str(&format!(
                "<li>{}. {}</li>\n",
                escape(o["id"].as_str().unwrap_or_default()),
                escape(o["text"].as_str().unwrap_or_default())
            ));
        }
        html.push_str("</ol>\n");
    }
    html.push_str("</section>\n");
    html
}

/// One chapter's Markdown with a card after each directive. `file` names it in a refusal.
pub fn render(file: &str, content: &str) -> Result<String, Refusal> {
    let questions = question::parse(file, content).map_err(|error| Refusal {
        file: file.to_string(),
        error,
    })?;
    if questions.is_empty() {
        return Ok(content.to_string());
    }
    let lines: Vec<&str> = content.split_inclusive('\n').collect();
    // The line (0-based) each card follows: the first line from the directive's start that
    // holds `-->`, which is where the parser closed it.
    let mut after: Vec<(usize, &Question)> = Vec::new();
    for q in &questions {
        let end = (q.line.saturating_sub(1)..lines.len())
            .find(|&i| lines[i].contains("-->"))
            .unwrap_or(lines.len().saturating_sub(1));
        after.push((end, q));
    }
    let mut out = String::with_capacity(content.len() + 512 * questions.len());
    let mut next = after.iter().peekable();
    for (i, line) in lines.iter().enumerate() {
        out.push_str(line);
        while let Some((_, q)) = next.next_if(|(end, _)| *end == i) {
            if !out.ends_with('\n') {
                out.push('\n');
            }
            out.push('\n');
            out.push_str(&card_html(q));
            out.push('\n');
        }
    }
    Ok(out)
}

/// Add the cards to every chapter of mdBook's book JSON, in place.
pub fn render_book(book: &mut Value) -> Result<(), Refusal> {
    match book {
        Value::Object(map) => {
            if let Some(Value::Object(ch)) = map.get_mut("Chapter") {
                let file = ["source_path", "path", "name"]
                    .iter()
                    .find_map(|k| ch.get(*k).and_then(Value::as_str))
                    .unwrap_or("chapter")
                    .to_string();
                if let Some(Value::String(content)) = ch.get_mut("content") {
                    *content = render(&file, content)?;
                }
                if let Some(sub) = ch.get_mut("sub_items") {
                    render_book(sub)?;
                }
                return Ok(());
            }
            for v in map.values_mut() {
                render_book(v)?;
            }
        }
        Value::Array(items) => {
            for v in items {
                render_book(v)?;
            }
        }
        _ => {}
    }
    Ok(())
}

/// The preprocessor's run: mdBook's `[context, book]` in, the book out.
pub fn run(input: &str) -> Result<String, String> {
    let value: Value = serde_json::from_str(input)
        .map_err(|e| format!("mdBook's input is not the expected JSON: {e}."))?;
    let Value::Array(mut pair) = value else {
        return Err("mdBook's input is not a [context, book] pair.".into());
    };
    if pair.len() != 2 {
        return Err("mdBook's input is not a [context, book] pair.".into());
    }
    let mut book = pair.pop().unwrap_or(Value::Null);
    render_book(&mut book).map_err(|r| r.to_string())?;
    serde_json::to_string(&book).map_err(|e| format!("the book could not be written: {e}."))
}
