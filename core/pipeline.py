import json
import uuid
from pathlib import Path

from config import RUNS_DIR, SAVE_ARTIFACTS
from core.extractor import extract
from core.image_captioner import caption_all
from core.doc_analyzer import analyze
from core.doc_chunker import build_manifest
from core.schema_generator import generate_schema
from core.content_planner import fill_content
from core.visual_assigner import assign
from core.visual_generator import generate_visuals
from renderer.pptx_renderer import render
from schemas.slide import Deck


def _embed_captions(markdown: str, images: list, captions: list[str]) -> str:
    for img, caption in zip(images, captions):
        img["description"] = caption
        marker      = f"![]({img['name']})"
        replacement = f"[Figure page {img['page']}: {caption}]\n"
        markdown    = markdown.replace(marker, replacement, 1)
    return markdown


async def run(pdf_path: Path) -> dict:
    run_id  = uuid.uuid4().hex[:8]
    run_dir = RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n{'=' * 50}")
    print(f"  Run:  {run_id}")
    print(f"  File: {pdf_path.name}")
    print(f"{'=' * 50}")

    print("\n[1/8] Extracting markdown and images...")
    markdown, images = await extract(pdf_path, run_dir)
    print(f"      {len(markdown):,} chars | {len(images)} images")

    print("\n[2/8] Captioning images...")
    if images:
        captions = await caption_all(images)
        markdown = _embed_captions(markdown, images, captions)
        print(f"      {len(captions)} captions done")
    else:
        print("      No images found")

    print("\n[3/8] Analyzing document DNA...")
    dna = await analyze(markdown)
    print(f"      type={dna.doc_type}  audience={dna.audience}  target_slides={dna.suggested_slide_count}")

    print("\n[4/8] Building section manifest...")
    manifest = await build_manifest(markdown)
    print(f"      {len(manifest.sections)} sections classified")
    for s in manifest.sections:
        tags = []
        if s.has_table:    tags.append("table")
        if s.has_timeline: tags.append("timeline")
        if s.has_image_ref: tags.append("image")
        tag_str = f" [{','.join(tags)}]" if tags else ""
        print(f"      [{s.index:02d}] {s.heading[:55]:<55} ~{s.estimated_slide_count}sl{tag_str}")

    print("\n[5/8] Generating slide schema...")
    deck: Deck = await generate_schema(manifest, dna)
    print(f"      {len(deck.slides)} slides planned")

    print("\n[6/8] Writing slide content...")
    deck = await fill_content(deck, manifest)
    print(f"      {len(deck.slides)} slides filled")

    print("\n[7/8] Assigning visuals...")
    deck = assign(deck, images)
    deck = await generate_visuals(deck, run_dir)

    print("\n[8/8] Rendering PPTX...")
    out_path = run_dir / f"deck_{run_id}.pptx"
    render(deck, out_path)

    if SAVE_ARTIFACTS:
        (run_dir / "markdown.md").write_text(markdown, encoding="utf-8")
        (run_dir / "dna.json").write_text(dna.model_dump_json(indent=2), encoding="utf-8")
        (run_dir / "manifest.json").write_text(
            json.dumps([vars(s) for s in manifest.sections], indent=2, default=str),
            encoding="utf-8",
        )
        (run_dir / "deck.json").write_text(deck.model_dump_json(indent=2), encoding="utf-8")

    print(f"\n  Done → {out_path}")
    print(f"{'=' * 50}\n")

    return {
        "run_id":      run_id,
        "pptx_path":   str(out_path),
        "doc_type":    dna.doc_type,
        "slide_count": len(deck.slides),
        "sections":    len(manifest.sections),
        "summary":     dna.one_line_summary,
    }