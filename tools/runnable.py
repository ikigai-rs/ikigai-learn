"""Every runnable code block in a release, replayed against the pinned `ikigai` (ledger #4461).

Two forms of code are runnable, and the builder checks both before it writes a release:

- A **transcript**: a ```` ```text ```` fence with lines that begin with `ikigai> `, each
  followed by what it prints. This is the ikigai Book's form, replayed by the rules of
  `crates/book-urns/tests/book_transcripts.rs` in ikigai-rs/ikigai-tutorial: every
  `ikigai> ` line is typed into ONE `ikigai --quiet` REPL on its stdin, a line at a time
  (never as `-c` arguments), in a scratch home of its own, and what the REPL printed (stdout
  and stderr in the order written) is compared with the block's other lines. Verdict lines
  (`[computed]`, `[cached]`, ...), durations and a file thread's generation are normalized on
  both sides, and a line that is `…` alone matches any run of lines. A block that is the next
  part of the same sitting says `<!-- transcript: continues -->` above its fence and is
  replayed with everything before it; one that cannot be replayed says
  `<!-- transcript: manual — why -->`, and a manual block with no reason is refused.
- A **cell**: an ```` ```ikigai ```` fence, which a deck renders as `<ikigai-cell>`. It holds
  only the lines to run. A deck's or a page's cells share one kernel in the reader's browser,
  so here they are typed, in order, into one session per deck or page, and a line the REPL
  refuses (an `error:` line) refuses the build. A cell the command line cannot answer says
  `<!-- transcript: manual — why -->` above its fence.

Left out of the tutorial's rules, and refused where a course uses them so that nothing is
passed over in silence: the page declaration `<!-- transcripts: workspace … -->` (and the
console runner's other `transcripts:` page declarations), and the console runner's block kinds
(`run`, `serve`, `stop`, `restart`, `file`, and `; normalize` or `; exit` clauses).

The replay reads nothing of the person's own: `HOME`, every XDG directory and the working
directory are a fresh scratch directory outside the course, the environment is built from
nothing (no inherited variable reaches `ikigai`), the config home is named explicitly, and
`--no-config-mounts` declines any topology. Before the first line the session is sealed to
SEAL's scopes, so no line reaches the network (a service on this machine included), a Mac's
Keychain, mail, a calendar or git. Nothing of the course is copied into the scratch home, so its
sealed keys are never in the file root.

A `rust` fence (or any other) is not checked here.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from chapter import Refusal

IKIGAI_VERSION = "0.8.2"
PROMPT = "ikigai> "
# How long one session (a transcript, or a deck's or a page's cells) may take in all.
LIMIT = 60.0
# A line's answer is waited for this long at most, and must be still for SETTLED.
ANSWER_WAIT = 10.0
SETTLED = 0.2
# No session starts in the last MINUTE_MARGIN seconds of a minute (book_transcripts.rs:
# a `cache` readout's `urn:time:now` row says `expired` in the second after a minute turns).
MINUTE_MARGIN = 10

# Where tools/install_lectern.sh puts ikigai: beside this Python.
BIN_DIR = Path(sys.executable).parent

# What a session may do: the jailed file root, Lisp and the kernel's own readouts. It is typed
# before a course's first line and cannot be widened after (`cap seal` is one-way), so no line
# reaches the network (a gonk or an Ollama on this machine), a Mac's Keychain (which a scratch
# HOME does not move), mail, a calendar or git.
SEAL = ("cap seal urn:cap:fs:read: urn:cap:fs:write: urn:cap:fs:delete: urn:cap:lisp "
        "urn:cap:kernel:cut urn:cap:kernel:inspect urn:cap:time:read urn:cap:host:write:names")

MANUAL_HINT = "<!-- transcript: manual — why -->"
FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*([^`\s]*)")
FROM = re.compile(r"^<!-- @from (\S+) slide=(\d+) -->\s*$")
HTML_HEADING = re.compile(r"<h[1-6][\s>]", re.I)


def plain(text):
    """Course text or ikigai's output, safe to print: every control character (an escape
    sequence's ESC, a carriage return) written as its \\x code instead."""
    return "".join(f"\\x{ord(c):02x}" if ord(c) < 32 or 127 <= ord(c) < 160 else c for c in text)


