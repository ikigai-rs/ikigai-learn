"""A chapter unit that lists ranges, each its own page (ledger #5364), through the pinned mdBook
and the release builder."""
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
        pages = [built / toml["page"]] + [built / p["page"] for p in toml["part"]]
        texts = [page.read_text() for page in pages]
        for number, text in enumerate(texts, 1):
            self.assertIn(f'<p class="ikigai-learn-part">Part {number} of 3</p>', text)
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
