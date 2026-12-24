# news_to_json.py explained

Line numbers refer to `news_to_json.py`.

## Setup

```
pip install pymupdf pytesseract pillow
sudo apt install tesseract-ocr tesseract-ocr-hin     # Ubuntu
```
On Windows, install Tesseract with the Hindi language data and add it to PATH.

```
python news_to_json.py Jagran-Etawah-2026-12-22.pdf -o news.json --debug debug_pages
```

## The idea

1. The PDF knows **where** every line is and **how big** its font is.
2. Big text is a headline. Small text belongs to the headline above it.
3. The PDF's Hindi characters come out wrong, so each column is rendered as a picture and read with OCR.

## Lines 1-20: docstring and imports

| Line | What it does | Why, and alternatives |
|---|---|---|
| 1-9 | Docstring with usage | Shows up in editors and `help()`. |
| 10 `argparse` | Reads command-line options | Built in, and your `dj.py` already uses it. `click` or `typer` need less code but add a dependency. |
| 11 `io` | `BytesIO`, a file held in memory | Avoids writing a temporary PNG to disk. |
| 12 `json` | Writes the result | Built in. `orjson` is faster, which does not matter at this size. |
| 13 `os` | `os.cpu_count()` | Sets the number of OCR workers. |
| 14 `re` | Collapses whitespace | `" ".join(text.split())` does the same without regex. |
| 15 `ThreadPoolExecutor` | Runs several OCR jobs at once | Threads are enough because Tesseract runs as a separate process. `ProcessPoolExecutor` would add overhead. |
| 16 `Path` | File paths | Cleaner than `os.path`. |
| 18 `pymupdf` | Reads layout, draws, renders | Alternatives: `pdfplumber` (easy, slower, no built-in renderer), `pdfminer.six` (low level). `pikepdf`, which you use, is for editing PDF structure and is not meant for text layout. PyMuPDF is AGPL licensed, so check that before commercial use. |
| 19 `pytesseract` | Python wrapper for Tesseract | Free and offline. `easyocr` and `PaddleOCR` are heavier. Google Vision is more accurate but paid. |
| 20 `PIL.Image` | Crops the page picture | `opencv` also works and is larger. |

## Lines 22-26: settings

| Line | Meaning | If you change it |
|---|---|---|
| 22 `HEADLINE_SIZE = 13.5` | Font size that counts as a headline | Lower: subheads become separate blocks. Higher: small stories get swallowed. |
| 23 `MASTHEAD_Y = 46` | Skips the top strip (page number, date) | Raise it if the header leaks into blocks. |
| 24 `MAX_GAP = 28` | Largest empty space inside a short story | Raise it if stories are cut short. |
| 25 `OCR_DPI = 350` | Render resolution | 300 is faster, 400 slower and sometimes more accurate. |
| 26 `OCR_LANG = "hin+eng"` | Hindi plus English | `hin` alone is faster but misreads English words. |

## Lines 29-43: `read_layout`

- **31** An empty list for the text lines.
- **32** `get_text("dict")` returns blocks, lines and spans with positions and sizes. `"words"` or `"blocks"` are simpler but carry no font size. `enumerate` numbers each block, roughly one column each.
- **33** `.get("lines", [])`: image blocks have no lines, so this avoids a `KeyError`.
- **34** Joins the spans (runs of one style) into the line's text.
- **35** `bbox` is `(x0, y0, x1, y1)`. `Rect` adds width, union (`|=`) and contains.
- **36-37** Skips empty lines and the running header.
- **38** Takes the largest size, so a line with mixed sizes counts by its biggest.
- **39** Keeps position, size and block number.
- **40-41** `get_drawings()` lists vector shapes. Flat, wide ones are separator rules.
- **42** Picture positions. They count as filled space, not as gaps.

## Lines 46-47: `x_overlap`
The shared horizontal width of two boxes. `max(0, ...)` stops it going negative.

## Lines 50-65: `merge_headlines`

- **53-54** Takes headline-sized lines from top to bottom, so line 2 is seen after line 1.
- **57** The next line must start within 6 pt of the one above.
- **58** It must have a similar size, or it is a different heading.
- **59** It must overlap horizontally by more than half.
- **60-61** `|=` grows the box to cover both lines.
- **62-63** `for ... else`: the `else` runs only if the loop did not `break`, so this is a new headline.
- **65** Drops very narrow "headlines" such as the large **8** on page 2.

## Lines 68-80: `attach_subheads`
If a heading is at most 60% of the size of the one above, touches it and spans a similar width, it is a subheadline. The two boxes are joined so the story is not split in two.

## Lines 83-89: `shaded_boxes`
Finds coloured rectangles. `min(fill) < 0.98` skips white ones, and the 30% limit skips page backgrounds.

## Lines 92-101: `connected`
Walks down from the headline through text and pictures in the same column. A jump bigger than `MAX_GAP` means the story ended.

## Lines 104-122: `find_story`

- **106** Centre of the body line.
- **107-108** Candidates: headlines above whose width covers that centre (8 pt tolerance).
- **110-112** A headline inside a shaded box cannot claim text outside it.
- **113** Nearest headline first.
- **115-118** Removes a candidate if a full-width rule lies between.
- **119-121** Takes the nearest connected one. The last candidate is accepted anyway.
- **122** `None` means no headline, for example text inside an ad.

A common alternative is **XY-cut**: split the page repeatedly at empty gaps. It works well on tidy layouts, but this paper packs stories too tightly. A layout model (`LayoutParser`, `Surya`) or a vision LLM handles harder pages, at more setup or cost.

## Lines 125-140: `segment`
Runs the steps above. **129** lists what counts as filled space. **139** merges the lines of one PDF block into one rectangle, so OCR reads one column at a time.

## Lines 143-149: `ocr`

- **144** PDF units are 1/72 inch, so `DPI/72` converts to pixels.
- **145-146** The crop box with a small margin, so vowel marks are not cut.
- **148** `--psm 6` means "one uniform block of text". `3` detects layout itself and can reorder columns. `7` is for a single line.
- **149** Turns line breaks into spaces.

## Lines 152-191: `process_page`

- **153-154** Renders the page once, in greyscale (`"L"`), and reuses it for every crop.
- **155** Keeps only headlines that have body text.
- **156** Orders roughly top to bottom, then left to right.
- **160** Orders a story's columns left to right.
- **162-165** Reads the headline without its subheadline.
- **166** `pool.map` runs OCR in parallel and keeps the order.
- **167-169** The whole story's rectangle.
- **170-176** One JSON block. `bbox` lets you crop or highlight it in a web page.
- **178-189** With `--debug`, draws coloured boxes so you can check the grouping.

## Lines 194-221: `main`

- **195-200** Options. `--pages` is useful for quick tests.
- **202-203** Creates the debug folder.
- **205-206** Opens the PDF and picks pages.
- **208** The top of the JSON.
- **209** One shared pool for all pages.
- **215-216** `ensure_ascii=False` keeps Hindi readable instead of `\u0915` escapes.
- **220-221** Runs `main()` only when executed directly, so you can also import the file.