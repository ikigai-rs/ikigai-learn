"""Runnable code blocks, replayed at release build time against the pinned ikigai (ledger #4461).

Each build here runs Lectern or mdBook and the real ikigai 0.8.2 beside this Python
(tools/install_lectern.sh puts both there). Run it with that Python and LECTERN_COMMIT set:

    LECTERN_COMMIT=<commit> VENV/bin/python -m unittest discover -s tools -p test_runnable.py
"""
import contextlib
import io
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build_release as builder
import runnable
from chapter import Refusal

SAMPLE = Path(__file__).resolve().parent.parent / "sample" / "course"
HEAD = ('format = "urn:iki:learn:manifest:v1"\nname = "test"\n'
        '[[module]]\nname = "m"\nunits = {units}\n')
DECK = '[unit.d]\nkind = "lectern-deck"\npath = "units/d"\n'
CHAPTER = ('[unit.c]\nkind = "mdbook-chapter"\npath = "books/learning"\n'
           'chapter = "practice/sleep.md"\n')
MANUAL = "<!-- transcript: manual — why -->"


def chapter_from(anchor):
    return CHAPTER + f'from = "{anchor}"\n'


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.course = self.tmp / "course"
        self.out = self.tmp / "out"
        shutil.copytree(SAMPLE / "books", self.course / "books")
        self.sleep = self.course / "books/learning/src/practice/sleep.md"
        deck = self.course / "units/d"
        (deck / "slides").mkdir(parents=True)
        (deck / "deck.toml").write_text(
            'title = "D"\nrenderer = "reveal"\nslides = ["slides/01.md"]\n\n'
            '[reveal]\nassets = "vendored"\n')
        self.slides = deck / "slides/01.md"
        self.slides.write_text("# One\n\nNo code.\n")

    def build(self, *units):
        names = [text.split("]", 1)[0].removeprefix("[unit.") for text in units]
        (self.course / "course.toml").write_text(
            HEAD.format(units=str(names).replace("'", '"')) + "".join(units))
        if self.out.exists():
            shutil.rmtree(self.out)
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            builder.build(self.course, "v1", self.out, False)
        return said.getvalue()

    def refused(self, *units):
        with self.assertRaises(Refusal) as caught:
            self.build(*units)
        self.assertFalse(self.out.exists(), "a refused release writes nothing")
        return str(caught.exception)

    def chapter(self, text):
        self.sleep.write_text(text)

    def fake(self, body):
        path = self.tmp / "fake-ikigai"
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    # --- transcripts ---------------------------------------------------------------------

    def test_a_transcript_that_matches_is_replayed_and_counted(self):
        self.slides.write_text("# One\n\n```text\nikigai> source urn:iki:fn:toUpper recall\n"
                               "RECALL\n[cached]\n```\n")
        said = self.build(DECK)
        self.assertEqual(said, "build_release: replayed 1 runnable code block with ikigai 0.8.2.\n")
        built = (self.out / "v1/unit/d/assembled.md").read_text()
        self.assertNotIn("replayed", built)

    def test_a_wrong_output_names_the_place_and_both_sides(self):
        self.slides.write_text("# One\n\n---\n\n## Two\n\n```text\n"
                               "ikigai> source urn:iki:fn:toUpper recall\nRECAL\n```\n")
        self.assertEqual(self.refused(DECK), (
            "The transcript at the unit 'd', slide 2 (units/d/slides/01.md line 9) says `RECAL` "
            "where ikigai 0.8.2 printed `RECALL`: make the block say what ikigai prints, or "
            f"declare it manual with {MANUAL}."))

    def test_output_the_block_does_not_show_is_a_difference(self):
        self.chapter("# Sleep on it\n\n## Review before bed\n\n```text\n"
                     "ikigai> source urn:iki:fn:toUpper a\nikigai> source urn:iki:fn:toUpper b\n"
                     "A\n```\n")
        self.assertEqual(self.refused(CHAPTER), (
            "The transcript at the unit 'c', section 'review-before-bed' "
            "(books/learning/src/practice/sleep.md line 8) says nothing more where ikigai 0.8.2 "
            "printed `B`: make the block say what ikigai prints, or declare it manual with "
            f"{MANUAL}."))

    def test_an_ellipsis_matches_any_lines(self):
        self.slides.write_text("```text\nikigai> source urn:iki:fn:toUpper a\n"
                               "ikigai> source urn:iki:fn:toUpper b\n…\nB\n```\n")
        self.assertIn("replayed 1", self.build(DECK))

    # --- continues -------------------------------------------------------------------------

    SITTING = ("# Sleep on it\n\n## Review before bed\n\n```text\n"
               "ikigai> sink urn:file:notes.txt sleep well\nwrote 10 bytes to notes.txt\n```\n\n"
               "## Check in the morning\n\n{decl}```text\n"
               "ikigai> source urn:file:notes.txt\nsleep well\n```\n")

    def test_a_range_that_begins_with_continues_replays_the_chapter_before_it(self):
        self.chapter(self.SITTING.format(decl="<!-- transcript: continues -->\n"))
        said = self.build(chapter_from("check-in-the-morning"))
        # Only the unit's own block is counted; the earlier one ran with it.
        self.assertEqual(said, "build_release: replayed 1 runnable code block with ikigai 0.8.2.\n")

    def test_without_continues_the_same_block_replays_alone_and_fails(self):
        self.chapter(self.SITTING.format(decl=""))
        got = self.refused(chapter_from("check-in-the-morning"))
        self.assertTrue(got.startswith(
            "The transcript at the unit 'c', section 'check-in-the-morning' "
            "(books/learning/src/practice/sleep.md line 14) says `sleep well` where ikigai "
            "0.8.2 printed `error:"), got)

    def test_continues_in_a_deck_crosses_slides(self):
        self.slides.write_text(
            "```text\nikigai> sink urn:file:n.txt hi\nwrote 2 bytes to n.txt\n```\n\n---\n\n"
            "<!-- transcript: continues -->\n```text\nikigai> source urn:file:n.txt\nhi\n```\n")
        self.assertIn("replayed 2", self.build(DECK))

    def test_continues_with_nothing_before_it_is_refused(self):
        self.slides.write_text("<!-- transcript: continues -->\n```text\n"
                               "ikigai> source urn:iki:fn:toUpper a\nA\n```\n")
        self.assertEqual(self.refused(DECK), (
            "The transcript at the unit 'd', slide 1 (units/d/slides/01.md line 2) is declared "
            "continues, and no transcript comes before it in its deck or chapter: remove the "
            "declaration, or move the block after the one it continues."))

    # --- manual ----------------------------------------------------------------------------

    def test_a_manual_block_with_a_reason_is_reported_and_not_run(self):
        self.slides.write_text("<!-- transcript: manual — it prints this machine's home -->\n"
                               "```text\nikigai> source urn:iki:fn:toUpper a\nnot what it says\n```\n\n"
                               "<!-- transcript: manual — needs the browser's kernel -->\n"
                               "```ikigai\nsource urn:nope:x\n```\n")
        said = self.build(DECK)
        self.assertEqual(said, (
            "build_release: replayed 0 runnable code blocks.\n"
            "build_release: 2 runnable code blocks are manual, not replayed:\n"
            "  the unit 'd', slide 1 (units/d/slides/01.md line 2): it prints this machine's home\n"
            "  the unit 'd', slide 1 (units/d/slides/01.md line 8): needs the browser's kernel\n"))

    def test_a_manual_block_with_no_reason_is_refused(self):
        for decl in ("<!-- transcript: manual -->", "<!-- transcript: manual — -->"):
            self.slides.write_text(f"{decl}\n```ikigai\nsource urn:nope:x\n```\n")
            self.assertEqual(self.refused(DECK), (
                "The cell at the unit 'd', slide 1 (units/d/slides/01.md line 2) is declared "
                f"manual with no reason: write why after the dash, as in {MANUAL}."))

    def test_a_reason_wrapped_over_two_lines_is_kept_whole(self):
        self.slides.write_text("<!-- transcript: manual — a server, over two stores\n"
                               "     another process holds. -->\n```ikigai\nsource urn:nope:x\n```\n")
        self.assertIn("(units/d/slides/01.md line 3): a server, over two stores another process "
                      "holds.\n", self.build(DECK))

    # --- cells -----------------------------------------------------------------------------

    def test_cells_share_one_session_per_page(self):
        self.chapter("# Sleep on it\n\n## Review before bed\n\n```ikigai\n"
                     "sink urn:file:a.txt one\n```\n\n## Check in the morning\n\n```ikigai\n"
                     "source urn:file:a.txt\n```\n")
        self.assertIn("replayed 2", self.build(CHAPTER))

    def test_a_refused_cell_line_refuses_the_build(self):
        self.chapter("# Sleep on it\n\n## Review before bed\n\n```ikigai\n"
                     "source urn:iki:fn:toUpper fine\nsource urn:nope:x\n```\n")
        self.assertEqual(self.refused(CHAPTER), (
            "The cell at the unit 'c', section 'review-before-bed' "
            "(books/learning/src/practice/sleep.md line 7) runs `source urn:nope:x`, which "
            "ikigai 0.8.2 refused (no endpoint resolved for urn:nope:x): fix the line, or "
            f"declare the cell manual with {MANUAL}."))

    def test_a_block_that_never_finishes_meets_the_time_limit(self):
        self.slides.write_text("```ikigai\n(begin (define (f) (f)) (f))\n```\n")
        with mock.patch.object(runnable, "LIMIT", 3.0):
            self.assertEqual(self.refused(DECK), (
                "The cell at the unit 'd', slide 1 (units/d/slides/01.md line 1) did not finish "
                "within 3 seconds, the time limit for one replay: make it finish sooner, or "
                f"declare it manual with {MANUAL}."))

    # --- the pinned binary -----------------------------------------------------------------

    def test_a_missing_binary_is_refused_only_when_a_block_needs_it(self):
        empty = self.tmp / "empty"
        empty.mkdir()
        with mock.patch.object(runnable, "BIN_DIR", empty), \
                mock.patch.dict(os.environ, {"IKIGAI": ""}):
            self.assertEqual(self.build(DECK), "")  # no runnable block: no binary needed
            self.slides.write_text("```ikigai\nsource urn:iki:fn:toUpper a\n```\n")
            self.assertEqual(self.refused(DECK), (
                f"The course has runnable code blocks, and there is no ikigai in {empty} and "
                "IKIGAI is not set: install ikigai 0.8.2 with tools/install_lectern.sh (or "
                "tools/install_ikigai.sh, and set IKIGAI to it)."))

    def test_another_version_is_refused(self):
        exe = self.fake("#!/bin/sh\necho 'ikigai 0.8.1'\n")
        self.slides.write_text("```ikigai\nsource urn:iki:fn:toUpper a\n```\n")
        with mock.patch.dict(os.environ, {"IKIGAI": exe}):
            self.assertEqual(self.refused(DECK), (
                f"The ikigai at {exe} is 'ikigai 0.8.1', not ikigai 0.8.2: install ikigai 0.8.2 "
                "with tools/install_lectern.sh, or set IKIGAI to an ikigai 0.8.2."))
        missing = str(self.tmp / "nowhere" / "ikigai")
        with mock.patch.dict(os.environ, {"IKIGAI": missing}):
            self.assertEqual(self.refused(DECK), (
                f"The ikigai at {missing} is 'not runnable', not ikigai 0.8.2: install ikigai "
                "0.8.2 with tools/install_lectern.sh, or set IKIGAI to an ikigai 0.8.2."))

    def test_the_replay_reads_nothing_of_the_persons_own(self):
        seen = self.tmp / "seen.json"
        exe = self.fake(
            f"#!{sys.executable}\nimport json, os, sys\n"
            "if sys.argv[1:] == ['--version']:\n    print('ikigai 0.8.2'); sys.exit(0)\n"
            "for line in sys.stdin:\n    print('sealed', flush=True)\n"
            f"json.dump({{'env': dict(os.environ), 'cwd': os.getcwd(), 'argv': sys.argv[1:]}}, "
            f"open({str(seen)!r}, 'w'))\n")
        own = self.tmp / "own-home"
        own.mkdir()
        self.slides.write_text("```ikigai\nsink urn:file:notes.txt x\n```\n")
        with mock.patch.dict(os.environ, {"IKIGAI": exe, "HOME": str(own),
                                          "XDG_CONFIG_HOME": str(own / ".config"),
                                          "XDG_RUNTIME_DIR": str(own / "run"),
                                          "IKIGAI_FILES": str(own), "SECRET_SENTINEL": "x"}):
            self.build(DECK)
        got = json.loads(seen.read_text())
        home = Path(got["cwd"])
        # macOS adds __CF_USER_TEXT_ENCODING to every process by itself.
        self.assertEqual(set(got["env"]) - {"__CF_USER_TEXT_ENCODING"},
                         set(runnable.bare_env(home)))
        self.assertEqual(got["env"]["HOME"], str(home))
        for key, value in got["env"].items():
            if key.startswith(("XDG_", "TMP")):
                self.assertTrue(Path(value).is_relative_to(home), (key, value))
        self.assertFalse(home.is_relative_to(own) or home.is_relative_to(self.course))
        self.assertFalse(home.exists(), "the scratch home is removed after the replay")
        self.assertEqual(got["argv"][:3], ["--quiet", "--no-config-mounts", "--config-home"])
        self.assertTrue(Path(got["argv"][3]).is_relative_to(home))
        self.assertEqual(list(own.iterdir()), [])

    def test_a_real_replay_writes_nothing_into_the_persons_home(self):
        own = self.tmp / "own-home"
        own.mkdir()
        self.slides.write_text("```ikigai\nsink urn:file:notes.txt x\n```\n")
        with mock.patch.dict(os.environ, {"HOME": str(own), "XDG_CONFIG_HOME": str(own / ".config")}):
            self.build(DECK)
        self.assertEqual(list(own.iterdir()), [])

    # --- the rules this builder leaves out, refused ---------------------------------------

    def test_a_page_workspace_is_refused(self):
        self.chapter("# Sleep on it\n\n<!-- transcripts: workspace sealed/keys/c.toml -->\n\n"
                     "## Review before bed\n")
        self.assertEqual(self.refused(CHAPTER), (
            "The unit 'c' declares <!-- transcripts: workspace sealed/keys/c.toml --> in "
            "books/learning/src/practice/sleep.md line 3, a page declaration this builder does "
            "not replay: remove it, and declare each block that needs it manual with "
            f"{MANUAL}."))

    def test_a_console_kind_is_refused(self):
        self.slides.write_text("<!-- transcript: run; normalize home -->\n```text\n"
                               "ikigai> source urn:iki:fn:toUpper a\nA\n```\n")
        self.assertEqual(self.refused(DECK), (
            "The transcript at the unit 'd', slide 1 (units/d/slides/01.md line 2) declares "
            "transcript: run; normalize home, which a replay of the ikigai REPL does not know: "
            "declare it continues, or manual with a reason, or remove the declaration."))

    def test_continues_on_a_cell_is_refused(self):
        self.slides.write_text("<!-- transcript: continues -->\n```ikigai\nsource urn:x:y\n```\n")
        self.assertEqual(self.refused(DECK), (
            "The cell at the unit 'd', slide 1 (units/d/slides/01.md line 2) is declared "
            "continues, and every cell of a deck or page already runs in its one session: "
            "remove the declaration."))

    def test_a_runnable_block_in_an_included_file_is_refused(self):
        (self.sleep.parent / "part.md").write_text("```ikigai\nsource urn:x:y\n```\n")
        self.chapter("# Sleep on it\n\n## Review before bed\n\n{{#include part.md}}\n")
        self.assertEqual(self.refused(CHAPTER), (
            "The unit 'c' includes books/learning/src/practice/part.md in "
            "books/learning/src/practice/sleep.md, and it holds a runnable code block, which the "
            "builder finds only in the chapter itself: move the block into the chapter."))

    def test_a_transcript_included_into_a_fence_is_refused(self):
        (self.sleep.parent / "s.txt").write_text("ikigai> source urn:iki:fn:toUpper a\nSTALE\n")
        self.chapter("# Sleep on it\n\n## Review before bed\n\n```text\n{{#include s.txt}}\n```\n")
        self.assertIn("includes books/learning/src/practice/s.txt", self.refused(CHAPTER))

    # --- where a block may stand -----------------------------------------------------------

    def test_a_block_in_a_list_or_a_quote_is_replayed(self):
        block = ["```text", "ikigai> source urn:iki:fn:toUpper a", "STALE", "```"]
        for first, rest in (("- a\n  - b\n\n", "    "), ("10. b\n\n", "    "), ("- b\n\n", "\t"),
                            ("", "> ")):
            body = first + "".join(rest + line + "\n" for line in block)
            with self.subTest(body=body):
                self.slides.write_text(body)
                self.assertIn("slide 1 (units/d/slides/01.md line ", self.refused(DECK))
                self.chapter("# Sleep on it\n\n## Review before bed\n\n" + body)
                self.assertIn("says `STALE` where ikigai 0.8.2 printed `A`", self.refused(CHAPTER))

    def test_a_range_builds_beside_marks_that_are_not_headings(self):
        for before in ("- a\n---\n", "<!--\n## old\n-->\n", "> ## quoted\n",
                       "<div>\n<pre>X\n---\n</pre>\n</div>\n"):
            with self.subTest(before=before):
                self.chapter(f"# Sleep on it\n\n{before}\n## Review before bed\n\n```text\n"
                             "ikigai> source urn:iki:fn:toUpper a\nA\n```\n")
                self.assertIn("replayed 1", self.build(chapter_from("review-before-bed")))

    # --- what a session reaches ------------------------------------------------------------

    def test_a_running_service_is_not_reached(self):
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(0.5)
            port = server.getsockname()[1]
            self.slides.write_text(f"```ikigai\nsource urn:http:get url=http://127.0.0.1:{port}/\n```\n")
            self.assertIn("capability does not grant `urn:cap:net:*`", self.refused(DECK))
            with self.assertRaises(TimeoutError):
                server.accept()

    def test_a_line_after_the_session_ended_is_refused(self):
        self.slides.write_text("```ikigai\nquit\nsource urn:nope:x\n```\n")
        self.assertEqual(self.refused(DECK), (
            "The cell at the unit 'd', slide 1 (units/d/slides/01.md line 3) runs `source "
            "urn:nope:x` after the session has ended, so it was not replayed: remove the line "
            f"that ends the session, or declare the cell manual with {MANUAL}."))

    def test_a_rust_fence_is_not_checked(self):
        self.slides.write_text("```rust\nfn main() { this is not rust }\n```\n")
        self.assertEqual(self.build(DECK), "")


