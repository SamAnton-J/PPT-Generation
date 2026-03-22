import asyncio
import re
import uuid
from pathlib import Path
from typing import Dict, List

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import EasyOcrOptions, PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.pipeline.standard_pdf_pipeline import StandardPdfPipeline
from PIL import Image

from config import TMP_DIR

MIN_IMG_WIDTH  = 100
MIN_IMG_HEIGHT = 80
MAX_ASPECT_RATIO = 20.0


def _make_converter(use_ocr: bool) -> DocumentConverter:
    opts = PdfPipelineOptions()
    opts.images_scale            = 2.0
    opts.generate_page_images    = True
    opts.generate_picture_images = True
    opts.do_table_structure      = True
    opts.do_ocr                  = use_ocr
    if use_ocr:
        opts.ocr_options = EasyOcrOptions(force_full_page_ocr=True)

    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(
                pipeline_options=opts,
                pipeline_cls=StandardPdfPipeline,
            )
        }
    )


_plain_converter = _make_converter(use_ocr=False)
_ocr_converter   = _make_converter(use_ocr=True)


def _is_scanned_pdf(pdf_path: Path) -> bool:
    try:
        from pdfminer.high_level import extract_text
        import fitz
        raw_text   = extract_text(str(pdf_path))
        page_count = fitz.open(str(pdf_path)).page_count
        return len(raw_text.strip()) / max(page_count, 1) < 100
    except Exception:
        return False


def _get_pil_image(picture, document) -> "Image.Image | None":
    img_ref = getattr(picture, "image", None)
    if img_ref is not None:
        pil = getattr(img_ref, "pil_image", None)
        if pil:
            return pil
        if hasattr(img_ref, "mode"):
            return img_ref
    try:
        return picture.get_image(document)
    except Exception:
        return None


def _is_decorative_image(img: "Image.Image") -> bool:
    w, h = img.size
    if w < MIN_IMG_WIDTH or h < MIN_IMG_HEIGHT:
        return True
    if (w / h if h else float("inf")) > MAX_ASPECT_RATIO:
        return True
    return False


def _write_image(img: "Image.Image", dest_dir: Path, page: int | None, index: int) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    page_tag = f"page_{page}_" if page is not None else "page_unknown_"
    path = dest_dir / f"{page_tag}fig{index:03d}_{uuid.uuid4().hex[:6]}.jpg"
    if getattr(img, "mode", "RGB") != "RGB":
        img = img.convert("RGB")
    img.save(path, format="JPEG", quality=92)
    return path


def _pull_images(docling_result, image_dir: Path) -> List[Dict]:
    extracted = []
    doc = docling_result.document
    if not doc.pictures:
        return extracted

    for i, pic in enumerate(doc.pictures):
        page = pic.prov[0].page_no if pic.prov else None
        pil  = _get_pil_image(pic, doc)
        if pil is None or _is_decorative_image(pil):
            continue
        img_id = f"picture_{i}_page_{page}"
        saved  = _write_image(pil, image_dir, page, i)
        extracted.append({
            "id":    img_id,
            "name":  img_id,
            "image": pil,
            "page":  page,
            "path":  str(saved),
        })

    return extracted


def _insert_image_markers(markdown: str, images: List[Dict]) -> str:
    if not images:
        return markdown

    lines       = markdown.split("\n")
    total_lines = len(lines)

    by_page: Dict[int, List[str]] = {}
    orphans: List[str] = []

    for img in images:
        page = img.get("page")
        if page is not None:
            by_page.setdefault(page, []).append(img["name"])
        else:
            orphans.append(img["name"])

    max_page = max(by_page.keys(), default=1) if by_page else 1

    def line_for_page(page_no: int) -> int:
        ratio = (page_no - 1) / max(max_page, 1)
        return min(int(ratio * total_lines), total_lines - 1)

    insertions: Dict[int, List[str]] = {}
    for page_no, names in sorted(by_page.items()):
        anchor = line_for_page(page_no)
        insert_at = anchor
        for li in range(anchor, min(anchor + 30, total_lines)):
            ln = lines[li].strip()
            if ln and not ln.startswith("#"):
                insert_at = li
                break
        insertions.setdefault(insert_at, []).extend(names)

    output: List[str] = []
    for li, line in enumerate(lines):
        output.append(line)
        if li in insertions:
            for name in insertions[li]:
                output.append(f"![]({name})")

    if orphans:
        output.append("\n## Figures\n")
        for name in orphans:
            output.append(f"![]({name})")

    placed = sum(len(v) for v in insertions.values()) + len(orphans)
    print(f"Placed {placed}/{len(images)} image markers into markdown")
    return "\n".join(output)


async def extract(pdf_path: Path, run_dir: Path) -> tuple[str, List[Dict]]:
    image_dir  = run_dir / "images"
    is_scanned = _is_scanned_pdf(pdf_path)
    converter  = _ocr_converter if is_scanned else _plain_converter

    result = await asyncio.to_thread(converter.convert, str(pdf_path))

    markdown = result.document.export_to_markdown(
        image_placeholder="",
        strict_text=False,
    ).strip()

    images   = _pull_images(result, image_dir)
    markdown = _insert_image_markers(markdown, images)

    return markdown, images