"""A chapter unit that lists ranges, each its own page (ledger #5364), through the pinned mdBook
and the release builder."""
import json
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

import build_release as builder
from chapter import Refusal

SAMPLE = Path(__file__).resolve().parent.parent / "sample" / "course"
HEAD = ('format = "urn:iki:learn:manifest:v1"\nname = "test"\n'
        '[[module]]\nname = "reading"\nunits = {units}\n')


def unit(name, *ranges, extra=""):
    text = f'[unit.{name}]\nkind = "mdbook-chapter"\npath = "books/learning"\n{extra}'
    for rng in ranges:
        text += f"[[unit.{name}.range]]\n" + "".join(
            f'{key} = "{value}"\n' for key, value in rng.items())
    return text


class ChapterRanges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.course = Path(tmp.name) / "course"
        self.out = Path(tmp.name) / "out"
        shutil.copytree(SAMPLE / "books", self.course / "books")
        self.src = self.course / "books/learning/src"
        # The sample's link from sleep.md to retrieval.md needs a unit that holds both.
        sleep = self.src / "practice/sleep.md"
        sleep.write_text(sleep.read_text().replace(
            "[Practice that sticks](retrieval.md#what-to-try-next)", "Practice that sticks"))

    def build(self, *units):
        names = [text.split("]", 1)[0].removeprefix("[unit.") for text in units]
        (self.course / "course.toml").write_text(
            HEAD.format(units=str(names).replace("'", '"')) + "".join(units))
        if self.out.exists():
            shutil.rmtree(self.out)
        builder.build(self.course, "v1", self.out, False)
        return self.out / "v1/unit"

    def refused(self, *units):
        with self.assertRaises(Refusal) as caught:
            self.build(*units)
        self.assertFalse(self.out.exists(), "a refused release writes nothing")
        return str(caught.exception)

    def test_one_chapter_is_a_list_of_one(self):
        # The form with one chapter and the list of one build the same unit.
        old = self.build('[unit.u]\nkind = "mdbook-chapter"\npath = "books/learning"\n'
                         'chapter = "practice/sleep.md"\n')
        files = {p.relative_to(old): p.read_bytes() for p in old.rglob("*") if p.is_file()}
        new = self.build(unit("u", {"chapter": "practice/sleep.md"}))
        self.assertEqual(files, {p.relative_to(new): p.read_bytes()
                                 for p in new.rglob("*") if p.is_file()})
        self.assertNotIn("[[part]]", (new / "u/unit.toml").read_text())
        self.assertNotIn("Part 1 of 1", (new / "u/page/practice/sleep.html").read_text())

    def test_three_ranges_are_three_pages(self):
        built = self.build(unit(
            "u",
            {"chapter": "practice/retrieval.md", "from": "retrieval-practice",
             "to": "spacing-it-out"},
            {"chapter": "practice/sleep.md", "to": "check-in-the-morning"},
            {"chapter": "practice/retrieval.md", "from": "what-to-try-next"},
        )) / "u"
        toml = tomllib.loads((built / "unit.toml").read_text())
        self.assertEqual(toml["page"], "page/practice/retrieval.html")
        self.assertEqual([(p["number"], p["page"]) for p in toml["part"]],
                         [(2, "part/2/practice/sleep.html"),
                          (3, "part/3/practice/retrieval.html")])
        self.assertEqual(toml["part"][1]["from"], "what-to-try-next")
        parts = {s["anchor"]: s.get("part") for s in json.loads(
            (built / "sections.json").read_text())}
        self.assertEqual((parts["retrieval-practice"], parts["sleep-on-it"],
                          parts["what-to-try-next"]), (None, 2, 3))
        pages = [built / toml["page"]] + [built / p["page"] for p in toml["part"]]
        texts = [page.read_text() for page in pages]
        for number, text in enumerate(texts, 1):
            self.assertIn(f'<p class="ikigai-learn-part">Part {number} of 3</p>', text)
            self.assertIn('<nav class="ikigai-learn-parts" aria-label="Parts of this unit">', text)
            # Plain links: no script, and only the neighbors.
            self.assertEqual(text.count('rel="prev"'), int(number > 1))
            self.assertEqual(text.count('rel="next"'), int(number < 3))
        self.assertIn('<a rel="next" href="../../part/2/practice/sleep.html">Next: part 2 of 3, '
                      "Sleep on it</a>", texts[0])
        self.assertIn('<a rel="prev" href="../../../page/practice/retrieval.html">Previous: part 1 '
                      "of 3, Retrieval practice</a>", texts[1])
        self.assertIn('<a rel="next" href="../../3/practice/retrieval.html">Next: part 3 '
                      "of 3, What to try next</a>", texts[1])
        # The page of each range holds only that range.
        self.assertIn('id="retrieval-practice"', texts[0])
        self.assertNotIn('id="what-to-try-next"', texts[0])
        self.assertIn('id="what-to-try-next"', texts[2])
        self.assertNotIn('id="retrieval-practice"', texts[2])
        self.assertNotIn('id="check-in-the-morning"', texts[1])
        # Every page's own files are found relative to it.
        for page in pages:
            css = page.read_text().split('rel="stylesheet" href="')[-1].split('"')[0]
            self.assertTrue((page.parent / css).is_file(), (page, css))

    def test_a_link_to_another_range_goes_to_its_page(self):
        # Two ranges of one chapter: a heading in the other range is on the other page.
        chapter = self.src / "practice/retrieval.md"
        chapter.write_text(chapter.read_text().replace(
            "Recall works best", "See [the first part](#retrieval-practice) and "
            "[this](#spacing-it-out). Recall works best"))
        built = self.build(unit(
            "u",
            {"chapter": "practice/retrieval.md", "from": "retrieval-practice",
             "to": "spacing-it-out"},
            {"chapter": "practice/retrieval.md", "from": "spacing-it-out",
             "to": "a-worked-example"},
        )) / "u"
        second = (built / "part/2/practice/retrieval.html").read_text()
        self.assertIn('href="../../../page/practice/retrieval.html#retrieval-practice"', second)
        self.assertIn('href="#spacing-it-out"', second)

    def test_a_link_to_any_target_of_another_range_goes_to_its_page(self):
        # An author's id, a footnote and the chapter itself, with no fragment.
        chapter = self.src / "practice/retrieval.md"
        chapter.write_text(chapter.read_text().replace(
            "## Spacing it out\n", '<p id="figure-1">A figure.</p>\n\nA note.[^one]\n\n'
            "## Spacing it out\n", 1) + "\n[^one]: The note's text.\n")
        sleep = self.src / "practice/sleep.md"
        sleep.write_text(sleep.read_text() + "\nSee [the figure](retrieval.md#figure-1), "
                         "[the chapter](retrieval.md) and [its top](retrieval.md#top).\n")
        first = {"chapter": "practice/retrieval.md", "from": "retrieval-practice",
                 "to": "spacing-it-out"}
        built = self.build(unit("u", first, {"chapter": "practice/sleep.md"},
                                {"chapter": "practice/retrieval.md",
                                 "from": "what-to-try-next"})) / "u"
        there = 'href="../../../page/practice/retrieval.html'
        text = (built / "part/2/practice/sleep.html").read_text()
        for end in ('#figure-1"', '"', '#top"'):
            self.assertIn(there + end, text)
        page = (built / "page/practice/retrieval.html").read_text()
        self.assertRegex(page, r'href="../../part/3/practice/retrieval.html#(fn-|footnote-)one"')

    def test_a_link_and_its_heading_are_escaped(self):
        sleep = self.src / "practice/sleep.md"
        (self.src / "practice/a night.md").write_text(
            sleep.read_text().replace("# Sleep on it", "# Sleep <em>&amp;</em> &lt;rest&gt;", 1))
        summary = self.src / "SUMMARY.md"
        summary.write_text(summary.read_text() + "- [A night](<practice/a night.md>)\n")
        chapter = self.src / "practice/retrieval.md"
        chapter.write_text(chapter.read_text() + "\n[That night](<a night.md>)\n")
        built = self.build(unit("u", {"chapter": "practice/retrieval.md",
                                      "from": "what-to-try-next"},
                                {"chapter": "practice/a night.md"})) / "u"
        self.assertIn('href="../../part/2/practice/a%20night.html">Next: part 2 of 2, Sleep &amp; '
                      "&lt;rest&gt;</a>", (built / "page/practice/retrieval.html").read_text())
        self.assertIn('href="../../part/2/practice/a%20night.html">That night</a>',
                      (built / "page/practice/retrieval.html").read_text())

    # A unit of two pages whose second page, sleep.md, holds the question `night`.
    TWO = ({"chapter": "practice/retrieval.md", "from": "what-to-try-next"},
           {"chapter": "practice/sleep.md"})

    def ask(self, answer, text="", name="practice/sleep.md"):
        path = self.src / name
        before = path.read_text() if path.exists() else ""
        path.write_text(before + "\n<!-- @question id=night kind=short\n"
                        f"prompt: Which bird waits by the water?\n-->\n\n{text}\n")
        keys = self.course / "sealed/keys"
        keys.mkdir(parents=True, exist_ok=True)
        (keys / "u.toml").write_text(f"[question.night]\nanswer = {answer}\n")

    def test_a_question_on_a_later_page_is_the_units(self):
        # Its key is accepted, so the question was read from page 2.
        self.ask('"purple heron"')
        self.build(unit("u", *self.TWO))

    def test_a_key_on_a_later_page_is_refused(self):
        self.ask('"purple heron"', "It is a purple heron.")
        got = self.refused(unit("u", *self.TWO))
        self.assertIn("has the key of question 'night'", got)
        self.assertIn("practice/sleep.md", got)

    def test_a_key_only_in_the_built_form_of_a_later_page_is_refused(self):
        self.ask('"purple heron"', "It is a purple <b>heron</b>.")
        self.assertIn("The unit 'u' has the key of question 'night' in its built page "
                      "unit/u/part/2/practice/sleep.html", self.refused(unit("u", *self.TWO)))

    def test_a_shared_file_only_an_earlier_page_uses_is_checked(self):
        # A shared file belongs to the unit whichever of its pages uses it.
        (self.src / "practice/curve.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><style>@import "https://cdn.example/a.css";'
            "</style></svg>")
        chapter = self.src / "practice/retrieval.md"
        chapter.write_text(chapter.read_text() + "\n![A curve](curve.svg)\n")
        self.assertIn("https://cdn.example/a.css", self.refused(unit("u", *self.TWO)))

    def test_what_the_builder_writes_is_not_a_key(self):
        # "Part 2 of 2", "Previous: part 1 of 2" and "part": 2 in sections.json.
        for answer in ('"part"', '"Previous"', '"Part 2 of 2"'):
            with self.subTest(answer):
                shutil.copy(SAMPLE / "books/learning/src/practice/sleep.md",
                            self.src / "practice/sleep.md")
                sleep = self.src / "practice/sleep.md"
                sleep.write_text(sleep.read_text().replace(
                    "[Practice that sticks](retrieval.md#what-to-try-next)",
                    "Practice that sticks"))
                self.ask(answer)
                self.build(unit("u", *self.TWO))
        # The same words in an author's own element of the same class are read.
        sleep.write_text(sleep.read_text() + '\n<p class="ikigai-learn-part">Part 2 of 2</p>\n')
        self.assertIn("has the key of question 'night'", self.refused(unit("u", *self.TWO)))

    def test_one_question_on_two_pages_is_refused(self):
        # Both chapters include the file that holds it.
        self.ask('"purple heron"', name="practice/bird.md")
        for name in ("practice/retrieval.md", "practice/sleep.md"):
            path = self.src / name
            path.write_text(path.read_text() + "\n{{#include bird.md}}\n")
        self.assertEqual(
            self.refused(unit("u", *self.TWO)),
            "The unit 'u' has the question 'night' on two of its pages: give each question in a "
            "unit its own id, or change the ranges so only one page holds it.")

    def test_the_end_of_main_in_the_text_is_refused(self):
        sleep = self.src / "practice/sleep.md"
        kept = sleep.read_text()
        for text in ("<!-- </main> -->", "<script>var s = '</MAIN>';</script>"):
            with self.subTest(text):
                sleep.write_text(f"{kept}\n{text}\n")
                self.assertIn("has </main> in the text of practice/sleep.md",
                              self.refused(unit("u", *self.TWO)))
        sleep.write_text(f"{kept}\n`</main>`\n")
        self.build(unit("u", *self.TWO))

    def test_two_units_may_use_the_same_range(self):
        rng = {"chapter": "practice/sleep.md", "from": "review-before-bed"}
        built = self.build(unit("one", rng), unit("two", {"chapter": "practice/retrieval.md",
                                                          "from": "what-to-try-next"}, rng))
        self.assertEqual((built / "one/page/practice/sleep.html").read_text().count(
            'id="review-before-bed"'), 1)
        self.assertTrue((built / "two/part/2/practice/sleep.html").is_file())

    def test_refusals_name_the_unit(self):
        sleep = {"chapter": "practice/sleep.md"}
        for units, sentence in [
            ([unit("u", sleep, sleep, sleep, sleep)],
             "The unit 'u' lists 4 ranges, and a unit has one to 3, each its own page: list one "
             "to 3 [[unit.u.range]] tables, or split the unit in two."),
            (['[unit.u]\nkind = "mdbook-chapter"\npath = "books/learning"\nrange = []\n'],
             "The unit 'u' lists 0 ranges, and a unit has one to 3, each its own page: list one "
             "to 3 [[unit.u.range]] tables, or split the unit in two."),
            ([unit("u", sleep, extra='chapter = "practice/sleep.md"\n')],
             "The unit 'u' sets chapter, from or to beside its list of ranges: move each into a "
             "[[unit.u.range]] table, or remove the list."),
            (['[unit.u]\nkind = "mdbook-chapter"\npath = "books/learning"\n'
              'range = ["practice/sleep.md"]\n'],
             "The unit 'u' has a range that is not a table: write each range as a "
             "[[unit.u.range]] table with a chapter, and from and to if it needs them."),
            ([unit("u", {"chapter": "practice/sleep.md", "form": "x"})],
             "The field 'form' in a range of the unit 'u' is unknown: use chapter, from or to, "
             "or remove the field."),
            ([unit("u", sleep, {"chapter": "practice/sleep.md", "from": "review-before-bed"})],
             "The unit 'u' has the heading anchor 'review-before-bed' in two of its ranges "
             "(parts 1 and 2), and a section's name is its anchor: give one of the headings "
             "another id with {#an-id} after it, or change the ranges so only one holds it."),
            ([unit("u", sleep, {"chapter": "practice/nope.md"})],
             "The unit 'u' names the chapter 'practice/nope.md', which the book's SUMMARY.md "
             "does not link: set chapter to a path SUMMARY.md links."),
            ([unit("u", sleep, {"chapter": "practice/retrieval.md", "from": "nope"})],
             "The unit 'u' names the anchor 'nope', which is not a heading of "
             "practice/retrieval.md: set from and to to its heading anchors "
             "(practice-that-sticks, retrieval-practice, spacing-it-out, a-worked-example, "
             "what-to-try-next)."),
        ]:
            with self.subTest(sentence=sentence):
                self.assertEqual(self.refused(*units), sentence)


if __name__ == "__main__":
    unittest.main()
