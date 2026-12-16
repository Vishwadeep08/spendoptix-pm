"""
Build SpendOptix_Solution.pdf (repo root) from docs/solution.html with ReportLab.

  pip install reportlab          # optional; only this script needs it
  python docs/build_pdf.py       # writes SpendOptix_Solution.pdf at the repo root
  python docs/build_pdf.py --html other.html --out other.pdf

The HTML is the single content source. This script reads it with the standard-library
HTML parser and lays out the small set of elements the write-up uses (h1-h3, p, the
summary boxes, tables, lists, two-column blocks and the page-2 break) in the same
blue-and-white design. It needs the DejaVu Sans fonts for the rupee sign and arrows;
it looks in the usual Linux, macOS and Windows font folders, or use --font-dir.
"""
from __future__ import annotations

import argparse
import html
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

try:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)
    from reportlab.lib.fonts import addMapping
except ImportError:  # pragma: no cover
    sys.exit("This script needs ReportLab: pip install reportlab")

ROOT = Path(__file__).resolve().parent.parent
NAVY, BLUE, GREY = colors.HexColor("#0b2e6b"), colors.HexColor("#0b3d91"), colors.HexColor("#5b6472")
TINT, ZEBRA, LINE = colors.HexColor("#eef3fb"), colors.HexColor("#f4f7fc"), colors.HexColor("#d9e1ef")
CLASS_COLORS = {"ok": "#1d6b35", "warn": "#9a5b00", "no": "#a12a2a"}
FRAME_PAD = 6  # ReportLab's default frame padding (pt); margins are reduced to match
FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu",
             "/Library/Fonts", str(Path.home() / "Library/Fonts"),
             "/opt/homebrew/share/fonts", "C:/Windows/Fonts"]


# --------------------------------------------------------------------------- HTML tree
class Node:
    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs or {}), parent, []

    @property
    def cls(self):
        return set((self.attrs.get("class") or "").split())


VOID = {"br", "meta", "img", "hr", "link"}


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.cur = self.root
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head", "title"):
            self.skip += 1
            return
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head", "title"):
            self.skip -= 1
            return
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        if not self.skip:
            self.cur.children.append(data)


def inline(node) -> str:
    """Convert inline HTML to ReportLab paragraph markup."""
    out = []
    for c in node.children:
        if isinstance(c, str):
            out.append(html.escape(re.sub(r"\s+", " ", c), quote=False))
            continue
        inner = inline(c)
        if c.tag in ("b", "strong"):
            out.append(f"<b>{inner}</b>")
        elif c.tag in ("i", "em"):
            out.append(f"<i>{inner}</i>")
        elif c.tag == "code":
            out.append(f'<font face="DejaVuSansMono" size="7.4">{inner}</font>')
        elif c.tag == "a":
            href = html.escape(c.attrs.get("href", ""), quote=True)
            out.append(f'<a href="{href}" color="#0b3d91">{inner}</a>')
        elif c.tag == "br":
            out.append("<br/>")
        elif c.tag == "span":
            color = next((CLASS_COLORS[k] for k in c.cls if k in CLASS_COLORS), None)
            out.append(f'<font color="{color}"><b>{inner}</b></font>' if color else inner)
        else:
            out.append(inner)
    return "".join(out).strip()


