import json
import time
from collections import defaultdict
from pathlib import Path
import folium
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut

# ==========================================
# 1. EXTRACT & COUNT LOCATIONS FROM JSON
# ==========================================


def extract_and_count_locations(json_path: str) -> dict:
    raw = json.loads(Path(json_path).read_text(encoding="utf-8"))

    # Support either a single article dict or a wrapper {"articles": [...]}
    if "articles" in raw:
        articles = raw["articles"]
    elif isinstance(raw, list):
        articles = raw
    else:
        articles = [raw]

    location_stats = defaultdict(
        lambda: {
            "count": 0,
            "primary_count": 0,
            "related_count": 0,
            "query": "",
            "events": [],
        }
    )

    for art in articles:
        art_id = art.get("article_id", "N/A")
        headline = art.get("summary", {}).get("headline_translated", "No Headline")
        crime_type = art.get("classification", {}).get(
            "primary_crime_category", "General"
        )
        locs = art.get("locations", {})

        # 1. Primary Incident Location
        primary = locs.get("primary_incident_location", {})
        p_city = primary.get("city") or primary.get("city_or_district")
        p_state = primary.get("state", "Uttar Pradesh")
        p_country = primary.get("country", "India")

        if p_city:
            key = f"{p_city.strip()}, {p_state.strip()}"
            location_stats[key]["count"] += 1
            location_stats[key]["primary_count"] += 1
            location_stats[key]["query"] = f"{p_city}, {p_state}, {p_country}"
            location_stats[key]["events"].append(
                f"<b>[PRIMARY - {art_id}]</b> {headline} <i>({crime_type})</i>"
            )

            # Optional: Also track specific local spots (e.g., Jaswantnagar, Civil Lines)
            for spot in primary.get("specific_areas", []):
                spot_key = f"{spot.strip()}, {p_city.strip()}"
                location_stats[spot_key]["count"] += 1
                location_stats[spot_key]["primary_count"] += 1
                location_stats[spot_key]["query"] = (
                    f"{spot}, {p_city}, {p_state}, {p_country}"
                )
                location_stats[spot_key]["events"].append(
                    f"<b>[SPOT - {art_id}]</b> {headline}"
                )

        # 2. Related Locations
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
                location_stats[key]["count"] += 1
                location_stats[key]["related_count"] += 1
                location_stats[key]["query"] = f"{key}, India"
                location_stats[key]["events"].append(
                    f"<b>[RELATED - {art_id}]</b> {context}"
                )

    return dict(location_stats)


# ==========================================
# 2. GEOCODE WITH LOCAL CACHE
# ==========================================


def geocode_locations(
    location_stats: dict, cache_file: str = "geocode_cache.json"
) -> dict:
    cache_path = Path(cache_file)
    cache = (
        json.loads(cache_path.read_text(encoding="utf-8"))
        if cache_path.exists()
        else {}
    )

    geolocator = Nominatim(user_agent="crime_tracker_mapper_v1")

    for loc_name, data in location_stats.items():
        if loc_name in cache:
            data["coords"] = cache[loc_name]
            continue

        print(f"[*] Geocoding: {data['query']}...")
        try:
            location = geolocator.geocode(data["query"], timeout=10)
            # Fallback to broader city/state if specific building/spot isn't in OpenStreetMap
            if not location and "," in loc_name:
                fallback_query = ", ".join(loc_name.split(",")[1:]).strip() + ", India"
                location = geolocator.geocode(fallback_query, timeout=10)

            if location:
                coords = [location.latitude, location.longitude]
                data["coords"] = coords
                cache[loc_name] = coords
                print(f"    -> Found: {coords}")
            else:
                data["coords"] = None
                print(f"    [!] Could not geocode: {loc_name}")

            time.sleep(1.1)  # Respect Nominatim 1 request/sec rate limit
        except GeocoderTimedOut:
            print(f"    [!] Timeout for {loc_name}")
            data["coords"] = None

    cache_path.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    return location_stats


# ==========================================
# 3. BUILD INTERACTIVE GOOGLE-STYLE MAP
# ==========================================