class Block:
    """One runnable block: a transcript or a cell, where it is, and what it declares."""

    def __init__(self, **fields):
        self.__dict__.update(fields)

    def where(self):
        return plain(f"the unit {self.unit!r}, {self.place} ({self.source} line {self.line})")


# --- finding the blocks ---------------------------------------------------------------------

def comment_text(rest, below):
    """A declaration's text: the rest of its line and, until the comment closes, the lines
    after it, joined with single spaces."""
    parts = [rest]
    if "-->" not in rest:
        for line in below:
            parts.append(line)
            if "-->" in line:
                break
    text = " ".join(p.strip() for p in parts)
    return text.split("-->", 1)[0].strip()


def declared(above):
    """What the lines above a fence declare: ("undeclared"|"continues", None),
    ("manual", reason) or ("invalid", head). The nearest declaration wins, and the search
    stops at the end of an earlier fence (book_transcripts' `declared`)."""
    for at in range(len(above) - 1, -1, -1):
        line = above[at]
        if line.lstrip("> \t").startswith(("```", "~~~")):
            break
        if "transcript:" not in line:
            continue
        text = comment_text(line.split("transcript:", 1)[1], above[at + 1:])
        if text.startswith("manual"):
            return "manual", text[len("manual"):].strip().lstrip("—-:").strip()
        if text == "continues":
            return "continues", None
        return "invalid", text
    return "undeclared", None


def check_page(unit, numbered, source):
    """Refuse a page declaration (`<!-- transcripts: … -->`), which this builder leaves out."""
    for n, text in numbered:
        if "transcripts:" in text and text.lstrip().startswith("<!--"):
            head = text.split("transcripts:", 1)[1].split("-->", 1)[0].strip()
            raise Refusal(
                f"The unit {unit!r} declares <!-- transcripts: {plain(head)} --> in {source} line {n}, "
                "a page declaration this builder does not replay: remove it, and declare each "
                f"block that needs it manual with {MANUAL_HINT}."
            )


def scan(unit, numbered, source, place_of, check=True):
    """Every runnable block in `numbered`, a list of (1-based source line, text): transcripts
    and cells in order. `place_of(line)` names the slide or section a line is in. With
    `check`, refuse a page declaration or a block's declaration where it is found; without
    it, the caller checks them once it knows each block's source line."""
    texts = [text for _, text in numbered]
    if check:
        check_page(unit, numbered, source)
    found = []
    for token in markdown("\n".join(texts)):
        if token.type != "fence":
            continue
        i = token.map[0]
        info = re.split(r"[\s,]", token.info.strip(), maxsplit=1)[0].lower()
        # The fence's lines without its container's indentation or quote marks.
        body = [(numbered[i + k][0], text)
                for k, text in enumerate(token.content.split("\n")[:-1], 1)]
        kind = None
        if info == "text" and any(t.startswith(PROMPT) for _, t in body):
            kind = "transcript"
        elif info == "ikigai":
            kind = "cell"
        if kind:
            line = numbered[i][0]
            decl, reason = declared(texts[max(0, i - 5):i])
            block = Block(unit=unit, kind=kind, source=source, line=line, place=place_of(line),
                          decl=decl, reason=reason, body=body)
            if check:
                check_declaration(block)
            if kind == "transcript":
                block.commands = [(n, t[len(PROMPT):]) for n, t in body if t.startswith(PROMPT)]
                block.expected = [(n, t) for n, t in body if not t.startswith(PROMPT)]
            else:
                block.commands = [(n, t) for n, t in body if t.strip()]
                block.expected = []
            found.append(block)
    return found


def markdown(text):
    """The CommonMark blocks of `text`, so a fence in a list or a quote is found and a heading's
    marks in a comment, a <pre> or a fence are not taken for one."""
    from markdown_it import MarkdownIt  # installed with Lectern, whose Python runs this
    return MarkdownIt("commonmark").enable("table").parse(text)


