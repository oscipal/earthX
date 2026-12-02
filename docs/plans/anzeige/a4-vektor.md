# A4 — Vektor-Dateien und -Dienste über den Weg „Anzeige“: Spike und Plan

- **Aufgabe:** A4 aus `docs/adr/0039-alles-anzeigbare-auf-die-karte.md` §5, §8.2, §8.4 und §10.2; Auftrag von Otto vom
  30.11.2026.
- **Autonomiestufe:** laut `adr/0039` §10.2 „C (Spike), dann B“. Dieser PR ist der Spike (Stufe C, `projektplan.md` 1.2:
  Entscheidungsvorlage) mit dem Plan für den Bau und Fragen F1–F7. **Kein Produktivcode.** Gebaut wird nach deinen
  Antworten; was vorher eine Antwort braucht, ist in §10 gekennzeichnet.
- **Geändert:** nur dieser Plan und eine Zeile im Entscheidungslog. Draft-PR [#482](https://github.com/oscipal/earthX/pull/482).
- **Grundlage:** `adr/0039` (§3, §5, §7, §8, §9, §10, §14), `docs/plans/anzeige/a2-pruefschritt.md` (§2, §5, §6),
  `docs/plans/anzeige/a3-kartendienste.md` (§11–§17, Antworten F1–F14), `adr/0032` §5.2/§5.3, `adr/0033` §8.5,
  `adr/0002`, `adr/0013`, `docs/lokale-pruefung.md`, `docs/ui/leitfaden.md`, Entscheidungslog ab 28.11.2026.
- **Keine Quelle abgerufen.** Gemessen wurde nur an synthetischen Daten in einem Wegwerf-Image dieser Sitzung (§2).

Belegstufen wie im ADR: **M** gemessen in dieser Sitzung, **P** im Repo gelesen, **A** eigene Ableitung.

---

## 1. Voraussetzungen laut `adr/0039`

| Voraussetzung | Stand | Folge |
|---|---|---|
| A1 Stufe `display`, Anzeige-Block (Migration 042) | gemergt (#469) | Block hat `artifact` (`display/<id>/<fassung>/`) und `legend = 'style'` schon vorgesehen [P] |
| A2 Prüfschritt, Profile, Freigabe nach Regeln | gemergt (#470, #471) | Profile `vector-file`, `vector-service` erkennen und zählen schon (Stopp 16 „kommt mit A4“) [P] |
| F4 Werkzeug: GDAL ≥ 3.8 als `ogr2ogr` im Image | entschieden (Otto, 28.11.2026: 1) | die **Quelle** von GDAL klärt der Spike: §2, F1 |
| Spike (Stufe C) zu GDAL und den Grenzen aus §5.4 | **fehlte**, liegt mit diesem PR vor | Bau erst nach den Antworten |
| F3 Auslegung von Prinzip 1 auch für `display/` | entschieden (F3 = 1); **Nachtrag in `adr/0032` §5.3 fehlt** (`adr/0039` §14) | Nachtrag macht die Doku-Runde; die Regel `display-31d` im Objektspeicher kommt mit dem Bau (§3.4) |
| A3 Kartendienste | gemergt (#473, #476) | keine Voraussetzung; Vorlage für Route, Frontend und Prüfblock |

**Ergebnis:** Formal ist A4 frei (A1, A2, F4). Es fehlte der Spike, den das ADR vor den Bau setzt, und mit ihm einige
Entscheidungen, die das ADR offen lässt oder die die Messung neu aufwirft (F1–F7). Deshalb baue ich noch nicht.

## 2. Spike: GDAL im Image [M]

**Verfahren:** Wegwerf-Image aus der Basis des Backend-Images (`python:3.12-slim` mit demselben Digest wie
`backend/Dockerfile`, Debian 13 „trixie“) und `requirements.lock`, einmal ohne und einmal mit
`apt-get install --no-install-recommends gdal-bin`. Daten: synthetische Punkte, Linien und Flächen als GeoJSON-Folge in einem
Kasten von 2° × 2°, mit 5 bzw. 10 Spalten, davon eine Klassenspalte mit 7 Werten. Umwandlung mit `ogr2ogr` nach FlatGeobuf
und von dort nach PMTiles (`MINZOOM=0`, `MAXZOOM` wie angegeben, sonst Vorgaben des Treibers), ohne Netz für GDAL. Rechner
der Sitzung: 4 Kerne. Nichts davon liegt im Repo.

### 2.1 Was das Debian-Paket bringt

| Frage | Ergebnis |
|---|---|
| Version | `gdal-bin` 3.10.3 aus `trixie/main` (≥ 3.8, also mit PMTiles) |
| Treiber, die §5.3 nennt | GPKG, ESRI Shapefile, GeoJSON, GeoJSONSeq, LIBKML, KML, FlatGeobuf, GML, WFS, OAPIF, **PMTiles**, MVT: alle da |
| fehlt | **Parquet/Arrow** (GeoParquet): Debian baut GDAL ohne Arrow |
| Größe | 108 Pakete; Image 255 → 362 MB komprimiert (+107 MB), 1,07 → 1,47 GB auf der Platte (+0,4 GB) |
| zwei GDAL nebeneinander | `rasterio` bleibt bei seinem GDAL 3.12.2 (147 Treiber, ohne PMTiles), liest CRS aus seiner eigenen `proj.db`; das System-GDAL setzt keine Umgebungsvariable (`GDAL_DATA`, `PROJ_DATA`). `ogr2ogr` läuft als eigener Prozess, die beiden Bibliotheken treffen sich nie im selben Prozess |
| Bauzeit | `apt-get` rund 10 s |

**Eigener Bau** (Bau-Stufe wie pgvector, M5-43) wäre nur für GeoParquet nötig. Nicht gemessen: Bauzeit (GDAL mit Arrow
aus den Quellen, geschätzt 20–40 min je Architektur [A]) und Pflege (Arrow-Pakete aus dem Apache-Repo, nicht aus Debian).
Wie viele Einträge GeoParquet sind, zählt der Prüfblock in §9.

### 2.2 Zeit, Speicher, Größe

| Daten | Objekte | Quelle (GeoJSON) | FlatGeobuf | Zeit FGB | PMTiles | `MAXZOOM` | Zeit PMTiles | Spitze RSS |
|---|---|---|---|---|---|---|---|---|
| Flächen, 10 Spalten | 10 000 | 7,4 MB | 3,7 MB | 0,4 s | 8,7 MB | 14 | 7,8 s | 78 MB |
| Flächen, 10 Spalten | 100 000 | 75 MB | 37 MB | 3,5 s | 55 MB | 14 | 98 s | 201 MB |
| Linien (20 Punkte), 10 Spalten | 100 000 | 103 MB | 48 MB | 4,4 s | 74 MB | 14 | 177 s | 235 MB |
| Punkte, 5 Spalten | 1 000 000 | 196 MB | 147 MB | 9,7 s | 179 MB | 14 | 837 s | 225 MB |
| Flächen, 10 Spalten | 1 000 000 | 756 MB | 371 MB | 31 s | 205 MB | 12 | 862 s | 337 MB |

**Befunde:**

- **FlatGeobuf ist billig** (rund 30 µs je Objekt, halbe Größe des GeoJSON). Der Engpass ist PMTiles.
- **PMTiles mit GDAL kostet rund 1–2 ms je Fläche bzw. Linie bei `MAXZOOM` 14** und wächst fast linear mit der Zahl der
  Objekte. 1 Mio. Punkte bis z14 brauchen 14 min, 1 Mio. Flächen bis z12 ebenso. In 30 min passen auf 4 Kernen also
  rund 2 Mio. Objekte, nicht 5 Mio.
- **Speicher ist kein Engpass:** Die Spitze liegt weit unter den 4 GB aus §5.4.
- **Größe:** PMTiles bis z14 sind das 1,2- bis 2,4-Fache der FlatGeobuf-Datei (bei 10 000 Flächen das 2,4-Fache, ab
  100 000 Objekten 1,2- bis 1,5-fach); die Schätzung im ADR (§9) lag bei 0,5- bis 2-fach.
- **tippecanoe ist 5- bis 16-mal schneller** (§2.4).
- Die Messung mit synthetischen Kreisen sagt nichts über echte, verwinkelte Flächen (Flurstücke, Gewässer). Die erste echte
  Messung liefert der erste Lauf bei Otto (Dauer je Import in den Laufdateien).

### 2.3 Netz für GDAL

`gateway` setzt für Raster die Konfiguration von GDAL und gibt nur geprüfte Adressen weiter (`gateway/gdal.py`) [P]. Das
geht, weil `rasterio` im selben Prozess läuft. `ogr2ogr` ist ein eigener Prozess: Seine Anfragen sähen weder den Takt je
Host noch `robots.txt` noch den Unterbrecher, und bei WFS und OAPIF holt GDAL die Folgeseiten selbst [A].

**Folge (kein Entscheid nötig, `adr/0039` §5.3 sieht es als Rückfall vor):** Jede Anfrage an die Quelle geht über `gateway`
in Python: die Datei als ein Download in das Arbeitsverzeichnis, ein Dienst als Folge von Seiten (eigener Seitenleser).
`ogr2ogr` liest nur lokale Dateien. Gemessen: Mit einem toten Proxy in `GDAL_HTTP_PROXY`, `http_proxy` und `https_proxy`
und `CPL_VSIL_CURL_ALLOWED_EXTENSIONS` auf einer Endung, die es nicht gibt, schlägt jeder Netzzugriff von `ogr2ogr` fehl:
WFS und OAPIF am toten Proxy, `/vsicurl/` schon an der Endung, ohne Anfrage. Das ist eine zweite Wand; die erste ist, dass
der Kern nie eine Adresse an `ogr2ogr` gibt.

### 2.4 Vergleich: tippecanoe für PMTiles

`tippecanoe` 2.53.0 gibt es als Debian-Paket in trixie (2,5 MB installiert, BSD-2) [M]. Gleiche Daten, PMTiles direkt aus der
GeoJSON-Folge, alle Objekte behalten (`--no-feature-limit --no-tile-size-limit`), parallel lesen (`-P`):

| Daten | Objekte | `MAXZOOM` | GDAL | tippecanoe | PMTiles GDAL / tippecanoe | Spitze RSS tippecanoe |
|---|---|---|---|---|---|---|
| Flächen | 100 000 | 14 | 98 s | 18 s | 55 / 71 MB | 356 MB |
| Linien | 100 000 | 14 | 177 s | 25 s | 74 / 106 MB | 422 MB |
| Punkte | 1 000 000 | 14 | 837 s | 51 s | 179 / 59 MB | 413 MB |
| Flächen | 1 000 000 | 12 | 862 s | 140 s | 205 / 476 MB | 1 654 MB |

- Die Größen sind nicht gleichwertig: GDAL hält sich an seine Vorgaben je Kachel (`MAX_SIZE` 500 000 Bytes,
  `MAX_FEATURES` 200 000) und vereinfacht stärker; tippecanoe behielt mit den Schaltern oben alles.
- tippecanoe braucht mehr Speicher (1,7 GB bei 1 Mio. Flächen). Bei 5 Mio. Objekten wären die 4 GB aus §5.4 knapp [A];
  ohne `-P` sinkt der Bedarf, die Zeit steigt.
- `adr/0039` §5.3 wollte tippecanoe „erst bei Bedarf“. Die Messung zeigt den Bedarf bei der Zeit (F2).

## 3. Ablauf und Module (Entwurf für den Bau)

Keine Importregel ändert sich [P, `.importlinter`]. Neue `catalog`-Module kommen in die Verbotsliste des Vertrags `runner`.

```mermaid
flowchart LR
  Q[Warteschlange vector-file / vector-service] --> P[Probe über gateway: HEAD bzw. Capabilities, Zahl der Objekte]
  P -->|Abbruchregel| N[Notiz]
  P -->|Fassung neu| R[Auftrag earthx_display_import]
  R --> W[jobs: Kind lädt über gateway, ogr2ogr lokal, Prüfung lokal]
  W --> U[Hülle: Upload display/, Block display_review, Ergebnis der Prüfung]
  U --> S[nächster Lauf: Stapel, Stichprobe, Freigabe nach Regeln]
  S --> V[Route /listed/id/vector/z/x/y.mvt]
```

### 3.1 Probe (`discovery`, in `PROBES`)

| Profil | Anfrage über `gateway` | Ergebnis |
|---|---|---|
| `vector-file` | `HEAD` (bzw. `GET` der ersten Bytes ohne `Content-Length`): Größe, ETag, `Last-Modified`, Medientyp; bei FGB der Kopf (Zahl der Objekte, Ausdehnung) über Range | Block-Entwurf `vector`, Fassung aus ETag bzw. `Last-Modified` und Größe; sonst Notiz (Regel 2, 3, 8, 12) |
| `vector-service` | WFS 2.0: `GetCapabilities` und `GetFeature` mit `resultType=hits`; OAPIF: `/collections/{id}` und `numberMatched` einer Seite mit `limit=1` | Block-Entwurf mit Fassung aus Zahl und `updated`; über der Grenze Notiz `too_many` (Regel 8; A7 später) |

Die Probe legt keinen sichtbaren Block an. Sie schreibt einen **Auftrag** (§3.2). Die Fassung ist dieselbe Rechnung wie
`adr/0039` §5.2; ein Eintrag mit sichtbarem Block in derselben Fassung bekommt keinen Auftrag.

### 3.2 Auftrag und Job (`jobs`)

- **Neue Tabelle `earthx_display_import`** (Migration 044, additiv, mit Rückweg): je Eintrag Fassung, Profil, Status
  (`queued`, `running`, `done`, `failed`), Versuche, Lease, Ergebnis der Prüfung, Dauer, Zahlen (Objekte, Bytes), Grund.
  Vorbild ist `earthx_overview_request`: Die Tabelle ist die Schnittstelle, `discovery` importiert `jobs` nicht [P].
- **Hülle** `jobs/display_import.py`, ein eigener Faden wie „overview“, kein Slot eines Nutzers, nicht in der Job-Liste.
  `jobs` schreibt per SQL ohne `catalog`, wie bei den Pyramiden [P].
- **Kern** `processing/vector_import.py` im Kind (Aufseher, `adr/0013`), ohne Datenbank und Objektspeicher (B9):
  1. Download über `readers/vector_source.py` (neu; `readers` darf `gateway`) ins Arbeitsverzeichnis, gedeckelt nach §4.
     Dienste seitenweise (WFS `startIndex`/`count`, OAPIF `next`), eine Verbindung, 1 s Abstand, `robots.txt`.
  2. ZIP: genau ein Datensatz eines bekannten Formats, Prüfungen wie `access/aoi_upload.py` (Größe je Mitglied, keine
     Pfade nach außen); sonst Regel 9.
  3. `ogr2ogr` ohne Netz (§2.3) mit Zeit- und Speichergrenze (`prlimit`): Quelle → `data.fgb` (EPSG:4326, Spalten nach
     §4); daraus `tiles.pmtiles` (EPSG:3857) mit dem Werkzeug nach F2.
  4. Statistik, automatischer Stil (§5) und die lokale Prüfung (§6).
- **Upload** durch die Hülle nach `display/{dataset_id}/{fassung}/` (`data.fgb`, `tiles.pmtiles`, `style.json`), danach Block
  in `display_review` mit `artifact`, `bounds`, `min_zoom`/`max_zoom`, `legend = 'style'`, und das Ergebnis der Prüfung.
- **Wo es läuft:** im Worker der lokalen Plattform bei Otto, angestoßen vom Prüfschritt im Harvest-Lauf (`adr/0039` §8.1).
  Ein Import wird damit **einen Lauf später** freigegeben als er angestoßen wurde.

### 3.3 Image

Nach F1. Empfehlung: eine Stufe `worker` im `backend/Dockerfile` (`FROM app` plus `gdal-bin`, nach F2 auch `tippecanoe`),
nur für den Dienst `jobs`.
`api`, `tiler`, `catalog-load`, Harvest und der Runner bleiben ohne `ogr2ogr`.

### 3.4 Frist und Verlängerung (`adr/0039` §5.2)

- Regel `display-31d` im Objektspeicher (`compose/objectstore/bootstrap.py`), Prüfung beim Start von `jobs` wie
  `results-7d` und `overviews-31d` [P]. Bei Otto heißt das: `objectstore-init` einmal neu laufen lassen (Schritt im PR).
- Die Nachprüfung des Prüfschritts (`recheck_days` 30) fragt die Fassung neu ab. Gleich → Auftrag „verlängern“ (Kopie auf
  sich selbst mit neuem `checked-at`, wie `extend_version` der Pyramiden); anders → neuer Import; Quelle weg → die Dateien
  laufen ab und der Block wird `display_hidden` (`check_failed`).

### 3.5 Kachel und Stil an den Browser (`api`)

- `GET /listed/{id}/vector/{z}/{x}/{y}.mvt` und `GET /listed/{id}/style`: Block aus `servable_block` (Zustand des Eintrags
  nach A1 §5: gesperrt, `link_hidden`, ohne Lizenz, K4 bei `paid_offer: true` → `404`; Grabstein `410`). K5 hat keinen
  Vektor-Weg (Stufe `display_unmodified`).
- Kachel aus `tiles.pmtiles` über `objectstore` mit Range: Kopf und Verzeichnis je Prozess gecacht, die Kachel unverändert
  (`Content-Encoding` wie gespeichert), außerhalb der Stufen oder der Ausdehnung `204`.
- **PMTiles-Leser:** eigener, rund 200 Zeilen, rein in `readers/pmtiles.py` (Kopf, Verzeichnisse, Hilbert-Kennung der
  Kachel); keine neue Abhängigkeit [A]. Der Kern nutzt ihn für die lokale Prüfung, die Hülle von `jobs` für das Rücklesen über `processing`, `api` über
  `access`; der Leser bekommt nur eine Funktion für Range-Anfragen und importiert weder `objectstore` noch `gateway`.
- `X-EarthX-Source: copy`, Cache-Zeit bis zur nächsten Nachprüfung, höchstens 24 h. Zugriffslog ohne Kennung wie A3.

## 4. Grenzen nach der Messung

`adr/0039` §5.4 schlug vor: Datei 1 GB komprimiert / 4 GB entpackt, 5 Mio. Objekte, Dienst 500 000 Objekte, Job 30 min,
4 GB Speicher, 8 GB Platte, PMTiles bis z14. Nach §2.2 hält die Zeit die Objektzahl nicht:

- **Nur GDAL:** In 30 min passen auf 4 Kernen rund 2 Mio. Objekte (Punkte z14, Flächen z12), Linien bis z14 rund 1 Mio.
  Speicher und Platte sind weit unter den Grenzen.
- **Mit tippecanoe:** 5 Mio. Objekte passen in der Zeit [A, hochgerechnet aus §2.4]; der Speicher ist dann die Grenze, die
  der erste Lauf misst.
- Die übrigen Werte aus §5.4 (Datei, Spalten, Werte bis 1 KB, Platte) bestätigt oder widerlegt die Messung nicht; sie
  bleiben.

Vorschlag in F2.

## 5. Automatischer Stil (`adr/0039` §5.5 Punkt 2)

- **Kategorien:** eine Textspalte mit 2–12 Werten, die mindestens 95 % der Objekte deckt; Namen wie `class`, `type`, `art`,
  `kategorie`, `nutzung` haben Vorrang. Sonst einfarbig nach Geometrie (Fläche halbdurchsichtig mit Kontur, Linie, Punkt).
- **Farben:** `docs/ui/leitfaden.md` §7 erlaubt Farben außerhalb von `tokens.css` nur für Daten, jede Ausnahme mit Grund in
  `uiRules.test.ts`. Eine Palette für Klassen gibt es heute nicht (`tokens.css` hat UI-Farben, `colormaps.ts` stetige
  Paletten) [P]. Wo die Palette liegt und wie `style.json` auf sie zeigt, ist F4.
- **Startfarbe** aus dem Hash der Kennung, damit zwei Ebenen nebeneinander verschieden sind; niemand wählt Farben je
  Datensatz.
- **Legende** aus `style.json`: Klassen mit Farbfeld (`.class-swatch`) bzw. ein Farbfeld je Geometrie, ohne Erklärtext.

## 6. Prüfung eines Vektor-Blocks (`adr/0039` §8.4)

| Prüfung | Regel |
|---|---|
| Kachel abrufen | 3 Kacheln im Zoom, bei dem die Ausdehnung 2–4 Kacheln breit ist (Kachelwahl aus A2) |
| gültig | MVT dekodierbar (`ogr2ogr`-Treiber MVT liest sie), Geometrien gültig; `style.json` nach seinem Schema |
| nicht leer | mindestens 1 Objekt in mindestens einer der 3 Kacheln; Import mit mindestens 1 Objekt (sonst Regel 13) |
| sichtbar | Stil hat mindestens eine Ebene mit Deckkraft > 0 |
| Lage | Ausdehnung der Daten zu mindestens 90 % in der Ausdehnung des Eintrags (um 10 % vergrößert); kein Haufen um 0°/0° |
| Stichprobe (tiefer) | 3 × 3 Kacheln in zwei weiteren Stufen, nur unter Kacheln mit Inhalt (Vorgabe aus A3) |

**Wo die Prüfung läuft, ist F3:** Der Prüfschritt (`discovery`) darf den Objektspeicher nicht lesen [P, `.importlinter`].

Unverändert aus A3 übernommen: Budget je Host und Lauf (F10, der eigene Takt kostet keinen Versuch), Crawl-delay über 1 s
heißt kein Bild, `robots.txt` mit Weiterleitungen (F12), Schutz je Host und Profil (F14), Pool je Host.

## 7. Frontend

- „Show on map“ in der Zeile des Data catalogue wie bei A3 (`earthx:display` mit `kind: vector`).
- Ebene aus einer MapLibre-Vektorquelle `…/listed/{id}/vector/{z}/{x}/{y}.mvt`, Stil aus `…/listed/{id}/style`. Im
  Layer-Manager wie „Map image“: Auge, Name, Deckkraft, ▲ ▼, Zoom to layer, Entfernen; Process und Download leer (Export
  ist A8). Marke „Vector“ als `Badge` ohne Tooltip-Erklärung.
- Klick zeigt die Attribute (F5). Legende nach §5.
- Texte nur Englisch, keine Hinweistexte, keine Farben von Hand, kein Panel scrollt.

## 8. Last und Läufe [A]

Aus dem Trockenlauf von A2 (`a2-pruefschritt.md` §7): 10 252 `vector-file`, 6 951 `vector-service` erkannt (alle
Lizenzen; erlaubt laut `adr/0039` §10.1 Nachtrag 8 851 Dateien, 12 755 Dienste, dazu bis 5 073 ZIP).

- **Je Datei:** 1 Probe (`HEAD`) und 1 Download; je Dienst 1–2 Proben und `ceil(Objekte / Seitengröße)` Seiten bei 1 s
  Abstand. Ein Dienst mit 100 000 Objekten und Seiten zu 1 000 braucht 100 Anfragen und mindestens 100 s.
- **`per_run` 200 je Profil** (Profile aus A2) und das Budget je Host aus A3 F10 begrenzen die Last. Bei 200 Importen je
  Lauf und angenommen 50 000 Flächen je Import (rund 50 s mit GDAL, rund 9 s mit tippecanoe) braucht ein Lauf
  rund 3 h bzw. 30 min Rechenzeit im Worker. Die Dateien brauchen bei 200 je Lauf rund 45 Läufe, die Dienste rund 65 [A].
- Die Verteilung auf Hosts und Formate zählt der Prüfblock in §9.

## 9. Prüfblock für Otto: Formate und Hosts zählen

Liest nur Postgres (Stand `main`), ruft keine Quelle ab, startet keinen Dienst. Grundlage für F1 (Anteil GeoParquet) und
§8 (Hosts). Schreibt nach `$out`: `formate.csv` (Profil, Format laut Ressource, Einträge), `hosts.csv` (Profil, Host,
Einträge; je Profil höchstens 25 Hosts). Alle veröffentlichten Einträge, ohne Lizenzklasse (die steht nicht in Postgres).

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 482 -Name a4-zaehlung
```

<!-- local-check:a4-zaehlung -->
```powershell
$ErrorActionPreference = 'Stop'
foreach ($name in @('formate.csv', 'hosts.csv')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$cte = @'
WITH r AS (
  SELECT e.dataset_id,
         upper(regexp_replace(coalesce(d->>'format', ''), '[^A-Za-z0-9]', '', 'g')) AS fmt,
         lower(coalesce(d->>'href', '')) AS href
  FROM public.earthx_listed_entry e,
       jsonb_array_elements(CASE WHEN jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
                                 THEN e.content -> 'earthx:distributions' ELSE '[]'::jsonb END) d
  WHERE e.state = 'published'
), k AS (
  SELECT dataset_id, href,
         CASE WHEN fmt IN ('WFS', 'WFSSRVC', 'OGCWFS', 'OGCAPIFEATURES') OR href ~ '[?&]service=wfs(&|$)' THEN 'vector-service'
              WHEN fmt IN ('SHP', 'SHAPE', 'SHAPEFILE', 'ESRISHAPEFILE', 'GPKG', 'GEOPACKAGE', 'GEOJSON', 'KML', 'KMZ',
                           'FLATGEOBUF', 'FGB', 'GEOPARQUET', 'PARQUET', 'GML', 'ZIP') THEN 'vector-file'
              WHEN fmt = '' AND href ~ '\.(shp|gpkg|geojson|kml|kmz|fgb|parquet|gml|zip)([?#]|$)' THEN 'vector-file'
         END AS profile,
         CASE WHEN fmt = '' THEN 'ext:' || coalesce(substring(href from '\.([a-z0-9]{2,8})([?#]|$)'), 'none') ELSE fmt END AS format
  FROM r
)
'@
$queries = [ordered]@{
    'formate.csv' = $cte + 'SELECT profile, format, count(DISTINCT dataset_id) AS entries FROM k WHERE profile IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 3 DESC;'
    'hosts.csv'   = $cte + 'SELECT profile, host, entries FROM (SELECT profile, substring(href from ''^https?://([^/:?#]+)'') AS host, count(DISTINCT dataset_id) AS entries, row_number() OVER (PARTITION BY profile ORDER BY count(DISTINCT dataset_id) DESC) AS n FROM k WHERE profile IS NOT NULL GROUP BY 1, 2) t WHERE n <= 25 ORDER BY 1, 3 DESC;'
}
foreach ($name in $queries.Keys) {
    Write-Host "Zaehle $name (psql) ..."
    $lines = $queries[$name] | docker compose run --rm --no-deps -T --entrypoint sh postgres -c 'PGPASSWORD=$POSTGRES_PASSWORD psql -h postgres -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB -A -F , -P footer=off'
    if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE bei $name" }
    $lines | Out-File -Encoding utf8 (Join-Path $out $name)
    $lines | ForEach-Object { Write-Host $_ }
}
foreach ($name in $queries.Keys) {
    $path = Join-Path $out $name
    if (-not (Test-Path -LiteralPath $path) -or @(Get-Content -LiteralPath $path).Count -lt 2) { throw "$name fehlt oder ist leer" }
}
Write-Host 'Fertig.'
```
<!-- /local-check -->

Erwartet: je Profil die Formate mit Zahl (darunter `GEOPARQUET`/`PARQUET` und `ZIP`) und die 25 größten Hosts; keine
Kennung, kein Pfad.

## 10. Schnitt und Reihenfolge des Baus

`adr/0039` §10.2 schätzt „Spike + 4 PRs“; je Aufgabe sind höchstens zwei Draft-PRs erlaubt. Vorschlag in F6:

1. **PR 1 (dieser):** Spike und Plan. Nach deinen Antworten kommt hier der Backend-Teil für Dateien dazu: Stufe `worker`,
   Probe `vector-file`, Migration 044, `readers/vector_source.py` (Datei), `readers/pmtiles.py`, Kern, Hülle, Frist,
   Prüfung, Laufdateien.
2. **PR 2** (zweiter `claude/`-Branch, gestapelt): Route, Stil, Frontend-Ebene, Klick, Legende, Browser-Check.
3. **A4b (eigene Aufgabe):** `vector-service` (Seitenleser WFS/OAPIF, `numberMatched`), weil derselbe Kern dann nur einen
   zweiten Leser braucht.

**Braucht eine Antwort vor dem Bau:** F1 (Image), F2 (Grenzen), F3 (Ort der Prüfung). F4 und F5 brauchen eine Antwort vor
PR 2. F6 und F7 betreffen nur Schnitt und Umfang.

**Tests beim Bau:** synthetische Fixtures unter `tests/fixtures/display/` (GeoJSON, Shapefile im ZIP, GPKG, KML, kaputte
und bösartige ZIP, leere Geometrie, falsche Lage); Kern mit echtem `ogr2ogr` nur, wo es im Image liegt (Marke wie bei
GDAL-Treibern), sonst ein Doppel; PMTiles-Leser gegen eine von `ogr2ogr` erzeugte Datei als Fixture; Route mit jedem
Zustand des Eintrags und `paid_offer`; Frontend Einheitstests und ein Browser-Check mit nachgestellten Antworten.

## 11. Fragen an Otto

**F1 — Woher kommt GDAL, und in welches Image (§2.1, §3.3)?**
1. Debian-Paket `gdal-bin` 3.10.3 in einer eigenen Stufe `worker` (`FROM app`), nur für `jobs`; GeoParquet bekommt die
   Notiz `driver_missing` (Regel 16) und wird gezählt **(Empfehlung)**
2. Debian-Paket im gemeinsamen Image `app`: alle Dienste und der Runner tragen `ogr2ogr` (+0,4 GB auf der Platte)
3. Eigener Bau von GDAL mit Arrow/Parquet in einer Bau-Stufe, damit auch GeoParquet geht; Bauzeit und Pflege kommen dazu

**F2 — Werkzeug für PMTiles und Grenzen (§2.2, §2.4, §4)?** GDAL schafft in 30 min rund 2 Mio. Objekte, tippecanoe
5- bis 16-mal mehr.
1. `ogr2ogr` liest und schreibt FlatGeobuf, `tippecanoe` (Debian-Paket, 2,5 MB) schreibt PMTiles; Grenzen wie im ADR
   (5 Mio. Objekte, z14, 30 min, 4 GB), der Speicher wird im ersten Lauf gemessen **(Empfehlung)**
2. Nur GDAL; höchstens 1 Mio. Objekte bis z14 bzw. 2 Mio. bis z12, darüber Notiz `too_many` (Regel 8)
3. Wie im ADR (5 Mio. Objekte, z14, 30 min); was die Zeit sprengt, scheitert zweimal und bleibt gelistet (Regel 10)

**F3 — Wo wird ein Vektor-Block geprüft (§6)?** `discovery` darf den Objektspeicher nicht lesen.
1. Im Kern direkt nach dem Import an den lokalen Dateien (dieselbe Kachelwahl, derselbe PMTiles-Leser wie die Route); die
   Hülle liest nach dem Upload 3 Kacheln aus dem Objektspeicher zurück und vergleicht sie; der Prüfschritt übernimmt das
   Ergebnis für Stapel und Stichprobe. Keine Importregel ändert sich **(Empfehlung)**
2. Der Prüfschritt bekommt Lesezugriff auf den Objektspeicher (Importregel lockern; braucht deine Entscheidung)
3. Der Prüfschritt fragt die Route von `api` im Netz der Plattform (Ausnahme von „nur über `gateway`“)

**F4 — Farben des automatischen Stils (§5)?**
1. Neue Palette für Klassen (12 Farben, hell und dunkel) als Tokens in `tokens.css`, Ausnahme in `uiRules.test.ts`;
   `style.json` nennt nur die Nummer der Farbe, das Frontend baut daraus den MapLibre-Stil **(Empfehlung)**
2. Palette im Backend, `style.json` mit festen Farben als MapLibre-Stil (wie im ADR wörtlich; folgt dem Thema nicht)
3. Stufen einer vorhandenen Colormap aus `colormaps.ts` (für Klassen schlechter zu unterscheiden)

**F5 — Wo stehen die Attribute nach einem Klick (§7)?** Bis zu 100 Spalten; kein Panel darf scrollen.
1. Im Inspector unter „Attributes“, Name und Wert in der Reihenfolge der Quelle, 12 Zeilen je Seite mit ‹ › **(Empfehlung)**
2. Als Popup an der Stelle des Klicks, ebenso mit Seiten
3. Nur die ersten 12 Spalten, ohne Seiten

**F6 — Schnitt (§10)?**
1. Wie §10: dieser PR plus Backend für Dateien, PR 2 Route und Frontend; die Dienste (WFS/OAPIF) als eigene Aufgabe A4b
   **(Empfehlung)**
2. Dienste in PR 1 mit; PR 1 wird dann rund doppelt so groß
3. Vier PRs wie im ADR, über zwei Sitzungen

**F7 — ZIP mit mehreren Datensätzen (Regel 9)?** Laut ADR bleibt ein ZIP mit mehr als einem Datensatz gelistet.
1. So lassen und im Lauf zählen, wie oft es vorkommt; danach entscheidest du **(Empfehlung)**
2. Den größten Datensatz nehmen
3. Alle Datensätze als eigene Ebenen in einer PMTiles-Datei

## 12. Antworten (Otto, 01.12.2026) und Zählung

**Antworten:** F1 = 1, F3 = 1, F4 = 1, F5 = 1, F6 = 1, F7 = 1. **F2 = 1 mit Zusatz:** Der Container des Workers bekommt
ein festes Speicherlimit, das auf Ottos Laptop sicher läuft. Wird es überschritten, endet der Import mit einer Notiz statt
mit einem Absturz. Die Grenzen des ADR bleiben, der erste Lauf misst den Speicher. Gebaut wird PR 1 (Backend für Dateien).
Die Prüfung des Vektor-Blocks (F3) wird erst eingehängt, wenn A3b (ändert den Prüfschritt) auf `main` ist.

**Speicherlimit (Vorschlag zu F2):**

- **Zwei Wände.**
  - Der Kern misst den Speicher (RSS) von `ogr2ogr` und `tippecanoe` laufend und beendet das Werkzeug über 4 GB (Grenze
    des ADR). Der Import endet dann mit der Notiz `memory_limit`.
  - Der Dienst `worker` bekommt in `docker-compose.yml` ein festes Limit von **6 GB** ohne Swap darüber
    (`mem_limit`, `memswap_limit`), einstellbar über `EARTHX_WORKER_MEMORY`. Trifft es trotzdem, beendet der Kernel
    einen Prozess im Container; endet das Kind des Imports so ohne Wort, schreibt die Hülle `memory_limit` statt
    `child_crashed`.
- **Warum 6 GB [A]:** Docker Desktop mit WSL 2 gibt Linux in der Vorgabe die Hälfte des Arbeitsspeichers, auf einem
  Laptop mit 16 GB also 8 GB für alle Container. Postgres (512 MB `shared_buffers`), `api` mit dem Modell der Suche,
  `tiler` und der Objektspeicher brauchen zusammen rund 2 GB. 6 GB für den Worker lassen ihnen das. Gemessen hat der Spike
  0,2–1,7 GB je Import (§2.2, §2.4). Hat dein Laptop weniger als 16 GB, gehört der Wert nach unten
  (`EARTHX_WORKER_MEMORY=4g`); der Import fällt dann früher mit `memory_limit` aus.
- Das Limit gilt für den ganzen Worker, also auch für die Runs der Nutzer und die Pyramiden. Ein Run, der es sprengt,
  endet wie heute als `child_crashed` (adr/0013 §5.6).

**Zählung `a4-zaehlung` (Otto, 30.11.2026, alle veröffentlichten Einträge, ohne Lizenzklasse) [M]:**

| Profil `vector-file`, Format | Einträge |
|---|---|
| ZIP (mit Endung `.zip` ohne Format) | 2 352 |
| Shapefile (`SHP`, `SHAPE`, `ESRISHAPEFILE`) | 1 587 |
| GeoPackage (`GPKG`, `GEOPACKAGE`, Endung) | 1 560 |
| GeoJSON (mit Endung) | 1 252 |
| Parquet | 530 |
| KML | 301 |
| GML | 20 |

- **Parquet: 530 Einträge.** Nach F1 = 1 bekommen sie die Notiz `driver_missing` und werden je Lauf gezählt. Ob es
  GeoParquet oder Tabellen ohne Geometrie sind, zeigt erst die Probe.
- **ZIP ist das häufigste Format** (rund 31 % der Nennungen); F7 = 1 zählt, wie oft ein ZIP mehr als einen Datensatz hat.
- **Hosts der Dateien:** `extract.sitg.ge.ch` 850, `gdi.bsh.de` 578, `www.geoproxy.geoportal-th.de` 336,
  `api.geo.bs.ch` 308; die übrigen unter 230. Mit F10 aus A3 (höchstens 500 je Host und Lauf) braucht Genf 2 Läufe.
- **Dienste:** Die Abfrage las das Format wörtlich und nahm danach `service=wfs` aus der Adresse. Der Leser der Profile
  nimmt aber den letzten Teil einer URI (`…/file-type/WFS_SRVC` → `WFSSRVC`) und das Format vor der Adresse. Die Liste
  für `vector-service` ist deshalb nur eine Näherung; es gilt die Zahl aus dem Trockenlauf von A2 (6 951). Sie zeigt
  aber, dass viele WFS-Adressen als Download eines Formats beschrieben sind (GML, CSV, GeoJSON); das betrifft A4b.
  Größte Hosts: `geodienste.hamburg.de` 3 412, `inspire.govconnect.de` 2 580.

## 13. Umsetzung PR 1 (Stand 01.12.2026)

Gebaut nach §3 und den Antworten, je Teil ein Commit:

| Teil | Ort |
|---|---|
| Stufe `worker` mit `gdal-bin` und `tippecanoe`; Dienst `worker` baut sie, Limit 6 GB ohne Swap (`EARTHX_WORKER_MEMORY`); `compose.prod.yaml` mit `EARTHX_IMAGE_WORKER` | `backend/Dockerfile`, `docker-compose.yml`, `compose.prod.yaml` |
| Download in eine Datei über `gateway` (gleicher Weg wie `get`, eigene Grenze, Teildatei wird gelöscht) | `gateway/client.py` (`Gateway.download`) |
| PMTiles-Leser und Prüfung einer MVT-Kachel, ohne neue Abhängigkeit | `readers/pmtiles.py`, `readers/mvt.py` |
| Quelle des Imports über `gateway`, nur ihr Host, `robots.txt`, 1 s Abstand, Crawl-delay über 1 s → `crawl_delay` | `readers/vector_source.py` |
| Automatischer Stil mit Nummern der Palette (F4) und Prüfung seines Schemas | `processing/vector_style.py` |
| Kern: ZIP mit genau einem Datensatz, `ogr2ogr` nach FlatGeobuf, Statistik per SQL, `tippecanoe`, Stil, Prüfung von 3 Kacheln mit Ort und Hash; jedes Werkzeug ohne Netz, mit Zeit und gemessenem Speicher (`memory_limit`) | `processing/vector_import.py` |
| `display/{id}/{fassung}/` mit `checked-at`, Verlängern, Löschen; Regel `display-31d`, ohne sie startet der Worker nicht | `objectstore/display.py`, `compose/objectstore/bootstrap.py`, `jobs/main.py` |
| Aufträge in Migration 044 mit Rückweg; Lease, zweiter Versuch nur für Fehler des Laufs (Regel 10) | `catalog/migrations/044_display_import.sql`, `jobs/display_imports.py` |
| Thread `display` im Worker: Kind, Takt je Host aus Postgres, Upload, Rücklesen der 3 Kacheln (F3), stündlich Verlängern und Ablaufen | `jobs/display_import.py`, `jobs/display_child.py`, `jobs/worker.py` |

**Nach dem Merge von A3b (#484, Otto 01.12.2026) eingehängt:**

| Teil | Ort |
|---|---|
| Probe `vector-file`: ein `HEAD` über `gateway`; Fassung aus Adresse, `ETag`, `Last-Modified` und Größe; Notiz `landing_page` (HTML statt Datei), `too_large` (über 1 GB), `http_<status>`; ohne `HEAD` (405/501) nur nach der Adresse | `discovery/display_probe.py` |
| Block `vector` mit `artifact` und `legend = style`; Auftrag in `earthx_display_import` | `catalog/display_checks.py` (`write_block`), `catalog/display_imports.py`, `discovery/display_run.py` |
| Prüfung eines fälligen Vektor-Blocks: `HEAD`, gleiche Fassung → Bestätigung (der Worker verlängert die Dateien), neue Fassung oder abgelaufene Dateien → neuer Auftrag, der Block behält die alte Fassung bis zum bestandenen Import; Urteil aus dem Import: wartend `unchecked import_pending` (kein Versuch), gescheitert mit seinem Code, bestanden nur mit mindestens 90 % der Datenausdehnung in der um 10 % vergrößerten Ausdehnung des Eintrags (`outside_extent`); ein bestandener Import kommt in den Block (Fassung, Dateien, Ausdehnung, Zoomstufen) | `discovery/display_vector.py` |
| Stichprobe: übernimmt das Urteil, tiefer gibt es bei der Quelle nichts zu fragen | `discovery/display_run.py` |
| Zahlen im Lauf: `imports` (`requested`, `confirmed`, `kept`, `taken`), Abschnitt „Vektor-Importe“ in `display.txt` | `discovery/display_run.py` |

**Nach dem zweiten Review (Subagent `reviewer`), gebaut:**
- Ein wartender Import (`import_pending`, `extent_pending`) zählt im Schutz je Host und Profil nicht als „ohne Antwort“
  und nicht unter den Befunden: Ein Rückstand des Workers sperrt keinen Host.
- Ein bestandener Import kommt erst nach dem Schutz in den Block, nur wenn sein Ergebnis nicht geschützt ist und die
  Fassung gerade bestätigt wurde. Mit der Fassung wandert das Ergebnis der Prüfung, Stapel und Lizenzstand bleiben:
  `revoked_on` erreicht den Block weiter, ein Wechsel von Lizenz oder Herausgeber wird weiter erkannt. Die Freigabedatei
  des alten Stapels meldet `catalog-load` danach als `stale` (ihr Fingerabdruck nennt die alte Fassung); das gibt nichts
  frei und nimmt nichts zurück.
- Ein sichtbarer Vektor-Block wird 20 Tage nach der letzten Bestätigung seiner Dateien fällig, nicht erst mit der
  Rotation nach 30 Tagen, sonst liefen die Dateien vorher ab. Die `HEAD`-Anfragen laufen vor den Kartenbildern.
- Ein Fehler des Laufs (Zeit, Speicher, ruhender Host …) nach dem letzten Versuch ist `unchecked` und wird nach
  `retry_days` neu angefordert; ein Befund über die Datei bleibt `failed`.
- Eine neue Fassung ersetzt einen Auftrag höchstens einmal je 7 Tage; während ein Import der Fassung des Blocks wartet
  oder läuft, gibt es keinen `HEAD`. Eine nicht bestandene Prüfung wird nicht bestätigt und läuft nicht ab.
- Kennt der Block die Ausdehnung seiner Daten, der Eintrag aber keine, ist das die Notiz `no_extent` (Regel 17 zählt).
  Ein Fußabdruck als Punkt oder Linie zählt mindestens 0,1° × 0,1°.
- Ein `HEAD`, der auf einen anderen Host weiterleitet, ist `redirect_offhost` (auch bei der Probe eines Kartendienstes).

**Nachträge (Otto, 01.12.2026):** Eine Weiterleitung der Datei an einen anderen Host ist eine eigene Notiz
`redirect_offhost` (gezählt unter „geprüft“ und in den Befunden je Host). Das Zugriffslog von `gateway` zählt bei einem
Download die geschriebenen Bytes statt 0.

**Abweichungen vom Plan, die beim Bau entstanden:**
- Ein GeoPackage oder KML mit mehr als einem Layer mit Geometrie bleibt gelistet (`layers_many`), wie ein ZIP mit
  mehreren Datensätzen (F7 sinngemäß); gezählt im Lauf.
- Gemischte Geometrien in einem Layer (Punkte und Flächen) bleiben gelistet (`geometry_mixed`); der Stil kennt je Ebene
  eine Geometrie.
- Eine Weiterleitung der Datei an einen anderen Host wird nicht verfolgt: Die Allowlist des Imports kennt nur den Host der
  Ressource (adr/0039 §8.6). Seit Ottos Nachtrag ist das die eigene Notiz `redirect_offhost`.

## 14. Kleiner Probelauf bei Otto (`a4-vektor-probe`)

Echte Quellen nur bei Otto (`adr/0002`). Ottos Datenbank hat Migration 044 noch nicht, und ein Prüfblock wendet keine
Migration an (`docs/lokale-pruefung.md`). Darum läuft nicht der Prüfschritt, sondern ein eigener Probebefehl im Container
des Workers (`python -m earthx.jobs.display_trial`, Image der Stufe `worker` aus dem Branch, mit dessen Speicherlimit):

- **Auswahl:** höchstens `--max-files` Dateien (Obergrenze 50, hier **10**), je Host eine, aus veröffentlichten Einträgen
  mit einem Format des Profils `vector-file` und einer `https`-Adresse, gestreut über einen Hash. Die Lizenz wird nicht
  geprüft: Nichts wird angezeigt oder gespeichert.
- **Je Datei** das echte Kind des Imports: Download über `gateway` (nur der Host der Datei, `robots.txt`, 1 s Abstand),
  `ogr2ogr`, `tippecanoe`, Prüfung von 3 Kacheln. Die Dateien liegen in einem temporären Ordner im Container und werden
  nach jeder Datei gelöscht.
- **Schreibt nichts** in Postgres (die Verbindung ist nur lesend, der Takt je Host bleibt im Prozess) und nichts in den
  Objektspeicher. Ausgaben nennen Host, Format, Code und Zahlen (Sekunden, Spitze des Speichers, Objekte, MB), keine
  Adresse und keine Kennung.
- **Was er zeigt:** wie oft `passed`, `redirect_offhost`, `layers_many`, `geometry_mixed`, `zip_many`, `format_unknown`,
  `driver_missing`, `memory_limit` usw. vorkommen, und Zeit und Speicher je Datei für §4.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 482 -Name a4-vektor-probe
```

<!-- local-check:a4-vektor-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('vektor.txt', 'vektor.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Vektor-Probelauf: hoechstens 10 Dateien, je Host eine; die Ausgabe folgt Zeile fuer Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'vektor.txt'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker python -m earthx.jobs.display_trial --max-files 10 --json /run/vektor.json 2>&1 | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "display_trial endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'vektor.txt fehlt oder ist leer' }
if (-not (Test-Path -LiteralPath (Join-Path $out 'vektor.json'))) { throw 'vektor.json fehlt' }
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

Erwartet: „Vektor-Probelauf: 10 Dateien“, je Datei eine Zeile mit Host, Format, Code und Zahlen, am Ende „Ergebnis je
Code“. Bitte `vektor.txt` und `vektor.json` anhängen. Nach dem Merge braucht der Worker einmal `objectstore-init` (Regel
`display-31d`), sonst startet er nicht.

## 15. Ottos Probelauf `a4-vektor-probe` (01.12.2026) und was sich danach geändert hat

**Ergebnis [M]:** 10 Dateien, je Host eine. 2 `passed` (Spitze rund 95 MB, rund 5 s je Datei), 3 `robots`, 2 `zip_none`,
1 `format_unknown`, 2 `host_resting` (TLS-Fehler bei einem Host, `500` bei einem anderen).

**1. `zip_none` (zwei ZIP mit 625 KB und 52 MB).**
- Gebaut: Ein `zip_none` oder `zip_many` nennt jetzt die Endungen der Dateien im ZIP, die häufigsten zuerst (höchstens 8),
  und `dir:yes`, wenn Dateien in Unterordnern liegen. Keine Namen.
- Neu aufgenommen, was die vorhandenen Treiber sicher lesen:
  - **FileGDB:** der Ordner `….gdb` (flach) mit GDALs eigenem Treiber `OpenFileGDB`, ohne SDK. Hat er mehrere
    Feature-Klassen, gilt `layers_many` wie bei GeoPackage.
  - **ZIP im ZIP:** Liegt im ZIP nur ein weiteres ZIP (und höchstens drei andere Dateien), wird es einmal geöffnet.
  - **GeoJSON unter `.json`:** wenn der Anfang der Datei `"FeatureCollection"` oder `"Feature"` enthält.
- Unterordner las der Import schon vorher; eine GML mit XSD daneben ebenfalls.
- **Nur gezählt:**
  - INTERLIS (`.xtf`, `.itf`): GDAL liest es nur mit seinem Modell (`.ili`), und das ist nicht sicher genug.
  - MapInfo (`.tab`, `.mif`): Eine Tabelle kann andere Dateien nennen.
- Die Sperren aus dem Review bleiben: VRT, Datenbanktreiber, `-if` je Format.

**2. `format_unknown` (SHP, 36 KB).** Was ankam, steht nicht im Log: nur, dass die Adresse eine Abfrage hat (der Hash
`gateway_query_sha` ist gesetzt) und `200` mit 36 064 Bytes kam.
- Gebaut: `format_unknown` nennt Medientyp (`ctype:…`) und Art der ersten Bytes (`head:html`, `xml`, `json`, `pdf`,
  `text`, `binary`, `empty`, `shp`).
- Eine Seite statt einer Datei (HTML am Anfang oder `text/html`) ist jetzt die Notiz `landing_page`.
- `head:shp` hieße: die Hauptdatei eines Shapefiles allein, ohne `.dbf` und `.shx`; die liest der Import nicht.

**3. `robots` (drei Hosts).** Der Leser von `robots.txt` (`gateway/robots.py`) hält RFC 9309 ein:
- die Gruppe des eigenen Produkts vor `*`;
- innerhalb der Gruppe entscheidet die längste passende Regel, bei Gleichstand `Allow`;
- `*` und `$` in Mustern; verglichen wird Pfad mit Abfrage.

Im Log kam je Host nur `robots.txt` (52, 283 und 744 Bytes); danach lehnte das Gateway die Datei ab. Ob die Regel den
Pfad der Datei trifft, lässt sich ohne Abruf der Quellen nicht sagen.
- Gebaut: Eine Ablehnung nennt jetzt, wessen Gruppe entschied (`group:product`, `group:star`) und welche Art Regel:
  - `rule:root` (`Disallow: /`);
  - `rule:prefix` (ein fester Anfang des Pfads);
  - `rule:pattern` (mit `*` oder `$`);
  - dazu `depth:<n>`, die Zahl der Pfadteile vor einem Platzhalter.

  Keinen Pfad.
- Neue Tests belegen, dass eine Regel für einen anderen Bereich nicht sperrt: anderer Pfad, anderes Muster, `Allow`
  länger, andere Gruppe, leeres `Disallow`, Regeln vor der ersten Gruppe, eine HTML-Seite als `robots.txt`.

**Details im Lauf:** Die Details eines gescheiterten Imports stehen in `earthx_display_import.detail` (höchstens 16,
nur die Arten `ext`, `dir`, `ctype`, `head`, `group`, `rule`, `depth`, nie `//`). Der Prüfschritt zählt sie unter
„Einzelheiten der Notizen“ wie bei den Kartendiensten. Der Probelauf zeigt sie je Datei.

**Zweiter Probelauf (Otto, 01.12.2026):** alle Notizen plausibel. Ergänzung (Otto): Eine `.xml` im ZIP zählt als GML, wenn
ihre Wurzel, das erste Element nach dem Prolog, eine `FeatureCollection` im Namensraum von GML oder WFS ist; dann liest sie
der GML-Treiber (`-if GML`) mit einer `.xsd` gleichen Namens daneben. Sonst wird sie nur gezählt, auch GDALs eigene Wurzel
`ogr:FeatureCollection`. Gelesen werden die ersten 16 KB als Bytes, nicht geparst; eine Datei mit `<!DOCTYPE` wird nie
genommen. GDAL lädt dabei kein Schema eines WFS und löst keine Verweise auf (`GML_DOWNLOAD_WFS_SCHEMA=NO`,
`GML_SKIP_RESOLVE_ELEMS=ALL`), die Sperren bleiben. Anlass: ein ZIP von 52 MB nur mit `.xml` in Unterordnern. Liegen dort
mehrere GML-Dateien, ist das `zip_many` (F7).

**Nochmal laufen lassen:** derselbe Block (`a4-vektor-probe`). Mit demselben `--seed` nimmt er dieselben 10 Dateien;
dann zeigt `vektor.txt` zu jedem `robots`, `zip_none` und `format_unknown` die Details.

## 16. PR 2: Route, Ebene „Vector“, Klick, Legende (zweiter Branch `claude/a4-vector-map`, gestapelt auf #482)

| Teil | Ort |
|---|---|
| `GET /listed/{id}/vector/{z}/{x}/{y}.mvt`: Block nach derselben Regel wie die Kartenbilder (`servable_block`; Grabstein `410`, sonst `404`, auch für eine andere Art); die Kachel per Range aus `tiles.pmtiles` der Fassung des Blocks, ein Leser je Fassung und Prozess, Speicher-Zugriffe nicht auf der Event-Loop; außerhalb der Ausdehnung, der Zoomstufen oder nicht im Archiv `204`; Bytes unverändert, `Content-Encoding: gzip` wie gespeichert, `X-EarthX-Source: copy`, `Cache-Control: public, max-age=3600` (innerhalb von „höchstens 24 h“, §3.5); Dateien nicht mehr da `404` | `backend/earthx/api/vector_tile_route.py` |
| `GET /listed/{id}/style`: `style.json` der Fassung, höchstens 256 KiB | ebenda |
| Zugriffslog mit Platzhaltern statt Kennung | `backend/earthx/logging.py` |
| Palette für Klassen: `--data-class-0` … `--data-class-11`, hell und dunkel (F4) | `frontend/src/tokens.css` |
| Ebene „Vector“: Vektorquelle der Route, Malweise aus dem Stil (Fläche mit Kontur, Linie, Punkt; Klassen mit `match`, sonst die Farbe der Ebene), Deckkraft, Neuzeichnen beim Themenwechsel; im Layer-Manager wie „Map image“ mit der Marke „Vector“; „Show on map“ im Data catalogue | `frontend/src/vector.ts`, `vectorStyle.ts`, `layers.ts`, `store.ts`, `LayerManager.tsx`, `DataCatalogue.tsx` |
| Legende aus dem Stil: Klassen mit Farbfeld, sonst ein Feld mit dem Namen der Ebene | `frontend/src/mapLegend.ts`, `LegendBody.tsx` |
| Klick auf ein Objekt: Tafel „Attributes“ im Inspector, Name und Wert im Wortlaut als Text, 12 Zeilen je Seite mit ‹ › und dem Zähler des Leitfadens (`1 / 3`); in einem niedrigen Fenster weniger Zeilen, damit nichts scrollt (F5) | `frontend/src/featureAttributes.ts`, `components/FeatureAttributes.tsx`, `Inspector.tsx`, `MapView.tsx` |
| Browser-Check mit nachgestellten Antworten, 6 Fälle | `frontend/e2e/vector-layer.cjs` |

- Den Bereichstext „1–12 of 40“, den der Bau zuerst hatte, kennt der Leitfaden nicht. Die Tafel nimmt deshalb den Zähler „1 / n“
  wie die anderen Listen.
- Hat ein Stil mehr als 12 Klassen, wiederholen sich die Farben (Nummer modulo 12). Der Stil des Kerns nimmt höchstens 12 Klassen
  (§5), das tritt also nur bei einem fremden Stil auf (A5).
