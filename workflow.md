# PPT Pipeline — Complete Deep Dive
## How a PDF becomes a PowerPoint, every step explained

---

## Table of Contents

1. [The Big Picture](#1-the-big-picture)
2. [Entry Points — How You Start the Pipeline](#2-entry-points)
3. [Step 1 — Extraction (`extractor.py`)](#3-step-1--extraction)
4. [Step 2 — Image Captioning (`image_captioner.py`)](#4-step-2--image-captioning)
5. [Step 3 — Document DNA Analysis (`doc_analyzer.py`)](#5-step-3--document-dna-analysis)
6. [Step 4 — Section Chunking (`doc_chunker.py`)](#6-step-4--section-chunking)
7. [Step 5 — Slide Schema Generation (`schema_generator.py`)](#7-step-5--slide-schema-generation)
8. [Step 6 — Content Planning (`content_planner.py`)](#8-step-6--content-planning)
9. [Step 7a — Visual Assignment (`visual_assigner.py`)](#9-step-7a--visual-assignment)
10. [Step 7b — Visual Generation (`visual_generator.py`)](#10-step-7b--visual-generation)
11. [Step 8 — Rendering (`pptx_renderer.py` + layouts)](#11-step-8--rendering)
12. [All LLM Calls — Summary Table](#12-all-llm-calls--summary-table)
13. [Data Models (`schemas/slide.py`)](#13-data-models)
14. [Config and Infrastructure](#14-config-and-infrastructure)
15. [Full Data Flow Diagram](#15-full-data-flow-diagram)

---

## 1. The Big Picture

The system converts any PDF into a polished `.pptx` file automatically. It does this through **8 sequential pipeline stages**, each one building on the output of the previous one. The entire process is **LLM-driven** — four separate GPT-4o calls shape the structure and content of the deck, with DALL-E 3 generating images where needed.

Here is the high-level flow at a glance:

```
PDF file
  │
  ▼
[1] extractor.py         → Markdown text + extracted images (JPEGs)
  │
  ▼
[2] image_captioner.py   → Text descriptions of each image (GPT-4o Vision)
  │
  ▼
[3] doc_analyzer.py      → Document DNA: type, audience, tone, slide count (GPT-4o)
  │
  ▼
[4] doc_chunker.py       → Section manifest: chunked, merged, classified sections (GPT-4o)
  │
  ▼
[5] schema_generator.py  → Slide blueprint: layout, order, visual hints (GPT-4o)
  │
  ▼
[6] content_planner.py   → Actual slide text filled in (GPT-4o, concurrent)
  │
  ▼
[7a] visual_assigner.py  → Match extracted images to slides (embeddings)
[7b] visual_generator.py → Generate missing images with DALL-E 3
  │
  ▼
[8] pptx_renderer.py     → Final .pptx file written to disk
```

Everything is orchestrated either by `pipeline.py` (API path) or `debug.py` (CLI path).

---

## 2. Entry Points

### `debug.py` — Command Line Tool

Run as:
```bash
python debug.py path/to/document.pdf
```

This is what you use during development. It runs the full pipeline step-by-step, printing verbose timing and progress for each stage, and saves **intermediate debug artifacts** to `tmp/runs/debug_{run_id}/`:

| File saved | What it contains |
|---|---|
| `01_raw_markdown.md` | Raw markdown from the PDF |
| `01_image_registry.json` | List of extracted images with page numbers |
| `02_image_captions.json` | GPT-4o descriptions of each image |
| `02_markdown_with_captions.md` | Markdown with image placeholders replaced by captions |
| `03_doc_dna.json` | Document DNA object |
| `04_manifest.json` | Section manifest |
| `05_slide_schema.json` | Slide blueprint |
| `06_deck_filled.json` | Full deck with all content filled |
| `07_deck_with_visuals.json` | Deck with images assigned |
| `08_deck_final.json` | Final deck before rendering |
| `deck_{run_id}.pptx` | The output file |

### `api/app.py` — FastAPI HTTP Server

Run as:
```bash
uvicorn api.app:app --host 0.0.0.0 --port 8000
```

Exposes three endpoints:

- `POST /generate` — Upload a PDF, get back a JSON response with `run_id`, `slide_count`, `doc_type`, and `summary`
- `GET /download/{run_id}` — Download the generated `.pptx`
- `GET /health` — Basic health check

Both `debug.py` and `api/app.py` call the same underlying pipeline code. The only difference is that `debug.py` does extra logging and saves more intermediate files.

### `core/pipeline.py` — The Shared Orchestrator

Both entry points call `await run(pdf_path)` from `pipeline.py`. This function chains all 8 stages and returns the final result dictionary. It also optionally saves debug artifacts based on the `SAVE_DEBUG_ARTIFACTS` env var.

---

## 3. Step 1 — Extraction

**File:** `core/extractor.py`  
**Input:** A PDF file path  
**Output:** `(markdown_string, list_of_image_dicts)`  
**LLM calls:** None

### What it does

This step converts the PDF into two things: a **Markdown string** (the text content) and a **list of image dictionaries** (the visual content).

### Sub-steps inside extractor.py

#### 3a. Scanned PDF detection — `_is_scanned()`

Before converting, the code checks if the PDF is scanned (i.e. images of pages with no real text). It uses two libraries together:
- `pdfminer` — extracts raw text
- `fitz` (PyMuPDF) — counts total pages

If average characters per page < 100, the PDF is considered scanned. The boolean result determines which converter to use.

```python
# Simplified logic:
text = extract_text(pdf_path)          # pdfminer
page_count = fitz.open(pdf_path).page_count
is_scanned = len(text.strip()) / page_count < 100
```

#### 3b. Two converters are pre-built at module load time

```python
_CONVERTER     = _build_converter(ocr=False)   # for normal PDFs
_CONVERTER_OCR = _build_converter(ocr=True)    # for scanned PDFs (uses EasyOCR)
```

Both use the **Docling** library, which is a PDF processing library that understands document structure (headings, paragraphs, tables, images).

Key Docling settings:
- `images_scale = 2.0` — extract images at 2x resolution for quality
- `generate_picture_images = True` — extract embedded figures
- `do_table_structure = True` — detect and preserve tables

#### 3c. Conversion runs in a thread — `asyncio.to_thread()`

Docling's conversion is CPU-bound and synchronous. To avoid blocking the async event loop, it's wrapped:
```python
result = await asyncio.to_thread(converter.convert, str(pdf_path))
```

#### 3d. Export to Markdown

```python
md = result.document.export_to_markdown(
    image_placeholder="",   # don't embed images as base64 in MD
    strict_text=False,
)
```

This gives us the text content of the PDF as structured Markdown with headings, lists, and tables preserved.

#### 3e. Image extraction — `_extract_images()`

The code loops through `doc.pictures` (all figures Docling found) and for each one:

1. Tries to get the PIL (Python Imaging Library) image object via `_resolve_pil()`
2. Filters out **decorative images** via `_is_decorative()`:
   - Too small (< 100px wide or < 80px tall)
   - Too wide (aspect ratio > 20:1, i.e. likely a horizontal rule or border)
3. Saves qualifying images as JPEG files to `run_dir/images/`
4. Builds a dict per image: `{id, name, image (PIL), page, path}`

#### 3f. Inject image placeholders into Markdown — `_inject_placeholders()`

The Markdown text has no reference to where images appeared. This function estimates which line of the Markdown corresponds to each page (using a page-ratio calculation), then inserts placeholder markers like:

```
![](picture_1_page_2)
```

at the approximate location in the Markdown. These markers are later replaced with caption text after Step 2.

---

## 4. Step 2 — Image Captioning

**File:** `core/image_captioner.py`  
**Input:** List of image dicts (containing PIL Image objects)  
**Output:** List of caption strings (one per image)  
**LLM calls:** One GPT-4o Vision call per image, all concurrent

### What it does

Sends each extracted image to GPT-4o Vision and gets a detailed technical description back.

### The system prompt

```
You are a precise document-vision analysis system.
Describe ONLY what is visible. Do NOT summarize or infer.
Preserve all numbers, labels, and terminology exactly.
For diagrams, charts, timelines, or org charts describe structure, 
labels, relationships, and all data points without omission.
If text is unreadable write [illegible].
Respond in a detailed neutral technical tone.
```

The key design choices here:
- **"ONLY what is visible"** — prevents hallucination
- **"Copy numbers/labels exactly"** — essential for tech specs where `3.3V` matters
- This is intentionally verbose and technical, not a summary

### Concurrency

All images are captioned **simultaneously** using `asyncio.gather()`, controlled by a semaphore `_sem = asyncio.Semaphore(IMAGE_CONCURRENT)` (default 15 parallel calls). For a PDF with 10 images, all 10 Vision API calls fire at once (up to the semaphore limit).

```python
async def caption_all(images):
    tasks = [_caption_one(img["image"]) for img in images]
    return await asyncio.gather(*tasks)   # all fire simultaneously
```

### Image encoding

Images are sent as base64-encoded JPEG data URLs embedded directly in the message:
```python
f"data:image/jpeg;base64,{base64_encoded_bytes}"
```

### After captioning — `_inject_captions()`

Back in the pipeline, the captions are injected into the Markdown. The `![](picture_1_page_2)` placeholder is replaced with:
```
[Figure page 2: <full caption text here>]
```

This is crucial — now all subsequent LLM calls (DNA analysis, chunking, schema generation, content filling) **see the image contents as text** within the document. They don't need to process images themselves because the captions are embedded inline.

---

## 5. Step 3 — Document DNA Analysis

**File:** `core/doc_analyzer.py`  
**Input:** The full Markdown string (with captions embedded)  
**Output:** A `DocDNA` Pydantic object  
**LLM calls:** One GPT-4o call

### What it does

Reads the entire document and produces a structured **"DNA"** object — metadata about what the document is and how to present it. This object influences almost every decision downstream.

### The system prompt asks for this JSON schema:

```json
{
  "doc_type":              "product_spec | resume | rfp | research_paper | ...",
  "purpose":               "inform | persuade | instruct | evaluate | ...",
  "audience":              "technical | executive | general | investor | ...",
  "tone":                  "formal | casual | academic | technical | ...",
  "primary_sections":      ["list of every section name in the document"],
  "visual_density":        "low | medium | high",
  "suggested_slide_count": 15,
  "one_line_summary":      "≤20 word plain English summary"
}
```

### How the document is truncated for this call

The full Markdown can be very long. The `_smart_truncate()` function applies a **three-part sampling strategy** to stay within token limits:

```
[first 60% of document]
... [N chars omitted] ...
[middle 10% of document]
... [N chars omitted] ...
[last 30% of document]
```

The idea: the beginning and end of a document are most revealing (intro + conclusion), with a middle sample to catch anything in between. Max characters sent: **56,000**.

### The `DocDNA` object is used by:
- `schema_generator.py` — to choose theme ("dark" for tech, "vibrant" for marketing), determine visual coverage targets
- `content_planner.py` — implicitly through the section data
- `visual_assigner.py` / `visual_generator.py` — `dna.audience` is embedded into DALL-E prompts

---

## 6. Step 4 — Section Chunking

**File:** `core/doc_chunker.py`  
**Input:** The full Markdown string  
**Output:** A `SectionManifest` containing a list of classified `Section` objects  
**LLM calls:** One GPT-4o call **per section** (all concurrent, up to 8 parallel)

This is the most complex step. It transforms raw Markdown into a structured list of "sections", each enriched with metadata that guides slide generation.

### Phase 1 — Structural splitting — `_structural_split()`

Uses a regex to find all Markdown headings (`#`, `##`, `###`, `####`) and splits the document at each heading boundary. Each chunk becomes a `(depth, heading, body)` tuple.

```python
_HEADING_RE = re.compile(r'^(#{1,4})\s+(.+)$', re.MULTILINE)
```

If there are **no headings** at all, the document is split by blank lines (3+ newlines) into paragraphs instead.

Any text before the first heading is preserved as an "Overview" section if it's long enough (> 250 chars).

### Phase 2 — Semantic merging — `_semantic_merge()`

Short, closely related subsections are merged into one. This uses **sentence-transformers** (`all-MiniLM-L6-v2`) to compute **cosine similarity** between adjacent section chunks:

```python
sim = np.dot(vec_i, vec_j)   # both normalized, so this is cosine similarity
if sim >= 0.82:               # threshold
    merge them
```

Only depth-3+ sections (sub-subsections) that are small are candidates for merging. This prevents over-splitting. If sentence-transformers isn't available, this step is skipped (keyword fallback elsewhere).

### Phase 3 — Size enforcement — `_enforce_sizes()`

- Sections **too large** (> 10,000 chars) are split into `(part 1)`, `(part 2)` etc. at paragraph boundaries
- Sections **too small** (< 250 chars) are merged into the previous section

### Phase 4 — Deduplication — `_deduplicate()`

Within each section's content, duplicate paragraphs (same first 400 chars) are removed. This catches repeated boilerplate text that Docling sometimes extracts twice from headers/footers.

### Phase 5 — Classification — `_classify()` [LLM CALL]

Each section is sent to GPT-4o individually with this prompt:

**System prompt asks for:**
```json
{
  "layout_hint":           "bullets | table | timeline | quote | two_column",
  "has_table":             true,
  "has_timeline":          false,
  "has_image_ref":         true,
  "estimated_slide_count": 2,
  "key_facts":             ["3–6 specific verifiable facts"],
  "summary":               "1–2 sentence summary, max 40 words"
}
```

**The rules it follows:**
- `layout_hint = "table"` only if actual `|`-delimited table rows exist
- `layout_hint = "timeline"` only if 3+ dated milestones appear
- `has_image_ref = true` only if `[Figure page N: ...]` caption text appears
- `estimated_slide_count` is 1–4 based on content richness

These fields are **critical** — they directly control what the schema generator does in Step 5.

All `_classify()` calls run concurrently via `asyncio.gather()` with a semaphore of 8.

### The `SectionManifest`

The result is a `SectionManifest` with a list of `Section` dataclass objects. Key methods:

```python
manifest.content_for_slide([0, 1])  # returns full text of sections 0 and 1
manifest.to_schema_prompt()          # formats all sections as a prompt block for Step 5
manifest.full_content()              # returns everything (used when slide has no indices)
```

Each section's `to_prompt_block()` outputs something like:
```
## SECTION 2: Specification / Physical specification  [HAS_TABLE]
  layout_hint: table | slides: 3
  summary: Detailed electrical and mechanical specifications for Raspberry Pi 4 Model B.
  key_facts:
    • Broadcom BCM2711 quad-core Cortex-A72 processor
    • 1GB, 2GB, 4GB, or 8GB LPDDR4X SDRAM options
    • 2.4GHz and 5GHz 802.11ac wireless
```

This formatted block is what goes into the Step 5 schema prompt.

---

## 7. Step 5 — Slide Schema Generation

**File:** `core/schema_generator.py`  
**Input:** `SectionManifest` + `DocDNA`  
**Output:** A `Deck` object with all slides planned (but content is empty `{}`)  
**LLM calls:** One GPT-4o call

### What it does

This is the **"architect" call**. GPT-4o receives the full section manifest (as formatted prompt blocks) plus the document DNA, and designs the entire slide deck structure.

### The prompt

The system prompt is very detailed. Key rules given to the LLM:

**Layout rules:**
- Slide 0 is always `cover`
- Use `table` layout when `has_table=true`
- Use `timeline` when `has_timeline=true`
- Use `section_divider` sparingly (1–2 per deck)
- Every section MUST be covered — never skip one
- Leave `content` as empty `{}` — content is filled later

**Slide density rules (critical):**
- `estimated_slide_count=1` → produce exactly 1 slide
- `estimated_slide_count=2` → at most 2 slides
- Sections with `char_count < 400` → don't get their own slide, merge with adjacent
- Never produce multiple identical `section_indices` unless section has enough content

**Visual hint rules:**
- `"extract"` — ONLY when `has_image_ref=true` (real document images will be used)
- `"generate"` — when an AI image aids comprehension; must write a full DALL-E 3 prompt
- `"none"` — for tables, timelines, quotes, dividers
- Max 4 AI-generated visuals per deck

**Theme selection:**
- `"dark"` for tech/executive audiences
- `"vibrant"` for marketing/creative
- `"minimal"` for everything else

### The LLM returns JSON like:

```json
{
  "meta": {
    "title": "Raspberry Pi 4 Model B Specifications",
    "subtitle": "Technical Product Brief",
    "theme": "dark"
  },
  "slides": [
    {
      "title": "RASPBERRY PI 4 MODEL B",
      "layout_type": "cover",
      "content": {},
      "visual_hint": "none",
      "section_indices": [0]
    },
    {
      "title": "KEY FEATURES",
      "layout_type": "image_right",
      "content": {},
      "visual_hint": "extract",
      "ai_visual_prompt": null,
      "section_indices": [0]
    }
  ]
}
```

### Post-processing — `_post_process()`

After the LLM responds, several cleanup functions run automatically:

1. **`_ensure_visual_layout()`** — If a slide has `visual_hint="extract"` or `"generate"` but the layout isn't an image layout, force it to `image_right`

2. **`_strip_visual()`** — If a `table`, `timeline`, `quote`, or `section_divider` slide has a visual hint, strip it (these layouts can't show images)

3. **`_dedup_section_indices()`** — If the LLM created multiple slides with the exact same `section_indices`, limit them based on `estimated_slide_count`. Excess duplicates are set to `None` and filtered out.

4. **`_merge_sparse_slides()`** — Slides that reference sections with very little content (`char_count < 300` or `key_facts < 3`) are merged into the next slide by combining their `section_indices`

5. **Visual budget enforcement** — If `visual_density` is medium/high but fewer than 20% of content slides have visuals, generic DALL-E prompts are auto-generated for some slides to meet the minimum

---

## 8. Step 6 — Content Planning

**File:** `core/content_planner.py`  
**Input:** `Deck` (with empty content) + `SectionManifest`  
**Output:** `Deck` with all slides filled with actual text  
**LLM calls:** One GPT-4o call **per slide**, all concurrent (up to 6 parallel)

### What it does

This is the "writer" step. Each slide gets its own GPT-4o call that fills in the actual bullet points, table rows, quotes, timeline items, etc.

### Two system prompts

**Normal prompt** (first time a section is used):
```
You are a presentation content writer. Fill the given slide's content fields 
using ONLY the provided source text. Return ONLY raw JSON.

cover:           { "paragraph": "...", "subtitle": "..." }
bullets:         { "bullets": ["...", ...] }
two_column:      { "left": [...], "right": [...] }
table:           { "headers": [...], "rows": [[...], ...] }
quote:           { "quote": "...", "attribution": "..." }
image_right/left:{ "bullets": [...] }
image_full:      { "paragraph": "..." }
timeline:        { "items": [{"year": "...", "label": "..."}, ...] }
section_divider: { "paragraph": "..." }

DENSITY:
- bullets: 4–7 bullets, 15–35 words each
- table: ALL rows — do not truncate
- timeline: one item per distinct date/milestone
```

**Focused prompt** (when a section is used by multiple slides):
```
This slide covers a SPECIFIC ASPECT of a larger section.
Extract ONLY the content matching the focus.
Exclude everything already on the first slide.
```

### Occurrence tracking — preventing duplicate content

The code tracks how many times each section has been used already:

```python
dedup_key = f"{sorted(indices)}-{slide.layout_type}"
occurrence = occurrence_counter.get(dedup_key, 0)
```

If `occurrence == 0` → normal fill  
If `occurrence >= 1` → focused fill with a specific hint

### Focus hints — `_FOCUS_KEYWORDS` and `_focus_hint_for()`

The focus keyword system works by checking the **slide title** for known words:

```python
_FOCUS_KEYWORDS = {
    "processor":  "processor, CPU, compute, SoC rows/facts only",
    "memory":     "memory, RAM, storage, SD card rows/facts only",
    "connect":    "connectivity, wireless, ethernet, bluetooth, USB rows/facts only",
    "video":      "video, display, HDMI, multimedia, camera rows/facts only",
    ...
}
```

If the slide title contains "processor", the LLM is told to extract only processor-related rows. This prevents two slides from the same section having the same content.

For generic duplicates without keyword matches: `"Extract the second half facts not already covered"`

### Source text truncation

If the source text for a slide is > 24,000 characters:
```python
source = source[:16_800] + "\n\n...[truncated]...\n\n" + source[-7_200:]
```
Head (70%) + tail (30%) strategy to stay within token limits.

### Post-fill merging — `_merge_sparse_into_previous()`

After all slides are filled, slides with very little content (fewer than 3 bullets, no quote, no rows, short paragraph) are merged into the previous slide's bullet list, if the previous slide is a bullets/image layout. This prevents nearly-empty slides from appearing in the final deck.

---

## 9. Step 7a — Visual Assignment

**File:** `core/visual_assigner.py`  
**Input:** `Deck` + list of image dicts (from Step 1)  
**Output:** `Deck` with `image_id` and `image_path` set on matching slides  
**LLM calls:** None (uses embeddings)

### What it does

For slides that have `visual_hint="extract"`, this step finds the best matching image from the document's extracted images.

### Scoring algorithm

Each slide-image pair gets a **composite score**:

```
total_score = (semantic_similarity × 0.70) + (page_proximity × 0.30)
```

**Semantic similarity (70% weight):**

Using the same `all-MiniLM-L6-v2` sentence-transformer model, the code embeds:
- The slide's text (title + bullets + paragraph, up to 600 chars) → a vector
- Each image's caption text → a vector

Then computes cosine similarity between each slide vector and each image vector using matrix multiplication:
```python
sim_matrix = slide_vecs @ image_vecs.T   # shape: [n_slides, n_images]
```

If sentence-transformers is unavailable, it falls back to **keyword scoring**: checks if words from the slide title appear in the image caption.

**Page proximity (30% weight):**

Images are matched to the slide that's closest in page number. Decay is exponential with a `PAGE_DECAY=5.0` constant:
```python
math.exp(-min_distance / 5.0)
```
So an image on the same page scores 1.0, one page away scores ~0.82, five pages away scores ~0.37.

**Known bug:** The `_guess_slide_pages()` function that feeds page numbers to this calculation is broken and always returns `[]`, so the page proximity contribution is always the flat default of 0.5 rather than being computed properly.

### Greedy assignment

Slides are processed in order. The best-scoring unassigned image wins. Each image can only be assigned once. If the best score is below 0.20, the slide falls back to `bullets` layout (no image).

---

## 10. Step 7b — Visual Generation

**File:** `core/visual_generator.py`  
**Input:** `Deck` (with `ai_visual_prompt` set on some slides)  
**Output:** `Deck` with `ai_image_path` set on generated slides  
**LLM calls:** One DALL-E 3 call per slide needing a generated image

### What it does

For slides with `visual_hint="generate"`, sends the pre-written `ai_visual_prompt` to DALL-E 3 and downloads the resulting image.

### DALL-E call details:
- Model: `dall-e-3` (configurable)
- Size: `1792x1024` (widescreen, matches 16:9 slides)
- Quality: `standard`

### Download flow:
```python
r = await client.images.generate(...)
url = r.data[0].url          # DALL-E returns a temporary URL
resp = await httpx.AsyncClient().get(url)
img_path.write_bytes(resp.content)
slide.ai_image_path = str(img_path.absolute())
```

The images are saved to `run_dir/ai_visuals/` as PNG files.

**Known issue:** After the `MAX_AI_VISUALS` cap is hit, the loop `break`s but doesn't clean up the remaining slides' `visual_hint`, leaving them as `"generate"` with no image file. This causes silent fallback to bullets at render time.

---

## 11. Step 8 — Rendering

**Files:** `renderer/pptx_renderer.py`, `renderer/layout_engine.py`, `renderer/styles.py`, `renderer/layouts/*.py`  
**Input:** Final `Deck` object  
**Output:** `.pptx` file on disk  
**LLM calls:** None

### How rendering works

`pptx_renderer.py` — top level, creates a `Presentation()` object, sets slide dimensions (13.333" × 7.5", standard widescreen), and iterates over slides calling `render_slide()` for each one.

`layout_engine.py` — dispatcher. Maps layout type strings to the correct render function:
```python
_LAYOUT_MAP = {
    "cover":           cover.render,
    "bullets":         bullets.render,
    "two_column":      two_column.render,
    ...
}
```

Also has one safety check: if a `timeline` slide has no actual timeline content, it falls back to the `bullets` renderer.

### The 10 layout renderers

Each layout file receives `(slide, sd, meta, theme, idx)` and draws directly onto the python-pptx slide object using shapes, text boxes, and images.

| Layout | What it does |
|---|---|
| `cover.py` | Organization name at top, large centered title, subtitle, author |
| `bullets.py` | Title + bullet list; auto-splits to 2 columns at 9+ items |
| `two_column.py` | Title + two side-by-side bullet columns with a thin divider line |
| `table.py` | Title + styled data table; falls back to bullets if no data |
| `quote.py` | Full-slide quote box with large italic text and attribution |
| `image_right.py` | Bullets on left, image panel on right side |
| `image_left.py` | Image panel on left, bullets on right side |
| `image_full.py` | Full-bleed image with dark overlay and title+caption at bottom |
| `timeline.py` | Horizontal timeline line with dots and date labels above/below |
| `section_divider.py` | Full-color slide (using `divider_bg` color) with large centered title |

### Themes

Three themes, each a dict of `RGBColor` values:

| Key | minimal | dark | vibrant |
|---|---|---|---|
| `bg` | `#FFFFFF` | `#0D1117` | `#FFFFFF` |
| `title` | `#111111` | `#FFFFFF` | `#1A1A2E` |
| `accent` | `#111111` | `#4A9EFF` | `#E94560` |
| `divider_bg` | `#111111` | `#1F3A5F` | `#E94560` |
| Fonts | Georgia (titles), Calibri (body) | same | same |

### Image fitting — `_fit_image()`

Used in `image_right`, `image_left`, and `image_full`. Fits the image inside its panel while preserving aspect ratio (letterboxed, centered):

```python
if img_ratio >= panel_ratio:   # image is wider → fit width
    draw_w = panel_w
    draw_h = panel_w / img_ratio
else:                           # image is taller → fit height
    draw_h = panel_h
    draw_w = panel_h * img_ratio
# center it:
x_off = (panel_w - draw_w) // 2
y_off = (panel_h - draw_h) // 2
```

If the image file doesn't exist or can't be opened, every image layout silently falls back to `bullets.render()`.

### The known crash you fixed

The `render_table()` function in `styles.py` had this bug:
```python
# BROKEN — pptx _RowCollection doesn't support slice notation
for row in tbl.rows[1:]:
    row.height = data_h

# FIXED — use integer indexing
for row_idx in range(1, n_rows):
    tbl.rows[row_idx].height = data_h
```

---

## 12. All LLM Calls — Summary Table

| Step | Model | Call type | Concurrency | What you send | What you get back |
|---|---|---|---|---|---|
| **Step 2** Image captioning | `gpt-4o` (vision) | Per image | Up to 15 parallel | Base64 JPEG + "describe this image" | Detailed technical description of image contents |
| **Step 3** DNA analysis | `gpt-4o` | Once | Sequential | Full markdown (up to 56k chars) | `doc_type`, `audience`, `tone`, `suggested_slide_count`, etc. |
| **Step 4** Section classification | `gpt-4o` | Per section | Up to 8 parallel | Section heading + content | `layout_hint`, `has_table`, `estimated_slide_count`, `key_facts`, `summary` |
| **Step 5** Schema generation | `gpt-4o` | Once | Sequential | Formatted manifest + DNA | Full slide blueprint: titles, layouts, visual hints, DALL-E prompts |
| **Step 6** Content filling | `gpt-4o` | Per slide | Up to 6 parallel | Slide title + layout + source text | Actual content: bullets, table rows, quote text, timeline items, etc. |
| **Step 7b** Image generation | `dall-e-3` | Per visual slide | Sequential | Rich descriptive prompt | A 1792×1024 PNG image URL |

**Total LLM calls for a typical document:**
- 3–10 image captions (vision)
- 1 DNA analysis
- 5–15 section classifications
- 1 schema generation
- 10–20 content fills
- 1–4 DALL-E image generations

**= roughly 20–50 API calls per PDF**

---

## 13. Data Models

**File:** `schemas/slide.py`

Everything in the pipeline passes through these Pydantic models.

### `SlideContent`
Holds the actual rendered content of a slide. Different fields are used by different layouts:

```python
class SlideContent(BaseModel):
    bullets:     list[str] | None    # bullets, image_right, image_left
    left:        list[str] | None    # two_column (left side)
    right:       list[str] | None    # two_column (right side)
    quote:       str | None          # quote layout
    attribution: str | None          # quote layout
    headers:     list[str] | None    # table layout
    rows:        list[list[str]]|None# table layout
    items:       list[dict]  | None  # timeline layout
    paragraph:   str | None          # cover, image_full, section_divider
    subtitle:    str | None          # cover layout
    extra:       dict | None         # catch-all for unexpected LLM output
```

### `Slide`
One slide in the deck:

```python
class Slide(BaseModel):
    title:             str | None     # slide heading
    layout_type:       LayoutType     # one of 10 layouts
    content:           SlideContent   # filled in Step 6
    visual_hint:       VisualHint     # "none" | "extract" | "generate"
    image_id:          str | None     # set by visual_assigner
    image_path:        str | None     # absolute path to extracted image
    image_description: str | None     # caption text of assigned image
    ai_visual_prompt:  str | None     # DALL-E prompt (set in schema step)
    ai_image_path:     str | None     # absolute path to generated image
    section_indices:   list[int]      # which manifest sections feed this slide
    notes:             str | None     # presenter notes
```

### `DeckMeta`
Top-level metadata for the whole deck:
```python
class DeckMeta(BaseModel):
    title:        str    # deck title
    subtitle:     str    # tagline
    author:       str | None
    organization: str | None
    doc_type:     str
    theme:        str    # "minimal" | "dark" | "vibrant"
```

### `DocDNA`
The document intelligence object from Step 3:
```python
class DocDNA(BaseModel):
    doc_type:              str
    purpose:               str
    audience:              str
    tone:                  str
    primary_sections:      list[str]
    visual_density:        Literal["low", "medium", "high"]
    suggested_slide_count: int
    one_line_summary:      str
```

### `Deck`
The top-level container:
```python
class Deck(BaseModel):
    meta:   DeckMeta
    dna:    DocDNA
    slides: list[Slide]
```

---

## 14. Config and Infrastructure

**File:** `config.py`

All settings come from a `.env` file. Important ones:

| Variable | Default | Used in |
|---|---|---|
| `OPENAI_API_KEY` | required | Every LLM call |
| `OPENAI_MODEL_ANALYZE` | `gpt-4o` | DNA analysis + section classification |
| `OPENAI_MODEL_SCHEMA` | `gpt-4o` | Slide schema generation |
| `OPENAI_MODEL_CONTENT` | `gpt-4o` | Content filling |
| `OPENAI_MODEL_VISION` | `gpt-4o` | Image captioning |
| `OPENAI_MODEL_IMAGE` | `dall-e-3` | Image generation |
| `MAX_SLIDES` | `30` | Caps `suggested_slide_count` in DNA prompt |
| `MAX_AI_VISUALS` | `4` | Max DALL-E images per deck |
| `IMAGE_CONCURRENT` | `15` | Semaphore for image captioning |
| `SAVE_DEBUG_ARTIFACTS` | `true` | Whether to save intermediate JSON/MD files |

**Known issues in config:**
```python
os.environ["TORCH_DEVICE"] = "cuda"    # crashes on CPU-only machines
os.environ["IN_STREAMLIT"] = "true"    # misleading if not running in Streamlit
```
These two lines should be removed or made conditional.

### File layout during a run

```
tmp/
└── runs/
    └── debug_0beb98fc/
        ├── 00_run_summary.json
        ├── 01_raw_markdown.md
        ├── 01_image_registry.json
        ├── 02_image_captions.json
        ├── 02_markdown_with_captions.md
        ├── 03_doc_dna.json
        ├── 04_manifest.json
        ├── 05_slide_schema.json
        ├── 06_deck_filled.json
        ├── 06_deck_content.md
        ├── 07_deck_with_visuals.json
        ├── 08_deck_final.json
        ├── images/
        │   ├── page_1_fig001_abc123.jpg
        │   └── page_2_fig002_def456.jpg
        ├── ai_visuals/
        │   └── a1b2c3d4.png
        └── deck_0beb98fc.pptx
```

---

## 15. Full Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                          INPUT: PDF file                            │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│  STEP 1: extractor.py                                               │
│                                                                     │
│  PDF → Docling → Markdown text                                      │
│               → PIL Images (filtered, saved as JPEGs)              │
│  Inject image placeholders ![](name) into markdown                  │
│                                                                     │
│  Output:  markdown (str)                                            │
│           images   (list of dicts: id, name, PIL, page, path)      │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│  STEP 2: image_captioner.py          [GPT-4o Vision × N images]    │
│                                                                     │
│  Each PIL image → base64 JPEG → GPT-4o Vision → caption string     │
│  All concurrent (semaphore=15)                                      │
│                                                                     │
│  Then: replace ![](name) with [Figure page N: caption]             │
│                                                                     │
│  Output:  markdown_with_captions (str)                              │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
                     ┌─────────┴────────┐
                     ▼                  ▼
┌──────────────────────────┐  ┌────────────────────────────────────┐
│  STEP 3: doc_analyzer.py │  │  STEP 4: doc_chunker.py            │
│  [GPT-4o × 1]            │  │  [GPT-4o × N sections]             │
│                          │  │                                    │
│  Full markdown →         │  │  Markdown → heading regex split    │
│  DocDNA object:          │  │  → semantic merge (embeddings)     │
│  - doc_type              │  │  → size enforcement                │
│  - audience              │  │  → deduplication                   │
│  - tone                  │  │  → GPT-4o classify each section:  │
│  - visual_density        │  │    layout_hint, has_table,         │
│  - suggested_count       │  │    estimated_slide_count,          │
│  - one_line_summary      │  │    key_facts, summary              │
└──────────┬───────────────┘  └───────────────┬────────────────────┘
           │                                  │
           └─────────────┬────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────────────────┐
│  STEP 5: schema_generator.py         [GPT-4o × 1]                  │
│                                                                     │
│  DocDNA + SectionManifest →                                         │
│  Deck with slide blueprints:                                        │
│  - title, layout_type, visual_hint, ai_visual_prompt               │
│  - section_indices (which sections feed this slide)                │
│  - content: {} (empty — filled next)                               │
│                                                                     │
│  Post-process: fix bad layouts, dedup, merge sparse, enforce budget │
└──────────────────────────┬──────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────────┐
│  STEP 6: content_planner.py          [GPT-4o × N slides]           │
│                                                                     │
│  Per slide: pull source text from manifest sections                 │
│  → GPT-4o fills content fields for the layout type:               │
│    bullets / table rows / quote / timeline items / paragraph       │
│  All slides filled concurrently (semaphore=6)                      │
│                                                                     │
│  Focus hints prevent duplicate content across same-section slides  │
│  Post-fill: sparse slides merged into previous                      │
└──────────────────────────┬──────────────────────────────────────────┘
                           │
              ┌────────────┴────────────┐
              ▼                         ▼
┌──────────────────────────┐  ┌─────────────────────────────────────┐
│  STEP 7a:                │  │  STEP 7b:                           │
│  visual_assigner.py      │  │  visual_generator.py                │
│  [No LLM — embeddings]   │  │  [DALL-E 3 × up to 4]              │
│                          │  │                                     │
│  For "extract" slides:   │  │  For "generate" slides:             │
│  semantic similarity      │  │  ai_visual_prompt → DALL-E 3       │
│  (slide text vs caption) │  │  → download PNG                     │
│  + page proximity         │  │  → slide.ai_image_path = path      │
│  → assign best image      │  │                                     │
└──────────────────────────┘  └─────────────────────────────────────┘
              │                         │
              └────────────┬────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────────┐
│  STEP 8: pptx_renderer.py            [No LLM]                      │
│                                                                     │
│  Deck → python-pptx Presentation                                    │
│  Per slide: layout_engine dispatches to correct renderer:          │
│  cover / bullets / two_column / table / quote /                    │
│  image_right / image_left / image_full / timeline / section_divider│
│                                                                     │
│  Theme colors applied to all elements                               │
│  Images fit into panels preserving aspect ratio                     │
│                                                                     │
│  Output: deck_{run_id}.pptx                                         │
└─────────────────────────────────────────────────────────────────────┘
```

---

