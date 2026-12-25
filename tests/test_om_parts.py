"""Run: python tests/test_om_parts.py   (needs python-pptx and Pillow)
The small tools behind the OM script: text width, page copy and page removal, and the math."""
import ast
import io
import sys
import tokenize
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "cre-offering-memorandum"
sys.path.insert(0, str(ROOT / "scripts"))
from pptx import Presentation  # noqa: E402
import om_brand  # noqa: E402
import om_fit  # noqa: E402
import om_math  # noqa: E402
import om_slides  # noqa: E402


class Fit(unittest.TestCase):
    def test_width_is_the_real_calibri_width(self):
        # Measured once with the real font at 100 points.
        for text, bold, want in (("Offering Memorandum", False, 945.2), ("Offering Memorandum", True, 965.1), ("1,234", False, 227.7)):
            self.assertAlmostEqual(om_fit.width(text, 100, bold), want, delta=want * .02)

    def test_words_wrap_and_a_long_word_is_cut(self):
        self.assertEqual(om_fit.lines("one two", 400, 12), 1)
        self.assertEqual(om_fit.lines("one two", om_fit.width("one two", 12) - 1, 12), 2)
        self.assertGreater(om_fit.lines("x" * 100, 100, 12), 4)
        self.assertEqual(om_fit.lines("", 100, 12), 1)

    def test_a_strange_letter_does_not_stop_the_job(self):
        self.assertGreater(om_fit.width("Añil 中 \U0001F600", 12), 20)


class Slides(unittest.TestCase):
    def setUp(self):
        self.prs = Presentation(str(om_brand.BASE))

    def saved(self):
        buf = io.BytesIO()
        self.prs.save(buf)
        return buf

    def test_a_copied_page_sits_after_the_first_and_keeps_its_pictures(self):
        first = self.prs.slides[12]
        before = len(self.prs.slides)
        new = om_slides.copy_slide(self.prs, first)
        self.assertEqual([s.name for s in new.shapes], [s.name for s in first.shapes])  # it can be changed at once
        again = Presentation(self.saved())
        self.assertEqual(len(again.slides), before + 1)
        a, b = again.slides[12], again.slides[13]
        self.assertEqual([s.name for s in a.shapes], [s.name for s in b.shapes])
        pics = [[s.image.sha1 for s in x.shapes if s.shape_type == 13] for x in (a, b)]
        self.assertEqual(pics[0], pics[1])
        links = [[r.hyperlink.address for s in x.shapes if s.has_text_frame for p in s.text_frame.paragraphs for r in p.runs if r.hyperlink.address] for x in (a, b)]
        self.assertEqual(links[0], links[1])
        self.assertTrue(links[0])

    def test_no_page_is_lost_when_pages_come_and_go(self):
        names = lambda prs: [s._element.cSld.get("name") for s in prs.slides]  # noqa: E731
        for i in (4, 4, 8):
            om_slides.drop_slide(self.prs, self.prs.slides[i])
        for _ in range(3):
            om_slides.copy_slide(self.prs, self.prs.slides[2])
        om_slides.drop_slide(self.prs, self.prs.slides[3])
        om_slides.copy_slide(self.prs, self.prs.slides[9])
        buf = self.saved()
        parts = zipfile.ZipFile(buf).namelist()
        self.assertEqual(len(parts), len(set(parts)))
        self.assertEqual(names(Presentation(buf)), names(self.prs))

    def test_a_removed_page_leaves_nothing_in_the_file(self):
        slide = self.prs.slides[9]
        box = next(s for s in slide.shapes if s.has_text_frame and s.text_frame.text.strip())
        box.text_frame.paragraphs[0].runs[0].text = "SECRET-TENANT-77"
        self.assertIn(b"SECRET-TENANT-77", self.raw())
        om_slides.drop_slide(self.prs, slide)
        self.assertNotIn(b"SECRET-TENANT-77", self.raw())

    def test_a_table_keeps_its_look_when_rows_and_columns_change(self):
        table = next(s for sl in self.prs.slides for s in sl.shapes if getattr(s, "has_table", False) and s.has_table and len(s.table.columns) == 7).table
        wide = sum(c.width for c in table.columns)
        fills = [om_slides.fill_of(r.cells[0]) for r in list(table.rows)[1:3]]  # the two plain colors
        strong = om_slides.fill_of(list(table.rows)[-1].cells[0])  # the total row
        om_slides.set_table(table, ["Tenant", "Size", "Lease end"], [
            ["Cafe", "3,000 SF", "2028"], ["Gym", "6,000 SF", "2031"], ("strong", ["Total", "9,000 SF", ""]),
            ("head", ["Vacant", "", ""]), ["Suite 3", "1,000 SF", ""]], [3, 1, 1])
        rows = list(table.rows)
        self.assertEqual([[c.text_frame.text for c in r.cells] for r in rows][3], ["Total", "9,000 SF", ""])
        self.assertEqual({len(r._tr.tc_lst) for r in rows}, {3})
        self.assertEqual(len(rows), 6)
        self.assertAlmostEqual(sum(c.width for c in table.columns), wide, delta=5)
        self.assertEqual([om_slides.fill_of(rows[i].cells[0]) for i in (1, 2, 5)], [fills[0], fills[1], fills[0]])
        self.assertEqual(om_slides.fill_of(rows[3].cells[0]), strong)
        self.assertEqual(om_slides.fill_of(rows[4].cells[0]), om_slides.fill_of(rows[0].cells[0]))
        self.assertTrue(rows[3].cells[0].text_frame.paragraphs[0].runs[0].font.bold)
        self.assertFalse(rows[5].cells[0].text_frame.paragraphs[0].runs[0].font.bold)
        self.assertEqual([c.text_frame.paragraphs[0]._p.pPr.get("algn") for c in rows[1].cells], ["l", "r", "r"])
        self.assertEqual({r.font.size.pt for row in rows for c in row.cells for p in c.text_frame.paragraphs for r in p.runs}, {11.0})

    def raw(self):
        with zipfile.ZipFile(self.saved()) as z:
            return b"".join(z.read(n) for n in z.namelist())


