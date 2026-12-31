#!/usr/bin/env python3
"""Build a course release: run Lectern for every unit and write a self-contained release.

The release builder of stage W1 (docs/lectern-wrap-or-native.md). CI runs it at a release's
git tag; Lectern runs only here, never inside an endpoint. The output is a directory the
ikigai-learn endpoints read through the kernel (ikigai-fs or ikigai-repo):

    {out}/{release}/course/{course}/manifest.toml   the course manifest, byte for byte
    {out}/{release}/unit/{unit}/unit.toml           the unit's source kind and Lectern pin
    {out}/{release}/unit/{unit}/assembled.md        `lectern assemble`: the @from map
    {out}/{release}/unit/{unit}/slides/index.html   `lectern build`: reveal HTML (+ assets/)
    {out}/{release}/unit/{unit}/outline.md          `lectern build -f outline`
    {out}/{release}/unit/{unit}/handout/            `lectern build -f pdf`, only with --pdf

and for an `mdbook-chapter` unit (tools/chapter.py), with mdBook at the pinned version:

    {out}/{release}/unit/{unit}/unit.toml           the kind, mdBook version, theme, page
    {out}/{release}/unit/{unit}/page/               the chapter's page and sidebar
    {out}/{release}/unit/{unit}/part/{n}/           page n of a unit of several ranges
    {out}/{release}/assets/{course}/{first-unit}/  shared files for one book
    {out}/{release}/unit/{unit}/sections.json       one entry per heading anchor kept

It refuses, with one sentence that says what to change, a URL `asset_base`, a unit whose
source kind it does not know, a reveal deck whose `[reveal] assets` is not "vendored" or
"local", a unit with no deck.toml, a deck whose theme is not the course's, a chapter unit
the book or SUMMARY.md cannot build (tools/chapter.py says which), a chapter range whose
anchors do not exist, are out of order or would cut an element in half, an include that leaves
the course directory or names no file, an ERROR line from mdBook, a course theme whose chapter colors fail WCAG 2.2
AA contrast, an mdBook that is not the pinned version, a name that cannot be a key in a
`urn:iki:learn:` name, an unset or mismatched LECTERN_COMMIT, and a built page that loads anything
from another host (a release must be self-contained: a viewer's request to a CDN is a request
nobody here controls). For questions (tools/directive.py, the README's "What the builder
refuses"), it refuses anything under sealed/ read into a unit, a directive the lift would
refuse (naming the source file and line), a unit's key in its sources or in the built release,
a directive in two units, a key for an undeclared question and a self check with no key. It
replays every runnable code block (a transcript or a cell) against the pinned ikigai and refuses
a difference, a refused line or a block that does not finish (tools/runnable.py, ledger #4461).
A refused build writes nothing.

Run it with the Python of the environment tools/install_lectern.sh made, with LECTERN_COMMIT
set to the commit installed there:

    LECTERN_COMMIT=<commit> VENV/bin/python tools/build_release.py COURSE_DIR RELEASE OUT_DIR [--pdf]

and, when the course has a chapter unit, mdBook 0.5.4 beside lectern
(tools/install_lectern.sh puts it there) or named by MDBOOK; when it has a runnable code block,
ikigai 0.8.2 beside lectern (the same) or named by IKIGAI.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from importlib import metadata
from pathlib import Path

import chapter
import chapter_assets
import directive
import runnable
from chapter import Refusal

MANIFEST_FORMAT = "urn:iki:learn:manifest:v1"
LEGACY_MANIFEST_FORMAT = "urn:learn:manifest:v1"
# The source kinds this builder builds.
KINDS = {"lectern-deck", "mdbook-chapter"}
# The Lectern theme of a course that names none: Lectern's own default.
DEFAULT_THEME = "base"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
RELEASE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
# A load from another host in a built page: a tag's src or a stylesheet's href, a module
# import, a CSS url() or @import, or a Markdown image. A plain link (`<a href>`) is not a load.
REMOTE = re.compile(
    r"""<(?:script|img|iframe|audio|video|source|track|embed|object|input)\b[^>]*?\s(?:src|data|poster)\s*=\s*["']?((?:https?:)?//[^"'\s>]+)"""
    r"""|<(?:img|source)\b[^>]*?\ssrcset\s*=\s*["']?(?:[^"'>]*?,\s*)?((?:https?:)?//[^"',\s>]+)"""
    r"""|<(?:link|image|use|script)\b[^>]*?\s(?:xlink:)?href\s*=\s*["']?((?:https?:)?//[^"'\s>]+)"""
    r"""|\bimport\b[^;'"]*?["']((?:https?:)?//[^"']+)["']"""
    r"""|\burl\(\s*["']?((?:https?:)?//[^"')\s]+)"""
    r"""|@import\s+["']((?:https?:)?//[^"']+)["']"""
    r"""|!\[[^\]]*\]\(\s*<?((?:https?:)?//[^)\s>]+)""",
    re.IGNORECASE,
)


