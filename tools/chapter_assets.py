"""Relocate mdBook loads while keeping each unit's navigation beside its page."""
import os
import re
import shutil
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


def relative(target, parent):
    return quote(Path(os.path.relpath(target, parent)).as_posix())


class Page(HTMLParser):
    """Change only URL attributes, preserving comments, question lines and inline scripts."""

    def __init__(self, relocate):
        super().__init__()
        self.relocate = relocate
        self.edits = []

    def handle_starttag(self, tag, attrs):
        changes = {}
        for name, value in attrs:
            if not value:
                continue
            if name in ("src", "href", "poster", "xlink:href") or (tag == "object" and name == "data"):
                new = self.relocate(value)
                if new != value:
                    changes[name] = new
        if not changes:
            return
        raw = self.get_starttag_text()
        start = self.lines[self.getpos()[0] - 1] + self.getpos()[1]
        for match in ATTRIBUTE.finditer(raw):
            name = match[1].lower()
            if name in changes:
                value = '"' + escape(changes[name], quote=True) + '"'
                self.edits.append((start + match.start(2), start + match.end(2), value))

    def render(self, text):
        self.lines = [0] + [m.end() for m in re.finditer("\n", text)]
        self.feed(text)
        self.close()
        parts = []
        pos = 0
        for start, end, replacement in self.edits:
            parts.extend((text[pos:start], replacement))
            pos = end
        return "".join(parts) + text[pos:]


ATTRIBUTE = re.compile(r'''\s+([^\s=/>]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)''')


def publish(out, page, local, shared):
    # toc.js computes links from the document, but the no-script iframe needs its own
    # unit-relative navigation. Keep both HTML documents local to the unit.
    documents = {page, out / "toc.html"}

    def relocate(url):
        parsed = urlsplit(url)
        if parsed.scheme or parsed.netloc or not parsed.path:
            return url
        target = (document.parent / unquote(parsed.path)).resolve()
        if not target.is_relative_to(out) or target in documents or not target.is_file():
            return url
        path = relative(shared / target.relative_to(out), destination.parent)
        return path + url[len(parsed.path):]

    for document in sorted(documents):
        if document.is_file():
            destination = local / document.relative_to(out)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(Page(relocate).render(document.read_text("utf-8")), "utf-8")

    for source in sorted(out.rglob("*")):
        if source.is_file() and source not in documents:
            target = shared / source.relative_to(out)
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
