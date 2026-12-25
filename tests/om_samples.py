"""Three made-up listings for the OM tests. No real person, firm, address or number."""
import copy
from pathlib import Path

from PIL import Image, ImageDraw


def picture(path, size, color, words=""):
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    w, h = size
    d.polygon([(0, h * .62), (w * .3, h * .45), (w * .62, h * .58), (w, h * .42), (w, h), (0, h)], fill=tuple(int(c * .72) for c in color))
    d.rectangle([w * .34, h * .4, w * .72, h * .7], fill=(238, 234, 226), outline=(90, 90, 90), width=3)
    for i in range(6):
        d.rectangle([w * (.36 + i * .06), h * .52, w * (.4 + i * .06), h * .68], fill=(96, 125, 150))
    if words:
        d.text((w * .04, h * .05), words, fill=(255, 255, 255))
    im.save(path, quality=88)
    return str(path)


def pictures(folder):
    """Make one set of pictures in `folder` and return their paths."""
    f = Path(folder)
    shades = [(118, 148, 176), (132, 156, 128), (170, 146, 118), (120, 134, 160), (150, 160, 140), (166, 132, 128)]
    out = {"cover": picture(f / "cover.jpg", (1200, 650), shades[0]), "location_map": picture(f / "location.png", (650, 450), (186, 200, 178)),
           "photos": [picture(f / f"photo{i}.jpg", (800, 550) if i % 3 else (550, 800), shades[i % 6]) for i in range(1, 13)],
           "aerial": picture(f / "aerial.jpg", (1100, 650), (112, 136, 104)), "area_map": picture(f / "area.jpg", (1100, 650), (138, 150, 120)),
           "survey": picture(f / "survey.png", (850, 550), (228, 228, 224))}
    out["photo_of_agent"] = picture(f / "head.jpg", (450, 550), (150, 150, 160))
    form = Image.new("RGB", (850, 1100), "white")
    ImageDraw.Draw(form).text((60, 60), "MADE-UP DISCLOSURE FORM", fill="black")
    form.save(f / "form.png")
    out["form"] = str(f / "form.png")
    return out


AGENTS = [
    {"name": "Alexandria Montgomery-Hernandez", "title": "Commercial Advisor", "license": "TX 0712345", "phone": "830-555-0142",
     "email": "alexandria.montgomery@realty.example.com", "bio": "I help owners and buyers of commercial property in the Texas Hill Country.\n\n"
     "My work covers land, shopping centers and small industrial buildings. I walk each property before I list it.\n\nMy clients get a call from me each week, also when the news is bad."},
    {"name": "Jonathan Richardson", "title": "Commercial Advisor", "license": "TX 0754321", "phone": "830-555-0177", "email": "jonathan.richardson@realty.example.com",
     "bio": "I grew up here and I know the roads, the schools and the soil."},
    {"name": "Priya Venkataraghavan", "title": "Senior Commercial Advisor", "license": "TX 0798765", "phone": "830-555-0190", "email": "priya.venkataraghavan@realty.example.com", "bio": "I work with tenants and investors."},
    {"name": "Bartholomew Featherstone", "title": "Commercial Advisor", "license": "TX 0765432", "phone": "830-555-0118", "email": "bartholomew.featherstone@realty.example.com", "bio": "I sell land."},
]
OFFICE = {"legal_name": "Example Hill Country Realty Partners, LLC", "license": "9001234", "phone": "830-555-0100"}
RING = {"population": 9120, "households": 3410, "household_size": 2.67, "median_age": 36.8, "median_income": 78400, "median_home_value": 312000}


def people():
    return {"source": "U.S. Census Bureau, 2020 Census and American Community Survey 2020-2024",
            "rings": {"1": dict(RING), "3": dict(RING, population=52300, households=19600), "5": dict(RING, population=118900, households=44100)}}


def market():
    return {"traffic": [{"count": 23514, "road": "FM 306", "where": "at the site"}, {"count": 98200, "road": "Interstate 35", "where": "1.2 miles west"},
                        {"count": 11870, "road": "Hunter Road", "where": "0.6 miles south"}],
            "year": 2026, "zip_population": 97250, "zip_population_note": "ZIP code 78130", "zip_growth": "18.4%", "zip_growth_label": "Growth since 2020",
            "zip_growth_note": "from 82,100", "daytime_population": 88400, "sources": "TxDOT 2025 counts; trade area report, December 2026"}


