import asyncio
import json

from openai import AsyncOpenAI

from config import OPENAI_KEY, MODEL_CONTENT
from schemas.slide import Deck, Slide, SlideContent
from core.doc_chunker import SectionManifest

client    = AsyncOpenAI(api_key=OPENAI_KEY)
_throttle = asyncio.Semaphore(6)

_WRITER_SYSTEM = """
You are a presentation content writer. Fill the given slide's content fields using ONLY the
provided source text. Return ONLY raw JSON — no markdown fences.

Return a single JSON object matching the slide's layout_type:

  cover:           { "paragraph": "...", "subtitle": "..." }
  bullets:         { "bullets": ["...", ...] }
  two_column:      { "left": ["...", ...], "right": ["...", ...] }
  table:           { "headers": ["...", ...], "rows": [["...", ...], ...] }
  quote:           { "quote": "...", "attribution": "..." }
  image_right | image_left: { "bullets": ["...", ...] }
  image_full:      { "paragraph": "..." }
  timeline:        { "items": [{"year": "...", "label": "..."}, ...] }
  section_divider: { "paragraph": "..." }

ACCURACY: Use ONLY information in the source text. Copy numbers/dates verbatim.
DENSITY:
- bullets / image_right / image_left: 4–7 bullets, 15–35 words each, specific facts.
- two_column: 4–6 items per column.
- table: ALL rows from source — do not truncate.
- timeline: one item per distinct date/milestone.
- section_divider: 1–2 sentences describing the section.
- If source lacks content for minimum density, use what exists.
"""

_FOCUSED_WRITER_SYSTEM = """
You are a presentation content writer. This slide covers a SPECIFIC ASPECT of a larger
section already used by a previous slide. Extract ONLY the content matching the focus.
Return ONLY raw JSON — no markdown fences.

Return a single JSON object matching the slide's layout_type:
  table:   { "headers": ["...", ...], "rows": [["...", ...], ...] }
  bullets: { "bullets": ["...", ...] }
  image_right | image_left: { "bullets": ["...", ...] }

RULES:
- Include ONLY facts/rows matching the focus — exclude everything already on the first slide.
- If fewer than 2 items match the focus, return {"bullets": ["<single relevant fact>"]}
- Copy numbers/names verbatim from source.
"""

_FOCUS_MAP = {
    "processor":  "processor, CPU, compute, SoC rows/facts only",
    "memory":     "memory, RAM, storage, SD card rows/facts only",
    "connect":    "connectivity, wireless, ethernet, bluetooth, USB rows/facts only",
    "video":      "video, display, HDMI, multimedia, camera rows/facts only",
    "power":      "power supply, input power, voltage, PoE rows/facts only",
    "price":      "pricing, list price, cost rows/facts only",
    "produc":     "production lifetime, compliance, environment rows/facts only",
    "physical":   "physical dimensions, board size rows/facts only",
    "gpio":       "GPIO, pin header rows/facts only",
    "safety":     "safety warnings, precautions facts only",
    "handling":   "handling guidelines, ESD, damage prevention facts only",
    "dimension":  "dimension measurements, sizes, spacing facts only",
    "component":  "component layout, board components facts only",
    "note":       "notes, disclaimers, reference information only",
    "warning":    "warnings, hazards, safety instructions only",
}

_FALLBACK_FOCUS = {
    1: "second half",
    2: "remaining unique",
    3: "any remaining",
}


def _resolve_focus(slide: Slide, occurrence: int) -> str | None:
    if occurrence == 0:
        return None
    title_lower = (slide.title or "").lower()
    for keyword, hint in _FOCUS_MAP.items():
        if keyword in title_lower:
            return hint
    label = _FALLBACK_FOCUS.get(occurrence, "remaining unique")
    return f"Extract the {label} facts not already covered"


def _is_sparse_slide(slide: Slide) -> bool:
    c = slide.content
    if c.bullets   and len(c.bullets) >= 3:   return False
    if c.rows      and len(c.rows)    >= 2:   return False
    if c.items     and len(c.items)   >= 2:   return False
    if c.left      and len(c.left)    >= 2:   return False
    if c.quote:                                return False
    if c.paragraph and len(c.paragraph) > 80: return False
    return True


async def _write_slide(slide: Slide, source_text: str, focus: str | None = None) -> Slide:
    async with _throttle:
        if focus:
            system = _FOCUSED_WRITER_SYSTEM
            prompt = (
                f"SLIDE TITLE:   {slide.title}\n"
                f"LAYOUT TYPE:   {slide.layout_type}\n"
                f"FOCUS:         {focus}\n\n"
                f"SOURCE TEXT:\n{source_text}\n\n"
                f"Extract ONLY content matching the focus for this {slide.layout_type} slide."
            )
        else:
            system = _WRITER_SYSTEM
            prompt = (
                f"SLIDE TITLE:   {slide.title}\n"
                f"LAYOUT TYPE:   {slide.layout_type}\n\n"
                f"SOURCE TEXT:\n{source_text}\n\n"
                f"Fill the content fields for this {slide.layout_type} slide."
            )

        response = await client.chat.completions.create(
            model=MODEL_CONTENT,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ],
        )
        data = json.loads(response.choices[0].message.content)
        try:
            slide.content = SlideContent(**data)
        except Exception:
            slide.content = SlideContent(
                bullets     = data.get("bullets"),
                left        = data.get("left"),
                right       = data.get("right"),
                quote       = data.get("quote"),
                attribution = data.get("attribution"),
                headers     = data.get("headers"),
                rows        = data.get("rows"),
                items       = data.get("items"),
                paragraph   = data.get("paragraph"),
                subtitle    = data.get("subtitle"),
            )
        return slide


def _absorb_sparse_slides(slides: list[Slide]) -> list[Slide]:
    if len(slides) < 2:
        return slides

    result = [slides[0]]
    for slide in slides[1:]:
        skip_types = ("cover", "section_divider", "table", "timeline", "quote")
        if _is_sparse_slide(slide) and slide.layout_type not in skip_types:
            prev = result[-1]
            if prev.layout_type in ("bullets", "image_right", "image_left"):
                existing = prev.content.bullets or []
                incoming = slide.content.bullets or []
                if incoming:
                    prev.content.bullets = existing + incoming
                    print(f"Absorbed sparse slide '{slide.title}' into '{prev.title}'")
                    continue
        result.append(slide)
    return result


async def fill_content(deck: Deck, manifest: SectionManifest) -> Deck:
    occurrence_tracker: dict[str, int] = {}
    work_items: list[tuple[Slide, str, str | None]] = []

    for slide in deck.slides:
        indices = slide.section_indices
        source  = (
            manifest.content_for_slide(indices)
            if indices
            else manifest.full_content()
        )

        if len(source) > 24_000:
            source = source[:16_800] + "\n\n...[truncated]...\n\n" + source[-7_200:]

        dedup_key  = f"{sorted(indices)}-{slide.layout_type}"
        occurrence = occurrence_tracker.get(dedup_key, 0)
        occurrence_tracker[dedup_key] = occurrence + 1

        focus = _resolve_focus(slide, occurrence)
        work_items.append((slide, source, focus))

    filled      = await asyncio.gather(*[_write_slide(s, src, foc) for s, src, foc in work_items])
    deck.slides = list(filled)
    deck.slides = _absorb_sparse_slides(deck.slides)

    return deck