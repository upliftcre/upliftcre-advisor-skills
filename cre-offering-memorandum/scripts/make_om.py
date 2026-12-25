"""Make an offering memorandum (OM) from one facts file, then open it again and check it.

  python make_om.py om.json "Short name OM.pptx"
  python make_om.py om.json "Short name OM.pptx" --type private     the same facts, for the other kind of OM
  python make_om.py om.json "Short name OM.pptx" --check            only check a file that a person changed

The facts are in references/om-facts.md. Exit code: 0 pass, 1 made but not ready, 2 a fact is wrong or missing
(no file), 3 this computer cannot run it.
"""
import argparse
import datetime
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from lxml import etree
    from PIL import Image, ImageOps
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    from pptx.util import Pt
except ImportError as e:
    print(f"STOP  I cannot make the OM here: the tool \"{e.name}\" is not installed. Try: pip install python-pptx Pillow")
    sys.exit(3)

import om_brand
import om_check
import om_facts
import om_fit
import om_math as m
import om_questions
from om_check import INCH
from om_slides import A, R, copy_slide, drop_slide, set_lines, set_table, set_text

LEAST = {"Title": 14, "Cover facts": 9, "Cover text": 9.5, "Price words": 14, "Opportunity": 10.5, "Highlights": 10, "Considerations": 10, "Bio": 11,
         "Agent card": 9, "Legal words": 9, "Footer contact": 8, "Team line": 7, "Source": 7, "Ring line": 9}
AREA = (.13, .99, 10.74, 6.12)  # the space between the top bar and the bottom line, in inches


class Result:
    def __init__(self, code=0, path=None, problems=(), notes=(), say=(), pages=0):
        self.code, self.path, self.problems, self.notes, self.say, self.pages = code, path, list(problems), list(notes), list(say), pages


class Job:
    """The deck in the making, with what is still open."""

    def __init__(self, f, here):
        self.f, self.here, self.asks, self.notes = f, here, [], []
        self.prs = Presentation(str(om_brand.BASE))
        om_brand.apply_brand(self.prs, f["brand"])
        self.page = {s._element.cSld.get("name"): s for s in self.prs.slides}

    def ask(self, who, question, why):
        if (who, question, why) not in self.asks:
            self.asks.append((who, question, why))

    def drop(self, name):
        if name in self.page:
            drop_slide(self.prs, self.page.pop(name))


def on(slide, name):
    return next((s for s in slide.shapes if s.name == name), None)


def remove(shape):
    if shape is not None:
        shape._element.getparent().remove(shape._element)


# ---- pictures

def pdf_pages(path):
    """Each page of a PDF as a picture, with the first tool that this computer has."""
    try:
        import pypdfium2
        return [p.render(scale=200 / 72).to_pil() for p in pypdfium2.PdfDocument(str(path))]
    except ImportError:
        pass
    try:
        import fitz
        return [Image.open(io.BytesIO(p.get_pixmap(dpi=200).tobytes("png"))) for p in fitz.open(str(path))]
    except ImportError:
        pass
    if shutil.which("pdftoppm"):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["pdftoppm", "-r", "200", "-png", str(path), str(Path(d) / "p")], check=True, capture_output=True)
            return [Image.open(io.BytesIO(x.read_bytes())) for x in sorted(Path(d).glob("p*.png"))]
    raise m.Bad(f"I cannot turn the PDF \"{Path(path).name}\" into a picture here. Save its page as a PNG or JPG first.")


def open_picture(path):
    try:
        im = ImageOps.exif_transpose(Image.open(path))
        im.load()
    except Exception:
        raise m.Bad(f"I cannot open the picture \"{Path(path).name}\". Save it as a JPG or PNG first.") from None
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        white = Image.new("RGBA", im.size, "white")
        white.alpha_composite(im)
        im = white
    return im.convert("RGB")


