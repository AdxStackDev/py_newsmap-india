# 🗺️ NewsMap India

> Automated intelligence pipeline that transforms regional newspapers into interactive geospatial crime and news maps using OCR, AI, and geocoding.

[![Python](https://img.shields.io/badge/Python-3.11+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Google Gemini](https://img.shields.io/badge/AI-Google%20Gemini-orange.svg)](https://ai.google.dev/)
[![Tesseract](https://img.shields.io/badge/OCR-Tesseract-red.svg)](https://github.com/tesseract-ocr/tesseract)

<div align="center">
  <img src="https://img.shields.io/badge/Status-Active-success" alt="Status">
  <img src="https://img.shields.io/badge/Coverage-Uttar%20Pradesh-blue" alt="Coverage">
  <img src="https://img.shields.io/badge/Language-Hindi%20%2B%20English-purple" alt="Language">
</div>

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Features](#-features)
- [Demo](#-demo)
- [Quick Start](#-quick-start)
- [Requirements](#-requirements)
- [Pipeline Architecture](#-pipeline-architecture)
- [Project Structure](#-project-structure)
- [Usage](#-usage)
- [Configuration](#%EF%B8%8F-configuration)
- [Map Features](#-map-features)
- [Troubleshooting](#-troubleshooting)
- [Data Models](#-data-models)
- [Contributing](#-contributing)
- [License](#-license)

---

## 🎯 Overview

**NewsMap India** automatically processes Hindi regional newspapers (e-papers) to extract, structure, and visualize crime and civic news on an interactive map. The system:

1. 📰 **Downloads** daily e-papers from regional newspapers
2. 👁️ **Extracts** text using Hindi OCR (Tesseract)
3. 🤖 **Structures** articles using Google Gemini AI
4. 📍 **Geocodes** locations mentioned in articles
5. 🗺️ **Visualizes** everything on an interactive map with filters

**Current Coverage:** Dainik Jagran - Etawah Edition (Uttar Pradesh)  
**Planned Expansion:** Additional newspapers and regions across India

---

## ✨ Features

### 🔄 Automated Pipeline
- **Full automation** from PDF download to interactive map
- **Multi-page processing** with retry logic and error handling
- **Date-based organization** for easy historical analysis
- **Failed location tracking** for data quality monitoring

### 🧠 AI-Powered Intelligence
- **Hindi text extraction** with OCR noise correction
- **Entity extraction** (persons, organizations, vehicles)
- **Crime classification** with primary and secondary categories
- **Timeline reconstruction** from relative dates
- **Location disambiguation** (primary incident vs related locations)

### 🗺️ Interactive Visualization
- **Geospatial mapping** with Google Maps integration
- **Date filtering** to view specific editions
- **Crime category filters** and full-text search
- **Color-coded markers** (Crime/Civic/Related)
- **Detailed sidebars** with article information
- **Statistics dashboard** showing crime breakdown

### 📊 Data Quality
- **Geocoding cache** to minimize API calls
- **Failed location tracking** for review
- **Structured JSON output** with Pydantic validation
- **OCR quality flagging** for low-confidence text

---

## 🎬 Demo

### Interactive Map Interface
```
[Map view with colored markers]
🔴 Crime Scenes (Primary incidents)
🟠 Civic Issues (Non-crime reports)
🔵 Related Locations (Background/Origin)
```

### Sample Output
```json
{
  "article_id": "p1-b5",
  "headline": "Life imprisonment for murder case",
  "classification": {
    "primary_crime_category": "Murder",
    "news_category": "Crime & Legal"
  },
  "locations": {
    "primary_incident_location": {
      "city": "Farrukhabad",
      "specific_areas": ["Amritpur", "Kamalganj"]
    }
  }
}
```

---

## 🚀 Quick Start

### 1️⃣ Clone Repository
```bash
git clone https://github.com/yourusername/newsmap-india.git
cd newsmap-india
```

### 2️⃣ Install Dependencies
```bash
pip install -r requirements.txt
```

### 3️⃣ Set Environment Variables
```bash
# Windows PowerShell
$env:GEMINI_API_KEY="your-gemini-api-key"

# Linux/Mac
export GEMINI_API_KEY="your-gemini-api-key"
```

### 4️⃣ Download & Process Newspaper
```bash
# Download e-paper for specific date
python dj.py 2026-12-24

# Process all pages (OCR → AI → Geocoding)
python pipeline.py 261224
```

### 5️⃣ View Interactive Map
```bash
# Start local server
python -m http.server 8080

# Open browser
http://localhost:8080/index.html
```

---

## 📦 Requirements

**Python 3.11+** with the following packages:

```bash
pip install curl-cffi pikepdf pymupdf pytesseract pillow pydantic google-genai geopy
```

**External Dependencies:**
- **Tesseract OCR** with Hindi language pack
  - Windows: https://github.com/UB-Mannheim/tesseract/wiki
  - Linux: `sudo apt install tesseract-ocr tesseract-ocr-hin`
  - Mac: `brew install tesseract tesseract-lang`

**API Keys:**
- **Google Gemini API**: https://aistudio.google.com/app/apikey
- **Google Maps JavaScript API**: https://console.cloud.google.com/

---

## 🏗️ Pipeline Architecture

```mermaid
graph LR
    A[📰 E-Paper PDF] --> B[🔍 OCR - Tesseract]
    B --> C[🤖 AI - Gemini]
    C --> D[📍 Geocoding]
    D --> E[🗺️ Interactive Map]
    
    style A fill:#e3f2fd
    style B fill:#fff3e0
    style C fill:#f3e5f5
    style D fill:#e8f5e9
    style E fill:#fce4ec
```

### Pipeline Stages

| Stage | Input | Output | Tool |
|-------|-------|--------|------|
| **Download** | Date | Individual page PDFs | curl-cffi + pikepdf |
| **OCR** | PDF pages | JSON blocks with text + coordinates | Tesseract (Hindi) |
| **AI Processing** | OCR JSON | Structured articles with entities | Google Gemini |
| **Geocoding** | Articles | Location coordinates | Nominatim/OpenStreetMap |
| **Visualization** | Geocoded data | Interactive map | Google Maps API |

---

## 📁 Project Structure

```
newsmap-india/
│
├── 📄 Core Scripts
│   ├── dj.py                     # E-paper downloader
│   ├── t2json.py                 # OCR processor (Tesseract)
│   ├── llm.py                    # AI article extractor (Gemini)
│   ├── getlocation.py            # Geocoding service
│   └── pipeline.py               # Main orchestrator
│
├── 🌐 Web Interface
│   ├── index.html                # Interactive map viewer
│   └── failed_locations.html     # Failed geocoding report
│
├── 📊 Data (Generated)
│   ├── 261222/, 261223/, 261224/ # Date folders (YYMMDD format)
│   │   ├── page_*.pdf            # Individual newspaper pages
│   │   ├── ocr_*.json            # OCR output with text blocks
│   │   └── articles_*.json       # Structured articles
│   │
│   ├── Jagran-Etawah-*.pdf       # Original full newspapers
│   ├── locations_*.json          # Geocoded location data
│   ├── geocode_cache.json        # Geocoding cache
│   └── failed_locations.json     # Failed geocoding tracking
│
├── 📋 Documentation
│   ├── README.md                 # This file
│   ├── pdftojsonhindi.md         # Technical notes
│   └── .gitignore                # Git ignore rules
│
└── 📦 Configuration
    └── requirements.txt          # Python dependencies
```

### Date Folder Format
- **Format:** `YYMMDD` (e.g., `261224` = December 24, 2026)
- **Contains:** page PDFs, OCR JSON, article JSON for that date
- **Purpose:** Organized historical data for each newspaper edition

---

## 💻 Usage

### Basic Workflow

```bash
# Step 1: Download newspaper for a specific date
python dj.py 2026-12-24

# Step 2: Process all pages through the pipeline
python pipeline.py 261224

# Step 3: View the interactive map
python -m http.server 8080
# Navigate to: http://localhost:8080
```

### Advanced Pipeline Options

```bash
# Process specific pages only
python pipeline.py 261224 --pages 1,3,5

# Resume from a specific page (if pipeline failed)
python pipeline.py 261224 --start 7

# Skip OCR, re-run only AI and geocoding
python pipeline.py 261224 --llm-only

# Skip OCR and AI, re-run only geocoding
python pipeline.py 261224 --geo-only

# Use a different Gemini model
python pipeline.py 261224 --model gemini-3.5-flash-lite

# Rebuild locations file from scratch
python pipeline.py 261224 --rebuild
```

### Manual Geocoding

```bash
# Rebuild map data from a specific date folder
python getlocation.py --rebuild-folder 261224

# This creates: locations_2026-12-24.json
```

### Individual Component Testing

```bash
# Test OCR on single page
python t2json.py 261224/page_001.pdf -o 261224/ocr_001.json

# Test AI extraction on OCR output
python llm.py 261224/ocr_001.json 261224/articles_001.json --model gemini-3.5-flash-lite --pub-date 2026-12-24

# Test geocoding on articles
python getlocation.py 261224/articles_001.json locations_2026-12-24.json
```

---

## 🗺️ Map Features

### Interactive Controls

| Feature | Description |
|---------|-------------|
| **📅 Date Selector** | Switch between different newspaper editions |
| **🔍 Search Bar** | Full-text search across all articles |
| **🎯 Type Filter** | Crime Scenes / Civic Issues / Related Locations |
| **📊 Category Filter** | Filter by specific crime types (Murder, Theft, etc.) |
| **📈 Statistics Dashboard** | Live counts for crimes, civic reports, locations |

### Marker Colors

- 🔴 **Red** - Primary crime scenes
- 🟠 **Amber** - Civic/public service issues (non-crime)
- 🔵 **Blue** - Related locations (origin/background)

### Interaction

1. **Click marker** → Map zooms in 4X
2. **Sidebar appears** → Shows full article details
3. **View details** → Entities, timeline, locations
4. **Close sidebar** → Click × button

---

## ⚙️ Configuration

### E-Paper Source (`dj.py`)

```python
# Current Configuration
CITY_NAME  = "Etawah"
CITY_SLUG  = "etawah"
EDITION_ID = 70
BASE_URL   = "https://epaper.jagran.com"
```

To add other newspapers/cities, modify these variables in `dj.py`.

### AI Model (`llm.py`)

**Default:** `gemini-3.5-flash-lite`

**Override via CLI:**
```bash
python pipeline.py 261224 --model gemini-3.5-flash-lite
```

**Available Models:**
- `gemini-3.5-flash-lite` - Fast, cost-effective
- `gemini-3.5-flash` - Balanced performance
- `gemini-3.5-pro` - Most accurate (slower)

### Google Maps API (`index.html`)

Replace the placeholder in `index.html`:
```html
<script src="https://maps.googleapis.com/maps/api/js?key=YOUR_API_KEY&callback=initMap&v=weekly&libraries=marker"></script>
```

**Required APIs:**
- Maps JavaScript API
- Advanced Marker (beta)

---

## 🛠️ Troubleshooting

| Issue | Solution |
|-------|----------|
| **Gemini 503 errors** | Auto-retried 4× with exponential backoff; use `gemini-3.5-flash-lite` for better reliability |
| **Map shows no markers** | Serve with HTTP server (not `file://` protocol); check browser console for errors |
| **OCR returns gibberish** | Install Tesseract Hindi language pack; verify `TESSDATA_PREFIX` environment variable |
| **`0 events added` during rebuild** | Ensure `articles_*.json` files exist in the date folder |
| **Date detection fails** | Folder name must be YYMMDD format; matching PDF must exist in parent directory |
| **Pipeline crashes mid-run** | Resume with `--start N` where N is the failed page number |
| **Geocoding fails** | Check internet connection; Nominatim has 1 req/sec rate limit (auto-throttled) |
| **Failed locations** | Check `failed_locations.json` and view `failed_locations.html` for details |

### Common Fixes

```bash
# Reset geocoding cache
rm geocode_cache.json

# Clear failed locations
rm failed_locations.json

# Rebuild from scratch
python getlocation.py --rebuild-folder 261224

# View failed geocoding attempts
python -m http.server 8080
# Open: http://localhost:8080/failed_locations.html
```

---

## 📊 Data Models

The pipeline produces structured JSON with:
- **Classification:** News category, crime types, tags
- **Summary:** English headline translation, incident description
- **Entities:** Persons (name, role, occupation), organizations, vehicles (with registration numbers)
- **Locations:** Primary incident location + related locations with context
- **Timeline:** Event sequence with dates and descriptions
- **Facts:** Injury counts, arrest counts, evidence lists

---

For detailed API documentation and implementation details, see source file docstrings.
