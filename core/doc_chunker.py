from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from openai import AsyncOpenAI

from config import OPENAI_KEY, MODEL_ANALYZE

client = AsyncOpenAI(api_key=OPENAI_KEY)

MIN_SECTION_CHARS  = 250
MAX_SECTION_CHARS  = 10_000
MERGE_SIM_THRESHOLD = 0.82
CLASSIFY_CONCURRENCY = asyncio.Semaphore(8)

_embed_model = None


def _load_embed_model():
    global _embed_model
    if _embed_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _embed_model = SentenceTransformer("all-MiniLM-L6-v2")
        except ImportError:
            _embed_model = False
    return _embed_model


def _vectorize(texts: list[str]) -> Optional[np.ndarray]:
    model = _load_embed_model()
    if not model:
        return None
    vecs  = model.encode(texts, convert_to_numpy=True, show_progress_bar=False)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
    return vecs / norms


@dataclass
class Section:
    index:      int
    heading:    str
    content:    str
    depth:      int = 2
    char_count: int = 0

    layout_hint:           str       = "bullets"
    has_table:             bool      = False
    has_timeline:          bool      = False
    has_image_ref:         bool      = False
    estimated_slide_count: int       = 1
    key_facts:             list[str] = field(default_factory=list)
    summary:               str       = ""

    def __post_init__(self):
        self.char_count = len(self.content)

    def to_prompt_block(self) -> str:
        flags = []
        if self.has_table:    flags.append("HAS_TABLE")
        if self.has_timeline: flags.append("HAS_TIMELINE")
        if self.has_image_ref: flags.append("HAS_IMAGE")
        flag_str = f"  [{', '.join(flags)}]" if flags else ""

        facts = "\n".join(f"    • {f}" for f in self.key_facts)
        return (
            f"## SECTION {self.index}: {self.heading}{flag_str}\n"
            f"  layout_hint: {self.layout_hint} | slides: {self.estimated_slide_count}\n"
            f"  summary: {self.summary}\n"
            f"  key_facts:\n{facts}"
        )

    @property
    def embed_text(self) -> str:
        snippet = self.content[:400].replace("\n", " ")
        return f"{self.heading}. {snippet}"


@dataclass
class SectionManifest:
    sections: list[Section] = field(default_factory=list)

    def get_section(self, index: int) -> Optional[Section]:
        for s in self.sections:
            if s.index == index:
                return s
        return None

    def to_schema_prompt(self) -> str:
        return "\n\n".join(s.to_prompt_block() for s in self.sections)

    def content_for_slide(self, section_indices: list[int]) -> str:
        parts = []
        for idx in section_indices:
            sec = self.get_section(idx)
            if sec:
                parts.append(f"### {sec.heading}\n{sec.content}")
        return "\n\n".join(parts)

    def full_content(self) -> str:
        return "\n\n".join(
            f"### {s.heading}\n{s.content}" for s in self.sections
        )


_HEADING_PATTERN = re.compile(r"^(#{1,4})\s+(.+)$", re.MULTILINE)


def _split_by_headings(markdown: str) -> list[tuple[int, str, str]]:
    matches = list(_HEADING_PATTERN.finditer(markdown))
    if not matches:
        paragraphs = [p.strip() for p in re.split(r"\n{3,}", markdown) if p.strip()]
        chunks = []
        for i, p in enumerate(paragraphs):
            first_line = p.split("\n")[0][:60]
            chunks.append((2, first_line or f"Section {i + 1}", p))
        return chunks or [(2, "Document", markdown)]

    chunks: list[tuple[int, str, str]] = []
    for i, m in enumerate(matches):
        depth   = min(len(m.group(1)), 3)
        heading = m.group(2).strip()
        start   = m.end()
        end     = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        body    = markdown[start:end].strip()
        chunks.append((depth, heading, body))

    preamble = markdown[:matches[0].start()].strip()
    if preamble and len(preamble) > MIN_SECTION_CHARS:
        chunks.insert(0, (1, "Overview", preamble))

    return chunks


def _merge_similar_sections(
    chunks: list[tuple[int, str, str]],
    threshold: float = MERGE_SIM_THRESHOLD,
) -> list[tuple[int, str, str]]:
    if len(chunks) <= 1:
        return chunks

    model = _load_embed_model()
    if not model:
        return chunks

    texts  = [f"{h}. {b[:300]}" for (_, h, b) in chunks]
    vecs   = _vectorize(texts)
    if vecs is None:
        return chunks

    absorbed = [False] * len(chunks)
    result: list[tuple[int, str, str]] = []

    i = 0
    while i < len(chunks):
        if absorbed[i]:
            i += 1
            continue

        depth, heading, body = chunks[i]

        if (
            i + 1 < len(chunks)
            and depth >= 3
            and chunks[i + 1][0] >= 3
            and not absorbed[i + 1]
        ):
            similarity = float(np.dot(vecs[i], vecs[i + 1]))
            if similarity >= threshold:
                _, h2, b2   = chunks[i + 1]
                absorbed[i + 1] = True
                body    = body + "\n\n" + b2
                heading = f"{heading} / {h2}"

        result.append((depth, heading, body))
        i += 1

    return result


