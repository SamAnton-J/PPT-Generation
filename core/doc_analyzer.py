import json

from openai import AsyncOpenAI

from config import OPENAI_KEY, MODEL_ANALYZE, SLIDE_LIMIT
from schemas.slide import DocDNA

client = AsyncOpenAI(api_key=OPENAI_KEY)

MAX_INPUT_CHARS = 56_000

_SYSTEM_PROMPT = f"""
You are a document intelligence system. Analyze the provided markdown and return
a JSON object describing the document's properties.

Return ONLY raw JSON — no markdown fences, no explanation.

JSON schema:
{{
  "doc_type":              "string — infer freely, e.g.: resume, rfp, research_paper, legal_contract, financial_report, product_spec, meeting_notes, invoice, user_manual, pitch_deck, whitepaper, policy_document, technical_report, academic_paper, marketing_brief, ...",
  "purpose":               "string — inform | persuade | instruct | evaluate | record | sell | hire | request | summarise | ...",
  "audience":              "string — executive | technical | general | hiring_manager | investor | regulator | customer | academic | legal | ...",
  "tone":                  "string — formal | casual | academic | commercial | legal | technical | narrative | ...",
  "primary_sections":      ["exhaustive list of ALL section or topic names found — include subsections with substantial content"],
  "visual_density":        "low | medium | high",
  "suggested_slide_count": "integer between 5 and {SLIDE_LIMIT}",
  "one_line_summary":      "string — ≤20 words, plain English"
}}

Rules:
- Infer doc_type from the actual content, never default to a generic bucket.
- suggested_slide_count: reflect document complexity and volume. A 40-page
  technical spec warrants more slides than a 2-page resume.
- visual_density: low=text only, medium=some charts/images, high=image-heavy.
- primary_sections: list EVERY section found including appendices and schedules.
  Do not summarise or drop sections.
- Never invent sections not present in the document.
"""


def _sample_document(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text

    head_end       = int(limit * 0.60)
    mid_start      = len(text) // 2 - int(limit * 0.05)
    mid_end        = mid_start + int(limit * 0.10)
    tail_start     = len(text) - int(limit * 0.30)

    gap_before_mid = mid_start - head_end
    gap_before_tail = tail_start - mid_end

    return (
        text[:head_end]
        + f"\n\n... [{gap_before_mid:,} chars omitted] ...\n\n"
        + text[mid_start:mid_end]
        + f"\n\n... [{gap_before_tail:,} chars omitted] ...\n\n"
        + text[tail_start:]
    )


async def analyze(markdown: str) -> DocDNA:
    excerpt  = _sample_document(markdown, MAX_INPUT_CHARS)
    response = await client.chat.completions.create(
        model=MODEL_ANALYZE,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",   "content": excerpt},
        ],
    )
    data = json.loads(response.choices[0].message.content)
    return DocDNA(**data)