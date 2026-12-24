# ADR 0028 — Bandauswahl und Form beim Download eines Bildes

- **Status:** **Entwurf** (Claude, 2026-11-03, Aufgabe NM4-75, Stufe A).
  Otto hat am 2026-11-03 zu [#284](https://github.com/oscipal/earthX/pull/284)
  geantwortet: Form-Frage nur bei gemischten Auflösungen (§1), Ausgabe in der
  Projektion der Quelle (§2, ändert das Verhalten des bisherigen Zuschnitts),
  Masken wie umgesetzt, die übrigen Auslegungen in §3 ok. Die Nummer 0023 bis
  0027 ist für M5 reserviert; dieser ADR trägt deshalb 0028.
- **Aufgabe:** NM4-75 (Otto, 2026-11-03): „Download eines Bildes mit Wahl der
  Bänder und der Form“. Kein Plan-Dokument, der Auftragstext steht im
  Draft-PR.
- **Betrifft:** `backend/earthx/access/band_export.py` (neu),
  `access/download.py`, `access/crop_rules.py`, `api/tiler.py`,
  `api/intake.py`, `processing/recipe.py`, `processing/plan.py`,
  `processing/export.py`; Frontend `DownloadDialog` und die Download-Module.

## 1. Entscheidung

Der Download einer Szene oder eines Zuschnitts nimmt eine Bandauswahl und eine
Form entgegen. **Die Form wird nur gefragt, wenn die gewählten Bänder
verschiedene Auflösungen haben** (Otto, 03.11.2026): Haben alle dieselbe
Auflösung (auch ein einzelnes Band), kommen sie als ein mehrbandiges GeoTIFF
(`per_resolution`, `bands_<res>m.tif`, Bandbeschreibungen gesetzt). Bei gemischten
Auflösungen gibt es drei Formen:

| Form | Dateien | Umrechnung |
|---|---|---|
| `per_band` (Vorgabe) | je Band eine Datei, eigene Auflösung | keine |
| `per_resolution` | je vorkommender Auflösung eine mehrbandige Datei | keine |
| `multi_band` | eine mehrbandige Datei, gemeinsame Auflösung | feiner: `nearest`; gröber: Messwerte `average`, Klassenschicht `mode` |

Im ZIP liegen die Dateien in `exports/`, benannt nach Inhalt
(`B04_red_10m.tif`, `bands_20m.tif`), mehrbandige mit Bandbeschreibungen,
Skalierung und Offset als Dateitags. `exports/BANDS.txt` (Englisch) nennt je
Datei und Bandnummer Name, gängigen Namen, Wellenlänge, Auflösung (Quelle und
Export), Umrechnung, Datentyp, Skalierung, Offset, nodata und Einheit.

**Wege (Otto, Auftragstext 4):**

- Zuschnitt, alle Formen: synchron über `POST /collections/{dataset}/download`
  (`form`, `common_resolution`), bei zu großem Zuschnitt als Export-Job.
- Ganze Szene, `per_band`: im Browser aus der Quelle gestreamt (NM4-33), kein
  Byte über die Plattform.
- Ganze Szene, `per_resolution` und `multi_band`: als unsichtbarer Export-Job
  (wie der Index-Download #264), Größe vorher geschätzt.

## 2. Umsetzung

- **Ein Regelwerk, ein Lesemotor:** `access/band_export.py` hält Bandmetadaten
  (`BandMeta`), Dateipläne (`plan_files`), die Umrechnungsregel
  (`resampling_for`), den Blockleser (`StackReader`) und `BANDS.txt`. Der
  synchrone Zuschnitt (im Speicher) und der Export-Job (auf Platte) rufen
  dasselbe auf; ein Test hält ihre Dateien bitgleich.
- **Gitter (Otto, 03.11.2026): die Projektion der Quelle, nicht EPSG:4326.**
  `crop_rules.source_crop_grid` legt das Gitter in das CRS der Szenen (UTM), in
  deren Pixelgröße und auf deren Pixelraster; die Ausdehnung ist die Hüllbox
  von AOI ∩ Footprints in diesem CRS, nach außen auf das Raster gerundet. Ein
  Band in der Auflösung der Quelle ist damit eine reine Kopie ihrer Pixel
  (getestet). Die Dateien einer Auflösung liegen auf genau dem Gitter der
  `per_band`-Dateien dieser Auflösung; eine gemeinsame Auflösung ist dasselbe
  Raster mit größeren oder kleineren Pixeln (`pixel_scale`, vom Ursprung der
  Quelle aus). Nur Szenen in einem anderen CRS als dem der Gruppe (dem, in dem
  die meisten liegen; `mosaic_order` legt diese zuerst) werden mit `nearest`
  auf das Gitter umgerechnet; die Warnung wie in NM4-65 Teil 7 und ein Vermerk
  in `BANDS.txt` nennen das. **Das ändert das bisherige Verhalten des
  Zuschnitts** (bisher EPSG:4326 in der nativen Pixelgröße, `native_crop_grid`):
  Dateien, Masken und `recipe.json` liegen jetzt im CRS der Quelle. Unverändert
  in EPSG:4326 bleiben der Export-Job ohne `layout` (gespeicherte Rezepte, Hash
  und Bytes bleiben) und Quellen ohne Raster-Datensatz (Zarr).
- **Rezept:** `CropOutput.layout` (`form`, `resolution_m`), bei `None` nicht im
  Dump, der Hash bisheriger Rezepte bleibt. Ein Export ohne Fläche ist erlaubt,
  wenn er ein `layout` trägt: `api` nimmt die Vereinigung der Footprints
  („ganze Szene“). Ohne `layout` bleibt das Verhalten (flache Dateien) wie
  zuvor.
- **Bandtabelle des Dialogs:** `POST /collections/{dataset}/bands` (Szenen im Body)
  liefert Bänder, Vorwahl, Auflösung und Metadaten aus Items und Registry. Das
  Frontend liest keine Quelleigenschaft (`eo:…`, P10, `test_frontend_no_dataset_literals`)
  und hält keine Namensliste.
- **Bandmetadaten:** aus den Items (`eo:bands`, `raster:bands`, `gsd`) und der
  Registry (Einheit, Klassenschicht = `mask.asset`). Der Job bekommt sie als
  Teil der `Attachments` von `api`, weil der Kern keine Items kennt.
- **Schätzung:** `export_outputs` plant je Datei; `resampling` der Schätzung
  nennt bei `multi_band` die umgerechneten Bänder und bei mehreren UTM-Zonen die
  umgerechneten Szenen (Warnung wie NM4-65 Teil 7). `method` kennt dafür
  `average` und `mixed` neben `nearest`.

## 3. Auslegungen (gelten, bis Otto widerspricht)

1. **Vorwahl „alle Spektralbänder und SCL“:** Spektralband = das Item nennt eine
   Mittenwellenlänge (`eo:bands.center_wavelength`); dazu die Klassenschicht der
   Registry. Hat ein Datensatz kein solches Band (DEM), ist alles vorgewählt.
   Nicht vorgewählt, aber wählbar: Bänder ohne Wellenlänge (aot, wvp, cloud,
   snow). Die Hilfsbilder (`visual`, `preview`) bleiben draußen.
2. **Ausgabe-CRS:** entschieden (Otto, 03.11.2026), siehe §2 „Gitter“; hier
   stand zuerst die Auslegung EPSG:4326.
3. **Masken** (Otto: so lassen): zu jeder Datendatei gehört wie bisher eine
   Maskendatei (`<Name>_mask.tif`), auch bei der ganzen Szene (Maske = Footprint).
4. **Kein Auflösungsfaktor mehr** (Otto, Review 03.11.2026; ersetzt die Auslegung,
   der Faktor 1/2/4/10 bleibe bei „per band“): Der Dialog fragt nie nach einer
   gröberen Auflösung. Ein Export ist immer in der Auflösung der Quelle, bei
   „One multi-band file“ in der gewählten gemeinsamen Auflösung. Der Auftrag
   `POST …/download` trägt kein `resolution` mehr als Wahl: das Feld nimmt nur
   noch `1` an und lehnt jeden anderen Wert mit 422 ab (statt ihn still zu
   ignorieren). Die Größenprüfung rät bei einem zu großen Zuschnitt nicht mehr zu
   einem Faktor, sondern zu kleinerer Fläche, weniger Bändern oder einer
   gröberen gemeinsamen Auflösung. Entfallen sind der Dateiname mit `_2x` und die
   Zeile „Nx coarser than native“ in `ATTRIBUTION.txt`. Das Rezeptfeld
   `CropOutput.resolution_factor` bleibt (immer 1 in neuen Rezepten), alte Rezepte
   mit Faktor bleiben lesbar; der Export-Job lehnt einen Faktor ≠ 1 wie zuvor ab.
5. **Mehrbandige Dateien:** Datentyp ist der weiteste der Bänder (z. B. uint16
   neben uint8); nodata nur, wenn alle Bänder denselben Wert haben (sonst steht
   er je Band in `BANDS.txt`); Skalierung und Offset je Band.
6. **Quellen mit mehreren Bändern je Asset** (`visual`) und Zarr-Quellen sind
   nur in `per_band` möglich.
7. **Zuschnitt als Rezept:** `recipe.json` des synchronen Zuschnitts trägt das
   `layout` (`per_band` als Vorgabe); der Hash eines gespeicherten Rezepts ohne
   `layout` ist unverändert.

## 4. Verworfen

- **Raster-Job für die ganze Szene:** rechnet die Skalierung an (float32,
  physikalische Werte) und widerspricht „Werte unverändert, Skalierung in
  `BANDS.txt`“.
- **Eigener Jobtyp:** mehr Rezept-Fläche (Version, Hash, Schema) ohne Gewinn
  gegenüber `CropOutput.layout`.
- **EPSG:4326 als Ausgabe** (die erste Auslegung): verworfen von Otto am
  03.11.2026; eine Umprojektion von UTM nach 4326 ändert die Pixel auch dort,
  wo „keine Umrechnung“ versprochen ist.

## 5. Grenzen

- Dateien einer Szene größer als 5 GB (`MAX_JOB_BYTES`) lehnt der Job ab, auch
  wo der Browser sie bei `per_band` streamen könnte (Otto: ok).
- Ein Zuschnitt über die Datumsgrenze oder mit einer Quelle, die gedreht
  (nicht nach Norden ausgerichtet) ist, wird abgelehnt (`source_crop_grid`).

## 6. Nachträge

- **Klassen im Export (2026-11-20, M5-62, [#390](https://github.com/oscipal/earthX/pull/390), Plan `plans/m5/m5-62-klassenlegende.md`):** Ein Klassenband trägt im Export die Farbtabelle in der GeoTIFF, Klassennamen und Raster-Attributtabelle in einer `.aux.xml` daneben und die Klassen in `BANDS.txt`; alles aus einer Liste (`band_classes`). Farben nie von Hand: aus der Datei, aus STAC `classification:classes` oder aus der Standardpalette (tab20). Ergebnisse von Jobs tragen die Klassen ebenso (F9 = 1, mit M5-62 PR 2).
- **QGIS-Stil bei jedem Export (Otto, 2026-11-20, Umsetzung M5-64):** Neben jeder Rasterdatei im ZIP liegt eine QGIS-Stildatei `.qml` gleichen Namens, damit die Daten in QGIS aussehen wie in der App: ein Band mit Farbskala und Min/Max, RGB mit Stretch je Band, Klassenband mit Werten, Farben und Namen.
  **Umsetzung (2026-11-27, M5-64, Plan `plans/m5/m5-64-qgis-stil.md`, F1–F7 = 1 von Otto am 2026-11-27 bestätigt):** `access/qgis_style.py` schreibt je Datendatei `<name>.qml` (Masken keine) in der Form, die QGIS 3.34 für „Symbologie“ schreibt: Farbskala als `singlebandpseudocolor` mit den 256 Farben des Tilers als Stützstellen und als `gradient`-Rampe (kein Rampen-Name von QGIS), Grau `singlebandgray`, Farbbild `multibandcolor` mit Streckung je Kanal, Klassen `paletted` aus `band_classes`. Min/Max physikalisch, weil QGIS `scale`/`offset` der Datei anwendet (gemessen, F1). Welche Darstellung: der Look der Ebene, den der Auftrag trägt (`style` beim Zuschnitt, `exportStyle` beim Export-Job in den `Attachments`, Query `style` an `result.zip` und Bündeln), sonst der Look der Collection (`BandMeta.look`) bzw. das Echtfarbbild (`true_color`) als gemessenes Farbbild; „gemessen“ misst die geschriebene Datei einmal. Der Stil steht nie im Rezept; der Hash bleibt. Ergebnisse bekommen `result.qml` beim Zusammenstellen des ZIPs aus ihrem Item. Prüfung gegen Referenzdateien, die QGIS selbst zurückgeschrieben hat (`tests/fixtures/qgis/`).
  **Nachtrag (Otto, 2026-11-27, Plan M5-64 §12):** **Bekannte Grenze:** QGIS vergleicht den nodata-Wert der Datei mit dem schon skalierten Wert; ein Pixel mit dem physikalischen Wert genau 0 (bei Sentinel-2 der Rohwert 1000) erscheint in QGIS durchsichtig. Die Daten bleiben unverändert, ein Stil kann das nicht ändern. Ein Asset mit drei Bändern (`visual`) bekommt einen RGB-Stil aus den Bändern 1–3 mit 0–255. Die Rampen liegen ohne titiler und Registry in `access/colormap_tables.py`. **Form wählbar** („Style file“): `QGIS (.qml)` (Vorgabe), `SLD` (OGC SLD 1.0, `RasterSymbolizer`, gültig gegen das Schema; RGB je Kanal auf die Werte der Datei gestreckt, weil SLD 1.0 keine Zahlen dafür kennt) oder `None`; die Wahl reist wie der Look (`style_format`, `styleFormat`), nie im Rezept. QGIS 3.34 lädt SLD für Raster nicht (gemessen).
- **Klassen je Band (Otto, 2026-11-24, M5-62 §14, ersetzt „alle Bänder“ aus Auslegung A19):** Ein Band behält seine Klassen im Ergebnis und damit im Export, solange kein wertändernder Schritt auf es wirkt (`BandUse.adds`/`acts_on`, sonst alle Bänder; Umrechnung nur mit `nearest`); ändert ein Schritt seine Werte, verliert nur dieses Band die Klassen. Die Farbtabelle in der GeoTIFF gibt es weiter nur bei einem einzelnen Band; Namen und RAT in der `.aux.xml` und `BANDS.txt` gelten je Band.
- **Gelistete Raster (Otto, 2026-12-20 und 2026-12-23, A27, Plan `plans/anzeige/a27-download-gelisteter-raster.md`, [#611](https://github.com/oscipal/earthX/pull/611)):** Der Raster-Block eines gelisteten Eintrags bekommt denselben Download wie ein voller Eintrag: „Whole file“ oder Zuschnitt auf die AOI. **Whole file** eines direkten COG ist eine Weiterleitung `303` zur Originaldatei beim Herausgeber, für jede Klasse, deren Raster gezeigt wird, nach einem `HEAD` über `gateway`, dessen Fassung der des Blocks gleichen muss (sonst `409`, 10 min je Block gemerkt); die Adresse steht nur in dieser Weiterleitung. **Über EarthX** (ganze Kopie aus A14b, Zuschnitt) nur bei Export (K1/K2), mit `attribution_modified`. Der Zuschnitt folgt §2 dieses ADR: CRS und Pixelraster der Datei, Werte unverändert, Maske der AOI; ohne `recipe.json` (`listed_entry`), weil Processing zurücktritt. Grenzen roh: 100 MB aus direkten COG, 500 MB aus Kopien, je geschätzt 60 s. Zuschnitte laufen in einem eigenen Pool (höchstens `EARTHX_LISTED_CROPS` je System, einer je Host und Adresse, sonst sofort `429`), nie auf Plätzen der Kacheln; bei Crawl-delay kein Zuschnitt eines direkten COG.
