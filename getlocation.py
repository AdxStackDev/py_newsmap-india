import json
import re
import time
from pathlib import Path
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut


def build_locations_json(
    input_json: str,
    output_json: str,
    cache_file: str = "geocode_cache.json",
    rebuild: bool = False,
    failed_locations_file: str = "failed_locations.json",
):
    raw = json.loads(Path(input_json).read_text(encoding="utf-8"))
    articles = raw.get("articles", []) if isinstance(raw, dict) else raw

    out_path = Path(output_json)
    existing_data = {}
    if not rebuild and out_path.exists():
        try:
            loaded = json.loads(out_path.read_text(encoding="utf-8"))
            items = (
                loaded.get("locations", loaded) if isinstance(loaded, dict) else loaded
            )
            for item in items:
                item.setdefault("crime_count", 0)
                item.setdefault("civic_count", 0)
                item.setdefault("crime_categories", {})
                item.setdefault("news_categories", {})
                existing_data[item["name"]] = item
        except json.JSONDecodeError:
            print(f"[!] Warning: {output_json} was invalid, starting fresh.")

    cache_path = Path(cache_file)
    cache = (
        json.loads(cache_path.read_text(encoding="utf-8"))
        if cache_path.exists()
        else {}
    )

    # Load existing failed locations
    failed_path = Path(failed_locations_file)
    failed_locations = {}
    if failed_path.exists():
        try:
            failed_data = json.loads(failed_path.read_text(encoding="utf-8"))
            # Convert list back to dict keyed by location
            if "failed_locations" in failed_data:
                for item in failed_data["failed_locations"]:
                    failed_locations[item["location"]] = item
            else:
                # Old format - direct dict
                failed_locations = failed_data
        except json.JSONDecodeError:
            failed_locations = {}

    geolocator = Nominatim(user_agent="crime_location_extractor_v3")

    def get_or_create_place(place_key, article_id=None, article_headline=None):
        if place_key in existing_data:
            return existing_data[place_key]
        query = f"{place_key}, India"
        if place_key in cache:
            coords = cache[place_key]
        else:
            print(f"[*] Geocoding: {query}...")
            try:
                loc = geolocator.geocode(query, timeout=10)
                coords = [loc.latitude, loc.longitude] if loc else None
                if coords:
                    cache[place_key] = coords
                time.sleep(1.1)
            except GeocoderTimedOut:
                coords = None
        if not coords:
            print(f"[!] Skipping {place_key} (geocode failed)")
            # Track failed location
            if place_key not in failed_locations:
                failed_locations[place_key] = {
                    "location": place_key,
                    "query": query,
                    "first_seen": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "attempt_count": 1,
                    "articles": [],
                }
            else:
                failed_locations[place_key]["attempt_count"] += 1

            # Add article reference if provided
            if article_id and article_headline:
                article_ref = {"article_id": article_id, "headline": article_headline}
                if article_ref not in failed_locations[place_key]["articles"]:
                    failed_locations[place_key]["articles"].append(article_ref)

            return None
        entry = {
            "name": place_key,
            "lat": coords[0],
            "lng": coords[1],
            "count": 0,
            "primary_count": 0,
            "related_count": 0,
            "crime_count": 0,
            "civic_count": 0,
            "crime_categories": {},
            "news_categories": {},
            "events": [],
        }
        existing_data[place_key] = entry
        return entry

    def is_duplicate(events, art_id, role):
        return any(
            isinstance(ev, dict)
            and ev.get("article_id") == art_id
            and ev.get("role") == role
            for ev in events
        )

    new_events = 0
    for art in articles:
        art_id = art.get("article_id", "N/A")
        summary = art.get("summary", {})
        headline = summary.get("headline_translated", "No Headline")
        inc_sum = summary.get("incident_summary", "")
        clf = art.get("classification", {})
        news_cat = clf.get("news_category") or "General News"
        p_crime = clf.get("primary_crime_category")
        sec = clf.get("secondary_crime_categories", [])
        tags = clf.get("tags", [])
        legal = art.get("legal_and_police_action", {})
        ps = legal.get("police_station")
        status = legal.get("status")
        is_crime = bool(p_crime) and "resolved" not in (p_crime or "").lower()
        locs = art.get("locations", {})

        primary = locs.get("primary_incident_location", {})
        p_city = primary.get("city") or primary.get("city_or_district")
        p_state = primary.get("state", "Uttar Pradesh")
        areas = primary.get("specific_areas", [])
        if isinstance(areas, str):
            areas = [areas] if areas else []

        if p_city:
            key = f"{p_city.strip()}, {p_state.strip()}"
            place = get_or_create_place(key, art_id, headline)
            if place and not is_duplicate(place["events"], art_id, "PRIMARY"):
                place["events"].append(
                    {
                        "article_id": art_id,
                        "role": "PRIMARY",
                        "is_crime": is_crime,
                        "headline": headline,
                        "summary": inc_sum,
                        "news_category": news_cat,
                        "primary_crime": p_crime,
                        "secondary_crimes": sec,
                        "tags": tags,
                        "specific_areas": areas,
                        "police_station": ps,
                        "status": status,
                        "publication_date": art.get("publication_date", ""),
                    }
                )
                place["primary_count"] += 1
                place["count"] += 1
                if is_crime:
                    place["crime_count"] += 1
                    place["crime_categories"][p_crime] = (
                        place["crime_categories"].get(p_crime, 0) + 1
                    )
                else:
                    place["civic_count"] += 1
                place["news_categories"][news_cat] = (
                    place["news_categories"].get(news_cat, 0) + 1
                )
                new_events += 1

        for rel in locs.get("related_locations", []):
            r_city = rel.get("city") or rel.get("place_name")
            r_state = rel.get("state", "")
            context = rel.get("context", "")
            if r_city:
                key = (
                    f"{r_city.strip()}, {r_state.strip()}"
                    if r_state
                    else r_city.strip()
                )
                place = get_or_create_place(key, art_id, headline)
                if place and not is_duplicate(place["events"], art_id, "RELATED"):
                    place["events"].append(
                        {
                            "article_id": art_id,
                            "role": "RELATED",
                            "is_crime": is_crime,
                            "headline": headline,
                            "context": context,
                            "news_category": news_cat,
                            "primary_crime": p_crime,
                            "secondary_crimes": sec,
                            "tags": tags,
                            "police_station": ps,
                            "status": status,
                            "publication_date": art.get("publication_date", ""),
                        }
                    )
                    place["related_count"] += 1
                    place["count"] += 1
                    new_events += 1

    all_locs = sorted(existing_data.values(), key=lambda x: x["count"], reverse=True)
    crime_ids, civic_ids, breakdown = set(), set(), {}
    for loc in all_locs:
        for ev in loc["events"]:
            if isinstance(ev, dict) and ev.get("role") == "PRIMARY":
                aid = ev.get("article_id")
                if ev.get("is_crime"):
                    crime_ids.add(aid)
                    cat = ev.get("primary_crime") or "Other Crime"
                    breakdown[cat] = breakdown.get(cat, 0) + 1
                else:
                    civic_ids.add(aid)

    payload = {
        "overall_stats": {
            "total_unique_locations": len(all_locs),
            "total_overall_crimes": len(crime_ids),
            "total_civic_reports": len(civic_ids),
            "crime_category_breakdown": breakdown,
        },
        "locations": all_locs,
    }
    cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Save failed locations
    if failed_locations:
        failed_list = sorted(
            failed_locations.values(), key=lambda x: x["attempt_count"], reverse=True
        )
        failed_payload = {
            "total_failed": len(failed_list),
            "last_updated": time.strftime("%Y-%m-%d %H:%M:%S"),
            "failed_locations": failed_list,
        }
        failed_path.write_text(
            json.dumps(failed_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"[!] Saved {len(failed_list)} failed locations to {failed_locations_file}"
        )

    print(
        f"[+] Added {new_events} event(s). Crimes: {len(crime_ids)} | Civic: {len(civic_ids)} | Locations: {len(all_locs)}"
    )


def infer_date_from_folder(folder_path) -> str:
    """Infer publication date from PDF filename or folder name."""
    # First check parent directory for dated PDF matching folder name pattern
    parent = folder_path.parent
    fn = folder_path.name

    # Try to find Jagran-Etawah-YYYY-MM-DD.pdf in parent that matches this folder
    # Folder format is YYMMDD (e.g., 261222 = 2026-12-22)
    if len(fn) == 6 and fn.isdigit():
        yy, mm, dd = fn[:2], fn[2:4], fn[4:]
        # Look for PDF with matching year/month/day in parent
        for pdf in parent.glob("Jagran-*.pdf"):
            m = re.search(r"(\d{4})-(\d{2})-(\d{2})", pdf.stem)
            # Match: PDF should be 20YY-MM-DD
            if m and m.group(1).endswith(yy) and m.group(2) == mm and m.group(3) == dd:
                return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    # Fallback: check folder itself for dated PDF
    for pdf in folder_path.glob("*.pdf"):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", pdf.stem)
        if m:
            return m.group(1)

    return ""


def rebuild_from_folder(
    folder: str,
    output_dir: str = None,
    cache_file: str = "geocode_cache.json",
    failed_locations_file: str = "failed_locations.json",
):
    """Rebuild location file from folder, creating date-specific output file."""
    folder_path = Path(folder)
    article_files = sorted(folder_path.glob("articles_*.json"))
    if not article_files:
        print(f"[!] No articles_*.json found in {folder}")
        return

    folder_date = infer_date_from_folder(folder_path)
    if folder_date:
        print(f"[+] Inferred date for {folder_path.name}: {folder_date}")
    else:
        print(f"[!] Could not infer date from {folder_path.name}, skipping")
        return

    print(f"[+] Rebuilding from {len(article_files)} file(s) in {folder}...")
    all_articles = []
    for f in article_files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            arts = data.get("articles", []) if isinstance(data, dict) else data
            # Stamp publication_date if missing and we have a folder date
            for art in arts:
                if not art.get("publication_date") and folder_date:
                    art["publication_date"] = folder_date
            all_articles.extend(arts)
            print(f"    {f.name}: {len(arts)} articles")
        except Exception as e:
            print(f"    [!] Skipping {f.name}: {e}")
    print(f"[+] Total: {len(all_articles)} articles")

    # Create date-specific output filename
    if output_dir is None:
        output_dir = folder_path.parent
    else:
        output_dir = Path(output_dir)

    output_json = output_dir / f"locations_{folder_date}.json"

    tmp = folder_path / "_merged_articles.json"
    tmp.write_text(
        json.dumps({"articles": all_articles}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    out = Path(output_json)
    if out.exists():
        out.unlink()
    build_locations_json(
        str(tmp),
        str(output_json),
        cache_file=cache_file,
        rebuild=False,
        failed_locations_file=failed_locations_file,
    )
    tmp.unlink()

    print(f"[+] Created: {output_json}")
    return str(output_json)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("input_json", nargs="?", default="output.json")
    ap.add_argument("output_json", nargs="?", default=None)
    ap.add_argument(
        "--rebuild-folder",
        metavar="FOLDER",
        help="Rebuild from all articles_*.json in FOLDER",
    )
    ap.add_argument(
        "--output-dir", default=None, help="Output directory for date-specific files"
    )
    ap.add_argument("--cache", default="geocode_cache.json")
    ap.add_argument(
        "--failed-file",
        default="failed_locations.json",
        help="File to store failed geocoding attempts",
    )
    args = ap.parse_args()
    if args.rebuild_folder:
        rebuild_from_folder(
            args.rebuild_folder,
            output_dir=args.output_dir,
            cache_file=args.cache,
            failed_locations_file=args.failed_file,
        )
    else:
        output = args.output_json or "locations_for_map.json"
        build_locations_json(
            args.input_json,
            output,
            cache_file=args.cache,
            failed_locations_file=args.failed_file,
        )
