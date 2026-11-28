# V8 — Profil `meteo-grid`: Bericht und Fragen

**Status (28.11.2026):** umgesetzt im Draft-PR [#450](https://github.com/oscipal/earthX/pull/450); Fragen F1 und F2 beantwortet (Otto, 28.11.2026: beide = 1, §8a), wie umgesetzt.
**Aufgabe:** Vorarbeit V8 aus `adr/0031` §12, nur das Profil `meteo-grid`; Auftrag von Otto vom 28.11.2026. **Stufe A** (`adr/0031` §12, „A je Profil“), deshalb kein Plan-Zwischenschritt, sondern dieser Bericht.
**Grundlagen:** `adr/0031` §7.1, §7.2, §8, §10.2; `docs/plans/m5/v2-profile.md` (Form, Klassen der Felder); `docs/plans/m5/v3-allgemeine-pruefungen.md` (`check_step`, Fixture-Beschreibungen); V6 (`docs/plans/m5/v6-warteschlange.md`, offener Draft-PR [#446](https://github.com/oscipal/earthX/pull/446), noch nicht auf `main`).

Belegstufen wie in `adr/0031`: **P** am Quelltext gelesen, **M** in dieser Sitzung gemessen (lokal, ohne Netz), **A** eigene Ableitung.

---

## 1. Was sich ändert

- `backend/catalog/profiles/meteo-grid.yaml`, abgeleitet aus `meteoswiss-daily-1km` und `meteoswiss-daily-precip-1km`.
- Beide Einträge nennen `profile: meteo-grid`; der Niederschlagseintrag führt drei Abweichungen (§2). Sonst ändert sich an ihnen nichts.
- Je Eintrag eine Fixture-Beschreibung unter `backend/tests/fixtures/synthetic/`. Dafür kann die Beschreibung jetzt auch das Gitter eines Tages in einer NetCDF-Datei beschreiben (§4).
- Außer Doku ändert sich nichts außerhalb von `backend/tests/`, `backend/catalog/profiles/` und den beiden Einträgen. Kein Adapter, kein Operator; `.github/`, `.claude/` und `CLAUDE.md` bleiben unberührt.

## 2. Ableitung [M]

Alle Profil-Felder der beiden Einträge nebeneinandergelegt (`catalog.profiles.entry_fields`, wie in V2): Sie gleichen sich bis auf drei Blätter.

| Feld | `meteoswiss-daily-1km` (Profilwert) | `meteoswiss-daily-precip-1km` (Abweichung) |
|---|---|---|
| `default_render.title` | Daily mean temperature | Daily precipitation |
| `default_render.rescale` | −20 bis 30 | 0 bis 50 |
| `default_render.colormap_name` | `rdbu_r` | `blues` |

- Alles andere ist in beiden gleich und steht deshalb im Profil: `capabilities` (Zeitachse, `band_math`, `value_masking`, `interpolation`, `reprojection`, `normalization`; kein `masking`, kein `terrain`), `viewer` (Zoom 0 bis 12, eigene Pyramide), `updates` (täglich, vorläufig und final), `coverage.provider: fixed-grid`, `data_class: raster-time-series`, `format: netcdf-refs`.
- Bei zwei Vorbildern gilt wie in V2: Jeder Profilwert wird von mindestens einem Vorbild ohne Abweichung gehalten. Die drei Werte oben stammen vom Temperatureintrag, weil er in `derived_from` zuerst steht.
- **Grenze der Ableitung [A]:** Beide Vorbilder sind Gitter derselben Quelle (MeteoSchweiz, ein Adapter, ein Host), wie bei `land-cover` zwei Fassungen eines Produkts. Ein Gitter eines anderen Herausgebers wird bei Zoom und Takt vermutlich abweichen; das zeigt dann seine Abweichungsliste. Das Profil ist eine Vorlage für diese Art, nicht ihr Beleg.
- **Verhalten unverändert [M]:** SHA-256 der Collection-JSON, der einfachen Daten ohne `profile` und `deviations` und des Suchtexts beider Einträge, gemessen auf `main` (0bbc104) und auf dem Branch: gleich.

## 3. Prüfschritt (`check_step`)

`reproject`, Version 2: aus LV95 durch die Chunk-Referenzen der NetCDF-Datei nach UTM 32N. Das ist der Schritt, den beide Einträge in Checklistenpunkt 9 schon vorher liefen (Zeile in `OPERATOR_FOR`, M5-11 PR 2); die Zeile entfällt, `OPERATOR_FOR` hält nur noch Einträge ohne Profil. Die Parameter sind wie bei `elevation` das feste Zielgitter des Tests.

`adr/0031` §7.2 nennt für `meteo-grid` den Prüfschritt `value_masking`. Das ist Frage F1 (§8).

## 4. Fixture-Beschreibung für ein NetCDF-Gitter

V3 F2 hatte die NetCDF-Einträge ausgenommen, weil der Generator nur COG schrieb. Mit einem Profil für sie verlangt der Test „jeder Eintrag mit Profil hat eine Beschreibung“ eine. Der Generator schreibt jetzt auch das Gitter eines Tages:

- **Form:** `raster` hat entweder `size`, `blocksize`, `compress` (gekacheltes COG) oder `columns` und `rows` (Gitter). Beides zugleich, keins davon oder ein Schlüssel der anderen Form ist ein Fehler. `item.datetime` ist der Tag der Datei und beim Gitter Pflicht.
- **Beschränkungen des Gitters:** LV95, Zellen gleicher Größe, Datentyp `float32`, `values` und `nodata` gesetzt, kein `scale`, `offset`, `area_or_point`, keine Klassen. Das sind die Dateien von MeteoSchweiz (`adr/0029` §3), nicht mehr.
- **Schreiben:** `synthetic_raster.write_grid` ruft `mini_netcdf.build` mit Variablenname (der Asset-Schlüssel), Füllwert, Südwestecke und Zellgröße aus der Beschreibung auf. Dafür bekam `build` fünf neue Parameter mit den bisherigen Werten als Vorgabe. Mit den Vorgaben schreibt es dieselben Bytes wie auf `main` [M, SHA-256 dreier Aufrufe: einfach, mit zlib und Shuffle, mit `time_bnds`].
- **Prüfung gegen den Eintrag:** Die Form des Rasters muss zum Format des Eintrags passen (`cog` gekachelt, `netcdf-refs` Gitter); sonst Befund.
- **Kette und Job:** `synthetic_chain` schreibt die Datei aus der Beschreibung in ein Archiv (`mini_archive`), und das Item entsteht durch die echte Materialisierung, wie bisher. `_netcdf_day` und `_build_meteoswiss` mit festem Gitter entfallen; `test_asset_bands.py` baut das Item jedes beschriebenen Eintrags über dieselbe Funktion, ohne die beiden Einträge beim Namen zu nennen.
- Die Prüfungen aus V3, die ein Raster brauchen (Kachel mit sichtbaren Pixeln, `/statistics` innerhalb von `values`, Job, fremdes Band, `bilinear`), laufen damit für beide Einträge über ihre Beschreibung; die zu abgeschalteten Operatoren und zu `datetime` lesen nur den Eintrag. Ein dritter Eintrag dieser Art braucht keine Änderung an gemeinsamen Dateien, solange er den Adapter `meteoswiss-grid` nutzt und seine Größe schon in `meteoswiss_grid.PRODUCTS` (Produktivcode) steht; eine neue Größe oder ein anderer Adapter ist Vorarbeit (`adr/0031` §9 Fall 2).

## 5. Warteschlange [M]

Gerechnet mit `python -m earthx.discovery.queue` aus dem Draft-PR #446 (Kopf `31d8b10`), weil es V6 auf `main` noch nicht gibt. Dazu liegen das neue Profil und die beiden Einträge in einem Wegwerf-Checkout von #446; dessen Dateien habe ich nicht geändert. Ohne und mit dem Profil gibt die Warteschlange Zeichen für Zeichen dasselbe aus.

| | Zahl |
|---|---|
| Kandidaten | 45 (6 `fsdi-stac`, 19 `govdata`, 20 `opendata-swiss`) |
| **voller Weg** | **0** |
| angehalten (Lizenz, Konto, `hold`) | 0 |
| gelistet | 45 |
| Grund Profil („no profile for category …“) | 45 |
| Grund Adapter (`govdata`, `opendata-swiss`) | 39 |
| Grund Format (HDF5 20, GeoTIFF ohne COG-Aufbau 1) | 21 |
| Grund Reihe | 33 |

- **Warum sich nichts ändert:** Die Warteschlange wählt das Profil nach der Kategorie des Kandidaten. `meteo-grid` hat `weather_climate`; kein Kandidat trägt sie. Die Kategorien sind `infrastructure` 19, `boundaries` 16, `other` 6, `nature` 3, `population` 1; alle sechs FSDI-Kandidaten stehen auf `other`.
- **Der einzige MeteoSchweiz-Kandidat** ist `ch.meteoschweiz.ogd-climate-normals-grid` (Klimanormen, Monats- und Jahresgitter). Mit `onboarding.profile: meteo-grid` von Hand (nur im Wegwerf-Checkout probiert) fiele der Grund Profil weg. Es bliebe das Format: HDF5 liest ein voller Eintrag nur über Chunk-Referenzen eines eigenen Adapters, und `meteoswiss-grid` kennt nur die Tagesprodukte (`PRODUCTS`). Dazu meldet Verify „no CRS“ (der Dateiname nennt ein Längen-Breiten-Gitter). Der Weg wäre also Vorarbeit der Stufe B (Adapter), kein Onboarding.
- **Was am nächsten am vollen Weg ist:** Vier FSDI-Kandidaten sind COG, haben einen Adapter und warten nur noch auf ein Profil: `ch.agroscope.fokuskarte-voegel`, `ch.bafu.luftreinhaltung-stickstoff_kritischer_eintrag`, `ch.are.solaranlagen-schutzinteressen`, `ch.swisstopo.pixelkarte-farbe-pk25.noscale`. `ch.are.siedlung` hat zusätzlich das falsche Format.

## 6. Ein zweites Profil für die FSDI-Kandidaten? [A, nach Proben und Registry gelesen]

**Nein, aus vorhandenen Einträgen lässt sich keines mit zwei Vorbildern ableiten.** `adr/0031` §7.2 verlangt für die Automatik zwei Vorbilder. Die Registry hat neun Einträge: `elevation` 3, `land-cover` 2, `meteo-grid` 2, dazu Sentinel-1 und Sentinel-2 je 1 ohne Profil. Die vier Kandidaten im Einzelnen:

| Kandidat | Was die Probe zeigt | Nächstes Profil | Was fehlt |
|---|---|---|---|
| Stickstoffeintrag (`…stickstoff_kritischer_eintrag`) | float32-COG, 380 × 250 Pixel (rund 129 KB), ein Item je Jahr (1990 bis 2020, sechs Stände), keine Übersichten | `continuous-product` (§7.2: „nach dem ersten Eintrag von Hand“) | Kein Eintrag der Registry ist ein stetiges Produkt ohne Höhe. `elevation` ist das Nächste (float32-COG), unterscheidet sich aber in Kategorie, `terrain`, Zeitachse und Zoom; es wäre ein Profil mit fast nur Abweichungen. Dazu fehlen in der Probe die Einheit und die Bedeutung des Werts |
| Siedlung (`ch.are.siedlung`) | uint8, binär, je Jahr eine Datei (1919 ff.), GeoTIFF ohne Kacheln und Übersichten | `land-cover` mit Abweichungen in Zeitachse, `data_class`, `updates`, `format` | Ein voller Eintrag liest nur COG; ohne Konvertierung (neuer Reader, Stufe B) hilft kein Profil. Dazu keine Legende in der Probe |
| Landeskarte (`…pixelkarte-farbe-pk25.noscale`) | ein Band uint8 im COG, drei Assets je Kartenblatt (`kgrs`, `komb`, `krel`), Items nach Jahr und Blatt (1984 ff.) | `orthophoto` (§7.2: „nach dem ersten Eintrag von Hand“) | Kein Bildeintrag in der Registry. Ob ein Blatt mehrere Stände hat, zeigt die Probe nicht; wenn ja, braucht es eine Regel (`adr/0031` §9 Fall 8). Eine Karte als Bild ist eine Anzeige, kein Rechnen; wie ein Band uint8 als Farbbild durch den Tiler läuft (Palette oder Grau), ist nicht belegt |
| Vogel-Fokuskarte (`…fokuskarte-voegel`) | uint8-COG, Nodata 255, ein Stand | strukturell `land-cover` (statische Karte in COG) | Das Profil gibt es schon. Es fehlt, ob die Werte Klassen oder eine Skala sind: Die Probe hat keine `classification:classes` und keine Beschreibung der Werte. Ohne das bleibt die Zuordnung geraten (`mask.classes`, Farben, Kategorie) |

**Was für ein zweites Profil fehlt, in dieser Reihenfolge [A]:**

1. Ein erster Eintrag von Hand (Stufe B) je Art, `continuous-product` und Bildkarte; ein Profil entsteht erst aus mindestens einem, die Automatik nutzt es ab zwei (§7.2). Das billigste Vorbild wäre der Stickstoffeintrag (rund 129 KB je Jahr, Adapter `fsdi-stac` vorhanden), sobald seine Einheit geklärt ist.
2. Die Quelle der Einheit und der Legende. Ob die Harvest-Probe sie aus der Quelle holen kann (STAC-Erweiterungen, Beschreibung), ist eine Frage an Verify, nicht an das Profil.
3. Die Profilwahl der Warteschlange: Sie geht nach der Kategorie des gelisteten Eintrags, und der steht bei allen FSDI-Kandidaten auf `other`. Entweder trägt der Lauf `onboarding.profile` ein (V6 §3 sieht das vor), oder die Kategorie kommt besser aus dem Harvest.

## 7. Prüfungen

Nacheinander gelaufen, nie zwei zugleich; die volle Suite prüft die CI.

| Lauf | Ergebnis |
|---|---|
| `pytest backend/tests/catalog` und `backend/tests/earthx/adapters/test_asset_bands.py` | 3168 grün |
| alle Testdateien, die `mini_netcdf` nutzen (Reader, Discovery, API, Processing, Probe), dazu `integration/test_materialize_meteoswiss.py` (Postgres), `test_decision_log_format.py`, `test_plans_layout.py`, `test_module_boundaries.py`, `test_image_catalog_entries.py` | 350 grün |
| `ruff check backend` | ohne Befund |
| `lint-imports` (mit `PYTHONPATH=backend`) | 17 Verträge eingehalten |

`reviewer` ist über den Diff gelaufen: keine Blocker; seine Befunde (toter Parameter `units`, veraltete Sätze, fehlende Fehlerfälle, Zeitzone von `item.datetime`, zwei falsche Aussagen im Profilkommentar und hier) sind eingearbeitet. Der PR liegt mit rund 560 geänderten Zeilen außerhalb der Doku über dem Richtwert von 400; davon sind 85 Zeilen Profil und 40 Zeilen Beschreibungen Daten, und die Löschungen des Szenarios `_netcdf_day` stehen dagegen.

## 8. Fragen an Otto

**F1 — Prüfschritt von `meteo-grid` (§3)?**
1. `reproject` Version 2, wie beide Einträge ihn heute laufen. `adr/0031` §7.2 bekommt einen Nachtrag, wie V3 ihn für `elevation` eingetragen hat **(Empfehlung)**
2. `mask_values` Version 1, wie die Tabelle in §7.2 („`value_masking`“) es nennt. Dann braucht `check_params` einen Zweig, und die Reprojektion aus LV95 durch die Chunk-Referenzen wird bei Punkt 9 nicht mehr geprüft

**F2 — Titel, Stretch und Farben (`default_render.title`, `.rescale`, `.colormap_name`, §2)?**
1. Bleiben Profil-Felder (V2 F1). Jede weitere Größe (Wind, Strahlung) führt diese drei Abweichungen **(Empfehlung: ändert V2 nicht)**
2. Werden Datensatz-Felder, weil sie der Größe folgen (`adr/0031` §7.2: „Colormap je Größe“). Dann entfallen die Abweichung `default_render.rescale` von `bev-als-dgm` und die drei des Niederschlagseintrags, und die Profile `elevation`, `land-cover` und `meteo-grid` verlieren diese Blätter; das ändert zwei Abweichungslisten und drei Profile, nicht das Verhalten

## 8a. Antworten Otto (28.11.2026)

F1 = 1, F2 = 1, wie umgesetzt. Der Nachtrag in `adr/0031` §7.2 gilt damit.
