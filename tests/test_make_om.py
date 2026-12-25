"""Run: python tests/test_make_om.py   (needs python-pptx and Pillow)
Whole-job tests: facts in, finished offering memorandum out, then the file is opened again and read."""
import copy
import datetime
import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "cre-offering-memorandum"
sys.path[:0] = [str(ROOT / "scripts"), str(HERE)]
from PIL import Image  # noqa: E402
from pptx import Presentation  # noqa: E402
import make_om  # noqa: E402
import om_brand  # noqa: E402
import om_fit  # noqa: E402
import om_slides  # noqa: E402
import om_samples  # noqa: E402

INCH = 914400
SCENE = tempfile.TemporaryDirectory()
PICS = om_samples.pictures(SCENE.name)


class Case(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)

    def make(self, facts, want=0, name="Test OM.pptx", **kw):
        r = make_om.build(facts, self.dir / name, **kw)
        self.assertEqual(r.code, want, "\n".join(r.problems + r.notes))
        if r.path:
            self.deck = Presentation(str(r.path))
            self.pages = {s._element.cSld.get("name"): s for s in self.deck.slides}
            self.order = [s._element.cSld.get("name") for s in self.deck.slides]
            with zipfile.ZipFile(r.path) as z:
                self.assertEqual(len(z.namelist()), len(set(z.namelist())), "two parts of the file have the same name")
                self.raw = b"\n".join(z.read(n) for n in z.namelist() if n.endswith((".xml", ".rels"))).decode()
        return r

    @staticmethod
    def lines(slide):
        out = []
        for sh in slide.shapes:
            if sh.has_text_frame:
                out += [p.text for p in sh.text_frame.paragraphs]
            elif getattr(sh, "has_table", False) and sh.has_table:
                out += [" | ".join(c.text_frame.text for c in r.cells) for r in sh.table.rows]
        return out

    def words(self, page=None):
        return "\n".join(t for s in ([self.pages[page]] if page else self.deck.slides) for t in self.lines(s))


class Land(Case):
    def test_the_whole_om_passes_and_has_the_right_pages(self):
        r = self.make(om_samples.land(PICS))
        self.assertEqual(self.order, ["cover", "glance", "highlights", "uses", "photos_1", "photos_2", "aerial", "area_map", "survey", "comps", "people", "market", "about", "disclosure", "legal"])
        self.assertNotIn("{{", self.raw)
        self.assertNotIn("TBD", self.words())
        self.assertEqual(r.path.name, "Test OM.pptx")

    def test_code_does_the_math(self):
        self.make(om_samples.land(PICS))
        self.assertIn("$18,809", self.words("cover"))
        self.assertIn("111.65 acres at $2,100,000", self.words("comps"))
        self.assertIn("Average price per acre", self.words("comps"))
        self.assertIn("$/acre", self.words("comps"))
        self.assertIn("PRICE / ACRE", self.words("cover"))
        self.assertIn("| 5.0", self.words("comps"))

    def test_a_public_om_does_not_say_it_is_secret(self):
        self.make(om_samples.land(PICS))
        self.assertNotIn("confidential", self.raw.lower())
        self.assertIn("DISCLAIMER", self.words("legal"))
        self.assertNotIn("Private badge", [s.name for s in self.pages["cover"].shapes])

    def test_the_county_is_named_once(self):
        f = om_samples.land(PICS)
        for county, want in (("Bexar County", "(Bexar County)"), ("Orleans Parish", "(Orleans Parish)"), ("", "78221\n")):
            f["property"]["county"] = county
            self.make(f)
            self.assertIn(want, self.words("cover"))
            self.assertNotIn("County County", self.words())
            self.assertNotIn("Parish County", self.words())

    def test_price_not_set(self):
        f = om_samples.land(PICS)
        f["property"]["price"] = None
        r = self.make(f, 1)
        self.assertIn("PRICE TBD", self.words("cover"))
        self.assertNotRegex(self.words("cover"), r"\$\d")
        self.assertTrue(r.path.name.endswith(" - DRAFT.pptx"))

    def test_offers_in_place_of_a_price(self):
        f = om_samples.land(PICS)
        f["property"].update(price=None, price_words="Call for offers")
        self.make(f)
        self.assertNotIn("TBD", self.words())
        self.assertNotIn("PRICE / ACRE", self.words("cover"))
        self.assertIn("CALL FOR OFFERS", self.words("cover"))
        self.assertIn("SUBJECT: Interstate 37 at Example Road | Bexar | Listed | Call for offers | 111.65 | - | -", self.words("comps"))

    def test_small_things_that_are_not_there_are_told(self):
        f = om_samples.land(PICS)
        f["property"]["zip"] = ""
        del f["comps"]["rows"][1]["sold"], f["agents"][0]["license"], f["office"]["license"]
        r = self.make(f)
        self.assertTrue(any("Sample Oak Center" in n and "date" in n for n in r.notes), r.notes)
        self.assertTrue(any("license number" in n and "Alexandria" in n and "Example Hill Country" in n for n in r.notes), r.notes)
        self.assertIn("San Antonio, TX (Bexar County)", self.words("cover"))
        self.assertIn("San Antonio, TX (the", self.words("legal"))
        self.assertFalse(any("rent roll" in n for n in r.notes))
        full = self.make(om_samples.land(PICS))
        self.assertFalse(any("license number" in n or "date" in n for n in full.notes if not n.startswith("TX:")), full.notes)

    def test_fewer_facts_on_page_2_is_fine(self):
        f = om_samples.land(PICS)
        f["stats"] = f["stats"][:2]
        r = self.make(f)
        self.assertTrue(any("2 more" in n for n in r.notes), r.notes)


