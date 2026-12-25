"""Read the facts file (om.json) and stop on anything wrong, before a page is made."""
import json
import re
from pathlib import Path

import om_brand
import om_math as m
from om_math import Bad

ROOT = Path(__file__).resolve().parent.parent
FORMS = json.loads((ROOT / "references" / "state-forms.json").read_text(encoding="utf-8"))
TYPES = ("land", "retail", "office", "industrial", "multifamily", "storage", "hospitality", "mixed use", "special use", "business")
SEE = {"occupancy": "how full the building is", "tenant_names": "the tenant names", "rents": "the rents", "income": "the income, the expenses and the cap rate"}
PAGES = ("glance", "highlights", "uses", "photos", "aerial", "area_map", "survey", "rent_roll", "income", "comps", "people", "market", "about", "disclosure")
RING = ("population", "households", "household_size", "median_age", "median_income", "median_home_value")
KEYS = {
    "": "om_type brand property stats cover_summary opportunity reason_for_sale highlights location_highlights uses considerations pictures area_labels "
        "rent_roll income buyers_may_see comps people market agents team website office leave_out keep_out open_questions sale_may_be_public",
    "property": "name headline address city state zip county type size unit size_label price price_words zoning instead_of_price_per_unit",
    "reason_for_sale": "text owner_said_yes", "pictures": "cover location_map photos aerial area_map survey", "buyers_may_see": " ".join(SEE),
    "rent_roll": "as_of source rent_basis tenants units", "income": "period source lines expenses result_name total_name", "comps": "source rows",
    "people": "source rings", "office": "legal_name license phone",
    "market": "traffic year zip_population zip_population_note zip_growth zip_growth_label zip_growth_note daytime_population daytime_note sources",
}
LISTS = {
    "agents": "name title license phone email bio photo form holds_broker_license", "uses": "title text", "area_labels": "text x y subject",
    "open_questions": "who question why", "rent_roll.tenants": "name type size rent_a_year lease_end options vacant",
    "rent_roll.units": "type count size rent_a_month market_rent_a_month occupied", "comps.rows": "name county sold price size miles note", "market.traffic": "count road where",
}
MUST = {"uses": "title text", "area_labels": "text", "open_questions": "question", "comps.rows": "name", "market.traffic": "count road", "rent_roll.units": "type"}


def plain(v):
    return isinstance(v, (str, int, float)) and not isinstance(v, bool)


def amount(v):
    return plain(v) and not isinstance(v, str)


def text(v):
    return isinstance(v, str)


def yes_no(v):
    return isinstance(v, bool)


def pair(v):
    return isinstance(v, list) and len(v) == 2 and all(map(plain, v))


def line(v):
    return isinstance(v, list) and len(v) in (2, 3) and text(v[0]) and all(map(amount, v[1:]))


def many(test):
    return lambda v: isinstance(v, list) and all(map(test, v))


def firm(v):
    return text(v) or isinstance(v, dict) and all(map(text, v.values()))


def rings(v):
    return isinstance(v, dict) and all(isinstance(v.get(r), dict) for r in "135")


# What kind of value a fact has. A fact that is not here is a text.
KINDS = {k: (test, words) for names, test, words in (
    ("size price rent_a_year rent_a_month market_rent_a_month occupied zip_population daytime_population x y", amount, "a plain number, for example 3450000"),
    (" ".join(SEE) + " owner_said_yes sale_may_be_public subject vacant holds_broker_license", yes_no, "true or false. Write true only after a clear yes from the agent"),
    ("highlights location_highlights considerations leave_out keep_out", many(plain), "a list of texts"),
    ("photos", many(text), "a list of file names"),
    ("cover location_map aerial area_map survey photo", text, "a file name"),
    ("form", lambda v: text(v) or many(text)(v), "a file name, or a list of file names"),
    ("opportunity bio", lambda v: plain(v) or many(plain)(v), "a text, or a list of texts"),
    ("stats", many(pair), "a list of values with labels, for example [[\"2019\", \"Year built\"]]"),
    ("instead_of_price_per_unit", pair, "a value with a label, for example [\"0.74\", \"Lot acres\"]"),
    ("lines expenses", many(line), "a list of names with amounts, for example [[\"Base rent\", 404060]]"),
    ("rings", rings, "\"1\", \"3\" and \"5\", each with its own numbers"),
    ("brand", firm, "a short name such as \"kw\", or the texts about the firm (name, site, logo, color)")) for k in names.split()}
