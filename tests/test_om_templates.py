"""Run: python tests/test_om_templates.py   (needs python-pptx)
The five OM templates that agents download. Each test names a fault an agent met in the first version."""
import re
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "cre-offering-memorandum" / "scripts"))
from pptx import Presentation  # noqa: E402
from pptx.util import Emu  # noqa: E402

FILES = sorted((ROOT / "om-templates").glob("*.pptx"))
INCH = 914400
EMAIL = "jonathan.richardson-montgomery@realty.example.com"  # 49 letters


def texts(shape):
    if shape.has_text_frame:
        yield from shape.text_frame.paragraphs
    elif getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            for cell in row.cells:
                yield from cell.text_frame.paragraphs


def words(slide):
    return "\n".join(p.text for sh in slide.shapes for p in texts(sh))


def title(slide):
    return next(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame and sh.top < INCH and sh.left < INCH)


class Templates(unittest.TestCase):
    def setUp(self):
        self.assertEqual(len(FILES), 5)
        self.decks = {f.name.split(" OM ")[0]: Presentation(str(f)) for f in FILES}

    def each(self):
        return [(name, n, slide) for name, deck in self.decks.items() for n, slide in enumerate(deck.slides, 1)]

    def page(self, deck, start):
        return next((s for s in deck.slides if title(s).startswith(start)), None)

    def test_there_is_a_page_for_rents_and_a_page_for_income(self):
        for name, deck in self.decks.items():
            with self.subTest(brand=name):
                rent, income = self.page(deck, "RENT ROLL"), self.page(deck, "INCOME")
                self.assertIsNotNone(rent)
                self.assertIsNotNone(income)
                for token in ("{{OCCUPANCY}}", "{{LEASED_SIZE}}", "{{RENT_ROLL_SOURCE}}"):
                    self.assertIn(token, words(rent))
                for token in ("{{NOI}}", "{{CAP_RATE}}", "{{TOTAL_INCOME}}", "{{TOTAL_EXPENSES}}", "{{INCOME_SOURCE}}"):
                    self.assertIn(token, words(income))

    def test_private_words_are_marked_for_a_private_om_only(self):
        for name, deck in self.decks.items():
            with self.subTest(brand=name):
                last = deck.slides[len(deck.slides) - 1]
                self.assertEqual(title(last), "DISCLAIMER")
                private = [p.text for sh in last.shapes for p in texts(sh) if "confidential" in p.text.lower()]
                self.assertEqual(len(private), 1)
                self.assertTrue(private[0].startswith("{{PRIVATE_OM_WORDS}}"), private[0])
                self.assertIn("Delete this paragraph if the OM is public", private[0])
                self.assertIn("{{PRIVATE_BADGE}}", words(deck.slides[0]))

    def test_the_owner_and_the_reason_for_sale_need_a_yes(self):
        for name, n, slide in self.each():
            with self.subTest(brand=name, page=n):
                for sh in slide.shapes:
                    for p in texts(sh):
                        if re.search(r"who owns it|why it is for sale", p.text):
                            self.assertIn("only if the owner agreed", p.text)

    def test_the_brokerage_legal_name_is_on_every_page_as_big_as_the_agent(self):
        # Texas wants half the agent's size. Pennsylvania wants the same size. So: the same size, page by page.
        for name, n, slide in self.each():
            with self.subTest(brand=name, page=n):
                runs = [(sh, r) for sh in slide.shapes for p in texts(sh) for r in p.runs]
                foot = [r for sh, r in runs if sh.top > 7.1 * INCH and "{{BROKERAGE_LEGAL_NAME}}" in r.text]
                self.assertEqual(len(foot), 1)
                broker = [r.font.size.pt for _, r in runs if "{{BROKERAGE_LEGAL_NAME}}" in r.text]
                agent = [r.font.size.pt for _, r in runs if re.search(r"\{\{AGENT_(NAME|TITLE|LICENSE|PHONE|EMAIL)|\{\{TEAM_NAME\}\}  \|", r.text)]
                self.assertGreaterEqual(max(broker), max(agent))
                self.assertGreaterEqual(foot[0].font.size.pt, max(agent) / 2)

    def test_a_long_email_fits_in_the_footer(self):
        import om_fit
        for name, n, slide in self.each():
            with self.subTest(brand=name, page=n):
                box = [sh for sh in slide.shapes if sh.has_text_frame and sh.top > 7.1 * INCH and "{{AGENT_EMAIL}}" in sh.text_frame.text]
                self.assertEqual(len(box), 1)
                line = next(p for p in box[0].text_frame.paragraphs if "{{AGENT_EMAIL}}" in p.text)
                text = line.text.replace("{{AGENT_EMAIL}}", EMAIL).replace("{{AGENT_PHONE}}", "512-555-0142")
                self.assertLessEqual(om_fit.width(text, line.runs[0].font.size.pt), (box[0].width / INCH - .2) * 72)

    def test_nothing_goes_off_the_page_or_into_the_footer(self):
        for name, n, slide in self.each():
            with self.subTest(brand=name, page=n):
                for sh in slide.shapes:
                    self.assertLessEqual(sh.left + sh.width, 11 * INCH + 2, sh.name)
                    self.assertLessEqual(sh.top + sh.height, Emu(int(8.5 * INCH)) + 2, sh.name)
                    if sh.has_text_frame and sh.text_frame.text.strip() and sh.top < 7 * INCH:
                        self.assertLessEqual(sh.top + sh.height, 7.19 * INCH, sh.name)

    def test_the_source_and_the_growth_label_are_not_fixed(self):
        for name, deck in self.decks.items():
            with self.subTest(brand=name):
                people = words(self.page(deck, "DEMOGRAPHICS"))
                self.assertIn("{{DEMOGRAPHICS_SOURCE}}", people)
                self.assertNotRegex(people, r"(?m)^Source: U\.S\. Census")
                self.assertIn("{{ZIP_GROWTH_LABEL}}", words(self.page(deck, "MARKET")))

    def test_the_unit_word_is_never_given_an_extra_s(self):
        for name, n, slide in self.each():
            with self.subTest(brand=name, page=n):
                self.assertNotIn("}}s", words(slide))

    def test_powerpoint_shows_every_text_and_the_brand_link_color(self):
        import om_brand
        for f in FILES:
            key = next(k for k, v in om_brand.FILES.items() if v == f.name)
            with self.subTest(file=f.name), zipfile.ZipFile(f) as z:
                for n in z.namelist():
                    if n.startswith("ppt/slides/slide"):  # PowerPoint drops a run that comes after the end mark
                        self.assertNotRegex(z.read(n).decode(), r"<a:endParaRPr(?:[^>]*/>|.*?</a:endParaRPr>)\s*<a:r>", n)
                theme = z.read("ppt/theme/theme1.xml").decode()
                for tag in ("hlink", "folHlink"):
                    self.assertIn(f'<a:{tag}><a:srgbClr val="{om_brand.load(key)["link"]}"/></a:{tag}>', theme)

    def test_no_font_but_calibri_and_no_unused_fonts_inside(self):
        for f in FILES:
            with self.subTest(file=f.name), zipfile.ZipFile(f) as z:
                self.assertEqual([n for n in z.namelist() if "/fonts/" in n], [])
                faces = set(re.findall(rb'<a:latin typeface="([^"]+)"', b"".join(z.read(n) for n in z.namelist() if n.startswith("ppt/slides/"))))
                self.assertLessEqual(faces, {b"Calibri"})


if __name__ == "__main__":
    unittest.main()
