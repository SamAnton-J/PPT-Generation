import os

from PIL import Image as PILImage
from pptx.util import Inches

from renderer.styles import (
    SLIDE_W, SLIDE_H, LEFT_MARGIN,
    CONTENT_TOP, CONTENT_HIGH,
    IMAGE_PANEL_X, IMAGE_PANEL_W,
    rect, textbox, title_box, bullet_para, footer, page_num,
)
from renderer.layouts import bullets as bullets_layout


def _fit_to_panel(img_w: int, img_h: int, panel_w: int, panel_h: int) -> tuple:
    img_ratio   = img_w / img_h
    panel_ratio = panel_w / panel_h

    if img_ratio >= panel_ratio:
        draw_w = panel_w
        draw_h = int(panel_w / img_ratio)
    else:
        draw_h = panel_h
        draw_w = int(panel_h * img_ratio)

    x_off = (panel_w - draw_w) // 2
    y_off = (panel_h - draw_h) // 2
    return x_off, y_off, draw_w, draw_h


def render(slide, sd, meta, theme: dict, idx: int):
    img_path = sd.image_path or sd.ai_image_path
    if not (img_path and os.path.exists(img_path)):
        bullets_layout.render(slide, sd, meta, theme, idx)
        return

    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["bg"])
    rect(slide, IMAGE_PANEL_X, 0, IMAGE_PANEL_W, SLIDE_H, theme["panel"])

    try:
        with PILImage.open(img_path) as im:
            iw, ih = im.size
    except Exception:
        bullets_layout.render(slide, sd, meta, theme, idx)
        return

    x_off, y_off, draw_w, draw_h = _fit_to_panel(iw, ih, int(IMAGE_PANEL_W), int(SLIDE_H))

    try:
        slide.shapes.add_picture(
            img_path,
            int(IMAGE_PANEL_X) + x_off,
            y_off,
            draw_w,
            draw_h,
        )
    except Exception:
        bullets_layout.render(slide, sd, meta, theme, idx)
        return

    text_w = IMAGE_PANEL_X - LEFT_MARGIN - Inches(0.3)
    title_box(slide, sd.title or "", theme, max_w=text_w)

    items = sd.content.bullets or []
    if items:
        count     = len(items)
        font_size = 14 if count <= 5 else 13
        tb        = textbox(slide, LEFT_MARGIN, CONTENT_TOP, text_w, CONTENT_HIGH)
        tf        = tb.text_frame
        tf.word_wrap = True
        for i, b in enumerate(items):
            bullet_para(tf, b, first=(i == 0),
                        size_pt=font_size, space_before_pt=9,
                        color=theme["body"])

    footer(slide, meta, theme)
    page_num(slide, idx, theme)