UNITS = {"sf": "SF", "sq ft": "SF", "sqft": "SF", "square feet": "SF"}


def clean(v):
    """Plain text: no line breaks, no hidden signs."""
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", str(v if v is not None else ""))).strip()


def parts(v):
    """Text in paragraphs. A list, or one text with blank lines between."""
    return [t for t in map(clean, v if isinstance(v, list) else re.split(r"\n\s*\n", str(v or ""))) if t]


def spelling(facts, bad):
    """Is each fact one that I know, and is its value of the right kind?"""
    groups = {**KEYS, **LISTS}
    for at, names in groups.items():
        node = facts
        for step in filter(None, at.split(".")):
            node = node.get(step) if isinstance(node, dict) else None
        if node is None:
            continue
        rows = node if at in LISTS else [node]
        if not isinstance(rows, list) or not all(isinstance(one, dict) for one in rows):
            bad.append(f"\"{at or 'om.json'}\" has the wrong form. Look at references/om-facts.md.")
            continue
        for k, v in (x for one in rows for x in one.items()):
            fact = f"{at}.{k}".strip(".")
            test, words = KINDS.get(k, (plain, "a text"))
            if k not in names.split():
                bad.append(f"I do not know the fact \"{k}\"{f' in {at}' if at else ''}. Check the spelling. Allowed: {names.replace(' ', ', ')}.")
            elif v is not None and fact not in groups and not test(v):
                got = json.dumps(v)
                bad.append(f"{fact} must be {words}. I got {got if len(got) < 60 else got[:57] + '...'}.")
        for k in MUST.get(at, "").split():
            if any(one.get(k) in (None, "") for one in rows):
                bad.append(f"One line of {at} has no \"{k}\". Fill it in, or take the line out.")