class Retail(Case):
    NAMES = [escape(t["name"]) for t in om_samples.retail(PICS)["rent_roll"]["tenants"] if t.get("name")]
    PRIVATE = ["60,060", "92,000", "404,060", "118,400", "71,200", "386,260", "513,360", "436,060", "9.31%", "9.3%"]

    def test_a_public_om_hides_names_rents_and_income(self):
        r = self.make(om_samples.retail(PICS))
        self.assertIn("rent_roll", self.order)
        self.assertNotIn("income", self.order)
        self.assertEqual(len(self.NAMES), 6)
        for w in self.NAMES + self.PRIVATE:
            self.assertNotIn(w, self.raw)
        self.assertTrue(any("does not show the tenant names or the rents. Nobody" in n for n in r.notes), r.notes)
        roll = self.words("rent_roll")
        self.assertIn("Dentist | 2,600 SF | 17.5% | Feb 2030", roll.split("\n"))
        self.assertNotIn("5 years", roll)  # the right to stay longer is a private lease term
        self.assertIn("Tenant type", roll)
        self.assertIn("93.3%", roll)
        self.assertNotIn("Rent a year", roll)
        self.assertNotRegex(self.words(), r"(?i)net operating|cap rate|NOI|pro forma")

    def test_how_full_the_building_is_needs_a_yes_too(self):
        f = om_samples.retail(PICS)
        del f["buyers_may_see"]
        r = self.make(f, 1)
        self.assertNotIn("93.3%", self.words("rent_roll"))
        self.assertNotIn("Vacant", self.words("rent_roll"))
        self.assertTrue(any('page 2 says "93.3% Leased"' in p for p in r.problems), r.problems)
        f["stats"][1], f["highlights"][1] = ["6", "Tenants"], "Six tenants"
        self.make(f)

    def test_a_clear_yes_shows_them_but_never_the_forecast(self):
        f = om_samples.retail(PICS)
        f["buyers_may_see"] = {"occupancy": True, "tenant_names": True, "rents": True, "income": True}
        self.make(f)
        self.assertIn("Example Oak Coffee | 1,820 SF | 12.3% | $60,060 | $33.00 | May 2029 | 2 x 5 years", self.words("rent_roll"))
        self.assertIn("$386,260", self.words("income"))
        self.assertIn("9.31%", self.words("income"))
        self.assertNotIn("436,060", self.raw)
        self.assertNotIn("Pro forma", self.raw)

    def test_a_yes_must_be_a_real_yes(self):
        f = om_samples.retail(PICS)
        f["buyers_may_see"] = {"tenant_names": "not sure", "rents": 1, "income": "yes"}
        r = self.make(f, 2)
        self.assertIn("true or false", " ".join(r.problems))

    def test_a_private_om_shows_all_and_says_it_is_secret(self):
        r = self.make(om_samples.retail(PICS, "private"))
        self.assertIn("CONFIDENTIAL", self.words("cover"))
        self.assertIn("CONFIDENTIALITY & DISCLAIMER", self.words("legal"))
        self.assertIn("It is confidential and may not be copied", self.words("legal"))
        self.assertIn("Example Oak Coffee", self.words("rent_roll"))
        self.assertIn("Total leased | 13,820 SF | 93.3% | $404,060", self.words("rent_roll"))  # the list also shows the empty space
        self.assertIn("Sample Fitness | 4,000 SF | 27.0% |", self.words("rent_roll"))
        self.assertNotIn("potential uses", self.words("uses"))
        self.assertIn("Net operating income | $386,260 | $424,460", self.words("income"))
        self.assertIn("Pro forma (estimate)", self.words("income"))
        self.assertIn("PRIVATE", r.path.name)
        self.assertTrue(any("Deal Room" in n and "never" in n.lower() for n in r.say))

    def test_a_yes_to_the_income_covers_the_total_rent(self):
        f = om_samples.retail(PICS)
        f["buyers_may_see"] = {"occupancy": True, "income": True}
        self.make(f)
        self.assertIn("Base rent | $404,060", self.words("income"))
        self.assertNotIn("60,060", self.raw)

    def test_a_yes_to_the_rents_covers_the_rent_line_of_the_income(self):
        f = om_samples.retail(PICS)
        f["buyers_may_see"] = {"occupancy": True, "rents": True}
        self.make(f)
        self.assertIn("$404,060", self.words("rent_roll"))
        self.assertNotIn("118,400", self.raw)

    def test_a_forecast_is_never_public(self):
        f = om_samples.retail(PICS)
        f["buyers_may_see"] = {"occupancy": True, "tenant_names": True, "rents": True, "income": True}
        for words in ("The rent can grow to $436,060", "Ask us for the pro forma"):
            f["highlights"][0] = words
            r = self.make(f, 1)
            self.assertTrue(any("forecast" in p and "page 3" in p for p in r.problems), (words, r.problems))

    def test_a_rent_can_be_the_same_number_as_a_traffic_count(self):
        f = om_samples.retail(PICS)
        f["rent_roll"]["tenants"][0]["rent_a_year"] = f["market"]["traffic"][0]["count"]
        self.make(f)

    def test_a_tenant_name_in_free_text_is_found(self):
        f = om_samples.retail(PICS)
        f["highlights"][0] = "Sample Fitness signed until 2031"
        r = self.make(f, 1)
        self.assertTrue(any("Sample Fitness" in p and "page 3" in p for p in r.problems), r.problems)

    def test_income_words_in_free_text_are_found(self):
        f = om_samples.retail(PICS)
        f["stats"][1] = ["9.3%", "Cap rate"]
        r = self.make(f, 1)
        self.assertTrue(any("cap rate" in p.lower() for p in r.problems), r.problems)


