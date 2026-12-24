"""Split a Jagran e-paper PDF into news blocks and save them as JSON.

Positions and font sizes come from the PDF. The words come from OCR, because
the PDF's embedded Hindi fonts extract as garbled text.

Usage:
    python news_to_json.py paper.pdf -o news.json
    python news_to_json.py paper.pdf --pages 2,3 --debug debug_pages
"""

import argparse
import io
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

import pymupdf
import pytesseract

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

os.environ["TESSDATA_PREFIX"] = r"C:\Program Files\Tesseract-OCR\tessdata"

OCR_LANG = "hin+eng"


HEADLINE_SIZE = 13.5  # pt. Body text is 10-11 pt, headlines are 14 pt and up.
MASTHEAD_Y = 46  # pt. Ignore the running header at the top of each page.
MAX_GAP = 28  # pt. A bigger empty gap ends a short (nested) story.
OCR_DPI = 350
OCR_LANG = "hin+eng"


def verify_tesseract():
    tessdata_dir = Path(r"C:\Program Files\Tesseract-OCR\tessdata")

    hindi_file = tessdata_dir / "hin.traineddata"

    if not hindi_file.exists():
        raise FileNotFoundError(f"Hindi OCR data not found: {hindi_file}")

    languages = pytesseract.get_languages(config=f'--tessdata-dir "{tessdata_dir}"')

    print("Available OCR languages:", languages)

    if "hin" not in languages:
        raise RuntimeError("Hindi language is not available in Tesseract.")

    print("Hindi OCR verification successful.")


def read_layout(page):
    """Return text lines, thin horizontal rules and picture boxes of a page."""
    lines = []
    for b_no, block in enumerate(page.get_text("dict")["blocks"]):
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            rect = pymupdf.Rect(line["bbox"])
            if not text or rect.y1 < MASTHEAD_Y:
                continue
            size = max(s["size"] for s in line["spans"])
            lines.append({"rect": rect, "size": size, "block": b_no})
    rules = [
        d["rect"]
        for d in page.get_drawings()
        if d["rect"].height < 3 and d["rect"].width > 60
    ]
    images = [pymupdf.Rect(i["bbox"]) for i in page.get_image_info()]
    return lines, rules, images


def x_overlap(a, b):
    return max(0, min(a.x1, b.x1) - max(a.x0, b.x0))


def merge_headlines(lines):
    """Join the lines of a multi-line headline into one."""
    heads = []
    for ln in sorted(
        (l for l in lines if l["size"] >= HEADLINE_SIZE), key=lambda l: l["rect"].y0
    ):
        r = ln["rect"]
        for h in heads:
            near = r.y0 - h["rect"].y1 < 6
            same_style = abs(ln["size"] - h["size"]) < 2.5
            if (
                near
                and same_style
                and x_overlap(r, h["rect"]) > 0.5 * min(r.width, h["rect"].width)
            ):
                h["rect"] |= r
                break
        else:
            heads.append({"rect": pymupdf.Rect(r), "size": ln["size"]})
    # Very narrow ones are big numbers or drop caps, not headlines.
    return [h for h in heads if h["rect"].width > 45]


def attach_subheads(heads):
    """A much smaller headline right under a big one is its subheadline."""
    subs = []
    for big in heads:
        for small in heads:
            a, b = big["rect"], small["rect"]
            if (
                small is not big
                and small["size"] <= 0.6 * big["size"]
                and -14 <= b.y0 - a.y1 < 10
                and b.width > 0.6 * a.width
                and x_overlap(a, b) > 0.8 * b.width
            ):
                big["sub"] = pymupdf.Rect(b)
                big["rect"] = a | b
                subs.append(small)
    return [h for h in heads if h not in subs]


def shaded_boxes(page):
    """Coloured boxes that hold a side story."""
    limit = 0.3 * page.rect.width * page.rect.height
    return [
        d["rect"]
        for d in page.get_drawings()
        if d.get("fill")
        and min(d["fill"]) < 0.98
        and d["rect"].width > 80
        and d["rect"].height > 60
        and d["rect"].width * d["rect"].height < limit
    ]


def connected(head, line, filled):
    """True if there is no large empty gap between the headline and the line."""
    cx = (line.x0 + line.x1) / 2
    bottom = head.y1
    for r in sorted(filled, key=lambda r: r.y0):
        if r.x0 <= cx <= r.x1 and r.y1 > bottom and r.y0 < line.y0:
            if r.y0 - bottom > MAX_GAP:
                return False
            bottom = r.y1
    return line.y0 - bottom <= MAX_GAP


