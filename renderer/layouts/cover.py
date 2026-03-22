from pptx.util import Inches
from pptx.enum.text import PP_ALIGN
from renderer.styles import SLIDE_W, SLIDE_H, FONT_BODY, rect, para


def render(slide, sd, meta, theme: dict, idx: int):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["bg"])

    org = meta.organization or "Perkins&Will"
    if org:
        para(slide,
             0, Inches(0.25), SLIDE_W, Inches(0.4),
             org[:60], 13, theme["title"],
             bold=True, align=PP_ALIGN.CENTER, wrap=False)

    title   = meta.title or "Document Overview"
    fs      = 52 if len(title) <= 28 else 38 if len(title) <= 55 else 28
    para(slide,
         Inches(1.2), Inches(2.4),
         SLIDE_W - Inches(2.4), Inches(2.8),
         title, fs, theme["title"],
         bold=True, align=PP_ALIGN.CENTER, wrap=True, spacing_pt=fs + 8)

    if meta.subtitle:
        para(slide,
             Inches(1.2), Inches(5.5),
             SLIDE_W - Inches(2.4), Inches(0.5),
             meta.subtitle, 14, theme["footer"],
             italic=True, align=PP_ALIGN.CENTER, wrap=False, font=FONT_BODY)

    if meta.author:
        para(slide,
             Inches(1.2), Inches(6.1),
             SLIDE_W - Inches(2.4), Inches(0.45),
             f"Prepared by: {meta.author}", 13, theme["title"],
             bold=True, align=PP_ALIGN.CENTER, wrap=False)