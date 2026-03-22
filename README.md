# PPT — AI-Powered PDF to PowerPoint Generator

An automated pipeline that converts any PDF document into a polished, structured `.pptx` presentation. The system uses a multi-stage LLM pipeline to parse the source document, plan slide structure, fill content, source visuals, and render the final file.

---

## Overview

Submit a PDF — a technical specification, RFP, research paper, product manual, or any structured document — and the system produces a complete slide deck. It handles document understanding, slide architecture, content writing, image matching, and rendering entirely automatically.

---

## Architecture

The pipeline runs eight sequential stages:

| Step | Module | Description |
|------|--------|-------------|
| 1 | `extractor.py` | Converts the PDF to Markdown using Docling; falls back to EasyOCR for scanned documents |
| 2 | `image_captioner.py` | Sends extracted images to GPT-4o Vision for detailed technical captions |
| 3 | `doc_analyzer.py` | Produces a Document DNA object: type, audience, tone, visual density, suggested slide count |
| 4 | `doc_chunker.py` | Splits Markdown by headings, merges semantically similar sections, and classifies each chunk |
| 5 | `schema_generator.py` | GPT-4o plans the full deck structure: slide titles, layout types, section assignments |
| 6 | `content_planner.py` | Fills each slide concurrently (up to 6 parallel calls) with focused, non-repetitive content |
| 7 | `visual_assigner.py` / `visual_generator.py` | Matches document images to slides; generates DALL-E 3 images where needed |
| 8 | `pptx_renderer.py` | Renders the final `.pptx` using `python-pptx` across one of three visual themes |

---

## Directory Structure

```
PPT/
├── api/
│   └── app.py                  # FastAPI application (3 endpoints)
├── core/                       # Pipeline stage modules
│   ├── pipeline.py             # Main orchestrator
│   ├── extractor.py
│   ├── image_captioner.py
│   ├── doc_analyzer.py
│   ├── doc_chunker.py
│   ├── schema_generator.py
│   ├── content_planner.py
│   ├── visual_assigner.py
│   └── visual_generator.py
├── renderer/                   # PowerPoint rendering
│   ├── pptx_renderer.py
│   ├── layout_engine.py
│   ├── styles.py
│   └── layouts/                # Per-layout renderers (10 layouts)
│       ├── cover.py
│       ├── bullets.py
│       ├── two_column.py
│       ├── table.py
│       ├── quote.py
│       ├── image_right.py
│       ├── image_left.py
│       ├── image_full.py
│       ├── timeline.py
│       └── section_divider.py
├── schemas/
│   └── slide.py                # Pydantic models: Slide, Deck, DocDNA, Section
├── config.py                   # Environment configuration
├── debug.py                    # CLI debug runner
└── requirements.txt
```

---

## Slide Layouts

Ten layout types are supported:

- **cover** — Title page with organization name, title, subtitle, and author
- **bullets** — Standard bullet list; auto-splits to two columns at nine or more items
- **two_column** — Side-by-side bullet lists
- **table** — Styled data table with alternating row colors
- **quote** — Large pull-quote with attribution
- **image_right / image_left** — Bullet content with a document image in a side panel
- **image_full** — Full-slide image with a paragraph overlay
- **timeline** — Horizontal timeline with labeled date points
- **section_divider** — Full-color separator slide for major topic transitions

---

## Themes

| Theme | Background | Accent | Intended Use |
|-------|-----------|--------|--------------|
| `minimal` | White | Grey | General / neutral |
| `dark` | `#0D1117` | `#4A9EFF` (blue) | Technical / executive |
| `vibrant` | White | `#E94560` (red) | Marketing / creative |

Fonts: Georgia (titles, serif) and Calibri (body, sans-serif).

---

## Requirements

- Python 3.11+
- An OpenAI API key with access to GPT-4o and DALL-E 3

---

## Installation

```bash
pip install -r requirements.txt
```

Create a `.env` file in the project root:

