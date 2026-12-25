"""The math for an offering memorandum. Code does it, so the same number is on every page."""
import datetime
import re

RENT, NOT_RENT = r"\brent(s|al|als)?\b", r"percent|parking|storage|vacan|free|loss|late"
NOT_OPERATING = r"mortgage|loan|interest|principal|debt|deprecia|amorti|income tax|capital|cap ?ex"


class Bad(Exception):
    """A fact is wrong or missing."""


def number(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise Bad(f"{what} must be a plain number, for example 3450000. I got {v!r}.")
    return v


def money(v, cents=None):
    if cents is None:
        cents = abs(v) < 1000 and round(v, 2) != round(v)
    return ("-" if v < 0 else "") + "$" + (f"{abs(v):,.2f}" if cents else f"{abs(v):,.0f}")


def count(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else f"{v:,}"


def unit_word(unit, size=2):
    return unit if unit.isupper() or size == 1 else unit + "s"


def size_words(size, unit):
    return f"{count(size)} {unit_word(unit, size)}"


def percent(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") + "%"


def comps(rows):
    out = []
    if not rows:
        raise Bad("The comps need at least one sale (comps.rows). With no sale, leave out comps.")
    for c in rows:
        what = f"The comp \"{c.get('name') or '?'}\""
        price, size = number(c.get("price"), what + ": price"), number(c.get("size"), what + ": size")
        if price <= 0 or size <= 0:
            raise Bad(what + " needs a price and a size above zero. Leave the comp out if one is not known.")
        out.append(dict(c, ppu=price / size))
    return {"rows": out, "average": sum(r["ppu"] for r in out) / len(out) if out else None}


def date(v, what):
    try:
        return datetime.date.fromisoformat(str(v))
    except ValueError:
        raise Bad(f"{what} must be a date such as 2026-12-31. I got {v!r}.") from None


def rent_roll(d, size=None, unit="SF"):
    """Tenants (shops, offices, warehouses) or unit types (apartments, storage, homes).

    `warnings` must be cleared before the OM is ready. `notes` can be right as they are. `rent` is None when one rent is not known."""
    warnings, notes, day = [], [], date(d.get("as_of"), "The rent roll date")
    if d.get("units"):
        for u in d["units"]:
            what = f"\"{u.get('type') or 'a unit type'}\" in rent_roll.units"
            if not 0 <= number(u.get("occupied"), f"{what}: occupied") <= number(u.get("count"), f"{what}: count"):
                raise Bad(f"{what} has {count(u['count'])} units, but {count(u['occupied'])} are occupied. One of the two is wrong.")
        total, full = sum(u["count"] for u in d["units"]), sum(u["occupied"] for u in d["units"])
        if not total:
            raise Bad("There are no units in rent_roll.units: each count is 0.")
        if size and unit not in ("SF", "acre") and size != total:
            notes.append(f"The rent roll has {count(total)} units, but the property has {count(size)}. Ask which one is right.")
        paid = [u for u in d["units"] if u["occupied"]]
        no_rent = [f"a \"{u.get('type')}\" unit" for u in paid if u.get("rent_a_month") is None]
        month = None if no_rent else sum(u["rent_a_month"] * u["occupied"] for u in paid)
        return {"total": total, "leased": full, "occupancy": full / total * 100, "warnings": warnings, "notes": notes, "no_rent": no_rent,
                "average_rent": month / full if month and full else None, "rent": None if month is None else month * 12}
    rows = d.get("tenants") or []
    if not rows:
        raise Bad("The rent roll needs at least one tenant (rent_roll.tenants) or one unit type (rent_roll.units). With nobody in the building, leave out rent_roll.")
    for t in rows:
        what = f"The size of {t.get('name') or t.get('type') or 'a vacant space'}"
        if number(t.get("size"), what) <= 0:
            raise Bad(what + " (rent_roll.tenants) must be above zero.")
    let = [t for t in rows if not t.get("vacant")]
    leased, total = sum(t["size"] for t in let), sum(t["size"] for t in rows)
    building = size if unit == "SF" else None
    if building and leased > building * 1.01:
        raise Bad(f"The tenants rent {count(leased)} SF, but the building has {count(building)} SF. One of the two is wrong.")
    if building and abs(total - building) > building * .01:
        notes.append(f"The rent roll adds up to {count(total)} SF, but the building has {count(building)} SF. Ask which one is right. Both can be right when nobody rents the hallways.")
    left = 0
    for t in let:
        end = str(t.get("lease_end") or "")
        if not end or end.lower().startswith("month"):
            continue
        end = date(end, f"The lease end of {t.get('name') or t.get('type')}")
        if end < day:
            warnings.append(f"The lease of {t.get('name') or t.get('type')} ended on {end}, before the rent roll date. Ask about it.")
        left += t["size"] * max((end - day).days, 0) / 365.25
    known = [t for t in let if t.get("lease_end")]
    no_rent = [t.get("name") or t.get("type") or "each tenant" for t in let if t.get("rent_a_year") is None]
    return {"total": building or total, "leased": leased, "occupancy": leased / (building or total) * 100 if total else 0,
            "rent": None if no_rent else sum(t["rent_a_year"] for t in let), "warnings": warnings, "notes": notes, "no_rent": no_rent,
            "years_left": left / leased if leased and len(known) == len(let) else None}


def income(d, price=None):
    """Income and expenses, a year. A line is [name, amount] or [name, amount, pro forma amount]."""
    warnings = []
    lines, costs = d.get("lines") or [], d.get("expenses") or []
    if not lines:
        raise Bad("The income page needs at least one income line.")
    wide = {len(r) for r in lines + costs}
    if wide not in ({2}, {3}):
        raise Bad("Give the pro forma amount for every income and expense line, or for none.")
    for r in lines + costs:
        for v in r[1:]:
            number(v, f"The amount of \"{r[0]}\"")
    for r in costs:
        if min(r[1:]) < 0:
            raise Bad(f"Write the expense \"{r[0]}\" as a plus number. The page takes it away from the income.")
        if re.search(NOT_OPERATING, r[0], re.I):
            warnings.append(f"\"{r[0]}\" is not an operating expense. It must not lower the net operating income. Take it out, or ask the agent.")
    out = {"warnings": warnings}
    for i, name in ((1, ""), (2, "pro_forma_")):
        if i < max(wide):
            a, b = sum(r[i] for r in lines), sum(r[i] for r in costs)
            out.update({name + "total_income": a, name + "total_expenses": b, name + "net": a - b})
    out["cap_rate"] = out["net"] / price * 100 if price else None
    return out


def rent_twice(roll, d):
    """The rent is in the rent roll and in the income. A buyer sees at once when the two differ."""
    rows = [r for r in d.get("lines") or [] if re.search(RENT, r[0], re.I) and not re.search(NOT_RENT, r[0], re.I)]
    a, b = roll.get("rent"), sum(r[1] for r in rows)
    if a and b and abs(a - b) > a * .05:
        return f"The rent roll adds up to {money(a, False)} a year, but \"{rows[0][0]}\" on the income page is {money(b, False)}. Ask why. A buyer will ask too."
