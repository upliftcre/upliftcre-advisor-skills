#!/usr/bin/env python3
"""Make the BOV slides. Usage: python make_deck.py bov.json "Broker Price Opinion - 1200 Main St.pptx"
Needs python-pptx. Name the file with the state's title. The check reads the file name too.

One file, bov.json, holds the facts. This script adds the state's title and legal words, does the
math, draws the pages, and then checks the finished file. It never fills in a missing fact: it
prints a mark such as [Agent to add: owner's name].
Exit codes: 0 = pass, 1 = made, but not ready, 2 = a fact is wrong or missing, 3 = STOP, ask the broker.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import MSO_THEME_COLOR as TC
from pptx.enum.chart import XL_CHART_TYPE, XL_TICK_LABEL_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Inches, Pt

import price_math as pm
import state_words as sw

ASSETS = Path(__file__).resolve().parent.parent / "assets"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
INK, WHITE, DARK, PALE = TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2
PRIMARY, MUTED, LINE, LABEL = TC.ACCENT_1, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5
W, H, M = 11.0, 8.5, 0.55
CW, TOP, BOTTOM = W - 2 * M, 1.5, H - 0.95
WORD = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine"}
too_long, legal_long = [], []


def contrast_on_white(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in c]
    return 1.05 / (.2126 * c[0] + .7152 * c[1] + .0722 * c[2] + .05)


def set_theme(prs, b):
    """Colors and fonts live only in the theme, so the agent can change them in one place."""
    part = prs.slide_master.part.part_related_by(RT.THEME)
    x, ns = etree.fromstring(part.blob), {"a": A}
    scheme = x.find(".//a:clrScheme", ns)
    label = b.get("label") or (b["primary"] if contrast_on_white(b["primary"]) >= 4 else b["dark"])
    for k, v in dict(dk1="1F2937", lt1="FFFFFF", dk2=b["dark"], lt2=b["pale"], accent1=b["primary"], accent2=b["dark"],
                     accent3="6B7280", accent4="D9D6D0", accent5=label, accent6=b["dark"], hlink=label,
                     folHlink="6B7280").items():
        e = scheme.find("a:" + k, ns)
        for c in list(e):
            e.remove(c)
        etree.SubElement(e, f"{{{A}}}srgbClr").set("val", v)
    for f in ("majorFont", "minorFont"):
        x.find(f".//a:{f}/a:latin", ns).set("typeface", "Arial")
    part._blob = etree.tostring(x, xml_declaration=True, encoding="UTF-8", standalone=True)


def lines_needed(t, w, size, bold=False):
    per = max(1, w * 72 / (size * (.54 if bold else .51)))
    return sum(max(1, math.ceil(len(x) / per)) for x in str(t).split("\n"))


def text(s, x, y, w, h, t, size=13, color=INK, bold=False, head=False, align=None, space=0, least=None):
    """Draw text. It gets smaller, down to `least`, until it fits the box."""
    t, least = str(t), least or min(size, 12)
    while size > least and (lines_needed(t, w, size, bold) * size * 1.2 + space * t.count("\n")) / 72 > h:
        size -= .5
    if (lines_needed(t, w, size, bold) * size * 1.2 + space * t.count("\n")) / 72 > h + .05:
        too_long.append(t[:70])
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    f = tb.text_frame
    f.word_wrap = True
    f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
    for i, row in enumerate(t.split("\n")):
        p = f.paragraphs[0] if i == 0 else f.add_paragraph()
        p.alignment, p.space_after = align, Pt(space)
        r = p.add_run()
        r.text, r.font.size, r.font.bold = row, Pt(size), bold
        r.font.color.theme_color = color
        r.font.name = "+mj-lt" if head else "+mn-lt"
    return tb


def box(s, x, y, w, h, fill=None, line=None):
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    r.shadow.inherit = False
    if fill is None:
        r.fill.background()
    else:
        r.fill.solid()
        r.fill.fore_color.theme_color = fill
    if line is None:
        r.line.fill.background()
    else:
        r.line.color.theme_color, r.line.width = line, Pt(.75)
    return r


def shade(s, x, y, w, h):
    """A soft dark fade at the top of a photo, so a light logo stays easy to read."""
    r = box(s, x, y, w, h, fill=DARK)
    pr = r._element.spPr
    pr.remove(pr.find(f"{{{A}}}solidFill"))
    grad = etree.Element(f"{{{A}}}gradFill")
    stops = etree.SubElement(grad, f"{{{A}}}gsLst")
    for pos, alpha in ((0, 80000), (100000, 0)):
        c = etree.SubElement(etree.SubElement(stops, f"{{{A}}}gs", pos=str(pos)), f"{{{A}}}schemeClr", val="tx2")
        etree.SubElement(c, f"{{{A}}}alpha", val=str(alpha))
    etree.SubElement(grad, f"{{{A}}}lin", ang="5400000")
    pr.find(f"{{{A}}}prstGeom").addnext(grad)


def rule(s, x, y, w, color=LINE):
    c = s.shapes.add_connector(1, Inches(x), Inches(y), Inches(x + w), Inches(y))
    c.line.color.theme_color, c.line.width = color, Pt(.75)


def picture(s, path, x, y, w, h):
    """Fill the frame. Crop the sides; never stretch."""
    p = s.shapes.add_picture(str(path), Inches(x), Inches(y))
    ratio, want = p.image.size[0] / p.image.size[1], w / h
    if ratio > want:
        p.crop_left = p.crop_right = (1 - want / ratio) / 2
    else:
        p.crop_top = p.crop_bottom = (1 - ratio / want) / 2
    p.width, p.height = Inches(w), Inches(h)


def logo(s, path, x, y, w, h, right=False, plate=False):
    p = s.shapes.add_picture(str(path), 0, 0)
    ratio = p.image.size[0] / p.image.size[1]
    nw, nh = (h * ratio, h) if w / h > ratio else (w, w / ratio)
    x, y = (x + w - nw if right else x), y + (h - nh) / 2
    if plate:
        b = box(s, x - .1, y - .1, nw + .2, nh + .2, fill=WHITE)
        b._element.addprevious(p._element)
        p._element.addprevious(b._element)
    p.left, p.top, p.width, p.height = Inches(x), Inches(y), Inches(nw), Inches(nh)


def border(cell, side, color, width):
    pr = cell._tc.get_or_add_tcPr()
    ln = etree.Element(f"{{{A}}}{side}")
    if color:
        ln.set("w", str(int(width * 12700)))
        etree.SubElement(etree.SubElement(ln, f"{{{A}}}solidFill"), f"{{{A}}}schemeClr").set("val", color)
    else:
        ln.set("w", "0")
        etree.SubElement(ln, f"{{{A}}}noFill")
    pr.insert(["lnL", "lnR", "lnT", "lnB"].index(side), ln)


def table(s, rows, x, y, w, widths, size=13, bold_last=False, room=None, tall=.44):
    """Draw a table. Return its bottom edge. widths are parts of the whole."""
    widths = [w * p / sum(widths) for p in widths]
    room = room or BOTTOM - y

    def heights(z):
        return [max(tall * z / 13, max(lines_needed(v, cw - .3, z, ri == 0) for v, cw in zip(row, widths)) * z * 1.2 / 72 + .16)
                for ri, row in enumerate(rows)]
    while size > 11 and sum(heights(size)) > room:
        size -= .5
    hs = heights(size)
    if sum(hs) > room + .05:
        too_long.append(f"the table that starts with \"{rows[0][0]}\" and \"{rows[1][0]}\"")
    t = s.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(w), Inches(sum(hs))).table
    for k in ("bandRow", "firstRow"):
        t._tbl.tblPr.set(k, "0")
    t._tbl.tblPr.find(f"{{{A}}}tableStyleId").text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # no style, no grid
    number = [ci > 0 and all(re.match(r"^-?\$?[\d,.]+( ?%| [A-Za-z]+)?$", str(r[ci])) for r in rows[1:]) for ci in range(len(widths))]
    for ci, cw in enumerate(widths):
        t.columns[ci].width = Inches(cw)
    for ri, row in enumerate(rows):
        t.rows[ri].height = Inches(hs[ri])
        strong = ri == 0 or (bold_last and ri == len(rows) - 1)
        for ci, v in enumerate(row):
            c = t.cell(ri, ci)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.margin_left, c.margin_right = Inches(0 if ci == 0 else .15), Inches(.08)
            c.margin_top = c.margin_bottom = Inches(.03)
            c.text_frame.word_wrap = True
            p = c.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT if number[ci] else PP_ALIGN.LEFT
            r = p.add_run()
            r.text, r.font.size, r.font.bold, r.font.name = str(v), Pt(size), strong, "+mn-lt"
            r.font.color.theme_color = DARK if strong else INK
            c.fill.background()
            for side in ("lnL", "lnR", "lnT"):
                border(c, side, None, 0)
            border(c, "lnB", "tx2" if ri == 0 else "accent4", 1.25 if ri == 0 else .75)
    return y + sum(hs)


def range_chart(s, x, y, w, h, rows):
    """An editable bar chart. The first series is clear, so each bar floats from low to high."""
    cd = CategoryChartData(number_format="$#,##0")
    cd.categories = [r[0] for r in rows][::-1]
    cd.add_series("Low", [r[1] for r in rows][::-1])
    cd.add_series("Range", [r[2] - r[1] for r in rows][::-1])
    ch = s.shapes.add_chart(XL_CHART_TYPE.BAR_STACKED, Inches(x), Inches(y), Inches(w), Inches(h), cd).chart
    ch.has_title = ch.has_legend = False
    ch.font.size = Pt(12)
    lo, hi = min(r[1] for r in rows), max(r[2] for r in rows)
    pad, ax, plot = max((hi - lo) * .2, hi * .01), ch.value_axis, ch.plots[0]
    ax.minimum_scale, ax.maximum_scale = max(lo - pad, 0), hi + pad
    ax.tick_label_position, ax.has_major_gridlines = XL_TICK_LABEL_POSITION.NONE, False
    ax.format.line.fill.background()
    ch.category_axis.format.line.color.theme_color = LINE
    plot.gap_width, plot.overlap = 60, 100
    plot.series[0].format.fill.background()
    for part, color in ((plot.series[1], DARK), (plot.series[1].points[0], PRIMARY)):  # the last bar is the agent's range
        part.format.fill.solid()
        part.format.fill.fore_color.theme_color = color


class Deck:
    def __init__(self, d, brand, footer, folder):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        set_theme(self.prs, brand)
        own, own_dark = (folder / d[k] if d.get(k) else None for k in ("logo", "logo_for_dark_pages"))
        key = d.get("brand")
        light = own or (ASSETS / "logos" / f"{key}-light.png" if key else None)
        dark = own_dark or own or (ASSETS / "logos" / f"{key}-dark.png" if key else None)
        self.logos, self.plate, self.footer = (light, dark), bool(own and not own_dark), footer

    def blank(self, dark=False):
        s = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        if dark:
            s.background.fill.solid()
            s.background.fill.fore_color.theme_color = DARK
        return s

    def page(self, section, title, dark=False):
        s = self.blank(dark)
        text(s, M, .36, 7, .28, section, 12, WHITE if dark else LABEL, bold=True)
        text(s, M, .64, CW - 1.9, .75, title, 26, WHITE if dark else DARK, bold=True, head=True, least=18)
        if self.logos[dark]:
            logo(s, self.logos[dark], W - M - 1.6, .38, 1.6, .6, right=True, plate=dark and self.plate)
        rule(s, M, H - .72, CW, MUTED if dark else LINE)
        for i, t in enumerate(self.footer):
            text(s, M, H - .63 + .21 * i, CW - 1, .2, t, 9, PALE if dark else MUTED, least=7)
        text(s, W - M - 1, H - .42, 1, .2, len(self.prs.slides), 9, PALE if dark else MUTED, align=PP_ALIGN.RIGHT)
        return s


def tile(s, x, y, w, big, small, color=DARK, sub=MUTED):
    text(s, x, y, w, .4, big, 21, color, bold=True, head=True, least=13)
    text(s, x, y + .45, w, .4, small, 11, sub, least=10)


def section_text(s, x, y, w, h, head, items, color=DARK, body=INK, size=14):
    text(s, x, y, w, .3, head, 14, color, bold=True)
    text(s, x, y + .38, w, h - .38, "\n".join(items), size, body, space=7)


def need(d, key, what):
    v = str(d.get(key) or "").strip()
    return v or f"[Agent to add: {what}]"


def build(d, out, folder=Path(".")):
    """Return (exit code, lines to print)."""
    too_long.clear()
    legal_long.clear()
    deal = d.get("deal")
    sf = d.get("statement_file")
    fee = d.get("fee")
    if fee not in (None, True, False):
        raise pm.Bad('"fee" must be true or false.')
    args = argparse.Namespace(state=str(d.get("state") or ""), deal=deal, use=d.get("use"), broker=str(d.get("broker") or ""),
                              agent=str(d.get("agent") or ""), broker_checked=d.get("broker_checked"), title=d.get("title"),
                              statement_file=folder / sf if sf else None,
                              broker_chose=d.get("broker_chose"), fee={True: "yes", False: "no"}.get(fee),
                              **{k: d.get(k) for k in ("broker_phone", "license_type", "license_number")})
    if args.broker_chose not in (None, "state-statement", "plain-line"):
        raise pm.Bad('"broker_chose" must be "state-statement" or "plain-line".')
    if deal not in ("sale", "lease") or d.get("use") not in ("listing", "other"):
        raise pm.Bad('"deal" must be "sale" or "lease", and "use" must be "listing" or "other".')
    rc, want = sw.plan(args)
    if rc:
        return 3, ["STOP. No file was made."] + ["- " + x for x in want["stop_reasons"]]
    m = pm.run(d)
    if not m["agent_range"]:
        raise pm.Bad("The agent has not picked a range. Ask for a low and a high.")
    brands = json.loads((ASSETS / "brands.json").read_text(encoding="utf-8"))
    if d.get("brand") and d["brand"] not in brands or d.get("brand") == "house":
        raise pm.Bad('"brand" must be kw, exp, cbc, svn or nai. For any other firm, leave it out and use "logo" and "color".')
    brand = dict(brands[d.get("brand") or "house"])
    for k, to in (("color", "primary"), ("dark_color", "dark")):
        if d.get(k):
            v = str(d[k]).lstrip("#").upper()
            if not re.fullmatch(r"[0-9A-F]{6}", v):
                raise pm.Bad(f'"{k}" must be a color code such as 1D5EFF.')
            brand[to] = v
    if contrast_on_white(brand["dark"]) < 7:
        raise pm.Bad('"dark_color" is too light for white words. Pick a darker one, or leave it out.')

    sale, unit, size = deal == "sale", str(d.get("unit") or "unit"), d["size"]
    units = unit if unit.isupper() or size == 1 else unit + "s"
    price, party = ("price", "buyer") if sale else ("rent", "tenant")
    rng, r_lo, r_hi = m["agent_range"], d["agent_low"], d["agent_high"]
    per = "" if sale else f" per {unit} a year" + (f", {d['lease_type']}" if d.get("lease_type") else "")
    address, owner, date = need(d, "address", "address"), need(d, "owner", "owner's name"), need(d, "date", "date")
    place = ", ".join(x for x in (address, d.get("city")) if x)
    phone = need(d, "phone", "agent's phone")
    # Where the state wants the brokerage's phone, it goes next to the agent's phone on every page.
    firm = f"{args.broker.strip()}, {d.get('broker_phone') or '[Agent to add: brokerage phone]'}" if "brokerage phone" in want["byline_wants"] else None
    same = want["broker_contact_same_size"]
    deck = Deck(d, brand, ("  ·  ".join(x for x in (args.agent, phone, d.get("email"), firm) if x), f"{address}  ·  {want['title']}"), folder)
    pics = {k: folder / v for k, v in (d.get("photos") or {}).items() if v}

    # Cover. The legal statement keeps its full size and length. The photo gives up room for it.
    s = deck.blank(dark=True)
    high = lines_needed(want["statement"], CW, 13.5) * 13.5 * 1.2 / 72 + .1
    y = H - .4 - (.98 + max(high, .75) + 1.5)
    top = 1.6 if deck.logos[1] else .5
    if y < top:
        legal_long.append(want["statement"])
    if pics.get("cover") and y >= 2.6:
        y = min(y, 4.55)
        picture(s, pics["cover"], 0, 0, W, y - .3)
        shade(s, 0, 0, W, 1.9)
    else:
        y = max(min(y, 2.6), .5)
    if deck.logos[1]:
        logo(s, deck.logos[1], M, .5, 2.4, .85, plate=deck.plate)
    box(s, M, y, .9, .06, fill=PRIMARY)
    text(s, M, y + .2, CW, .7, want["title"], 38, WHITE, bold=True, head=True, least=20)
    text(s, M, y + .98, CW, high, want["statement"], 13.5, WHITE, least=13.5)
    y += .98 + max(high, .75) + .15
    text(s, M, y, CW, .4, place, 20, WHITE, bold=True, least=14)
    text(s, M, y + .4, CW, .3, d.get("summary") or "", 14, PALE)
    text(s, M, y + .8, CW, .3, f"Prepared for {owner}  ·  {date}", 13, WHITE)
    text(s, M, y + 1.1, CW, .45, want["byline"], 13, WHITE)

    # The answer
    s = deck.page("The answer", want["price_label"], dark=True)
    text(s, M, 1.55, 6.2, .6, rng["text"], 31, WHITE, bold=True, head=True, least=22)
    if not sale:
        text(s, M, 2.15, 6.2, .3, per.strip(), 14, PALE)
    ask = rng["asking"] or f"[Agent to add: asking {price}]"
    tiles = [(ask, f"Asking {price}" + per)]
    tiles.append((rng[f"per_{unit}"], f"Range per {unit}") if sale else (rng["rent_for_the_year"], f"Rent for the year, all {size:,} {units}"))
    for i, (big, small) in enumerate(tiles):
        tile(s, M + 2.6 * i, 2.75, 2.45 if i == 0 else 3.3, big, small, WHITE, PALE)
    text(s, M, 3.65, 6.2, .3, f"Good as of {date}", 12, PALE)
    section_text(s, M, 4.2, 6.1, 3.2, "Why this range", d.get("reasons") or [f"[Agent to add: three reasons for the {price}]"], WHITE, WHITE)
    note = want["statement"]
    if lines_needed(note, W - M - 7.4, 12) * .2 > 2.8:
        note = "Read the full statement on page 1."
    high = lines_needed(note, W - M - 7.4, 12) * .2 + .65
    box(s, 7.0, 1.5, W - M - 7.0, high, line=MUTED)
    text(s, 7.2, 1.62, W - M - 7.4, .3, "What this is", 13, WHITE, bold=True)
    text(s, 7.2, 1.95, W - M - 7.4, high - .55, note, 12, WHITE)
    moves = [f"Each ${1 if unit.isupper() else '1,000'} per {unit} moves the price by {pm.money(size * (1 if unit.isupper() else 1000))}."
             if sale else f"Each $1 per {unit} moves the rent by {pm.money(size)} a year."]
    if m.get("income", {}).get("points_to"):
        noi, cap = m["income"]["income_after_expenses"], (d["cap_rate_low"] + d["cap_rate_high"]) / 2
        moves.append(f"A quarter point on the cap rate moves the income price by about {pm.money(round((noi / cap - noi / (cap + .25)) * 100, -3))}.")
    section_text(s, 7.0, 1.5 + high + .25, W - M - 7.0, 2.3, "What moves it most", moves, WHITE, WHITE, 13)

    # The property, what helps, and what they will push on
    facts = [["Fact", ""]] + [[str(a), str(b)] for a, b in d.get("property") or [["Property facts", "[Agent to add: property facts]"]]]
    helps, push = d.get("helps") or [], d.get("push_on") or []
    push_head = f"What {party}s will push on"

    two = [(h, i, c) for h, i, c in (("What helps", helps, LABEL), (push_head, push, DARK)) if i]

    def tall(items, w):
        return .38 + sum(lines_needed(x, w, 14) * 14 * 1.2 + 7 for x in items) / 72 + .15

    s = deck.page("The property", d.get("summary") or address)
    x, w, y = M, CW, TOP
    if pics.get("property"):
        picture(s, pics["property"], M, TOP, 4.7, 5.6)
        x, w = 5.55, W - M - 5.55
        y = table(s, facts, x, TOP, w, [2, 2.6]) + .3
    elif two:
        table(s, facts, M, TOP, 4.6, [2, 2.6])
        x, w = 5.65, W - M - 5.65
    else:
        table(s, facts, M, TOP, CW, [1, 2])
    if two and y + sum(tall(i, w) for _, i, _ in two) > BOTTOM + .1:  # no room: the two lists get their own page
        s, w, y = deck.page("The property", f"What helps, and what {party}s will push on"), (CW - .4) / 2, TOP
        for n, (head, items, color) in enumerate(two):
            section_text(s, M + n * (w + .4), y, w, 5.7, head, items, color)
    else:
        for head, items, color in two:
            section_text(s, x, y, w, tall(items, w), head, items, color)
            y += tall(items, w) + .1
    if pics.get("map"):
        picture(deck.page("The property", "Where it is"), pics["map"], M, TOP, CW, 5.7)

    # Best uses
    if d.get("uses"):
        s = deck.page("Best use", "What this property could be")
        rows = [["Use", f"Who would {'buy' if sale else 'lease'} it", "What must be true first"]]
        rows += [[u.get("use", ""), u.get("who") or f"[Agent to add: kind of {party}]", u.get("needs") or "Check with the city"] for u in d["uses"]]
        table(s, rows, M, TOP, CW, [2.4, 3.6, 3.9], size=16, tall=.95)

    # Comps
    comps = d.get("comps") or []
    if comps:
        c = m["comps"]
        noun = ("sale" if sale else "lease") + ("" if len(comps) == 1 else "s")
        title = f"{WORD.get(len(comps), len(comps))} {noun} point{'s' if len(comps) == 1 else ''} to {pm.money(c['low'])} to {pm.money(c['high'])} per {unit}"
        adjusted = any(x.get("adjustment") for x in comps)
        head = ["Place", "Sold" if sale else "Leased"] + (["Sale price", "Size", f"Per {unit}"] if sale else [f"Rent per {unit}", "Size", "Lease type"])
        rows = [head + (["Adjustment"] if adjusted else []) + ["Why it counts"]]
        for x, r in zip(comps, c["rows"]):
            try:
                when = sw.datetime.date.fromisoformat(str(x.get("date"))).strftime("%b %d, %Y").replace(" 0", " ")
            except ValueError:
                when = "[Agent to add: date]"
            big = f"{x['size']:,} {unit if unit.isupper() or x['size'] == 1 else unit + 's'}" if x.get("size") else "[Agent to add: size]"
            row = [r["name"], when] + ([pm.money(x["price"]), big, pm.money(r[f"per_{unit}"])] if sale else
                                       [pm.money(x["rent"]), big, x.get("lease_type") or "[Agent to add: lease type]"])
            rows.append(row + ([x.get("adjustment") or "None"] if adjusted else []) + [x.get("why") or "[Agent to add: why it counts]"])
        widths = [2.2, 1.35, 1.35, 1.2, 1.05] + ([1.4] if adjusted else []) + [2.6]
        for i in range(0, len(comps), 7):
            s = deck.page("The comps", title)
            y = table(s, rows[:1] + rows[1 + i:8 + i], M, TOP, CW, widths, size=12, room=4.5, tall=.5)
        y = min(max(y + .35, 4.6), 6.3)
        tile(s, M, y, 4, f"{pm.money(c['low'])} to {pm.money(c['high'])}", f"Range per {unit}")
        tile(s, M + 4.3, y, 3.6, pm.money(c["middle"]), f"Middle {noun.rstrip('s')} per {unit}")
        text(s, M, 7.2, CW, .3, f"Comps provided by {args.broker.strip()}.", 11, MUTED, least=10)

    # Income
    bars = []
    if comps:
        lo, hi = (c["low"] * size, c["high"] * size) if sale else (c["low"], c["high"])
        bars.append(["Comps", lo, hi])
    if m.get("income"):
        inc = m["income"]
        s = deck.page("The income", f"Income after expenses: {pm.money(inc['income_after_expenses'])} a year")
        rows = [["Line", "A year"]] + [[k.replace("_", " ").capitalize(), pm.money(v)] for k, v in d["income"].items()]
        rows += [[k.replace("_", " ").capitalize(), "-" + pm.money(v)] for k, v in (d.get("expenses") or {}).items()]
        y = table(s, rows + [["Income after expenses", pm.money(inc["income_after_expenses"])]], M, TOP, CW, [3, 1], size=14, bold_last=True, room=4.8)
        if inc.get("points_to"):
            text(s, M, y + .3, CW, .6, inc["points_to"], 14, DARK, bold=True)
            bars.append(["Income", inc["income_after_expenses"] / d["cap_rate_high"] * 100, inc["income_after_expenses"] / d["cap_rate_low"] * 100])

    # The range
    if bars:
        bars.append(["Our range", r_lo, r_hi])
        s = deck.page("The range", f"How we got to {rng['text']}")
        range_chart(s, M, TOP, 6.0, 3.3, bars)
        text(s, 6.9, TOP, W - M - 6.9, .3, "How to read this", 14, DARK, bold=True)
        text(s, 6.9, TOP + .4, W - M - 6.9, 2.8, d.get("range_note") or f"[Agent to add: why this range fits the {'sales' if sale else 'leases'}]", 14)
        table(s, [["What we looked at" + ("" if sale else f" (per {unit} a year)"), "Low", "High"]] + [[b[0], pm.money(round(b[1], 0 if sale else 2)), pm.money(round(b[2], 0 if sale else 2))] for b in bars],
              M, TOP + 3.55, CW, [5, 2.4, 2.4], size=14, bold_last=True)

    # The marketing plan
    s = deck.page("Going to market", "The marketing plan")
    plan = d.get("plan") or [{}]
    sees = any(p.get("you_see") for p in plan)
    rows = [["When", "What we will do"] + (["What you will see"] if sees else [])]
    rows += [[p.get("when") or "[Agent to add: when]", p.get("what") or "[Agent to add: step]"] + ([p.get("you_see") or ""] if sees else []) for p in plan]
    table(s, rows, M, TOP, CW, [2.1, 5, 2.8] if sees else [2.1, 7.8], size=14, room=4.7, tall=.62)
    box(s, M, 6.4, CW, .95, fill=PALE)
    text(s, M + .25, 6.5, CW - .5, .3, "Next step", 12, LABEL, bold=True)
    text(s, M + .25, 6.78, CW - .5, .5, need(d, "next_step", "next step"), 13 if same else 15, DARK, bold=True)

    # Why us
    if d.get("bio") or d.get("deals") or d.get("reviews"):
        s = deck.page("Your agent", "Why work with us")
        x = M
        if pics.get("headshot"):
            picture(s, pics["headshot"], M, TOP, 1.7, 2.1)
            x = M + 1.95
        text(s, x, TOP, 5, .3, args.agent, 13 if same else 15, DARK, bold=True)
        text(s, x, TOP + .3, 6, .3, "  ·  ".join(v for v in (d.get("agent_title"), firm or args.broker.strip()) if v), 13 if same else 12, MUTED)
        text(s, x, TOP + .7, W - M - x, 1.4, d.get("bio") or "", 14)
        y = TOP + (2.35 if d.get("bio") or pics.get("headshot") else .85)
        if d.get("deals"):
            y = table(s, [["Deals we closed", "Our side", "Closed"]] + [[v.get("deal", ""), v.get("side", ""), v.get("closed", "")] for v in d["deals"]],
                      M, y, CW, [6.3, 1.8, 1.8], room=2.4) + .3
        for v in (d.get("reviews") or [])[:2]:
            text(s, M, y, CW, .65, f"\"{v.get('text', '')}\"  {v.get('who', '')}", 14, DARK)
            y += .75

    # The fine print
    parts, given = [], d.get("state_parts") or {}
    own = want["interest_line"]
    if own and d.get("no_ownership_interest") is True:  # only after the agent said so
        given = {own["part"]: own["print_if_no"], **given}
    for p in want["must_include"] + (want["must_include_if_a_fee_is_charged"] if fee else []):
        if re.search(r"signature", p, re.I):
            continue  # the signature lines below cover it
        auto = date if p == "Effective date" else args.broker.strip() if p == "Name of the brokerage firm" else None
        parts.append((p, given.get(p) or auto or f"[Agent to add: {p[0].lower() + p[1:]}]"))
    parts += [(k, v) for k, v in given.items() if k not in dict(parts) and k in (d.get("state_parts") or {})]
    if parts:
        s = deck.page("The fine print", "About this opinion")
        y, half, full = [TOP, TOP], (CW - .4) / 2, BOTTOM + .2
        for p, v in parts:
            i = 0 if y[0] <= y[1] else 1
            h = lines_needed(v, half, 12) * 12 * 1.2 / 72 + .05
            head = lines_needed(p, half, 12, True) * 12 * 1.2 / 72 + .05
            if y[i] + head + h > full and max(y) > TOP:
                s, y, i = deck.page("The fine print", "About this opinion"), [TOP, TOP], 0
            text(s, M + i * (half + .4), y[i], half, head, p, 12, DARK, bold=True)
            text(s, M + i * (half + .4), y[i] + head, half, h, v, 12)
            if y[i] + head + h > full:
                too_long.append(p)
            y[i] += head + h + .17
    s = deck.page("The fine print", "What this rests on, and what would change it")
    half = (CW - .4) / 2
    rests = d.get("rests_on") or ["[Agent to add: what this rests on, and what you did not check]"]
    section_text(s, M, TOP, half, 3.0, "This rests on", rests, size=13)
    section_text(s, M + half + .4, TOP, half, 3.0, "This range would change if",
                 d.get("changes") or [f"New {'sales' if sale else 'leases'} close at a different {price}", "A fact in this file changes"], size=13)
    fits = lines_needed(want["statement"], CW, 12) * .2 <= 1.0
    text(s, M, 4.6, CW, 1.0, want["statement"] if fits else "Read the full statement on page 1.", 12, DARK)
    if brand["line"]:
        text(s, M, 5.65, CW, .3, brand["line"], 11, MUTED, least=10)
    for i, who in enumerate(("Agent", "Managing broker")):
        x = M + i * (half + .4)
        text(s, x, 6.2, half, .3, who + (f": {args.agent.strip()}" if i == 0 else ""), 12, DARK, bold=True)
        text(s, x, 6.6, half, .3, "Signature: ____________________________", 12)
        text(s, x, 7.0, half, .3, "License number: ______________  Date: __________", 12)
    deck.prs.save(out)

    bad = sw.check(want, out, deal, [("The agent's range", rng["text"]), ("The address", address), ("The owner's name", owner),
                                     ("The marketing plan part", "marketing plan"), ("The date line", "Good as of")])
    bad += [f"This is too long for its place. Make it shorter: \"{t}\"" for t in too_long]
    if legal_long:
        bad.append("The legal statement does not fit on page 1 of the slides. Never cut or change it. Make the Word file instead.")
    say = [f"Made {out} with {len(deck.prs.slides)} slides."]
    say += ["FAIL. It is not ready for the owner."] + ["- " + b for b in bad] if bad else ["PASS"]
    if m["warnings"] + want["warnings"]:
        say += ["Tell the agent:"] + ["- " + w for w in m["warnings"] + want["warnings"]]
    if want["at_hand_over"]:
        say += ["When you hand it over, say:"] + ["- " + w for w in want["at_hand_over"]]
    return (1 if bad else 0), say


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    try:
        src = Path(sys.argv[1])
        rc, say = build(json.loads(src.read_text(encoding="utf-8-sig")), sys.argv[2], src.resolve().parent)
    except KeyError as e:
        rc, say = 2, [f"STOP: this fact is missing: {e}"]
    except (pm.Bad, OSError, ValueError) as e:
        rc, say = 2, [f"STOP: {e}"]
    print("\n".join(say))
    return rc


if __name__ == "__main__":
    sys.exit(main())
