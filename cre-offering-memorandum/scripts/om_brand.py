"""Put a firm's colors, logos and office line on the base OM template.

The base (assets/om-template.pptx) has one marker color for each job, so a color can change
without touching any other. A logo is never recolored, stretched or redrawn.
"""
import io
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw

from om_math import Bad

ASSETS = Path(__file__).resolve().parent.parent / "assets"
BASE = ASSETS / "om-template.pptx"
FILES = {
    "kw": "KW Commercial OM Template - DO NOT TOUCH.pptx",
    "exp": "eXp Commercial OM Template - DO NOT TOUCH.pptx",
    "svn": "SVN OM Template - DO NOT TOUCH.pptx",
    "cbc": "Coldwell Banker Commercial OM Template - DO NOT TOUCH.pptx",
    "nai": "NAI Global OM Template - DO NOT TOUCH.pptx",
}
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
SITE = "https://www.example.com/your-firm"
MARK = {"stripe": "C2410C", "badge": "C2410D", "subj": "C2410E", "link": "C2410F", "fill": "12202B", "head": "12202C",
        "tint": "F5F3EF", "tint2": "FAF9F7", "subj_tint": "FBE9E1"}


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def png(im):
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def contrast_on_white(h):
    r, g, b = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in (x / 255 for x in rgb(h))]
    return 1.05 / (.2126 * r + .7152 * g + .0722 * b + .05)


def load(key, here="."):
    """One of the five brands by its key, or another firm by its own logo and color."""
    if isinstance(key, dict):
        return own(key, Path(here))
    brands = json.loads((ASSETS / "brands.json").read_text(encoding="utf-8"))
    if key not in brands:
        raise Bad(f"brand must be one of: {', '.join(brands)}. For another firm, give its name, site, logo and color. See references/om-facts.md.")
    b = brands[key]
    for kind in ("header", "footer"):
        b["logo_" + kind] = (ASSETS / "logos" / f"{key}-{kind}.png").read_bytes()
    return b


def own(d, here):
    for k in d:
        if k not in ("name", "site", "logo", "logo_for_dark", "color", "dark_color", "line"):
            raise Bad(f"I do not know the fact \"{k}\" in brand. Allowed: name, site, logo, logo_for_dark, color, dark_color, line.")
    for k in ("name", "site", "logo", "color"):
        if not d.get(k):
            raise Bad(f"I need the firm's {k} (brand.{k}).")
    if not re.match(r"https?://[^\s/]+\.[^\s]+$", d["site"]):
        raise Bad("The firm's site (brand.site) must be a full web address, for example https://www.example.com.")
    color, dark = (str(d.get(k) or "12202B").lstrip("#").upper() for k in ("color", "dark_color"))
    for h in (color, dark):
        if not re.fullmatch("[0-9A-F]{6}", h):
            raise Bad(f"A color has six letters or numbers, for example 145A3C. I got {h}.")
    if contrast_on_white(color) < 3:
        raise Bad("The firm's color is too light. White words on it cannot be read. Ask for a darker color of the firm.")
    if contrast_on_white(dark) < 7:
        raise Bad("dark_color is too light for the top bar. Use a very dark color, or leave it out.")
    words = color if contrast_on_white(color) >= 4.5 else dark
    logos = []
    for k in ("logo", "logo_for_dark"):
        if d.get(k):
            if not (here / d[k]).is_file():
                raise Bad(f"I cannot find the logo \"{d[k]}\".")
            im = Image.open(here / d[k]).convert("RGBA")
            logos.append(im.crop(im.getchannel("A").getbbox() or (0, 0, *im.size)))
    line = " ".join(str(d.get("line") or "").split())
    return {"name": d["name"], "site": d["site"], "header": dark, "stripe": color, "fill": dark, "badge": color, "head": words, "subj": words, "link": words,
            "subj_tint": "%02X%02X%02X" % mix(rgb(color), (255, 255, 255), .88), "tint": "F5F5F5", "tint2": "FAFAFA", "line": line,
            "logo_header": place_logo(logos[-1], (1000, 208), .06, right=True, plate=len(logos) == 1), "logo_footer": place_logo(logos[0], (1269, 303), .02, tall=.57)}


def place_logo(logo, size, pad, right=False, plate=False, tall=1.0):
    """Put a logo on an empty canvas. It keeps its shape and its colors. On the dark bar it gets a white plate."""
    im = Image.new("RGBA", size, (255, 255, 255, 0))
    room_h, edge = int(size[1] * tall), int(size[1] * pad) + (22 if plate else 0)
    k = min((size[0] - 2 * edge) / logo.width, (room_h - 2 * edge) / logo.height)
    logo = logo.resize((max(1, round(logo.width * k)), max(1, round(logo.height * k))), Image.LANCZOS)
    x, y = (size[0] - edge - logo.width if right else edge), (room_h - logo.height) // 2
    if plate:
        ImageDraw.Draw(im).rounded_rectangle((x - 20, y - 16, x + logo.width + 20, y + logo.height + 16), 14, fill=(255, 255, 255, 255))
    im.alpha_composite(logo, (x, y))
    return png(im)


def header_bar(b, size):
    im = Image.new("RGB", size, rgb(b["header"]))
    im.paste(rgb(b["stripe"]), (0, int(size[1] * .92), size[0], size[1]))
    return png(im)


def frame_art(blob, b):
    """The base holds each empty picture frame as a gray mask: black is the background, white is the words."""
    bg, fg = mix(rgb(b["tint"]), rgb(b["header"]), .08), rgb(b["head"])
    mask = Image.open(io.BytesIO(blob)).convert("L")
    return png(Image.merge("RGB", [mask.point([round(x + (y - x) * t / 255) for t in range(256)]) for x, y in zip(bg, fg)]))


def apply_brand(prs, b):
    to, parts = {MARK[k]: b[k] for k in MARK}, {}
    for s in prs.slides:
        for el in s._element.iter(A + "srgbClr"):
            el.set("val", to.get(el.get("val"), el.get("val")))
        for t in s._element.iter(A + "t"):
            if t.text and "{{BRAND_LINE}}" in t.text:
                t.text = t.text.replace(" {{BRAND_LINE}}", " " + b["line"] if b["line"] else "")
        for rel in s.part.rels.values():
            if rel.is_external and rel.target_ref == SITE:
                rel._target = b["site"]
                rel.__dict__["target_ref"] = b["site"]  # python-pptx keeps an old copy here
        for sh in s.shapes:
            if sh.shape_type == 13:
                part = s.part.related_part(sh._element.blipFill.blip.rEmbed)
                parts[part.partname] = (part, sh.name)
    for rel in prs.slide_masters[0].part.rels.values():
        if rel.reltype.endswith("/theme"):  # PowerPoint takes the color of a link from here
            rel.target_part._blob = rel.target_part.blob.replace(MARK["link"].encode(), b["link"].encode())
    for part, name in parts.values():
        if name == "Header bar":
            part._blob = header_bar(b, Image.open(io.BytesIO(part.blob)).size)
        elif name in ("Header logo", "Footer logo"):
            part._blob = b["logo_header" if name == "Header logo" else "logo_footer"]
        elif name.startswith("Frame "):
            part._blob = frame_art(part.blob, b)
