"""The `mdbook-chapter` source kind: one chapter of an mdBook book, or a range of it, as a unit.

tools/build_release.py calls this for every unit whose kind is `mdbook-chapter`. mdBook runs
only here, in the builder, at a PINNED version (MDBOOK_VERSION, installed beside lectern by
tools/install_lectern.sh, or named by MDBOOK), never in an endpoint.

The chapter is built as a book of one: the book's directory is copied, its SUMMARY.md is
replaced by one entry naming the chapter, and mdBook builds it with search, print and the
Rust playground's Run button turned off (each would add a page, a load or a request to
another host that a unit does not need). The course's Lectern theme is mapped onto mdBook's
variables by the one table in tools/lectern-mdbook-theme.toml and added as the last
additional-css, and the cascade the built page is served in is measured against WCAG 2.2 AA
the way ikigai-tutorial's `crates/book-a11y` measures its Books.

A unit that names `from` (and optionally `to`) keeps only the chapter from the heading
anchored `from` up to, but not including, the heading anchored `to`; its sections cover only
that range.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from html.parser import HTMLParser
from importlib.resources import files
from pathlib import Path

# The mdBook every release builds with. A release must rebuild byte for byte at its tag
# for years, so the version is pinned, unlike ikigai-tutorial's CI (which takes the newest
# mdBook on purpose, to find breakage early). 0.5.4 is the newest release (2026-07-06) and
# the one ikigai-tutorial's Books are measured on (its book.toml says so); 0.5 names its
# static files by content hash, so a page and its assets change together.
MDBOOK_VERSION = "0.5.4"

HERE = Path(__file__).resolve().parent
THEME_MAP = HERE / "lectern-mdbook-theme.toml"
THEME_FILE = "ikigai-learn-theme.css"
# The mdBook theme classes a page can be served under, and the no-script fallback.
THEMES = (".light", ".rust", ".coal", ".navy", ".ayu")
SELECTOR = "html.light, html.rust, html.coal, html.navy, html.ayu, html:not(.js)"
# The rules mdBook sets outside its variables: the type and the code block. Every syntax
# token takes the code color (bold or italic keeps the distinction), so the one pair
# --ikigai-code-fg on --ikigai-code-bg is the whole of code contrast, as on a slide.
THEME_RULES = """
html { font-family: var(--ikigai-font-body); }
body { line-height: var(--ikigai-lh-body); }
:root .content h1, :root .content h2, :root .content h3,
:root .content h4, :root .content h5, :root .content h6 {
    font-family: var(--ikigai-font-display); line-height: var(--ikigai-lh-tight);
}
:root .content h1 { font-size: var(--ikigai-fs-h1); }
:root .content h2 { font-size: var(--ikigai-fs-h2); }
:root pre code.hljs, :root pre > code {
    background: var(--ikigai-code-bg); color: var(--ikigai-code-fg);
}
:root pre [class*="hljs-"] { color: inherit; background: transparent; }
:root pre .hljs-keyword, :root pre .hljs-title, :root pre .hljs-built_in,
:root pre .hljs-type { font-weight: bold; }
:root pre .hljs-comment, :root pre .hljs-quote { font-style: italic; }
:root :not(pre) > code { background: transparent; color: var(--inline-code-color); }
/* One course, one theme: the theme menu has nothing to choose. */
#mdbook-theme-toggle, #theme-toggle { display: none; }
"""

AA_TEXT = 4.5       # WCAG 2.2 SC 1.4.3
AA_COMPONENT = 3.0  # WCAG 2.2 SC 1.4.11
# The pairs a reader of a chapter page meets: ikigai-tutorial's book-a11y list, without the
# search pairs (search is off on a unit page), plus the code block.
PAIRS = (
    ("--fg", "--bg", AA_TEXT, "body text"),
    ("--links", "--bg", AA_TEXT, "a link in the text"),
    ("--inline-code-color", "--bg", AA_TEXT, "inline code"),
    ("--fg", "--quote-bg", AA_TEXT, "text in a blockquote"),
    ("--links", "--quote-bg", AA_TEXT, "a link inside a blockquote"),
    ("--inline-code-color", "--quote-bg", AA_TEXT, "inline code inside a blockquote"),
    ("--fg", "--table-header-bg", AA_TEXT, "a table header"),
    ("--fg", "--table-alternate-bg", AA_TEXT, "every other table row"),
    ("--sidebar-fg", "--sidebar-bg", AA_TEXT, "a chapter title in the sidebar"),
    ("--sidebar-active", "--sidebar-bg", AA_TEXT, "the chapter you are on, in the sidebar"),
    ("--sidebar-non-existant", "--sidebar-bg", AA_TEXT, "a draft chapter in the sidebar"),
    ("--icons", "--bg", AA_COMPONENT, "the sidebar and copy buttons (a UI component, so 3:1)"),
    ("--ikigai-code-fg", "--ikigai-code-bg", AA_TEXT, "a code block"),
)
# A heading anchor must be a key in a urn:iki:learn: name, as the crate's keys are.
ANCHOR = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class Refusal(Exception):
    """A release this builder will not write; the message is the sentence to show.
    tools/build_release.py raises and catches this same class."""


# --- the pinned mdBook ------------------------------------------------------------------

def mdbook_command():
    """The mdBook to run, checked against MDBOOK_VERSION."""
    beside = Path(sys.executable).parent / "mdbook"
    exe = os.environ.get("MDBOOK") or (str(beside) if beside.is_file() else None)
    if not exe:
        raise Refusal(
            f"There is no mdbook beside {sys.executable} and MDBOOK is not set: install mdBook "
            f"{MDBOOK_VERSION} with tools/install_lectern.sh (or tools/install_mdbook.sh, and "
            "set MDBOOK to it)."
        )
    try:
        done = subprocess.run([exe, "--version"], capture_output=True, text=True, check=False)
        found = done.stdout.strip()
    except OSError:
        found = ""
    if found != f"mdbook v{MDBOOK_VERSION}":
        raise Refusal(
            f"The mdbook at {exe} is {found or 'not runnable'!r}, not mdbook v{MDBOOK_VERSION}: "
            f"install mdBook {MDBOOK_VERSION} with tools/install_lectern.sh, or set MDBOOK to an "
            f"mdBook {MDBOOK_VERSION}."
        )
    return exe


# --- the course theme -------------------------------------------------------------------

def strip_comments(text):
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def declarations(body):
    out = {}
    for part in body.split(";"):
        name, sep, value = part.partition(":")
        name = name.strip()
        if sep and name.startswith("--"):
            out[name] = value.strip()
    return out


def lectern_theme_css(theme):
    resource = files("lectern").joinpath("themes", f"{theme}.css")
    return resource.read_text("utf-8") if resource.is_file() else None


def theme_tokens(theme):
    """A bundled Lectern theme's tokens from its `:root`, base.css filling any it omits."""
    tokens = {}
    for name in ("base", theme):
        css = lectern_theme_css(name)
        if css is None:
            raise Refusal(
                f"The course names the theme {theme!r}, which is not a theme bundled with the "
                "installed Lectern: set theme in course.toml to a bundled Lectern theme, such "
                'as theme = "base".'
            )
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", strip_comments(css)):
            if ":root" in [s.strip() for s in selectors.split(",")]:
                tokens.update(declarations(body))
    return tokens