class RentRoll(Case):
    def test_only_the_head_rows_are_dark(self):
        self.make(om_samples.retail(PICS, "private"))
        b = om_brand.load("kw")
        for page, strong, head in (("rent_roll", ["Total leased"], ["Tenant"]), ("comps", ["SUBJECT: 1234 Example Parkway"], ["Property"]),
                                   ("income", ["Effective gross income", "Total operating expenses"], ["Income", "Operating expenses", "Net operating income"])):
            table = next(s for s in self.pages[page].shapes if s.name == "Table").table
            light = []
            for row in table.rows:
                name, fill = row.cells[0].text_frame.text, om_slides.fill_of(row.cells[0])
                color = str(row.cells[0].text_frame.paragraphs[0].runs[0].font.color.rgb)
                want = b["fill"] if name in head else b["subj_tint"] if name in strong else None
                self.assertEqual(color == "FFFFFF", name in head, (page, name))
                if want:
                    self.assertEqual(fill, want, (page, name))
                else:
                    self.assertIn(fill, ("FFFFFF", b["tint2"]), (page, name))
                    light.append(fill)
            self.assertEqual(len(set(light)), 2, page)

    def test_two_sizes_can_both_be_right(self):
        """A hallway is part of the building, but nobody rents it. The agent hears about it, and the OM can still be finished."""
        f = om_samples.retail(PICS, "private")
        f["property"]["size"] = 15400
        r = self.make(f)
        self.assertTrue(any("14,820" in n and "15,400" in n for n in r.notes), r.notes)
        self.assertIn("89.7%", self.words("rent_roll"))

    def test_tenants_cannot_rent_more_than_the_building(self):
        f = om_samples.retail(PICS, "private")
        f["property"]["size"] = 12000
        r = self.make(f, 2)
        self.assertTrue(any("13,820" in p and "12,000" in p for p in r.problems), r.problems)

    def test_the_rent_roll_and_the_income_are_compared(self):
        f = om_samples.retail(PICS)
        self.assertFalse(any("$404,060" in n for n in self.make(f).notes))
        f["income"]["lines"][0][1] = 340000
        r = self.make(f)
        self.assertTrue(any("$404,060" in n and "$340,000" in n for n in r.notes), r.notes)
        self.assertNotIn("404,060", self.raw)

    def test_a_rent_that_nobody_gave_is_asked_for(self):
        f = om_samples.retail(PICS, "private")
        del f["rent_roll"]["tenants"][2]["rent_a_year"]
        r = self.make(f, 1)
        self.assertTrue(any("Example Dental Studio" in p and "rent" in p for p in r.problems), r.problems)

    def test_a_missing_lease_end_or_kind_of_tenant_is_asked_for(self):
        f = om_samples.retail(PICS)
        del f["rent_roll"]["tenants"][1]["lease_end"], f["rent_roll"]["tenants"][2]["type"]
        r = self.make(f, 1)
        self.assertTrue(any("Sample Fitness" in p and "lease" in p for p in r.problems), r.problems)
        self.assertTrue(any("Example Dental Studio" in p and "kind" in p for p in r.problems), r.problems)
        f = om_samples.retail(PICS, "private")
        del f["rent_roll"]["tenants"][1]["name"]
        r = self.make(f, 1)
        self.assertIn("Gym | 4,000 SF", self.words("rent_roll"))
        self.assertTrue(any("Gym" in p and "name" in p for p in r.problems), r.problems)

    def test_a_building_with_no_rent_roll_gets_a_word(self):
        f = om_samples.retail(PICS)
        del f["rent_roll"], f["income"], f["buyers_may_see"]
        f["stats"][1], f["highlights"][1] = ["6", "Shops"], "Six shops"
        self.assertTrue(any("rent roll" in n for n in self.make(f).notes))

    def test_a_rent_roll_with_nobody_in_it(self):
        f = om_samples.retail(PICS, "private")
        f["rent_roll"]["tenants"] = []
        r = self.make(f, 2)
        self.assertIn("rent_roll", " ".join(r.problems))

    def test_no_double_full_stop(self):
        f = om_samples.retail(PICS, "private")
        f["rent_roll"].update(source="Owner's rent roll.", rent_basis="Tenants pay electric. Owner pays water.")
        f["income"]["source"], f["comps"]["source"], f["market"]["sources"], f["people"]["source"] = "Owner's books.", "Agent's file.", "TxDOT.", "Census."
        f["office"] = {"legal_name": "Example Realty, Inc.", "phone": "830-555-0100"}
        self.make(f)
        self.assertNotIn("..", self.words())

    def test_the_same_facts_make_both(self):
        f = om_samples.retail(PICS)
        self.make(f, om_type="private")
        self.assertIn("CONFIDENTIAL", self.words("cover"))

    def test_a_long_rent_roll_goes_on_more_pages(self):
        f = om_samples.retail(PICS, "private")
        f["property"]["size"] = 60000
        f["rent_roll"]["tenants"] = [{"name": f"Tenant Number {i:02}", "type": "Shop", "size": 2000, "rent_a_year": 50000 + i, "lease_end": f"20{27 + i % 9}-06-30"} for i in range(30)]
        self.make(f)
        self.assertGreaterEqual(self.order.count("rent_roll"), 2)
        rows = "\n".join(self.lines(s) and "\n".join(self.lines(s)) for s in self.deck.slides if s._element.cSld.get("name") == "rent_roll")
        for i in range(30):
            self.assertEqual(rows.count(f"Tenant Number {i:02}"), 1)
        self.assertEqual(rows.count("Total leased |"), 1)

    def test_no_tenant_is_lost_in_a_very_long_rent_roll(self):
        f = om_samples.retail(PICS, "private")
        f["property"]["size"] = 130000
        f["rent_roll"]["tenants"] = [{"name": f"Tenant {i:03}", "type": "Shop", "size": 1000, "rent_a_year": 20000, "lease_end": "2029-06-30"} for i in range(130)]
        del f["income"]
        self.make(f)
        rows = "\n".join("\n".join(self.lines(s)) for s in self.deck.slides if s._element.cSld.get("name") == "rent_roll")
        self.assertEqual([i for i in range(130) if rows.count(f"Tenant {i:03} |") != 1], [])

    def test_apartments_use_a_unit_table(self):
        f = om_samples.retail(PICS, "private")
        f["property"].update(type="multifamily", size=48, unit="unit")
        f["rent_roll"] = {"as_of": "2026-12-01", "source": "Owner", "units": [
            {"type": "1 bed / 1 bath", "count": 24, "size": 640, "rent_a_month": 1150, "market_rent_a_month": 1225, "occupied": 23},
            {"type": "2 bed / 2 bath", "count": 24, "size": 910, "rent_a_month": 1450, "occupied": 22}]}
        f["comps"] = om_samples.comps()
        self.make(f)
        self.assertIn("1 bed / 1 bath | 24 | 640 SF | $1,150 | $1,225 | 23", self.words("rent_roll"))
        self.assertIn("93.8%", self.words("rent_roll"))
        f["property"]["size"] = 50
        r = self.make(f)
        self.assertTrue(any("48" in n and "50" in n for n in r.notes), r.notes)
        f["rent_roll"]["units"][0]["occupied"] = 25
        self.assertIn("1 bed / 1 bath", " ".join(self.make(f, 2).problems))