def check_declaration(block):
    if block.decl == "invalid":
        raise Refusal(
            f"The {block.kind} at {block.where()} declares transcript: {plain(block.reason)}, which a "
            "replay of the ikigai REPL does not know: declare it continues, or manual with a "
            "reason, or remove the declaration."
        )
    if block.decl == "manual" and not block.reason:
        raise Refusal(
            f"The {block.kind} at {block.where()} is declared manual with no reason: write why "
            f"after the dash, as in {MANUAL_HINT}."
        )
    if block.decl == "continues" and block.kind == "cell":
        raise Refusal(
            f"The cell at {block.where()} is declared continues, and every cell of a deck or "
            "page already runs in its one session: remove the declaration."
        )


def slides_of(numbered):
    """Split numbered lines into slides at `---` lines outside fences, as Lectern does."""
    slides = [[]]
    marks = None
    for n, text in numbered:
        opening = FENCE.match(text)
        if marks is None and opening:
            marks = opening.group(2)
        elif marks is not None and text.strip().startswith(marks[0] * len(marks)) \
                and not text.strip().strip(marks[0]):
            marks = None
        elif marks is None and text.strip() == "---":
            slides.append([])
            continue
        slides[-1].append((n, text))
    return slides


def numbered_lines(path):
    return list(enumerate(path.read_text("utf-8").split("\n"), 1))


def locate(block, candidates):
    """The line of `block`'s fence in `candidates` (numbered source lines), found by its fence
    and body, or None."""
    want = [text for _, text in block.raw]
    texts = [text for _, text in candidates]
    for at in range(len(texts) - len(want) + 1):
        if texts[at:at + len(want)] == want:
            return candidates[at][0]
    return None


def deck_blocks(unit, deck_dir, assembled, course_dir):
    """The runnable blocks of a deck, in slide order, found in what `lectern assemble` wrote
    and named by the source file and line each came from (its `@from` slide)."""
    found = []
    assembled_rel = f"{rel(deck_dir, course_dir)} (assembled)"
    for number, slide in enumerate(slides_of(numbered_lines(assembled)), 1):
        place = f"slide {number}"
        blocks = scan(unit, slide, assembled_rel, lambda _line, place=place: place, check=False)
        origin = next((FROM.match(t) for _, t in slide if FROM.match(t)), None)
        candidates = None
        if origin:
            path = deck_dir / origin.group(1)
            try:
                file_slides = slides_of(numbered_lines(path))
                candidates = file_slides[int(origin.group(2)) - 1]
                source = rel(path, course_dir)
            except (OSError, UnicodeDecodeError, IndexError):
                candidates = None
        check_page(unit, candidates or slide, source if candidates else assembled_rel)
        texts = {n: t for n, t in slide}
        for block in blocks:
            block.raw = [(n, texts[n]) for n in range(block.line, block.body[-1][0] + 2
                                                       if block.body else block.line + 2)
                         if n in texts]
            at = locate(block, candidates) if candidates else None
            if at is not None:
                shift = at - block.line
                block.source = source
                block.line = at
                block.commands = [(n + shift, t) for n, t in block.commands]
                block.expected = [(n + shift, t) for n, t in block.expected]
            check_declaration(block)
        found += blocks
    return found


def source_headings(numbered):
    """The 1-based lines of a chapter's headings, in order: ATX, setext and raw HTML headings,
    as mdBook builds each into one <h1>-<h6>."""
    lines = []
    for token in markdown("\n".join(text for _, text in numbered)):
        if token.type == "heading_open":
            lines.append(numbered[token.map[0]][0])
        elif token.type == "html_block":
            shown = re.sub(r"<!--.*?(?:-->|\Z)", lambda m: "\n" * m.group().count("\n"),
                           token.content, flags=re.S)
            for k, text in enumerate(shown.split("\n")):
                lines += [numbered[token.map[0] + k][0]] * len(HTML_HEADING.findall(text))
        elif token.type == "inline":
            lines += [numbered[token.map[0]][0]
                      for child in token.children if child.type == "html_inline"
                      and HTML_HEADING.match(child.content)]
    return lines


