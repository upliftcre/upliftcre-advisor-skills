#!/usr/bin/env python3
"""State title and legal words for a price opinion (BOV). No installs needed.

  get    print the title, the statement and the rules for one state, as JSON
  check  read the finished .pptx or .docx and prove the words are in it
  email  read the cover email (a text file) and look for words this state does not allow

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
import unicodedata
import zipfile
import xml.etree.ElementTree as ET
from collections import namedtuple
from pathlib import Path

RULES = Path(__file__).resolve().parent.parent / "references" / "state-rules.json"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
DC = "{http://purl.org/dc/elements/1.1/}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
EMU = 914400
PAPER_WIDTH_IN = 10.0  # room for text on letter paper, turned sideways
STALE_DAYS = 365

# A state's own list of barred words stays as it is. These come on top of it: words for every state,
# and the other forms of a word that the state bars. {0,4} is the room for words between, as in
# "opinion of your property's current market value". More room would stop good sentences.
# A dot, a dash or a slash is a space when we look, so "b o v" finds B. O. V., B-O-V and B/O/V.
# All forms of one word stay in one pattern. Two patterns can say the same thing two times.
# "Our opinion of this value-add deal" is about a plan, not about a value. Only the hyphen tells it from
# "our opinion of its value. Add it to your file", so the mark goes in before the signs go out.
MARK = " hyphenadd"
VALUE = rf"valu(?:e|es|ations?)(?!{MARK}\b)"
IN_EVERY_STATE = ["appraisals?", "appraised", "apprais(?:e|es|ing|er|ers)"]
OTHER_FORMS = {
    "bov": "bovs?|b o vs?",
    "bpo": r"bpos?|b p os?(?! (?:box|boxes|drawer)\b)",  # "Suite B, P.O. Box 12" is not a BPO
    "broker price opinion": "broker(?:s|ages?)? price opinions?",
    "broker opinion of value": r"broker(?:s|ages?)? (?:opinions? of (?:\w+ ){0,4}?" + VALUE + "|(?:fair )?(?:market )?valu(?:e|ation)s? opinions?)",
    "opinions? of (?:market )?value": r"opinions? of (?:\w+ ){0,4}?" + VALUE + "|valu(?:e|ation)s? opinions?",
    "values?": "(?:under|over)?valu(?:e|es|ed|ing|er|ers)",
    "valuations?": "(?:under|over)valuations?",  # not "revaluation": that is the county's tax work
}
# Signs that nobody can see, but that Python does not count as "format" or "control" signs: fillers and variation marks.
MORE_HIDDEN = {0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFFA0, *range(0x180B, 0x1810), *range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0)}
# These may stay in the text. A title gets no free words.
FREE = r"\b(?:not an appraisal|appraisal district|not an appraiser|property appraiser|county appraiser)\b"


def find_state(rules, text):
    t = re.sub(r"[^a-z ]", "", text.strip().lower())
    for code, row in rules["states"].items():
        if t in (code.lower(), row["name"].lower()):
            return code, row
    return None, None


def all_forms(words):
    """Return the words, and the other forms that we look for."""
    return list(dict.fromkeys([*words, *IN_EVERY_STATE, *(OTHER_FORMS[w] for w in words if w in OTHER_FORMS)]))


def is_hidden(c):
    """Can nobody see this sign on the page? A space, a tab and a new line are not hidden signs."""
    return ord(c) in MORE_HIDDEN or unicodedata.category(c) in ("Cf", "Cc") and not c.isspace()


def readings(*texts):
    """Pasted text can have a sign that nobody can see. It can stand inside a word or between two words. So read the text in
    two ways: with a space for each such sign, and with nothing for it. A text with no such sign comes back one time."""
    return list(dict.fromkeys("".join(put if is_hidden(c) else c for c in t) for t in texts for put in (" ", "")))


def banned(text, words, *more):
    """Return (word, words around it) for each word this state does not allow, and for its other forms.
    It does not see a word with more letters stuck to it (BOV2026). more: the same text, read in another way."""
    looks = []
    for t in map(norm, readings(text, *more)):
        t = re.sub(r"\b(value)[-\u2010\u2011]add\b", r"\1" + MARK, t, flags=re.I)
        t = re.sub(r"(?<![a-z][./-])\bp\.o\.c\b(?!/)", "POC", t, flags=re.I)  # "Building B, P.O.C. is Jane" is not a BPO
        clean = re.sub(r"'s\b", "", t.replace("_", " "), flags=re.I)  # Broker's -> Broker
        clean = re.sub(r"\b[a-z](?:\.[a-z])+\b", lambda m: m.group(0).replace(".", ""), clean, flags=re.I)  # B.O.V. -> BOV
        looks += [re.sub(r"[\W_]+", " ", x) for x in (clean, t)]  # both, so that the cleaning can never hide a word
    found = {}
    for w in all_forms(words):
        rx = re.compile(rf"\b(?:{w})\b", re.I)
        m = next(filter(None, map(rx.search, looks)), None)
        if m:
            hit, around = (x.replace(MARK, " add") for x in (m.group(0), m.string[max(0, m.start() - 40):m.end() + 40].strip()))
            found.setdefault(hit.lower(), (hit, around))
    return list(found.values())


def make_byline(row, a):
    """Return (byline, what is missing). A missing fact gets a mark, and the check fails on a mark."""
    row, missing = row or {}, []
    needs = row.get("byline_needs", [])
    got = {k: str(getattr(a, k, None) or "").strip() for k in ("broker_phone", "license_type", "license_number")}
    types = row.get("license_types", [])
    if types:
        plain = got["license_type"].lower().removeprefix("licensed ")
        got["license_type"] = next((t for t in types if t.lower().removeprefix("licensed ") == plain), "")
    digits = row.get("license_digits")
    if digits and not re.fullmatch(rf"\d{{{digits}}}", got["license_number"].lstrip("#")):
        got["license_number"] = ""

    def fact(key, what, more=""):
        if got[key]:
            return got[key]
        missing.append(what + more)
        return f"[Agent to add: {what}]"

    who, me = a.broker.strip(), a.agent.strip()
    if "broker_phone" in needs:
        who += ", " + fact("broker_phone", "brokerage phone")
    if "license_type" in needs:
        me += ", " + fact("license_type", "license type", ": " + ", or ".join(types))
    if "license_number" in needs:
        me += f", {row['license_label']}" + fact("license_number", "license number", f" ({digits} digits)").lstrip("#")
    return f"Submitted by {who}. Prepared by {me}.", missing


def plan(a, today=None):
    """Return (exit_code, dict)."""
    rules = json.loads(RULES.read_text(encoding="utf-8"))
    code, row = find_state(rules, a.state)
    stops, warnings, open_questions = [], [], []
    fee = {"yes": True, "no": False}.get(getattr(a, "fee", None))
    own_title, own_statement = getattr(a, "title", None), None
    if getattr(a, "statement_file", None):
        own_statement = Path(a.statement_file).read_text(encoding="utf-8-sig").strip()
        if not own_statement:
            stops.append("The statement file is empty.")
    checked = (getattr(a, "broker_checked", None) or "").strip()
    chose = getattr(a, "broker_chose", None)
    fixed = bool(row and row["statement"] and a.deal in row["statement_for"])
    # Only a broker can open these: a state with no row, and a lease where the rule does not name rent.
    asks_broker = row is None or (a.deal == "lease" and row["lease"] == "ask_broker")
    if (own_title or own_statement or chose) and not checked:
        stops.append("Own words need --broker-checked with the name of the person who checked them.")

    if not a.broker.strip() or not a.agent.strip():
        stops.append("The brokerage name or the agent name is missing. Ask the agent. Do not guess.")
    if a.use != "listing":
        stops.append("This skill makes a price opinion for a listing pitch only. A bank, court, tax, "
                     "estate or divorce use has other rules. The agent must ask their broker.")
    if row is None and not checked:
        stops.append(f"There is no checked rule for \"{a.state.strip()}\". The agent must ask their broker "
                     "3 things: may I give this, what title must it have, and what exact statement must it have?")
    if row and asks_broker and not checked:
        stops.append(f"{row['name']}: {row['lease_why']} The agent must ask their broker what to print: "
                     + ("the state's fixed statement, " if row["statement"] else "") + "our plain line, or their own words.")
    if asks_broker and checked:
        if row is None and not (own_title or "").strip():
            stops.append(f"A name is not enough. What title did {checked} say this must have?")
        if not own_statement and not chose:
            stops.append(f"A name is not enough. What statement did {checked} say this must have: "
                         + ("the state's fixed statement, " if row and row["statement"] else "")
                         + "their own words, or no legal statement, only our plain line?")
    if own_statement and chose:
        stops.append("Use the broker's own words, or one of the other choices. Not both.")
    if chose == "state-statement" and not (row and row["statement"]):
        stops.append("There is no fixed statement for this state in the list. The broker must give the exact words.")
    if chose == "plain-line" and fixed:
        stops.append(f"{row['name']} has a fixed statement. It cannot be left out.")
    avoid = all_forms((row or {}).get("avoid", []))
    if own_title and banned(own_title, avoid):
        stops.append(f"{row['name'] if row else 'This skill'} does not allow the title \"{own_title.strip()}\" for a listing pitch. "
                     "A broker check cannot change that." + (f" The title is \"{row['title']}\"." if row and row.get("title") else ""))

    if row:
        warnings += row["warnings"]
        if row.get("must_include_if_fee"):
            if fee is None:
                open_questions.append(f"Are you charging a fee for this opinion? {row['name']} has more rules if you are.")
            elif fee:
                warnings.insert(0, "ASK FIRST: " + row["fee_ask_first"])
        if not row["confirmed"]:
            warnings.append("NOT FULLY CONFIRMED. " + row["not_confirmed_why"] + " Ask your broker.")
        age = ((today or datetime.date.today()) - datetime.date.fromisoformat(row["read_on"])).days
        if age > STALE_DAYS:
            warnings.append(f"This rule was last read on {row['read_on']}. Ask your broker if it changed.")

    if own_statement and fixed:
        stops.append(f"{row['name']} has a fixed statement. Other words cannot replace it.")
    use_state = fixed or (chose == "state-statement" and row and row["statement"])
    if use_state and not own_statement and "licensed real estate broker" in row["statement"]:
        warnings.insert(0, "ASK FIRST: the statement says that a licensed real estate broker made this. Is the "
                           f"agent licensed as a broker in {row['name']}? If not, stop. Their managing broker must answer.")
    statement = own_statement or (row["statement"] if use_state else rules["_our_line"].get(a.deal))
    byline, missing = make_byline(row, a)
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
                                 row["source"] + (f", chosen by {checked}" if not fixed else "") if use_state else
                                 "UpliftCRE general line, not a legal text" + (f", chosen by {checked}" if chose else "")),
        "statement_rule": "Print it word for word.",
        "statement_place": "Page 1, under the title, in one text block",
        "min_font_pt": rules["_min_font_pt"],
        "min_font_pt_on_a_wide_slide": 16,
        "price_label": "Expected sale price range" if a.deal == "sale" else "Expected rent range",
        "byline": byline,
        "byline_wants": [x.replace("_", " ").replace("broker phone", "brokerage phone") for x in (row or {}).get("byline_needs", [])],
        "byline_still_needs": missing,
        "ask_the_agent": open_questions,
        "must_include": (row or {}).get("must_include", []),
        "must_include_if_a_fee_is_charged": [] if fee is False else (row or {}).get("must_include_if_fee", []),
        "interest_line": (row or {}).get("interest_line"),
        "do_not_use_these_words": avoid,
        "put_in_the_file_name": own_title or (row or {}).get("title") or rules["_default_title"],
        "at_hand_over": (row or {}).get("hand_over", []),
        "broker_contact_same_size": bool((row or {}).get("broker_contact_same_size")),
        "rule_read_on": (row or {}).get("read_on"),
        "source": (row or {}).get("urls", []),
        "broker_check": checked or None,
    })
    return 0, out


def norm(t):
    for a, b in (("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'"), ("\u00a0", " ")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


# The parts of a file that are not a page, but that go out with it: the end of the link to a part, and the name of the place.
PLACES = {"header": "the header", "footer": "the footer", "footnotes": "the footnotes", "endnotes": "the endnotes",
          "comments": "the comments", "chart": "a chart", "diagramData": "a SmartArt graphic", "slideLayout": "the slide layout",
          "slideMaster": "the slide master", "notesSlide": "the speaker notes", "core-properties": "the file's Title property (File, Info)"}
# Words in them that nobody typed and nobody sees: "Click to add title" on a layout, "[VALUE]" in the label of a chart.
NOT_TYPED = {"slideLayout": f".//{P}ph/../../..", "slideMaster": f".//{P}ph/../../..", "chart": f".//{A}fld"}


# One paragraph: its words, its page, its smallest size in points (or None), the words of each text box that hangs on it,
# and True if it stands in a text box itself.
Para = namedtuple("Para", "text page size boxes in_box", defaults=(None, None, (), False))
# What the page shows between two words. Without it, two words become one. The optional hyphen (softHyphen) is not here:
# Word does not show it, so it must not cut a word.
BETWEEN = {f"{A}br": " ", f"{W}tab": " ", f"{W}ptab": " ", f"{W}br": " ", f"{W}cr": " ", f"{W}sym": " ", f"{WP}inline": " ", f"{W}noBreakHyphen": "-"}
WORDS = [f"{W}{x}" for x in ("t", "tab", "ptab", "br", "cr")]


def is_on(mark):
    """Is this mark of Word on? It is on if it is there, but it can also say "off"."""
    return mark is not None and mark.get(f"{W}val") not in ("0", "false", "off")


def piece(x):
    """Return the words that stand in this one item of a file, or what it puts between two words."""
    return x.text or "" if x.tag in (f"{A}t", f"{W}t") else BETWEEN.get(x.tag, "")


def floats(x):
    """Is this a thing that floats on the page? If not, it stands in the line, as a letter does. An old Word file says it in a style."""
    if x.tag == f"{W}pict":
        style = next((y.get("style") for y in x.iter() if y.get("style")), "")
        return bool(re.search(r"(?:^|;)\s*position:\s*absolute", style))
    return x.tag == f"{WP}anchor"


def plain(e, hidden=True, boxes=True, off=False):
    """Return the words of a paragraph, as the page shows them. Word hangs each text box inside a paragraph, even in the middle of a word.
    A box that stands in the line is read in its place. A box that floats is left out here: it has its own paragraphs."""
    off = off or is_on(e.find(f"{W}rPr/{W}vanish"))
    text = ""
    for x in e:
        if x.tag in (f"{W}txbxContent", f"{W}p", f"{A}p"):
            text += f" {plain(x, hidden, boxes, off)} " if boxes else ""
        elif not floats(x) and x.tag != f"{W}del":  # what somebody deleted puts nothing between two words
            its = " " if x.tag in (f"{W}pict", f"{W}object") else piece(x)  # a picture in the line, as an old file has it
            # Hidden words are read beside the pages, with the tabs between them. A hidden sign or picture is nothing.
            # A Fallback has the same box again, for old Word.
            text += (its if not off or hidden and x.tag in WORDS else "") + plain(x, hidden, boxes and x.tag != f"{MC}Fallback", off)
    return text


def word_paras(root, hidden=True):
    """Return (item of the file, Para) for each paragraph of a Word part, also for those in a text box. hidden: read hidden words too."""
    inside = {p: [q for q in p.iter(f"{W}p") if q is not p] for p in root.iter(f"{W}p")}
    text = {p: norm(plain(p, hidden)) for p in inside}
    for both in root.iter(f"{MC}AlternateContent"):  # a new file has each text box two times: for new Word and for old Word
        copies = [list(x.iter(f"{W}p")) for x in both]
        for its in copies[1:]:
            if [text[q] for q in its] == [text[q] for q in copies[0]]:
                text.update(dict.fromkeys(its, ""))
    in_box = {q for its in inside.values() for q in its}

    # A box in the line is not here: its words are in the line already.
    apart = {b for x in root.iter() if floats(x) or x.tag == f"{MC}Fallback" for b in x.iter(f"{W}txbxContent")}

    def boxes(p):
        all_of_them = [b for b in p.iter(f"{W}txbxContent") if b in apart]
        in_another = {b for a in all_of_them for b in a.iter(f"{W}txbxContent") if b is not a}
        words = (" ".join(text[q] for q in b.iter(f"{W}p")).strip() for b in all_of_them if b not in in_another)
        return tuple(filter(None, words))
    return [(p, Para(text[p], boxes=boxes(p) if its else (), in_box=p in in_box)) for p, its in inside.items()]


def three_looks(paras):
    """Return the words in three ways, because a text box can stand between two words or hold a part of them.
    First the lines only: a box must not cut a title on two lines in two. Then all words in order, with the boxes before their line
    and after it, because we do not know on which side they float. Last the same, with the boxes of a paragraph in the other order:
    Word does not save them from top to bottom. A phrase in boxes that hang on different paragraphs can still pass."""
    def with_boxes(turn):
        both = ((" ".join(x.boxes[::turn]), x.text) for x in lines)
        return norm(" ".join(f"{b} {line} {b}" if line else b for b, line in both))
    lines = [x for x in paras if not x.in_box]  # the paragraphs of a box come with the line that it hangs on
    return norm(" ".join(x.text for x in lines)), with_boxes(1), with_boxes(-1)


def texts_in(root):
    """Return a Para for each paragraph of one part, and for the words that are not in a paragraph."""
    texts = [plain(p) for p in root.iter(f"{A}p")]
    for tag in (f"{C}v", f"{P}text", f"{DC}title"):  # the names in a chart, an old slide comment, the Title property
        texts += [x.text or "" for x in root.iter(tag)]
    texts += [x.get("string", "") for x in root.iter("{urn:schemas-microsoft-com:vml}textpath")]  # a Word watermark
    return [x for _, x in word_paras(root)] + [Para(norm(t)) for t in texts]


def read_beside(z, pages):
    """Return (place, its Paras) for each part in PLACES that these pages, or the file itself, have a link to."""
    kinds, todo, beside = {}, ["", *pages], []  # "" is the file itself
    for name in todo:  # this list grows in the loop
        folder, file = posixpath.split(name)
        links = posixpath.join(folder, "_rels", f"{file}.rels")
        for r in ET.fromstring(z.read(links)) if links in z.namelist() else []:
            kind = r.get("Type").split("/")[-1]
            part = posixpath.normpath(posixpath.join(folder, r.get("Target"))).lstrip("/")
            # A master has a link to all layouts. A layout that no slide uses does not show.
            if kind not in PLACES or part in kinds or (kinds.get(name), kind) == ("slideMaster", "slideLayout"):
                continue
            kinds[part] = kind
            todo.append(part)
            root = ET.fromstring(z.read(part))
            for x in root.findall(NOT_TYPED[kind]) if kind in NOT_TYPED else []:
                x.clear()
            beside.append((PLACES[kind], texts_in(root)))
    return beside


def read_pptx(path):
    """Return (Paras, beside, factor).
    beside: (place, its Paras) for words that are not on a page, but that go out with the file. They never count as on page 1."""
    paras, beside, names = [], [], []
    with zipfile.ZipFile(path) as z:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))}
        width = int(pres.find(f"{P}sldSz").get("cx")) / EMU
        page = 0
        for sid in pres.iter(f"{P}sldId"):
            target = rels[sid.get(f"{R}id")]
            name = target.lstrip("/") if target.startswith("/") else posixpath.normpath("ppt/" + target)
            root = ET.fromstring(z.read(name))
            names.append(name)
            if root.get("show") in ("0", "false"):
                beside.append(("a hidden slide", texts_in(root)))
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
                        paras.append(Para(norm(text), page, None if None in sizes or not sizes else min(sizes)))
        beside += read_beside(z, names)
    return paras, beside, max(1.0, width / PAPER_WIDTH_IN)


def read_docx(path):
    """Like read_pptx. Word does not store where pages end, so breaks are counted and the rest is estimated."""
    paras, page, used, line_page = [], 1, 0.0, 1
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
        beside = read_beside(z, ["word/document.xml"])

    def num(e, key, default):
        try:
            return float(e.get(f"{W}{key}"))
        except (AttributeError, TypeError, ValueError):
            return default
    size, margin = root.find(f".//{W}sectPr/{W}pgSz"), root.find(f".//{W}sectPr/{W}pgMar")
    room = (num(size, "h", 15840) - num(margin, "top", 1440) - num(margin, "bottom", 1440)) / 20
    wide = (num(size, "w", 12240) - num(margin, "left", 1440) - num(margin, "right", 1440)) / 20
    for p, para in word_paras(root, hidden=False):
        if is_on(p.find(f"{W}pPr/{W}pageBreakBefore")):
            page, used = page + 1, 0.0
        not_in_line = {run for x in p.iter() if floats(x) or x.tag == f"{MC}Fallback" for run in x.iter(f"{W}r")}
        text, sizes, own = "", [], []
        for run in p.iter(f"{W}r"):
            for br in run:
                if br.tag == f"{W}lastRenderedPageBreak" or (br.tag == f"{W}br" and br.get(f"{W}type") == "page"):
                    page, used = page + 1, 0.0
            if is_on(run.find(f"{W}rPr/{W}vanish")):
                continue
            t = "".join(piece(x) for x in run if x.tag not in (f"{W}sym", f"{W}noBreakHyphen"))  # these are not words: no size, no room
            if not t:
                continue
            text += t
            sz = run.find(f"{W}rPr/{W}sz")
            sizes.append(int(sz.get(f"{W}val")) / 2 if sz is not None else None)
            if run not in not_in_line:
                own.append(sizes[-1])
        pt = max([x or 11 for x in sizes] or [11])
        gap = p.find(f"{W}pPr/{W}spacing")
        tall = (-(-len(text) * pt * .5 // max(wide, 72)) or 1) * pt * 1.2 + num(gap, "before", 0) / 20 + num(gap, "after", 120) / 20
        tall += sum(int(e.get("cy", 0)) / 12700 for i in p.iter(f"{WP}inline") for e in i.findall(f"{WP}extent"))
        if used and used + tall > room:
            page, used = page + 1, 0.0
        used += tall
        if not para.in_box:
            line_page = page  # a box is on the page of the line that it hangs on
        if para.text or para.boxes:  # a line with no words can still carry boxes
            paras.append(para._replace(page=line_page, size=None if None in own or not own else min(own)))
        end = p.find(f"{W}pPr/{W}sectPr")
        if end is not None and (end.find(f"{W}type") is None or end.find(f"{W}type").get(f"{W}val") != "continuous"):
            page, used = page + 1, 0.0
    return paras, beside, 1.0


def bad_words(text, want, where, *more):
    """Return one line for each word that this state does not allow. more: the same text, read in another way."""
    text, *more = (re.sub(FREE, " ", norm(t), flags=re.I) for t in readings(text, *more))
    return [f"Do not use \"{w}\" in {where} in this state. Found: \"...{around}...\""
            for w, around in banned(text, want["do_not_use_these_words"], *more)]


def check(want, path, deal, facts=()):
    """Return a list of problems. An empty list is a pass. facts: (what it is, text that must be there)."""
    ext = Path(path).suffix.lower()
    if ext not in (".pptx", ".docx"):
        return ["Give me the .pptx or .docx file. Check it first, then make the PDF from it."]
    paras, beside, factor = (read_pptx if ext == ".pptx" else read_docx)(path)
    bad = []
    first = [x for x in paras if x.page == 1]
    statement, title = norm(want["statement"]), norm(want["title"])
    need = round(want["min_font_pt"] * factor, 1)

    if not any(title.lower() in x.text.lower() for x in first):
        bad.append(f"Page 1 does not show the title \"{title}\".")
    hits = [x for x in first if statement in x.text]
    if not hits:
        bad.append("Page 1 does not have the full statement, word for word, in one text block. Put it right under the title.")
    elif not any(x.size is not None and x.size + 0.01 >= need for x in hits):
        s = hits[0].size
        bad.append(f"The statement is {s:g} point. It must be {need:g} or larger." if s else
                   f"I cannot see the size of the statement. Set {need:g} point or larger on the text itself.")

    def tidy(t):  # a symbol is a space, so "LLC(R)." has a space before the dot
        return re.sub(r" (?=[.,])", "", norm(t))
    everything = "\n".join(map(tidy, three_looks(paras)))
    if tidy(want["byline"]) not in everything:
        bad.append(f"This line is missing: \"{want['byline']}\"")
    label = want["price_label"]
    if label.lower() not in everything.lower():
        bad.append(f"The price must have the label \"{label}\".")

    for what, text in facts:
        if not text.strip() or tidy(text).lower() not in everything.lower():
            bad.append(f"{what} is not in the file: \"{text}\"")

    # The title gets no free pass: a title this state does not allow must fail here too.
    for place, its in [("the file", paras), *beside]:
        lines, *more = (t.replace(statement, " ") for t in three_looks(its))
        bad += bad_words(lines, want, place, *more)
    bad += bad_words(Path(path).stem, want, "the file name")
    bad += [f"Ask the agent first: {q}" for q in want["ask_the_agent"]]
    for where, x in [("", x) for x in paras] + [(f" in {place}", x) for place, its in beside for x in its]:
        # Signature and license lines are the only blanks a finished file may have.
        blank = re.search(r"\[[^\]]*\]|\bTB[DC]\b|\bto be (?:confirmed|determined|added)\b", x.text, re.I)
        line = re.search(r"_{3,}", x.text) and not re.search(r"signature|signed|license|date", " ".join((x.text, *x.boxes)), re.I)
        if blank or line:
            what = f"{blank.group(0)} in " if blank else ""
            bad.append(f"A blank is still open{where}. The agent must fill it in: {what}\"{x.text[:80]}\"")
    return list(dict.fromkeys(bad))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["get", "check", "email"])
    ap.add_argument("--state", required=True, help="state where the PROPERTY is, not the agent")
    ap.add_argument("--deal", required=True, choices=["sale", "lease"])
    ap.add_argument("--use", required=True, choices=["listing", "other"])
    ap.add_argument("--broker", required=True, help="licensed brokerage or sponsoring broker name")
    ap.add_argument("--agent", required=True)
    ap.add_argument("--broker-checked", help="name of the person at the brokerage who checked the state rule")
    ap.add_argument("--title", help="title that person gave")
    ap.add_argument("--statement-file", help="text file with the exact words that person gave")
    ap.add_argument("--broker-chose", choices=["state-statement", "plain-line"],
                    help="what that person chose, if they gave no words: the state's fixed statement, or no legal statement")
    ap.add_argument("--broker-phone", help="the brokerage's phone, for states that want it")
    ap.add_argument("--license-type", help="the agent's license type, for states that want it")
    ap.add_argument("--license-number", help="the agent's license number, for states that want it")
    ap.add_argument("--fee", choices=["yes", "no"], help="is the agent charging a fee for this opinion?")
    ap.add_argument("--range", help="for check: the range the agent picked, as printed in the file")
    ap.add_argument("--address", help="for check: the property's street address, as printed in the file")
    ap.add_argument("--owner", help="for check: the owner's name, as printed in the file")
    ap.add_argument("--file", help="for check: the finished .pptx or .docx. For email: a .txt file")
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    rc, want = plan(a)
    if a.command == "get":
        print(json.dumps(want, indent=2, ensure_ascii=False))
        return rc
    if rc:
        print("STOP. The file was not checked.\n- " + "\n- ".join(want["stop_reasons"]) +
              "\nIf their broker already answered, add the same --broker-checked, --title, and --statement-file or --broker-chose as before.")
        return rc
    if a.command == "email":
        if not a.file:
            ap.error("email needs --file")
        bad = bad_words(Path(a.file).read_text(encoding="utf-8-sig"), want, "the email")
        print("PASS" if not bad else "FAIL\n- " + "\n- ".join(bad))
        return 1 if bad else 0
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
