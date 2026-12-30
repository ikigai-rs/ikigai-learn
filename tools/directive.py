"""The `@question` directive, parsed as crates/ikigai-learn/src/question.rs parses it.

The builder runs this parser over every source a unit is built from, so a release never
publishes a directive the lift would refuse. Both parsers are pinned to the same vectors,
docs/directive-vectors.json and docs/card-vectors.json, word for word, so they cannot drift.
A refusal names the unit and the line, never the text of the line (it could hold a key).
"""
import html
import re
import unicodedata
from decimal import Decimal

KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# A directive's word: `@`, then letters, digits, `-` and `_`, ending at anything else, so
# `@key:`, `@key=` and `@key-->` are `@key`, and `@keyboard` is another word, no directive.
WORD = re.compile(r"@([A-Za-z0-9_-]+)")
# What may stand between `<!--` or a line's start and the word: a quote's `>`, every Unicode
# space (a no-break space is Option-Space on a Mac) and the zero-width characters that text
# copied from a page carries. Listed, so both parsers skip the same ones.
BLANK = (">\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008"
         "\u2009\u200a\u2028\u2029\u202f\u205f\u3000\u200b\u2060\ufeff")
# The names of a field that would hold a key.
KEY_FIELDS = ("answer", "key", "correct", "solution")


def directive_word(word):
    """The kind of a word after `@`: "question" for `@question` and its misspellings
    (`@Question`, `@questions`), "key" for a word that would put a key in the source (`@key`,
    `@keys`, `@answer`, `@key-q1`, `@key_q1`), or None (`@keyboard`)."""
    w = word.lower()
    if w in ("question", "questions"):
        return "question"
    if w in ("key", "keys", "answer") or w.startswith(("key-", "key_")):
        return "key"
    return None


def opening(lines, i, start=0):
    """(offset of `<!--` in lines[i], the word as written, index of the word's line, what
    follows the word, whether other text came first) for the first `<!--` at or after start
    in lines[i] whose comment holds a directive word (directive_word) at the start of any of
    its lines. Extra dashes after `<!--` (`<!---`) and any BLANK before the word are
    skipped."""
    line = lines[i]
    at = line.find("<!--", start)
    while at >= 0:
        seg, k, late = line[at + 4:].lstrip("-"), i, False
        # `<!-->`, `<!--->` and `<!---->` are comments already closed.
        while not (k == i and seg.startswith(">")):
            rest = seg.lstrip(BLANK)
            m = WORD.match(rest)
            if m and directive_word(m.group(1)):
                return at, m.group(1), k, rest[m.end():], late
            end = seg.find("-->")
            if (seg if end < 0 else seg[:end]).strip(BLANK):
                late = True
            if end >= 0 or k + 1 >= len(lines):
                break
            k += 1
            seg = lines[k]
        at = line.find("<!--", at + 4)
    return None


KEY_IN_SOURCE = ("a `@key` directive puts an answer key in the unit's source, which every "
                 "renderer reads: remove it and put the key in the unit's file under the "
                 "course's sealed path.")


class DirectiveError(Exception):
    def __init__(self, unit, line, message):
        super().__init__(f"Unit `{unit}`, line {line}: {message}")
        self.unit, self.line, self.message = unit, line, message


def fence_marker(line):
    """(char, run, rest) for a fence marker: up to three spaces, then three or more backticks
    or tildes. A backtick run whose rest holds a backtick is inline code, not a fence."""
    indent = len(line) - len(line.lstrip(" "))
    if indent > 3:
        return None
    rest = line[indent:]
    if not rest or rest[0] not in "`~":
        return None
    ch = rest[0]
    run = len(rest) - len(rest.lstrip(ch))
    if run < 3:
        return None
    after = rest[run:]
    if ch == "`" and "`" in after:
        return None
    return ch, run, after


