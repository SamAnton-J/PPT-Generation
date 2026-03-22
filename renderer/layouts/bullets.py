from pptx.util import Inches
from renderer.styles import (
    SLIDE_W, SLIDE_H, LEFT_MARGIN, RIGHT_MARGIN,
    CONTENT_TOP, CONTENT_HIGH,
    rect, textbox, title_box, bullet_para, footer, page_num,
)


def render(slide, sd, meta, theme: dict, idx: int):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["bg"])
    title_box(slide, sd.title or "", theme)

    items = sd.content.bullets or []
    if not items:
        footer(slide, meta, theme)
        page_num(slide, idx, theme)
        return

    count      = len(items)
    font_size  = 15 if count <= 4 else 14 if count <= 7 else 13
    avail_pts  = CONTENT_HIGH / 12700 * 72
    slack      = max(0, avail_pts - count * (font_size + 16))
    spacing_pt = min(int(slack / max(count, 1)), 20)

    if count >= 9:
        mid   = (count + 1) // 2
        col_w = (SLIDE_W - LEFT_MARGIN - RIGHT_MARGIN) / 2 - Inches(0.2)

        for col_idx, col_items in enumerate([items[:mid], items[mid:]]):
            cx = LEFT_MARGIN + col_idx * (col_w + Inches(0.4))
            tb = textbox(slide, cx, CONTENT_TOP, col_w, CONTENT_HIGH)
            tf = tb.text_frame
            tf.word_wrap = True
            for i, b in enumerate(col_items):
                bullet_para(tf, b, first=(i == 0),
                            size_pt=font_size, space_before_pt=spacing_pt,
                            color=theme["body"])
    else:
        tb = textbox(slide, LEFT_MARGIN, CONTENT_TOP, SLIDE_W - LEFT_MARGIN - RIGHT_MARGIN, CONTENT_HIGH)
        tf = tb.text_frame
        tf.word_wrap = True
        for i, b in enumerate(items):
            bullet_para(tf, b, first=(i == 0),
                        size_pt=font_size, space_before_pt=spacing_pt,
                        color=theme["body"])

    footer(slide, meta, theme)
    page_num(slide, idx, theme)