# --------------------------------------------------------------------------- styles
def styles():
    """One spacing system: 4pt between paragraphs and list blocks, 2pt between list
    items, 10pt above section headings, 6pt above sub-headings."""
    base = dict(fontName="DejaVuSans", textColor=colors.HexColor("#1a1a1a"), alignment=TA_LEFT)

    def st(name, **kw):
        return ParagraphStyle(name, **{**base, **kw})

    bold = "DejaVuSans-Bold"
    body, lead = 8.4, 11.2
    return {
        "h1": st("h1", textColor=NAVY, fontName=bold, fontSize=15, leading=18, spaceAfter=2),
        "meta": st("meta", textColor=GREY, fontSize=7.8, leading=10, spaceAfter=7),
        "lead": st("lead", fontSize=9.2, leading=12.4, spaceAfter=9, backColor=TINT,
                   borderPadding=(5, 6, 5, 6), leftIndent=6, rightIndent=6),
        "p": st("p", fontSize=body, leading=lead, spaceAfter=4),
        "small": st("small", fontSize=body, leading=lead, spaceAfter=4),
        "result": st("result", fontSize=body, leading=lead, spaceBefore=2, spaceAfter=4),
        "query": st("query", textColor=BLUE, fontName=bold, fontSize=9, leading=11.5,
                    spaceBefore=1, spaceAfter=6, backColor=TINT, borderPadding=(3, 6, 3, 6),
                    leftIndent=6, rightIndent=6),
        "note": st("note", fontSize=8.1, leading=10.6, spaceBefore=4, spaceAfter=4,
                   backColor=colors.HexColor("#f7f9fd"), borderPadding=(4, 6, 4, 6),
                   leftIndent=6, rightIndent=6),
        "src": st("src", textColor=colors.HexColor("#555555"), fontSize=7.3, leading=9.4,
                  spaceBefore=6),
        "h2": st("h2", textColor=BLUE, fontName=bold, fontSize=11, leading=13.4,
                 spaceBefore=0, spaceAfter=1.5),
        "h3": st("h3", textColor=BLUE, fontName=bold, fontSize=9.4, leading=11.6,
                 spaceBefore=6, spaceAfter=3),
        "th": st("th", textColor=colors.white, fontName=bold, fontSize=7.9, leading=9.8),
        "td": st("td", fontSize=7.9, leading=10),
        "kpi_b": st("kpi_b", textColor=BLUE, fontName=bold, fontSize=9.4, leading=11.6),
        "kpi_s": st("kpi_s", textColor=colors.HexColor("#4a5462"), fontSize=7.3, leading=8.8),
        "li": st("li", fontSize=body, leading=lead, leftIndent=12, bulletIndent=0,
                 bulletFontName="DejaVuSans", bulletFontSize=body, spaceAfter=2),
    }


# --------------------------------------------------------------------------- layout
def width_pct(node):
    m = re.search(r"width:\s*([\d.]+)%", node.attrs.get("style", ""))
    return float(m.group(1)) if m else None


def build_table(node, S, avail):
    rows = [c for c in iter_tags(node) if c.tag == "tr"]
    data, widths = [], None
    for i, tr in enumerate(rows):
        cells = [c for c in tr.children if not isinstance(c, str) and c.tag in ("th", "td")]
        if i == 0:
            pcts = [width_pct(c) for c in cells]
            if all(pcts):
                widths = [avail * p / sum(pcts) for p in pcts]
        data.append([Paragraph(inline(c), S["th"] if c.tag == "th" else S["td"]) for c in cells])
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), BLUE),
             ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 3.5), ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
             ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE)]
    for r in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, r), (-1, r), ZEBRA))
    t.setStyle(TableStyle(style))
    return KeepTogether([t, Spacer(1, 4)])


def build_kpis(node, S, avail):
    cells = []
    for k in [c for c in node.children if not isinstance(c, str)]:
        b = next(c for c in k.children if not isinstance(c, str) and c.tag == "b")
        s = next(c for c in k.children if not isinstance(c, str) and c.tag == "span")
        cells.append([Paragraph(inline(b), S["kpi_b"]), Paragraph(inline(s), S["kpi_s"])])
    t = Table([cells], colWidths=[avail / len(cells)] * len(cells))
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEAFTER", (0, 0), (-2, -1), 2, colors.white),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return [t, Spacer(1, 2)]


def build_list(node, S):
    ordered = node.tag == "ol"
    items = [c for c in node.children if not isinstance(c, str) and c.tag == "li"]
    return [Paragraph(inline(li), S["li"], bulletText=f"{i}." if ordered else "•")
            for i, li in enumerate(items, 1)]


def iter_tags(node):
    for c in node.children:
        if not isinstance(c, str):
            yield c
            if c.tag not in ("tr",):
                yield from iter_tags(c) if c.tag in ("tbody", "thead") else ()