def comps(unit="SF"):
    k = 1 if unit == "SF" else 1 / 1000
    return {"source": "Agent's comp file, December 2026", "rows": [
        {"name": "Sample Creek Plaza", "county": "Comal", "sold": "May 2026", "price": 3950000, "size": 13400 * k, "miles": 1.2, "note": "Sold May 2026, 1.2 miles away, same age"},
        {"name": "Sample Oak Center", "county": "Comal", "sold": "Jan 2026", "price": 5200000, "size": 19800 * k, "miles": 3.4},
        {"name": "Sample Road Shops", "county": "Comal", "sold": "Sep 2025", "price": 2875000, "size": 11200 * k, "miles": 4.1},
        {"name": "Sample Loop Retail", "county": "Comal", "sold": "Jun 2025", "price": 6400000, "size": 24100 * k, "miles": 5.0}]}


def base(p, agents=1):
    who = [dict(a, photo=p["photo_of_agent"], form=p["form"]) for a in copy.deepcopy(AGENTS[:agents])]
    return {"brand": "kw", "agents": who, "office": dict(OFFICE), "team": "Example Industrial Group", "website": "exampleindustrialgroup.com",
            "pictures": {k: p[k] for k in ("cover", "location_map", "photos", "aerial", "area_map", "survey")},
            "area_labels": [{"text": "SUBJECT", "x": 52, "y": 52, "subject": True}, {"text": "Sample hospital", "x": 24, "y": 30}, {"text": "Interstate 35", "x": 78, "y": 74}],
            "people": people(), "market": market()}


def land(p):
    return dict(base(p), om_type="public", property={
        "name": "Interstate 37 Land", "headline": "111.65 Acres on Interstate 37 in San Antonio, TX", "address": "Interstate 37 at Example Road", "city": "San Antonio",
        "state": "TX", "zip": "78221", "county": "Bexar", "type": "land", "size": 111.65, "unit": "acre", "price": 2100000, "zoning": "OCL (no city zoning)"},
        stats=[["2,140 ft", "Interstate 37 frontage"], ["City water", "Utilities at the road"], ["98,200", "Vehicles a day"], ["40 years", "Same family ownership"]],
        cover_summary="A large tract with long frontage on Interstate 37, ten minutes south of downtown San Antonio. City water is at the road. The tract suits a warehouse, a truck yard or a new neighborhood.",
        opportunity="The tract has 2,140 feet of frontage on Interstate 37 and a second entrance on Example Road. City water is at the road. The land is flat and open. A buyer can use it as one site or cut it into smaller lots.",
        highlights=["111.65 acres by survey", "2,140 feet on Interstate 37", "City water at the road", "No city zoning"], location_highlights=["10 minutes to downtown", "8 miles to the airport"],
        uses=[{"title": "Warehouse park", "text": "Long frontage and quick access to the interstate."}, {"title": "Truck yard", "text": "Flat, open land with no city zoning."}, {"title": "New homes", "text": "City water is at the road."}],
        considerations=["Part of the tract is in the 100-year floodplain. The survey shows 9.2 acres.", "There is no city sewer. A buyer must plan a septic system or a line."], comps=comps("acre"))


