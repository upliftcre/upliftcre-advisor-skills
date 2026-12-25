"""Copy a page and remove a page. A removed page leaves nothing behind in the file."""
import copy
from collections import Counter

from pptx.opc.constants import RELATIONSHIP_TYPE as RT

R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def copy_slide(prs, slide, after=None):
    """Copy `slide` with its pictures and links. The copy goes after `after`, or after `slide`."""
    number_pages(prs)
    new = prs.slides.add_slide(slide.slide_layout)
    old, tree = slide._element.cSld, new.shapes._spTree  # python-pptx keeps hold of this tree, so fill it and do not replace it
    for el in list(tree):
        tree.remove(el)
    for el in old.spTree:
        tree.append(copy.deepcopy(el))
    if old.bg is not None:
        tree.addprevious(copy.deepcopy(old.bg))
    if old.get("name"):
        new._element.cSld.set("name", old.get("name"))
    ids = {}
    for rid, rel in slide.part.rels.items():
        if rel.reltype in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            continue
        ids[rid] = (new.part.rels.get_or_add_ext_rel(rel.reltype, rel.target_ref) if rel.is_external
                    else new.part.rels.get_or_add(rel.reltype, rel.target_part))
    for el in new._element.cSld.iter():
        for k, v in el.attrib.items():
            if k.startswith(R) and v in ids:
                el.set(k, ids[v])
    order = prs.slides._sldIdLst
    entry = order[-1]
    order.remove(entry)
    order.insert(position(prs, after or slide) + 1, entry)
    return new


def number_pages(prs):
    """Give each page its own file name again. python-pptx does this once; after that, a new page can take the name
    of an old one, and one of the two is lost when the file is saved."""
    prs.part.rename_slide_parts([s.rId for s in prs.slides._sldIdLst])


def position(prs, slide):
    return next(i for i, s in enumerate(prs.slides) if s.part is slide.part)


def drop_slide(prs, slide):
    entry = prs.slides._sldIdLst[position(prs, slide)]
    prs.part.drop_rel(entry.rId)
    prs.slides._sldIdLst.remove(entry)
    number_pages(prs)


A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def set_text(p, text):
    """Put `text` in a paragraph and keep the look of its first run."""
    first = p.runs[0] if p.runs else p.add_run()
    for r in p.runs[1:]:
        p._p.remove(r._r)
    first.text = text
    return first


def set_lines(frame, lines):
    """One paragraph a line. Extra paragraphs go away; new ones copy the look of the last one."""
    ps = list(frame.paragraphs)
    while len(ps) < len(lines):
        ps[-1]._p.addnext(copy.deepcopy(ps[-1]._p))
        ps = list(frame.paragraphs)
    for p, line in zip(ps, lines):
        set_text(p, line)
    for p in ps[max(len(lines), 1):]:
        frame._txBody.remove(p._p)


def fill_of(cell):
    c = cell._tc.tcPr.find(f"{A}solidFill/{A}srgbClr") if cell._tc.tcPr is not None else None
    return c.get("val") if c is not None else None


def set_table(table, head, rows, widths, align=None, space=None):
    """Fill a table and keep its look. A row is a list, or ("strong", list), or ("head", list).

    The template's first row shows the head look. Its two most used other colors are the plain rows. The color that is left is the strong look.
    Columns are cut or copied to match `head`. `align` has one letter a column: l, r or c. `space` is the height for all rows.
    """
    grid, trs = table._tbl.tblGrid, list(table._tbl.tr_lst)
    total, tall = sum(c.width for c in table.columns), table.rows[0].height
    size = next(r.font.size for c in table.rows[0].cells for p in c.text_frame.paragraphs for r in p.runs)
    for tr in trs:
        while len(tr.tc_lst) > len(head):
            tr.remove(tr.tc_lst[-1])
        while len(tr.tc_lst) < len(head):
            tr.tc_lst[-1].addnext(copy.deepcopy(tr.tc_lst[-1]))
    while len(grid.gridCol_lst) > len(head):
        grid.remove(grid.gridCol_lst[-1])
    while len(grid.gridCol_lst) < len(head):
        grid.gridCol_lst[-1].addnext(copy.deepcopy(grid.gridCol_lst[-1]))
    for col, w in zip(table.columns, widths):
        col.width = int(total * w / sum(widths))
    fills = [fill_of(row.cells[0]) for row in table.rows]
    light = [f for f, _ in Counter(f for f in fills if f != fills[0]).most_common(2)]
    looks = {"head": [trs[0]], "plain": [trs[fills.index(f)] for f in light], "strong": [trs[next(i for i, f in enumerate(fills) if f not in (fills[0], *light))]]}
    rows, plain = [r if isinstance(r, tuple) else ("plain", r) for r in rows], 0
    new = []
    for look, words in [("head", head), *rows]:
        plain = plain + 1 if look == "plain" else 0
        new.append((copy.deepcopy(looks[look][(plain - 1) % len(looks[look])]), look, words))
    for tr in trs:
        table._tbl.remove(tr)
    for tr, _, _ in new:
        table._tbl.append(tr)
    align = {"l": "l", "r": "r", "c": "ctr"}, align or "l" + "r" * (len(head) - 1)
    for row, (_, look, words) in zip(table.rows, new):
        row.height = int(min(tall, space / len(new))) if space else tall
        for cell, text, a in zip(row.cells, words, align[1]):
            p = cell.text_frame.paragraphs[0]
            r = set_text(p, str(text))
            r.font.size, r.font.bold = size, look != "plain"
            p._p.get_or_add_pPr().set("algn", align[0][a])
