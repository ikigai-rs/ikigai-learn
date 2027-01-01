"""The builder's refusals, pinned word for word.

Run it with the Python of the environment tools/install_lectern.sh made, and LECTERN_COMMIT
set to the commit installed there:

    LECTERN_COMMIT=<commit> VENV/bin/python tools/test_build_release.py
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent / "sample" / "course"
PIN = os.environ["LECTERN_COMMIT"]


def refusal(edit, env=None):
    with tempfile.TemporaryDirectory() as tmp:
        course = Path(tmp) / "course"
        shutil.copytree(SAMPLE, course)
        edit(course)
        run = subprocess.run(
            [sys.executable, str(HERE / "build_release.py"), str(course), "v1", str(Path(tmp) / "out")],
            capture_output=True, text=True, env=dict(os.environ, **(env or {})),
        )
        assert run.returncode == 2, run
        assert "Traceback" not in run.stderr, run.stderr
        assert not (Path(tmp) / "out").exists(), "a refused release writes nothing"
        return run.stderr.strip()


def same(_course):
    pass


def asset_base(url):
    # At the top of deck.toml: after the [reveal] table the key would land inside it.
    def edit(course):
        deck = course / "units" / "intro" / "deck.toml"
        deck.write_text(f'asset_base = "{url}"\n' + deck.read_text())
    return edit


def cdn_assets(course):
    deck = course / "units" / "recall" / "deck.toml"
    deck.write_text(deck.read_text().replace('assets = "vendored"', 'assets = "cdn"'))


def no_reveal_table(course):
    deck = course / "units" / "recall" / "deck.toml"
    deck.write_text(deck.read_text().replace('\n[reveal]\nassets = "vendored"\n', ""))


def unknown_kind(course):
    manifest = course / "course.toml"
    manifest.write_text(manifest.read_text().replace(
        '[unit.recall]\nkind = "lectern-deck"', '[unit.recall]\nkind = "slides-pptx"'))


def no_deck(course):
    (course / "units" / "recall" / "deck.toml").unlink()


def bad_format(course):
    manifest = course / "course.toml"
    manifest.write_text(manifest.read_text().replace("urn:iki:learn:manifest:v1", "urn:example:unknown"))


def bad_toml(course):
    (course / "units" / "intro" / "deck.toml").write_text('title = "unclosed\n')


checks = [
    (asset_base(url), None,
     f"build_release: The unit 'intro' sets asset_base to the URL '{url}', "
     "and a release must be self-contained: set asset_base to a local directory, or remove it.")
    for url in ("https://cdn.example/assets", "//cdn.example/assets", "data:text/css,a",
                "ftp://files.example/assets", "file:///srv/assets", "HTTPS://CDN.EXAMPLE/a",
                "git+ssh://git.example/assets")
] + [
    (edit, None,
     f"build_release: The unit 'recall' loads reveal.js from a CDN (its [reveal] assets is "
     "'cdn'), and a release must be self-contained: set assets = \"vendored\" under [reveal] "
     "in its deck.toml.")
    for edit in (cdn_assets, no_reveal_table)
] + [
    (bad_format, None,
     'build_release: The course manifest must say format = "urn:iki:learn:manifest:v1": add that line.'),
    (unknown_kind, None,
     "build_release: The unit 'recall' has source kind 'slides-pptx', which this builder does "
     'not know: set kind = "lectern-deck" or kind = "mdbook-chapter".'),
    (no_deck, None,
     "build_release: The unit 'recall' has no deck.toml in units/recall: add the deck's deck.toml "
     "there, or set the unit's path in course.toml to the directory that holds it."),
    (same, {"LECTERN_COMMIT": ""},
     "build_release: LECTERN_COMMIT is not set to a full 40-character commit: set it to the "
     "Lectern commit tools/install_lectern.sh installed."),
    (same, {"LECTERN_COMMIT": "0" * 40},
     f"build_release: The installed Lectern is commit {PIN}, not LECTERN_COMMIT {'0' * 40}: "
     "reinstall Lectern at LECTERN_COMMIT with tools/install_lectern.sh, or set LECTERN_COMMIT "
     "to the installed commit."),
]
def edit_manifest(old, new):
    def edit(course):
        manifest = course / "course.toml"
        text = manifest.read_text()
        assert old in text, old
        manifest.write_text(text.replace(old, new))
    return edit


def without_review(course):
    """The sample course without its unit of two ranges, whose first holds the end of
    practice/retrieval.md."""
    manifest = course / "course.toml"
    text = manifest.read_text()
    assert '"spacing", "review"]' in text
    text = text.replace('"spacing", "review"]', '"spacing"]')
    manifest.write_text(text[:text.index("\n# Two ranges from two chapters")] + "\n")


def edit_book(name, old, new):
    def edit(course):
        path = course / "books" / "learning" / name
        text = path.read_text()
        assert old in text, old
        path.write_text(text.replace(old, new))
    return edit


def deck_theme(course):
    deck = course / "units" / "intro" / "deck.toml"
    deck.write_text('theme = "signal"\n' + deck.read_text())


def no_book_toml(course):
    (course / "books" / "learning" / "book.toml").unlink()


def fake_mdbook(tmp):
    path = Path(tmp) / "mdbook"
    path.write_text("#!/bin/sh\necho 'mdbook v0.4.40'\n")
    path.chmod(0o755)
    return str(path)


def append_chapter(text):
    def edit(course):
        path = course / "books" / "learning" / "src" / "practice" / "retrieval.md"
        path.write_text(path.read_text() + text)
    return edit


def nested_include_leaves(course):
    # An included file's own include is followed, and checked, too.
    (course / "books" / "inner.md").write_text("{{#include ../../x.txt}}\n")
    append_chapter("\n{{#include ../../../inner.md}}\n")(course)


def not_utf8_include(course):
    # mdBook writes an ERROR line for a file it cannot read as text, and exits 0.
    (course / "books" / "learning" / "src" / "practice" / "bin.txt").write_bytes(b"\xff\xfe\n")
    append_chapter("\n{{#include bin.txt}}\n")(course)


SPACING = 'from = "spacing-it-out"\nto = "what-to-try-next"'
chapter_checks = [
    (deck_theme, None,
     "build_release: The unit 'intro' sets theme 'signal', and its course names the theme "
     "'base', which every unit shares: remove theme from its deck.toml, or set it to 'base'."),
    (edit_manifest('theme = "base"', 'theme = "no-such-theme"'), None,
     "build_release: The course names the theme 'no-such-theme', which is not a theme bundled "
     "with the installed Lectern: set theme in course.toml to a bundled Lectern theme, such as "
     'theme = "base".'),
    (no_book_toml, None,
     "build_release: The unit 'retrieval' has no book.toml in books/learning: set the unit's "
     "path in course.toml to the book's directory, the one that holds book.toml."),
    (edit_manifest('chapter = "practice/retrieval.md"\nfrom = "practice-that-sticks"',
                   'chapter = "practice/missing.md"\nfrom = "practice-that-sticks"'),
     None,
     "build_release: The unit 'retrieval' names the chapter 'practice/missing.md', which the "
     "book's SUMMARY.md does not link: set chapter to a path SUMMARY.md links."),
    (edit_book("book.toml", 'src = "src"\n', 'src = "src"\n\n[output.html]\nmathjax-support = true\n'),
     None,
     "build_release: The unit 'retrieval' is in a book that enables MathJax, which mdBook loads "
     "from a CDN, and a release must be self-contained: set mathjax-support = false under "
     "[output.html] in its book.toml, or write the math another way."),
    (edit_book("book.toml", 'src = "src"\n', 'src = "src"\n\n[preprocessor.ikigai-card]\n'), None,
     "build_release: The unit 'retrieval' is in a book that turns on the question card "
     "preprocessor, which a release does not use yet: remove [preprocessor.ikigai-card] from "
     "its book.toml, and to see the cards run mdBook with "
     "MDBOOK_PREPROCESSOR__IKIGAI_CARD__COMMAND=mdbook-ikigai-card set."),
    (edit_book("book.toml", 'src = "src"\n',
               'src = "src"\n\n[output.html]\nadditional-js = ["https://cdn.example/x.js"]\n'),
     None,
     "build_release: The unit 'retrieval' is in a book whose additional-js loads "
     "https://cdn.example/x.js from another host, and a release must be self-contained: copy "
     "it into the book and list its path in additional-js."),
    (edit_manifest(SPACING, 'from = "spacing-it-out"\nto = "no-such-heading"'), None,
     "build_release: The unit 'spacing' names the anchor 'no-such-heading', which is not a "
     "heading of practice/retrieval.md: set from and to to its heading anchors "
     "(practice-that-sticks, retrieval-practice, spacing-it-out, a-worked-example, "
     "what-to-try-next)."),
    (edit_manifest(SPACING, 'from = "what-to-try-next"\nto = "spacing-it-out"'), None,
     "build_release: The unit 'spacing' has a range from 'what-to-try-next' to "
     "'spacing-it-out', but 'spacing-it-out' does not come after 'what-to-try-next' in "
     "practice/retrieval.md: set from to the earlier anchor and to to a later one."),
    (edit_manifest(SPACING, 'from = "spacing-it-out"\nto = "spacing-it-out"'), None,
     "build_release: The unit 'spacing' has a range from 'spacing-it-out' to "
     "'spacing-it-out', but 'spacing-it-out' does not come after 'spacing-it-out' in "
     "practice/retrieval.md: set from to the earlier anchor and to to a later one."),
    (append_chapter("\n{{#include ../../../../../outside.txt}}\n"), None,
     "build_release: The unit 'retrieval' includes '../../../../../outside.txt' in "
     "books/learning/src/practice/retrieval.md, which leaves the course directory, and a "
     "release builds only from the course: move the file into the course directory and "
     "include it from there."),
    (nested_include_leaves, None,
     "build_release: The unit 'retrieval' includes '../../x.txt' in books/inner.md, which "
     "leaves the course directory, and a release builds only from the course: move the file "
     "into the course directory and include it from there."),
    (append_chapter("\n{{#include ../../not-there.txt}}\n"), None,
     "build_release: The unit 'retrieval' includes '../../not-there.txt' in "
     "books/learning/src/practice/retrieval.md, which is not a file: add the file there, or "
     "correct the path."),
    (not_utf8_include, None,
     "build_release: mdBook reported an error on the unit 'retrieval' (Error updating "
     "\"{{#include bin.txt}}\", Could not read file for link {{#include bin.txt}} "
     "(books/learning/src/practice/bin.txt); stream did not contain valid UTF-8): fix the "
     "book, then build again."),
    (edit_book("src/practice/retrieval.md", "## Spacing it out\n",
               "<details><summary>More</summary>\n\n## Spacing it out\n"),
     None,
     "build_release: The unit 'retrieval' has a range at the anchor 'spacing-it-out', a heading "
     "inside a <details> element of practice/retrieval.md, so the range would cut that "
     "element in half: set from and to to headings outside any element, or move the heading "
     "out of it."),
    (edit_book("src/practice/retrieval.md", "## What to try next\n",
               "<div class=\"aside\">\n\n## What to try next\n"),
     None,
     "build_release: The unit 'spacing' has a range at the anchor 'what-to-try-next', a "
     "heading inside a <div> element of practice/retrieval.md, so the range would cut that "
     "element in half: set from and to to headings outside any element, or move the heading "
     "out of it."),
    (edit_manifest('theme = "base"', 'theme = "soft-editorial"'), None,
     "build_release: The course theme 'soft-editorial' fails WCAG 2.2 AA contrast on the "
     "chapter page of the unit 'retrieval': --links on --bg (a link in the text, .light) is "
     "3.08:1, needs 4.5:1: choose a theme whose pairs pass, or change the mapping in "
     "tools/lectern-mdbook-theme.toml."),
]


def write_keys(unit, text):
    def edit(course):
        keys = course / "sealed" / "keys"
        keys.mkdir(parents=True, exist_ok=True)
        (keys / f"{unit}.toml").write_text(text)
    return edit


def both(*edits):
    def edit(course):
        for e in edits:
            e(course)
    return edit


CHAPTER = "books/learning/src/practice/retrieval.md"
SHORT = ("\n<!-- @question id=define-spacing kind=short\n"
         "prompt: What is spaced practice? (Hint: practice spread over days.)\n-->\n")


def insert_chapter(before, text):
    """Insert text in the chapter before a heading line."""
    return edit_book("src/practice/retrieval.md", before, text + before)


def write(rel_path, text):
    def edit(course):
        path = course / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return edit


def link(rel_path, target):
    def edit(course):
        path = course / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        path.symlink_to(target)
    return edit


def slide_text(text, slide="units/intro/slides/01-welcome.md"):
    def edit(course):
        path = course / slide
        path.write_text(path.read_text() + text)
    return edit


def unit_at_course_root(course):
    # A unit whose path holds sealed/: the course directory itself.
    shutil.copy(course / "units" / "intro" / "deck.toml", course / "deck.toml")
    shutil.copytree(course / "units" / "intro" / "slides", course / "slides")
    edit_manifest('path = "units/intro"', 'path = "."')(course)


WELCOME_LINES = (SAMPLE / "units" / "intro" / "slides" / "01-welcome.md").read_text().count("\n")
CHAPTER_LINE = (SAMPLE / CHAPTER).read_text().split("\n").index("## Spacing it out") + 1
INTRO_KEYS = "sealed/keys/intro.toml"
RETRIEVAL_KEYS = '[question.first-habit]\nanswer = "Reading a page twice"\ntaught = true\n'
SEALED_IN = ("which is or leads to a file under the sealed path sealed/, and nothing there is "
             "ever read into a unit: remove that include, link or file.")
key_checks = [
    # 1. Nothing under sealed/ is read into a unit: an include, a symlink in src/, a slide.
    (insert_chapter("## Spacing it out\n", "{{#include ../../../../sealed/keys/spacing.toml}}\n\n"),
     None,
     "build_release: The unit 'retrieval' reads sealed/keys/spacing.toml, " + SEALED_IN),
    (link("books/learning/src/practice/notes.txt", "../../../../sealed/keys/spacing.toml"), None,
     "build_release: The unit 'retrieval' reads books/learning/src/practice/notes.txt, "
     + SEALED_IN),
    (link("units/intro/slides/01-welcome.md", "../../../sealed/keys/intro.toml"), None,
     "build_release: The unit 'intro' reads units/intro/slides/01-welcome.md, " + SEALED_IN),
    # Third round, 1: a link in the book outside src/ (an extra style sheet, a theme
    # template), and a link in src/ to an ordinary directory that holds a link to a key.
    (both(link("books/learning/extra.css", "../../sealed/keys/spacing.toml"),
          lambda course: (course / "books" / "learning" / "book.toml").write_text(
              (course / "books" / "learning" / "book.toml").read_text()
              + '\n[output.html]\nadditional-css = ["extra.css"]\n')), None,
     "build_release: The unit 'retrieval' reads books/learning/extra.css, " + SEALED_IN),
    (link("books/learning/theme/head.hbs", "../../../sealed/keys/spacing.toml"), None,
     "build_release: The unit 'retrieval' reads books/learning/theme/head.hbs, " + SEALED_IN),
    (both(link("notes/key.txt", "../sealed/keys/spacing.toml"),
          link("books/learning/src/practice/notes", "../../../../notes")), None,
     "build_release: The unit 'retrieval' reads books/learning/src/practice/notes/key.txt, "
     + SEALED_IN),
    (both(link("notes/key.txt", "../sealed/keys/intro.toml"),
          link("units/intro/slides/notes", "../../../notes")), None,
     "build_release: The unit 'intro' reads units/intro/slides/notes/key.txt, " + SEALED_IN),
    # A link loop is walked once and ends.
    (both(link("units/intro/slides/loop", "."),
          link("units/intro/slides/notes", "../../../sealed/keys")), None,
     "build_release: The unit 'intro' reads units/intro/slides/notes, " + SEALED_IN),
    (both(lambda course: shutil.copytree(course / "units" / "intro", course / "sealed" / "intro"),
          edit_manifest('path = "units/intro"', 'path = "sealed/intro"')), None,
     "build_release: The unit 'intro' has path 'sealed/intro', which holds or sits in the sealed "
     "path sealed/, and a renderer would read its keys: move the unit so neither holds the "
     "other."),
    (unit_at_course_root, None,
     "build_release: The unit 'intro' has path '.', which holds or sits in the sealed path "
     "sealed/, and a renderer would read its keys: move the unit so neither holds the other."),
    # 2. Every unit's keys are checked, the second unit cut from one page too.
    (write("sealed/keys/spacing.toml",
           '[question.plan-reviews]\nanswer = "Leave a gap between attempts"\n'), None,
     f"build_release: The unit 'spacing' has the key of question 'plan-reviews' in its source "
     f"{CHAPTER}, and a key's text never reaches a release: remove it there, or, when the unit "
     "teaches that answer in its own words, set taught = true for the question in "
     "sealed/keys/spacing.toml."),
    # 3. The builder refuses what the parser refuses, with the source file and line.
    (slide_text("\n<!-- @question id=q kind=short\nprompt: P\nanswer: made-up\n-->\n"), None,
     f"build_release: The unit 'intro' has a malformed question in units/intro/slides/01-welcome.md "
     f"at line {WELCOME_LINES + 4}: the question `q` has the field `answer`, which puts its key in "
     "the unit's source: remove it and put the key in the unit's file under the course's sealed "
     "path."),
    (slide_text("\n<!-- @Key q made-up -->\n"), None,
     f"build_release: The unit 'intro' has a malformed question in units/intro/slides/01-welcome.md "
     f"at line {WELCOME_LINES + 2}: a `@key` directive puts an answer key in the unit's source, "
     "which every renderer reads: remove it and put the key in the unit's file under the "
     "course's sealed path."),
    # Third round, 5: a key file that names no unit (a misspelled unit) is refused.
    (write("sealed/keys/retreival.toml", '[question.first-habit]\nanswer = "made-up"\n'), None,
     "build_release: The file sealed/keys/retreival.toml names no unit of the course, so its "
     "keys would be checked against nothing: name it after its unit, as sealed/keys/UNIT.toml, "
     "or remove it."),
    # Third round, 6: an indented answer line after the prompt.
    (slide_text("\n<!-- @question id=q kind=short\nprompt: P\n  answer: made-up\n-->\n"), None,
     f"build_release: The unit 'intro' has a malformed question in units/intro/slides/01-welcome.md "
     f"at line {WELCOME_LINES + 4}: the question `q` has the field `answer` on an indented line, "
     "which puts its key in the unit's source: remove it and put the key in the unit's file "
     "under the course's sealed path."),
    # Third round, 7: an additional-js outside src/, and a text file that is not UTF-8.
    (both(write("books/learning/extra.js", "// made-up zebra answer\n"),
          write("sealed/keys/retrieval.toml", RETRIEVAL_KEYS
                + '[question.zeb]\nanswer = "made-up zebra answer"\n')), None,
     "build_release: The unit 'retrieval' has the key of question 'zeb' in its source "
     "books/learning/extra.js, and a key's text never reaches a release: remove it there, or, "
     "when the unit teaches that answer in its own words, set taught = true for the question "
     "in sealed/keys/retrieval.toml."),
    (both(lambda course: (course / "books/learning/src/practice/notes.txt").write_bytes(
              b"\xff\xfe made-up zebra answer\n"),
          write("sealed/keys/retrieval.toml", RETRIEVAL_KEYS
                + '[question.zeb]\nanswer = "made-up zebra answer"\n')), None,
     "build_release: The unit 'retrieval' has the key of question 'zeb' in its source "
     "books/learning/src/practice/notes.txt, and a key's text never reaches a release: remove "
     "it there, or, when the unit teaches that answer in its own words, set taught = true for "
     "the question in sealed/keys/retrieval.toml."),
    # Third round, 8: emphasis in a deck; a key after `<!-- @question` inside a fence; an
    # answer the match cannot check.
    (both(slide_text("\nMeet at the zebra **crossing** at _noon_.\n"),
          write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n'
                '[question.zeb]\nanswer = "zebra crossing at noon"\n')), None,
     "build_release: The unit 'intro' has the key of question 'zeb' in its source "
     "units/intro/slides/01-welcome.md, and a key's text never reaches a release: remove it "
     "there, or, when the unit teaches that answer in its own words, set taught = true for the "
     "question in sealed/keys/intro.toml."),
    (both(slide_text("\n```html\n<!-- @question made-up zebra\n```\n"),
          write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n'
                '[question.zeb]\nanswer = "made-up zebra"\n')), None,
     "build_release: The unit 'intro' has the key of question 'zeb' in its source "
     "units/intro/slides/01-welcome.md, and a key's text never reaches a release: remove it "
     "there, or, when the unit teaches that answer in its own words, set taught = true for the "
     "question in sealed/keys/intro.toml."),
] + [
    (write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n[question.when]\nanswer = ' + bad
           + '\n'), None,
     "build_release: The key file of the unit 'intro' (sealed/keys/intro.toml) gives "
     "[question.when] an answer the builder cannot look for in the unit's text (a date or "
     "time, true or false, or an empty text, list or table): write it as text or a number.")
    for bad in ("2026-12-29", "true", '""', "[]")
] + [
    # Third round, 11: a slide that deck.toml names outside the deck's directory is read.
    (both(write("units/shared/extra.md", "# Extra\n\nA made-up zebra answer.\n"),
          lambda course: (course / "units/intro/deck.toml").write_text(
              (course / "units/intro/deck.toml").read_text().replace(
                  '"slides/02-plan.md"]', '"slides/02-plan.md", "../shared/extra.md"]')),
          write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n'
                '[question.zeb]\nanswer = "made-up zebra answer"\n')), None,
     "build_release: The unit 'intro' has the key of question 'zeb' in its source "
     "units/shared/extra.md, and a key's text never reaches a release: remove it there, or, "
     "when the unit teaches that answer in its own words, set taught = true for the question "
     "in sealed/keys/intro.toml."),
    # Third round, 2: `<!--` and `@key` on different lines, `@keys`, `@question` on the next
    # line with an answer field.
    (slide_text("\n<!--\n@key why-test made-up\n-->\n"), None,
     f"build_release: The unit 'intro' has a malformed question in units/intro/slides/01-welcome.md "
     f"at line {WELCOME_LINES + 2}: a `@key` directive puts an answer key in the unit's source, "
     "which every renderer reads: remove it and put the key in the unit's file under the "
     "course's sealed path."),
    (slide_text("\n<!-- @keys: why-test made-up -->\n"), None,
     f"build_release: The unit 'intro' has a malformed question in units/intro/slides/01-welcome.md "
     f"at line {WELCOME_LINES + 2}: a `@key` directive puts an answer key in the unit's source, "
     "which every renderer reads: remove it and put the key in the unit's file under the "
     "course's sealed path."),
    (slide_text("\n<!--\n@question id=q kind=short\nprompt: P\nanswer: made-up\n-->\n"), None,
     f"build_release: The unit 'intro' has a malformed question in units/intro/slides/01-welcome.md "
     f"at line {WELCOME_LINES + 5}: the question `q` has the field `answer`, which puts its key in "
     "the unit's source: remove it and put the key in the unit's file under the course's sealed "
     "path."),
    (slide_text("\n<!-- @question id=why-test kind=short\nprompt: Again?\n-->\n",
                "units/intro/slides/01-welcome.md"), None,
     "build_release: The unit 'intro' has the question id 'why-test' twice, in "
     f"units/intro/slides/01-welcome.md at line {WELCOME_LINES + 2} and in "
     "units/intro/slides/02-plan.md at line 6: give each question in a unit its own id."),
    # 11. A chapter's refusal names its source line.
    (insert_chapter("## Spacing it out\n", "<!-- @question kind=short\nprompt: P\n-->\n\n"),
     None,
     f"build_release: The unit 'retrieval' has a malformed question in {CHAPTER} at line "
     f"{CHAPTER_LINE}: the question has no id: add `id=` with a name of letters, digits, dots, "
     "hyphens and underscores."),
    # 4. Included files are scanned, at every depth.
    (both(write("books/inner.md", "{{#include deeper.md}}\n"),
          write("books/deeper.md", "<!-- @question id=deep kind=short\nprompt: P\n-->\n"
                "Spoiler: a made-up zebra answer.\n"),
          write("sealed/keys/retrieval.toml",
                '[question.first-habit]\nanswer = "Reading a page twice"\ntaught = true\n'
                '[question.deep]\nanswer = "made-up ZEBRA   answer"\n'),
          insert_chapter("## Spacing it out\n", "{{#include ../../../inner.md}}\n\n")), None,
     "build_release: The unit 'retrieval' has the key of question 'deep' in its source "
     "books/deeper.md, and a key's text never reaches a release: remove it there, or, when the "
     "unit teaches that answer in its own words, set taught = true for the question in "
     "sealed/keys/retrieval.toml."),
    (both(write("books/inner.md", "{{#include deeper.md}}\n"),
          write("books/deeper.md", "<!-- @question id=deep kind=short\nprompt: P\n"),
          insert_chapter("## Spacing it out\n", "{{#include ../../../inner.md}}\n\n")), None,
     "build_release: The unit 'retrieval' has a malformed question in books/deeper.md at line 1: "
     "the directive is never closed: end it with `-->` on a line of its own."),
    # 5. HTML unescaped, case folded, whitespace collapsed, whole words; in a fence too (6).
    (both(slide_text("\n```text\nThe Made-Up &amp;\n   Zebra\n```\n"),
          write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n'
                '[question.zeb]\nanswer = "made-up & zebra"\n'),
          slide_text("\n<!-- @question id=zeb kind=short\nprompt: P\n-->\n",
                     "units/intro/slides/02-plan.md")), None,
     "build_release: The unit 'intro' has the key of question 'zeb' in its source "
     "units/intro/slides/01-welcome.md, and a key's text never reaches a release: remove it "
     "there, or, when the unit teaches that answer in its own words, set taught = true for the "
     "question in sealed/keys/intro.toml."),
    (both(slide_text("\n```inline``` code\n<!-- @key why-test b -->\n")), None,
     f"build_release: The unit 'intro' has a malformed question in units/intro/slides/01-welcome.md "
     f"at line {WELCOME_LINES + 3}: a `@key` directive puts an answer key in the unit's source, "
     "which every renderer reads: remove it and put the key in the unit's file under the "
     "course's sealed path."),
    # A taught key is checked in its own directive.
    (write("sealed/keys/retrieval.toml",
           '[question.first-habit]\nanswer = "first habit"\ntaught = true\n'), None,
     "build_release: The unit 'retrieval' shows the key of question 'first-habit' in its own "
     f"directive in {CHAPTER} at line 13, and a key never reaches a release: remove it from "
     "the directive; it belongs only in sealed/keys/retrieval.toml."),
    # 8. A malformed key file's refusal never shows its text.
    (write(INTRO_KEYS, '[question.why-test]\nanswer = "made-up zebra\n'), None,
     "build_release: The key file of the unit 'intro' (sealed/keys/intro.toml) is not valid "
     "TOML at line 2: correct that line."),
    # The directive that falls in two units is refused.
    (edit_manifest('from = "practice-that-sticks"\nto = "spacing-it-out"\n', ""), None,
     "build_release: The question 'plan-reviews' at line 40 of practice/retrieval.md falls in "
     "both the unit 'retrieval' and the unit 'spacing', and two units of one page never share a "
     "question: set their ranges (from, to) so they do not overlap, or move the question out "
     "of the range they share."),
    # Fourth round, 5 and 8: a key file outside sealed/keys/; a README in sealed/keys/.
    (write("sealed/retrieval.toml", RETRIEVAL_KEYS), None,
     "build_release: The file sealed/retrieval.toml is a key file outside sealed/keys/, where "
     "no key is read, so its keys would be checked against nothing: move it to "
     "sealed/keys/UNIT.toml, named after its unit."),
    (write("sealed/key/retrieval.toml", RETRIEVAL_KEYS), None,
     "build_release: The file sealed/key/retrieval.toml is a key file outside sealed/keys/, "
     "where no key is read, so its keys would be checked against nothing: move it to "
     "sealed/keys/UNIT.toml, named after its unit."),
    (write("sealed/keys/README.md", "Keys live here.\n"), None,
     "build_release: The file sealed/keys/README.md names no unit of the course, so its keys "
     "would be checked against nothing: name it after its unit, as sealed/keys/UNIT.toml, or "
     "remove it."),
    # 12. A key for an undeclared question; a self check with no key.
    (write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n[question.ghost]\nanswer = "made-up"\n'),
     None,
     "build_release: The unit 'intro' has a key for the question 'ghost', which the unit does "
     "not declare: remove [question.ghost] from sealed/keys/intro.toml, or declare the "
     "question."),
    (lambda course: (course / "sealed" / "keys" / "spacing.toml").unlink(), None,
     "build_release: The exercise 'plan-reviews' of the unit 'spacing' has check=self, which "
     "needs a key the learner compares with after handing in: add [question.plan-reviews] with "
     "an answer to sealed/keys/spacing.toml."),
]
chapter_checks += key_checks

# Script-only assets are source-relative files. Refuse bad declarations before publishing.
def chapter_assets(value):
    return edit_manifest("[unit.spacing]", f"[unit.spacing]\nassets = {value}")


chapter_checks += [
    (write(f"books/learning/src/{name}", "private draft"), None,
     f"build_release: The unit 'retrieval' has a source file at {name!r} that replaces "
     "an mdBook page: rename the source file.")
    for name in ("toc.html", "practice/retrieval.html")
] + [
    (chapter_assets(f'["{name}"]'), None,
     f"build_release: The unit 'spacing' names the asset {name!r}, which is not a file inside "
     "the book's source directory: fix the path or remove it from assets.")
    for name in ("missing.wasm", "../book.toml", "practice", "https://example.org/kernel.wasm")
] + [
    (both(link("books/learning/src/link.wasm", "../book.toml"), chapter_assets('["link.wasm"]')),
     None, "build_release: The unit 'spacing' names the asset 'link.wasm', which is not a file "
     "inside the book's source directory: fix the path or remove it from assets."),
    (both(write("books/learning/src/remote.css", "p {background: url(https://example.org/a)}"),
          chapter_assets('["remote.css"]')), None,
     "build_release: The unit 'spacing' builds a page that loads https://example.org/a from "
     "another host, and a release must be self-contained: remove that load or use a relative "
     "path to a file in the book."),
    (chapter_assets('"kernel.wasm"'), None,
     "build_release: The unit 'spacing' needs a list of asset paths: set assets to an array of "
     "file names relative to the book's source directory."),
    (chapter_assets('["practice/retrieval.md"]'), None,
     "build_release: The unit 'spacing' names the asset 'practice/retrieval.md', which mdBook "
     "did not build as an asset: name a file mdBook copies or remove it from assets."),
]



def unsupported_load(course):
    src = course / "books/learning/src/practice"
    (src / "x.js").write_text("export default 1")
    (src / "folder").mkdir()
    (src / "folder/index.html").write_text("A frame")


chapter_checks += [
    (both(unsupported_load, insert_chapter("## Spacing it out\n", markup + "\n\n")), None,
     f"build_release: The unit 'retrieval' loads {url!r} in 'practice/retrieval.html', which "
     "the builder cannot relocate: link directly to a file or use a separate script.")
    for markup, url in (
        ('<script type="module">import "./x.js"</script>', "./x.js"),
        ('<iframe src="folder/"></iframe>', "folder/"),
    )
]


def outside_asset(kind):
    def edit(course):
        src = course / "books/learning/src/practice"
        outside = course.parent / "outside"
        outside.mkdir()
        (outside / "image.svg").write_text("<svg>outside the course</svg>")
        (outside / "sheet.css").write_text("/* outside the course */")
        if kind == "folder":
            (src / "linked").symlink_to(outside, target_is_directory=True)
            markup = '<img src="linked/image.svg" alt="Example">'
        elif kind == "import":
            (src / "linked").symlink_to(outside / "sheet.css")
            (src / "local.css").write_text('@import "linked";')
            markup = '<link rel="stylesheet" href="local.css">'
        else:
            (src / "linked").symlink_to(outside / "image.svg")
            markup = '<img src="linked" alt="Example">'
        insert_chapter("## Spacing it out\n", markup + "\n\n")(course)
    return edit


chapter_checks += [
    (outside_asset(kind), None,
     "build_release: The unit 'retrieval' has a link at 'books/learning/src/practice/linked' "
     "that leaves the course directory: move the target inside the course or remove the link.")
    for kind in ("file", "folder", "import")
]


def builder_is_url(value):
    spec = importlib.util.spec_from_file_location("build_release_url", HERE / "build_release.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.is_url(value)


for edit, env, want in checks + chapter_checks:
    got = refusal(edit, env)
    assert got == want, f"\n got: {got}\nwant: {want}"

# An mdBook that is not the pinned version is refused before anything builds.
with tempfile.TemporaryDirectory() as fake:
    got = refusal(same, {"MDBOOK": fake_mdbook(fake)})
    assert got == (
        f"build_release: The mdbook at {fake}/mdbook is 'mdbook v0.4.40', not mdbook v0.5.4: "
        "install mdBook 0.5.4 with tools/install_lectern.sh, or set MDBOOK to an mdBook 0.5.4."), got

# Malformed TOML is a sentence too, naming the file (the parser's detail varies by version).
got = refusal(bad_toml)
assert got.startswith("build_release: ") and "deck.toml is not valid UTF-8 TOML" in got, got
assert got.endswith(": fix it there."), got

# A local asset_base is a path, not a URL, a Windows drive included.
for path in ("assets", "./assets", "/srv/assets", "C:\\decks\\assets", "c:/decks/assets"):
    assert not builder_is_url(path), path

# A built page that loads from another host is refused; a plain link is not a load.
spec = importlib.util.spec_from_file_location("build_release", HERE / "build_release.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
# 0.1.0 manifests remain accepted during the compatibility release.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE, course)
    manifest = course / "course.toml"
    manifest.write_text(manifest.read_text().replace(
        "urn:iki:learn:manifest:v1", "urn:learn:manifest:v1"))
    _, parsed, _ = builder.load_manifest(course)
    assert parsed["format"] == "urn:learn:manifest:v1"
loads = [
    '<script src="https://cdn.example/reveal.js"></script>',
    '<link rel="stylesheet" href="//cdn.example/reveal.css">',
    '<img srcset="local.png 1x, https://cdn.example/large.png 2x">',
    '<video poster="//cdn.example/poster.png"></video>',
    '<image xlink:href="https://cdn.example/photo.jpg"/>',
    "import mermaid from 'https://cdn.example/mermaid.mjs';",
    "body { background: url(https://cdn.example/bg.png) }",
    "![a chart](https://cdn.example/chart.png)",
]
for load in loads:
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "index.html").write_text(load)
        try:
            builder.check_self_contained("intro", Path(tmp))
        except builder.Refusal as refusal_:
            assert str(refusal_).startswith("The unit 'intro' builds a page that loads "), refusal_
            assert str(refusal_).endswith(
                "from another host, and a release must be self-contained: remove that load from "
                "the deck, or build with a Lectern that copies it into the release."), refusal_
        else:
            raise AssertionError(f"not refused: {load}")
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "index.html").write_text('<a href="https://example.org/">a link</a> <script src="reveal/reveal.js"></script>')
    builder.check_self_contained("intro", Path(tmp))

# Exercise a nested page, CSS imports and script-only files together. Resolve the URLs
# after moving the release, including the no-script sidebar's link back to this unit.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE, course)
    src = course / "books/learning/src"
    # Neither a mention nor a reference outside both ranges is a publication request. The
    # review unit holds the chapter's end, so it is left out here.
    without_review(course)
    (src / "private.txt").write_text("never-publish-this")
    (src / "practice/unused.svg").write_text("<svg>never-publish-this</svg>")
    (src / "practice/unused.js").write_text("import 'https://example.org/not-used.js'")
    (src / "html").mkdir()
    (src / "html/notes.txt").write_text("never-publish-this")
    append_chapter("\n![Excluded image](unused.svg)\n")(course)
    insert_chapter("## Spacing it out\n",
                   '<!-- <img src="../private.txt"> -->\n\n'
                   '`<img src="../private.txt">`\n\n'
                   '<span data-src="../private.txt">Example</span>\n\n')(course)
    (src / "kernel.wasm").write_bytes(b"\0asm")
    (src / "loader.js").write_text("fetch(new URL('kernel.wasm', document.currentScript.src))")
    chapter_assets('["kernel.wasm"]')(course)
    (src / "style.css").write_text('@import "practice/more.css"; /* url(private.txt) */')
    (src / "practice/more.css").write_text(
        '@import "../style.css"; p {background: url("paper%20grain.png?v=1#x")}')
    (src / "practice/paper grain.png").write_bytes(b"texture")
    (src / "practice/double.png").write_bytes(b"large")
    (src / "practice/icon.png").write_bytes(b"icon")
    insert_chapter("## A worked example\n",
                   '<img srcset="curve.svg 1x, double.png 2x" alt="Curve">\n\n'
                   '<span style="background:url(icon.png)">Note</span>\n\n')(course)
    insert_chapter("## A worked example\n",
                   '<link rel="stylesheet" href="../style.css">\n\n'
                   '<script src="../loader.js"></script>\n\n')(course)
    out = Path(tmp) / "out"
    builder.build(course, "v1", out, False)
    release = Path(tmp) / "any folder" / "nested"
    release.parent.mkdir()
    (out / "v1").rename(release)
    for pattern in ("kernel.wasm", "curve.svg", "loader.js", "paper grain.png", "book-*.js",
                    "ikigai-learn-a11y-*.js", "fonts-*.css"):
        matches = list(release.rglob(pattern))
        assert len(matches) == 1, (pattern, matches)
    for path in release.rglob("*"):
        if path.is_file():
            assert path.name not in ("private.txt", "unused.svg", "unused.js", "notes.txt"), path
            assert b"never-publish-this" not in path.read_bytes(), path
    loader = next(release.rglob("loader.js"))
    assert (loader.parent / "kernel.wasm").read_bytes() == b"\0asm"
    assert (loader.parent / "practice/paper grain.png").read_bytes() == b"texture"
    for u in ("retrieval", "spacing"):
        directory = release / "unit" / u / "page"
        page = directory / "practice/retrieval.html"
        toc = directory / "toc.html"
        assert 'href="practice/retrieval.html"' in toc.read_text()
        for document in (page, toc):
            markup = re.sub(r"<!--.*?-->", "", document.read_text(), flags=re.S)
            for url in re.findall(r'<[^>]+\s(?:src|href)="([^"#]+)"', markup):
                assert not url.startswith("/") and ":" not in url, url
                resolved = (document.parent / url).resolve()
                assert resolved.is_relative_to(release.resolve()) and resolved.is_file(), url
        assert ("curve.svg" in page.read_text()) == (u == "spacing")
        if u == "spacing":
            for name in ("double.png", "icon.png"):
                url = re.search(rf'([./a-z-]+/{re.escape(name)})', page.read_text())[1]
                assert (page.parent / url).resolve() == (loader.parent / "practice" / name).resolve()
                assert (page.parent / url).is_file()

# Decks keep their own renderer assets and need no shared chapter directory.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE / "units", course / "units")
    manifest = course / "course.toml"
    manifest.write_text('format = "urn:iki:learn:manifest:v1"\nname = "decks"\n'
                        '[[module]]\nname = "start"\nunits = ["intro"]\n'
                        '[unit.intro]\nkind = "lectern-deck"\npath = "units/intro"\n')
    out = Path(tmp) / "out"
    builder.build(course, "v1", out, False)
    assert (out / "v1/unit/intro/slides/index.html").is_file()
    assert not (out / "v1/assets/decks").exists()


# Reproduce the Book's run.js lookup at both depths in the same release.
def script_book(course):
    shutil.copytree(SAMPLE / "books", course / "books")
    src = course / "books/learning/src"
    (src / "wasm").mkdir()
    (src / "wasm/book_wasm.js").write_text("export const ready = true;")
    (src / "run.js").write_text(
        'const root = new URL(path_to_root || "./", document.baseURI);\n'
        'import(new URL("wasm/book_wasm.js", root)).then(m => window.ready = m.ready);')
    manifest = ('format = "urn:iki:learn:manifest:v1"\nname = "scripts"\n'
                '[[module]]\nname = "reading"\nunits = ["nested", "root"]\n')
    for unit, name, prefix in (("nested", "practice/retrieval.md", "../"), ("root", "README.md", "")):
        (src / name).write_text(f'# Test\n\n<script src="{prefix}run.js"></script>\n')
        manifest += (f'[unit.{unit}]\nkind = "mdbook-chapter"\npath = "books/learning"\n'
                     f'chapter = "{name}"\nassets = ["wasm/book_wasm.js"]\n')
    (course / "course.toml").write_text(manifest)


with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    script_book(course)
    builder.build(course, "v1", Path(tmp) / "out", False)
    release = Path(tmp) / "out/v1"
    for unit, name in (("nested", "practice/retrieval.html"), ("root", "index.html")):
        directory = release / "unit" / unit / "page"
        page = directory / name
        html = page.read_text()
        root = re.search(r'const path_to_root = "([^"]*)"', html)[1]
        assert root.endswith("/") and (page.parent / root / "wasm/book_wasm.js").is_file(), root
        nav = re.search(r'const mdbook_navigation_root = "([^"]*)"', html)[1]
        script = re.search(r'<script src="([^"]*toc-\w+.js)"', html)[1]
        toc = page.parent / script
        assert toc.stem == "toc-" + hashlib.sha256(toc.read_bytes()).hexdigest()[:8]
        assert "path_to_root" not in toc.read_text()
        assert "mdbook_navigation_root + href" in toc.read_text()
        href = re.search(r'<a href="([^"]+)"', toc.read_text())[1]
        assert (page.parent / nav / href).resolve() == page.resolve()
        assert f'href="{name}"' in (directory / "toc.html").read_text()


# The same book address serves both depths. A shipped HTML attachment stays local.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    script_book(course)
    src = course / "books/learning/src"
    with (course / "course.toml").open("a") as manifest:
        manifest.write('\n[book."books/learning"]\npublished = "https://books.example/read/v1"\n')
    # Even a name that resembles a chapter can refer to a file mdBook copied.
    with (src / "SUMMARY.md").open("a") as summary:
        summary.write("- [Notes](practice/notes.md)\n")
    (src / "practice/notes.md").write_text("# Other notes\n")
    (src / "practice/notes.html").write_text("<p>Notes</p>")
    (src / "practice/retrieval.md").write_text(
        "# Practice\n\n[About](../README.md#about) and [notes](notes.html#tip).\n\n"
        "[Elsewhere](https://elsewhere.example/page.html)\n")
    (src / "README.md").write_text(
        "# About\n\n[Practice](practice/retrieval.md#practice)\n\n"
        '<span id="detail">More practice</span> '
        '<a aria-describedby="detail" href="practice/retrieval.html?x=1&amp;y=2#practice">Again</a>\n')
    builder.build(course, "v1", Path(tmp) / "out", False)
    release = Path(tmp) / "out/v1"
    nested = release / "unit/nested/page/practice/retrieval.html"
    html = nested.read_text()
    assert 'href="https://books.example/read/v1/index.html#about"' in html
    assert 'href="https://elsewhere.example/page.html"' in html
    assert html.count('aria-describedby="learn-leaves-course"') == 2
    assert html.count('<span hidden id="learn-leaves-course">Leaves this course.</span>') == 1
    notes = re.search(r'href="([^"]+notes.html)#tip"', html)[1]
    assert (nested.parent / notes).resolve() == (release / "assets/scripts/nested/practice/notes.html").resolve()
    assert (nested.parent / notes).is_file()
    root = (release / "unit/root/page/index.html").read_text()
    assert 'aria-describedby="detail learn-leaves-course"' in root
    for suffix in ("#practice", "?x=1&amp;y=2#practice"):
        assert f'href="https://books.example/read/v1/practice/retrieval.html{suffix}"' in root


# Only headings removed by the range leave the unit. Other fragment targets may
# belong to author HTML, footnotes or mdBook itself.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    script_book(course)
    with (course / "course.toml").open("a") as manifest:
        manifest.write('from = "middle"\nto = "last"\n'
                       '[book."books/learning"]\npublished = "https://books.example/read/"\n')
    (course / "books/learning/src/README.md").write_text(
        "# First\n\n[Omitted](practice/retrieval.md)\n\n## Middle\n\n"
        "[Before](#first) [After](index.html#last) [Here](#middle) [Self](README.md#middle)\n\n"
        '<span id="note">Note</span> [Note](#note)\n\n## Last\n')
    builder.build(course, "v1", Path(tmp) / "out", False)
    html = (Path(tmp) / "out/v1/unit/root/page/index.html").read_text()
    for heading in ("first", "last"):
        assert f'href="https://books.example/read/index.html#{heading}"' in html
    assert 'href="#middle"' in html and 'href="#note"' in html
    assert "Omitted" not in html
    assert html.count('aria-describedby="learn-leaves-course"') == 2
    assert 'href="index.html#middle">Self</a>' in html


# The first unresolved navigation in the retained text wins, in reading order.
for first, second in (("../README.html#about", "#what-to-try-next"),
                      ("#what-to-try-next", "../README.html#about")):
    got = refusal(insert_chapter("## Spacing it out\n",
                                f"[Here](#retrieval-practice) [First]({first}) [Next]({second})\n\n"))
    assert got == (
        f"build_release: The unit 'retrieval' links to {first!r} outside this unit: "
        'set published to the HTTPS address of the book under [book."books/learning"] in course.toml '
        "or change the link."), got

for value in ('"http://books.example/"', '"https:///"', '"https://[bad"', '"https://a:b@host/"',
              '"https://books.example/?x"', '"javascript:alert(1)"', '42'):
    got = refusal(edit_manifest('[unit.intro]', f'[book."books/learning"]\npublished = {value}\n[unit.intro]'))
    assert got == (
        "build_release: The unit 'retrieval' has an invalid published book address: "
        'set published under [book."books/learning"] in course.toml to an HTTPS address '
        "without credentials, a query or a fragment."), got


# Even the published host may only be reached by following a link.
got = refusal(both(
    edit_manifest('[unit.intro]', '[book."books/learning"]\npublished = "https://books.example/"\n[unit.intro]'),
    insert_chapter("## Spacing it out\n",
                   "[About](../README.md)\n\n![Curve](https://books.example/curve.svg)\n\n")))
assert got == (
    "build_release: The unit 'retrieval' builds a page that loads https://books.example/curve.svg "
    "from another host, and a release must be self-contained: remove that load or use a relative "
    "path to a file in the book."), got


# With hashing disabled the two chapters generate different sidebars called toc.js.
def unhashed_book(course):
    shutil.rmtree(course)
    script_book(course)
    with (course / "books/learning/book.toml").open("a") as config:
        config.write("\n[output.html]\nhash-files = false\n")


assert refusal(unhashed_book) == (
    "build_release: The unit 'root' needs different bytes for the shared file 'toc.js': "
    "enable hash-files in book.toml or give the files distinct names.")


# Dependencies in CSS, preload hints and inline SVG have distinct paths so one
# recognized load cannot hide a missing one.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    script_book(course)
    src = course / "books/learning/src/practice"
    paints = ("fill", "stroke", "filter", "mask", "clip-path")
    for name in (*paints, "effect", "preload", "large", "inline", "external"):
        (src / f"{name}.svg").write_text("<svg></svg>")
    (src / "sheet.css").write_text('p { background: image-set("external.svg" 2x) }')
    attrs = " ".join(f'{name}="url({name}.svg#shape)"' for name in paints)
    with (src / "retrieval.md").open("a") as page:
        page.write('\n\n<link rel="stylesheet" href="sheet.css">\n'
                   '<link rel="preload" as="image" imagesrcset="preload.svg 1x, large.svg 2x">\n'
                   '<style>p {background: image-set("inline.svg" 2x)}</style>\n\n'
                   f'<svg><path {attrs}/><filter><feImage href="effect.svg"/></filter></svg>\n\n'
                   '<script type="module">import "./missing.js"</script>\n\n'
                   '<iframe src="missing/"></iframe>\n')
    builder.build(course, "v1", Path(tmp) / "out", False)
    release = Path(tmp) / "out/v1"
    html = (release / "unit/nested/page/practice/retrieval.html").read_text()
    shared = release / "assets/scripts/nested/practice"
    for name in (*paints, "effect", "preload", "large", "inline"):
        assert f"../../../../assets/scripts/nested/practice/{name}.svg" in html, name
        assert (shared / f"{name}.svg").is_file(), name
    assert (shared / "external.svg").is_file()
    assert 'import "./missing.js"' in html and 'src="missing/"' in html


# Measure a chapter-only release using the same input on both sides of the change.
# The kernel is a fixed-size stand-in, not a copy of the ikigai Book.
def six_ranges(course):
    shutil.copytree(SAMPLE / "books", course / "books")
    src = course / "books/learning/src"
    (src / "practice/retrieval.md").write_text("".join(
        f"# Part {i}\n\n![Recall curve](curve.svg)\n\n" for i in range(6)))
    (src / "private.txt").write_text("private draft")
    (src / "kernel.wasm").write_bytes(bytes(1024 * 1024))
    units = [f"part-{i}" for i in range(6)]
    manifest = ('format = "urn:iki:learn:manifest:v1"\nname = "six"\n'
                '[[module]]\nname = "reading"\nunits = ' + json.dumps(units) + '\n')
    for i, unit in enumerate(units):
        manifest += (f'[unit.{unit}]\nkind = "mdbook-chapter"\npath = "books/learning"\n'
                     'chapter = "practice/retrieval.md"\nassets = ["kernel.wasm"]\n'
                     f'from = "{unit}"\n')
        if i + 1 < len(units):
            manifest += f'to = "{units[i + 1]}"\n'
    (course / "course.toml").write_text(manifest)


def snapshot(directory):
    return {p.relative_to(directory): p.read_bytes() for p in directory.rglob("*") if p.is_file()}


with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    six_ranges(course)
    first, second = Path(tmp) / "first", Path(tmp) / "elsewhere/second"
    builder.build(course, "v1", first, False)
    builder.build(course, "v1", second, False)
    files = snapshot(first)
    assert files == snapshot(second)
    for pattern in ("curve.svg", "kernel.wasm", "book-*.js"):
        assert len(list(first.rglob(pattern))) == 1, pattern
    assert not list(first.rglob("private.txt"))
    pages = list(first.rglob("retrieval.html"))
    assert len(pages) == 6
    for page in pages:
        image = re.search(r'<img src="([^"]+)"', page.read_text())[1]
        assert (page.parent / image).resolve() == next(first.rglob("curve.svg")).resolve()
    print(f"Six ranges: {sum(map(len, files.values())):,} bytes in two identical builds.")

# One theme for both kinds: a course built with a theme carries that theme's values in the
# deck (Lectern inlines the theme) and in the chapter (the mapped sheet, last in the cascade).
sys.path.insert(0, str(HERE))
import chapter  # noqa: E402

table = tomllib.loads((HERE / "lectern-mdbook-theme.toml").read_text())
LECTERN_TOKENS = {"--bg", "--fg", "--accent", "--muted", "--code-bg", "--code-fg", "--rule",
                  "--font-body", "--font-display", "--font-mono", "--lh-body", "--lh-tight",
                  "--fs-h1", "--fs-h2", "--fs-body", "--fs-code", "--fs-small"}
assert set(table["variables"].values()) <= LECTERN_TOKENS, table["variables"]
assert {t for pair in table["ratios"].values() for t in pair} <= LECTERN_TOKENS
signal = chapter.theme_tokens("signal")
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE, course)
    edit_manifest('theme = "base"', 'theme = "signal"')(course)
    run = subprocess.run([sys.executable, str(HERE / "build_release.py"), str(course), "v1",
                          str(Path(tmp) / "out")], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    unit = Path(tmp) / "out" / "v1" / "unit"
    sheets = list(unit.parent.rglob("ikigai-learn-theme-*.css"))
    assert len(sheets) == 1, sheets
    for u in ("retrieval", "spacing"):
        page = unit / u / "page" / "practice" / "retrieval.html"
        href = re.search(r'href="([^"]*ikigai-learn-theme-[^"]+)"', page.read_text())[1]
        assert (page.parent / href).resolve() == sheets[0].resolve()
        sheet = sheets[0].read_text()
        for var, token in table["variables"].items():
            assert f"    {var}: {signal[token]};" in sheet, (u, var, token)
        assert 'theme = "signal"' in (unit / u / "unit.toml").read_text()
    slides = (unit / "intro" / "slides" / "index.html").read_text()
    for token in ("--bg", "--fg", "--accent", "--code-bg", "--code-fg"):
        value = signal[token]
        assert re.search(rf"{token}:\s*{re.escape(value)}", slides), (token, value)

# An include that leaves the book but stays inside the course resolves, nested includes too,
# and the included file is in the page, not the release.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE, course)
    (course / "notes").mkdir()
    (course / "notes" / "outside.md").write_text("Text from beside the book.\n\n{{#include deeper.txt}}\n")
    (course / "notes" / "deeper.txt").write_text("Text one include deeper.\n")
    edit_book("src/practice/retrieval.md", "## Spacing it out\n",
              "{{#include ../../../../notes/outside.md}}\n\n## Spacing it out\n")(course)
    run = subprocess.run([sys.executable, str(HERE / "build_release.py"), str(course), "v1",
                          str(Path(tmp) / "out")], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    built = Path(tmp) / "out" / "v1" / "unit"
    page = (built / "retrieval" / "page" / "practice" / "retrieval.html").read_text()
    assert "<p>Text from beside the book.</p>" in page and "Text one include deeper." in page, page
    assert "{{#include" not in page, page
    assert not list(built.rglob("outside.md")) and not list(built.rglob("deeper.txt"))

# mdBook's sidebar toggle is repaired on every chapter page: a real button with the label's
# name, a no-script label without ARIA, the menu bar a banner, and the script that drives it.
for u in ("retrieval", "spacing"):
    page_dir = HERE.parent / "sample" / "release" / "v1" / "unit" / u / "page"
    page = (page_dir / "practice" / "retrieval.html").read_text()
    assert ('<button id="mdbook-sidebar-toggle" class="icon-button" type="button" '
            'title="Toggle Table of Contents" aria-label="Toggle Table of Contents" '
            'aria-controls="mdbook-sidebar" aria-expanded="false" hidden>') in page, u
    assert ('<label id="ikigai-learn-sidebar-label" class="icon-button" '
            'for="mdbook-sidebar-toggle-anchor" title="Toggle Table of Contents">') in page, u
    assert '<label id="mdbook-sidebar-toggle"' not in page, u
    assert '<div id="mdbook-menu-bar" role="banner" class="menu-bar sticky">' in page, u
    script = re.search(r'<script src="([^"]*ikigai-learn-a11y-[0-9a-f]+\.js)"></script>', page)
    assert script and (page_dir / "practice" / script.group(1)).read_text() == chapter.SCRIPT, u
assert chapter.repair_page(chapter.repair_page(page)) == chapter.repair_page(page)

# tools/install_mdbook.sh pins three platforms and refuses any other, naming MDBOOK, before
# it fetches anything.
with tempfile.TemporaryDirectory() as tmp:
    fake = Path(tmp) / "uname"
    fake.write_text('#!/bin/sh\ncase "$1" in -s) echo Darwin;; -m) echo x86_64;; esac\n')
    fake.chmod(0o755)
    run = subprocess.run(["sh", str(HERE / "install_mdbook.sh"), str(Path(tmp) / "bin")],
                         capture_output=True, text=True,
                         env=dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}"))
    assert run.returncode == 2, run
    assert run.stderr.strip() == (
        "install_mdbook: mdBook 0.5.4 is pinned here for x86_64 Linux, ARM Linux and Apple "
        "silicon, not Darwin x86_64: install mdBook 0.5.4 another way and set MDBOOK to its "
        "path."), run.stderr
    assert not (Path(tmp) / "bin").exists()

# The builder's parser (tools/directive.py) and the lift's (question.rs) share one file of
# vectors, so they refuse the same directives word for word and cannot drift.
import directive  # noqa: E402

vectors = json.loads((HERE.parent / "docs" / "directive-vectors.json").read_text())
for case in vectors["refused"]:
    try:
        directive.parse("intro", case["text"])
    except directive.DirectiveError as e:
        assert str(e) == case["refusal"], f"\n got: {e}\nwant: {case['refusal']}"
    else:
        raise AssertionError(f"not refused: {case['name']}")
for case in vectors["accepted"]:
    assert [q["id"] for q in directive.parse("intro", case["text"])] == case["ids"], case["name"]
for case in json.loads((HERE.parent / "docs" / "card-vectors.json").read_text()):
    if "refusal" in case:
        try:
            directive.parse("u", case["directive"])
        except directive.DirectiveError as e:
            assert str(e) == case["refusal"], (case["name"], str(e))
        else:
            raise AssertionError(f"not refused: {case['name']}")
        continue
    got = directive.parse("u", case["directive"])
    want = case["card"]
    if want is None:
        assert got == [], case["name"]
        continue
    q = got[0]
    assert (q["kind"], q["prompt"], q["options"], q["minutes"], q["predict"]) == (
        want["kind"], want["prompt"], want["options"], want["minutes"], want["predict"]), case["name"]

# The match: whitespace collapsed, HTML unescaped, case folded, whole words, for text, numbers
# and lists; a directive's attributes skipped.
assert directive.holds("The  Made-up\n&amp; ZEBRA answer", "made-up & zebra")
assert not directive.holds("a start", "art"), "whole words only"
assert directive.holds("Wait 42 days", 42) and directive.holds("pi is 2.5", 2.5)
assert directive.holds("one, made-up two", ["absent", "made-up two"])
assert not directive.holds("<!-- @question id=e kind=exercise minutes=5 check=self\nprompt: P\n-->", 5)
assert directive.holds("<!-- @question id=e kind=exercise minutes=5\nprompt: Do it in 5\n-->", 5)
# Third round, 11: the built check reads a page's comments, alt and title, never its scripts.
assert directive.holds(directive.readable("<p>x</p><!-- made-up zebra -->"), "made-up zebra")
assert directive.holds(directive.readable('<img src="a.png" alt="made-up zebra">'), "made-up zebra")
assert directive.holds(directive.readable('<a href="#" title="made-up zebra">x</a>'), "made-up zebra")
assert not directive.holds(directive.readable("<script>made-up zebra</script>"), "made-up zebra")
# Third round, 8: emphasis outside fences, a key after `<!-- @question` inside a fence, a
# curly apostrophe, a number however it is written.
assert directive.holds("Meet at the zebra **crossing** at _noon_.", "zebra crossing at noon",
                       markdown=True)
assert directive.holds("```\n<!-- @question made-up zebra\n```", "made-up zebra", markdown=True)
assert not directive.holds("<!-- @question made-up zebra\nprompt: P\n-->", "made-up zebra",
                           markdown=True)
assert directive.holds("Don\u2019t panic", "don't panic")
assert directive.holds("It costs 3.50 today", 3.5) and directive.holds("It costs 3.50", "3.50")
assert directive.holds("It costs 3.5", "3.50")
assert directive.holds("About 1,500,000 people", 1500000)
assert directive.holds("About 1500000 people", "1,500,000")
assert not directive.holds("slides/01-welcome.md", 1)
assert not directive.holds("version 3.501", 3.5) and not directive.holds("a 15 b", "1,500")
# Fourth round, 7: a numeric key is never part of another number. 9: Unicode forms.
assert not directive.holds("version 0.5.4, about 1.5 hours", 5)
assert directive.holds("Wait 5 days.", 5) and directive.holds("Wait 5.", "5")
assert directive.holds("A caf\u00e9 au lait", "cafe\u0301 au lait")
assert directive.holds("A cafe\u0301 au lait", "caf\u00e9 au lait")
assert directive.holds("Rest 3\u20135 days", "3-5 days")
assert directive.holds("Rest 3-5 days", "3\u20145 days")
# A choice's key is an option id, which every reader sees: it is never matched.
choice = directive.parse("u", "<!-- @question id=c kind=choice\nprompt: P\noption a: A\noption b: B\n-->")
builder.scan("u", {"c": ("b", False)}, [("f.md", choice[0])], [("f.md", "option b: B")])
try:
    builder.scan("u", {"c": ("zebra", False)}, [("f.md", choice[0])], [("f.md", "a zebra")])
except builder.Refusal:
    pass
else:
    raise AssertionError("a choice key that is no option id is text, and is matched")

# The BUILT release's check stands alone: with the source check turned off, a key in a source
# is still refused, from the built files; and a key in the copied manifest is refused too.
for name, edit, where in [
    ("source", both(slide_text("\nA made-up zebra answer.\n"),
                    write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n'
                          '[question.zeb]\nanswer = "made-up zebra answer"\n'),
                    slide_text("\n<!-- @question id=zeb kind=short\nprompt: P\n-->\n",
                               "units/intro/slides/02-plan.md")),
     "unit/intro/assembled.md"),
    ("manifest", both(edit_manifest('title = "Learning to learn: a sample course"',
                                    'title = "Learning to learn: a made-up zebra answer"'),
                      write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n'
                            '[question.zeb]\nanswer = "made-up zebra answer"\n'),
                      slide_text("\n<!-- @question id=zeb kind=short\nprompt: P\n-->\n",
                                 "units/intro/slides/02-plan.md")),
     "course/sample/manifest.toml"),
]:
    with tempfile.TemporaryDirectory() as tmp:
        course = Path(tmp) / "course"
        shutil.copytree(SAMPLE, course)
        edit(course)
        source_check = builder.scan_sources
        builder.scan_sources = lambda *args: None
        try:
            builder.build(course, "v1", Path(tmp) / "out", False)
        except builder.Refusal as e:
            got = str(e)
        else:
            got = None
        finally:
            builder.scan_sources = source_check
        assert got == (
            f"The unit 'intro' has the key of question 'zeb' in its built page {where}, and a "
            "key's text never reaches a release: remove it there, or, when the unit teaches "
            "that answer in its own words, set taught = true for the question in "
            "sealed/keys/intro.toml."), (name, got)
        assert not (Path(tmp) / "out").exists()

# Shared files still pass through the independent built-text key check.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE, course)
    chapter_assets('["notes.txt"]')(course)
    write("books/learning/src/notes.txt", "A made-up sample list: two, five and eleven days.")(course)
    source_check = builder.scan_sources
    builder.scan_sources = lambda *args: None
    try:
        builder.build(course, "v1", Path(tmp) / "out", False)
    except builder.Refusal as e:
        assert "question 'plan-reviews' in its built page assets/sample/retrieval/notes.txt" in str(e), e
    else:
        raise AssertionError("a key reached a shared asset")
    finally:
        builder.scan_sources = source_check
    assert not (Path(tmp) / "out").exists()

# What builds: a chapter that shows Markdown fences keeps its later questions (no fence
# handling over built HTML); an exercise whose key is its own minutes, 5, builds in a chapter
# (attributes are skipped, and so are unit.toml, toc.html and the favicon, which the builder
# and mdBook write); a key 1 builds in a deck (the @from comments are skipped); a choice key
# that is an option id builds.
with tempfile.TemporaryDirectory() as tmp:
    course = Path(tmp) / "course"
    shutil.copytree(SAMPLE, course)
    insert_chapter("## Spacing it out\n",
                   "~~~~markdown\nAn example:\n```\nnot a fence in the page\n~~~~\n\n"
                   "<!-- @question id=after-fence kind=exercise minutes=5\n"
                   "prompt: Spread three reviews over a week.\n-->\n\n")(course)
    write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n')(course)
    write("sealed/keys/retrieval.toml",
          '[question.first-habit]\nanswer = "Reading a page twice"\ntaught = true\n'
          '[question.after-fence]\nanswer = 5\n')(course)
    # Third round, 3: keys that match text the builder generates, never the author: `1` in a
    # deck (`slide=1` in assembled.md's @from comments).
    write(INTRO_KEYS, '[question.why-test]\nanswer = "b"\n[question.count]\nanswer = 1\n')(course)
    slide_text("\n<!-- @question id=count kind=short\nprompt: How many slides?\n-->\n",
               "units/intro/slides/02-plan.md")(course)
    run = subprocess.run([sys.executable, str(HERE / "build_release.py"), str(course), "v1",
                          str(Path(tmp) / "out")], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    unit_out = Path(tmp) / "out" / "v1" / "unit" / "retrieval"
    ids = [q["id"] for q in builder.built_questions("retrieval", unit_out,
                                                     {"kind": "mdbook-chapter"})]
    assert ids == ["first-habit", "after-fence"], ids
    assert not list((Path(tmp) / "out").rglob("*.toml.keys")), "no key file in the release"
    assert not list((Path(tmp) / "out").rglob("sealed")), "nothing sealed in the release"

# Nothing under sealed/ is read on a file system that ignores case either (a Mac): the
# sealed check compares each parent as a file, never as text. Here os.path.samefile is made
# to ignore case, as it does on such a file system.
with tempfile.TemporaryDirectory() as tmp:
    # Resolved: on a Mac the temporary directory is a link (/var to /private/var), and the
    # fake samefile below compares text.
    course = Path(tmp).resolve() / "course"
    shutil.copytree(SAMPLE, course)
    real_samefile = os.path.samefile
    os.path.samefile = lambda a, b: str(Path(a)).casefold() == str(Path(b)).casefold()
    try:
        for read in ("units/intro/slides/../../../SEALED/keys/intro.toml",
                     "books/learning/src/../../../Sealed/keys/spacing.toml"):
            try:
                builder.check_not_sealed("intro", {"path": "units/intro"}, [course / read], course)
            except builder.Refusal as e:
                assert "which is or leads to a file under the sealed path sealed/" in str(e), e
            else:
                raise AssertionError(f"not refused: {read}")
        builder.check_not_sealed("intro", {"path": "units/intro"},
                                 [course / "units/intro/slides/01-welcome.md"], course)
    finally:
        os.path.samefile = real_samefile

# Fourth round, 1 and 10: an ordinary book or deck builds beside a short key. A picture or a
# font (a NUL byte in its first 8 KB) is never matched; an SVG source is matched as a reader
# meets it, never its coordinates; book.toml and deck.toml are never matched as sources; a
# chapter's page is read only in its title and <main>; toc.html and the favicon are not read.
PNG = (b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + b" 0 5 10 24 42 AI html light " * 700)
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 5">'
       '<path d="M 0 5 L 5 24 L 42 10"/></svg>\n')


def write_bytes(rel_path, data):
    def edit(course):
        path = course / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return edit


def deck_key(answer):
    return both(write(INTRO_KEYS, f'[question.why-test]\nanswer = "b"\n[question.count]\n'
                                  f'answer = {answer}\n'),
                slide_text("\n<!-- @question id=count kind=short\nprompt: How many?\n-->\n",
                           "units/intro/slides/02-plan.md"))


def chapter_key(answer):
    return both(write("sealed/keys/retrieval.toml",
                      RETRIEVAL_KEYS + f"[question.ex]\nanswer = {answer}\n"),
                insert_chapter("## Spacing it out\n",
                               "<!-- @question id=ex kind=exercise minutes=3\n"
                               "prompt: Spread three reviews over a week.\n-->\n\n"))


def book_toml(extra):
    def edit(course):
        path = course / "books" / "learning" / "book.toml"
        path.write_text(path.read_text() + extra)
    return edit


HTML_OUT = '\n[output.html]\ndefault-theme = "light"\n'
for name, edit in [
    ("deck, 5, png", both(deck_key(5), write_bytes("units/intro/img/photo.png", PNG))),
    ("deck, AI, png", both(deck_key('"AI"'), write_bytes("units/intro/img/photo.png", PNG))),
    ("deck, 5, svg", both(deck_key(5), write("units/intro/img/plot.svg", SVG))),
    ("deck, 24, svg", both(deck_key(24), write("units/intro/img/plot.svg", SVG))),
    ("chapter, 5, png", both(chapter_key(5),
                             write_bytes("books/learning/src/practice/photo.png", PNG))),
    ("chapter, 5, font", both(chapter_key(5),
                              write_bytes("books/learning/src/fonts/a.woff2", b"wOF2\0" + PNG))),
    ("chapter, 5, svg", both(chapter_key(5), write("books/learning/src/practice/plot.svg", SVG))),
    ("chapter, 10, the sample's curve.svg", chapter_key(10)),
    ("chapter, html, [output.html]", both(chapter_key('"html"'), book_toml(HTML_OUT))),
    ("chapter, light, outside <main>", both(chapter_key('"light"'), book_toml(HTML_OUT))),
    ("chapter, navy, the theme menu", chapter_key('"navy"')),
    ("chapter, toc.html", chapter_key('"sidebar iframe"')),
    ("chapter, favicon", chapter_key('"original image"')),
    # Fourth round, 8: a name that starts with a dot in sealed/keys/ is no key file.
    ("dot files in sealed/keys/", both(write("sealed/keys/.gitkeep", ""),
                                       write_bytes("sealed/keys/.DS_Store", b"\0\0\0\1Bud1"))),
]:
    with tempfile.TemporaryDirectory() as tmp:
        course = Path(tmp) / "course"
        shutil.copytree(SAMPLE, course)
        edit(course)
        run = subprocess.run([sys.executable, str(HERE / "build_release.py"), str(course), "v1",
                              str(Path(tmp) / "out")], capture_output=True, text=True)
        assert run.returncode == 0, (name, run.stderr)

# Fourth round, 2: a deck's key with markup or a quoted line break inside it is refused from
# the built deck as its slides show it (Lectern hides the slides' text in a script).
for name, text in [
    ("inline link", "zebra [crossing](http://x.y/) at noon"),
    ("reference link", "zebra [crossing][x] at noon\n\n[x]: http://x.y/"),
    ("quote", "> zebra crossing\n> at noon"),
    ("inline HTML", "zebra <b>crossing</b> at noon"),
    ("a line break tag", "zebra<br>crossing at noon"),
]:
    edit = both(deck_key('"zebra crossing at noon"'), slide_text(f"\n{text}\n"))
    with tempfile.TemporaryDirectory() as tmp:
        course = Path(tmp) / "course"
        shutil.copytree(SAMPLE, course)
        edit(course)
        try:
            builder.build(course, "v1", Path(tmp) / "out", False)
        except builder.Refusal as e:
            got = str(e)
        else:
            got = None
        assert got == (
            "The unit 'intro' has the key of question 'count' in its built page "
            "unit/intro/assembled.md (as its slides show it), and a key's text never reaches a "
            "release: remove it there, or, when the unit teaches that answer in its own words, "
            "set taught = true for the question in sealed/keys/intro.toml."), (name, got)
        assert not (Path(tmp) / "out").exists()

# Fourth round, 4: the builder refuses the directive mistakes the shared vectors pin, in a
# deck and in a chapter, naming the source file and line.
for edit, where in [
    (slide_text("\n<!--- @key why-test: b\n-->\n"), "units/intro/slides/01-welcome.md"),
    (slide_text("\n<!-- a note\n@key why-test: b\n-->\n"), "units/intro/slides/01-welcome.md"),
    (slide_text("\n> <!--\n> @key why-test: b\n> -->\n"), "units/intro/slides/01-welcome.md"),
    (insert_chapter("## Spacing it out\n", "<!-- @questions id=x kind=short\nprompt: P\n-->\n\n"),
     CHAPTER),
    (insert_chapter("## Spacing it out\n", "<!-- @answer x: made-up -->\n\n"), CHAPTER),
]:
    got = refusal(edit)
    assert where in got and "line" in got, got

# The contrast arithmetic, against values WCAG's own examples give.
assert round(chapter.ratio(chapter.parse_color("#000"), chapter.parse_color("#fff")), 2) == 21.0
assert round(chapter.ratio(chapter.parse_color("#767676"), chapter.parse_color("#fff")), 2) == 4.54
assert chapter.parse_color("hsl(0, 0%, 100%)")[:3] == (255, 255, 255)
assert chapter.parse_color("rgba(30, 43, 250, 0.04)") == (30, 43, 250, 0.04)
assert chapter.over(chapter.parse_color("rgba(0, 0, 0, 0.5)"), (255, 255, 255, 1.0))[:3] == (128, 128, 128)

print(f"ok: {len(checks) + len(chapter_checks) + 2} refusals, {len(loads)} remote loads refused, a link and a local load kept")

# Keep the focused chapter regressions in the same CI command as the builder suite.
subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(HERE),
                "-p", "test_chapter_*.py"], check=True)
# And the replay of runnable code blocks against the pinned ikigai (ledger #4461).
subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(HERE),
                "-p", "test_runnable.py"], check=True)
