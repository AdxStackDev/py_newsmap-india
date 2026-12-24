# Jagran E-Paper Intelligence Pipeline

Automated pipeline that downloads Dainik Jagran e-paper (Etawah edition), extracts Hindi news via OCR, structures articles using Google Gemini, geocodes locations, and displays an interactive crime & news map.

## Quick Start

```powershell
# 1. Download newspaper
python dj.py 2026-12-23

# 2. Process all pages (OCR → LLM → Geocoding)
python pipeline.py 261223

# 3. View map
python -m http.server 8080
# Open: http://localhost:8080/index.html
```

## Requirements

**Python packages:**
```powershell
pip install curl-cffi pikepdf pymupdf pytesseract pillow pydantic google-genai geopy
```

**External dependencies:**
- Tesseract OCR with Hindi language pack: https://github.com/UB-Mannheim/tesseract/wiki
- `GEMINI_API_KEY` environment variable: https://aistudio.google.com/app/apikey
- Google Maps API key (for map visualization)

## Pipeline Overview

```
dj.py          → Download e-paper pages (splits into individual page PDFs)
pipeline.py    → Orchestrates the full processing pipeline
t2json.py      → OCR each PDF page → structured JSON blocks with coordinates
llm.py         → Gemini structures raw OCR → article JSON with entities
getlocation.py → Geocode articles → locations_for_map.json (cumulative)
index.html     → Interactive Google Maps visualization with filters
```

## Project Structure

```
newspaper/
├── pipeline.py                   # Orchestrator (runs all steps)
├── dj.py                         # E-paper downloader
├── t2json.py                     # Tesseract OCR processor
├── llm.py                        # Gemini article structurer
├── getlocation.py                # Geocoding service
├── index.html                    # Interactive map UI
├── 261222/                       # Date folder (YYMMDD format: 26=year, 12=month, 22=day)
│   ├── page_001.pdf              # Individual page PDFs
│   ├── ocr_001.json              # OCR output with text blocks
│   └── articles_001.json         # Structured articles
├── 261223/                       # Another date folder
│   └── ...
├── Jagran-Etawah-2026-12-22.pdf  # Original full newspapers
├── locations_2026-12-22.json     # Geocoded data for 2026-12-22
├── locations_2026-12-23.json     # Geocoded data for 2026-12-23
└── geocode_cache.json            # Nominatim geocoding cache
```

## Usage

### Process a new edition

```powershell
# Download e-paper for a specific date (creates DDMMYY folder with page PDFs)
python dj.py 2026-12-23

# Process all pages through the pipeline (OCR → LLM → Geocode)
python pipeline.py 261223
```

### Pipeline options

```powershell
# Process specific pages only
python pipeline.py 261223 --pages 1,3,5

# Resume from a specific page (useful if pipeline failed mid-run)
python pipeline.py 261223 --start 7

# Skip OCR, re-run only LLM and geocoding (uses existing ocr_*.json files)
python pipeline.py 261223 --llm-only

# Skip OCR and LLM, re-run only geocoding (uses existing articles_*.json files)
python pipeline.py 261223 --geo-only

# Use a different Gemini model
python pipeline.py 261223 --model gemini-3.5-flash-lite

# Rebuild locations_for_map.json from scratch after processing
python pipeline.py 261223 --rebuild
```

### Manual geocoding

```powershell
# Rebuild map data from a specific date folder (creates date-specific location file)
python getlocation.py --rebuild-folder 261223

# This creates: locations_2026-12-23.json
```

## Map Features

- **Date dropdown** — Switch between different newspaper editions (each loads its own date-specific file)
- **Type filter** — Crime scenes / Civic issues / Related locations
- **Category filter** — Filter by crime type (murder, theft, accident, etc.)
- **Search** — Full-text search across articles
- **Color-coded markers** — Red (crime scenes), Amber (civic issues), Blue (related locations)
- **Stats bar** — Live crime/civic counts and category breakdown for selected date
- **Click markers** — View full article details with entities and timeline

## Configuration

### dj.py — E-paper source

```python
CITY_NAME  = "Etawah"
CITY_SLUG  = "etawah"
EDITION_ID = 70
BASE_URL = "https://epaper.jagran.com"
```

### llm.py — Gemini model

Default model: `gemini-3.5-flash-lite`

Override via CLI:
```powershell
python pipeline.py 261223 --model gemini-3.5-flash-lite
```

Or directly when calling llm.py:
```powershell
python llm.py ocr_001.json articles_001.json --model gemini-3.5-flash-lite
```

### index.html — Google Maps API

Replace placeholder API key in the script tag:
```html
<script src="https://maps.googleapis.com/maps/api/js?key=YOUR_API_KEY&callback=initMap"></script>
```

**Required Google Cloud APIs:**
- Maps JavaScript API
- Advanced Marker (beta feature)

## Troubleshooting

| Issue | Solution |
|-------|----------|
| **Gemini 503 errors** | Auto-retried 4x with exponential backoff; use `--model gemini-3.5-flash-lite` for better reliability |
| **Map shows no markers** | Serve with `python -m http.server` (not `file://` protocol); check browser console |
| **OCR returns gibberish** | Install Tesseract Hindi language pack; verify `TESSDATA_PREFIX` environment variable |
| **`0 events added` during rebuild** | Ensure articles_*.json files exist; run `python getlocation.py --rebuild-folder FOLDER` |
| **Date detection fails** | Folder name must be YYMMDD format; PDF `Jagran-Etawah-YYYY-MM-DD.pdf` in parent is used for matching |
| **Pipeline crashes mid-run** | Resume with `--start N` where N is the failed page number |
| **Geocoding fails** | Check internet connection; Nominatim has 1 req/sec rate limit (auto-throttled) |

## Technical Notes

- **Target publication:** Dainik Jagran (Hindi daily), Etawah edition
- **Pipeline architecture:** Sequential per-page processing with retry logic
- **Data persistence:** Each date gets its own `locations_YYYY-MM-DD.json` file - no cross-date merging
- **Date format:** Folder names use YYMMDD format (e.g., 261222 = 2026-12-22)
- **Geocoding:** Uses Nominatim (OpenStreetMap) with 1 req/sec rate limit and local caching
- **LLM processing:** Gemini handles Hindi OCR noise, normalizes dates, extracts entities and locations
- **Structured output:** Pydantic models enforce schema consistency for downstream analysis
- **Map rendering:** Client-side filtering and search for fast interaction; dynamically loads date-specific files

## Data Models

The pipeline produces structured JSON with:
- **Classification:** News category, crime types, tags
- **Summary:** English headline translation, incident description
- **Entities:** Persons (name, role, occupation), organizations, vehicles (with registration numbers)
- **Locations:** Primary incident location + related locations with context
- **Timeline:** Event sequence with dates and descriptions
- **Facts:** Injury counts, arrest counts, evidence lists

---

For detailed API documentation and implementation details, see source file docstrings.
