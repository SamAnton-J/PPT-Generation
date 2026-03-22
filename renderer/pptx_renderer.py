from pathlib import Path

from pptx import Presentation

from schemas.slide import Deck
from renderer.styles import SLIDE_W, SLIDE_H, get_theme
from renderer.layout_engine import render_slide


def render(deck: Deck, output_path: Path):
    prs              = Presentation()
    prs.slide_width  = SLIDE_W
    prs.slide_height = SLIDE_H

    theme      = get_theme(deck.meta.theme)
    blank_layout = prs.slide_layouts[6]

    for i, sd in enumerate(deck.slides):
        slide = prs.slides.add_slide(blank_layout)
        render_slide(slide, sd, deck.meta, theme, i)

    prs.save(output_path)
    print(f"Presentation saved → {output_path}")