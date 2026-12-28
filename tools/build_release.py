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
    {out}/{release}/unit/{unit}/page/               the chapter's page and its assets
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
nobody here controls). A refused build writes nothing.

Run it with the Python of the environment tools/install_lectern.sh made, with LECTERN_COMMIT
set to the commit installed there:

    LECTERN_COMMIT=<commit> VENV/bin/python tools/build_release.py COURSE_DIR RELEASE OUT_DIR [--pdf]

and, when the course has a chapter unit, mdBook 0.5.4 beside lectern
(tools/install_lectern.sh puts it there) or named by MDBOOK.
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
    r"""<(?:script|img|iframe|audio|video|source|track|embed|object)\b[^>]*?\s(?:src|data)\s*=\s*["']?((?:https?:)?//[^"'\s>]+)"""
    r"""|<link\b[^>]*?\shref\s*=\s*["']?((?:https?:)?//[^"'\s>]+)"""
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


SEALED = Path("sealed") / "keys"
DIRECTIVE = re.compile(r"<!--\s*@(question|key)\b(.*?)-->", re.S)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def directives(text):
    """Each `<!-- @question … -->` or `<!-- @key … -->` outside fenced code: (line, word, body)."""
    out, fence, kept = [], None, []
    for line in text.split("\n"):
        m = FENCE.match(line)
        if fence is None and m:
            fence = m.group(1)
            kept.append("")
        elif fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                    and not line.strip().strip(fence[0]):
                fence = None
            kept.append("")
        else:
            kept.append(line)
    plain = "\n".join(kept)
    for m in DIRECTIVE.finditer(plain):
        out.append((plain.count("\n", 0, m.start()) + 1, m.group(1), m.group(2)))
    return out


def check_keys_sealed(course_dir, manifest, order):
    """Refuse a unit source that carries a key, or a unit that could ship the sealed path."""
    sealed = (course_dir / SEALED).resolve()
    seen = set()
    for unit in order:
        spec = manifest["unit"][unit]
        where = (course_dir / spec["path"]).resolve()
        if where.is_relative_to(sealed.parent) or sealed.is_relative_to(where):
            raise Refusal(
                f"The unit {unit!r} has path {spec['path']!r}, which holds or sits in the sealed "
                f"path {SEALED.as_posix()}/, and a renderer would read its keys: move the keys "
                "or the unit so neither holds the other.")
        if spec["kind"] == "mdbook-chapter":
            files = [where / "src" / spec.get("chapter", "")]
        else:
            files = sorted(where.rglob("*.md"))
        keys_path = sealed / f"{unit}.toml"
        keys = read_toml(keys_path).get("question", {}) if keys_path.is_file() else {}
        for path in files:
            if path in seen or not path.is_file():
                continue
            seen.add(path)
            ids = {}
            rel = path.relative_to(course_dir.resolve()).as_posix()
            for line, word, body in directives(path.read_text("utf-8")):
                if word == "key":
                    raise Refusal(
                        f"The unit {unit!r} has a @key directive in {rel} at line {line}, and "
                        "a key never reaches a deck, a chapter or a release: remove it and put "
                        f"the key in {SEALED.as_posix()}/{unit}.toml.")
                qid = re.search(r"\bid=(\S+)", body)
                if not qid:
                    continue
                qid = qid.group(1)
                if qid in ids:
                    raise Refusal(
                        f"The unit {unit!r} has the question id {qid!r} twice in {rel}, at lines "
                        f"{ids[qid]} and {line}, and two units of one page never share an id: "
                        "give each question its own id.")
                ids[qid] = line
                answer = keys.get(qid, {}).get("answer") if isinstance(keys.get(qid), dict) else None
                kind = re.search(r"\bkind=(\S+)", body)
                if isinstance(answer, str) and answer.strip() and not (kind and kind.group(1) == "choice") \
                        and answer.strip().casefold() in body.casefold():
                    raise Refusal(
                        f"The unit {unit!r} shows the key of question {qid!r} in its directive in "
                        f"{rel} at line {line}, and a key never reaches published HTML: remove it "
                        "from the directive; it belongs only in "
                        f"{SEALED.as_posix()}/{unit}.toml.")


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


def check_self_contained(unit, unit_dir):
    """Refuse a built page that loads anything from another host."""
    for page in sorted(unit_dir.rglob("*")):
        if page.suffix not in (".html", ".htm", ".css", ".js", ".mjs"):
            continue
        found = REMOTE.search(page.read_text("utf-8", errors="replace"))
        if found:
            url = next(g for g in found.groups() if g)
            raise Refusal(
                f"The unit {unit!r} builds a page that loads {url} from another host, and a "
                "release must be self-contained: remove that load from the deck, or build with "
                "a Lectern that copies it into the release."
            )


def build(course_dir, release, out_dir, pdf):
    check_release(release)
    raw, manifest, order = load_manifest(course_dir)
    theme = manifest.get("theme", DEFAULT_THEME)
    books = {}
    for unit in order:
        spec = manifest["unit"][unit]
        where = spec["path"]
        if spec["kind"] == "mdbook-chapter":
            books[unit] = chapter.check_book(unit, spec, course_dir, where, read_toml)
        else:
            check_deck(unit, course_dir / where, where, theme)
    check_keys_sealed(course_dir, manifest, order)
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
        for unit in order:
            spec = manifest["unit"][unit]
            unit_out = root / "unit" / unit
            if unit in books:
                unit_out.mkdir(parents=True)
                page, source = chapter.build_chapter(
                    unit, spec, course_dir, scratch, unit_out, theme, mdbook, env, books[unit])
                (unit_out / "unit.toml").write_text(
                    chapter.unit_toml(spec, theme, page, source), "utf-8")
                check_self_contained(unit, unit_out)
                continue
            deck = scratch / "unit" / unit
            shutil.copytree(course_dir / spec["path"], deck)
            unit_out.mkdir(parents=True)
            run([lectern, "assemble", str(deck), "-o", str(unit_out / "assembled.md")], env, unit)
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
        for part in ("course", "unit"):
            for built in sorted((root / part).iterdir()):
                target = final / part / built.name
                if target.exists():
                    shutil.rmtree(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(built), str(target))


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
