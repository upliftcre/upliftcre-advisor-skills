"""Run: python tests/test_make_deck.py   (needs python-pptx, takes a few seconds)"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "upliftcre-bov"
sys.path.insert(0, str(ROOT / "scripts"))
import make_deck as md  # noqa: E402
import price_math as pm  # noqa: E402
import state_words as sw  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Inches  # noqa: E402

STATES = [v["name"] for v in json.loads(sw.RULES.read_text(encoding="utf-8"))["states"].values()]
LOGO = ROOT / "assets" / "logos" / "svn-light.png"


def facts(state="Texas", deal="sale", **k):
    c = {"date": "2026-08-14", "size": 17500, "why": "Close in size"}
    money = {"price": 2100000} if deal == "sale" else {"rent": 20, "lease_type": "NNN"}
    d = {"state": state, "deal": deal, "use": "listing", "broker": "Sample Realty LLC", "agent": "Dana Reyes",
         "owner": "Pat Lowe", "address": "1200 Main St", "date": "December 24, 2026", "phone": "512-555-0142",
         "size": 18600, "unit": "SF", "comps": [dict(c, name=f"{i} Mill St", **money) for i in (1, 2, 3)],
         "agent_low": 2100000 if deal == "sale" else 19, "agent_high": 2300000 if deal == "sale" else 20,
         "agent_asking": 2300000 if deal == "sale" else 20, "reasons": ["Three deals point here."],
         "property": [["Type", "Warehouse"]], "plan": [{"when": "This week", "what": "Put up a listing page"}],
         "next_step": "Call me.", "rests_on": ["Facts from the owner"], "range_note": "The deals are close in size.", "lease_type": "NNN" if deal == "lease" else None,
         "broker_phone": "212-555-0100", "license_type": "Licensed Real Estate Salesperson", "license_number": "01234567", "fee": False}
    d.update(k)
    return d


class Deck(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.out = self.dir / "Price Opinion.pptx"

    def make(self, *a, **k):
        d = facts(*a, **k)
        rc, say = md.build(d, self.out, self.dir)
        return rc, "\n".join(say)

    def words(self):
        def of(sh):
            if sh.has_text_frame:
                return sh.text_frame.text
            return "\n".join(c.text for r in sh.table.rows for c in r.cells) if sh.has_table else ""
        return ["\n".join(of(sh) for sh in s.shapes) for s in Presentation(str(self.out)).slides]

    def plan(self, state, deal):
        a = md.argparse.Namespace(state=state, deal=deal, use="listing", broker="Sample Realty LLC", agent="Dana Reyes",
                                  broker_checked=None, title=None, statement_file=None, fee="yes", broker_phone="212-555-0100",
                                  license_type="Licensed Real Estate Salesperson", license_number="01234567")
        return sw.plan(a)

    def test_every_state_sale_and_lease(self):
        done = 0
        for state in STATES:
            for deal in ("sale", "lease"):
                rc, want = self.plan(state, deal)
                with self.subTest(state=state, deal=deal):
                    if rc:
                        self.assertEqual(self.make(state, deal)[0], 3)
                        continue
                    parts = {p: "Text for this part." for p in want["must_include"] + want["must_include_if_a_fee_is_charged"]}
                    rc, say = self.make(state, deal, fee=True, state_parts=parts)
                    self.assertEqual(rc, 0, say)
                    page1 = self.words()[0]
                    self.assertIn(want["statement"], page1)
                    self.assertIn(want["title"], page1)
                    self.assertIn(want["byline"], page1)
                    done += 1
        self.assertGreater(done, 12)

    def test_unknown_state_makes_no_file(self):
        self.assertEqual(self.make("Tennessee")[0], 3)
        self.assertEqual(self.make(use="other")[0], 3)
        self.assertFalse(self.out.exists())

    def test_new_facts_reach_the_file(self):
        """Each of these inputs must get from bov.json to the words and to the check."""
        page = "Submitted by Sample Realty LLC"
        for state, key, mark in (("California", "license_number", "license number"), ("New York", "license_type", "license type"),
                                 ("New York", "broker_phone", "brokerage phone"), ("Pennsylvania", "broker_phone", "brokerage phone")):
            with self.subTest(state=state, key=key):
                rc, say = self.make(state)
                self.assertEqual(rc, 0, say)
                self.assertIn(page, self.words()[0])
                rc, say = self.make(state, **{key: None})
                self.assertEqual(rc, 1)
                self.assertIn(mark, say)
        rc, say = self.make("North Carolina", fee=None)
        self.assertEqual(rc, 1)
        self.assertIn("charging a fee", say)
        with self.assertRaises(pm.Bad):
            self.make("North Carolina", fee="yes")

    def test_texas_lease_needs_the_brokers_choice(self):
        tx = json.loads(sw.RULES.read_text(encoding="utf-8"))["states"]["TX"]["statement"]
        self.assertEqual(self.make("Texas", "lease", broker_checked="Pat Boss")[0], 3)
        self.assertFalse(self.out.exists())
        for choice, shown in (("plain-line", False), ("state-statement", True)):
            rc, say = self.make("Texas", "lease", broker_checked="Pat Boss", broker_chose=choice)
            self.assertEqual(rc, 0, say)
            self.assertEqual(tx in self.words()[0], shown)
        with self.assertRaises(pm.Bad):
            self.make("Texas", "lease", broker_checked="Pat Boss", broker_chose="you pick")

    def test_no_ownership_line_only_after_the_agent_said_so(self):
        want = self.plan("Illinois", "sale")[1]
        own = want["interest_line"]
        parts = {p: "Text for this part." for p in want["must_include"] if p != own["part"]}
        rc, say = self.make("Illinois", state_parts=parts)
        self.assertEqual(rc, 1)
        self.assertNotIn("no ownership interest", "\n".join(self.words()))
        rc, say = self.make("Illinois", state_parts=parts, no_ownership_interest=True)
        self.assertEqual(rc, 0, say)
        self.assertIn(own["print_if_no"], "\n".join(self.words()))
        rc, say = self.make("Illinois", state_parts={**parts, own["part"]: "Dana Reyes owns 10%."})
        self.assertIn("owns 10%", "\n".join(self.words()))

    def test_a_full_north_carolina_list_gets_a_second_page(self):
        want = self.plan("North Carolina", "sale")[1]
        words = "Text that the agent gave for this part, about two lines long, to fill the page as a real one does. "
        parts = {p: words for p in want["must_include_if_a_fee_is_charged"]}
        rc, say = self.make("North Carolina", fee=True, state_parts=parts)
        self.assertEqual(rc, 0, say)
        self.assertEqual(sum("About this opinion" in w for w in self.words()), 2)
        rc, say = self.make("North Carolina", fee=True, state_parts={**parts, "Local market conditions": words * 40})
        self.assertEqual(rc, 1)
        self.assertIn("Local market conditions", say)

    def test_pennsylvania_phones_are_the_same_size(self):
        self.make("Pennsylvania", bio="I sell buildings.", next_step="Call Dana at 512-555-0142.")
        for i, s in enumerate(Presentation(str(self.out)).slides, 1):
            sizes = {k: [r.font.size.pt for sh in s.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs if k in r.text]
                     for k in ("512-555-0142", "Dana Reyes", "Sample Realty LLC, 212-555-0100")}
            if i > 1:
                self.assertTrue(sizes["Sample Realty LLC, 212-555-0100"], i)
            for k in ("512-555-0142", "Dana Reyes"):
                self.assertLessEqual(max(sizes[k], default=0), 13, (i, k))
            if "Why work with us" in self.words()[i - 1]:
                self.assertEqual(max(sizes["Sample Realty LLC, 212-555-0100"]), max(sizes["Dana Reyes"]))
        cover = [r.font.size.pt for sh in Presentation(str(self.out)).slides[0].shapes if sh.has_text_frame
                 for p in sh.text_frame.paragraphs for r in p.runs if "212-555-0100" in r.text]
        self.assertEqual(cover, [13])

    def test_texas_says_to_send_the_form(self):
        self.assertIn("Information About Brokerage Services", self.make()[1])

    def test_words_from_the_broker_stay_whole(self):
        for n, fits in ((5, True), (15, True), (60, False)):
            words = "This is the exact text that our managing broker gave to us. " * n
            (self.dir / "words.txt").write_text(words.strip(), encoding="utf-8")
            for photo in ({}, {"cover": str(LOGO)}):
                with self.subTest(n=n, photo=bool(photo)):
                    rc, say = self.make("Tennessee", broker_checked="Pat Boss", title="Broker Price Opinion",
                                        statement_file="words.txt", photos=photo, brand="nai")
                    self.assertEqual(rc, 0 if fits else 1, say)
                    self.assertIn(words.strip(), self.words()[0])
                    self.assertIn("Broker Price Opinion", self.words()[0])
                    self.assertNotIn("shorter", say)
                    self.assertEqual("Never cut" in say, not fits)

    def test_words_that_an_agent_puts_beside_the_slides_are_read(self):
        """A line on the layout or the master shows on every slide. The other places go out with the file."""
        rc, say = self.make()
        self.assertEqual(rc, 0, say)
        want, changed, bad = self.plan("Texas", "sale")[1], self.dir / "Price Opinion 2.pptx", "Broker Opinion of Value"

        def box_on(prs, shapes):
            box = prs.slides[1].shapes.add_textbox(Inches(4), Inches(.1), Inches(4), Inches(.4))
            box.text_frame.text = bad
            shapes._spTree.append(box._element)  # this moves it from the slide

        def hidden(prs):
            slide = prs.slides.add_slide(prs.slides[1].slide_layout)
            slide._element.set("show", "0")
            return slide

        def chart(prs):
            return next(sh.chart for s in prs.slides for sh in s.shapes if sh.has_chart)
        for place, edit in (("slide layout", lambda p: box_on(p, p.slides[1].slide_layout.shapes)),
                            ("slide master", lambda p: box_on(p, p.slide_master.shapes)),
                            ("speaker notes", lambda p: setattr(p.slides[1].notes_slide.notes_text_frame, "text", bad)),
                            ("speaker notes", lambda p: setattr(hidden(p).notes_slide.notes_text_frame, "text", bad)),
                            ("a hidden slide", lambda p: box_on(p, hidden(p).shapes)),
                            ("a chart", lambda p: setattr(chart(p).chart_title.text_frame, "text", bad)),
                            ("the file's Title property", lambda p: setattr(p.core_properties, "title", bad)),
                            ("a layout that no slide uses", lambda p: box_on(p, p.slide_layouts[0].shapes))):
            with self.subTest(place=place):
                prs = Presentation(str(self.out))
                edit(prs)
                prs.save(str(changed))
                says = sw.check(want, changed, "sale")
                self.assertEqual([place in x for x in says], [] if "no slide" in place else [True], says)

    def test_no_range_makes_no_file(self):
        with self.assertRaises(pm.Bad):
            self.make(agent_low=None, agent_high=None)
        self.assertFalse(self.out.exists())

    def test_missing_facts_get_marks(self):
        for key, mark in (("owner", "owner's name"), ("address", "address"), ("phone", "agent's phone"), ("plan", "step"),
                          ("next_step", "next step"), ("range_note", "why this range"), ("property", "property facts"),
                          ("agent_asking", "asking price"), ("rests_on", "did not check")):
            with self.subTest(key=key):
                rc, say = self.make(**{key: None})
                self.assertEqual(rc, 1)
                self.assertIn(mark, say)

    def test_long_words_are_caught(self):
        rc, say = self.make(reasons=["This reason goes on and on about the market. " * 30])
        self.assertEqual(rc, 1)
        self.assertIn("too long", say)

    def test_brands_and_own_logo(self):
        for b in ("kw", "exp", "cbc", "svn", "nai"):
            self.assertEqual(self.make(brand=b)[0], 0, b)
        self.assertEqual(self.make(logo=str(LOGO), color="#1D5EFF")[0], 0)
        for bad in ({"brand": "acme"}, {"color": "blue"}, {"dark_color": "FFFFFF"}):
            with self.assertRaises(pm.Bad):
                self.make(**bad)

    def test_photos(self):
        p = str(LOGO)
        rc, say = self.make(photos={"cover": p, "property": p, "map": p, "headshot": p}, bio="I sell buildings.", helps=["A new roof"])
        self.assertEqual(rc, 0, say)

    def test_units_and_many_comps(self):
        one = {"date": "2026-08-14", "price": 4000000, "size": 40, "why": "Close in size"}
        rc, say = self.make(size=42, unit="apartment", agent_low=4100000, agent_high=4300000, agent_asking=4300000,
                            comps=[dict(one, name=f"{i} Oak") for i in range(1, 16)])
        self.assertEqual(rc, 0, say)
        text = "\n".join(self.words())
        self.assertIn("15 Oak", text)
        self.assertIn("per apartment", text)

    def test_nothing_hangs_off_the_page(self):
        self.make(uses=[{"use": "Keep it", "who": "A local business", "needs": "Check with the city"}] * 3, bio="I sell buildings.",
                  deals=[{"deal": "9 Depot Ln", "side": "Seller", "closed": "May 2026"}], income={"rent": 210000},
                  expenses={"taxes": 30000}, cap_rate_low=7, cap_rate_high=8)
        for i, s in enumerate(Presentation(str(self.out)).slides, 1):
            for sh in s.shapes:
                self.assertLessEqual(sh.left + sh.width, Inches(11.01), (i, sh.name))
                self.assertLessEqual(sh.top + sh.height, Inches(8.51), (i, sh.name))

    def test_command_line(self):
        f = self.dir / "bov.json"
        f.write_text(json.dumps(facts()), encoding="utf-8")
        run = [sys.executable, str(ROOT / "scripts" / "make_deck.py"), str(f), str(self.out)]
        r = subprocess.run(run, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual((r.returncode, "PASS" in r.stdout), (0, True), r.stdout + r.stderr)
        f.write_text("{", encoding="utf-8")
        r = subprocess.run(run, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual((r.returncode, r.stderr), (2, ""))


if __name__ == "__main__":
    unittest.main()
