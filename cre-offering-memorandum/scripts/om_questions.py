"""Write the list of open questions as a Word file, with a box to tick and room for each answer."""
import zipfile
from xml.sax.saxutils import escape

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
         '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
         '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
PARTS = ("[Content_Types].xml", "_rels/.rels", "word/_rels/document.xml.rels", "word/styles.xml", "word/document.xml")
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RELS = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="%s" Target="%s"/></Relationships>'


def styles(color):
    def style(sid, name, size, extra="", para=""):
        return (f'<w:style w:type="paragraph" w:styleId="{sid}"{" w:default=" + chr(34) + "1" + chr(34) if sid == "Normal" else ""}><w:name w:val="{name}"/>'
                f'<w:pPr>{para}</w:pPr><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>{extra}<w:sz w:val="{size * 2}"/></w:rPr></w:style>')
    head = f'<w:b/><w:color w:val="{color}"/>'
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}>' + style("Normal", "Normal", 11, para='<w:spacing w:after="80"/>')
            + style("Title", "Title", 20, head, '<w:spacing w:after="120"/>') + style("Heading1", "heading 1", 14, head, '<w:keepNext/><w:spacing w:before="280" w:after="100"/><w:outlineLvl w:val="0"/>') + '</w:styles>')


def para(text, style="", bold=False, keep=False, line=False):
    p = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:keepNext/>" if keep else "")
    p += '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="999999"/></w:pBdr><w:spacing w:before="160" w:after="160"/>' if line else ""
    return f'<w:p><w:pPr>{p}</w:pPr><w:r><w:rPr>{"<w:b/>" if bold else ""}</w:rPr><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def untouched(path):
    """True when no person saved this file. Word and other programs add parts of their own to a file that they save."""
    with zipfile.ZipFile(path) as z:
        return set(z.namelist()) == set(PARTS)


def write(path, prop, asks, color):
    """asks: [(who can answer, question, why it matters)]"""
    groups = {}
    for who, question, why in asks:
        groups.setdefault(who, []).append((question, why))
    body = [para(f"{prop}: open questions", "Title"), para("Tick the box when you have the answer. Write the answer on the line.")]
    for who, rows in groups.items():
        body.append(para(who, "Heading1"))
        for question, why in rows:
            body.append(para("\u2610  " + question, bold=True, keep=True))
            if why:
                body.append(para("Why it matters: " + why, keep=True))
            body.append(para("Answer: ", line=True))
    page = '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" w:header="600" w:footer="600" w:gutter="0"/></w:sectPr>'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, words in zip(PARTS, (TYPES, RELS % (REL + "/officeDocument", "word/document.xml"), RELS % (REL + "/styles", "styles.xml"), styles(color),
                                       f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{"".join(body)}{page}</w:body></w:document>')):
            z.writestr(name, words)