def read(facts, om_type=None, here="."):
    """Give back a clean copy of the facts, or raise Bad with every fault in one list."""
    bad, here = [], Path(here)
    f = json.loads(json.dumps(facts))
    spelling(f, bad)
    if bad:
        raise Bad("\n".join(dict.fromkeys(bad)))
    p = f["property"] = f.get("property") or {}
    for k in ("rent_roll", "income", "comps", "people", "market", "pictures", "buyers_may_see", "reason_for_sale", "office"):
        f[k] = f.get(k) or {}
    for k in ("stats", "highlights", "location_highlights", "uses", "considerations", "agents", "leave_out", "keep_out", "open_questions", "area_labels"):
        f[k] = f.get(k) or []

    if p.get("type") not in TYPES:
        bad.append(f"property.type must be one of: {', '.join(TYPES)}.")
    f["om_type"] = om_type or f.get("om_type") or ("private" if p.get("type") == "business" else None)
    if f["om_type"] not in ("public", "private"):
        bad.append("Is this OM public or private? Ask the agent. Then set om_type to \"public\" (anyone may read it) or \"private\" (only buyers who signed the agreement).")
    if f["om_type"] == "public" and p.get("type") == "business" and f.get("sale_may_be_public") is not True:
        bad.append("This is the sale of a business. Ask the agent first: may the staff, the customers and the public know about the sale? "
                   "Set sale_may_be_public to true only after a clear yes. If not, make a private OM.")
    f["private"] = f["om_type"] == "private"
    f["may"] = {k: f["private"] or f["buyers_may_see"].get(k) is True for k in SEE}

    for k, what in (("name", "a short property name"), ("headline", "a headline for the cover"), ("address", "the address or the place"), ("city", "the city"), ("state", "the state")):
        p[k] = clean(p.get(k))
        if not p[k]:
            bad.append(f"I need {what} (property.{k}).")
    p["state"] = p["state"].upper()
    if p["state"] and not re.fullmatch("[A-Z]{2}", p["state"]):
        bad.append("property.state must be the two-letter state, for example TX.")
    unit = clean(p.get("unit")) or ("acre" if p.get("type") == "land" else "SF")
    p["unit"] = UNITS.get(unit.lower()) or (unit if unit.isupper() else re.sub(r"s$", "", unit.lower()))
    for k in ("zip", "county", "zoning", "size_label", "price_words"):
        p[k] = clean(p.get(k))
    p["county"] = re.sub(r" county$", "", p["county"], flags=re.I)  # the page adds the word
    for k in ("size", "price"):
        if p.get(k) is not None and p[k] <= 0:
            bad.append(f"property.{k} must be above zero. Use null when it is not known.")

    o = f["office"]
    o.update({k: clean(o.get(k)) for k in ("legal_name", "license", "phone")})
    if not o["legal_name"]:
        bad.append("I need the brokerage's legal name (office.legal_name). It goes on every page. Texas and other states want it there. Ask the agent.")
    if len(re.sub(r"\D", "", o["phone"])) < 10:
        bad.append("I need the phone number of the brokerage office, with area code (office.phone).")
    if not 1 <= len(f["agents"]) <= 4:
        bad.append("The OM needs one agent, and it has room for four.")
    for i, a in enumerate(f["agents"], 1):
        for k in ("name", "title", "license", "phone", "email"):
            a[k] = clean(a.get(k))
        who = a["name"] or f"agent {i}"
        if not a["name"]:
            bad.append(f"Agent {i} has no name.")
        if len(re.sub(r"\D", "", a["phone"])) < 10:
            bad.append(f"I need the phone number of {who}, with area code.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", a["email"]):
            bad.append(f"I need the email of {who}.")
        if a["license"][:1].isdigit():
            a["license"] = "License " + a["license"]
        a["bio"] = parts(a.get("bio"))

    for name in f["leave_out"]:
        if name not in PAGES:
            bad.append(f"leave_out has \"{name}\". Allowed: {', '.join(PAGES)}.")
    files = [f["pictures"].get(k) for k in ("cover", "location_map", "aerial", "area_map", "survey")] + (f["pictures"].get("photos") or [])
    files += [a.get("photo") for a in f["agents"]] + [x for a in f["agents"] for x in (a["form"] if isinstance(a.get("form"), list) else [a.get("form")])]
    for x in filter(None, files):
        if not (here / x).is_file():
            bad.append(f"I cannot find the picture \"{x}\".")
    if len(f["pictures"].get("photos") or []) > 12:
        bad.append("The photo pages have room for 12 photos. Pick the best 12.")
    for k, most in (("stats", 4), ("highlights", 10), ("location_highlights", 6), ("uses", 3), ("considerations", 6)):
        if len(f[k]) > most:
            bad.append(f"\"{k}\" has room for {most}. I got {len(f[k])}.")

    try:
        f["brand"] = om_brand.load(f.get("brand"), here)
    except Bad as e:
        bad.append(str(e))
    for k, job in (("rent_roll", lambda d: m.rent_roll(d, p.get("size"), p["unit"])), ("income", lambda d: m.income(d, None if p.get("type") == "business" else p.get("price"))),
                   ("comps", lambda d: m.comps(d.get("rows") or []))):
        if f[k]:
            try:
                f[k]["math"] = job(f[k])
            except Bad as e:
                bad.append(str(e))
    if len(f["comps"].get("rows") or []) > 8:
        bad.append("The comps page has room for 8 sales. Keep the 8 that are most like this property. Put the best one first.")
    if f["people"]:
        for r in "135":
            ring = (f["people"].get("rings") or {}).get(r, {})
            for k in RING:
                if k in ring and ring[k] is None and k not in RING[:2]:
                    continue  # the Census does not know it, for example where nobody lives. The page shows "-".
                try:
                    m.number(ring.get(k), f"The {r}-mile ring: {k}")
                except Bad as e:
                    bad.append(str(e))
    if len(f["market"].get("traffic") or []) > 3:
        bad.append("The market page has room for 3 traffic counts.")
    for k, what in (("rent_roll", "the rent roll"), ("income", "the income"), ("comps", "the comps"), ("people", "the numbers about people")):
        if f[k] and not clean(f[k].get("source")):
            bad.append(f"Say where {what} came from ({k}.source). It is printed under the table.")
    if f["market"] and not clean(f["market"].get("sources")):
        bad.append("Say where the market numbers came from (market.sources).")
    for k, fact in (("rent_roll", "source"), ("rent_roll", "rent_basis"), ("income", "source"), ("comps", "source"), ("people", "source"), ("market", "sources")):
        if f[k]:
            f[k][fact] = clean(f[k].get(fact)).rstrip(". ")  # the page adds the full stop
    if bad:
        raise Bad("\n".join(dict.fromkeys(bad)))
    return f
