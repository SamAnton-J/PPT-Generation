from __future__ import annotations
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


LayoutType = Literal[
    "cover",
    "bullets",
    "two_column",
    "table",
    "quote",
    "image_right",
    "image_left",
    "image_full",
    "timeline",
    "section_divider",
]

VisualHint = Literal["none", "extract", "generate"]


class SlideContent(BaseModel):
    bullets:     Optional[list[str]] = None
    left:        Optional[list[str]] = None
    right:       Optional[list[str]] = None

    quote:       Optional[str] = None
    attribution: Optional[str] = None

    headers: Optional[list[str]]       = None
    rows:    Optional[list[list[str]]] = None

    items: Optional[list[dict[str, str]]] = None

    paragraph: Optional[str] = None
    subtitle:  Optional[str] = None

    extra: Optional[dict[str, Any]] = Field(default=None)


class Slide(BaseModel):
    title:       Optional[str] = None
    layout_type: LayoutType    = "bullets"
    content:     SlideContent  = Field(default_factory=SlideContent)

    visual_hint:       VisualHint    = "none"
    image_id:          Optional[str] = None
    image_path:        Optional[str] = None
    image_description: Optional[str] = None
    ai_visual_prompt:  Optional[str] = None
    ai_image_path:     Optional[str] = None

    section_indices: list[int] = Field(default_factory=list)

    notes: Optional[str] = None


class DeckMeta(BaseModel):
    title:        str = "Document Overview"
    subtitle:     str = ""
    author:       Optional[str] = None
    organization: Optional[str] = None
    doc_type:     str = "general"
    theme:        str = "minimal"


class DocDNA(BaseModel):
    doc_type:              str
    purpose:               str
    audience:              str
    tone:                  str
    primary_sections:      list[str]
    visual_density:        Literal["low", "medium", "high"]
    suggested_slide_count: int
    one_line_summary:      str


class Deck(BaseModel):
    meta:   DeckMeta
    dna:    DocDNA
    slides: list[Slide] = Field(default_factory=list)