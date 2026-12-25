"""Open a finished OM and look for faults. It reads the file on disk, so it also finds what a person changed by hand."""
import re

from pptx import Presentation

import om_fit
import om_math as m

INCH = 914400
REASONS = (r"\bretir(?:e|es|ed|ing)\b|\b(?:owner|seller)'?s?'? retirement|\bdivorc|\bestate sale|\bprobate|\bdeceased\b|\bpassed away|\bdeath of|\bmotivated\b|\bdistress"
           r"|\bforeclos|\bbankrupt|\b(?:must|needs?|has|have|forced|wants?) to sell\b|\bmust sell\b|\bforces? the sale|\bhealth (?:reasons|issues|problems)|\billness"
           r"|\breasons? for (?:the )?(?:sale|selling)|\bwhy (?:the )?(?:owner|seller)|\b(?:owner|seller)s? (?:is|are) (?:moving|relocating|selling)|\bpartnership (?:dispute|split)|\btax lien")
INCOME = r"\bcap(?:italization)? rate|\bNOI\b|\bnet operating income|\bpro[ -]?forma\b"
ONLY_PRIVATE = "A forecast goes only in the private OM."
FULL = r"\d+(?:\.\d+)? ?% (?:leased|occupied|full|vacant)|\boccupancy\b|\b(?:fully|100 ?%) (?:leased|occupied)|\bvacan(?:t|cy)\b"


def paragraphs(slide):
    """Every paragraph on a page, with the shape it is in."""
    for sh in slide.shapes:
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                yield sh, p
        elif getattr(sh, "has_table", False) and sh.has_table:
            for row in sh.table.rows:
                for c in row.cells:
                    for p in c.text_frame.paragraphs:
                        yield sh, p


def raw(prs):
    """All text inside the file, seen or hidden: pages, notes, links, names and picture descriptions."""
    out = []
    for part in prs.part.package.iter_parts():
        name = str(part.partname)
        if name.endswith(".xml") and "/media/" not in name:
            out.append(part.blob.decode("utf-8", "replace"))
        out += [r.target_ref for r in part.rels.values() if r.is_external]
    return "\n".join(out)


def numbers(node):
    """Every number inside some facts, rounded the way a page shows it."""
    if isinstance(node, (dict, list)):
        return set().union(*map(numbers, node.values() if isinstance(node, dict) else node))
    return {round(node)} if isinstance(node, (int, float)) and not isinstance(node, bool) else set()


def secrets(f):
    """(pattern, what it is) for everything that a public OM must not say."""
    may, out, ahead = f["may"], [], [r[2] for k in ("lines", "expenses") for r in f["income"].get(k) or [] if len(r) > 2]
    math = f["income"].get("math", {})
    now = {"lines": [r[1] for k in ("lines", "expenses") for r in f["income"].get(k) or []], "sums": [v for k, v in math.items() if k in ("total_income", "total_expenses", "net")]}
    # a number that the OM shows anyway, for example a traffic count, is no secret
    shown = numbers([f["property"], f["market"], f["people"], f["comps"], f["rent_roll"] if may["rents"] else [], now if may["income"] else []])
    tenants = f["rent_roll"].get("tenants") or []
    if not may["tenant_names"]:
        for t in tenants:
            name = " ".join(str(t.get("name") or "").split())
            if len(name) > 2 and name.lower() != str(t.get("type") or "").lower():
                out.append((r"(?<!\w)" + re.escape(name).replace(r"\ ", r"\s+") + r"(?!\w)", f"names a tenant ({name})", "tenant_names"))

    def amounts(rows, what, key):
        for v in rows:
            if isinstance(v, (int, float)) and abs(v) >= 1000 and round(v) not in shown:
                out.append((r"(?<![\d,.])" + re.escape(f"{abs(v):,.0f}") + r"(?![\d,]|\.\d)", f"shows {what} ({m.money(v)})", key))
    if not may["rents"]:
        amounts([t.get("rent_a_year") for t in tenants] + [u.get("rent_a_month") for u in f["rent_roll"].get("units") or []] + [f["rent_roll"].get("math", {}).get("rent")], "a rent", "rents")
    if not may["income"]:
        amounts(now["lines"] + now["sums"], "income or an expense", "income")
    amounts(ahead + [v for k, v in math.items() if k.startswith("pro_forma")], "a forecast", None)
    return out


