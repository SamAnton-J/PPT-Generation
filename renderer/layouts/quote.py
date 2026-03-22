from pptx.util import Inches
from pptx.enum.text import PP_ALIGN
from renderer.styles import (
    SLIDE_W, SLIDE_H,
    rect, para, footer, page_num,
)


def render(slide, sd, meta, theme: dict, idx: int):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["bg"])

    box_x = Inches(0.8)
    box_y = Inches(1.2)
    box_w = SLIDE_W - Inches(1.6)
    box_h = SLIDE_H - Inches(2.2)

    rect(slide, box_x, box_y, box_w, box_h, theme["quote_bg"])

    quote     = sd.content.quote or ""
    font_size = 36 if len(quote) <= 80 else 28 if len(quote) <= 160 else 22

    para(slide,
         box_x + Inches(0.5), box_y + Inches(0.5),
         box_w - Inches(1.0), box_h - Inches(1.2),
         f"\u201c{quote}\u201d",
         font_size, theme["title"],
         bold=True, italic=True,
         align=PP_ALIGN.CENTER, wrap=True, spacing_pt=font_size + 8)

    if sd.content.attribution:
        para(slide,
             box_x + Inches(0.5),
             box_y + box_h - Inches(0.7),
             box_w - Inches(1.0), Inches(0.5),
             f"\u2014 {sd.content.attribution}",
             13, theme["footer"],
             italic=True, align=PP_ALIGN.RIGHT, wrap=False)

    footer(slide, meta, theme)
    page_num(slide, idx, theme)