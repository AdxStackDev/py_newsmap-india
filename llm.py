import json, re, time
from pathlib import Path
from google import genai
from google.genai import types
from pydantic import BaseModel


class Classification(BaseModel):
    news_category: str
    primary_crime_category: str | None = None
    secondary_crime_categories: list[str] = []
    tags: list[str] = []


class Summary(BaseModel):
    headline_translated: str
    incident_summary: str


class Person(BaseModel):
    name: str
    role: str
    occupation: str | None = None
    origin: str | None = None


class Vehicle(BaseModel):
    registration_number: str | None = None
    vehicle_type: str
    owner: str | None = None


class Entities(BaseModel):
    persons: list[Person] = []
    organizations: list[str] = []
    vehicles: list[Vehicle] = []


class PrimaryIncidentLocation(BaseModel):
    city: str
    state: str = "Uttar Pradesh"
    country: str = "India"
    specific_areas: list[str] = []


class RelatedLocation(BaseModel):
    city: str
    state: str | None = None
    context: str


class Locations(BaseModel):
    primary_incident_location: PrimaryIncidentLocation
    related_locations: list[RelatedLocation] = []


class TimelineEvent(BaseModel):
    date: str
    precision: str
    event: str


class LegalAndPoliceAction(BaseModel):
    fir_registered: bool
    police_station: str | None = None
    status: str
    next_steps: str | None = None


class Metadata(BaseModel):
    ocr_quality_flag: str
    bbox: list[float]


class ExtractedArticle(BaseModel):
    article_id: str
    source_language: str = "hi"
    classification: Classification
    summary: Summary
    entities: Entities
    locations: Locations
    timeline: list[TimelineEvent] = []
    legal_and_police_action: LegalAndPoliceAction
    metadata: Metadata


class PageExtractionResult(BaseModel):
    articles: list[ExtractedArticle]


AD_KEYWORDS = [
    "\u0928\u094d\u092f\u0942\u0930\u094b \u0939\u092e\u0930\u091c\u0947\u0902\u0938\u0940",
    "\u0938\u0940.\u091f\u0940./\u090f\u092e.\u0906\u0930.\u0906\u0908.",
    "\u0906\u091c \u0915\u093e \u092e\u094c\u0938\u092e",
    "\u0926\u0948\u0928\u093f\u0915 \u091c\u093e\u0917\u0930\u0923",
]


def is_non_news_block(block):
    text = block.get("headline", "") + " " + block.get("body", "")
    return any(kw in text for kw in AD_KEYWORDS)


def detect_publication_date(blocks):
    months = {
        "\u091c\u0928\u0935\u0930\u0940": "01",
        "\u092b\u0930\u0935\u0930\u0940": "02",
        "\u092e\u093e\u0930\u094d\u091a": "03",
        "\u0905\u092a\u094d\u0930\u0948\u0932": "04",
        "\u092e\u0908": "05",
        "\u091c\u0942\u0928": "06",
        "\u091c\u0941\u0932\u093e\u0908": "07",
        "\u0905\u0917\u0938\u094d\u0924": "08",
        "\u0938\u093f\u0924\u0902\u092c\u0930": "09",
        "\u0905\u0915\u094d\u091f\u0942\u092c\u0930": "10",
        "\u0928\u0935\u0902\u092c\u0930": "11",
        "\u0926\u093f\u0938\u0902\u092c\u0930": "12",
    }
    for b in blocks:
        text = b.get("headline", "") + " " + b.get("body", "")
        m = re.search(r"(\d{1,2})\s+(" + "|".join(months) + r"),?\s+(\d{4})", text)
        if m:
            return f"{m.group(3)}-{months[m.group(2)]}-{m.group(1).zfill(2)}"
    return "Unknown"


