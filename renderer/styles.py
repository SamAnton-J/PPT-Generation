from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from lxml import etree

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)

LEFT_MARGIN  = Inches(0.55)
RIGHT_MARGIN = Inches(0.55)
TOP_MARGIN   = Inches(0.45)

IMAGE_PANEL_X = Inches(6.8)
IMAGE_PANEL_W = SLIDE_W - IMAGE_PANEL_X

CONTENT_TOP  = Inches(1.55)
CONTENT_HIGH = Inches(5.4)

FONT_TITLE = "Georgia"
FONT_BODY  = "Calibri"


def _hex_to_rgb(hex_str: str) -> RGBColor:
    h = hex_str.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


THEMES: dict[str, dict] = {
    "minimal": {
        "bg":              _hex_to_rgb("#FFFFFF"),
        "panel":           _hex_to_rgb("#EDEDED"),
        "title":           _hex_to_rgb("#111111"),
        "body":            _hex_to_rgb("#333333"),
        "accent":          _hex_to_rgb("#111111"),
        "footer":          _hex_to_rgb("#888888"),
        "quote_bg":        _hex_to_rgb("#EDEDED"),
        "divider_bg":      _hex_to_rgb("#111111"),
        "divider_fg":      _hex_to_rgb("#FFFFFF"),
        "table_header_bg": _hex_to_rgb("#111111"),
        "table_header_fg": _hex_to_rgb("#FFFFFF"),
        "table_alt_bg":    _hex_to_rgb("#F5F5F5"),
    },
    "dark": {
        "bg":              _hex_to_rgb("#0D1117"),
        "panel":           _hex_to_rgb("#1C2333"),
        "title":           _hex_to_rgb("#FFFFFF"),
        "body":            _hex_to_rgb("#CCCCCC"),
        "accent":          _hex_to_rgb("#4A9EFF"),
        "footer":          _hex_to_rgb("#888888"),
        "quote_bg":        _hex_to_rgb("#1C2333"),
        "divider_bg":      _hex_to_rgb("#1F3A5F"),
        "divider_fg":      _hex_to_rgb("#FFFFFF"),
        "table_header_bg": _hex_to_rgb("#1F3A5F"),
        "table_header_fg": _hex_to_rgb("#FFFFFF"),
        "table_alt_bg":    _hex_to_rgb("#161D2D"),
    },
    "vibrant": {
        "bg":              _hex_to_rgb("#FFFFFF"),
        "panel":           _hex_to_rgb("#F0F4FF"),
        "title":           _hex_to_rgb("#1A1A2E"),
        "body":            _hex_to_rgb("#2C2C54"),
        "accent":          _hex_to_rgb("#E94560"),
        "footer":          _hex_to_rgb("#666699"),
        "quote_bg":        _hex_to_rgb("#F0F4FF"),
        "divider_bg":      _hex_to_rgb("#E94560"),
        "divider_fg":      _hex_to_rgb("#FFFFFF"),
        "table_header_bg": _hex_to_rgb("#E94560"),
        "table_header_fg": _hex_to_rgb("#FFFFFF"),
        "table_alt_bg":    _hex_to_rgb("#F0F4FF"),
    },
}


def get_theme(name: str) -> dict:
    return THEMES.get(name, THEMES["minimal"])