class Business(Case):
    def test_a_business_sale_is_private_without_a_word(self):
        self.make(om_samples.business(PICS))
        self.assertIn("CONFIDENTIAL", self.words("cover"))
        self.assertIn("Seller's yearly profit (SDE) | $390,000", self.words("income"))
        self.assertNotRegex(self.words("income"), "(?i)cap rate|net operating")

    def test_a_public_business_sale_needs_a_clear_yes(self):
        r = self.make(om_samples.business(PICS), 2, om_type="public")
        self.assertIn("staff", " ".join(r.problems))
        f = om_samples.business(PICS)
        f["sale_may_be_public"] = True
        self.make(f, om_type="public")

    def test_names_that_must_stay_out(self):
        f = om_samples.business(PICS)
        f["opportunity"] += " Harold Quimby opened it in 1998."
        r = self.make(f, 1)
        self.assertTrue(any("Harold Quimby" in p for p in r.problems))


class Reason(Case):
    def test_the_reason_for_the_sale_needs_a_yes(self):
        for text in ("The owner is retiring after 30 years.", "This is an estate sale.", "A divorce forces the sale.", "The seller must sell before June.", "A motivated seller."):
            f = om_samples.land(PICS)
            f["opportunity"] = text
            r = self.make(f, 1)
            self.assertTrue(any("reason" in p.lower() for p in r.problems), (text, r.problems))

    def test_normal_words_are_fine(self):
        f = om_samples.land(PICS)
        f["opportunity"] = "Real estate this close to downtown is rare. A retirement community opened next door."
        self.make(f)

    def test_with_a_yes_it_is_on_page_two(self):
        f = om_samples.land(PICS)
        f["reason_for_sale"] = {"text": "The owner is retiring.", "owner_said_yes": True}
        self.make(f)
        self.assertIn("The owner is retiring.", self.words("glance"))
        f["reason_for_sale"]["owner_said_yes"] = False
        r = self.make(f)
        self.assertNotIn("retiring", self.raw)
        self.assertTrue(any("reason" in n.lower() for n in r.notes))


