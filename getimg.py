#!/usr/bin/env python3
"""
Extract newspaper image regions and their captions from a PDF.

Requirements:
    pip install pymupdf pillow pytesseract

Run:
    python getimg.py newspaper.pdf --pages 2,3
    python getimg.py newspaper.pdf --pages all --output extracted_visuals

The script extracts raster-image regions without classifying their contents.
For each image, it locates the first nearby text line(s) directly underneath
the image and OCRs only that narrow caption region. It does not OCR the whole
article column as the image caption.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import pymupdf as fitz
import pytesseract
from PIL import Image


# ---------------- CONFIGURATION ----------------

TESSERACT_EXE = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
TESSDATA_DIR = r"C:\PROGRA~1\Tesseract-OCR\tessdata"

OCR_LANG = "hin+eng"
RENDER_DPI = 300

# Caption detection settings (PDF points; 72 points = 1 inch).
# Increase CAPTION_MAX_GAP slightly if captions are separated from photos.
CAPTION_MAX_GAP = 32
CAPTION_MAX_LINES = 3
CAPTION_LINE_GAP = 7
CAPTION_HORIZONTAL_PADDING = 3

# ------------------------------------------------


def configure_tesseract():
    import os
    import subprocess

    TESSERACT_EXE = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

    TESSDATA_DIR = r"C:\Program Files\Tesseract-OCR\tessdata"

    pytesseract.pytesseract.tesseract_cmd = TESSERACT_EXE

    if not os.path.isfile(TESSERACT_EXE):
        raise FileNotFoundError(TESSERACT_EXE)

    if not os.path.isfile(os.path.join(TESSDATA_DIR, "hin.traineddata")):
        raise FileNotFoundError("Hindi traineddata not found")

    if not os.path.isfile(os.path.join(TESSDATA_DIR, "eng.traineddata")):
        raise FileNotFoundError("English traineddata not found")

    # Verify languages using subprocess argument lists.
    # This avoids Windows command-line quoting problems.
    result = subprocess.run(
        [
            TESSERACT_EXE,
            "--list-langs",
            "--tessdata-dir",
            TESSDATA_DIR,
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    languages = result.stdout
    print(languages)

    if "hin" not in languages or "eng" not in languages:
        raise RuntimeError("Hindi or English OCR data unavailable.")

    print("Hindi and English OCR verified successfully.")


def parse_pages(value: str | None, total_pages: int) -> list[int]:
    """Parse 1-based page numbers/ranges into zero-based indexes."""
    if not value or value.strip().lower() == "all":
        return list(range(total_pages))

    result: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue

        if "-" in part:
            start_s, end_s = part.split("-", 1)
            start, end = int(start_s), int(end_s)
            if start < 1 or end < start or end > total_pages:
                raise ValueError(f"Invalid page range: {part}")
            result.extend(range(start - 1, end))
        else:
            page_no = int(part)
            if page_no < 1 or page_no > total_pages:
                raise ValueError(f"Page number out of range: {page_no}")
            result.append(page_no - 1)

    return list(dict.fromkeys(result))


def clean_ocr(text: str) -> str:
    text = text.replace("\x0c", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip(" \t\r\n|")


def render_page(page: fitz.Page) -> tuple[Image.Image, float]:
    scale = RENDER_DPI / 72.0
    pix = page.get_pixmap(
        matrix=fitz.Matrix(scale, scale),
        colorspace=fitz.csRGB,
        alpha=False,
    )
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return image, scale


def clip_rect(rect: fitz.Rect, page_rect: fitz.Rect) -> fitz.Rect:
    result = fitz.Rect(rect)
    result.intersect(page_rect)
    return result


def crop_pdf_rect(
    page_image: Image.Image,
    rect: fitz.Rect,
    scale: float,
) -> Image.Image:
    left = max(0, int(rect.x0 * scale))
    top = max(0, int(rect.y0 * scale))
    right = min(page_image.width, int(rect.x1 * scale))
    bottom = min(page_image.height, int(rect.y1 * scale))

    if right <= left or bottom <= top:
        return Image.new("RGB", (1, 1), "white")

    return page_image.crop((left, top, right, bottom))


def ocr_region(image, psm=7):
    if image.width < 2 or image.height < 2:
        return ""

    config = f"--oem 1 --psm {psm}"

    try:
        result = pytesseract.image_to_string(image, lang="hin+eng", config=config)

        return clean_ocr(result)

    except pytesseract.TesseractError as exc:
        print(f"OCR failed: {exc}")
        return ""


def get_visual_rectangles(page: fitz.Page) -> list[dict[str, Any]]:
    """Find raster image blocks and their displayed page coordinates."""
    page_dict = page.get_text("dict")
    candidates: list[dict[str, Any]] = []

    for block in page_dict.get("blocks", []):
        if block.get("type") != 1 or not block.get("bbox"):
            continue

        rect = clip_rect(fitz.Rect(block["bbox"]), page.rect)
        if rect.is_empty or rect.width < 2 or rect.height < 2:
            continue

        candidates.append(
            {
                "bbox": rect,
                "xref": block.get("number"),
                "width": block.get("width"),
                "height": block.get("height"),
            }
        )

    unique: list[dict[str, Any]] = []
    seen: set[tuple[int, int, int, int]] = set()

    for item in candidates:
        r = item["bbox"]
        key = (round(r.x0), round(r.y0), round(r.x1), round(r.y1))
        if key not in seen:
            seen.add(key)
            unique.append(item)

    unique.sort(key=lambda item: (item["bbox"].y0, item["bbox"].x0))
    return unique


def get_text_lines(page: fitz.Page) -> list[fitz.Rect]:
    """
    Get text-line geometry from the PDF.

    Even when embedded Hindi font mapping makes extracted characters unusable,
    the PDF text coordinates can still help locate the caption line.
    OCR is then performed on the rendered pixels inside that line's rectangle.
    """
    lines: list[fitz.Rect] = []
    page_dict = page.get_text("dict")

    for block in page_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            if not spans:
                continue
            rect = fitz.Rect(line["bbox"])
            if not rect.is_empty and rect.width > 1 and rect.height > 1:
                lines.append(rect)

    return sorted(lines, key=lambda r: (r.y0, r.x0))


def horizontal_overlap_ratio(a: fitz.Rect, b: fitz.Rect) -> float:
    overlap = max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))
    denominator = max(1.0, min(a.width, b.width))
    return overlap / denominator


def find_caption_rect(
    image_rect: fitz.Rect,
    text_lines: list[fitz.Rect],
    page_rect: fitz.Rect,
) -> fitz.Rect | None:
    """
    Find the nearest text line directly below an image, then include up to
    two more tightly spaced lines when they appear to be part of the caption.

    This deliberately avoids taking a large fixed-height strip, which was
    causing article paragraphs to be returned as captions.
    """
    candidates: list[tuple[float, fitz.Rect]] = []

    for line in text_lines:
        gap = line.y0 - image_rect.y1

        # Caption must start below (or almost exactly at) the image.
        if gap < -1.5 or gap > CAPTION_MAX_GAP:
            continue

        # Caption should be horizontally aligned with the image.
        overlap = horizontal_overlap_ratio(image_rect, line)
        if overlap < 0.30:
            continue

        # Avoid selecting a line far outside the image's horizontal area.
        if line.x1 < image_rect.x0 - 8 or line.x0 > image_rect.x1 + 8:
            continue

        candidates.append((gap, line))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0])
    first_gap, first_line = candidates[0]

    selected = [first_line]
    current = first_line

    # Captions can wrap to a second/third line. Include only lines that are
    # close vertically and share meaningful horizontal alignment.
    for gap, line in candidates[1:]:
        if len(selected) >= CAPTION_MAX_LINES:
            break

        vertical_gap = line.y0 - current.y1
        if vertical_gap < -1 or vertical_gap > CAPTION_LINE_GAP:
            continue

        if horizontal_overlap_ratio(current, line) < 0.25:
            continue

        selected.append(line)
        current = line

    x0 = min(line.x0 for line in selected) - CAPTION_HORIZONTAL_PADDING
    y0 = min(line.y0 for line in selected) - 1
    x1 = max(line.x1 for line in selected) + CAPTION_HORIZONTAL_PADDING
    y1 = max(line.y1 for line in selected) + 1

    return clip_rect(fitz.Rect(x0, y0, x1, y1), page_rect)


def split_caption_and_credit(caption: str) -> tuple[str, str | None]:
    """
    Split a trailing newspaper credit when OCR detects a common separator.
    Keep the complete OCR caption even if no reliable separator is found.
    """
    # Common separators in newspaper captions: bullet, middle dot, vertical bar.
    match = re.search(r"\s*[•●·|]\s*([^•●·|]{1,35})\s*$", caption)
    if not match:
        return caption.strip(), None

    main_text = caption[: match.start()].strip(" -–—|")
    credit = match.group(1).strip(" -–—|")
    if not main_text or not credit:
        return caption.strip(), None

    return main_text, credit


def extract_page_visuals(
    page: fitz.Page,
    page_number: int,
    output_dir: Path,
) -> list[dict[str, Any]]:
    page_image, scale = render_page(page)
    visual_rects = get_visual_rectangles(page)
    text_lines = get_text_lines(page)

    image_dir = output_dir / "images"
    image_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []

    for index, item in enumerate(visual_rects, start=1):
        rect: fitz.Rect = item["bbox"]

        image_name = f"page_{page_number:03d}_image_{index:03d}.png"
        image_path = image_dir / image_name

        visual_crop = crop_pdf_rect(page_image, rect, scale)
        visual_crop.save(image_path, format="PNG")

        caption_rect = find_caption_rect(rect, text_lines, page.rect)

        caption = ""
        caption_raw = ""
        credit = None
        caption_coordinates = None

        if caption_rect is not None:
            # Tight crop around only the line(s) geometrically identified
            # as the caption directly beneath the image.
            caption_crop = crop_pdf_rect(page_image, caption_rect, scale)
            caption_raw = ocr_region(caption_crop, psm=7)
            caption, credit = split_caption_and_credit(caption_raw)

            caption_coordinates = {
                "x0": round(caption_rect.x0, 2),
                "y0": round(caption_rect.y0, 2),
                "x1": round(caption_rect.x1, 2),
                "y1": round(caption_rect.y1, 2),
            }

        records.append(
            {
                "page": page_number,
                "image_id": f"page_{page_number:03d}_image_{index:03d}",
                "image_path": str(Path("images") / image_name),
                "image_format": "PNG",
                "image_pixel_width": visual_crop.width,
                "image_pixel_height": visual_crop.height,
                "image_coordinates": {
                    "x0": round(rect.x0, 2),
                    "y0": round(rect.y0, 2),
                    "x1": round(rect.x1, 2),
                    "y1": round(rect.y1, 2),
                },
                "caption": caption,
                "caption_raw_ocr": caption_raw,
                "source_credit": credit,
                "caption_coordinates": caption_coordinates,
            }
        )

        print(
            f"Page {page_number}: image {index} extracted; "
            f"caption={'found' if caption else 'not found'}"
        )
        if caption:
            print(f"  Caption: {caption}")
            if credit:
                print(f"  Credit: {credit}")

    return records


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract newspaper images and their captions."
    )
    parser.add_argument("pdf", help="Input newspaper PDF")
    parser.add_argument(
        "--pages",
        default="all",
        help='Pages to process, e.g. "2,3" or "2-5"; default: all',
    )
    parser.add_argument(
        "--output",
        default="extracted_visuals",
        help="Output directory (default: extracted_visuals)",
    )
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    configure_tesseract()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = fitz.open(pdf_path)
    try:
        selected_pages = parse_pages(args.pages, len(doc))
        all_records: list[dict[str, Any]] = []

        for page_index in selected_pages:
            page_number = page_index + 1
            print(f"\nProcessing page {page_number}/{len(doc)}...")
            all_records.extend(
                extract_page_visuals(doc[page_index], page_number, output_dir)
            )

        payload = {
            "source_pdf": pdf_path.name,
            "total_pdf_pages": len(doc),
            "processed_pages": [index + 1 for index in selected_pages],
            "total_images_extracted": len(all_records),
            "extraction_method": (
                "PyMuPDF raster image blocks; caption line located by PDF "
                "text geometry and OCRed from a tight rendered crop"
            ),
            "ocr_engine": "Tesseract",
            "ocr_languages": OCR_LANG,
            "images": all_records,
        }

        json_path = output_dir / "newspaper_images.json"
        json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    finally:
        doc.close()

    print("\nExtraction completed.")
    print(f"Images extracted: {len(all_records)}")
    print(f"JSON: {json_path.resolve()}")
    print(f"Images: {(output_dir / 'images').resolve()}")


if __name__ == "__main__":
    main()
