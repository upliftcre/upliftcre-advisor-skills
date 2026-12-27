"""Run: python tests/test_state_words.py   (no installs, a few seconds)"""
import argparse
import contextlib
import datetime
import hashlib
import io
import json
import posixpath
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "upliftcre-bov" / "scripts"))
import price_math as pm  # noqa: E402
import state_words as sw  # noqa: E402

RULES = json.loads(sw.RULES.read_text(encoding="utf-8"))
# Fingerprints of the words read on the law pages on 2026-12-24. If one fails, somebody changed
# legal text. Read the source again before you change a fingerprint.
FINGERPRINTS = {
    "TX": "94a54550806e21a1", "CO": "0a3c91b2577446c5", "IL": "1ea6fdbe2d705a95", "NC": "02d5ffc22b04a797", "PA": "9e8e5f3a9831f0eb",
}


# What some states want in the agent line. A state that does not want one of these ignores it.
MORE = {"broker_phone": "212-555-0100", "license_type": "Licensed Real Estate Salesperson", "license_number": "01234567", "fee": "no"}
# What a broker must answer for a state with no row.
OHIO = {"broker_checked": "Pat Broker", "title": "Price Opinion", "broker_chose": "plain-line"}
# Other forms of the words that a state bars. Each one must stop in every place that has words.
OTHER_FORMS = [
    ("PA", "Broker's Price Opinion"), ("PA", "Broker\u2019s Price Opinion"), ("PA", "BROKER'S PRICE OPINION"),
    ("PA", "Brokers' Price Opinions"), ("PA", "Broker's_Price_Opinion"),
    ("PA", "Broker's Opinion of Value"), ("PA", "Brokers Opinion of Fair Market Values"), ("PA", "Broker Opinion of the Property's Current Market Value"),
    ("PA", "BPOs"), ("PA", "B.P.O."), ("PA", "b.p.o.s"), ("PA", "BOVs"), ("PA", "B.O.V."), ("PA", "12_Oak_B.O.V"),
    ("TX", "BOVs"), ("TX", "B.O.V."), ("TX", "opinion of fair market value"), ("TX", "opinions of values"),
    ("TX", "opinion of your property's current market value"), ("TX", "opinion of your property\u2019s current market value"),
    ("TX", "opinion of the subject property's market value"),
    ("TX", "an opinion of market valuation"), ("TX", "opinions of valuations"),
    ("PA", "Broker's Opinion of Market Valuation"), ("PA", "Brokers' Opinions of Valuations"),
    ("NC", "valuing the site"), ("NC", "a valuer"), ("NC", "two valuers"),
    ("TX", "B-O-V"), ("TX", "B. O. V."), ("TX", "B/O/V"), ("TX", "two B-O-Vs"), ("TX", "12_Oak_B_O_V"), ("PA", "B-O-V"), ("PA", "B. O. V."),
    ("PA", "B-P-O"), ("PA", "B. P. O."), ("PA", "B/P/O"), ("PA", "two B-P-Os"), ("PA", "Here is your B-P-O. E-mail me"),
    ("PA", "a B-P-O for P.O. Box 12"), ("PA", "a B-P-O, boxed with the photos"), ("PA", "a B-P-O c/o Jane Smith"), ("PA", "a B-P-O, copied two times"),
    ("PA", "Here is your B-P-O. C-store comps are on page 3."), ("PA", "Your B-P-O. C. Smith signed it."), ("PA", "B.P.O.C. Smith"), ("PA", "B-P.O.C"),
    ("PA", "a brokerage price opinion"), ("PA", "Our Brokerage's Price Opinions"), ("PA", "two brokerages' price opinions"),
    ("PA", "Our brokerage opinion of value"), ("PA", "a brokerage's opinion of its current market value"),
    ("PA", "Broker Value Opinion"), ("PA", "our brokerage's fair market value opinion"), ("PA", "Broker Valuation Opinions"),
    ("TX", "My market value opinion"), ("TX", "a value opinion"), ("TX", "Value-Opinion"), ("TX", "two valuation opinions"),
    ("TX", "opinion of value, add the photos"), ("TX", "our opinion of its market value. Add it to your file."), ("TX", "our opinion of the added value"),
    ("TX", "our opinion of its value. Add options to it."), ("TX", "our opinion of its value add options"), ("TX", "our opinion of value-add"), ("TX", "our opinion of the value-add market value"),
    ("NC", "undervalued"), ("NC", "an overvalued lot"), ("NC", "do not undervalue it"), ("NC", "who overvalues it"), ("NC", "undervaluing the site"),
    ("NC", "an undervaluation"), ("NC", "two overvaluations"),
] + [(s, w) for s in [*RULES["states"], "Ohio"] for w in ("we appraise it", "who appraises it", "appraising the site", "an appraiser said", "two appraisers")]


def args(state="TX", deal="sale", use="listing", broker="Sample Realty LLC", agent="Sam Sample", **k):
    return argparse.Namespace(state=state, deal=deal, use=use, broker=broker, agent=agent,
                              **{"broker_checked": None, "title": None, "statement_file": None, "broker_chose": None, **MORE, **k})


def get(*a, **k):
    return sw.plan(args(*a, **k), datetime.date(2026, 12, 24))


