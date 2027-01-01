//! The sample course's chapter, built by mdBook with the preprocessor and without it.
//!
//! These tests run mdBook (`$MDBOOK`, or `mdbook` on the path; the builder pins 0.5.4). With
//! `MDBOOK` set, as hosted CI sets it, an mdBook that does not run fails them. With neither,
//! each test says so on standard error and passes without checking.
use std::path::{Path, PathBuf};
use std::process::Command;

const BIN: &str = env!("CARGO_BIN_EXE_mdbook-ikigai-card");

fn mdbook() -> Option<String> {
    let asked = std::env::var("MDBOOK").ok();
    let exe = asked.clone().unwrap_or_else(|| "mdbook".into());
    match Command::new(&exe).arg("--version").output() {
        Ok(o) if o.status.success() => Some(exe),
        _ => {
            assert!(asked.is_none(), "MDBOOK is {exe:?}, which does not run");
            eprintln!("SKIPPED: no mdBook runs here (set MDBOOK); this test checked nothing");
            None
        }
    }
}

fn copy(from: &Path, to: &Path) {
    std::fs::create_dir_all(to).unwrap();
    for entry in std::fs::read_dir(from).unwrap() {
        let entry = entry.unwrap();
        let target = to.join(entry.file_name());
        if entry.file_type().unwrap().is_dir() {
            copy(&entry.path(), &target);
        } else {
            std::fs::copy(entry.path(), target).unwrap();
        }
    }
}

/// A fresh copy of the sample book under the target directory, with the preprocessor turned
/// on when `card` is set.
fn sample_book(name: &str, card: bool) -> PathBuf {
    let root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let dir = root
        .join("../../target/mdbook-ikigai-card-tests")
        .join(name);
    let _ = std::fs::remove_dir_all(&dir);
    copy(&root.join("../../sample/course/books/learning"), &dir);
    if card {
        let toml = dir.join("book.toml");
        let mut text = std::fs::read_to_string(&toml).unwrap();
        text.push_str(&format!(
            "\n[preprocessor.ikigai-card]\ncommand = {:?}\n",
            BIN
        ));
        std::fs::write(toml, text).unwrap();
    }
    dir
}

fn build(exe: &str, dir: &Path) -> std::process::Output {
    Command::new(exe).arg("build").arg(dir).output().unwrap()
}

fn page(dir: &Path) -> String {
    std::fs::read_to_string(dir.join("book/practice/retrieval.html")).unwrap()
}

/// The questions the lift reads from a built page's `<main>`, without their lines (a card
/// above a directive moves its line).
fn lifted(page: &str) -> Vec<(String, serde_json::Value)> {
    let start = page.find("<main").unwrap();
    let end = page.find("</main>").unwrap();
    ikigai_learn::question::parse_page("retrieval", &page[start..end])
        .unwrap()
        .iter()
        .map(|q| (q.id.clone(), q.card()))
        .collect()
}

#[test]
fn the_lift_reads_the_same_questions_with_the_card_and_without() {
    let Some(exe) = mdbook() else { return };
    let plain = sample_book("plain", false);
    let carded = sample_book("card", true);
    assert!(build(&exe, &plain).status.success());
    let out = build(&exe, &carded);
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let (plain, carded) = (page(&plain), page(&carded));
    assert!(
        !plain.contains("ikigai-card"),
        "without the preprocessor, no card"
    );
    assert_eq!(carded.matches("<section class=\"ikigai-card\"").count(), 2);
    assert!(carded.contains("Exercise, about 5 minutes"));
    assert!(carded.contains("Question: write a short answer"));
    let (a, b) = (lifted(&plain), lifted(&carded));
    assert_eq!(a.len(), 2);
    assert_eq!(a, b, "the lift reads the same questions");
}

#[test]
fn mdbook_test_passes_on_the_chapter_with_a_card() {
    let Some(exe) = mdbook() else { return };
    let dir = sample_book("test", true);
    let out = Command::new(&exe).arg("test").arg(&dir).output().unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
}

#[test]
fn markdown_in_a_prompt_is_shown_as_written_by_mdbook() {
    let Some(exe) = mdbook() else { return };
    let dir = sample_book("escape", true);
    let chapter = dir.join("src/practice/retrieval.md");
    let mut text = std::fs::read_to_string(&chapter).unwrap();
    text.push_str(
        "\n<!-- @question id=marks kind=choice\nprompt: Is <b>this</b> *bold* or _not_ `code` | a pipe?\noption a: **Yes**\noption b: No\n-->\n\nAfter.\n",
    );
    std::fs::write(&chapter, text).unwrap();
    let out = build(&exe, &dir);
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let page = page(&dir);
    let card = &page[page.rfind("<section class=\"ikigai-card\"").unwrap()..];
    let card = &card[..card.find("</section>").unwrap()];
    assert!(!card.contains("<b>") && !card.contains("<em>") && !card.contains("<code>"));
    assert!(!card.contains("<strong>Yes"), "{card}");
    // mdBook writes the characters back as HTML text, where none of them is markup.
    assert!(
        card.contains("Is &lt;b&gt;this&lt;/b&gt; *bold* or _not_ `code` | a pipe?</p>"),
        "{card}"
    );
    assert!(card.contains("<li>a. **Yes**</li>"), "{card}");
    assert!(
        page.contains("<p>After.</p>"),
        "the page after the card is Markdown again"
    );
}

#[test]
fn a_malformed_directive_stops_the_build_with_the_file_and_line() {
    let Some(exe) = mdbook() else { return };
    let dir = sample_book("malformed", true);
    let chapter = dir.join("src/practice/sleep.md");
    let text = std::fs::read_to_string(&chapter).unwrap();
    // A blank line, the directive, its prompt, then the `answer` field.
    let line = text.lines().count() + 4;
    std::fs::write(
        &chapter,
        format!("{text}\n<!-- @question id=bad kind=short\nprompt: Why?\nanswer: because\n-->\n"),
    )
    .unwrap();
    let out = build(&exe, &dir);
    assert!(!out.status.success());
    let err = String::from_utf8_lossy(&out.stderr);
    assert!(
        err.contains(&format!(
            "practice/sleep.md, line {line}: the question `bad` has the field `answer`"
        )),
        "{err}"
    );
}
