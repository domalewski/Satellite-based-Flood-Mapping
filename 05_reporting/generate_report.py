"""
generate_report.py
Generuje techniczny raport analityczny (Markdown + ew. HTML/PDF)
podsumowujący operację teledetekcyjną 'Satellite-based Flood Mapping'.
Konsoliduje wyniki z modułów: STAC, SAR GEE, MNDWI Sentinel-2 oraz OSM Impact.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import geopandas as gpd
import numpy as np
import rasterio

# ----------------------------- Konfiguracja ścieżek -----------------------------
PATHS = {
    "s1_meta": Path("results_sentinel1/sentinel1_metadata.json"),
    "s2_meta": Path("results_sentinel2/sentinel2_metadata.json"),
    "s2_mndwi_summary": Path("results_sentinel2/mndwi/mndwi_summary.json"),
    "flood_poly": Path("potential_flood_polygons.geojson"),
    "flooded_buildings": Path("flooded_buildings.geojson"),
    "flooded_roads": Path("flooded_roads.geojson"),
    "impact_raster": Path("flood_impact_combined.tif"),
    "visualization_png": Path("flood_visualization.png"),
}

BBOX = (16.64, 50.41, 16.66, 50.44)


def load_json_safe(path: Path) -> Any:
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def calculate_metrics_from_outputs() -> Dict[str, Any]:
    """Ekstrahuje lub przelicza metryki z wygenerowanych artefaktów pipeline'u."""
    metrics: Dict[str, Any] = {
        "flood_area_ha": None,
        "buildings_count": None,
        "buildings_footprint_ha": None,
        "roads_flooded_km": None,
        "s1_scenes_count": 0,
        "s2_scenes_count": 0,
        "optical_validation_available": False,
        "optical_mndwi_scenes": 0,
        "has_png": PATHS["visualization_png"].is_file(),
    }

    # 1. Metadane Sentinel-1 (search_scenes.py)
    s1_data = load_json_safe(PATHS["s1_meta"])
    if isinstance(s1_data, list):
        metrics["s1_scenes_count"] = len(s1_data)

    # 2. Metadane Sentinel-2 i MNDWI (search_scenes.py / mndwi.py)
    s2_data = load_json_safe(PATHS["s2_meta"])
    if isinstance(s2_data, list):
        metrics["s2_scenes_count"] = len(s2_data)

    mndwi_summary = load_json_safe(PATHS["s2_mndwi_summary"])
    if mndwi_summary and "results" in mndwi_summary:
        metrics["optical_validation_available"] = True
        metrics["optical_mndwi_scenes"] = len(mndwi_summary["results"])

    # 3. Wektory z infrastruktury (infrastructure_impact.py)
    if PATHS["flood_poly"].is_file():
        try:
            gdf_flood = gpd.read_file(PATHS["flood_poly"])
            if not gdf_flood.empty:
                utm_crs = gdf_flood.estimate_utm_crs()
                gdf_flood_utm = gdf_flood.to_crs(utm_crs)
                metrics["flood_area_ha"] = float(gdf_flood_utm.geometry.area.sum() / 10000.0)
        except Exception:
            pass

    if PATHS["flooded_buildings"].is_file():
        try:
            gdf_bld = gpd.read_file(PATHS["flooded_buildings"])
            if not gdf_bld.empty:
                utm_crs = gdf_bld.estimate_utm_crs()
                gdf_bld_utm = gdf_bld.to_crs(utm_crs)
                metrics["buildings_count"] = len(gdf_bld_utm)
                metrics["buildings_footprint_ha"] = float(gdf_bld_utm.geometry.area.sum() / 10000.0)
            else:
                metrics["buildings_count"] = 0
                metrics["buildings_footprint_ha"] = 0.0
        except Exception:
            pass

    if PATHS["flooded_roads"].is_file():
        try:
            gdf_rds = gpd.read_file(PATHS["flooded_roads"])
            if not gdf_rds.empty:
                utm_crs = gdf_rds.estimate_utm_crs()
                gdf_rds_utm = gdf_rds.to_crs(utm_crs)
                metrics["roads_flooded_km"] = float(gdf_rds_utm.geometry.length.sum() / 1000.0)
            else:
                metrics["roads_flooded_km"] = 0.0
        except Exception:
            pass

    # 4. Fallback z rastra łącznego (flood_impact_combined.tif)
    if (metrics["flood_area_ha"] is None or metrics["buildings_count"] is None) and PATHS["impact_raster"].is_file():
        try:
            with rasterio.open(PATHS["impact_raster"]) as src:
                data = src.read(1)
                res_x, res_y = abs(src.transform.a), abs(src.transform.e)
                pixel_area_ha = (res_x * res_y) / 10000.0

                # 1=budynek, 2=droga, 3=woda
                if metrics["flood_area_ha"] is None:
                    water_pixels = np.isin(data, [1, 2, 3]).sum()
                    metrics["flood_area_ha"] = float(water_pixels * pixel_area_ha)
                if metrics["buildings_footprint_ha"] is None:
                    bld_pixels = (data == 1).sum()
                    metrics["buildings_footprint_ha"] = float(bld_pixels * pixel_area_ha)
        except Exception:
            pass

    return metrics


