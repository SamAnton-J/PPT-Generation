import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

from config import RUNS_DIR
from core.extractor import extract
from core.image_captioner import caption_all
from core.doc_analyzer import analyze
from core.doc_chunker import build_manifest
from core.schema_generator import generate_schema
from core.content_planner import fill_content
from core.visual_assigner import assign
from core.visual_generator import generate_visuals
from renderer.pptx_renderer import render


def _embed_captions_into_markdown(md: str, images: list, captions: list[str]) -> str:
    for img, caption in zip(images, captions):
        img["description"] = caption
        marker      = f"![]({img['name']})"
        replacement = f"[Figure page {img['page']}: {caption}]\n"
        md          = md.replace(marker, replacement, 1)
    return md


def _divider(label: str):
    print(f"\n{'─' * 60}")
    print(f"  {label}")
    print(f"{'─' * 60}")


def _write(path: Path, content: str):
    path.write_text(content, encoding="utf-8")
    print(f"  saved → {path.relative_to(RUNS_DIR.parent)}")


async def debug_run(pdf_path: Path):
    run_id  = uuid.uuid4().hex[:8]
    run_dir = RUNS_DIR / f"debug_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)

    wall_start = time.perf_counter()

    print(f"\n{'=' * 60}")
    print(f"  DEBUG RUN : {run_id}")
    print(f"  FILE      : {pdf_path.name}")
    print(f"  OUTPUT    : {run_dir}")
    print(f"{'=' * 60}")

    _divider("STEP 1 — Extract markdown + images")
    t = time.perf_counter()
    md, images = await extract(pdf_path, run_dir)
    print(f"  chars  : {len(md):,}")
    print(f"  images : {len(images)}")
    print(f"  time   : {time.perf_counter() - t:.2f}s")
    _write(run_dir / "01_raw_markdown.md", md)
    _write(run_dir / "01_image_registry.json",
           json.dumps([{"id": i["id"], "page": i["page"], "path": i["path"]} for i in images], indent=2))

    _divider("STEP 2 — Caption images")
    t = time.perf_counter()
    if images:
        captions = await caption_all(images)
        md       = _embed_captions_into_markdown(md, images, captions)
        print(f"  captions : {len(captions)}")
        print(f"  time     : {time.perf_counter() - t:.2f}s")
        _write(run_dir / "02_image_captions.json",
               json.dumps({img["id"]: cap for img, cap in zip(images, captions)}, indent=2))
    else:
        print("  no images — skipping")
    _write(run_dir / "02_markdown_with_captions.md", md)

    _divider("STEP 3 — Analyze document DNA")
    t   = time.perf_counter()
    dna = await analyze(md)
    print(f"  doc_type              : {dna.doc_type}")
    print(f"  purpose               : {dna.purpose}")
    print(f"  audience              : {dna.audience}")
    print(f"  tone                  : {dna.tone}")
    print(f"  visual_density        : {dna.visual_density}")
    print(f"  suggested_slide_count : {dna.suggested_slide_count}")
    print(f"  summary               : {dna.one_line_summary}")
    print(f"  sections              : {', '.join(dna.primary_sections)}")
    print(f"  time                  : {time.perf_counter() - t:.2f}s")
    _write(run_dir / "03_doc_dna.json", dna.model_dump_json(indent=2))

    _divider("STEP 4 — Build section manifest")
    t        = time.perf_counter()
    manifest = await build_manifest(md)
    print(f"  sections : {len(manifest.sections)}")
    print(f"  time     : {time.perf_counter() - t:.2f}s")
    print()
    for s in manifest.sections:
        tags     = []
        if s.has_table:    tags.append("TABLE")
        if s.has_timeline: tags.append("TIMELINE")
        if s.has_image_ref: tags.append("IMAGE")
        tag_str  = f" [{','.join(tags)}]" if tags else ""
        print(f"    [{s.index:02d}] {s.heading[:50]:<50} ~{s.estimated_slide_count}sl  {s.layout_hint:<10}{tag_str}")

    manifest_data = [
        {
            "index":                s.index,
            "heading":              s.heading,
            "char_count":           s.char_count,
            "layout_hint":          s.layout_hint,
            "has_table":            s.has_table,
            "has_timeline":         s.has_timeline,
            "has_image_ref":        s.has_image_ref,
            "estimated_slide_count": s.estimated_slide_count,
            "key_facts":            s.key_facts,
            "summary":              s.summary,
        }
        for s in manifest.sections
    ]
    _write(run_dir / "04_manifest.json", json.dumps(manifest_data, indent=2))

    _divider("STEP 5 — Generate slide schema")
    t    = time.perf_counter()
    deck = await generate_schema(manifest, dna)
    print(f"  slides planned : {len(deck.slides)}")
    print(f"  theme          : {deck.meta.theme}")
    print(f"  title          : {deck.meta.title}")
    print(f"  time           : {time.perf_counter() - t:.2f}s")
    print()
    for i, s in enumerate(deck.slides):
        print(f"    [{i:02d}] {s.layout_type:<18} {s.visual_hint:<8} sec={s.section_indices}  {s.title or ''}")
    _write(run_dir / "05_slide_schema.json", deck.model_dump_json(indent=2))

    _divider("STEP 6 — Fill slide content")
    t    = time.perf_counter()
    deck = await fill_content(deck, manifest)
    print(f"  time : {time.perf_counter() - t:.2f}s")
    _write(run_dir / "06_deck_filled.json", deck.model_dump_json(indent=2))

    content_lines = []
    for i, s in enumerate(deck.slides):
        content_lines.append(f"## Slide {i:02d} — {s.title or '(no title)'}")
        content_lines.append(f"Layout: `{s.layout_type}`")
        content_lines.append("")
        c = s.content
        if c.bullets:
            for b in c.bullets:
                content_lines.append(f"- {b}")
        if c.left:
            content_lines.append("**Left:**")
            for b in c.left: content_lines.append(f"- {b}")
        if c.right:
            content_lines.append("**Right:**")
            for b in c.right: content_lines.append(f"- {b}")
        if c.quote:
            content_lines.append(f"> {c.quote}")
            if c.attribution: content_lines.append(f"> — {c.attribution}")
        if c.headers:
            content_lines.append("| " + " | ".join(c.headers) + " |")
            content_lines.append("| " + " | ".join(["---"] * len(c.headers)) + " |")
            for row in (c.rows or []):
                content_lines.append("| " + " | ".join(row) + " |")
        if c.items:
            for item in c.items:
                content_lines.append(f"- **{item.get('year', '')}** — {item.get('label', '')}")
        if c.paragraph:
            content_lines.append(c.paragraph)
        content_lines.extend(["", "---", ""])
    _write(run_dir / "06_deck_content.md", "\n".join(content_lines))

    _divider("STEP 7 — Assign extracted visuals")
    deck     = assign(deck, images)
    assigned = [(s.title, s.image_id) for s in deck.slides if s.image_id]
    print(f"  assigned : {len(assigned)} image(s)")
    for title, img_id in assigned:
        print(f"    {title!r} ← {img_id}")
    _write(run_dir / "07_deck_with_visuals.json", deck.model_dump_json(indent=2))

    _divider("STEP 8 — Generate AI visuals")
    t         = time.perf_counter()
    needs_gen = [s for s in deck.slides if s.visual_hint == "generate" and s.ai_visual_prompt]
    print(f"  slides needing AI visual : {len(needs_gen)}")
    deck      = await generate_visuals(deck, run_dir)
    generated = [s for s in deck.slides if s.ai_image_path]
    print(f"  generated : {len(generated)}")
    print(f"  time      : {time.perf_counter() - t:.2f}s")
    _write(run_dir / "08_deck_final.json", deck.model_dump_json(indent=2))

    _divider("STEP 9 — Render PPTX")
    t        = time.perf_counter()
    out_path = run_dir / f"deck_{run_id}.pptx"
    render(deck, out_path)
    print(f"  time : {time.perf_counter() - t:.2f}s")

    total   = time.perf_counter() - wall_start
    summary = {
        "run_id":       run_id,
        "file":         pdf_path.name,
        "doc_type":     dna.doc_type,
        "audience":     dna.audience,
        "tone":         dna.tone,
        "sections":     len(manifest.sections),
        "slide_count":  len(deck.slides),
        "images_found": len(images),
        "summary":      dna.one_line_summary,
        "pptx":         str(out_path),
        "total_time_s": round(total, 2),
    }
    _write(run_dir / "00_run_summary.json", json.dumps(summary, indent=2))

    print(f"\n{'=' * 60}")
    print(f"  Complete in {total:.2f}s")
    print(f"  PPTX    → {out_path}")
    print(f"  Run dir → {run_dir}")
    print(f"{'=' * 60}\n")

    print("  Artifacts saved:")
    for f in sorted(run_dir.iterdir()):
        if f.is_file():
            print(f"    {f.name:<42} {f.stat().st_size:>8,} bytes")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python debug.py <path/to/document.pdf>")
        sys.exit(1)
    asyncio.run(debug_run(Path(sys.argv[1])))