def check_name(what, value):
    if not isinstance(value, str) or not NAME.match(value):
        raise Refusal(
            f"The {what} name {value!r} is not a name this module accepts: "
            "use lowercase letters, digits and hyphens, starting with a letter or digit."
        )


def check_release(value):
    if not RELEASE.match(value) or ".." in value:
        raise Refusal(
            f"The release {value!r} is not a tag this module accepts: use letters, digits, "
            "dots, hyphens and underscores, starting with a letter or digit, with no '..'."
        )


# A URI scheme (RFC 3986: a letter, then letters, digits, "+", "-" or "."), then ":". One
# letter alone is a Windows drive (C:\\decks), a local path, so a scheme here has two or more.
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+:")
# The reveal asset modes that copy reveal.js into the build; Lectern's default, "cdn", does not.
LOCAL_ASSETS = ("vendored", "local")


def is_url(value):
    """Any URL: one with a scheme (http, data, ftp, file and the rest) or a network path (//)."""
    return isinstance(value, str) and (value.startswith("//") or bool(SCHEME.match(value)))


def read_toml(path, raw=None):
    try:
        text = (raw if raw is not None else path.read_bytes()).decode("utf-8")
        return tomllib.loads(text)
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise Refusal(f"{path} is not valid UTF-8 TOML ({e}): fix it there.") from None


def load_manifest(course_dir):
    path = course_dir / "course.toml"
    if not path.is_file():
        raise Refusal(f"There is no course.toml in {course_dir}: add the course manifest there.")
    raw = path.read_bytes()
    manifest = read_toml(path, raw)
    if manifest.get("format") not in (MANIFEST_FORMAT, LEGACY_MANIFEST_FORMAT):
        raise Refusal(f'The course manifest must say format = "{MANIFEST_FORMAT}": add that line.')
    check_name("course", manifest.get("name"))
    units = manifest.get("unit", {})
    order = []
    for module in manifest.get("module", []):
        check_name("module", module.get("name"))
        for unit in module.get("units", []):
            check_name("unit", unit)
            if unit not in units:
                raise Refusal(
                    f"The unit {unit!r} is listed in module {module['name']!r} but has no "
                    f"[unit.{unit}] table: add one with its kind and path."
                )
            if unit in order:
                raise Refusal(f"The unit {unit!r} is listed twice: list each unit once.")
            order.append(unit)
    for unit in units:
        if unit not in order:
            raise Refusal(f"The unit {unit!r} has a [unit.{unit}] table but no module lists it: "
                          "list it in a module or remove the table.")
        kind = units[unit].get("kind")
        if kind not in KINDS:
            raise Refusal(
                f"The unit {unit!r} has source kind {kind!r}, which this builder does not know: "
                'set kind = "lectern-deck" or kind = "mdbook-chapter".'
            )
        where = units[unit].get("path")
        if not isinstance(where, str) or not where:
            raise Refusal(f"The unit {unit!r} has no path: set path to its directory in the course, "
                          f'for example path = "units/{unit}".')
        deck_dir = (course_dir / where).resolve()
        if not deck_dir.is_relative_to(course_dir.resolve()):
            raise Refusal(f"The unit {unit!r} has path {where!r}, which leaves the course directory: "
                          "set a path inside it.")
    books = manifest.get("book", {})
    if isinstance(books, dict):
        paths = {spec["path"] for spec in units.values() if spec["kind"] == "mdbook-chapter"}
        for where in books:
            if where not in paths:
                raise Refusal(
                    f"No chapter unit uses [book.{json.dumps(where)}] in course.toml: "
                    "match the table name to a chapter unit's path or remove the table."
                )
    theme = manifest.get("theme", DEFAULT_THEME)
    if not isinstance(theme, str) or not NAME.match(theme):
        raise Refusal(f"The course theme {theme!r} is not a Lectern theme name: set theme to a "
                      'bundled Lectern theme, such as theme = "base".')
    return raw, manifest, order


def check_deck(unit, deck_dir, where, theme):
    path = deck_dir / "deck.toml"
    if not path.is_file():
        raise Refusal(
            f"The unit {unit!r} has no deck.toml in {where}: add the deck's deck.toml there, or "
            "set the unit's path in course.toml to the directory that holds it."
        )
    deck = read_toml(path)
    if is_url(deck.get("asset_base")):
        raise Refusal(
            f"The unit {unit!r} sets asset_base to the URL {deck['asset_base']!r}, and a release "
            "must be self-contained: set asset_base to a local directory, or remove it."
        )
    reveal = deck.get("reveal", {})
    assets = reveal.get("assets", "cdn") if isinstance(reveal, dict) else "cdn"
    if deck.get("renderer", "reveal") == "reveal" and assets not in LOCAL_ASSETS:
        raise Refusal(
            f"The unit {unit!r} loads reveal.js from a CDN (its [reveal] assets is {assets!r}), "
            "and a release must be self-contained: set assets = \"vendored\" under [reveal] in "
            "its deck.toml."
        )
    if deck.get("theme", theme) != theme:
        raise Refusal(
            f"The unit {unit!r} sets theme {deck['theme']!r}, and its course names the theme "
            f"{theme!r}, which every unit shares: remove theme from its deck.toml, or set it to "
            f"{theme!r}."
        )


