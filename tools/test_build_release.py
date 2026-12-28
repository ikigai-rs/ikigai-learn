"""The builder's refusals, pinned word for word.

Run it with the Python of the environment tools/install_lectern.sh made, and LECTERN_COMMIT
set to the commit installed there:

    LECTERN_COMMIT=<commit> VENV/bin/python tools/test_build_release.py
"""
import importlib.util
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
    (edit_manifest('chapter = "practice/retrieval.md"\n\n', 'chapter = "practice/missing.md"\n\n'),
     None,
     "build_release: The unit 'retrieval' names the chapter 'practice/missing.md', which the "
     "book's SUMMARY.md does not link: set chapter to a path SUMMARY.md links."),
    (edit_book("book.toml", 'src = "src"\n', 'src = "src"\n\n[output.html]\nmathjax-support = true\n'),
     None,
     "build_release: The unit 'retrieval' is in a book that enables MathJax, which mdBook loads "
     "from a CDN, and a release must be self-contained: set mathjax-support = false under "
     "[output.html] in its book.toml, or write the math another way."),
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
     "build_release: The unit 'spacing' has a range at the anchor 'spacing-it-out', a heading "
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


SHORT = ("\n<!-- @question id=define-spacing kind=short\n"
         "prompt: What is spaced practice? (Hint: practice spread over days.)\n-->\n")
key_checks = [
    (edit_book("src/practice/retrieval.md", "## Spacing it out\n",
               "## Spacing it out\n\n<!-- @key define-spacing practice spread over days -->\n"),
     None,
     "build_release: The unit 'retrieval' has a @key directive in "
     "books/learning/src/practice/retrieval.md at line 15, and a key never reaches a deck, a "
     "chapter or a release: remove it and put the key in sealed/keys/retrieval.toml."),
    (both(append_chapter(SHORT + SHORT)), None,
     "build_release: The unit 'retrieval' has the question id 'define-spacing' twice in "
     "books/learning/src/practice/retrieval.md, at lines 40 and 44, and two units of one page "
     "never share an id: give each question its own id."),
    (both(append_chapter(SHORT),
          write_keys("retrieval", '[question.define-spacing]\nanswer = "Practice spread over days."\n')),
     None,
     "build_release: The unit 'retrieval' shows the key of question 'define-spacing' in its "
     "directive in books/learning/src/practice/retrieval.md at line 40, and a key never "
     "reaches published HTML: remove it from the directive; it belongs only in "
     "sealed/keys/retrieval.toml."),
    (both(lambda course: shutil.copytree(course / "units" / "intro", course / "sealed" / "intro"),
          edit_manifest('path = "units/intro"', 'path = "sealed/intro"')), None,
     "build_release: The unit 'intro' has path 'sealed/intro', which holds or sits in the sealed "
     "path sealed/keys/, and a renderer would read its keys: move the keys or the unit so "
     "neither holds the other."),
]
chapter_checks += key_checks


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
    for u in ("retrieval", "spacing"):
        sheet = next((unit / u / "page").glob("ikigai-learn-theme-*.css")).read_text()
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
    append_chapter("\n{{#include ../../../../notes/outside.md}}\n")(course)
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
    script = re.search(r'<script src="\.\./(ikigai-learn-a11y-[0-9a-f]+\.js)"></script>', page)
    assert script and (page_dir / script.group(1)).read_text() == chapter.SCRIPT, u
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

# The contrast arithmetic, against values WCAG's own examples give.
assert round(chapter.ratio(chapter.parse_color("#000"), chapter.parse_color("#fff")), 2) == 21.0
assert round(chapter.ratio(chapter.parse_color("#767676"), chapter.parse_color("#fff")), 2) == 4.54
assert chapter.parse_color("hsl(0, 0%, 100%)")[:3] == (255, 255, 255)
assert chapter.parse_color("rgba(30, 43, 250, 0.04)") == (30, 43, 250, 0.04)
assert chapter.over(chapter.parse_color("rgba(0, 0, 0, 0.5)"), (255, 255, 255, 1.0))[:3] == (128, 128, 128)

print(f"ok: {len(checks) + len(chapter_checks) + 2} refusals, {len(loads)} remote loads refused, a link and a local load kept")
