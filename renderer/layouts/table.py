from pptx.util import Inches
from renderer.styles import (
    SLIDE_W, SLIDE_H, LEFT_MARGIN, RIGHT_MARGIN,
    CONTENT_TOP,
    rect, title_box, footer, page_num, render_table,
)
from renderer.layouts import bullets as bullets_layout


def render(slide, sd, meta, theme: dict, idx: int):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["bg"])
    title_box(slide, sd.title or "", theme)

    headers = sd.content.headers or []
    rows    = sd.content.rows    or []

    if headers or rows:
        render_table(
            slide, headers, rows, theme,
            x=LEFT_MARGIN,
            y=CONTENT_TOP,
            w=SLIDE_W - LEFT_MARGIN - RIGHT_MARGIN,
            h=SLIDE_H - CONTENT_TOP - Inches(0.55),
        )
    else:
        bullets_layout.render(slide, sd, meta, theme, idx)
        return

    footer(slide, meta, theme)
    page_num(slide, idx, theme)