class Office(Case):
    LONG = "Example Keller Hill Country Commercial Real Estate Partners, LLC"  # 64 letters

    def runs(self, slide):
        return [(sh, r) for sh in slide.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs]

    def test_one_to_four_agents_with_long_names_fit_on_every_page(self):
        for n in (1, 2, 3, 4):
            with self.subTest(agents=n):
                f = om_samples.land(PICS)
                f["agents"] = [dict(a, photo=PICS["photo_of_agent"], form=PICS["form"]) for a in om_samples.AGENTS[:n]]
                f["agents"][0]["email"] = "alexandria.montgomery-hernandez@realty.example.com"
                f["office"]["legal_name"] = self.LONG
                self.make(f, name=f"T{n} OM.pptx")
                self.assertEqual((self.order.count("about"), self.order.count("disclosure")), (n, n))
                for s in self.deck.slides:
                    foot = [(sh, r) for sh, r in self.runs(s) if sh.name == "Footer contact"]
                    text = "\n".join(p.text for sh in s.shapes if sh.name == "Footer contact" for p in sh.text_frame.paragraphs)
                    for a in f["agents"]:
                        self.assertIn(a["email"], text)
                        self.assertIn(a["phone"], text)
                    self.assertIn(self.LONG, text)
                    if n > 1:  # one line for each agent
                        box = foot[0][0]
                        room = (box.width - box.text_frame.margin_left - box.text_frame.margin_right) / om_fit.PT
                        for p in box.text_frame.paragraphs:
                            self.assertLess(sum(om_fit.width(r.text, r.font.size.pt, bool(r.font.bold)) for r in p.runs), room, p.text)
                        logo = next(s2 for s2 in s.shapes if s2.name == "Footer logo")
                        self.assertGreater(box.left, logo.left + logo.width)
                    self.assertIn("830-555-0100", text)
                    size = [r.font.size.pt for _, r in foot if self.LONG in r.text]
                    self.assertGreaterEqual(size[0], max(r.font.size.pt for _, r in foot))
                    self.assertGreaterEqual(size[0], 8)

    def test_phone_and_email_are_links(self):
        self.make(om_samples.retail(PICS))
        links = {r.hyperlink.address for s in self.deck.slides for sh, r in self.runs(s) if sh.name == "Footer contact" and r.hyperlink.address}
        self.assertEqual(links, {"tel:8305550142", "mailto:alexandria.montgomery@realty.example.com", "tel:8305550177", "mailto:jonathan.richardson@realty.example.com"})

    def test_a_missing_legal_name_stops_the_job(self):
        f = om_samples.land(PICS)
        f["office"]["legal_name"] = ""
        r = self.make(f, 2)
        self.assertIn("legal name", " ".join(r.problems))

    def test_in_texas_an_agent_is_not_a_broker(self):
        f = om_samples.land(PICS)
        f["agents"][0]["title"] = "Commercial Real Estate Broker"
        r = self.make(f, 1)
        self.assertTrue(any("broker license" in p for p in r.problems))
        f["agents"][0]["holds_broker_license"] = True
        self.make(f)


class Missing(Case):
    def test_what_is_missing_is_named_and_the_file_is_a_draft(self):
        f = om_samples.land(PICS)
        del f["pictures"]["survey"]
        f["property"]["zoning"] = ""
        f["agents"][0].pop("photo")
        r = self.make(f, 1)
        self.assertTrue(r.path.name.endswith(" - DRAFT.pptx"))
        for w in ("survey", "zoning", "photo of Alexandria"):
            self.assertTrue(any(w.lower() in n.lower() for n in r.problems), (w, r.problems))
        self.assertIn("Frame survey", [s.name for s in self.pages["survey"].shapes])  # the empty frame shows what is still needed
        doc = zipfile.ZipFile(next(self.dir.glob("*Open Questions.docx"))).read("word/document.xml").decode()
        for w in ("survey", "oning", "Alexandria", "☐", "Why it matters"):
            self.assertIn(w, doc)

    def test_a_page_the_agent_does_not_want_goes_away(self):
        f = om_samples.land(PICS)
        f["leave_out"] = ["survey", "uses"]
        del f["pictures"]["survey"]
        self.make(f)
        self.assertNotIn("survey", self.order)
        self.assertNotIn("uses", self.order)

    def test_a_page_name_that_does_not_exist(self):
        f = om_samples.land(PICS)
        f["leave_out"] = ["surveys"]
        self.assertIn("surveys", " ".join(self.make(f, 2).problems))

    def test_a_misspelled_fact_is_not_ignored(self):
        f = om_samples.land(PICS)
        f["opportunty"] = "x"
        self.assertIn("opportunty", " ".join(self.make(f, 2).problems))

    def test_public_or_private_must_be_said(self):
        f = om_samples.land(PICS)
        del f["om_type"]
        self.assertIn("public or private", " ".join(self.make(f, 2).problems))

    def test_a_picture_that_is_not_there(self):
        f = om_samples.land(PICS)
        f["pictures"]["cover"] = "nope.jpg"
        self.assertIn("nope.jpg", " ".join(self.make(f, 2).problems))

    def test_a_state_with_no_row_says_ask_your_broker(self):
        f = om_samples.land(PICS)
        f["property"]["state"] = "ND"
        f["agents"][0].pop("form")
        r = self.make(f)
        self.assertNotIn("disclosure", self.order)
        self.assertTrue(any("ND" in n and "managing broker" in n for n in r.notes), r.notes)

    def test_other_states_say_what_to_give_and_when(self):
        f = om_samples.land(PICS)
        f["agents"][0].pop("form")
        for state, words in (("PA", "Consumer Notice"), ("FL", "home sales"), ("WA", "pamphlet")):
            f["property"]["state"] = state
            r = self.make(f, name=state + " OM.pptx")
            self.assertNotIn("disclosure", self.order)
            note = next(n for n in r.notes if n.startswith(state + ":"))
            self.assertIn(words, note)
            self.assertIn("2026-12-24", note)
            self.assertNotIn(": .", note)

    def test_every_state_row_is_complete(self):
        import om_facts
        for state, row in om_facts.FORMS.items():
            self.assertRegex(state, "^[A-Z]{2}$")
            self.assertEqual(set(row), {"form", "in_om", "note", "source", "url", "read_on"}, state)
            self.assertTrue(row["note"] and row["source"] and row["url"].startswith("https://"), state)

    def test_a_ring_where_nobody_lives(self):
        f = om_samples.land(PICS)
        f["people"]["rings"]["1"] = {"population": 0, "households": 0, "household_size": None, "median_age": None, "median_income": None, "median_home_value": None}
        self.make(f)
        self.assertIn("Median age | - | 36.8 | 36.8", self.words("people"))

    def test_a_form_with_many_pages_is_not_cut(self):
        ims = [Image.new("RGB", (850, 1100), (255, 255, 250 - i)) for i in range(8)]
        for i, im in enumerate(ims):
            im.save(self.dir / f"p{i}.png")
        ims[0].save(self.dir / "five.pdf", save_all=True, append_images=ims[1:5])
        ims[0].save(self.dir / "eight.pdf", save_all=True, append_images=ims[1:])
        f = om_samples.land(PICS)
        f["agents"][0]["form"] = [f"p{i}.png" for i in range(5)]
        self.make(f, here=self.dir)
        self.assertEqual(self.order.count("disclosure"), 5)
        try:
            make_om.pdf_pages(self.dir / "five.pdf")
        except make_om.m.Bad:
            self.skipTest("no tool for PDF files here")
        f["agents"][0]["form"] = "five.pdf"
        self.make(f, here=self.dir)
        self.assertEqual(self.order.count("disclosure"), 5)
        f["agents"][0]["form"] = "eight.pdf"
        r = self.make(f, 2, here=self.dir)
        self.assertTrue(any("eight.pdf" in p and "8 pages" in p for p in r.problems), r.problems)

    def test_texas_wants_the_form(self):
        f = om_samples.land(PICS)
        f["agents"][0].pop("form")
        r = self.make(f, 1)
        self.assertIn("disclosure", self.order)
        self.assertTrue(any("Information About Brokerage Services" in p for p in r.problems), r.problems)


