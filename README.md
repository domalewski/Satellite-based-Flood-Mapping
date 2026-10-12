# Sentinel-1 Metadata Collection for Temporal Analysis

## Overview

This project automates the discovery and collection of Sentinel-1 SAR scene metadata from the Copernicus Data Space Ecosystem using its STAC API.

The script searches for Sentinel-1 Ground Range Detected (GRD) products over a predefined geographic area and two configurable time periods. It extracts relevant acquisition and orbital metadata and exports the results to CSV and JSON for further analysis.

The project provides a lightweight data acquisition workflow that can serve as a starting point for temporal comparison of satellite observations in GEOINT and remote sensing applications.

## Objectives

- Automate the discovery of Sentinel-1 GRD scenes through a STAC API.
- Filter satellite observations by geographic extent, acquisition date, and imaging mode.
- Collect metadata relevant to selecting comparable SAR observations.
- Export structured datasets for subsequent processing and visualization.
- Establish a reproducible workflow for preparing satellite data for temporal analysis.

## Workflow

1. **Configure the search** — define the area of interest (AOI), time periods, STAC collection, and result limits.
2. **Connect to the STAC API** — establish a connection to the Copernicus Data Space Ecosystem with retry and timeout settings.
3. **Search for scenes** — retrieve Sentinel-1 GRD items matching the spatial, temporal, and instrument-mode filters.
4. **Extract metadata** — collect acquisition dates, platform information, polarization, orbit parameters, incidence angle, geometry, and asset references.
5. **Organize results** — combine the retrieved metadata into a pandas DataFrame.
6. **Export datasets** — save the results as CSV and JSON files.
7. **Review the output** — print a concise summary of the retrieved scenes.

## Study Area and Time Periods

The default configuration uses a bounding box in southern Poland.

| Parameter | Value |
|---|---|
| Area of interest | 19.80–20.20° E, 50.00–50.30° N |
| Reference period (`before`) | 2024-05-01 to 2024-05-31 |
| Comparison period (`during`) | 2024-06-01 to 2024-06-15 |
| STAC collection | `sentinel-1-grd` |
| Instrument mode | IW |
| Maximum items per search | 100 |

All parameters can be modified in the configuration section of the script.

## Metadata Collected

The output may include:

- Acquisition date and time
- Sentinel-1 platform identifier
- Instrument mode and product type
- Polarization configuration
- Relative and absolute orbit numbers
- Orbit direction
- Incidence angle
- Bounding box and scene geometry
- References to available assets and their media types
- Search period label (`before` or `during`)

Metadata availability depends on the properties returned by the STAC catalog.

## Output

The script creates a `results_sentinel1/` directory containing:

- `sentinel1_metadata.csv` — tabular metadata suitable for inspection, filtering, and GIS workflows.
- `sentinel1_metadata.json` — structured records suitable for further programmatic processing.

The script also prints a summary of the retrieved scenes to the console.

## Technologies

- Python
- pandas
- PySTAC Client
- STAC API
- Copernicus Data Space Ecosystem
- Sentinel-1 SAR / GRD
- urllib3

## Potential Applications

The collected metadata can support:

- Identification of satellite observations suitable for temporal comparison.
- Selection of scenes acquired under comparable orbital conditions.
- Preparation of SAR datasets for flood mapping and environmental monitoring.
- Initial data collection for GEOINT and remote sensing projects.
- Development of downstream SAR processing and visualization workflows.

## Scope and Limitations

This project collects scene metadata and asset references. It does not download and process the SAR imagery itself, perform radiometric calibration, apply terrain correction, calculate change-detection metrics, or produce thematic maps.

The presence of scenes in both time periods does not, by itself, demonstrate that a change occurred on the ground.

Metadata field names and availability may vary between STAC implementations. The script should be validated against actual API responses before being used for operational analysis.

## Future Improvements

- Add validation and normalization of Sentinel-1 metadata fields.
- Improve parsing and testing of Sentinel-1 product identifiers.
- Add filtering by relative orbit, orbit direction, and polarization.
- Generate a scene inventory map and temporal acquisition timeline.
- Download selected assets and integrate a SAR preprocessing workflow.
- Implement a change-detection pipeline using calibrated and geometrically corrected SAR imagery.

## Disclaimer

This project is intended for educational and research purposes. Results depend on the availability and completeness of metadata returned by the Copernicus Data Space Ecosystem.
