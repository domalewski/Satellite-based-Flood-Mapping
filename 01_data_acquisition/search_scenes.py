"""Search Sentinel-1 GRD and Sentinel-2 L2A items in the CDSE STAC catalogue.

Examples:
    python search_scenes.py --sensor both
    python search_scenes.py --sensor sentinel2 --download --top 2

Install:
    pip install pandas pystac-client urllib3 requests shapely pyproj rasterio boto3

For s3://eodata assets, create S3 credentials in your CDSE account and save them
in a standard s3cmd .s3cfg file. The script checks CDSE_S3_CONFIG, ./.s3cfg,
and ~/.s3cfg, in that order.
"""

from __future__ import annotations

import argparse
import configparser
import os
import math
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pandas as pd
import requests
from pystac_client import Client
from pystac_client.stac_api_io import StacApiIO
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry



# ==================
# 1. User Setting
# ==================

# (min_lon, min_lat, max_lon, max_lat)
BBOX = (16.64, 50.41, 16.66, 50.44) # <- fragment of south Poland

BEFORE_START = "2024-05-01"
BEFORE_END = "2024-05-31"

DURING_START = "2024-09-13"
DURING_END = "2024-09-22"

STAC_URL = "https://stac.dataspace.copernicus.eu/v1"
S1_COLLECTION = "sentinel-1-grd"
S2_COLLECTION = "sentinel-2-l2a"
MAX_ITEMS = 100
PAGE_LIMIT = 50
S2_MAX_CLOUD_PERCENT = 80.0
DEFAULT_TOP = 2
S1_OUTPUT_DIR = Path("results_sentinel1")
S2_OUTPUT_DIR = Path("results_sentinel2")
S2_DOWNLOAD_DIR = S2_OUTPUT_DIR / "bands"
S2_ASSET_KEYS = {"B03": "B03_10m", "B11": "B11_20m"}
DOWNLOAD_CHUNK_SIZE = 1024 * 1024

# ====================================
# 2. Network config (retry & timeout)
# ====================================

STAC_RETRY = Retry(
    total=6,
    connect=6,
    read=4,
    status=5,
    backoff_factor=1,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset({"GET", "POST"}),
    respect_retry_after_header=True,
    raise_on_status=False,
)
STAC_IO = StacApiIO(max_retries=STAC_RETRY, timeout=120)


def build_download_session() -> requests.Session:
    retry = Retry(
        total=4,
        connect=4,
        read=3,
        status=4,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET", "HEAD"}),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry, pool_connections=4, pool_maxsize=4)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "satellite-scene-search/1.0"})
    return session


DOWNLOAD_SESSION = build_download_session()


def period_ranges() -> list[tuple[str, str, str]]:
    return [
        ("before", BEFORE_START, BEFORE_END),
        ("during", DURING_START, DURING_END),
    ]


def stac_datetime_interval(start: str, end: str) -> str:
    """Return a UTC interval with an exclusive midnight after the end date."""
    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    if end_date < start_date:
        raise ValueError(f"End date {end} precedes start date {start}.")
    end_exclusive = end_date + timedelta(days=1)
    return f"{start_date.isoformat()}T00:00:00Z/{end_exclusive.isoformat()}T00:00:00Z"


def make_catalog() -> Client:
    return Client.open(STAC_URL, stac_io=STAC_IO)


def coverage_fraction(item: Any) -> float | None:
    """Estimate AOI coverage fraction using an equal-area projection (EPSG:3035)."""
    if not item.geometry:
        return None
    try:
        from pyproj import Transformer
        from shapely.geometry import box, shape
        from shapely.ops import transform

        aoi = box(*BBOX)
        footprint = shape(item.geometry)
        if not footprint.is_valid:
            footprint = footprint.buffer(0)
        if footprint.is_empty or not footprint.is_valid:
            return None
        transformer = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)
        aoi_projected = transform(transformer.transform, aoi)
        footprint_projected = transform(transformer.transform, footprint)
        if aoi_projected.area <= 0:
            return None
        fraction = footprint_projected.intersection(aoi_projected).area / aoi_projected.area
        return float(min(1.0, max(0.0, fraction)))
    except ImportError:
        return None
    except Exception:
        return None


