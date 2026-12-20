# ADR 0039 — Alles Anzeigbare auf die Karte

- **Status:** **Angenommen** von Otto am 2026-11-28: F1–F13 jeweils Option 1 (Empfehlung), mit zwei Ergänzungen (§12):
  - zu F8: ein Schalter nimmt K4-Einträge vom Bild, sobald es ein kostenpflichtiges Angebot gibt (M6);
  - zu F2: die Zahl der Kartendienste ohne EPSG:3857 entscheidet, ob die Umprojektion für K1/K2 (Option 2) eine Folgeaufgabe wird.
  
  Die Zahlen je Weg aus Ottos Zählung (Anhang A) vom 28.11.2026 stehen in §10.1; der Schnitt in §10.2 ist damit endgültig.
- **Nachtrag 2026-11-28 (Otto, im PR):** Die Freigabe der Anzeige läuft wie seit M5-67 (`backend/catalog/approval_rules.yaml`, `adr/0033` §8.5) automatisch nach festen Regeln. Die Stichprobe prüft eine Maschine: Kachel abrufen, nicht leer, nicht einfarbig, richtige Lage. Otto sieht sich nichts einzeln an. Eingearbeitet in §0, §3, §8.1, §8.3–§8.6, §10, §11, §12 (F10, F11) und §13.
- **Nachtrag 2026-12-01 (Doku-Runde, nach A3 und A3b):** Schutz je Host und Profil (§8.4 Regel 2), Stichprobe (§8.4 Regel 4), Abbruchregel 5 (§8.5) und die Nachträge zu Probe und Prüfung (§8.7) folgen den Antworten Ottos zu A3 (F1–F14, 30.11.2026) und A3b (F15–F17, 01.12.2026); §10.1 nennt die Zahlen des ersten echten Laufs und des A3b-Probelaufs. Die Entscheidungen von 2026-11-28 bleiben, wo der Nachtrag nichts anderes sagt.
- **Nachtrag 2026-12-02 (A12, Otto 02.12.2026; A12a gebaut):** Anzeige-Einträge sind über die Collection Search mit dem Filter `display` auffindbar (`adr/0026` §17), mit eigener Suchfläche `search_extent` im Block (Migration 046) und der Zählung von `Dimension name="time"` je Profil im Lauf-Bericht (`plans/anzeige/a12-anzeige-in-der-suche.md`, §3 hier: unverändert, nur gezählt).
- **Nachtrag 2026-12-05 (A14a, Otto 03.12. und 05.12.2026):** A6 läuft als A14 (`plans/anzeige/a14-raster-dateien.md`, F1); A14a baut Probe, Kopie und Prüfung der TIFF-Familie. Eingearbeitet in §6.2 und §10.2.
- **Nachtrag 2026-12-05 (Richtung der A-Reihe, Otto 03.12.2026; Doku-Runde 05.12.2026):** WMS wird abgeschlossen statt ausgebaut, Vektoren kommen auf denselben Stand, der Schwerpunkt liegt auf Raster-Dateien. Die Entscheidungen von 2026-11-28 bleiben; der Nachtrag ändert Reihenfolge und Gewicht, nicht den Schnitt (§16). Zahlen des zweiten Laufs vom 01.12.2026 in §10.1.
- **Nachtrag 2026-12-17 (A22, Otto 17.12.2026):** Die Website nennt nur, was EarthX anzeigen kann: volle Einträge und gelistete Einträge mit einem Block, den eine Route jetzt ausliefern darf. Alle übrigen gelisteten Einträge bleiben in Postgres, fehlen aber im Data catalogue, in der Suche und auf der Eintragsroute. Eingearbeitet in §18.
- **Nachtrag 2026-12-17 (A21a, Plan `plans/anzeige/a21-statistik-auf-der-karte.md`, Otto 16.12.2026):** Eine vierte Art
  `table`: Tabellen von Statistikämtern, deren Gebietsschlüssel einen Grenzsatz der Plattform treffen, sind nicht mehr
  ausgeschlossen. Eingearbeitet in §1, §3, §10.2 und §19.
- **Datum:** 2026-11-28.
- **Aufgabe:** Auftrag von Otto vom 28.11.2026, Stufe C. Die Nummer 0039 war beim Start frei: Auf `main` endet die Reihe mit 0038, und von den offenen PRs ändert nur #437/#438 ein ADR (0026).
- **Autonomiestufe:** C. Kein Produktivcode.
  - Geändert sind nur dieses ADR und eine Zeile im Entscheidungslog.
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Registry, Migrationen, Fixtures, Backlog, M5-Plan, `.importlinter`, `.github/`, `.claude/`, `CODEOWNERS` und `CLAUDE.md`.
- **Vorgabe (Otto, 28.11.2026):** Jeder Datensatz, dessen Lizenz die Anzeige erlaubt, ist auf der Karte sichtbar. Das gilt auch für Vektordaten und für Raster in Formaten, die wir heute nicht lesen. Heute sind nur COG, Zarr und NetCDF voll angebunden; alles andere bleibt gelistet (`adr/0031` §8).
- **Fester Rahmen:**
  - Modulgrenzen nach `architekturplan.md` 3.1;
  - ausgehende Requests nur über `gateway`;
  - Worker-Kern zustandslos (B9);
  - Oberfläche nur Englisch, keine Hinweistexte;
  - Lizenz-Einstufung und Freigabe immer durch Otto.
- **Grundlage:**
  - `ENTSCHEIDUNGEN_2026-09-18.md` §2, §4, §5; `KLAERUNGEN.md` B8, B9, B10, B11 (mit Nachtrag 27.11.), B13.
  - `projektuebersicht.md` §2 (Prinzipien 1, 9, 10, 12, 13, 15, 16) und §5.
  - `architekturplan.md` 0, 3.1, 6.1, 6.2, 6.3, 6.5, 7.3, 12.3.
  - `adr/0011` (Adapter, Item-Vertrag), `adr/0022` (Datennähe), `adr/0023` §7.1 und §7.2, `adr/0025` (Harvest), `adr/0031` (§4, §7, §8, §9), `adr/0032` §5.3 (Auslegung von Prinzip 1), `adr/0033` (§4, §8, §9), `adr/0035` (Looks).
  - Entscheidungslog, Zeile „Lizenzstufe für volle Einträge“ vom 2026-11-25; Lizenzliste `plans/m5/m5-20-lizenzliste.md` (K1–K7).
- **Betroffen (erst mit einer Entscheidung):**
  - Postgres: gelistete Einträge bekommen einen Anzeige-Block.
  - Neuer Reader für Kartenbilder; Vektor-Reader; `access` und `api` mit Kachelrouten.
  - `jobs`: zwei neue Job-Arten, Vektor-Import und Raster-Wandlung.
  - `discovery`: ein Prüfschritt „Anzeige“ im Lauf.
  - Frontend: Ebenen „Kartenbild“ und „Vektor“, Legende, Attribute per Klick.
  - Image: GDAL mit Vektortreibern (F4).

---

## Methode und Belegstufen

Belegstufen wie in `adr/0025`, `adr/0031` und `adr/0033`:

- **M:** in dieser Sitzung gemessen; Verfahren im Text.
- **P:** am Primärdokument gelesen, im Repo mit Pfad.
- **S:** Suchtreffer oder Zusammenfassung, Wortlaut nicht geprüft. Die Primärseiten von MapLibre, Protomaps und GDAL waren aus der Sitzung nicht erreichbar. Alle Aussagen zum Stand der Technik außerhalb des Repos sind deshalb **S**.
- **A:** eigene Ableitung, ein Argument und kein Beleg.

**Gemessen am 28.11.2026 [M]:**

- **GDAL im Backend:** `rasterio` 1.5.2 aus `requirements-dev.lock` bringt GDAL 3.12.2 mit 147 Treibern. Darunter sind `GTiff`, `COG`, `JP2OpenJPEG`, `AAIGrid`, `HFA`, `netCDF`, `HDF5`, `GRIB`, `Zarr`, `WMS`, `WMTS`, `MVT`, `MBTiles`, `GPKG`, `ESRI Shapefile` und `GeoJSON`. Es fehlen `FlatGeobuf`, `Parquet`, `PMTiles`, `WFS`, `OAPIF`, `KML`/`LIBKML`, `GML`, `CSV` und `ECW`. Abgefragt mit `rasterio.env.Env().drivers()`. `rasterio` öffnet nur Raster. Ein Python-Zugang zu den Vektortreibern (`pyogrio`, `fiona`, `osgeo`) ist nicht installiert.
- **Vektoren heute:** Nur der AOI-Upload liest Vektoren (`access/aoi_upload.py`: GeoJSON, KML, Shapefile im ZIP, mit `pyshp` und `defusedxml`) [P].
- **Ablage gelisteter Einträge:** Format und Medientyp jeder Ressource stehen in `content -> 'earthx:distributions'` (`discovery/report.py`), die Lizenz als `license_ref`. Die Klasse K1–K7 steht nur in `backend/catalog/licenses/terms.yaml` (Git), nicht in Postgres (`catalog/licences.py`) [P].
- **Zählabfrage (Anhang A):** In einer Wegwerf-Datenbank mit den Migrationen 002–038 gegen acht synthetische Zeilen und einen Grabstein geprüft. Je Format, je Weg und je Kombination kam die erwartete Zahl heraus, der Grabstein zählte nicht. PowerShell gibt es in der Sitzung nicht. Das Skript um die Abfrage ist deshalb **nicht gelaufen**.
- **Keine Quelle abgerufen**, keine Datenpixel, keine Zahlen aus Ottos Bestand.

---

## 0. Kurzfassung

1. **Was heute fehlt:** Sichtbar sind nur volle Einträge (YAML, Lizenzklasse K1/K2, Formate COG, Zarr, NetCDF). Ein gelisteter Eintrag ist immer Stufe `catalog` (`terms.yaml`, Kopf) und hat keine Karte. Rund 102 000 Einträge in Ottos Bestand (Log 27.11.) liegen damit nur in der Liste.
2. **Empfehlung: ein dritter Weg „Anzeige“ (§3, F1).**
   - Der Eintrag bleibt gelistet und liegt weiter in Postgres, ohne YAML und ohne Onboarding-PR.
   - Er bekommt einen **Anzeige-Block**: Art, geprüfte Adresse, Layer, Legende, Attribution, Stil, Fassung.
   - Den Block füllt ein Prüfschritt im Harvest-Lauf. Sichtbar wird er nach festen Regeln wie seit M5-67, ohne dass Otto etwas ansieht (Vorgabe Otto, 28.11.2026). Jeder Block besteht vorher eine maschinelle Prüfung: Kachel abrufen, nicht leer, nicht einfarbig, richtige Lage (§8.4).
   - Processing bleibt dem vollen Weg vorbehalten.
3. **Kartendienste (§4, F2):** WMS, WMTS, OGC API Tiles und Maps werden als Bild durchgereicht.
   - Kacheln laufen über eine eigene Route und einen neuen Reader über `gateway`, unverändert, nur in EPSG:3857.
   - Legende und Attribution stammen aus den Capabilities.
   - Dienste nur über `http`, ohne EPSG:3857 oder mit mehreren Layern ohne Regel bleiben gelistet.
   - Nachtrag 2026-12-03 (A13): Bei einem WMS zeigt ein Klick die Attribute an der Stelle (`GetFeatureInfo`), wo der Dienst es anbietet und eine Probeanfrage besteht; siehe §4.3.
4. **Vektordaten (§5, F3–F5):**
   - Dateien und kleine Dienste werden **vorab** importiert: FlatGeobuf für Klick, Zuschnitt und Export, PMTiles für die Karte, beides im eigenen Objektspeicher.
   - Frist 30 Tage, verlängert nach Prüfung der Fassung, wie bei den Übersichtspyramiden (`adr/0032` §5.3).
   - Große Dienste kommen als Kartenbild, falls die Quelle eines hat, sonst live je Kachel ab einem Mindestzoom.
   - Den Stil liefert die Quelle (SLD, sonst automatisch). Ein Klick zeigt die Attribute.
5. **Weitere Raster (§6, F6):** Die Probe entscheidet.
   - Gekachelte GeoTIFFs mit Übersichten werden direkt gelesen.
   - GeoTIFF in Streifen, JPEG2000, ASCII-Grid und ERDAS IMG werden **beim Laden verlustfrei nach COG gewandelt**, mit Frist und Verlängerung wie oben.
   - ECW nie (proprietäres SDK).
6. **Lizenz (§7, F7–F9 = 1, Otto 28.11.2026):** Anzeige für K1 und K2; für K3, K4 und K5 eine Stufe „nur Anzeige“:
   - K3: Anzeige ja, kein Export.
   - K4: Anzeige ja, solange es kein kostenpflichtiges Angebot gibt; ein Schalter nimmt sie dann vom Bild (F8, Ergänzung Otto).
   - K5: nur das unveränderte Kartenbild der Quelle; dafür braucht B11 einen Nachtrag (§11).
   - K6 und K7 nie.
7. **Onboarding in Menge (§8, F10, F11):**
   - Profile je Weg statt je Datensatz.
   - Die Warteschlange wird abgeleitet: sichtbare gelistete Einträge mit passender Klasse und erkannter Form.
   - 16 Abbruchregeln.
   - Freigabe nach Regeln in `display_rules.yaml`, mit Schutz je Host und Profil wie bei der Linkprüfung; Befunde nach Muster gruppiert in `docs/harvest/befunde.md`.
   - Neue Hosts nicht mehr einzeln durch Otto, sondern mit Vorgabewerten und nach denselben Regeln (F10).
8. **Kosten (§9) [A]:**
   - Kartendienste: kein Speicher; je angezeigter Kachel eine Anfrage an die Quelle und rund 20–80 KB eigener Egress.
   - Vektor und Raster: Speicher im einstelligen Euro-Bereich je Monat bei 10⁴ Datensätzen. Der Engpass ist die Last an den Quellen beim ersten Import, nicht Geld.
9. **Schnitt (§10, endgültig nach Ottos Zählung):** A1, A2, dann A2a Lizenzregeln (rund 14 500 Einträge mit Kartenweg ohne eingestufte Lizenz), A3 Kartendienste (10 001 sichtbare Einträge mit erlaubter Lizenz), A4 Vektor-Dateien und -Dienste (bis 20 456), A5 Stil der Quelle, A6 Raster (2 545), danach A7, A8, A10, A11. OGC API Tiles/Maps kommen im Bestand nicht vor; A9 ruht.

---

## 1. Kontext und Frage

`adr/0031` §8 leitet einen Kandidaten nur dann auf den vollen Weg, wenn Format, Adapter, Profil und Lizenzstufe passen; alles andere wird gelistet. `adr/0033` hat gelistete Einträge nach Postgres gelegt (Zielgröße 10⁶), mit Freigabe je Lauf statt je Eintrag. Seit dem 25.11.2026 ist `processing` auf K1/K2 begrenzt, und ein gelisteter Eintrag ist immer `catalog`.

Ottos Vorgabe verschiebt die Grenze: **Sichtbarkeit auf der Karte hängt an der Lizenz, nicht am Format.**

**Fragen (Auftrag, Punkte 1–6):**

1. Kartendienste (WMS, WMTS, OGC API Tiles/Maps) über `gateway` als Bild: Legende, Attribution, Grenzen der Anbieter.
2. Vektordaten (SHP, GeoPackage, GeoJSON, KML, FlatGeobuf, GeoParquet, WFS, OGC API Features): live oder vorab als Vektorkacheln. Außerdem Größengrenzen, Stil ohne Handfarben, Attribute per Klick, Zuschnitt und Export, sinnvolles Processing.
3. Weitere Raster: beim Laden nach COG wandeln oder direkt lesen.
4. Lizenz: welche Klassen die Anzeige erlauben; „nur Anzeige“ für K3/K4 als Frage.
5. Onboarding: Profile, Warteschlange und Abbruchregeln aus `adr/0031`, in Menge ohne Handarbeit.
6. Schnitt in Aufgaben, Reihenfolge nach der Zahl der Einträge je Weg.

**Nicht Teil dieses ADR:**

- Bau und Tabellenentwürfe im Einzelnen (Pläne der Aufgaben in §10).
- Processing auf Vektoren über die erste Auswahl in §5.7 hinaus; das braucht ein eigenes ADR zu Rezept und Operatoren (`adr/0014`).
- Würfelformate HDF und GRIB jenseits der Zählung; sie folgen dem Leseweg aus `adr/0029`.
- Punktwolken (LAS/LAZ), CAD (DXF/DWG) und Tabellen ohne Geometrie.
  - *Nachtrag 2026-12-17 (A21):* Tabellen ohne Geometrie bleiben ausgeschlossen, außer ihre Gebietsschlüssel treffen
    einen Grenzsatz der Plattform (Art `table`, §19).

## 2. Befund

### 2.1 Code und Regeln [P]

| Stelle | Heute | Folge |
|---|---|---|
| Wege (`adr/0031` §8) | voll oder gelistet | Kein Weg zeigt einen Datensatz ohne Leseweg und Processing |
| Stufen (`LicenseTier`) | `catalog`, `display`, `processing` (`catalog/licences.py`, `_TIER_ORDER`) | Die Stufe `display` gibt es im Modell, aber kein Eintrag nutzt sie |
| gelistete Einträge (`terms.yaml`, Kopf) | „A listed entry is always in tier catalog“ | Muss sich für den Anzeige-Weg ändern (§7) |
| Ressourcen je Eintrag | `earthx:distributions` mit `href`, `format`, `media_type`, `title` (`discovery/report.py`) | Grundlage für Zählung und Prüfschritt |
| Formatwörter (`discovery/extract.py`, `_FORMAT_KINDS`) | Raster, Vektor, Tabelle, Dienst (WMS, WMTS, WFS, WCS, OGC API …), Dokument, Seite, Datei | Die Zählung (Anhang A) übernimmt dieses Vokabular |
| Probe (`discovery/probe.py`) | TIFF-Kopf ohne GDAL aus den ersten 16 KB; nur für Raster | Erweiterbar um Capabilities und Vektor-Köpfe (§8) |
| `gateway` | nur `https`, Host-Allowlist, Abstand und Verbindungen je Host aus `hosts.yaml` (`architekturplan.md` 6.5, Nachträge M5-36, M5-37) | Dienste nur über `http` sind nicht anzeigbar |
| Objektspeicher | Ergebnisse 7 Tage; Übersichtspyramiden 30 Tage mit Verlängerung nach Prüfung der Fassung (`adr/0032` §5.3) | Vorbild für vorab erzeugte Vektor- und Rasterdateien |
| Frontend | MapLibre GL JS 6 (`frontend/package.json`), Rasterquellen aus dem `tiler` | Vektorquellen und Rasterquellen fremder Bilder sind eingebaut (MapLibre-Stilspezifikation) [S] |
| Prinzip 13 (Nachtrag 15.11.) | „Nische vor Breite“ gilt für volle Einträge (Anzeige, Processing) | Die Vorgabe erweitert die Anzeige auf alle Datentypen; Nachtrag nötig (§11) |

### 2.2 Stand der Technik [S]

