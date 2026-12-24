#!/usr/bin/env python3
"""State title and legal words for a price opinion (BOV). No installs needed.

  get    print the title, the statement and the rules for one state, as JSON
  check  read the finished .pptx or .docx and prove the words are in it

Exit codes: 0 = go, 1 = check failed, 2 = bad input, 3 = STOP, the agent must ask their broker.
The legal words come only from ../references/state-rules.json, or from a file the agent's
broker supplied. This script is the only thing that may supply them.
"""
import argparse
import datetime
import json
import posixpath
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

RULES = Path(__file__).resolve().parent.parent / "references" / "state-rules.json"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
EMU = 914400
PAPER_WIDTH_IN = 10.0  # room for text on letter paper, turned sideways
STALE_DAYS = 365


def find_state(rules, text):
    t = re.sub(r"[^a-z ]", "", text.strip().lower())
    for code, row in rules["states"].items():
        if t in (code.lower(), row["name"].lower()):
            return code, row
    return None, None


def plan(a, today=None):
    """Return (exit_code, dict)."""
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    code, row = find_state(rules, a.state)
    stops, warnings = [], []
    own_title, own_statement = getattr(a, "title", None), None
    if getattr(a, "statement_file", None):
        own_statement = Path(a.statement_file).read_text(encoding="utf-8-sig").strip()
        if not own_statement:
            stops.append("The statement file is empty.")
    checked = (getattr(a, "broker_checked", None) or "").strip()
    if (own_title or own_statement) and not checked:
        stops.append("Own words need --broker-checked with the name of the person who checked them.")

    if not a.broker.strip() or not a.agent.strip():
        stops.append("The brokerage name or the agent name is missing. Ask the agent. Do not guess.")
    if a.use != "listing":
        stops.append("This skill makes a price opinion for a listing pitch only. A bank, court, tax, "
                     "estate or divorce use has other rules. The agent must ask their broker.")
    if row is None and not checked:
        stops.append(f"There is no checked rule for \"{a.state.strip()}\". The agent must ask their broker "
                     "3 things: may I give this, what title must it have, and what exact statement must it have?")
    if row and a.deal == "lease" and row["lease"] == "ask_broker" and not checked:
        stops.append(f"{row['name']}: {row['lease_why']} The agent must ask their broker what to print.")

    if row:
        warnings += row["warnings"]
        if not row["confirmed"]:
            warnings.append("NOT FULLY CONFIRMED. " + row["not_confirmed_why"] + " Ask your broker.")
        age = ((today or datetime.date.today()) - datetime.date.fromisoformat(row["read_on"])).days
        if age > STALE_DAYS:
            warnings.append(f"This rule was last read on {row['read_on']}. Ask your broker if it changed.")

    fixed = row and row["statement"] and a.deal in row["statement_for"]
    if own_statement and fixed and (a.deal == "sale" or row["lease"] == "ok"):
        stops.append(f"{row['name']} has a fixed statement. Other words cannot replace it.")
    if fixed and not own_statement and "licensed real estate broker" in row["statement"]:
        warnings.insert(0, "ASK FIRST: the statement says that a licensed real estate broker made this. Is the "
                           f"agent licensed as a broker in {row['name']}? If not, stop. Their managing broker must answer.")
    statement = own_statement or (row["statement"] if fixed else rules["_our_line"][a.deal])
    out = {
        "go": not stops,
        "state": row["name"] if row else a.state.strip(),
        "stop_reasons": stops,
        "warnings": warnings,
    }
    if stops:  # no legal words on a stop, so nobody can use them by mistake
        return 3, out
    out.update({
        "title": own_title or (row or {}).get("title") or rules["_default_title"],
        "statement": statement,
        "statement_comes_from": (f"words supplied and checked by {checked}" if own_statement else
                                 row["source"] if fixed else "UpliftCRE general line, not a legal text"),
        "statement_rule": "Print it word for word.",
        "statement_place": "Page 1, under the title, in one text block",
        "min_font_pt": rules["_min_font_pt"],
        "min_font_pt_on_a_wide_slide": 16,
        "price_label": "Expected sale price range" if a.deal == "sale" else "Expected rent range",
        "byline": f"Submitted by {a.broker.strip()}. Prepared by {a.agent.strip()}.",
        "must_include": (row or {}).get("must_include", []),
        "must_include_if_a_fee_is_charged": (row or {}).get("must_include_if_fee", []),
        "do_not_use_these_words": (row or {}).get("avoid", []) + ["appraisal", "appraised"],
        "rule_read_on": (row or {}).get("read_on"),
        "source": (row or {}).get("urls", []),
        "broker_check": checked or None,
    })
    return 0, out


