from pptx.util import Inches, Pt
from pptx.enum.text import PP_ALIGN

from renderer.styles import (
    SLIDE_W, SLIDE_H, LEFT_MARGIN, RIGHT_MARGIN,
    FONT_BODY,
    rect, title_box, footer, page_num,
)


def _parse_events(content) -> list[dict]:
    events = []
    raw = content.items or content.bullets or []
    for entry in raw:
        if isinstance(entry, dict):
            events.append({
                "date":  str(entry.get("date", entry.get("time", entry.get("year", "")))),
                "label": str(entry.get("label", entry.get("text", entry.get("event", str(entry)))))
            })
        else:
            parts = str(entry).split(":", 1)
            if len(parts) == 2:
                events.append({"date": parts[0].strip(), "label": parts[1].strip()})
            else:
                events.append({"date": "", "label": str(entry).strip()})
    return events


def render(slide, sd, meta, theme: dict, idx: int):
    rect(slide, 0, 0, SLIDE_W, SLIDE_H, theme["bg"])
    title_box(slide, sd.title or "", theme)

    events = _parse_events(sd.content) if sd.content else []

    if not events:
        footer(slide, meta, theme)
        page_num(slide, idx, theme)
        return

    count      = len(events)
    line_y     = SLIDE_H * 0.52
    x_start    = LEFT_MARGIN + Inches(0.3)
    x_end      = SLIDE_W - RIGHT_MARGIN - Inches(0.3)
    usable_w   = x_end - x_start

    spine = slide.shapes.add_shape(
        1,
        int(x_start), int(line_y - Inches(0.015)),
        int(usable_w), int(Inches(0.03)),
    )
    spine.fill.solid()
    spine.fill.fore_color.rgb = theme["title"]
    spine.line.fill.background()

    dot_radius = Inches(0.13)
    label_w    = Inches(3.2) if count <= 3 else Inches(2.2)
    font_size  = 12 if count <= 3 else 10

    for i, ev in enumerate(events):
        frac = 0.5 if count == 1 else i / (count - 1)
        cx   = x_start + usable_w * frac

        dot = slide.shapes.add_shape(
            9,
            int(cx - dot_radius), int(line_y - dot_radius),
            int(dot_radius * 2),  int(dot_radius * 2),
        )
        dot.fill.solid()
        dot.fill.fore_color.rgb = theme["title"]
        dot.line.fill.background()

        lx = max(x_start, min(cx - label_w / 2, x_end - label_w))

        if ev["date"]:
            tb = slide.shapes.add_textbox(int(lx), int(line_y - Inches(1.1)),
                                          int(label_w), int(Inches(0.4)))
            tf = tb.text_frame
            tf.word_wrap = False
            p   = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER
            run = p.add_run()
            run.text           = ev["date"]
            run.font.name      = FONT_BODY
            run.font.size      = Pt(11)
            run.font.bold      = True
            run.font.color.rgb = theme["title"]

        tb2 = slide.shapes.add_textbox(int(lx), int(line_y + Inches(0.22)),
                                       int(label_w), int(Inches(1.0)))
        tf2 = tb2.text_frame
        tf2.word_wrap = True
        p2   = tf2.paragraphs[0]
        p2.alignment = PP_ALIGN.CENTER
        run2 = p2.add_run()
        run2.text           = ev["label"]
        run2.font.name      = FONT_BODY
        run2.font.size      = Pt(font_size)
        run2.font.color.rgb = theme["body"]

    footer(slide, meta, theme)
    page_num(slide, idx, theme)