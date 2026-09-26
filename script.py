from pathlib import Path

import pandas as pd
from pystac_client import Client
from pystac_client.stac_api_io import StacApiIO
from urllib3.util.retry import Retry


# ============================================================
# 1. USTAWIENIA UŻYTKOWNIKA
# ============================================================

# Bounding box w kolejności:
# (minimalna długość geograficzna, minimalna szerokość geograficzna,
#  maksymalna długość geograficzna, maksymalna szerokość geograficzna)
#
# Przykład: fragment południowej Polski
BBOX = (
    19.80,
    50.00,
    20.20,
    50.30,
)

BEFORE_START = "2024-05-01"
BEFORE_END = "2024-05-31"

DURING_START = "2024-06-01"
DURING_END = "2024-06-15"

COLLECTION = "sentinel-1-grd"

# Maksymalna liczba wyników na okres
MAX_ITEMS = 100

OUTPUT_DIR = Path("wyniki_sentinel1")
OUTPUT_DIR.mkdir(exist_ok=True)


# ============================================================
# KONFIGURACJA PONAWIANIA ZAPYTAŃ
# ============================================================

retry = Retry(
    total=6,

    # Opóźnienia będą stopniowo rosły:
    # 0 s, około 2 s, 4 s, 8 s, 16 s...
    backoff_factor=1,

    # Ponawiaj dla tych kodów HTTP
    status_forcelist=[
        429,  # Too Many Requests
        500,
        502,
        503,
        504,
    ],

    # STAC może używać zarówno GET, jak i POST
    allowed_methods={
        "GET",
        "POST",
    },

    # Nie rzucaj od razu wyjątku przed wykonaniem retry
    raise_on_status=False,

    # Jeżeli serwer poda Retry-After, spróbuj go respektować
    respect_retry_after_header=True,

    # Nie czekaj dłużej niż 5 minut
    retry_after_max=300,
)


# StacApiIO pozwala przekazać konfigurację retry do pystac-client.
stac_io = StacApiIO(
    max_retries=retry,
    timeout=120,
)


# ============================================================
# POŁĄCZENIE Z CDSE
# ============================================================

STAC_URL = "https://stac.dataspace.copernicus.eu/v1"

catalog = Client.open(
    STAC_URL,
    stac_io=stac_io,
)

print("Połączono z katalogiem STAC.")
print("Kolekcja:", COLLECTION)


# ============================================================
# WYSZUKIWANIE SCEN
# ============================================================

def wyszukaj_sceny(nazwa_okresu, data_start, data_koniec):
    """
    Wyszukuje sceny Sentinel-1 GRD dla jednego okresu.

    nazwa_okresu:
        tekst opisujący okres, np. "before" albo "during"

    data_start:
        początek zakresu dat, np. "2024-05-01"

    data_koniec:
        koniec zakresu dat, np. "2024-05-31"
    """

    print(
        f"\nRozpoczynam wyszukiwanie: {nazwa_okresu}"
    )

    search = catalog.search(
        collections=[COLLECTION],
        bbox=BBOX,
        datetime=f"{data_start}/{data_koniec}",

        # limit oznacza liczbę wyników na jedną stronę API
        limit=100,

        # max_items oznacza całkowitą liczbę wyników,
        # które chcemy pobrać
        max_items=100,
    )

    # To może wykonać więcej niż jedno zapytanie,
    # jeżeli API zwróci wyniki stronicowane.
    items = list(search.items())

    print(
        f"{nazwa_okresu}: znaleziono {len(items)} scen"
    )

    return items


before_items = wyszukaj_sceny(
    "before",
    BEFORE_START,
    BEFORE_END,
)

during_items = wyszukaj_sceny(
    "during",
    DURING_START,
    DURING_END,
)


# ============================================================
# 3. FUNKCJA WYSZUKUJĄCA SCENY
# ============================================================