def norm(t):
    for a, b in (("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'"), ("\u00a0", " ")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def read_pptx(path):
    """Return (paragraphs, factor). A paragraph is (page, text, smallest size in points or None)."""
    paras = []
    with zipfile.ZipFile(path) as z:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))}
        width = int(pres.find(f"{P}sldSz").get("cx")) / EMU
        page = 0
        for sid in pres.iter(f"{P}sldId"):
            target = rels[sid.get(f"{R}id")]
            name = target.lstrip("/") if target.startswith("/") else posixpath.normpath("ppt/" + target)
            root = ET.fromstring(z.read(name))
            if root.get("show") in ("0", "false"):
                continue
            page += 1
            hidden = {id(p) for sp in root.iter()
                      if any(c.get("hidden") in ("1", "true") for c in sp.findall(f"./*/{P}cNvPr"))
                      for p in sp.iter(f"{A}p")}
            for body in root.iter():
                if body.tag not in (f"{P}txBody", f"{A}txBody"):
                    continue
                fit = body.find(f"{A}bodyPr/{A}normAutofit")
                scale = 1.0
                if fit is not None and fit.get("fontScale"):
                    raw = fit.get("fontScale")
                    scale = float(raw[:-1]) / 100 if raw.endswith("%") else int(raw) / 100000
                for p in body.findall(f"{A}p"):
                    if id(p) in hidden:
                        continue
                    text, sizes = "", []
                    for run in p:
                        if run.tag == f"{A}br":
                            text += " "
                        t = run.find(f"{A}t")
                        if t is None or not t.text:
                            continue
                        text += t.text
                        rpr = run.find(f"{A}rPr")
                        sz = rpr.get("sz") if rpr is not None else None
                        sizes.append(int(sz) / 100 * scale if sz else None)
                    if text.strip():
                        paras.append((page, norm(text), None if None in sizes or not sizes else min(sizes)))
    return paras, max(1.0, width / PAPER_WIDTH_IN)


def read_docx(path):
    paras, page = [], 1
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    for p in root.iter(f"{W}p"):
        before = p.find(f"{W}pPr/{W}pageBreakBefore")
        if before is not None and before.get(f"{W}val") not in ("0", "false"):
            page += 1
        text, sizes = "", []
        for run in p.iter(f"{W}r"):
            for br in run:
                if br.tag == f"{W}lastRenderedPageBreak" or (br.tag == f"{W}br" and br.get(f"{W}type") == "page"):
                    page += 1
            if run.find(f"{W}rPr/{W}vanish") is not None:
                continue
            t = "".join(x.text or "" if x.tag == f"{W}t" else " " for x in run if x.tag in (f"{W}t", f"{W}tab", f"{W}br"))
            if not t:
                continue
            text += t
            sz = run.find(f"{W}rPr/{W}sz")
            sizes.append(int(sz.get(f"{W}val")) / 2 if sz is not None else None)
        if text.strip():
            paras.append((page, norm(text), None if None in sizes or not sizes else min(sizes)))
    return paras, 1.0