class Math(unittest.TestCase):
    def test_money_and_size_words(self):
        self.assertEqual(om_math.money(3450000), "$3,450,000")
        self.assertEqual(om_math.money(232.794), "$232.79")
        self.assertEqual(om_math.money(18809.4), "$18,809")
        self.assertEqual(om_math.money(-5400), "-$5,400")
        self.assertEqual(om_math.size_words(14820, "SF"), "14,820 SF")
        self.assertEqual(om_math.size_words(111.65, "acre"), "111.65 acres")
        self.assertEqual(om_math.size_words(1, "acre"), "1 acre")

    def test_comps_use_only_real_numbers(self):
        c = om_math.comps([{"name": "A", "price": 2000000, "size": 10000}, {"name": "B", "price": 3000000, "size": 12000}])
        self.assertEqual([round(r["ppu"], 2) for r in c["rows"]], [200.0, 250.0])
        self.assertEqual(c["average"], 225)
        with self.assertRaises(om_math.Bad):
            om_math.comps([{"name": "A", "price": 2000000, "size": 0}])

    def test_rent_roll(self):
        r = om_math.rent_roll({"as_of": "2026-12-01", "tenants": [
            {"name": "Cafe", "type": "Restaurant", "size": 3000, "rent_a_year": 75000, "lease_end": "2028-12-01"},
            {"name": "Gym", "type": "Fitness", "size": 6000, "rent_a_year": 120000, "lease_end": "2031-12-01"},
            {"vacant": True, "size": 1000}]}, 10000)
        self.assertEqual(r["leased"], 9000)
        self.assertEqual(r["occupancy"], 90)
        self.assertEqual(r["rent"], 195000)
        self.assertAlmostEqual(r["years_left"], 4.0, delta=.02)  # (3,000 x 2 + 6,000 x 5) / 9,000

    def test_a_rent_roll_that_does_not_match_the_building_is_named(self):
        r = om_math.rent_roll({"as_of": "2026-12-01", "tenants": [{"name": "Cafe", "size": 3000, "rent_a_year": 75000}]}, 10000)
        self.assertTrue(any("3,000" in w and "10,000" in w for w in r["notes"]))

    def test_income(self):
        i = om_math.income({"lines": [["Base rent", 300000], ["Expenses paid back by tenants", 60000], ["Vacancy", -18000]],
                            "expenses": [["Property taxes", 70000], ["Insurance", 20000], ["Repairs", 12000]]}, 3450000)
        self.assertEqual((i["total_income"], i["total_expenses"], i["net"]), (342000, 102000, 240000))
        self.assertAlmostEqual(i["cap_rate"], 6.956, places=2)

    def test_loan_payments_are_not_an_operating_expense(self):
        for name in ("Mortgage", "Loan interest", "Depreciation", "Income tax", "New roof (capital)"):
            i = om_math.income({"lines": [["Rent", 100000]], "expenses": [[name, 20000]]}, 1000000)
            self.assertTrue(any(name in w for w in i["warnings"]), name)

    def test_an_expense_with_a_minus_sign_is_refused(self):
        with self.assertRaises(om_math.Bad):
            om_math.income({"lines": [["Rent", 100000]], "expenses": [["Taxes", -20000]]}, 1000000)


def new_only(text):
    """The lines that a Python before 3.12 cannot read, because of what is inside the braces of an f-string."""
    inside, bad = [], []
    for t in tokenize.generate_tokens(io.StringIO(text).readline):
        quote = ""
        if t.type in (tokenize.FSTRING_START, tokenize.STRING):
            quote = t.string.lstrip("rRbBuUfF")
            quote = quote[:3] if quote[:3] in ("'''", '"""') else quote[:1]
        if inside and t.type != tokenize.FSTRING_MIDDLE:
            if quote in inside or "\\" in t.string or t.type == tokenize.COMMENT or (t.type == tokenize.NL and len(inside[-1]) == 1):
                bad.append(t.start[0])
        if t.type == tokenize.FSTRING_START:
            inside.append(quote)
        elif t.type == tokenize.FSTRING_END:
            inside.pop()
    return bad


@unittest.skipIf(sys.version_info < (3, 12), "this Python reads the scripts the old way itself")
class OlderPython(unittest.TestCase):
    """The computer behind the Claude app can have an older Python than this one."""

    def test_the_scripts_use_nothing_that_only_a_new_python_knows(self):
        for path in sorted((ROOT / "scripts").glob("*.py")):
            text = path.read_text(encoding="utf-8")
            ast.parse(text, feature_version=(3, 9))
            self.assertEqual(new_only(text), [], path.name)

    def test_the_check_finds_the_three_known_faults(self):
        backslash, same_quote, new_line = '''f"{re.sub(r'[/\\\\]', '', n)} end"''', 'f"{d["a"]}"', 'f"{a[\n0]}"'
        for bad in (backslash, same_quote, new_line):
            self.assertTrue(new_only(bad), bad)
        self.assertEqual(new_only('''f"{d['a']:.1f} {', '.join(b)}\\n"'''), [])


if __name__ == "__main__":
    unittest.main()