class FactsPage(Case):
    """references/om-facts.md is the only page that says how to write the facts. It must be true."""
    PAGE = (ROOT / "references" / "om-facts.md").read_text(encoding="utf-8")

    def test_the_example_makes_a_finished_om_of_both_kinds(self):
        f = json.loads(re.search(r"```json\n(.*?)```", self.PAGE, re.S)[1])
        im = Image.new("RGB", (900, 600), (120, 140, 120))
        for name in re.findall(r"\"([\w-]+\.(?:jpg|png))\"", json.dumps(f)):
            im.save(self.dir / name)
        for kind in ("public", "private"):
            r = self.make(f, om_type=kind, here=self.dir)
            self.assertEqual(r.problems, [])
        self.assertIn("rent_roll", self.order)
        self.assertIn("income", self.order)

    def test_every_fact_and_page_name_is_explained(self):
        import om_facts
        names = {n for some in (om_facts.KEYS, om_facts.LISTS) for v in some.values() for n in v.split()}
        for n in sorted(names | set(om_facts.PAGES) | set(om_facts.SEE)):
            self.assertIn(f"`{n}`", self.PAGE)
        for t in om_facts.TYPES:
            self.assertIn(f"`{t}`", self.PAGE)


class Steps(unittest.TestCase):
    """SKILL.md must say what the scripts really do."""
    TEXT = (ROOT / "SKILL.md").read_text(encoding="utf-8")

    def test_it_names_the_states_that_the_scripts_know(self):
        import om_facts
        said = re.search(r"brokerage form rule of ([A-Z, \nand]+?), each", self.TEXT)[1]
        self.assertEqual(set(re.findall(r"[A-Z]{2}", said)), set(om_facts.FORMS))

    def test_the_words_for_the_agent(self):
        self.assertLessEqual(len(re.search(r"^description: (.*)$", self.TEXT, re.M)[1]), 1024)
        self.assertNotRegex(self.TEXT.replace("Commercial Advisor", ""), r"(?i)\badvisors?\b")  # house rule: say agent
        self.assertNotIn("CoStar", self.TEXT)


class Pictures(Case):
    def test_pictures_are_cut_to_their_frames_and_never_stretched(self):
        self.make(om_samples.land(PICS))
        for s in self.deck.slides:
            for sh in s.shapes:
                if sh.shape_type == 13 and sh.name.startswith("Frame"):
                    w, h = Image.open(io.BytesIO(sh.image.blob)).size
                    self.assertAlmostEqual(w / h, sh.width / sh.height, delta=.02, msg=sh.name)
                    self.assertTrue(sh._element.nvPicPr.cNvPr.get("descr"), sh.name)

    def test_a_phone_photo_is_turned_the_right_way(self):
        im = Image.new("RGB", (400, 300), "red")
        ex = im.getexif()
        ex[0x0112] = 6  # the camera says: turn me
        im.save(self.dir / "turn.jpg", exif=ex)
        self.assertEqual(make_om.open_picture(self.dir / "turn.jpg").size, (300, 400))

    def test_no_old_frame_art_stays_in_the_file(self):
        r = self.make(om_samples.land(PICS))
        art = {s.image.sha1 for s in (x for sl in Presentation(str(ROOT / "assets/om-template.pptx")).slides for x in sl.shapes) if s.shape_type == 13 and s.name.startswith("Frame")}
        used = {sh.image.sha1 for s in self.deck.slides for sh in s.shapes if sh.shape_type == 13}
        self.assertFalse(art & used)
        self.assertLess(r.path.stat().st_size, 20_000_000)

    def test_few_photos_have_no_empty_frames(self):
        for n in (1, 2, 3, 4, 5, 6, 7, 12):
            with self.subTest(photos=n):
                f = om_samples.land(PICS)
                f["pictures"]["photos"] = f["pictures"]["photos"][:n]
                self.make(f, name=f"P{n} OM.pptx")
                got = [sh for s in self.deck.slides for sh in s.shapes if sh.name.startswith("Frame photo")]
                self.assertEqual(len(got), n)
                self.assertEqual("photos_2" in self.order, n > 6)
                for sh in got:
                    self.assertTrue(0 <= sh.left and sh.left + sh.width <= 11 * INCH and sh.top >= .9 * INCH and sh.top + sh.height <= 7.19 * INCH)

    def test_map_labels_are_real_text(self):
        self.make(om_samples.land(PICS))
        labels = {s.text_frame.text: s for s in self.pages["area_map"].shapes if s.name.startswith("Map label")}
        self.assertEqual(set(labels), {"SUBJECT", "Sample hospital", "Interstate 35"})
        mid = labels["SUBJECT"].left + labels["SUBJECT"].width / 2
        self.assertAlmostEqual(mid / INCH, 5.72, delta=.35)


