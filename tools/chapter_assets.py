"""Relocate mdBook loads while keeping each unit's navigation beside its page."""
import filecmp
import hashlib
import os
import re
import shutil
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import tinycss2
from pygments.lexers import JavascriptLexer
from pygments.token import Comment, String, Whitespace
from tinycss2.serializer import serialize_string_value


class AssetError(Exception):
    """A chapter dependency the builder cannot safely publish."""


def relative(target, parent):
    return quote(Path(os.path.relpath(target, parent)).as_posix())


def css(text, relocate):
    """Follow imports and url() tokens, including those inside nested rules."""
    tokens = tinycss2.parse_component_value_list(text)
    changed = False

    def visit(items, url_strings=False):
        nonlocal changed
        importing = False
        for token in items:
            if token.type in ("whitespace", "comment"):
                continue
            if token.type == "url" or (token.type == "string" and (importing or url_strings)):
                new = relocate(token.value)
                if new != token.value:
                    quoted = '"' + serialize_string_value(new) + '"'
                    token.representation = f"url({quoted})" if token.type == "url" else quoted
                    changed = True
            elif token.type == "function":
                visit(token.arguments, token.lower_name in ("url", "image-set", "-webkit-image-set"))
            elif hasattr(token, "content"):
                visit(token.content)
            importing = token.type == "at-keyword" and token.lower_value == "import"

    visit(tokens)
    return tinycss2.serialize(tokens) if changed else text


# The tag matters: a code example, comment or arbitrary data attribute cannot publish a file.
SOURCES = {"audio", "embed", "iframe", "img", "input", "script", "source", "track", "video"}
LINKS = {"a", "area", "link", "image", "feimage", "use", "script"}
SVG_URLS = {"fill", "stroke", "filter", "mask", "clip-path"}


def module_urls(data):
    """Literal relative imports, ignoring comments and strings containing examples."""
    previous = before = None
    for kind, value in JavascriptLexer().get_tokens(data):
        if kind in Comment or kind in Whitespace:
            continue
        if previous in ("import", "from") or (before, previous) == ("import", "("):
            if kind in (String.Single, String.Double) and value.startswith(('"./', "'./", '"../', "'../")):
                yield value[1:-1]
        before, previous = previous, value


def srcset(value, relocate):
    # A URL may contain commas (notably a data URL). Descriptors follow whitespace.
    def candidate(match):
        url = match[2].rstrip(",")
        return match[1] + relocate(url) + match[2][len(url):]

    return re.sub(r"(^\s*|(?<=,)\s*)([^\s,]\S*)", candidate, value)


class Page(HTMLParser):
    """Edit URLs and link descriptions in place, preserving comments, question lines and inline scripts."""

    def __init__(self, relocate, navigate=None):
        super().__init__()
        self.relocate = relocate
        self.navigate = navigate
        self.has_external = False
        self.in_main = False
        self.edits = []
        self.svg_depth = 0
        self.module = False
        self.style = False

    def handle_data(self, data):
        if self.module:
            for url in module_urls(data):
                self.relocate(url, module=True)
        if self.style:
            new = css(data, self.relocate)
            if data != new:
                start = self.lines[self.getpos()[0] - 1] + self.getpos()[1]
                self.edits.append((start, start + len(data), new))

    def handle_endtag(self, tag):
        if tag == "body" and self.has_external:
            start = self.lines[self.getpos()[0] - 1] + self.getpos()[1]
            notice = f'<span hidden id="{self.notice_id}">Leaves this course.</span>'
            self.edits.append((start, start, notice))
        if tag == "main":
            self.in_main = False
        if tag == "svg" and self.svg_depth:
            self.svg_depth -= 1
        if tag == "script":
            self.module = False
        if tag == "style":
            self.style = False

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.in_main = True
        self.style = tag == "style"
        if tag == "svg":
            self.svg_depth += 1
        if tag == "script":
            attributes = dict(attrs)
            self.module = ("src" not in attributes and
                           (attributes.get("type") or "").strip().lower() == "module")
        changes = {}
        external = False
        for name, value in attrs:
            if not value:
                continue
            if ((name == "src" and tag in SOURCES) or (name in ("href", "xlink:href") and tag in LINKS)
                    or (tag, name) in (("object", "data"), ("video", "poster"))):
                if self.in_main and self.navigate and tag in ("a", "area") and name in ("href", "xlink:href"):
                    new = self.navigate(value)
                    external = bool(re.match(r"^(?:https?:)?//", new.strip(), re.I))
                    if new != value:
                        changes[name] = new
                        continue
                new = self.relocate(value, frame=tag == "iframe")
            elif ((name == "srcset" and tag in ("img", "source"))
                  or (tag, name) == ("link", "imagesrcset")):
                new = srcset(value, self.relocate)
            elif name == "style" or (self.svg_depth and name in SVG_URLS):
                new = css(value, self.relocate)
            else:
                continue
            if new != value:
                changes[name] = new
        # Preserve the author's accessible name and any existing description.
        if external:
            self.has_external = True
            description = dict(attrs).get("aria-describedby")
            if description is not None:
                changes["aria-describedby"] = (description + " " + self.notice_id).strip()
        if not changes and not external:
            return
        raw = self.get_starttag_text()
        start = self.lines[self.getpos()[0] - 1] + self.getpos()[1]
        if external and "aria-describedby" not in changes:
            at = start + 1 + len(tag)
            self.edits.append((at, at, f' aria-describedby="{self.notice_id}"'))
        for match in ATTRIBUTE.finditer(raw):
            name = match[1].lower()
            if name in changes:
                value = '"' + escape(changes[name], quote=True) + '"'
                self.edits.append((start + match.start(2), start + match.end(2), value))

    def render(self, text):
        self.lines = [0] + [m.end() for m in re.finditer("\n", text)]
        self.notice_id = "learn-leaves-course"
        while self.notice_id in text:
            self.notice_id += "-link"
        self.feed(text)
        self.close()
        parts = []
        pos = 0
        for start, end, replacement in self.edits:
            parts.extend((text[pos:start], replacement))
            pos = end
        return "".join(parts) + text[pos:]