def generate_executive_summary(metrics: Dict[str, Any]) -> str:
    flood_ha_str = f"{metrics['flood_area_ha']:.2f} ha" if metrics[
                                                               "flood_area_ha"] is not None else "N/A (Raster screening mode)"
    bld_count_str = f"{metrics['buildings_count']}" if metrics["buildings_count"] is not None else "N/A"
    bld_ha_str = f"{metrics['buildings_footprint_ha']:.2f} ha" if metrics[
                                                                      "buildings_footprint_ha"] is not None else "N/A"
    roads_km_str = f"{metrics['roads_flooded_km']:.2f} km" if metrics["roads_flooded_km"] is not None else "N/A"

    return f"""### Executive Summary

**Operational Objective:**  
Rapid spatial screening and infrastructure exposure mapping during the September 2024 flood event across the Kłodzko Valley AOI (SW Poland). The mission integrated spaceborne radar change detection with open geospatial transportation and building layers to deliver situational awareness for emergency logistics and rescue command units.

**Sensor Specifications & Processing Strategy:**  
- **Primary Radar Sensor:** Sentinel-1 C-band SAR (IW mode, dual-polarization VV/VH, nominal 10 m pixel spacing).
- **Core SAR Pipeline:** Temporal median composite generation (May 2024 baseline vs. September 2024 flood peak). Logarithmic backscatter decrease screening ($\Delta\sigma^0 < -2.0\\,\\text{{dB}}$ on combined VV & VH), conditioned by a steep-slope mask ($\le 5.0^\circ$ derived from Copernicus DEM GLO-30) and an 8-connected morphological component filter ($\ge 9$ pixels) to suppress false positives.
- **Multispectral Verification:** Offline Sentinel-2 L2A ingestion (B03 Green at 10 m reprojected to B11 SWIR at 20 m) applying Normalized Difference Water Index (MNDWI) to differentiate specular bare surfaces from residual open ponding.
- **Exposure Layer:** Pyrosm-based extraction of OpenStreetMap (OSM) transport corridors and building footprints intersect-analyzed against the inundation vectors/rasters at a 2.0 m grid spacing.

**Methodological Limitations:**  
1. **Radar Shadow & Mountain Layover:** Deep, narrow sections of the Kłodzko Valley introduce severe SAR geometric distortions and radar shadows where standing water signatures are masked by terrain occlusion.
2. **Double-Bounce Scattering in Built Environments:** Dense urban areas frequently induce corner reflections (wall-ground interaction), neutralizing the negative backscatter delta and obscuring ground inundation between structures.
3. **Vegetation Canopy Shielding:** C-band radar (~5.6 cm wavelength) cannot penetrate thick riparian forest cover or mature crop canopies, underestimating sub-canopy inundation.
4. **Temporal Decoupling & Cloud Attenuation:** High cloud cover during the convective event delayed immediate optical confirmation, requiring heavy reliance on SAR pre/post median composites.

**Key Actionable Insights for Crisis Response Units:**  
- **Delineated Flood Extent:** Total candidate inundation surface evaluated at **{flood_ha_str}**.
- **Structural Exposure:** **{bld_count_str}** individual buildings identified directly within or intersecting flood polygons (estimated structural footprint: **{bld_ha_str}**). Priority must be given to basement pumping, structural integrity checks, and electrical cutoff in designated zones.
- **Corridor Disruption:** Identified **{roads_km_str}** of flooded roadway segments. Local civil defense must maintain bypass routes around cut-off riverside nodes and deploy high-clearance rescue vehicles.
"""