# The sealed path: nothing under sealed/ is ever read into a unit. Keys sit in its keys/.
SEALED_ROOT = Path("sealed")
SEALED = SEALED_ROOT / "keys"
# The built files the release check reads: pages as the text a reader meets (directive.readable),
# and plain text whole. Scripts and style sheets the renderers ship (reveal.js, mdBook's own)
# are not text a reader reads, nor are their own asset folders (Lectern's slides/assets/,
# mdBook's fonts/ and css/); the source check reads a book's own files whole.
PAGE_SUFFIXES = {".html", ".htm", ".xhtml", ".xht", ".svg", ".xml"}
XHTML_SUFFIXES = {".xhtml", ".xht"}
HTML_SUFFIXES = {".html", ".htm"}
TEXT_SUFFIXES = {".md", ".markdown", ".json", ".toml", ".txt", ".csv", ".yaml", ".yml"}
RENDERER_ASSETS = {"assets", "fonts", "css"}


def walk(top):
    """Every path under top, in a stable order, entering a linked directory as shutil.copytree
    does when it copies a unit. Each real directory is entered once, so a link loop ends."""
    seen = set()

    def visit(where):
        try:
            st = os.stat(where)
            names = sorted(os.listdir(where))
        except OSError:
            return
        if (st.st_dev, st.st_ino) in seen:
            return
        seen.add((st.st_dev, st.st_ino))
        for name in names:
            path = Path(where) / name
            yield path
            if path.is_dir():
                yield from visit(path)

    yield from visit(top)


def deck_files(deck_dir):
    """Every file a deck can read: everything under its directory, and each slide or partial
    path its deck.toml names, wherever it points."""
    found = list(walk(deck_dir))
    deck = read_toml(deck_dir / "deck.toml") if (deck_dir / "deck.toml").is_file() else {}
    for entry in list(deck.get("slides", []) or []) + list(deck.get("partials", []) or []):
        if isinstance(entry, str):
            target = deck_dir / entry.split("#", 1)[0]
            found.append(target)
            if target.is_dir():
                found += list(walk(target))
    return found


def chapter_files(unit, spec, course_dir, book):
    """(every file a chapter unit can read, the ones it publishes as text, its Markdown):
    the chapter, each file it includes at any depth, and everything in the book's directory,
    which the build copies whole. Check all potential assets before mdBook runs, even
    though only those used by the finished page or named in assets will ship."""
    book_dir, config, src, chapters = book
    chapter_paths = list(dict.fromkeys(
        Path(os.path.normpath((src / rng["chapter"]).absolute()))
        for rng in chapter.unit_ranges(unit, spec)))
    included = [path for chapter_path in chapter_paths
                for _, _, path in chapter.includes(chapter_path)]
    markdown = list(dict.fromkeys(chapter_paths + [p for p in included if p.is_file()]))
    # Check each link before walk enters it and before copytree loses its origin.
    others = []
    for path in walk(book_dir):
        if path.is_symlink() and not within(path, course_dir):
            raise Refusal(
                f"The unit {unit!r} has a link at {rel(path, course_dir)!r} that leaves the "
                "course directory: move the target inside the course or remove the link."
            )
        others.append(path)
    published = markdown + [p for p in others if p.suffix.lower() not in (".md", ".markdown")]
    return chapter_paths + included + others, published, markdown


def rel(path, course_dir):
    path = Path(os.path.normpath(path.absolute()))
    course = Path(os.path.normpath(course_dir.absolute()))
    return path.relative_to(course).as_posix() if path.is_relative_to(course) else str(path)


def within(path, top):
    """True when path, resolved, is top or lies under it. Each parent is compared with top as
    a file, never as text, so a file system that ignores case (`SEALED/` on a Mac) is no way
    around it."""
    try:
        real = Path(path).resolve()
    except (OSError, RuntimeError):
        return False
    for parent in [real, *real.parents]:
        try:
            if os.path.samefile(parent, top):
                return True
        except OSError:
            continue
    return False


def check_not_sealed(unit, spec, files, course_dir):
    """Refuse a unit that holds or sits in sealed/, or reads any file whose resolved path is
    under it: an include, a symlink, a slide or an extra file."""
    sealed = course_dir / SEALED_ROOT
    if not sealed.exists():
        return
    where = course_dir / spec["path"]
    if within(where, sealed) or within(sealed, where):
        raise Refusal(
            f"The unit {unit!r} has path {spec['path']!r}, which holds or sits in the sealed "
            f"path {SEALED_ROOT.as_posix()}/, and a renderer would read its keys: move the "
            "unit so neither holds the other.")
    for path in files:
        if within(path, sealed):
            raise Refusal(
                f"The unit {unit!r} reads {rel(path, course_dir)}, which is or leads to a file "
                f"under the sealed path {SEALED_ROOT.as_posix()}/, and nothing there is ever "
                "read into a unit: remove that include, link or file.")


