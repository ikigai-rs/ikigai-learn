# ikigai-learn

Self-paced courses as resources for [ikigai](https://github.com/ikigai-rs): a course is a list of
names, a learner's work is a [gonk](https://github.com/ikigai-rs/ikigai-gonk) ledger, review is a
tuplespace, and progress is a question the kernel answers, never stored state.

Everything a course is made of has a name under `urn:iki:learn:`. A unit is an authored Markdown file
(a [Lectern](https://github.com/bsletten/lectern-slides) deck or a Book chapter) that an author
writes in git and a learner never writes. A release pins a course to a git tag, so everything in it
resolves the same way for years and caches for good. A learner's answers, submissions and notes are
their own atoms, read over the shared names of the release they enrolled in, and their capability
decides which graphs exist, so there is nothing to filter afterward.

Status: **the release grant is built** (`ikigai_learn::release`, ledger #4151), and **stage W1
is built** (`ikigai_learn::course`, `tools/build_release.py`, ledger #4458): a course release
built by Lectern at a git tag, served as the course, unit, form and slide names marked below.
**Runnable code is replayed at build time** (ledger #4461): every transcript and cell in a
unit, against the pinned `ikigai`, before a release is written. **Chapter units are built** (ledger #4465): a unit may be one chapter of an mdBook book, or a
range of one, built by a pinned mdBook under the course's one Lectern theme and cited by section;
a chapter unit may list up to three ranges, each its own page (ledger #5364). **Teacher profiles are built**
(`ikigai_learn::teacher`, ledger #4528). **Class offerings and their listings are built**
(`ikigai_learn::class`, ledger #4529). **Sessions and the class schedule are built** (`ikigai_learn::session`, ledger #4530). **Inline questions and sealed keys are built**
(`ikigai_learn::question`, `ikigai_learn::key`, ledger #4466). Everything else in the map below is the plan,
tracked as ledger #4142 and its children.

## What the design encodes

Each of these is a consequence in the resource map, not a preference:

- **Retrieval, not rereading.** Questions sit inside every unit, and nothing anywhere marks a page
  "read": practice testing and spaced practice are the techniques with strong evidence behind them
  (Roediger and Karpicke 2006; Dunlosky et al. 2013).
- **Spaced review.** A review queue whose schedule is data (Leitner boxes first), and mastery that
  needs two sessions at least a day apart (Cepeda et al. 2006).
- **Mastery before progression.** `next` offers the first unmastered unit, not the next one in
  order (Bloom 1984; Kulik, Kulik and Bangert-Drowns 1990).
- **Short units**, about six minutes each (Guo, Kim and Rubin 2014), and early exercises that are
  worked examples whose support fades (Sweller, van Merriënboer and Paas 2019).
- **A wrong answer is a value**, a verdict of `incorrect`, never a refusal, so reviews stay
  cacheable. A "not yet" ("I don't understand this yet") is excluded from every evaluation by
  construction.
- **No model verdict.** A verdict is a person's, then the deterministic checks', then `pending`. A
  model may draft feedback, which is shown as a draft in its own graph, never as a grade.

## The resource map (planned)

Names are singular, the type first, and every partition is by a named key.

### Content: authored, and immutable at a release

| Name | What it is |
|---|---|
| `urn:iki:learn:unit:name:{u}` | a unit: an authored Lectern deck or Book chapter, read through ikigai-fs or ikigai-repo |
| `urn:iki:learn:unit:name:{u}:release:id:{r}` | **built.** The unit at a release's git tag, with its declared source kind (`lectern-deck` or `mdbook-chapter`), the course theme, what built it (the Lectern commit, or the mdBook version), its forms, and its slides (a deck) or sections (a chapter, with its source file and any range); a chapter's `pages` list its pages in order, the `page` form first; cacheable forever |
| `urn:iki:learn:unit:name:{u}:release:id:{r}:form:name:{f}` | **built.** A face of the unit's build at a release: a deck's `slides` (Lectern's reveal HTML), `outline` and `transcript` (Lectern's outline); a chapter's `page` (mdBook's HTML, showing only the unit's range) |
| `urn:iki:learn:unit:name:{u}:release:id:{r}:part:number:{n}` | **built.** Page `n`, from 2, of a chapter unit that lists several ranges: mdBook's HTML for its `n`th range, with "Part n of N" in its text and plain previous and next links to the unit's other pages. The first page is the `page` form; NotFound for page 1, past the last page, and for a deck (ledger #5364) |
| `urn:iki:learn:unit:name:{u}:form:name:{f}` | the unit as `slides` (HTML), `page` (an article), `transcript` (prose, notes and diagram descriptions, for screen readers and audio) or `handout` (PDF) |
| `urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}` | **built.** One slide at a release, 1-based, citable by feedback and the tutor, naming its source file and slide number; its HTML face is the slides form plus `#/{n-1}` |
| `urn:iki:learn:slide:unit:name:{u}:range:{spec}` | a slide range in Lectern's `#1-3,14` grammar |
| `urn:iki:learn:section:unit:name:{u}:release:id:{r}:anchor:name:{a}` | **built.** One section of a chapter unit at a release: one per heading anchor in the chapter (or in the unit's range of it), citable by feedback and the tutor as a slide is, naming its source file, heading and level; its HTML face is the page that holds it (the page form, or a `part:number:{n}`) plus `#{a}` |
| `urn:iki:learn:lift:unit:name:{u}` | the unit's structure as RDF: ikigai-markdown's lift plus a Lectern mapping |
| `urn:iki:learn:question:unit:name:{u}:release:id:{r}:id:{q}` | **built.** A question or exercise written inline as a `@question` directive, lifted at a release: its kind (`choice`, `short`, `exercise`), prompt, options, an exercise's `minutes`, checks and prediction, its card, and its provenance (file, and slide or section); never its key. See "Questions and exercises" below |
| `urn:iki:learn:key:course:id:{c}:release:id:{r}:unit:name:{u}:question:id:{q}` | **built.** A sealed answer key, from `sealed/keys/{u}.toml` in the course repository; Denied to every caller without `urn:cap:learn:key:read:course:id:{c}` |
| `urn:iki:learn:exercise:name:{e}` | an exercise: the task, the prediction to write first, whether an agent may help (`allowed`, `draft-only`, `none`), the evidence that counts as done, the rubric |
| `urn:iki:learn:check:exercise:name:{e}:name:{k}` | a check, as an ikigai-script resource |
| `urn:iki:learn:course:id:{c}` | a course; its public persistent IRI is `https://iriref.org/learn/course/id/{course}` |
| `urn:iki:learn:course:id:{c}:release:id:{r}` | **built.** A course release: its manifest at a git tag, its modules in order, each an ordered list of unit names at the release |
| `urn:iki:learn:rule:course:id:{c}:name:{n}` | a mastery rule, as data |
| `urn:iki:learn:schedule:name:{s}` | a review schedule, as data |

### Teachers and classes

| Name | What it is |
|---|---|
| `urn:iki:learn:teacher:id:{t}` | **Built.** JSON profile with display name, bio, photo asset, topics, links, time zone, and publication setting. Bound to a gonk person, whose IRI is returned only to that person. |
| `urn:iki:learn:teacher:id:{t}:form:name:page` | **Built.** HTML profile and class listing. Anonymous visitors may read a published profile and see only listed classes. The teacher can also see their private profile and classes they hold permission to read. |
| `https://iriref.org/learn/teacher/id/{t}` | **Built in the teacher space.** The persistent IRI and canonical link for that page. Serving it on the public web requires deployment routing. |
| `urn:iki:learn:class:id:{k}` | **Built.** A class offering of one course release, with teachers, schedule, terms, layers, and five policy dimensions. |
| `urn:iki:learn:class:id:{k}:form:name:page` | **Built.** HTML face of the offering, including its terms. |
| `https://iriref.org/learn/class/id/{k}` | **Built in the class space.** Persistent alias and canonical link for the class page, routed by the serving host. |
| `urn:iki:learn:class:course:id:{c}` | **Built.** Offerings of a course across its releases, filtered by the caller's capability. |
| `urn:iki:learn:class:teacher:id:{t}` | **Built.** Offerings by teacher, filtered by the caller's capability. This composition feeds the teacher page. |
| `urn:iki:learn:class:id:{k}:session:id:{s}` | **Built.** A session atom the class's teachers write (`urn:cap:learn:class:write:id:{k}`): its kind (`lecture`, `lab`, `review`, `office-hours`), first start as a wall time, duration in minutes, IANA zone, presenter (one of the class's teachers), meeting reference, and an RFC 5545 RRULE with skipped dates (EXDATE), or no rule. A rule meets at most once a day. Readable by whoever can read the class; cacheable. A class has up to 200 sessions; Sink may pass `if-none-match=*` to create only, or omit it to replace; Delete removes one and returns its full session name as plain text. Creating a taken ID returns Conflict and deleting a missing ID returns NotFound. A session may meet no more than 1,000 times inside the class dates. |
| `urn:iki:learn:class:id:{k}:session` | **Built.** JSON array of session IDs in sorted order, readable by anyone who can read the class. It lists `class/{k}/session/*.json` through the kernel; no second index. It is live and uncacheable because the filesystem does not invalidate directory listings when a child is written. |
| `urn:iki:learn:class:id:{k}:session:id:{s}:date:{d}` | **Built.** The session's occurrence on local date `{d}` (`2026-12-01`) in its zone: start and end as RFC 3339 instants, kind, presenter and meeting. Expanded by the shared recurrence resource `urn:tz:expand` (ikigai-tz), DST-correct, never by a private expansion; NotFound on a date the session does not meet. A composition; cacheable |
| `urn:iki:learn:class:id:{k}:schedule` | **Built.** A live JSON object with two arrays, `{"occurrences": [...], "problems": [...]}`. Each meeting in the class dates is expanded by `urn:tz:expand` and ordered by start instant, then session name. Each problem gives the full `session` name and an `error` sentence. Both arrays are present even when empty. |
| `urn:iki:learn:catalog` | **Built.** Listed classes open at the kernel's current time, read under the caller's capability. |
| `urn:iki:learn:session:storage:operation:name:{read,write,list}` | **Built.** Kernel storage doors with the same per-class access checks; `session::grants()` supplies their file access. |
| `urn:iki:learn:class:storage:operation:name:{read,write}` | **Built.** Shared kernel storage doors, keyed by their `id` argument with the same per-class checks as the atom. Individual IDs are not exposed as kernel bindings. |

### The learner's space

| Name | What it is |
|---|---|
| `urn:iki:learn:student:id:{student}` | a student, with an opaque id that is never a name or email; public persistent IRI `https://iriref.org/learn/student/id/{student}` |
| `urn:iki:learn:student:id:{student}:certificate` | the student's certificate list, readable by that student; public persistent IRI `https://iriref.org/learn/student/id/{student}/certificate` |
| `urn:iki:learn:student:id:{student}:certificate:id:{cert}` | a certificate the student sets to PUBLISHED or UNPUBLISHED; only a published certificate answers anyone else. Public persistent IRI `https://iriref.org/learn/student/id/{student}/certificate/id/{cert}` |
| `urn:iki:learn:learner:id:{l}` | a learner: a principal (a passkey for a person, a certificate for their agent) |
| `urn:iki:learn:enroll:course:id:{c}` | the enroll Sink: writes an enrollment, creates a named ledger with an opaque name, and seeds one item per exercise |
| `urn:iki:learn:enrollment:id:{n}` | an enrollment atom |
| `urn:iki:learn:response:enrollment:id:{n}:question:id:{q}:id:{r}` | a response, append-only |
| `urn:iki:learn:result:submission:id:{s}:check:name:{k}` | a check's result, cached by submission digest and check version |
| `urn:iki:learn:verdict:submission:id:{s}` | the verdict: a person's, then the checks', then `pending` |
| `urn:iki:learn:review:enrollment:id:{n}:date:{d}` | the review queue for a day: a composition |
| `urn:iki:learn:next:enrollment:id:{n}` | the next thing to work on: a composition |
| `urn:iki:learn:release:enrollment:id:{n}` | **built.** The release set: for the learner alone, a Turtle listing of each release on the enrollment (its party, scopes and expiry), which a devices-and-grants page lists and revokes from; never cached |
| `urn:iki:learn:release:enrollment:id:{n}:party:id:{p}` | **built.** A release: part of the learner's record shared with one party (`{p}` is the bare-hex BLAKE3 digest of the party's principal), with its scopes and expiry. An atom only the learner writes (Sink), which a rewrite may only narrow; Delete revokes it |
| `urn:iki:learn:credential:enrollment:id:{n}` | **built.** The `credential` view: the issued credential |
| `urn:iki:learn:completion:enrollment:id:{n}` | **built.** The `completion` view: complete or not, and when |
| `urn:iki:learn:progress:enrollment:id:{n}` | **built.** The `progress` view: mastery per unit and the verdict per exercise |
| `urn:iki:learn:submission:enrollment:id:{n}:exercise:name:{e}` | **built.** The `submission` view: the work submitted for one exercise |


The student and certificate resources are planned for the credential work. Their public IRIs
are the intended persistent identifiers; this repository does not register them.

## Upgrade from older versions

For sessions, mount `session::space_for_classes(["class-id", ...])` before `class::space`,
install the updated `session::grants()`, and continue mounting `urn:tz:expand`. Existing
`session::space` calls accepting `(class, session)` pairs still work, but each pair now
serves every session in that class; a class with no old pair needs `space_for_classes`.
Session files do not move. The new grant adds file listing and delete access to the session
storage doors. The filesystem must support atomic `if-none-match=*` for create-only writes
(the ikigai-fs wasm backend refuses them). Route all session writes for a shared class directory
through one mounted session space: its asynchronous lock serializes the 200-session count
with writes and deletes, but separate mounts or direct file writes do not share that lock.

Schedule readers should iterate over `occurrences` for meetings and show `problems` separately.
A damaged session, an invalid stored rule or a session that exceeds 1,000 meetings after
the class dates grow gets its own problem. Other sessions still appear. A session deleted
between listing and reading is skipped. A denied read or unavailable recurrence service
still stops the schedule.

The session list and schedule stay uncached. The kernel never caches a folder listing,
and a second index could disagree with the files. The next read picks up creates and deletes.
On an arm64 Mac, the median of 101 release-mode schedule reads after one warm-up was as follows.
Each weekly session had three meetings in the class window. The comparison uses the first
version of this change and the version with separate, directly serialized arrays.

| Weekly sessions | Before | After |
|---|---:|---:|
| 3 | 0.267 ms | 0.253 ms |
| 20 | 0.477 ms | 0.401 ms |
| 200 | 1.694 ms | 1.233 ms |

Run `cargo test --release --test session repeated_schedule_reads -- --ignored --nocapture`
to measure the current version locally.

### Deprecated 0.1.0 names

These built names remain aliases in 0.2.0 and are scheduled for removal in 0.3.0. Each maps to
the corresponding canonical name above, and both answer the same bytes. The capability names
keep the ecosystem's `urn:cap:learn:` spelling, so existing capability grants remain valid.

| Deprecated alias | Canonical name |
|---|---|
| `urn:learn:course:name:{c}:release:{r}` | `urn:iki:learn:course:id:{c}:release:id:{r}` |
| `urn:learn:unit:name:{u}:release:{r}` | `urn:iki:learn:unit:name:{u}:release:id:{r}` |
| `urn:learn:unit:name:{u}:release:{r}:form:{f}` | `urn:iki:learn:unit:name:{u}:release:id:{r}:form:name:{f}` |
| `urn:learn:slide:unit:{u}:release:{r}:number:{n}` | `urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}` |
| `urn:learn:release:enrollment:{n}` | `urn:iki:learn:release:enrollment:id:{n}` |
| `urn:learn:release:enrollment:{n}:party:{p}` | `urn:iki:learn:release:enrollment:id:{n}:party:id:{p}` |
| `urn:learn:credential:enrollment:{n}` | `urn:iki:learn:credential:enrollment:id:{n}` |
| `urn:learn:completion:enrollment:{n}` | `urn:iki:learn:completion:enrollment:id:{n}` |
| `urn:learn:progress:enrollment:{n}` | `urn:iki:learn:progress:enrollment:id:{n}` |
| `urn:learn:submission:enrollment:{n}:exercise:{e}` | `urn:iki:learn:submission:enrollment:id:{n}:exercise:name:{e}` |

0.2.0 also reads the deprecated `urn:learn:manifest:v1` format and old `urn:learn:term:`
release and enrollment atoms. New atoms and manifests use `urn:iki:learn:`. Before serving an
upgraded state root, hosts call `release::migrate_legacy_releases(&kernel, &capability)` with
permission to list, read and write the state root. It backs up each original release beside it
as `.ttl.v0.1.0.bak` before an atomic conditional replacement, refuses concurrent changes, and
is safe to rerun. A release write also migrates that release if the startup migration was not
run. The migration requires a file space supporting atomic conditional writes; ikigai-fs's wasm
backend refuses those writes, so migrate the state root on a supporting host before using it there.
Change consumers of returned names and vocabulary to the canonical names before 0.3.0. Update
course manifests to `urn:iki:learn:manifest:v1`; old manifests remain readable in 0.2.0.

Mastery and progress are compositions too: stored SPARQL or s-expression programs over one
learner's atoms, so an answer recomputes one learner's progress and nobody else's.

### Review

Grading is a tuplespace layer: one offer per submission carrying the enrollment's pseudonym, never
the learner's name (blind grading), with a lease so a grader who wanders off releases it. Checks
run in a sandboxed worker, and the report is mirrored onto the learner's ledger item.

## Errors as contract

Denied (no capability, a sealed name), Conflict (a second enrollment in one release, a taken item),
NotFound (an unknown course, unit or release), InvalidArgument (a malformed answer).

## Course releases: built by Lectern at a git tag

A course is authored in git: a manifest, `course.toml` (this module's own format,
`format = "urn:iki:learn:manifest:v1"`, never Lectern's `deck.toml`), naming the modules in order,
each an ordered list of units, and each unit's source kind and directory. TOML because the
builder reads it with Python's standard `tomllib`, the crate with the wasm-clean `toml` parser,
and authors already write TOML for Lectern.

`tools/build_release.py` runs in CI at the release's tag, with Lectern installed by
`tools/install_lectern.sh` at a pinned commit and its dependencies from a hash-locked file
(`tools/lectern-requirements.txt`). For each unit it runs `lectern assemble` (the `@from` map)
and `lectern build` (the reveal slides and the outline), and writes a self-contained release
directory: `{r}/course/{c}/manifest.toml` and `{r}/unit/{u}/` (`unit.toml`, `assembled.md`,
`slides/`, `outline.md`; a chapter unit's files are in "Chapter units" below). Lectern and
mdBook run only there, never inside an endpoint, so the crate stays
wasm-clean and Python stays out of the kernel. The PDF needs Playwright and Chromium, so it is
built only with `--pdf` and never in CI. The builder refuses, with one sentence saying what to
change, a URL `asset_base` (any scheme, or `//`), a source kind it does not know, a reveal
deck in Lectern's `cdn` asset mode, a unit with no `deck.toml`, a
`LECTERN_COMMIT` that is unset or is not the installed commit, and a built page that loads
anything from another host.

Every reveal deck builds with `[reveal] assets = "vendored"` (or `"local"`): Lectern, from its
pinned commit (`ffde44f2`, lectern-slides PR 14), copies an unmodified reveal.js 5.1.0 subset into
`slides/assets/` under content-hashed names, and the page loads only those relative paths. The
builder refuses a reveal deck left in Lectern's default `cdn` mode before it builds, and checks
every built page again for any load from another host, so a viewer's request never goes to a host
nobody here controls. Lectern itself refuses Mermaid, `[reveal] math` and `font_awesome = true`
in its self-contained modes, so a deck that uses them waits for a Lectern follow-up. The
committed `sample/release` is the builder's real output at the pin, byte for byte, and CI
rebuilds it to check that; the endpoints and their tests read it.

`ikigai_learn::course::space(store)` serves the names over the release directory a host mounts
as `urn:file:{store}/` (ikigai-fs, or ikigai-repo at the tag). Each is a composition over the
release's files read through the kernel: cacheable, hanging from those files' golden threads,
storing nothing. A slide is named from the assembled deck's `---` boundaries (outside code
fences, as Lectern splits them) and the first `<!-- @from PATH slide=N -->` in it.

**A departure, said plainly:** the form and slide names carry the release,
`urn:iki:learn:unit:name:{u}:release:id:{r}:form:name:{f}` and `urn:iki:learn:slide:unit:name:{u}:release:id:{r}:number:{n}`,
because without the release key a slide cannot resolve, or cache, for good.

| Capability | What it allows |
|---|---|
| `urn:cap:learn:course:read` | reading a course release's names: course content, not anyone's record |
| `urn:cap:fs:read:{store}` | reading the release directory; every course door declares it too, and narrows its reads to it |

The published grant is `course::reader_grant(store)`: exactly those two. The kernel refuses a
caller missing either before a door runs, and `urn:cap:learn:release:read`, which reads a
learner's shared record, does not read a course.

## Chapter units: one mdBook chapter, or a range of one

A unit may declare `kind = "mdbook-chapter"`: `path` is the book's directory (the one holding
`book.toml`), `chapter` the chapter's path as the book's `SUMMARY.md` links it. A unit is about
six minutes and a Book chapter is often longer, so a unit may also name a range with `from`
(and optionally `to`): the chapter from the heading anchored `from` up to, but not including,
the heading anchored `to` (to the end when `to` is absent). Anchors are the ids mdBook gives
the headings, as the built page shows them.

```toml
[unit.spacing]
kind = "mdbook-chapter"
path = "books/learning"
chapter = "practice/retrieval.md"
from = "spacing-it-out"
to = "what-to-try-next"
```

`tools/chapter.py` builds it as a book of one: the book's directory is copied, its `SUMMARY.md`
replaced by one entry naming the chapter, and **mdBook 0.5.4** builds it with search, print and
the Rust playground's Run button off. The version is pinned (`tools/install_lectern.sh` installs it
beside Lectern through `tools/install_mdbook.sh`, which checks the release archive against its
SHA-256, and the builder refuses any other version). The installer pins mdBook's own archive
for x86_64 Linux, Apple silicon and ARM Linux, each with its own SHA-256, and checks it with
`sha256sum`, or `shasum -a 256` where that is missing (as on a Mac). Any other platform is
refused: install mdBook 0.5.4 another way and set `MDBOOK` to it, and `install_lectern.sh`
then fetches none. It is pinned because a
release must rebuild byte for byte at its tag for years, unlike ikigai-tutorial's CI, which
takes the newest mdBook on purpose to find breakage early. 0.5.4 is the newest release and the
one ikigai-tutorial's Books are measured on. The release keeps the chapter page and its
no-script sidebar under `{r}/unit/{u}/page/`. The unit's `sections.json` has one entry per
heading anchor kept. For a range, the page's `<main>` holds only the range, and only its
headings are sections.

**Up to three ranges, each its own page** (ledger #5364). A short unit often needs a section of
one chapter, then the matching section of another. A unit may list its ranges in order, one to
three of them, as `[[unit.{u}.range]]` tables, each with a `chapter` and an optional `from` and
`to`, all from the unit's one book. The form with one `chapter` stays valid and means a list of
one; it builds the same release as before.

```toml
[unit.review]
kind = "mdbook-chapter"
path = "books/learning"

[[unit.review.range]]
chapter = "practice/retrieval.md"
from = "what-to-try-next"

[[unit.review.range]]
chapter = "practice/sleep.md"
```

Each range is built as its own book of one and published as a page of its own, never joined
with another: a page with runnable cells has one kernel, and the answers it shows depend on the
cells above. The first page sits under `{r}/unit/{u}/page/`, as for one range, and is the `page`
form; page `n` sits under `{r}/unit/{u}/part/{n}/` and is
`urn:iki:learn:unit:name:{u}:release:id:{r}:part:number:{n}`. `unit.toml` names the first page as
before and each other in a `[[part]]` table with its `number`, `chapter`, `page`, `from` and `to`;
a section on page `n` says `"part": n` in `sections.json`. A release built before this change has
neither and reads as a unit of one page. Each page says where it is (`Part 2 of 3`) at the top
of its `<main>`, and ends with a `<nav aria-label="Parts of this unit">` of plain previous and
next links, which work with no script. The chapter link rules hold on every page, and a link
from one range to a chapter, or to a heading, an author's `id` or a footnote, that another range
of the unit holds goes to that page. A section's name does not say which range it came from, so the builder refuses two ranges
of one unit that hold the same heading anchor, naming the unit and the anchor. It refuses no
ranges or more than three, `chapter`, `from` or `to` set beside the list, a range that is not a
table, and a field a range does not have, each naming the unit. Two units may use the same range;
a question in it still belongs to one unit only, as below, and to one page of that unit. Chapter
text may not hold `</main>`, in a comment or a script either, since it would end the page's text
early. Three is the dispatcher's small first
choice, and may change once real units exist.

**Links to the published book.** In `course.toml`, key the book table by the same
directory string as the chapter unit's `path`. Use the HTTPS directory that contains
the published book's pages, including any site prefix.

```toml
[book."books/learning"]
published = "https://books.example/learning/"
```

All units with that path share the address. Use the directory, for example
`https://books.example/learning/`, without a file name such as `index.html`, credentials,
a query or a fragment. A trailing slash is optional unless the directory name looks
like a file name, as in `https://user.github.io/my.book/`. The builder refuses a
book table that no chapter unit uses and any
field other than `published` and `linked`.

**Links to other published places.** Books published under one address often link to each
other with relative links, such as `gonk/index.html` from the main Book of
`https://ikigai-rs.github.io/ikigai-tutorial/`. List each such place in `linked`:

```toml
[book."books/learning"]
published = "https://books.example/learning/"
linked = [
  "https://books.example/learning/gonk/",
  "https://books.example/learning/toolbox/",
]
```

Each address follows the rules for `published`, and `linked` without `published` is refused,
because relative links are resolved against it. A link a reader follows (`<a>` or `<area>` in
the chapter text) that matches no chapter, file or heading of the book is resolved against
the page's published address, as a browser would. If the result lies under a listed address,
compared by whole path segments after `..` and percent-encoding are settled, the link leads
there with its query and fragment kept. `…/gonk/` does not cover `…/gonk-old/x.html`, and a
path with an encoded slash or backslash is never covered. A listed address that contains the
book itself, such as the root of a site of Books, covers the pages beside the book and not the
book's own, so a mistyped chapter is still refused. What is in the book wins: a chapter,
file or heading that matches keeps leading where it did. Images, scripts, stylesheets and
frames are not links a reader follows, and a load from another host is still refused.
A link to a Book that is also a unit of this course still leads to that Book's published site.

The builder cannot know that those pages exist and makes no network request. At the end of a
build it prints each such address once, sorted, so the author can check them.

Deferred: leading such a link to the course's own unit for that page, instead of the
published site. Trigger: a course whose units cover a sibling Book that a learner should
read inside the course rather than on its site.

The builder reads Markdown links in the original `SUMMARY.md`, including titles with
brackets, link titles and paths with spaces written as `my%20ch.md` or `<my ch.md>`.
Only the first link in each list item counts. Commented entries do not count.
A link to `d/` leads to `d/index.html` when
`d/README.md` is a chapter. At the book root, `index.html` also works when the
first chapter has another name.

After cutting the range the builder checks links to this chapter's omitted headings.
For example, in the spacing range above, `#retrieval-practice` leads to
`https://books.example/learning/practice/retrieval.html#retrieval-practice`. A retained
heading, footnote or author-supplied ID stays local, as do `#top` and same-page
text fragments such as `#:~:text=Lesson`. A file mdBook copies, including
an HTML attachment, still ships with the release. A relative link inside the book
that matches no chapter, file or local target stops the build and names the page
and link, and, when the book has `published`, the full address it would lead to. So does
a link that climbs out of the book or starts with a slash. For a page published beside the
book, such as another Book under the same address, list its place in `linked`. For a page on another site, use its full HTTPS address.
Without `published`, the first link that needs it stops the build
and the message names the unit and rendered link. A unit without such links needs
no address.

Outbound web links in the chapter text carry the accessible description “Leaves this
course.” The reader chooses whether to follow them. The release still refuses remote
loads, including images or scripts from the published book's own host.

**What ships.** All units from one book share a directory at
`{r}/assets/{course}/{first-unit}/`, named for the first unit of that book in module order.
A host must serve the whole release folder, including `assets/`, under the same URL prefix.
A deck-only course needs no shared asset directory. Relative URLs lead from the pages to
one copy of each file, and the sidebar and retained heading links stay in the current unit. Books
have separate directories so two books can use the same file name for different pictures.

The builder starts with each finished page **after** cutting the range. It follows local
links, images, scripts, stylesheets and their dependencies, including CSS `@import`,
`url()` and `image-set()`, image candidates in `srcset` and `imagesrcset`, and inline SVG
paint, filter, mask, clipping and `feImage` references. The bundled fonts keep their licenses.
A file under the book's source directory (normally `src/`) ships only if a page uses it
or a unit names it explicitly.
A file mentioned only in a comment, code example or omitted range stays out. The builder
refuses a source file that would overwrite the generated chapter page or `toc.html`.
It also refuses any symbolic link in the book that leads outside the course, and any
shared path that would hold two different files. Keep mdBook's file hashing enabled so chapters
with different sidebars get different script names.

For files loaded only by scripts, add a line such as `assets = ["kernel.wasm"]` to the
chapter's `[unit.spacing]` table in `course.toml`. List individual paths relative to the
book's source directory. The builder refuses missing files, directories, paths outside
that directory and files mdBook does not copy as assets. The shared directory preserves
the book's asset layout. In a published chapter, mdBook's `path_to_root` points to this
shared directory, including the trailing slash, even for a chapter at the book root.
Use `new URL(path_to_root || "./", document.baseURI)` as the base for named files.
The sidebar uses a separate `mdbook_navigation_root` to stay in the unit. A custom
`theme/index.hbs` must declare `path_to_root` in a script with `const`, `let` or `var`,
using `""` at the book root or one `../` per directory level, as in
`var path_to_root = "../";`. Single quotes also work. The semicolon is optional at
the end of a line. The builder rewrites every such declaration and refuses a page
without one.

A script beside the kernel can use
`new URL("kernel.wasm", document.currentScript.src)` while it runs, or
`new URL("kernel.wasm", import.meta.url)` in a module. A bare `fetch("kernel.wasm")`
would resolve relative to the unit page. The builder refuses literal relative imports
of existing files in inline module scripts and iframe loads of local directories. Move
the import into a separate script; literal relative imports in shared scripts are followed.
The builder refuses import maps and XML stylesheet processing instructions; use direct
module paths and document stylesheet links instead. In shared scripts, static imports and re-exports
must use relative paths to existing files. The builder follows literal relative paths in
dynamic imports, ignores bare names such as `import("node:fs")` and leaves computed
paths to the author. List their targets in `assets`. A template literal without
substitutions counts as a literal path. The builder follows references in shared XHTML
(`.xhtml` and `.xht`) and checks it for remote loads and answer text.
The builder refuses links to folders without a chapter index. Link directly to a
file such as `folder/index.html`. Frames also need a file. For a page on another
site or Book, use its full `https://` address.

**Six-range measurement.** The `six_ranges` fixture in `tools/test_build_release.py` uses
the sample book with six headings, one shared curve image, a 1 MiB stand-in for a
script-loaded kernel and an unused 13-byte draft. Summing regular file sizes across the
chapter-only release gave 10,949,648 bytes before sharing and 1,913,305 bytes after,
a reduction of 82.5%. The test compares every path and byte across two builds.

**Includes.** mdBook reads `{{#include}}`, `{{#rustdoc_include}}` and `{{#playground}}` files
relative to the file that names them. The book is built where it sits in the course, and an
included file outside the book but inside the course directory is copied there for the build,
so it resolves; only what it puts into the page ships. An include that leaves the course
directory, or names a file that is not there, is refused, naming the unit and the file:
mdBook itself would exit 0 and publish the raw `{{#include …}}` text. Any other ERROR line
mdBook writes (a file it cannot read as UTF-8, say) refuses the build too.

The builder refuses, naming the unit, a book with no `book.toml`, a chapter `SUMMARY.md` does
not link, a book that enables MathJax (mdBook loads it from a CDN) or lists an `additional-js`
or `additional-css` URL, an anchor the chapter does not have, a range whose `to` does not come
after its `from`, a range whose `from` or `to` heading sits inside another element of the page's
`<main>` (a `<details>`, say, which the range would cut in half), a heading whose anchor cannot
be a key, and an mdBook that is not 0.5.4.

**mdBook's sidebar toggle.** mdBook 0.5.4's sidebar toggle is a `<label>` carrying
`aria-controls` and, once its script runs, `aria-expanded`, which a label may not have, in a
menu bar outside every landmark (axe-core 4.10.3: `aria-allowed-attr`, `region`). The builder
repairs every chapter page's markup, whatever book it comes from. The menu bar gets
`role="banner"`, and the toggle becomes a real `<button>` with the label's id, name and
`aria-controls`. mdBook's `book.js` binds to that id, so it writes `aria-expanded` to the
button. A small script the builder adds (`ikigai-learn-a11y.js`, last after the book's own)
toggles the sidebar on the button's click. A plain label with no ARIA stays for a reader with
scripts off and is hidden once the script runs. A book that repairs the same markup itself, like
the ikigai Book's `js/a11y.js`, looks for a `<label>` and a menu bar without a role, finds a
button and a banner, and does nothing, so the two repairs never both run.

**One theme for both kinds.** `course.toml` names one Lectern theme (`theme = "base"`, the
default). Every deck builds with it (`lectern build -t`), and a deck that sets another theme
is refused. For chapters, `tools/lectern-mdbook-theme.toml` is the one table mapping Lectern's
tokens (`--bg`, `--fg`, `--accent`, `--muted`, `--code-bg`, `--code-fg`, `--rule`, the three
font stacks, `--fs-*` as proportions of `--fs-body`, `--lh-*`) onto mdBook's theme variables;
the builder writes it as the last `additional-css`, the same values for every mdBook theme
class, and hides mdBook's theme menu (one course, one theme). Syntax colors take the code color,
with bold and italic keeping keywords and comments apart, so code reads as it does on a slide.

**Contrast.** The builder then measures the cascade the built page actually links, in order,
the way ikigai-tutorial's `crates/book-a11y` measures its Books: the same text and link pairs
(search pairs omitted, since search is off), WCAG 2.2 AA at 4.5:1 for text and 3:1 for icons,
plus the code block's pair, in every mdBook theme class. A theme that fails is refused with the
pair, the ratio and what to change. With Lectern at the pin, `base`, `blue-professional`,
`broadside`, `long-table`, `monochrome` and `signal` pass; `cartesian`, `grove`, `mat`,
`sakura-chroma`, `soft-editorial` and `vellum` are refused, each for its `--accent` as link
color (3.08:1 to 4.11:1).

**Runnable code.** A chapter unit's runnable cell is `<ikigai-cell>`, ledger #4460's shared
element in ikigai-web-demo, as a deck's will be; wiring it in is a follow-up, and no third
runner is added. A book's own `additional-js` ships with its page unchanged, and the ikigai
Book's Run cells (`js/run.js`) work in a unit when the Book's kernel is there. `run.js` loads
`wasm/book_wasm.js` and `wasm/book_wasm_bg.wasm` from the page's root. So put the kernel's
files (built by ikigai-tutorial's `pages.yml` from `crates/book-wasm`) in the book's
`src/wasm/`, and mdBook copies them into `page/wasm/`. Each unit then carries its own copy,
about 27 MB for the ikigai Book; sharing one copy across units is a later item. Without
those files the cells say the kernel did not load, and Run stays disabled. The build-time
check of code blocks is ledger #4461, for both kinds: "Runnable code: replayed at build time"
below.

## Runnable code: replayed at build time

A stale example must never ship, so `tools/build_release.py` replays every runnable code block
of every unit (`tools/runnable.py`, ledger #4461) against one pinned `ikigai`, and refuses the
release on a difference. Two forms are runnable, both already in use; there is no third.

- **A transcript**: a ```` ```text ```` fence whose lines beginning `ikigai> ` are typed, each
  followed by what it prints. This is the ikigai Book's form, and it is replayed by the Book's
  rules (`crates/book-urns/tests/book_transcripts.rs` and the README's "And the transcripts" in
  ikigai-rs/ikigai-tutorial): the `ikigai> ` lines are typed into one `ikigai --quiet` REPL on
  its stdin, a line at a time at a reader's pace (never as `-c` arguments), in a scratch home
  of its own, and the screen (stdout and stderr in the order written) is compared with the
  block's other lines. Verdict lines (any line in square brackets, as in the Book), durations, a trace
  node's verdict and a file thread's generation are normalized on both sides, a cache
  readout's tied rows are sorted, and a line that is `…` alone matches any run of lines.
- **A cell**: an ```` ```ikigai ```` fence, which a deck renders as `<ikigai-cell>`. It holds
  only the lines to run. A deck's or a page's cells share the reader's one kernel, so the
  builder types every cell's lines, in order, into one session per deck or per page, and a
  line the REPL refuses (an `error:` line) refuses the build. (Lectern at the pin still shows
  an `ikigai` fence as a code block; rendering it as `<ikigai-cell>` is the follow-up named
  above.)

Two declarations, an HTML comment within the five lines above the fence, never past an
earlier fence, exactly as the Book writes them:

- `<!-- transcript: continues -->`: the next part of the same sitting, replayed with the
  transcripts before it. In a deck that is the deck's earlier transcripts. In a chapter unit
  whose range begins with a `continues` block, it is the earlier blocks of its chapter, even
  those outside the range. A `continues` with nothing before it, after a `manual` block, or on
  a cell is refused.
- `<!-- transcript: manual — why -->`: a block the command line cannot answer (a cell whose
  kernel is the browser's and holds what the page declares, say). It is not run, and the build
  prints it with its reason. A `manual` with no reason is refused.

A refusal names the unit, the slide (a deck) or the section (a chapter, by its heading anchor),
the source file and line, and the first line that differs, with both sides. Every session has
a time limit (60 seconds), and one that does not finish is refused with that limit. The build
prints how many blocks it replayed and every manual block with its reason; none of that goes
into the release, so an unchanged course still builds byte for byte the same.

**Left out, and refused where used.** The Book's page declarations (`<!-- transcripts:
workspace … -->`, which copies repository files into the replay, and the console runner's
`home` and `normalize`), and the console runner's block kinds (`run`, `serve`, `stop`,
`restart`, `file`, `; normalize`, `; exit`). A runnable block in a file a chapter includes is
refused too (move it into the chapter), as is a range of a chapter with runnable blocks whose
Markdown headings do not match the headings mdBook built.

**Not checked.** A `rust` fence, or any fence other than these two, is not checked by this
builder.

**The pinned binary.** `ikigai-cli` 0.8.2, from its GitHub release `ikigai-cli-v0.8.2`:
`tools/install_ikigai.sh DIR` fetches the archive for x86_64 Linux, ARM Linux or Apple silicon
(the release's three platforms) and checks it against the SHA-256 written in the script before
unpacking it. `tools/install_lectern.sh` runs it into the environment's `bin/`, where the
builder looks, unless `IKIGAI` names another; either way the builder refuses any ikigai whose
`--version` is not `ikigai 0.8.2`, with a sentence that says what to run. A course with no
runnable block (or only manual ones) needs no binary.

**Nothing of the person's own.** Each session runs in a fresh scratch directory outside the
course, which is its working directory, `HOME`, every XDG directory, its `TMPDIR` and (named
with `--config-home`) its config home. Its environment is built from nothing: no inherited
variable reaches `ikigai`. `--no-config-mounts` declines any topology. Before a
course's first line the session is sealed (`cap seal`) to the jailed files, Lisp and the
kernel's own readouts, so no line reaches the network (a service on this machine included), a
Mac's Keychain, mail, a calendar or git; a block that needs one, or that shows
`capability: root`, is `manual`. Nothing of the course is copied in, so its `sealed/` keys are not in the replay's
file root (`urn:file:` is jailed there and refuses `..` and absolute paths). The replay is not
an operating-system sandbox: `ikigai` runs as the person building, and this builder does not
take away what that account could read through a module that opens the file system outside
the kernel's jailed file root.

## Questions and exercises: one directive for decks and chapters

A question is written inside a unit's Markdown, the same way in a Lectern deck and an mdBook
chapter, as an HTML comment, so a renderer without the card plugin builds the unit and shows
nothing (mdBook 0.5.4 and `lectern assemble` keep the comment as it is):

```markdown
<!-- @question id=why-test kind=choice
prompt: Which helps you remember more a week later?
option a: Rereading the chapter
option b: Testing yourself on it
-->

<!-- @question id=recall-three kind=exercise minutes=5 check=script,self
predict: How many of the three techniques will you recall
  without looking?
prompt: Write the three techniques from memory, then compare.
-->
```

The grammar, which `ikigai_learn::question::parse` and the builder's `tools/directive.py`
implement alike (both pinned to `docs/directive-vectors.json`, word for word):

```text
directive = "<!--" ws "@question" attrs NL { field NL } "-->" NL
attrs     = { ws name "=" value }      ; id (required), kind (required), minutes, check
kind      = "choice" | "short" | "exercise"
field     = "prompt:" text              ; required, once
          | "option" ws ID ":" text     ; choice only, two or more
          | "predict:" text             ; exercise only, asked before the task
          | ws text                     ; continues the field above
          | ""                          ; a blank line ends a continuation
```

- `<!--` starts its line, with no text, indent or list marker before it, and `-->` stands
  alone on the line that closes the directive (or ends the one-line form, with nothing after
  it). `<!--` and `@question` may sit on different lines, with only blank lines between
  them. The word after `@` ends at anything but a letter, a digit, `-` or `_`, so `@key:`,
  `@key=` and `@question:` are read as `@key` and `@question`. `@question` is written in
  lowercase; `@Question` and `@questions` are refused, and `@keyboard` is no directive.
  Extra dashes after `<!--` (`<!---`), a quote's `>` and any space before the word (a no-break
  or zero-width one too) are skipped, and the word is looked
  for at the start of every line of a comment: `@key`, `@keys`, `@answer`, `@key-q1` and
  `@key_q1` there are refused as a key in the source, and a `@question` after a note in its
  comment is refused, since it must open its comment. A directive never
  closed by the end of the file is refused, and so is one that starts inside another. A
  continued line is refused as a key only when a key field's name stands alone before its
  colon (`  answer: …`); `Answer in one sentence: yes or no.` is a prompt's words.
- `id` is a key, unique in its unit and in its page: two units cut from one chapter never
  share an id, and the builder refuses a directive that falls in two units' ranges.
- **An exercise states its own time**: `minutes=` is required on an exercise, and the card
  shows it beside the unit's reading time; it never counts toward the unit's six minutes.
- **Checks**: `check=script` (a program compares the answer, ledger #4150
  sandbox), `check=self` (the learner compares their answer with the key), or
  both. `person` is reserved and refused until it is built.
- **The key stays sealed until hand-in**: a `self` check declares that it needs the key
  afterwards (`"selfCheckOpens": "after-hand-in"`), and the builder refuses a `self` check
  with no key; how a host opens one key to one learner after a hand-in is a later item, and
  nothing here opens one.
- A directive inside fenced code in Markdown is an example, not a question; a line that
  starts with inline code in three backticks (`` ```x``` ``) is no fence. A built chapter
  page has no fences: mdBook has already escaped a fenced example, so the lift reads the
  page's HTML with no fence handling, and a page that shows a Markdown fence keeps its later
  questions.
- A directive never holds a key: an `answer` or `key` attribute, an `answer`, `key`,
  `correct` or `solution` field (an indented line that starts with one of those names and a
  colon too), or a `@key` or `@keys` directive in any case and any spelling above, a fenced
  example included, is refused.

Each refusal is one sentence naming the unit and the line, never the text of the line (it
could hold a key), nor an attribute's name or value that is not one a question has: `Unit `intro`, line 3: the question has no id: add `id=` with a name of
letters, digits, dots, hyphens and underscores.`

**The lift.** `urn:iki:learn:question:unit:name:{u}:release:id:{r}:id:{q}` reads the unit's
built files through the kernel, cacheable and hanging from their golden threads: a deck's
`assembled.md` (provenance: the slide and its `@from` source file and number) or a chapter's
page (provenance: the chapter file and the section heading above the directive). Only the
page's `<main>` is read, which the builder cuts to the unit's range, so a directive belongs to
the unit whose range holds it. The unit's JSON lists its questions. A learner's answer is not
part of this.

**Sealed keys.** Keys are per-unit TOML files at `sealed/keys/{u}.toml` in the course
repository (`[question.{q}]` with `answer = …`, and `taught = true` for a question whose
answer the unit teaches in its own words), outside every path a renderer reads. **A course
repository that holds keys must be private: its keys are plain text.** A host mounts each
course's keys at its tag as `urn:file:{sealed}/{c}/{r}/` on a store no course reader holds,
and serves `key::space(sealed)`. The key answers only under
`urn:cap:learn:key:read:course:id:{c}` (the published `key::holder_grant(sealed, c)`; the door
declares the `urn:cap:learn:key:read:course:id:*` family), never cached, and reads its file
narrowed to that course's file scope; a course reader, a learner, another course's key holder
and a holder of the file scope alone are Denied (`tests/question.rs`). A malformed key file is
refused by its line only, never its text.

**What the builder refuses** (`tools/build_release.py`, one sentence each, pinned in
`tools/test_build_release.py`), before anything is written:

- Anything under `sealed/` read into a unit: a unit whose path holds or sits in `sealed/`, and
  any include (at every depth), symlink, slide, partial or other file whose resolved path is
  under it. A chapter unit reads its chapter, the files it includes, and everything in its
  book's directory (the build copies it whole: `additional-css` and `-js`, `theme/`, and
  `src/`, which mdBook copies into its temporary output). A linked directory is entered, as the
  build's copy enters it, each real directory once so a link loop ends. Each parent of a
  resolved path is compared with `sealed/` as a file (`os.path.samefile`), never as text, so
  `SEALED/` on a file system that ignores case is refused too.
- A file in `sealed/keys/` that is not `{u}.toml` for a unit of the course (a misspelled
  `retreival.toml` would otherwise be checked against nothing; a name that starts with a dot,
  as `.gitkeep` or `.DS_Store`, is passed), a `.toml` file elsewhere under `sealed/`
  (`sealed/retrieval.toml`, `sealed/key/retrieval.toml`), and a key the match cannot
  look for: a date or time, true or false, or an empty text, list or table.
- Every directive the lift would refuse, in every Markdown file a unit reads (a deck's files,
  a chapter and the files it includes, at every depth), naming the source file and line; an id
  repeated in two files of one deck; then the same parse over the built `assembled.md` or
  page.
- **A key's text anywhere in a unit's source or built pages, prose included.** Each file a
  unit reads is compared with the keys of every unit that uses it, the second unit cut from
  one page included. Every text file is read, a file that is not UTF-8 too (each byte that is
  not decodes to U+FFFD). A binary file (a NUL byte in its first 8 KB: a picture, a font) is
  not text and is never matched; an SVG or HTML source is matched as a reader meets it, never
  its coordinates or markup. An HTML source (`.html`, `.htm`) is also matched by the values
  of its inline scripts and of its `data-` and event handler (`onclick`) attributes, each on
  its own, a script inside a comment too, never by its markup: so a
  key `5` builds beside `colspan="5"` and is refused in `<script>var n = 5;</script>` or
  `data-n="5"`. An XHTML source (`.xhtml`, `.xht`) is also matched whole, including scripts
  and attributes, and whole with its comments removed (`purple <!-- x -->heron`); an HTML or
  XHTML source is read once more with its comments removed, and a CDATA section is read as
  text, so a `<` inside one hides nothing after it. An SVG source is matched as a reader
  meets it only, never whole: a short key would match a coordinate. `book.toml` and `deck.toml` are not matched as sources, since
  neither is copied into a release and the built check reads what they produce. So a key `5`
  builds beside an ordinary picture, and a key `html` beside `[output.html]`. The match
  collapses whitespace, unescapes HTML, reads curly quotes as plain ones and folds case, for
  text, numbers and each item of a list; it reads Unicode in its NFKC form with every dash as
  `-` (`3–5 days` is `3-5 days`); it matches whole words, and a number by its value (`3.50`
  and `3.5`, `1,500,000` and `1500000`, never `01` and `1`), never as part of another (`5`
  is not in `0.5.4` or `1.5`). In Markdown, outside fences only, it strips emphasis and inline code markers
  (`zebra **crossing**`) and skips a directive's attributes, so a key `5` builds beside
  `minutes=5`; inside a fence it reads every word. A choice's key is an option id, which its directive
  names on purpose, and is never matched. A `taught = true` key is matched against its own
  directive only.
- Then, on its own, the **built release**: each unit's built pages (as the text a reader
  meets: text, comments, `alt`, `title`, labels; not the scripts, style sheets and viewport
  tag the renderers write, nor Lectern's `slides/assets/` or mdBook's `fonts/` and `css/`),
  its Markdown, JSON and TOML, and the copied course manifest, with the same match. Text the
  builder and the renderers write, never the author, is skipped, since a short key could
  match it by chance: the unit's `unit.toml`, mdBook's `toc.html` and favicon, the `@from`
  comments in `assembled.md` (`slide=1`), and a chapter page outside its `<title>` and
  `<main>`. So a key `5` builds in a chapter and a key `1` in a deck. Every file an author
  wrote or added is read whole. A deck's slides are not text a page shows: Lectern puts them
  in a `<script type="text/template">`, which the page reading skips, so its `assembled.md`
  is also rendered as CommonMark and read as its slides show it, where a link, inline HTML or
  a quoted line break inside a key (`zebra [crossing](…) at noon`) is joined again. A test turns
  the source check off to show this one stands alone.
- A directive that falls in two units of one page, a key for a question the unit does not
  declare, and a `check=self` exercise with no key.

**The card contract.** A renderer's card shows, in this order: the label (`Question: choose
one`, `Question: write a short answer`, or `Exercise, about N minutes`), an exercise's
prediction (`First, predict: …`) before the task, the prompt, and a choice's options as
`a. …`. Never a key, never an expected answer. **A card's text is plain text, never HTML or
Markdown: a renderer must escape it** (`<b>` in a prompt is shown as the characters `<b>`).
`Question::card()` gives the structure and its plain text, and `docs/card-vectors.json` pins
the vectors (directive in, card out, or the refusal), which the lectern-slides plugin and the
mdBook preprocessor items pin too:

| Directive | Card text |
|---|---|
| `kind=choice`, two options | `Question: choose one` / prompt / `a. Rereading the chapter` / `b. Testing yourself on it` |
| `kind=short` | `Question: write a short answer` / prompt |
| `kind=exercise minutes=5`, with `predict:` | `Exercise, about 5 minutes` / `First, predict: …` / prompt |
| `kind=exercise minutes=1` | `Exercise, about 1 minute` / prompt |
| HTML characters in a prompt | the characters as written, for the renderer to escape |
| an option continued on an indented line | the option's text joined with one space |
| CRLF line endings, or a blank line between fields | the same card as with LF and no blank line |
| text outside ASCII | the text as written |
| a directive in a fenced example | no card |
| a key field, a `@key`, a directive in a list item | the refusal sentence |

The sample course declares a question in each kind of unit, with made-up keys under
`sample/course/sealed/keys/`, and its first two chapter units are ranges that do not overlap. Its
third, `review`, lists two ranges from two chapters, each its own page.

## Hosting teacher profiles

Use an opaque teacher ID, independent of the gonk person's ID and never derived from an email.
Provision it with `teacher::space([id, …])` alongside the file space. For each provisioned ID,
install `teacher::grants(id)` with `Kernel::with_grants`. Core delegates only to exact bindings,
so the host's provisioning list determines which names a kernel instance serves. At
`urn:file:teacher/{t}/person.txt`, the host writes the existing authenticated gonk person IRI
(`urn:iki:gonk:person:id:{p}`) as plain UTF-8. Provisioning checks that person's identity on
the gonk side. Learn checks the binding against the caller's principal, not an identity field
in a request. Do not reassign an ID to another teacher or reuse it for a new profile.

Grant `teacher::writer_scope(id)` (`urn:cap:learn:teacher:write:id:{t}`) to the bound person,
not to public readers and not as a file grant. The teacher writes with a Sink at the atom's name
and a JSON `content` body containing `display_name`, `bio` (plain text), optional `photo_asset`
(a host-served image under `/assets/`), `topics` (strings), `links` (objects with `label` and
`href`, HTTPS without credentials), `time_zone` (IANA name), and an explicit Boolean `public`.
The Sink rejects JSON over 64 KiB before parsing. It accepts up to 200 characters for the display
name, 10,000 for the bio, 32 topics of up to 100 characters each, and 16 links with labels up to
200 characters and addresses up to 2,048. A photo asset path can be up to 256 characters.
The Sink replaces the editable atom at `urn:file:teacher/{t}/profile.json`. It never writes the
person binding. Do not grant direct access to these files to profile readers or writers.

A host using the built-in class space mounts `teacher::space_with_class_catalog([id, …])`.
It reads `urn:iki:learn:class:teacher:id:{t}` as the caller and additionally shows visitors only
listed classes on the profile. The teacher can see other classes on their own profile only
with the corresponding class grants. The original `teacher::space` still supports legacy
providers that answer the same name under the delegated `urn:cap:learn:class:list` scope.
Neither lookup widens access to the linked class. An empty array means no classes. A missing
provider displays “Class listings are not available.” The profile does not store another
list or query live availability. Profile writes and changes to cacheable class listings
invalidate the page through kernel dependencies.

Non-owners get the same NotFound reply for a private profile as for a missing profile, whether
reading the atom, page, or persistent alias.

Deployments route the public persistent path to this space without changing the IRI when
the serving host changes. This crate does not configure iriref.org. Serve public requests under
anonymous authority, not as the teacher, and do not share HTTP caches across callers or cache
responses past a visibility change. Serve profile photos without third-party redirects or tracking.

**Upgrade from older versions:** teacher state is new, so there is no migration for previous
course data or learner releases. Provision teacher IDs, bind their gonk person IRIs, and wire
the endpoint grants and persistent route on hosts that serve profiles.

## Classes: offering a course release

The host mounts `class::space([id, …])` beside the kernel file space and installs
`class::grants()` with `Kernel::with_grants`. The read and write delegates hold the class
storage directory (`urn:cap:fs:read:class` and `urn:cap:fs:write:class`), and the doors reach
only the `urn:file:class/{k}/class.json` files of provisioned IDs: an ID outside the space's
list is not found, even for a caller with that class's grant. The grants name no class, because
the kernel catalog lists every delegation's scopes to any caller holding
`urn:cap:kernel:inspect`. Never give class readers or teachers file grants. Use a kernel clock
for the catalog. Mounting new IDs requires updating the space; the grants stay the same.

The host gives a class's teachers `class::writer_scope(k)`
(`urn:cap:learn:class:write:id:{k}`). It allows a Sink to replace that atom, and it permits
reading the class even when it is private. Grant `class::reader_scope(k)`
(`urn:cap:learn:class:read:id:{k}`) to eligible readers of that unlisted or private class.
Gonk supplies group references and membership to the host, not to this module. Listing a teacher or group
in an atom does not issue or revoke any grant. The host maintains the teacher and reader
grants when assignments or eligibility change. Do not reuse a class ID for another offering.

The Sink takes a JSON `content` argument. The Source returns these fields plus the atom's
`id` IRI and `persistent_iri`.

```json
{
  "title": "Practicing recall",
  "course_release": "urn:iki:learn:course:id:sample:release:id:v1",
  "teachers": ["t1"],
  "pacing": "hybrid",
  "enrollment_policy": {"kind": "open"},
  "access_basis": "free",
  "capacity": {"kind": "limited", "seats": 12, "waitlist": true},
  "visibility": {"kind": "listed"},
  "start": "2026-12-01T18:00:00Z",
  "end": "2026-12-15T18:00:00Z",
  "time_zone": "America/Los_Angeles",
  "terms": "At enrollment, the teachers see the display name and contact you choose. No one sees your progress unless you publish it.",
  "layers": ["urn:layer:recall"]
}
```

| Dimension | Accepted values |
|---|---|
| Pacing | `self-paced`, `cohort`, `hybrid` |
| Enrollment policy | `kind` of `open`, `invitation`, `approval`, or `group` with a gonk `group` IRI |
| Access basis | `free`, `bought-singly`, `organization-seat`, `contract` |
| Capacity | `unlimited`, or `limited` with positive `seats` and a Boolean `waitlist` |
| Audience visibility | `kind` of `listed`, `unlisted`, or `private` with a gonk `group` IRI |

The course release, teacher IDs, gonk group IRIs, and layer IRIs are references, not
resources fetched or changed by learn when saving a class. Start and end use whole-second UTC
date-times, with the end after the start, and the time zone is an IANA name. The class's terms
are plain text, available before enrollment. The author must say what is shared, with whom,
and when. A class's teachers see the display name and contact chosen at enrollment, nothing
else from the roster. A sponsoring organization may require visibility of that enrollment
and a completion notification. When no organization runs the class, no one sees individual
progress unless the learner publishes it. This atom stores the policy, not rosters,
attendance, payments, or enrollment decisions.

Each composition returns a JSON array of `{id, title, visibility}` rows sorted by opaque
class ID. Course and teacher listings include matching offerings the caller can read. The
catalog includes only listed classes in the half-open class window `start <= now < end`,
regardless of the enrollment policy and access basis. Appearing in it is not an admission
or capacity decision. The atom, page, and their non-time-dependent compositions follow
kernel dependency threads. A write invalidates the changed class without cutting another
class's atom or page. The catalog is not cached because time alone can change it.
A caller without a class's grant sees the same NotFound response for an unlisted or private
offering as for a missing one.

The class page and its persistent IRI answer under the same capability as the atom. Route
the persistent alias to the serving host without changing the IRI on a move. Do not serve
public requests under a class grant or share HTTP caches across capabilities or visibility
changes. This crate does not configure iriref.org.

**Upgrade from older versions:** class files are new and do not migrate courses, releases, or
teacher profiles. Opt in by mounting the class space with its storage grants and kernel clock.
Switch teacher pages to `teacher::space_with_class_catalog` to compose under caller authority.
Existing legacy provider mounts may stay as they are.

## Releases: sharing part of a record

A learner shares part of their own record with another party by issuing a release
(`urn:iki:learn:release:enrollment:id:{n}:party:id:{p}`) with one or more scopes and an expiry:

| Scope | What the party reads |
|---|---|
| `credential` | the credential only |
| `completion` | complete or not, and when |
| `progress` | mastery per unit and the verdict per exercise |
| `submission` | the work itself |

Responses, attempts, time and drafts are in no scope: a release naming one is refused, and no view
reads them. A view answers the enrollment's learner, and anyone else only while a release naming
them shares that view and has not expired. That decision is made on every call from the release
atom, read through the kernel: a session caches who you are, never what you may read. A cached view
hangs from the release atom's golden thread and expires with the release, so the Delete that
revokes a release denies the very next read.

Only the enrollment's learner issues, narrows or revokes a release. A rewrite may narrow it (fewer
scopes, an earlier expiry) and never widen it: widening is a Delete and a new release, so the
learner sees the change they are making.

That rule is enforced at the door, not by the file: the learner's grant writes
`enrollment/{n}/release` on the state root, so the learner's own `urn:file:` Sink there can
rewrite a release atom directly, wider included. That is harmless, since only the learner holds
that write and the learner may always delete and reissue; no party's grant writes there.

The learner lists their releases on an enrollment at `urn:iki:learn:release:enrollment:id:{n}`: Turtle
naming each release as a member of the set, with its party, scopes and expiry. A host's
devices-and-grants page shows that listing beside the principal's other grants and revokes a
release with a Delete of its name, so it goes through the door rather than reading
`enrollment/{n}/release/` around it. Only the learner reads the set; a party is Denied it.

### Capabilities and the published grants

| Capability | What it allows |
|---|---|
| `urn:cap:learn:release:read` | reading a release (the door still answers only its learner and its party) |
| `urn:cap:learn:release:write` | issuing, narrowing and revoking a release (the door still answers only its learner) |
| `urn:cap:learn:{scope}:read` | reading the `{scope}` view (the door still checks the release) |

The published grants are functions of the crate, so a host mints exactly them and a test runs under
exactly them:

- `release::learner_grant(n, learner)`: both release capabilities, all four views, read on
  `enrollment/{n}` under the state root, write and delete on `enrollment/{n}/release` only, and the
  learner's principal.
- `release::party_grant(release)`: reading the release, and for each scope it shares that view
  and the one record file it reads (`enrollment/{n}/completion.ttl` for `completion`), read on the
  party's own release atom, and the party's principal. Nothing else on the state root: not the
  enrollment, not the responses or drafts. A host derives it from the live release on every call,
  which is how a release sits on the principal's devices-and-grants page beside their other grants.

So a view holds three floors: the kernel enforces its declared capability, the door enforces the
release, and ikigai-fs's path ACL enforces the grant on the state root.

### Where the atoms live

Under the state root a host mounts as `urn:file:` (ikigai-fs), one directory per enrollment:
`enrollment/{n}/enrollment.ttl` (its learner), `enrollment/{n}/release/{p}.ttl`, and one record
file per view (`credential.json`, `completion.ttl`, `progress.ttl`, `submission/{e}.ttl`). The atoms
use the vocabulary `urn:iki:learn:term:` (`Release`, `enrollment`, `party`, `scope`, `expires`,
`learner`, `complete`), which this module owns.

**A departure, said plainly:** until the mastery and completion compositions are built, the
`completion` and `progress` views read a record file per view rather than computing over the
learner's atoms. One file per scope is what lets a party's grant on the state root be exactly as
narrow as the release. When the compositions land, each view computes, and the file it reads
becomes the composition's own name.

### Not built yet

Anything that leaves for another system (an LMS grade passback, xAPI statements) will leave only
under a release, and a relay subscription will carry the release's narrowed grant, rechecked at
every delivery (ikigai-events-relay), so revoking the release stops delivery. Ledger #4155 and
ledger #4157 build those; the devices-and-grants page is the host's.

## Privacy is a property, not a setting

A learner's record is theirs and exports losslessly (Turtle and JSON-LD, same names). Anyone else
sees part of it only through a release grant the learner issues and can revoke. Counts about people
are floored (`fewer than 5`). There are no per-learner rows, no time on page, no per-person funnels,
no cookies and no stored addresses anywhere in this module.

## Related

- [ikigai-credential](https://github.com/ikigai-rs/ikigai-credential): verifiable credentials for
  a completed course release.
- [ikigai-markdown](https://github.com/ikigai-rs/ikigai-markdown): the structural lift units use.
- [Wrap Lectern, or build a native course module](docs/lectern-wrap-or-native.md): the design
  note behind the plan to wrap Lectern first.
- [The ikigai Book](https://ikigai-rs.github.io/ikigai-tutorial/): the first free courses are built
  on it.

## Accessibility

See [ACCESSIBILITY.md](ACCESSIBILITY.md): the target (WCAG 2.2 AA), the evidence that exists, what
has not been tested, and how to report a barrier.

## License

MIT OR Apache-2.0.
