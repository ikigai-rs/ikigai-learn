# Accessibility

How this repository approaches accessibility: what it emits that people read, the standard we
aim at, the evidence that exists today and what it does not cover, the barriers we know about,
and how to report one. It is a working agreement for contributors, maintainers and coding agents.
It is not a conformance claim, an Accessibility Conformance Report or a VPAT, and it is not legal
advice.

Adapted from the [ACCESSIBILITY.md template](https://github.com/mgifford/ACCESSIBILITY.md)
(MIT).

## Project information

| Field | Value |
|---|---|
| Project | ikigai-learn: a Rust library serving self-paced courses as ikigai resources |
| Published at | not published: a scaffold |
| Owner | the maintainers of this repository |
| Report a barrier | [a GitHub issue](https://github.com/ikigai-rs/ikigai-learn/issues/new) |
| Private channel | [private vulnerability reporting](https://github.com/ikigai-rs/ikigai-learn/security/advisories/new), for anything security-sensitive |
| Target | WCAG 2.2 Level AA, for any page or terminal that presents this output |
| Status | Evaluation in progress. No conformance claim. |
| Last reviewed | 2026-12-30 |
| Next review | when the crate first emits a unit form or terminal text |

## Commitment

A course is for everyone who wants to learn from it, including people who listen to it through a
screen reader, read it magnified, or work from a keyboard alone. A course that carries its meaning
only in a slide's layout, a diagram or a color keeps those learners out of the lesson itself. So
every unit is planned in a `transcript` form (headings, prose, speaker notes as prose, diagrams as
their accessible description) beside its slides, a verdict is a word (`incorrect`, `pending`)
rather than only a color or a mark, every sentence this crate emits will be plain words pinned by tests,
and this file will say what has not been tested.

## Scope

### In scope

- **Question refusals and cards** (`crates/ikigai-learn/src/question.rs`, `key.rs`,
  `tools/directive.py`, and the builder's key and sealed-path refusals in
  `tools/build_release.py`): one sentence each, naming the unit and the line (and, from the
  builder, the source file), never the text of the line, since it could hold a key: an
  attribute with no value or one a question does not have, an unknown kind, check or minutes,
  and an id that is not a key are named by their line only. The builder adds sentences for a
  file in `sealed/keys/` that names no unit (it names that file; a name that starts with a
  dot is passed), for a key file elsewhere under `sealed/` (it names that file and says to
  move it to `sealed/keys/UNIT.toml`), and for a key the match
  cannot look for (it names the unit, the key file and the question id, never the answer). The
  directive refusals, with the fourth round's two new sentences (`@questions`: "write the
  directive as `@question`, singular"; a note before `@question` in its comment: "`@question`
  must open its comment"), are pinned word for word in `docs/directive-vectors.json`, which the Rust
  and Python parsers share; the builder's in `tools/test_build_release.py`. A card's text is
  plain words in reading order (label with an exercise's minutes, the prediction before the
  task, the prompt, options as `a. …`), pinned by `docs/card-vectors.json`, including text
  outside ASCII; no meaning rests on layout or color. A card's text is plain text, and a
  renderer must escape it. No renderer shows a card yet; the plugin items will, and no screen
  reader has been run on one.
- **The release refusals** (`crates/ikigai-learn/src/release.rs`): one sentence each, naming what
  was wrong and what to do, for a scope that is not one or is never released, an expiry that is
  not a UTC date-time or has passed, a release to the learner themselves, a caller who is not the
  learner (issuing, revoking or listing releases), a release that does not share a view or has expired, a reader holding no release, and a
  rewrite that would widen a release. Pinned word for word in `crates/ikigai-learn/tests/release.rs`.
- **The migration refusal** names the unreadable release file and asks the operator to restore or remove it, then rerun the migration; pinned in `crates/ikigai-learn/tests/release.rs`.
- **The revocation answer**, `revoked {release}`, plain text, pinned in the same file.
- **The migration notice** (`crates/ikigai-learn/src/release.rs`): one standard-error line when old release atoms are migrated, stating that originals are backed up beside them, pinned in the release module's `migration_notice_names_its_backup` test.
- **The release builder's refusals** (`tools/build_release.py`), one sentence each on standard
  error, prefixed `build_release:`, naming what was wrong and what to change: a URL `asset_base`
  (any scheme, or `//`), a unit whose source kind it does not know, a reveal deck whose
  `[reveal] assets` is not `vendored` or `local`, a unit with no `deck.toml`, a unit with no path or
  a path outside the course, a course or deck file that is not valid TOML, a bad name or tag, a
  missing `course.toml` or format line, a unit listed twice or not at all, an unset or
  mismatched `LECTERN_COMMIT`, no Lectern in the running Python, Lectern failing on a unit, and
  a built page that loads anything from another host. `tools/test_build_release.py` pins the URL
  `asset_base` (seven schemes), the CDN asset mode (set to `cdn`, and left unset), unknown kind, missing `deck.toml`, invalid manifest format and both `LECTERN_COMMIT` refusals word for
  word, and the invalid-TOML and remote-load refusals by their fixed words around the detail
  they quote; the others are not pinned by a test.
- **The builder's chapter refusals** (`tools/chapter.py`, through `tools/build_release.py`), one
  sentence each with the same prefix: a deck whose theme is not the course's, a course theme
  Lectern does not bundle, a chapter unit with no `book.toml`, a chapter `SUMMARY.md` does not
  link, a book that enables MathJax or lists a URL in `additional-js` or `additional-css`, a
  range anchor the chapter does not have (listing the anchors it has), a range whose `to` does
  not come after its `from`, a range whose `from` or `to` heading sits inside another element of
  the page (naming the anchor and the element), an include that leaves the course directory or
  names a file that is not there (naming the include as written and the file that names it), an
  ERROR line from mdBook (quoting it, with build paths made course-relative), a heading anchor
  that cannot be a key, an mdBook that is not the pinned 0.5.4, mdBook failing on a book, and a
  course theme whose chapter colors fail WCAG 2.2 AA contrast (naming the pair, its ratio and
  the floor). `tools/test_build_release.py` pins them word for word except three: the
  `additional-css` URL (the `additional-js` one is pinned), the anchor that cannot be a key,
  and mdBook failing.
- **A chapter unit of several pages** (ledger #5364; `tools/chapter.py`, `part_navigation`).
  When a unit lists two or three ranges, each page says where it is, "Part 2 of 3", in a
  paragraph at the top of its `<main>`, in text rather than by position or color. It ends with
  one `<nav aria-label="Parts of this unit">` of plain links, `rel="prev"` and `rel="next"`,
  named "Previous: part 1 of 3, {first heading of that page}" and "Next: part 3 of 3, …", so
  a link read alone says where it goes. They are ordinary `<a href>` links in the page's own
  link color, and need no script. A unit of one range has neither. The builder's new
  sentences, each naming the unit: no ranges or more than three ("lists 4 ranges, and a unit
  has one to 3, each its own page: …"), `chapter`, `from` or `to` beside the list, a range that
  is not a table, an unknown field in a range, and two ranges holding one heading anchor (naming
  the anchor and both parts). `tools/test_chapter_ranges.py` pins all of them word for word,
  with one question on two pages of a unit ("give each question in a unit its own id, or change
  the ranges so only one page holds it"), and checks the start of the refusal of `</main>` in a
  chapter's text ("remove it, from a comment or a script too, or write it as &lt;/main&gt;").
- **Chapter asset refusals** (`tools/chapter.py`, `tools/chapter_assets.py`, `tools/build_release.py`)
  name the unit and ask the author to supply a list of paths, fix or remove a missing or
  out-of-bounds entry, name a file
  mdBook copies, or rename a file that overwrites the chapter page or sidebar. A remote
  load in a shared asset prompts the author to use a relative path in the book. A
  conflict names the shared file and suggests enabling hashing or renaming files.
  A link that leaves the course is named with instructions to move its target or remove
  the link. An unsupported inline import or directory frame names the URL and page and
  asks for a direct file link or a separate script. Each sentence is pinned in
  `tools/test_build_release.py`. Missing template root declarations, folder links, import maps,
  missing shared-module imports, and XML stylesheet instructions name the page or file and
  explain what to change. `tools/test_chapter_assets.py` checks these refusals and the
  remote-load and answer refusals for shared XHTML and `.xht` pages, and the answer refusal
  for a key in a shared HTML page's inline script, `data-` attribute or event handler, which reuse the
  existing sentences word for word (ledger #5507 adds no new text). A remote script import uses the
  same remote-load sentence. A parent folder link at the book root gets the same
  direct-file guidance as other folder links, and tells authors to use a full HTTPS address
  for a page on another site or Book.
- **`tools/install_mdbook.sh`** (run by `tools/install_lectern.sh` unless `MDBOOK` is set): two
  sentences, prefixed `install_mdbook:`. A platform it does not pin ("mdBook 0.5.4 is pinned here
  for x86_64 Linux, ARM Linux and Apple silicon, not {os} {arch}: install mdBook 0.5.4 another
  way and set MDBOOK to its path.") is pinned word for word in `tools/test_build_release.py`. A
  digest mismatch (naming the archive, the digest it has and the pinned one) is not pinned by
  a test. `install_lectern.sh` says in one line when `MDBOOK` is set and no mdBook is fetched.
- **`tools/install_lectern.sh`'s refusals**: an unset or short `LECTERN_COMMIT`. Not pinned by a
  test.
- **The replay of runnable code blocks** (`tools/runnable.py`, through `tools/build_release.py`,
  ledger #4461): one sentence each on standard error, prefixed `build_release:`, naming the
  unit, the slide or section, the source file and line, and what to change. Each is pinned word
  for word in `tools/test_runnable.py`, by the test named after it:
  - a transcript whose output differs, with both sides of the first line that differs, or
    "nothing more" for the side that ran out (`test_a_wrong_output_names_the_place_and_both_sides`,
    `test_output_the_block_does_not_show_is_a_difference`; a missing earlier session in
    `test_without_continues_the_same_block_replays_alone_and_fails`, by its start);
  - a cell line ikigai refused, with ikigai's own reason (`test_a_refused_cell_line_refuses_the_build`);
  - a block that did not finish within the time limit, naming the limit in seconds
    (`test_a_block_that_never_finishes_meets_the_time_limit`);
  - a `manual` declaration with no reason (`test_a_manual_block_with_no_reason_is_refused`);
  - `continues` with nothing before it (`test_continues_with_nothing_before_it_is_refused`) and
    on a cell (`test_continues_on_a_cell_is_refused`);
  - a declaration a REPL replay does not know (`test_a_console_kind_is_refused`) and a page's
    `<!-- transcripts: … -->` declaration (`test_a_page_workspace_is_refused`);
  - a runnable block in an included file (`test_a_runnable_block_in_an_included_file_is_refused`);
  - no ikigai (`test_a_missing_binary_is_refused_only_when_a_block_needs_it`) and an ikigai
    that is not 0.8.2, or not runnable (`test_another_version_is_refused`).
  - a line typed after the session had ended (`test_a_line_after_the_session_ended_is_refused`).
  Three are not pinned by a test: a `continues` block after a `manual` one, a chapter whose
  Markdown headings do not match the headings mdBook built, and an ikigai that did not narrow
  what a replay may reach.
  On success the builder prints, on standard output, one line with the number of blocks
  replayed, then one line per manual block with its place and its reason, indented two spaces
  (`test_a_manual_block_with_a_reason_is_reported_and_not_run`,
  `test_a_transcript_that_matches_is_replayed_and_counted`). None of it goes into the release.
  Course text and ikigai's output in any of these lines are printed with every control
  character written as its `\x` code, so a block cannot send a terminal an escape sequence
  (`test_control_characters_are_never_printed`).
- **`tools/install_ikigai.sh`** (run by `tools/install_lectern.sh` unless `IKIGAI` is set): two
  sentences, prefixed `install_ikigai:`, in the shape of `install_mdbook.sh`'s: a platform the
  release does not have, and a digest mismatch. Neither is pinned by a test.
  `install_lectern.sh` says in one line when `IKIGAI` is set and no ikigai is fetched.
- **The course endpoints' error sentences** (`crates/ikigai-learn/src/course.rs`): a key that is
  not a name, a slide number that is not one, a form a unit does not have, a name in no built
  release. Their error kinds are pinned by `crates/ikigai-learn/tests/course.rs`, not their words.
- **The teacher profile page** (`crates/ikigai-learn/src/teacher.rs`) is an English HTML
  document with a title, a main landmark, a name heading, and labeled lists for topics,
  links, and classes. The optional portrait is decorative beside the name. The page spells
  out private visibility, no classes, and an unavailable class listing in text.
  `crates/ikigai-learn/tests/teacher.rs` pins the document structure, link text,
  escaped bio, and those status messages.
- **The teacher profile refusals** tell the reader to check the profile address, sign in as
  the bound person to edit, fix the JSON or the named profile field, or ask the host to repair
  the profile or catalog. Private and missing profiles use the same address sentence for
  non-owners. Each size limit has its own sentence naming the limit and what to shorten. The teacher integration tests pin those custom sentences and
  check the kernel's missing-writer-scope refusal by error kind.
- **The class page** (`crates/ikigai-learn/src/class.rs`) is an English HTML document with a
  title, a main landmark, a class heading, and labeled details and lists. The five dimensions
  are words, the schedule labels distinguish UTC times from the class time zone, and the terms
  are escaped plain-text paragraphs under their own heading. The class integration tests pin
  this structure and verify that the persistent alias serves the same page.
- **The class refusals** name the next action in words for an unreadable class address, a
  missing teacher permission, unsupported operations, malformed or oversized class data,
  a damaged stored class, or an unconfigured catalog clock. `crates/ikigai-learn/tests/class.rs`
  pins the custom sentences and checks the kernel's missing-writer-scope refusal by error kind.
- **The session refusals** (`crates/ikigai-learn/src/session.rs`) name the next action in
  words: a malformed start, duration, time zone, presenter, meeting, recurrence rule or skipped
  date, a rule that meets more than once a day, oversized session data, a missing class teacher
  permission, an unknown class or session, a date the session does not meet, a malformed date,
  and a host without the shared recurrence resource. Occurrences and the schedule are JSON
  whose times are RFC 3339 instants with their offset beside the IANA zone name.
  `crates/ikigai-learn/tests/session.rs` checks these refusals by error kind and field.
  New sentences say to use `*` for create-only, limit a class to 200 sessions, and limit a
  session to 1,000 meetings inside the class dates. A taken ID prompts the teacher to
  choose another ID. A missing session on delete prompts them to check the ID. Delete
  returns the full session name as plain text on success.
- **The schedule** always separates meetings in `occurrences` from diagnostics in `problems`.
  Each problem gives the full session name followed by an error sentence. A damaged
  session asks for a host repair, an invalid rule or skipped date prompts a correction,
  and a rule over the limit prompts shorter dates or a shorter rule. Other meetings
  remain available. The resource descriptions explain both arrays and the delete answer.
- **A unit's `slides`, `outline` and `transcript` forms** are Lectern's output, served unchanged.
  Their accessibility is Lectern's and the author's; this crate has not evaluated it.
- **A chapter unit's `page` form** is mdBook 0.5.4's page for the chapter (or its range), with
  the course theme mapped on last. mdBook gives it `<html lang>`, a skip link, a `<main>`, a
  labeled sidebar `<nav>` and labeled buttons. The builder measures its colors before writing it:
  body text, links, inline code, blockquotes, table rows, the sidebar and the code block at
  4.5:1, the icons at 3:1 (WCAG 2.2 SC 1.4.3 and 1.4.11), in every mdBook theme class, the
  method of ikigai-tutorial's `crates/book-a11y`, and refuses a theme that fails. A range page
  keeps the chapter's heading levels, so it may start at an `h2`. Its alt text and structure are
  the author's.
- **Chapter links** (`tools/chapter.py`, `tools/chapter_assets.py`). Links in the retained
  text to other chapters or omitted headings lead to the published book. Outbound web
  links reference a hidden “Leaves this course.” description through `aria-describedby`,
  preserving the author's link name and any existing description. This works without
  scripts. The ikigai Books' two versions of `js/a11y.js` at
  [937fec1](https://github.com/ikigai-rs/ikigai-tutorial/tree/937fec14be6cd4e6e6f8c614a3c9b0119715f9e0/books)
  have no external-link announcement, so the builder supplies this one. The refusal for
  a missing address names the unit and first affected link and explains how to set
  `published` or change the link. The invalid-address refusal names the unit and the
  required HTTPS format. `tools/test_build_release.py` pins both sentences and the
  description. An unresolved link names the page and link and lists valid targets.
  It suggests a full HTTPS address for a page on another site or Book.
  A file address prompts the author to use the book directory or add a trailing
  slash if the address names a folder. An unused book
  table or unknown field names the setting and suggests a correction.
  `tools/test_chapter_links.py` pins these sentences and checks the description
  on links to chapter folders, the book root and chapters with Markdown titles or
  spaces in their paths. Its `test_chapter_titles` checks that the page title and
  sidebar preserve literal punctuation from code spans in the chapter name.
  `test_browser_fragments` checks that `#top` and text fragments stay local.
  Links to places listed in a book's `linked` (ledger #5509) lead to the published page
  and carry the same “Leaves this course.” description; `LinkedPlaces.test_linked_pages`
  checks it on each. A link that climbs out of the book, or starts with a slash, used to stay
  in the page and lead nowhere; `test_links_that_climb_out` checks that it is refused or leads
  to a listed place. The refusal for an unlisted link reads: “The unit 'lesson' has the
  link '../other/x.html#s' in 'building/checking.html', which matches nothing in the book
  and would lead to 'https://books.example/v1/other/x.html': add the published address that
  contains it to linked under [book."books/learning"] in course.toml, or change the link.”
  It names the unit, page, link and full address, and the two fixes. The refusals for a bad
  `linked` address, a file address, a `linked` that is not a list and `linked` without
  `published` name the setting and the fix; `test_linked_settings` pins each. The builder's
  closing terminal text lists the unchecked addresses one per line, indented, after one
  sentence saying what they are; `test_printed_once_sorted` pins it.
- **Shared chapter assets** (`tools/chapter_assets.py`) use relative URLs for the
  theme, fonts, images and sidebar scripts. The chapter retains its headings, alt text
  and fragment links. Scripts resolve named assets against `path_to_root`. The scripted
  sidebar uses a separate navigation root so both sidebar modes link back to the unit.
- **mdBook's sidebar toggle and menu bar, repaired on every chapter page.** mdBook 0.5.4's toggle
  is a `<label>` with `aria-controls` (and `aria-expanded` once its script runs), which a label
  may not carry (axe: `aria-allowed-attr`, critical; WCAG 2.2 SC 4.1.2). It cannot take focus,
  and it sits with the book's title in a menu bar outside every landmark (axe: `region`). The
  builder (`repair_page` in `tools/chapter.py`) rewrites the markup. The menu bar gets
  `role="banner"`. The toggle becomes a `<button>` with the label's id, `title`, `aria-label`
  and `aria-controls`, so mdBook's `book.js` writes `aria-expanded` to the button. The builder
  adds one script, `ikigai-learn-a11y.js`, last after the book's own scripts: it toggles the
  sidebar on the button's click, sets `aria-expanded` at load, shows the button and hides a
  plain no-ARIA label that stays for a reader with scripts off. A book that repairs the same
  markup (the ikigai Book's `js/a11y.js`) looks for a `<label>` and a menu bar with no role,
  finds a button and a banner, and does nothing, so the page carries one repair, never two.
- **The section and page sentences** (`crates/ikigai-learn/src/course.rs`): a deck has slides,
  not sections; an anchor outside the unit's sections (listing them); a form a unit's kind does
  not build (listing its forms). Pinned by error kind in `crates/ikigai-learn/tests/course.rs`.

As the crate adds output people read, each is listed here with its form and its test. The planned
ones are a unit's `handout` form, question and exercise text, check results and
verdicts.

### Not ours to fix, still ours to report

The course content authors write. A unit's form can only carry the alternative text and structure
its author wrote; the forms will make missing alternative text visible rather than hide it.

## The rules that output follows

When output arrives, it follows the rules ikigai's other libraries follow: one sentence per
refusal that names what was wrong and what to do; no meaning carried by color, symbols or
alignment alone; no terminal control characters from untrusted input; American English.

## Conformance status

No conformance claim. The output today is the release's refusal sentences and its plain-text
and Turtle answers, the builder's refusal sentences, teacher and class pages and their refusal
sentences, and the sample course's Lectern forms,
which no one has evaluated.

## Evidence

| Check | Result | Evidence |
|---|---|---|
| Refusal sentences pinned by tests | Pass, in part | the release refusals, word for word, in `crates/ikigai-learn/tests/release.rs`; the builder's, word for word, in `tools/test_build_release.py`; the course endpoints' by error kind only |
| Teacher profile structure, labels, status text, and custom refusals | Pass | `cargo test --test teacher` |
| Teacher profile checked in a browser and by an automated engine | Pass | HTML fixture from `TEACHER_A11Y_FIXTURE=1 cargo test --test teacher the_page_has_semantics -- --nocapture`. Playwright 1.60.0 with Chromium 148.0.7778.96 exercised forward and backward Tab order and reflow at 320 CSS px. axe-core 4.11.1 reported 15 passes, zero violations and zero incomplete results for the selected WCAG A and AA tags. |
| Teacher profile read by a screen reader | Blocked | No screen-reader session was run. |
| Class page structure, terms, labels, and custom refusals | Pass | `cargo test --test class` |
| Class page checked in a browser and by an automated engine | Pass | HTML fixture from `CLASS_A11Y_FIXTURE=1 cargo test --test class the_page_presents_terms -- --nocapture`. Playwright 1.60.0 with Chromium 159.0.8154.6 verified headings, terms, 320 CSS px reflow, and keyboard scrolling. axe-core 4.11.1 reported 11 passes, zero violations, and zero incomplete results for the selected WCAG A and AA tags. |
| Class page read by a screen reader | Blocked | No screen-reader session was run. |
| Session edits and limits | Pass | `cargo test --test session` pins the limit and create-only sentences, the taken and missing ID refusals, and the plain-text delete answer. |
| Schedule problems and output descriptions | Pass | `damaged_sessions_leave_other_meetings_in_the_schedule`, `a_bad_stored_rule_is_a_named_problem`, `meeting_limit_is_checked_on_write_and_reported_after_dates_grow`, and `metadata_describes_schedule_arrays_and_delete_output` in the session integration tests. |
| Session output read by a screen reader | Blocked | No screen-reader session was run. |
| Session refusals name the field and the next action | Pass, in part | `cargo test --test session` checks each refusal's kind and field; the sentences themselves are not pinned word for word |
| Chapter page colors (mapped theme) against WCAG 2.2 AA | Pass, for themes the builder accepts | `tools/test_build_release.py`: the sample's chapter units build under `base` and `signal`; `soft-editorial` is refused at 3.08:1 for links. The gate itself runs on every chapter build. |
| Chapter page, ikigai Book (dispatcher, 2026-12-27) | Pass | Measured by the dispatcher in Chromium on macOS: ikigai-tutorial's `explore/lab.md` section 2 as a range unit, axe-core 4.10.3: 42 rules passed, 0 violations, 1 incomplete (color contrast, one node); no sideways scrolling at 320 CSS pixels. |
| Chapter page, sample units, before the sidebar repair | Fail | axe-core 4.10.3 in jsdom 26.1.0 (Node 22.24.0, ikigai-tutorial's `a11y/book-dom.mjs` loader, scripts run, `color-contrast` and `target-size` off as there): `aria-allowed-attr` (critical) on `label#mdbook-sidebar-toggle`; `region` (moderate) on that label and on `.menu-title`. The dispatcher found the same in Chromium. |
| Chapter page, sample units (`retrieval` whole, `spacing` a range), after the repair | Pass | 2026-12-27, the same jsdom run on `sample/release`: 36 rules passed, 0 violations, 3 incomplete (`aria-hidden-focus`, `landmark-one-main`, `page-has-heading-one`, none with a node) on each. With the ikigai Book's own `js/a11y.js` added to the sample book: 37 passed, 0 violations, one sidebar button. |
| Chapter page, sample units, in a browser | Pass, in part | Firefox 159.0 headless, 2026-12-27: no sideways scrolling at 320 CSS px on both units (`scrollWidth` 308 = `clientWidth` 308); the toggle button closes and reopens the sidebar, `aria-expanded` following, with the label hidden. Keyboard Tab order was not exercised (no browser driver here), and color contrast was not run in a browser; the builder's gate measures it. |
| Chapter assets and refusals | Pass | `tools/test_build_release.py` checks the asset sentences, relative links after moving the release, the theme and the sidebar repair script. |
| Rebuilt sample chapters in a browser | Pass | 2026-12-30, Playwright 1.66.1 and Chromium 161.0.8219.4 on both pages at 320 CSS px. No overflow, failed HTTP responses or off-site requests. Tab reached the toggle. Enter opened the sidebar and Space closed it, with `aria-expanded` following. With scripts disabled the sidebar linked to the current unit. |
| Rebuilt sample chapters checked with axe-core | Pass | axe-core 4.14.1 in the same browser run passed 33 rules on retrieval and 42 on spacing, with zero violations and zero incomplete results on each. |
| Sidebar navigation and named script loads | Pass | Playwright 1.66.1 with Chromium 156.0.8078.4 loaded the named module at both chapter depths and verified the active link and no-script link for each. Both sample pages fit 320 CSS pixels and responded to Tab, Enter and Space. |
| Rebuilt sample at load and after completed sidebar transitions | Pass | axe-core 4.14.1, Chromium 156.0.8078.4, WCAG A and AA tags, 22 rules passed on retrieval and 27 on spacing, zero violations or incomplete results on both. |
| Chapter link descriptions, keyboard and reflow | Pass | Playwright 1.66.1 with Chromium 156.0.8078.4 at 320 CSS pixels, using the ikigai Book's `explore/index.md` and includes in a sample book. With scripts on and off, the accessibility tree exposed “Leaves this course.” on 15 chapter links and two existing web links. Tab reached the first outbound link. No horizontal page overflow or off-site requests. |
| Earthquake fixture without the Book's scripts | Fail | axe-core 4.14.1 at 320 CSS pixels reported `scrollable-region-focusable` on the same four code blocks before and after the link change, with 25 rules passed. |
| Earthquake fixture with the Book's `js/a11y.js` | Pass | Same browser and axe-core, WCAG A and AA tags, 26 rules passed and zero violations. |
| Browser contrast on that fixture | Blocked | axe-core returned one incomplete result for `color-contrast`. The builder's theme contrast check passed. |
| Chapter link spellings, keyboard and reflow | Pass | Playwright 1.66.1 and Chromium 156.0.8078.4 at 320 CSS pixels, scripts on and off. All six links exposed “Leaves this course.” and received Tab focus in order. No overflow or off-site requests. |
| Chapter links in prose | Pass | axe-core 4.14.1 in the same browser with scripts enabled, WCAG A and AA tags. 23 rules passed, zero violations or incomplete results. |
| Six adjacent chapter links separated only by spaces | Fail | Same axe-core run on a compact fixture. 22 rules passed and `target-size` failed on the first and last links. The same two targets failed with the equivalent explicit HTTPS links. |
| Outbound links read by a screen reader | Blocked | No screen-reader session was run. The browser test inspected accessible names and descriptions. |
| Rapid sidebar toggle | Fail | With Enter followed immediately by Space, the same axe run found `aria-hidden-focus` on `#mdbook-sidebar` on both pages. Reproduced on the previous sample at `86ff8f0` too. Waiting 500 ms between keys avoided the failure. |
| Part line and previous and next links, sample `review` unit (ledger #5364) | Pass | 2026-12-30, Playwright 1.64.0 with Chromium 156.0.8078.4 (Deno), both pages over HTTP at 320 CSS px, scripts on and off: each page showed "Part 1 of 2" or "Part 2 of 2"; Tab reached the next (3 presses) or previous (6 presses) link and Enter opened the other page; no horizontal overflow, failed responses or off-site requests. `tools/test_chapter_ranges.py` and `crates/ikigai-learn/tests/course.rs` pin the markup. |
| Sample `review` pages checked with axe-core | Pass | axe-core 4.13.0 in the same run, WCAG 2.0, 2.1 and 2.2 A and AA tags plus best practices: 34 rules passed on page 1 and 35 on page 2, zero violations and zero incomplete results on each. |
| Part line and links read by a screen reader | Blocked | No screen-reader session was run. The browser run read the links' text, not what a screen reader announces. |
| Unit forms (Lectern decks) checked in a browser and by an automated engine | Blocked | the sample's deck forms exist but have not been checked in a browser |
| Unit forms read by a screen reader | Blocked | no screen-reader session has been run |

**No screen reader or other assistive technology has been used to test this repository.**

## Known limitations

- mdBook 0.5's zoomable images write each image twice (a checkbox label wrapping two `<img>`
  with the same alt text), so a screen reader may announce a chapter image twice. It is
  mdBook's markup, unchanged here; not yet measured with a screen reader.
- With scripts off, a chapter page's sidebar toggle is mdBook's mouse-only label (without its
  ARIA), as in mdBook itself; the keyboard-reachable button needs the builder's script.
- A refusal names a party or learner by its principal IRI, which a person may find hard to read
  aloud; the page that presents it should show the principal's display name beside it.

## Contributor requirements

A pull request that adds output people read lists it under "In scope" above, pins it in a test,
and fills the pull request's `## Accessibility` section with a result for every check: Pass, Fail
or Blocked, with its evidence.

## Reporting a barrier

[Open an issue](https://github.com/ikigai-rs/ikigai-learn/issues/new) and put "accessibility"
in its title. Useful details: what you were trying to do, what happened and what you expected,
whether you found a way around it, and your tools and any assistive technology, if you are
comfortable sharing them. You never need to disclose a disability. We aim to acknowledge within
7 days.

Anything security-sensitive, or anything you would rather not post publicly, goes through
[private vulnerability reporting](https://github.com/ikigai-rs/ikigai-learn/security/advisories/new).
If neither route works for you, say so in whichever you can reach and we will find another.

## Ownership and review

The maintainers of this repository own this file and review it whenever the crate first emits
output people read.

### Change history

- 2027-01-01: document session edit answers and separate schedule problems (ledger #5727).
- 2026-12-30: chapter units of up to three pages: the part line, previous and next links, the
  range refusals, and browser and axe-core checks of the sample `review` unit.
- 2026-12-30: unresolved chapter links, book settings and browser checks of chapter link spellings.
- 2027-01-01: document the session, occurrence and schedule refusals (ledger #4530).
- 2026-12-30: published chapter links, accessible descriptions, address refusals and
  browser checks of the earthquake chapter.
- 2026-12-30: shared chapter assets, asset refusals and checks of the rebuilt sample.
- 2026-12-27: chapter units: repair mdBook's sidebar toggle and menu bar on every chapter page;
  the include, container and mdBook ERROR refusals; the installer's platform sentence; the
  dispatcher's and this change's axe-core and browser results.
- 2026-11-28: document the class page, its refusals, and browser fixture checks.
- 2026-11-28: document the teacher profile page, its refusals, and browser fixture checks.
- 2026-11-28: document the release-atom migration notice and updated manifest format refusal.
- 2026-11-26: first version, for the scaffold.
- 2026-11-26: the release refusals and the revocation answer, pinned by tests.
- 2026-11-26: the release set's refusal to anyone but the learner, pinned by tests.
- 2026-11-26: stage W1: the release builder's refusals, the course endpoints' error sentences,
  and the Lectern forms.

## References

- [WCAG 2.2](https://www.w3.org/TR/WCAG22/)
- [ikigai-cli's ACCESSIBILITY.md](https://github.com/ikigai-rs/ikigai-cli/blob/main/ACCESSIBILITY.md), the model this file follows