def read_text(path):
    """A file's text for the key match. A file that is not UTF-8 is still read: each byte
    that is not decodes to U+FFFD, and the rest is matched. A binary file (a NUL byte in its
    first 8 KB: a picture, a font) is not text, and is never matched."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    return None if b"\0" in raw[:8192] else raw.decode("utf-8", errors="replace")


def load_keys(unit, course_dir):
    """A unit's sealed keys, {id: (answer, taught)}. A refusal never shows the file's text."""
    path = course_dir / SEALED / f"{unit}.toml"
    if not path.is_file():
        return {}
    where = f"{SEALED.as_posix()}/{unit}.toml"
    try:
        data = tomllib.loads(path.read_bytes().decode("utf-8"))
    except UnicodeDecodeError:
        raise Refusal(f"The key file of the unit {unit!r} ({where}) is not UTF-8: save it as "
                      "UTF-8.") from None
    except tomllib.TOMLDecodeError as e:
        line = re.search(r"at line (\d+)", str(e))
        at = f" at line {line.group(1)}" if line else ""
        raise Refusal(f"The key file of the unit {unit!r} ({where}) is not valid TOML{at}: "
                      "correct that line.") from None
    keys = {}
    questions = data.get("question", {})
    if not isinstance(questions, dict):
        raise Refusal(f"The key file of the unit {unit!r} ({where}) has no [question.ID] "
                      "tables: write each key as a [question.ID] table with an answer.")
    for qid, entry in questions.items():
        if not isinstance(entry, dict) or "answer" not in entry:
            raise Refusal(f"The key file of the unit {unit!r} ({where}) has a [question.{qid}] "
                          "with no answer: add answer = … to it.")
        taught = entry.get("taught", False)
        if not isinstance(taught, bool):
            raise Refusal(f"The key file of the unit {unit!r} ({where}) sets taught on "
                          f"[question.{qid}] to something other than true or false: set "
                          "taught = true or remove it.")
        if directive.unmatchable(entry["answer"]):
            raise Refusal(f"The key file of the unit {unit!r} ({where}) gives [question.{qid}] "
                          "an answer the builder cannot look for in the unit's text (a date or "
                          "time, true or false, or an empty text, list or table): write it as "
                          "text or a number.")
        keys[qid] = (entry["answer"], taught)
    return keys


def directives_of(unit, files, course_dir):
    """Every question in a unit's Markdown files, as (file, question), refusing a malformed
    directive with its file and line, and an id given twice across the files."""
    found, seen = [], {}
    for path in files:
        text = read_text(path)
        if text is None:
            continue
        where = rel(path, course_dir)
        try:
            questions = directive.parse(unit, text)
        except directive.DirectiveError as e:
            raise Refusal(f"The unit {unit!r} has a malformed question in {where} at line "
                          f"{e.line}: {e.message}") from None
        for q in questions:
            key = (where, q["line"])
            if q["id"] in seen and seen[q["id"]] != key:
                first = seen[q["id"]]
                raise Refusal(
                    f"The unit {unit!r} has the question id {q['id']!r} twice, in {first[0]} at "
                    f"line {first[1]} and in {where} at line {q['line']}: give each question in "
                    "a unit its own id.")
            if q["id"] not in seen:
                seen[q["id"]] = key
                found.append((where, q))
    return found


def directive_text(q):
    """What a question shows: its prompt, prediction and options' texts."""
    parts = [q["prompt"], q["predict"] or ""] + [o["text"] for o in q["options"]]
    return "\n".join(parts)


def exempt(q, answer):
    """A choice question's key is the id of one of its options, which every reader sees."""
    if q is None or q["kind"] != "choice":
        return False
    ids = {o["id"] for o in q["options"]}
    names = answer if isinstance(answer, list) else [answer]
    return bool(names) and all(isinstance(n, str) and n in ids for n in names)


def scan(unit, keys, questions, texts, where_built=None):
    """Refuse a key's text in texts ([(file, text)]), skipping a choice's option ids and, for
    a taught key, everything but its own directive."""
    by_id = {q["id"]: (f, q) for f, q in questions}
    for qid, (answer, taught) in sorted(keys.items()):
        f, q = by_id.get(qid, (None, None))
        if exempt(q, answer):
            continue
        if taught:
            if q is not None and directive.holds(directive_text(q), answer):
                raise Refusal(
                    f"The unit {unit!r} shows the key of question {qid!r} in its own directive "
                    f"in {f} at line {q['line']}, and a key never reaches a release: remove it "
                    f"from the directive; it belongs only in {SEALED.as_posix()}/{unit}.toml.")
            continue
        for name, text in texts:
            if directive.holds(text, answer, markdown=name.lower().endswith((".md", ".markdown"))):
                what = "built page" if where_built else "source"
                raise Refusal(
                    f"The unit {unit!r} has the key of question {qid!r} in its {what} {name}, "
                    "and a key's text never reaches a release: remove it there, or, when the "
                    "unit teaches that answer in its own words, set taught = true for the "
                    f"question in {SEALED.as_posix()}/{unit}.toml.")


