## Task 3 — Sentinel-2 MNDWI Water Detection

### Objective

The objective of this stage is to calculate the **MNDWI (Modified Normalized Difference Water Index)** using Sentinel-2 L2A imagery. The results are used to identify potential water bodies and for subsequent visual validation of the flood mask derived from Sentinel-1 radar data.

The script runs locally in Python, without the need to use Google Earth Engine.

### Input Data

The script uses two spectral bands from Sentinel-2 L2A:

| Band | Name | Source resolution |
|---|---|---|
| B03 | Green | 10 m |
| B11 | SWIR (short-wave infrared) | 20 m |

The files are downloaded by a script that searches for Sentinel-2 scenes. The prefixes `before` and `during` refer to the period before the event and the period during which it occurred, respectively.

### Metoda

MNDWI is calculated using the following formula:

\[
MNDWI = \frac{B03-B11}{B03+B11}
\]

This index uses the difference in reflectance between the green and SWIR bands to help distinguish water from many other types of land cover.

Processing includes:

1. Searching for local B03 and B11 files and matching them based on the time period and scene identifier.
2. Verifying the availability of data, coordinate systems, and georeferencing.
3. Converting input values to a comparable surface reflectance scale in accordance with available metadata.
4. Aligning the B03 band to the B11 spatial grid with a nominal resolution of 20 m.
5. Calculating MNDWI while accounting for NoData values and implementing protection against division by zero.
6. Creation of a binary mask of potential water bodies based on a configurable MNDWI threshold.
7. Saving the results in GeoTIFF format along with georeferencing and metadata.

The default classification threshold is `0.0`. This is an initial value that requires verification for the study area and specific imagery.

### Output

For each correctly matched scene, the script saves:

- **MNDWI GeoTIFF** — a raster map of the index values.
- **Water mask GeoTIFF** — a mask of potential water areas.
- **JSON summary** — a summary of the processing, including scene IDs, time periods, parameters, and paths to the results.

The following coding is used in the mask:

| Value | Meaning |
|---|---|
| `0` | No water detected based on the set threshold |
| `1` | Potential water body |
| `255` | NoData — No reliable data available for classification |

The results preserve the coordinate system and spatial transformation of the target raster. MNDWI values are stored as `float32`, and the mask as `uint8`.

### Limitations

An MNDWI mask is not an unambiguous flood map. The results may depend, among other factors, on cloud cover, shadows, soil moisture, seasonality, precipitation, acquisition dates, and the classification threshold used.

A difference between the `before` and `during` masks does not automatically indicate that the area is flooded. The results must be interpreted in the context of the event under study and validated using other data.

### Technologies

- Python
- NumPy
- Rasterio
- GDAL (used by Rasterio to handle raster data)