def raw_directives(unit, text, fences=True):
    """(line, word, head, fields) for each directive. `fences` is False for built HTML, where
    a fence is text, never a fence."""
    def refuse(n, message):
        raise DirectiveError(unit, n, message)

    lines = [l[:-1] if l.endswith("\r") else l for l in text.split("\n")]
    out, fence, i = [], None, 0
    while i < len(lines):
        line = lines[i]
        if fences:
            m = fence_marker(line)
            inside = fence is not None
            if fence is not None:
                if m and m[0] == fence[0] and m[1] >= fence[1] and not m[2].strip():
                    fence = None
            elif m:
                fence, inside = (m[0], m[1]), True
            if inside:
                # A key is a key in a code example too.
                found = opening(lines, i)
                while found:
                    if directive_word(found[1]) == "key":
                        refuse(i + 1, KEY_IN_SOURCE)
                    found = opening(lines, i, found[0] + 4)
                i += 1
                continue
        found = opening(lines, i)
        if not found:
            i += 1
            continue
        at, word, k, after, late = found
        start = i + 1
        if at != 0:
            refuse(start, "a directive must start its own line: put `<!--` at the start of the "
                          "line, with no text, indent or list marker before it.")
        if directive_word(word) == "key":
            refuse(start, KEY_IN_SOURCE)
        if word.lower() == "questions":
            refuse(start, "write the directive as `@question`, singular: one directive "
                          "declares one question.")
        if word != "question":
            refuse(start, "write the directive as `@question`, in lowercase.")
        if late:
            refuse(start, "`@question` must open its comment: put it right after `<!--`, as "
                          "`<!-- @question id=… kind=… -->`, and a note in a comment of its "
                          "own.")
        i = k
        fields = []
        if "-->" in after:
            head, tail = after.split("-->", 1)
            if tail.strip():
                refuse(start, "the directive has text after its `-->`: start that text on a "
                              "new line.")
        else:
            head = after
            j = i + 1
            while j < len(lines) and "-->" not in lines[j]:
                if opening(lines, j):
                    refuse(j + 1, "a directive starts inside another one: close the first "
                                  "with `-->` on a line of its own.")
                fields.append((j + 1, lines[j]))
                j += 1
            if j == len(lines):
                refuse(start, "the directive is never closed: end it with `-->` on a line of "
                              "its own.")
            if lines[j].strip() != "-->":
                refuse(j + 1, "the line that closes the directive holds other text: put `-->` "
                              "alone on its own line.")
            i = j
        out.append((start, head.rstrip(), fields))
        i += 1
    return out


def parse(unit, text, fences=True):
    """Every question in text, in order: dicts with id, kind, prompt, options, minutes,
    checks, predict and line. Raises DirectiveError on the first malformed directive."""
    out = []
    for raw in raw_directives(unit, text, fences):
        q = parse_one(unit, *raw)
        first = next((o for o in out if o["id"] == q["id"]), None)
        if first:
            raise DirectiveError(
                unit, q["line"],
                f"the question id `{q['id']}` is already used on line {first['line']}: give "
                "each question in a unit, and in a page, its own id.")
        out.append(q)
    return out