def scan_sources(unit, keys, questions, texts):
    """The source check: a unit's keys against every file it publishes. A test turns it off to
    show the built-release check stands alone."""
    scan(unit, keys, questions, texts)


def check_key_files(course_dir, order):
    """Refuse a file in sealed/keys/ that is not {unit}.toml for a unit of the course: its keys
    would be checked against no unit, and a misspelled name would publish them."""
    keys_dir = course_dir / SEALED
    if not keys_dir.is_dir():
        return
    for path in sorted(keys_dir.iterdir()):
        # A name that starts with a dot (.gitkeep, .DS_Store, which Finder writes) is no key
        # file of anyone's.
        if path.name.startswith("."):
            continue
        if path.suffix != ".toml" or path.stem not in order:
            raise Refusal(
                f"The file {SEALED.as_posix()}/{path.name} names no unit of the course, so its "
                "keys would be checked against nothing: name it after its unit, as "
                f"{SEALED.as_posix()}/UNIT.toml, or remove it.")


def check_stray_keys(course_dir):
    """Refuse a .toml file under sealed/ outside sealed/keys/ (sealed/UNIT.toml,
    sealed/key/UNIT.toml): no key there is read, so a key in a directive would be published.
    Run after each unit's own sealed check, which names a unit placed under sealed/."""
    sealed = course_dir / SEALED_ROOT
    if sealed.is_dir():
        for path in sorted(sealed.rglob("*.toml")):
            if path.parent != course_dir / SEALED and not any(
                    p.startswith(".") for p in path.relative_to(sealed).parts):
                raise Refusal(
                    f"The file {rel(path, course_dir)} is a key file outside "
                    f"{SEALED.as_posix()}/, where no key is read, so its keys would be "
                    f"checked against nothing: move it to {SEALED.as_posix()}/UNIT.toml, "
                    "named after its unit.")


def check_sources(course_dir, manifest, order, books):
    """Before anything builds: nothing under sealed/ reaches a unit, every directive parses,
    and no unit's source holds one of its keys. Returns each unit's keys and questions."""
    check_key_files(course_dir, order)
    found = {}
    for unit in order:
        spec = manifest["unit"][unit]
        where = course_dir / spec["path"]
        if spec["kind"] == "mdbook-chapter":
            files, published, markdown = chapter_files(unit, spec, course_dir, books[unit])
        else:
            files = published = deck_files(where)
            markdown = [p for p in files if p.suffix in (".md", ".markdown") and p.is_file()]
        check_not_sealed(unit, spec, files, course_dir)
        keys = load_keys(unit, course_dir)
        questions = directives_of(unit, markdown, course_dir)
        texts, done = [], set()
        for path in published:
            real = path.resolve()
            if real in done or not path.is_file():
                continue
            done.add(real)
            # book.toml and deck.toml are never copied into a release; the built check reads
            # what they produce. Copied XHTML (.xhtml, .xht) is matched whole, whole with its
            # comments removed, and as read, including text split by markup. HTML is matched
            # as read and by the values of its inline scripts, data- attributes and event handlers,
            # never its markup, so a short key does not match a tag's number. An SVG is matched as read
            # only: a short key would match a coordinate.
            if path.name in ("book.toml", "deck.toml"):
                continue
            text = read_text(path)
            if text is None:
                continue
            name, suffix = rel(path, course_dir), path.suffix.lower()
            if suffix in XHTML_SUFFIXES:
                texts += [(name, text), (name, directive.without_comments(text))]
            if suffix in XHTML_SUFFIXES | HTML_SUFFIXES:
                texts.append((name, directive.readable(directive.without_comments(text))))
            if suffix in HTML_SUFFIXES:
                texts += [(name, value) for value in directive.author_values(text)]
            texts.append((name, directive.readable(text) if suffix in PAGE_SUFFIXES else text))
        scan_sources(unit, keys, questions, texts)
        found[unit] = (keys, questions)
    check_stray_keys(course_dir)
    return found


def unit_pages(unit_out):
    """A built chapter unit's pages in order, each (path relative to the unit, its chapter's
    source path in the course): its page, then each [[part]]'s (ledger #5364)."""
    unit_toml_ = tomllib.loads((unit_out / "unit.toml").read_text("utf-8"))
    return [(page["page"], page["chapter"]) for page in [unit_toml_] + unit_toml_.get("part", [])]


