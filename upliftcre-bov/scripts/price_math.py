#!/usr/bin/env python3
"""Do the math for a price opinion. Usage: python price_math.py facts.json

It shows evidence only. The agent picks the range. It never fills in a missing number.
Exit codes: 0 = done, 2 = a fact is wrong or missing.
"""
import datetime
import json
import statistics
import sys
from pathlib import Path


class Bad(Exception):
    pass


def num(d, key, where, need=False):
    v = d.get(key)
    if v is None and not need:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        raise Bad(f"{where}: \"{key}\" must be a number above zero, with no $ or commas.")
    return v


def money(v):
    return f"${v:,.0f}" if v >= 1000 or v == int(v) else f"${v:,.2f}"


def run(f, today=None):
    today = today or datetime.date.today()
    deal, unit = f.get("deal"), str(f.get("unit") or "unit")
    if deal not in ("sale", "lease"):
        raise Bad('"deal" must be "sale" or "lease".')
    size = num(f, "size", "The property", True)
    warn, out, rows, points = [], {}, [], []

    comps = f.get("comps") or []
    for i, c in enumerate(comps, 1):
        name = str(c.get("name") or f"Comp {i}")
        csize = num(c, "size", name, deal == "sale")
        per = num(c, "price", name, True) / csize if deal == "sale" else num(c, "rent", name, True)
        points.append(per)
        rows.append({"name": name, "date": c.get("date"), f"per_{unit}": round(per, 2)})
        try:
            when = datetime.date.fromisoformat(str(c.get("date")))
        except ValueError:
            warn.append(f"{name} has no closing date, or it is not written like 2026-08-14.")
            continue
        if when > today:
            warn.append(f"{name} has a date in the future. Check it.")
        elif (today - when).days > 365:
            warn.append(f"{name} closed more than 12 months ago.")
        if csize and not 0.5 <= csize / size <= 2:
            warn.append(f"{name} is less than half, or more than twice, the size of this property.")
    if deal == "lease" and comps:
        kinds = {str(c.get("lease_type") or "").strip().lower() for c in comps + [f]}
        if "" in kinds:
            warn.append("Some leases have no lease type, such as NNN or gross. Ask, because the rents may not match.")
        elif len(kinds) > 1:
            warn.append("The lease types are not all the same. These rents do not compare as they are.")
    if len(comps) < 3:
        warn.append(f"There are only {len(comps)} comps. Three or more is better, and some states need three.")
    evidence = []
    if points:
        lo, mid, hi = min(points), statistics.median(points), max(points)
        out["comps"] = {"rows": rows, "low": round(lo, 2), "middle": round(mid, 2), "high": round(hi, 2)}
        what = "a sale price" if deal == "sale" else "a rent for the year"
        out["comps"]["points_to"] = (f"{money(lo)} to {money(hi)} per {unit}. For this property's size ({size:,} {unit}), that is "
                                     f"{what} of {money(lo * size)} to {money(hi * size)}.")
        evidence += [lo * size, hi * size] if deal == "sale" else [lo, hi]
        if hi > lo * 1.5:
            warn.append("The comps are far apart. The highest is more than 1.5 times the lowest.")

    if f.get("income"):
        if deal == "lease":
            raise Bad("Income is for a sale only. Leave it out for a lease.")
        inc = sum(num(f["income"], k, "Income", True) for k in f["income"])
        exp = sum(num(f["expenses"], k, "Expenses", True) for k in f.get("expenses") or {})
        noi = inc - exp
        out["income"] = {"income": inc, "expenses": exp, "income_after_expenses": noi}
        if not f.get("expenses"):
            warn.append("There are no expenses. The income figure is too high until you add them.")
        if noi <= 0:
            warn.append("Expenses are as high as the income, so income cannot show a price.")
        else:
            a, b = num(f, "cap_rate_low", "Cap rate"), num(f, "cap_rate_high", "Cap rate")
            if a and b:
                if a > b or a < 1 or b > 25:
                    raise Bad("Cap rates are percents, such as 7.25. The low one goes first.")
                evidence += [noi / b * 100, noi / a * 100]
                out["income"]["points_to"] = (f"{money(noi)} a year at a {a:g}% to {b:g}% cap rate is "
                                              f"{money(noi / b * 100)} to {money(noi / a * 100)}.")
            else:
                warn.append("There is no cap rate range from the agent, so income does not show a price yet.")

    lo, hi, ask = (num(f, k, "The agent's range") for k in ("agent_low", "agent_high", "agent_asking"))
    if (lo is None) != (hi is None):
        raise Bad("The agent's range needs a low and a high.")
    if lo:
        if lo > hi:
            raise Bad("The low end of the agent's range is above the high end.")
        wide = (hi - lo) / lo * 100
        out["agent_range"] = {"text": f"{money(lo)} to {money(hi)}", "asking": money(ask) if ask else None,
                              "high_is_above_low_by_percent": round(wide, 1)}
        if deal == "sale":
            out["agent_range"][f"per_{unit}"] = f"{money(lo / size)} to {money(hi / size)}"
        else:
            out["agent_range"]["rent_for_the_year"] = f"{money(lo * size)} to {money(hi * size)}"
        if wide > 10:
            warn.append(f"The high end is {wide:.0f}% above the low end. Ask the agent why, "
                        "and put the reason in the file. Some states need one above 10%.")
        if evidence and (lo < min(evidence) or hi > max(evidence)):
            warn.append(f"The agent's range goes outside the evidence ({money(min(evidence))} to "
                        f"{money(max(evidence))}). Ask for the reason and put it in the file.")
        if ask and evidence and ask > max(evidence):
            warn.append(f"The asking price is above all the evidence ({money(max(evidence))} at the top). Tell the agent.")
        elif ask and ask > hi:
            warn.append("The asking price is above the agent's own range. Ask if that is what they want.")
        if ask and ask < lo:
            warn.append("The asking price is below the range. Check it.")
    else:
        out["agent_range"] = None
        warn.append("The agent has not picked a range yet. Ask for it before the file is made.")
    out["warnings"] = warn
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        facts = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
        print(json.dumps(run(facts), indent=2, ensure_ascii=False))
    except IndexError:
        print(__doc__)
        return 2
    except (Bad, OSError, json.JSONDecodeError) as e:
        print(f"STOP: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