NS = " ".join(f'xmlns:{k}="http://{v}"' for k, v in {
    "a": "schemas.openxmlformats.org/drawingml/2006/main", "c": "schemas.openxmlformats.org/drawingml/2006/chart",
    "cp": "schemas.openxmlformats.org/package/2006/metadata/core-properties", "dc": "purl.org/dc/elements/1.1/",
    "dgm": "schemas.openxmlformats.org/drawingml/2006/diagram", "mc": "schemas.openxmlformats.org/markup-compatibility/2006",
    "p": "schemas.openxmlformats.org/presentationml/2006/main",
    "p188": "schemas.microsoft.com/office/powerpoint/2018/8/main", "r": "schemas.openxmlformats.org/officeDocument/2006/relationships",
    "w": "schemas.openxmlformats.org/wordprocessingml/2006/main", "wp": "schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "wps": "schemas.microsoft.com/office/word/2010/wordprocessingShape"}.items())
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
W_P = '<w:p><w:r><w:rPr><w:sz w:val="40"/></w:rPr><w:t>{}</w:t></w:r></w:p>'
A_P = '<a:p><a:r><a:rPr sz="2000"/><a:t>{}</a:t></a:r></a:p>'
W_T = '<w:r><w:t xml:space="preserve">{}</w:t></w:r>'
# Parts of a file that are not a page: the kind of link to the part, the part, and how one line of words stands in it.
# They are as Word and PowerPoint write them. The words in [ ] are in real files too. Nobody typed them, so they must not stop a file.
PARTS = {
    "header": ("header", "<w:hdr>{}</w:hdr>", W_P),
    "footer": ("footer", "<w:ftr>{}</w:ftr>", W_P),
    "footnotes": ("footnotes", '<w:footnotes><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
                               '<w:footnote w:id="1">{}</w:footnote></w:footnotes>', W_P),
    "endnotes": ("endnotes", '<w:endnotes><w:endnote w:id="1">{}</w:endnote></w:endnotes>', W_P),
    "comments": ("comments", '<w:comments><w:comment w:id="0">{}</w:comment></w:comments>', W_P),
    "new_comments": ("http://schemas.microsoft.com/office/2018/10/relationships/comments",
                     "<p188:cmLst><p188:cm><p188:txBody><a:bodyPr/>{}</p188:txBody></p188:cm></p188:cmLst>", A_P),
    "old_comments": ("comments", '<p:cmLst><p:cm authorId="0" idx="1"><p:pos x="10" y="10"/><p:text>{}</p:text></p:cm></p:cmLst>', "{}"),
    "chart": ("chart", "<c:chartSpace><c:chart><c:title><c:tx><c:rich>{}</c:rich></c:tx></c:title><c:ser>"
                       '<c:dLbl><c:tx><c:rich><a:p><a:fld type="VALUE"><a:t>[VALUE]</a:t></a:fld></a:p></c:rich></c:tx></c:dLbl>'
                       "<c:val><c:numRef><c:f>[1]Sheet1!$B$2</c:f><c:numCache><c:formatCode>[Red]#,##0</c:formatCode>"
                       '<c:pt idx="0"><c:v>2100000</c:v></c:pt></c:numCache></c:numRef></c:val></c:ser></c:chart></c:chartSpace>', A_P),
    "bars": ("chart", '<c:chartSpace><c:cat><c:strRef><c:strCache><c:pt idx="0"><c:v>{}</c:v></c:pt></c:strCache></c:strRef></c:cat></c:chartSpace>', "{}"),
    "smartart": ("diagramData", '<dgm:dataModel><dgm:pt><dgm:prSet phldrT="[Text]"/><dgm:t><a:bodyPr/>{}</dgm:t></dgm:pt></dgm:dataModel>', A_P),
    "title": ("http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
              "<cp:coreProperties><dc:title>{}</dc:title></cp:coreProperties>", "{}"),
}
# Each place that is not a page: its name in these tests, and its name in the message of the check.
IN_BOTH = {"chart": "a chart", "bars": "a chart", "smartart": "a SmartArt graphic", "title": "the file's Title property (File, Info)"}
WORD_PLACES = {"header1": "the header", "footer2": "the footer", "footnotes": "the footnotes", "endnotes": "the endnotes", "comments": "the comments", **IN_BOTH}
SLIDE_PLACES = {"layout": "the slide layout", "master": "the slide master", "notes": "the speaker notes", "new_comments": "the comments",
                "old_comments": "the comments", "hidden": "a hidden slide", **IN_BOTH}


def write_part(z, folder, key, words):
    """Write one part that is not a page. Return the kind of link. Words that start with < go in as they are."""
    kind, xml, line = PARTS[key.rstrip("12")]
    xml = xml.format(words if words.startswith("<") else line.format(escape(words)))
    z.writestr(f"{folder}/{key}.xml", xml.replace(">", f" {NS}>", 1))
    return kind


def links(z, name, to):
    """Write the links of one part, or of the file itself (no name). to: list of (kind, place)"""
    folder, file = posixpath.split(name)
    z.writestr(posixpath.join(folder, "_rels", file + ".rels"), '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="rId{i}" Type="{"" if ":" in kind else OFFICE}{kind}" Target="{place}"/>' for i, (kind, place) in enumerate(to, 1)) + "</Relationships>")


def pptx(path, slides, width=13.333, fit="", hidden=None, title=None, **beside):
    """slides: list of lists of (text, size or None). hidden: words on a hidden slide in front of them. title: the Title property of the file.
    beside: words in the other SLIDE_PLACES, in the help text of the layout and the master (help), or in a layout that no slide uses (spare)."""
    slides = slides if hidden is None else [[(hidden, 16)], *slides]
    n = range(1, len(slides) + 1)
    with zipfile.ZipFile(path, "w") as z:
        # File names run backwards, so the test proves that slide order comes from the presentation.
        z.writestr("ppt/presentation.xml", f'<p:presentation {NS}><p:sldIdLst>' + "".join(
            f'<p:sldId id="{255 + i}" r:id="rId{i}"/>' for i in n) +
            f'</p:sldIdLst><p:sldSz cx="{int(width * 914400)}" cy="6858000"/></p:presentation>')
        z.writestr("ppt/_rels/presentation.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
                       f'<Relationship Id="rId{i}" Target="slides/slide{len(slides) + 1 - i}.xml"/>' for i in n)
                   + "</Relationships>")
        for i, paras in zip(n, slides):
            body = "".join(f'<a:p><a:r><a:rPr{f" sz=%s" % chr(34) + str(int(s * 100)) + chr(34) if s else ""}/>'
                           f"<a:t>{escape(t)}</a:t></a:r></a:p>" for t, s in paras)
            show = ' show="0"' if i == 1 and hidden is not None else ""
            z.writestr(f"ppt/slides/slide{len(slides) + 1 - i}.xml",
                       f"<p:sld {NS}{show}><p:cSld><p:spTree><p:sp><p:txBody><a:bodyPr>{fit}</a:bodyPr>{body}"
                       "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>")

        def shape(k, ph=""):
            words = beside.get(k, "")
            words = words if words.startswith("<") else A_P.format(escape(words))
            return f"<p:sp><p:nvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:txBody>{words}</p:txBody></p:sp>"
        if beside:
            layouts, ph = [("slideLayout", f"../slideLayouts/slideLayout{i}.xml") for i in (1, 2)], '<p:ph type="title"/>'
            more = [("notesSlide", "/ppt/notesSlides/notesSlide1.xml")] + [
                (write_part(z, "ppt/more", k, words), f"../more/{k}.xml") for k, words in beside.items() if k in PARTS]
            for i in n:
                links(z, f"ppt/slides/slide{i}.xml", layouts[1:] + (more if i == 1 else []))
            links(z, "ppt/slideLayouts/slideLayout2.xml", [("slideMaster", "../slideMasters/slideMaster1.xml")])
            links(z, "ppt/slideMasters/slideMaster1.xml", layouts)
            for name, root, inside in (("slideLayouts/slideLayout1", "sldLayout", shape("spare")),
                                       ("slideLayouts/slideLayout2", "sldLayout", shape("help", ph) + shape("layout")),
                                       ("slideMasters/slideMaster1", "sldMaster", shape("help", ph) + shape("master")),
                                       ("notesSlides/notesSlide1", "notes", shape("notes", '<p:ph type="body" idx="1"/>'))):
                z.writestr(f"ppt/{name}.xml", f"<p:{root} {NS}><p:cSld><p:spTree>{inside}</p:spTree></p:cSld></p:{root}>")
        if title is not None:
            links(z, "", [("officeDocument", "ppt/presentation.xml"), (write_part(z, "docProps", "title", title), "docProps/title.xml")])


def docx(path, paras, title=None, **beside):
    """title: the Title property of the file. beside: words in the other WORD_PLACES."""
    def para(t, s):
        return ('<w:p><w:r><w:br w:type="page"/></w:r></w:p>' if t == "PAGE" else t if t.startswith("<") else
                f'<w:p><w:r><w:rPr>{f"<w:sz w:val=%s%d%s/>" % (chr(34), int(s * 2), chr(34)) if s else ""}</w:rPr>'
                f"<w:t>{escape(t)}</w:t></w:r></w:p>")
    body = "".join(para(t, s) for t, s in paras)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>{body}</w:body></w:document>")
        if beside:
            links(z, "word/document.xml", [(write_part(z, "word", k, words), f"{k}.xml") for k, words in beside.items()])
        if title is not None:
            links(z, "", [("officeDocument", "word/document.xml"), (write_part(z, "docProps", "title", title), "docProps/title.xml")])


def box(*lines, inline=False, old=False, size=22):
    """A text box, as Word saves it. It hangs inside a paragraph, between the words. It floats on the page, or it stands in the line (inline).
    A new file has its words two times: for new Word and for old Word. An old file has them one time. size: in half points."""
    words = "".join(f'<w:p><w:r><w:rPr><w:sz w:val="{size}"/></w:rPr><w:t>{escape(x)}</w:t></w:r></w:p>' for x in lines)
    words = f"<w:txbxContent>{words}</w:txbxContent>"
    kind, style = ("inline", "width:90pt;mso-position-horizontal:absolute") if inline else ("anchor", "position:absolute;width:90pt")
    pict = f'<w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml" style="{style}"><v:textbox>{words}</v:textbox></v:shape></w:pict>'
    new = (f'<mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:{kind}><wps:txbx>{words}</wps:txbx></wp:{kind}></w:drawing></mc:Choice>'
           f"<mc:Fallback>{pict}</mc:Fallback></mc:AlternateContent>")
    return f"<w:r>{pict if old else new}</w:r>"