def chapter_blocks(unit, course_dir, src, rng, ids, page, pages, page_cells):
    """The runnable blocks of one range of a chapter unit, and the earlier transcripts of its
    chapter that a `continues` block at its start is replayed with. `ids` are the anchors of
    every heading mdBook built for the whole chapter, in order."""
    path = src / rng["chapter"]
    source = rel(path, course_dir)
    numbered = numbered_lines(path)
    for _, _, included in includes(path):
        try:
            text = included.read_text("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        # A fence in the file, or a transcript's own lines, included into a fence here.
        if any(line.startswith(PROMPT) for line in text.split("\n")) or scan(
                unit, numbered_lines(included), rel(included, course_dir), lambda _l: ""):
            raise Refusal(
                f"The unit {unit!r} includes {rel(included, course_dir)} in {source}, and it "
                "holds a runnable code block, which the builder finds only in the chapter "
                "itself: move the block into the chapter."
            )
    headings = source_headings(numbered)
    has_code = bool(scan(unit, numbered, source, lambda _line: "", check=False))
    if len(headings) != len(ids):
        if has_code and (rng.get("from") or rng.get("to")):
            raise Refusal(
                f"The unit {unit!r} has a range of {source}, which has {len(headings)} headings "
                f"in its Markdown where mdBook built {len(ids)}, so the builder cannot tell "
                "which code blocks the range holds: write each heading as a Markdown heading "
                "on a line of its own."
            )
        headings = []
    anchors = list(zip(headings, ids))
    pages_note = f" (page {page} of {pages})" if pages > 1 else ""

    def place_of(line):
        above = [anchor for at, anchor in anchors if at <= line]
        if above and above[-1]:
            return f"section {above[-1]!r}{pages_note}"
        return f"the top of page {page}" if pages > 1 else "the top of the page"

    every = scan(unit, numbered, source, place_of)
    lo, hi = 1, len(numbered) + 1
    if anchors:
        if rng.get("from"):
            lo = anchors[ids.index(rng["from"])][0]
        if rng.get("to"):
            hi = anchors[ids.index(rng["to"])][0]
    inside = [b for b in every if lo <= b.line < hi]
    before = [b for b in every if b.line < lo and b.kind == "transcript"]
    page_cells.extend(b for b in inside if b.kind == "cell")
    transcripts = [b for b in inside if b.kind == "transcript"]
    if transcripts and transcripts[0].decl == "continues":
        chain = []
        for block in reversed(before):
            chain.insert(0, block)
            if block.decl != "continues":
                break
        for block in chain:
            block.earlier = True
        transcripts = chain + transcripts
    return transcripts


def includes(path):
    import chapter
    return chapter.includes(path)


def rel(path, course_dir):
    path = Path(os.path.normpath(Path(path).absolute()))
    course = Path(os.path.normpath(course_dir.absolute()))
    return path.relative_to(course).as_posix() if path.is_relative_to(course) else str(path)


# --- sessions ----------------------------------------------------------------------------

class Session:
    """What runs in one REPL: one transcript (its `continues` parts merged in), or the cells
    of one deck or page."""

    def __init__(self, kind, blocks):
        self.kind = kind
        self.blocks = blocks

    @property
    def commands(self):
        return [(b, n, c) for b in self.blocks for n, c in b.commands]

    @property
    def expected(self):
        return [(t, (b, n)) for b in self.blocks for n, t in b.expected]


def sessions_of(transcripts, cells):
    """Transcripts merged by `continues` into sessions, and the cells as one session. A manual
    block is never replayed; a `continues` block with nothing to continue is refused."""
    out = []
    for block in transcripts:
        if block.decl == "continues":
            previous = out[-1] if out and out[-1].kind == "transcript" else None
            if previous is None:
                raise Refusal(
                    f"The transcript at {block.where()} is declared continues, and no "
                    "transcript comes before it in its deck or chapter: remove the declaration, "
                    "or move the block after the one it continues."
                )
            if previous.blocks[-1].decl == "manual" or any(b.decl == "manual" for b in previous.blocks):
                raise Refusal(
                    f"The transcript at {block.where()} continues a block that is declared "
                    "manual, so it cannot be replayed: declare this block manual too, with a "
                    "reason, or make the earlier block replayable."
                )
            previous.blocks.append(block)
            continue
        out.append(Session("transcript", [block]))
    runnable = [c for c in cells if c.decl != "manual"]
    if runnable:
        out.append(Session("cell", runnable))
    return out


# --- the pinned binary --------------------------------------------------------------------

def ikigai_command():
    """The ikigai to replay with, checked against IKIGAI_VERSION: IKIGAI, else the one
    tools/install_lectern.sh put beside this Python."""
    beside = BIN_DIR / "ikigai"
    exe = os.environ.get("IKIGAI") or (str(beside) if beside.is_file() else None)
    if not exe:
        raise Refusal(
            f"The course has runnable code blocks, and there is no ikigai in {BIN_DIR} and "
            f"IKIGAI is not set: install ikigai {IKIGAI_VERSION} with "
            "tools/install_lectern.sh (or tools/install_ikigai.sh, and set IKIGAI to it)."
        )
    try:
        done = subprocess.run([exe, "--version"], capture_output=True, text=True, check=False,
                              timeout=30, env=bare_env(Path(tempfile.gettempdir())))
        found = done.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        found = ""
    if found != f"ikigai {IKIGAI_VERSION}":
        raise Refusal(
            f"The ikigai at {exe} is {found or 'not runnable'!r}, not ikigai {IKIGAI_VERSION}: "
            f"install ikigai {IKIGAI_VERSION} with tools/install_lectern.sh, or set IKIGAI to "
            f"an ikigai {IKIGAI_VERSION}."
        )
    # The session runs in its scratch home, so a relative path is settled here.
    return os.path.abspath(exe)


def bare_env(home):
    """The replay's whole environment: nothing inherited, every home in the scratch home."""
    return {
        "PATH": os.defpath,
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_RUNTIME_DIR": str(home / ".run"),
        "TMPDIR": str(home / ".tmp"),
        "LANG": "C.UTF-8",
        "TZ": "UTC",
    }


def clear_of_the_minute():
    into = time.time() % 60
    if into >= 60 - MINUTE_MARGIN:
        time.sleep(61 - into)


class Finished:
    """What one session printed: the whole screen, and the part after each command."""

    def __init__(self, screen, answers, timed_out, status, unread=None):
        self.screen = screen
        self.answers = answers
        self.timed_out = timed_out
        self.status = status
        # The index of the first line typed after the session had ended, or None.
        self.unread = unread


def type_into_repl(exe, commands, limit):
    """Type `commands` into one `ikigai --quiet` REPL in a fresh scratch home, a line at a
    time at a reader's pace, and return what its screen showed. The session is killed once
    it has run `limit` seconds."""
    clear_of_the_minute()
    with tempfile.TemporaryDirectory(prefix="ikigai-learn-replay-") as scratch:
        scratch = Path(scratch).resolve()  # a Mac's temporary directory is behind a link
        home = scratch / "home"
        for sub in (".config/ikigai", ".local/share", ".local/state", ".cache", ".run", ".tmp"):
            (home / sub).mkdir(parents=True, exist_ok=True)
        (home / ".run").chmod(0o700)
        # `show` writes its picture and opens no window on the machine that builds.
        (home / ".config/ikigai/config.toml").write_text('show.opener = "none"\n', "utf-8")
        # Outside the home, so no command can list or read it.
        screen_path = scratch / "screen"
        answers = []
        start = time.monotonic()
        timed_out = False
        unread = None
        with open(screen_path, "wb") as screen:
            child = subprocess.Popen(
                [exe, "--quiet", "--no-config-mounts", "--config-home", str(home / ".config" / "ikigai")],
                cwd=home, env=bare_env(home), stdin=subprocess.PIPE, stdout=screen, stderr=screen)
            try:
                child.stdin.write((SEAL + "\n").encode("utf-8"))
                child.stdin.flush()
                wait_for_answer(screen_path, 0, ANSWER_WAIT)
                skip = screen_path.stat().st_size
                if not screen_path.read_bytes().startswith(b"sealed"):
                    raise Refusal(
                        f"The ikigai at {exe} did not narrow what a replay may reach, so no "
                        "runnable code block was run: install ikigai "
                        f"{IKIGAI_VERSION} with tools/install_lectern.sh."
                    )
                for at, command in enumerate(commands):
                    before = screen_path.stat().st_size
                    try:
                        child.stdin.write((command + "\n").encode("utf-8"))
                        child.stdin.flush()
                    except (BrokenPipeError, OSError):
                        unread = at
                        break
                    left = limit - (time.monotonic() - start)
                    if left <= 0:
                        timed_out = True
                        break
                    wait_for_answer(screen_path, before, min(ANSWER_WAIT, left))
                    answers.append((before, screen_path.stat().st_size))
                    if time.monotonic() - start >= limit:
                        timed_out = True
                        break
                try:
                    child.stdin.close()
                except OSError:
                    pass
                if not timed_out:
                    try:
                        child.wait(timeout=max(0.1, limit - (time.monotonic() - start)))
                    except subprocess.TimeoutExpired:
                        timed_out = True
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        data = screen_path.read_bytes()
    text = data[skip:].decode("utf-8", errors="replace")
    pieces = [data[a:b].decode("utf-8", errors="replace") for a, b in answers]
    return Finished(text, pieces, timed_out, child.returncode, unread)


def wait_for_answer(screen_path, before, wait):
    start = time.monotonic()
    last = before
    still = time.monotonic()
    while time.monotonic() - start < wait:
        time.sleep(0.01)
        now = screen_path.stat().st_size
        if now != last:
            last = now
            still = time.monotonic()
        elif now > before and time.monotonic() - still >= SETTLED:
            return


# --- comparing ----------------------------------------------------------------------------

MS = re.compile(r"(?<= )\d+ms")


def normalize(pairs):
    """(text, origin) pairs with what legitimately differs between a page and a replay taken
    out: verdict lines, batch summaries and blank lines dropped; durations, a trace node's
    verdict and a file thread's generation rewritten; a cache readout's tied rows sorted."""
    out = []
    for text, origin in pairs:
        text = text.rstrip()
        if not text or (text.startswith("[") and text.endswith("]")) or text.startswith("— batch:"):
            continue
        text = text.replace("· computed ·", "· <verdict> ·").replace("· cached ·", "· <verdict> ·")
        text = MS.sub("<ms>", text)
        text = file_generation(text)
        out.append((text, origin))
    return unorder_cache_ties(out)


def file_generation(line):
    words = line.split()
    if len(words) >= 3 and words[-2] == "gen" and words[-3].startswith("urn:file:") \
            and words[-1].isdigit():
        stripped = line.rstrip()
        return stripped[:len(stripped) - len(words[-1])] + "<n>"
    return line


def unorder_cache_ties(lines):
    def name(text):
        first = text.split()[0] if text.split() else ""
        return first if text.startswith(" ") and first.startswith("urn:") else None

    out, run = [], []

    def flush():
        run.sort(key=lambda pair: pair[0])
        out.extend(run)
        run.clear()

    in_cache = False
    for pair in lines:
        text = pair[0]
        if in_cache and not text.startswith(" "):
            in_cache = False
        if not in_cache:
            flush()
            in_cache = text == "cache"
            out.append(pair)
            continue
        if run and name(run[-1][0]) is not None and name(run[-1][0]) != name(text):
            flush()
        if name(text) is not None:
            run.append(pair)
        else:
            flush()
            out.append(pair)
    flush()
    return out


def first_difference(expected, actual):
    """None when `actual` matches `expected` (a `…` line matching any run of lines), else
    (index into expected or None, the expected text or None, the actual text or None): the
    first line that differs."""
    texts = [t for t, _ in expected]
    got = [t for t, _ in actual]
    segments, starts, current, begin = [], [], [], 0
    for at, text in enumerate(texts):
        if text.strip() == "…":
            segments.append(current)
            starts.append(begin)
            current, begin = [], at + 1
        else:
            current.append(text)
    segments.append(current)
    starts.append(begin)
    pos = 0
    for n, segment in enumerate(segments):
        anchored = n == 0
        if not segment:
            continue
        options = [pos] if anchored else range(pos, len(got) - len(segment) + 1)
        best = None
        for at in options:
            k = 0
            while k < len(segment) and at + k < len(got) and segment[k].strip() == got[at + k].strip():
                k += 1
            if k == len(segment):
                best = (at, k)
                break
            if best is None or k > best[1]:
                best = (at, k)
        if best is None:
            best = (pos, 0)
        at, k = best
        if k < len(segment):
            index = starts[n] + k
            return index, texts[index], got[at + k] if at + k < len(got) else None
        pos = at + len(segment)
    if (texts and texts[-1].strip() == "…") or pos == len(got):
        return None
    return None, None, got[pos]


# --- the replay ---------------------------------------------------------------------------

def replay(sessions, limit=None):
    """Replay every session, refusing the build at the first that fails. Returns the number
    of blocks replayed."""
    limit = LIMIT if limit is None else limit
    todo = [s for s in sessions if any(b.decl != "manual" for b in s.blocks)]
    if not todo:
        return 0
    exe = ikigai_command()
    count = 0
    for session in todo:
        lines = [c for _, _, c in session.commands]
        done = type_into_repl(exe, lines, limit)
        first = session.blocks[0]
        if done.timed_out:
            raise Refusal(
                f"The {session.kind} at {first.where()} did not finish within {limit:g} seconds, "
                "the time limit for one replay: make it finish sooner, or declare it manual "
                f"with {MANUAL_HINT}."
            )
        if done.unread is not None:
            block, line, command = session.commands[done.unread]
            raise Refusal(
                f"The {block.kind} at the unit {block.unit!r}, {block.place} ({block.source} line "
                f"{line}) runs `{plain(command)}` after the session has ended, so it was not "
                "replayed: remove the line that ends the session, or declare the "
                f"{block.kind} manual with {MANUAL_HINT}."
            )
        if session.kind == "cell":
            check_cells(session, done)
        else:
            check_transcript(session, done)
        count += sum(1 for b in session.blocks if not getattr(b, "earlier", False))
    return count


def check_cells(session, done):
    for (block, line, command), answer in zip(session.commands, done.answers):
        errors = [l for l in answer.splitlines() if l.startswith("error:")]
        if errors:
            said = plain(errors[0][len("error:"):].strip())
            raise Refusal(
                f"The cell at the unit {block.unit!r}, {block.place} ({block.source} line "
                f"{line}) runs `{plain(command)}`, which ikigai {IKIGAI_VERSION} refused ({said}): fix "
                f"the line, or declare the cell manual with {MANUAL_HINT}."
            )
    if done.status not in (0, None):
        block = session.blocks[0]
        raise Refusal(
            f"The cells from {block.where()} on ended with a failed line (ikigai exited "
            f"{done.status}): fix the line, or declare its cell manual with {MANUAL_HINT}."
        )


def check_transcript(session, done):
    expected = normalize(session.expected)
    actual = normalize((line, None) for line in done.screen.splitlines())
    diff = first_difference(expected, actual)
    if diff is None:
        return
    index, want, got = diff
    if index is not None:
        block, line = expected[index][1]
    else:
        # The replay printed more than the block shows: name the block's last line.
        block = session.blocks[-1]
        line = max(n for n, _ in block.commands + block.expected)
    want_text = f"`{plain(want.strip())}`" if want is not None else "nothing more"
    got_text = f"`{plain(got.strip())}`" if got is not None else "nothing more"
    raise Refusal(
        f"The transcript at the unit {block.unit!r}, {block.place} ({block.source} line {line}) "
        f"says {want_text} where ikigai {IKIGAI_VERSION} printed {got_text}: make the block "
        f"say what ikigai prints, or declare it manual with {MANUAL_HINT}."
    )


def report(count, manual):
    """The lines the build prints: what was replayed, and every manual block with its reason.
    None of it goes into the release."""
    lines = []
    if count:
        lines.append(f"build_release: replayed {count} runnable code block"
                     f"{'' if count == 1 else 's'} with ikigai {IKIGAI_VERSION}.")
    elif manual:
        lines.append("build_release: replayed 0 runnable code blocks.")
    if manual:
        lines.append(f"build_release: {len(manual)} runnable code block"
                     f"{' is' if len(manual) == 1 else 's are'} manual, not replayed:")
        for block in manual:
            lines.append(f"  {block.where()}: {plain(block.reason)}")
    return lines