| Thema | Befund | Quelle |
|---|---|---|
| WMS in MapLibre | Rasterquelle mit GetMap-Vorlage und Platzhalter `{bbox-epsg-3857}`; nur EPSG:3857 | MapLibre, Beispiel „Add a WMS source“ |
| WMS 1.3.0 | `CRS` statt `SRS`; Achsenfolge nach EPSG, bei 3857 unkritisch; `LegendURL` je Style mit GetLegendGraphic | OGC 06-042; Beispiel-Capabilities von Esri |
| WMTS | Tile-Matrix-Set `GoogleMapsCompatible` für EPSG:3857; RESTful und KVP | OGC 07-057r7; GDAL-Treiber WMTS |
| OGC API Tiles / Maps | Tiles Part 1 (OGC 20-057) und Maps Part 1 (OGC 20-058, genehmigt 2024) sind Standard; Styles ist Entwurf; Tile-Matrix-Sets nach OGC 17-083r4 | docs.ogc.org; ogcapi.ogc.org |
| Anbietergrenzen | OSM: kein Massenabruf, kein Vorab-Laden, Sperre ohne Vorwarnung. geo.admin.ch: Fair Use, Grenzen seit 2025 geändert. basemap.de: CC BY 4.0 oder DL-DE BY 2.0 mit Pflichtvermerk | operations.osmfoundation.org; geo.admin.ch; BKG-Nutzungsbedingungen |
| CORS | Ohne `Access-Control-Allow-Origin` blockiert der Browser; abhilft nur der Server oder ein Proxy | Praxisberichte |
| PMTiles v3 | ein Archiv mit Vektor- oder Rasterkacheln, gelesen über HTTP-Range | protomaps.com; github.com/protomaps/PMTiles |
| Werkzeuge | GDAL schreibt PMTiles ab 3.8 (`ogr2ogr -f PMTiles`); tippecanoe (BSD-2) schreibt MBTiles und PMTiles | gdal.org; github.com/felt/tippecanoe |
| Live aus PostGIS | Martin (Apache-2.0/MIT), pg_tileserv (Apache-2.0), TiPg (FastAPI, OGC Features und Tiles) | jeweilige Repositories |
| FlatGeobuf | räumlicher Index (Hilbert-R-Baum) im Kopf; Teil-Lesen über Range | github.com/flatgeobuf |
| GeoParquet | 1.1 mit `bbox`-Covering; 2.0 als RC; für Produktion 1.1 empfohlen | geoparquet.org; cloudnativegeo.org |
| GeoPackage | OGC 12-128, Fassung 1.4 (2024); SQLite-Datei | docs.ogc.org |
| WFS / OAPIF in GDAL | Seitenweise Abfrage; OAPIF Seitengröße 1 000; WFS-Paging nur mit `OGR_WFS_PAGING_ALLOWED` | gdal.org, Treiberseiten |
| Stil | SLD 1.0 / SE 1.1; GeoStyler übersetzt SLD in MapLibre-Stile (Lizenz BSD-2 laut Aggregatoren) | github.com/geostyler |
| große GeoJSON im Browser | geojson-vt verarbeitet 100 MB; für große Daten Vektorkacheln statt GeoJSON | maplibre.org/geojson-vt; Mapbox-Hilfe |
| COG | GDAL-Treiber `COG` seit 3.1, Blockgröße 512; rio-cogeo | gdal.org; cogeotiff |
| JPEG2000 über Netz | Fensterlesen nicht garantiert effizient; OpenJPEG 2.5.2 brauchte 122 statt 2 Range-Anfragen (gdal-dev, 11/2024) | lists.osgeo.org |
| ECW | GDAL braucht das proprietäre SDK; Server-Einsatz lizenzpflichtig | gdal.org, Treiber ECW |
| CC 4.0 §2(a)(4) | Technische Änderungen, um die Rechte in anderen Medien und Formaten auszuüben, sind erlaubt und erzeugen „never … Adapted Material“; ND verbietet das Teilen von Adapted Material | creativecommons.org, Legal Code BY-ND 4.0 |
| Objektspeicher | Hetzner 1 TB Speicher und 1 TB Egress im Grundpreis (4,99–6,49 €, Quellen widersprechen sich), danach 1 €/TB; R2 0,015 USD/GB-Monat, kein Egress; S3 rund 0,023 USD/GB-Monat und 0,09 USD/GB Egress | hetzner.com; developers.cloudflare.com; Drittquellen zu AWS |

## 3. Grundsatz: drei Wege

| Weg | Inhalt | Ablage | Freigabe | Karte | Klick | Zuschnitt, Export | Processing |
|---|---|---|---|---|---|---|---|
| gelistet | Metadaten, Link | Postgres | Lauf (`adr/0033` §8) | Ausdehnung | — | — | — |
| **Anzeige (neu)** | wie gelistet plus Anzeige-Block | Postgres; abgeleitete Dateien im Objektspeicher mit Frist | Lauf; Anzeige nach festen Regeln mit maschineller Prüfung jedes Blocks (§8.4) | Kartenbild, Vektor oder Raster | Attribute (Vektor) | Vektor: K1/K2 (F12) | — |
| voll | YAML, Profil, Capabilities | Git, Image, pgstac | Onboarding-PR (`adr/0031`) | ja | Werte | ja | ja |

**Warum nicht einfach den vollen Weg öffnen [A]:**

- Ein voller Eintrag ist eine YAML-Datei im Git mit allen Feldern (B10). Ottos Prüfaufwand wächst damit je Eintrag. Bei 10⁴–10⁵ anzeigbaren Einträgen trägt das nicht; das ist dieselbe Rechnung wie in `adr/0033` §0.
- Processing verlangt K1/K2 und Capabilities je Datensatz. Für die Anzeige braucht es beides nicht.

**Was der Anzeige-Block ist (Vorschlag, Form im Plan von A1):**

- `kind`: `map_wms`, `map_wmts`, `map_ogcapi`, `vector`, `raster`; seit A21 auch `table` (Werte je Gebietsschlüssel auf eigenen Grenzen, §19).
- `endpoint`: die geprüfte Adresse; die Vorlage der Kachel wird daraus abgeleitet und nie aus einer Anfrage genommen.
- `layer`, `style`, `format`, `tile_matrix_set` je nach Art.
- `legend`: Adresse der Legende der Quelle oder ein Verweis auf den eigenen Stil.
- `attribution`: Vermerk aus Capabilities bzw. Lizenz (`attribution_unmodified` / `_modified`, §7).
- `version`: Fassung der Quelle (ETag, `updated`, Hash der Capabilities); `artifact`: Präfix im Objektspeicher.
- `checked_at`, `bounds`, `min_zoom`, `max_zoom`.

**Ein Eintrag mit mehreren Wegen (z. B. WMS und Shapefile):** Daten vor Bild.

- Eine Vektor- oder Rasterdatei gibt Klick, Export und einen eigenen Stil.
- Das Kartenbild ist der Rückfall, wenn die Datei an einer Grenze aus §5.4 oder §6 scheitert.
- Ein Eintrag zeigt immer genau einen Weg. Die Anzahl der Kombinationen liefert die Zählung (`kombinationen.csv`).

## 4. Kartendienste als Bild

### 4.1 Optionen

| | Option | Bewertung |
|---|---|---|
| K-a | **Proxy über `gateway`:** Route `/listed/{id}/map/{z}/{x}/{y}` in `api`; ein neuer Reader `readers/mapimage.py` holt GetMap bzw. GetTile in EPSG:3857 über `gateway` und gibt die Bytes unverändert zurück | erfüllt B8; die Adresse kommt nur aus dem Anzeige-Block; CORS der Quelle egal; Limits je Host greifen |
| K-b | Browser lädt direkt bei der Quelle | verletzt „ausgehende Requests nur über `gateway`“ (fester Rahmen); jede Quelle bräuchte CORS; die IP der Nutzer ginge an Dritte. **Scheidet aus** |
| K-c | wie K-a, aber der Server projiziert um (Dienste ohne EPSG:3857) | Umprojektion ist Bearbeitung (B11), kostet Rechenzeit je Kachel und verwischt Text in Kartenbildern [A]; höchstens für K1/K2 und später |

**Empfehlung K-a (F2), entschieden (Otto, 28.11.2026).** Dienste ohne EPSG:3857 bleiben gelistet, Abbruchregel 4.

**Folgeaufgabe K-c nach Zahl (Ergänzung Otto zu F2):** Sind es viele, wird die Umprojektion für K1/K2 eine eigene Aufgabe.

- **Woher die Zahl kommt:** Welche Koordinatensysteme ein Dienst anbietet, steht nur in seinen Capabilities, nicht in den Metadaten des Katalogs. Die Zählung aus Anhang A ruft keine Quelle ab und kann es deshalb nicht zeigen. Sie zählt die Kartendienste insgesamt.
- Die Zahl ohne EPSG:3857 liefert der **erste Lauf des Prüfschritts** (A2 mit A3): Abbruchregel 4 je Lauf, nach Klasse getrennt, in den Laufdateien.
- **Schwelle [A]:** Liegt der Anteil bei K1/K2 über 10 % der geprüften Kartendienste oder über 500 Einträgen, legt der Bericht des Laufs die Folgeaufgabe als Befund an (A11 in §10).

### 4.2 Ablauf einer Kachel

1. `api` liest den Anzeige-Block des Eintrags. Ist der Eintrag nicht `published` oder fehlt der Block, antwortet die Route mit `404`; bei einem Grabstein mit `410`.
2. `access` baut aus Block und `z/x/y` die Anfrage:
   - WMS: `BBOX` in EPSG:3857, 256² oder 512², `FORMAT` `image/png` bzw. `image/jpeg`, `TRANSPARENT=TRUE`;
   - WMTS: Zeile und Spalte im Tile-Matrix-Set `GoogleMapsCompatible` bzw. `WebMercatorQuad`;
   - OGC API: `/collections/{id}/map/tiles/WebMercatorQuad/{z}/{y}/{x}` bzw. `/map?bbox=…`.
3. `readers/mapimage.py` ruft über `gateway` ab. Es prüft:
   - Status `200`;
   - `Content-Type` `image/png`, `image/jpeg` oder `image/webp`;
   - höchstens 2 MB;
   - die ersten Bytes passen zum Typ.

   Eine XML-Fehlermeldung (WMS `ServiceException`) wird nie an den Browser gereicht.
4. Antwort unverändert, Kopf `X-EarthX-Source: service`, Cache-Zeit höchstens wie bei der Quelle und höchstens 24 h. Kein eigener Kachel-Cache auf der Platte (Prinzip 1; `architekturplan.md` 12.3). Nachtrag 2026-12-01: Nennt die Quelle keine Cache-Zeit, steht `no-cache` (A3 F4, §8.7).

**Module:** Der Reader liegt in `readers` (darf `gateway`), die Auflösung in `access` (darf `readers`), die Route in `api`. **Keine Importregel ändert sich** [P, `architekturplan.md` 3.1].

### 4.3 Legende, Attribution, Ehrlichkeit

- **Legende:** `LegendURL` des gewählten Styles (WMS, WMTS) bzw. die Legende der OGC-API-Collection. Sie wird über dieselbe Route mit `…/legend` und `gateway` geholt, als Bild, ohne Änderung. Fehlt sie, gibt es keine Legende und keinen Ersatztext (keine Hinweistexte).
- **Attribution:** Bevorzugt das Element `Attribution` der Capabilities [S]. Sonst gilt der Vermerk der Lizenz aus `terms.yaml` mit `{publisher}`. Er steht in der Attribution der MapLibre-Quelle. Der Text der Quelle bleibt im Wortlaut, auch auf Deutsch; er ist Inhalt, keine Oberfläche.
- **Darstellung:** Am Bild ist nichts einstellbar außer Deckkraft. „Apply“ (ENTSCHEIDUNGEN §2) und Looks (`adr/0035`) gelten nicht. Die Ebene trägt die Marke „Map image“ (Prinzip 9), ohne Tooltip-Erklärung.
- **Klick:** nur Bild, keine Attribute. GetFeatureInfo ist nicht vorgesehen (Vorgabe „nur als Bild“).
- **Nachtrag 2026-12-03 (A13, Wunsch Otto 02.12.2026, Antworten F1–F13 vom 03.12.2026):** Der Ausschluss von `GetFeatureInfo` gilt nicht mehr. Ein Klick auf ein **WMS-Kartenbild** zeigt die Attribute an der Stelle, wo der Dienst sie anbietet und eine Probeanfrage (A13 §6) bestanden hat; Plan: `plans/anzeige/a13-wms-klick.md`.
  - **Stufe:** nur `display` (K1–K4, K4 solange `paid_offer: false`). Bei K5 (`display_unmodified`) kein Klick, weil die Umwandlung der Antwort in Zeilen eine Änderung der Form wäre (F1 = 1, B11).
  - **Nicht geändert:** Das Bild bleibt ein unverändertes Bild. Die Abfrage geht wie die Kacheln nur über `gateway` mit `robots.txt` und den Grenzen je Host. Antworttexte der Dienste, ihre Adresse und ihre Ausnahmen erreichen den Browser nie (B8); der Server liefert nur Zeilen aus Name und Text.
  - **Kein Vektor, kein WMTS:** Vektoren klicken wie in A4 über `queryRenderedFeatures`; WMTS bekommt keine Abfrage (A13c ruht, F11 = 1).

### 4.4 Grenzen der Anbieter

| Grenze | Umgang |
|---|---|
| Fair Use und Rate Limits (z. B. geo.admin.ch, OSM) [S] | Abstand und Verbindungen je Host wie heute; Vorgabe für neue Hosts 2 Verbindungen, kein Abstand für Kacheln (G3 aus M5-36), Unterbrecher nach 3 Fehlern in Folge |
| Verbot von Vorab-Laden und Massenabruf (OSM) [S] | nie vorab laden; nur Kacheln, die ein Browser anfragt |
| Caching-Verbote | `Cache-Control` der Quelle wird nie verlängert |
| `MaxWidth`/`MaxHeight` [S] | höchstens 512² je Anfrage; kleiner, wenn die Capabilities es verlangen |
| nur `http` | nicht anzeigbar (`gateway`, M1-03 F4); gezählt in Anhang A, Spalte `entries_https` |
| Dienst verlangt Anmeldung oder Schlüssel | nicht anzeigbar (Prinzip 2) |
| Hintergrundkarten (Basemaps) | nicht Teil des Katalogs; ein Dienst, dessen einziger Inhalt eine allgemeine Hintergrundkarte ist, bleibt gelistet (Abbruchregel 14) |

## 5. Vektordaten

### 5.1 Live oder vorab

| | Option | Bewertung |
|---|---|---|
| V-a | **Vorab-Import als Job:** Die Quelle wird einmal gelesen und als **FlatGeobuf** (Original-Attribute, EPSG:4326) und **PMTiles** (MVT, EPSG:3857, z0 bis `max_zoom`) im Objektspeicher abgelegt; dazu `style.json` | eine Last an der Quelle je Fassung; schnelle Kacheln; Klick, Zuschnitt und Export aus einer Datei; Speicher nötig |
| V-b | Live je Kachel: WFS- bzw. OAPIF-Abfrage mit `bbox`, Umwandlung in MVT im `tiler` | kein Speicher; jede kalte Kachel belastet die Quelle; Dateien (SHP im ZIP) lassen sich so nicht lesen |
| V-c | Import in PostGIS, Kacheln live mit `ST_AsMVT` (Martin, pg_tileserv, TiPg) | eine weitere Tabelle je Datensatz bzw. ein großer Bestand in der Plattform-Datenbank; Martin wäre ein zusätzlicher Dienst; der Grundsatz „keine dauerhafte Rohdatenhaltung“ wäre in Postgres schwerer mit Fristen zu halten als im Objektspeicher [A] |
| V-d | GeoJSON direkt im Browser | nur über `gateway`, also über einen Proxy; ab einigen MB träge [S]; kein Export, keine Grenzen |

**Empfehlung (F3):** V-a für alle Dateien und für Dienste bis zur Grenze aus §5.4. Darüber das Kartenbild der Quelle, wenn es eines gibt, sonst V-b ab einem Mindestzoom.

### 5.2 Ablage und Frist

```
display/{dataset_id}/{fassung}/data.fgb
display/{dataset_id}/{fassung}/tiles.pmtiles
display/{dataset_id}/{fassung}/style.json
```

- `fassung`: kurzer Hash aus ETag bzw. `Last-Modified` und Größe der Quelldatei, bei Diensten aus `numberMatched` und `updated` bzw. der Capabilities.
- **Frist und Verlängerung wie Übersichtspyramiden:**
  - 30 Tage ab der letzten Bestätigung der Fassung.
  - Vor Ablauf prüft ein `HEAD` bzw. eine bedingte Anfrage über `gateway`. Ist die Fassung unverändert, wird nur `checked-at` neu gesetzt; hat sie sich geändert, wird neu importiert; ist die Quelle nicht erreichbar, läuft die Datei ab.
  - Lebenszyklus-Regel 31 Tage auf `display/` (`adr/0032` §5.2, §5.3).
- **Auslegung von Prinzip 1:** `adr/0032` §5.3 gilt heute nur für Pyramiden. Der Anzeige-Weg braucht dieselbe Auslegung für `display/` (F3, §11).
- **Kacheln an den Browser:** `api` liest die PMTiles-Datei über `objectstore` mit Range und gibt MVT unter `/listed/{id}/vector/{z}/{x}/{y}.mvt` aus. Der Objektspeicher bleibt intern, und das Frontend braucht kein PMTiles-Protokoll und keine neue npm-Abhängigkeit [A]. Den Lesezugriff auf PMTiles (Kopf, Verzeichnis, Kachel) gibt es als kleine Bibliothek oder als eigener Leser mit rund 200 Zeilen [A]; Wahl im Plan von A4.

### 5.3 Wer baut, wie

- **Job-Art „Vektor-Import“** in `jobs`, wie die Pyramide (`adr/0032` §5.2):
  - Der **Kern** (`processing`) liest die Quelle über `gateway` in ein lokales Arbeitsverzeichnis. Er schreibt FlatGeobuf und PMTiles lokal und gibt Pfade, Statistik und Stil zurück. Er kennt keinen Objektspeicher (B9).
  - Die **Hülle** lädt hoch und schreibt den Anzeige-Block.
- **Werkzeug (F4):** GDAL ≥ 3.8 als Kommandozeile `ogr2ogr` im Image, mit den Treibern GPKG, ESRI Shapefile, GeoJSON, LIBKML, FlatGeobuf, Parquet, WFS, OAPIF und PMTiles. Das GDAL im rasterio-Wheel hat davon nur GPKG, Shapefile und GeoJSON [M].
  - Zwei GDAL im Image (Wheel und System) sind möglich, aber ein Risiko für Versionen und Konfiguration [A]. Der Spike in A4 klärt die Quelle: Debian-Paket oder eigener Bau in einer Bau-Stufe wie bei pgvector (M5-43).
  - tippecanoe erzeugt bessere Kacheln bei sehr dichten Daten (Ausdünnen je Zoom) [S]. Es wäre aber ein zweites Werkzeug, deshalb erst bei Bedarf.
  - GDAL lädt über `/vsicurl` selbst nach. Jede Adresse geht vorher durch `gateway`, und `gateway` setzt die GDAL-Konfiguration wie bei Rastern (B8). Für WFS und OAPIF ruft GDAL selbst Folgeseiten auf. Ob diese Adressen die Allowlist passieren, prüft der Spike. Sonst liest ein eigener Seitenleser über `gateway` und gibt GeoJSON an `ogr2ogr` weiter.
- **ZIP:** Ein Archiv wird nur entpackt, wenn darin genau ein Datensatz eines bekannten Formats liegt (z. B. ein Shapefile mit `.shp`, `.shx`, `.dbf`, `.prj`). Grenzen wie beim AOI-Upload: gedeckelte Größe je Mitglied, keine Pfade außerhalb (`access/aoi_upload.py`).
- **Sicherheit:** Fremde Dateien laufen durch GDAL im Kind des Workers (Aufseher und Kindprozesse, `adr/0013`), ohne Netz außer `gateway`, mit Zeit- und Speichergrenze. XML (KML, GML, SLD, Capabilities) wird mit `defusedxml` gelesen bzw. von GDAL ohne Netz für externe Entitäten [A].

### 5.4 Größengrenzen (Vorschlag [A], im Spike zu messen)

| Größe | Grenze | darüber |
|---|---|---|
| Quelldatei | 1 GB komprimiert, 4 GB entpackt | Kartenbild der Quelle, sonst gelistet |
| Objekte | 5 Mio. | wie oben |
| Attribute je Objekt | 100 Spalten, Werte bis 1 KB | weitere Spalten weggelassen, Feld `truncated` im Block |
| Dienst (WFS, OAPIF) | 500 000 Objekte laut `numberMatched` bzw. `resultType=hits` | Kartenbild, sonst live ab `min_zoom` mit höchstens 5 000 Objekten je Kachel |
| Import-Job | 30 min, 4 GB Arbeitsspeicher, 8 GB Platte | Abbruch, Notiz, Regel 10 |
| PMTiles | `max_zoom` 14, höher nur bei Punkten unter 1 Mio. [A] | — |

### 5.5 Stil ohne Farben von Hand (F5)

Rangfolge:

1. **Stil der Quelle:** ein SLD, das der WMS desselben Eintrags für den Layer liefert (`GetStyles`, SLD 1.0/SE 1.1). Dazu ein SLD oder QML, das als eigene Ressource neben der Datei liegt.
   - Übersetzt wird eine **Teilmenge**: Füllung, Kontur, Linienbreite, Punktsymbol (Kreis, Quadrat), Regeln mit Gleichheit, Bereich und `ElseFilter`, Maßstabsgrenzen. Beschriftung nur mit einem Attribut.
   - Was außerhalb der Teilmenge liegt, wird weggelassen und im Block gezählt (`style_dropped`).
   - Die Übersetzung läuft beim Import im Kern und schreibt `style.json`. Ob GeoStyler (JavaScript) als Vorlage taugt oder ein eigener Übersetzer in Python schmaler ist, klärt A5 [S].