def generate_map(location_stats: dict, output_html: str = "crime_locations_map.html"):
    valid_locs = [
        {
            "name": k,
            "lat": v["coords"][0],
            "lon": v["coords"][1],
            "count": v["count"],
            "primary_count": v["primary_count"],
            "related_count": v["related_count"],
            "events": v["events"],
        }
        for k, v in location_stats.items()
        if v.get("coords")
    ]

    if not valid_locs:
        print("[!] No valid coordinates found to plot.")
        return

    avg_lat = sum(item["lat"] for item in valid_locs) / len(valid_locs)
    avg_lon = sum(item["lon"] for item in valid_locs) / len(valid_locs)

    # Construct full URLs cleanly so they are never truncated
    leaflet_css = "https://" + "https://unpkg.com"
    leaflet_js = "https://" + "https://unpkg.com"
    osm_tile = "https://" + "tile.openstreetmap.org/{z}/{x}/{y}.png"
    carto_tile = "https://" + "{s}about:sanitized{z}/{x}/{y}{r}.png"
    esri_tile = "https://" + "https://arcgisonline.com{z}/{y}/{x}"
    gmaps_base = "https://" + "https://google.com"

    html_template = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Crime Location Tracker Map</title>
    <link rel="stylesheet" href="{leaflet_css}" />
    <script src="{leaflet_js}"></script>
    <style>
        body, html {{ margin: 0; padding: 0; height: 100%; font-family: 'Segoe UI', Arial, sans-serif; }}
        #map {{ width: 100%; height: 100vh; background: #e5e3df; }}
        .count-pin {{
            border: 2px solid #ffffff;
            border-radius: 50%;
            color: #ffffff;
            font-weight: bold;
            font-size: 13px;
            display: flex;
            align-items: center;
            justify-content: center;
            box-shadow: 0 3px 8px rgba(0,0,0,0.4);
            cursor: pointer;
        }}
        .pin-primary {{ background-color: #d93025; }}
        .pin-related {{ background-color: #1a73e8; }}
        .legend {{
            position: absolute; bottom: 24px; left: 16px; z-index: 1000;
            background: white; padding: 10px 14px; border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.2); font-size: 13px;
        }}
        .dot {{ height: 12px; width: 12px; border-radius: 50%; display: inline-block; margin-right: 6px; }}
    </style>
</head>
<body>

<div id="map"></div>
<div class="legend">
    <div><span class="dot" style="background:#d93025;"></span><b>Primary Crime Scene</b></div>
    <div style="margin-top:4px;"><span class="dot" style="background:#1a73e8;"></span><b>Related Location</b></div>
</div>

<script>
    const locationsData = {json.dumps(valid_locs, ensure_ascii=False)};

    const map = L.map('map').setView([{avg_lat}, {avg_lon}], 7);

    const cartoStreets = L.tileLayer('{carto_tile}', {{
        attribution: '&copy; OpenStreetMap &copy; CARTO',
        subdomains: 'abcd',
        maxZoom: 19
    }}).addTo(map);

    const osmStandard = L.tileLayer('{osm_tile}', {{
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 19
    }});

    const esriSatellite = L.tileLayer('{esri_tile}', {{
        attribution: 'Tiles &copy; Esri',
        maxZoom: 19
    }});

    L.control.layers({{
        "Road Map (Clean)": cartoStreets,
        "OpenStreetMap": osmStandard,
        "Satellite Imagery": esriSatellite
    }}).addTo(map);

    locationsData.forEach(loc => {{
        const isPrimary = loc.primary_count > 0;
        const size = Math.min(28 + (loc.count * 4), 52);
        const cssClass = isPrimary ? 'pin-primary' : 'pin-related';
        const titleColor = isPrimary ? '#d93025' : '#1a73e8';

        const icon = L.divIcon({{
            className: '',
            iconSize: [size, size],
            iconAnchor: [size / 2, size / 2],
            html: `<div class="count-pin ${{cssClass}}" style="width:${{size}}px;height:${{size}}px;">${{loc.count}}</div>`
        }});

        const gmapsUrl = `{gmaps_base}${{loc.lat}},${{loc.lon}}/@${{loc.lat}},${{loc.lon}},17z`;
        const eventsList = loc.events.map(e => `<li style="margin-bottom:4px;">${{e}}</li>`).join('');

        const popupHtml = `
            <div style="width:270px; font-size:13px;">
                <h4 style="margin:0 0 6px 0; color:${{titleColor}};">${{loc.name}}</h4>
                <p style="margin:0 0 8px 0;">
                    <b>Total Occurrences:</b> ${{loc.count}} 
                    (Primary: ${{loc.primary_count}}, Related: ${{loc.related_count}})
                </p>
                <ul style="padding-left:16px; margin:0 0 8px 0; max-height:130px; overflow-y:auto;">
                    ${{eventsList}}
                </ul>
                <a href="${{gmapsUrl}}" target="_blank" style="color:#1a73e8; font-weight:bold; text-decoration:none;">
                    Open in Google Maps ↗
                </a>
            </div>
        `;

        L.marker([loc.lat, loc.lon], {{ icon: icon }})
            .bindTooltip(`${{loc.name}} (${{loc.count}})`)
            .bindPopup(popupHtml)
            .addTo(map);
    }});
</script>
</body>
</html>"""

    Path(output_html).write_text(html_template, encoding="utf-8")
    print(f"[+] Standalone JS Map saved to {output_html}")


if __name__ == "__main__":
    stats = extract_and_count_locations("output.json")
    geocoded_stats = geocode_locations(stats)
    generate_map(geocoded_stats, "crime_locations_map.html")
