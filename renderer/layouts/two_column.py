from pptx.util import Inches
from renderer.styles import (
    SLIDE_W, SLIDE_H, LEFT_MARGIN, RIGHT_MARGIN,
    CONTENT_TOP, CONTENT_HIGH,
    rect, textbox, title_box, bullet_para, footer, page_num,
)


def render(slide, sd, meta, theme: dict, idx: int):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["bg"])
    title_box(slide, sd.title or "", theme)

    left_items  = sd.content.left  or []
    right_items = sd.content.right or []

    col_w    = (SLIDE_W - LEFT_MARGIN - RIGHT_MARGIN - Inches(0.4)) / 2
    divider_x = LEFT_MARGIN + col_w + Inches(0.2)

    rect(slide, divider_x, CONTENT_TOP, Inches(0.02), CONTENT_HIGH, theme["panel"])

    for items, col_x in [(left_items, LEFT_MARGIN), (right_items, divider_x + Inches(0.22))]:
        if not items:
            continue
        count     = len(items)
        font_size = 14 if count <= 6 else 13
        tb        = textbox(slide, col_x, CONTENT_TOP, col_w, CONTENT_HIGH)
        tf        = tb.text_frame
        tf.word_wrap = True
        for i, item in enumerate(items):
            bullet_para(tf, item, first=(i == 0),
                        size_pt=font_size, space_before_pt=10,
                        color=theme["body"])

    footer(slide, meta, theme)
    page_num(slide, idx, theme)