def px(value):
    found = re.fullmatch(r"\s*([0-9.]+)px\s*", value or "")
    return float(found.group(1)) if found else None


def theme_values(theme):
    """mdBook variable -> value, through the one mapping table."""
    table = tomllib.loads(THEME_MAP.read_text("utf-8"))
    tokens = theme_tokens(theme)
    values = {var: tokens[token] for var, token in table["variables"].items()}
    for var, (num, den) in table["ratios"].items():
        a, b = px(tokens.get(num)), px(tokens.get(den))
        if a is None or not b:
            raise Refusal(
                f"The theme {theme!r} does not give {num} and {den} in px, which the chapter "
                "mapping needs: choose a theme that does, or fix the theme."
            )
        values[var] = f"{a / b:.3f}em"
    bg = parse_color(values["--bg"])
    values["--color-scheme"] = "dark" if bg and luminance(bg) < 0.5 else "light"
    return values


def theme_css(theme):
    values = theme_values(theme)
    lines = [f"/* ikigai-learn: the Lectern theme {theme!r} on mdBook {MDBOOK_VERSION}, "
             "from tools/lectern-mdbook-theme.toml. Generated; do not edit. */",
             f"{SELECTOR} {{"]
    lines += [f"    {var}: {value};" for var, value in values.items()]
    lines.append("}")
    return "\n".join(lines) + "\n" + THEME_RULES.lstrip("\n")