def search_items(
    catalog: Client,
    collection: str,
    start: str,
    end: str,
    query: dict[str, Any] | None = None,
) -> list[Any]:
    search = catalog.search(
        collections=[collection],
        bbox=list(BBOX),
        datetime=stac_datetime_interval(start, end),
        query=query,
        limit=PAGE_LIMIT,
        max_items=MAX_ITEMS,
    )
    return list(search.items())


def save_records(records: list[dict[str, Any]], output_dir: Path, stem: str) -> pd.DataFrame:
    output_dir.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(records)
    if df.empty:
        print(f"Brak wyników: {stem}")
        return df

    # JSON preserves nested geometry and bbox more naturally than CSV.
    csv_path = output_dir / f"{stem}.csv"
    json_path = output_dir / f"{stem}.json"
    df.to_csv(csv_path, index=False, encoding="utf-8")
    df.to_json(json_path, orient="records", indent=2, force_ascii=False, date_format="iso")
    print(f"Zapisano:\n - {csv_path}\n - {json_path}")
    return df

# ===========================
# 3. Searching for scenes
# ===========================

# -------------------------------- Sentinel-1 ---------------------------------
def parsed_id_sentinel1(scene_id: str) -> dict[str, Any]:
    """Best-effort fallback parser for standard Sentinel-1 product identifiers."""
    pieces = scene_id.split("_")
    result: dict[str, Any] = {}
    if len(pieces) >= 4:
        polarization_code = pieces[3]
        if "DV" in polarization_code:
            result["polarization"] = "VV,VH"
        elif "DH" in polarization_code:
            result["polarization"] = "HH,HV"
        elif "SV" in polarization_code:
            result["polarization"] = "VV"
        elif "SH" in polarization_code:
            result["polarization"] = "HH"
    # Standard product IDs include a six-digit absolute orbit field.
    for piece in pieces:
        if re.fullmatch(r"\d{6}", piece):
            result["absolute_orbit"] = int(piece)
            break
    return result