ATTRIBUTE = re.compile(r'''\s+([^\s=/>]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)''')


def page_roots(text, root, out):
    """Keep the pinned renderer's two sidebar lookups relative to the unit."""
    text = re.sub(r'const path_to_root = "((?:\.\./)*)";',
                  rf'const mdbook_navigation_root = "\1";\n            const path_to_root = "{root}/";',
                  text, count=1)
    match = re.search(r'<script src="(?:\.\./)*(toc(?:-[0-9a-f]{8})?\.js)"></script>', text)
    if match:
        script = out / match[1]
        # Only edit the renderer expressions, never the embedded chapter title.
        code = script.read_text("utf-8").replace(
            "\n                link.href = path_to_root + href;",
            "\n                link.href = mdbook_navigation_root + href;"
        ).replace("\n                && path_to_root === ''", "\n                && mdbook_navigation_root === ''")
        if script.name != "toc.js":
            digest = hashlib.sha256(code.encode("utf-8")).hexdigest()[:8]
            script = out / f"toc-{digest}.js"
            text = text[:match.start(1)] + script.name + text[match.end(1):]
        script.write_text(code, "utf-8")
    return text


def publish(out, page, local, shared, named, src, navigate):
    """Walk from the cut page and explicit script dependencies, never from a directory."""
    # toc.js computes links from the document, but the no-script iframe needs its own
    # unit-relative navigation. Keep both HTML documents local to the unit.
    documents = {page, out / "toc.html"}
    pending = [out / name for name in named] + [page]
    seen = set()
    used = set()

    def share(document, destination):
        if not destination.exists():
            shutil.copyfile(document, destination)
        elif not filecmp.cmp(document, destination, shallow=False):
            raise AssetError(
                f"needs different bytes for the shared file {document.relative_to(out).as_posix()!r}: "
                "enable hash-files in book.toml or give the files distinct names."
            )

    def relocate(url, *, module=False, frame=False):
        url = url.strip()
        if not url or url.startswith(("#", "/", "?")):
            return url
        parsed = urlsplit(url)
        path = unquote(parsed.path)
        if parsed.scheme or not path or "\0" in path or Path(path).is_absolute():
            return url
        target = (document.parent / path).resolve()
        if not target.is_relative_to(out):
            return url
        if (module and target.is_file()) or (frame and target.is_dir()):
            raise AssetError(
                f"loads {url!r} in {document.relative_to(out).as_posix()!r}, which "
                "the builder cannot relocate: link directly to a file or use a separate script."
            )
        if not target.is_file():
            return url
        pending.append(target)
        base = local if target in documents else shared
        if folder == shared or base == local:
            return url
        path = relative(base / target.relative_to(out), destination.parent)
        return path + url[len(parsed.path):]

    while pending:
        document = pending.pop()
        if document in seen:
            continue
        seen.add(document)
        folder = local if document in documents else shared
        destination = folder / document.relative_to(out)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if folder == local:
            text = document.read_text("utf-8")
            if document == page:
                text = page_roots(text, relative(shared, destination.parent), out)
            text = Page(relocate, navigate if document == page else None).render(text)
            destination.write_text(text, "utf-8")
            continue

        # The shared tree has mdBook's layout. Inspect nested loads but keep the
        # original bytes, including the content hashes mdBook put in their names.
        used.add(destination)
        share(document, destination)
        suffix = document.suffix.lower()
        if suffix in (".html", ".htm", ".svg"):
            Page(relocate).render(document.read_text("utf-8", errors="replace"))
        elif suffix == ".css":
            css(document.read_text("utf-8", errors="replace"), relocate)

    # The bundled font licenses travel with the fonts. Never treat an author's file
    # with a matching name as a renderer license.
    for name in ("fonts/OPEN-SANS-LICENSE.txt", "fonts/SOURCE-CODE-PRO-LICENSE.txt"):
        if (out / name).is_file() and not (src / name).exists() and (shared / "fonts").is_dir():
            share(out / name, shared / name)
    return used