def wyszukaj_sceny(nazwa_okresu, data_start, data_koniec):
    """
    Wyszukuje sceny Sentinel-1 GRD dla zadanego obszaru i zakresu dat.

    Parametry:
        nazwa_okresu -- np. "before" albo "during"
        data_start   -- data początkowa w formacie YYYY-MM-DD
        data_koniec  -- data końcowa w formacie YYYY-MM-DD

    Zwraca:
        listę obiektów STAC Item
    """

    # Funkcja search wykonuje zapytanie przestrzenno-czasowe.
    search = catalog.search(
        collections=[COLLECTION],
        bbox=BBOX,
        datetime=f"{data_start}/{data_koniec}",
        max_items=MAX_ITEMS,
    )

    # Pobieramy wyniki z API do listy.
    items = list(search.items())

    print(
        f"{nazwa_okresu}: znaleziono {len(items)} scen "
        f"w okresie {data_start} - {data_koniec}"
    )

    return items


# ============================================================
# 4. WYBÓR NAJLEPSZEJ SCENY DLA KAŻDEGO OKRESU
# ============================================================

before_items = wyszukaj_sceny(
    "before",
    BEFORE_START,
    BEFORE_END,
)

during_items = wyszukaj_sceny(
    "during",
    DURING_START,
    DURING_END,
)


# ============================================================
# 5. FUNKCJA WYDOBYWAJĄCA METADANE
# ============================================================

def item_do_slownika(item, okres):
    """
    Zamienia obiekt STAC Item na zwykły słownik Pythona.

    Dzięki temu dane można łatwo zapisać jako CSV.
    """

    properties = item.properties

    # Niektóre pola mogą nie występować w każdym wyniku.
    # Metoda .get() zwraca None, jeżeli pole nie istnieje.
    rekord = {
        "okres": okres,
        "id": item.id,
        "collection": (
            item.collection_id
            if item.collection_id is not None
            else COLLECTION
        ),
        "data_obserwacji": item.datetime.isoformat()
        if item.datetime is not None
        else None,
        "start_datetime": properties.get("start_datetime"),
        "end_datetime": properties.get("end_datetime"),
        "platforma": properties.get("platform"),
        "instrument": properties.get("instruments"),
        "tryb_sensora": properties.get("sar:instrument_mode"),
        "typ_produktu": properties.get("s1:product_type"),
        "polaryzacja": properties.get("sar:polarizations"),
        "kierunek_orbity": properties.get("sat:orbit_state"),
        "numer_orbity": properties.get("sat:absolute_orbit"),
        "kąt_padania": properties.get("view:incidence_angle"),
        "bbox": item.bbox,
        "geometry": item.geometry,
    }

    # Dodajemy adresy dostępnych zasobów, np. plików VV i VH.
    for nazwa_assetu, asset in item.assets.items():
        rekord[f"asset_{nazwa_assetu}_href"] = asset.href
        rekord[f"asset_{nazwa_assetu}_type"] = asset.media_type

    return rekord


# ============================================================
# 6. ZAPIS METADANYCH DO CSV I JSON
# ============================================================

wszystkie_rekordy = []

for item in before_items:
    wszystkie_rekordy.append(
        item_do_slownika(item, "before")
    )

for item in during_items:
    wszystkie_rekordy.append(
        item_do_slownika(item, "during")
    )

df = pd.DataFrame(wszystkie_rekordy)

plik_csv = OUTPUT_DIR / "sentinel1_metadane.csv"
df.to_csv(plik_csv, index=False, encoding="utf-8")

# JSON jest wygodniejszy, jeśli chcesz zachować geometrię GeoJSON.
plik_json = OUTPUT_DIR / "sentinel1_metadane.json"
df.to_json(
    plik_json,
    orient="records",
    indent=2,
    force_ascii=False,
)

print()
print(f"Metadane zapisano do: {plik_csv}")
print(f"Metadane zapisano do: {plik_json}")


# ============================================================
# 7. WYŚWIETLENIE PODSTAWOWEGO PODSUMOWANIA
# ============================================================

kolumny_do_wyswietlenia = [
    "okres",
    "id",
    "data_obserwacji",
    "platforma",
    "tryb_sensora",
    "typ_produktu",
    "polaryzacja",
    "kierunek_orbity",
]

istniejace_kolumny = [
    kolumna
    for kolumna in kolumny_do_wyswietlenia
    if kolumna in df.columns
]

print()
print(df[istniejace_kolumny].to_string(index=False))