def first_present(props: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        value = props.get(key)
        if value is not None and value != "":
            return value
    return None


def sentinel1_item_record(item: Any, period: str) -> dict[str, Any]:
    props = item.properties
    parsed = parsed_id_sentinel1(item.id)
    polarization = first_present(props, ("sar:polarizations", "polarization", "polarisation"))
    if isinstance(polarization, (list, tuple)):
        polarization = ",".join(str(v) for v in polarization)
    if polarization is None:
        polarization = parsed.get("polarization")

    return {
        "period": period,
        "id": item.id,
        "collection": item.collection_id or S1_COLLECTION,
        "date_of_observation": item.datetime.isoformat() if item.datetime else None,
        "platform": first_present(props, ("platform", "constellation")),
        "instrument_mode": first_present(props, ("sar:instrument_mode", "instrumentMode", "operationalMode")),
        "product_type": first_present(props, ("s1:product_type", "productType")),
        "polarization": polarization,
        "orbit_state": first_present(props, ("sat:orbit_state", "orbit_state", "orbitDirection")),
        "relative_orbit": first_present(props, ("sat:relative_orbit", "relativeOrbitNumber")),
        "absolute_orbit": first_present(props, ("sat:absolute_orbit", "orbitNumber")) or parsed.get("absolute_orbit"),
        "incidence_angle": props.get("view:incidence_angle"),
        "bbox": item.bbox,
        "geometry": item.geometry,
        "selection_criteria": "collection=sentinel-1-grd; sar:instrument_mode=IW; bbox/time",
        **{
            f"asset_{key}_{suffix}": value
            for key, asset in item.assets.items()
            for suffix, value in (("href", asset.href), ("type", asset.media_type))
        },
    }


def run_sentinel1(catalog: Client) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for period, start, end in period_ranges():
        print(f"S1: wyszukiwanie {period}: {start} – {end}")
        items = search_items(catalog, S1_COLLECTION, start, end, {"sar:instrument_mode": {"eq": "IW"}})
        print(f"S1 {period}: znaleziono {len(items)} scen (limit wyszukiwania: {MAX_ITEMS})")
        records.extend(sentinel1_item_record(item, period) for item in items)
    return save_records(records, S1_OUTPUT_DIR, "sentinel1_metadata")


# -------------------------------- Sentinel-2 ---------------------------------
def cloud_cover(item: Any) -> float | None:
    value = item.properties.get("eo:cloud_cover")
    try:
        result = float(value) if value is not None else None
        if result is None or not math.isfinite(result) or not 0 <= result <= 100:
            return None
        return result
    except (TypeError, ValueError):
        return None


def item_has_required_bands(item: Any) -> bool:
    return all(key in item.assets and item.assets[key].href for key in S2_ASSET_KEYS.values())


def sentinel2_item_record(item: Any, period: str) -> dict[str, Any]:
    props = item.properties
    b03 = item.assets.get(S2_ASSET_KEYS["B03"])
    b11 = item.assets.get(S2_ASSET_KEYS["B11"])
    return {
        "period": period,
        "id": item.id,
        "collection": item.collection_id or S2_COLLECTION,
        "platform": first_present(props, ("platform", "constellation")),
        "date_of_observation": item.datetime.isoformat() if item.datetime else None,
        "cloud_cover_scene_percent": cloud_cover(item),
        "aoi_coverage_fraction": coverage_fraction(item),
        "processing_level": first_present(props, ("processing:level", "s2:processing_level", "productType")),
        "selected_bands": "B03,B11",
        "B03_asset_key": S2_ASSET_KEYS["B03"] if b03 else None,
        "B03_asset_href": b03.href if b03 else None,
        "B11_asset_key": S2_ASSET_KEYS["B11"] if b11 else None,
        "B11_asset_href": b11.href if b11 else None,
        "bbox": item.bbox,
        "geometry": item.geometry,
        "selection_criteria": f"collection={S2_COLLECTION}; bbox/time; scene_cloud<={S2_MAX_CLOUD_PERCENT}; B03+B11",
        "cloud_cover_note": "Zachmurzenie dotyczy całej sceny, a nie tylko AOI.",
    }


def read_s3_config() -> tuple[str, str, str]:
    """Read CDSE S3 credentials from a standard s3cmd .s3cfg file.

    Search order: CDSE_S3_CONFIG environment variable, ./.s3cfg, ~/.s3cfg.
    Returns (access_key, secret_key, endpoint_url).
    """
    configured_path = os.environ.get("CDSE_S3_CONFIG")
    candidates = [Path(configured_path).expanduser()] if configured_path else []
    candidates.extend([Path.cwd() / ".s3cfg", Path.home() / ".s3cfg"])

    config_path = next((path for path in candidates if path.is_file()), None)
    if config_path is None:
        raise RuntimeError(
            "Nie znaleziono pliku .s3cfg. Umieść go w katalogu projektu lub w katalogu domowym, "
            "albo ustaw CDSE_S3_CONFIG na pełną ścieżkę do pliku. "
            "Plik powinien zawierać access_key, secret_key i host_base."
        )

    parser = configparser.ConfigParser()
    try:
        with config_path.open("r", encoding="utf-8") as config_file:
            parser.read_file(config_file)
    except (OSError, configparser.Error) as exc:
        raise RuntimeError(f"Nie można odczytać konfiguracji S3 {config_path}: {exc}") from exc

    section = parser["default"] if parser.has_section("default") else parser.defaults()
    access_key = section.get("access_key", "").strip()
    secret_key = section.get("secret_key", "").strip()
    host_base = section.get("host_base", "eodata.dataspace.copernicus.eu").strip()
    if not access_key or not secret_key:
        raise RuntimeError(f"Plik {config_path} nie zawiera access_key i/lub secret_key w sekcji [default].")
    endpoint_url = host_base if host_base.startswith("http://") or host_base.startswith("https://") else f"https://{host_base}"
    return access_key, secret_key, endpoint_url.rstrip("/")


def download_s3_asset(href: str, temp_path: Path) -> None:
    """Stream one CDSE S3 object to disk using credentials from .s3cfg."""
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise RuntimeError("Dla zasobów s3:// zainstaluj boto3: pip install boto3") from exc

    access_key, secret_key, endpoint_url = read_s3_config()

    parsed = urlsplit(href)
    bucket = parsed.netloc
    key = parsed.path.lstrip("/")
    if not bucket or not key:
        raise ValueError(f"Nieprawidłowy adres S3: {href}")

    client = boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="default",
        config=Config(retries={"max_attempts": 5, "mode": "standard"}),
    )
    response = client.get_object(Bucket=bucket, Key=key)
    with response["Body"] as body, temp_path.open("wb") as output_file:
        while True:
            chunk = body.read(DOWNLOAD_CHUNK_SIZE)
            if not chunk:
                break
            output_file.write(chunk)


