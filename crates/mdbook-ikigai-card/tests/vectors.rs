//! Every vector in `docs/card-vectors.json`, through the preprocessor: the directive is kept,
//! the card after it shows the contract's text, escaped, and a refusal is the contract's
//! sentence with the file and line.
use mdbook_ikigai_card::{card_html, escape, render, run, supports};
use serde_json::{json, Value};

fn vectors() -> Vec<Value> {
    let text = include_str!("../../../docs/card-vectors.json");
    serde_json::from_str(text).expect("the card vectors are JSON")
}

/// The text a reader meets in a card: each element's text on its own line, tags removed and
/// character references read.
fn shown(html: &str) -> String {
    let mut lines = Vec::new();
    for line in html.lines() {
        let mut text = String::new();
        let mut in_tag = false;
        for c in line.chars() {
            match c {
                '<' => in_tag = true,
                '>' => in_tag = false,
                c if !in_tag => text.push(c),
                _ => {}
            }
        }
        if !text.is_empty() {
            lines.push(htmlescape::decode_html(&text).expect("the card's references decode"));
        }
    }
    lines.join("\n")
}

fn card_of(out: &str) -> &str {
    let start = out.find("<section").expect("a card");
    let end = out.find("</section>").expect("a closed card") + "</section>".len();
    &out[start..end]
}

#[test]
fn every_card_vector_is_a_card_after_its_directive() {
    let vs = vectors();
    assert!(vs.len() >= 13, "the vectors are all read");
    for v in vs {
        let name = v["name"].as_str().unwrap();
        let directive = v["directive"].as_str().unwrap();
        let source = format!("# A page\n\n{directive}\n\nAfter the question.\n");
        match (&v["card"], v.get("refusal")) {
            (Value::Object(card), _) => {
                let out = render("u", &source).unwrap_or_else(|e| panic!("{name}: {e}"));
                // The directive stays, word for word, and the card follows it.
                let at = out
                    .find(directive)
                    .unwrap_or_else(|| panic!("{name}: directive kept"));
                let html = card_of(&out);
                assert!(
                    out.find("<section").unwrap() > at + directive.len() - 1,
                    "{name}"
                );
                assert_eq!(
                    shown(html),
                    card["text"].as_str().unwrap(),
                    "{name}: the card shows the contract's text"
                );
                let label = escape(card["label"].as_str().unwrap());
                assert!(html.contains(&format!("aria-label=\"{label}\"")), "{name}");
                assert!(
                    !html.contains(" id="),
                    "{name}: no id to repeat on a print page"
                );
                assert!(
                    !html.contains("<input") && !html.contains("<script"),
                    "{name}"
                );
                assert!(
                    !html.contains("\n\n"),
                    "{name}: one HTML block, no blank line"
                );
                let options = card["options"].as_array().unwrap();
                assert_eq!(html.matches("<li>").count(), options.len(), "{name}");
                assert_eq!(html.contains("<ol"), !options.is_empty(), "{name}");
                // Never the raw characters Markdown or HTML would read.
                let prompt = card["prompt"].as_str().unwrap();
                assert!(html.contains(&escape(prompt)), "{name}");
                // The lift reads the same question from the page with the card.
                let with = ikigai_learn::question::parse_page("u", &out).unwrap();
                let without = ikigai_learn::question::parse_page("u", &source).unwrap();
                assert_eq!(with, without, "{name}");
            }
            (Value::Null, None) => {
                let out = render("u", &source).unwrap();
                assert_eq!(out, source, "{name}: no card, and the page unchanged");
            }
            (_, Some(refusal)) => {
                let err = render("u", &source).expect_err(name);
                // The vectors' directive starts on line 1; here on line 3.
                let expected = refusal.as_str().unwrap();
                let (head, message) = expected.split_once(": ").unwrap();
                let line: usize = head.rsplit(' ').next().unwrap().parse().unwrap();
                assert_eq!(err.error.line, line + 2, "{name}");
                assert_eq!(err.error.message, message, "{name}");
                assert_eq!(
                    err.to_string(),
                    format!("u, line {}: {message}", line + 2),
                    "{name}: the contract's sentence, the file and the line"
                );
            }
            other => panic!("{name}: an unexpected vector {other:?}"),
        }
    }
}