def rect(slide, x, y, w, h, color: RGBColor):
    shape = slide.shapes.add_shape(1, int(x), int(y), int(w), int(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    return shape


def textbox(slide, x, y, w, h):
    return slide.shapes.add_textbox(int(x), int(y), int(w), int(h))


def para(slide, x, y, w, h, text: str, size_pt: int, color: RGBColor, *,
         bold=False, italic=False, align=PP_ALIGN.LEFT, wrap=True,
         font=None, spacing_pt: int = None):
    tb = textbox(slide, x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = wrap
    p  = tf.paragraphs[0]
    p.alignment = align
    if spacing_pt:
        p.line_spacing = Pt(spacing_pt)
    run = p.add_run()
    run.text           = text
    run.font.name      = font or FONT_TITLE
    run.font.size      = Pt(size_pt)
    run.font.bold      = bold
    run.font.italic    = italic
    run.font.color.rgb = color
    return tb


def title_box(slide, title: str, theme: dict, *, max_w=None, y=None, size_pt=None):
    w      = max_w or (SLIDE_W - LEFT_MARGIN - RIGHT_MARGIN)
    y      = y if y is not None else TOP_MARGIN
    length = len(title)
    size   = size_pt or (30 if length <= 22 else 24 if length <= 40 else 20)
    return para(slide, LEFT_MARGIN, y, w, Inches(1.1),
                title, size, theme["title"],
                bold=True, align=PP_ALIGN.LEFT, font=FONT_TITLE)


def bullet_para(tf, text: str, *, first=False, size_pt=14,
                space_before_pt=10, color: RGBColor):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = PP_ALIGN.LEFT
    if space_before_pt and not first:
        p.space_before = Pt(space_before_pt)
    run = p.add_run()
    run.text           = f"\u2014  {text}"
    run.font.name      = FONT_BODY
    run.font.size      = Pt(size_pt)
    run.font.color.rgb = color
    return p


def footer(slide, meta, theme: dict):
    label = meta.subtitle or meta.title or ""
    if not label:
        return
    para(slide,
         LEFT_MARGIN, SLIDE_H - Inches(0.38),
         SLIDE_W - Inches(2.0), Inches(0.35),
         label[:80], 9, theme["footer"],
         bold=True, align=PP_ALIGN.CENTER, font=FONT_BODY)


def page_num(slide, idx: int, theme: dict):
    if idx == 0:
        return
    para(slide,
         SLIDE_W - Inches(0.7), SLIDE_H - Inches(0.38),
         Inches(0.55), Inches(0.35),
         str(idx), 9, theme["footer"],
         bold=False, align=PP_ALIGN.RIGHT, font=FONT_BODY)


def render_table(slide, headers: list, rows: list, theme: dict,
                 x=None, y=None, w=None, h=None):
    if not headers and not rows:
        return

    x = x if x is not None else LEFT_MARGIN
    y = y if y is not None else CONTENT_TOP
    w = w if w is not None else (SLIDE_W - LEFT_MARGIN - RIGHT_MARGIN)
    h = h if h is not None else (SLIDE_H - CONTENT_TOP - Inches(0.55))

    n_rows = len(rows) + 1
    n_cols = max(len(headers), max((len(r) for r in rows), default=0))
    if n_cols == 0:
        return

    table_shape = slide.shapes.add_table(n_rows, n_cols, int(x), int(y), int(w), int(h))
    tbl         = table_shape.table

    if n_cols == 2:
        tbl.columns[0].width = int(w * 0.38)
        tbl.columns[1].width = int(w * 0.62)
    else:
        col_w = int(w / n_cols)
        for col in tbl.columns:
            col.width = col_w

    header_row_h = int(Inches(0.45))
    data_row_h   = int((h - header_row_h) / max(len(rows), 1))
    tbl.rows[0].height = header_row_h
    for row_idx in range(1, n_rows):
        tbl.rows[row_idx].height = data_row_h

    def _fill_cell(row_idx, col_idx, text, bg: RGBColor, fg: RGBColor, bold=False, size=11):
        cell      = tbl.cell(row_idx, col_idx)
        cell.text = str(text) if text is not None else ""
        tf        = cell.text_frame
        tf.word_wrap = True
        p    = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        run  = p.runs[0] if p.runs else p.add_run()
        run.text           = cell.text
        run.font.name      = FONT_BODY
        run.font.size      = Pt(size)
        run.font.bold      = bold
        run.font.color.rgb = fg
        tc_pr = cell._tc.get_or_add_tcPr()
        solid = etree.SubElement(tc_pr, qn("a:solidFill"))
        color = etree.SubElement(solid, qn("a:srgbClr"))
        color.set("val", f"{bg[0]:02X}{bg[1]:02X}{bg[2]:02X}")

    for ci in range(n_cols):
        text = headers[ci] if ci < len(headers) else ""
        _fill_cell(0, ci, text, theme["table_header_bg"], theme["table_header_fg"], bold=True, size=11)

    for ri, row_data in enumerate(rows):
        bg = theme["table_alt_bg"] if ri % 2 == 1 else theme["bg"]
        for ci in range(n_cols):
            text = row_data[ci] if ci < len(row_data) else ""
            _fill_cell(ri + 1, ci, text, bg, theme["body"], size=10)

    return table_shape