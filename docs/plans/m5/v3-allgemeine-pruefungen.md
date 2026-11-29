# V3 — Allgemeine Prüfungen je Eintrag: Plan-Schritt

**Status (28.11.2026):** Plan angenommen (Otto, 28.11.2026: F1–F6 = 1, §9a); umgesetzt nach den Empfehlungen (§10) in den Draft-PRs [#444](https://github.com/oscipal/earthX/pull/444) (Teil 1) und [#447](https://github.com/oscipal/earthX/pull/447) (Teil 2, auf #444).
**Aufgabe:** Vorarbeit V3 aus `adr/0031` §12, Auftrag von Otto vom 28.11.2026. **Stufe B.** Rahmen `docs/plans/m5/m5-discovery-und-suche.md` §6.2 (Zeile „V1–V9“). Voraussetzung V2 ist gemergt ([#443](https://github.com/oscipal/earthX/pull/443)).
**Grundlagen:** `adr/0031` §5.2 (eigene Dateien je Datensatz), §6.3 (Schritte des Prüflaufs), §7.2 (Prüfschritt je Profil), §9 Fall 11, §10.2 (Pflichttests je Datensatz, Fehlerfälle, Fixtures); `docs/plans/m5/v2-profile.md`; `CLAUDE.md` (Fixtures nur synthetisch, Tests ohne Netz).

Belegstufen wie in `adr/0031`: **P** am Quelltext gelesen (Stand `main` 5c4f379), **M** in dieser Sitzung gemessen (lokal, ohne Netz), **A** eigene Ableitung.

---

## 1. Ziel

1. Jeder volle Eintrag mit Profil wird allein über seine YAML, sein Profil und eine **Fixture-Beschreibung** geprüft: Collection, Suche (bzw. Materialisierung), Kachel, kleiner Job, Statistik.
2. Die Fixture-Beschreibung liegt je Eintrag unter `backend/tests/fixtures/synthetic/<id>.yaml` (`adr/0031` §5.2). Das synthetische Raster entsteht beim Test daraus; im Repo liegen keine Pixel.
3. Die Python-Module mit einem Raster je Datensatz (`mini_dem`, `mini_worldcover`, `mini_lv95`, `mini_laea`) entfallen; ihre fünf Einträge laufen über Beschreibungen.
4. **Ein neuer Eintrag nach Profil braucht keine Änderung an gemeinsamen Dateien** (`adr/0031` §9 Fall 11). Belegt durch eine Messung mit Probe-Einträgen (§2.1, §8).
5. Alles läuft ohne Netz, wie heute: Antworten der Quellen kommen aus einem `httpx.MockTransport`, Dateien aus dem temporären Verzeichnis des Tests.

**Nicht in V3:** der allgemeine Live-Smoke und damit Checklistenpunkt 10 (V4, braucht `.github/`), der Prüflauf mit echten Daten (V5), Fixture-Beschreibungen für Einträge ohne Profil (F2), neue Profile (V8), neue Adapter.

---

## 2. Ausgangslage

### 2.1 Was ein neuer Eintrag heute rot macht [M]

Messung: zwei Probe-Einträge als Kopie mit neuer ID und neuem Titel, `probe-fsdi-dem` aus `swissalti3d` (ohne `also_listed_as`) und `probe-land-cover` aus `esa-worldcover-2021`. Beide nennen ihr Profil, nutzen vorhandene Hosts und Adapter. Danach die Tests von `backend/tests/catalog`, `backend/tests/earthx` und die Testdateien direkt unter `backend/tests/`. `backend/tests/integration` (Postgres) ist nicht gemessen. Die Probe-Dateien sind danach gelöscht.

| Gemeinsame Datei | Test | Grund |
|---|---|---|
| `tests/catalog/test_onboarding_processing.py` | `test_every_registry_entry_has_an_operator`, `test_every_assigned_operator_exists_and_applies_to_its_entry`, Link 3 je Probe | Tabelle `OPERATOR_FOR` je Datensatz-ID |
| `tests/earthx/adapters/test_asset_bands.py` | `test_every_registry_entry_is_covered` | ein Item-Bauer je Datensatz-ID, feste Menge |
| `tests/catalog/test_source_asset_keys_and_states.py` | `test_only_swissalti3d_renames_assets`, `test_only_swissalti3d_chooses_a_state_per_tile` | feste Liste `["swissalti3d"]` |
| `tests/catalog/test_profiles.py` | `test_the_profiles_of_v2_are_there`, `test_the_entries_behave_as_before_the_profiles` je Probe | feste Zuordnung der fünf Einträge; Prüfsummen von vor V2 (V2 F3: „bleibt bis V3“) |
| `tests/earthx/processing/test_terrain.py` | `test_only_models_of_heights_offer_the_terrain_operator` | feste Menge der drei Höhenmodelle |
| `tests/earthx/processing/test_overview_build.py` | `test_every_dataset_with_a_pyramid_in_the_registry_can_be_built` | feste Menge der Einträge mit Pyramide |
| `tests/earthx/jobs/test_startup.py` | `test_the_supervisor_gets_the_pyramid_datasets_and_their_hosts_from_the_registry` | dieselbe feste Menge |
| `tests/catalog/test_onboarding_checklist.py` | `test_every_registry_entry_is_covered_by_the_live_smoke` | Punkt 10: je Eintrag ein Modul in `tests_live` und eine Zeile in `.github/workflows/live-smoke.yml` — V4 |
| (eigene Datei) `tests/earthx/api/test_process_fixtures.py` | je Probe, dazu zwei Sammeltests | die erzeugte Prozess-Fixture `frontend/src/fixtures/processes/<id>.json` fehlt; sie ist eine Datei des Eintrags (`adr/0031` §5.2), keine gemeinsame |

Zusammen 19 rote Tests in neun gemeinsamen Dateien, dazu die fehlende eigene Prozess-Fixture. Laufzeit: Katalog und Adapter 54 s, übrige 14,5 min (beide mit `-n auto`).

Grün blieben die Kette (`test_onboarding_endtoend.py`) und die übrigen Links des Jobs. Das ist **kein Beleg**, dass die Kette den neuen Eintrag prüft: Sie wählt das Raster nach dem Adapter, `probe-fsdi-dem` bekam das Raster von swissALTI3D (float32, LV95). Ein Orthofoto aus derselben Quelle (uint8, drei Bänder) liefe gegen dasselbe Raster und bestünde, ohne dass sein Datentyp, seine Bänder oder sein Nodata je gelesen würden [A].

### 2.2 Was die Prüfungen heute je Eintrag tun [P]

- **`synthetic_chain.py`** baut je Eintrag eine Kette: Item, Gateway mit synthetischen Antworten, AOI, Kachel. Es verzweigt nach Format und Adapter. Das Raster kommt aus einem `mini_*`-Modul, das am Adapter hängt: `cop-dem-bucket` → `mini_dem`, `esa-worldcover-bucket` → `mini_worldcover`, `fsdi-stac-v1` → `mini_lv95`, `bev-atom` → `mini_laea`.
- **`test_onboarding_processing.py`** (Checkliste Punkt 9, Fassung v2) baut je Eintrag ein Szenario und lässt einen Operator laufen; welcher, steht in `OPERATOR_FOR`. Die Szenarien `_dem`, `_worldcover` und `_projected` verzweigen wieder nach Adapter.
- **`test_onboarding_endtoend.py`** (Suche → Kachel → Zuschnitt) läuft über die Kette.
- **Collection:** `test_collection.py` prüft die Abbildung nur an Sentinel-2. Je Eintrag gibt es Prüfungen einzelner Felder (`test_registry.py`, `test_doi_name.py`, `test_legal_status.py` …), aber keine, die die Collection jedes Eintrags durch `pystac` liest.
- **Statistik:** `/statistics` ist an Sentinel-2 und dem Zarr-Testeintrag geprüft (`test_tiler_statistics_operator.py`), nicht je Eintrag.
- **Fehlerfälle aus `adr/0031` §10.2** (abgeschalteter Operator, fremdes Band, Kachel außerhalb, `bilinear` ohne `interpolation`) sind je Operator geprüft, nicht je Eintrag.
- **Die vier Datensatz-Module** nutzen nur `synthetic_chain.py` und `test_onboarding_processing.py` [M, `grep`]. Die Format-Module (`mini_cog`, `mini_gcp`, `mini_zarr*`, `mini_netcdf`, `mini_pass`) nutzen rund 60 Reader-, API- und Processing-Tests.

---

## 3. Fixture-Beschreibung

### 3.1 Form

```yaml
# Synthetic raster of swissalti3d (adr/0031 §5.2, V3): what the tests write in place of the source's files.
dataset_id: swissalti3d          # = file name
item:
  tile: 9999-9999                # the tile as the adapter names it; outside the real grid
  datetime: 2025-01-01T00:00:00Z # optional, where the adapter stamps the item from the source
raster:
  crs: EPSG:2056
  bounds: [2600000.0, 1199000.0, 2601000.0, 1200000.0]   # west, south, east, north in `crs`
  size: 50                       # pixels a side
  blocksize: 16
  compress: lzw
  seed: 20261109
assets:
  dtm:                           # an asset key of the entry
    dtype: float32
    nodata: -9999.0
    values: [500.0, 900.0]       # uniform in this range; or `classes: [10, 20, …]`
    nodata_corner: 5             # a square of nodata in the upper left, in pixels
```

- Gelesen mit dem strengen YAML-Leser der Einträge (`entry_files.read_yaml`); fremde oder fehlende Schlüssel sind ein Fehler.
- Weitere Schlüssel je Asset, nur wo nötig: `scale` und `offset` (in die Datei geschrieben, `adr/0014` §5.4), `area_or_point` (`Point` wie Copernicus DEM).
- **Kein Wert der Quelle:** Kachelname, Lage und Werte sind erfunden und liegen so, dass sie nie eine echte Kachel bezeichnen (wie heute, z. B. `9999-9999`). Die Lage ist synthetisch, keine AOI eines Nutzers.
- Rund 20–30 Zeilen je Eintrag (`adr/0031` §5.2: 20–40).

### 3.2 Was ein Test an der Beschreibung prüft

`tests/catalog/test_fixture_descriptions.py`, je Beschreibung und je Eintrag:

| Prüfung | Fehler, wenn … |
|---|---|
| Pflicht | ein Eintrag mit `profile` keine Beschreibung hat (F2) |
| zugeordnet | der Dateiname keinen Eintrag nennt oder `dataset_id` nicht dem Dateinamen gleicht |
| Assets | ein Asset der Standard-Visualisierung (`default_render.assets`) oder der Maske (`mask.asset`) fehlt, oder ein beschriebenes Asset nicht zum Eintrag gehört |
| Klassen | `classes` Werte nennt, die nicht in `mask.classes` des Eintrags stehen |
| Lage | die Ausdehnung in WGS 84 nicht in `spatial_extent.bbox` des Eintrags liegt (die Materialisierung lehnt eine Kachel außerhalb ab) |
| Form | `values` nicht `[min, max]` mit `min < max` ist, `size` nicht durch `blocksize` teilbar, `crs` unbekannt, Datentyp nicht von `rasterio` geschrieben |

Dazu die Fehlerfälle des Lesers (Datei nicht lesbar, Anker, doppelter Schlüssel, Unterordner) und ein Rundlauf: geschriebenes Raster gleicht der Beschreibung (CRS, Größe, Datentyp, Nodata, Wertebereich, Kacheln, Übersichten, gültiges COG).

### 3.3 Erzeugen

`tests/catalog/synthetic_raster.py` schreibt je Asset ein gekacheltes COG mit Übersichten (wie die vier Module heute: GeoTIFF, `rio_cogeo`, `nearest`) und bedient die Pfade über dieselbe Naht wie heute (`earthx.readers.cog.vsicurl_path`, je URL eine Datei). Zufallswerte mit festem `seed`, so dass ein Lauf wiederholbar ist.

---

## 4. Die Prüfungen je Eintrag

### 4.1 Kette und Job über die Beschreibung

- **`synthetic_chain.build`:** Hat der Eintrag eine Beschreibung, kommt das Raster aus ihr. Der Adapter bestimmt nur noch, wie die synthetische Quelle antwortet (Bucket-Liste, STAC-Suche, ATOM-Feed). Diese Antworten bauen dieselben Funktionen wie heute; statt der Konstanten eines `mini_*`-Moduls bekommen sie Kachelname, Lage und `href` aus der Beschreibung. Ein Adapter ist gemeinsamer Code; ein neuer Adapter ist ohnehin Vorarbeit, nicht Onboarding (`adr/0031` §9 Fall 2).
- **AOI des Zuschnitts:** heute je Datensatz von Hand (BEV 5 km, WorldCover 0,08°). Neu allgemein: die mittlere Hälfte der Kachel, höchstens 2000 Pixel der Auflösung des Items je Seite, so dass der Zuschnitt unter der Grenze von `access.download` bleibt [A].
- **Job (Punkt 9, Fassung v2):** Der Operator kommt aus dem Profil (F1), die Parameter leitet der Test aus dem Eintrag ab: `reproject` nach EPSG:32632, 100 m; `mask` über die ersten zwei Klassen aus `mask.classes`; `normalize` über `default_render.rescale`. Einträge ohne Profil behalten ihre Zeile in `OPERATOR_FOR`; ein solcher Eintrag ist Stufe B und nicht Teil der Automatik.
- Die Szenarien `_dem`, `_worldcover`, `_projected` werden ein Szenario für Einträge mit Beschreibung.

### 4.2 Neue Prüfungen je Eintrag

Eine Testdatei `tests/catalog/test_entry_checks.py`, parametrisiert über alle Einträge der Registry (und den Zarr-Testeintrag, wo die Kette ihn kennt):

| `adr/0031` | Prüfung | heute |
|---|---|---|
| Collection | `to_stac_collection` wird von `pystac` gelesen; ID, Ausdehnung, Lizenz und `earthx:capabilities` gleich dem Eintrag; als JSON darstellbar | nur Sentinel-2 |
| Suche | Link 1 der Kette (Suche bzw. Materialisierung über den Adapter) | vorhanden, bleibt in `test_onboarding_endtoend.py` |
| Kachel | Kachel auf dem Raster der Beschreibung: `200`, nicht leer, **nicht nur Nodata** (§10.2 Punkt 8) | `200` und PNG, ohne Blick auf die Pixel |
| kleiner Job | Punkt 9 über das Profil (§4.1) | Tabelle je ID |
| Statistik | `/statistics` des Tilers auf dem Standard-Asset: gültige Pixel > 0, Minimum und Maximum innerhalb von `values` bzw. `classes` der Beschreibung; das Ergebnis des Jobs hat gültige Pixel und Band-Statistik (F5) | nicht je Eintrag |

**Fehlerfälle und zweckfremde Nutzung** (`adr/0031` §10.2), je Eintrag aus den Capabilities abgeleitet (F6):

- jeder Operator der Registry, dessen Capability der Eintrag nicht setzt, wird von `accept_order` abgelehnt (z. B. `band_math` auf `land-cover`);
- bei `band_math: true`: ein Ausdruck mit einem Band, das der Eintrag nicht hat, wird abgelehnt;
- bei `interpolation: false`: `reproject` mit `bilinear` wird abgelehnt;
- eine Kachel außerhalb der Ausdehnung des Items ist die leere Antwort, kein `500`;
- bei `time_range: false`: ein `datetime` steht in den ignorierten Filtern (`api.federating_client._ignored_filters_of`, ohne Datenbank).

### 4.3 Feste ID-Listen ersetzen

| Stelle | neu |
|---|---|
| `test_asset_bands.py`: ein Item-Bauer je ID | das Item jedes Eintrags aus der Kette (`synthetic_chain.build`), also je Adapter; die Liste „jeder Eintrag abgedeckt“ entfällt, weil die Kette für jeden Eintrag ein Item baut oder mit `UnsupportedFormat` scheitert |
| `test_source_asset_keys_and_states.py`: „nur swissALTI3D“ | Eigenschaft statt Liste: `asset_keys` und `item_states` nur bei einem Adapter, der sie liest (heute `fsdi-stac-v1`) |
| `test_profiles.py`: „die Profile von V2“ | über `derived_from`: jedes Vorbild nennt sein Profil, jedes Profil hat ein Vorbild (die Prüfung gibt es schon; die feste Tabelle entfällt) |
| `test_profiles.py`: Prüfsummen vor V2 | entfällt (F3); „Felder ohne Wirkung“ bleibt |
| `test_terrain.py`: die drei Höhenmodelle | `terrain` bieten genau die Einträge mit `capabilities.terrain`, und jeder davon hat die Kategorie `elevation` |
| `test_overview_build.py`, `test_startup.py`: die drei Pyramiden | die Menge der Einträge mit `viewer.overview: pyramid`, abgeleitet aus der Registry; GLO-30 als ein benanntes Beispiel bleibt |

### 4.4 Was bleibt

- **Punkt 10 (Live-Smoke):** Ein neuer Eintrag braucht bis V4 ein Modul unter `backend/tests_live/` und eine Zeile in `.github/workflows/live-smoke.yml`. V3 ändert das nicht (F4). Fall 11 ist damit erst mit V4 ganz erreicht.
- **Prozess-Fixture des Frontends:** bleibt eine erzeugte Datei je Eintrag (`scripts/write-process-fixtures.py`); sie ist eine eigene Datei, keine gemeinsame (`adr/0031` §5.2).
- **Einträge ohne Profil** (Sentinel-1, Sentinel-2, MeteoSchweiz, Zarr-Testeintrag): Kette und Job wie heute über die Format-Module (F2).

---

## 5. Tests der Prüfungen selbst

Eine Prüfung, die nie rot werden kann, prüft nichts. Je neue Prüfung ein Gegenfall:

- Beschreibung mit falschem Datentyp, fehlendem Asset, Klasse außerhalb der Legende, Lage außerhalb der Ausdehnung → Befund;
- Raster nur aus Nodata → die Kachel-Prüfung meldet „nur Nodata“, die Statistik „keine gültigen Pixel“;
- Profil ohne `check_step` bzw. mit unbekanntem Operator → Fehler beim Lesen des Profils;
- ein Eintrag mit Profil ohne Beschreibung → Befund mit der ID;
- Eintrag mit `band_math: false` und einem Operator, der es verlangt → Ablehnung erwartet; derselbe Auftrag auf einem Eintrag mit `band_math: true` → angenommen (die Prüfung unterscheidet).

---

## 6. Folgen für andere Dokumente

- `adr/0031` §5.2 und §10.2 bleiben gültig; die Fixture-Beschreibung hat die dort genannte Form.
- `adr/0031` §7.2, Spalte „Prüfschritt“: `elevation` nannte dort `normalize`; nach F1 = 1 gilt `reproject`. Nachtrag im ADR eingetragen (28.11.2026).
- `backend/catalog/profiles/README.md` nennt den neuen Schlüssel `check_step`.
- M5-Plan §6.2, Zeile V1–V9: V3 mit Draft-PR.
- **Neue kleine Aufgabe aus dem Nebenbefund (Otto, 28.11.2026):** Eine Kachel nur mit `asset=…`, ohne `rescale` und `colormap_name`, ist bei float32-Rastern (Höhenmodelle, MeteoSchweiz) ganz durchsichtig: Die Wandlung nach PNG streckt nicht, und die Maske wird leer (§10, gemessen am 28.11.2026). Zu klären und zu beheben in einer eigenen Aufgabe: was eine Kachel ohne Darstellungsparameter zeigen soll (z. B. die Standard-Visualisierung des Eintrags) und ob die Maske dabei verloren gehen darf. Die Prüfungen von V3 fragen bis dahin mit den Parametern der Standard-Visualisierung, wie der Viewer.
  - **Erledigt (28.11.2026, `adr/0041`):** Eine Kachel ohne Angaben nimmt den Standard-Look der Registry; die Maske geht dabei nicht verloren.
  - **Folge (Otto, 29.11.2026):** Bänder mit gemessenem Look (z. B. Sentinel-2 `blue`, Sentinel-1 `vh`) bleiben ohne Angaben vorerst, wie sie sind; das Lesen ihres Bereichs über die Statistik kommt mit der API in M6.

---

## 7. Umfang und Schnitt

Zwei Draft-PRs, der zweite auf dem ersten:

| PR | Inhalt | Schätzung [A] |
|---|---|---|
| **1** | Plan und Logzeile; Fixture-Beschreibungen der fünf Einträge; `synthetic_raster.py` mit Leser und Prüfung; `check_step` im Profil; Kette und Job darauf umgestellt; die vier `mini_*`-Module entfernt; `test_fixture_descriptions.py` | +450 / −400 (davon ~130 Daten, ~290 gelöschte Module) |
| **2** | `test_entry_checks.py` (Collection, Kachel mit Pixeln, Statistik, Fehlerfälle); feste ID-Listen ersetzt (§4.3); Messung „neuer Eintrag“ wiederholt | +350 / −120 |

Beide liegen mit Löschungen über dem Richtwert von 400 Zeilen; ohne Löschungen und Daten darunter.

---

## 8. Nachweis Fall 11

Am Ende von PR 2 wiederhole ich die Messung aus §2.1 mit denselben zwei Probe-Einträgen, diesmal je mit eigener Fixture-Beschreibung, und lasse dieselben Tests laufen. Erwartet: rot nur Punkt 10 (Live-Smoke, V4) und `test_process_fixtures.py` (fehlende erzeugte Prozess-Fixture, eine eigene Datei). Das Ergebnis steht in §10. Die Probe-Dateien kommen nicht ins Repo.

---

## 9. Fragen an Otto

**F1 — Prüfschritt je Profil (§4.1)?**
1. Neuer Schlüssel `check_step` (`op`, `op_version`) in der Profil-Datei; die Parameter leitet der Test aus dem Eintrag ab. `elevation` = `reproject` wie heute (prüft den Weg aus LV95 und LAEA, die häufigste Fehlerquelle bei Landesmodellen), `land-cover` = `mask` **(Empfehlung)**
2. wie 1, aber `elevation` = `normalize` wie in der Tabelle von `adr/0031` §7.2
3. Prüfschritt in der Fixture-Beschreibung je Eintrag statt im Profil

**F2 — Welche Einträge bekommen eine Fixture-Beschreibung, welche `mini_*`-Module entfallen (§4.4)?**
1. Pflicht für jeden Eintrag mit Profil; die vier Datensatz-Module entfallen. Einträge ohne Profil behalten die Format-Module, die auch rund 60 Reader- und API-Tests nutzen **(Empfehlung)**
2. Beschreibung für jeden vollen Eintrag, auch Sentinel-1/-2 und MeteoSchweiz; dafür müsste der Generator GCP-Raster, Zarr und NetCDF schreiben (deutlich mehr als zwei PRs)
3. wie 1, aber die vier Module bleiben als dünne Hülle über der Beschreibung

**F3 — Prüfsummen-Test aus V2 (V2 F3 = 1: „bleibt bis V3“)?**
1. mit V3 entfernen; „Felder ohne Wirkung“ und die allgemeinen Prüfungen bleiben **(Empfehlung)**
2. behalten, aber nur über die fünf Einträge seiner Tabelle, so dass ein neuer Eintrag ihn nicht berührt

**F4 — Checklistenpunkt 10 (Live-Smoke) bis V4?**
1. unverändert; bis V4 braucht ein neuer Eintrag weiter ein Modul in `tests_live` und eine Zeile in `.github/`, Fall 11 ist erst mit V4 ganz erreicht **(Empfehlung)**
2. Einträge mit Profil bis V4 von Punkt 10 ausnehmen (`NOT_YET_CHECKED`); senkt die Prüfung für diese Zeit

**F5 — Was heißt „Statistik“ (§4.2)?**
1. beides: `/statistics` des Tilers auf dem Standard-Asset und die Statistik im Ergebnis des Jobs **(Empfehlung)**
2. nur das Ergebnis des Jobs (`adr/0031` §6.3 Schritt 4)

**F6 — Fehlerfälle je Eintrag aus `adr/0031` §10.2 schon in V3 (§4.2)?**
1. ja, alle fünf, offline **(Empfehlung)**
2. nur Kette, Job, Statistik; Fehlerfälle als eigene Aufgabe

## 9a. Antworten Otto (28.11.2026)

F1–F6 = 1, wie umgesetzt. Dazu: Nachtrag zu `adr/0031` §7.2 (`elevation`: `reproject` statt `normalize`) eingetragen; der Nebenbefund aus §10 wird eine eigene kleine Aufgabe (§6).

---

## 10. Umsetzung (28.11.2026)

Umgesetzt nach den Empfehlungen F1–F6 in zwei Draft-PRs: [#444](https://github.com/oscipal/earthX/pull/444) (Teil 1) und [#447](https://github.com/oscipal/earthX/pull/447) (Teil 2, auf dem Branch von #444).

**Teil 1**
- `check_step` im Profil (`catalog/profiles.py`, beide Profile, README); der Leser verlangt `op` und `op_version`, ob der Operator existiert, prüft der Test.
- `backend/tests/fixtures/synthetic/` mit README und den Beschreibungen der fünf Einträge; Werte und `seed` wie in den alten Modulen, die Größe teils auf ein Vielfaches der Kachelgröße gerundet (48 bzw. 64 Pixel).
- `tests/catalog/synthetic_raster.py`: Leser, Prüfung gegen den Eintrag, Schreiben des COG, Naht zum Reader.
- `synthetic_chain.py`: Einträge mit Beschreibung laufen über `_build_described`; je Adapter (`cop-dem-bucket`, `esa-worldcover-bucket`, `fsdi-stac-v1`, `bev-atom`) bleibt nur die synthetische Quelle (`DESCRIBED_SOURCES`). Die AOI des Zuschnitts ist allgemein (`download_aoi`, höchstens 1000 Pixel der Auflösung je Seite, statt der 2000 aus §4.1, weil das Raster der Beschreibung grob ist und mehr nur Zeit kostet).
- `test_onboarding_processing.py`: ein Szenario `_described`; `OPERATOR_FOR` hält nur noch die fünf Einträge ohne Profil.
- `mini_dem`, `mini_worldcover`, `mini_lv95`, `mini_laea` gelöscht.

**Teil 2**
- `tests/catalog/test_entry_checks.py`: Collection je Eintrag über `pystac`; Kachel der Standard-Visualisierung mit sichtbaren Pixeln; Kachel außerhalb des Items `404` mit der leeren Antwort statt `500`; `/statistics` mit gültigen Pixeln und, bei Beschreibung, Werten im beschriebenen Bereich; abgeschaltete Operatoren abgelehnt; `band_math` ohne Capability bzw. mit fremdem Band von `accept_order` abgelehnt; `bilinear` ohne `interpolation` abgelehnt; `datetime` ohne Zeitachse ignoriert.
- Statistik des Job-Ergebnisses: Link 5 in `test_onboarding_processing.py` verlangt je Band `count > 0` und `minimum <= maximum`.
- Feste ID-Listen ersetzt (§4.3): `test_asset_bands.py`, `test_source_asset_keys_and_states.py`, `test_profiles.py` (Prüfsummen-Test entfernt), `test_terrain.py`, `test_overview_build.py`, `test_startup.py`.

**Nachweis Fall 11 [M] (§8):** dieselben zwei Probe-Einträge wie in §2.1, je mit eigener Fixture-Beschreibung (Kopie mit neuer ID), derselbe Testumfang (`backend/tests/catalog`, `backend/tests/earthx`, Testdateien direkt unter `backend/tests/`): 15 352 grün, 5 rot, 14,5 min. Rot sind nur `test_every_registry_entry_is_covered_by_the_live_smoke` (Punkt 10, V4) und vier Tests in `test_process_fixtures.py`, weil die erzeugte Prozess-Fixture der Probe fehlt (eigene Datei, `scripts/write-process-fixtures.py`). Keine gemeinsame Testdatei ist mehr rot; vor V3 waren es 19 Tests in neun Dateien. Die Kette prüfte die Probe dabei gegen ihr eigenes Raster. Die Probe-Dateien sind gelöscht.

**Nebenbefund [M]:** Eine Kachel nur mit `asset=…`, ohne `rescale` und `colormap_name`, ist bei den float32-Höhenmodellen und MeteoSchweiz ganz durchsichtig (PNG-Wandlung ohne Streckung). Die bisherige Kette prüfte nur `200` und PNG und bemerkte das nicht. Die neue Prüfung fragt deshalb mit den Parametern der Standard-Visualisierung, wie der Viewer. Was die Kachel ohne Parameter zeigen soll, klärt eine eigene kleine Aufgabe (Otto, 28.11.2026; §6); V3 ändert am Tiler nichts.
