# Detekcja zasięgu powodzi na podstawie Sentinel-1 SAR

Projekt służy do wykrywania potencjalnie zalanych obszarów na podstawie zobrazowań radarowych Sentinel-1 GRD. Analiza wykorzystuje dane w polaryzacjach VV i VH oraz porównuje obrazy wykonane przed powodzią i w trakcie powodzi.

## Cel projektu

Celem projektu jest:

- wyszukanie scen Sentinel-1 GRD dla wybranego obszaru,
- sprawdzenie dostępnych zobrazowań przed powodzią i w trakcie powodzi,
- porównanie wartości odbicia radarowego VV i VH,
- wykrycie obszarów, w których nastąpił spadek sygnału radarowego,
- przygotowanie mapy potencjalnego zasięgu powodzi,
- obliczenie przybliżonej powierzchni zalanego obszaru.

## Źródła danych

W projekcie wykorzystywane są:

- Sentinel-1 GRD,
- polaryzacje VV i VH,
- Copernicus Data Space Ecosystem STAC API,
- Google Earth Engine,
- biblioteka `pystac-client`.

Dane Sentinel-1 są zobrazowaniami radarowymi SAR, dzięki czemu mogą być pozyskiwane niezależnie od zachmurzenia i w dzień oraz w nocy.
