"""Measure text the way Calibri prints it, so it can be made to fit its box. No font file is needed."""
import json
import re
from pathlib import Path

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
LINE = 1.22  # Calibri's line height, in font sizes
PT = 12700  # EMU in a point
WIDTHS = {k: {c: w / 2048 for c, w in v.items()} for k, v in json.loads(
    (Path(__file__).resolve().parent.parent / "assets" / "calibri-widths.json").read_text(encoding="utf-8")).items()}


def width(text, size, bold=False):
    table = WIDTHS["bold" if bold else "regular"]
    return sum(table.get(c, 1.0) for c in text) * size  # a letter not in the table counts as very wide


def wrap(runs, room):
    """runs: [(text, size, bold)]. Return the font size of each printed line."""
    rows, left, tall = [], 0, max([s for _, s, _ in runs] or [12])
    for text, size, bold in runs:
        for piece in re.findall(r"\S+|\s+", text):
            w = width(piece, size, bold)
            if left + w > room and left and not piece.isspace():
                rows.append(tall)
                left = 0
            while w > room > 0:  # one word that is longer than the line
                rows.append(size)
                w -= room
            left += w
            tall = size if left == w else max(tall, size)
    return rows + [tall]


def lines(text, room, size, bold=False):
    return len(wrap([(text, size, bold)], room))


def points(el, tag, default=0):
    x = el.find(f"{A}{tag}/{A}spcPts") if el is not None else None
    return int(x.get("val")) / 100 if x is not None else default


def paragraph(p, room):
    """Height of one python-pptx paragraph, in points."""
    pr = p._p.find(A + "pPr")
    indent = int(pr.get("marL") or 0) / PT if pr is not None else 0
    runs = [(r.text, r.font.size.pt if r.font.size else 18, bool(r.font.bold)) for r in p.runs]
    if not runs:
        end = p._p.find(A + "endParaRPr")
        runs = [("", int(end.get("sz")) / 100 if end is not None and end.get("sz") else 12, False)]
    pct = pr.find(f"{A}lnSpc/{A}spcPct") if pr is not None else None
    spread = int(pct.get("val")) / 100000 if pct is not None else 1
    return sum(s * LINE * spread for s in wrap(runs, room - indent)) + points(pr, "spcBef") + points(pr, "spcAft")


def frame_need(frame, box_width):
    """Height a text frame needs, in points, with its margins."""
    side = (frame.margin_left + frame.margin_right) / PT
    return sum(paragraph(p, box_width / PT - side) for p in frame.paragraphs) + (frame.margin_top + frame.margin_bottom) / PT


def fits(shape, slack=1.5):
    return frame_need(shape.text_frame, shape.width) <= shape.height / PT + slack


def shrink(shape, least):
    """Make the text smaller, a little at a time, until it fits. No run goes under `least`. True when it fits."""
    runs = [r for p in shape.text_frame.paragraphs for r in p.runs if r.font.size]
    first = [r.font.size.pt for r in runs]
    for step in range(0, 61):
        part = 1 - step / 100
        for r, size in zip(runs, first):
            new = max(min(size, least), round(size * part * 2) / 2)
            r.font.size = int(new * PT)
        if fits(shape):
            return True
    return False


def table_need(table):
    """Height of each row, in points."""
    out = []
    for row in table.rows:
        need = [frame_need(c.text_frame, w.width) for c, w in zip(row.cells, table.columns)]
        out.append(max([row.height / PT] + need))
    return out