def download_asset_to_file(asset: Any, item_id: str, band: str, temp_path: Path) -> None:
    href = str(asset.href)
    scheme = urlsplit(href).scheme.lower()
    if scheme == "s3":
        download_s3_asset(href, temp_path)
        return
    if scheme not in {"http", "https"}:
        raise RuntimeError(
            f"Nie można pobrać {band} produktu {item_id}: nieobsługiwany protokół "
            f"'{scheme or 'brak'}' w URI {href}. Obsługiwane są HTTP(S) i s3:// CDSE."
        )
    with DOWNLOAD_SESSION.get(href, stream=True, timeout=(30, 180)) as response:
        response.raise_for_status()
        content_type = response.headers.get("Content-Type", "").lower()
        if "text/html" in content_type:
            raise ValueError(f"Serwer zwrócił HTML zamiast pliku rastra dla {item_id}/{band}.")
        with temp_path.open("wb") as output_file:
            for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                if chunk:
                    output_file.write(chunk)


def validate_geotiff(path: Path) -> None:
    try:
        import rasterio
    except ImportError as exc:
        raise RuntimeError("Do walidacji pobranych rastrów zainstaluj rasterio: pip install rasterio") from exc
    with rasterio.open(path) as dataset:
        if dataset.width <= 0 or dataset.height <= 0 or dataset.count < 1:
            raise ValueError(f"Nieprawidłowe wymiary lub brak pasm w pliku {path}")
        if dataset.crs is None:
            raise ValueError(f"Brak CRS w pliku {path}")


def download_one_asset(item: Any, period: str, band: str) -> Path:
    asset = item.assets.get(S2_ASSET_KEYS[band])
    if asset is None or not asset.href:
        raise KeyError(f"Produkt {item.id}: brak zasobu {S2_ASSET_KEYS[band]!r} dla {band}.")
    S2_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "_", item.id)
    # Keep the real source extension (CDSE commonly provides JP2 for these bands).
    suffix = Path(urlsplit(str(asset.href)).path).suffix or ".bin"
    destination = S2_DOWNLOAD_DIR / f"{period}_{safe_id}_{band}{suffix}"
    if destination.is_file() and destination.stat().st_size > 0:
        try:
            validate_geotiff(destination)
            return destination
        except Exception:
            destination.unlink(missing_ok=True)

    temp_path = destination.with_name(destination.name + ".part")
    temp_path.unlink(missing_ok=True)
    try:
        download_asset_to_file(asset, item.id, band, temp_path)
        if not temp_path.is_file() or temp_path.stat().st_size == 0:
            raise ValueError(f"Pobrany plik {item.id}/{band} jest pusty.")
        validate_geotiff(temp_path)
        temp_path.replace(destination)
        return destination
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise


def download_s2_bands(item: Any, period: str) -> dict[str, str]:
    paths: dict[str, str] = {}
    for band in ("B03", "B11"):
        path = download_one_asset(item, period, band)
        paths[f"{band}_local_path"] = str(path)
    return paths


