# BKK Delays Tracker

Python alapú valós idejű budapesti tömegközlekedési késéskövető, amely a BKK GTFS-RT `TripUpdates.pb` feedjét a statikus GTFS menetrendi archívummal (`routes.txt`, `trips.txt`, `stop_times.txt`) illeszti össze, és pillanatképeket ment egy helyi SQLite adatbázisba.

## Működés röviden

A BKK `TripUpdates.pb` feedjében a `delay` mező jellemzően nincs kitöltve, helyette becsült/valós Unix epoch időbélyegek (`arrival.time`, `departure.time`) érkeznek. A program ezért:

1. Betölti a statikus GTFS `routes.txt` és `trips.txt` leképezéseket.
2. Az aktuális feedben szereplő (nem `CANCELED`) járatokra szűrve kigyűjti a tervezett időket a `stop_times.txt`-ből (`Europe/Budapest` időzónával, a `24:00:00+` éjfél utáni órák kezelésével).
3. Kiszámolja a késést másodpercben (`actual_epoch - planned_epoch`), illetve ha a feed mégis tartalmaz `delay` mezőt, azt használja.
4. Idempotensen elmenti a pillanatképeket az SQLite `delay_snapshots` táblájába.

## Projektstruktúra

- `src/config.py` — `.env` betöltés, `BKK_API_KEY` validálás, alapértelmezett elérési utak (`data/budapest_gtfs.zip`, `data/tracker.sqlite`).
- `src/rt_client.py` — GTFS-RT lekérés, protobuf feldolgozás és `TripDelay` modell.
- `src/schedule_join.py` — szűrt `stop_times.txt` betöltés ZIP-ből és késésszámítás.
- `src/db.py` — SQLite kapcsolat és idempotens snapshot-beszúrás (`delay_snapshots`).
- `src/progress.py` — lépésenkénti haladás- és időmérő naplózó (`StepLogger`, `stderr`).
- `src/ingest.py` — egyszeri snapshot CLI belépési pont (`--dry-run`, alap mentés, `--print`, `--quiet`).
- `src/poll.py` — folyamatos lekérdező ciklus (`--interval`, `--max-runs`, `--backoff`, `--quiet`, `feed_ts` deduplikációval).
- `src/report.py` — read-only SQLite riport a legfrissebb pillanatképről.
- `src/scripts/inspect_gtfs.py` — kézi diagnosztikai/ellenőrző segédscript a statikus GTFS archívumhoz.
- `.env.example` — példa a környezeti változókhoz (API kulcs nélkül).
- `requirements.txt` — Python függőségek listája.
- `data/` *(nincs commitolva)* — helyi statikus GTFS archívum (`budapest_gtfs.zip`) és a generált SQLite adatbázis (`tracker.sqlite`).

## Előfeltételek és telepítés

### 1. Virtuális környezet létrehozása és aktiválása

    python -m venv .venv
    # Windows:
    .venv\Scripts\activate
    # Linux / macOS:
    source .venv/bin/activate

### 2. Függőségek telepítése

    pip install -r requirements.txt

*(A `tzdata` csomag Windows alatt szükséges a `ZoneInfo("Europe/Budapest")` működéséhez.)*

### 3. Környezeti változók (`.env`) beállítása

Másold le a `.env.example` fájlt `.env` néven, és írd bele a saját BKK OpenData API kulcsodat:

    # Windows (CMD):
    copy .env.example .env
    # Linux / macOS:
    cp .env.example .env

A `.env` tartalma:

    BKK_API_KEY=a_te_bkk_api_kulcsod

*(A `.env` fájl biztonsági okokból nincs commitolva — csak a `.env.example` szerepel a repóban.)*

### 4. Statikus GTFS menetrend (nincs commitolva)

A méret és az időszakos frissülések miatt a statikus GTFS fájl és a helyi adatbázis nincs része a repositorynak (`.gitignore`). Töltsd le a BKK OpenData portálról a legfrissebb statikus GTFS csomagot, és helyezd el ezen az útvonalon:

    data/budapest_gtfs.zip

A `data/tracker.sqlite` fájlt az első mentéskor automatikusan létrehozza a program.

## Használat

    # Próbafuttatás SQLite-írás nélkül (csak lekér és kiírja a top 10 késő útvonalat)
    python -m src.ingest --dry-run

    # Pillanatkép mentése az SQLite adatbázisba
    python -m src.ingest

    # Pillanatkép mentése + a top 10 leginkább késő útvonal kiírása ugyanabból a lekérésből
    python -m src.ingest --print

    # Csendes mód (lépésnapló nélkül)
    python -m src.ingest --quiet

    # Folyamatos gyűjtés egyetlen folyamatban (60 mp-es célidőköz, Ctrl+C-vel állítható le)
    python -m src.poll --interval 60

    # Korlátozott számú polling kör (pl. teszteléshez)
    python -m src.poll --interval 15 --max-runs 3 --backoff 15

    # Összesítő riport az SQLite adatbázisból (API-hívás nélkül)
    python -m src.report

## Megjegyzések

- A `CANCELED` járatokban nincs `stop_time_update`, ezért ezek kimaradnak a késés-ranglistából.
- Az `ADDED` (extra) járatok jellemzően nem szerepelnek a statikus `stop_times.txt`-ben, ezért azokhoz nem számolható tervezett menetrendi idő.
- A `poll.py` egyetlen folyamatban tartja nyitva a SQLite-kapcsolatot és a betöltött `trips`/`routes` leképezéseket, így a Python/`requests`/`protobuf` indulási késleltetés (és a `feed_ts` duplikációszűrés) csak egyszer terheli a futást.

## Adatforrás és licenc

A valós idejű és statikus menetrendi adatok forrása a **BKK OpenData** (Budapesti Közlekedési Központ), **Creative Commons Attribution 4.0 International (CC BY 4.0)** licenc alatt. A származtatott adatok, riportok vagy publikált elemzések esetén a forrás megjelölése kötelező.

## Adatminőség és ismert korlátok

A `delay_snapshots` tábla a GTFS-RT `TripUpdates.pb` feed (`arrival.time` / `departure.time`) és a statikus GTFS `stop_times.txt` összevetéséből számol `trip_id` szinten, nyers (utólag nem kozmetikázott) formában. Emiatt az aggregált riportok értelmezésénél az alábbi sajátosságokkal érdemes számolni:

* **Fordulós / átfedő `trip_id`-k járműszinten:** Egy fizikai kocsi (`vehicle.license_plate`) egy pillanatképen több `trip_id`-hez is megjelenhet (pl. le nem zárt/fordulóban lévő előző menet és az aktuális irány), így mindkettő bekerül a `delay_snapshots` táblába.
* **Kiugró predikciók és kis mintaszám (`n`):** A `TripUpdates.pb` nem mindig tartalmaz külön `delay` mezőt, és előfordulhatnak 20–60 perces becslési/forgalomirányítási anomáliák (akár „on time”-nak látszó vonalak mellett is). Kis `n` mellett az `AVG(delay_sec)` erősen torzulhat.
* **Élő rendszám-illesztés a diagnosztikában:** A `src/scripts/inspect_route.py` a rendszámot az aktuális `TripUpdates.pb` feedből húzza be `trip_id` alapján, ezért régebbi `--ts` pillanatképeknél vagy inaktív meneteknél `-` jelenhet meg.
* **Ajánlott ellenőrzés:** Kiugró vonalátlagoknál érdemes az `n`, a `min`/`max` és a medián mellett a `src/scripts/inspect_route.py` kimenetét is megnézni, mielőtt a `schedule_join.py` szűréséhez nyúlnál.