# --- contrast, as ikigai-tutorial's book-a11y measures it ------------------------------

def parse_color(value):
    """An sRGB color as (r, g, b, a), r g b in 0-255 and a in 0-1, or None."""
    v = (value or "").strip().lower()
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) not in (6, 8) or not re.fullmatch(r"[0-9a-f]+", h):
            return None
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)
    found = re.fullmatch(r"(rgba?|hsla?)\(([^)]*)\)", v)
    if not found:
        return None
    parts = [p for p in re.split(r"[\s,/]+", found.group(2).strip()) if p]
    if len(parts) not in (3, 4):
        return None

    def num(p, scale):
        return float(p[:-1]) * scale / 100 if p.endswith("%") else float(p)
    try:
        a = num(parts[3], 1) if len(parts) == 4 else 1.0
        if found.group(1).startswith("rgb"):
            r, g, b = (num(p, 255) for p in parts[:3])
        else:
            h = float(parts[0].removesuffix("deg")) % 360
            s, l = num(parts[1], 1), num(parts[2], 1)
            c = (1 - abs(2 * l - 1)) * s
            x = c * (1 - abs((h / 60) % 2 - 1))
            m = l - c / 2
            r, g, b = [(c, x, 0), (x, c, 0), (0, c, x), (0, x, c), (x, 0, c), (c, 0, x)][int(h // 60) % 6]
            r, g, b = ((r + m) * 255, (g + m) * 255, (b + m) * 255)
    except ValueError:
        return None
    return (round(r), round(g), round(b), max(0.0, min(1.0, a)))


def over(fg, bg):
    """fg composited over an opaque bg."""
    a = fg[3]
    return tuple(round(fg[i] * a + bg[i] * (1 - a)) for i in range(3)) + (1.0,)


def luminance(c):
    def lin(v):
        v = v / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def ratio(fg, bg):
    a, b = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def palette(sheets):
    """Theme class -> custom property -> value, later sheets winning, as the cascade does
    for whole declarations. Grouped selectors declare for each part."""
    out = {}
    for css in sheets:
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", strip_comments(css)):
            decls = declarations(body)
            if not decls:
                continue
            for sel in selectors.split(","):
                sel = sel.strip()
                for theme in THEMES:
                    if sel in (theme, f"html{theme}", f":root{theme}"):
                        out.setdefault(theme, {}).update(decls)
    return out


def resolve(values, name, depth=0):
    value = values.get(name)
    if value is None or depth > 8:
        return None
    found = re.fullmatch(r"\s*var\(\s*(--[\w-]+)\s*(?:,[^)]*)?\)\s*", value)
    return resolve(values, found.group(1), depth + 1) if found else parse_color(value)


def contrast_findings(sheets):
    """Every pair, in every theme class, that does not clear its floor."""
    found = []
    pal = palette(sheets)
    for theme in THEMES:
        values = pal.get(theme, {})
        page = resolve(values, "--bg")
        for fg_name, bg_name, floor, what in PAIRS:
            fg, bg = resolve(values, fg_name), resolve(values, bg_name)
            if not (fg and bg and page):
                found.append((theme, fg_name, bg_name, None, floor, what))
                continue
            ground = over(bg, over(page, (255, 255, 255, 1.0)))
            measured = ratio(over(fg, ground), ground)
            if measured < floor:
                found.append((theme, fg_name, bg_name, measured, floor, what))
    return found


def stylesheets(page_path, text):
    """The page's stylesheets, in the order the page links them (the cascade's order)."""
    sheets = []
    for href in re.findall(r"<link\b[^>]*\brel=\"stylesheet\"[^>]*\bhref=\"([^\"]+)\"", text):
        path = (page_path.parent / href).resolve()
        if path.is_file():
            sheets.append(path.read_text("utf-8", errors="replace"))
    return sheets


# --- the book and the chapter -----------------------------------------------------------

def summary_title(summary, chapter):
    """The chapter's title as SUMMARY.md links it, or None when it does not."""
    for title, target in re.findall(r"\[([^\]]*)\]\(\s*<?([^)>\s]+)>?\s*\)", summary):
        if target.split("#")[0].removeprefix("./") == chapter:
            return title
    return None


def is_url(value):
    return isinstance(value, str) and (value.startswith("//") or bool(re.match(r"^[A-Za-z][A-Za-z0-9+.-]+:", value)))


def check_book(unit, spec, course_dir, where, read_toml):
    """Refuse, before anything builds, a chapter unit this builder cannot build as asked.
    Returns (book directory, its config, the chapter's source directory, the title)."""
    book_dir = course_dir / where
    path = book_dir / "book.toml"
    if not path.is_file():
        raise Refusal(
            f"The unit {unit!r} has no book.toml in {where}: set the unit's path in "
            "course.toml to the book's directory, the one that holds book.toml."
        )
    chapter = spec.get("chapter")
    if not isinstance(chapter, str) or not chapter.endswith(".md"):
        raise Refusal(
            f"The unit {unit!r} names no chapter: set chapter to the chapter's path as the "
            'book\'s SUMMARY.md links it, for example chapter = "intro.md".'
        )
    for key in ("from", "to"):
        if key in spec and not (isinstance(spec[key], str) and ANCHOR.match(spec[key])):
            raise Refusal(
                f"The unit {unit!r} sets {key} to {spec[key]!r}, which is not a heading anchor: "
                f"set {key} to the id of one of the chapter's headings, as its page shows it."
            )
    config = read_toml(path)
    html_out = config.get("output", {}).get("html", {})
    if html_out.get("mathjax-support"):
        raise Refusal(
            f"The unit {unit!r} is in a book that enables MathJax, which mdBook loads from a "
            "CDN, and a release must be self-contained: set mathjax-support = false under "
            "[output.html] in its book.toml, or write the math another way."
        )
    for key in ("additional-js", "additional-css"):
        for item in html_out.get(key, []) or []:
            if is_url(item):
                raise Refusal(
                    f"The unit {unit!r} is in a book whose {key} loads {item} from another "
                    f"host, and a release must be self-contained: copy it into the book and "
                    f"list its path in {key}."
                )
    src = book_dir / config.get("book", {}).get("src", "src")
    summary = src / "SUMMARY.md"
    title = summary_title(summary.read_text("utf-8"), chapter) if summary.is_file() else None
    if title is None:
        raise Refusal(
            f"The unit {unit!r} names the chapter {chapter!r}, which the book's SUMMARY.md "
            "does not link: set chapter to a path SUMMARY.md links."
        )
    if not (src / chapter).is_file():
        raise Refusal(
            f"The unit {unit!r} names the chapter {chapter!r}, which is not a file in the "
            "book: set chapter to a path SUMMARY.md links."
        )
    return book_dir, config, src, title


class Headings(HTMLParser):
    """The headings inside <main>: (level, id, text, start offset of the tag)."""

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.lines = [0]
        for line in text.split("\n"):
            self.lines.append(self.lines[-1] + len(line) + 1)
        self.in_main = False
        self.current = None
        self.found = []
        self.feed(text)

    def at(self):
        line, col = self.getpos()
        return self.lines[line - 1] + col

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main = True
        elif self.in_main and re.fullmatch(r"h[1-6]", tag):
            self.current = [int(tag[1]), dict(attrs).get("id"), "", self.at()]

    def handle_endtag(self, tag):
        if tag == "main":
            self.in_main = False
        elif self.current and tag == f"h{self.current[0]}":
            self.current[2] = " ".join(self.current[2].split())
            self.found.append(tuple(self.current))
            self.current = None

    def handle_data(self, data):
        if self.current:
            self.current[2] += data


def cut(unit, chapter, text, start, end):
    """The page with <main> holding only [start, end), and the headings it keeps."""
    headings = Headings(text).found
    ids = [h[1] for h in headings]
    for name in (start, end):
        if name is not None and name not in ids:
            have = ", ".join(i for i in ids if i) or "none"
            raise Refusal(
                f"The unit {unit!r} names the anchor {name!r}, which is not a heading of "
                f"{chapter}: set from and to to its heading anchors ({have})."
            )
    lo = ids.index(start) if start is not None else 0
    hi = ids.index(end) if end is not None else len(headings)
    if hi <= lo:
        raise Refusal(
            f"The unit {unit!r} has a range from {start!r} to {end!r}, but {end!r} does not "
            f"come after {start!r} in {chapter}: set from to the earlier anchor and to to a "
            "later one."
        )
    kept = headings[lo:hi]
    if start is None and end is None:
        return text, kept
    main_open = text.index(">", text.index("<main")) + 1
    main_close = text.index("</main>")
    first = headings[lo][3]
    last = headings[hi][3] if hi < len(headings) else main_close
    return text[:main_open] + "\n" + text[first:last] + text[main_close:], kept


def build_chapter(unit, spec, course_dir, scratch, unit_out, theme, mdbook, env, book):
    """Build one chapter unit into unit_out/page/ and write its sections. Returns the page's
    path under unit_out."""
    book_dir, config, src, title = book
    chapter = spec["chapter"]
    work = scratch / "book" / unit
    shutil.copytree(book_dir, work)
    work_src = work / config.get("book", {}).get("src", "src")
    # A book of one: SUMMARY.md names only the chapter, as a prefix chapter (unnumbered).
    (work_src / "SUMMARY.md").write_text(f"# Summary\n\n[{title}]({chapter})\n", "utf-8")
    (work / THEME_FILE).write_text(theme_css(theme), "utf-8")
    html_out = config.get("output", {}).get("html", {})
    css = list(html_out.get("additional-css", []) or []) + [THEME_FILE]
    out = scratch / "built" / unit
    menv = dict(
        env,
        MDBOOK_BUILD__BUILD_DIR=str(out),
        MDBOOK_OUTPUT__HTML__ADDITIONAL_CSS=json.dumps(css),
        MDBOOK_OUTPUT__HTML__SEARCH__ENABLE="false",
        MDBOOK_OUTPUT__HTML__PRINT__ENABLE="false",
        MDBOOK_OUTPUT__HTML__PLAYGROUND__RUNNABLE="false",
    )
    done = subprocess.run([mdbook, "build", str(work)], env=menv, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, text=True)
    if done.returncode != 0:
        last = (done.stderr.strip().splitlines() or ["no message"])[-1]
        raise Refusal(
            f"mdBook failed on the unit {unit!r} (build: {last}): fix the book, then build again."
        )
    if (out / "html").is_dir():  # a book with more than one output backend
        out = out / "html"
    stem = Path(chapter)
    page_rel = (stem.parent / "index.html") if stem.stem.lower() == "readme" else stem.with_suffix(".html")
    page = out / page_rel
    for extra in ("index.html", "404.html", "print.html", ".nojekyll"):
        if (out / extra).exists() and out / extra != page:
            (out / extra).unlink()
    text = page.read_text("utf-8")
    text, kept = cut(unit, chapter, text, spec.get("from"), spec.get("to"))
    page.write_text(text, "utf-8")
    for level, anchor, heading, _ in kept:
        if not anchor or not ANCHOR.match(anchor):
            raise Refusal(
                f"The unit {unit!r} has the heading {heading!r} with the anchor {anchor!r}, "
                "which cannot be a key in a urn:iki:learn: name: give the heading an ASCII "
                "id with {#an-id} after it in the chapter."
            )
    findings = contrast_findings(stylesheets(page, text))
    if findings:
        theme_class, fg, bg, measured, floor, what = findings[0]
        got = "cannot be measured" if measured is None else f"is {measured:.2f}:1"
        raise Refusal(
            f"The course theme {theme!r} fails WCAG 2.2 AA contrast on the chapter page of "
            f"the unit {unit!r}: {fg} on {bg} ({what}, {theme_class}) {got}, needs "
            f"{floor:.1f}:1: choose a theme whose pairs pass, or change the mapping in "
            "tools/lectern-mdbook-theme.toml."
        )
    shutil.copytree(out, unit_out / "page")
    source = (Path(where_of(book_dir, course_dir)) / work_src.relative_to(work) / chapter).as_posix()
    sections = [
        {"anchor": anchor, "level": level, "heading": heading, "source": source}
        for level, anchor, heading, _ in kept
    ]
    (unit_out / "sections.json").write_text(json.dumps(sections, indent=1, ensure_ascii=False) + "\n", "utf-8")
    return ("page" / page_rel).as_posix(), source


def where_of(book_dir, course_dir):
    return book_dir.resolve().relative_to(course_dir.resolve()).as_posix()


def unit_toml(spec, theme, page, source):
    lines = ['kind = "mdbook-chapter"', f'mdbook = "{MDBOOK_VERSION}"', f'theme = "{theme}"',
             f"chapter = {json.dumps(source)}", f"page = {json.dumps(page)}"]
    for key in ("from", "to"):
        if key in spec:
            lines.append(f'{key} = "{spec[key]}"')
    return "\n".join(lines) + "\n"