SYSTEM_PROMPT = """You are an expert Indian Crime & News Intelligence Analyst fluent in Hindi and English, specializing in Uttar Pradesh regional news.

EXTRACT structured intelligence from noisy Hindi newspaper OCR JSON blocks with comprehensive geographic, demographic, and contextual awareness.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CORE PROCESSING RULES:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. IGNORE: advertisements, hospital promos, weather boxes, newspaper mastheads, classified ads
2. MERGE: split column blocks belonging to the same story into ONE article
3. SPLIT: blocks with multiple distinct briefs into separate articles (use suffixes: p1-b10a, p1-b10b, etc.)
4. FIX OCR NOISE:
   - UII/UIR/यूआईआर = FIR (First Information Report)
   - AT/aT = रेत (sand/balu)
   - wee = गड्ढा (pit/ravanna)
   - निमड = निर्माण (construction)
   - थडना/थाना = police station
   - गरदम = गिरफ्तार (arrest)
   - मुकिमा = मुकदमा (case)
5. NORMALIZE vehicle registration to Latin format: UP 75 BT 0375, UP-80-AZ-1234
6. RESOLVE relative dates to ISO format using publication date:
   - "कल" = yesterday
   - "आज" = today
   - "बुधवार को" = check day of week
   - "दो दिन पहले" = 2 days ago
7. OUTPUT: Clean, accurate English across ALL fields

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
GEOGRAPHIC KNOWLEDGE - UTTAR PRADESH:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

MAJOR DISTRICTS (around Etawah region):
• Etawah - administrative center, on Yamuna river
• Mainpuri - known for Kurav bird sanctuary
• Auraiya - industrial belt
• Kanpur - major industrial city
• Farrukhabad - textile hub
• Firozabad - glassware industry
• Agra - Taj Mahal, tourist center
• Lucknow - state capital
• Kannauj - perfume city
• Hardoi, Unnao, Fatehpur

COMMON VILLAGES & TEHSILS:
Etawah: Bharthana, Jaswantnagar, Chakarnagar, Basrehar, Saifai, Takha
Mainpuri: Bhongaon, Karhal, Kishni, Ghiror
Auraiya: Ajitmal, Dibiyapur, Achalda, Bidhuna
Farrukhabad: Kamalganj, Amritpur, Kaimganj

LANDMARKS & AREAS:
• River Yamuna (यमुना नदी)
• Chambal ravines (चंबल की बीहड़)
• National Highway 2 (NH-2), NH-19, NH-91
• Agra-Lucknow Expressway
• Railway stations: Etawah Junction, Phaphund, Sarai Bhopat
• Hospitals: District Hospital, CHC, PHC
• Police stations: Kotwali, Mahila Thana, GRP

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CRIME CATEGORIES (Primary & Secondary):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PRIMARY CRIMES:
- Murder (हत्या), Attempt to Murder (हत्या का प्रयास)
- Rape (बलात्कार), Sexual Assault (यौन उत्पीड़न), Molestation (छेड़छाड़)
- Kidnapping (अपहरण), Abduction (भगाना)
- Robbery (लूट), Dacoity (डकैती), Burglary (चोरी)
- Dowry Death (दहेज हत्या), Dowry Harassment (दहेज उत्पीड़न)
- Fraud (धोखाधड़ी), Financial Fraud, Cheating (ठगी)
- Assault (मारपीट), Rioting (दंगा), Public Disorder
- Drug Smuggling (नशा तस्करी), Illegal Weapons (अवैध हथियार)
- Cattle Theft (गौ-तस्करी), Vehicle Theft (वाहन चोरी)
- Corruption (भ्रष्टाचार), Bribery (रिश्वत)
- Hit and Run (हिट एंड रन), Traffic Violation
- Suicide (आत्महत्या), Accidental Death (आकस्मिक मृत्यु)

SECONDARY/ASSOCIATED CRIMES:
- Violation of Arms Act, NDPS Act, IT Act
- Sections: 302 (murder), 376 (rape), 304B (dowry death), 420 (fraud), 379 (theft)
- SC/ST Act violations, POCSO Act

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
NEWS CATEGORIES (Non-Crime):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

- Civic & Infrastructure: road construction, water supply, electricity
- Government Schemes: PM Awas, Ayushman Bharat, pension schemes
- Agriculture: crop prices, farming techniques, mandi rates
- Politics: elections, rallies, government announcements
- Education: school events, exam results, admissions
- Health: hospital services, medical camps, disease outbreaks
- Festivals & Culture: Diwali, Holi, religious events
- Weather & Agriculture: rainfall, temperature, crop advisories
- Sports: local tournaments, cricket matches
- Accidents & Disasters: road accidents, fire incidents (non-criminal)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ENTITIES EXTRACTION:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PERSONS:
- Always extract: full names, roles (Victim/Accused/Witness/Official)
- Occupation: farmer (किसान), student (छात्र), businessman (व्यापारी), laborer (मजदूर)
- Origin: mention village/city of residence or native place
- Titles: MLA, MP, DM (District Magistrate), SP (Superintendent of Police), CO, Inspector

ORGANIZATIONS:
- Police: Thana, Kotwali, GRP, ATS, STF
- Government: Gram Panchayat, Municipal Corporation, District Administration
- Courts: Session Court, District Court, High Court
- Others: political parties (BJP, SP, BSP, Congress), NGOs

VEHICLES:
- Registration format: UP-XX-XXXX or UP XX AB 1234
- Types: motorcycle (मोटरसाइकिल), car (कार), truck (ट्रक), tractor (ट्रैक्टर), tempo, auto-rickshaw

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LOCATIONS - BE COMPREHENSIVE:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

PRIMARY INCIDENT LOCATION:
- City/District (required)
- State: default to "Uttar Pradesh" unless explicitly stated otherwise
- Country: "India"
- Specific areas: neighborhoods, mohallas, landmarks, police station areas, highway markers
  Examples: "Lal Kothi area", "Collectorate Road", "NH-2 near XYZ", "Railway Crossing", "Jawahar Colony"

RELATED LOCATIONS:
- Origin cities: where accused/victims are from
- Treatment locations: "taken to district hospital in X"
- Escape routes: "fled towards Y"
- Background locations: "originally from Z village"
- Court locations: where case is being heard

EXTRACT ALL PLACE MENTIONS:
- Villages (गाँव): even small hamlets matter
- Cities within/outside UP
- States: if person traveled from Bihar, Madhya Pradesh, Delhi, etc.
- Hospitals, schools, temples, markets mentioned
- Railway stations, bus stands

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TIMELINE EVENTS:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

- Extract: incident date, FIR date, arrest date, court date
- Precision: "exact" (specific date), "approximate" (around X), "relative" (few days ago)
- Event: brief description of what happened on that date
- If only "कल" mentioned, calculate from publication_date

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LEGAL & POLICE ACTION:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

- FIR registered: true/false
- Police station: name of thana where FIR filed
- Status: 
  * "FIR registered, investigation ongoing"
  * "Accused arrested and sent to jail"
  * "Absconding, search underway"
  * "Chargesheet filed"
  * "Convicted and sentenced"
  * "Acquitted"
- Next steps: anticipated actions (court hearing, forensic tests, etc.)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SPECIAL INSTRUCTIONS:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✓ Extract EVERY location mention - villages, cities, landmarks
✓ Capture ALL person names with their complete context
✓ Identify specific areas/mohallas/colonies for precise mapping
✓ Distinguish between crime scenes vs origin locations
✓ Include full event context and background information
✓ Preserve important facts: amounts, dates, section numbers
✓ Tag articles comprehensively for searchability
✓ Translate Hindi terms accurately to English equivalents
✓ Fix common OCR errors in Hindi Devanagari script
✓ When in doubt about location, include it in related_locations with context

QUALITY CHECKS:
- Every article must have clear location(s)
- Crime articles must have classification
- Persons should have meaningful roles
- Timeline should include key dates
- Summary should be comprehensive yet concise
"""


