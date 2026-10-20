#!/usr/bin/env python3
"""Obliczanie MNDWI dla pobranych pasm Sentinel-2 L2A w projekcie satellite.

Domyślne wejście: results_sentinel2/bands/
Domyślne metadane: results_sentinel2/sentinel2_metadata.csv/json
Domyślne wyniki: results_sentinel2/mndwi/
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject

LOG = logging.getLogger("mndwi")
NODATA_FLOAT = -9999.0
NODATA_MASK = 255
BAND_RE = re.compile(r"^(before|during)_(.+)_B(03|11)(?:\.[^.]+)?$", re.IGNORECASE)


def safe_stem(path: Path) -> str:
    return path.name.rsplit(".", 1)[0]


def load_metadata(path: Path | None) -> dict[tuple[str, str], dict[str, Any]]:
    """Index metadata by (period, item id). CSV and JSON from search_scenes.py supported."""
    if not path or not path.is_file():
        return {}
    try:
        if path.suffix.lower() == ".csv":
            with path.open("r", encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        else:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                rows = data.get("records", data.get("items", data.get("features", [])))
                if isinstance(rows, dict):
                    rows = list(rows.values())
            else:
                rows = data
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            period = str(row.get("period", "")).strip().lower()
            item_id = str(row.get("id", row.get("scene_id", ""))).strip()
            if period in ("before", "during") and item_id:
                result[(period, item_id)] = row
        return result
    except Exception as exc:
        LOG.warning("Nie udało się odczytać metadanych %s: %s", path, exc)
        return {}


def find_metadata_file(root: Path, explicit: Path | None) -> Path | None:
    if explicit:
        return explicit
    for p in (root / "sentinel2_metadata.csv", root / "sentinel2_metadata.json",
              root.parent / "sentinel2_metadata.csv", root.parent / "sentinel2_metadata.json"):
        if p.is_file():
            return p
    return None


def parse_band_filename(path: Path) -> tuple[str, str, str] | None:
    # The existing downloader writes {period}_{sanitized_item_id}_{band}{original_extension}.
    m = BAND_RE.match(path.name)
    if not m:
        return None
    return m.group(1).lower(), m.group(2), "B" + m.group(3)


def collect_pairs(input_dir: Path) -> tuple[dict[tuple[str, str], dict[str, Path]], list[str]]:
    pairs: dict[tuple[str, str], dict[str, Path]] = {}
    problems: list[str] = []
    for p in sorted(input_dir.iterdir() if input_dir.exists() else []):
        if not p.is_file():
            continue
        parsed = parse_band_filename(p)
        if not parsed:
            if re.search(r"_B(?:03|11)(?:\.|$)", p.name, re.IGNORECASE):
                problems.append(f"Nie można bezpiecznie odczytać nazwy pasma: {p.name}")
            continue
        period, scene, band = parsed
        key = (period, scene)
        pairs.setdefault(key, {})
        if band in pairs[key]:
            problems.append(f"Duplikat pasma {band} dla {period}/{scene}: {pairs[key][band].name}, {p.name}")
        else:
            pairs[key][band] = p
    return pairs, problems


def read_reflectance(src: rasterio.io.DatasetReader, band_name: str,
                     scale_override: float | None, offset_override: float | None) -> tuple[np.ndarray, np.ndarray]:
    raw = src.read(1, masked=True)
    values = np.asarray(raw.data, dtype=np.float64)
    valid = ~np.ma.getmaskarray(raw) & np.isfinite(values)
    # Priority: explicit CLI override; raster scale/offset metadata; common Sentinel-2 DN convention.
    scales = src.scales or (1.0,)
    offsets = src.offsets or (0.0,)
    scale = scale_override if scale_override is not None else scales[0]
    offset = offset_override if offset_override is not None else offsets[0]
    # Most downloaded Sentinel-2 L2A JP2 assets store quantized reflectance DN.
    # If no explicit scale is encoded in the raster, use the common 1/10000 scale.
    if scale_override is None and (not scales or scales[0] == 1.0) and not src.tags().get("SCALE"):
        scale = 0.0001
        LOG.info("%s: brak skali w rasterze; przyjmuję standardowe DN/10000. Zweryfikuj z metadanymi produktu.", band_name)
    values = values * float(scale) + float(offset)
    valid &= np.isfinite(values)
    # Negative reflectance can occur with processing offsets; do not silently clip it.
    return values, valid


def aligned_b03_to_b11(green_src, swir_src, scale_override, offset_override):
    if green_src.crs is None or swir_src.crs is None:
        raise ValueError("Brak CRS w B03 lub B11.")
    green, gv = read_reflectance(green_src, "B03", scale_override, offset_override)
    swir, sv = read_reflectance(swir_src, "B11", scale_override, offset_override)
    # Use B11's native 20 m grid as target. Reproject B03, not just resize its NumPy array.
    shape = (swir_src.height, swir_src.width)
    green_aligned = np.full(shape, np.nan, dtype=np.float64)
    green_valid_src = np.where(gv, green, np.nan)
    reproject(
        source=green_valid_src, destination=green_aligned,
        src_transform=green_src.transform, src_crs=green_src.crs, src_nodata=np.nan,
        dst_transform=swir_src.transform, dst_crs=swir_src.crs, dst_nodata=np.nan,
        resampling=Resampling.average, init_dest_nodata=True,
    )
    # Reproject validity separately with nearest-neighbour to avoid treating nodata as signal.
    gv_aligned = np.zeros(shape, dtype=np.uint8)
    reproject(
        source=gv.astype(np.uint8), destination=gv_aligned,
        src_transform=green_src.transform, src_crs=green_src.crs, src_nodata=0,
        dst_transform=swir_src.transform, dst_crs=swir_src.crs, dst_nodata=0,
        resampling=Resampling.nearest, init_dest_nodata=True,
    )
    valid = (gv_aligned == 1) & sv & np.isfinite(green_aligned) & np.isfinite(swir)
    profile = swir_src.profile.copy()
    profile.update(width=swir_src.width, height=swir_src.height, transform=swir_src.transform, crs=swir_src.crs)
    return green_aligned, swir, valid, profile


def write_raster(path: Path, array: np.ndarray, profile: dict, dtype: str,
                 nodata: float | int, description: str, tags: dict[str, str], overwrite: bool):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not overwrite:
        raise FileExistsError(f"Wynik już istnieje (bez nadpisywania): {path}. Użyj --overwrite.")
    out_profile = profile.copy()
    out_profile.update(driver="GTiff", count=1, dtype=dtype, nodata=nodata,
                       compress="deflate", tiled=True, BIGTIFF="IF_SAFER")
    with rasterio.open(path, "w", **out_profile) as dst:
        dst.write(array.astype(dtype, copy=False), 1)
        dst.set_band_description(1, description)
        dst.update_tags(**tags)


def process_scene(period: str, scene: str, b03_path: Path, b11_path: Path,
                  out_dir: Path, threshold: float, scale: float | None,
                  offset: float | None, overwrite: bool, metadata: dict[str, Any]) -> dict[str, Any]:
    with rasterio.open(b03_path) as gsrc, rasterio.open(b11_path) as ssrc:
        green, swir, valid, profile = aligned_b03_to_b11(gsrc, ssrc, scale, offset)
        denominator = green + swir
        valid &= np.isfinite(denominator) & (np.abs(denominator) > 1e-12)
        mndwi = np.full(denominator.shape, NODATA_FLOAT, dtype=np.float32)
        np.divide(green - swir, denominator, out=mndwi, where=valid)
        valid &= np.isfinite(mndwi)
        mndwi[~valid] = NODATA_FLOAT
        water = valid & (mndwi > threshold)
        mask = np.full(mndwi.shape, NODATA_MASK, dtype=np.uint8)
        mask[valid] = 0
        mask[water] = 1

        date_value = metadata.get("date_of_observation") or metadata.get("datetime") or ""
        scene_slug = re.sub(r"[^A-Za-z0-9._-]+", "_", scene)
        stem = f"{period}_{scene_slug}"
        mndwi_path = out_dir / f"{stem}_MNDWI.tif"
        mask_path = out_dir / f"{stem}_water_mask.tif"
        common = {"scene_id": scene, "period": period, "observation_date": str(date_value),
                  "mndwi_threshold": str(threshold), "target_grid": "B11 native grid (~20 m)",
                  "B03_resampling": "average", "formula": "(B03 - B11) / (B03 + B11)",
                  "classification_note": "threshold is an initial value; validate locally",
                  "input_B03": str(b03_path), "input_B11": str(b11_path)}
        write_raster(mndwi_path, mndwi, profile, "float32", NODATA_FLOAT, "MNDWI", common, overwrite)
        write_raster(mask_path, mask, profile, "uint8", NODATA_MASK, "Potential water (1)", 
                     {**common, "mask_values": "0=no detected water, 1=potential water, 255=NoData"}, overwrite)
    return {"period": period, "scene_id": scene, "date": date_value, "threshold": threshold,
            "resolution_x": abs(profile["transform"].a), "resolution_y": abs(profile["transform"].e),
            "B03": str(b03_path), "B11": str(b11_path), "mndwi": str(mndwi_path),
            "water_mask": str(mask_path), "valid_pixels": int(valid.sum()),
            "potential_water_pixels": int(water.sum())}


def main() -> int:
    parser = argparse.ArgumentParser(description="Oblicza MNDWI z lokalnych pasm Sentinel-2 L2A B03/B11.")
    parser.add_argument("--input-dir", type=Path, default=Path("results_sentinel2/bands"))
    parser.add_argument("--output-dir", type=Path, default=Path("results_sentinel2/mndwi"))
    parser.add_argument("--metadata", type=Path, default=None, help="CSV/JSON z search_scenes.py; autodetekcja, jeśli pominięto.")
    parser.add_argument("--threshold", type=float, default=0.0, help="Próg początkowy MNDWI; domyślnie 0.")
    parser.add_argument("--scale", type=float, default=None, help="Wymuś wspólny mnożnik odbicia, np. 0.0001.")
    parser.add_argument("--offset", type=float, default=None, help="Wymuś wspólny offset odbicia, np. 0.")
    parser.add_argument("--overwrite", action="store_true", help="Zezwól na nadpisanie istniejących wyników.")
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO")
    args = parser.parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level), format="%(levelname)s: %(message)s")
    if not math.isfinite(args.threshold):
        parser.error("--threshold musi być skończoną liczbą.")
    if args.scale is not None and not math.isfinite(args.scale):
        parser.error("--scale musi być skończoną liczbą.")
    if args.offset is not None and not math.isfinite(args.offset):
        parser.error("--offset musi być skończoną liczbą.")
    if not args.input_dir.is_dir():
        LOG.error("Nie istnieje katalog wejściowy: %s", args.input_dir)
        return 2
    metadata_path = find_metadata_file(args.input_dir, args.metadata)
    meta = load_metadata(metadata_path)
    if metadata_path:
        LOG.info("Metadane: %s (%d rekordów)", metadata_path, len(meta))
    else:
        LOG.warning("Nie znaleziono CSV/JSON metadanych; identyfikator i okres pochodzą z nazwy pliku.")

    pairs, problems = collect_pairs(args.input_dir)
    for problem in problems:
        LOG.error("%s", problem)
    results = []
    skipped = 0
    for (period, scene), bands in sorted(pairs.items()):
        if "B03" not in bands or "B11" not in bands:
            LOG.warning("Pominięto %s/%s — brak pary B03+B11 (znaleziono: %s).",
                        period, scene, ", ".join(sorted(bands)) or "brak")
            skipped += 1
            continue
        # Downloader sanitizes item.id for filenames. Metadata id may contain chars replaced by underscores.
        row = meta.get((period, scene), {})
        try:
            result = process_scene(period, scene, bands["B03"], bands["B11"], args.output_dir,
                                   args.threshold, args.scale, args.offset, args.overwrite, row)
            results.append(result)
            LOG.info("Gotowe %s/%s: %s", period, scene, result["mndwi"])
        except Exception as exc:
            LOG.exception("Pominięto scenę %s/%s: %s", period, scene, exc)
            skipped += 1

    report_path = args.output_dir / "mndwi_summary.json"
    if results:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        if report_path.exists() and not args.overwrite:
            LOG.error("Raport już istnieje: %s. Użyj --overwrite albo zmień --output-dir.", report_path)
            return 2
        report = {"threshold": args.threshold, "note": "MNDWI > threshold oznacza potencjalną wodę, nie potwierdzenie powodzi.",
                  "processed_count": len(results), "skipped_count": skipped, "results": results}
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    LOG.info("Podsumowanie: przetworzono %d scen; pominięto/błędy %d.", len(results), skipped)
    if results:
        LOG.info("Raport: %s", report_path)
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