#[test]
fn markdown_and_html_characters_come_out_as_written() {
    let source = "<!-- @question id=m kind=choice\nprompt: Is <b>x</b> *a* _b_ `c` | d \\ [e](f) ~g~ #h !i & 'j'?\noption a: <i>yes</i> **no**\noption b: `tick` | pipe\n-->\n";
    let out = render("m.md", source).unwrap();
    let html = card_of(&out);
    for raw in [
        "<b>", "<i>", "*", "_b", "`", "|", "\\", "[e]", "~", "#h", "!i", "'j'",
    ] {
        assert!(!html.contains(raw), "{raw:?} is escaped in {html}");
    }
    assert_eq!(
        shown(html),
        "Question: choose one\nIs <b>x</b> *a* _b_ `c` | d \\ [e](f) ~g~ #h !i & 'j'?\na. <i>yes</i> **no**\nb. `tick` | pipe"
    );
    assert_eq!(
        escape("a\n\nb"),
        "a&#10;&#10;b",
        "a blank line never ends the block"
    );
}

#[test]
fn a_fenced_example_gives_no_card() {
    let source = "Before.\n\n```markdown\n<!-- @question id=ex kind=short\nprompt: An example.\n-->\n```\n\nAfter.\n";
    assert_eq!(render("f.md", source).unwrap(), source);
}

#[test]
fn a_card_per_question_in_order_and_one_line_directives() {
    let q =
        ikigai_learn::question::parse("u", "<!-- @question id=one kind=short\nprompt: One?\n-->\n")
            .unwrap();
    let source = "<!-- @question id=one kind=short\nprompt: One?\n-->\ntext\n<!-- @question id=two kind=short prompt -->\n";
    // The second is malformed (no prompt): the whole chapter is refused.
    assert!(render("u", source).is_err());
    let source = "<!-- @question id=one kind=short\nprompt: One?\n-->\ntext\n<!-- @question id=two kind=short\nprompt: Two?\n-->";
    let out = render("u", source).unwrap();
    assert_eq!(out.matches("<section").count(), 2);
    assert!(out.find("One?</p>").unwrap() < out.find("text\n").unwrap());
    assert!(out.starts_with(&format!(
        "<!-- @question id=one kind=short\nprompt: One?\n-->\n\n{}",
        card_html(&q[0])
    )));
}

#[test]
fn the_protocol_walks_every_chapter_and_names_the_file_in_a_refusal() {
    let chapter = |path: &str, content: &str, sub: Value| {
        json!({"Chapter": {"name": "c", "content": content, "number": null, "sub_items": sub,
            "path": path, "source_path": path, "parent_names": []}})
    };
    let good = "<!-- @question id=q kind=short\nprompt: Why?\n-->\n";
    let book = json!({"items": [chapter("a.md", "# A\n", json!([chapter("b.md", good, json!([]))])), "Separator"]});
    let input =
        json!([{"root": ".", "config": {}, "renderer": "html", "mdbook_version": "0.5.4"}, book]);
    let out: Value = serde_json::from_str(&run(&input.to_string()).unwrap()).unwrap();
    let b = out["items"][0]["Chapter"]["sub_items"][0]["Chapter"]["content"]
        .as_str()
        .unwrap();
    assert!(b.starts_with(good) && b.contains("<section"));
    assert_eq!(out["items"][0]["Chapter"]["content"], "# A\n");
    let bad = json!([{}, {"items": [chapter("x/bad.md", "text\n<!-- @question id=q kind=short\n-->\n", json!([]))]}]);
    let err = run(&bad.to_string()).unwrap_err();
    assert!(err.starts_with("x/bad.md, line 2: "), "{err}");
    assert!(supports("html") && !supports("markdown"));
}
