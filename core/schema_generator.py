import json
import math

from openai import AsyncOpenAI

from config import OPENAI_KEY, MODEL_SCHEMA
from schemas.slide import Deck, DeckMeta, DocDNA, Slide, SlideContent
from core.doc_chunker import SectionManifest

client = AsyncOpenAI(api_key=OPENAI_KEY)

_SYSTEM_PROMPT = """
You are a presentation architect. You receive a SECTION MANIFEST and DOCUMENT DNA.
Design the optimal slide deck.

Return ONLY raw JSON — no markdown fences, no explanation.

JSON schema:
{
  "meta": {
    "title":        "string — deck title from document",
    "subtitle":     "string — short descriptor or tagline",
    "author":       "string or null",
    "organization": "string or null",
    "doc_type":     "string",
    "theme":        "minimal | dark | vibrant"
  },
  "slides": [
    {
      "title":            "SHORT UPPERCASE TITLE — max 6 words",
      "layout_type":      "cover | bullets | two_column | table | quote | image_right | image_left | image_full | timeline | section_divider",
      "content":          {},
      "visual_hint":      "none | extract | generate",
      "ai_visual_prompt": "string or null",
      "section_indices":  [0, 1],
      "notes":            "string or null"
    }
  ]
}

LAYOUT RULES:
- Slide 0: always "cover".
- "table": for sections with has_table=true.
- "timeline": for sections with has_timeline=true.
- "section_divider": for major topic shifts only (1-2 max per deck).
- "two_column": for parallel comparisons or side-by-side criteria.
- "quote": for a single standout statement, mission, or key metric.
- "bullets": default for narrative content.
- Every section in the manifest MUST be covered — never skip.
- Leave content as empty {} — the content_planner fills it later.

SLIDE DENSITY RULES — CRITICAL:
- A section with estimated_slide_count=1 should produce EXACTLY 1 slide.
- A section with estimated_slide_count=2 should produce AT MOST 2 slides.
- A section with char_count < 400 should NEVER get its own slide — merge
  it with an adjacent section by listing both indices: [4, 5].
- Do NOT create multiple slides with identical section_indices unless the
  section has estimated_slide_count >= 2 AND char_count > 1500.
- If a section has has_table=true and estimated_slide_count=3, produce
  ONE table slide (full specs) and combine remaining content into bullets.
  Never produce 3 identical table slides from the same section.
- Avoid any slide that would have fewer than 3 bullets or 3 table rows.

VISUAL HINT RULES:
- "extract": ONLY when has_image_ref=true. Uses actual document images.
- "generate": when an AI visual meaningfully aids comprehension.
  Write a rich, specific DALL-E 3 prompt in ai_visual_prompt that reflects
  the document type and slide topic. End with:
  "professional illustration, clean composition, no text overlay, 16:9"
- "none": tables, timelines, quotes, section dividers, admin content.
- Prefer "extract" over "generate". Max 4 AI-generated visuals per deck.
- Do NOT assign visuals to table, timeline, quote, or section_divider layouts.

VISUAL BALANCE: aim for visuals on 25-40% of slides.

THEME: "dark" for tech/executive, "vibrant" for marketing/creative, "minimal" for everything else.
"""

IMAGE_LAYOUTS    = {"image_right", "image_left", "image_full"}
NON_IMAGE_LAYOUTS = {"table", "timeline", "quote", "section_divider", "cover"}


def _force_image_layout(slide: Slide) -> None:
    if slide.layout_type not in IMAGE_LAYOUTS:
        slide.layout_type = "image_right"


def _remove_visual(slide: Slide) -> None:
    slide.visual_hint      = "none"
    slide.ai_visual_prompt = None
    if slide.layout_type in IMAGE_LAYOUTS:
        slide.layout_type = "bullets"


def _fallback_visual_prompt(title: str, dna: DocDNA) -> str:
    doc_label = dna.doc_type.replace("_", " ")
    return (
        f"Professional illustration for a {doc_label} presentation slide titled '{title}', "
        f"audience: {dna.audience}. Abstract concept representing {title.lower()}. "
        f"Clean modern design, slate blue and white palette, "
        f"professional illustration, clean composition, no text overlay, 16:9."
    )


def _deduplicate_slide_sections(slides: list[Slide], manifest: SectionManifest) -> list[Slide]:
    from collections import defaultdict

    by_key: dict[str, list[int]] = defaultdict(list)
    for i, slide in enumerate(slides):
        key = str(sorted(slide.section_indices))
        by_key[key].append(i)

    for key, positions in by_key.items():
        if len(positions) <= 1:
            continue

        indices    = slides[positions[0]].section_indices
        max_slides = max(
            (manifest.get_section(idx).estimated_slide_count or 1)
            for idx in indices
            if manifest.get_section(idx)
        )
        allowed = min(max_slides, len(positions))

        for rank, pos in enumerate(positions):
            if rank == 0:
                continue
            if rank < allowed:
                s = slides[pos]
                if s.layout_type == "table":
                    s.layout_type = "bullets"
            else:
                slides[pos] = None

    return [s for s in slides if s is not None]


