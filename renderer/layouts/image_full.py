import os

from PIL import Image as PILImage
from pptx.dml.color import RGBColor
from pptx.util import Inches

from renderer.styles import SLIDE_W, SLIDE_H, LEFT_MARGIN, rect, para, page_num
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

    try:
        with PILImage.open(img_path) as im:
            iw, ih = im.size
    except Exception:
        bullets_layout.render(slide, sd, meta, theme, idx)
        return

    x_off, y_off, draw_w, draw_h = _fit_to_panel(iw, ih, int(SLIDE_W), int(SLIDE_H))

    try:
        slide.shapes.add_picture(img_path, x_off, y_off, draw_w, draw_h)
    except Exception:
        bullets_layout.render(slide, sd, meta, theme, idx)
        return

    overlay_h = Inches(1.6)
    rect(slide, 0, SLIDE_H - overlay_h, SLIDE_W, overlay_h, RGBColor(0x00, 0x00, 0x00))

    if sd.title:
        para(slide,
             LEFT_MARGIN, SLIDE_H - overlay_h + Inches(0.15),
             SLIDE_W - Inches(1.0), Inches(0.6),
             sd.title, 24, RGBColor(0xFF, 0xFF, 0xFF),
             bold=True, wrap=False)

    caption = sd.content.paragraph or ""
    if caption:
        para(slide,
             LEFT_MARGIN, SLIDE_H - overlay_h + Inches(0.8),
             SLIDE_W - Inches(1.0), Inches(0.6),
             caption, 13, RGBColor(0xCC, 0xCC, 0xCC),
             italic=True, wrap=True)

    page_num(slide, idx, theme)