def parse_one(unit, line, head, fields):
    def refuse(n, message):
        raise DirectiveError(unit, n, message)

    if head and not head[0].isspace():
        refuse(line, "the directive must start `@question` followed by a space and its "
                     "attributes: write `<!-- @question id=… kind=… -->`.")
    attrs = {}
    for attr in head.split():
        if "=" not in attr:
            refuse(line, "an attribute has no value: write each attribute as `name=value`.")
        name, value = attr.split("=", 1)
        if name in ("answer", "key"):
            refuse(line, f"the attribute `{name}` puts an answer key in the unit's source: "
                         "remove it and put the key in the unit's file under the course's "
                         "sealed path.")
        if name not in ("id", "kind", "minutes", "check"):
            refuse(line, "an attribute is not one a question has: use id, kind, and for an "
                         "exercise minutes and check.")
        if name in attrs:
            refuse(line, f"the attribute `{name}` is given twice: give it once.")
        attrs[name] = value
    qid = attrs.get("id")
    if qid is None:
        refuse(line, "the question has no id: add `id=` with a name of letters, digits, dots, "
                     "hyphens and underscores.")
    if not KEY.match(qid):
        refuse(line, "the question id is not a key: use letters, digits, dots, hyphens and "
                     "underscores, starting with a letter or digit.")
    kind = attrs.get("kind")
    if kind is None:
        refuse(line, f"the question `{qid}` has no kind: add `kind=choice`, `kind=short` or "
                     "`kind=exercise`.")
    if kind not in ("choice", "short", "exercise"):
        refuse(line, f"the question `{qid}` has a kind no question has: use `choice`, `short` "
                     "or `exercise`.")
    if kind != "exercise" and ("minutes" in attrs or "check" in attrs):
        refuse(line, f"the question `{qid}` is a {kind} question, and only an exercise has "
                     "minutes or a check: remove them, or make it `kind=exercise`.")
    minutes = attrs.get("minutes")
    if minutes is None and kind == "exercise":
        refuse(line, f"the exercise `{qid}` does not state its time: add `minutes=` with the "
                     "whole minutes it takes.")
    if minutes is not None:
        if not (minutes.isascii() and minutes.isdigit()) or int(minutes) < 1 \
                or int(minutes) > 0xFFFFFFFF:
            refuse(line, f"the exercise `{qid}` has minutes that are not a whole number: use a "
                         "whole number of minutes, 1 or more.")
        minutes = int(minutes)
    checks = []
    for c in (attrs["check"].split(",") if "check" in attrs else []):
        if c == "person":
            refuse(line, f"the exercise `{qid}` asks for a `person` check, which is reserved "
                         "and not built yet: use `script` or `self`.")
        if c not in ("script", "self"):
            refuse(line, f"the exercise `{qid}` names a check no exercise has: use `script`, "
                         "`self` or both, as `check=script,self`.")
        if c in checks:
            refuse(line, f"the exercise `{qid}` names the check `{c}` twice: name it once.")
        checks.append(c)

    prompt = predict = None
    options = []
    last = None
    for n, text in fields:
        if not text.strip():
            last = None
            continue
        if text[0].isspace():
            more = text.strip()
            # Only a field's name alone before the colon: `Answer in one sentence: yes or
            # no.` and `key idea: a or b?` are a prompt's words.
            first = more.split(":", 1)[0].split()
            if ":" in more and len(first) == 1 and first[0].lower() in KEY_FIELDS:
                refuse(n, f"the question `{qid}` has the field `{first[0].lower()}` on an "
                          "indented line, which puts its key in the unit's source: remove it "
                          "and put the key in the unit's file under the course's sealed path.")
            if last == "prompt":
                prompt += " " + more
            elif last == "predict":
                predict += " " + more
            elif last == "option":
                options[-1]["text"] += " " + more
            else:
                refuse(n, f"in the question `{qid}`, this indented line continues no field: "
                          "start it with `prompt:`, `option ID:` or `predict:`, or join it to "
                          "the line above.")
            continue
        if ":" not in text:
            refuse(n, f"in the question `{qid}`, this line is not a field: write `prompt: …`, "
                      "`option ID: …` or `predict: …`.")
        name, value = text.split(":", 1)
        name, value = name.strip(), value.strip()
        words = name.split()
        if words and words[0] in KEY_FIELDS:
            refuse(n, f"the question `{qid}` has the field `{words[0]}`, which puts its key in "
                      "the unit's source: remove it and put the key in the unit's file under "
                      "the course's sealed path.")
        if not (words == ["prompt"] or words == ["predict"]
                or (len(words) == 2 and words[0] == "option")):
            refuse(n, f"in the question `{qid}`, this line names no field a question has: use "
                      "`prompt`, `option ID` or `predict`.")
        if not value:
            refuse(n, f"in the question `{qid}`, the field `{words[0]}` is empty: say what it "
                      "shows.")
        if words == ["prompt"]:
            if prompt is not None:
                refuse(n, f"the question `{qid}` has two prompts: give it one.")
            prompt, last = value, "prompt"
        elif words == ["predict"]:
            if kind != "exercise":
                refuse(n, f"the question `{qid}` is a {kind} question, and only an exercise "
                          "asks for a prediction: remove it, or make it `kind=exercise`.")
            if predict is not None:
                refuse(n, f"the exercise `{qid}` asks for two predictions: ask for one.")
            predict, last = value, "predict"
        else:
            o = words[1]
            if kind != "choice":
                refuse(n, f"the question `{qid}` is a {kind} question, and only a choice has "
                          "options: remove them, or make it `kind=choice`.")
            if not KEY.match(o):
                refuse(n, f"in the question `{qid}`, an option id is not a key: use letters, "
                          "digits, dots, hyphens and underscores.")
            if any(c["id"] == o for c in options):
                refuse(n, f"the question `{qid}` has two options `{o}`: give each its own id.")
            options.append({"id": o, "text": value})
            last = "option"
    if prompt is None:
        refuse(line, f"the question `{qid}` has no prompt: add a `prompt:` line saying what it "
                     "asks.")
    if kind == "choice" and len(options) < 2:
        s = "" if len(options) == 1 else "s"
        refuse(line, f"the choice question `{qid}` has {len(options)} option{s}: give it two or "
                     "more `option ID:` lines.")
    return {"id": qid, "kind": kind, "prompt": prompt, "options": options, "minutes": minutes,
            "checks": checks, "predict": predict, "line": line}


