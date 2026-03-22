from pptx.util import Inches
from pptx.enum.text import PP_ALIGN
from renderer.styles import SLIDE_W, SLIDE_H, rect, para


def render(slide, sd, meta, theme: dict, idx: int):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["divider_bg"])

    title     = sd.title or ""
    font_size = 48 if len(title) <= 25 else 36

    para(slide,
         Inches(1.0), Inches(2.5),
         SLIDE_W - Inches(2.0), Inches(2.0),
         title, font_size, theme["divider_fg"],
         bold=True, align=PP_ALIGN.CENTER, wrap=True, spacing_pt=font_size + 8)

    description = sd.content.paragraph or ""
    if description:
        para(slide,
             Inches(1.5), Inches(4.8),
             SLIDE_W - Inches(3.0), Inches(0.8),
             description, 16, theme["divider_fg"],
             italic=True, align=PP_ALIGN.CENTER, wrap=True)

    para(slide,
         0, SLIDE_H - Inches(0.45), SLIDE_W, Inches(0.35),
         str(idx), 9, theme["divider_fg"],
         align=PP_ALIGN.RIGHT, wrap=False)