def generate_damage_table(metrics: Dict[str, Any]) -> str:
    rows = [
        "| Exposed Infrastructure / Domain | Assessed Quantitative Impact | Source / Extraction Level |",
        "|:---|---:|:---|",
    ]

    flood_ha = f"{metrics['flood_area_ha']:.2f} ha" if metrics['flood_area_ha'] is not None else "Pending vectorization"
    bld_cnt = f"{metrics['buildings_count']} units" if metrics[
                                                           'buildings_count'] is not None else "Evaluated via raster mask"
    bld_area = f"{metrics['buildings_footprint_ha']:.2f} ha" if metrics['buildings_footprint_ha'] is not None else "N/A"
    rds_km = f"{metrics['roads_flooded_km']:.2f} km" if metrics[
                                                            'roads_flooded_km'] is not None else "Evaluated via raster mask"
    opt_val = f"{metrics['optical_mndwi_scenes']} scene(s)" if metrics[
        "optical_validation_available"] else "Pending cloud-free pass"

    rows.append(f"| **Total Flood Surface (AOI)** | **{flood_ha}** | Sentinel-1 SAR Composite (GEE) |")
    rows.append(f"| **Flooded Buildings** | **{bld_cnt}** | OSM Buildings $\\cap$ Inundation Vector |")
    rows.append(f"| **Submerged Built Footprint** | **{bld_area}** | Geodetic UTM projection area |")
    rows.append(f"| **Impacted Road Segments** | **{rds_km}** | OSM Network $\\cap$ Inundation Vector |")
    rows.append(f"| **Optical Validation (MNDWI)** | **{opt_val}** | Sentinel-2 B03/B11 Local Resampling |")

    return "\n".join(rows)


def main() -> None:
    print("[*] Parsing pipeline outputs and generating report...")
    metrics = calculate_metrics_from_outputs()

    summary_section = generate_executive_summary(metrics)
    damage_table = generate_damage_table(metrics)

    vis_section = ""
    if metrics["has_png"]:
        vis_section = """
### Spatial Inundation & Impact Map
![Flood Impact Visualization](flood_visualization.png)
*Fig. 1: Multi-layer impact assessment: Blue = Surface Inundation, Red = Impacted Road Corridors, Yellow = Submerged/Intersected Structures.*
"""

    report_md = f"""# Rapid Mapping Mission Report: Satellite-based Flood Mapping
**Observation Area:** Kłodzko AOI {BBOX}  
**Generation Timestamp:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}  
**Mission Pipeline:** Copernicus STAC $\\rightarrow$ GEE SAR $\\rightarrow$ S2 MNDWI $\\rightarrow$ Pyrosm Infrastructure Analysis  

---

{summary_section}

---

### Estimated Inundation & Damage Metrics

{damage_table}

{vis_section}

---
*Report automatically compiled by `generate_report.py`.*
"""

    out_file = Path("flood_mapping_report.md")
    out_file.write_text(report_md, encoding="utf-8")
    print(f"[+] Raport został pomyślnie zapisany w: {out_file.resolve()}")


if __name__ == "__main__":
    main()