class Get(unittest.TestCase):
    def test_legal_words_have_not_changed(self):
        for code, fp in FINGERPRINTS.items():
            got = hashlib.sha256(RULES["states"][code]["statement"].encode()).hexdigest()[:16]
            self.assertEqual(got, fp, code)
        self.assertEqual({c for c, r in RULES["states"].items() if r["statement"]}, set(FINGERPRINTS))

    def test_titles(self):
        for s, t in (("Texas", "Broker Price Opinion"), ("nc", "Broker Price Opinion"), ("IL", "Broker Price Opinion"), ("AZ", "Broker Opinion of Value"),
                     ("Pennsylvania", "Comparative Market Analysis")):
            self.assertEqual(get(s)[1]["title"], t)

    def test_texas_sale(self):
        rc, o = get(" texas ")
        self.assertEqual((rc, o["statement"]), (0, RULES["states"]["TX"]["statement"]))
        self.assertEqual(o["byline"], "Submitted by Sample Realty LLC. Prepared by Sam Sample.")

    def test_stops_give_no_legal_words(self):
        for a, k in ((("Tennessee",), {}), (("",), {}), (("TX", "lease"), {}), (("TX", "sale", "other"), {}),
                     (("TX",), {"broker": " "}), (("TX",), {"agent": ""}), (("TX",), {"title": "My title"})):
            rc, o = get(*a, **k)
            self.assertEqual(rc, 3, (a, k))
            self.assertTrue(o["stop_reasons"])
            self.assertNotIn("statement", o)
            self.assertNotIn("title", o)

    def test_broker_check_opens_an_unlisted_state(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.txt"
            f.write_text("Words from the broker.", encoding="utf-8")
            rc, o = get("Tennessee", broker_checked="Pat Broker", title="Price Opinion", statement_file=str(f))
            self.assertEqual((rc, o["statement"], o["title"]), (0, "Words from the broker.", "Price Opinion"))
            self.assertIn("Pat Broker", o["statement_comes_from"])
            # The same file can never replace a fixed state statement, even with a broker check.
            self.assertEqual(get("TX", broker_checked="Pat Broker", statement_file=str(f))[0], 3)
        self.assertEqual(get("Tennessee", broker_checked="  ")[0], 3)

    def test_a_name_alone_opens_no_state(self):
        who = {"broker_checked": "Pat Broker"}
        for k in ({}, {"title": "Price Opinion"}, {"broker_chose": "plain-line"}, {"title": " ", "broker_chose": "plain-line"},
                  {"title": "Price Opinion", "broker_chose": "state-statement"}, {"title": "Appraisal", "broker_chose": "plain-line"}):
            rc, o = get("Ohio", **who, **k)
            self.assertEqual(rc, 3, k)
            self.assertNotIn("statement", o)
        rc, o = get("Ohio", **who, title="Price Opinion", broker_chose="plain-line")
        self.assertEqual((rc, o["title"], o["statement"]), (0, "Price Opinion", RULES["_our_line"]["sale"]))

    def test_checked_lease_carries_the_brokers_choice(self):
        who, tx = {"broker_checked": "Pat Broker"}, RULES["states"]["TX"]["statement"]
        for s in ("TX", "AZ", "FL"):
            self.assertEqual(get(s, "lease", **who)[0], 3, s)
            self.assertEqual(get(s, "lease", broker_chose="plain-line")[0], 3, s)  # nobody checked
            self.assertEqual(get(s, "lease", **who, broker_chose="plain-line")[1]["statement"], RULES["_our_line"]["lease"], s)
        self.assertEqual(get("TX", "lease", **who, broker_chose="state-statement")[1]["statement"], tx)
        self.assertEqual(get("AZ", "lease", **who, broker_chose="state-statement")[0], 3)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.txt"
            f.write_text("Rent words from the broker.", encoding="utf-8")
            self.assertEqual(get("TX", "lease", **who, statement_file=str(f))[1]["statement"], "Rent words from the broker.")
            self.assertEqual(get("TX", "lease", **who, statement_file=str(f), broker_chose="plain-line")[0], 3)
        # A fixed statement can never be left out of a sale.
        self.assertEqual(get("TX", **who, broker_chose="plain-line")[0], 3)

    def test_a_barred_title_stops_even_after_a_broker_check(self):
        for s, bad in (("PA", ("Broker Price Opinion", "broker-price  opinion", "BOV")), ("NC", ("Broker Valuation", "Opinion of Value")),
                       ("TX", ("Broker Opinion of Value", "Broker's Opinion-of-Value", "BOV", "Opinion of Market Value")),
                       ("AZ", ("Appraisal", "Desk Appraisals"))):
            for t in bad:
                rc, o = get(s, broker_checked="Pat Broker", title=t)
                self.assertEqual(rc, 3, (s, t))
                self.assertNotIn("title", o)
        self.assertEqual(get("PA", broker_checked="Pat Broker", title="Market Analysis")[1]["title"], "Market Analysis")

    def test_agent_line_in_states_that_want_more(self):
        self.assertEqual(get("CA")[1]["byline"], "Submitted by Sample Realty LLC. Prepared by Sam Sample, DRE #01234567.")
        self.assertEqual(get("NY")[1]["byline"], "Submitted by Sample Realty LLC, 212-555-0100. Prepared by Sam Sample, Licensed Real Estate Salesperson.")
        self.assertEqual(get("PA")[1]["byline"], "Submitted by Sample Realty LLC, 212-555-0100. Prepared by Sam Sample.")
        for s, k in (("CA", {"license_number": None}), ("CA", {"license_number": "123"}), ("NY", {"broker_phone": None}),
                     ("NY", {"license_type": "Broker"}), ("NY", {"license_type": "Licensed Sales Agent"}), ("PA", {"broker_phone": " "})):
            o = get(s, **k)[1]
            self.assertIn("[Agent to add:", o["byline"], (s, k))
            self.assertTrue(o["byline_still_needs"], (s, k))
        self.assertIn("Associate Real Estate Broker.", get("NY", license_type="associate real estate broker")[1]["byline"])

    def test_california_lease_is_open(self):
        self.assertEqual(get("CA", "lease")[0], 0)

    def test_north_carolina_asks_about_a_fee(self):
        o = get("NC", fee=None)[1]
        self.assertTrue(o["ask_the_agent"])
        o = get("NC", fee="yes")[1]
        self.assertFalse(o["ask_the_agent"])
        self.assertTrue(any(w.startswith("ASK FIRST") and "provisional" in w for w in o["warnings"]))
        text = " ".join(o["must_include_if_a_fee_is_charged"])
        for w in ("may represent the owner", "Inspection", "market conditions", "method", "unsold listing"):
            self.assertIn(w, text)
        self.assertEqual(get("NC", fee="no")[1]["must_include_if_a_fee_is_charged"], [])

    def test_interest_lines_name_a_real_part(self):
        for s in ("IL", "NC"):
            o = get(s, fee="yes")[1]
            self.assertIn(o["interest_line"]["part"], o["must_include"] + o["must_include_if_a_fee_is_charged"])

    def test_texas_hand_over_names_the_form(self):
        self.assertIn("Information About Brokerage Services", get("TX")[1]["at_hand_over"][0])

    def test_colorado_needs_its_notice_for_a_lease_only(self):
        self.assertEqual(get("CO", "lease")[1]["statement"], RULES["states"]["CO"]["statement"])
        self.assertEqual(get("CO", "sale")[1]["statement"], RULES["_our_line"]["sale"])

    def test_asks_first_when_the_words_say_broker(self):
        for a, asks in ((("IL",), True), (("CO", "lease"), True), (("CO",), False), (("TX",), False)):
            self.assertEqual(any(w.startswith("ASK FIRST") for w in get(*a)[1]["warnings"]), asks, a)

    def test_unconfirmed_and_old_rules_warn(self):
        for s in ("NY", "GA"):
            self.assertTrue(any("NOT FULLY CONFIRMED" in w for w in get(s)[1]["warnings"]), s)
        old = sw.plan(args("AZ"), datetime.date(2028, 1, 1))[1]["warnings"]
        self.assertTrue(any("last read" in w for w in old))


class Check(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)

    def run_pptx(self, state="TX", size=16, drop=None, extra="", width=13.333, fit="", second=False, edit=None, name="t", facts=(), beside=None, **k):
        w = get(state, **k)[1]
        st = edit(w["statement"]) if edit else w["statement"]
        page = {"title": (w["title"].upper(), 40), "statement": (st, size), "byline": (w["byline"], 16)}
        page.pop(drop, None)
        rest = [(w["price_label"] + ": $1 to $2", 20)] * (drop != "price") + [(extra or "Plan", 16)]
        first = list(page.values())
        if second:
            first, rest = [x for x in first if x[0] != st], rest + [(st, size)]
        f = Path(self.d.name) / f"{name}.pptx"
        pptx(f, [first, rest], width, fit, **(beside or {}))
        return sw.check(w, f, "sale", facts)

    def run_docx(self, state="TX", size=12, drop=None, extra="Plan", facts=(), beside=None, **k):
        w = get(state, **k)[1]
        page = {"title": (w["title"], 30), "statement": (w["statement"], size), "byline": (w["byline"], 12), "price": (w["price_label"], 14), "extra": (extra, 12)}
        page.pop(drop, None)
        f = Path(self.d.name) / "t.docx"
        docx(f, list(page.values()), **(beside or {}))
        return sw.check(w, f, "sale", facts)

    def test_good_files_pass_in_every_state(self):
        for code in RULES["states"]:
            self.assertEqual(self.run_pptx(code), [], code)

    def test_bad_slides_fail(self):
        for name, k in {
            "no statement": {"drop": "statement"}, "no title": {"drop": "title"}, "no broker line": {"drop": "byline"},
            "one word changed": {"edit": lambda s: s.replace("estimated", "expected")},
            "shortened": {"edit": lambda s: s.split(". ")[0] + "."},
            "too small": {"size": 11}, "12 on a wide slide": {"size": 12}, "size not set": {"size": None},
            "shrunk to fit": {"fit": '<a:normAutofit fontScale="70000"/>'},
            "on page 2": {"second": True}, "price not confirmed": {"extra": "$1 to $2 [Agent to confirm]"},
            "tbd": {"extra": "Asking price: TBD"}, "line for a fact": {"extra": "Owner: ______"},
            "limited word": {"extra": "Our opinion of value"}, "appraisal": {"extra": "This appraisal shows"},
        }.items():
            self.assertTrue(self.run_pptx(**k), name)

    def test_signature_lines_may_be_blank(self):
        self.assertEqual(self.run_pptx(extra="Signature: ______ License number: ______"), [])

    def test_small_slide_needs_12_only(self):
        self.assertEqual(self.run_pptx(size=12, width=10), [])

    def test_old_texas_title_fails(self):
        self.assertTrue(self.run_pptx(extra="Broker Opinion of Value"))
        w, f = {**get("TX")[1], "title": "Broker Opinion of Value"}, Path(self.d.name) / "old.docx"
        docx(f, [(w["title"], 30), (w["statement"], 12), (w["byline"], 12), (w["price_label"], 14)])
        self.assertTrue(sw.check(w, f, "sale"))

    def test_file_name_is_read(self):
        for state, name, ok in (("PA", "BOV - 12 Oak St", False), ("PA", "broker_price_opinion_12_oak", False), ("NC", "Oak-St-valuation", False),
                                ("TX", "bov", False), ("PA", "Comparative Market Analysis - 12 Oak St", True), ("TX", "Broker Price Opinion - 12 Oak St", True)):
            self.assertEqual(self.run_pptx(state, name=name) == [], ok, (state, name))

    def test_missing_state_facts_fail_the_check(self):
        for s, k in (("CA", {"license_number": None}), ("NY", {"license_type": None}), ("PA", {"broker_phone": None}), ("NC", {"fee": None})):
            self.assertTrue(self.run_pptx(s, **k), s)

    def test_email(self):
        f = Path(self.d.name) / "email.txt"
        run = [sys.executable, str(sw.RULES.parent.parent / "scripts" / "state_words.py"), "email", "--deal", "sale", "--use", "listing",
               "--broker", "Sample Realty LLC", "--agent", "Sam Sample", "--file", str(f)]
        for state, words, rc in (("PA", "Here is your Broker Price Opinion.", 1), ("NC", "Here is the valuation.", 1), ("TX", "Here is my opinion of value.", 1),
                                 ("PA", "Here is your Comparative Market Analysis.", 0), ("TX", "Here is your Broker Price Opinion. It is not an appraisal.", 0)):
            f.write_text(words, encoding="utf-8")
            self.assertEqual(subprocess.run(run + ["--state", state], capture_output=True).returncode, rc, words)

    def places(self, state, words):
        """What the check says about these words in each place: the file, the file name, the broker's own title and the email."""
        k = {} if state in RULES["states"] else OHIO
        deck = self.run_pptx(state, extra=words, name=words.replace("/", "_"), **k)  # a file name cannot have a slash
        title = get(state, **{**k, "broker_checked": "Pat Broker", "title": words})[1]["stop_reasons"]
        mail, out = Path(self.d.name) / "email.txt", io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        mail.write_text(words, encoding="utf-8")
        more = [x for key, v in k.items() for x in ("--" + key.replace("_", "-"), v)]
        with contextlib.redirect_stdout(out):
            sw.main(["email", "--state", state, "--deal", "sale", "--use", "listing", "--broker", "Sample Realty LLC", "--agent", "Sam Sample",
                     "--file", str(mail), *more])
            out.flush()
        return {"file": [x for x in deck if "in the file in" in x],
                "file name": [x for x in deck if "in the file name in" in x],
                "title": [x for x in title if "does not allow the title" in x],
                "email": [x for x in out.buffer.getvalue().decode().splitlines() if "in the email in" in x]}

    def test_other_forms_stop_in_every_place(self):
        for state, words in OTHER_FORMS:
            for place, says in self.places(state, words).items():
                with self.subTest(state=state, words=words, place=place):
                    self.assertEqual(len(says), 1, says)  # it stops, and says so one time

    def test_what_stopped_before_still_stops(self):
        for state, words in (("NC", "a value-add deal"), ("NC", "Fort Worth"), ("NC", "i.e.value"), ("NC", "B.O.Value"), ("NC", "what it's valued at"),
                             ("PA", "BPO's"), ("PA", "e.g.BOV"), ("TX", "opinion-of (market) value"),
                             ("TX", "opinion of value, not market value"), ("AZ", "not our appraisal")):
            for place, says in self.places(state, words).items():
                with self.subTest(state=state, words=words, place=place):
                    self.assertEqual(len(says), 1, says)
        # No state bars a word like this one today. The clean text (US) would hide it, so we look at the text as it came too.
        self.assertTrue(sw.banned("a U.S. rule", ["u s"]))

    def test_a_sign_that_nobody_can_see_does_not_hide_a_word(self):
        """Pasted text can have such a sign inside a word, or between two words. The page shows the word, so we find it."""
        for sign in "\u00ad\u034f\u061c\u180e\u200b\u200c\u200d\u200e\u200f\u202a\u202e\u2060\u2063\u2069\u3164\ufe0f\ufeff\U000e0061":
            for state, words in (("AZ", "an ap{}praisal"), ("Ohio", "an ap{}praisal"), ("NC", "wo{}rth it"), ("NC", "the value{}range"), ("PA", "our B{}P{}O"),
                                 ("TX", "our B.{}O.V."), ("TX", "opinion{} of{} val{}ue"), ("TX", "opinion{}of{}value")):
                words = words.replace("{}", sign)
                for place, says in self.places(state, words).items():
                    with self.subTest(sign=hex(ord(sign)), state=state, words=words, place=place):
                        self.assertTrue(says)
            for state, words in (("AZ", "This is not an ap{}praisal."), ("AZ", "This is not{} an{} appraisal."), ("AZ", "This is not an{}appraisal."), ("PA", "Suite B, P.O.{} Box 12"),
                                 ("PA", "Suite B, P.{}O. Box 12"), ("NC", "a trust{}worthy valet"), ("TX", "a value{}-add deal"), ("NC", "The site is on Oak{} Street.")):
                words = words.replace("{}", sign)
                with self.subTest(sign=hex(ord(sign)), state=state, words=words):
                    self.assertEqual(sw.bad_words(words, get(state, **({} if state in RULES["states"] else OHIO))[1], "the file"), [])

    def test_a_control_sign_does_not_hide_a_word(self):
        """A file name cannot have such a sign, so this one asks the check itself. A tab and a new line are spaces, not hidden signs."""
        for sign in "\x00\x08\x7f\x80":
            self.assertTrue(sw.banned(f"ap{sign}praisal", []), hex(ord(sign)))
        self.assertEqual([c for c in " \t\n\r\x85\u00a0\u2028" if sw.is_hidden(c)], [])

    def test_free_words_about_an_appraiser(self):
        """Each free phrase has a twin that must stop. A title gets no free phrase."""
        for state in [*RULES["states"], "Ohio"]:
            for free, stops in (("This is not an appraisal.", "This is an appraisal."), ("I am not an appraiser.", "I am an appraiser."),
                                ("The property appraiser's map", "The bank appraiser's map"), ("Ask the county appraiser.", "Ask the county's own appraiser."),
                                ("Travis Central Appraisal District", "Travis Central Appraisal")):
                with self.subTest(state=state, words=free):
                    self.assertEqual([len(x) for x in self.places(state, free).values()], [0, 0, 1, 0])
                    self.assertEqual([len(x) for x in self.places(state, stops).values()], [1, 1, 1, 1])

    def test_words_that_are_not_barred_pass(self):
        for state, words in (("PA", "Suite B, P.O. Box 12"), ("PA", "our opinion of the price"), ("TX", "a value-add deal"), ("TX", "Broker's Price Opinion"),
                             ("TX", "our opinion of the price range, and a value-add plan"), ("CA", "B.O.V. and BPOs"),
                             ("CA", "Broker's Opinion of Fair Market Value"), ("NC", "a trustworthy valet"), ("Ohio", "a BOV of the market value"),
                             ("PA", "Suite B, P. O. Boxes 12 and 14"), ("PA", "Suite B, P.O. Drawer 7"),
                             ("PA", "It is in Suite B. P.O. Box 12 gets the mail."), ("TX", "an undervalued lot"), ("CA", "B-O-V and B/P/O"),
                             ("TX", "our opinion of the price, not the county's valuation"),
                             ("PA", "Building B, P.O.C. is Jane Smith"), ("PA", "It is in Suite B. P.O.C. is Jane Smith"),
                             ("TX", "In my opinion, of the three value-add options, this one is best."), ("TX", "our opinion of this value-add deal"), ("TX", "our opinion of this Value\u2011Add plan"),
                             ("PA", "our broker opinion of this value-add plan"), ("PA", "Our brokerage has an opinion on the price"),
                             ("PA", "a market value opinion"), ("CA", "a brokerage price opinion"),
                             ("PA", "our broker opinion of the price, not the county's valuation")):
            with self.subTest(state=state, words=words):
                self.assertEqual([x for says in self.places(state, words).values() for x in says], [])

    def test_normal_sentences_pass(self):
        for state in ("TX", "PA", "NC"):
            for words in ("The 2027 county revaluation is done.", "The county revalued the land in 2027.", "The file has a B-O-Z zoning note.",
                          "Zoning is B-1, and the site is in Lot B, open to the road.", "Plan B is to lease it. O. V. Smith owns the next lot.",
                          "Mail goes to Unit B, P.O. Box 12.", "Building B, P.O.C.: Jane Smith", "Mail goes to Suite B, PO Box 12.", "The B&O Valley Trail is near.", "BP owns the corner lot.",
                          "The evaluation of the roof took one week.", "An overview of the area is on page 3.", "It is over the creek and under contract."):
                with self.subTest(state=state, words=words):
                    self.assertEqual(sw.bad_words(words, get(state)[1], "the file"), [])

    def test_our_own_words_pass_in_every_state(self):
        for state in RULES["states"]:
            for deal in ("sale", "lease"):
                for chose in ("plain-line", "state-statement"):
                    rc, o = get(state, deal, fee="yes")
                    if rc:
                        rc, o = get(state, deal, fee="yes", broker_checked="Pat Broker", broker_chose=chose)
                    if rc:
                        continue  # no fixed statement to choose
                    own = [o["title"], o["put_in_the_file_name"], o["price_label"], o["byline"], *o["must_include"], *o["must_include_if_a_fee_is_charged"],
                           (o["interest_line"] or {}).get("print_if_no", ""), *RULES["_our_line"].values(),
                           "The Texas Information About Brokerage Services form is attached."]
                    for words in own:
                        self.assertEqual(sw.bad_words(words, o, "the file"), [], (state, deal, words))
                    f = Path(self.d.name) / f"{o['title']} - 12 Oak St.docx"
                    docx(f, [(o["title"], 30), (o["statement"], 12), (o["byline"], 12), (o["price_label"], 14)])
                    self.assertEqual(sw.check(o, f, deal), [], (state, deal, chose))

    def test_a_states_own_list_is_enough_to_find_other_forms(self):
        for state, words in OTHER_FORMS:
            self.assertTrue(sw.banned(words, RULES["states"].get(state, {}).get("avoid", [])), (state, words))

    def test_every_barred_word_has_its_other_forms(self):
        """A new word in the rules file must get its other forms in the code, or a place in the short list here."""
        for state, row in RULES["states"].items():
            for word in row.get("avoid", []):
                self.assertTrue(word in sw.OTHER_FORMS or word in ("valued", "worth"), (state, word))

    def test_the_agent_sees_every_word_we_look_for(self):
        for state, k in [(s, {}) for s in RULES["states"]] + [("Ohio", OHIO)]:
            told = get(state, **k)[1]["do_not_use_these_words"]
            self.assertEqual(sw.all_forms(told), told, state)

    def test_north_carolina_word_limits(self):
        self.assertTrue(self.run_pptx("NC", extra="What it is worth"))
        self.assertTrue(self.run_pptx("NC", extra="Valuation approach"))

    def test_docx(self):
        w, f = get("TX")[1], Path(self.d.name) / "t.docx"
        top, price = [(w["title"], 30), (w["byline"], 12)], (w["price_label"], 14)
        docx(f, top + [(w["statement"], 12), price])
        self.assertEqual(sw.check(w, f, "sale"), [])
        for bad in ([(w["statement"], 11.5), price], [(w["statement"], None), price],
                    [("PAGE", 0), (w["statement"], 12), price]):
            docx(f, top + bad)
            self.assertTrue(sw.check(w, f, "sale"))

    def test_docx_with_no_page_breaks(self):
        w, f = get("PA")[1], Path(self.d.name) / "long.docx"
        top, end = [(w["title"], 30), (w["byline"], 12)], [(w["price_label"], 14)]
        filler = [("This is a plain line about the building and the street. " * 6, 11)] * 14
        docx(f, top + [(w["statement"], 12)] + filler + end)
        self.assertEqual(sw.check(w, f, "sale"), [])
        docx(f, top + filler + [(w["statement"], 12)] + end)
        self.assertTrue(any("Page 1" in b for b in sw.check(w, f, "sale")))
        docx(f, top + [(w["statement"], 12)] + filler + end + [(w["statement"], 12)])  # a second copy later is fine
        self.assertEqual(sw.check(w, f, "sale"), [])

    def both(self):
        return (self.run_docx, WORD_PLACES), (self.run_pptx, SLIDE_PLACES)

    def beside(self, state, words):
        """Put these words in each place that is not a page, one place at a time. Return what the check says. The files have no other problem."""
        k = {} if state in RULES["states"] else OHIO
        return [(place, part, run(state, beside={part: words}, **k)) for run, places in self.both() for part, place in places.items()]

    def test_barred_words_beside_the_pages_stop(self):
        for state, words in (("TX", "Broker Opinion of Value"), ("TX", "B.O.V."), ("PA", "Broker's Price Opinion"), ("NC", "Oak Street valuation"),
                             ("AZ", "Desk appraisal"), ("Ohio", "we appraise it")):
            for place, part, says in self.beside(state, words):
                with self.subTest(state=state, words=words, part=part):
                    self.assertEqual([f"in {place} in this state" in x for x in says], [True], says)

    def test_the_states_own_words_may_be_beside_the_pages(self):
        for state in RULES["states"]:
            w = get(state)[1]
            for words in (w["title"].upper(), w["statement"] + " " + w["byline"]):
                for run, places in self.both():
                    with self.subTest(state=state, words=words, run=run.__name__):
                        self.assertEqual(run(state, beside=dict.fromkeys(places, words)), [])
            words = escape(w["statement"]).split(" ", 5)  # the statement on two lines
            words = "<w:p><w:r><w:t>" + " ".join(words[:5]) + " </w:t><w:br/><w:t>" + words[5] + "</w:t></w:r></w:p>"
            self.assertEqual(self.run_docx(state, beside={"footer1": words}), [], state)

    def test_words_beside_the_pages_are_not_on_a_page(self):
        """With all the words in every other place too, the check must say the same as without them."""
        w = get("TX")[1]
        full = " ".join((w["title"], w["statement"], w["byline"], w["price_label"], "12 Oak St"))
        for k in ({"drop": "title"}, {"drop": "statement"}, {"drop": "byline"}, {"drop": "price"}, {"size": 11}, {"size": None},
                  {"facts": [("The address", "12 Oak St")]}):
            for run, places in self.both():
                with self.subTest(**k, run=run.__name__):
                    self.assertEqual(len(run(**k)), 1)
                    self.assertEqual(run(**k, beside=dict.fromkeys(places, full)), run(**k))

    def test_open_blanks_beside_the_pages_stop(self):
        for words, ok in (("[Agent to add: brokerage phone]", False), ("[Type here]", False), ("Asking price: TBD", False), ("Owner: ______", False),
                          ("Signature: ______ License number: ______", True), ("Page 1 of 3", True)):
            for place, part, says in self.beside("TX", words):
                with self.subTest(words=words, part=part):
                    self.assertEqual([x.startswith(f"A blank is still open in {place}. ") for x in says], [] if ok else [True], says)
        self.assertIn("A blank is still open. ", self.run_docx(extra="Asking price: TBD")[0])

    def test_a_tab_or_a_new_line_is_a_space(self):
        """Word's own header with three columns has a special tab (ptab) between the words. A symbol, an emoji or a small picture is not a letter."""
        run = "<w:r><w:t>%s</w:t></w:r>"
        for gap in ("<w:r><w:tab/></w:r>", "<w:r><w:ptab/></w:r>", "<w:r><w:br/></w:r>", "<w:r><w:cr/></w:r>", "</w:p><w:p>",
                    '<w:r><w:sym w:font="Wingdings" w:char="F0E0"/></w:r>', "<w:r><w:noBreakHyphen/></w:r>",
                    '<w:r><mc:AlternateContent><mc:Choice Requires="w16se"/><mc:Fallback><w:t>\U0001f3e2</w:t></mc:Fallback></mc:AlternateContent></w:r>',
                    '<w:r><w:drawing><wp:inline><wp:extent cx="9" cy="9"/></wp:inline></w:drawing></w:r>'):
            words = "<w:p>" + run % "Broker Opinion" + gap + run % "of Value" + gap + run % "Sample Realty LLC" + "</w:p>"
            for k in ({"beside": {"header1": words}}, {"beside": {"footer1": words}}, {"extra": words}):
                with self.subTest(gap=gap, where=k):
                    self.assertEqual(len(self.run_docx(**k)), 1)
        run = "<a:r><a:t>%s</a:t></a:r>"
        for gap in ("<a:br/>", "</a:p><a:p>"):
            words = "<a:p>" + run % "Broker Opinion" + gap + run % "of Value" + gap + run % "Sample Realty LLC" + "</a:p>"
            for part in ("layout", "master", "notes", "new_comments", "chart", "smartart"):
                with self.subTest(gap=gap, part=part):
                    self.assertEqual(len(self.run_pptx(beside={part: words})), 1)

    def test_a_no_break_hyphen_is_a_hyphen(self):
        """Word shows it as a hyphen, so a name with it is in the file. It does not show an optional hyphen (softHyphen): that one never cuts a word."""
        words = "<w:p>" + W_T.format("Smith") + "<w:r><w:%s/></w:r>" + W_T.format("Jones LLC, a value") + "<w:r><w:%s/></w:r>" + W_T.format("add deal") + "</w:p>"
        self.assertEqual(self.run_docx(extra=words % (("noBreakHyphen",) * 2), facts=[("The owner", "Smith-Jones LLC")]), [])
        self.assertEqual(len(self.run_docx("NC", extra=words % (("noBreakHyphen",) * 2))), 1)
        self.assertEqual(len(self.run_docx("NC", extra="<w:p>" + W_T.format("the val") + "<w:r><w:softHyphen/></w:r>" + W_T.format("ue of it") + "</w:p>")), 1)

    def test_hidden_words(self):
        """Word has a mark for hidden words. The mark can also say "off", and then the words show."""
        for mark, shows in (("", False), ("1", False), ("true", False), ("on", False), ("0", True), ("false", True), ("off", True)):
            words = "<w:p><w:r><w:rPr><w:vanish" + (f' w:val="{mark}"' if mark else "") + '/><w:sz w:val="24"/></w:rPr><w:t>%s</w:t></w:r></w:p>'
            with self.subTest(mark=mark):
                self.assertEqual(len(self.run_docx(extra=words % "Broker Opinion of Value")), int(shows))
                # In a header, a footer or a comment, a hidden word counts too. It goes out with the file.
                self.assertEqual(len(self.run_docx(beside={"header1": words % "Broker Opinion of Value"})), 1)
                self.assertEqual(len(self.run_docx(extra=words % "Asking price: TBD")), int(shows))
                # A statement that nobody can see is not on page 1.
                self.assertEqual(len(self.run_docx(drop="statement", extra=words % escape(get("TX")[1]["statement"]))), int(not shows))

    def test_a_text_box_hides_no_word(self):
        """A text box can hang in front of a word, after it, inside it, or on the first line of a title with two lines."""
        t, line = W_T.format, "</w:p><w:p>"
        for old, part in ((False, None), (True, None), (False, "header1")):
            def b(*words, **k):
                return box(*words, old=old, **k)
            logo = b("Sample Realty LLC")
            for name, (state, words) in {
                "in front of a word": ("TX", logo + t("BOV summary")), "after a word": ("TX", t("Our BOV") + logo),
                "between two words": ("TX", t("Opinion of ") + logo + t("Value")), "inside a word": ("TX", t("Opinion of Val") + logo + t("ue")),
                "on the first of two lines": ("TX", logo + t("Opinion") + line + t("of Value")),
                "on the second of two lines": ("TX", t("Opinion of") + line + logo + t("Value")),
                "on both lines": ("PA", t("Broker") + logo + line + t("Price") + logo + t(" Opinion")),
                "with a word for every state": ("AZ", logo + t("Appraisal of the site")), "at an open blank": ("TX", t("Asking price: ") + logo + t("TBD")),
                "the word is in the box": ("TX", b("Our BOV") + t("Plan")), "two lines in the box": ("TX", b("Opinion", "of Value") + t("Plan")),
                "the box, then the next line": ("TX", b("Opinion") + line + t("of Value")), "the line, then the box": ("PA", b("Price Opinion") + t("Your Broker")),
                "the box beside its line": ("PA", t("Price Opinion") + b("Your Broker")),
                "in the line, first": ("PA", b("Broker", inline=True) + t(" Price Opinion")),
                "in the line, between": ("PA", t("Broker ") + b("Price", inline=True) + t(" Opinion")),
                "in the line, two lines": ("PA", b("Broker", "Price", inline=True) + t(" Opinion")),
                "in the line, last": ("PA", t("Broker Price") + b("Opinion", inline=True)),
                # Word saves two boxes on one paragraph in any order. The page shows the title from top to bottom.
                "two boxes": ("TX", b("Our Opinion") + b("of Value") + t("Plan")), "two boxes, the last one first": ("TX", b("of Value") + b("Our Opinion") + t("Plan")),
                "two boxes and no line, as on a cover": ("TX", b("of Value") + b("Our Opinion")),
                "a turned box, then the next line": ("TX", b("Our Opinion") + b("Plan") + t("Site") + line + t("of Value")),
                "two boxes with two lines, the last one first": ("TX", b("of Market", "Value") + b("Our", "Opinion") + t("Plan")),
                "an old picture in the line": ("TX", t("Our") + '<w:r><w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml" style="width:20pt;height:20pt"/></w:pict></w:r>' + t("BOV")),
                "an old object in the line": ("TX", t("Our") + '<w:r><w:object><v:shape xmlns:v="urn:schemas-microsoft-com:vml" style="width:20pt;height:20pt"/></w:object></w:r>' + t("BOV")),
                "a drawing from another program in the line": ("TX", "<w:r><w:drawing><wp:inline><a:p><a:r><a:t>Plan</a:t></a:r></a:p></wp:inline></w:drawing></w:r>" + t("BOV summary")),
            }.items():
                with self.subTest(name=name, old=old, part=part):
                    words = f"<w:p>{words}</w:p>"
                    says = self.run_docx(state, **({"beside": {part: words}} if part else {"extra": words}))
                    self.assertEqual(len(says), 1, says)

    def test_a_text_box_with_other_words_for_old_word(self):
        """Somebody changed the words of a box, but not in its copy for old Word. Old Word shows them, so they count."""
        for inline in (False, True):
            new, old = box("Plan", inline=inline).rsplit("Plan", 1)
            self.assertEqual(len(self.run_docx(extra=f"<w:p>{new}Our BOV{old}</w:p>")), 1)

    def test_a_text_box_does_not_stop_a_good_file(self):
        """A text box that floats does not cut the words that it hangs on. Its words have their own size. The title and the statement may stand in a box."""
        f = Path(self.d.name) / "t.docx"
        for state in ("TX", "IL", "NC", "PA", "NY"):  # the first four have words in their statement that they do not allow in other text
            w = get(state)[1]
            for old, (size, small, good) in ((False, (12, 8, True)), (True, (12, 8, True)), (False, (8, 12, False))):
                def t(x, pt):
                    return f'<w:r><w:rPr><w:sz w:val="{pt * 2}"/></w:rPr><w:t xml:space="preserve">{escape(x)}</w:t></w:r>'
                logo = box("Sample Realty LLC", size=small * 2, old=old)
                for name, make in {
                    "a box in front": lambda x, pt: logo + t(x, pt), "a box in the middle": lambda x, pt: t(x[:15], pt) + logo + t(x[15:], pt),
                    "in a box": lambda x, pt: box(x, size=pt * 2, old=old) + t("Sample Realty LLC", small),
                    "in a box in the line": lambda x, pt: box(x, size=pt * 2, old=old, inline=True),
                }.items():
                    page = [(w["title"], 30), (w["statement"], size), (w["byline"], 12), (w["price_label"], 14), ("This is not an appraisal", 12)]
                    docx(f, [(f"<w:p>{make(*x)}</w:p>", 0) for x in page])
                    with self.subTest(state=state, name=name, old=old, size=size):
                        says = sw.check(w, f, "sale")
                        self.assertEqual(says, [] if good else [f"The statement is {size} point. It must be {w['min_font_pt']} or larger."])

    def test_a_cover_in_text_boxes(self):
        """Word's own covers hold the title in a box that floats. A box is on the page of the line that it hangs on."""
        f = Path(self.d.name) / "t.docx"
        for state in ("TX", "PA", "NC", "CA"):
            w = get(state)[1]
            for old in (False, True):
                title, said = (box(w[k], size=pt * 2, old=old) for k, pt in (("title", 48), ("statement", 12)))
                for name, first in {"two boxes": title + said, "one box and a typed title": W_T.format(w["title"]) + said}.items():
                    for before, good in (("", True), ('<w:p><w:r><w:br w:type="page"/></w:r></w:p>', False)):
                        docx(f, [(f"{before}<w:p>{first}</w:p>", 0), (w["byline"], 12), (w["price_label"], 14)])
                        with self.subTest(state=state, old=old, name=name, good=good):
                            says = sw.check(w, f, "sale")
                            self.assertEqual([x[:6] for x in says], [] if good else ["Page 1"] * 2, says)

    def test_what_does_not_show_cuts_no_word(self):
        """Deleted with Track Changes, or hidden: a hyphen, a symbol or a picture inside a word."""
        hide, line = "<w:rPr><w:vanish/></w:rPr>", W_T.format
        for name, mark in {"hyphen": "<w:noBreakHyphen/>", "symbol": '<w:sym w:font="Wingdings" w:char="F0E0"/>', "picture": "<w:drawing><wp:inline/></w:drawing>",
                           "old picture": "<w:pict><v:rect xmlns:v='urn:schemas-microsoft-com:vml'/></w:pict>"}.items():
            for how, cut in (("deleted", f"<w:del><w:r>{mark}</w:r></w:del>"), ("hidden", f"<w:r>{hide}{mark}</w:r>")):
                words = "<w:p>" + line("Our BO") + cut + line("V") + "</w:p>"
                for k in ({"extra": words}, {"beside": {"header1": words}}):
                    with self.subTest(name=name, how=how, where=list(k)[0]):
                        self.assertEqual(len(self.run_docx(**k)), 1)

    def test_a_hidden_tab_beside_the_pages(self):
        """Hidden words in a header count, so the tab or the new line between two of them counts too."""
        for gap in ("tab", "br", "cr", "ptab"):
            words = f'<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>Broker</w:t><w:{gap}/><w:t>Price Opinion</w:t></w:r></w:p>'
            self.assertEqual(len(self.run_docx("PA", beside={"header1": words})), 1, gap)

    def test_a_symbol_has_no_size(self):
        """A symbol beside the statement is not a word of it. It does not make the statement small, and it does not push it to page 2."""
        said = f'<w:r><w:rPr><w:sz w:val="24"/></w:rPr><w:t>{escape(get("TX")[1]["statement"])}</w:t></w:r>'
        for size in ("", '<w:sz w:val="16"/>', '<w:sz w:val="200"/>'):
            symbol = f'<w:r><w:rPr>{size}</w:rPr><w:sym w:font="Wingdings" w:char="F0E0"/></w:r>'
            for words in (symbol + said, said + symbol):
                with self.subTest(size=size, words=words[:30]):
                    self.assertEqual(self.run_docx(drop="statement", extra=f"<w:p>{words}</w:p>"), [])

    def test_a_registered_mark_in_the_broker_line(self):
        """Word saves the mark as a symbol. "LLC(R)." must still be the line "LLC." """
        mark = '<w:r><w:sym w:font="Symbol" w:char="F0D2"/></w:r>'
        one, two = get("TX")[1]["byline"].split("LLC")
        self.assertEqual(self.run_docx(drop="byline", extra="<w:p>" + W_T.format(one + "LLC") + mark + W_T.format(two) + "</w:p>"), [])
        fact = "<w:p>" + W_T.format("Owner: Acme") + mark + W_T.format(", Inc.") + "</w:p>"
        self.assertEqual(self.run_docx(extra=fact, facts=[("The owner", "Acme, Inc.")]), [])
        self.assertEqual(len(self.run_docx(extra=fact, facts=[("The owner", "Acme Inc.")])), 1)

    def test_a_box_as_old_word_writes_it(self):
        """The kind of shape comes first, and the style can have a space."""
        logo = box("Sample Realty LLC", old=True).replace("<w:pict>", '<w:pict><v:shapetype xmlns:v="urn:schemas-microsoft-com:vml" id="_x0000_t202"/>')
        for x in (logo, logo.replace("position:absolute", "margin-left:4pt; position: absolute")):
            words = "<w:p>" + W_T.format("Opinion of Val") + x + W_T.format("ue") + "</w:p>"
            self.assertEqual(len(self.run_docx(extra=words)), 1)

    def test_a_text_box_in_the_line_can_break_the_statement(self):
        """The owner sees its words in the middle of the statement. So the statement is not there word for word."""
        said = escape(get("CA")[1]["statement"])
        for old in (False, True):
            words = "<w:p>" + W_T.format(said[:15]) + box("really", inline=True, old=old) + W_T.format(said[15:]) + "</w:p>"
            says = self.run_docx("CA", drop="statement", extra=words)
            self.assertEqual([x[:39] for x in says], ["Page 1 does not have the full statement"], says)

    def test_words_that_are_not_together_do_not_stop(self):
        """We read a file with a text box in two ways. The last word of one way and the first word of the other are not one term."""
        w, f = get("PA")[1], Path(self.d.name) / "t.docx"
        page = [("Price Opinion", 12), (w["title"], 30), (w["statement"], 12), (w["byline"], 12), (w["price_label"], 14)]
        docx(f, page + [("<w:p>" + box("Sample Realty LLC") + W_T.format("Ask your broker") + "</w:p>", 0)])
        self.assertEqual(sw.check(w, f, "sale"), [])
        self.assertEqual(len(sw.check(w, f, "sale", [("The owner", "Broker Price")])), 1)
        # A new Word file has a box two times. The end of the first one and the start of the second one are not one term.
        for line in ("", W_T.format("Plan")):
            words = "<w:p>" + box("Price opinion", "by your Broker") + line + "</w:p>"
            self.assertEqual(self.run_docx("PA", extra=words), [])
            self.assertEqual(self.run_docx("PA", beside={"header1": words}), [])

        for old in (False, True):  # a box that stands in the line has one place only: after "your"
            words = "<w:p>" + W_T.format("Price opinion by your ") + box("Broker", inline=True, old=old) + "</w:p>"
            self.assertEqual(self.run_docx("PA", extra=words), [])

    def test_a_page_break_that_is_off(self):
        said = escape(get("TX")[1]["statement"])
        for mark, problems in (("0", 0), ("off", 0), ("1", 1)):
            words = f'<w:p><w:pPr><w:pageBreakBefore w:val="{mark}"/></w:pPr><w:r><w:rPr><w:sz w:val="24"/></w:rPr><w:t>{said}</w:t></w:r></w:p>'
            self.assertEqual(len(self.run_docx(drop="statement", extra=words)), problems, mark)

    def test_a_signature_line_with_its_name_in_a_text_box(self):
        for name, n in (("Signature", 0), ("Owner", 1)):
            self.assertEqual(len(self.run_docx(extra="<w:p>" + W_T.format("__________") + box(name) + "</w:p>")), n, name)

    def test_a_watermark_is_read(self):
        """Word keeps a watermark in the header. Its words are not normal text."""
        mark = ('<w:p><w:r><w:pict xmlns:v="urn:schemas-microsoft-com:vml"><v:shapetype><v:textpath on="t"/></v:shapetype>'
                '<v:shape><v:textpath string="%s"/></v:shape></w:pict></w:r></w:p>')
        for words, problems in (("BROKER OPINION OF VALUE", 1), ("CONFIDENTIAL", 0)):
            self.assertEqual(len(self.run_docx(beside={"header1": mark % words})), problems, words)

    def test_what_the_owner_cannot_see_does_not_stop(self):
        """PowerPoint does not show a layout that no slide uses, or help text such as "Click to add title"."""
        for part in ("spare", "help"):
            self.assertEqual(self.run_pptx(beside={part: "Broker Opinion of Value"}), [], part)

    def test_range_must_be_in_the_file(self):
        w, f = get("TX")[1], Path(self.d.name) / "r.docx"
        docx(f, [(w["title"], 30), (w["byline"], 12), (w["statement"], 12), (w["price_label"] + ": $1,000 to $2,000", 14)])
        self.assertEqual(sw.check(w, f, "sale", [("Range", "$1,000 to $2,000")]), [])
        self.assertTrue(sw.check(w, f, "sale", [("Range", "$1,000 to $3,000")]))
        self.assertTrue(sw.check(w, f, "sale", [("Owner", " ")]))

    def test_pdf_is_refused(self):
        self.assertTrue(sw.check(get("TX")[1], "x.pdf", "sale"))


class Math(unittest.TestCase):
    day = datetime.date(2026, 12, 24)

    def facts(self, **k):
        comps = [{"name": n, "date": "2026-08-14", "price": p, "size": 1000} for n, p in
                 (("A", 100000), ("B", 110000), ("C", 120000))]
        return {"deal": "sale", "size": 1000, "unit": "SF", "comps": comps, "agent_low": 100000,
                "agent_high": 109000, **k}

    def test_by_hand(self):
        o = pm.run(self.facts(income={"rent": 12000}, expenses={"taxes": 4000}, cap_rate_low=7, cap_rate_high=8), self.day)
        self.assertEqual((o["comps"]["low"], o["comps"]["middle"], o["comps"]["high"]), (100, 110, 120))
        self.assertEqual(o["income"]["income_after_expenses"], 8000)
        self.assertIn("$100,000 to $114,286", o["income"]["points_to"])  # 8000/.08 and 8000/.07
        self.assertEqual(o["agent_range"]["text"], "$100,000 to $109,000")
        self.assertEqual(o["warnings"], [])

    def test_lease(self):
        comps = [{"name": str(r), "date": "2026-08-14", "rent": r, "lease_type": "NNN"} for r in (12, 13, 14.5)]
        o = pm.run(self.facts(deal="lease", lease_type="nnn", comps=comps, agent_low=12, agent_high=13), self.day)
        self.assertIn("$12,000 to $14,500", o["comps"]["points_to"])
        self.assertEqual((o["warnings"], o["agent_range"]["text"]), ([], "$12 to $13"))
        self.assertEqual(o["agent_range"]["rent_for_the_year"], "$12,000 to $13,000")
        for kind, word in ((None, "no lease type"), ("gross", "not all the same")):
            o = pm.run(self.facts(deal="lease", lease_type=kind, comps=comps, agent_low=12, agent_high=13), self.day)
            self.assertIn(word, " ".join(o["warnings"]))

    def test_warnings(self):
        def w(**k):
            return " ".join(pm.run(self.facts(**k), self.day)["warnings"])
        self.assertIn("has not picked", w(agent_low=None, agent_high=None))
        self.assertIn("outside the evidence", w(agent_high=130000))
        self.assertIn("above the low end", w(agent_high=115000))
        self.assertIn("agent's own range", w(agent_asking=112000))
        self.assertIn("above all the evidence", w(agent_asking=125000))
        self.assertIn("only 0 comps", w(comps=[]))
        self.assertIn("12 months", w(comps=[{"date": "2024-01-01", "price": 1e5, "size": 1000}]))

    def test_bad_facts_stop(self):
        for k in ({"size": "1,000"}, {"size": None}, {"deal": "both"}, {"agent_low": 200000}, {"agent_high": None},
                  {"comps": [{"price": "$5", "size": 1}]},
                  {"income": {"rent": 9}, "expenses": {"tax": 1}, "cap_rate_low": 0.07, "cap_rate_high": 0.08}):
            with self.assertRaises(pm.Bad, msg=str(k)):
                pm.run(self.facts(**k), self.day)


if __name__ == "__main__":
    unittest.main()
