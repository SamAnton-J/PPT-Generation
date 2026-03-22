from __future__ import annotations

import math
import os
from typing import Dict, List, Optional

import numpy as np

from schemas.slide import Deck, Slide

SEMANTIC_WEIGHT  = 0.70
PROXIMITY_WEIGHT = 0.30
PAGE_DECAY_RATE  = 5.0
MIN_MATCH_SCORE  = 0.20

LAYOUTS_NEEDING_IMAGE = {"image_right", "image_left", "image_full", "cover"}
DEFAULT_IMAGE_LAYOUT  = "image_right"

_CAPTION_KEYWORDS = [
    "map", "aerial", "boundary", "diagram", "chart", "table", "timeline",
    "plan", "section", "logo", "seal", "campus", "site", "floor plan",
    "elevation", "render", "perspective", "photo", "image", "figure",
    "graph", "screenshot", "highlighted", "outlined", "urban", "district",
]

_embed_model = None


def _load_model():
    global _embed_model
    if _embed_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _embed_model = SentenceTransformer("all-MiniLM-L6-v2")
            print("Sentence-transformers loaded for visual assignment")
        except ImportError:
            _embed_model = False
            print("Sentence-transformers unavailable — using keyword fallback for visual assignment")
    return _embed_model


def _vectorize(texts: list[str]) -> Optional[np.ndarray]:
    model = _load_model()
    if not model:
        return None
    vecs  = model.encode(texts, convert_to_numpy=True, show_progress_bar=False)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-9
    return vecs / norms


def _slide_to_text(slide: Slide) -> str:
    parts = [slide.title or ""]
    c = slide.content
    if c.bullets:   parts.extend(c.bullets[:5])
    if c.left:      parts.extend(c.left[:3])
    if c.right:     parts.extend(c.right[:3])
    if c.paragraph: parts.append(c.paragraph[:200])
    if c.quote:     parts.append(c.quote[:200])
    return " ".join(p for p in parts if p)[:600]


def _proximity_score(slide_pages: list[int], image_page: Optional[int]) -> float:
    if not slide_pages or image_page is None:
        return 0.5
    closest = min(abs(image_page - p) for p in slide_pages)
    return math.exp(-closest / PAGE_DECAY_RATE)


def _keyword_score(slide: Slide, image: Dict) -> float:
    title_words = set((slide.title or "").lower().split())
    caption     = image.get("description", "").lower()
    kw_hits     = sum(1 for kw in _CAPTION_KEYWORDS if kw in caption)
    title_hits  = sum(2 for w in title_words if len(w) > 3 and w in caption)
    return min((kw_hits + title_hits) / 10.0, 1.0)


def _get_slide_pages(slide: Slide, images: List[Dict]) -> list[int]:
    if slide.image_id:
        for img in images:
            if img["id"] == slide.image_id and img.get("page"):
                return [img["page"]]
    return []


def assign(deck: Deck, images: List[Dict]) -> Deck:
    if not images:
        return deck

    candidates = [s for s in deck.slides if s.visual_hint == "extract"]
    if not candidates:
        return deck

    slide_texts   = [_slide_to_text(s) for s in candidates]
    caption_texts = [img.get("description", img.get("name", "")) for img in images]

    slide_vecs  = _vectorize(slide_texts)
    image_vecs  = _vectorize(caption_texts)
    use_vectors = slide_vecs is not None and image_vecs is not None

    sim_matrix = (slide_vecs @ image_vecs.T) if use_vectors else None

    claimed: set[str] = set()

    for si, slide in enumerate(candidates):
        if slide.layout_type not in LAYOUTS_NEEDING_IMAGE:
            slide.layout_type = DEFAULT_IMAGE_LAYOUT

        slide_pages = _get_slide_pages(slide, images)
        best_img    = None
        best_score  = -1.0

        for ji, img in enumerate(images):
            if img["id"] in claimed:
                continue

            sem_score   = float(sim_matrix[si, ji]) if use_vectors else _keyword_score(slide, img)
            prox_score  = _proximity_score(slide_pages, img.get("page"))
            total       = sem_score * SEMANTIC_WEIGHT + prox_score * PROXIMITY_WEIGHT

            if total > best_score:
                best_score = total
                best_img   = img

        if best_img is None or best_score < MIN_MATCH_SCORE:
            slide.visual_hint = "none"
            slide.layout_type = "bullets"
            print(f"No suitable image for '{slide.title}' (best score: {best_score:.2f}), using bullets")
            continue

        slide.image_id          = best_img["id"]
        slide.image_path        = os.path.abspath(best_img["path"])
        slide.image_description = best_img.get("description", "")
        claimed.add(best_img["id"])

        print(f"Assigned '{slide.title}' → {best_img['id']} (page {best_img.get('page')}, score: {best_score:.2f})")

    leftover = [img["id"] for img in images if img["id"] not in claimed]
    if leftover:
        print(f"{len(leftover)} image(s) unassigned: {leftover}")

    return deck