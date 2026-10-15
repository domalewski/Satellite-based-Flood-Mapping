## Overview

This project automates the discovery and collection of Sentinel-1 SAR scene metadata from the Copernicus Data Space Ecosystem using its STAC API.

The script searches for Sentinel-1 Ground Range Detected (GRD) products over a predefined geographic area and two configurable time periods. It extracts relevant acquisition and orbital metadata and exports the results to CSV and JSON for further analysis.

The project provides a lightweight data acquisition workflow that can serve as a starting point for temporal comparison of satellite observations in GEOINT and remote sensing applications.

## Workflow

Configure the search — define the area of interest (AOI), time periods, STAC collection, and result limits.

Connect to the STAC API — establish a connection to the Copernicus Data Space Ecosystem with retry and timeout settings.

Search for scenes — retrieve Sentinel-1 GRD items matching the spatial, temporal, and instrument-mode filters.

Extract metadata — collect acquisition dates, platform information, polarization, orbit parameters, incidence angle, geometry, and asset references.

Organize results — combine the retrieved metadata into a pandas DataFrame.

Export datasets — save the results as CSV and JSON files.

Review the output — print a concise summary of the retrieved scenes.

## Study Area and Time Periods

The default configuration uses a bounding box in southern Poland.

All parameters can be modified in the configuration section of the scripts.

## Metadata Collected

The output may include:

Acquisition date and time

Sentinel-1 platform identifier

Instrument mode and product type

Polarization configuration

Relative and absolute orbit numbers

Orbit direction

Incidence angle

Bounding box and scene geometry

References to available assets and their media types

Search period label (before or during)

Metadata availability depends on the properties returned by the STAC catalog.

## Output

The script creates a results_sentinel1/ directory containing:

sentinel1_metadata.csv — tabular metadata suitable for inspection, filtering, and GIS workflows.

sentinel1_metadata.json — structured records suitable for further programmatic processing.

The script also prints a summary of the retrieved scenes to the console.

## Limitations

This project collects scene metadata and asset references. It does not download and process the SAR imagery itself, perform radiometric calibration, apply terrain correction, calculate change-detection metrics, or produce thematic maps.

The presence of scenes in both time periods does not, by itself, demonstrate that a change occurred on the ground.

Metadata field names and availability may vary between STAC implementations. The script should be validated against actual API responses before being used for operational analysis.

## Disclaimer

This project is intended for educational and research purposes. Results depend on the availability and completeness of metadata returned by the Copernicus Data Space Ecosystem.
