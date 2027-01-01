# Changelog

## 0.2.2 (unreleased)

- Ledger #5727: teachers can add and delete sessions for served classes; create-only writes
  use `if-none-match=*`. The sorted session list comes from the class directory, and the live
  schedule follows it. Session writes enforce 200 sessions per class and 1,000 meetings in
  its dates. Schedules now return separate `occurrences` and `problems` arrays so a damaged
  session or one that exceeds the limit after dates grow leaves other meetings visible.
  Delete returns the session name as plain text. See the upgrade section for mounting,
  the single-writer-mount constraint, and caching changes.

- Ledger #4530: sessions and the class schedule (`ikigai_learn::session`). A session,
  `urn:iki:learn:class:id:{k}:session:id:{s}`, is an atom the class's teachers write: kind
  (`lecture`, `lab`, `review`, `office-hours`), a first start as a wall time, a duration, an
  IANA zone, a presenter from the class's teachers, a meeting reference, and an RFC 5545 RRULE
  with skipped dates, or no rule. `…:session:id:{s}:date:{d}` is one occurrence and
  `urn:iki:learn:class:id:{k}:schedule` every occurrence of every session in the class's
  window, in order. Every occurrence is expanded by the shared `urn:tz:expand` (ikigai-tz)
  through the kernel, DST-correct in the session's zone; a session without a rule is expanded
  as a one-occurrence rule, so nothing here places a wall time itself. A host mounts
  `session::space` before `class::space` (the class template would otherwise answer the longer
  addresses), installs `session::grants()`, and mounts `ikigai_tz::space()`. Sessions are
  stored at `class/{k}/session/{s}.json`; nothing already persisted changes.

- Ledger #4461: the release builder replays every runnable code block of every unit against
  the pinned `ikigai` 0.8.2, and refuses the release on a difference
  (`tools/runnable.py`). A transcript (a `text` fence of `ikigai> ` lines and what each
  prints) is replayed by the ikigai Book's rules, in one `ikigai --quiet` REPL in a scratch
  home; a cell (an `ikigai` fence) is run with the other cells of its deck or page in one
  session, and a line ikigai refuses refuses the build. `<!-- transcript: continues -->` and
  `<!-- transcript: manual — why -->` work as in the Book; a range that begins with a
  `continues` block is replayed with the earlier blocks of its chapter; a manual block with no
  reason is refused. Each refusal names the unit, the slide or section, the source file and
  line, and the first line that differs with both sides. Every session has a 60-second limit.
  The build prints the number of blocks replayed and each manual block with its reason, and
  writes none of it into the release. The replay runs with a scratch home, an environment
  built from nothing, `--no-config-mounts` and a sealed capability with no network, secrets or git; a block that shows `capability: root` is `manual`. The Book's page declarations and the console
  runner's block kinds are refused, as is a runnable block in an included file. A `rust` fence
  is not checked. New `tools/install_ikigai.sh` fetches ikigai-cli 0.8.2 from its
  GitHub release for x86_64 Linux, ARM Linux and Apple silicon against a SHA-256 written in
  the script; `tools/install_lectern.sh` runs it unless `IKIGAI` is set. A course with a
  runnable block, built with no ikigai or another version, is refused with what to run. The
  sample course gains one transcript (the `spacing` unit) and one cell (the `intro` deck).

- Ledger #5364: a chapter unit may list up to three ranges, in order, as
  `[[unit.{u}.range]]` tables, each with a `chapter` and an optional `from` and `to`, all from
  one book. Each range is a page of its own, never joined: the first is the `page` form as
  before, and page `n` is the new name `urn:iki:learn:unit:name:{u}:release:id:{r}:part:number:{n}`.
  Each page says "Part 2 of 3" in its text and ends with plain previous and next links that
  need no script. A link to a chapter, or to a heading, an author's `id` or a footnote, that
  another range holds goes to that page. The
  unit's JSON lists its `pages` in order, `unit.toml` adds a `[[part]]` table per page after
  the first, and a section on a later page carries its `part`, which its HTML face follows. The
  builder refuses no ranges or more than three, a range list beside `chapter`, `from` or `to`,
  a range that is not a table or has an unknown field, and two ranges of one unit holding the
  same heading anchor, each naming the unit. It also refuses one question on two pages of a
  unit, and, in every chapter unit, `</main>` in the chapter's text, which hid what follows it
  from the question and key checks. The form with one `chapter` builds the same
  release as before, and a release built before reads as a unit of one page. The sample
  course gains `review`, two ranges from two chapters (a new `practice/sleep.md`).

- Ledger #5509: a book table in `course.toml` may list `linked` addresses, the other
  published places its chapters link to, such as sibling Books under one site. A relative
  link that matches nothing in the book is resolved against the page's published address,
  and leads there when a listed address covers it by whole path segments. It carries the
  “Leaves this course.” description. Anything else is refused with a sentence naming the
  unit, page, link and full address. The builder prints each such address once, sorted, at
  the end of the build. `linked` without `published` is refused. A relative link that climbs
  out of the book, or starts with a slash, was left as it was and led nowhere in a course; it
  now follows the same rule, and is refused when nothing covers it. A course without
  `linked` and without such a link builds the same release; its refusal for an unmatched
  link now names the full address when the book has `published`.

- Ledger #5507: the source check finds an answer key in more places in shared pages.
  An `.xht` page is followed and checked as `.xhtml` is. XHTML is also matched with its
  comments removed, so a key split by a comment is refused. A CDATA section that holds a
  `<` no longer hides the text after it. HTML is matched by the values of its inline
  scripts and its `data-` and event handler attributes, never by its markup, so a short key still builds beside
  `colspan="5"`. SVG is still matched as read only, since a short key would match a
  coordinate. The refusal sentences are unchanged.