2. **Automatisch** ohne Stil der Quelle:
   - **Kategorien:** Gibt es eine Textspalte mit 2–12 Werten, die mindestens 95 % der Objekte deckt, wird nach ihr gefärbt. Eine Spalte, deren Name nach Klasse klingt (`class`, `type`, `art`, `kategorie`, `nutzung` …), hat Vorrang.
   - **Sonst einfarbig nach Geometrie:** Fläche halbdurchsichtig mit Kontur, Linie, Punkt.
   - Die Farben kommen aus einer festen Palette der Plattform (die Farbtoken des HUD-Designs, ENTSCHEIDUNGEN §2). Die Startfarbe richtet sich nach dem Hash der ID, damit zwei Ebenen nebeneinander verschieden sind.
   - Niemand wählt Farben je Datensatz.
3. **Legende:** aus `style.json` erzeugt (Klassen mit Farbe, Werte aus den Daten). Keine Erklärtexte.

### 5.6 Klick, Zuschnitt, Export

- **Klick:** MapLibre `queryRenderedFeatures` auf die MVT-Ebene; die Attribute stehen in der Kachel [S]. Gezeigt werden Name und Wert im Wortlaut der Quelle, in der Reihenfolge der Quelle, in einer Tafel mit dem englischen Titel „Attributes“.
- **Zuschnitt und Export (F12):**
  - Der Kern schneidet `data.fgb` mit der AOI. Der räumliche Index liest nur die betroffenen Teile.
  - Ausgabe als GeoPackage (Vorgabe), GeoJSON oder FlatGeobuf, im ZIP mit Attribution und Lizenz. Ein Stil liegt bei, wie bei Rastern (`.qml`, M5-64), sobald §5.5 ihn kennt.
  - Kein Shapefile als Ausgabe: Feldnamen höchstens 10 Zeichen, Dateien höchstens 2 GB [A].
  - Gilt nur für K1/K2 (Weitergabe und Bearbeitung; ein Ausschnitt ist eine Bearbeitung, §7).
  - Lädt ein Nutzer ganz herunter, verweist der Link wie heute auf die Quelle (Prinzip 10).

### 5.7 Welches Processing für Vektoren sinnvoll ist

Nur Vorschlag. Processing braucht den vollen Weg oder ein eigenes ADR, das Vektoren als Eingabe in das Rezept nimmt (`adr/0014`).

| Rang | Operator | Nutzen | Bemerkung |
|---|---|---|---|
| 1 | **Zonale Statistik Raster × Polygone** (z. B. WorldCover-Anteile je Gemeinde, Höhenmittel je Schutzgebiet) | verbindet die vollen Raster mit den neuen Vektoren; fast jede Anfrage aus dem Planungsalltag [A] | baut auf Statistik je Polygon (`architekturplan.md` 6.3) und Klassenanteilen (M5-16) auf |
| 2 | Zuschnitt mit Attributfilter | Grundlage für Export und für 1 | §5.6 |
| 3 | Fläche, Länge, Anzahl je Klasse | Übersicht ohne GIS | rein im Kern, kein Netz |
| 4 | Puffer, Verschneidung mit der AOI | häufige GIS-Grundoperation | Projektion in metrisches CRS nötig |
| 5 | Punkte in Polygonen zählen, räumlicher Join zweier Vektor-Datensätze | erst mit mehreren Eingaben (`adr/0037`) | später |

Nicht sinnvoll in dieser Plattform: Topologie-Korrektur, Netzwerkanalyse, Geokodierung im Stapel [A].

## 6. Weitere Raster

### 6.1 Was das Format kostet [S, A]

| Format | direkt über `/vsicurl` | Bewertung |
|---|---|---|
| GeoTIFF gekachelt mit Übersichten | wie COG (Range je Block) | **direkt** |
| GeoTIFF gekachelt ohne Übersichten | volle Auflösung gut, Herauszoomen liest alles | direkt mit Pyramide nach `adr/0032`, oder wandeln |
| GeoTIFF in Streifen | große Teile der Datei je Kachel | **wandeln** |
| JPEG2000 | Fensterlesen nicht verlässlich effizient (122 statt 2 Anfragen gemessen von GDAL-Entwicklern) | **wandeln** |
| ASCII-Grid (AAIGrid), XYZ-Text | Text; die ganze Datei wird gelesen | **wandeln** |
| ERDAS IMG (HFA) | Kopf und Blöcke über Range möglich, Übersichten in `.rrd` daneben | **wandeln** |
| ECW | proprietäres SDK, Server-Lizenz | **nie**, gelistet |
| HDF, GRIB | Leseweg nach `adr/0029` bzw. `adr/0023` §7.1 | nicht Teil dieses ADR |

### 6.2 Optionen

| | Option | Bewertung |
|---|---|---|
| R-a | **Nach Probe:** direkt, wo die Datei gekachelt ist und Übersichten hat; sonst beim Laden verlustfrei nach COG wandeln (Job „Raster-Wandlung“) | wenig Speicher, wo er nicht nötig ist; der TIFF-Kopf steht schon in der Probe (`discovery/probe.py`) |
| R-b | immer wandeln | einfach; Speicher und eine volle Last an der Quelle auch bei guten Dateien |
| R-c | nie wandeln, nur direkt lesen | kein Speicher; Streifen, JPEG2000 und Text liefern keine brauchbaren Kacheln [S] |

**Empfehlung R-a (F6).**

- **Verlustfrei** heißt: gleiche Pixelwerte, gleicher Datentyp, gleiches CRS, gleiches Nodata, keine Neuabtastung. Hinzu kommen nur Kachelung (512), Kompression (Deflate bzw. LERC_ZSTD ohne Fehler) und Übersichten. Die Resampling-Methode der Übersichten folgt der Art der Werte: `mode` bei Klassen, sonst `average` (wie `adr/0032` §5.2).
- Ablage `display/{dataset_id}/{fassung}/{datei}.tif`, Frist und Verlängerung wie §5.2.
- Gelesen wird die Kopie mit dem vorhandenen COG-Reader. Der `tiler` öffnet sie über `objectstore` wie Pyramiden und Ergebnisse [P, `architekturplan.md` 3.1, Nachtrag M4-13c-5]; keine Importregel ändert sich.
- **Ehrlichkeit:** Kopf `X-EarthX-Source: copy`. Die Wandlung ist eine technische Formatänderung; die Werte sind die der Quelle. Die Kachel trägt den Vermerk für unveränderte Daten, solange keine Darstellung (Stretch, Colormap) gewählt ist. Mit Darstellung gilt der Vermerk für geänderte Daten wie heute.
- **Grenzen [A]:** je Datei höchstens 2 GB. Kachel-Datensätze aus vielen Dateien (z. B. DGM1 eines Landes) erst nach Messung im Spike. Sie brauchen je Datei einen Job und je Host Abstand (`adr/0032` §8.1: 45 000 Dateien ≈ 3–6 h).
- **Nachtrag 2026-12-05 (A14a):**
  - **Direkt** nur bei einer Antwort `206` auf `Range`, einer Adresse auf `.tif`/`.tiff` und einem COG oder gekachelten GeoTIFF mit Übersichten; gekachelt ohne Übersichten wird kopiert (A14 F2).
  - **2 GB gelten für Kopien** (A14 F3, A14a F4): Eine Datei darüber wird nur direkt gelesen, wenn sie direkt lesbar ist und interne Übersichten hat, sonst `too_large`. Alle Kopien unter `display/` teilen einen Deckel `EARTHX_DISPLAY_STORE_CAP_GB` (A14 O1); kleine Dateien zuerst (A14 F13).
  - **Prüfung an Werten:** Der Worker liest an der Kopie bzw. der Quelle Kacheln in drei Zoomstufen (`empty`, `monochrome`, `undecodable`), nicht nur Metadaten.
  - **NetCDF/HDF5** werden als Kopie eines Schritts angezeigt (A14c), **ZIP mit genau einem Raster** als Kopie (A14g); **Zarr** ruht und wird bis A14f nicht aus den ersten Bytes erkannt (A14a F5).
- **Anzeige, nicht Processing:** Ein Raster auf dem Anzeige-Weg bekommt eine Standard-Darstellung aus Metadaten (Graustufen mit Perzentilen bzw. Farbtabelle, wo die Datei eine hat) und die Steuerung mit „Apply“. Statistik, Zuschnitt und Jobs bleiben beim vollen Weg (§3). Ein K1/K2-Raster mit Kopie ist danach ein guter Kandidat für den vollen Weg (`adr/0031` §8, „Gelistet heißt nicht für immer“).

## 7. Lizenz

### 7.1 Was Anzeige rechtlich ist [A, kein Rechtsrat]

| Anzeige-Art | Handlung der Plattform | Weitergabe | Bearbeitung |
|---|---|---|---|
| Kartenbild durchgereicht | Bild der Quelle unverändert an den Nutzer | ja | nein |
| Raster-Kopie (COG) | Formatwandlung, Kachel daraus, ggf. Umprojektion und Darstellung | ja | Formatwandlung nach CC 4.0 §2(a)(4) keine [S]; Umprojektion und Stretch ja (B11, Prinzip 1) |
| Vektor (PMTiles, eigener Stil) | Formatwandlung, Generalisierung je Zoom, Stil der Plattform | ja | ja (Generalisierung, Stil) |
| Export eines Ausschnitts | Ausschnitt der Daten als Datei | ja | ja |

### 7.2 Klassen

| Klasse | Flags (Lizenzliste) | Anzeige | Begründung |
|---|---|---|---|
| K1 offen ohne Namensnennung | J/J/J/N/N | **ja** | B11: Weitergabe und Bearbeitung erlaubt |
| K2 offen mit Namensnennung | J/J/J/N/J | **ja**, mit Vermerk; bei Bearbeitung „modified“ | wie K1 |
| K3 gleiche Bedingungen (BY-SA, ODbL) | J/J/J/J/J | **ja, ohne Export** (F7 = 1) | Anzeige und Bearbeitung erlaubt. Die Pflicht zur gleichen Lizenz trifft geteilte Bearbeitungen: Kacheln und Bilder müssten unter derselben Lizenz stehen. Für die Anzeige lässt sich das mit dem Vermerk erfüllen; für Ergebnisse von Processing nicht (Grund der Entscheidung vom 25.11.) |
| K4 nicht kommerziell (BY-NC, `terms_ask`) | J/N/J/N/J | **ja, bis zu einem kostenpflichtigen Angebot** (F8 = 1, Schalter `paid_offer`) | Anzeige ist Weitergabe. Ob die Plattform kommerziell ist, hängt am Geschäftsmodell (`projektuebersicht.md` §11); B11 erlaubt NC „nur im Gratis-Tier“ |
| K5 keine Bearbeitung (BY-ND) | J/J/N/N/J | **nur unverändertes Kartenbild** (F9 = 1) | B11: „nur Katalogeintrag mit Link, solange keine Rechtsberatung etwas anderes ergibt“. Ein unverändert durchgereichtes Kartenbild ist keine Bearbeitung [A]; Umprojektion und eigener Stil wären es |
| K6 unbekannt oder geschlossen | N/N/N/N/N | **nein** | keine Weitergabe erlaubt |
| K7 keine Lizenz | — | **nein** | nie sichtbar |

**Folge für die Daten [A]:** Die Stufe hängt künftig an der Klasse *und* am Weg.

- Gelistete Einträge der erlaubten Klassen bekommen die Stufe `display`; der Satz „A listed entry is always in tier catalog“ in `terms.yaml` ändert sich (A1).
- Der Lader prüft Klasse gegen Stufe, wie heute für `processing` (`CLASSES_ABOVE_CATALOG`).
- Für K5 nach F9 = 1 gibt es eine engere Stufe `display_unmodified`, die nur Kartenbilder zulässt.
- **Schalter für K4 (F8, Ergänzung Otto 28.11.2026):** In `backend/catalog/display_rules.yaml` steht `paid_offer: false`.
  - Setzt Otto ihn auf `true`, sobald die Plattform ein kostenpflichtiges Angebot hat, verlieren alle K4-Einträge ihr Bild: Zustand `display_hidden` mit Grund `licence_switch`. Die Einträge bleiben gelistet; der Anzeige-Block und die Dateien bleiben bis zu ihrer Frist, damit `false` sie ohne neuen Import zurückbringt.
  - Wirkung beim nächsten `catalog-load`, ohne Lauf und ohne Anfrage an die Quellen. `api` prüft den Schalter zusätzlich je Kachelanfrage; die Allowlist für Anzeige-Routen enthält dann keine K4-Hosts mehr (§8.6).
  - Zeitpunkt: mit M6 (Mehrnutzerbetrieb; Quotas und Bezahl-Tiers nach `architekturplan.md` 9). Die Aufgabe, die in M6 ein kostenpflichtiges Angebot einführt, setzt den Schalter als Teil ihrer Abnahme; vermerkt als Folge in §14.
  - Ein Test prüft beide Stellungen: K4 sichtbar bei `false`, bei `true` weder Kachel noch Legende (`404`) und kein K4-Host in der Allowlist.
- Ottos Einstufung je Lizenz bleibt unberührt. Neu ist nur die Regel, welche Klasse welche Stufe trägt.

## 8. Onboarding in Menge

### 8.1 Wo es läuft

Der Prüfschritt braucht Netz. Cloud-Sitzungen erreichen die Quellen nicht (`adr/0031` §2). Er läuft deshalb im Harvest-Lauf bei Otto: `scripts/harvest-cycle.ps1` bekommt einen Schritt `harvest-display` nach der Linkprüfung. Die Jobs für Import und Wandlung laufen im Worker der lokalen Plattform.

```mermaid
flowchart LR
  P[published, Klasse erlaubt] --> Q[queue display]
  Q --> V[Probe: Capabilities / Kopf / Größe über gateway]
  V -->|Profil passt| J[Job Import bzw. Wandlung]
  V -->|Abbruchregel| N[Notiz im Bericht, wartet]
  J --> B[Anzeige-Block, Zustand display_review]
  B --> M[maschinelle Prüfung je Block: Kachel, nicht leer, nicht einfarbig, Lage]
  M -->|bestanden, Regeln erfüllt| S[Freigabedatei decided_by: rules, sichtbar]
  M -->|nicht bestanden oder Schutz| F[unsichtbar, Befundliste nach Muster]
```

### 8.2 Profile je Weg

`adr/0031` §7 baut Profile je Art von Datensatz (Höhe, Landbedeckung …) für den vollen Weg. Der Anzeige-Weg braucht keine Capabilities, deshalb **Profile je Form**. Jedes Profil ist eine Datei unter `backend/catalog/profiles/display/`; der Prüfschritt rechnet den Anzeige-Block aus Probe und Profil.

| Profil | erkennt | Probe | Ergebnis |
|---|---|---|---|
| `map-wms` | WMS 1.1.1/1.3.0 | GetCapabilities (höchstens 2 MB): Version, Layer, CRS, Styles, `LegendURL`, `Attribution`, Formate, `MaxWidth` | Block `map_wms` |
| `map-wmts` | WMTS 1.0.0 | Capabilities: Layer, `GoogleMapsCompatible` bzw. gleichwertiges Set, Formate, Styles | Block `map_wmts` |
| `map-ogcapi` | OGC API Tiles/Maps | Landing Page, `/conformance`, Collection mit `WebMercatorQuad` | Block `map_ogcapi` |
| `vector-file` | SHP, GPKG, GeoJSON, KML/KMZ, FGB, GeoParquet, GML; ZIP mit genau einem davon | `HEAD`: Größe, ETag; bei FGB und GeoParquet der Kopf über Range | Job Vektor-Import |
| `vector-service` | WFS 2.0, OAPIF | Capabilities bzw. `/collections/{id}`, Zahl der Objekte | Job Vektor-Import oder live |
| `raster-file` | GeoTIFF, JPEG2000, AAIGrid, IMG | TIFF-Kopf (vorhanden), sonst Größe und Signatur | direkt oder Job Raster-Wandlung |

### 8.3 Warteschlange

Abgeleitet, keine zweite Liste (wie `adr/0031` §4.2):

- **Eingang:** Einträge im Zustand `published`, deren Klasse die Anzeige erlaubt (§7), mit mindestens einer Ressource, die ein Profil erkennt.
- **Abzug:** Einträge mit gültigem Anzeige-Block und unveränderter Fassung, Einträge mit Notiz innerhalb der Wartefrist (7 Tage, dann neuer Versuch, höchstens dreimal), gesperrte Einträge (`blocked.yaml`).
- **Reihenfolge:**
  1. `pin` aus `onboarding.yaml`;
  2. Weg nach Kosten: Kartenbild vor Vektor-Datei vor Raster-Wandlung vor Vektor-Dienst;
  3. Kategorien im Wechsel;
  4. älteste Freigabe zuerst.
- **Menge je Lauf [A]:** Kartendienste brauchen nur eine Capabilities-Anfrage, bis 2 000 je Lauf. Vektor-Importe bis 200 und Raster-Wandlungen bis 50 je Lauf; nach der Messung der ersten Läufe anpassen. Abstand je Host gilt.

### 8.4 Freigabe nach festen Regeln (Vorgabe Otto, 28.11.2026)

Die Anzeige wird freigegeben wie gelistete Einträge seit M5-67 (`adr/0033` §8.5, `backend/catalog/approval_rules.yaml`). **Otto sieht sich nichts einzeln an.** Grundsatz wie dort: Im Zweifel wartet ein Block; nie wird ein Bild sichtbar, das die Prüfung nicht bestanden hat. Lizenzen stuft weiter nur Otto ein; die Prüfung hier ist technisch, nicht rechtlich (Prinzip 12 betrifft die Lizenz und bleibt bei `adr/0033`).

**Jeder Block wird maschinell geprüft**, nicht nur die Stichprobe (wie die Linkprüfung jedes Eintrags). Die Prüfung läuft über dieselben Wege, die später der Browser nutzt (Reader, `access`, `gateway`), also auch mit Takt und `robots.txt`.

| Prüfung | Kartendienst | Vektor | Raster |
|---|---|---|---|
| **Kachel abrufen** | 3 Kacheln im Zoom, bei dem die Ausdehnung des Eintrags 2–4 Kacheln breit ist: Mitte und zwei Ecken der Ausdehnung | Import fertig, mindestens 1 Objekt; 3 MVT-Kacheln wie links | 3 Kacheln wie links aus Kopie bzw. Original |
| **gültig** | `200`, Bildtyp laut Kopf und Signatur, lässt sich dekodieren, Größe wie angefragt | MVT dekodierbar, Geometrien gültig; `style.json` erfüllt das Schema der MapLibre-Stile | `200`, Datentyp wie Probe |
| **nicht leer** | mindestens 0,5 % deckende Pixel (Alpha > 0) in mindestens einer der 3 Kacheln | mindestens 1 Objekt in mindestens einer der 3 Kacheln | mindestens 0,5 % gültige Pixel (nicht Nodata) |
| **nicht einfarbig** | mindestens 2 Farben unter den deckenden Pixeln, Streuung über einer Schwelle (fängt einfarbige Fehlerbilder und „No data“-Kacheln mit Text ab, siehe unten) | Stil hat mindestens 1 sichtbare Ebene (Deckkraft > 0, Farbe ≠ Hintergrund) | Werte nicht konstant (Streuung > 0), außer bei Klassen-Rastern mit einer Klasse laut Metadaten |
| **richtige Lage** | Kachel am Gegenpunkt der Ausdehnung (oder einer Stelle mindestens 10° außerhalb) ist leer oder deckt unter 0,5 %; sonst Verdacht auf Hintergrundkarte oder falschen Layer | Ausdehnung der Daten liegt zu mindestens 90 % in der Ausdehnung des Eintrags (um 10 % vergrößert); kein Haufen um 0°/0° | Ausdehnung der Datei schneidet die des Eintrags; CRS mit Transformation nach EPSG:4326 |
| **Legende** (wenn angegeben) | Bild, gültig, höchstens 1 MB; sonst ohne Legende, kein Fehler | aus `style.json` | aus Darstellung |

