### Sentinel-1 — Detecting Potential Flooded Areas

The script uses **Sentinel-1 GRD** radar imagery and Google Earth Engine to identify areas that may have been flooded during a flood.

#### Objective

The objective of this script is to compare radar images from before and during the flood in order to detect changes in surface characteristics that may indicate the presence of water.

#### Results

The main result is a vector layer depicting **potentially flooded areas**, which can be used to:

- visualize the extent of detected changes on a map;
- compare the results with a water mask calculated based on Sentinel-2 and the MNDWI index;
- analyzing spatial infrastructure, including buildings and roads, using OpenStreetMap data;
- preparing maps and tables for the final report.

#### Limitations

The result does not constitute direct confirmation of flooding. Changes in the radar signal may also result from soil moisture, changes in land cover, development, or other factors. Detection accuracy depends, among other things, on the availability of imagery, observation conditions, and the classification thresholds used.

Therefore, the result should be treated as a **map of potentially flooded areas**, which should be verified using independent data, such as Sentinel-2 imagery, the MNDWI index, or available reference data.