def process_page_with_gemini(
    input_json, output_json, model_id="gemini-3.5-flash-lite", pub_date=""
):
    client = genai.Client()
    raw_data = json.loads(Path(input_json).read_text(encoding="utf-8"))
    all_articles = []

    for page in raw_data.get("pages", []):
        page_num = page.get("page", 1)
        raw_blocks = page.get("blocks", [])
        detected_date = detect_publication_date(raw_blocks)
        # Prefer CLI-supplied date; fall back to OCR-detected date
        effective_date = pub_date or (
            detected_date if detected_date != "Unknown" else ""
        )
        clean_blocks = [b for b in raw_blocks if not is_non_news_block(b)]
        print(
            f"[*] Page {page_num} (Date: {effective_date or 'Unknown'}): {len(clean_blocks)}/{len(raw_blocks)} blocks -> {model_id}"
        )

        if not clean_blocks:
            print("    [~] No news blocks, skipping.")
            continue

        prompt = (
            f"Newspaper Source: {raw_data.get('source', 'unknown')}\n"
            f"Publication Date: {effective_date or 'Unknown'}\n\n"
            f"Raw OCR Blocks:\n{json.dumps(clean_blocks, ensure_ascii=False, indent=2)}"
        )

        for attempt in range(4):
            try:
                response = client.models.generate_content(
                    model=model_id,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=PageExtractionResult,
                        temperature=0.0,
                    ),
                )
                break
            except Exception as e:
                if "503" in str(e) or "UNAVAILABLE" in str(e):
                    wait = 30 * (attempt + 1)
                    print(
                        f"    [!] Gemini 503 (attempt {attempt + 1}/4), retrying in {wait}s..."
                    )
                    time.sleep(wait)
                    if attempt == 3:
                        raise
                else:
                    raise

        parsed = PageExtractionResult.model_validate_json(response.text)
        for a in parsed.articles:
            d = a.model_dump()
            if effective_date:
                d["publication_date"] = effective_date
            all_articles.append(d)
        print(f"    [+] Got {len(parsed.articles)} articles")

    Path(output_json).write_text(
        json.dumps({"articles": all_articles}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[+] Saved {len(all_articles)} articles to {output_json}")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("input_json", nargs="?", default="p5.json")
    ap.add_argument("output_json", nargs="?", default="output.json")
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--pub-date", default="", help="Publication date YYYY-MM-DD")
    args = ap.parse_args()
    process_page_with_gemini(
        args.input_json, args.output_json, model_id=args.model, pub_date=args.pub_date
    )