def flow(node, S, avail):
    """Turn a block-level node's children into flowables."""
    out = []
    for c in node.children:
        if isinstance(c, str):
            if c.strip():
                out.append(Paragraph(html.escape(c.strip()), S["p"]))
            continue
        cls = c.cls
        if c.tag == "h1":
            out.append(Paragraph(inline(c), S["h1"]))
        elif c.tag == "h2":
            t = Table([[Paragraph(inline(c), S["h2"])]], colWidths=[avail])
            t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.9, colors.HexColor("#c9d3e6")),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                   ("TOPPADDING", (0, 0), (-1, -1), 0),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
            out += [Spacer(1, 0 if not out else 8), t, Spacer(1, 4)]
        elif c.tag == "h3":
            out.append(Paragraph(inline(c), S["h3"]))
        elif c.tag == "p":
            key = next((k for k in ("lead", "note", "src", "query", "result", "small") if k in cls), "p")
            out.append(Paragraph(inline(c), S[key]))
        elif c.tag in ("ul", "ol"):
            out += build_list(c, S) + [Spacer(1, 2)]
        elif c.tag == "table":
            out.append(build_table(c, S, avail))
        elif c.tag == "div" and "meta" in cls:
            out.append(Paragraph(inline(c), S["meta"]))
        elif c.tag == "div" and "kpis" in cls:
            out += build_kpis(c, S, avail)
        elif c.tag == "div" and "two" in cls:
            cols = [d for d in c.children if not isinstance(d, str) and d.tag == "div"]
            gap = 11
            w = (avail - gap * (len(cols) - 1)) / len(cols)
            cells, widths = [], []
            for i, d in enumerate(cols):
                cells.append(flow(d, S, w))
                widths.append(w)
                if i < len(cols) - 1:
                    cells.append("")
                    widths.append(gap)
            t = Table([cells], colWidths=widths)
            t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                   ("TOPPADDING", (0, 0), (-1, -1), 0),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
            out.append(t)
        elif c.tag == "div" and "page2" in cls:
            out.append(PageBreak())
            out += flow(c, S, avail)
        elif c.tag in ("div", "body", "html", "section"):
            out += flow(c, S, avail)
    return out


def register_fonts(font_dir: str | None):
    names = {"DejaVuSans": "DejaVuSans.ttf", "DejaVuSans-Bold": "DejaVuSans-Bold.ttf",
             "DejaVuSansMono": "DejaVuSansMono.ttf"}
    dirs = [font_dir] if font_dir else FONT_DIRS
    for d in dirs:
        if d and all((Path(d) / f).exists() for f in names.values()):
            for name, f in names.items():
                pdfmetrics.registerFont(TTFont(name, str(Path(d) / f)))
            addMapping("DejaVuSans", 0, 0, "DejaVuSans")
            addMapping("DejaVuSans", 1, 0, "DejaVuSans-Bold")
            addMapping("DejaVuSans", 0, 1, "DejaVuSans")
            addMapping("DejaVuSans", 1, 1, "DejaVuSans-Bold")
            return
    sys.exit("DejaVu Sans fonts not found; install them or pass --font-dir")


def build(html_path: Path, out_path: Path, font_dir: str | None = None) -> int:
    register_fonts(font_dir)
    tb = TreeBuilder()
    tb.feed(html_path.read_text(encoding="utf-8"))
    title = re.search(r"<title>(.*?)</title>", html_path.read_text(encoding="utf-8"), re.S)
    doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                            leftMargin=13 * mm - FRAME_PAD, rightMargin=13 * mm - FRAME_PAD,
                            topMargin=11 * mm - FRAME_PAD, bottomMargin=10 * mm - FRAME_PAD,
                            title=html.unescape(title.group(1).strip()) if title else "",
                            author="Vishwadeep Almore",
                            subject="Inventory audit, seller verification and planner search")
    S = styles()
    body = next((n for n in iter_all(tb.root) if n.tag == "body"), tb.root)
    story = flow(body, S, doc.width - 2 * FRAME_PAD)
    pages = []
    doc.build(story, onLaterPages=lambda c, d: pages.append(d.page),
              onFirstPage=lambda c, d: pages.append(d.page))
    return len(pages)


def iter_all(node):
    for c in node.children:
        if not isinstance(c, str):
            yield c
            yield from iter_all(c)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", type=Path, default=ROOT / "docs" / "solution.html")
    ap.add_argument("--out", type=Path, default=ROOT / "SpendOptix_Solution.pdf")
    ap.add_argument("--font-dir", default=None)
    a = ap.parse_args()
    n = build(a.html, a.out, a.font_dir)
    print(f"Wrote {a.out} ({n} pages)")
    if n != 2:
        sys.exit(f"Expected 2 pages, got {n}")
