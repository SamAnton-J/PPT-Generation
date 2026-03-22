from renderer.layouts import (
    cover, bullets, two_column,
    quote, image_right, image_left,
    image_full, timeline, section_divider,
)
from renderer.layouts import table as table_layout

_DISPATCH = {
    "cover":           cover.render,
    "bullets":         bullets.render,
    "two_column":      two_column.render,
    "table":           table_layout.render,
    "quote":           quote.render,
    "image_right":     image_right.render,
    "image_left":      image_left.render,
    "image_full":      image_full.render,
    "timeline":        timeline.render,
    "section_divider": section_divider.render,
}


def _timeline_has_content(sd) -> bool:
    c = sd.content
    if c.items and len(c.items) >= 1:
        return True
    if c.bullets:
        return any(isinstance(b, str) and ":" in b for b in c.bullets)
    return False


def render_slide(slide, sd, meta, theme: dict, idx: int):
    layout = (sd.layout_type or "bullets").strip().lower()

    if layout == "timeline" and not _timeline_has_content(sd):
        bullets.render(slide, sd, meta, theme, idx)
        return

    render_fn = _DISPATCH.get(layout, bullets.render)
    render_fn(slide, sd, meta, theme, idx)