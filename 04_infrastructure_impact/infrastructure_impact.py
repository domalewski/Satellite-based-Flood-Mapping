import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin
from pyrosm import OSM

# 1. Ścieżki i konfiguracja obszaru
pbf_path = "dolnoslaskie-261020.osm.pbf"
geojson_path = "potential_flood_polygons.geojson"
bbox = [16.64, 50.41, 16.66, 50.44]

# 2. Wczytanie poligonu zalewowego
flood_gdf = gpd.read_file(geojson_path)
if flood_gdf.crs is None:
    flood_gdf = flood_gdf.set_crs(epsg=4326)
elif flood_gdf.crs.to_epsg() != 4326:
    flood_gdf = flood_gdf.to_crs(epsg=4326)

# 3. Odczyt danych z pliku PBF
osm = OSM(pbf_path, bounding_box=bbox)
roads_gdf = osm.get_network(network_type="all")
buildings_gdf = osm.get_buildings()

# 4. Przeliczenie do metrycznego CRS (UTM)
target_crs = flood_gdf.estimate_utm_crs()
flood_proj = flood_gdf.to_crs(target_crs)
buildings_proj = buildings_gdf.to_crs(target_crs)
roads_proj = roads_gdf.to_crs(target_crs)

# 5. Analizy przestrzenne
flooded_buildings = gpd.sjoin(
    buildings_proj, flood_proj, how="inner", predicate="intersects"
).drop_duplicates(subset=["id"] if "id" in buildings_proj.columns else None)

flooded_roads = gpd.overlay(roads_proj, flood_proj, how="intersection")

# ==============================================================================
# CZĘŚĆ A: EKSPORT DO GEOJSON (Wektor)
# ==============================================================================
print("Eksportowanie do GeoJSON...")

# GeoJSON standardowo wymaga EPSG:4326
flooded_buildings_wgs84 = flooded_buildings.to_crs(epsg=4326)
flooded_roads_wgs84 = flooded_roads.to_crs(epsg=4326)

# Czyszczenie kolumn z typami złożonymi (listy/słowniki z OSM), które mogą blokować eksport
for gdf in [flooded_buildings_wgs84, flooded_roads_wgs84]:
    for col in gdf.columns:
        if gdf[col].dtype == object and col != "geometry":
            gdf[col] = gdf[col].astype(str)

flooded_buildings_wgs84.to_file("flooded_buildings.geojson", driver="GeoJSON")
flooded_roads_wgs84.to_file("flooded_roads.geojson", driver="GeoJSON")
print("-> Zapisano pliki: flooded_buildings.geojson, flooded_roads.geojson")

# ==============================================================================
# CZĘŚĆ B: RASTERYZACJA I EKSPORT DO GEOTIFF (Raster)
# ==============================================================================
print("Generowanie rastrów GeoTIFF...")

pixel_size = 2.0  # Rozmiar piksela: 2.0 metry (można zmienić np. na 1.0 m)

# Wyznaczanie wspólnych granic rastra na podstawie zasięgu zalanego obszaru (UTM)
minx, miny, maxx, maxy = flood_proj.total_bounds
width = int(np.ceil((maxx - minx) / pixel_size))
height = int(np.ceil((maxy - miny) / pixel_size))
transform = from_origin(minx, maxy, pixel_size, pixel_size)


def save_as_geotiff(geometries, output_filename, raster_val=1):
    """Rasteryzuje podane geometrie i zapisuje jako 8-bitowy GeoTIFF."""
    # Przygotowanie par (geometria, wartość piksela)
    geom_value_pairs = [(geom, raster_val) for geom in geometries if not geom.is_empty]

    if not geom_value_pairs:
        raster = np.zeros((height, width), dtype=np.uint8)
    else:
        raster = rasterize(
            shapes=geom_value_pairs,
            out_shape=(height, width),
            transform=transform,
            fill=0,
            dtype=np.uint8,
            all_touched=True,  # Ważne dla cienkich linii dróg, aby nie znikały
        )

    # Zapis pliku TIFF
    with rasterio.open(
        output_filename,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype=np.uint8,
        crs=target_crs,
        transform=transform,
        nodata=0,
        compress="lzw",  # Kompresja bezstratna
    ) as dst:
        dst.write(raster, 1)


# 1. Zapis zalanych budynków (wartość piksela = 1)
save_as_geotiff(
    flooded_buildings["geometry"], "flooded_buildings.tif", raster_val=1
)

# 2. Zapis zalanych dróg (wartość piksela = 2)
save_as_geotiff(flooded_roads["geometry"], "flooded_roads.tif", raster_val=2)

# 3. Zapis łącznej maski zagrożenia (0 = sucho, 1 = zalany budynek, 2 = zalana droga, 3 = poligon wody)
impact_shapes = [
    (geom, 3) for geom in flood_proj["geometry"] if not geom.is_empty
] + [
    (geom, 2) for geom in flooded_roads["geometry"] if not geom.is_empty
] + [
    (geom, 1) for geom in flooded_buildings["geometry"] if not geom.is_empty
]

combined_raster = rasterize(
    shapes=impact_shapes,
    out_shape=(height, width),
    transform=transform,
    fill=0,
    dtype=np.uint8,
    all_touched=True,
)

with rasterio.open(
    "flood_impact_combined.tif",
    "w",
    driver="GTiff",
    height=height,
    width=width,
    count=1,
    dtype=np.uint8,
    crs=target_crs,
    transform=transform,
    nodata=0,
    compress="lzw",
) as dst:
    dst.write(combined_raster, 1)

print("-> Zapisano pliki GeoTIFF:")
print("   - flooded_buildings.tif (budynki)")
print("   - flooded_roads.tif (drogi)")
print("   - flood_impact_combined.tif (pełna mapa tematyczna: woda, drogi, budynki)")
