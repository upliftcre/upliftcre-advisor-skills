"""The people within 1, 3 and 5 miles of a property. The numbers come from the U.S. Census Bureau. They are free, and no account is needed.

  python census_rings.py "1234 Main Street, New Braunfels, TX 78130"
  python census_rings.py --lat 29.70300 --lon -98.12450

It prints the "people" part of om.json. Exit code: 0 good, 2 it cannot use this place, 3 it cannot reach the Census website.

How it counts: a Census block is the smallest area with a count (2020). A block is in a ring when its middle is in the ring.
Each ring then takes the same share of its tract's newest survey numbers. Miles are straight lines.
"""
import argparse
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
TIGER = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Census2020/MapServer/"
BLOCKS, TRACTS = TIGER + "10/query", TIGER + "6/query"
ACS = "https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services/"
SURVEY, SIZES = ACS + "ACS_Population_and_Housing_Basics_View_Boundaries/FeatureServer", ACS + "ACS_Household_Size_Boundaries/FeatureServer"
PEOPLE, HOMES, OWNERS, AGE, INCOME, VALUE, SIZE = "B01001_001E", "B25003_001E", "B25003_002E", "B01002_001E", "B19049_001E", "B25077_001E", "B25010_001E"
ELSE = "Ask the agent for a demographics report for 1, 3 and 5 miles, or leave the page out."
CLOSED = ("I cannot reach the Census website from here. The agent can open it. In Claude: Settings > Capabilities, then Manage next to Allowed websites. "
          "Add geocoding.geo.census.gov, tigerweb.geo.census.gov and services.arcgis.com, and ask again in a new chat. "
          "(On a Team or Enterprise plan, the admin does this. The Free plan cannot do it.) Or: ")


class Stop(Exception):
    """The place or the answer cannot be used."""


def get(url, **q):
    """One answer of the website. It tries twice."""
    url = f"{url}?{urllib.parse.urlencode({'f': 'json', **q})}"
    for last in (False, True):
        try:
            with urllib.request.urlopen(url, timeout=40) as r:
                d = json.load(r)
            if "error" not in d or last:
                return d
        except (OSError, ValueError):
            if last:
                raise
        time.sleep(2)


def near(url, lat, lon, fields):
    """All rows that touch a circle of a little more than 5 miles."""
    rows = []
    while True:
        d = get(url, geometry=f"{lon},{lat}", geometryType="esriGeometryPoint", inSR=4326, distance=8200, units="esriSRUnit_Meter", spatialRel="esriSpatialRelIntersects",
                outFields="GEOID," + ",".join(fields), returnGeometry="false", orderByFields="GEOID", resultOffset=len(rows))
        rows += [r["attributes"] for r in d["features"]]
        if not d["features"] or not d.get("exceededTransferLimit"):
            return rows


def years(url):
    """The five years that a survey table covers, for the source line."""
    got = [f"{a}-{b}" for a, b in re.findall(r"(20\d\d)\D{1,3}(20\d\d)", json.dumps(get(url))) if int(b) - int(a) == 4]
    return max(got, default="5-year estimates")


def miles(lat, lon, lat2, lon2):
    a, b = math.radians(lat), math.radians(lat2)
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(lon2 - lon) / 2) ** 2
    return 3958.76 * 2 * math.asin(math.sqrt(h))


def key(geoid):
    """Connecticut has new county numbers in the survey. Its tract numbers are the same."""
    return "09" + geoid[5:11] if geoid.startswith("09") else geoid[:11]


def rings(lat, lon):
    if not (17 <= lat <= 72 and -180 <= lon <= -64):
        raise Stop("This place is not in the United States. The latitude is a number from 17 to 72. The longitude is a number from -180 to -64, with a minus.")
    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(near, url, lat, lon, fields) for url, fields in (
            (BLOCKS, ("POP100", "CENTLAT", "CENTLON")), (TRACTS, ("POP100",)), (SURVEY + "/2/query", (PEOPLE, HOMES, OWNERS, AGE, INCOME, VALUE)), (SIZES + "/2/query", (SIZE,)))]
        new, old = (j.result() for j in [pool.submit(years, SURVEY + "/2"), pool.submit(years, SIZES)])
        blocks, tracts, survey, sizes = (j.result() for j in jobs)
    whole, rows = {key(r["GEOID"]): r["POP100"] for r in tracts}, {}
    for r in survey + sizes:
        rows.setdefault(key(r["GEOID"]), {}).update(r)
    out = {}
    for ring in (1, 3, 5):
        inside = {}
        for b in blocks:
            if b["POP100"] and miles(lat, lon, float(b["CENTLAT"]), float(b["CENTLON"])) <= ring:
                inside[key(b["GEOID"])] = inside.get(key(b["GEOID"]), 0) + b["POP100"]
        known = {t: n / whole[t] for t, n in inside.items() if whole.get(t) and PEOPLE in rows.get(t, {})}
        if sum(n for t, n in inside.items() if t not in known) > .05 * sum(inside.values()):
            raise Stop("The two Census tables do not match for this place. " + ELSE)

        def total(field):
            return sum(share * (rows[t].get(field) or 0) for t, share in known.items())

        def middle(field, weight, digits=None):
            """The average of the tracts. A tract with more people (or homes) counts more. A minus number means: not known."""
            got = [(share * (rows[t].get(weight) or 0), rows[t][field]) for t, share in known.items() if (rows[t].get(field) or 0) > 0]
            parts = sum(w for w, _ in got)
            return round(sum(w * v for w, v in got) / parts, digits) if parts else None
        out[str(ring)] = {"population": round(total(PEOPLE)), "households": round(total(HOMES)), "household_size": middle(SIZE, HOMES, 2), "median_age": middle(AGE, PEOPLE, 1),
                          "median_income": middle(INCOME, HOMES), "median_home_value": middle(VALUE, OWNERS)}
    if not out["5"]["population"]:
        raise Stop("The Census counts nobody within 5 miles of this place. Check the place on a map.")
    return {"source": f"U.S. Census Bureau, 2020 Census and American Community Survey {new}" + (f" (household size {old})" if old != new else ""), "rings": out}


def main(argv=None):
    p = argparse.ArgumentParser(description="The people within 1, 3 and 5 miles of a property.")
    p.add_argument("address", nargs="?")
    p.add_argument("--lat", type=float)
    p.add_argument("--lon", type=float)
    a = p.parse_args(argv)
    try:
        if a.lat is None or a.lon is None:
            if not a.address:
                p.error("give an address, or --lat and --lon")
            hit = get(GEOCODER, address=a.address, benchmark="Public_AR_Current", format="json")["result"]["addressMatches"]
            if not hit:
                raise Stop("The Census does not know this address. Find the property on a map, and use its --lat and --lon.")
            a.lat, a.lon = hit[0]["coordinates"]["y"], hit[0]["coordinates"]["x"]
            print(f"I found {hit[0]['matchedAddress']} at {a.lat:.5f}, {a.lon:.5f}. Make sure that this is the property.", file=sys.stderr)
        d = rings(a.lat, a.lon)
    except Stop as e:
        print(f"STOP  {e}")
        return 2
    except OSError:
        print("STOP  " + CLOSED + ELSE)
        return 3
    except (KeyError, TypeError, ValueError):
        print(f"STOP  The Census website gave an answer that I cannot read. {ELSE}")
        return 3
    print(json.dumps(d, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
