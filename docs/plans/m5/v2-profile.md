# V2 — Profile `elevation` und `land-cover`: Plan-Schritt

**Status (28.11.2026):** Plan angenommen (Otto, 28.11.2026: F1–F5 = 1, §9a); umgesetzt im selben Draft-PR [#443](https://github.com/oscipal/earthX/pull/443) nach den Empfehlungen (§10).
**Aufgabe:** Vorarbeit V2 aus `adr/0031` §12, Auftrag von Otto vom 28.11.2026. **Stufe B.** Rahmen `docs/plans/m5/m5-discovery-und-suche.md` §6.2 (Zeile „V1–V9“). Voraussetzung M5-08 ist gemergt.
**Grundlagen:** `adr/0031` §7.1 (Form PR1, F7 = 1), §7.2 (Arten, was ein Profil nie setzt), §10.2 Zeile 7 (Profiltreue), §13 (Fehler in Menge); `adr/0039` §3, §6, §8.2 (angenommen am 28.11.2026, gemergt mit [#441](https://github.com/oscipal/earthX/pull/441) während dieser Sitzung); `KLAERUNGEN.md` B10, B13.

Belegstufen wie in `adr/0031`: **P** am Quelltext gelesen (Stand `main` f0b6d31), **M** in dieser Sitzung gemessen (lokal, ohne Netz), **A** eigene Ableitung.

---

## 1. Ziel

1. Zwei Profile unter `backend/catalog/profiles/`: `elevation.yaml` und `land-cover.yaml`, abgeleitet aus den vollen Einträgen `cop-dem-glo-30`, `swissalti3d`, `bev-als-dgm` bzw. `esa-worldcover-2020`, `esa-worldcover-2021`.
2. Zwei neue Felder im Eintrag: `profile` (Name des Profils) und `deviations` (Liste aus `field` und `reason`).
3. Ein Profiltreue-Test: Jedes Profil-Feld eines Eintrags gleicht dem Profil oder steht in `deviations`. Eine Änderung am Profil macht den Test für jeden Eintrag rot, der das Feld nicht als Abweichung führt.
4. Die fünf Einträge nennen ihr Profil. Ihr Verhalten ändert sich nicht. Ein Test belegt das: gleiche Collection-JSON, gleiche Felder und gleicher Suchtext wie auf `main` vor V2.

**Nicht in V2:** allgemeine Prüfungen je Eintrag und Fixture-Beschreibungen (V3), weitere Profile (V8), die Warteschlange und das Füllen von `profile` in den Kandidaten (V1, V6), Anzeige-Profile nach `adr/0039` (A2, A3, A6).

---

## 2. Ausgangslage [P, M]

- **Einträge:** je eine YAML unter `backend/catalog/datasets/`. `catalog.entry_files` liest sie streng in `DatasetConfig` (pydantic, `extra="forbid"`). Ein Feld `profile` gibt es nicht. Der Name `PROFILES` in `catalog/datasets.py` meint die Instanz-Profile `local`/`ci`/`cloud` (`EARTHX_PROFILE`, `adr/0024` R5). Das ist etwas anderes; der Plan behält trotzdem den Feldnamen `profile` aus `adr/0031`.
- **Collection:** `catalog.collection.to_stac_collection` baut die JSON Feld für Feld, ohne die Dataclass allgemein zu serialisieren. Ein neues Feld erscheint dort nur, wenn jemand es einträgt.
- **Image:** Das `Dockerfile` kopiert aus `catalog/` nur einzelne Dateien und Ordner. Ein neuer Ordner `profiles/` kommt also nicht ins Image.
- **Vergleich der Vorbilder [M]:** Alle Blätter der fünf Einträge habe ich nebeneinandergelegt (Skript nur in der Sitzung).
  - Die beiden WorldCover-Einträge unterscheiden sich nur in Datensatz-Feldern (Titel, Beschreibung, DOI, Zeit, `source`, Attribution).
  - Bei den drei Höhenmodellen unterscheiden sich außerdem `viewer.min_zoom`, `viewer.max_zoom`, `viewer.overview*`, `viewer.group_by`, `default_render.rescale`, `coverage.max_geotile_level` und die Bandnamen (`data` gegenüber `dtm`, auch in `step_presets[].params.bands`).

---

## 3. Felder: drei Klassen

Grundlage ist `adr/0031` §7.1 und §7.2. Die Liste steht im Code an einer Stelle (`catalog/profiles.py`). Ein Test verlangt, dass jedes Feld von `DatasetConfig` in genau einer Klasse steht. Ein neues Registry-Feld erzwingt so eine Entscheidung und rutscht nicht still in eine Klasse.

| Klasse | Felder | Herkunft |
|---|---|---|
| **Datensatz-Feld** (`adr/0031` §7.1, wörtlich) | `dataset_id`, `title`, `description`, `keywords`, `providers`, `gsd`, `doi`, `citation`, `spatial_extent`, `temporal_extent`, `license`, `access`, `source`, `coverage.typical_footprint_km`, `band_units`, `band_descriptions`, `mask.classes` | ADR |
| **Datensatz-Feld, Auslegung** (F1) | Bandnamen: `band_classes`, `band_looks`, `band_scaling`, `auxiliary_assets`, `default_render.assets`, `mask.asset`, `mask.band`, `step_presets[].params.bands`; Legende der Quelle: `mask.note`, `mask.reference`; abgeleitet: `coverage.max_geotile_level` (folgt aus dem Fußabdruck, `_check_coverage`), `viewer.group_by`, `viewer.results_group_by` (folgen daraus, wie der Adapter die Zeit stempelt); Texte der Quelle: `limitations`, `notices`; Verweis: `also_listed_as` | Vorschlag |
| **Nie aus dem Profil** (`adr/0031` §7.2) | `legal_status`, dazu `legal_note` (Auslegung); Lizenz, `access.account`, Hosts, `data_region` und `item_states` liegen schon in `license`, `access` und `source` | ADR |
| **Profil-Feld** | alles andere: `category`, `data_class`, `format`, `georeferencing`, `line_times`, `capabilities`, `coverage.provider`, `default_render` (ohne `assets`), `viewer` (ohne `group_by`), `health`, `updates`, `maturity`, `zarr`, `mask` (ohne die Felder oben), `search_filters`, `search_capabilities`, `index_presets`, `true_color`, `composite_presets`, `step_presets` (ohne Bänder) | — |

`profile` und `deviations` selbst gehören in keine Klasse; der Vergleich lässt sie aus.

**Warum Zoomstufen Profil-Felder bleiben [A]:** `min_zoom` hängt am Kachelbudget, `max_zoom` an der Auflösung. Beides ist eine Wahl, die Otto im Onboarding-Bericht sehen soll. Als Abweichung mit Grund steht sie dort.

---

## 4. Form

### 4.1 Profil-Datei

```yaml
profile: elevation          # = Dateiname
way: full                   # voller Weg (adr/0039 §3); adr/0039 bringt "display"
derived_from: [cop-dem-glo-30, swissalti3d, bev-als-dgm]
fields:                     # jedes Profil-Feld, keins mehr, keins weniger
  category: elevation
  capabilities: {roi: true, ...}
  viewer: {min_zoom: 9, ...}
  step_presets: [...]       # ohne params.bands
```

- Gelesen mit demselben strengen YAML-Leser wie die Einträge (`entry_files.read_yaml`): keine Anker, keine doppelten Schlüssel, YAML 1.2.
- Oberste Schlüssel genau `profile`, `way`, `derived_from`, `fields`.
- `fields` hält jedes Profil-Feld und kein Datensatz-Feld. Ein Pfad aus §3 (z. B. `viewer.group_by`) im Profil ist ein Fehler.
- Ein Profil enthält nichts, was es nicht aus einem Vorbild hat: Jeder Wert im Profil wird von mindestens einem Eintrag aus `derived_from` ohne Abweichung gehalten (`adr/0031` §7.2, „abgeleitet“). Damit ist auch jeder Wert gültig, ohne zweites Schema neben den Dataclasses.
- Jeder Eintrag aus `derived_from` nennt dieses Profil.

### 4.2 Felder im Eintrag

```yaml
profile: elevation
deviations:
- field: viewer.min_zoom
  reason: 0.5 m tiles of 1 km; z13 is the first level within the budget of 32 files per tile
```

- In `DatasetConfig` als `profile: str | None = None` und `deviations: tuple[ProfileDeviation, ...] = ()`. Die Vorgabewerte folgen dem Muster der späteren Felder (`band_classes`, `also_listed_as`). Einträge ohne Profil (Sentinel-1, Sentinel-2, MeteoSchweiz) und alle Python-Einträge der Tests bleiben unverändert.
- Prüfungen der Dataclass:
  - `deviations` nur mit `profile`;
  - `field` ist ein Pfad aus Namen mit Punkten;
  - jeder Pfad nur einmal und nicht unter einem anderen aufgeführt;
  - `reason` ist ein Satz in einer Zeile, nicht leer.
- In der YAML stehen beide direkt nach `category`, mit Kommentar.

### 4.3 Vergleich (Profiltreue)

Die Funktion arbeitet auf einfachen Daten (Mappings, Listen, Werte) und kennt `DatasetConfig` nicht. So kann sie später auch einen Anzeige-Block aus Postgres prüfen (§6).

1. Die einfachen Daten des Eintrags entstehen mit `to_plain`, aber ohne Weglassen von Vorgabewerten. Die Datensatz-Felder werden entfernt, bei `step_presets` je Element `params.bands`.
2. Profil und Eintrag werden rekursiv verglichen: Mappings über die Vereinigung ihrer Schlüssel, alles andere (Listen, Werte, `null`) als Ganzes.
3. Ein Pfad in `deviations` deckt alles darunter ab.
4. Befunde, je mit Eintrag und Pfad, nie mit Wert:
   - **differs:** Wert ungleich, kein `deviations`-Eintrag;
   - **stale deviation:** `deviations` nennt einen Pfad, an dem der Eintrag dem Profil gleicht (die Liste bleibt ehrlich);
   - **not a profile field:** `deviations` nennt ein Datensatz-Feld oder einen Pfad, den das Profil nicht hat;
   - **unknown profile:** `profile` nennt keine Datei.
5. Der Lader des Prozesses liest keine Profile. Profile liegen nicht im Image (F4); die Prüfung ist ein Test, wie `adr/0031` §7.1 sagt.

### 4.4 Profilwerte bei drei verschiedenen Werten

Bei `elevation` folgen die Werte dem regionalen Höhenmodell mit 1 m (`bev-als-dgm`), weil die nächsten Kandidaten Landesmodelle sind: `min_zoom` 9, `max_zoom` 19, `overview: substitute` mit GLO-30 (F2). Wo zwei von drei gleich sind, gilt die Mehrheit (`rescale` 0–5000 m). Daraus folgen acht Abweichungen [M]:

| Eintrag | Abweichungen |
|---|---|
| `cop-dem-glo-30` | `viewer.min_zoom` (7), `viewer.max_zoom` (15), `viewer.overview` (`pyramid`), `viewer.overview_resampling` (`average`), `viewer.overview_substitute` (keiner): globales Modell, eigene Pyramide |
| `swissalti3d` | `viewer.min_zoom` (13), `viewer.max_zoom` (20): Kacheln von 1 km und 0,5 m |
| `bev-als-dgm` | `default_render.rescale` (0–4000 m): höchster Punkt Österreichs unter 4000 m |
| `esa-worldcover-2020`, `-2021` | keine |

Den Grund übernimmt jede Abweichung aus dem Kommentar, der im Eintrag schon an der Stelle steht.

---

## 5. Tests

Neu ist `backend/tests/catalog/test_profiles.py`.

| Test | prüft |
|---|---|
| Profiltreue | jeder Eintrag der Registry mit `profile`: keine Befunde (`adr/0031` §10.2, Zeile 7) |
| Profiländerung sichtbar | je Profil und je Blatt: Wert im Profil verändert → jeder Eintrag des Profils ohne Abweichung an dem Pfad meldet genau diesen Pfad |
| abgeleitet | jeder Wert jedes Profils wird von mindestens einem Vorbild gehalten; jedes Vorbild nennt das Profil |
| Klassen vollständig | jedes Feld von `DatasetConfig` in genau einer Klasse aus §3 |
| Verhalten unverändert (vorher/nachher) | je Eintrag sha256 der Collection-JSON, der einfachen Daten ohne `profile`/`deviations` und des Suchtexts gleich den Werten von `main` f0b6d31 (vor V2 gemessen) (F3) |
| Felder ohne Wirkung | je Eintrag: Collection-JSON und Suchtext mit und ohne `profile`/`deviations` gleich |
| Fehlerfälle Profil-Datei | falscher Name, fremder Schlüssel, `way` unbekannt, Datensatz-Feld im Profil, Profil-Feld fehlt, Unterordner, `derived_from` leer, unbekannt oder ohne Verweis zurück, Wert ohne Vorbild |
| Fehlerfälle Eintrag | Abweichung ohne Profil, Pfad ungültig, doppelt oder verschachtelt, Grund leer oder mehrzeilig, veraltete Abweichung, Abweichung auf Datensatz-Feld oder unbekanntem Pfad, unbekanntes Profil; Fehlertext nennt nie einen Wert |

Laufen lasse ich `tests/catalog/`, `tests/test_module_boundaries.py` und `tests/test_image_catalog_entries.py`, dazu `ruff check backend` und `lint-imports`. Browser-Checks sind nicht betroffen: An API, Collection und Frontend ändert sich nichts (§1 Punkt 4).

---

## 6. Ausbau für `adr/0039` (Profile je Form)

`adr/0039` §8.2 sieht Profile je Form vor: `map-wms`, `map-wmts`, `map-ogcapi`, `vector-file`, `vector-service`, `raster-file`, abgelegt unter `backend/catalog/profiles/display/`. Sie füllen den **Anzeige-Block** eines gelisteten Eintrags in Postgres, keinen `DatasetConfig`. Das Format von V2 nimmt sie so auf:

| Was | in V2 | später nötig (Aufgabe) |
|---|---|---|
| Ablage | Profile des vollen Wegs direkt in `profiles/`; ein Unterordner ist ein Fehler mit dem Hinweis auf `adr/0039` | `profiles/display/` wird gelesen, `way: display` muss dort stehen, `way: full` nur oben (A2) |
| Schlüssel `way` | nur `full` | `display` (A2); bei weiteren Rastern des vollen Wegs (`raster-file` mit Kopie, `adr/0039` §6) bleibt `full` |
| Felder-Klassen | eine Tabelle für `full` (§3) | eine Tabelle je `way`; für `display` aus dem Anzeige-Block von A1 (`kind`, `endpoint`, `layer` … als Datensatz-Felder; `min_zoom`, `max_zoom`, Stil-Regeln als Profil-Felder) |
| `derived_from` | Pflicht, nicht leer | für `display` darf es leer sein: Ein Profil je Form beschreibt ein Protokoll, keine Vorbilder |
| Erkennen | — | neue Schlüssel `recognizes` (Dienst und Version, Signatur, Endung) und `probe` (was die Probe liest, Grenzen wie 2 MB), nur bei `way: display` |
| Vergleich | Funktion auf einfachen Daten (§4.3) | dieselbe Funktion prüft im Schritt `harvest-display` jeden Anzeige-Block gegen sein Profil, statt im Test über Dateien (A2) |
| Kartendienst, Vektor | — | erst mit A1 (Form des Blocks) und A3/A4 |

Bestehende Profile ändern sich dabei nicht; neu kommen nur Schlüssel und eine weitere Klassen-Tabelle.

---

## 7. Ausblick: Kandidaten für `elevation` und `land-cover`

Unter `backend/catalog/candidates/` liegen **45** Kandidaten: 6 FSDI, **19** GovData, 20 opendata.swiss [M, Dateien gezählt]. Die 44 im Auftrag waren ein Zählfehler (Otto, 28.11.2026).

Geprüft habe ich Titel, Beschreibung, Format und den TIFF-Kopf aus Verify. Ich binde nichts an.

| Kandidat | Quelle | passt zu | Befund | was den vollen Weg heute aufhält |
|---|---|---|---|---|
| `0aa745b8…` MNA Terrain Lac 2003 (5 m) | opendata.swiss (Genf) | `elevation` | COG float32, 1 Band, EPSG:2056; Seegrund-Modell | kein Adapter für opendata.swiss; Einheit und Vorzeichen (Höhe oder Tiefe) nicht belegt |
| `c8677b1b…` MNA Hauteur 2023 (0,2 m) | opendata.swiss (Genf) | `elevation`, mit Abweichungen | COG float32, 1 Band; Höhe über Gelände (Oberfläche minus Gelände), keine Geländehöhe | kein Adapter; rund 29 GB in einer Datei; Hillshade auf normierter Höhe fraglich |
| 4 × MNA Relief ombré (2014–2019), 2 × MNA Exposition (2005, 2019) | opendata.swiss (Genf) | keins | uint8-Schummerung bzw. Hangrichtung: aus Höhen abgeleitete Bilder, keine Höhen in m | kein Adapter; eher `continuous-product` oder Orthobild-ähnlich |
| `ch.are.siedlung` | FSDI | `land-cover`, unklar | GeoTIFF uint8, binäre Siedlungsmaske je Jahr, keine Legende belegt | kein COG (keine Kacheln, keine Übersichten); EPSG im Kopf leer |
| übrige 5 FSDI | FSDI | keins | Landeskarte (Bild), Schutzinteressen, Stickstoff, Vogel-Cluster, Klimanormalen (NetCDF) | Profil fehlt |
| 19 GovData | GovData | keins | Modelldaten (Windertrag, Ozeanmodell) in NetCDF/HDF5 | kein Adapter; Zeitreihen, kein Einzelraster |
| übrige 11 opendata.swiss | opendata.swiss | keins | Orthofotos, historische Karten, Klima- und Luftwerte | kein Adapter; `orthophoto` bzw. `meteo-grid` |

**Folge [A]:** Kein Kandidat passt heute auf den vollen Weg mit `elevation` oder `land-cover`, weil es für opendata.swiss keinen Adapter gibt. Am nächsten kommt `0aa745b8…`, sobald ein Adapter für Einzeldateien über HTTPS existiert und Einheit und Vorzeichen geklärt sind. Für `land-cover` gibt es keinen eindeutigen Kandidaten.

**Nebenbefund, nur berichtet:** Bei 28 Kandidaten nennt die Probe als STAC-Lizenz `proprietary`, während die Kandidaten-Datei die Lizenz nach Regel als `cleared` führt. Das ist vermutlich das Feld `license` der Quelle neben der Regel je Herausgeber. Bewerten muss das Otto. **Nachtrag (Otto, 28.11.2026):** Bei einer solchen Abweichung hält die Warteschlange den Kandidaten mit Notiz an (`adr/0031` §9 Fall 6), bis die Lizenz über den Link geklärt ist; vermerkt als Vorgabe für V6 im M5-Plan §6.2.

---

## 8. Umfang und Schnitt

Ein Draft-PR mit Plan und Umsetzung, in Commits:

1. Plan und Logzeile;
2. `ProfileDeviation` und die Felder in `DatasetConfig`;
3. `catalog/profiles.py` (Lesen, Klassen, Vergleich);
4. die beiden Profile;
5. Einträge umgestellt;
6. Tests.

Schätzung [A]: etwa 250 Zeilen Code, 150 Zeilen Profile (Daten), 300 Zeilen Tests, 40 Zeilen in den Einträgen. Damit liegt der PR über dem Richtwert von 400 Zeilen. Ein zweiter PR würde nur die Einträge abtrennen; die Tests brauchen aber beide Teile. Deshalb bleibt es bei einem PR.

---

## 9. Fragen an Otto

**F1 — Datensatz-Felder über `adr/0031` §7.1 hinaus (§3)?**
1. Bandnamen, Legende der Quelle, abgeleitete Felder (`max_geotile_level`, `group_by`), Texte der Quelle und `also_listed_as` zählen als Datensatz-Felder; `legal_note` wie `legal_status` **(Empfehlung)**
2. nur die Liste des ADR wörtlich; alles andere als Abweichung (rund 20 weitere Abweichungen bei den Höhenmodellen, z. B. jedes `step_presets` wegen `dtm` statt `data`)
3. wie 1, dazu `viewer.min_zoom`/`max_zoom` als Datensatz-Felder (dann nur noch vier Abweichungen)

**F2 — Werte des Profils `elevation`, wo alle drei Vorbilder verschieden sind (§4.4)?**
1. regionales Modell mit 1 m (`bev-als-dgm`): `min_zoom` 9, `max_zoom` 19, Ersatz GLO-30 **(Empfehlung)**
2. GLO-30: dann weichen `swissalti3d` und `bev-als-dgm` je in fünf Feldern ab
3. `swissalti3d`

**F3 — Test „Verhalten unverändert“ nach dem Merge?**
1. bleibt bis V3; ändert jemand einen der fünf Einträge bewusst, rechnet er die Prüfsumme mit dem Befehl im Test neu **(Empfehlung)**
2. mit V3 entfernen (der Test „Felder ohne Wirkung“ bleibt)
3. statt Prüfsummen die vollen JSON-Dateien als Fixture (rund 80 KB)

**F4 — Profile im Image und beim Start prüfen?**
1. nein: Profile lesen nur Tests und die Onboarding-Session; der Lader prüft `profile` nicht beim Start **(Empfehlung)**
2. ja: `profiles/` ins Image, der Lader prüft den Namen beim Start

**F5 — Ablage der Anzeige-Profile aus `adr/0039` (§6)?**
1. Unterordner `profiles/display/` mit `way: display`, wie `adr/0039` §8.2 es nennt; bis A2 lehnt der Leser Unterordner ab **(Empfehlung)**
2. eigener Ordner `display_profiles/` neben `profiles/`

## 9a. Antworten Otto (28.11.2026)

F1–F5 = 1, wie umgesetzt. Die Zahl der Kandidaten ist 45 (§7). Die Abweichung der Lizenzangaben wird eine Abbruchregel der Warteschlange in V6 (§7, Nachtrag).

---

## 10. Umsetzung (28.11.2026)

Die Empfehlungen F1–F5 sind umgesetzt. Ein anderes Votum ändert nur die Klassen-Tabelle in `catalog/profiles.py`, die Profile und die `deviations` der Einträge.

- **Code:**
  - `registry.py`: `ProfileDeviation`, Felder `profile` und `deviations`, Prüfung `_check_profile`;
  - `entry_files.to_plain(keep_defaults=…)`;
  - neues Modul `catalog/profiles.py`;
  - `.importlinter`: `earthx.catalog.profiles` in der Liste des Vertrags `runner`, wie jedes andere Modul von `catalog`. Das verschärft den Vertrag, es lockert ihn nicht.
- **Daten:** `backend/catalog/profiles/` mit `elevation.yaml`, `land-cover.yaml` und `README.md`. Die fünf Einträge haben `profile` und die acht Abweichungen aus §4.4.
- **Auslegung beim Bau:** Ein Eintrag ohne Abweichung lässt `deviations` weg, statt `deviations: []` zu schreiben. Die leere Liste ist der Vorgabewert, und eine Eintragsdatei schreibt keinen Vorgabewert aus (Rundlauf-Test in `test_entry_files.py`); ein Kommentar sagt, dass es keine gibt.
- **Beleg „Verhalten unverändert“ [M]:** Vor jeder Änderung habe ich auf `main` f0b6d31 die Prüfsummen gemessen, danach erneut. Collection-JSON, Felder ohne `profile`/`deviations` und Suchtext sind für alle fünf Einträge gleich.
- **Läufe** (nacheinander, nie zwei gleichzeitig), alle grün:
  - `pytest backend/tests/catalog`: 2947 Tests;
  - `test_module_boundaries.py`, `test_image_catalog_entries.py`, `test_import_linter_catches_violations.py`, `test_plans_layout.py`, `test_decision_log_format.py`;
  - `ruff check backend`;
  - `lint-imports` (17 Verträge eingehalten).
- **Browser-Checks:** keine; an API, Collection und Frontend ändert sich nichts.