def built_questions(unit, unit_out, spec):
    """The questions the lift reads from a built unit: a deck's assembled.md, or each chapter
    page's <main> with no fence handling (a fence in HTML is text). A chapter's question
    carries the source path of its range's chapter, as `chapter`."""
    if spec["kind"] != "mdbook-chapter":
        try:
            return directive.parse(unit, (unit_out / "assembled.md").read_text("utf-8"), True)
        except directive.DirectiveError as e:
            raise Refusal(f"The unit {unit!r} builds a malformed question into its assembled.md "
                          f"at line {e.line}: {e.message}") from None
    found = []
    for name, source in unit_pages(unit_out):
        page = (unit_out / name).read_text("utf-8")
        start = page.find("<main")
        start = 0 if start < 0 else start
        end = page.find("</main>", start)
        text, offset = page[start:end if end >= 0 else len(page)], page[:start].count("\n")
        try:
            questions = directive.parse(unit, text, False)
        except directive.DirectiveError as e:
            raise Refusal(f"The unit {unit!r} builds a malformed question into its {name} at "
                          f"line {e.line + offset}: {e.message}") from None
        for q in questions:
            if any(q["id"] == other["id"] for other in found):
                raise Refusal(
                    f"The unit {unit!r} has the question {q['id']!r} on two of its pages: give "
                    "each question in a unit its own id, or change the ranges so only one page "
                    "holds it.")
            q["chapter"] = source
        found += questions
    return found


def check_built(root, manifest, order, found, used):
    """After the build, before anything is written: a directive falls in one unit only; a key
    names a question its unit declares; a self check has a key; and the BUILT release's text
    files, the copied manifest included, hold no unit's key. This last check stands alone: it
    reads only the built files and the keys."""
    owner, built = {}, {}
    for unit in order:
        spec = manifest["unit"][unit]
        built[unit] = questions = built_questions(unit, root / "unit" / unit, spec)
        if spec["kind"] != "mdbook-chapter":
            continue
        for q in questions:
            at = (q["chapter"], q["id"])
            if at in owner:
                line = next((sq["line"] for f, sq in found[unit][1] if sq["id"] == q["id"]),
                            q["line"])
                # The chapter as the unit names it, relative to the book's source directory.
                name = max((rng["chapter"] for rng in chapter.unit_ranges(unit, spec)
                            if q["chapter"].endswith("/" + rng["chapter"])), key=len)
                raise Refusal(
                    f"The question {q['id']!r} at line {line} of {name} falls in "
                    f"both the unit {owner[at]!r} and the unit {unit!r}, and two units of one "
                    "page never share a question: set their ranges (from, to) so they do not "
                    "overlap, or move the question out of the range they share.")
            owner[at] = unit
    for unit in order:
        keys = found[unit][0]
        ids = {q["id"] for q in built[unit]}
        for qid in sorted(keys):
            if qid not in ids:
                raise Refusal(
                    f"The unit {unit!r} has a key for the question {qid!r}, which the unit does "
                    f"not declare: remove [question.{qid}] from {SEALED.as_posix()}/{unit}.toml, "
                    "or declare the question.")
        for q in built[unit]:
            if "self" in q["checks"] and q["id"] not in keys:
                raise Refusal(
                    f"The exercise {q['id']!r} of the unit {unit!r} has check=self, which needs "
                    "a key the learner compares with after handing in: add [question."
                    f"{q['id']}] with an answer to {SEALED.as_posix()}/{unit}.toml.")
    check_release_text(root, manifest, order, {u: found[u][0] for u in order}, used)


# What the builder and the renderers write, never the author, and may match a short key by
# chance: unit.toml (versions, the theme's name), mdBook's toc.html and favicon, and the
# `@from` comments Lectern writes into assembled.md (`slide=1`). A chapter's page is read as
# its title and its <main>, the chapter's own text; mdBook's markup around it is skipped, and
# so are the builder's "Part 2 of 3" and its links to the other parts.
FROM = re.compile(r"^<!-- @from [^\n]*-->[ \t]*$", re.MULTILINE)


def generated(unit_out, path, pages):
    if path == unit_out / "unit.toml":
        return True
    if pages:
        # Each page's mdBook output sits under page/ or part/{n}/, with its toc.html.
        names = [page.relative_to(unit_out).parts for page in pages]
        folders = {unit_out.joinpath(*(name[:2] if name[0] == "part" else name[:1]))
                   for name in names}
        return (path in {folder / "toc.html" for folder in folders}
                or re.fullmatch(r"favicon-[0-9a-f]{8}\.(svg|png)", path.name) is not None)
    return False


PART_LINE = re.compile(r'\A(<main[^>]*>)\s*<p class="ikigai-learn-part">[^<]*</p>')
PART_LINKS = re.compile(r'<nav class="ikigai-learn-parts"(?:(?!</nav>).)*</nav>\s*(</main>)\Z', re.S)
PART_NUMBER = re.compile(r'^  "part": \d+$', re.MULTILINE)


def page_text(page, several):
    """A chapter page as the key match reads it: its <title> and its <main>, without what the
    builder adds to each page of a unit of `several`."""
    title = re.search(r"<title>(.*?)</title>", page, re.S | re.I)
    start = page.find("<main")
    end = page.find("</main>", start)
    main = page[start:end + len("</main>")] if 0 <= start < end else page
    if several:
        main = PART_LINKS.sub(r"\1", PART_LINE.sub(r"\1", main))
    return (title.group(1) if title else "") + "\n" + main