- **Fehlerbilder mit Text:** Viele WMS antworten bei Fehlern mit einem Bild und Text (z. B. „Layer not found“). Solche Bilder sind meist einfarbig mit wenig Text und an jeder Stelle gleich. Darum gilt zusätzlich: Sind die drei Kacheln und die Kachel außerhalb **bytegleich**, gilt die Prüfung als nicht bestanden [A].
- **Ausdehnung ohne Fußabdruck:** Hat der Eintrag keine eigene Ausdehnung (`extent_basis` `publisher`, `catalog` oder `none`), prüft die Lage gegen die Ausdehnung der Quelle (Capabilities, Kopf der Datei) und gegen die Region des Eintrags (`regions`). Wie streng das sein soll, ist F11.
- **Stichprobe:** 30 Blöcke je Lauf (15 zufällig, 15 gezielt: neue Hosts, neue Profile, knapp bestandene Werte) werden **tiefer** maschinell geprüft: 3 × 3 Kacheln in zwei weiteren Zoomstufen, Vergleich der Lage auch bei hohem Zoom. Das Ergebnis steht je Eintrag als `check` in der Freigabedatei, wie bei M5-67 §6. Es ist ein Messwert, keine Aufgabe für Otto.

**Freigabe des Stapels** nach `backend/catalog/display_rules.yaml` (neu, Form wie `approval_rules.yaml`, Werte als Vorschlag [A]):

1. Nur Blöcke mit bestandener Prüfung kommen in den Stapel; die anderen bleiben `display_review` und stehen nach Muster (Host, Profil, Grund) gruppiert in `docs/harvest/befunde.md`.
2. **Schutz je Host und Profil** wie bei der Linkprüfung (`adr/0033` §8.5, Schwelle `linkcheck.yaml`): fallen bei einem Host oder Profil in einem Lauf mindestens 25 % von mindestens 20 Blöcken durch, wird für ihn nichts freigegeben und nichts verborgen; der Fall steht oben in der Befundliste.
3. **Größe:** höchstens 5 000 neue Blöcke je Lauf und Quelle; ein Sprung darüber wartet auf Otto.
4. **Stichprobe:** fällt in der tieferen Prüfung mehr als 1 von 30 durch, wird der Stapel nicht freigegeben (`pending`); der Grund steht in der Befundliste.
5. **Wirkung:** erfüllt → Freigabedatei `backend/catalog/approvals/display/<Tag>-<n>.yaml` mit `decision: approved`, `decided_by: rules`; sie kommt in den Lauf-PR, den `scripts/harvest-cycle.ps1` öffnet und nach grünen Pflicht-Checks merged. `catalog-load` macht danach die Blöcke sichtbar. Nicht erfüllt → `pending`, nichts wird sichtbar.
6. **Nie automatisch:** `rejected`, `revoked_on`, Sperren in `blocked.yaml`. Das bleiben Ottos Werkzeuge; ein Lauf lässt sich mit `revoked_on` ganz zurücknehmen.

**Nachtrag 2026-12-01 (A3 F14 und Ottos Berichtigung vom 30.11.2026, A3b F15 und F16 vom 01.12.2026; `plans/anzeige/a3-kartendienste.md` §16, §17, `plans/anzeige/a3b-stichprobe-uebersicht.md` §2, §4.1):**

- **Regel 2, Schutz:**
  - *Je Host* gelten wie bisher mindestens 20 Ergebnisse, davon mindestens 25 % durchgefallen oder ohne Antwort (`guard_min_checked`, `guard_failed_share`).
  - *Je Profil* gilt der Schutz nur bei breitem Versagen: mindestens 200 Ergebnisse im Lauf, davon mindestens 50 % durchgefallen oder ohne Antwort, und Fehlschläge bei mindestens 10 verschiedenen Hosts (`guard_profile_min_checked`, `guard_profile_failed_share`, `guard_profile_min_hosts`; A3 F14, Alternative 2). Ein einzelner großer Host sperrt so nie ein ganzes Profil; dafür gibt es den Schutz je Host.
  - Es zählen nur Prüfungen von Blöcken, keine Proben ohne Antwort (A3b F16): Eine solche Probe hält keinen Block zurück und kommt im nächsten Lauf wieder.
  - `unchecked robots` zählt nie; ein Verbot durch `robots.txt` ist die Entscheidung des Anbieters. Andere Ergebnisse ohne Antwort (keine Verbindung, `429`, `5xx`, ruhender Host) zählen erst ab 5 je Host bzw. Profil (`guard_min_unanswered`). Notizen zählen nie.
- **Regel 4, Stichprobe:**
  - Die tieferen Zoomstufen prüfen nur Kacheln unter einer Kachel der Stufe darüber, die etwas zeigt (deren Kinder, am nächsten zur Mitte zuerst, höchstens 9). „Leer“ ist eine Stufe erst, wenn keine dieser Kacheln etwas zeigt. Der Grund: Eine Ebene aus Punkten ist bei hohem Zoom in den meisten Kacheln zu Recht leer (A3 §17).
  - Gegen den Stapel zählen nur `not_image`, `outside_not_empty`, `monochrome`, `identical`, `undecodable` und HTTP-Fehler `http_4xx`, mit der bisherigen Schwelle `sample_max_failed` (1).
  - `empty`, Ergebnisse ohne Antwort, `crawl_delay`, `bad_signature`, `too_large` und `no_tiles` stellen den Block nur zurück (A3b F15): Er fällt aus dem Stapel, bleibt `display_review` ohne Versuch und wird im nächsten Lauf neu geprüft und gestapelt (gezählt als `deferred`). So kommt kein Block ungeprüft in einen Stapel. Bleibt der Stapel leer, entsteht keine Datei.
- **Prüfung eines Blocks, Kacheln:** Bei einem WMS geht vor der Wahl der drei Kacheln ein Übersichtsbild voraus (§8.7).

**Nach der Freigabe:**

- Ein Wechsel der Fassung erneuert die Dateien ohne neue Freigabe, aber nur mit bestandener Prüfung der neuen Fassung; sonst bleibt die alte bis zu ihrer Frist.
- **Rotierende Nachprüfung** etwa einmal im Monat (mit der Linkprüfung, M5-24). Nicht bestanden → Zustand `display_hidden`: das Bild ist verborgen, der Eintrag bleibt gelistet und sichtbar; bestanden → wieder sichtbar. Der Schutz je Host gilt auch hier.
- Ein Wechsel von Lizenz, Herausgeber oder Host des Dienstes verbirgt den Block bis zur nächsten Freigabe (wie `adr/0033` §11).
- Im Lauf-Bericht steht nur, was seit dem letzten Lauf sichtbar wurde und was verborgen ist, als Zahlen je Quelle, Profil und Grund (wie M5-67 §8).

- **Nachtrag 2026-12-08 (QS-1b, `plans/querschnitt/takt-je-adresse.md`):** Die Prüfung läuft je Adresse mit höchstens einem Block je Adresse zugleich und 1 s Mindestabstand je Host und Adresse für gelistete Hosts ohne eigene Zeile in `hosts.yaml`. Wartete eine Anfrage zu lange auf ihre Adresse, ist das Ergebnis `address_busy`: keine Antwort, kein Versuch, kein Beitrag zum Schutz je Host und Profil.
- **Nachtrag 2026-12-17 (M6-26 PR 2, `plans/m6/m6-26-worker-und-kacheln-takt.md` §2.5a):** Die Anzeige-Aufträge des `worker` (Vektor- und Rasterkopie) halten für Hosts ohne eigene Zeile in `hosts.yaml` auch den Takt ihrer Adresse, über den Aufseher in Postgres und damit über alle Instanzen. Einen `Crawl-delay` des Hosts (höchstens 30 s) nimmt der Aufseher ab der ersten Abrechnung als Abstand des Hosts; der nächste Takt in Postgres gilt für alle Instanzen. Die Regel `crawl_delay` für Blöcke (A3 F11) bleibt; ein höherer Wert für Kopien ist eine Folge (A4b), die Otto entscheidet.

### 8.5 Abbruchregeln

Die Automatik schreibt in diesen Fällen eine Notiz in den Bericht; der Eintrag bleibt gelistet. Sie baut nie Code und ändert keine gemeinsame Datei.

| # | Fall |
|---|---|
| 1 | Klasse erlaubt die Anzeige nicht (K6, K7; K5 nur Kartenbild nach F9; K4 bei `paid_offer: true`) |
| 2 | Ressource nur über `http` oder mit Anmeldung, Schlüssel bzw. Token |
| 3 | Capabilities bzw. Kopf nicht lesbar, größer als 2 MB oder kein gültiges XML/JSON |
| 4 | Kartendienst ohne EPSG:3857 bzw. `GoogleMapsCompatible`/`WebMercatorQuad` |
| 5 | WMS mit mehreren Layern, und keiner ist eindeutig: weder `LAYERS` in der Adresse noch genau ein benannter Layer noch ein benannter oberster Layer |
| 6 | Bildformat nicht PNG, JPEG oder WebP |
| 7 | `robots.txt` verbietet den Pfad, oder der Host ruht nach dem Unterbrecher |
| 8 | Vektor- oder Rasterdatei über der Grenze aus §5.4 bzw. §6.2 |
| 9 | ZIP mit keinem oder mehreren Datensätzen, mit Pfaden nach außen oder über der Größengrenze |
| 10 | Job scheitert zweimal (Zeit, Speicher, Formatfehler) |
| 11 | CRS unbekannt oder ohne Transformation nach EPSG:4326 bzw. 3857 |
| 12 | ECW, MrSID oder ein anderes Format mit proprietärem SDK |
| 13 | Geometrie leer bzw. alle Objekte ohne Geometrie, oder ein Raster nur aus Nodata |
| 14 | Dienst ist eine allgemeine Hintergrundkarte bzw. die Ausdehnung der Kacheln widerspricht der Ausdehnung des Eintrags grob (mehr als das Zehnfache) |
| 15 | neuer Host nach F10 = 2 (wenn Otto Hosts einzeln bestätigen will) |
| 16 | Eine Neuerung wäre nötig: neues Profil, neuer Treiber, neue Abhängigkeit, neues Feld |
| 17 | Maschinelle Prüfung nicht bestanden (§8.4); neuer Versuch im nächsten Lauf, nach dreimal nur noch mit neuer Fassung |

**Nachtrag 2026-12-18 (A4b PR 2, Otto 17.12.2026 F13, F14, F16; `plans/anzeige/a4b-a12c-vektoren.md` §10c):**

- **Regel 13:** Objekte ohne Geometrie (null oder leer) in einem Dienst oder einer Datei scheitern nicht mehr beim Wandeln (F16 und F19, Otto 17. und 18.12.2026): Der Import wiederholt das Wandeln einmal mit `-skipfailures` und zählt die fehlenden (`dropped:<n>`). Bleibt kein Objekt mit Geometrie, endet er als `no_geometry` (`no_features` bleibt für eine Quelle ohne jedes Objekt).
- **Regel 17, Dienste:** Die Prüfung der Vollständigkeit (`paging_unstable`, `truncated`) zählt Seiten, gelesene Objekte, die Zahl des Dienstes und Doppelte (`pages`, `read`, `matched`, `dup`) als Wörter in `detail` der Zeile des Imports; der Bericht des Laufs nennt sie je Host (nur Hosts und Zahlen, nie eine Adresse oder Kennung).
- **Höchstdauer:** Ein bestandener Dienst-Import wird nach 180 Tagen (`service_max_age_days`) unter einer eigenen Version (`<Fassung>r<n>`) neu angefragt; der sichtbare Block behält seine Dateien, bis der neue Import bestanden ist.

**Nachtrag 2026-12-01 (A3 F13, Otto 30.11.2026; `plans/anzeige/a3-kartendienste.md` §16, §17):**

- **Regel 5:** Ein WMS mit unbenannter Wurzel und 2 bis 10 obersten benannten Layern wird als Ganzes gezeigt (`whole_service`). Die Regel lautet damit: weder `LAYERS` in der Adresse noch genau ein benannter Layer noch ein benannter oberster Layer, **sonst höchstens 10 oberste benannte Layer zusammen**; erst darüber bleibt es bei `layer_ambiguous`.
  - **Anfrage:** `LAYERS` mit den obersten benannten Layern in der Reihenfolge der Capabilities. Ein benannter Layer innerhalb eines benannten kommt nicht dazu, sonst malte der Dienst ihn doppelt.
  - **Ohne Legende:** Eine `LegendURL` gibt es nur je Layer und Stil, nicht für das Bild als Ganzes; es gibt auch keinen Ersatztext (§4.3).
  - **Ausdehnung, Zoomstufen, Attribution:** die Vereinigung der Ausdehnungen (fehlt eine, gilt der Fußabdruck des Eintrags), von der kleinsten Untergrenze bis zur größten Obergrenze der Layer, und die Attribution des ersten Layers.
  - **Koordinatensystem:** Jeder dieser Layer braucht EPSG:3857 oder einen Alias (§8.7), sonst gilt für den Dienst Regel 4.
  - **Prüfung:** unverändert wie bei jedem Bild; ein Dienst, dessen Layer außerhalb der Ausdehnung malen, etwa mit einer Hintergrundkarte, fällt in der Lage durch.
  - **Gezählt** getrennt als `whole_service` (unter einem Alias als `whole_service_3857_alias`).
- **Regel 4 und Regel 7:** gelten mit den Nachträgen in §8.7 (Aliase von EPSG:3857; Weiterleitung und `Crawl-delay` bei `robots.txt`).

### 8.6 Hosts (F10)

`adr/0031` §9 Fall 7 und M5-36 verlangen für jeden Host eines vollen Eintrags eine Zeile in `hosts.yaml`, bestätigt von Otto. Beim Anzeige-Weg wären das Tausende Hosts von Gemeinden, Landesämtern und Bundesämtern [A].

- **Vorschlag:** Hosts des Anzeige-Wegs brauchen keine Zeile. Sie bekommen Vorgabewerte: 2 Verbindungen für Kacheln, 1 s Abstand bei Import und Probe, Unterbrecher wie heute.
- Zugelassen werden sie mit der Freigabe nach Regeln (§8.4). Die Laufdateien unter `docs/harvest/laeufe/` führen die neuen Hosts mit Zahl der Einträge; Otto muss sie nicht ansehen. Ein Host lässt sich jederzeit mit `blocked.yaml` (Bereich `host`) sperren.
- Eine Zeile in `hosts.yaml` gibt es nur für Abweichungen (Fair-Use-Regeln einer Quelle).
- Die Allowlist von `gateway` für Anzeige-Routen kommt aus den sichtbaren Blöcken in Postgres, nicht aus der Registry. Sie wird je Prozess kurz gecacht und je Anfrage am Block geprüft.

### 8.7 Probe und Prüfung: Nachträge aus A3 und A3b (2026-12-01)

Antworten Ottos zu A3 (F2, F4, F11, F12; 30.11.2026) und A3b (01.12.2026). Belege stehen in `plans/anzeige/a3-kartendienste.md` §11, §14, §15 und `plans/anzeige/a3b-stichprobe-uebersicht.md` §3, §5.

1. **Übersichtsbild vor der Wahl der Kacheln (A3b, Entscheidung 2).** Bei einem WMS holt die Prüfung zuerst ein Bild der ganzen Ausdehnung in EPSG:3857 und nimmt für Mitte, Südwest- und Nordost-Ecke je die nächste Kachel mit Inhalt.
   - **Bild:** 512 px auf der längeren Seite, nie gröber als `min_zoom` des Blocks (dafür bis 1 024 px). Keine Übersicht über die Datumsgrenze, bei weniger als 32 px je Kachel und über 1 024 px; WMTS zeichnet keine.
   - **Fehlt sie oder ist sie leer, kein Bild, `4xx`, `5xx`, keine Antwort:** Es bleiben die drei Stellen wie bisher. Die Übersicht macht nie einen Block `unchecked` oder `failed`.
   - **Budget je Host:** Die Übersicht ist eine Anfrage mehr je Eintrag. Das Budget rechnet **7 Anfragen je Eintrag** (vorher 6): Je Host und Lauf höchstens so viele Einträge, wie 7 Anfragen bei seinem Abstand in `budget_minutes` passen, höchstens `max_per_host` 500 (A3 F10).
2. **Aliase von EPSG:3857 (A3 F2, abweichend von der Empfehlung).** `EPSG:900913`, `EPSG:3785`, `ESRI:102100` und `ESRI:102113` (dazu `EPSG:102100` und `EPSG:102113`, wie ArcGIS-Server die Esri-Codes schreiben) sind dieselbe Projektion wie EPSG:3857; es wird nichts umgerechnet. Die Kachel wird mit dem Code des Dienstes angefragt, wie 3857 gewertet und getrennt als `3857_alias` gezählt. Regel 4 und §4.1 gelten für jeden anderen Code: kein Bild, Notiz `no_3857`, Grundlage für A11.
3. **Kein eigener Kachel-Cache, `no-cache` nur an den Browser (A3 F4).** Die Route hat keinen Kachel-Cache. Nennt die Quelle keine Cache-Zeit, steht `Cache-Control: no-cache` an den Browser; die Zeit ist nie länger als die der Quelle (§4.2 Punkt 4, §4.4).
4. **Weiterleitung einer `robots.txt` (A3 F12).** `gateway` folgt einer `robots.txt`, die weiterleitet, bis zu fünf Mal (RFC 9309 §2.3.1.2), auch an einen Host außerhalb der Allowlist. Jeder Schritt geht nur über `https` an eine öffentliche Adresse und nur zum Lesen der Regeln; der fremde Host bleibt für jede andere Anfrage gesperrt. Eine Weiterleitung an `http`, an eine private Adresse oder über fünf Schritte hinaus lässt den Host weiter ruhen (Regel 7). Das lockert die Allowlist für diesen einen Pfad (M5-18).
5. **`Crawl-delay` über 1 s heißt kein Bild (A3 F11).** Verlangt die `robots.txt` eines Hosts ein `Crawl-delay` über `max_crawl_delay` (1 s, `display_rules.yaml`), bekommt er kein Kartenbild, weil die Karte dort unbenutzbar wäre: Die Probe schreibt die Notiz `crawl_delay`, ein Block mit einem solchen Kachel-Host fällt in der Prüfung mit `crawl_delay` durch. Die Route hält ein `Crawl-delay` weiter ein; Limits eines Anbieters werden nie umgangen (§4.4).
6. **Verbietende `robots.txt` merken, mit Fingerabdruck (A3b F17 = 1; als eigener PR geplant, nicht gebaut).** Heute wartet ein Eintrag mit der Notiz `robots` 7 Tage und scheidet nach dem dritten Versuch für immer aus (Regel 17), obwohl der Anbieter `robots.txt` später öffnen kann. Geplant ist ein Gedächtnis je Host (Tabelle `earthx_display_robots` mit Host, SHA-256 der `robots.txt` und Tag des Verbots, eine Migration): Einträge mit der Notiz `robots` und Blöcke mit `unchecked robots` warten `robots_retry_days` (30) und zählen keinen Versuch nach Regel 17. Zu Beginn jedes Laufs liest `gateway` die `robots.txt` je gemerktem Host; ein anderer Fingerabdruck macht die Einträge sofort wieder fällig.
7. **`GetFeatureInfo` (A13a, Antworten Otto 03.12.2026): 8 statt 7 Anfragen je Eintrag.** Für einen neuen WMS-Block kommt nach bestandener Prüfung eine Probeanfrage dazu (`plans/anzeige/a13-wms-klick.md` §6). Das Budget rechnet **8 Anfragen je Eintrag**: Je Host und Lauf höchstens so viele Einträge, wie 8 Anfragen bei seinem Abstand in `budget_minutes` passen, höchstens `max_per_host` 500; im 1-s-Takt sind das 450 (A13 §15.1). Die Nachprobe für sichtbare Blöcke von vor A13 (`harvest-display --info-only`) rechnet mit höchstens 5 Anfragen je Block (Capabilities, bis zu drei Kacheln für eine Stelle, die Abfrage; A13 §16.2). Kein Ergebnis der Abfrage verbirgt je ein Bild (`info_state` `failed` ist kein Schutzfall nach Regel 2).


## 9. Kosten (Schätzung [A], Preise [S])

**Variablen aus der Zählung (Anhang A):** N_map (Kartendienste), N_vec (Vektor), N_ras (Raster-Wandlung).

| Posten | Kartendienste | Vektor | Raster-Wandlung |
|---|---|---|---|
| Speicher | 0 | FlatGeobuf etwa wie die Quelle, PMTiles bis z14 das 0,5- bis 2-fache [A]; im Mittel geschätzt 10–30 MB je Datensatz | COG etwa das 0,8- bis 1,3-fache der Quelle (Kompression ohne Verlust, Übersichten +33 %) [A] |
| erste Last an der Quelle | 1 Capabilities-Anfrage | 1 vollständiger Download | 1 vollständiger Download je Datei |
| laufende Last an der Quelle | je angezeigter Kachel 1 Anfrage | 1 `HEAD` je 30 Tage, Neuimport nur bei Änderung | wie Vektor |
| Rechnen | keins | Import je Datensatz geschätzt 0,5–5 min [A] | Wandlung je GB geschätzt 1–3 min [A] |
| Egress der Plattform | je Kachel 20–80 KB [A] | je MVT-Kachel 5–100 KB [A] | wie heutige Kacheln |