def _split_oversized(heading: str, body: str, depth: int, max_chars: int) -> list[tuple[int, str, str]]:
    if len(body) <= max_chars:
        return [(depth, heading, body)]

    paragraphs = re.split(r"\n{2,}", body)
    output: list[tuple[int, str, str]] = []
    buffer = ""
    part   = 1

    for para in paragraphs:
        if buffer and len(buffer) + len(para) > max_chars:
            output.append((depth, f"{heading} (part {part})", buffer.strip()))
            buffer = para
            part  += 1
        else:
            buffer = buffer + "\n\n" + para if buffer else para

    if buffer.strip():
        output.append((depth, f"{heading} (part {part})", buffer.strip()))

    return output


def _enforce_size_limits(
    chunks: list[tuple[int, str, str]],
    min_chars: int = MIN_SECTION_CHARS,
    max_chars: int = MAX_SECTION_CHARS,
) -> list[tuple[int, str, str]]:
    expanded: list[tuple[int, str, str]] = []
    for depth, heading, body in chunks:
        expanded.extend(_split_oversized(heading, body, depth, max_chars))

    merged: list[tuple[int, str, str]] = []
    for depth, heading, body in expanded:
        if merged and len(body) < min_chars:
            pd, ph, pb = merged[-1]
            merged[-1] = (pd, f"{ph} / {heading}", pb + "\n\n" + body)
        else:
            merged.append((depth, heading, body))

    return merged


def _strip_duplicate_paragraphs(text: str, window: int = 400) -> str:
    paragraphs = re.split(r"\n{2,}", text)
    seen: set[str] = set()
    output: list[str] = []

    for p in paragraphs:
        key = p.strip()[:window]
        if key and key in seen:
            continue
        seen.add(key)
        output.append(p)

    return "\n\n".join(output)


_CLASSIFY_SYSTEM = """
You are a document analysis assistant. Read the provided section and return a JSON object.
Return ONLY raw JSON — no markdown fences.

JSON schema:
{
  "layout_hint":           "bullets | table | timeline | quote | two_column",
  "has_table":             true | false,
  "has_timeline":          true | false,
  "has_image_ref":         true | false,
  "estimated_slide_count": integer (1–4),
  "key_facts":             ["string", ...],
  "summary":               "string (1–2 sentences, max 40 words)"
}

Rules:
- layout_hint "table": a scoring matrix, comparison grid, or structured rows exist.
- layout_hint "timeline": 3+ distinct dated milestones appear in sequence.
- layout_hint "quote": a single standout statement, mission, or key metric.
- layout_hint "two_column": parallel lists or side-by-side comparisons.
- layout_hint "bullets": default for narrative or mixed content.
- has_table: true ONLY if markdown table rows (| separators) with real data are present.
- has_timeline: true ONLY if 3+ distinct date+milestone pairs appear.
- has_image_ref: true if [Figure page N:...] caption appears.
- estimated_slide_count: 1–4 based on content richness.
- key_facts: 3–6 specific, verifiable facts (names, numbers, dates, requirements).
"""


async def _classify_section(section: Section) -> Section:
    async with CLASSIFY_CONCURRENCY:
        prompt   = f"SECTION HEADING: {section.heading}\n\nCONTENT:\n{section.content}"
        response = await client.chat.completions.create(
            model=MODEL_ANALYZE,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": _CLASSIFY_SYSTEM},
                {"role": "user",   "content": prompt},
            ],
        )
        data = json.loads(response.choices[0].message.content)
        section.layout_hint           = data.get("layout_hint", "bullets")
        section.has_table             = bool(data.get("has_table", False))
        section.has_timeline          = bool(data.get("has_timeline", False))
        section.has_image_ref         = bool(data.get("has_image_ref", False))
        section.estimated_slide_count = int(data.get("estimated_slide_count", 1))
        section.key_facts             = data.get("key_facts", [])
        section.summary               = data.get("summary", "")
        return section


def _parse_sections(markdown: str) -> list[Section]:
    raw    = _split_by_headings(markdown)
    merged = _merge_similar_sections(raw)
    sized  = _enforce_size_limits(merged)

    sections = []
    for idx, (depth, heading, body) in enumerate(sized):
        body = _strip_duplicate_paragraphs(body)
        sections.append(Section(index=idx, heading=heading, content=body, depth=depth))

    return sections


async def build_manifest(markdown: str) -> SectionManifest:
    sections   = _parse_sections(markdown)
    classified = await asyncio.gather(*[_classify_section(s) for s in sections])
    return SectionManifest(sections=list(classified))