class Firms(Case):
    def test_all_five_brands_pass(self):
        for k in om_brand.FILES:
            with self.subTest(brand=k):
                f = om_samples.retail(PICS)
                f["brand"] = k
                self.make(f, name=f"{k} OM.pptx")
                b = om_brand.load(k)
                self.assertEqual(b["line"] in self.words("legal"), True)
                self.assertNotIn("{{", self.raw)

    def test_another_firm_uses_its_own_logo_and_colors(self):
        logo = Image.new("RGBA", (900, 220), (0, 0, 0, 0))
        logo.paste((20, 90, 60, 255), (60, 40, 840, 180))
        logo.save(self.dir / "logo.png")
        f = om_samples.land(PICS)
        f["brand"] = {"name": "Example Commercial", "site": "https://www.example.com", "logo": str(self.dir / "logo.png"), "color": "145A3C"}
        self.make(f)
        self.assertNotIn("Keller", self.raw)
        self.assertNotIn("kwcommercial.com/", self.raw)
        self.assertIn("145A3C", self.raw)
        head = next(s for s in self.pages["glance"].shapes if s.name == "Header logo")
        im = Image.open(io.BytesIO(head.image.blob)).convert("RGBA")
        self.assertIn((20, 90, 60, 255), {c for _, c in im.getcolors(1 << 20)})  # the logo keeps its own color
        self.assertIn((255, 255, 255, 255), {c for _, c in im.getcolors(1 << 20)})  # and sits on a white plate on the dark bar

    def test_a_color_that_is_too_light_is_refused(self):
        Image.new("RGB", (300, 100), "navy").save(self.dir / "logo.png")
        f = om_samples.land(PICS)
        f["brand"] = {"name": "Example", "site": "https://www.example.com", "logo": str(self.dir / "logo.png"), "color": "FFE066"}
        self.assertIn("too light", " ".join(self.make(f, 2).problems))


class WrongKind(unittest.TestCase):
    """A wrong kind of value never stops the tool in the middle. The answer names the fact."""

    def bad(self, f, path, value):
        node = f = copy.deepcopy(f)
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value
        with self.assertRaises(make_om.m.Bad, msg=(path, value)) as e:
            make_om.om_facts.read(f)
        return str(e.exception)

    def test_each_kind(self):
        f = om_samples.retail(PICS, "private")
        for path, values in {
                ("property",): ["text", 0], ("property", "size"): ["14,820", True, [1]], ("property", "price"): ["$4,150,000"], ("property", "headline"): [["a"]], ("property", "instead_of_price_per_unit"): ["0.74"],
                ("agents",): [{}, "text"], ("agents", 0): ["text", None], ("agents", 0, "photo"): [12.5, ["a"]], ("agents", 0, "form"): [1, [1]], ("agents", 0, "bio"): [{}], ("agents", 0, "holds_broker_license"): ["yes"],
                ("stats",): [12.5, [["2019"]], ["2019", "Year built"], [[["a"], "b"]]], ("highlights",): [12.5, "text", [["a"]]], ("leave_out",): [True], ("keep_out",): ["Harold", [["a"]]],
                ("pictures", "photos"): ["photo.jpg", [None]], ("pictures", "cover"): [["a"]], ("brand",): [["kw"], 12.5], ("rent_roll", "tenants"): [[], {}, 0, "text"], ("rent_roll", "tenants", 0, "size"): [0, "1,820"],
                ("rent_roll", "tenants", 0, "rent_a_year"): ["60,060", [1]], ("income", "lines"): ["text", [["Base rent"]], [[12.5, 100]], [["Base rent", "404,060"]]], ("income", "expenses"): [12.5, ["text"]], ("comps", "rows"): [[], None, "text"],
                ("people", "rings"): ["text", [1]], ("people", "rings", "3"): ["text", 12.5, None], ("market", "zip_population"): ["97,250", [1]], ("market", "traffic", 0): ["23,514"], ("open_questions",): ["text"], ("opportunity",): [{}]}.items():
            for v in values:
                said = self.bad(f, path, v)
                name = [k for k in path if isinstance(k, str)][-1]
                self.assertIn(name, said.lower().replace(" ", "_") if name in ("rings",) else said, (path, v))
        own = dict(f, brand={"name": "Example Realty", "site": "https://www.example.com", "logo": PICS["photo_of_agent"], "color": "145A3C"})
        for k, v in (("logo", 12.5), ("site", ["a"]), ("site", "www example"), ("name", 5), ("color", [1])):
            self.assertIn(k, self.bad(own, ("brand", k), v))

    def test_a_row_with_a_hole_in_it(self):
        f = om_samples.retail(PICS, "private")
        f["open_questions"] = [{"who": "City", "question": "Is the sign legal?", "why": "It is old."}]
        for path in (("uses", 0, "title"), ("uses", 0, "text"), ("area_labels", 0, "text"), ("open_questions", 0, "question"), ("comps", "rows", 0, "name"), ("market", "traffic", 0, "count"), ("market", "traffic", 0, "road")):
            said = self.bad(f, path, "")
            self.assertIn(path[-1], said)
            self.assertIn(path[-3], said)

    def test_apartments(self):
        f = om_samples.retail(PICS, "private")
        f["rent_roll"] = {"as_of": "2026-12-01", "source": "Owner", "units": [{"type": "1 bed", "count": 24, "size": 640, "rent_a_month": 1150, "market_rent_a_month": 1225, "occupied": 23}]}
        for k, v in (("size", "640 SF"), ("rent_a_month", "1,150"), ("market_rent_a_month", [1]), ("count", 0), ("count", "24"), ("occupied", None)):
            self.assertRegex(self.bad(f, ("rent_roll", "units", 0, k), v).lower(), k.replace("_", ".") if k != "count" else "count|0 units")

    def test_a_unit_in_other_words(self):
        for typed, unit in (("acres", "acre"), ("Acre", "acre"), ("sf", "SF"), ("sq ft", "SF"), ("units", "unit"), ("RSF", "RSF"), ("", "SF")):
            f = om_samples.retail(PICS)
            f["property"]["unit"] = typed
            self.assertEqual(make_om.om_facts.read(f)["property"]["unit"], unit)