# --- Matching a key against text -------------------------------------------------------------

# A question directive's attributes: from `@question` to the end of its line or its `-->`.
ATTRIBUTES = re.compile(r"(<!--\s*@question)[^\n]*?(?=-->|\n|$)", re.IGNORECASE)


# Markdown emphasis and inline code markers, stripped outside fences: `zebra **crossing**`
# reads as `zebra crossing`. An underscore inside a word (`made_up`) stays.
EMPHASIS = re.compile(r"\*+|~~|`+|(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])")
# Typographic quotes and apostrophes read as the plain ones.
QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u2032": "'",
                        "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u2033": '"',
                        # Hyphens, dashes and the minus sign read as `-`: `3-5 days` is
                        # `3\u20135 days`.
                        "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
                        "\u2014": "-", "\u2015": "-", "\u2212": "-", "\ufe58": "-",
                        "\ufe63": "-", "\uff0d": "-"})
# A number as a reader writes it: digits with an optional thousands comma and decimals.
# No leading zero: `01` in a file name is a name, not the number 1.
NUMBER = re.compile(r"(?<![\w.])(-?)(0|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)(?:\.(\d+))?(?!\w|\.\d)")


def outside_fences(text, edit):
    """text with edit applied to each run of lines outside a Markdown fence; fenced lines
    are kept as they are, so a key written in a code example is still read whole."""
    out, run, fence = [], [], None
    for line in text.split("\n"):
        m = fence_marker(line.rstrip("\r"))
        if fence is None and not m:
            run.append(line)
            continue
        if run:
            out.append(edit("\n".join(run)))
            run = []
        if fence is None:
            fence = (m[0], m[1])
        elif m and m[0] == fence[0] and m[1] >= fence[1] and not m[2].strip():
            fence = None
        out.append(line)
    if run:
        out.append(edit("\n".join(run)))
    return "\n".join(out)


def plain(text):
    """HTML unescaped, Unicode in its compatibility composed form (NFKC: a combining accent
    joined to its letter), quotes and dashes made plain, whitespace collapsed to one space,
    case folded."""
    text = unicodedata.normalize("NFKC", html.unescape(text)).translate(QUOTES)
    return re.sub(r"\s+", " ", text).casefold().strip()


def normal(text, markdown=False):
    """Text as the key match reads it: a question directive's attributes skipped (outside
    fences in Markdown, and only in a real comment of a page, never escaped text), Markdown
    emphasis stripped outside fences, then plain()."""
    if markdown:
        text = outside_fences(text, lambda t: EMPHASIS.sub("", ATTRIBUTES.sub(r"\1", t)))
    else:
        text = ATTRIBUTES.sub(r"\1", text)
    return plain(text)


def unmatchable(answer):
    """True when a key holds something the match cannot look for in text: a date or time,
    true or false, an empty text, list or table."""
    if isinstance(answer, bool) or answer is None:
        return True
    if isinstance(answer, (int, float)):
        return False
    if isinstance(answer, str):
        return not answer.strip()
    if isinstance(answer, list):
        return not answer or any(unmatchable(a) for a in answer)
    if isinstance(answer, dict):
        return not answer or any(unmatchable(a) for a in answer.values())
    return True


def atoms(answer):
    """The texts of a key: a string or number itself, each item of a list or table."""
    if isinstance(answer, bool):
        return []
    if isinstance(answer, (int, float)):
        return [str(answer)]
    if isinstance(answer, str):
        return [answer]
    if isinstance(answer, list):
        return [a for item in answer for a in atoms(item)]
    if isinstance(answer, dict):
        return [a for item in answer.values() for a in atoms(item)]
    return []