**Beispiel [A]:** N_vec = 10 000, N_ras = 2 000 mit im Mittel 200 MB, N_map = 20 000.

- Speicher: Vektor rund 100–300 GB; Raster rund 320–520 GB. Zusammen unter 1 TB, also im Grundpreis von Hetzner Object Storage (4,99–6,49 € je Monat) [S]. Bei R2 rund 6–12 USD je Monat [S].
- Rechnen: einmalig rund 80–830 h CPU für Vektor und 7–20 h für Raster, verteilt auf Läufe. Danach nur bei geänderter Fassung.
- Egress der Plattform: 100 000 Kacheln am Tag × 50 KB ≈ 150 GB im Monat; bei Hetzner im Freikontingent (1 TB) [S].
- **Last an den Quellen:** Der erste Import holt jede Datei einmal ganz, bei 1 s Abstand je Host. Ein Landesamt mit 2 000 Vektor-Datensätzen braucht rund 35 min Abstand plus Übertragung. Das ist der eigentliche Taktgeber. Deshalb gelten Mengen je Lauf (§8.3) und der Unterbrecher.

Ein Objektspeicher in der Cloud ist ein **kostenpflichtiger Dienst** (Projektplan §1.1). Lokal läuft Garage ohne Kosten (`adr/0015`); die Wahl des Anbieters bleibt M6 und Otto.

## 10. Schnitt (endgültig nach Ottos Zählung vom 28.11.2026)

### 10.1 Zahlen [M, Ottos Lauf]

Ottos Lauf des Skripts aus Anhang A am 28.11.2026 (`lauf.txt`: 14:40, 36 Lizenzen aus `terms.yaml`). Gemessen auf Ottos Bestand; in diesem ADR stehen nur die Summen. Zustände (`zustaende.csv`): 88 061 `published`, 14 189 `link_hidden`, 650 `in_review`, 14 384 `needs_rule`; nicht gezählt 68 922 `not_geodata` und 621 Dubletten.

**Sichtbare Einträge je Weg** (`wege.csv`, Zeilen `visible`). „Erlaubt“ heißt nach F7–F9: K1–K4, K5 nur bei Kartendiensten. Ein Eintrag mit mehreren Wegen zählt in jedem.

| Weg | K1 | K2 | K3 | K4 | K5 | **erlaubt** | Lizenz unbekannt (`unknown`) | dazu `link_hidden`, erlaubt |
|---|---|---|---|---|---|---|---|---|
| `map_service` (WMS, WMTS) | 2 938 | 6 875 | 168 | 8 | 12 | **10 001** | 6 978 | 2 955 |
| `vector_service` (WFS, OAPIF) | 4 995 | 7 210 | 4 | — | (6) | **12 209** | 543 | 2 589 |
| `vector_file` (SHP, GPKG, GeoJSON, KML, GeoParquet, GML, FGB) | 2 626 | 5 232 | 378 | 11 | (4) | **8 247** | 569 | 1 570 |
| `archive` (ZIP u. a., Inhalt unbekannt) | 1 209 | 3 660 | 7 | 6 | — | **4 882** | 187 | 1 290 |
| `raster_read` (NetCDF; COG/Zarr keine) | — | 1 761 | — | — | — | **1 761** | — | 3 |
| `raster_convert` (TIFF, JPEG2000, ASCII-Grid) | 361 | 420 | 1 | 2 | — | **784** | 2 | 900 |
| `download_feed` (ATOM) | 89 | 174 | 13 | — | — | 276 | 184 | 5 |
| `raster_service` (WCS) | — | 155 | — | — | — | 155 | — | 40 |
| `raster_cube` (HDF, GRIB) | — | 15 | 1 | — | — | 16 | — | — |
| `rest` (nur Tabelle, Dokument, Seite, Datei …) | 20 902 | 47 246 | 423 | 52 | 19 | — | 8 281 | — |

**Befunde [A aus M]:**

- **OGC API Tiles und Maps kommen nicht vor** (0 in allen Zuständen); OGC API Features 12 sichtbare Einträge. A9 ruht deshalb.
- **`http` ist kein Hindernis:** In allen Wegen außer `rest` haben alle Einträge eine `https`-Adresse (`entries_https` = `entries`). Abbruchregel 2 trifft praktisch nur Anmeldung und Schlüssel.
- **K3–K5 sind klein:** zusammen höchstens 584 Einträge mit Kartenweg ohne ZIP; K3 vor allem Vektor-Dateien (378) und Kartendienste (168).
- **Überschneidung:** Wie viele Einträge mit WFS auch einen WMS haben, zeigt erst `kombinationen.csv`, die nicht vorlag. Vektor (Dateien und Dienste zusammen) bringt höchstens 20 456 Einträge; ein Teil davon ist schon mit A3 als Bild sichtbar, weil Geoportale WMS und WFS oft gemeinsam anbieten [A]. Die Reihenfolge unten hängt daran nicht (Begründung bei A3).
- **Lizenz nicht eingestuft:** Rund **14 500 Einträge mit Kartenweg, davon rund 13 400 Kartendienste** (6 978 sichtbar mit `unknown`, 6 383 in `needs_rule` ohne Lizenz), haben keine eingestufte Lizenz (Auswertung Otto). Sie kommen erst nach einer Runde Lizenzregeln auf die Karte (A2a, §14). Dass 8 289 **sichtbare** Einträge eine Lizenz tragen, die das `terms.yaml` des Checkouts nicht kennt, ist unerwartet; A2a klärt zuerst die Ursache.
- **Im Wartestand:** Weitere bis zu rund 8 000 Einträge mit Kartenweg stehen in `link_hidden` und werden mit bestandener Linkprüfung sichtbar, ohne Zutun dieses ADR.

**Nachtrag 2026-11-29 (A2a, `plans/anzeige/a2a-lizenzregeln.md`, F2 = 1): berichtigte Zahlen [M, Ottos Lauf vom 29.11.2026].**
Die Spalte „Lizenz unbekannt“ oben war ein Fehler der Zählung. Ein Eintrag mit mehreren Lizenzen trägt `license_ref` mit `+` verbunden (z. B. `cc0-1.0+dl-de-by-2.0`). Das Skript aus Anhang A hat die ganze Zeichenkette mit `terms.yaml` verglichen. Ottos Lauf des berichtigten Skripts (`ursache.csv`) zeigt 8 308 sichtbare Einträge mit zusammengesetzter Lizenz. Bei keinem fehlt ein Teil in `terms.yaml`. Die zwei sichtbaren ohne `license_ref` sind die beiden Handeinträge aus `backend/catalog/listed/`. Eine zusammengesetzte Lizenz trägt für die Anzeige die Einschränkungen aller Teile (F1 = 1, Umsetzung mit A1). Damit gilt je Weg (sichtbar; „mit K3“ heißt: ein Teil ist K3, keiner K4 oder K5; entsprechend „mit K4“ und „mit K5“):

| Weg | nur K1/K2 | mit K3 | mit K4 | mit K5 | **erlaubt** | dazu `link_hidden`, erlaubt | `needs_rule` |
|---|---|---|---|---|---|---|---|
| `map_service` | 15 468 | 200 | 1 305 | 12 | **16 985** | 3 021 | 6 381 |
| `vector_service` | 12 731 | 23 | 1 | (6) | **12 755** | 2 638 | 424 |
| `vector_file` | 8 442 | 396 | 13 | (11) | **8 851** | 1 600 | 945 |
| `archive` | 5 048 | 19 | 6 | — | **5 073** | 1 445 | 791 |
| `raster_read` | 1 761 | — | — | — | **1 761** | 71 | 9 |
| `raster_convert` | 817 | 2 | 2 | — | **821** | 882 | 23 |
| `download_feed` | 450 | 13 | 1 | (7) | 464 | 5 | 41 |
| `raster_service` | 156 | — | — | — | 156 | 39 | 1 |
| `raster_cube` | 15 | 1 | — | — | 16 | — | — |

- **A3 bringt 16 985 statt 10 001 Kartendienste**, nach dem nächsten Lauf rund 334 mehr (F9). Davon fallen 1 305 unter K4, fast alle durch eine zusammengesetzte Lizenz mit `cc-by-nc-3.0-de`. Sie verlieren ihr Bild, sobald `paid_offer` auf `true` steht (F8).
- **Die 6 381 wartenden Kartendienste** warten fast alle nicht auf eine neue Lizenz. 6 002 sind `not_granted`. Bei 5 489 davon steht neben einer K1–K5-Lizenz `other-closed` (K6) im selben Fund, meist `cc-zero` mit `other-closed`. 431 haben nur K6. 373 sind `unknown_licence`; davon scheitern 343 nur an Kennungen von RDF-Knoten (`N` + 32 Hex-Zeichen), die die Quelle als Lizenzangabe liefert. Seit A2a sind solche Kennungen nie eine Lizenz (F9 = 1, `catalog/licences.py`). Ab dem nächsten Lauf gehen deshalb **334 Kartendienste mit K1/K2** durch die Freigabe nach Regeln. 4 bleiben wegen K6 gesperrt, 5 warten ohne Lizenz, 30 auf eine unbekannte Angabe. Die gemischten Fälle bleiben gesperrt (F8 = 1, Folgeaufgabe in §14), ebenso die 81 ohne Herausgeber.
- Die übrigen Zahlen oben (Zustände, `rest`, Befunde zu OGC API und `https`) bleiben gültig.

