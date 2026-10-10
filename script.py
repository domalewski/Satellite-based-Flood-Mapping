from pathlib import Path
import pandas as pd
import re
from pystac_client import Client
from pystac_client.stac_api_io import StacApiIO
from urllib3.util.retry import Retry


# ==================
# 1. User Setting
# ==================

# (min_lon, min_lat, max_lon, max_lat)
BBOX = (19.80, 50.00, 20.20, 50.30) # <- fragment of south Poland

BEFORE_START = "2024-05-01"
BEFORE_END = "2024-05-31"

DURING_START = "2024-06-01"
DURING_END = "2024-06-15"

COLLECTION = "sentinel-1-grd"
MAX_ITEMS = 100
PAGE_LIMIT = 50

OUTPUT_DIR = Path("results_sentinel1")
OUTPUT_DIR.mkdir(exist_ok=True)

# ====================================
# 2. Network config (retry & timeout)
# ====================================

retry = Retry(
    total = 6,
    backoff_factor = 1,
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods = {"GET", "POST"},
    raise_on_status = False,
    respect_retry_after_header = True,
    retry_after_max = 300,
)

stac_io = StacApiIO(max_retries=retry, timeout= 120)

STAC_URL = "https://stac.dataspace.copernicus.eu/v1"
catalog = Client.open(STAC_URL, stac_io = stac_io)

print(f"Connected to STAC: {STAC_URL}")
print(f"Collection: {COLLECTION}")

# ===========================
# 3. Searching for scenes
# ===========================

def search_scenes(name_period: str, date_start: str, date_end: str):
    """Searches for Sentinel - 1 GRD IW scenes for a specified area and dates."""
    print(f"\nStart searching: {name_period} ({date_start} - {date_end})")

    search = catalog.search(
        collections = [COLLECTION],
        bbox = BBOX,
        datetime = f"{date_start}/{date_end}",
        query = {
            "sar:instrument_mode": {"eq": "IW"}
        },
        limit = PAGE_LIMIT,
        max_items = MAX_ITEMS,
    )

    items = list(search.items())
    print(f"{name_period}: found {len(items)} scenes")
    return items

# =====================
# 4. Extract metadata
# ==================

def parsed_id_sentinel1(scene_id: str) -> dict:
    """Decodes basic metadata directly from the Sentinel-1 file name"""
    pieces = scene_id.split("-")
    data = {}
    if len(pieces) >= 5:
        polarisation_code = pieces[3]
        if "DV" in polarisation_code:
            data["polarisation"] = "VV,VH"
        elif "DH" in polarisation_code:
            data["polarisation"] = "HH,HV"
        elif "SV" in polarisation_code:
            data["polarisation"] = "VV"
        elif "SH" in polarisation_code:
            data["polarisation"] = "HH"
        for piece in pieces:
            if re.fullmatch(r"\d{6}", piece):
                data["absolute_orbit"] = int(piece)
                break

    return data

def item_to_dick(item, period: str) -> dict:
    """Converts a STAC Item to its dictionary representation."""
    props = item.properties
    parsed_id = parsed_id_sentinel1(item.id)

    polarization = (props.get("polarization")
        or props.get("polarisation")
        or props.get("sar:polarizations")
        or parsed_id.get("polarisation")
    )

    if isinstance(polarization, list):
        polarization = ",".join(polarization)

    relative_orbit = props.get("relativeOrbitNumber") or props.get(
        "sat:relative_orbit"
    )

    product_type = props.get("productType") or props.get("s1:product_type"),

    orbit_state = (
            props.get("orbitDirection")
            or props.get("orbit_state")
            or props.get("sat:orbit_state")
    )

    absolute_orbit = (
            props.get("orbitNumber")
            or props.get("sat:absolute_orbit")
            or parsed_id.get("absolute_orbit")
    )

    instrument_mode = (
            props.get("operationalMode")
            or props.get("instrumentMode")
            or props.get("sar:instrument_mode")
    )

    record = {
        "period": period,
        "id": item.id,
        "collection": (
            item.collection_id
            if item.collection_id is not None
            else COLLECTION
        ),
        "date_of_observation": item.datetime.isoformat()
        if item.datetime is not None
        else None,
        "platform": props.get("platform"),
        "instrument_mode": instrument_mode,
        "product_type": product_type,
        "polarization": polarization,
        "orbit_state": orbit_state,
        "relative_orbit": relative_orbit,
        "absolute_orbit": absolute_orbit,
        "incidence_angle": props.get("view:incidence_angle"),
        "bbox": item.bbox,
        "geometry": item.geometry,
    }

    for name_asset, assets in item.assets.items():
        record[f"asset_{name_asset}_href"] = assets.href
        record[f"asset_{name_asset}_type"] = assets.media_type

    return record

# ==================
# 5. Execute & save
# ==================

before_items = search_scenes("before", BEFORE_START, BEFORE_END)
during_items = search_scenes("during", DURING_START, DURING_END)


all_records = []

for item in before_items:
    all_records.append(
        item_to_dick(item, "before")
    )

for item in during_items:
    all_records.append(
        item_to_dick(item, "during")
    )


df = pd.DataFrame(all_records)

if df.empty:
    print("\nNo records found")
else:
    file_csv = OUTPUT_DIR / "sentinel1_metadata.csv"
    file_json = OUTPUT_DIR / "sentinel1_metadata.json"

    df.to_csv(file_csv, index=False, encoding="utf-8")
    df.to_json(file_json, orient="records", indent=2, force_ascii=False)

    print(f"\nMetadata written to:\n - {file_csv} - {file_json}")

# ===========
# 6. Summary
# ===========

summary_columns = [
    "period",
    "observation_date",
    "relative_orbit",
    "orbit_direction",
    "polarization",
    "id",
    ]

existing = [k for k in summary_columns if k in df.columns]
print("\n--- Summary of scenes found ---")
print(df[existing].to_string(index=False))