def run_sentinel2(catalog: Client, download: bool, top: int) -> pd.DataFrame:
    records: list[dict[str, Any]] = []
    for period, start, end in period_ranges():
        print(f"S2: wyszukiwanie {period}: {start} – {end}")
        items = search_items(catalog, S2_COLLECTION, start, end)
        candidates: list[Any] = []
        for item in items:
            if not item_has_required_bands(item):
                print(f"S2 pominięto {item.id}: brak wymaganego zasobu B03/B11")
                continue
            clouds = cloud_cover(item)
            # Missing cloud metadata is retained but ranked after scenes with known cloud cover.
            if clouds is not None and clouds > S2_MAX_CLOUD_PERCENT:
                continue
            candidates.append(item)

        candidates.sort(key=lambda item: (
            cloud_cover(item) is None,
            cloud_cover(item) if cloud_cover(item) is not None else 101.0,
            -(coverage_fraction(item) if coverage_fraction(item) is not None else -1.0),
            item.id,
        ))
        print(f"S2 {period}: {len(candidates)} kandydatów po filtrach; pobieranie: {min(top, len(candidates)) if download else 0}")
        chosen = candidates[:top] if download else candidates
        for item in chosen:
            record = sentinel2_item_record(item, period)
            if download:
                try:
                    record.update(download_s2_bands(item, period))
                    record["download_status"] = "success"
                except Exception as exc:
                    record["download_status"] = "failed"
                    record["download_error"] = f"{type(exc).__name__}: {exc}"
                    print(f"Błąd pobierania {item.id}: {exc}", file=sys.stderr)
            records.append(record)
    return save_records(records, S2_OUTPUT_DIR, "sentinel2_metadata")


# =====================
# 4. Execute & save
# ==================

def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("wartość musi być liczbą całkowitą") from exc
    if number < 1:
        raise argparse.ArgumentTypeError("wartość musi być większa od zera")
    return number


def main() -> int:
    parser = argparse.ArgumentParser(description="Wyszukuje sceny Sentinel-1/2 w katalogu CDSE STAC.")
    parser.add_argument("--sensor", choices=("sentinel1", "sentinel2", "both"), default="both")
    parser.add_argument("--download", action="store_true", help="Pobierz B03/B11 dla najlepszych kandydatów Sentinel-2 (HTTP(S) lub CDSE S3).")
    parser.add_argument("--top", type=positive_int, default=DEFAULT_TOP, help="Liczba produktów S2 do pobrania na okres.")
    args = parser.parse_args()

    # Validate configured dates before opening network connections.
    for _, start, end in period_ranges():
        stac_datetime_interval(start, end)
    if args.download and args.sensor == "sentinel1":
        parser.error("--download dotyczy pasm Sentinel-2; użyj --sensor sentinel2 lub both.")

    print(f"Łączenie z STAC: {STAC_URL}")
    if args.download:
        configured_path = os.environ.get("CDSE_S3_CONFIG")
        config_candidates = [Path(configured_path).expanduser()] if configured_path else []
        config_candidates.extend([Path.cwd() / ".s3cfg", Path.home() / ".s3cfg"])
        if not any(path.is_file() for path in config_candidates):
            print("Uwaga: nie znaleziono .s3cfg. Pobieranie zasobów s3:// wymaga pliku konfiguracji CDSE.\n")
    try:
        catalog = make_catalog()
        print("Połączono z katalogiem STAC.")
    except Exception as exc:
        print(f"Nie udało się połączyć z STAC: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    try:
        if args.sensor in ("sentinel1", "both"):
            df1 = run_sentinel1(catalog)
            if not df1.empty:
                columns = [c for c in ("period", "date_of_observation", "relative_orbit", "orbit_state", "polarization", "id") if c in df1.columns]
                print("\nSentinel-1 — podsumowanie")
                print(df1[columns].to_string(index=False))
        if args.sensor in ("sentinel2", "both"):
            df2 = run_sentinel2(catalog, download=args.download, top=args.top)
            if not df2.empty:
                columns = [c for c in ("period", "date_of_observation", "cloud_cover_scene_percent", "aoi_coverage_fraction", "id", "download_status", "B03_local_path", "B11_local_path") if c in df2.columns]
                print("\nSentinel-2 — podsumowanie")
                print(df2[columns].to_string(index=False))
    except Exception as exc:
        print(f"BŁĄD: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        DOWNLOAD_SESSION.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