def _collapse_thin_slides(slides: list[Slide], manifest: SectionManifest) -> list[Slide]:
    output: list[Slide] = []
    i = 0
    while i < len(slides):
        slide = slides[i]

        if slide.layout_type in ("cover", "section_divider", "table", "timeline"):
            output.append(slide)
            i += 1
            continue

        sections    = [manifest.get_section(idx) for idx in slide.section_indices if manifest.get_section(idx)]
        total_chars = sum(s.char_count for s in sections)
        total_facts = sum(len(s.key_facts) for s in sections)
        is_thin     = total_chars < 300 or (total_facts < 3 and total_chars < 600)

        if is_thin and i + 1 < len(slides):
            next_slide = slides[i + 1]
            merged     = list(dict.fromkeys(slide.section_indices + next_slide.section_indices))
            next_slide.section_indices = merged
            i += 1
            continue

        output.append(slide)
        i += 1

    return output


def _apply_post_processing(slides: list[Slide], dna: DocDNA, manifest: SectionManifest) -> list[Slide]:
    MAX_AI = 4
    MIN_VISUAL_COVERAGE = 0.20

    ai_count      = 0
    extract_count = 0

    for slide in slides:
        if slide.layout_type in NON_IMAGE_LAYOUTS and slide.visual_hint != "none":
            _remove_visual(slide)
            continue
        if slide.visual_hint == "extract":
            _force_image_layout(slide)
            extract_count += 1
        elif slide.visual_hint == "generate":
            if not slide.ai_visual_prompt:
                _remove_visual(slide)
                continue
            _force_image_layout(slide)
            ai_count += 1
            if ai_count > MAX_AI:
                _remove_visual(slide)
                ai_count -= 1

    slides = _deduplicate_slide_sections(slides, manifest)
    slides = _collapse_thin_slides(slides, manifest)

    content_slides  = [s for s in slides if s.layout_type not in NON_IMAGE_LAYOUTS]
    total_visuals   = extract_count + ai_count
    coverage        = total_visuals / max(len(content_slides), 1)
    needs_more      = dna.visual_density in ("medium", "high") and coverage < MIN_VISUAL_COVERAGE

    if needs_more and content_slides and ai_count < MAX_AI:
        target = math.ceil(MIN_VISUAL_COVERAGE * len(content_slides))
        for slide in content_slides:
            if slide.visual_hint == "none" and ai_count < MAX_AI:
                slide.visual_hint      = "generate"
                slide.ai_visual_prompt = _fallback_visual_prompt(slide.title or "", dna)
                slide.layout_type      = "image_right"
                ai_count += 1
                if total_visuals + ai_count >= target:
                    break

    print(f"Schema: {len(slides)} slides | {extract_count} extracted + {ai_count} generated visuals")
    return slides


async def generate_schema(manifest: SectionManifest, dna: DocDNA) -> Deck:
    manifest_block = manifest.to_schema_prompt()

    user_prompt = f"""
DOCUMENT DNA:
  doc_type:              {dna.doc_type}
  purpose:               {dna.purpose}
  audience:              {dna.audience}
  tone:                  {dna.tone}
  visual_density:        {dna.visual_density}
  suggested_slide_count: {dna.suggested_slide_count}
  summary:               {dna.one_line_summary}

SECTION MANIFEST ({len(manifest.sections)} sections):
{manifest_block}
"""

    response = await client.chat.completions.create(
        model=MODEL_SCHEMA,
        temperature=0.1,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",   "content": user_prompt},
        ],
    )

    data   = json.loads(response.choices[0].message.content)
    meta   = DeckMeta(**data.get("meta", {}))
    slides = []

    for s in data.get("slides", []):
        try:
            content = SlideContent(**s.get("content", {}))
        except Exception:
            content = SlideContent()

        slide = Slide(
            title            = s.get("title"),
            layout_type      = s.get("layout_type", "bullets"),
            content          = content,
            visual_hint      = s.get("visual_hint", "none"),
            ai_visual_prompt = s.get("ai_visual_prompt"),
            notes            = s.get("notes"),
            section_indices  = s.get("section_indices", []),
        )
        slides.append(slide)

    slides = _apply_post_processing(slides, dna, manifest)
    return Deck(meta=meta, dna=dna, slides=slides)