def check(want, path, deal, facts=()):
    """Return a list of problems. An empty list is a pass. facts: (what it is, text that must be there)."""
    ext = Path(path).suffix.lower()
    if ext not in (".pptx", ".docx"):
        return ["Give me the .pptx or .docx file. Check it first, then make the PDF from it."]
    paras, factor = (read_pptx if ext == ".pptx" else read_docx)(path)
    bad = []
    first = [p for p in paras if p[0] == 1]
    statement, title = norm(want["statement"]), norm(want["title"])
    need = round(want["min_font_pt"] * factor, 1)

    if not any(title.lower() in t.lower() for _, t, _ in first):
        bad.append(f"Page 1 does not show the title \"{title}\".")
    hits = [p for p in first if statement in p[1]]
    if not hits:
        bad.append("Page 1 does not have the full statement, word for word, in one text block.")
    elif not any(s is not None and s + 0.01 >= need for _, _, s in hits):
        s = hits[0][2]
        bad.append(f"The statement is {s:g} point. It must be {need:g} or larger." if s else
                   f"I cannot see the size of the statement. Set {need:g} point or larger on the text itself.")
    everything = " ".join(t for _, t, _ in paras)
    if norm(want["byline"]) not in everything:
        bad.append(f"This line is missing: \"{want['byline']}\"")
    label = want["price_label"]
    if label.lower() not in everything.lower():
        bad.append(f"The price must have the label \"{label}\".")

    for what, text in facts:
        if not text.strip() or norm(text).lower() not in everything.lower():
            bad.append(f"{what} is not in the file: \"{text}\"")

    rest = re.sub(re.escape(title), " ", everything.replace(statement, " "), flags=re.I)
    rest = re.sub(r"\bnot an appraisal\b|\bappraisal district\b", " ", rest, flags=re.I)
    for word in want["do_not_use_these_words"]:
        m = re.search(rf"\b{word}\b", rest, re.I)
        if m:
            around = rest[max(0, m.start() - 40):m.end() + 40].strip()
            bad.append(f"Do not use \"{m.group(0)}\" in this state. Found: \"...{around}...\"")
    for _, t, _ in paras:
        # Signature and license lines are the only blanks a finished file may have.
        blank = re.search(r"\[[^\]]*\]|\bTB[DC]\b|\bto be (?:confirmed|determined|added)\b", t, re.I)
        line = re.search(r"_{3,}", t) and not re.search(r"signature|signed|license|date", t, re.I)
        if blank or line:
            bad.append(f"A blank is still open. The agent must fill it in: \"{t[:80]}\"")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["get", "check"])
    ap.add_argument("--state", required=True, help="state where the PROPERTY is, not the agent")
    ap.add_argument("--deal", required=True, choices=["sale", "lease"])
    ap.add_argument("--use", required=True, choices=["listing", "other"])
    ap.add_argument("--broker", required=True, help="licensed brokerage or sponsoring broker name")
    ap.add_argument("--agent", required=True)
    ap.add_argument("--broker-checked", help="name of the person at the brokerage who checked the state rule")
    ap.add_argument("--title", help="title that person gave")
    ap.add_argument("--statement-file", help="text file with the exact words that person gave")
    ap.add_argument("--range", help="for check: the range the agent picked, as printed in the file")
    ap.add_argument("--address", help="for check: the property's street address, as printed in the file")
    ap.add_argument("--owner", help="for check: the owner's name, as printed in the file")
    ap.add_argument("--file", help="for check: the finished .pptx or .docx")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    rc, want = plan(a)
    if a.command == "get":
        print(json.dumps(want, indent=2, ensure_ascii=False))
        return rc
    if rc:
        print("STOP. The file was not checked.\n- " + "\n- ".join(want["stop_reasons"]) +
              "\nIf their broker already answered, add the same --broker-checked, --title and --statement-file as before.")
        return rc
    if not all((a.file, a.range, a.address, a.owner)):
        ap.error("check needs --file, --range, --address and --owner")
    bad = check(want, a.file, a.deal, [("The agent's range", a.range), ("The address", a.address),
                                       ("The owner's name", a.owner), ("The marketing plan part", "marketing plan"),
                                       ("The date line", "Good as of")])
    print("PASS: the title, statement, size, broker line, range, address, owner and marketing plan are there, "
          "and no blank is open." if not bad else "FAIL\n- " + "\n- ".join(bad))
    if want["must_include"] + want["must_include_if_a_fee_is_charged"]:
        print("The state also wants these parts. This check does not read them. Look for each one:")
        for x in want["must_include"]:
            print("- " + x)
        for x in want["must_include_if_a_fee_is_charged"]:
            print("- (if you charge a fee) " + x)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