def find_story(line, heads, rules, filled, boxes):
    """Pick the headline that a body line belongs to (or None)."""
    cx, cy = (line.x0 + line.x1) / 2, (line.y0 + line.y1) / 2
    above = [
        i
        for i, h in enumerate(heads)
        if h["rect"].y0 < cy and h["rect"].x0 - 8 <= cx <= h["rect"].x1 + 8
    ]
    # A headline inside a shaded box only owns text inside that box.
    above = [
        i
        for i in above
        if all(
            b.contains((cx, cy))
            for b in boxes
            if b.contains(heads[i]["rect"].tl + (3, 3))
        )
    ]
    above.sort(key=lambda i: heads[i]["rect"].y1, reverse=True)
    # A rule between the headline and the line means a different story.
    above = [
        i
        for i in above
        if not any(
            heads[i]["rect"].y1 + 3 < r.y0 < line.y0 - 1
            and r.x0 <= cx <= r.x1
            and r.width >= heads[i]["rect"].width * 0.9
            for r in rules
        )
    ]
    for n, i in enumerate(above):
        if n == len(above) - 1 or connected(heads[i]["rect"], line, filled):
            return i
    return None


def segment(page):
    lines, rules, images = read_layout(page)
    heads = attach_subheads(merge_headlines(lines))
    boxes = shaded_boxes(page)
    filled = [l["rect"] for l in lines] + images
    stories = [{"head": h["rect"], "sub": h.get("sub"), "parts": {}} for h in heads]
    for ln in lines:
        if ln["size"] >= HEADLINE_SIZE:
            continue
        i = find_story(ln["rect"], heads, rules, filled, boxes)
        if i is None:
            continue
        # One part = the lines of one PDF text block (roughly one column).
        parts = stories[i]["parts"]
        parts[ln["block"]] = (
            parts.get(ln["block"], pymupdf.Rect(ln["rect"])) | ln["rect"]
        )
    return stories


def ocr(page_image, rect, psm=6):
    scale = OCR_DPI / 72

    box = (
        int((rect.x0 - 1) * scale),
        int((rect.y0 - 2) * scale),
        int((rect.x1 + 1) * scale),
        int((rect.y1 + 2) * scale),
    )

    crop = page_image.crop(box)

    config = f"--tessdata-dir C:/PROGRA~1/Tesseract-OCR/tessdata --oem 1 --psm {psm}"

    text = pytesseract.image_to_string(crop, lang="hin+eng", config=config)

    return re.sub(r"\s+", " ", text).strip()


def process_page(page, pool, debug_dir):
    pix = page.get_pixmap(dpi=OCR_DPI)
    image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
    stories = [s for s in segment(page) if s["parts"]]
    stories.sort(key=lambda s: (round(s["head"].y0 / 100), s["head"].x0))

    blocks = []
    for number, story in enumerate(stories, 1):
        parts = sorted(story["parts"].values(), key=lambda r: (round(r.x0 / 40), r.y0))
        sub = story["sub"]
        title = pymupdf.Rect(story["head"])
        if sub:
            title.y1 = sub.y0
        headline = ocr(image, title)
        body = [t for t in pool.map(lambda r: ocr(image, r), parts) if t]
        area = pymupdf.Rect(story["head"])
        for r in parts:
            area |= r
        blocks.append(
            {
                "id": f"p{page.number + 1}-b{number}",
                "headline": headline,
                "subheadline": ocr(image, sub) if sub else "",
                "body": "\n".join(body),
                "bbox": [round(v, 1) for v in area],
            }
        )

    if debug_dir:
        # Draw each block in its own colour so the grouping can be checked.
        colors = [
            (1, 0, 0),
            (0, 0.5, 0),
            (0, 0, 1),
            (1, 0.5, 0),
            (0.6, 0, 0.8),
            (0, 0.6, 0.7),
        ]
        for number, story in enumerate(stories):
            shape = page.new_shape()
            for r in [story["head"], *story["parts"].values()]:
                shape.draw_rect(r)
            color = colors[number % len(colors)]
            shape.finish(color=color, fill=color, fill_opacity=0.15, width=1)
            shape.insert_text(
                story["head"].tl + (2, 14), str(number + 1), fontsize=16, color=color
            )
            shape.commit()
        page.get_pixmap(dpi=90).save(Path(debug_dir) / f"page{page.number + 1}.png")

    return blocks


def main():
    verify_tesseract()
    ap = argparse.ArgumentParser(description="E-paper PDF to block-wise news JSON")
    ap.add_argument("pdf")
    ap.add_argument("-o", "--output", help="Output JSON file")
    ap.add_argument("--pages", help="Page numbers such as 1,2,5 (default: all)")
    ap.add_argument("--debug", help="Folder for images showing the detected blocks")
    args = ap.parse_args()

    if args.debug:
        Path(args.debug).mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(args.pdf)
    wanted = (
        [int(p) for p in args.pages.split(",")]
        if args.pages
        else range(1, len(doc) + 1)
    )

    result = {"source": Path(args.pdf).name, "pages": []}
    with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        for number in wanted:
            blocks = process_page(doc[number - 1], pool, args.debug)
            result["pages"].append({"page": number, "blocks": blocks})
            print(f"Page {number}: {len(blocks)} blocks")

    output = Path(args.output or Path(args.pdf).with_suffix(".json").name)
    output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