- Chapter links now recognize spaces in paths, brackets in titles, Markdown link
  titles, chapter folders and the book's root page. Page titles and sidebar links
  preserve punctuation in inline code. Same-page `#top` and text fragments stay local.
  The builder ignores commented chapters and extra links in a summary list item.
  It names the page and unresolved link and refuses file addresses,
  unused book tables and unknown book fields.

- Chapter templates may declare `path_to_root` with `const`, `let`, or `var` and either
  quote style. The builder rewrites all such declarations and refuses a missing one.
  It follows literal relative imports in shared scripts and references in XHTML.
  Computed imports can name their targets in `assets`. Calls to methods named `import`
  and bare names in dynamic imports no longer cause missing-file refusals.
  Shared XHTML is checked for remote loads and answer text, including its complete source.
  The builder refuses links to folders without a chapter index, import maps and XML
  stylesheet instructions. It suggests full HTTPS addresses for pages on another site or Book.

- Chapter links to other chapters or headings outside the unit's range now use the
  book's `published` HTTPS address in `course.toml`. Without it, the build names the
  unit and the first link that needs it. Outbound web links in chapter text have the
  accessible description “Leaves this course.” Attachments stay local and the
  release still refuses remote loads.

- Chapter units from the same book now share one copy of their assets. Only files
  referenced by the retained pages or listed in a chapter unit's `assets` array ship
  from the book's source directory. Missing entries and source files that replace
  generated pages stop the build. Serve the entire release folder. Scripts can use
  `path_to_root` for shared files while sidebar links stay in the unit. The builder
  follows CSS image sets, image preloads and SVG references. It refuses conflicting
  shared files, links out of the course, local directory frames and literal relative
  imports of existing files in inline modules. Deck-only courses omit the shared folder.

- Fourth round of ledger #4466: a short key builds beside a picture, a font, an SVG or an
  ordinary `book.toml`; a deck's built check also reads its slides as rendered, so a key with
  a link, HTML or a quoted line break inside it is refused; both parsers find a directive
  word on any line of its comment, after `<!---` or a quote's `>`, and refuse `@questions`
  and `@answer`; a key file elsewhere under `sealed/` is refused and dot files in
  `sealed/keys/` are passed; a numeric key never matches part of another number; the match
  reads Unicode in NFKC form with dashes as `-`.
- Add inline questions and exercises: one `@question` HTML-comment directive for decks and
  chapters, parsed with refusals naming the unit and line (never the line's text), lifted to
  `urn:iki:learn:question:unit:name:{u}:release:id:{r}:id:{q}` with provenance and a card whose
  text is plain and which a renderer escapes; sealed keys at `sealed/keys/{u}.toml`, served
  only under `urn:cap:learn:key:read:course:id:{c}`, never cached. The release builder runs
  the same parser over every source a unit reads (shared vectors in
  `docs/directive-vectors.json`), refuses anything under `sealed/` read into a unit, and
  refuses a key's text in a unit's source or in the built release. A unit's JSON gains a
  `questions` list. A fence marker followed by a backtick on its line is inline code, not a
  fence, for the slide split too. The sealed check walks a book's whole directory and linked
  directories and compares paths as files; the key match reads every published file,
  Markdown emphasis, curly quotes and numbers by value, and skips text the renderers write. The sample's `retrieval` unit is now a range that does not
  overlap `spacing`, and the sample declares questions with made-up keys.
- Add class offerings with per-class permissions, persistent pages, course and teacher
  listings, and a clock-aware catalog. Hosts opt in with the class space and its storage
  grants. Existing course, release, and teacher files do not change.
- Delegate class storage on the class directory rather than one file per ID, so
  `urn:kernel:catalog` (which lists delegation scopes since ikigai-vocab 0.5.5) names no class.
  `class::grants()` takes no IDs. The class file locations do not change.
- Build for wasm32 again on a fresh resolve.
- Add the `mdbook-chapter` unit kind: one chapter of an mdBook book, or a range of it between
  two heading anchors, built by a pinned mdBook 0.5.4 into the self-contained release, with a
  `page` form and one `urn:iki:learn:section:unit:name:{u}:release:id:{r}:anchor:name:{a}`
  name per heading anchor. A course names one Lectern theme, which every deck builds with and
  which `tools/lectern-mdbook-theme.toml` maps onto mdBook's variables; the builder refuses a
  theme whose chapter colors fail WCAG 2.2 AA contrast. A unit's JSON now also names its theme,
  and `unit.toml` gains a `theme` line. Releases built before this read as before.
  Includes outside the book but inside the course resolve; one that leaves the course or names
  no file, any other mdBook ERROR line, and a range that would cut an element in half are
  refused. Every chapter page's sidebar toggle is a real button and its menu bar a banner.
  `tools/install_mdbook.sh` installs on Apple silicon and ARM Linux as well as x86_64 Linux.

## 0.2.1

- Add gonk-bound teacher profiles, a class-listing HTML page, and the persistent teacher IRI
  alias. Hosts opt in by provisioning teacher IDs and installing the teacher space and grants.

## 0.2.0

- Change resource names and vocabulary to `urn:iki:learn:` with keyed partitions. The built
  0.1.0 resource names remain deprecated aliases through this release, scheduled for removal in
  0.3.0. Existing `urn:cap:learn:` capabilities retain the ecosystem spelling.
- Read 0.1.0 release and enrollment atoms and manifest formats. Migrate persisted release atoms
  with a backup and atomic conditional replacement; hosts run the migration before serving an
  upgraded state root. See the README for upgrade details and the planned certificate resources.
