import argparse
import json
import sys
from datetime import datetime
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import urljoin

from curl_cffi import requests as curl_requests

# from pypdf import PdfReader, PdfWriter
import pikepdf

# ============================================================
# CONFIGURATION
# ============================================================

BASE_URL = "https://epaper.jagran.com"

CITY_NAME = "Etawah"
CITY_SLUG = "etawah"
EDITION_ID = 70

# The page used to retrieve __NEXT_DATA__.
BOOTSTRAP_PAGE = 2

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,"
        "application/xml;q=0.9,"
        "image/avif,image/webp,"
        "application/pdf,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
}


# ============================================================
# HTML PARSER
# ============================================================


class NextDataParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.capturing = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)

        if tag.lower() == "script" and attributes.get("id") == "__NEXT_DATA__":
            self.capturing = True

    def handle_data(self, data):
        if self.capturing:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.capturing:
            self.capturing = False


# ============================================================
# DATE AND URL
# ============================================================


def parse_date(value):
    formats = [
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d-%b-%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue

    raise ValueError("Invalid date. Use YYYY-MM-DD or DD-MM-YYYY.")


def build_url(date):
    day = f"{date.day:02d}"
    month = date.strftime("%b").lower()
    year = date.year

    date_slug = f"{day}-{month}-{year}"

    return (
        f"{BASE_URL}/"
        f"{date_slug}-"
        f"{EDITION_ID}-"
        f"{CITY_SLUG}-edition-"
        f"{CITY_SLUG}-page-"
        f"{BOOTSTRAP_PAGE}.html"
    )


# ============================================================
# FETCH NEWSPAPER HTML
# ============================================================


def fetch_page_data(session, url):
    print("\nFetching newspaper page:")
    print(url)

    response = session.get(url, headers=HEADERS, impersonate="chrome", timeout=30)

    response.raise_for_status()

    parser = NextDataParser()
    parser.feed(response.text)

    json_text = "".join(parser.parts).strip()

    if not json_text:
        raise RuntimeError("__NEXT_DATA__ script was not found in the response.")

    try:
        next_data = json.loads(json_text)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Unable to parse __NEXT_DATA__ JSON: {error}")

    page_props = next_data.get("props", {}).get("pageProps", {})

    pages = page_props.get("data", [])

    if not isinstance(pages, list) or not pages:
        raise RuntimeError("No newspaper page records found in pageProps.data.")

    return pages


# ============================================================
# EXTRACT PDF URLS
# ============================================================


def extract_pdf_pages(pages):
    extracted = {}

    total_pages = 0

    for item in pages:
        if not isinstance(item, dict):
            continue

        if not total_pages:
            try:
                total_pages = int(item.get("etotal_page", 0))
            except (ValueError, TypeError):
                pass

        page_number = item.get("pageno")

        pdf_url = item.get("page_pdf")

        # Fallback to nested page information.
        nested_page = item.get("fullxml_json", {}).get("page", {})

        if not page_number:
            page_number = nested_page.get("pageno")

        if not pdf_url:
            pdf_url = nested_page.get("page_pdf")

        if not page_number or not pdf_url:
            continue

        try:
            page_number = int(page_number)
        except (ValueError, TypeError):
            continue

        pdf_url = urljoin(BASE_URL, pdf_url)

        if not pdf_url.lower().endswith(".pdf"):
            continue

        extracted[page_number] = pdf_url

    if not extracted:
        raise RuntimeError("No valid page PDF URLs were extracted.")

    result = [
        {"pageno": page_number, "url": extracted[page_number]}
        for page_number in sorted(extracted)
    ]

    return result, total_pages


# ============================================================
# DOWNLOAD AND MERGE PDFS
# ============================================================


def download_and_merge(session, pdf_pages, output_path, main_url, date_folder):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Create a directory for individual pages using date format (YYMMDD)
    pages_dir = output_path.parent / date_folder
    pages_dir.mkdir(parents=True, exist_ok=True)

    total = len(pdf_pages)

    print(f"\nTotal PDF pages found: {total}")
    print(f"Saving individual pages to: {pages_dir}")

    # Create destination PDF.
    merged_pdf = pikepdf.Pdf.new()

    try:
        for index, page in enumerate(pdf_pages, start=1):
            page_number = page["pageno"]
            pdf_url = page["url"]

            print(f"\n[{index}/{total}] Downloading newspaper page {page_number}")

            response = session.get(
                pdf_url,
                headers={
                    **HEADERS,
                    "Referer": main_url,
                    "Origin": BASE_URL,
                },
                impersonate="chrome",
                timeout=60,
            )

            if response.status_code != 200:
                print("HTTP Status:", response.status_code)
                print("Response:", response.text[:500])

                response.raise_for_status()

            pdf_content = response.content

            if not pdf_content.startswith(b"%PDF"):
                raise RuntimeError(f"Page {page_number} is not a valid PDF.")

            # Save individual page
            individual_page_path = pages_dir / f"page_{page_number:03d}.pdf"
            individual_page_path.write_bytes(pdf_content)
            print(f"Page {page_number} saved to: {individual_page_path}")

            # Open original PDF directly.
            with pikepdf.open(BytesIO(pdf_content)) as source_pdf:
                source_page_count = len(source_pdf.pages)

                if source_page_count == 0:
                    raise RuntimeError(f"Page {page_number} contains no PDF pages.")

                # Copy original PDF pages without rasterization.
                merged_pdf.pages.extend(source_pdf.pages)

                print(
                    f"Page {page_number} added successfully "
                    f"({source_page_count} PDF page(s))."
                )

        print("\nSaving merged PDF...")

        merged_pdf.save(output_path)

        print("\n===================================")
        print("PDF CREATED SUCCESSFULLY")
        print("===================================")

        print(f"Output: {output_path.resolve()}")
        print(f"Individual pages directory: {pages_dir.resolve()}")
        print(f"Newspaper pages: {total}")
        print(f"Merged file size: {output_path.stat().st_size / (1024 * 1024):.2f} MB")

    finally:
        merged_pdf.close()


# ============================================================
# MAIN
# ============================================================


def main():
    parser = argparse.ArgumentParser(
        description="Download and merge Jagran Epaper pages."
    )

    parser.add_argument(
        "date", nargs="?", help="Newspaper date (YYYY-MM-DD or DD-MM-YYYY)"
    )

    parser.add_argument("-o", "--output", help="Output PDF filename")

    args = parser.parse_args()

    # Get date from CLI or prompt.
    date_input = args.date

    if not date_input:
        date_input = input("Enter newspaper date (YYYY-MM-DD): ").strip()
    try:
        newspaper_date = parse_date(date_input)
    except ValueError as error:
        print(f"\nError: {error}")
        sys.exit(1)

    # Generate URL.
    main_url = build_url(newspaper_date)

    # Default output filename.
    output_path = args.output

    if not output_path:
        output_path = (
            f"Jagran-{CITY_SLUG.title()}-{newspaper_date.strftime('%Y-%m-%d')}.pdf"
        )

    # Create date-based folder name (YYMMDD format)
    date_folder = newspaper_date.strftime("%y%m%d")  # 261224 for 2026-12-24

    session = curl_requests.Session()

    try:
        # 1. Fetch HTML.
        page_data = fetch_page_data(session, main_url)

        # 2. Extract PDF URLs.
        pdf_pages, expected_total = extract_pdf_pages(page_data)

        print("\nExtracted PDF URLs:")

        for page in pdf_pages:
            print(f"Page {page['pageno']}: {page['url']}")

        print(f"\nExpected newspaper pages: {expected_total}")

        print(f"Available PDF records: {len(pdf_pages)}")

        # Check for missing pages.
        if expected_total:
            available_numbers = {page["pageno"] for page in pdf_pages}

            missing = [
                number
                for number in range(1, expected_total + 1)
                if number not in available_numbers
            ]

            if missing:
                raise RuntimeError(
                    f"Missing PDF URLs for pages: {missing}. "
                    "Merge cancelled to avoid an incomplete PDF."
                )

        # 3. Download and merge.
        download_and_merge(session, pdf_pages, output_path, main_url, date_folder)

    except curl_requests.RequestException as error:
        print(f"\nHTTP/Network error: {error}")
        sys.exit(1)

    except Exception as error:
        print(f"\nError: {error}")
        sys.exit(1)

    finally:
        session.close()


if __name__ == "__main__":
    main()