class Compare(unittest.TestCase):
    def pairs(self, *lines):
        return [(line, None) for line in lines]

    def test_normalize_drops_verdicts_and_durations(self):
        self.assertEqual(
            [t for t, _ in runnable.normalize(self.pairs(
                "A B", "[computed]", "x · cached · main · 12ms   → 3b", "", "— batch: 2",
                "  urn:file:notes.txt  gen 5"))],
            ["A B", "x · <verdict> · main · <ms>   → 3b", "  urn:file:notes.txt  gen <n>"])

    def test_first_difference(self):
        diff = runnable.first_difference
        self.assertIsNone(diff(self.pairs("a", "b"), self.pairs("a", "b")))
        self.assertEqual(diff(self.pairs("a", "b"), self.pairs("a", "c")), (1, "b", "c"))
        self.assertEqual(diff(self.pairs("a", "b"), self.pairs("a")), (1, "b", None))
        self.assertEqual(diff(self.pairs("a"), self.pairs("a", "b")), (None, None, "b"))
        self.assertIsNone(diff(self.pairs("a", "…", "z"), self.pairs("a", "b", "c", "z")))
        self.assertIsNone(diff(self.pairs("…"), self.pairs("x", "y")))
        self.assertEqual(diff(self.pairs("…", "z"), self.pairs("y")), (1, "z", "y"))

    def test_control_characters_are_never_printed(self):
        self.assertEqual(runnable.plain("a\x1b[31mred\rb\u009b"), "a\\x1b[31mred\\x0db\\x9b")

    def test_declared_stops_at_an_earlier_fence(self):
        self.assertEqual(runnable.declared(["<!-- transcript: manual — x -->", "```bash",
                                            "cargo run", "```", ""]), ("undeclared", None))
        self.assertEqual(runnable.declared(["<!-- transcript: continues -->"]), ("continues", None))


if __name__ == "__main__":
    unittest.main()
