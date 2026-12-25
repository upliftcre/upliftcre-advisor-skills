"""Run: python tests/test_census_rings.py   (needs nothing extra, uses no internet)
The Census script, with a small made-up world in place of the Census website."""
import contextlib
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "cre-offering-memorandum"
sys.path.insert(0, str(ROOT / "scripts"))
import census_rings as c  # noqa: E402

MILE = 1 / 69.1  # about one mile, in degrees north
A, B = "48091000100", "48091000200"


def block(tract, n, people, miles):
    return {"GEOID": f"{tract}{n:04}", "POP100": people, "CENTLAT": f"+{30 + miles * MILE:.7f}", "CENTLON": "-098.0000000"}


class World:
    """Answers like the Census website does. Tract A is near, tract B is far. B has people in a college dorm."""

    def __init__(self):
        self.blocks = [block(A, 1, 400, .5), block(A, 2, 600, 2), block(B, 1, 500, 4), block(B, 2, 1500, 5.05)]
        self.tracts = [{"GEOID": A, "POP100": 1000}, {"GEOID": B, "POP100": 2000}]
        self.survey = [{"GEOID": A, "B01001_001E": 1100, "B25003_001E": 440, "B25003_002E": 220, "B01002_001E": 30.0, "B19049_001E": 50000, "B25077_001E": 200000},
                       {"GEOID": B, "B01001_001E": 2200, "B25003_001E": 1100, "B25003_002E": 440, "B01002_001E": 40.0, "B19049_001E": None, "B25077_001E": 300000}]
        self.sizes = [{"GEOID": A, "B25010_001E": 2.5}, {"GEOID": B, "B25010_001E": 1.5}]
        self.page = 1000

    def __call__(self, url, **q):
        if url == c.GEOCODER:
            hit = [{"matchedAddress": "1 EXAMPLE RD", "coordinates": {"x": -98.0, "y": 30.0}}] if "Example" in q["address"] else []
            return {"result": {"addressMatches": hit}}
        rows = {c.BLOCKS: self.blocks, c.TRACTS: self.tracts, c.SURVEY + "/2/query": self.survey, c.SIZES + "/2/query": self.sizes}.get(url)
        if rows is None:
            return {"text": "sorted 2001-2099"} | {"indexes": "ACS_2020_2024_TRACT"} if url == c.SURVEY + "/2" else {"copyrightText": "ACS 2018-2022 5-year estimates"}
        at = q["resultOffset"]
        return {"features": [{"attributes": r} for r in rows[at:at + self.page]], "exceededTransferLimit": at + self.page < len(rows)}


class Rings(unittest.TestCase):
    def setUp(self):
        self.real, c.get = c.get, World()
        self.addCleanup(setattr, c, "get", self.real)

    def test_each_ring_gets_its_share_of_each_tract(self):
        r = c.rings(30.0, -98.0)
        self.assertEqual(r["rings"]["1"], {"population": 440, "households": 176, "household_size": 2.5, "median_age": 30.0, "median_income": 50000, "median_home_value": 200000})
        self.assertEqual(r["rings"]["3"]["population"], 1100)
        # 5 miles: all of A and a quarter of B. People 1100 + 550, homes 440 + 275, owners 220 + 110.
        self.assertEqual(r["rings"]["5"], {"population": 1650, "households": 715, "household_size": 2.12, "median_age": 33.3, "median_income": 50000, "median_home_value": 233333})
        self.assertEqual(r["source"], "U.S. Census Bureau, 2020 Census and American Community Survey 2020-2024 (household size 2018-2022)")

    def test_all_pages_of_a_long_answer_are_read(self):
        c.get.page = 1
        self.assertEqual(c.rings(30.0, -98.0)["rings"]["5"]["population"], 1650)

    def test_an_empty_ring_is_zero_and_not_a_crash(self):
        c.get.blocks = c.get.blocks[1:]
        r = c.rings(30.0, -98.0)["rings"]["1"]
        self.assertEqual((r["population"], r["households"]), (0, 0))
        self.assertIsNone(r["median_age"])

    def test_hidden_survey_numbers_are_left_out(self):
        c.get.survey[0]["B01002_001E"] = -666666666
        self.assertEqual(c.rings(30.0, -98.0)["rings"]["5"]["median_age"], 40.0)

    def test_connecticut_has_new_county_numbers_in_the_survey(self):
        for rows, county in ((c.get.blocks, "09003"), (c.get.tracts, "09003"), (c.get.survey, "09110"), (c.get.sizes, "09110")):
            for r in rows:
                r["GEOID"] = county + r["GEOID"][5:]
        self.assertEqual(c.rings(30.0, -98.0)["rings"]["5"]["population"], 1650)

    def test_when_the_survey_has_no_row_for_many_people_it_stops(self):
        c.get.survey.pop(0)
        with self.assertRaises(c.Stop) as e:
            c.rings(30.0, -98.0)
        self.assertIn("do not match", str(e.exception))

    def test_a_place_with_no_people_at_all_is_a_wrong_place(self):
        c.get.blocks = []
        with self.assertRaises(c.Stop) as e:
            c.rings(30.0, -98.0)
        self.assertIn("nobody", str(e.exception))

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = c.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_the_command_line(self):
        code, out, err = self.run_main("1 Example Rd, New Braunfels, TX")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["rings"]["1"]["population"], 440)
        self.assertIn("1 EXAMPLE RD", err)
        self.assertEqual(self.run_main("--lat", "30", "--lon", "-98")[0], 0)

    def test_an_address_that_is_not_found(self):
        code, out, _ = self.run_main("Interstate 37 at nowhere")
        self.assertEqual(code, 2)
        self.assertIn("--lat", out)

    def test_latitude_and_longitude_the_wrong_way_round(self):
        code, out, _ = self.run_main("--lat", "-98", "--lon", "30")
        self.assertEqual(code, 2)
        self.assertIn("minus", out)

    def test_no_internet_is_said_in_plain_words(self):
        def closed(url, **q):
            raise urllib.error.URLError("blocked")
        c.get = closed
        code, out, _ = self.run_main("--lat", "30", "--lon", "-98")
        self.assertEqual(code, 3)
        self.assertIn("cannot reach the Census website", out)
        for url in (c.GEOCODER, c.BLOCKS, c.SURVEY, c.SIZES):
            self.assertIn(url.split("/")[2], out)  # the agent must know which websites to allow
        self.assertNotIn("Traceback", out)

    def test_a_new_kind_of_answer_is_said_in_plain_words(self):
        c.get = lambda url, **q: {"new": "form"}
        code, out, _ = self.run_main("--lat", "30", "--lon", "-98")
        self.assertEqual(code, 3)
        self.assertIn("cannot read", out)


if __name__ == "__main__":
    unittest.main()
