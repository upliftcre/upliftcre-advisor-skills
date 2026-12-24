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
         "next_step": "Call me.", "rests_on": ["Facts from the owner"], "range_note": "The deals are close in size.", "lease_type": "NNN" if deal == "lease" else None}
    d.update(k)
    return d


class Deck(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.out = self.dir / "bov.pptx"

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

    def plan(self, state, deal, **k):
        a = md.argparse.Namespace(state=state, deal=deal, use="listing", broker="Sample Realty LLC", agent="Dana Reyes",
                                  broker_checked=None, title=None, statement_file=None)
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
                    done += 1
        self.assertGreater(done, 12)

    def test_unknown_state_makes_no_file(self):
        self.assertEqual(self.make("Tennessee")[0], 3)
        self.assertEqual(self.make(use="other")[0], 3)
        self.assertFalse(self.out.exists())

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