def put_picture(slide, shape, im, words, area=None):
    """Fill a frame. With `area` the whole picture shows and the frame takes its shape; else the edges are cut to fit."""
    crop = (0, 0, *im.size)
    if area:
        l, t, w, h = (int(v * INCH) for v in area)
        k = min(w / im.width, h / im.height)
        shape.width, shape.height = int(im.width * k), int(im.height * k)
        shape.left, shape.top = l + (w - shape.width) // 2, t + (h - shape.height) // 2
    else:
        want = shape.width / shape.height
        w, h = (min(im.width, round(im.height * want)), min(im.height, round(im.width / want)))
        x, y = (im.width - w) // 2, (im.height - h) // 2
        crop = (x, y, x + w, y + h)
        im = im.crop(crop)
    most = int(shape.width / INCH * 200)
    if im.width > most:
        im = im.resize((most, max(1, round(most * shape.height / shape.width))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88, optimize=True)
    blip, fill = shape._element.blipFill.blip, shape._element.blipFill
    old = blip.rEmbed
    for cut in fill.findall(A + "srcRect"):
        fill.remove(cut)
    blip.set(R + "embed", slide.part.get_or_add_image_part(buf)[1])
    slide.part.drop_rel(old)
    shape._element.nvPicPr.cNvPr.set("descr", words)
    return crop


def picture_or_ask(job, slide, frame, path, words, question, why, who="Agent", area=None):
    shape = on(slide, frame)
    if not path:
        shape._element.nvPicPr.cNvPr.set("descr", "Empty frame: " + words)
        job.ask(who, question, why)
        return None
    return put_picture(slide, shape, open_picture(job.here / path), words, area)


def photo_places(n):
    """Even places for 1 to 6 photos."""
    left, top, wide, high = AREA
    gap, cols = .09, 1 if n == 1 else 2 if n < 5 else 3
    rows = [cols] * (n // cols) + ([n % cols] if n % cols else [])
    w = (wide - gap * (cols - 1)) / cols
    h = min((high - gap * (len(rows) - 1)) / len(rows), w * .87)
    y = top + (high - h * len(rows) - gap * (len(rows) - 1)) / 2
    for r, c in enumerate(rows):
        x = left + (wide - w * c - gap * (c - 1)) / 2
        for i in range(c):
            yield x + i * (w + gap), y + r * (h + gap), w, h


def photos(job):
    got = job.f["pictures"].get("photos") or []
    if len(got) < 7:
        job.drop("photos_2")
    if not got:
        return job.ask("Agent", "Please send 6 to 12 photos of the property.", "Buyers look at the photos first.")
    for page, some in (("photos_1", got[:6]), ("photos_2", got[6:])):
        if not some:
            continue
        s = job.page[page]
        frames = sorted((x for x in s.shapes if x.name.startswith("Frame ")), key=lambda x: int(x.name.split("_")[1]))
        for x in frames[len(some):]:
            remove(x)
        for x in [x for x in s.shapes if x.shape_type == 1 and INCH < x.top < 6 * INCH]:
            remove(x)  # old empty boxes behind the photos
        for i, (x, path, at) in enumerate(zip(frames, some, photo_places(len(some))), 1 if page == "photos_1" else 7):
            x.left, x.top, x.width, x.height = (int(v * INCH) for v in at)
            put_picture(s, x, open_picture(job.here / path), f"Photo {i} of {job.f['property']['name']}")
        clean_links(s)


def map_labels(job, slide, crop):
    frame, b = on(slide, "Frame area_map"), job.f["brand"]
    size = open_picture(job.here / job.f["pictures"]["area_map"]).size
    for i, d in enumerate(job.f["area_labels"], 1):
        words = om_facts.clean(d.get("text"))
        x, y = ((m.number(d.get(k), f"The map label \"{words}\": {k}") / 100 * n - lo) / (hi - lo) for k, n, lo, hi in (("x", size[0], crop[0], crop[2]), ("y", size[1], crop[1], crop[3])))
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise m.Bad(f"The map label \"{words}\" is not on the picture. x and y go from 0 to 100, from the left and from the top.")
        pt = 14 if d.get("subject") else 12
        w, h = int((om_fit.width(words, pt, True) + 18) * om_fit.PT), int(pt * 1.9 * om_fit.PT)
        left = min(max(frame.left + int(x * frame.width) - w // 2, frame.left + 40000), frame.left + frame.width - w - 40000)
        top = min(max(frame.top + int(y * frame.height) - h // 2, frame.top + 40000), frame.top + frame.height - h - 40000)
        box = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, w, h)
        box.name, box.shadow.inherit = f"Map label {i}", False
        box.fill.solid()
        box.fill.fore_color.rgb = RGBColor.from_string(b["badge"] if d.get("subject") else "FFFFFF")
        box.line.color.rgb, box.line.width = RGBColor.from_string(b["badge"] if d.get("subject") else b["head"]), Pt(1)
        t = box.text_frame
        t.margin_left = t.margin_right = t.margin_top = t.margin_bottom = 0
        t.word_wrap = False
        r = t.paragraphs[0].add_run()
        r.text, r.font.size, r.font.bold, r.font.name = words, Pt(pt), True, "Calibri"
        r.font.color.rgb = RGBColor.from_string("FFFFFF" if d.get("subject") else b["head"])
        t.paragraphs[0].alignment = 2


# ---- words

def fill(slide, values):
    """Put the facts in the marked places. A place with a hint after it is replaced as a whole."""
    for _, p in om_check.paragraphs(slide):
        for r in p.runs:
            hint = re.match(r"\{\{(\w+)\}\}  [A-Za-z]", r.text)
            if hint:
                r.text = str(values[hint[1]])
            elif "{{" in r.text:
                r.text = re.sub(r"\{\{(\w+)\}\}", lambda k: str(values[k[1]]), r.text)
                r.text = re.sub(r"(?<=\w)  (?=\()", " ", r.text)  # an address with no ZIP code


def set_parts(shape, texts):
    set_lines(shape.text_frame, texts)
    for p in shape.text_frame.paragraphs:
        p.space_after = Pt(7)


def tiles(slide, names, rows):
    """Fill a row of tiles. Empty ones go away and the rest share the space."""
    boxes = [on(slide, n) for n in names]
    left, end, gap = boxes[0].left, boxes[-1].left + boxes[-1].width, boxes[1].left - boxes[0].left - boxes[0].width
    keep = [(b, r) for b, r in zip(boxes, rows) if r]
    for b, r in zip(boxes, rows):
        if not r:
            remove(b)
    for i, (b, r) in enumerate(keep):
        w = (end - left - gap * (len(keep) - 1)) // len(keep)
        b.left, b.width = left + i * (w + gap), w
        ps = b.text_frame.paragraphs
        for p, text in zip(ps, r):
            set_text(p, om_facts.clean(text))
        for p in ps[len(r):]:
            b.text_frame._txBody.remove(p._p)


def link(run, slide, url):
    h = run._r.rPr.find(A + "hlinkClick")
    h.set(R + "id", slide.part.relate_to(url, RT.HYPERLINK, is_external=True))


def clean_links(slide):
    """Take out links and pictures that the page does not use any more."""
    used = {v for el in slide._element.iter() for k, v in el.attrib.items() if k.startswith(R)}
    for rid, rel in list(slide.part.rels.items()):
        if rid not in used and rel.reltype in (RT.HYPERLINK, RT.IMAGE):
            slide.part.rels.pop(rid)


def one_line_each(box, least):
    """Make all text in the box smaller by the same share, until each paragraph is one line. Never under `least` points."""
    t = box.text_frame
    room = (box.width - t.margin_left - t.margin_right) / om_fit.PT
    runs = [r for p in t.paragraphs for r in p.runs]
    need = max(sum(om_fit.width(r.text, r.font.size.pt, bool(r.font.bold)) for r in p.runs) for p in t.paragraphs)
    size = max(r.font.size.pt for r in runs)
    for r in runs:
        r.font.size = Pt(max(least, int(min(1, room * .98 / need) * size * 2) / 2))


def footer(slide, f):
    from copy import deepcopy
    box, o = on(slide, "Footer contact"), f["office"]
    ps = box.text_frame.paragraphs

    def tel(a):
        return "tel:" + re.sub(r"(?!^\+)\D", "", a["phone"])
    if len(f["agents"]) == 1:
        a = f["agents"][0]
        set_text(ps[0], a["name"])
        set_text(ps[1], "  |  ".join(filter(None, (a["title"], a["license"])))) if a["title"] or a["license"] else box.text_frame._txBody.remove(ps[1]._p)
        ps[2].runs[0].text, ps[2].runs[1].text = o["legal_name"], f"  |  Office {o['phone']}"
        contact = [(ps[3], a)]
    else:  # the brokerage first, then one line for each agent
        lead = deepcopy(ps[0].runs[0]._r)
        box.text_frame._txBody.remove(ps[0]._p)
        box.text_frame._txBody.remove(ps[1]._p)
        first, row = box.text_frame.paragraphs
        first.runs[0].text, first.runs[1].text = o["legal_name"], f"  |  Office {o['phone']}"
        extra = [deepcopy(row._p) for _ in f["agents"][1:]]
        for el in reversed(extra):
            row._p.addnext(el)
        contact = list(zip(box.text_frame.paragraphs[1:], f["agents"]))
        for p, a in contact:
            name, mid = deepcopy(lead), deepcopy(p.runs[1]._r)
            p.runs[0]._r.addprevious(name)
            p.runs[1]._r.addprevious(mid)
            p.runs[0].text, p.runs[1].text = a["name"], (f", {a['license']}" if a["license"] else "") + "  |  "
    for p, a in contact:
        phone, mail = p.runs[-3], p.runs[-1]
        phone.text, mail.text = a["phone"], a["email"]
        link(phone, slide, tel(a))
        link(mail, slide, "mailto:" + a["email"])
    if len(f["agents"]) > 1:
        logo, right = on(slide, "Footer logo"), box.left + box.width
        box.left = logo.left + logo.width + int(.12 * INCH)
        box.width = right - box.left
        one_line_each(box, 8)
    line = on(slide, "Team line")
    words = "  |  ".join(filter(None, map(om_facts.clean, (f.get("team"), f.get("website")))))
    set_text(line.text_frame.paragraphs[0], words) if words else remove(line)
    clean_links(slide)


# ---- pages

def front(job):
    f, p = job.f, job.f["property"]
    unit, size, price = p["unit"], p.get("size"), p.get("price")
    label = p["size_label"] or {"SF": "Building SF", "acre": "Acres"}.get(unit, m.unit_word(unit).capitalize())
    if size is None:
        job.ask("Agent", "How big is the property?", "The size is on the cover, and code needs it for the price per " + unit + ".")
    if price is None and not p["price_words"]:
        job.ask("Agent", "What is the asking price?", "The OM says PRICE TBD until you set it.")
    if not p["zoning"]:
        job.ask("City zoning office", "What is the zoning?", "Buyers ask first what they may build or run there.")
    ppu = m.money(price / size) if price and size else None
    per = [ppu, f"Price / {unit}"] if ppu else p.get("instead_of_price_per_unit") or ([] if p["price_words"] else ["TBD", f"Price / {unit}"])
    v = {"HEADLINE": p["headline"], "PRICE": m.money(price) if price else (p["price_words"] or "PRICE TBD").upper(), "SIZE": m.count(size) if size else "TBD", "SIZE_LABEL": label.upper(),
         "ZONING": p["zoning"] or "TBD", "PPU": str(per[0]) if per else "", "PPU_LABEL": str(per[1]).upper() if per else "", "ADDRESS": p["address"], "CITY": p["city"], "STATE": p["state"], "ZIP": p["zip"],
         "COUNTY": p["county"], "UNIT": unit, "SIZE_AND_UNIT": m.size_words(size, unit) if size else "size TBD", "PRIVATE_BADGE": "CONFIDENTIAL", "TEAM_NAME": om_facts.clean(f.get("team")) or f["office"]["legal_name"],
         "BROKERAGE_LEGAL_NAME": f["office"]["legal_name"], "BROKERAGE_LICENSE": f["office"]["license"], "COVER_SUMMARY": om_facts.clean(f.get("cover_summary")) or "TBD",
         "PRIVATE_OM_WORDS": "It is confidential and may not be copied or shared with anyone other than the recipient's advisors without the broker's written consent."}
    if v["COVER_SUMMARY"] == "TBD":
        job.ask("Agent", "What is the story of the property in three or four sentences?", "It goes on the cover.")
    job.v, job.price = v, price
    bare = [x["name"] for x in f["agents"] if not x["license"]] + [f["office"]["legal_name"]] * (not f["office"]["license"])
    if bare:
        job.notes.append(f"There is no license number for {', '.join(bare)}. Some states want it in every ad. Ask the agent.")
    if p["type"] not in ("land", "special use", "business") and not f["rent_roll"] and not f["income"]:
        job.notes.append("This OM has no rent roll page and no income page. If somebody pays rent there, ask the agent for the rent roll and the income.")

    cover = job.page["cover"]
    if not f["private"]:
        remove(on(cover, "Private badge"))
    else:
        badge = on(cover, "Private badge")
        for r in badge.text_frame.paragraphs[0].runs[1:]:
            r._r.getparent().remove(r._r)
        badge.height = int(.42 * INCH)
    fill(cover, v)
    if not per:  # "Call for offers" has no price per unit
        for x in on(cover, "Cover facts").text_frame.paragraphs[4:]:
            x._p.getparent().remove(x._p)
    where = on(cover, "Cover text").text_frame.paragraphs[0].runs[1]
    if not p["county"]:
        where.text = where.text.replace(" ( County)", "")
    elif re.search(r" (parish|borough|municipality|census area)$", p["county"], re.I):  # Louisiana and Alaska have no counties
        where.text = where.text.replace(" County)", ")")
    picture_or_ask(job, cover, "Frame cover", f["pictures"].get("cover"), f"Cover photo of {p['name']}", "Please send the best photo of the property for the cover.", "A drone photo is best. It sells the property first.")


def glance(job):
    f, s, v = job.f, job.page["glance"], job.v
    set_stats = [[v["PRICE"].replace("PRICE TBD", "TBD"), "Asking price"], [v["SIZE"], v["SIZE_LABEL"].title().replace("Sf", "SF")], [v["PPU"], v["PPU_LABEL"].capitalize().replace(" sf", " SF")] if v["PPU"] else None, [v["ZONING"], "Zoning"]]
    tiles(s, [f"Tile {i}" for i in range(1, 5)], set_stats)
    if len(f["stats"]) < 4:
        job.notes.append(f"Page 2 has room for {4 - len(f['stats'])} more short facts (year built, frontage, traffic, parking).")
    tiles(s, [f"Tile {i}" for i in range(5, 9)], (f["stats"] + [None] * 4)[:4])
    text, why = om_facts.parts(f.get("opportunity")), om_facts.clean(f["reason_for_sale"].get("text"))
    if not text:
        job.ask("Agent", "What makes this property worth a look?", "It is the main text on page 2.")
    if why and f["reason_for_sale"].get("owner_said_yes") is True:
        text.append(why)
    elif why:
        job.notes.append("I left the reason for the sale out of the OM. The owner has not said yes.")
    set_parts(on(s, "Opportunity"), text or ["TBD"])


def highlights(job):
    f, box = job.f, on(job.page["highlights"], "Highlights")
    if not f["highlights"]:
        job.ask("Agent", "What are the best things about this property?", "They go on the highlights page.")
    left = {"HIGHLIGHT": list(map(om_facts.clean, f["highlights"] or ["TBD"])), "LOCATION": list(map(om_facts.clean, f["location_highlights"]))}
    for p in list(box.text_frame.paragraphs):
        k = re.match(r"\{\{(HIGHLIGHT|LOCATION)_\d+\}\}", p.text)
        if k and left[k[1]]:
            set_text(p, left[k[1]].pop(0))
        elif k or (not f["location_highlights"] and p.text.strip() in ("", "LOCATION HIGHLIGHTS")):
            box.text_frame._txBody.remove(p._p)
    p = f["property"]
    picture_or_ask(job, job.page["highlights"], "Frame location_map", f["pictures"].get("location_map"), f"Map of where {p['name']} is", "Please send a road map with the property marked.", "It goes on the highlights page.")


def uses(job):
    f, s = job.f, job.page["uses"]
    leased, sale = bool(f["rent_roll"]), f["property"]["type"] == "business"
    if leased or sale:
        set_text(on(s, "Title").text_frame.paragraphs[0], "BEST USE & BUYER FIT" if sale else "INVESTMENT HIGHLIGHTS")
        head = next(x for x in s.shapes if x.has_text_frame and x.text_frame.text.startswith("What the site"))
        set_text(head.text_frame.paragraphs[0], "Who this fits" if sale else "Why a buyer wants it")
        set_text(on(s, "Uses note").text_frame.paragraphs[0], "Broker's opinion based on available information. Not a promise of income or value.")
    small = ("PRIMARY", "SECONDARY", "VALUE ADD") if leased or sale else ("PRIMARY USE", "SECONDARY USE", "VALUE ADD")
    if not f["uses"]:
        return job.drop("uses"), job.notes.append("There is no page about the best uses. Nobody gave me any.")
    tiles(s, ["Use 1", "Use 2", "Use 3"], [[w, u.get("title"), u.get("text")] for w, u in zip(small, f["uses"])] + [None] * (3 - len(f["uses"])))
    if f["considerations"]:
        set_lines(on(s, "Considerations").text_frame, list(map(om_facts.clean, f["considerations"])))
    else:
        remove(on(s, "Considerations"))
        remove(next(x for x in s.shapes if x.has_text_frame and x.text_frame.text.startswith("What a buyer")))


def fit_table(table, space):
    """Make the table's text smaller until all rows fit in `space` (in points). True when it fits."""
    runs = [r for row in table.rows for c in row.cells for p in c.text_frame.paragraphs for r in p.runs]
    for size in (11, 10.5, 10, 9.5, 9, 8.5):
        for r in runs:
            r.font.size = Pt(size)
        for row in table.rows:
            row.height = 0
        need = om_fit.table_need(table)
        if sum(need) <= space:
            each = min(30.2, (space - sum(need)) / len(need) + min(need))
            for row, n in zip(table.rows, need):
                row.height = int(max(n, each) * om_fit.PT)
            while sum(r.height for r in table.rows) > space * om_fit.PT + 9:
                over = sum(r.height for r in table.rows) - space * om_fit.PT
                loose = [(r, r.height - n * om_fit.PT) for r, n in zip(table.rows, need) if r.height - n * om_fit.PT > 1]
                for r, room in loose:
                    r.height = int(r.height - min(room, over / len(loose) + 1))
            return True
    return False


SPACE = 4.16 * 72  # the height for a table under three tiles, in points


def when(v):
    v = str(v or "")
    try:
        return datetime.date.fromisoformat(v).strftime("%b %Y")
    except ValueError:
        return om_facts.clean(v).capitalize()


def day(v):
    d = datetime.date.fromisoformat(v)
    return f"{d:%B} {d.day}, {d.year}"


def either(words):
    return " or ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def rent_roll(job):
    f, d, may = job.f, job.f["rent_roll"], job.f["may"]
    calc, unit, total = d["math"], job.f["property"]["unit"], job.f["rent_roll"]["math"]["total"]
    full, count = m.percent(round(calc["occupancy"], 1)), None
    if d.get("units"):
        cols = [("Unit type", 2.6, True, lambda u: u.get("type")), ("Units", 1, True, lambda u: m.count(u["count"])), ("Average size", 1.4, True, lambda u: m.count(u["size"]) + " SF" if u.get("size") else ""),
                ("Rent a month", 1.6, may["rents"], lambda u: m.money(u["rent_a_month"]) if u.get("rent_a_month") else ""),
                ("Market rent", 1.5, may["rents"] and any(u.get("market_rent_a_month") for u in d["units"]), lambda u: m.money(u["market_rent_a_month"]) if u.get("market_rent_a_month") else ""),
                ("Occupied", 1.2, may["occupancy"], lambda u: m.count(u["occupied"]))]
        rows, sums = d["units"], {"Unit type": "Total", "Units": m.count(total), "Occupied": m.count(calc["leased"])}
        first = [full, "Occupied", f"{m.count(calc['leased'])} of {m.count(total)} units"] if may["occupancy"] else [m.count(total), "Units", ""]
        cards = [first, [m.money(calc["average_rent"], False), "Average rent a month", "for occupied units"] if may["rents"] and calc["average_rent"] else None, None]
    else:
        let = [t for t in d["tenants"] if not t.get("vacant")]
        named = may["tenant_names"]
        cols = [("Tenant" if named else "Tenant type", 2.7, True, lambda t: "Vacant" if t.get("vacant") else om_facts.clean(named and t.get("name") or t.get("type")) or "Tenant"),
                ("Size", 1.25, True, lambda t: m.size_words(t["size"], unit if unit != "unit" else "SF")), ("% of building", 1.25, may["occupancy"], lambda t: f"{t['size'] / total * 100:.1f}%"),
                ("Rent a year", 1.3, may["rents"], lambda t: m.money(t["rent_a_year"], False) if t.get("rent_a_year") is not None else ""),
                (f"Rent / {unit}", 1.2, may["rents"], lambda t: m.money(t["rent_a_year"] / t["size"], True) if t.get("rent_a_year") is not None else ""), ("Lease end", 1.2, True, lambda t: when(t.get("lease_end"))),
                ("Options", 1.4, may["rents"] and any(t.get("options") for t in let), lambda t: om_facts.clean(t.get("options")))]
        rows = d["tenants"] if may["occupancy"] else let
        sums = {cols[0][0]: "Total leased", "Size": m.size_words(calc["leased"], unit), "% of building": full, "Rent a year": m.money(calc["rent"], False) if calc["rent"] is not None else ""}
        many = f"{len(let)} tenant" + ("s" if len(let) != 1 else "")
        for t in let:
            who = om_facts.clean(t.get("name") or t.get("type")) or f"the tenant with {m.size_words(t['size'], unit)}"
            if not t.get("lease_end"):
                job.ask("Agent", f"When does the lease of {who} end? Say so if it goes from month to month.", "A buyer plans the income with the lease ends.")
            if named and not t.get("name"):
                job.ask("Agent", f"What is the name of this tenant: {who}?", "The rent roll of a private OM shows the names.")
            if not named and not t.get("type"):
                job.ask("Agent", f"What kind of business is {who}?", "The public OM shows the kind of tenant, not the name.")
        cards = [[full, "Leased", many] if may["occupancy"] else [str(len(let)), "Tenants", ""], [m.size_words(calc["leased"], unit), "Leased space", f"of {m.size_words(total, unit)}"] if may["occupancy"] else None,
                 [f"{calc['years_left']:.1f} years", "Average lease time left", f"weighted by size, from {day(d['as_of'])}"] if calc["years_left"] else
                 [m.money(calc["rent"], False), "Rent a year", "all leases"] if may["rents"] and calc["rent"] else None]
    cols = [c for c in cols if c[2]]
    last = [sums.get(c[0], "") for c in cols] if may["occupancy"] or may["rents"] else None
    table_rows = [[c[3](r) for c in cols] for r in rows]
    source = f"Source: {d['source']}." + (f" Rents: {d['rent_basis']}." if may["rents"] and d["rent_basis"] else "")
    if may["rents"]:
        for who in calc["no_rent"]:
            job.ask("Agent", f"What is the rent of {who}?", "The rent roll page has an empty place, and code cannot add up the rents.")
        if calc["rent"] and not d["rent_basis"] and not d.get("units"):
            job.ask("Agent", "What do the rents include: is each lease NNN, gross or something else?", "A buyer cannot compare rents without it.")
    for n in range(-(-len(table_rows) // 16), len(table_rows) + 1):  # as few pages as the text allows, and never more than 16 lines on one
        size = -(-len(table_rows) // n)
        chunks = [table_rows[i:i + size] for i in range(0, len(table_rows), size)]
        base, pages = job.page["rent_roll"], []
        for i, rows_here in enumerate(chunks):
            s = copy_slide(job.prs, base, pages[-1] if pages else base)
            pages.append(s)
            t = on(s, "Table").table
            set_table(t, [c[0] for c in cols], rows_here + ([("strong", last)] if last and i == len(chunks) - 1 else []), [c[1] for c in cols], "l" + "r" * (len(cols) - 1))
        if all([fit_table(on(s, "Table").table, SPACE) for s in pages]) or size == 1:
            break
        for s in pages:
            drop_slide(job.prs, s)
    for i, s in enumerate(pages, 1):
        tiles(s, ["Tile 1", "Tile 2", "Tile 3"], cards)
        set_text(on(s, "Source").text_frame.paragraphs[0], source)
        if len(pages) > 1:
            set_text(on(s, "Title").text_frame.paragraphs[0], f"RENT ROLL ({i} of {len(pages)})")
        job.page[f"rent_roll {i}"] = s
    job.drop("rent_roll")
    for w in calc["warnings"]:
        job.ask("Agent", w, "The rent roll must match the leases.")
    job.notes += calc["notes"]
    if not f["private"]:
        hid = [om_facts.SEE[k] for k in ("occupancy", "tenant_names", "rents") if not may[k]]
        if hid:
            job.notes.append(f"The public rent roll page does not show {either(hid)}. Nobody said yes to that.")


def income(job):
    f, d = job.f, job.f["income"]
    c, sale, s = d["math"], f["property"]["type"] == "business", job.page["income"]
    ahead = f["private"] and "pro_forma_net" in c
    net = om_facts.clean(d.get("result_name")) or ("Profit before tax and loan payments" if sale else "Net operating income")
    gross = om_facts.clean(d.get("total_name")) or ("Total sales" if sale else "Effective gross income")
    period = om_facts.clean(d.get("period"))
    if not period:
        job.ask("Agent", "Which 12 months do the income numbers cover?", "A buyer checks them against the bank and tax papers.")

    def row(name, now, later):
        return [name, m.money(now, False)] + ([m.money(later, False)] if ahead else [])
    rows = [row(om_facts.clean(r[0]), r[1], r[-1]) for r in d["lines"]] + [("strong", row(gross, c["total_income"], c.get("pro_forma_total_income")))]
    if d.get("expenses"):
        rows += [("head", ["Costs" if sale else "Operating expenses", ""] + [""] * ahead)] + [row(om_facts.clean(r[0]), r[1], r[-1]) for r in d["expenses"]]
        rows += [("strong", row("Total costs" if sale else "Total operating expenses", c["total_expenses"], c.get("pro_forma_total_expenses"))), ("head", row(net, c["net"], c.get("pro_forma_net")))]
    else:
        job.ask("Agent", "What does the owner pay each year (taxes, insurance, repairs, management)?", "Without the expenses there is no net income and no cap rate.")
    t = on(s, "Table").table
    set_table(t, ["Sales" if sale else "Income", period if 0 < len(period) < 40 and not ahead else "Current"] + (["Pro forma (estimate)"] if ahead else []), rows, [5.9, 2.3, 2.3] if ahead else [7, 3.5])
    fit_table(t, SPACE)
    done = bool(d.get("expenses"))
    cap = c["cap_rate"] if done and not sale else None
    tiles(s, ["Tile 1", "Tile 2", "Tile 3"], [[m.money(c["net"], False), net, "a year, before loan payments and income tax"] if done else None,
                                              [m.percent(round(cap, 2)), "Cap rate at the asking price", f"{m.money(c['net'], False)} / {m.money(job.price)}"] if cap else None, [m.money(c["total_income"], False), gross, period]])
    set_text(on(s, "Source").text_frame.paragraphs[0], f"Source: {d['source']}." + (" Pro forma numbers are estimates, not promises." if ahead else "") + " A buyer must check all numbers.")
    for w in c["warnings"]:
        job.ask("Agent", w, "A wrong line changes the net income and the cap rate.")
    if not f["private"] and "pro_forma_net" in c:
        job.notes.append("The forecast (pro forma) numbers are not in the public OM. They go only in the private one.")


def comps(job):
    f, d, s = job.f, job.f["comps"], job.page["comps"]
    c, p, v, unit = d["math"], f["property"], job.v, job.f["property"]["unit"]
    best, sold = c["rows"][0], [re.search(r"(?:19|20)\d\d", str(r.get("sold") or "")) for r in c["rows"]]
    years = sorted({x[0] for x in sold if x})
    span = years[0] if len(years) == 1 else f"{years[0]}-{years[-1]}" if years else ""
    n = len(c["rows"])
    words = "" if job.price else p["price_words"]
    ppu = m.money(job.price / p["size"]) if job.price and p.get("size") else "-" if words else "TBD"
    tiles(s, ["Tile 1", "Tile 2", "Tile 3"], [
        [m.money(best["ppu"]), f"Best comp: {om_facts.clean(best['name'])}", best.get("note") or (f"Sold {best['sold']}" if best.get("sold") else "")],
        [m.money(c["average"]), f"Average price per {unit}", f"{n} sale{'s' if n > 1 else ''}" + (f", {span}" if span else "")],
        [ppu, f"Subject price per {unit}", f"{v['SIZE_AND_UNIT']} at {m.money(job.price)}" if job.price else "The price is not set"] if not words else None])
    rows = [("strong", [f"SUBJECT: {p['address']}", p["county"], "Listed", m.money(job.price) if job.price else words or "TBD", v["SIZE"], ppu, "-"])]
    rows += [[om_facts.clean(r["name"]), om_facts.clean(r.get("county")), om_facts.clean(r.get("sold")), m.money(r["price"]), m.count(round(r["size"], 2) if isinstance(r["size"], float) else r["size"]), m.money(r["ppu"]),
              f"{r['miles']:.1f}" if isinstance(r.get("miles"), (int, float)) else om_facts.clean(r.get("miles"))] for r in c["rows"]]
    bare = [om_facts.clean(r["name"]) for r in c["rows"] if any(r.get(k) in (None, "") for k in ("county", "sold", "miles"))]
    if bare:
        job.notes.append(f"These sales have no date, no county or no distance, so the page has an empty place: {', '.join(bare)}.")
    t = on(s, "Table").table
    set_table(t, ["Property", "County", "Sold", "Price", "Size", f"$/{unit}", "Miles"], rows, [3.46, 1.27, 1.15, 1.5, 1.04, 1.27, .81], "lllrrrr")
    fit_table(t, SPACE)
    set_text(on(s, "Source").text_frame.paragraphs[0], f"Source: {d['source']}. Miles measured straight-line from the subject.")


def people(job):
    d, v = job.f["people"], dict(job.v, DEMOGRAPHICS_SOURCE=job.f["people"]["source"])
    for r in "135":
        x = d["rings"][r]
        for token, k, words in (("POP", "population", lambda n: m.count(round(n))), ("HH", "households", lambda n: m.count(round(n))), ("HHSIZE", "household_size", "{:.2f}".format),
                                ("AGE", "median_age", "{:.1f}".format), ("INCOME", "median_income", lambda n: m.money(n, False)), ("HOMEVAL", "median_home_value", lambda n: m.money(n, False))):
            v[f"{token}_{r}"] = "-" if x[k] is None else words(x[k])
    fill(job.page["people"], v)


def market(job):
    d, s = job.f["market"], job.page["market"]
    cars = [[m.count(t["count"]) if isinstance(t.get("count"), (int, float)) else t.get("count"), t.get("road"), t.get("where")] for t in d.get("traffic") or []]
    grow = [[m.count(d["zip_population"]), f"Population ({d['year']})" if d.get("year") else "Population", d.get("zip_population_note") or f"ZIP code {job.v['ZIP']}"] if d.get("zip_population") else None,
            [m.percent(d["zip_growth"]) if isinstance(d["zip_growth"], (int, float)) else d["zip_growth"], d.get("zip_growth_label") or "Growth", d.get("zip_growth_note") or ""] if d.get("zip_growth") else None,
            [m.count(d["daytime_population"]), "Daytime population", d.get("daytime_note") or "people in the area on workdays"] if d.get("daytime_population") else None]
    for names, rows, head in ((["Traffic 1", "Traffic 2", "Traffic 3"], (cars + [None] * 3)[:3], "Traffic head"), (["Growth 1", "Growth 2", "Growth 3"], grow, "Growth head")):
        tiles(s, names, rows)
        if not any(rows):
            remove(on(s, head))
    fill(s, dict(job.v, MARKET_SOURCES=d["sources"]))


def about(job):
    o = job.f["office"]
    base = job.page["about"]
    pages = [base] + [copy_slide(job.prs, base) for _ in job.f["agents"][1:]]
    for s, a in zip([base] + pages[:0:-1], job.f["agents"]):
        set_lines(on(s, "Agent card").text_frame, [a["name"], a["title"], a["license"], o["legal_name"], f"Office {o['phone']}", a["phone"]])
        for p, empty in zip(on(s, "Agent card").text_frame.paragraphs, (False, not a["title"], not a["license"], False, False, False)):
            if empty:
                p._p.getparent().remove(p._p)
        if not a["bio"]:
            job.ask("Agent", f"Please send a short bio of {a['name']}, three or four sentences.", "Buyers want to know who they call.")
        set_parts(on(s, "Bio"), a["bio"] or ["TBD"])
        picture_or_ask(job, s, "Frame agent_photo", a.get("photo"), f"Photo of {a['name']}", f"Please send a photo of {a['name']}.", "It goes on the About Us page.")
        job.page[f"about {a['name']}"] = s
    job.page.pop("about")


def disclosure(job):
    f, state = job.f, job.f["property"]["state"]
    rule = om_facts.FORMS.get(state)
    forms = [(a, a["form"] if isinstance(a.get("form"), list) else [a["form"]]) if a.get("form") else (a, None) for a in f["agents"]]
    if rule is None:
        job.notes.append(f"I have no rule for {state} about a brokerage disclosure form. Ask your managing broker if one must be in the OM.")
    else:
        job.notes.append(f"{state}: {rule['form'] + '. ' if rule['form'] else ''}{rule['note']} (From {rule['source']}, read on {rule['read_on']}. Rules change. Ask your managing broker if it is still right.)")
    todo = []
    for a, files in forms:
        if files:
            for x in files:
                path = job.here / x
                ims = pdf_pages(path) if path.suffix.lower() == ".pdf" else [open_picture(path)]
                if len(ims) > 6:
                    raise m.Bad(f"The form \"{path.name}\" has {len(ims)} pages. The OM has room for 6. Save only the form as a new file.")
                todo += [(a, im.convert("RGB")) for im in ims]
        elif rule and rule["in_om"]:
            todo.append((a, None))
            job.ask("Agent", f"Please send the {rule['form']} form of {a['name']}.", rule["note"])
    if not todo:
        return job.drop("disclosure")
    base = job.page["disclosure"]
    pages = [base] + [copy_slide(job.prs, base) for _ in todo[1:]]
    for i, (s, (a, im)) in enumerate(zip([base] + pages[:0:-1], todo)):
        words = f"Brokerage disclosure form of {a['name']}"
        if im is None:
            on(s, "Frame disclosure_form")._element.nvPicPr.cNvPr.set("descr", "Empty frame: " + words)
        else:
            put_picture(s, on(s, "Frame disclosure_form"), im, words, (.6, 1.02, 9.8, 6.08))
        job.page[f"disclosure {i}"] = s
    job.page.pop("disclosure")


def legal(job):
    s = job.page["legal"]
    ps = on(s, "Legal words").text_frame.paragraphs
    if job.f["private"]:
        set_text(on(s, "Title").text_frame.paragraphs[0], "CONFIDENTIALITY & DISCLAIMER")
    else:
        next(p for p in ps if p.text.startswith("{{PRIVATE_OM_WORDS}}"))._p.getparent().remove(ps[1]._p)
    fill(s, job.v)
    if not job.f["office"]["license"]:
        for p in on(s, "Legal words").text_frame.paragraphs:
            for r in p.runs:
                r.text = re.sub(r"\.?, license \.", ".", r.text)


def fit(job):
    for s in job.prs.slides:
        for sh in s.shapes:
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            if re.match(r"(Tile|Use|Traffic|Growth) \d", sh.name):
                one_line(sh)
                om_fit.shrink(sh, 8.5)
            elif sh.name in LEAST:
                om_fit.shrink(sh, LEAST[sh.name])


def one_line(sh):
    """A long value in a tile gets a little smaller first, so it stays on one line."""
    room = (sh.width - sh.text_frame.margin_left - sh.text_frame.margin_right) / om_fit.PT
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size and r.font.size.pt >= 15:
                need = om_fit.width(r.text, r.font.size.pt, bool(r.font.bold))
                if need > room * .98 and r.font.size.pt * room * .98 / need >= 14:
                    r.font.size = Pt(int(r.font.size.pt * room * .98 / need * 2) / 2)


# ---- the whole job

def mark(prs):
    """A number made from the pages. If a person changes the file, the number changes. (c14n: an empty cell has one spelling.)"""
    return "made-by-script-" + hashlib.sha1(b"".join(etree.tostring(s._element, method="c14n") for s in prs.slides)).hexdigest()


def ours(path):
    """True for a file that this tool made, that no person changed, and that is not open in another program."""
    try:
        with open(path, "r+b"):
            pass
        if path.suffix == ".docx":
            return om_questions.untouched(path)
        old = Presentation(str(path))
        return old.core_properties.identifier == mark(old)
    except Exception:
        return False


def free_name(path):
    """Never write over a file that a person changed."""
    n, new = 1, path
    while new.exists() and not ours(new):
        n += 1
        new = path.with_name(f"{path.stem} {n}{path.suffix}")
    return new


def build(facts, out, om_type=None, here="."):
    out = Path(out)
    try:
        f = om_facts.read(facts, om_type, here)
        job = Job(f, Path(here))
        steps = {"glance": glance, "highlights": highlights, "uses": uses, "photos": photos, "aerial": None, "area_map": None, "survey": None, "rent_roll": rent_roll, "income": income,
                 "comps": comps, "people": people, "market": market, "about": about, "disclosure": disclosure}
        for s in job.prs.slides:
            footer(s, f)
        front(job)
        legal(job)
        why = {"rent_roll": None, "income": None, "comps": "sale comparables", "people": "the people near the site", "market": "traffic and growth"}
        for name, step in steps.items():
            if name in f["leave_out"]:
                for x in (["photos_1", "photos_2"] if name == "photos" else [name]):
                    job.drop(x)
            elif name in why and not f[name]:
                job.drop(name)
                if why[name]:
                    job.ask("Agent", f"Please send numbers for the page about {why[name]}, or tell me to leave the page out.", "The page is not in the OM now.")
            elif name == "income" and not f["may"]["income"]:
                job.drop(name)
                job.notes.append("The income page is not in the public OM. Nobody said yes to show the income.")
            elif step:
                step(job)
        pics, n = f["pictures"], f["property"]["name"]
        for name, words, question, reason, area in (
                ("aerial", f"Aerial photo of {n} with the property line", "Please send an aerial photo with the property line drawn on it.", "Buyers want to see the shape of the land.", None),
                ("area_map", f"Aerial map of the area near {n}", "Please send a wide aerial photo of the area.", "I put the names of roads and big employers on it.", None),
                ("survey", f"Survey or site plan of {n}", "Please send the survey or the site plan.", "It proves the size and the property line.", AREA)):
            if name in job.page:
                crop = picture_or_ask(job, job.page[name], "Frame " + name, pics.get(name), words, question, reason, area=area)
                if name == "area_map" and crop:
                    map_labels(job, job.page[name], crop)
        fit(job)
        for s in job.prs.slides:
            clean_links(s)
        core = job.prs.core_properties
        core.title, core.author, core.subject = f"{n}: offering memorandum", ", ".join(a["name"] for a in f["agents"]), "Offering memorandum"
        core.last_modified_by, core.keywords, core.comments = core.author, "", ""
        core.identifier = mark(job.prs)
        buf = io.BytesIO()
        job.prs.save(buf)
        faults = om_check.check(io.BytesIO(buf.getvalue()), f)
        job.notes += filter(None, [m.rent_twice(f["rent_roll"].get("math", {}), f["income"])])
    except m.Bad as e:
        return Result(2, problems=str(e).split("\n"))
    problems = [q for _, q, _ in job.asks] + faults
    kind = re.sub(r"( - PRIVATE)?( - DRAFT)?$", "", out.stem) + (" - PRIVATE" if f["private"] else "")
    stem = kind + (" - DRAFT" if problems else "")
    path = free_name(out.with_name(stem + out.suffix))
    path.write_bytes(buf.getvalue())
    say = [f"This OM is private. Give it only to buyers who signed your agreement. Put its PDF in the Deal Room of the listing. Never put it in the Public OM field: that one can show on your website."
           if f["private"] else "This OM is public. Anyone may read it. Put its PDF in the Public OM field of the listing (Documents tab)."]
    asks = job.asks + [(om_facts.clean(q.get("who")) or "Agent", om_facts.clean(q.get("question")), om_facts.clean(q.get("why"))) for q in f["open_questions"]]
    doc = free_name(path.with_name(re.sub(r'[<>:/|?*"\\]', "", n) + " Open Questions.docx"))
    if asks:
        om_questions.write(doc, n, asks, f["brand"]["head"])
        say.append(f"The open questions are in \"{doc.name}\".")
    if path.stem != stem:
        say.append(f"I did not write over \"{stem}{out.suffix}\". A person changed it, or it is open in another program. The new file has a new name.")
    old = [x.name for x in sorted(path.parent.iterdir()) if x not in (path, doc) and x.suffix == path.suffix and re.fullmatch(re.escape(kind) + r"( - DRAFT)?( \d+)?", x.stem)]
    if old:
        say.append(f"The folder still has older files of this OM. Do not send them: {', '.join(old)}.")
    return Result(1 if problems else 0, path, problems, job.notes, say, len(job.prs.slides))


def check_file(facts, path, om_type=None, here="."):
    try:
        return om_check.check(str(path), om_facts.read(facts, om_type, here))
    except m.Bad as e:
        return str(e).split("\n")


def main(argv=None):
    a = argparse.ArgumentParser(description="Make an offering memorandum from a facts file.")
    a.add_argument("facts")
    a.add_argument("out")
    a.add_argument("--type", choices=("public", "private"))
    a.add_argument("--check", action="store_true")
    a = a.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        facts = json.loads(Path(a.facts).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        print(f"STOP  I cannot read {a.facts}: {e}")
        return 2
    here = Path(a.facts).resolve().parent
    if a.check:
        bad = check_file(facts, a.out, a.type, here)
        print(f"{'FAIL' if bad else 'PASS'}  {Path(a.out).name}")
        print("\n".join("- " + b for b in bad))
        return 1 if bad else 0
    r = build(facts, a.out, a.type, here)
    if r.code == 2:
        print("STOP  No file was made. Fix these first:")
    else:
        print(f"{'PASS' if r.code == 0 else 'FAIL'}  {r.path.name}  ({r.pages} pages)" + ("" if r.code == 0 else "  It is a draft. Still open:"))
    print("\n".join("- " + x for x in r.problems))
    for head, rows in (("Tell the agent:", r.notes), ("When you hand it over, say:", r.say)):
        if rows:
            print(head)
            print("\n".join("- " + x for x in rows))
    if r.code < 2:
        print("I checked words, numbers, sizes and names. I cannot see pictures, and I cannot find every way to tell a secret. Look at each page.")
    return r.code


if __name__ == "__main__":
    sys.exit(main())