**Nachtrag 2026-12-01 (A3, A3b): Zahlen des ersten echten Laufs der Anzeige und des A3b-Probelaufs [M, Ottos Läufe].** Der erste echte Lauf ist der Harvest vom 30.11.2026 ([#483](https://github.com/oscipal/earthX/pull/483)); je Profil, Klasse und Grund stehen die Zahlen in `docs/harvest/laeufe/2026-11-30/anzeige.md`, die Prüfung und der Stapel in `plans/anzeige/a3b-stichprobe-uebersicht.md` §1, der Probelauf vom 01.12.2026 dort in §10. Hier nur, was den Schnitt betrifft:

- **Probe (30.11.):** 2 052 Kartendienste geprobt, davon 2 000 `map-wms` (die Menge je Lauf) und 52 `map-wmts`. **1 459 WMS wurden Blöcke**, 436 davon als Ganzes (`whole_service`, A3 F13); ohne Bild blieben 541, vor allem `layer_ambiguous` 185, `host_resting` 87, `no_3857` 71, `extent_mismatch` 49. Von den WMTS hatten 45 kein EPSG:3857, einer ein Gitter ohne Muster. Aliase von EPSG:3857 kamen nicht vor (`3857_alias`: keine).
- **A11, Schwelle aus §4.1:** Bei K1/K2 hatten **116 von 1 898 geprobten Kartendiensten kein EPSG:3857** (71 WMS, 45 WMTS), das sind rund 6 %. Die Schwelle (über 10 % oder über 500 Einträge) ist nicht erreicht; der Lauf legte keinen Befund A11 an. Die Systeme, die diese Dienste statt dessen anbieten, sind vor allem EPSG:25832, 25833, 4326, 4258 und 2056 (Einzelheiten in `anzeige.md`). Die Zahl stammt aus dem ersten von rund zehn Läufen (A3 F7); sie wird mit jedem Lauf genauer, A11 bleibt bis dahin ohne Auftrag.
- **Prüfung (30.11.):** 1 459 Blöcke geprüft, 926 bestanden, 139 durchgefallen (112 `empty`), 394 ohne Antwort (318 `robots`, 64 `host_resting`); Stapel 842 (govdata 818, opendata-swiss 24). Die tiefere Stichprobe verwarf 3 von 30 als `empty` (erlaubt 1); der Stapel blieb nur wegen des Probelaufs `pending` (A2 F4). Vier Hosts schützte die Prüfung.
- **Probelauf `a3b-probe` (01.12.):** 200 Proben, 1 429 fällige Blöcke, Stapel 777. `empty` in der Prüfung 3 statt 112; in der Stichprobe 5 von 30 `empty`, alle zurückgestellt (§8.4). Das Übersichtsbild: 532 Stellen verschoben (`moved`), 218 unverändert (`same`), 39 leer, 32 ohne Übersicht, 608 ohne Bild (fast nur Blöcke ohne Antwort); `changed` zählt 0, weil die Schätzung aus der Übersicht nicht trifft. Die verlässliche Zahl ist der Vergleich 112 → 3.
- **Folge für den Schnitt:** Keine neue Aufgabe und keine Änderung der Reihenfolge. A4 spaltet seine Dienste ab: **A4b** (WFS und OAPIF) ist eine eigene Aufgabe (A4 F6 = 1, Otto 01.12.2026; Plan in [#482](https://github.com/oscipal/earthX/pull/482)).

**Nachtrag 2026-12-05 (Harvest vom 01.12.2026 abends, zweiter Lauf und erste echte Freigabe) [M, Ottos Lauf].** Der Stapel `2026-12-01-1.yaml` trägt `decision: approved` und hat 1 050 Einträge (govdata 1 000, opendata-swiss 50); je Profil, Klasse und Grund stehen die Zahlen in `docs/harvest/laeufe/2026-12-01/anzeige.md`, die Antworten auf Ottos vier Fragen in `plans/anzeige/a3b-stichprobe-uebersicht.md` §13. Hier nur, was den Schnitt betrifft:

- **Prüfung:** 2 639 fällige Prüfungen, 1 264 bestanden, 111 durchgefallen (93 `empty`, 7 `outside_not_empty`, 6 `not_image`, 3 `http_404`, 1 `http_403`, 1 `monochrome`); ungeprüft blieben 702 wegen `robots` (alle auf dem einen Host `komserv4gdi.service24.rlp.de`), 547 wegen `host_resting`, 8 `unreachable`, 4 `gateway` und 1 `http_500`. Die tiefere Stichprobe: 23 bestanden, 5 `empty`, 2 ungeprüft.
- **Stapel:** Eine Obergrenze je Profil und Lauf gibt es nicht; die 1 000 bei govdata sind Zufall (1 264 bestanden, davon 207 bei geschützten Hosts und 7 zurückgestellt, bleiben 1 050). Bestandene Blöcke geschützter Hosts warten auf den nächsten Lauf.
- **Warteschlange `map-wms`:** 2 000 fällig, 13 480 später; 52 WMTS warten weiter (Notiz am 30.11.; neu ab 07.12., ohne EPSG:3857 bis A11).
- **A11:** 153 Dienste ohne EPSG:3857, davon 110 mit EPSG:2056; bei K1/K2 sind es 152 von 1 880 geprobten, also unter der Schwelle von §4.1 (über 10 % oder über 500). Der Lauf legte keinen Befund A11 an; A11 bleibt bewusst liegen (§16).
- **Nachprüfung:** `hidden` 0, `restored` 0.
- **Folge:** `komserv4gdi` fällt mit F17 (`robots.txt` mit Fingerabdruck merken, `plans/anzeige/a3b-stichprobe-uebersicht.md` §12, #498) ab dem zweiten Lauf aus der Prüfung. Keine neue Aufgabe und keine Änderung der Reihenfolge.

### 10.2 Aufgaben in dieser Reihenfolge

Regel (F13 = 1): A1 und A2 zuerst, dann nach Zahl. Ein Weg mit größerer Zahl rückt vor, soweit die Abhängigkeiten es zulassen.

| | Aufgabe | Einträge (erlaubt, sichtbar) | Stufe | hängt ab von | Umfang [A] |
|---|---|---|---|---|---|
| **A0** | Zählung auf Ottos Bestand | — | erledigt (28.11.2026) | — | — |
| **A1** | Stufe `display` für gelistete Einträge nach Klasse (F7–F9), `display_unmodified` für K5, Schalter `paid_offer` für K4; Anzeige-Block und Zustände `display_review`, `display_hidden` in Postgres (Migration); Felder im Lesepfad der API; Nachträge B11, B13 | Voraussetzung | B | — | ~350 Zeilen |
| **A2** | Prüfschritt `harvest-display` mit Warteschlange, Profilen, Abbruchregeln, maschineller Prüfung je Block, `display_rules.yaml`, Freigabe nach Regeln, Nachprüfung mit `display_hidden`; Allowlist aus Blöcken (F10, F11) | Voraussetzung | B | A1 | 2–3 PRs |
| **A2a** | **Lizenzregeln für die Kartenwege (Ergänzung Otto, 28.11.2026):** (1) Ursache klären, warum 8 289 sichtbare Einträge eine Lizenz tragen, die `terms.yaml` nicht kennt; (2) die wartenden Lizenzangaben aus `docs/harvest/laeufe/<Tag>/lizenzangaben.md` der Läufe, geordnet nach der Zahl der Einträge mit Kartenweg (zuerst Kartendienste); `license-checker` schlägt je Angabe Klasse und Belegstelle vor, Otto stuft in `terms.yaml` bzw. `spellings.yaml` ein. Danach nimmt der Prüfschritt diese Einträge von selbst | ~14 500 (davon ~13 400 Kartendienste) | C (Vorschlag), Einstufung Otto | A2 (Ergänzung Otto); fachlich unabhängig | Bericht + Vorschlagsliste |
| **A3** | Kartendienste: Profile `map-wms`, `map-wmts`, Reader `mapimage`, Route, Legende, Attribution; Frontend-Ebene „Map image“; Zahl der Dienste ohne EPSG:3857 im ersten Lauf (F2, A11) | 10 001 (+2 955 aus `link_hidden`) | B | A1, A2 | 2 PRs |
| **A4** | Vektor-Import: Spike GDAL im Image (F4) und Messung der Grenzen §5.4; Job für **Dateien und für WFS/OAPIF bis zur Grenze** (derselbe `ogr2ogr`-Weg), ZIP mit genau einem Datensatz; Ablage, Frist, MVT-Route, **automatischer Stil** (§5.5 Punkt 2), Frontend-Ebene, Klick | bis 20 456 (8 247 Dateien, 12 209 Dienste, Überschneidung offen) + bis 4 882 aus ZIP | C (Spike), dann B | A1, A2, F4 | Spike + 4 PRs |
| **A5** | Stil der Quelle: Teilmenge SLD/QML nach MapLibre; Legende aus Stil | verbessert A4, keine neuen | B | A4 | 1–2 PRs |
| **A6** | Raster: Profil `raster-file`, Wandlung nach COG, Kopie, Standard-Darstellung; **NetCDF direkt** über den Leseweg aus `adr/0029` (Variable und Zeitschritt der Standardansicht im Plan zu klären) | 2 545 (784 wandeln, 1 761 NetCDF) | B | A1, A2 | 2–3 PRs |
| **A7** | Vektor-Dienste über der Grenze: live je Kachel ab `min_zoom`, wo kein Kartenbild da ist | Zahl erst aus dem ersten Lauf von A4 | B | A4 | 1 PR |
| **A8** | Zuschnitt und Export für Vektoren (K1/K2) | Funktion für A4 | B | A4, F12 | 1 PR |
| **A10** | ADR „Vektoren im Rezept“ (zonale Statistik zuerst, §5.7) | — | C | A4 | ADR |
| **A11** | nur bei Bedarf: Umprojektion von Kartenbildern für K1/K2 (K-c, §4.1), wenn der erste Lauf von A3 die Schwelle aus §4.1 überschreitet | offen | C, dann B | A3, erster Lauf | offen |
| **A12** | Anzeige-Einträge in der Suche: A12a Backend (Filter `display`, Rang, `search_extent`, Zählung TIME), A12b Frontend (zwei PRs), A12c Vektoren | alle sichtbaren Blöcke | B | A3 (A12a), A12a (A12b), A4 PR 2 und A4b (A12c) | Plan `plans/anzeige/a12-anzeige-in-der-suche.md` |
| **A13** | Klick auf ein WMS-Kartenbild: Attribute an der Stelle über `GetFeatureInfo` (Wunsch Otto, 02.12.2026): A13a Backend (zwei PRs: Probe, Migration, Nachprobe, Zählung; dann Abfrage und Route), A13b Frontend, A13c WMTS (ruht) | alle sichtbaren WMS-Blöcke mit Stufe `display`, die ihn anbieten | B | A3, A4 (Tafel „Attributes“) | Plan `plans/anzeige/a13-wms-klick.md` |
| **A9** | OGC API Tiles/Maps (`map-ogcapi`): **ruht**, keine Einträge im Bestand; wieder vorlegen, wenn eine Zählung welche zeigt | 0 | A | A3 | 1 PR |

**Nachtrag 2026-12-18 (A4b PR 2 gebaut):** Höchstdauer (F6), ein Dienst-Auftrag je Adresse und Lauf (F13, Option 3), Verwerfen von Objekten ohne Geometrie bei Diensten und Dateien (F16, F19) und die Zahlen je Host im Bericht (F14) sind gebaut; der Rückfall der Warteschlange entfällt mit A23 (§19.4). Keine Migration. F17 (Zahlen in `detail`) und F18 (Erneuerung bleibt so) hat Otto am 18.12.2026 entschieden (Plan §10c). Der Schritt hält Hosts mit längerem `interval_s` in `hosts.yaml` nicht mehr zurück (`host_interval` entfällt; Otto, 18.12.2026, nach QS-2): Der Worker hält den längeren Abstand der Zeile für jede Seite (`jobs/source_hosts.py` `display_turns`, `readers/vector_source.py` `_turn`); `address_shared` bleibt.

**Nachtrag 2026-12-05 (A14a):** A6 ist A14 mit den Teilen A14a (Probe und Kopie), A14b (Kachel und Karte), A14g (ZIP), A14c (NetCDF/HDF5), A14d (Suche), A14e (ADR Processing) und A14f (ruht); Reihenfolge und Umfang in `plans/anzeige/a14-raster-dateien.md` §10.

**Warum A3 vor A4, obwohl Vektor zusammen mehr Einträge hat:** A4 hängt am Spike zu GDAL (neue Abhängigkeit im Image, F4) und braucht vier PRs. A3 braucht keine neue Abhängigkeit und bringt 10 001 Einträge mit zwei PRs. Außerdem zeigt A3 einen Teil der WFS-Einträge schon als Bild (Überschneidung oben). A4 bringt danach Klick und Export.

**Nicht im Schnitt:** ATOM-Feeds (276) und WCS (155) brauchen eigene Protokolle (ATOM: M5-09; WCS: Coverage-Abfrage). HDF/GRIB (16) folgen `adr/0029`. Tabellen, Dokumente und Seiten (`rest`) haben keine Karte. *Nachtrag 2026-12-17:* Tabellen mit Gebietsschlüssel bekommen eine Karte über A21 (§19).

## 11. Widersprüche zu bestehenden Regeln

| Regel | Widerspruch | Vorschlag |
|---|---|---|
| `terms.yaml`, Kopf: gelistete Einträge immer `catalog` | Anzeige-Weg braucht `display` | mit A1 ändern, nach F7–F9 |
| `adr/0031` §8: Format nicht gelesen → gelistet | Anzeige ohne vollen Weg | Nachtrag: dritter Weg „Anzeige“; §8 gilt weiter für den vollen Weg |
| `adr/0031` §9 Fall 7, M5-36: Zeile je Host von Otto | Tausende Hosts | F10 |
| `adr/0031` §4.1 (Q1): Otto merged jeden vollen Eintrag | Anzeige ohne Blick von Otto | kein Widerspruch: gilt für den vollen Weg; der Anzeige-Weg folgt `adr/0033` §8.5 (Vorgabe Otto, 28.11.2026) |
| `adr/0032` §5.3: Auslegung von Prinzip 1 nur für Pyramiden | Vektor- und Rasterdateien mit Frist und Verlängerung | Auslegung auf `display/` erweitern (F3) |
| Prinzip 13, Nachtrag 15.11.: Nische (Raster) für volle Einträge | Anzeige jetzt für alle Datentypen | Nachtrag: gilt für Processing; Anzeige folgt der Lizenz (Vorgabe 28.11.) |
| B11: ND nur Katalogeintrag | F9 = 1 lässt unveränderte Kartenbilder zu | entschieden (Otto, 28.11.2026); Nachtrag in B11 mit A1 |
| `adr/0032` §5.1 P4: fremde Pyramide (WMTS) verworfen | Kartendienste werden angezeigt | kein Widerspruch: P4 betraf die Werte eines vollen Eintrags; hier ist das Bild der einzige Inhalt |
| `architekturplan.md` 6.2, Rang 4: „Altformat ohne Range-Zugriff: nur Katalogeintrag“ | Wandlung nach COG | Nachtrag: Rang 4 gilt nur noch für Formate, die weder gewandelt noch gelesen werden (ECW) |

## 12. Fragen an Otto — beantwortet am 2026-11-28

**Antworten (Otto, 28.11.2026):** F1–F13 jeweils **Option 1** (Empfehlung), mit zwei Ergänzungen:

1. **Zu F8:** ein Schalter, der K4-Einträge vom Bild nimmt, sobald es ein kostenpflichtiges Angebot gibt, mit Verweis auf M6. Eingetragen in §0, §7.2, §8.5, §10 (A1), §14.
2. **Zu F2:** Wie viele Kartendienste kein EPSG:3857 anbieten, soll die Zählung zeigen; bei vielen wird Option 2 (Umprojektion für K1/K2) eine Folgeaufgabe. Die Zählung aus Anhang A kann das nicht zeigen, weil sie keine Capabilities abruft; die Zahl kommt aus dem ersten Lauf des Prüfschritts. Eingetragen in §4.1, §10 (A11), §14.

**F1 — Dritter Weg „Anzeige“ (§3)?**
1. Gelistete Einträge bekommen einen Anzeige-Block in Postgres, ohne YAML und ohne Onboarding-PR; Processing bleibt beim vollen Weg **(Empfehlung)**
2. Anzeige nur über den vollen Weg (YAML je Datensatz)
3. Kein neuer Weg; die Vorgabe wartet auf mehr Formate im vollen Weg

**Antwort F1 (Otto, 2026-11-28): 1.**

**F2 — Kartendienste (§4)?**
1. Proxy über `gateway`, Bild unverändert, nur EPSG:3857, Legende und Attribution aus den Capabilities; ohne EPSG:3857 bleibt gelistet **(Empfehlung)**
2. Wie 1, zusätzlich Umprojektion auf dem Server für K1/K2
3. Nur WMTS (kachelbar), kein WMS

**Antwort F2 (Otto, 2026-11-28): 1.** Ergänzung: Die Zahl der Kartendienste ohne EPSG:3857 entscheidet über Option 2 als Folgeaufgabe (§4.1, A11).

**F3 — Vektoren live oder vorab (§5.1, §5.2)?**
1. Vorab als FlatGeobuf und PMTiles im Objektspeicher, 30 Tage mit Verlängerung nach Prüfung der Fassung (Auslegung von Prinzip 1 wie bei Pyramiden); große Dienste als Kartenbild, sonst live ab Mindestzoom **(Empfehlung)**
2. Alles live je Kachel, nichts gespeichert (Dateien wie SHP im ZIP dann nicht anzeigbar)
3. Import in PostGIS mit Live-Kacheln (Martin o. ä.)

**Antwort F3 (Otto, 2026-11-28): 1.**

**F4 — Werkzeug für Vektoren (§5.3)?**
1. GDAL ≥ 3.8 als `ogr2ogr` im Image mit den nötigen Treibern; Quelle (Debian-Paket oder eigener Bau) klärt ein Spike; tippecanoe erst bei Bedarf **(Empfehlung)**
2. `pyogrio` als Python-Abhängigkeit plus tippecanoe
3. Nur eigene Leser in Python (wie `pyshp`), Formate schrittweise

**Antwort F4 (Otto, 2026-11-28): 1.**

**F5 — Stil (§5.5)?**
1. Stil der Quelle (SLD/QML, Teilmenge), sonst automatisch nach Klassenspalte bzw. Geometrie aus der festen Palette; keine Farben von Hand **(Empfehlung)**
2. Immer automatisch, Stil der Quelle nie
3. Nur Stil der Quelle, ohne Stil keine Anzeige

**Antwort F5 (Otto, 2026-11-28): 1.**

**F6 — Weitere Raster (§6)?**
1. Nach Probe: gekachelt mit Übersichten direkt, sonst verlustfrei nach COG wandeln, Frist wie F3; ECW nie **(Empfehlung)**
2. Immer wandeln
3. Nur direkt lesen, nie wandeln

**Antwort F6 (Otto, 2026-11-28): 1.**

**F7 — K3 (gleiche Bedingungen) auf der Karte (§7.2)?**
1. Anzeige ja, mit Vermerk der Lizenz; kein Export, kein Processing **(Empfehlung)**
2. Anzeige und Export unter derselben Lizenz
3. Nein, bleibt `catalog`

**Antwort F7 (Otto, 2026-11-28): 1.**

**F8 — K4 (nicht kommerziell) auf der Karte (§7.2)?**
1. Anzeige ja, solange die Plattform kein kostenpflichtiges Angebot hat; Wiedervorlage mit dem Geschäftsmodell; kein Export **(Empfehlung)**
2. Nein, bleibt `catalog`
3. Anzeige ja, unabhängig vom Geschäftsmodell

**Antwort F8 (Otto, 2026-11-28): 1.** Ergänzung: Schalter `paid_offer`, der K4-Einträge vom Bild nimmt, sobald es ein kostenpflichtiges Angebot gibt (§7.2, M6).

**F9 — K5 (keine Bearbeitung) auf der Karte (§7.2)?**
1. Nur das unveränderte Kartenbild der Quelle (Stufe `display_unmodified`); keine Kopie, kein eigener Stil; Nachtrag in B11 **(Empfehlung)**
2. Nein, bleibt `catalog`, bis eine Rechtsberatung vorliegt (B11 wie heute)
3. Auch formatgewandelte Daten (CC 4.0 §2(a)(4)), aber ohne eigenen Stil

**Antwort F9 (Otto, 2026-11-28): 1.**

**F10 — Hosts des Anzeige-Wegs (§8.6)?**
1. Keine Zeile in `hosts.yaml`; Vorgabewerte; Zulassung mit der Freigabe nach Regeln, neue Hosts stehen nur in den Laufdateien; Sperre über `blocked.yaml`; Zeile nur für Abweichungen **(Empfehlung)**
2. Jeder neue Host einzeln durch dich wie heute (`hosts_confirmed`, Zeile in `hosts.yaml`)
3. Wie 1, aber höchstens 200 neue Hosts je Lauf; der Rest wartet auf den nächsten Lauf

**Antwort F10 (Otto, 2026-11-28): 1.**

**Freigabe der Anzeige (§8.4): entschieden (Otto, 28.11.2026)** — nach festen Regeln wie seit M5-67, maschinelle Prüfung jedes Blocks und der Stichprobe, nichts zum Ansehen. Die frühere F11 entfällt.

**F11 — Lage prüfen, wenn der Eintrag keine eigene Ausdehnung hat (§8.4)?**
1. Gegen die Ausdehnung der Quelle (Capabilities, Kopf der Datei) und die Region des Eintrags; passt beides nicht zusammen oder fehlt beides, wartet der Block **(Empfehlung)**
2. Ohne Lageprüfung freigeben, wenn die übrigen Prüfungen bestehen
3. Solche Einträge nie anzeigen

**Antwort F11 (Otto, 2026-11-28): 1.**

**F12 — Zuschnitt, Export und Processing für Vektoren (§5.6, §5.7)?**
1. Zuschnitt und Export (GeoPackage, GeoJSON, FlatGeobuf) nur für K1/K2; Processing erst mit eigenem ADR, zonale Statistik zuerst **(Empfehlung)**
2. Nur Anzeige und Klick, kein Export
3. Export auch für K3 unter derselben Lizenz

**Antwort F12 (Otto, 2026-11-28): 1.**

**F13 — Reihenfolge (§10)?**
1. A1 und A2 zuerst, dann nach deiner Zählung (Anhang A); vorläufig Kartendienste, Vektor-Dateien, Raster, Vektor-Dienste **(Empfehlung)**
2. Feste Reihenfolge wie in §10, unabhängig von der Zählung
3. Erst die Zählung, dann ein neuer Schnitt in einem Nachtrag

**Antwort F13 (Otto, 2026-11-28): 1.**

## 13. Risiken und Grenzen

- **Last an den Quellen:** Tausende Kartendienste kleiner Behörden sind nicht für Plattform-Last gebaut [A]. Gegenmittel sind Verbindungen und Unterbrecher je Host, kein Vorab-Laden und keine verlängerte Cache-Zeit.
- **Personenbezug in Attributen:** Offene Vektordaten können Namen oder Adressen enthalten [A]. Die Plattform zeigt nur, was die Quelle unter offener Lizenz veröffentlicht. Ein Herausgeber, der Entfernung wünscht, nutzt die Sperrliste (`adr/0033` §9).
- **Qualität der Metadaten:** Formatangaben in CKAN sind oft leer oder falsch. Die Zählung schätzt aus Format, Medientyp und Adresse; erst die Probe weiß es genau. Viele Ressourcen sind ZIP mit unbekanntem Inhalt (eigene Spalte `archive`).
- **Zwei GDAL im Image** (F4): Konflikte bei Versionen und Konfiguration. Deshalb ein Spike vor dem Bau.
- **Maschinelle Prüfung statt Blick (Vorgabe Otto):** Die Prüfung erkennt leere, einfarbige, fehlerhafte und falsch liegende Bilder, aber nicht einen falschen Inhalt an der richtigen Stelle (z. B. ein anderes Thema desselben Dienstes) [A]. Otto trägt dafür die Verantwortung wie bei `adr/0033` §8.5. Gegenmittel: Schutz je Host und Profil, Nachprüfung, Rücknahme mit `revoked_on` und `blocked.yaml`.
- **SLD-Übersetzung:** Komplexe Stile (Muster, Signaturen) gehen verloren. Gezählt im Block, ohne Hinweistext.
- **Recht:** §7 ist kein Rechtsrat. F7–F9 entscheidet Otto. B11 nennt für ND ausdrücklich die Rechtsberatung.
- **Stufe C:** Alle Zeiten, Größen und Kosten in §5.4, §8.3 und §9 sind Schätzungen [A]. Die Primärdokumente zum Stand der Technik sind nicht gelesen [S].

## 14. Folgen

- **Entscheidungslog:** Zeilen für die Vorgabe vom 28.11.2026 mit Entwurf, für die Freigabe nach festen Regeln und für die Annahme (alle 28.11.2026).
- **Nach Annahme:**
  - Nachträge in `adr/0031` §8 (dritter Weg), `adr/0032` §5.3 (Auslegung für `display/`), `adr/0033` §4 (Anzeige-Block, Freigabe);
  - `KLAERUNGEN` B11 (Stufe je Klasse und Weg) und B13 (Anzeige-Block in Postgres);
  - `projektuebersicht.md` Prinzip 13;
  - `architekturplan.md` 6.2 (Rang 4) und 3.1 (Reader `mapimage`; keine neue Importregel).
- **M6:** Die Aufgabe, die ein kostenpflichtiges Angebot einführt, setzt `paid_offer: true` (F8, §7.2); Nachtrag im Projektplan bei M6.
- **Nach dem ersten Lauf des Prüfschritts:** Zahl der Kartendienste ohne EPSG:3857 je Klasse; über der Schwelle aus §4.1 wird A11 angelegt.
- **Lizenzregeln für die Kartenwege (A2a, Ergänzung Otto 28.11.2026):** Rund 14 500 Einträge (davon rund 13 400 Kartendienste) haben keine eingestufte Lizenz (`unknown` bzw. `needs_rule`) und kommen erst nach einer Runde Lizenzregeln auf die Karte. Grundlage sind die wartenden Angaben in `docs/harvest/laeufe/<Tag>/lizenzangaben.md` der Läufe; die Einstufung bleibt bei Otto.
- **Offener Punkt aus A2a (F8 = 1, Otto 29.11.2026), Stufe B:** `ckan.py` merkt sich die Lizenz je Ressource; für das Kartenbild entscheidet die Lizenz des Dienstes. Betroffen sind 5 489 wartende Kartendienste bei govdata, in deren Fund eine offene Lizenz und `other-closed` zugleich stehen, davon 5 062 mit `cc-zero` und `other-closed` (Zahlen in `plans/anzeige/a2a-lizenzregeln.md` §9). Bis dahin bleiben sie gesperrt. Die Aufgabe plant Otto.
- **Folgeaufgabe Processing (Otto, 29.11.2026):** Einfaches Processing für Raster aus dem Weg „Anzeige“. Nur Raster der Klassen K1 und K2 mit bekannter Einheit: Statistik in der AOI, Zuschnitt, Export, Band-Rechnung; keine datensatz-spezifischen Schritte. Kartendienste und Vektoren sind ausgenommen; Vektoren bekommen einen eigenen ADR mit zonaler Statistik (A10, §5.7). Stufe, Umfang und Reihenfolge stehen noch nicht fest.
- **Offener Punkt aus M5-25 (F1 = 1, Otto 29.11.2026):** Mit dem Weg „Anzeige“ prüfen, ob Einträge mit eigenem Kartenbild in JSON-LD und Sitemap kommen. Heute stehen nur volle Einträge darin (`docs/plans/m5/m5-25-json-ld-sitemap.md` §7a).
- **A11 (Umprojektion):** Ob A11 angelegt wird, richtet sich nach den Zahlen der Notiz `no_3857` aus dem ersten Lauf von A3 (Schwelle in §4.1; Vorgaben Otto 30.11.2026 in `docs/plans/anzeige/a2-pruefschritt.md` §7a). Den Plan von A2 (§7a) schreibt A3 fort.
- Die Aufgaben A1–A11 mit A2a kommen in den M5-Plan bzw. das Backlog durch die nächste Doku-Aufgabe oder durch Otto, nicht in diesem PR.

## 15. Quellen

**Im Repo [P]:** `CLAUDE.md`; `docs/ENTSCHEIDUNGEN_2026-09-18.md`; `docs/KLAERUNGEN.md` B8–B13; `docs/projektuebersicht.md` §2, §5; `docs/architekturplan.md` 0, 3.1, 6.1–6.5, 7.3, 12.3; `docs/adr/0011`, `0014`, `0015`, `0022`, `0023`, `0025`, `0029`, `0031`, `0032`, `0033`, `0035`, `0037`; `docs/plans/m5/m5-20-lizenzliste.md`; `docs/ENTSCHEIDUNGSLOG.md` (25.11.–27.11.2026). Code: `backend/earthx/catalog/licences.py`, `backend/catalog/licenses/terms.yaml`, `backend/earthx/catalog/migrations/021_listed_entry.sql`, `032_listing_approval.sql`, `034_delivery_page.sql`, `037_link_check.sql`, `backend/earthx/discovery/extract.py`, `report.py`, `probe.py`, `backend/earthx/access/aoi_upload.py`, `frontend/package.json`, `docker-compose.yml`, `scripts/m5-66-messung.ps1`.

**Stand der Technik [S]** (Suchtreffer am 28.11.2026; Primärseiten von maplibre.org, protomaps.com und gdal.org aus der Sitzung nicht erreichbar):

- MapLibre: https://maplibre.org/maplibre-gl-js/docs/examples/add-a-wms-source/, https://maplibre.org/maplibre-style-spec/sources, https://maplibre.org/geojson-vt/
- OGC: https://docs.ogc.org/is/13-082r2/13-082r2.html (WMTS Simple), https://docs.ogc.org/is/20-057/20-057.html (Tiles), https://docs.ogc.org/is/20-058/20-058.html (Maps), https://docs.ogc.org/is/17-083r4/17-083r4.html (TMS 2.0), https://ogcapi.ogc.org/styles/overview.html, https://docs.ogc.org/is/12-128r19/12-128r19.html (GeoPackage 1.4)
- WMS-Beispiele: https://geoserver.org/geoserver/en/user/services/wms/basics, https://resources.arcgis.com/en/help/main/10.2/0154/01540000048n000000.htm
- Anbieter: https://operations.osmfoundation.org/policies/tiles/, https://geo.admin.ch/en/change-limits-fair-use, https://docs.geo.admin.ch/visualize-data/wmts.html, https://sgx.geodatenzentrum.de/public/gdz/lizenz/deu/nutzungsbedingungen_basemapde.pdf
- Vektor: https://github.com/protomaps/PMTiles, https://docs.protomaps.com/pmtiles/, https://gdal.org/en/stable/drivers/vector/pmtiles.html, https://github.com/felt/tippecanoe, https://github.com/maplibre/martin, https://github.com/developmentseed/tipg, https://github.com/flatgeobuf/flatgeobuf, https://geoparquet.org/releases/v1.1.0, https://cloudnativegeo.org/blog/2025/10/geoparquet-parquet-geospatial-types-a-time-of-transition/, https://gdal.org/en/stable/drivers/vector/oapif.html, https://gdal.org/en/stable/drivers/vector/wfs.html, https://github.com/geostyler/geostyler, https://docs.mapbox.com/help/troubleshooting/working-with-large-geojson-data/
- Raster: https://gdal.org/drivers/raster/cog.html, https://github.com/cogeotiff/rio-cogeo, https://www.cogeo.org/developers-guide.html, https://lists.osgeo.org/pipermail/gdal-dev/2024-November/059805.html, https://gdal.org/drivers/raster/ecw.html
- Lizenz: https://creativecommons.org/licenses/by-nd/4.0/legalcode, https://creativecommons.org/licenses/by/4.0/legalcode
- Preise: https://www.hetzner.com/storage/object-storage/pricing/, https://docs.hetzner.com/storage/object-storage/overview, https://developers.cloudflare.com/r2/pricing/, https://www.cloudzero.com/blog/s3-pricing

## 16. Nachtrag 2026-12-05: Richtung 03.12.2026

Wortlaut Otto, 03.12.2026, 14:46 bis 14:51: „Ich will mich nicht zu sehr auf die WMS-Dienste fixieren. Es soll einfach einen fertigen Workflow dafür geben.“ und „Vektoren auf denselben Stand bringen. Alles notieren, was noch fehlt bei WMS. Ich will den Fokus aber auf TIFFs, GeoTIFFs, NetCDF, Zarr usw. legen.“ Der Nachtrag ändert nicht §3 (drei Wege), §7 (Lizenz) oder §8 (Freigabe nach festen Regeln), sondern Reihenfolge und Gewicht innerhalb von §10.2. Die Restliste zu WMS steht im Backlog („Neue Punkte nach der Richtung der A-Reihe“), der Stand im Projektplan §4, die Entscheidung im Entscheidungslog (Zeile „Richtung der A-Reihe“).

### 16.1 Richtung

1. **WMS wird abgeschlossen, nicht weiter ausgebaut.** A13a und A13b sind gemergt; es fehlt die Abnahme (Kette einmal durchklicken). Danach gibt es nur Fehlerbehebungen oder ausdrückliche Wünsche.
2. **Vektoren kommen auf denselben Stand wie WMS.** Der Plan (A4b und A12c, #513) und der Speicherdeckel für `display/` (#519) sind gemergt; gebaut wird nach dem nächsten Harvest.
3. **Schwerpunkt: Raster-Dateien** (GeoTIFF/COG, TIFF, NetCDF, Zarr) aus gelisteten Einträgen. Anders als WMS sind das echte Daten: Ziel ist Anzeige **und** Processing, wo Lizenz und Technik es erlauben (Folgeaufgabe Processing, §14, Otto 29.11.2026). Plan A14 (#514) und A14a (#522, #523) sind gemergt.

### 16.2 Was „WMS fertig“ heißt

Die Kette läuft ohne Handarbeit:

| Schritt | Stand 05.12.2026 |
|---|---|
| Harvest findet, prüft und gibt frei (A1 bis A3b, F17) | läuft |
| Suche über AOI und Data catalogue: Kategorie „WMS“ mit „Add“, „Show on map“, „Source“ (A12 bis A12e) | läuft; Abnahme ok (Otto, 05.12.2026) |
| Anzeige zugeschnitten, Legende oder „No legend“, Link zum Anbieter | läuft |
| Klick zeigt Attribute (`GetFeatureInfo`, A13a, A13b) | gemergt; aktiv nach der Nachprobe im nächsten Harvest |
| Monatliche Nachprüfung hält den Bestand aktuell | läuft |
| Abnahme durch Otto | Suche und Katalog ok; Klick nach dem nächsten Harvest |

Vor dem Abschluss fehlen die Abnahme des Klicks und der Prüflauf `a12e-links` nach dem nächsten Harvest (`resolver` = 0). Vor dem täglichen Harvest auf dem Server (M6) fehlen der Takt je Adresse in `gateway` (A13 F13, `docs/go-live.md` V7), die Klärung, wer dort die Anzeige freigibt (V6), und die Beachtung früherer Namen in der `robots.txt`-Prüfung (EarthX → MuninEarth). Bewusst liegen bleiben: WMTS (A13c), A11 (Umprojektion; Folge: in der Schweiz gibt es heute kaum WMS-Treffer, was Otto am 05.12.2026 als richtig bestätigt hat), der PNG-Export der WMS-Ansicht, `display` zusammen mit `q`, SLD mit GeoServer-Erweiterungen oder `.lyrx` und die weiteren Punkte der Backlog-Liste.

### 16.3 Vektoren: gleicher Stand wie WMS

Heute werden Vektordateien mit A4 zu PMTiles (Ansicht mit Attributen), sichtbar ab dem nächsten Harvest; noch kein Vektor ist importiert. Der Bestand: rund 18 000 Einträge nur mit Vektoren, rund 8 000 mit WMS und Vektoren. „Gleicher Stand“ heißt dieselbe Kette: Harvest prüft und gibt frei, eine eigene Kategorie im Data catalogue mit eigener Bezeichnung (nicht „WMS“) mit „Add“, „Show on map“, „Source“, Suche über AOI mit Zuschnitt, Klick zeigt Attribute, Nachprüfung. Bau: A4b (WFS, OAPIF) und A12c (Vektoren in Suche und Data catalogue). Der Speicher unter `display/` hat einen gemeinsamen Deckel (`EARTHX_DISPLAY_STORE_CAP_GB`, lokal 10, Server 300 GB; Vektoren und Raster-Kopien zählen zusammen).

### 16.4 Raster: Schwerpunkt

Plan A14: TIFF-Profil 1 736 Einträge, davon 1 117 Dateien bis 2 GB (zusammen 32 GB) und 23 Dateien über 2 GB (88 GB); NetCDF 1 757 BSH-Zeitreihen (rund 74 000 Dateien); rund 318 ZIP-Zeilen. A14a baut Probe, verlustfreie COG-Kopie und Worker unter dem gemeinsamen Deckel; direkt lesbare COGs werden nicht kopiert, Dateien über 2 GB nur mit internen Übersichten direkt gelesen. Probelauf vom 05.12.2026: 6 von 6 bestanden, 0,27 s je MB, Speicherspitze 773 MB, Kopie zu Quelle 1,14 bis 1,21. Als Nächstes laut Plan: A14b (Anzeige über den `tiler`), A14d (Suche und Marke), A14g (ZIP); Zarr (A14f) ruht. Processing auf diesen Rastern folgt nach der Anzeige (§14, Folgeaufgabe Processing, und A14e).

### 16.5 Stand der Reihenfolge in §10.2

- **Raster zuerst (Otto, 05.12.2026, F2 = 1):** A14b, A14d, A14g (A14a ist gemergt); Processing danach.
- **Nach dem nächsten Harvest:** Abnahme des Klicks bei WMS, Prüflauf `a12e-links`, danach der Bau von A4b und A12c (der Harvest bringt die ersten Vektoren aus A4).
- **Ruhen:** A11, A13c (WMTS), A9 und A14f (Zarr), bis Otto sie anfordert oder eine Zählung die Schwelle zeigt.
- **Konkretisierung:** Die Richtung vom 03.12.2026 nannte Raster als Schwerpunkt und Vektoren als „auf denselben Stand“ ohne Reihenfolge; Otto hat sie am 05.12.2026 festgelegt (Zeile „Reihenfolge Raster vor Vektoren“ im Entscheidungslog).

## 17. Nachtrag 2026-12-16: WMS aus dem Katalog und von der Website (A20)

Wortlaut Otto, 16.12.2026: „Alles, was wir zu WMS gesammelt haben, bleibt, verschwindet aber komplett aus dem Katalog und der Website; echte Daten bekommen den Schwerpunkt.“ Der Nachtrag ändert nicht §3 (drei Wege), §7 (Lizenz) oder §8 (Freigabe nach festen Regeln) und nimmt §16.2 („WMS fertig“) nicht zurück: Er schaltet die Anzeige ab, nicht den Bestand.

### 17.1 Ein Schalter

`show_wms` in `backend/catalog/display_rules.yaml` (F1 = 1, Otto 16.12.2026), Stand `false`. Die Datei lesen `api` (einmal je Prozess, eine Änderung gilt ab dem nächsten Start) und der Harvest. Umkehrbar durch `true`, ohne neuen Import: Tabellen, Blöcke und deren Zustand bleiben unberührt, `catalog-load` rechnet nichts anders.

### 17.2 Was bei „aus“ nicht mehr zu sehen ist

| Ort | Wirkung |
|---|---|
| Collection Search mit `display` (`map`, `wms`) | kein WMS-Treffer; `numberMatched` zählt keinen; `wms` bleibt ein gültiger Name und liefert eine leere Seite |
| Einträge (Suche, Data catalogue, `GET /stac/collections/{id}`) | `earthx:display` fehlt bei WMS; der Eintrag steht wie vor A1 da (Metadaten, „Source“) |
| Kachel-, Legenden- und Info-Route | `404` wie für einen Block, der nicht da ist; keine Anfrage an den Anbieter |
| `GET /catalogue/display` | `{"wms": false}`; die Oberfläche blendet Gruppe „WMS“, Kachel „WMS“, Marken, „Add“, „Show on map“, Klick und Download-Knopf der WMS-Ebenen aus (Frontend-PR). Eine Antwort, die fehlt oder fehlschlägt, gilt als „aus“. |
| Vektoren, Raster, WMTS | unverändert |

Die eine Regel `servable_blocks` (Python) und `servable_sql` (Suche) schließt WMS bei „aus“ gleichermaßen aus; der Test `test_while_wms_is_off_the_search_and_the_tile_route_serve_no_wms_and_agree` hält beide aneinander.

### 17.3 Harvest pausiert (F2 = 1)

Bei „aus“ fragt der Lauf `harvest-display` keinen WMS-Anbieter an: keine Probe neuer Einträge, keine Prüfung und Nachprüfung sichtbarer Blöcke (`due_blocks`), keine Nachprobe `GetFeatureInfo` (Schritt `info`, `--info-only` tut nichts). Der Zustand der Blöcke bleibt, wie er war; nichts wird versteckt oder gelöscht. Nach dem Einschalten holt die Rotation nach, was fällig ist (`recheck_days`, `max_per_host`, `budget_minutes`), in Teilen über mehrere Läufe, nicht auf einmal. Grund: Der Lauf vom 06.12.2026 hat den Großteil der Last bei den Anbietern gemacht.

### 17.4 Bleibt

Tabellen, Migrationen, Code, Prüfungen und Routen. Der Bestand („alles, was wir gesammelt haben“) und die Fixtures bleiben.

## 19. Nachtrag 2026-12-17: Ein Block je Art (A23)

Wortlaut Otto, 17.12.2026 (A4b F12 = 2): Ein gelisteter Eintrag kann mehr als einen Anzeige-Block haben. Einträge mit einem WMS-Block und einem WFS bekommen einen zweiten Block für den Vektor; der WMS-Block bleibt erhalten. Der Nachtrag ändert nicht §3 (drei Wege), §7 (Lizenz), §8 (Freigabe nach festen Regeln) und nicht §17 (WMS aus der Oberfläche). Die Nummer §19 steht, weil A22 und A21 auf ihren Branches je einen eigenen §18 führen. Plan und Prüflauf: `docs/plans/anzeige/a23-block-je-art.md`.

### 19.1 Schlüssel

Die Art eines Blocks (`art`) folgt aus seiner `kind`: `map` für `map_wms`, `map_wmts`, `map_ogcapi` (drei Wege zu einem Bild), dazu `vector`, `raster` und später `table`. Migration 057 macht sie zur erzeugten Spalte (`split_part(kind, '_', 1)`) und legte neben die alten Schlüssel `dataset_id` den eindeutigen Schlüssel `(dataset_id, art)` von `earthx_listed_display` und `earthx_display_check`; die Prüfung bekam `art` (für Altzeilen aus dem Block, sonst aus dem Profil) und einen Trigger, der `art` füllte, wo ein altes Image sie nicht schrieb. Die Migration A23b (058), ein PR für sich, nahm die alten Schlüssel und den Trigger weg und machte `(dataset_id, art)` zum Primärschlüssel; `earthx_display_raster` hängt seitdem am Raster-Block. Seitdem gilt: ein Eintrag hat höchstens einen Bild-Block, einen Vektor-Block und einen Raster-Block, jeden mit eigener Prüfung. `earthx_display_raster` hängt am Raster-Block; `earthx_display_import` und `earthx_display_convert` gehören je einer Art und bleiben. Bestehende Blöcke und Prüfungen bleiben unverändert (die Art alter Prüfungen ohne Block ergibt sich aus dem Profil). Ein Block schreibt die Spalte `art` nie selbst.

### 19.2 Leser

Jeder Leser wählt den Block seiner Art; die Tabelle steht im Plan (§1). Kurz:

| Leser | Wahl |
|---|---|
| Kachel-, Legenden-, Info-Route | `servable_block(…, "map")` |
| Vektorkachel-Route | `servable_block(…, "vector")` |
| Suche und `numberMatched` | ein Treffer je Eintrag; `earthx:display` nennt den Block der gefragten Art |
| Eintrag, Data catalogue | ein Block: Vektor, Raster, dann Bild (Daten vor Bild; F2); in der Suche einer, den eine Kachel bedienen darf |
| Lizenz und Suchfläche | je Block |
| Planung, Prüfung, Nachprüfung, Stapel, Freigabe | je `(Eintrag, Art)` |

Mit `show_wms: false` zählt der WMS-Block nie für Anzeige oder Sichtbarkeit: weder in `servable_blocks` noch in `servable_sql` noch im Eintrag. Der Vektor-Block desselben Eintrags bleibt sichtbar.

### 19.3 Ein Block je Eintrag und Lauf

Die Läufe, der Stapel, die Freigabedatei (`(dataset_id, version)`) und der Bericht sind je Eintrag geführt. Deshalb nimmt die Warteschlange je Eintrag und Lauf nur die Art, die am längsten nicht geprüft wurde; die andere steht unter `later`. `due_blocks` gibt je Eintrag den am längsten ungeprüften Block aus und übergeht einen, den `robots.txt` hält, wenn der andere gefragt werden darf. Die beiden Blöcke eines Eintrags wechseln sich ab (F1).

### 19.4 Folgen für A4b PR 2

Der Rückfall der Warteschlange (A4b F2 = 1) entfällt: `vector-service` wird für jeden Eintrag ohne Vektor-Block geplant, auch mit Bild-Block. Das erhöht die Last bei den Anbietern (auf dem Bestand haben rund 855 der 1 050 sichtbaren WMS-Einträge einen Vektor), begrenzt durch `per_run` und die Grenzen je Adresse (M6-29, M6-30).

### 19.5 Rückweg und Ausrollen

057 war additiv (F4 = 1, Otto, 17.12.2026): Ein Image von vor A23 lief auf dem neuen Schema weiter, das Image von A23 auf dem alten Schlüssel ebenso; solange der alte Schlüssel stand, plante die Warteschlange keinen zweiten Block (`keys_are_wide`). `down/057` verliert nichts. **Gebaut (A23b, Migration 058, Auftrag Otto, 17.12.2026; Draft-PR, Merge durch Otto):** Nachdem alle Images, auch die des Profils `harvest`, neu gebaut waren, nahm 058 die alten Schlüssel und den Trigger weg; `keys_are_wide` und der Zweig für den schmalen Schlüssel sind aus dem Code entfernt, die Testhilfe `wide_keys.py` entfällt. Der Rückweg `down/058` behält je Eintrag den sichtbaren Block, der kein WMS ist (bei zwei davon die Daten vor dem Bild, F5; sonst einen sichtbaren, sonst den ersten der Arten `map`, `raster`, `table`, `vector`), und löscht den zweiten mit seiner Prüfung (F3, von Hand); die nächste Ernte baut ihn neu. Nach dem Merge baut Otto die Images neu; nicht während eines Harvest mergen. Plan §6.

### 19.6 Fragen

F1 (ein Block je Eintrag und Lauf), F2 (`earthx:display` bei zwei sichtbaren Blöcken), F3 (Rückweg) und F4 (Ausnahme von „Rückwärts lauffähig“) sind am 17.12.2026 entschieden, F1 bis F3 nach Empfehlung, F4 = 1 (Plan §3).

---

## 18. Nachtrag 2026-12-17: Nur Anzeigbares auf der Website (A22)

Wortlaut Otto, 17.12.2026: „Ich will eigentlich nur Sachen haben, die wir auch anzeigen können. Ziel ist, die übrigen auch anzeigen zu können.“ Der Nachtrag ändert nicht §3 (drei Wege), §7 (Lizenz) oder §8 (Freigabe nach festen Regeln). Er sagt, welche gelisteten Einträge die API nennt; er löscht und stoppt nichts. Plan: `docs/plans/anzeige/a22-nur-anzeigbares.md`.

### 18.1 Ein Schalter

`listed_visible` in `backend/catalog/display_rules.yaml` (F1 = 1, Otto 17.12.2026), Stand `displayable`; der andere Wert ist `all` (jeder veröffentlichte gelistete Eintrag, wie vor A22). `api` liest ihn einmal je Prozess, eine Änderung gilt ab dem nächsten Start. Ein anderer Wert oder ein fehlender Schlüssel ist ein Fehler beim Lesen der Datei. Von Hand gebaute `DisplayRules` sagen `all`, damit Aufrufer, die den Schalter nie nennen, sich nicht ändern.

### 18.2 Die Regel

Ein gelisteter Eintrag ist **anzeigbar**, solange er einen Block hat, den die Kachel-, Legenden- oder Vektorroute jetzt ausliefern dürfte: genau die Bedingung von `servable_sql` (`display_checks.py`), also Block sichtbar mit Stufe und Freigabe, Eintrag veröffentlicht, Lizenzklasse erlaubt die Art, Host nicht gesperrt, `show_wms` (§17) eingehalten. Eine Prüfung, die den Block erst anlegt („Import angefordert“, Zustand `display_review`), macht den Eintrag nicht anzeigbar; die bestandene Prüfung mit Freigabe nach festen Regeln (§8.4) tut es. Eine Art, die später dazukommt (Tabellen aus A21, Vektordienste aus A4b), läuft über dieselbe Regel und braucht hier keine Änderung. Volle Einträge der Registry sind immer anzeigbar. Ausgenommen sind Arten, die die Karte noch nicht zeigt: heute `raster` (§18.5).

### 18.3 Was bei `displayable` nicht mehr zu sehen ist

| Ort | Wirkung |
|---|---|
| Data catalogue (`GET /stac/collections` ohne `q`) | Seiten und `numberMatched` zählen nur anzeigbare gelistete Einträge; eine Gruppe ohne Eintrag fällt weg (das tut die Oberfläche schon) |
| Suche mit `q` (Volltext, Trigramme, Vektorarm der Hybrid-Suche) | die Bedingung steht in beiden Quellen vor jedem Rang; `numberMatched` zählt nur anzeigbare |
| Collection Search mit `display` | unverändert (hat die Regel schon) |
| `GET /stac/collections/{id}` (Datensatzseite, auch der Link `?dataset=`) | `404` wie für einen unbekannten Eintrag (F2 = 1, Otto 17.12.2026); ein Grabstein bleibt `410` (`adr/0033` §9) |
| `GET /stac/collections/{id}/items` und Suche in einem solchen Eintrag | wie für einen unbekannten Eintrag |
| Datensatzseite `/datasets/{id}`, JSON-LD, Sitemap | nichts zu tun: sie kommen aus der Registry im Speicher und nannten nie einen gelisteten Eintrag; ein Test hält das fest |

**Warum `404`, nicht `410` oder eine Weiterleitung:** Ein ausgeblendeter Eintrag kann nach einem Lauf wieder anzeigbar werden; `410` sagt „dauerhaft weg“. Eine Weiterleitung hätte kein Ziel, das den Eintrag zeigt, und eine STAC-Route liefert JSON.

### 18.4 Bleibt

Tabellen, Blöcke, Migrationen, Code, Harvest, Prüfungen, Importe, Linkprüfung und Freigaben: Sie lesen `earthx_listed_entry` unverändert. Nichts wird gelöscht oder versteckt; ein Eintrag erscheint wieder, sobald sein Block die Regel besteht, ohne Handarbeit und ohne neuen Import. Die Suchzeilen (`earthx_dataset_search`) bleiben; die Bedingung wirkt in der Abfrage.

### 18.5 Grenzen

- Die Zahl „nachher“ im Prüfblock `a22-bestand` ist eine obere Schranke: Die Lizenzklasse rechnet `api` in Python, SQL zählt nur Zustand, Stufe und Freigabe.
- Die Bedingung ist ein `EXISTS` über `earthx_listed_display`; Postgres plant daraus einen Semi-Join. Bei vielen verborgenen Einträgen wird die Seite vom kleinen Block-Teil her gelesen. Zeit am echten Bestand: Prüfblock `a22-bestand` (Plan §6).
- Ein **Raster-Block** (A14a, Art `raster`) zählt **noch nicht** (Otto, 17.12.2026: „anzeigbar“ heißt, die Karte zeigt es). Ein Eintrag mit nur einem solchen Block fehlt im Data catalogue, in der Suche und auf der Eintragsroute, obwohl der Block sichtbar und freigegeben sein kann. **A14b schaltet ihn frei:** Mit der Kachelroute leert A14b die Liste `NOT_YET_SHOWN` in `catalog/listed_shown.py` (eine Zeile, ein Test hält beide Zustände). `servable_sql` und die Routen bleiben unberührt.
  **Nachtrag 2026-12-19 (A14b):** `NOT_YET_SHOWN` ist leer. Ein Raster-Eintrag zählt, sobald eine Kachel möglich ist: `servable_sql` bekommt dafür die Bedingung `RASTER_READY` (`catalog/display_store.py`): Werte der Fassung des Blocks, bei einer Kopie ihre Dateien, bei einem direkten Block der Auftrag in derselben Fassung (A14a F8). Route, Allowlist des `tiler`, Suche, A22 und `earthx:display` teilen sie (`plans/anzeige/a14-raster-dateien.md` §10b).
- Bei `displayable` zählt der Vektorarm der Hybrid-Suche die Treffer zuerst und liest klein genug exakt (`exact_up_to`), statt den HNSW-Index mit einem harten Filter zu durchlaufen.

---

## 19. Nachtrag 2026-12-17: Tabellen als vierte Art (A21)

Grundlage: `plans/anzeige/a21-statistik-auf-der-karte.md` (fest, Otto 16.12.2026, F1–F12 = 1).

- **Art `table`:** Ein Eintrag mit einer Tabelle (ein Wert je Gebiet) zeigt die Gebiete eingefärbt, wenn die
  Gebietsschlüssel einen Grenzsatz der Plattform treffen (Plan §3, §8.4). Der Block hält nur die Wertedatei unter
  `display/{id}/{fassung}/` mit Frist wie §5.2; die Grenzen hält die Plattform einmal für alle.
- **Grenzsätze:** je Land, Ebene und Stand in `backend/catalog/boundaries.yaml` (Entscheidung in Git, Datei über
  `gateway` mit SHA-256), gebaut im Worker zu PMTiles und `keys.json` unter `reference/boundaries/<satz>/<stand>/`,
  ohne Frist; Schlüssel und Namen zusätzlich in `earthx_boundary_key` (Migration 055). Keine Geometrie in Postgres
  (V-c in §5.1 bleibt verworfen). `catalog-load` schreibt die Sätze aus der Datei, die Hülle
  `python -m earthx.jobs.boundaries` baut sie, die Karte liest Kacheln über
  `GET /boundaries/<satz>/<stand>/{z}/{x}/{y}.mvt` nur von gebauten Sätzen (A21a PR 2).
- **Lizenz:** wie §7, dazu die Lizenz des Grenzsatzes (K1/K2 nach Ottos Einstufung). K5 hat keine Tabellen-Karte: Die
  eingefärbte Karte ist ein eigenes Bild, keine unveränderte Darstellung (Plan §7).
- **Daten vor Bild (§3):** Hat ein Eintrag einen Tabellen-Block und ein Kartenbild, zeigt er die Tabelle (Plan §8.5).
- Gebaut in A21a (Grenzen), A21b (Tabellen lesen), A21c (Harvest), A21d (Karte); Stand im Plan §11.

---

## Anhang A — Zählung auf Ottos Bestand

**Zweck:** Zahl der gelisteten Einträge je Format bzw. Dienstart und Lizenzklasse, ohne Kennungen, als Grundlage für §10.

**Was gezählt wird:**

- Zustände `published` (als `visible`), `link_hidden`, `in_review` und `needs_rule`. Nicht gezählt werden Grabsteine, Dubletten, `not_geodata`, `superseded` und `blocked`; ihre Zahl steht nur in `zustaende.csv`.
- Lizenzklasse aus `backend/catalog/licenses/terms.yaml` des Checkouts. `none` heißt: Eintrag ohne Lizenz; `unknown` heißt: eine Lizenz, die `terms.yaml` nicht kennt.
- Je Ressource eine **Sorte**: zuerst aus dem Format (Vokabular wie `discovery/extract.py`), dann aus dem Medientyp, dann aus der Adresse (`service=wms`, `/collections/…/items`, Dateiendung). Die Adresse wird nur im Postgres gelesen und nie ausgegeben.
- Je Sorte ein **Weg**:
  - `map_service`: WMS, WMTS, OGC API Tiles/Maps;
  - `vector_service`: WFS, OGC API Features;
  - `vector_file`: SHP, GPKG, GeoJSON, KML, FGB, GeoParquet, GML;
  - `raster_read`: COG, Zarr, NetCDF;
  - `raster_convert`: TIFF, JPEG2000, ASCII-Grid, IMG, ECW;
  - `raster_cube`: HDF, GRIB;
  - `raster_service`: WCS;
  - `download_feed`: ATOM;
  - `archive`: ZIP und Ähnliches;
  - `rest`: alles andere.

**Ausgaben** nach `..\earthx-ausgaben\adr-0039\` neben dem Repo, Trennzeichen `;`:

| Datei | Spalten | Inhalt |
|---|---|---|
| `sorten.csv` | `state_group; licence_class; sorte; entries; entries_https` | Einträge mit mindestens einer Ressource dieser Sorte; `entries_https`: davon mit `https`-Adresse |
| `wege.csv` | `state_group; licence_class; way; entries; entries_https` | dasselbe je Weg (ein Eintrag kann in mehreren Wegen stehen) |
| `kombinationen.csv` | `state_group; licence_class; ways; entries` | je Eintrag genau eine Zeile: seine Wege ohne `rest`, mit `+` verbunden; Grundlage für „zusätzlich je Weg“ in §10 |
| `uebersicht.csv` | `state_group; licence_class; data_kind; delivery; entries` | Gegenprobe mit den Spalten der Tabelle |
| `zustaende.csv` | `state; entries` | alle Zustände, auch die nicht gezählten |
| `lauf.txt` | — | Zeitpunkt, Zahl der Lizenzen aus `terms.yaml` |

**Aufruf** (Windows PowerShell 5.1, aus dem Wurzelverzeichnis des Repos auf `main`, `docker compose up -d postgres` läuft). Der Block unten wird aus diesem ADR auf dem PR-Branch gelesen und neben das Repo geschrieben; ins Repo kommt nichts:

```text
git fetch origin claude/dazzling-tesla-eed2n9
$adr = (git show FETCH_HEAD:docs/adr/0039-alles-anzeigbare-auf-die-karte.md) -join "`n"
$block = [regex]::Match($adr, '(?s)<!-- zaehlung-start -->\s*```powershell\n(.*?)\n```').Groups[1].Value
New-Item -ItemType Directory -Force ..\earthx-ausgaben | Out-Null
Set-Content -Encoding UTF8 ..\earthx-ausgaben\adr-0039-zaehlung.ps1 $block
powershell -NoProfile -ExecutionPolicy Bypass -File ..\earthx-ausgaben\adr-0039-zaehlung.ps1
```

Das Skript enthält nur ASCII, damit PowerShell 5.1 es ohne BOM-Fragen liest und an psql weiterreicht. Die SQL-Abfrage ist an einer Wegwerf-Datenbank geprüft (Methode, M); das PowerShell drumherum ist nicht gelaufen.

<!-- zaehlung-start -->
```powershell
<#
.SYNOPSIS
    Counts the listed entries by format or kind of service and by licence class, without ids (adr/0039, Anhang A).

.DESCRIPTION
    Windows PowerShell 5.1, no extra modules. Run it from the repository root while the compose service `postgres`
    runs. Reads backend\catalog\licenses\terms.yaml of the checkout for the licence classes and asks Postgres through
    `docker compose exec`. Writes to ..\earthx-ausgaben\adr-0039\ next to the repository, never into it. No id, title,
    address or area is written; the only texts are format names, ways, states and classes.
#>
$ErrorActionPreference = 'Stop'
$repo = (Get-Location).Path
if (-not (Test-Path (Join-Path $repo 'docker-compose.yml'))) { throw 'Bitte aus dem Wurzelverzeichnis des Repos starten' }
$termsFile = Join-Path $repo 'backend\catalog\licenses\terms.yaml'
if (-not (Test-Path $termsFile)) { throw "Nicht gefunden: $termsFile" }
$out = Join-Path (Split-Path -Parent $repo) 'earthx-ausgaben\adr-0039'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$OutputEncoding = New-Object System.Text.UTF8Encoding $false

$pattern = '(?m)^- license_ref:\s*([a-z0-9][a-z0-9.-]{0,63})\s*\r?\n\s+licence_class:\s*(K[1-7])\s*$'
$pairs = [regex]::Matches((Get-Content -Raw -Encoding UTF8 $termsFile), $pattern)
if ($pairs.Count -eq 0) { throw "Keine Lizenzklassen in $termsFile gefunden" }
$values = ($pairs | ForEach-Object { "('{0}', '{1}')" -f $_.Groups[1].Value, $_.Groups[2].Value }) -join ', '

$view = @'
CREATE TEMP VIEW adr39_kind AS
WITH terms(license_ref, licence_class) AS (VALUES __TERMS__),
e AS (
  SELECT l.dataset_id,
         CASE l.state WHEN 'published' THEN 'visible' ELSE l.state END AS state_group,
         CASE WHEN l.license_ref IS NULL THEN 'none' ELSE coalesce(t.licence_class, 'unknown') END AS licence_class,
         l.data_kind, l.delivery,
         CASE WHEN jsonb_typeof(l.content -> 'earthx:distributions') = 'array'
              THEN l.content -> 'earthx:distributions' ELSE '[]'::jsonb END AS dists
  FROM public.earthx_listed_entry l
  LEFT JOIN terms t ON t.license_ref = l.license_ref
  WHERE l.state IN ('published', 'link_hidden', 'in_review', 'needs_rule')
),
d AS (
  SELECT e.dataset_id, e.state_group, e.licence_class, e.data_kind, e.delivery,
         coalesce(x ->> 'format', '') AS f,
         lower(coalesce(x ->> 'media_type', '')) AS mraw,
         lower(coalesce(x ->> 'href', '')) AS h
  FROM e LEFT JOIN LATERAL jsonb_array_elements(e.dists) x ON true
),
n AS (
  SELECT d.*,
         upper(regexp_replace(CASE WHEN f LIKE '%://%' THEN regexp_replace(rtrim(f, '/'), '^.*/', '') ELSE f END,
                              '[^A-Za-z0-9]', '', 'g')) AS tok,
         trim(split_part(mraw, ';', 1)) AS m
  FROM d
),
k AS (
  SELECT dataset_id, state_group, licence_class, data_kind, delivery, h,
    CASE
      WHEN tok IN ('WMS', 'WMSSRVC', 'OGCWMS') OR m = 'application/vnd.ogc.wms_xml' THEN 'WMS'
      WHEN tok IN ('WMTS', 'WMTSSRVC', 'OGCWMTS') THEN 'WMTS'
      WHEN tok = 'OGCAPITILES' THEN 'OGCAPI_TILES'
      WHEN tok = 'OGCAPIMAPS' THEN 'OGCAPI_MAPS'
      WHEN tok IN ('WFS', 'WFSSRVC', 'OGCWFS') OR m = 'application/vnd.ogc.wfs_xml' THEN 'WFS'
      WHEN tok = 'OGCAPIFEATURES' THEN 'OGCAPI_FEATURES'
      WHEN tok IN ('WCS', 'WCSSRVC', 'OGCWCS', 'OGCAPICOVERAGES') THEN 'WCS'
      WHEN tok IN ('ATOM', 'ATOMFEED') OR m = 'application/atom+xml' THEN 'ATOM'
      WHEN tok IN ('OGCAPI', 'OGCAPIRECORDS') THEN 'OGCAPI_OTHER'
      WHEN tok = 'COG' OR mraw LIKE '%cloud-optimized%' THEN 'COG'
      WHEN tok IN ('TIFF', 'TIF', 'GEOTIFF') OR m = 'image/tiff' THEN 'TIFF'
      WHEN tok IN ('JPEG2000', 'JP2') OR m = 'image/jp2' THEN 'JP2'
      WHEN tok IN ('ASCIIGRID', 'AAIGRID', 'GRIDASCII', 'ASC', 'ESRIASCIIGRID') THEN 'ASCIIGRID'
      WHEN tok IN ('IMG', 'HFA', 'ERDASIMAGINE') THEN 'IMG'
      WHEN tok = 'ECW' THEN 'ECW'
      WHEN tok IN ('NETCDF', 'NC') OR m IN ('application/x-netcdf', 'application/netcdf') THEN 'NETCDF'
      WHEN tok IN ('HDF', 'HDF4', 'HDF5') OR m IN ('application/x-hdf', 'application/x-hdf5') THEN 'HDF'
      WHEN tok IN ('GRIB', 'GRIB2') THEN 'GRIB'
      WHEN tok = 'ZARR' OR m IN ('application/vnd+zarr', 'application/vnd.zarr') THEN 'ZARR'
      WHEN tok IN ('SHP', 'SHAPE', 'SHAPEFILE', 'ESRISHAPEFILE') THEN 'SHP'
      WHEN tok IN ('GPKG', 'GEOPACKAGE') OR m = 'application/geopackage+sqlite3' THEN 'GPKG'
      WHEN tok = 'GEOJSON' OR m = 'application/geo+json' THEN 'GEOJSON'
      WHEN tok IN ('KML', 'KMZ') OR m LIKE 'application/vnd.google-earth.kml%' THEN 'KML'
      WHEN tok IN ('FLATGEOBUF', 'FGB') OR m = 'application/flatgeobuf' THEN 'FGB'
      WHEN tok IN ('GEOPARQUET', 'PARQUET') OR m IN ('application/vnd.apache.parquet', 'application/x-parquet') THEN 'GEOPARQUET'
      WHEN tok = 'GML' OR m = 'application/gml+xml' THEN 'GML'
      WHEN tok IN ('DXF', 'DWG') THEN 'CAD'
      WHEN tok IN ('LAS', 'LAZ') THEN 'POINTCLOUD'
      WHEN tok IN ('CSV', 'XLSX', 'XLS', 'ODS') OR m IN ('text/csv', 'application/vnd.ms-excel') THEN 'TABLE'
      WHEN tok IN ('PDF', 'DOC', 'DOCX') OR m IN ('application/pdf', 'application/msword') THEN 'DOCUMENT'
      WHEN tok IN ('ZIP', 'GZ', 'TAR', '7Z') OR m = 'application/zip' THEN 'ARCHIVE'
      WHEN h ~ '[?&]service=wmts' OR h ~ '/wmts([/?]|$)' OR h ~ '\{tilematrix\}' THEN 'WMTS'
      WHEN h ~ '[?&]service=wms' OR h ~ '/wms([/?]|$)' THEN 'WMS'
      WHEN h ~ '[?&]service=wfs' OR h ~ '/wfs([/?]|$)' THEN 'WFS'
      WHEN h ~ '[?&]service=wcs' OR h ~ '/wcs([/?]|$)' THEN 'WCS'
      WHEN h ~ '/collections/[^/?]+/items([/?]|$)' THEN 'OGCAPI_FEATURES'
      WHEN h ~ '/collections/[^/?]+/(map/)?tiles([/?]|$)' THEN 'OGCAPI_TILES'
      WHEN h ~ '/collections/[^/?]+/map([/?]|$)' THEN 'OGCAPI_MAPS'
      WHEN h ~ '\.tiff?([?#]|$)' THEN 'TIFF'
      WHEN h ~ '\.(jp2|j2k)([?#]|$)' THEN 'JP2'
      WHEN h ~ '\.asc([?#]|$)' THEN 'ASCIIGRID'
      WHEN h ~ '\.img([?#]|$)' THEN 'IMG'
      WHEN h ~ '\.ecw([?#]|$)' THEN 'ECW'
      WHEN h ~ '\.nc([?#]|$)' THEN 'NETCDF'
      WHEN h ~ '\.zarr(/|[?#]|$)' THEN 'ZARR'
      WHEN h ~ '\.shp([?#]|$)' THEN 'SHP'
      WHEN h ~ '\.gpkg([?#]|$)' THEN 'GPKG'
      WHEN h ~ '\.geojson([?#]|$)' THEN 'GEOJSON'
      WHEN h ~ '\.kmz?([?#]|$)' THEN 'KML'
      WHEN h ~ '\.fgb([?#]|$)' THEN 'FGB'
      WHEN h ~ '\.parquet([?#]|$)' THEN 'GEOPARQUET'
      WHEN h ~ '\.gml([?#]|$)' THEN 'GML'
      WHEN h ~ '\.(zip|gz|tgz|7z)([?#]|$)' THEN 'ARCHIVE'
      WHEN tok IN ('HTML', 'HTM', 'XHTML', 'WEBPAGE') OR m IN ('text/html', 'application/xhtml+xml') THEN 'PAGE'
      WHEN tok IN ('JSON', 'XML', 'TXT') OR m IN ('application/json', 'application/xml', 'text/plain') THEN 'FILE'
      WHEN h = '' AND tok = '' AND m = '' THEN 'NONE'
      ELSE 'OTHER'
    END AS sorte
  FROM n
)
SELECT k.*,
  CASE
    WHEN sorte IN ('WMS', 'WMTS', 'OGCAPI_TILES', 'OGCAPI_MAPS') THEN 'map_service'
    WHEN sorte IN ('WFS', 'OGCAPI_FEATURES') THEN 'vector_service'
    WHEN sorte IN ('SHP', 'GPKG', 'GEOJSON', 'KML', 'FGB', 'GEOPARQUET', 'GML') THEN 'vector_file'
    WHEN sorte IN ('COG', 'ZARR', 'NETCDF') THEN 'raster_read'
    WHEN sorte IN ('TIFF', 'JP2', 'ASCIIGRID', 'IMG', 'ECW') THEN 'raster_convert'
    WHEN sorte IN ('HDF', 'GRIB') THEN 'raster_cube'
    WHEN sorte = 'WCS' THEN 'raster_service'
    WHEN sorte = 'ATOM' THEN 'download_feed'
    WHEN sorte = 'ARCHIVE' THEN 'archive'
    ELSE 'rest'
  END AS way,
  h LIKE 'https://%' AS https
FROM k;
'@
$view = $view.Replace('__TERMS__', $values)

$queries = [ordered]@{
    'sorten'        = "SELECT state_group, licence_class, sorte, count(DISTINCT dataset_id) AS entries, count(DISTINCT dataset_id) FILTER (WHERE https) AS entries_https FROM adr39_kind GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    'wege'          = "SELECT state_group, licence_class, way, count(DISTINCT dataset_id) AS entries, count(DISTINCT dataset_id) FILTER (WHERE https) AS entries_https FROM adr39_kind GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    'kombinationen' = "SELECT state_group, licence_class, ways, count(*) AS entries FROM (SELECT dataset_id, state_group, licence_class, coalesce(string_agg(DISTINCT way, '+' ORDER BY way) FILTER (WHERE way <> 'rest'), 'rest') AS ways FROM adr39_kind GROUP BY 1, 2, 3) c GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    'uebersicht'    = "SELECT state_group, licence_class, data_kind, delivery, count(DISTINCT dataset_id) AS entries FROM adr39_kind GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4"
    'zustaende'     = "SELECT state, count(*) AS entries FROM public.earthx_listed_entry GROUP BY 1 ORDER BY 1"
}

foreach ($name in $queries.Keys) {
    $sql = $view + "`nCOPY (" + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');`n"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $lines | Set-Content -Encoding UTF8 (Join-Path $out "$name.csv")
    Write-Host ('{0,-14} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
}
@("ADR 0039 Zaehlung, $(Get-Date -Format s)", "Lizenzen aus terms.yaml: $($pairs.Count)") |
    Set-Content -Encoding UTF8 (Join-Path $out 'lauf.txt')
Write-Host "Fertig: $out"
```