def check_release_text(root, manifest, order, keys_of, used):
    """Refuse a built release whose text files hold a key: each unit's built files and the
    course's copied manifest, against that unit's keys (a taught key aside, and a choice's
    option ids, which the built assembled deck or page declares)."""
    from markdown_it import MarkdownIt  # installed with Lectern, whose Python runs this
    manifest_files = sorted((root / "course").rglob("*"))
    for unit in order:
        unit_out = root / "unit" / unit
        keys = keys_of[unit]
        if not keys:
            continue
        spec = manifest["unit"][unit]
        questions = [("", q) for q in built_questions(unit, unit_out, spec)]
        pages = set()
        if spec["kind"] == "mdbook-chapter":
            pages = {unit_out / name for name, _ in unit_pages(unit_out)}
        texts = []
        for path in sorted(unit_out.rglob("*")) + sorted(used.get(unit, ())) + manifest_files:
            suffix = path.suffix.lower()
            parts = set(path.relative_to(root).parts[3:-1])
            if not path.is_file() or suffix not in TEXT_SUFFIXES | PAGE_SUFFIXES \
                    or parts & RENDERER_ASSETS or generated(unit_out, path, pages):
                continue
            text = read_text(path)
            if text is None:
                continue
            if path in pages:
                text = page_text(text, len(pages) > 1)
            elif path == unit_out / "sections.json":
                text = PART_NUMBER.sub("", text)
            elif path == unit_out / "assembled.md":
                text = FROM.sub("", text)
            if suffix in PAGE_SUFFIXES:
                text = directive.readable(text)
            texts.append((path.relative_to(root).as_posix(), text))
            if path == unit_out / "assembled.md":
                # Lectern puts the slides' text in a <script type="text/template">, which
                # readable() drops: match the deck as its slides show it, rendered.
                texts.append((path.relative_to(root).as_posix() + " (as its slides show it)",
                              directive.readable(MarkdownIt("commonmark").render(text))))
        scan(unit, {q: k for q, k in keys.items() if not k[1]}, questions, texts,
             where_built=True)


def lectern_pin():
    """The commit the installed Lectern came from, checked against LECTERN_COMMIT."""
    pin = os.environ.get("LECTERN_COMMIT", "")
    if not COMMIT.match(pin):
        raise Refusal(
            "LECTERN_COMMIT is not set to a full 40-character commit: set it to the Lectern "
            "commit tools/install_lectern.sh installed."
        )
    try:
        direct = json.loads(metadata.distribution("lectern-slides").read_text("direct_url.json") or "{}")
    except metadata.PackageNotFoundError:
        raise Refusal(
            "Lectern is not installed in this Python: run the builder with the Python of the "
            "environment tools/install_lectern.sh made."
        ) from None
    installed = direct.get("vcs_info", {}).get("commit_id")
    if installed is None:
        raise Refusal(
            "The installed Lectern does not record the commit it came from: reinstall it with "
            "tools/install_lectern.sh."
        )
    if installed != pin:
        raise Refusal(
            f"The installed Lectern is commit {installed}, not LECTERN_COMMIT {pin}: reinstall "
            "Lectern at LECTERN_COMMIT with tools/install_lectern.sh, or set LECTERN_COMMIT to "
            "the installed commit."
        )
    return pin


def lectern_command():
    exe = Path(sys.executable).parent / ("lectern.exe" if os.name == "nt" else "lectern")
    if not exe.is_file():
        raise Refusal(
            f"There is no lectern command beside {sys.executable}: run the builder with the "
            "Python of the environment tools/install_lectern.sh made."
        )
    return str(exe)


def run(cmd, env, unit):
    done = subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if done.returncode != 0:
        last = (done.stderr.strip().splitlines() or ["no message"])[-1]
        raise Refusal(
            f"Lectern failed on the unit {unit!r} ({cmd[1]}: {last}): fix the deck, then build again."
        )


def check_self_contained(unit, unit_dir, assets=()):
    """Refuse a built page that loads anything from another host."""
    for page in sorted(unit_dir.rglob("*")) + sorted(assets):
        if not page.is_file() or page.suffix.lower() not in (".html", ".htm", ".xhtml", ".xht", ".css", ".js", ".mjs", ".svg"):
            continue
        found = REMOTE.search(page.read_text("utf-8", errors="replace"))
        if found:
            url = next(g for g in found.groups() if g)
            if assets:
                raise Refusal(f"The unit {unit!r} {chapter_assets.remote_load(url)}")
            raise Refusal(
                f"The unit {unit!r} builds a page that loads {url} from another host, and a "
                "release must be self-contained: remove that load from the deck, or build with a "
                "Lectern that copies it into the release."
            )