def number(text):
    """The value of a number as NUMBER reads it, or None."""
    m = NUMBER.fullmatch(text.strip())
    if not m:
        return None
    sign, whole, frac = m.groups()
    return Decimal(sign + whole.replace(",", "") + ("." + frac if frac else ""))


def holds(text, answer, markdown=False):
    """True when normal(text) holds one of the key's texts as whole words, or, for a number,
    the same number however it is written (3.50 and 3.5, 1,500,000 and 1500000)."""
    hay = normal(text, markdown)
    numbers = None
    for atom in atoms(answer):
        needles = {plain(atom)}
        if markdown:
            needles.add(plain(EMPHASIS.sub("", atom)))
        value = number(atom)
        # A number is never part of another: `5` is not in `0.5.4` or `1.5`.
        before, after = (r"(?<!\w)(?<!\d\.)", r"(?!\w|\.\d)") if value is not None \
            else (r"(?<!\w)", r"(?!\w)")
        for needle in needles:
            if needle and re.search(before + re.escape(needle) + after, hay):
                return True
        if value is not None:
            if numbers is None:
                numbers = {number(m.group(0)) for m in NUMBER.finditer(hay)}
            if value in numbers:
                return True
    return False


ATTRIBUTE_TEXT = re.compile(r"""\s(?:alt|title|aria-label|aria-description|placeholder|value|content)\s*=\s*(?:"([^"]*)"|'([^']*)')""",
                            re.IGNORECASE)


def readable(text):
    """The text a reader of an HTML or SVG page meets: text, comments, and the alt, title,
    label and value attributes; never a script, a style sheet or the viewport tag, which the
    renderers write."""
    # A CDATA section is read on its own, then escaped, so a `<` left inside never starts a
    # tag that hides the words after the section (the match unescapes it again).
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>",
                  lambda m: html.escape(readable(m.group(1)), quote=False), text, flags=re.S)
    text = re.sub(r"<(script|style)\b[^>]*?(?<!/)>.*?</\1\s*>", " ", text, flags=re.S | re.I)
    # The viewport tag a renderer writes on every page (`initial-scale=1.0`) is no reader's text.
    text = re.sub(r"<meta\s[^>]*name\s*=\s*[\"']?viewport\b[^>]*>", " ", text, flags=re.I)
    out, at = [], 0
    for m in re.finditer(r"<!--(.*?)-->|<[^>]*>", text, flags=re.S):
        out.append(text[at:m.start()])
        if m.group(1) is not None:
            out.append(" <!--" + m.group(1) + "--> ")
        else:
            out.append(" " + " ".join(a or b for a, b in ATTRIBUTE_TEXT.findall(m.group(0))) + " ")
        at = m.end()
    out.append(text[at:])
    return "".join(out)


def without_comments(text):
    """A page's text with its comments removed, so a key split by a comment
    (`purple <!-- x -->heron`) is joined again."""
    return re.sub(r"<!--.*?-->", "", text, flags=re.S)


SCRIPT = re.compile(r"<script\b[^>]*?(?<!/)>(.*?)</script\s*>", re.S | re.I)
AUTHOR_ATTRIBUTE = re.compile(
    r"""[\s"'/](?:data-|on)[^\s"'>/=]*\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))""", re.I)


def author_values(text):
    """The values an author's HTML page holds outside its reader text: each inline script's
    body and each data- or event handler (`onclick`) attribute's value, one item each, never
    the markup around them, so a short key does not match a tag's number (`colspan="5"`).
    Read with the comments and without them: a script may stand in a comment, or hold one."""
    values = []
    for page in (text, without_comments(text)):
        values += [m.group(1) for m in SCRIPT.finditer(page)]
        rest = re.sub(r"<(script|style)\b[^>]*?(?<!/)>.*?</\1\s*>", " ", page, flags=re.S | re.I)
        for tag in re.finditer(r"<[^>]*>", rest):
            values += [a or b or c for a, b, c in AUTHOR_ATTRIBUTE.findall(tag.group(0))]
    return [v for v in values if v.strip()]