def retail(p, om_type="public"):
    return dict(base(p, 2), om_type=om_type, buyers_may_see={"occupancy": True}, property={
        "name": "Example Crossing", "headline": "14,820 SF Shopping Center on FM 306 in New Braunfels, TX", "address": "1234 Example Parkway", "city": "New Braunfels", "state": "TX",
        "zip": "78130", "county": "Comal", "type": "retail", "size": 14820, "unit": "SF", "price": 4150000, "zoning": "C-1B General Business"},
        stats=[["2019", "Year built"], ["93.3%", "Leased"], ["1.62 acres", "Land"], ["72", "Parking spaces"]],
        cover_summary="A shopping center from 2019 on a busy road in New Braunfels. Six tenants, one open space, and room to raise rents as leases end.",
        opportunity="Example Crossing is a 14,820 SF shopping center from 2019. It sits on FM 306, where 23,514 vehicles pass each day. A new hospital opened next door, and its staff use the shops at lunch and after work.\n\n"
                    "Six tenants rent space today: food, fitness, health and services. People need these shops in person, so online stores do not replace them. The leases end in different years. The income does not stop all at once.\n\n"
                    "The building needs little work. The roof and the air conditioning are from 2019. One space of 1,000 SF is open. A buyer can rent it out or use it for a business of their own.",
        highlights=["Built in 2019", "93.3% leased", "Leases end in different years", "72 parking spaces"], location_highlights=["1.2 miles to Interstate 35", "Next to a new hospital"],
        uses=[{"title": "Steady income", "text": "Six tenants pay rent today."}, {"title": "Owner-user", "text": "The open space is ready for the buyer's own business."}, {"title": "Room to grow", "text": "Rents are under new leases nearby."}],
        considerations=["One lease ends in 2027.", "The open space needs a tenant."], comps=comps(),
        rent_roll={"as_of": "2026-12-01", "source": "Owner's rent roll, December 1, 2026", "rent_basis": "NNN (tenants also pay taxes, insurance and upkeep)", "tenants": [
            {"name": "Example Oak Coffee", "type": "Cafe", "size": 1820, "rent_a_year": 60060, "lease_end": "2029-05-31", "options": "2 x 5 years"},
            {"name": "Sample Fitness", "type": "Gym", "size": 4000, "rent_a_year": 92000, "lease_end": "2031-08-31", "options": "1 x 5 years"},
            {"name": "Example Dental Studio", "type": "Dentist", "size": 2600, "rent_a_year": 80600, "lease_end": "2030-02-28", "options": "2 x 5 years"},
            {"name": "Sample Nail Bar", "type": "Beauty", "size": 1400, "rent_a_year": 43400, "lease_end": "2027-10-31"},
            {"name": "Sample Paws & Co Vet", "type": "Vet", "size": 2500, "rent_a_year": 76250, "lease_end": "2032-01-31", "options": "2 x 5 years"},
            {"name": "Sample Taco House", "type": "Restaurant", "size": 1500, "rent_a_year": 51750, "lease_end": "2028-12-31"},
            {"vacant": True, "size": 1000}]},
        income={"period": "12 months to November 30, 2026", "source": "Owner's income statement", "lines": [
            ["Base rent", 404060, 436060], ["Expenses paid back by tenants", 118400, 126100], ["Empty space", -9100, -6200]],
            "expenses": [["Property taxes", 71200, 73300], ["Insurance", 18900, 19500], ["Repairs and upkeep", 21400, 22000], ["Management", 15600, 16700]]})


def business(p):
    f = dict(base(p), property={
        "name": "Example River Kitchen", "headline": "Riverside Restaurant with Real Estate", "address": "88 Example River Road", "city": "New Braunfels", "state": "TX", "zip": "78130",
        "county": "Comal", "type": "business", "size": 5200, "unit": "SF", "price": 2450000, "zoning": "C-1"},
        stats=[["1998", "Year built"], ["146", "Seats"], ["1.1 acres", "Land"], ["48", "Parking spaces"]],
        cover_summary="A busy restaurant with its own building and river view. The sale includes the land, the building, the kitchen and the brand.",
        opportunity="The sale includes the land, the building, the kitchen and the brand. The present manager wants to stay. The patio seats 60 guests over the river.",
        highlights=["River view patio", "Full kitchen stays"], location_highlights=["Five minutes to downtown"],
        uses=[{"title": "Run it as it is", "text": "The manager wants to stay."}, {"title": "New idea", "text": "The kitchen fits most menus."}, {"title": "Real estate", "text": "River land is hard to find."}],
        considerations=["The liquor license does not move to a new owner by itself."], comps=comps(), keep_out=["Harold Quimby", "Quimby Holdings"],
        income={"period": "Year 2025", "source": "Owner's tax return", "result_name": "Seller's yearly profit (SDE)", "lines": [["Food sales", 1620000], ["Drink sales", 540000]],
                "expenses": [["Food and drinks bought", 640000], ["Staff", 720000], ["Other running costs", 410000]]})
    return f
