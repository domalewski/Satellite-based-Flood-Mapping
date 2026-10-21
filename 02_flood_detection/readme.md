## Potential Flood Detection Using Sentinel-1 SAR

### Overview

`sentinel1_flood_improved.py` is a Python script that uses Google Earth Engine (GEE) to identify potential flood-affected areas by detecting changes in Sentinel-1 Synthetic Aperture Radar (SAR) backscatter.

The script compares a reference period before the flood with an event period, applies terrain and spatial filters, and exports raster datasets for further analysis. The workflow is designed to reduce unnecessary server-side processing by keeping vectorization and area calculations optional.

### Study Area and Observation Periods

- **Study area:** A small area of Kłodzko, Poland, defined by a bounding box.
- **Reference period:** May 1–11, 2024.
- **Event period:** September 12–23, 2024.
- **Satellite data:** Sentinel-1 GRD from the `COPERNICUS/S1_GRD` collection.
- **Orbit direction:** Descending.
- **Polarizations:** VV and VH.
- **Analysis scale:** 10 metres.

The script filters imagery by location, acquisition date, Interferometric Wide (IW) mode, orbit direction, and selected polarizations. An optional relative-orbit filter can further restrict the observations.

### Processing Workflow

1. **Scene selection** — Retrieves Sentinel-1 GRD imagery matching the study area, date ranges, and acquisition settings. The script reports the number of scenes and their acquisition dates for each period.

2. **Speckle reduction** — Applies a 3 × 3 spatial median filter to reduce radar speckle before creating temporal composites.

3. **Temporal compositing** — Generates median composites for the reference and event periods to reduce the influence of individual observations.

4. **Backscatter change detection** — Calculates the difference between the event and reference composites in decibels (dB):

   `change = event composite − reference composite`

   Negative values indicate a decrease in radar backscatter during the event period.

5. **Threshold classification** — Identifies candidate pixels where the backscatter decrease exceeds the configured threshold of −2 dB. When both VV and VH are selected, a pixel must meet the threshold in both polarizations.

6. **Terrain masking** — Uses the Copernicus DEM to estimate terrain slope and excludes pixels on slopes greater than 5 degrees.

7. **Spatial filtering** — Optionally removes small, isolated candidate areas. The default minimum connected-component size is 9 pixels, using eight-neighbour connectivity.

8. **Output generation** — Exports the binary candidate mask and change data. Reference and event composites are also exported to support subsequent analysis.

### Configuration

The main parameters can be adjusted at the beginning of the script:

| Parameter | Default value | Purpose |
|---|---|---|
| `CHANGE_THRESHOLD_DB` | `-2.0` | Minimum backscatter decrease required |
| `MAX_SLOPE_DEGREES` | `5.0` | Maximum terrain slope |
| `MIN_CONNECTED_PIXELS` | `9` | Minimum connected candidate-pixel count; `None` disables the filter |
| `SCALE_METERS` | `10` | Analysis and export scale |
| `ORBIT_PASS` | `DESCENDING` | Acquisition orbit direction |
| `RELATIVE_ORBIT` | `None` | Optional relative-orbit filter |

The detection parameters are configurable and should be treated as initial screening settings rather than universally valid flood-detection thresholds.

### Outputs

Exports are saved to the `GEE_flood_analysis` folder in Google Drive.

| Output | Description |
|---|---|
| `potential_flood_mask.tif` | Binary raster mask: `1` represents potential flood candidates and `0` represents other pixels |
| `sentinel1_change_db.tif` | Event-minus-reference backscatter difference for the selected polarizations |
| `sentinel1_reference_composite.tif` | Median Sentinel-1 composite for the reference period |
| `sentinel1_event_composite.tif` | Median Sentinel-1 composite for the event period |
| `potential_flood_polygons.geojson` | Optional vector polygons with an `area_ha` attribute, generated when vector export is enabled |

The script can also generate a local interactive HTML map, `potential_flood_map.html`, showing the study area, reference and event composites, backscatter change, and candidate flood mask.

Vectorization and total-area calculation are disabled by default because these additional Earth Engine operations can be computationally expensive. They can be enabled through the configuration settings when required.

### Technologies

- Python
- Google Earth Engine Python API (`earthengine-api`)
- `geemap` for interactive map generation
- Sentinel-1 GRD SAR imagery
- Copernicus DEM

### Limitations

The resulting mask represents **potential flood candidates, not a confirmed flood extent**. A decrease in radar backscatter can also result from changes in surface conditions, vegetation, soil moisture, acquisition geometry, or other factors unrelated to flooding.

The use of a single orbit direction, temporal median composites, a fixed backscatter threshold, a slope mask, and a minimum connected-component size can affect the results. In particular, the spatial filter may remove genuine small flooded areas.

The exported raster mask is the primary output of this stage. Optical validation and comparison with independent evidence are planned as a separate subsequent stage. The detected area should not be interpreted as a validated estimate of the total flooded area without further assessment.