```env
OPENAI_API_KEY=sk-...
```

---

## Configuration

All settings are optional and override the defaults in `config.py`.

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | — | Required. OpenAI API key |
| `OPENAI_MODEL_ANALYZE` | `gpt-4o` | Model used for document DNA analysis |
| `OPENAI_MODEL_SCHEMA` | `gpt-4o` | Model used for slide schema planning |
| `OPENAI_MODEL_CONTENT` | `gpt-4o` | Model used for content filling |
| `OPENAI_MODEL_VISION` | `gpt-4o` | Model used for image captioning |
| `OPENAI_MODEL_IMAGE` | `dall-e-3` | Model used for AI visual generation |
| `MAX_SLIDES` | `30` | Maximum slides per deck |
| `MAX_AI_VISUALS` | `4` | Maximum DALL-E generated images per deck |
| `IMAGE_CONCURRENT` | `15` | Parallel concurrency for image captioning |
| `SAVE_DEBUG_ARTIFACTS` | `false` | Save intermediate JSON/Markdown artifacts to disk |
| `LOG_LEVEL` | `INFO` | Logging verbosity |

---

## Running the API Server

```bash
uvicorn api.app:app --host 0.0.0.0 --port 8000
```

### Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/generate` | Upload a PDF; returns `run_id`, `pptx_path`, `doc_type`, `slide_count`, `sections`, `summary` |
| `GET` | `/download/{run_id}` | Download the generated `.pptx` file |
| `GET` | `/health` | Health check |

**Example request:**

```bash
curl -X POST http://localhost:8000/generate \
  -F "file=@document.pdf"
```

**Example response:**

```json
{
  "run_id": "abc123",
  "pptx_path": "tmp/runs/abc123/output.pptx",
  "doc_type": "technical_specification",
  "slide_count": 18,
  "sections": 7,
  "summary": "A technical specification for..."
}
```

---

## Debug / CLI Mode

Run the full pipeline from the command line with verbose output and intermediate artifact saving:

```bash
python debug.py path/to/document.pdf
```

Artifacts are written to `tmp/runs/debug_{run_id}/` and include:

```
01_raw_markdown.md
02_image_captions.json
03_doc_dna.json
04_manifest.json
05_slide_schema.json
06_deck_filled.json
07_deck_with_visuals.json
output.pptx
```

---

## Key Design Notes

**Scanned PDF detection** — Uses `pdfminer` to measure character density per page. Pages with fewer than 100 characters trigger full-page EasyOCR.

**Semantic section merging** — Sections with cosine similarity above 0.82 (using `all-MiniLM-L6-v2` embeddings) are merged before chunking, with keyword-based fallback if `sentence-transformers` is unavailable.

**Focus hints** — When multiple slides draw from the same source section, each slide beyond the first receives a keyword-based focus hint (e.g. "memory, RAM, storage rows only") to prevent content repetition across slides.

**Visual budget** — Up to four DALL-E 3 images are generated per deck. The pipeline prefers real document images and enforces 20–40% visual coverage for documents with medium or high visual density.

**Concurrency** — Section classification runs up to 8 workers in parallel; content filling up to 6; image captioning up to 15 (semaphore-controlled).

---

## Dependencies

| Package | Purpose |
|---------|---------|
| `fastapi` / `uvicorn` | HTTP API server |
| `docling >= 2.5.0` | PDF to Markdown conversion with OCR support |
| `openai >= 1.30.0` | GPT-4o and DALL-E 3 API calls |
| `python-pptx` | PowerPoint file generation |
| `pydantic >= 2.0` | Data models and schema validation |
| `sentence-transformers >= 2.7.0` | Semantic embeddings for section merging and image matching |
| `pdfminer.six` / `pymupdf` | PDF character density analysis and scanned page detection |
| `Pillow` / `numpy` | Image processing and filtering |
| `httpx` | Downloading DALL-E generated images |
| `python-dotenv` | `.env` file loading |
| `python-multipart` | Multipart file upload support |