def build(course_dir, release, out_dir, pdf):
    check_release(release)
    raw, manifest, order = load_manifest(course_dir)
    theme = manifest.get("theme", DEFAULT_THEME)
    books = {}
    published = {}
    linked = {}
    leads = set()
    for unit in order:
        spec = manifest["unit"][unit]
        where = spec["path"]
        if spec["kind"] == "mdbook-chapter":
            published[unit] = chapter.published_address(unit, manifest, where)
            linked[unit] = chapter.linked_addresses(unit, manifest, where)
            books[unit] = chapter.check_book(unit, spec, course_dir, where, read_toml)
        else:
            check_deck(unit, course_dir / where, where, theme)
    found = check_sources(course_dir, manifest, order, books)
    pin = lectern_pin()
    lectern = lectern_command()
    # Checked before anything builds; the theme resolves through the installed Lectern.
    mdbook = chapter.mdbook_command() if books else None
    if books:
        chapter.theme_tokens(theme)
    final = out_dir.resolve() / release
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        # Build beside, check, then move into place: a refused build writes nothing.
        root = scratch / "release"
        course_out = root / "course" / manifest["name"]
        course_out.mkdir(parents=True)
        (course_out / "manifest.toml").write_bytes(raw)
        # An empty user config, so nothing outside the tag changes the build.
        env = dict(os.environ, XDG_CONFIG_HOME=str(scratch / "config"), HOME=str(scratch))
        assets = root / "assets" / manifest["name"]
        shared = {}
        used = {}
        # The runnable code blocks (tools/runnable.py): one list of sessions, replayed once
        # the release is built and checked, before anything is moved into place.
        sessions = []
        manual = []
        for unit in order:
            spec = manifest["unit"][unit]
            unit_out = root / "unit" / unit
            if unit in books:
                unit_out.mkdir(parents=True)
                book_assets = shared.setdefault(books[unit][0].resolve(), assets / unit)
                ranges = []
                pages, used[unit] = chapter.build_chapter(
                    unit, spec, course_dir, scratch, unit_out, theme, mdbook, env, books[unit],
                    book_assets, published[unit], linked[unit], leads, ranges)
                for number, (rng, ids) in enumerate(ranges, 1):
                    cells = []
                    transcripts = runnable.chapter_blocks(
                        unit, course_dir, books[unit][2], rng, ids, number, len(ranges), cells)
                    sessions += runnable.sessions_of(transcripts, cells)
                    manual += [b for b in transcripts + cells
                               if b.decl == "manual" and not getattr(b, "earlier", False)]
                (unit_out / "unit.toml").write_text(chapter.unit_toml(theme, pages), "utf-8")
                check_self_contained(unit, unit_out, used[unit])
                continue
            deck = scratch / "unit" / unit
            shutil.copytree(course_dir / spec["path"], deck)
            unit_out.mkdir(parents=True)
            run([lectern, "assemble", str(deck), "-o", str(unit_out / "assembled.md")], env, unit)
            blocks = runnable.deck_blocks(unit, course_dir / spec["path"],
                                          unit_out / "assembled.md", course_dir)
            sessions += runnable.sessions_of([b for b in blocks if b.kind == "transcript"],
                                             [b for b in blocks if b.kind == "cell"])
            manual += [b for b in blocks if b.decl == "manual"]
            run([lectern, "build", str(deck), "-t", theme, "-o", str(unit_out / "slides")],
                env, unit)
            outline = scratch / "outline" / unit
            run([lectern, "build", str(deck), "-t", theme, "-f", "outline", "-o", str(outline)],
                env, unit)
            shutil.copyfile(outline / "outline.md", unit_out / "outline.md")
            if pdf:
                run([lectern, "build", str(deck), "-t", theme, "-f", "pdf", "-o", str(unit_out / "handout")],
                    env, unit)
            kind = spec["kind"]
            (unit_out / "unit.toml").write_text(
                f'kind = "{kind}"\nlectern = "{pin}"\ntheme = "{theme}"\n', "utf-8")
            check_self_contained(unit, unit_out)
        check_built(root, manifest, order, found, used)
        replayed = runnable.replay(sessions)
        for part in ("course", "unit", "assets"):
            if not (root / part).is_dir():
                continue
            for built in sorted((root / part).iterdir()):
                target = final / part / built.name
                if target.exists():
                    shutil.rmtree(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(built), str(target))
    for line in runnable.report(replayed, manual):
        print(line)
    if leads:
        # No request is made: the author checks that each page exists.
        print("build_release: chapter links lead to these pages beside the book, "
              "which the builder did not check; open each to see that it exists:")
        for address in sorted(leads):
            print(f"  {address}")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("course_dir", type=Path)
    parser.add_argument("release")
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--pdf", action="store_true",
                        help="also build the PDF handout (needs Playwright and Chromium)")
    args = parser.parse_args(argv)
    try:
        build(args.course_dir, args.release, args.out_dir, args.pdf)
    except Refusal as refusal:
        print(f"build_release: {refusal}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