def check(source, f):
    """source: a path or an open file. f: the facts from om_facts.read(). Gives back a list of faults."""
    prs, bad = Presentation(source), []
    inside = raw(prs)
    if "{{" in inside:
        bad.append("Some empty fields are left: " + ", ".join(sorted(set(re.findall(r"\{\{\w*\}?\}?", inside)))[:6]) + ".")
    office = f["office"]
    say = {"tenant_names": "the tenant names", "rents": "the rents", "income": "the income", "occupancy": "how full the building is"}
    found = {}
    for n, s in enumerate(prs.slides, 1):
        rows = [(sh, p, "".join(r.text for r in p.runs)) for sh, p in paragraphs(s)]
        text = "\n".join(t for _, _, t in rows)
        flat = re.sub(r"\s+", " ", text)

        # the brokerage: on every page, and as big as the agent
        def size(words, inside_of=None):
            return max((r.font.size.pt for sh, p, t in rows if any(w and w in t for w in words) and (not inside_of or sh.name == inside_of) for r in p.runs if r.font.size and r.text.strip()), default=0)
        foot = "\n".join(t for sh, _, t in rows if sh.name == "Footer contact")
        if office["legal_name"] not in foot:
            bad.append(f"The brokerage's legal name is not at the bottom of page {n}.")
        elif office["phone"] not in foot:
            bad.append(f"The office phone is not at the bottom of page {n}.")
        else:
            agent = max(size([a["name"] for a in f["agents"]], x) for x in ("Footer contact", "Agent card"))
            broker = max(size([office["legal_name"]], x) for x in ("Footer contact", "Agent card"))
            if broker < agent or size([office["legal_name"]], "Footer contact") < agent / 2:
                bad.append(f"The brokerage's legal name is smaller than the agent's name on page {n}.")

        # words that need a yes
        yes = f["reason_for_sale"].get("owner_said_yes") is True
        hit = None if yes else re.search(REASONS, flat, re.I)
        if hit:
            bad.append(f"Page {n} may tell the reason for the sale (\"{hit[0]}\"). Take it out, or ask the owner first and set reason_for_sale.")
        for w in f["keep_out"]:
            if str(w).strip() and re.search(r"(?<!\w)" + re.escape(str(w).strip()) + r"(?!\w)", flat, re.I):
                bad.append(f"Page {n} shows \"{w}\". The agent said to keep this out.")
                found[w] = 1
        if not f["private"]:
            for pat, what, key in secrets(f):
                if re.search(pat, flat, re.I):
                    bad.append(f"This OM is public, but page {n} {what}. " + (f"Nobody said yes to show {say[key]}." if key else ONLY_PRIVATE))
                    found[pat] = 1
            hit = re.search(r"\bpro[ -]?forma\b", flat, re.I)
            if hit and f["may"]["income"]:
                bad.append(f"This OM is public, but page {n} speaks of a forecast (\"{hit[0]}\"). {ONLY_PRIVATE}")
            for pat, key in ((INCOME, "income"), (FULL, "occupancy")):
                hit = None if f["may"][key] or not (f["rent_roll"] or f["income"]) else re.search(pat, flat, re.I)
                if hit:
                    bad.append(f"This OM is public, but page {n} says \"{hit[0]}\". Nobody said yes to show {say[key]}.")
            if "confidential" in flat.lower():
                bad.append(f"This OM is public, but page {n} says it is confidential.")

        # does everything fit
        for sh in s.shapes:
            if sh.left < -2 or sh.top < -2 or sh.left + sh.width > prs.slide_width + 9 or sh.top + sh.height > prs.slide_height + 9:
                bad.append(f"\"{sh.name}\" goes over the edge of page {n}.")
            if sh.has_text_frame and sh.text_frame.text.strip() and not om_fit.fits(sh):
                bad.append(f"The text in \"{sh.name}\" on page {n} is too long for its place. Make it shorter.")
            if getattr(sh, "has_table", False) and sh.has_table:
                end = sh.top / om_fit.PT + sum(om_fit.table_need(sh.table))
                under = min([x.top for x in s.shapes if x.name == "Source"] or [7.1 * INCH]) / om_fit.PT
                if end > under + 2:
                    bad.append(f"The table on page {n} is too long. Use fewer lines or shorter names.")

    if f["private"] and "CONFIDENTIAL" not in "\n".join(p.text for _, p in paragraphs(prs.slides[0])):
        bad.append("This OM is private, but the cover does not say CONFIDENTIAL.")
    # the same search in the hidden parts of the file
    for w in f["keep_out"]:
        if w not in found and str(w).strip() and re.search(r"(?<!\w)" + re.escape(str(w).strip()) + r"(?!\w)", inside, re.I):
            bad.append(f"The file holds \"{w}\" in a place that you do not see. The agent said to keep this out.")
    if not f["private"]:
        for pat, what, key in secrets(f):
            if pat not in found and re.search(pat, inside, re.I):
                bad.append(f"This OM is public, but the file {what} in a place that you do not see.")

    if f["property"]["state"] == "TX":
        for a in f["agents"]:
            if re.search(r"\bbroker\b", a["title"], re.I) and a.get("holds_broker_license") is not True:
                bad.append(f"{a['name']} has the title \"{a['title']}\". In Texas only a person with a broker license may be called a broker. "
                           "Use \"Commercial Advisor\", or set holds_broker_license to true if it is so.")
    return list(dict.fromkeys(bad))