class Finished(Case):
    """The check reads the file on disk, so it also finds a fault that a person made by hand."""

    def test_a_removed_legal_name_is_found(self):
        f = om_samples.land(PICS)
        r = self.make(f)
        for s in self.deck.slides:
            for sh in s.shapes:
                if sh.name == "Footer contact" and s._element.cSld.get("name") == "survey":
                    sh.text_frame.paragraphs[2].runs[0].text = ""
        self.deck.save(str(r.path))
        got = make_om.check_file(f, r.path)
        self.assertTrue(any("legal name" in p and "page 9" in p for p in got), got)

    def test_a_new_run_writes_over_its_own_files_only(self):
        f = om_samples.land(PICS)
        survey = f["pictures"].pop("survey")
        for _ in range(3):
            r = self.make(f, 1)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["Interstate 37 Land Open Questions.docx", "Test OM - DRAFT.pptx"])
        doc = self.dir / "Interstate 37 Land Open Questions.docx"  # now a person writes in both files
        with zipfile.ZipFile(doc, "a") as z:
            z.writestr("docProps/app.xml", "<Properties/>")
        next(s for s in self.pages["glance"].shapes if s.name == "Opportunity").text_frame.paragraphs[0].runs[0].text = "MY WORDS"
        self.deck.save(str(r.path))
        before = doc.read_bytes(), r.path.read_bytes()
        os.chmod(doc, stat.S_IREAD)  # a file that nobody can write in, as when PowerPoint has it open
        os.chmod(r.path, stat.S_IREAD)
        for _ in range(3):
            r = self.make(f, 1)
        self.assertEqual((doc.read_bytes(), (self.dir / "Test OM - DRAFT.pptx").read_bytes()), before)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["Interstate 37 Land Open Questions 2.docx", "Interstate 37 Land Open Questions.docx", "Test OM - DRAFT 2.pptx", "Test OM - DRAFT.pptx"])
        self.assertTrue(any("did not write over" in s for s in r.say), r.say)
        f["pictures"]["survey"] = survey
        r = self.make(f)
        self.assertTrue(any("Test OM - DRAFT.pptx" in s and "older" in s for s in r.say), r.say)

    def test_a_new_run_knows_its_own_file_when_a_table_has_empty_cells(self):
        for f in (om_samples.retail(PICS, "private"), om_samples.business(PICS)):
            for _ in range(2):
                r = self.make(f)
            self.assertFalse([p.name for p in self.dir.iterdir() if re.search(r" 2\.", p.name)], r.say)
            self.assertFalse(any("did not write over" in s for s in r.say), r.say)

    def test_text_that_does_not_fit_is_found(self):
        f = om_samples.land(PICS)
        f["opportunity"] = "This land is very good and it has many uses. " * 90
        r = self.make(f, 1)
        self.assertTrue(any("too long" in p and "page 2" in p for p in r.problems), r.problems)

    def test_the_command_line(self):
        facts = om_samples.land(PICS)
        (self.dir / "om.json").write_text(json.dumps(facts), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "scripts/make_om.py"), str(self.dir / "om.json"), str(self.dir / "Land OM.pptx")], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("PASS", run.stdout)
        self.assertTrue((self.dir / "Land OM.pptx").exists())
        facts["property"]["price"] = "2,100,000"
        (self.dir / "om.json").write_text(json.dumps(facts), encoding="utf-8")
        run = subprocess.run([sys.executable, str(ROOT / "scripts/make_om.py"), str(self.dir / "om.json"), str(self.dir / "Land OM.pptx")], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(run.returncode, 2)
        self.assertIn("price", run.stdout)
        self.assertNotIn("Traceback", run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
