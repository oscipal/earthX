# A21 — Statistik auf der Karte: Tabellen von Statistikämtern als eingefärbte Gebiete

- **Aufgabe:** Wunsch von Otto vom 16.12.2026: Tabellarische Datensätze von Statistikämtern (ein Wert je Bezirk,
  Kreis, Kanton oder Gemeinde) auf der Karte zeigen. Die Gebiete sind nach dem Wert eingefärbt, mit Legende; ein Klick
  zeigt den Wert. Echte Daten haben Vorrang vor WMS; WMS verschwindet aus der Oberfläche (Auftrag A20, nicht Teil
  dieses Plans).
- **Nummer:** A21, vorgegeben im Auftrag. Steht in PR-Titel und Log-Zeile.
- **Autonomiestufe dieses Plans:** C, nur Dokumente, kein Code.
  - Geändert sind nur dieser Plan mit seinem Prüfblock und Zeilen im Entscheidungslog (Status „fest (Otto)“).
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Migrationen, Registry, Profile, Fixtures, `adr/0039`,
    `geodata.yaml`, die Pläne A4, A12, A14, der Leitfaden, `.github/`, `.claude/` und `CLAUDE.md`.
  - Die Bauaufgaben in §11 sind Stufe B.
- **Status:** fest (Otto, 16.12.2026). Antworten auf F1–F12 in §13; Zählung `a21-bestand` vom 16.12.2026 in §2.5, ein
  Fehler des Blocks und seine Korrektur in §2.6. Draft-PR [#553](https://github.com/oscipal/earthX/pull/553).
  **A21c (20.12.2026):** Befund, Schnitt und Fragen F29–F34 in §17; Antworten (Otto, 20.12.2026) in §17.5, PR 1 gebaut
  (§17.6), Prüfblock `a21-probe` in §17.7. Draft-PR [#597](https://github.com/oscipal/earthX/pull/597).
- **Grundlage:**
  - `ENTSCHEIDUNGEN_2026-09-18.md` §2, §4, §5; `KLAERUNGEN.md` B8, B9, B10, B11 (Nachträge 27.11. und 29.11.2026),
    B13 (Nachträge 15.11., 29.11.2026).
  - `adr/0002` (keine realen Quellen aus Sitzungen), `adr/0022` (Datennähe), `adr/0033` (Freigabe gelisteter Einträge,
    §5 Nachtrag „Nicht-Geodaten“, §8.5 Warnzeichen), `adr/0039` (§1, §3, §5, §7, §8, §16).
  - Pläne `docs/plans/anzeige/a4-vektor.md` (Vektorweg, PMTiles, Worker mit `gdal-bin` und `tippecanoe`),
    `a4b-a12c-vektoren.md` (F2: Bild vor Vektor), `a12-anzeige-in-der-suche.md` §10d (A12e: Regionen als Suchfläche),
    `a14-raster-dateien.md` (Aufbau Bestand, Probe, Kopie); `docs/ui/leitfaden.md` (§1, §2, §7, §9);
    `docs/lokale-pruefung.md`; `docs/harvest/laeufe/2026-12-06/` (Zahlen des letzten Laufs).
  - Regionen-Tabellen: `earthx_region` (Migration 021, aus `backend/catalog/regions.json`), `earthx_municipality`
    (Migration 033, aus `backend/catalog/municipalities.json`), Suchfläche aus A12e (Migration 047).
  - Code auf `main` (0a1a000).
- **Keine Quelle abgerufen** (`adr/0002`): keine Tabelle, keine Grenzdatei, kein Katalog. Der Stand der Technik stammt
  aus einer Websuche nach Dokumentation (Quellen in §14). Gemessen wurde nur die Zählfunktion des Prüfblocks gegen
  synthetische Zeilen und `ST_CoverageSimplify` an einer synthetischen Abdeckung (§2.3, §4.3).

---

## Methode und Belegstufen

Belegstufen wie in `adr/0039`:

- **M:** in dieser Sitzung gemessen, Verfahren im Text.
- **P:** im Repo gelesen, mit Pfad.
- **S:** Suchtreffer oder Dokumentation des Herstellers bzw. Amts, Wortlaut der Primärquelle nicht vollständig
  geprüft. Was davon den Bau trägt, prüft der erste PR der jeweiligen Aufgabe am Text der Quelle.
- **A:** eigene Ableitung, ein Argument und kein Beleg.

---

## 0. Kurzfassung

1. **Was heute im Weg steht [P]:**
   - Statistik-Tabellen sind fast alle **als Nicht-Geodaten verborgen**. Die Regel R-G (`backend/catalog/geodata.yaml`)
     wertet „statisti*“ im Titel, in den Schlagworten oder im Herausgeber als Nicht-Geo-Signal. Im Lauf vom 06.12.2026
     waren bei GovData 61 288 Funde `not_geodata`, 43 196 davon mit „statisti*“; bei opendata.swiss 7 788.
   - Für sichtbare Einträge hält das Warnzeichen „Statistik-Begriff im Titel“ einen Fund aus dem Stapel (`adr/0033`
     §8.5).
   - `adr/0039` §1 schließt „Tabellen ohne Geometrie“ aus dem Anzeige-Weg aus; kein Anzeige-Profil erkennt CSV oder
     XLSX, und der Block kennt keine Art `table` (Migration 042).
   - Statistik Austria fehlt im Bestand: Die Quelle `data-gv-at` ist nicht eingeschaltet.
2. **Bestand (§2):** Der Prüflauf `a21-bestand` zählt bei Otto alle Einträge mit Tabellen-Ressourcen (CSV, XLSX, XLS,
   ODS, PX, JSON, JSON-stat, SDMX), auch die verborgenen `not_geodata`. Er gibt sie je Quelle, Herausgeber, Format,
   Zustand, Lizenzklasse, erkennbarer Gebietsebene, Gebietsstand im Titel und Form der Adresse aus. Er liest nur und
   gibt keine ID, keinen Titel und keine Adresse aus.
   - **Ergebnis vom 16.12.2026 (§2.5):** 83 430 Einträge mit Tabellen (GovData 75 839, opendata.swiss 7 571,
     fsdi-stac 20); 54 447 davon `not_geodata`. Eine Gebietsebene im Titel haben 5 378 (GovData 5 000, davon 4 225
     verborgen; opendata.swiss 378). „Ein Eintrag je Gebiet“: 14 626.
   - **Größte Form: GENESIS-CSV** (Bayern, Destatis, Sachsen, Regionalstatistik, IT.NRW), rund 20 000 Einträge. A21b
     liest sie ausdrücklich (§5.6).
3. **Grundsatz (§3–§6):** eine vierte Art im Anzeige-Weg, `table`. Die Plattform hält **eigene Grenzen** je Land,
   Ebene und Gebietsstand als PMTiles (einmal für alle). Je Eintrag hält sie nur eine kleine **Wertedatei**
   (Schlüssel → Wert, Klasse). Der Browser färbt die Grenzen über `feature-state` mit `promoteId` ein. Klassen, Farben
   und Legende rechnet der Import, nicht der Browser.
4. **Gebietsschlüssel (§3):** Schlüssel zuerst (ARS/AGS, BFS-Gemeindenummer, Kantonskürzel, GKZ), Namen nur als
   Rückfall mit strengen Bedingungen (F4). Der Gebietsstand wird nach der besten Übereinstimmung gewählt, nie
   umgerechnet (F3). Welche Stände die Plattform hält, folgt aus `ebenen.csv` (§3.4): zuerst der aktuelle, 2023, 2024,
   2019 und 2008, falls das BKG die Grenzen von 2008 anbietet.
5. **Grenzen (§4):** Deutschland aus VG250 des BKG (Stichtag 31.12., dl-de/by-2.0, in `terms.yaml` K2; Vermerk
   „© GeoBasis-DE / BKG (<Jahr>) dl-de/by-2-0“, Otto 16.12.2026). Für die Schweiz swissBOUNDARIES3D, das Otto schon
   eingestuft hat. Österreich erst mit einer Quelle im Harvest.
   GISCO/LAU nicht wegen der Bedingungen von EuroGeographics. Die Lizenz stuft Otto ein.
6. **Tabelle lesen (§5):** GENESIS-CSV und andere CSV zuerst, XLSX dazu, PX und JSON-stat danach, XLS und ODS ruhen (F7). Zeichen für
   Geheimhaltung und fehlende Werte werden erkannt und nie als Zahl gelesen.
7. **Darstellung (§6):** fünf Klassen nach Quantilen als Vorgabe, umschaltbar auf natürliche Brüche und gleiche
   Abstände (F6). Absolute Zahlen als Dichte je km² mit Schalter (F5). Farben aus den vorhandenen Colormaps, Legende
   mit „No data“ und „Confidential“, alle Texte Englisch.
8. **Ablauf (§8):** wie A4/A14: Profil `table-file`, Probe über `gateway`, Import im Worker, Prüfung, Freigabe nach
   festen Regeln, Frist 30 Tage mit Nachprüfung. Neu: Ein Eintrag mit bestandenem Tabellen-Block gilt als Geodaten
   (F1).
9. **Schnitt (§11):** A21a Grenzen, A21b Tabellen lesen (PR 1 mit GENESIS-CSV), A21c Harvest, A21d Karte und Oberfläche, je höchstens zwei
   PRs; A21e (Serien „ein Eintrag je Gemeinde“) und A21f (Österreich, NUTS) ruhen.

---

## 1. Befund

### 1.1 Regeln [P]

| Regel | Wo | Folge für A21 |
|---|---|---|
| R-G: ohne Geo-Signal und mit Nicht-Geo-Signal ist ein Fund `not_geodata`, verborgen, nie gelöscht | `backend/catalog/geodata.yaml`, `discovery/geodata.py`, `adr/0033` §5 (Nachtrag 23.11.2026) | „statisti*“, „statistics“, „statistique“, „IT.NRW“ verbergen die Tabellen der Ämter. Die Kopfzeile von `geodata.yaml` nennt den Grund: Statistik-Tabellen ohne Ausdehnung (32 848 von 33 594 bei GovData, 19.11.2026) |
| Warnzeichen „Statistik-Begriff im Titel“ hält einen Fund aus dem Stapel | `adr/0033` §8.5 | auch ein sichtbarer Statistik-Eintrag kommt nicht von selbst in die Freigabe |
| „Tabellen ohne Geometrie“ nicht Teil des Anzeige-Wegs | `adr/0039` §1, §10.2 („`rest` hat keine Karte“) | A21 braucht einen Nachtrag in `adr/0039` (§10) |
| Drei Wege, ein Eintrag zeigt genau einen Weg, „Daten vor Bild“ | `adr/0039` §3; A4b F2 (Bild vor Vektor, 03.12.2026) | Mit A20 (WMS aus der Oberfläche) gilt für Tabellen wieder „Daten vor Bild“ (§8.5) |
| Anzeige-Stufe je Klasse: K1/K2 `display`, K3 ohne Export, K4 bis `paid_offer`, K5 nur unverändertes Kartenbild, K6/K7 nie | `KLAERUNGEN.md` B11, Nachtrag 29.11.2026; `catalog/display.py` | eine eingefärbte Karte ist ein eigenes Bild, also K1–K4, nicht K5 (§7) |
| Ausgehend nur über `gateway`; Worker-Kern ohne Plattformdienste | `KLAERUNGEN.md` B8, B9 | Download der Tabellen und Grenzen über `gateway`; Lesen und Rechnen im Kind des Workers |
| Ottos Lizenz-Einstufung jedes Datensatzes | `CLAUDE.md` („Ohne Rückfrage nicht ändern“) | jede Grenzquelle ist eine Einstufung von Otto (F2) |

### 1.2 Code [P]

- **Formatwörter** (`discovery/extract.py`, `_FORMAT_KINDS`): `CSV`, `XLSX`, `XLS`, `ODS` heißen `table`; `JSON`
  heißt `file`; `PX`, `PC-Axis` und `JSON-stat` kennt die Liste nicht. Die Zählung in §2 hat deshalb ihre eigene
  Liste.
- **Anzeige-Profile** unter `backend/catalog/profiles/display/`: `map-wms`, `map-wmts`, `map-ogcapi`, `vector-file`,
  `vector-service`, `raster-file`, `raster-cube`. Keines erkennt Tabellen. Die Warteschlange liest nur `published`
  (`discovery/display_queue.py`).
- **Block** `earthx_listed_display` (Migration 042): `kind IN ('map_wms', 'map_wmts', 'map_ogcapi', 'vector',
  'raster')`, `artifact` unter `display/<id>/<fassung>/`, `legend = 'style'` möglich.
- **Vektorweg (A4):** Worker-Stufe mit `gdal-bin` und `tippecanoe` (`backend/Dockerfile`), Kern
  `processing/vector_import.py`, Stil `processing/vector_style.py`, PMTiles-Leser `readers/pmtiles.py`, Route
  `GET /listed/{id}/vector/{z}/{x}/{y}.mvt` und `GET /listed/{id}/style` (`api/vector_tile_route.py`), Klick über die
  Tafel „Attributes“ (`FeatureAttributes`).
- **Regionen:** `earthx_region` hat 237 Staaten und 62 Gliederungen (Länder AT, Kantone CH, Länder DE, Gemeinden LI)
  aus Natural Earth, vereinfacht mit 0,02° bzw. 0,002° (`regions.json`). `earthx_municipality` hat 2 110 Schweizer
  Gemeinden aus swissBOUNDARIES3D (Stand 2026-01, „© swisstopo“, vereinfacht 0,001°, Schlüssel `CH-<Kanton>-<BFS-Nr.>`,
  `municipalities.json`, 1,5 MB). A12e schneidet damit die Suchfläche eines Blocks zu.
  - Für eine Karte nach Gebieten taugen beide nicht unverändert. Natural Earth ist für Länder zu grob und kennt weder
    Kreise noch Bezirke. Die Gemeinden sind je Umriss vereinfacht, nicht als Abdeckung, und können an gemeinsamen
    Grenzen Lücken oder Überlappungen haben [A]. Es gibt nur einen Stand, und deutsche Gemeinden fehlen ganz.
  - Die Schlüssel (ISO 3166-2, BFS-Nummer) und das Vorgehen „Skript reduziert eine lokale Kopie, `catalog-load`
    schreibt“ sind die Vorlage für §4.
- **Abhängigkeiten** (`backend/requirements-dev.lock`): `pandas`, `numpy`, `shapely`, `pyproj`, `defusedxml` sind da.
  `openpyxl` (XLSX), `xlrd` (XLS) und ein PX-Leser fehlen.
- **Datenbank:** PostGIS 3.4.2 mit GEOS 3.12.1 in der Sitzung [M]. Das Image in `compose/postgres/Dockerfile` ist
  `postgis/postgis:16-3.7` [P]. `ST_CoverageSimplify` gibt es ab PostGIS 3.4 mit GEOS 3.12 [S].

### 1.3 Zahlen [P, Lauf 06.12.2026, `docs/harvest/laeufe/2026-12-06/`]

- **GovData:** 170 507 Funde; `ok` 96 607, `needs_rule` 12 612, `not_geodata` 61 288. Häufigste Nicht-Geo-Signale:
  `term:statisti*` 43 196, `eu:GOVE` 47 028, `eu:ECON` 29 756. Herausgeber mit neuer Verbergung durch die Regel
  schwacher Geo-Signale: Statistisches Landesamt Sachsen 1 836.
- **opendata.swiss:** 16 276 Funde, `not_geodata` 7 788. In `fsdi-stac` stehen 16 `term:statisti*`, darunter Paare
  des BFS mit `terms_by_ask`.
- **Muster in der Stichprobe der verborgenen Funde** (Titel, hier nur als Form beschrieben):
  - **Tabelle über alle Gebiete einer Ebene mit Gebietsstand im Titel:** Statistik Sachsen, z. B. „… – Gemeinden (GS
    ab 01.01.23) – Jahr“ oder „… – Kreise (Gebietsstand 01.01.97) – Jahr (1996)“; Download über eine
    GENESIS-Oberfläche als CSV. Das ist der Fall, den A21 baut.
  - **Ein Eintrag je Gemeinde und Thema:** Bayerisches Landesamt für Statistik („<Gemeinde>, M: Tourismus“, „<Kreis>
    (Lkr): Bevölkerung“) und Statistikamt Nord („… in <Gemeinde>“, Regionalportal). Ein einzelner Eintrag hat nur
    einen Wert je Zeitpunkt für ein Gebiet; erst viele Einträge zusammen ergeben eine Karte (§3.5, A21e).
  - **Nur ein Gebiet ganz** (Deutschland, ein Land): ohne Untergliederung keine Karte nach Gebieten.
- **Österreich:** `data-gv-at` ist `enabled: false` (`backend/catalog/sources/data-gv-at.yaml`). Statistik Austria
  kommt im Bestand daher nur vor, wo andere Kataloge sie führen.

### 1.4 Stand der Technik [S]

| Thema | Befund | Quelle (§14) |
|---|---|---|
| Schlüssel DE | ARS 12-stellig: Land 2, Regierungsbezirk 1, Kreis 2, Gemeindeverband 3, Gemeinde 3; AGS 8-stellig ohne Gemeindeverband; Kreisfreie Städte mit Nullen auf 12 Stellen | Destatis GV-ISys; OSM-Wiki |
| Gebietsstand DE | Alle VG-Daten des BKG haben das Hauptreferenzdatum 31.12., „Stichtag der Bundesstatistik“, daher geeignet zur Anbindung statistischer Daten; seit dem Zensus 2011 sank die Zahl der Gemeinden von 11 339 auf 10 786 (2022) | BKG Kundeninformation VG; Destatis Zensus 2022 |
| Umschlüsselung DE | BBSR-Umsteigeschlüssel und IWH-Schlüsselbrücken für Zeitreihen; Destatis rechnet Bevölkerung auf einen Gebietsstand zurück | r-packages `ags`; IWH; Statistikportal |
| Grenzen DE | VG250: Datenlizenz Deutschland – Namensnennung 2.0; Vermerk laut Nutzungsbedingungen des BKG vom 19.08.2025 „© GeoBasis-DE / BKG (<Jahr>) dl-de/by-2-0“ (Otto, 16.12.2026); VG5000 für kleine Maßstäbe | BKG Nutzungsbedingungen VG250; Doku VG5000 |
| Schlüssel und Mutationen CH | Amtliches Gemeindeverzeichnis; historisiertes Verzeichnis mit allen Mutationen seit 1960, Standard eCH-0071, als XML/TXT und REST | BFS; opendata.swiss; eCH |
| Grenzen CH | BFS-GEOSTAT: generalisierte Gemeindegrenzen in drei Stufen, jährlich, Stand 1. Januar, aus swissBOUNDARIES3D; auf opendata.swiss teils `OPEN-BY-ASK` | BFS GEOSTAT; opendata.swiss |
| Schlüssel und Grenzen AT | Gemeindekennziffer (GKZ) 5-stellig; Geodaten aller Gliederungen im Open-Data-Portal der Statistik Austria; CC BY 4.0 nur indirekt belegt | Statistik Austria; GitHub `ginseng666` |
| GISCO/LAU/NUTS | „non-commercial use“ beim Download, kommerziell über EuroGeographics; teils generalisierte Fassungen frei | Eurostat GISCO |
| Zeichen in Tabellen DE | „.“ Zahlenwert unbekannt oder geheim zu halten; „x“ Tabellenfach gesperrt, weil Aussage nicht sinnvoll; „…“ Angabe fällt später an; „–“ nichts vorhanden | Destatis WISTA; Statistikportal |
| PX (PC-Axis) | Textformat mit Schlüsselwörtern (`STUB`, `HEADING`, `VALUES`, `UNITS`, `DATA`), Trenner beliebig mischbar; Spezifikation bei Statistics Sweden; Python-Leser `pyaxis` (zieht `requests` und `pandas` mit) | SCB; PyPI |
| GENESIS-Online | REST/JSON-Schnittstelle (SOAP abgeschaltet), Nutzung kostenfrei unter Datenlizenz Deutschland 2.0; ob die API eine Registrierung verlangt, sagen die Treffer widersprüchlich | Destatis Open Data |
| Klassen | Quantile: gleiche Zahl Gebiete je Klasse, betont die Mitte; natürliche Brüche (Jenks): Grenzen in Lücken der Daten, schlecht zwischen Karten vergleichbar; gleiche Abstände: für Anteile, bei Ausreißern fast alles in einer Klasse; jede Klassierung kann die Aussage verändern | data.europa.eu; Penn State GEOG 486 |
| Farben | sequentiell für geordnete Daten, divergierend bei sinnvoller Mitte; höchstens etwa 9 Klassen sequentiell; Filter „colorblind safe“ | ColorBrewer; Penn State |
| Absolut oder Dichte | Choroplethen zeigen Raten und Dichten; absolute Zahlen täuschen, weil große Gebiete dominieren [S, Lehrbuchwissen; Penn State „Making Choropleth Maps“] | Penn State |
| Tabelle an Kacheln binden | `promoteId` macht eine Eigenschaft der Vektorkachel zur ID für `feature-state`; Werte kommen als `setFeatureState`, Farbe über einen Ausdruck mit Rückfall für fehlenden Zustand; IDs müssen eindeutig sein | MapLibre-Doku; Mapbox „data joins“ |
| Generalisierung | `ST_CoverageSimplify` vereinfacht gemeinsame Kanten gleich, das Ergebnis bleibt eine gültige Abdeckung; `ST_SimplifyPreserveTopology` je Umriss kann Lücken und Überlappungen erzeugen; `tippecanoe --detect-shared-borders` vereinfacht gemeinsame Grenzen gleich | PostGIS-Doku; Felt; tippecanoe |

---

## 2. Bestand: Prüflauf `a21-bestand`

### 2.1 Was gezählt wird

Gelesen wird nur die lokale Datenbank (Stand `main`). Es wird keine Quelle abgerufen und kein Dienst gestartet.
Gezählt werden Einträge in `published`, `link_hidden`, `in_review`, `needs_rule` **und `not_geodata`**, die mindestens
eine Tabellen-Ressource haben:

- **Tabelle** heißt: Format, Medientyp oder Endung nach einer Liste im Block (CSV/TSV, XLSX, XLS, ODS, PX/PC-Axis,
  JSON-stat, JSON, SDMX). Was ein Anzeige-Profil erkennt (GeoJSON, GeoPackage …), zählt nicht als Tabelle.
- **Gebietsbezug** lässt sich ohne die Datei nicht sicher erkennen. Der Block schätzt ihn aus dem Titel; die Probe
  (A21c) misst ihn erst:
  - `shape`: Ebene nach Wörtern im Titel (`municipality`, `municipal_assoc`, `district`, `gov_region`, `state`,
    `nuts`, `sub_municipal`), `one_region` für die Muster „ein Eintrag je Gebiet“ aus §1.3, sonst `none`;
  - `gebietsstand`: Jahr aus „Gebietsstand …“ oder „GS ab …“ im Titel, als Datum („01.01.23“, „31.12. 2008“) oder
    Jahreszahl; `annual` für einen Stichtag ohne Jahr („Gebietsstand 31.12.“) oder „jeweiliger Gebietsstand“,
    `undated` für das Wort ohne lesbaren Stand, `-` ohne das Wort (korrigiert am 16.12.2026, §2.6);
  - `newest_year`: jüngstes Jahr im Titel, in vier Gruppen.
- **Form** der Adresse als Code, ohne Adresse: `genesis` (GENESIS-Oberflächen, seit 16.12.2026 auch die
  Landesdatenbank NRW), `pxweb`, `region_portal`, `api`,
  `file`.

| Datei | Spalten | Zweck |
|---|---|---|
| `bestand.csv` | Quelle, Statistikamt ja/nein, Zustand, Lizenzklasse, Formate des Eintrags, `shape`, Kartenweg daneben ja/nein, Einträge | Punkt 1 des Auftrags; Umfang je Zustand (F1) und Lizenz (§7) |
| `herausgeber.csv` | Quelle, Herausgeber, Zustand, `shape`, Einträge (je Quelle die 60 größten Zeilen) | je Herausgeber, z. B. statistik-nord, Statistik Sachsen, BFS, Destatis |
| `ebenen.csv` | Quelle, Statistikamt, `shape`, Gebietsstand, jüngstes Jahr, Einträge | welche Grenzen und Stände gebraucht werden (F2, F3) |
| `formen.csv` | Quelle, Host, Form, Format, Einträge (je Quelle die 40 größten) | Last je Host, GENESIS-Oberflächen (§8.8), Formate (F7) |
| `dateien.csv` | Quelle, Tabellen je Eintrag (`1`, `2-5`, `6-50`, `>50`), Einträge | F11 (mehrere Tabellen) |

Ausgegeben werden nur Codes, Zahlen, Quellen-IDs, Hosts und Namen von Herausgebern (Organisationen, wie im
Lauf-Bericht). Nie eine Adresse, ein Titel oder eine ID eines Eintrags.

### 2.2 Block

Wie `a14-bestand` (#514): Ein Python-Skript geht über die Standardeingabe an `python -` im Dienst `harvest-display`,
mit dessen Image und den schreibgeschützten Mounts der Profile
(`docker compose --profile harvest run --rm --no-deps -T`). Es liest mit den Umgebungsvariablen `PG*` des Dienstes über
eine Verbindung mit `read_only`. Profile und Lizenzen lädt es wie der Prüfschritt und schreibt CSV auf die
Standardausgabe; der Block legt sie in `$out` ab. Das Skript ist ASCII, weil Windows PowerShell 5.1 Text an native
Programme in `$OutputEncoding` (ASCII) schickt. Keine `"` in Argumenten an `docker`.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 553 -Name a21-bestand
```

<!-- local-check:a21-bestand -->
```powershell
$ErrorActionPreference = 'Stop'
$py = @'
import csv
import re
import sys
import unicodedata
from collections import Counter, defaultdict

FMT = {'CSV': 'csv', 'TSV': 'csv', 'XLSX': 'xlsx', 'XLS': 'xls', 'ODS': 'ods', 'PX': 'px', 'PCAXIS': 'px',
       'JSONSTAT': 'jsonstat', 'JSON': 'json', 'SDMX': 'sdmx', 'SDMXML': 'sdmx'}
MEDIA = {'text/csv': 'csv', 'application/csv': 'csv', 'text/tab-separated-values': 'csv',
         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
         'application/vnd.ms-excel': 'xls', 'application/vnd.oasis.opendocument.spreadsheet': 'ods',
         'text/x-pc-axis': 'px', 'application/x-pc-axis': 'px', 'application/json': 'json'}
EXT = {'.csv': 'csv', '.tsv': 'csv', '.xlsx': 'xlsx', '.xls': 'xls', '.ods': 'ods', '.px': 'px', '.json': 'json'}
LEVELS = (
    ('sub_municipal', r'stadtteil|ortsteil|stadtbezirk|quartier|stimmbezirk|wahlbezirk|statistische bezirke'),
    ('municipality', r'\bgemeinden\b|\bgemeindeebene\b|\bcommunes\b|\bcomuni\b|\bmunicipalities\b'),
    ('municipal_assoc', r'verwaltungsgemeinschaft|gemeindeverband|samtgemeinde|verbandsgemeinde|\bamter\b'),
    ('district', r'\bkreise\b|\bkreisen\b|landkreise|kreisfreie|\bbezirke\b|\bbezirken\b|\bdistricts\b|\bdistretti\b'),
    ('gov_region', r'regierungsbezirk'),
    ('state', r'bundeslander|\blander\b|\bkantone\b|\bkantonen\b|\bcantons\b|\bcantoni\b'),
    ('nuts', r'\bnuts\b|\blau\b'),
)
ONE_REGION = (r'^[^:]{2,80}, (m|st|gkst|gem|vgem|markt)\s*:', r'\((lkr|st|krfr\.? ?st)\)\s*:',
              r'\bin [a-z][a-z-]+( [a-z][a-z-]+)?$')
STAND = re.compile(r'(?:gebietsstand|\bgs\b)\W{0,3}(?:(?:ab|vom|zum|am)\s+)?(.{0,24})')
STAND_DATE = re.compile(r'\d{1,2}\.\d{1,2}\.\s?(\d{4}|\d{2})(?![\d.])')
STAND_YEAR = re.compile(r'(19\d{2}|20\d{2})(?![\d.])')
STAND_DAY = re.compile(r'\d{1,2}\.\d{1,2}\.(?!\s?\d)')
YEAR = re.compile(r'\b(19[5-9]\d|20[0-4]\d)\b')
STAT_PUBLISHER = ('statist', 'it.nrw', 'information und technik', 'federal statistical office',
                  'office federal de la statistique', 'ufficio federale di statistica')
STATES = ('published', 'link_hidden', 'in_review', 'needs_rule', 'not_geodata')


def plain(text):
    text = unicodedata.normalize('NFKD', str(text or '').replace('\u00df', 'ss').lower())
    return ''.join(c for c in text if not unicodedata.combining(c))


def token(value):
    if not isinstance(value, str):
        return ''
    text = value.strip()
    if '://' in text:
        text = text.rstrip('/').rsplit('/', 1)[-1]
    return re.sub(r'[^A-Za-z0-9]', '', text).upper()


def extension(href):
    path = str(href or '').split('#', 1)[0].split('?', 1)[0].lower().rstrip('/')
    found = re.search(r'(\.[a-z0-9]{1,6})$', path.rsplit('/', 1)[-1])
    return found.group(1) if found else '-'


def table_format(resource):
    fmt = FMT.get(token(resource.get('format')))
    if fmt:
        return fmt
    media = str(resource.get('media_type') or '').split(';', 1)[0].strip().lower()
    return MEDIA.get(media) or EXT.get(extension(resource.get('href')))


def shape_of(title):
    text = plain(title).strip()
    if any(re.search(p, text) for p in ONE_REGION):
        return 'one_region'
    for code, pattern in LEVELS:
        if re.search(pattern, text):
            return code
    return 'none'


def stand_of(title):
    text = plain(title)
    found = STAND.search(text)
    if not found:
        return '-'
    rest = found.group(1)
    date = STAND_DATE.match(rest)
    if date:
        year = int(date.group(1))
        if year < 100:
            year += 1900 if year > 50 else 2000
        return str(year)
    year = STAND_YEAR.match(rest)
    if year:
        return year.group(1)
    if STAND_DAY.match(rest) or 'jeweilig' in text:
        return 'annual'
    return 'undated'


def newest_year(title):
    years = [int(y) for y in YEAR.findall(plain(title))]
    if not years:
        return 'none'
    y = max(years)
    return '<2000' if y < 2000 else '2000-2009' if y < 2010 else '2010-2019' if y < 2020 else '2020+'


def form_of(href):
    text = str(href or '').lower()
    if re.search(r'genesis|genonline|sequenz=|landesdatenbank', text):
        return 'genesis'
    if 'pxweb' in text or extension(href) == '.px':
        return 'pxweb'
    if 'detail_timeline' in text:
        return 'region_portal'
    if '/api/' in text:
        return 'api'
    return 'file'


def host(href):
    found = re.match(r'^https?://([^/:?#@]+)', str(href or '').strip(), re.IGNORECASE)
    return found.group(1).lower() if found else '-'


def licence_class(ref, terms):
    if not ref:
        return 'none'
    classes = [term.licence_class if (term := terms.get(part)) else None for part in ref.split('+')]
    return 'unknown' if None in classes else '+'.join(sorted(set(classes)))


def is_stat(publisher):
    return 'yes' if any(s in plain(publisher) for s in STAT_PUBLISHER) else 'no'


def count(rows, profiles, recognise, terms):
    out = {k: Counter() for k in ('bestand', 'herausgeber', 'ebenen', 'formen', 'dateien')}
    for source, state, ref, publisher, title, dists in rows:
        resources = [r for r in (dists or []) if isinstance(r, dict)]
        tables = [(f, r) for r in resources if recognise(r, profiles) is None and (f := table_format(r))]
        if not tables:
            continue
        map_way = 'yes' if any(recognise(r, profiles) is not None for r in resources) else 'no'
        shape, stat = shape_of(title), is_stat(publisher)
        formats = '+'.join(sorted({f for f, _ in tables}))
        out['bestand'][(source, stat, state, licence_class(ref, terms), formats, shape, map_way)] += 1
        out['herausgeber'][(source, publisher or '-', state, shape)] += 1
        out['ebenen'][(source, stat, shape, stand_of(title), newest_year(title))] += 1
        seen = set()
        for f, r in tables:
            key = (source, host(r.get('href')), form_of(r.get('href')), f)
            if key not in seen:
                seen.add(key)
                out['formen'][key] += 1
        n = len(tables)
        out['dateien'][(source, '1' if n == 1 else '2-5' if n <= 5 else '6-50' if n <= 50 else '>50')] += 1
    return out


HEAD = {
    'bestand': ('source', 'stat_publisher', 'state', 'licence_class', 'formats', 'shape', 'map_way', 'entries'),
    'herausgeber': ('source', 'publisher', 'state', 'shape', 'entries'),
    'ebenen': ('source', 'stat_publisher', 'shape', 'gebietsstand', 'newest_year', 'entries'),
    'formen': ('source', 'host', 'form', 'format', 'entries'),
    'dateien': ('source', 'tables', 'entries'),
}
TOP = {'herausgeber': 60, 'formen': 40}

SQL = """
SELECT e.source_id, e.state, e.license_ref, e.publisher, e.content ->> 'title', e.content -> 'earthx:distributions'
FROM public.earthx_listed_entry e
WHERE e.state = ANY(%s) AND jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
"""


def write(what, counter):
    writer = csv.writer(sys.stdout, lineterminator='\n')
    writer.writerow(HEAD[what])
    lines = sorted(counter.items())
    if what in TOP:
        per_source = defaultdict(list)
        for line, n in counter.items():
            per_source[line[0]].append((n, line))
        lines = []
        for source in sorted(per_source):
            for n, line in sorted(per_source[source], key=lambda x: (-x[0], x[1]))[:TOP[what]]:
                lines.append((line, n))
    for line, n in lines:
        writer.writerow(list(line) + [n])


def main(what):
    import psycopg
    from earthx.catalog.display_profiles import read_display_profiles, recognise
    from earthx.catalog.licences import load_licences
    from earthx.catalog.sources import read_sources

    if what not in HEAD:
        raise SystemExit(f'unknown output {what}')
    profiles = read_display_profiles()
    terms = load_licences(read_sources()).terms
    with psycopg.connect() as conn:
        conn.read_only = True
        rows = conn.execute(SQL, (list(STATES),)).fetchall()
    write(what, count(rows, profiles, recognise, terms)[what])


if __name__ == '__main__':
    main(sys.argv[1])
'@
$files = [ordered]@{
    'bestand'     = 'bestand.csv'
    'herausgeber' = 'herausgeber.csv'
    'ebenen'      = 'ebenen.csv'
    'formen'      = 'formen.csv'
    'dateien'     = 'dateien.csv'
}
foreach ($what in $files.Keys) {
    $path = Join-Path $out $files[$what]
    Remove-Item -LiteralPath $path -ErrorAction SilentlyContinue
    Write-Host "Zaehle $what ..."
    $lines = $py | docker compose --profile harvest run --rm --no-deps -T --entrypoint python harvest-display - $what
    if ($LASTEXITCODE -ne 0) { throw "python endete mit Exit-Code $LASTEXITCODE bei $what" }
    $lines | Out-File -Encoding utf8 $path
    if (@($lines).Count -lt 1) { throw "$what ist leer" }
    Write-Host ('{0,-12} {1} Zeilen' -f $what, [math]::Max(0, @($lines).Count - 1))
}
Write-Host 'Fertig.'
```
<!-- /local-check -->

**Erwartet:** in `bestand.csv` bei `govdata` die meisten Zeilen mit `stat_publisher` `yes` im Zustand `not_geodata`;
in `ebenen.csv` bei Statistik Sachsen viele `municipality` und `district` mit Gebietsstand; bei Bayern und Statistikamt
Nord viele `one_region`. Bei `opendata-swiss` PX und CSV des BFS.

### 2.3 Was davon geprüft ist [M]

Die Zählfunktion (`count`) lief in dieser Sitzung gegen sieben synthetische Zeilen mit den echten Profilen und dem
echten Lizenzkatalog des Repos (ohne Datenbank). Geprüft wurden:

- Erkennung über Format, URI-Format und Medientyp;
- Ausschluss von GeoJSON als Tabelle, aber `map_way = yes`;
- die Muster `one_region` (Bayern und „in <Ort>“);
- Ebene aus „Gemeinden“ und „Kreise“;
- Gebietsstand aus „GS ab 01.01.23“ (2023) und „Gebietsstand 01.01.97“ (1997);
- nach der Korrektur vom 16.12.2026 (§2.6) zwölf weitere Titel ohne Datenbank: „Gebietsstand 31.12.“ → `annual`,
  „Gebietsstand 31.12. 2008“ und „Gebietsstand: 31.12.2008“ → 2008, „jeweiliger Gebietsstand“ → `annual`,
  „Gebietsstand am 1.1.2024“ → 2024, „Gebietsstand unbekannt“ → `undated`, eine Jahreszahl 2031 ohne das Wort → `-`;
  dazu Form `genesis` für eine Adresse der Landesdatenbank NRW;
- Form `genesis`, `pxweb`, `region_portal`;
- Klassen `K2`, `none`, `unknown`.

Das Skript ist ASCII und besteht `ruff` (E, F, W). Gegen Ottos Datenbank lief es am 16.12.2026 in der ersten Fassung
(§2.5); die korrigierte Fassung lief dort noch nicht.

### 2.4 Wofür die Zahlen gebraucht werden

- **F1:** wie viele Einträge mit erkennbarer Ebene in `not_geodata` liegen, also erst mit A21 sichtbar würden.
- **F2, F3:** welche Länder, Ebenen und Gebietsstände die Grenzen abdecken müssen; ob Stände vor 2018 nennenswert sind.
- **F7:** Anteil von XLSX, PX und JSON-stat neben CSV.
- **F8:** Umfang der Serien „ein Eintrag je Gebiet“ (A21e).
- **§8.8:** Last je Host, besonders GENESIS-Oberflächen, die eine Tabelle erst beim Abruf erzeugen.

### 2.5 Ergebnis vom 16.12.2026 [M, Lauf bei Otto, erste Fassung des Blocks]

Fünf Dateien, von Otto am 16.12.2026 übergeben. Die Spalte `gebietsstand` enthält den Fehler aus §2.6; alles andere
ist davon nicht berührt. „Ebene“ heißt im Folgenden `shape` aus `municipality`, `municipal_assoc`, `district`,
`gov_region`, `state`, `nuts` oder `sub_municipal`, geschätzt aus dem Titel (§2.1).

**Umfang je Quelle und Zustand** (`bestand.csv`):

| Quelle | Einträge mit Tabellen | `published` | `link_hidden` | `in_review` | `needs_rule` | `not_geodata` | davon Statistikamt (`not_geodata`) |
|---|---|---|---|---|---|---|---|
| govdata | 75 839 | 20 299 | 4 417 | 371 | 1 528 | 49 224 | 40 354 (39 898) |
| opendata-swiss | 7 571 | 1 824 | 511 | 13 | 0 | 5 223 | 3 459 (3 427) |
| fsdi-stac | 20 | 18 | 0 | 0 | 2 | 0 | 0 |

**Ebene im Titel** (`bestand.csv`; in Klammern: davon Statistikamt):

| `shape` | govdata | opendata-swiss |
|---|---|---|
| `municipality` | 1 045 (989) | 89 (30) |
| `district` | 1 510 (1 197) | 3 (1) |
| `state` | 1 412 (1 001) | 176 (147) |
| `sub_municipal` | 932 (165) | 108 (2) |
| `gov_region` | 73 (64) | 0 |
| `nuts` | 20 (20) | 2 (2) |
| `municipal_assoc` | 8 (2) | 0 |
| **Ebene zusammen** | **5 000** | **378** |
| davon `not_geodata` / `published` / sonst | 4 225 / 557 / 218 | 246 / 130 / 2 |
| `one_region` (A21e) | 14 482 | 144 |
| `none` | 56 357 | 7 049 |

- **Lizenz der Einträge mit Ebene:** govdata K2 4 083, K1 189, K1+K2 4, K3 1, ohne Klasse 723 (Zustände
  `needs_rule` und `not_geodata`, Lizenz noch nicht aufgelöst); opendata-swiss K2 227, K1 137, K1+K2 7, K2+K3 5, K4 2.
  Kein K5 unter den Einträgen mit Ebene (§7).
- **Formate der Einträge mit Ebene** (ein Eintrag zählt je Format): govdata CSV 4 668 (93 %), JSON 498, XLSX 403,
  XLS 280, ohne CSV 332; opendata-swiss CSV 214, XLS 200, JSON 87, PX 18, ODS 2, ohne CSV 164. Über alle Einträge:
  govdata CSV 64 703, XLS 15 672, JSON 11 131, XLSX 10 263, ODS 65; opendata-swiss CSV 4 186, JSON 3 206, XLS 3 176,
  PX 1 005, ODS 260, XLSX 6. JSON-stat und SDMX tragen kein Eintrag als Formatwort; ob JSON-Dateien JSON-stat sind,
  misst erst die Probe.
- **Kartenweg daneben** (ein Anzeige-Profil erkennt eine andere Ressource): govdata 3 325, davon 299 mit Ebene;
  opendata-swiss 2 173, davon 74 mit Ebene.

**Herausgeber** (`herausgeber.csv`, je Quelle die 60 größten Zeilen; Statistikämter):

| Herausgeber | Zustand | `none` | `one_region` | mit Ebene |
|---|---|---|---|---|
| Statistikamt Nord | `not_geodata` | 9 445 | 8 433 | unter den 60 größten nicht |
| Bayerisches Landesamt für Statistik | `not_geodata` | 6 666 | 5 382 | unter den 60 größten nicht |
| Statistisches Bundesamt | `not_geodata` | 2 033 | | `state` 902 |
| Information und Technik NRW | `not_geodata` | 1 210 | | `municipality` 533, `district` 494 |
| Statistisches Landesamt Sachsen | `not_geodata` | 1 086 | | `district` 458, `municipality` 268 |
| Hessisches Statistisches Landesamt | `not_geodata` | 146 | | |
| Bundesamt für Statistik BFS | `not_geodata` | 2 354 | 41 | `state` 147, `municipality` 18 |
| Amt für Statistik (Liechtenstein, `etab.llv.li`) | `not_geodata` | 472 | | |
| Amt für Statistik und Daten Kanton Zürich | `not_geodata` | 251 | | |
| Amt für Statistik und Daten Freiburg | `not_geodata` / `published` | 117 / 9 | | |

- **Unschärfe der Spalte `stat_publisher`:** „Deutsche Bibliotheksstatistik“ (1 701 Einträge, `csv+xlsx`) zählt über
  das Wort „statistik“ mit, ist aber kein Statistikamt. Die Liste `statistics_publishers` (§8.1) nennt die Ämter
  deshalb einzeln.
- **Statistik Austria** kommt nicht vor; `data-gv-at` ist aus (§1.3).

**Gebietsstand im Titel** (`ebenen.csv`; nur govdata, opendata.swiss nennt nie einen Stand im Titel):

| Stand | Einträge | davon Kreise | davon Gemeinden |
|---|---|---|---|
| 2008 | 329 | 294 | 5 |
| 2023 | 124 | 5 | 88 |
| „2031“ (Fehler, §2.6) | 47 | 41 | 1 |
| 2019 | 32 | 0 | 31 |
| 2024 | 23 | 7 | 13 |
| 1998 | 20 | 18 | 2 |
| 2001 | 13 | 8 | 5 |
| 2009, 2010 | 11, 11 | 0, 0 | 11, 8 |
| übrige Jahre 1994–2021 | 117 | | |
| ohne Stand | 75 112 | | |

- **Jüngstes Jahr im Titel** bei Gemeinden und Kreisen der Statistikämter (govdata, 2 186 Einträge): ohne Jahr 971,
  2020+ 246, 2010–2019 443, 2000–2009 409, vor 2000 117. Für opendata.swiss (31 Einträge) ohne Jahr 18.

**Formen und Hosts** (`formen.csv`, je Quelle die 40 größten Zeilen; ein Eintrag zählt je Host, Form und Format):

| Host (Form) | CSV | weitere | Bemerkung |
|---|---|---|---|
| `www.statistikdaten.bayern.de` (`genesis`) | 11 952 | XLS 11 993 | dieselben Tabellen in zwei Formaten |
| `www.landesdatenbank.nrw.de` (in der ersten Fassung `file`) | 2 488 | | GENESIS, seit der Korrektur `genesis` |
| `genesis.destatis.de` (`genesis`) | 3 120 | | |
| `www.statistik.sachsen.de` (`genesis`) | 1 927 | | |
| `www.regionalstatistik.de` (`genesis`) | 751 | JSON 357 | |
| `region.statistik-nord.de` (`region_portal`) | 10 133 | | Regionalportal, ein Eintrag je Gemeinde |
| `www.statistik-nord.de` (`file`) | | XLSX 6 451, XLS 1 700 | |
| `dam-api.bfs.admin.ch` (`api`) | 299 | XLS 1 745, ODS 254, JSON 119 | |
| `www.pxweb.bfs.admin.ch` (`pxweb`) | | PX 527 | |
| `etab.llv.li` (`pxweb`) | | PX 478, JSON 478 | |

- **GENESIS-CSV ist die größte Form:** rund 20 000 Einträge (Summe der CSV-Zeilen der fünf GENESIS-Hosts), ein
  Viertel aller Einträge mit Tabellen. A21b liest sie ausdrücklich (§5.6, Wunsch Otto 16.12.2026).

**Tabellen je Eintrag** (`dateien.csv`): govdata 1: 45 007, 2–5: 29 254, 6–50: 1 578; opendata-swiss 1: 1 893,
2–5: 5 431, 6–50: 247; fsdi-stac 1: 6, 2–5: 14. Kein Eintrag mit mehr als 50.

**Folgerungen:**

- **F1:** 4 471 verborgene Einträge mit Ebene (4 225 govdata, 246 opendata.swiss) sind die ersten Kandidaten der
  Warteschlange. Sichtbar werden nur die mit bestandenem Block.
- **F3:** Stände nach §3.4: 2008, 2023, 2024, 2019, dazu der aktuelle für Tabellen ohne Stand im Titel.
- **F7:** CSV trägt den Bestand (93 % der Einträge mit Ebene bei govdata). XLS ist in der Schweiz häufig (BFS 1 745);
  es ruht nach F7 = 1, der Bestand ist hier gezählt. PX: 1 005 Einträge, fast alle ohne Ebene im Titel, weil die
  Ebene im Würfel steckt (§8.1).
- **F8:** `one_region` 14 626 Einträge (Bayern, Statistikamt Nord). A21e ruht; die Zahl trägt später einen eigenen
  Plan.
- **F11:** Mehrere Tabellen je Eintrag sind häufig (govdata 41 %, opendata.swiss 75 %); die Formatfolge aus §8.1
  zählt.

### 2.6 Fehler im Block: „Gebietsstand 31.12.“ als 2031 [M, korrigiert am 16.12.2026]

- **Befund (Otto):** Der Ausdruck `STAND` der ersten Fassung las „Gebietsstand 31.12.“ als Jahr 2031.
- **Ursache:** `(\d{1,2}\.\d{1,2}\.)?(\d{4}|\d{2})\b`. Folgte auf „31.12.“ keine Jahreszahl unmittelbar (Leerzeichen,
  Klammer, Titelende), fiel das Datum weg und der Tag „31“ galt als zweistelliges Jahr.
- **Folge:** 47 Einträge mit „2031“ (41 Kreise, 1 Gemeinde). Derselbe Fehler kann Tage 01–30 als 2001–2030 gelesen
  haben, etwa „Gebietsstand 01.01. 2008“ als 2001; auffällig sind die 13 Einträge mit 2001 [A]. Die Stände 2008, 2023,
  2024 und 2019 stammen aus vollständigen Daten wie „GS ab 01.01.23“ oder „Gebietsstand 01.08.2008“ und sind davon
  nicht berührt [A].
- **Korrektur:** Nach „Gebietsstand“ bzw. „GS“ (mit „ab“, „vom“, „zum“, „am“) liest der Block zuerst ein Datum mit
  Jahr, auch mit Leerzeichen vor dem Jahr, dann eine Jahreszahl. Ein Stichtag ohne Jahr oder „jeweiliger
  Gebietsstand“ heißt `annual`, das Wort ohne lesbaren Stand `undated`. Eine Zahl, auf die ein Punkt oder eine Ziffer
  folgt, ist nie ein Jahr. Geprüft an zwölf Titeln (§2.3).
- **Nebenbei korrigiert:** Die Landesdatenbank NRW ist eine GENESIS-Oberfläche; ihre Adressen heißen jetzt `genesis`.
- **Nachlauf:** Ein neuer Lauf von `a21-bestand` ordnet die 47 Einträge zu. Für den Bau ist er nicht nötig, weil der
  Stand je Tabelle über die Treffer gewählt wird (§3.4); die Auswahl der Stände prüft A21a PR 1 mit dem Nachlauf, wenn
  Otto ihn startet.

---

## 3. Gebietsschlüssel erkennen und zuordnen

### 3.1 Schlüssel je Land

| Land | Ebene | Schlüssel | Form [S] | Grenzen (§4) |
|---|---|---|---|---|
| DE | Land | ARS/AGS Stellen 1–2 | `\d{2}` (01–16) | VG250 `LAN` |
| DE | Regierungsbezirk | Stellen 1–3 | `\d{3}` | VG250 `RBZ` (ruht, A21f) |
| DE | Kreis | Stellen 1–5 | `\d{5}` | VG250 `KRS` |
| DE | Gemeindeverband | ARS Stellen 1–9 | `\d{9}` | VG250 `VWG` (ruht, A21f) |
| DE | Gemeinde | AGS 8 bzw. ARS 12 Stellen | `\d{8}` bzw. `\d{12}` | VG250 `GEM` |
| CH | Kanton | Kürzel bzw. Kantonsnummer 1–26 | `[A-Z]{2}` bzw. `\d{1,2}` | swissBOUNDARIES3D Kantone |
| CH | Bezirk | BFS-Bezirksnummer | `\d{3,4}` | swissBOUNDARIES3D Bezirke |
| CH | Gemeinde | BFS-Gemeindenummer | `\d{1,4}` | swissBOUNDARIES3D Gemeinden (heute `earthx_municipality`) |
| AT | Land, Bezirk, Gemeinde | GKZ 1, 3, 5 Stellen | `\d{1}`, `\d{3}`, `\d{5}` | Statistik Austria (A21f) |
| EU | NUTS 0–3, LAU | `[A-Z]{2}[0-9A-Z]{0,3}`, LAU je Land | | GISCO, nicht vorgesehen (§4.1) |

Jeder Grenzsatz speichert je Gebiet einen **normalisierten Schlüssel** in einer Form:

- DE: ARS mit 12 Stellen, für Kreise und Länder mit Nullen aufgefüllt;
- CH: `CH-<BFS-Nr.>`;
- AT: `AT-<GKZ>`.

Dazu speichert er den amtlichen Namen. Die Tabelle wird auf diese Form gebracht, nicht umgekehrt.

### 3.2 Erkennung der Schlüsselspalte (Vorschlag [A])

Je Spalte der Tabelle, ohne Netz, im Kern:

1. **Kopf:** Bekannte Namen geben Vorrang, ohne zu entscheiden: `AGS`, `ARS`, `RS`, `Regionalschlüssel`,
   `Gemeindeschlüssel`, `Schlüssel`, `Kennziffer`, `GKZ`, `BFS-Nr`, `BFS_NR`, `GDENR`, `Gemeindenummer`, `Code`,
   `NUTS`, `LAU`, `Kanton`.
2. **Werte:** Je Spalte die Längen der Ziffernfolgen. Ein Schlüssel ist eine Spalte, deren Werte zu mindestens 95 %
   eine der Formen aus §3.1 haben.
   - **Verlorene führende Null:** Eine numerische Spalte mit 4, 7 oder 11 Stellen (Excel hat `01001` zu `1001`
     gemacht) wird links mit einer Null aufgefüllt, aber nur, wenn die aufgefüllten Werte danach treffen (Schritt 3).
3. **Treffer:** Die Werte werden mit den Schlüsseln jedes Grenzsatzes des Landes verglichen, je Ebene und Stand. Es
   gewinnt das Paar aus Ebene und Stand mit den meisten Treffern.
   - **Bestanden** heißt: mindestens 90 % der Zeilen dieser Ebene treffen, und kein Schlüssel kommt zweimal vor (je
     Zeitpunkt).
4. **Gemischte Ebenen:** GENESIS-Tabellen führen oft Summenzeilen (Land, Kreis) zwischen den Gemeinden. Die
   Schlüssellänge trennt sie. Gezeigt wird die feinste Ebene mit mindestens 10 Gebieten; die übrigen Zeilen zählt der
   Block (`rows_other_level`).
5. **Ohne Schlüssel:** Namen nach §3.3 (F4), sonst Notiz `no_region_key`.

Das Land kommt aus `country` der Quelle (`backend/catalog/sources/*.yaml`) und aus den Regionen des Eintrags
(`earthx:regions`). Ein Eintrag aus GovData wird nur mit deutschen Grenzen verglichen.

### 3.3 Namen als Rückfall (F4)

Namen sind mehrdeutig: In Deutschland gibt es viele gleichnamige Gemeinden. Die Schreibweise schwankt
(„St.“/„Sankt“, Zusätze wie „, Stadt“ oder „(Oberpf)“) und ändert sich bei Fusionen. Vorschlag:

- nur ohne Schlüsselspalte;
- Vergleich nach Normalform (klein, ohne Akzente, `ß` → `ss`, Satzzeichen zu Leerzeichen, Zusätze wie „Stadt“,
  „Markt“, „Gemeinde“ am Ende weg), **genau**, nie unscharf;
- nur innerhalb von Land und Ebene, und nur wenn die Tabelle das Land eindeutig nennt bzw. die Quelle es festlegt;
- bestanden nur bei mindestens 95 % eindeutiger Treffer und ohne einen Namen, der im Grenzsatz zweimal vorkommt; sonst
  `names_ambiguous`.

Für Kantone und Länder ist das unkritisch (26 bzw. 16 eindeutige Namen). Für Gemeinden in Deutschland fällt es fast
immer durch; das ist gewollt.

### 3.4 Gebietsstand und Gemeindefusionen (F3)

- **Problem:** Eine Tabelle gilt für die Grenzen ihres Gebietsstands. Seit 2011 verschwanden in Deutschland über 500
  Gemeinden durch Fusionen [S]; in der Schweiz gibt es jedes Jahr Fusionen (historisiertes Gemeindeverzeichnis seit
  1960 [S]). Ein Schlüssel einer aufgelösten Gemeinde trifft im aktuellen Stand nicht; ein alter Wert auf neuen
  Grenzen wäre falsch.
- **Vorschlag:**
  1. Die Plattform hält **mehrere Stände** je Land und Ebene: in DE zum 31.12. (Stichtag der Bundesstatistik [S]), in
     CH zum 1.1. Ein „Gebietsstand 01.01.JJJJ“ bzw. „GS ab 01.01.JJ“ entspricht in DE dem VG250 zum 31.12. des Vorjahrs
     [A]. **Welche Jahre, folgt aus `ebenen.csv`, nicht pauschal ab 2018** (F3, Otto 16.12.2026; Zahlen in §2.5):
     - **DE, aktueller Stand** (jüngstes VG250): für Tabellen ohne Stand im Titel, die große Mehrheit (971 Gemeinden
       und Kreise der Statistikämter ohne Jahr, 246 mit 2020+).
     - **DE, Stände mit mindestens 20 Tabellen:** 2008 (329, fast alle Kreise, Statistik Sachsen; Kreisgebietsreform
       Sachsen 2008 [A]), 2023 (124), 2019 (32), 2024 (23), 1998 (20, Kreise).
     - **Bedingung:** Ein Stand kommt nur in `boundaries.yaml`, wenn das BKG die Grenzen dafür anbietet. A21a PR 1
       prüft das für 2008 und 1998 an der Dokumentation des BKG (VG250 früherer Stichtage, VG-Hist; §14). Fehlt ein
       Stand, bleiben seine Tabellen ohne Karte, außer ein vorhandener Stand trifft zu 90 % (§3.2).
     - **Jahre unter 20 Tabellen** (zusammen rund 140) bekommen keinen eigenen Stand. Die 47 Einträge mit „2031“
       ordnet ein Nachlauf zu (§2.6); erreicht ein Jahr dann 20, kommt es dazu.
     - **CH:** Kein Titel nennt einen Stand. Zuerst nur der aktuelle Stand von swissBOUNDARIES3D. Ältere Stände kommen
       dazu, wenn der Bericht von `a21-probe` für ein Jahr mindestens 20 Tabellen mit `keys_unmatched` zeigt, die ein
       älterer Stand träfe.
  2. Je Tabelle wird der Stand mit den meisten Treffern gewählt (§3.2 Schritt 3). Bei Gleichstand gilt der Stand, den
     Titel oder Kopf nennen („Gebietsstand 31.12.2022“, „GS ab 01.01.23“). Danach gilt der jüngste Stand, der nicht
     nach dem jüngsten Zeitpunkt der Daten liegt.
  3. **Nie umgerechnet:** Werte werden nicht auf einen anderen Stand übertragen (kein Umsteigeschlüssel). Eine
     Umrechnung verändert amtliche Zahlen. Für Raten und Mittelwerte bräuchte sie Gewichte, die die Tabelle nicht
     hat [A]. Der Block nennt den Stand, die Legende zeigt ihn („Boundaries 31.12.2022“).
  4. Eine Zeitreihe über mehrere Stände wird nur mit Schlüsseln gezeigt, die im gewählten Stand gelten. Zeilen
     anderer Schlüssel zählt der Block (`keys_unmatched`). Über 10 % ohne Treffer heißt keine Karte, Notiz
     `keys_unmatched`.

### 3.5 Ein Eintrag je Gebiet (A21e, F8)

Bayern und das Statistikamt Nord veröffentlichen ein Thema als je einen Eintrag je Gemeinde (§1.3). Eine Karte daraus
müsste viele Einträge zu einer Serie zusammenführen: gleicher Herausgeber, gleiche Titelvorlage, gleiche Spalten. Der
Gebietsschlüssel käme dann aus dem Titel oder der Adresse, nicht aus der Tabelle.

Das ist eine andere Aufgabe:
- Gruppierung über Einträge;
- je Gemeinde eine Datei, also tausende Downloads für eine Karte;
- eine Freigabe für eine Serie statt für einen Eintrag.

Vorschlag: zählen (`one_region` in §2), nicht bauen; eigener Plan, wenn die Zahl es trägt.

---

## 4. Grenzen

### 4.1 Quellen

| Land | Quelle | Ebenen | Stand | Lizenz (Einstufung: Otto) | Bemerkung |
|---|---|---|---|---|---|
| DE | **BKG VG250** (Ebenen; Variante mit Einwohnerzahlen VG250-EW) | LAN, RBZ, KRS, VWG, GEM | jährlich 31.12. | **dl-de/by-2.0, in `terms.yaml` K2** (Otto, 16.12.2026); Vermerk „© GeoBasis-DE / BKG (<Jahr>) dl-de/by-2-0“ laut Nutzungsbedingungen des BKG vom 19.08.2025 | gewählt (F2 = 1). Maßstab 1:250 000 reicht bis etwa z11 [A]; VG5000 nur für Übersichten, nicht nötig, weil wir selbst generalisieren |
| CH | **swissBOUNDARIES3D** (swisstopo) | Kantone, Bezirke, Gemeinden | jährlich, Stand 1.1. | von Otto eingestuft am 19.11.2026: freie Nutzung mit Quellenangabe, „© swisstopo“ (`municipalities.json`) | gewählt (F2 = 1); dieselbe Einstufung wie heute, nur weitere Ebenen und Stände |
| CH | BFS GEOSTAT generalisierte Grenzen | Kantone, Bezirke, Gemeinden, weitere | jährlich, 1.1. | auf opendata.swiss teils `OPEN-BY-ASK` [S] | Alternative; schon generalisiert, aber Lizenz enger |
| AT | Statistik Austria, Open-Data-Portal | Länder, Bezirke, Gemeinden | jährlich | CC BY 4.0, nur indirekt belegt [S] | erst mit einer österreichischen Statistik-Quelle im Harvest (A21f) |
| EU | Eurostat GISCO (NUTS, LAU) | NUTS 0–3, LAU | NUTS-Fassungen | Download „non-commercial“, kommerziell über EuroGeographics [S] | nicht vorgesehen: kollidiert mit `paid_offer` (M6) und K4-Logik |
| alle | Natural Earth (heute `regions.json`) | Staaten, Länder | 5.1.2 | gemeinfrei | zu grob, keine Kreise; bleibt für Regionen und Suche |

- **Lizenz-Einstufung ist Ottos Sache** (`CLAUDE.md`). VG250 hat Otto am 16.12.2026 eingestuft: dl-de/by-2.0, wie in
  `terms.yaml` K2. Jede weitere Grenzquelle (AT, BFS) stuft Otto vor ihrem Satz in `boundaries.yaml` ein.
- **Attribution:** Die Karte zeigt zwei Vermerke, den der Tabelle (wie jeder Block) und den der Grenzen. Für VG250
  „© GeoBasis-DE / BKG (<Jahr>) dl-de/by-2-0“ mit dem Jahr des Stands, für die Schweiz „© swisstopo“.
  `boundaries.yaml` hält den Vermerk je Satz.

### 4.2 Wie die Grenzen ins System kommen (F2)

| | Option | Bewertung |
|---|---|---|
| G-a | **Grenzsätze als Entscheidung in Git, Datei über `gateway`:** `backend/catalog/boundaries.yaml` nennt je Satz Land, Ebene, Stand, Adresse der Quelldatei, SHA-256, Lizenz, Feld für Schlüssel und Namen. Ein Import-Job im Worker lädt die Datei über `gateway`, prüft den Hash, generalisiert und schreibt PMTiles und einen Schlüsselindex | eine Wahrheit in Git (wie `adr/0033` §4); reproduzierbar; keine großen Dateien im Repo; Hosts in `hosts.yaml` |
| G-b | wie heute bei `municipalities.json`: Otto lädt die Datei, ein Skript reduziert sie, das Ergebnis liegt in Git | bewährt; aber DE-Gemeinden mit mehreren Ständen sind zig MB je Stand im öffentlichen Repo [A] |
| G-c | Import in PostGIS, Kacheln live mit `ST_AsMVT` | ein großer Bestand in der Plattform-Datenbank; `adr/0039` V-c wurde aus diesem Grund verworfen |

**Empfehlung G-a.** Ablage im Objektspeicher unter `reference/boundaries/<satz>/<stand>/`:
- `tiles.pmtiles` (Polygone mit `key` und `name`);
- `keys.json` (Schlüssel, Name, Fläche in km², Rahmen, Mittelpunkt für die Beschriftung).

Ohne Frist, weil die Plattform sie selbst braucht und sie sich nicht ändern. Neue Stände kommen mit einer Zeile in
`boundaries.yaml`. Größe [A]: rund 10–30 MB je Stand für DE-Gemeinden als PMTiles bis z11, also unter 1 GB für die
Stände nach §3.4 (anfangs bis zu sechs für DE). Getrennt vom Deckel `EARTHX_DISPLAY_STORE_CAP_GB`.

Die Schlüssel und Namen jedes Satzes liegen zusätzlich in Postgres (`earthx_boundary_key`: Satz, Stand, Schlüssel,
Name, Fläche). So kann die Probe im Prüfschritt ohne Objektspeicher abgleichen, und der Index der Suche kann einen
Block auf die Fläche seiner Gebiete setzen (wie A12e). Geometrien liegen nicht in Postgres.

### 4.3 Generalisierung

- **Ziel:** gemeinsame Grenzen bleiben gemeinsam, ohne Lücken und Überlappungen; bei z5 bis z11 noch lesbar; klein.
- **Vorschlag [A]:**
  1. `ogr2ogr` liest die Quelle (Shapefile/GeoPackage) und schreibt FlatGeobuf in EPSG:4326.
  2. Die Fläche je Gebiet wird **vor** der Vereinfachung in einer flächentreuen Projektion gerechnet (EPSG:3035,
     ETRS89-LAEA). Sie dient der Dichte (§6.3).
  3. `tippecanoe` mit `--detect-shared-borders` (vereinfacht gemeinsame Grenzen gleich [S]), z0 bis z11, nur die
     Eigenschaften `key` und `name`. Die Größe der Kacheln misst der Probelauf von A21a; ob Grenzen von
     `tippecanoe` gekürzt werden, zeigt die Prüfung der Flächen.
- **Alternative:** `ST_CoverageSimplify` in PostGIS (vereinfacht die Kanten einer Abdeckung gleich, bleibt gültig
  [S]). Es lief in dieser Sitzung an einer synthetischen Abdeckung aus zwei Polygonen mit gezackter gemeinsamer Kante
  [M]: Ergebnis ohne ungültige Kanten (`ST_CoverageInvalidEdges` leer), keine Überlappung. Die Datenbank würde dafür
  aber zum Rechenort für fremde Geometrien; der Worker hat `tippecanoe` schon. Daher nur Rückfall, wenn der Spike
  Lücken zeigt.
- **Prüfung je Satz:** Zahl der Gebiete wie in der Quelle; jede Kachel dekodierbar; Summe der Flächen innerhalb von
  1 % der Landesfläche [A].

### 4.4 Verhältnis zu `earthx_region` und `earthx_municipality`

Beide bleiben, wie sie sind. Sie dienen Regionen, Ortstexten und Suchflächen (A12e), nicht der Karte. Eine spätere
Vereinheitlichung (Gemeinden der Suche aus den neuen Sätzen) ist möglich, aber nicht Teil von A21.

---

## 5. Tabelle lesen

### 5.1 Formate (F7)

| Format | Leser | Bemerkung |
|---|---|---|
| CSV/TSV | Standardbibliothek `csv`; GENESIS-CSV ausdrücklich nach §5.6 | Kodierung: UTF-8 (mit BOM), sonst cp1252, sonst Abbruch `encoding`; Trenner `;`, `,`, Tab per `csv.Sniffer` über die ersten 64 KB; Dezimalkomma und Tausenderpunkt bzw. Hochkomma (CH) je Spalte erkannt; Kopfzeilen über mehrere Zeilen (GENESIS) |
| XLSX | gebaut mit `zipfile` und `defusedxml` ohne neue Abhängigkeit statt `openpyxl` (§16.7) | erstes Blatt mit Schlüsselspalte; Formeln bleiben Text, ihr gespeicherter Wert wird nicht gelesen (Auftrag, F27); verbundene Zellen im Kopf aufgelöst; ZIP-Grenzen wie A4, entpackte Bytes beim Lesen gezählt (§16.7) |
| PX | eigener Leser, rund 200 Zeilen [A] | Schlüsselwörter `STUB`, `HEADING`, `VALUES`, `CODES`, `UNITS`, `DATA`, `CODEPAGE`, `LANGUAGE`; `pyaxis` nicht, weil es `requests` mitbringt (Netz außerhalb von `gateway`) |
| JSON-stat 2.0 | eigener Leser | nur Datensätze mit Dimension `geo`/Gebiet; anderes JSON: Notiz `json_shape` |
| XLS, ODS | ruhen (F7 = 1) | mit Ebene: govdata XLS 280, opendata-swiss XLS 200 (§2.5); Bayern führt dieselben Tabellen auch als CSV |
| SDMX | ruht | Fall für eigene Schnittstellen der Ämter |

### 5.2 Spalte und Zeitpunkt

- **Form der Tabelle:**
  - **breit:** ein Gebiet je Zeile, Merkmale oder Jahre als Spalten;
  - **lang:** Gebiet, Zeit, Merkmal, Wert als Spalten, wie GENESIS-„Flat-File-CSV“ und PX nach dem Auspacken [S].
  - Der Leser bringt beide auf dieselbe Form: Gebiet × Merkmal × Zeitpunkt → Wert, Zeichen.
- **Merkmal:** jede Spalte bzw. Ausprägung mit mindestens 50 % Zahlen (nach §5.4). Nicht dazu zählen Schlüssel, Name
  und Zeit.
- **Zeitpunkt:** aus einer Zeitspalte (`Jahr`, `Zeit`, `Stichtag`, `Datum`, `Monat`) bzw. aus Jahreszahlen in Spalten
  oder Ausprägungen.
- **Vorgabe auf der Karte:** das erste Merkmal und der jüngste Zeitpunkt. In der Ebene sind Merkmal („Variable“) und
  Zeitpunkt („Period“) wählbar.
- **Grenzen der Wertedatei:** höchstens 30 Merkmale × 50 Zeitpunkte. Darüber gelten die ersten 30 Merkmale und die
  jüngsten 50 Zeitpunkte, Feld `truncated` im Block. Merkmale mit weniger als 10 Gebieten mit Wert entfallen.

### 5.3 Einheiten

- Aus dem Kopf: Klammern und Zusätze wie „in EUR“, „in 1 000“, „Anzahl“, „%“, „je km²“, „je 1 000 Einwohner“. Aus PX:
  `UNITS`. Aus GENESIS-Flat-File: die Spalte der Einheit [S].
- Der Text bleibt im Wortlaut der Quelle. Die Einheit wird nicht umgerechnet; „in 1 000“ bleibt ein Faktor in der
  Einheit.
- **Art des Werts** (für §6.3): `rate`, wenn die Einheit oder der Kopf %, „je“, „pro“, „per“, „Anteil“, „Quote“,
  „Durchschnitt“, „Mittel“, „Median“, „Dichte“, „Index“ nennt. `count`, wenn „Anzahl“, „Personen“, „Einwohner“,
  „Betriebe“, „EUR“, „t“, „ha“ ohne „je“ dasteht. Sonst `unknown`, und `unknown` wird wie `rate` gezeigt (keine
  Umrechnung).

### 5.4 Fehlende Werte und Zeichen für Geheimhaltung

Zeichen werden **vor** dem Zahlenlesen erkannt und nie als 0 oder als Zahl gelesen. Eine Zelle hat dann keinen Wert und
einen Zustand.

| Zeichen [S, Destatis; BFS je Tabelle prüfen] | Bedeutung | Zustand | Karte |
|---|---|---|---|
| `.` | Zahlenwert unbekannt oder geheim zu halten | `confidential` | „Confidential“ |
| `x`, `X` | Tabellenfach gesperrt, weil Aussage nicht sinnvoll | `not_applicable` | „No data“ |
| `…`, `...` | Angabe fällt später an | `missing` | „No data“ |
| `/` | keine Angabe, Zahlenwert nicht sicher genug | `unreliable` | „No data“ |
| `–`, `-` (allein) | nichts vorhanden | `zero` → Wert 0 | Farbe der Klasse von 0 |
| leer, `NA`, `n.a.`, `k.A.` | keine Angabe | `missing` | „No data“ |
| `( )` um eine Zahl | Aussagewert eingeschränkt | Wert mit Kennzeichen `limited` | Farbe, im Klick „limited reliability“ |
| `p`, `r`, `s`, `e` an einer Zahl | vorläufig, berichtigt, geschätzt | Wert mit Kennzeichen | Farbe, im Klick der Hinweis |
| `*` (BA-Statistik) | Geheimhaltung | `confidential` | „Confidential“ |

- **`–` als 0 nur in deutschen Tabellen**, deren Herausgeber die Zeichenerklärung nach Destatis nutzt. Anderswo
  (CH, unbekannte Herkunft) ist `-` `missing` [A]. Der Bau prüft die Zeichen des BFS an einer Tabelle des
  Prüflaufs.
- **Zählung je Tabelle** im Block: Zellen je Zustand. Eine Karte, deren gewählte Spalte zu über 50 % ohne Wert ist,
  bekommt keine Vorgabe auf diese Spalte.

### 5.5 Grenzen je Datei (Vorschlag [A])

| Größe | Grenze | darüber |
|---|---|---|
| Datei | 50 MB (XLSX entpackt 200 MB) | Notiz `too_large` |
| Zeilen | 1 Mio. | `too_large` |
| Spalten | 500 | `too_large` |
| Zeit im Kern | 5 min, Speicher 2 GB | `timeout`, `memory_limit` wie A4 |
| Wertedatei | 5 MB gzip | Merkmale kürzen (§5.2) |

Statistik-Tabellen sind klein; die Grenzen sind Schutz vor fremden Dateien, nicht vor großen Daten.

### 5.6 GENESIS-CSV (Wunsch Otto 16.12.2026)

- **Warum ausdrücklich:** Die größte Form im Bestand (§2.5). CSV aus GENESIS-Oberflächen haben Bayern (11 952
  Einträge), Destatis (3 120), IT.NRW mit der Landesdatenbank (2 488), Sachsen (1 927) und die Regionaldatenbank (751),
  zusammen rund 20 000. Bayern führt dieselben Tabellen auch als XLS; gelesen wird die CSV (F11).
- **Zwei Ausgaben** [S, GENESIS-Dokumentation; Aufbau im Einzelnen A]:
  - **Tabellenausgabe** („CSV“): Vorspann aus mehreren Zeilen (Kennung der Tabelle, Titel, Merkmal, Gebiet), Kopf über
    mehrere Zeilen (Merkmal, Ausprägung, Einheit, Zeitpunkt), Datenzeilen mit Schlüssel und Name, am Ende Fußzeilen
    (Trennlinie aus Unterstrichen, „Stand:“, Quellenvermerk, Zeichenerklärung).
  - **Flat-File** („ffcsv“): lange Form, eine Zeile je Wert mit Spalten für Zeit, Gebiet (Code und Name), Merkmal, Wert
    und Einheit (§5.2).
- **Lesen in A21b PR 1:**
  1. **Kodierung:** UTF-8 mit oder ohne BOM, sonst cp1252 (ältere Ausgaben ISO-8859-1), sonst Abbruch `encoding`.
  2. **Trenner:** Semikolon, wenn die Datenzeilen ihn tragen; Dezimalkomma, Tausenderpunkt.
  3. **Vorspann und Kopf:** alle Zeilen vor der ersten Zeile, deren Gebietsspalte einen Schlüssel nach §3.1 trägt.
     Mehrzeilige Köpfe werden spaltenweise verbunden („Insgesamt / Anzahl“). Jahre oder Stichtage im Kopf werden
     Zeitpunkte.
  4. **Fuß:** abgeschnitten ab der Trennlinie `___` oder der ersten Zeile mit „Stand:“, „©“ oder
     „Zeichenerklärung“. Die Zeichenerklärung der Datei wird nicht ausgewertet; es gilt die Tabelle aus §5.4.
  5. **Zeichen für Geheimhaltung und fehlende Werte:** `.`, `x`, `-`, `...`, `/`, `( )` nach §5.4, auch mit
     Leerzeichen davor oder danach, vor dem Zahlenlesen.
  6. **Gebietsspalte:** Schlüssel und Name stehen getrennt oder in einer Zelle („09162 München, Landeshauptstadt“);
     eine führende Ziffernfolge wird abgetrennt [A].
  7. **Summenzeilen** (Deutschland, Land, Regierungsbezirk) zwischen den Gemeinden trennt §3.2 Schritt 4.
  8. **Gebietsstand** aus Titel oder Vorspann („Gebietsstand …“, „GS ab …“, wie der korrigierte Ausdruck in §2.6)
     dient bei Gleichstand der Treffer (§3.4).
- **Je Host:** Die fünf Hosts nutzen dieselbe Software; Unterschiede in Vorspann, Fuß und Kodierung sind zu erwarten
  [A]. A21b PR 1 hat je Host eine synthetische Fixture im Aufbau der Dokumentation (keine echte Datei, `adr/0002`). Der
  Probelauf `a21-probe` (A21c PR 2) liest bei Otto mindestens eine echte Datei je Host und meldet die Notizen des
  Lesers; Abweichungen behebt A21c PR 2.
- **Abruf:** nur die verlinkte Adresse (§8.2, §8.8), keine GENESIS-API.

---

## 6. Darstellung

### 6.1 Klassen (F6)

| | Methode | wann gut | wann schlecht |
|---|---|---|---|
| **K-a** | **Quantile, 5 Klassen (Vorgabe)** | jede Klasse gefüllt; robust bei schiefen Verteilungen; Rang leicht lesbar | Grenzen können nah beieinander liegen; gleiche Werte über Klassengrenzen |
| K-b | natürliche Brüche (Fisher-Jenks, exakt), 5 Klassen | Daten mit Haufen | schlecht zwischen Karten vergleichbar [S]; Rechenzeit wächst mit n² × k, bei 11 000 Gemeinden im Kern noch tragbar [A] |
| K-c | gleiche Abstände, 5 Klassen | Anteile 0–100 %; Werte gleich verteilt | Ausreißer drängen fast alles in eine Klasse [S] |
| K-d | stetig ohne Klassen | ehrlichste Abbildung [S] | schwer abzulesen; Legende als Balken |

- **Empfehlung:** K-a als Vorgabe, umschaltbar in der Ebene auf K-b und K-c („Classes: Quantiles / Natural breaks /
  Equal interval“). Der Kern rechnet alle drei und schreibt die Grenzen in die Wertedatei. Der Browser rechnet
  nichts.
- **Zeitpunkte vergleichbar:** Die Grenzen gelten je Merkmal über alle Zeitpunkte zusammen. Ein Wechsel der Zeit
  ändert dann nur die Färbung, nicht die Legende.
- **Wenige Werte:** Unter 10 Gebieten mit Wert gibt es keine Karte. Bei weniger verschiedenen Werten als Klassen gibt
  es je Wert eine Klasse.
- **Rundung der Grenzen:** auf zwei signifikante Stellen über der Spannweite, nur für die Anzeige; die Zuordnung nutzt
  die genauen Werte. Die gemeinsame Formatierfunktion aus dem Backlog gilt auch hier.

### 6.2 Farben

- **Sequentiell:** aus `viridis`, der Vorgabe der Plattform (`DEFAULT_LOOK` in `catalog/registry.py`), in 5 Stufen
  abgetastet. Die Farbe kommt aus `GET /colormaps`, keine neue Palette.
- **Divergierend:** wenn das Merkmal negative und positive Werte hat (z. B. Veränderung in %). Dann `rdbu` mit der
  Mitte bei 0, Klassen symmetrisch um 0.
- **„No data“:** Token für gedämpfte Flächen aus `tokens.css` (hell und dunkel). **„Confidential“:** dieselbe Fläche
  mit Schraffur (MapLibre `fill-pattern`, ein kleines Muster aus Tokens) (F10).
- Niemand wählt Farben je Datensatz (`adr/0039` §5.5). Die Farben der Daten sind Ausnahmen nach Leitfaden §7, mit Grund
  in `uiRules.test.ts`. Die Kontur der Gebiete ist eine dünne Linie in einem Token aus `tokens.css` (neu, im Bau festzulegen).

### 6.3 Absolute Werte oder Dichte (F5)

- **Problem [S]:** Eine Choroplethenkarte absoluter Zahlen (Einwohner, Betriebe) zeigt vor allem die Größe der
  Gebiete. Lehrbuch und Praxis färben Raten und Dichten; absolute Zahlen gehören in Symbole wie Kreise.
- **Optionen:**
  1. **Dichte als Vorgabe für `count`:** Wert je km² aus der Fläche des Grenzsatzes (§4.3), Einheit „<Einheit> per
     km²“. Ein Schalter in der Ebene zeigt „Absolute“. `rate` und `unknown` unverändert **(Empfehlung)**.
  2. Proportionale Kreise für `count`, Füllung für `rate`. Kartografisch am saubersten, aber ein zweiter Symboltyp mit
     eigener Legende und eigenem Klick, mehr Bau.
  3. Immer der Wert der Tabelle, ohne Umrechnung.
- **Lizenz:** Die Dichte wird nur für die Anzeige gerechnet und nie als Datei abgegeben; bei K3 und K4 gibt es ohnehin
  keinen Export (§7) [A, kein Rechtsrat].

### 6.4 Legende

`LegendBody` als Klassenliste, wie bei Klassenbändern (M5-62), in der Box „Legend“ und im Layer-Manager:

- Kopfzeile: Merkmal, Einheit, Zeitpunkt; darunter Methode und Stand der Grenzen in `--muted` („Quantiles ·
  Boundaries 31.12.2022“);
- je Klasse Farbfeld (`.class-swatch`) und Bereich („12 – 45“), bei divergierend um 0 mit Vorzeichen;
- je eine Zeile „No data“ und „Confidential“, nur wenn es solche Gebiete im gewählten Zeitpunkt gibt;
- keine Erklärtexte. Die Legende scrollt nie; Regeln aus Leitfaden §9.

### 6.5 Klick

Ein Klick auf ein Gebiet zeigt in der Seitenleiste die Tafel „Attributes“ (`FeatureAttributes`, wie A4 und A13b):

| Zeile | Inhalt |
|---|---|
| Name | amtlicher Name aus dem Grenzsatz |
| Key | normalisierter Schlüssel |
| Value | Wert mit Einheit im Format der Plattform; bei Dichte zusätzlich die absolute Zahl in einer zweiten Zeile |
| Period | Zeitpunkt |
| Status | nur wenn gesetzt: „Confidential“, „No data“, „provisional“, „revised“, „estimated“, „limited reliability“ |

Die Werte kommen aus der Wertedatei im Browser, nicht aus einer neuen Anfrage.

### 6.6 Ebene und Bedienung

- **Quelle:** MapLibre-Vektorquelle der Grenzen `…/boundaries/<satz>/<stand>/{z}/{x}/{y}.mvt` mit `promoteId: 'key'`.
  Die Wertedatei kommt aus `…/listed/{id}/table`, die Klasse je Schlüssel per `setFeatureState`. Die Füllung
  ist ein Ausdruck über `feature-state` mit Rückfall „No data“ [S].
- **Mehrere Ebenen derselben Grenzen** teilen sich die Kacheln (Browser-Cache) und haben je eine eigene Quelle, damit
  `feature-state` getrennt bleibt [A].
- **Layer-Manager:** wie „Vector“: Auge, Name, Deckkraft, ▲ ▼, „Zoom to layer“, Entfernen. Dazu in der Seitenleiste der
  Ebene die Felder „Variable“, „Period“ (Zeitleiste der Plattform, wenn mehr als ein Zeitpunkt), „Classes“ und der
  Schalter „Per km²“ / „Absolute“ (nur bei `count`). Übernehmen nach Leitfaden §6.
- **Texte nur Englisch;** Merkmalsnamen und Einheiten bleiben im Wortlaut der Quelle (meist Deutsch oder
  Französisch), wie die Attribute bei A4.

---

## 7. Lizenz [P, `catalog/display.py`; A, kein Rechtsrat]

| Klasse | Karte | Klick | Export der Werte |
|---|---|---|---|
| K1, K2 | ja | ja | später (F12) |
| K3 | ja | ja | nein |
| K4 | ja, bis `paid_offer` | ja | nein |
| K5 | **nein**: die Karte ist ein eigenes Bild aus Grenzen und Klassen, keine unveränderte Darstellung der Quelle | — | — |
| K6, K7 | nein | — | — |

- Die Grenzen tragen ihre eigene Lizenz (§4.1). Ein Block ist nur zulässig, wenn auch die Lizenz des Grenzsatzes die
  Anzeige erlaubt (K1/K2 nach Ottos Einstufung).
- Eine zusammengesetzte Lizenz trägt die Einschränkungen aller Teile (`adr/0039` §10.1, F1 = 1).

---

## 8. Ablauf im Harvest (analog A4/A14)

```mermaid
flowchart LR
  Q[Warteschlange table-file<br/>published und not_geodata] --> P[Probe über gateway:<br/>HEAD, Größe, Typ, ETag]
  P -->|Abbruchregel| N[Notiz]
  P -->|Fassung neu| R[Auftrag earthx_display_import]
  R --> W[Worker-Kind: Download über gateway,<br/>lesen, Schlüssel, Klassen, values.json]
  W --> U[Hülle: Upload display/, Block display_review]
  U --> S[nächster Lauf: Prüfung, Freigabe nach Regeln,<br/>Eintrag sichtbar]
  S --> V[Route /listed/id/table<br/>und Grenzkacheln]
```

### 8.1 Profil `table-file`

- Neues Anzeige-Profil unter `backend/catalog/profiles/display/`: `way: display`, `kind: table`, erkennt die Formate
  aus §2.1 ohne XLS/ODS/SDMX (nach F7), `per_run` 200, `cost` 1.
- **Warteschlange:** Gelesen werden `published` und, nach F1, auch `not_geodata`, wenn der Herausgeber als Statistikamt
  gilt (Liste `statistics_publishers` in `display_rules.yaml`, aus `herausgeber.csv`) und der Titel eine Ebene nennt.
  - Die Liste nennt die Ämter einzeln (§2.5): Statistikamt Nord, Bayerisches Landesamt für Statistik, Statistisches
    Bundesamt, IT.NRW, Statistisches Landesamt Sachsen, Hessisches Statistisches Landesamt, BFS, Amt für Statistik
    Liechtenstein, Amt für Statistik und Daten Zürich und Freiburg. Nicht „Deutsche Bibliotheksstatistik“.
  - Erster Umfang: 4 471 verborgene Einträge mit Ebene (§2.5).
  - **PX und JSON-stat** der Ämter kommen auch ohne Ebene im Titel in die Warteschlange, weil die Ebene im Würfel steht
    (1 005 PX-Einträge, fast alle `none`) [A]. Otto prüft das im PR von A21c.
  `in_review` und `needs_rule` warten wie bei allen Wegen.
- **Ein Eintrag, eine Tabelle (F11):** Von mehreren Tabellen-Ressourcen nimmt die Probe eine, in der Reihenfolge CSV,
  XLSX, PX, JSON-stat, bei gleichem Format die erste. Fällt sie durch, folgt die nächste, höchstens drei je Eintrag
  und Lauf.

### 8.2 Probe (`discovery`)

- `HEAD` über `gateway` (bzw. `GET` mit Range der ersten 64 KB, wo `HEAD` keine Größe gibt): Größe, Medientyp,
  ETag/`Last-Modified`. Eine HTML-Antwort heißt `not_a_table` (Scheinlink, wie A14 §5.2).
- **GENESIS-Oberflächen** (`form = genesis`): Die Adresse erzeugt die Tabelle erst beim Abruf. Eine Fassung gibt es
  ohne Download nicht. Die Probe lädt deshalb gleich die Datei (gedeckelt nach §5.5); die Fassung ist der Hash des
  Inhalts. Takt je Host wie bei allen, `robots.txt` gilt.
- **Fassung** wie `adr/0039` §5.2. Gleiche Fassung mit sichtbarem Block heißt kein Auftrag.

### 8.3 Import im Worker

- Auftrag in `earthx_display_import` (Migration 044, schon da), Profil `table-file`; Hülle wie A4/A14 (eigener
  Faden, kein Slot eines Nutzers).
- **Kern** `processing/table_import.py` im Kind, ohne Datenbank und Objektspeicher (B9). Die Schlüssel der Grenzsätze
  bekommt er als Datei im Arbeitsverzeichnis von der Hülle (aus `earthx_boundary_key`):
  1. Lesen nach §5.1;
  2. Schlüssel und Stand nach §3;
  3. Zeichen nach §5.4;
  4. Art des Werts nach §5.3;
  5. Klassen nach §6.1, je Merkmal drei Methoden;
  6. Dichte nach §6.3.
- **Ausgabe:**
  - `values.json` (gzip): Satz, Stand, Merkmale mit Einheit und Art, Zeitpunkte, je Schlüssel Wert, Zustand und
    Kennzeichen, Grenzen und Farben je Methode;
  - `result.json`: Zahlen, Treffer, Zustände, Notizen.
- **Upload** nach `display/{id}/{fassung}/values.json`. Block `kind = 'table'`, `format` = Format der Quelle (Marke),
  `legend = 'style'`, `bounds` = Rahmen der getroffenen Gebiete.

### 8.4 Prüfung eines Tabellen-Blocks

| Prüfung | Regel |
|---|---|
| Schlüssel | mindestens 90 % Treffer, keine Doppelten, mindestens 10 Gebiete mit Wert (§3.2) |
| Werte | gewähltes Merkmal mit mindestens 50 % Gebieten mit Wert; nicht alle Werte gleich |
| Lage | Rahmen der Gebiete im Land der Quelle; Überschneidung mit `earthx:regions` des Eintrags, falls gesetzt |
| Grenzen | Grenzsatz und Stand vorhanden, Lizenz des Satzes erlaubt Anzeige (§7) |
| Stichprobe | 3 Gebiete zufällig: Wert in `values.json` gleich dem Wert der Zeile in der Datei (Kern, an Werten) |

Wie bei A4 F3 und A14 F4 prüft der Kern an Werten. `discovery` braucht keinen Objektspeicher.

### 8.5 Freigabe und R-G (F1)

- **Freigabe nach festen Regeln** wie seit M5-67 (`approval_rules.yaml`, `display_rules.yaml`), mit Schutz je Host
  und Profil. Die Lizenzregel des Paars (Herausgeber, Lizenz) muss wie immer gelten. A21 lockert keine Lizenzregel.
- **Neu (nach F1 = 1):** Ein bestandener Tabellen-Block ist ein **Geo-Signal**. Ein Eintrag in `not_geodata` mit einem
  solchen Block kommt im nächsten Lauf als `ok` in den Stapel. Dazu gehören die Linkprüfung, das Warnzeichen
  „Statistik-Begriff im Titel“ (für Einträge mit Block aufgehoben) und die Freigabe.
  - Ohne Block bleibt er verborgen.
  - R-G selbst ändert sich nicht. `geodata.yaml` bekommt eine Zeile `geo_display_kinds: [table]`; die Änderung prüft
    Otto über `-Classify` wie jede Änderung der Regel.
- **Daten vor Bild:** Hat ein Eintrag einen Tabellen-Block und ein WMS, zeigt er die Tabelle (`adr/0039` §3; ersetzt
  für Tabellen A4b F2, passend zu A20).

### 8.6 Speicher und Frist

- `values.json` liegt unter `display/` mit Frist 30 Tagen und Verlängerung nach Nachprüfung (`adr/0039` §5.2,
  Regel `display-31d`). Größe [A]: 50–500 KB je Eintrag, bei 10 000 Einträgen unter 5 GB. Sie zählt in den Deckel
  `EARTHX_DISPLAY_STORE_CAP_GB`.
- Grenzsätze unter `reference/boundaries/` ohne Frist (§4.2).

### 8.7 Nachprüfung

`recheck_days` 30 wie bei allen Blöcken:
- `HEAD`; bei GENESIS-Oberflächen erneuter Abruf, weil es keine Fassung ohne Inhalt gibt;
- gleiche Fassung: nur `checked_at` neu;
- neue Fassung: neuer Import;
- Quelle weg: Block `display_hidden` (`check_failed`).

Ein neuer Gebietsstand in `boundaries.yaml` macht alle Blöcke dieses Landes fällig. Ein neuer Stand kann besser
treffen; die Wertedatei bleibt bis dahin gültig.

### 8.8 Last [A]

- Je Eintrag 1 `HEAD` und 1 Download, GENESIS 1 Download; `per_run` 200; Budget je Host und Takt aus A3 F10 und QS-1b
  (Takt je Adresse).
- **Limits der Anbieter werden nie umgangen:** `robots.txt`, `Crawl-delay`, `429` mit `Retry-After`. Keine
  Parallelität je Host, keine zweite Adresse, keine Umgehung über eine andere Schnittstelle als die verlinkte.
- **GENESIS-Online-API von Destatis** wird nicht angebunden, nur verlinkte Dateien. Ob die API eine Registrierung
  verlangt, ist laut §1.4 unklar. Ein Konto widerspräche `ENTSCHEIDUNGEN` §1 (nichts, was einen Token braucht).
- Bei 200 Einträgen je Lauf und rund 5 400 Einträgen mit Ebene (§2.5) dauert die erste Abdeckung rund 27 Läufe,
  dazu die PX-Einträge. GENESIS-Hosts tragen den größten Teil (`formen.csv`); Takt je Host wie oben.

---

## 9. Suche und Data catalogue

- **Kategorie „Statistics“** im Data catalogue wie „Vector data“ (A12c F1). Je Zeile eine Marke mit dem Format
  („CSV“, „XLSX“, „PX“) und „Add“, „Show on map“, „Source“ (F9).
- **Suche über AOI:** Die Suchfläche eines Tabellen-Blocks ist die Vereinigung der getroffenen Gebiete,
  vereinfacht. `catalog-load` rechnet sie aus `earthx_boundary_key` und dem Rahmen je Gebiet, wie A12e
  `search_area` (Migration 047).
- **Ansicht der Suche:** zugeschnitten auf die AOI wie bei WMS (A12b), also nur die Gebiete, die die AOI schneiden.
- Mit A20 (WMS aus der Oberfläche) ist „Statistics“ neben „Raster“ und „Vector data“ eine der Kategorien des
  Anzeige-Wegs. Die Reihenfolge der Kategorien legt A20 fest.

---

## 10. Regeln und Dokumente, die sich ändern (mit dem Bau)

| Dokument | Änderung | Aufgabe |
|---|---|---|
| `adr/0039` §1, §3, §10.2 | Nachtrag: vierte Art `table`; „Tabellen ohne Geometrie“ nicht mehr ausgeschlossen, wenn ein Gebietsschlüssel trifft | A21a PR 1 |
| `adr/0033` §5, §8.5 | Nachtrag: bestandener Tabellen-Block ist Geo-Signal; Warnzeichen „Statistik-Begriff“ gilt nicht für Einträge mit Block | A21c PR 1 |
| `KLAERUNGEN.md` B13 | Nachtrag: Grenzsätze als Entscheidung in Git (`boundaries.yaml`), Dateien im Objektspeicher | A21a PR 1 |
| `backend/catalog/geodata.yaml` | `geo_display_kinds: [table]` (Prüfung `-Classify` durch Otto) | A21c PR 1 |
| `backend/catalog/hosts.yaml` | Hosts der Grenzquellen | A21a PR 2 |
| `docs/ui/leitfaden.md` §2, §7 | Begriffe „Statistics“, „Variable“, „Period“, „Classes“, „Per km²“, „Absolute“, „Confidential“; Bauteil der Ebene | A21d PR 1 (zuerst) |
| `docs/harvest/befunde.md` | Notizen `no_region_key`, `names_ambiguous`, `keys_unmatched`, `not_a_table`, `json_shape` | A21c |

---

## 11. Schnitt in Aufgaben

Höchstens zwei PRs je Aufgabe. Modell und Effort nach `projektplan.md` 3.2:
- Umsetzung nach Plan: Sonnet, high;
- Teile mit fremden Dateien oder Heuristiken: Opus, high;
- Review mit `reviewer` (Opus, high).

| | Aufgabe | Inhalt | PRs | Stufe | Modell, Effort | hängt ab von |
|---|---|---|---|---|---|---|
| **A21a** | Grenzen | **PR 1:** Doku-Nachträge (§10); `boundaries.yaml` mit Lader, Prüfung und Vermerk je Satz (nach F16 der Wortlaut der Nutzungsbedingungen, §13); Prüfung, für welche Stände nach §3.4 das BKG Grenzen anbietet (2008, 1998: nach A21e, F14); Migration `earthx_boundary_set`, `earthx_boundary_key`; Kern `processing/boundary_import.py` (Download über `gateway` mit Hash, `ogr2ogr`, Fläche in EPSG:3035, `tippecanoe --detect-shared-borders`, Prüfung nach §4.3); synthetische Fixtures (drei Gemeinden mit gemeinsamer Kante, ein Loch, ein Schlüssel doppelt). **PR 2:** Route `GET /boundaries/{satz}/{stand}/{z}/{x}/{y}.mvt` (PMTiles-Leser von A4), Hosts, Probelauf `a21-grenzen` mit dem ersten Satz (DE-Kreise eines Stands) und Messung der Größen | 2 | B | Opus, high (PR 1); Sonnet, high (PR 2); Review `reviewer` | F2, F3 (fest); VG250 K2 (Otto, 16.12.2026) |
| **A21b** | Tabellen lesen | **PR 1:** reine Funktionen im Kern: **GENESIS-CSV ausdrücklich** (Tabellenausgabe und Flat-File nach §5.6: Vorspann, mehrzeilige Köpfe, Semikolon, Fuß, Zeichen für Geheimhaltung, Schlüssel und Name in einer Zelle) und andere CSV (Kodierung, Trenner, Dezimalzeichen), Form breit/lang, Zeichen nach §5.4, Schlüssel und Stand nach §3.2–§3.4, Einheit und Art, Klassen (Quantile, Fisher-Jenks, gleiche Abstände); Tests mit synthetischen Tabellen je GENESIS-Host (Bayern, Destatis/Regionalstatistik, Sachsen, IT.NRW), in Art des BFS und von Excel (führende Null verloren, Summenzeilen, Geheimhaltung, falsche Kodierung, leere Spalte, doppelter Schlüssel, Bombe von Zeilen). **PR 2:** XLSX (`openpyxl`, ZIP-Grenzen), PX, JSON-stat | 2 | B | Opus, high | F3–F7 (fest); parallel zu A21a |
| **A21c** | Harvest | **PR 1:** Profil `table-file`, Warteschlange mit `not_geodata` (F1), Probe (§8.2), Migration (Art `table` im Block), Auftrag, Zählung in `anzeige.md`, Nachträge `adr/0033` und `geodata.yaml`. **PR 2:** Hülle und Kind im Worker (`table_import.py` aus A21b), Upload, Prüfung (§8.4), Geo-Signal im Bericht, Nachprüfung, Probelauf `a21-probe` (`--max-files 20`, mindestens eine Datei je GENESIS-Host, Notizen des Lesers; Abweichungen von §5.6 behebt dieser PR) | 2 | B | Opus, high (PR 1); Sonnet, high (PR 2) | A21a PR 1, A21b PR 1; F1, F8, F11 (fest) |
| **A21d** | Karte und Oberfläche | **PR 1:** Route `GET /listed/{id}/table` (Wertedatei, Zustände nach A1 §5, `paid_offer`, K5 → `404`); Frontend-Ebene „Statistics“ mit `feature-state`, Legende, Klick, „Variable“, „Period“, „Classes“, „Per km²“; Leitfaden zuerst; Browser-Check (hell, dunkel, 1280×800, 360×740). **PR 2:** Suche und Data catalogue (Kategorie, Marke, Suchfläche, Ansicht) wie A12e/A14d | 2 | B | Sonnet, high | A21a PR 2, A21c PR 2; F5, F6, F9, F10 (fest); A20 |
| **A21e** | ruht: Serien „ein Eintrag je Gebiet“ | eigener Plan, wenn `one_region` es trägt | — | C | Opus, high | F8 |
| **A21f** | ruht: Österreich, Regierungsbezirke, Gemeindeverbände, NUTS | mit einer Quelle im Harvest bzw. nach Zahlen | — | — | — | `data-gv-at` an |

- **Reihenfolge:** `a21-bestand` bei Otto und Antworten (beides 16.12.2026) → A21a und A21b parallel → A21c → A21d.
  Ein Nachlauf von `a21-bestand` mit dem korrigierten Block (§2.6) ist für A21a PR 1 nützlich, aber keine
  Voraussetzung.
- **Größe [A]:**
  - A21a PR 1 rund 450 Zeilen, PR 2 rund 250;
  - A21b PR 1 rund 500 Zeilen (Heuristiken und viele Fixtures), PR 2 rund 400;
  - A21c je rund 400;
  - A21d PR 1 rund 450, PR 2 rund 300.
  - Abweichungen über dem Richtwert stehen im PR.
- **Tests beim Bau:** nur synthetische Tabellen und Grenzen unter `tests/fixtures/display/table/` bzw.
  `…/boundaries/`, keine reale Quelle (`adr/0002`). Fehlerfälle und zweckfremde Nutzung:
  - HTML statt CSV, CSV mit Formel-Injektion (`=HYPERLINK`) als Text;
  - GENESIS-CSV ohne Fuß, mit abgeschnittenem Kopf, mit Zeichen in jeder Wertespalte, in cp1252;
  - XLSX-Bombe, PX mit falscher `CODEPAGE`;
  - Schlüssel eines anderen Landes, Tabelle nur mit Summenzeile;
  - Werte alle gleich, Grenzsatz mit falschem Hash.

---

## 12. Risiken und Grenzen

- **Falsche Zuordnung** ist schlimmer als keine Karte. Daher Schlüssel vor Namen, genaue Treffer, 90/95-%-Schwellen
  und Stichprobe an Werten. Restrisiko: eine Spalte mit Zahlen in Form eines Schlüssels (z. B. Postleitzahlen mit 5
  Stellen als Kreise). Die Treffer-Schwelle fängt das meist [A].
- **Gebietsstände:** Ohne alte Stände bleiben ältere Tabellen ohne Karte. Mit vielen Ständen wächst der Speicher
  (§4.2).
- **GENESIS-Oberflächen** erzeugen Tabellen je Abruf. Die Last bei den Ämtern ist höher als bei statischen Dateien;
  Takt und `per_run` begrenzen sie.
- **R-G-Ausnahme (F1)** bringt viele Einträge auf einmal in den Stapel. Schutz je Host und die Obergrenze der Freigabe
  (M5-67) bleiben.
- **Klassierung beeinflusst die Aussage** [S]. Die Vorgabe ist bewusst schlicht (Quantile) und umschaltbar. Die Methode
  steht in der Legende.
- **Lizenz der Grenzen:** VG250 ist eingestuft (K2, 16.12.2026). Für Österreich und andere Grenzquellen gilt: ohne
  Ottos Einstufung keine Karte.
- **Gebietsstände 2008 und 1998:** Bietet das BKG sie nicht an, bleiben rund 350 Tabellen ohne Karte (§3.4).

---

## 13. Fragen an Otto

**Antworten (Otto, 16.12.2026):** F1 = 1, F2 = 1, F3 = 1 mit Anpassung, F4 bis F12 = 1. Damit gilt jeweils die
Empfehlung. Dazu:

- **F2:** VG250 steht unter dl-de/by-2.0, in `terms.yaml` bereits K2. Quellenvermerk auf der Karte „© GeoBasis-DE /
  BKG (<Jahr>) dl-de/by-2-0“ laut Nutzungsbedingungen des BKG vom 19.08.2025 (§4.1).
- **F3 mit Anpassung:** Die Jahre der Grenzen werden nach `ebenen.csv` gewählt, nicht pauschal ab 2018. Gebietsstand
  2008 hat rund 300 Tabellen (gezählt 329); er wird aufgenommen, wenn das BKG die Grenzen dafür anbietet (§3.4).
- **GENESIS-CSV:** größte Form im Bestand; A21b liest sie ausdrücklich (§5.6, §11).
- **Zählblock:** „Gebietsstand 31.12.“ wurde als 2031 gelesen; korrigiert und vermerkt (§2.6).

Die Fragen bleiben unten im Wortlaut des Entwurfs.

**F1 — Sichtbarkeit trotz R-G:** Statistik-Tabellen sind heute `not_geodata` (§1.1).
1. Ein bestandener Tabellen-Block ist ein Geo-Signal; die Warteschlange liest `not_geodata` der Statistikämter mit
   Ebene im Titel; ohne Block bleibt alles verborgen; Warnzeichen „Statistik-Begriff“ entfällt nur mit Block
   **(Empfehlung)**
2. „statisti*“ aus R-G streichen; alle Statistik-Einträge werden geprüft und gelistet, auch ohne Karte
3. Einträge bleiben in der Liste verborgen und erscheinen nur als Karte in „Statistics“

**F2 — Grenzquellen und Ablage (§4.1, §4.2):**
1. DE aus BKG VG250, CH aus swissBOUNDARIES3D (schon eingestuft), AT später; Sätze in `boundaries.yaml`, Datei über
   `gateway` mit Hash, PMTiles im Objektspeicher **(Empfehlung)**. Die Einstufung von VG250 machst du.
2. wie 1, aber CH aus den generalisierten Grenzen des BFS
3. wie 1, aber Dateien von dir geladen und als reduzierte Datei in Git (wie `municipalities.json`)

**F3 — Gebietsstände (§3.4):**
1. ein Stand je Jahr ab 2018 (bzw. ab dem Jahr, das `ebenen.csv` nahelegt); je Tabelle der Stand mit den meisten
   Treffern; nie umgerechnet **(Empfehlung)**
2. nur der aktuelle Stand; ältere Tabellen unter 90 % Treffer bleiben ohne Karte
3. Umrechnung auf den aktuellen Stand mit Umsteigeschlüssel

**F4 — Zuordnung über Namen (§3.3):**
1. nur ohne Schlüsselspalte, genau nach Normalform, eindeutig in Land und Ebene, mindestens 95 % **(Empfehlung)**
2. nie über Namen
3. auch unscharf (Ähnlichkeit), mit Notiz

**F5 — Absolute Zahlen (§6.3):**
1. Dichte je km² als Vorgabe für Zählwerte, Schalter „Absolute“; Raten unverändert **(Empfehlung)**
2. proportionale Kreise für Zählwerte
3. immer der Wert der Tabelle

**F6 — Klassen (§6.1):**
1. Quantile, 5 Klassen als Vorgabe; umschaltbar auf natürliche Brüche und gleiche Abstände; Grenzen je Merkmal über
   alle Zeitpunkte **(Empfehlung)**
2. natürliche Brüche als Vorgabe
3. stetige Farben ohne Klassen

**F7 — Formate (§5.1):**
1. CSV in A21b PR 1; XLSX (neue Abhängigkeit `openpyxl`, nur im Worker), PX und JSON-stat in PR 2; XLS, ODS, SDMX
   ruhen **(Empfehlung)**
2. nur CSV
3. auch XLS (`xlrd`) und ODS

**F8 — Serien „ein Eintrag je Gebiet“ (§3.5, Bayern, Statistikamt Nord):**
1. ruht; gezählt; eigener Plan, wenn die Zahl es trägt **(Empfehlung)**
2. gleich mitplanen

**F9 — Name und Ort in der Oberfläche (§9):**
1. Kategorie „Statistics“ mit Marke des Formats, wie „Vector data“ **(Empfehlung)**
2. Teil von „Vector data“ mit Marke „Statistics“

**F10 — Geheimhaltung auf der Karte (§5.4, §6.2):**
1. zwei Zeilen in der Legende: „No data“ (gedämpfte Fläche) und „Confidential“ (dieselbe Fläche schraffiert)
   **(Empfehlung)**
2. eine Zeile „No data“ für alles

**F11 — Mehrere Tabellen je Eintrag (§8.1):**
1. eine Tabelle je Eintrag nach Formatfolge CSV, XLSX, PX, JSON-stat; bei Fehlschlag die nächste, höchstens drei je
   Lauf **(Empfehlung)**
2. nur Einträge mit genau einer Tabelle (wie A14 F5)

**F12 — Export der Werte:**
1. nicht in A21; „Source“ führt zur Quelle; ein Export (GeoPackage mit Grenzen und Werten für K1/K2) später als
   eigene Aufgabe **(Empfehlung)**
2. Export gleich in A21d

---

**Fragen aus A21a PR 1 (17.12.2026), beantwortet 17.12.2026 (unten).** Befund dazu in §15.2.

**F13 — Hash der Grenzdatei beim ersten Lauf (§4.2):** Der Hash steht erst fest, wenn jemand die Datei geladen hat; aus
der Sitzung wird keine Quelle abgerufen (`adr/0002`).
1. Ein Satz ohne `sha256` in `boundaries.yaml` wird nur mit dem ausdrücklichen Schalter `--pin` gebaut. Der Lauf
   schreibt den Hash in eine Datei im Ausgabeordner (nicht ins Log), die Zeile in der Datenbank heißt `pinned`; der
   Hash kommt mit dem nächsten PR in `boundaries.yaml`, danach baut nur noch der Hash aus Git **(Empfehlung)**
2. zwei Läufe: erst nur den Hash melden, dann bauen
3. Otto rechnet den Hash selbst und trägt ihn vor dem ersten Lauf ein

**F14 — Stände 2008 und 1998 (§3.4):** Die Doku des BKG sagt „Historische Daten: Verfügbar ab 1997“ [P]; ob das Archiv
`vg250_ebenen_1231` die Stichtage zu den Gebietsständen 2008 und 1998 (nach F15: 31.12.2008 und 31.12.1997) hält und
in welchem Format, zeigt nur sein Verzeichnis, das aus der Sitzung nicht erreichbar ist. GeoPackage gibt es erst seit
2022 [P, Kundeninformation]; ältere Jahre sind vermutlich nur Shape [A].
1. Du schaust ins Verzeichnis des Archivs und nennst je Stand die Adresse; welche Stichtage das sind, hängt an F15
   (nach ihrer Empfehlung 31.12.2008, 31.12.1997, 31.12.2022, 31.12.2023, 31.12.2018). Gibt es einen Stand nur als
   Shape, liest der Kern in einem Nachtrag zu A21a auch Shape-ZIPs (eine `.shp` je Ebene); PR 2 liest nur GeoPackage
   **(Empfehlung)**
2. für 2008 und 1998 VG-Hist: nur Kreise, Jahresscheiben 1945 bis heute, generalisiert, EPSG:5243, **CC BY 4.0**
   (eigene Einstufung durch dich, eigener Vermerk)
3. ohne 2008 und 1998; rund 350 Tabellen bleiben ohne Karte

**F15 — Welcher VG250-Stand zu „Gebietsstand JJJJ“ (§3.4):**
1. wie §3.4: „Gebietsstand 01.01.JJJJ“ bzw. „GS ab 01.01.JJ“ ist VG250 zum 31.12. des Vorjahrs; ein Stand mitten im
   Jahr (Kreisreform Sachsen 01.08.2008) ist der 31.12. desselben Jahres. Also 31.12.2022 (für 2023), 31.12.2023
   (2024), 31.12.2018 (2019), 31.12.2008, 31.12.1997 (1998). Der Nachlauf von `a21-bestand` prüft die Daten in den Titeln
   **(Empfehlung)**
2. die Variante zum 01.01. (`vg250_ebenen_0101`, „Arbeitsstand“) des genannten Jahres; ihr Archiv ist ebenso ungeprüft
3. je Jahr beide Stichtage; doppelter Speicher, die Wahl nach Treffern entscheidet

**F16 — Quellenvermerk VG250 (§4.1):** Die Nutzungsbedingungen vom 19.08.2025 nennen „© BKG (Jahr des letzten
Datenbezugs) dl-de/by-2-0, Datenquellen: <Link>“ mit einem Hinweis auf Veränderungen [P]. Die Form „© GeoBasis-DE /
BKG (<Jahr>) dl-de/by-2-0“ fand die Recherche in keiner gelesenen Quelle. `boundaries.yaml` hat bis zur Antwort deine
Form, mit dem Jahr des Stands.
1. Wortlaut der Nutzungsbedingungen mit dem Link auf die Datenquellen und „(modified)“, Jahr des Stands
   **(Empfehlung)**
2. deine Form bleibt
3. wie 1, aber das Jahr des Downloads

**F17 — Schweiz, aktueller Stand (§3.4, §4.1):** Adresse der Datei und Namen der Layer im GeoPackage fand die
Recherche nicht; die Ausgabe 2027 (Stand 01.01.2027) ist laut Produktseite vom 16.12.2026 schon da. Der Filter
`OBJEKTART = 0` und `ICC = CH` für Gemeinden (ohne ungeteilte Seen, Kommunanzen und Ausland) ist abgeleitet [A].
Bezirke fehlen, weil Kantone ohne Bezirke keine haben (`BEZIRKSNUMMER` leer, [P]); die Summe der Flächen träfe die
Schweiz nicht.
1. Du nennst die Adresse der Ausgabe 2027 als GeoPackage und die Namen ihrer Layer (etwa aus `ogrinfo` bei dir);
   die Sätze der Schweiz kommen dann in einem Nachtrag mit Hash und Filter, geprüft wie DE **(Empfehlung)**
2. Ausgabe 2026 (Stand 01.01.2026)
3. CH erst mit A21c, wenn die Tabellen des BFS gemessen sind

**Fragen aus A21a PR 2 (17.12.2026), beantwortet 17.12.2026 (unten).** Umsetzung in §15.4.

**F18 — Bau der Grenzen in der Plattform:** Die Hülle `python -m earthx.jobs.boundaries` baut die Zeilen `pending` von
Hand im Container des Worker, nach `catalog-load`. Ein neuer Stand kommt einmal im Jahr. Solange ein Stand neu gebaut
wird (Zeile `pending`, alte Dateien gelöscht), antwortet die Route für ihn mit `404`; die Karte zeigt ihn so lange
nicht. Endet der Neubau `failed`, bleibt der Stand dunkel, bis ein Lauf mit `--retry-failed` ihn baut.
1. von Hand: Der Hash aus dem Prüflauf `a21-grenzen` (`boundary-pins.json`) kommt mit einem Nachtrag in
   `boundaries.yaml`; nach dem Merge `catalog-load` und der Bau ohne Schalter. `--pin` nur für einen Stand ohne
   Prüflauf; ein neuer Stand genauso **(Empfehlung)**
2. ein Faden im Worker baut Zeilen `pending` mit Hash in Git selbst, wie die Importe der Anzeige; `--pin` bleibt von Hand
3. ein Schritt im Harvest-Lauf

**F19 — Dateien von Sätzen, die `boundaries.yaml` nicht mehr nennt:** `catalog-load` löscht die Zeile. Die Dateien
unter `reference/boundaries/` bleiben, die Route liefert sie nicht mehr; eine Bucket-Regel gibt es dort nicht. Löschen
von Daten entscheidest du.
1. Der Bau löscht zu Beginn die Präfixe ohne Zeile und nennt ihre Zahl in der Ausgabe **(Empfehlung)**
2. Sie bleiben; du räumst von Hand
3. eine Liste zum Löschen in der Ausgabe, gelöscht nur mit einem Schalter

**Antworten (Otto, 17.12.2026, nach dem Prüflauf `a21-grenzen`):** Umsetzung in §15.6.

- **F13 = 1, F18 = 1:** Der Hash aus `boundary-pins.json` kommt gleich in #565 nach `boundaries.yaml`, kein eigener
  Nachtrag. Danach baut Otto von Hand ohne Schalter.
- **F14:** 2008 und 1998 gehen nach A21e. Jetzt der aktuelle Stand und 2019, 2023, 2024; deren Adressen fehlen (F20,
  dann ebenfalls nach A21e verschoben).
- **F15 = 1:** Gebietsstand JJJJ ist VG250 zum 31.12. des Vorjahrs, also 31.12.2018 (2019), 31.12.2022 (2023),
  31.12.2023 (2024).
- **F16 = 1** mit dem Wortlaut der Nutzungsbedingungen VG250: „© BKG (<Jahr>) dl-de/by-2-0, Datenquellen: <Link>“.
  Auf Webseiten ist „BKG“ mit https://www.bkg.bund.de und „dl-de/by-2-0“ mit https://www.govdata.de/dl-de/by-2-0 zu
  verlinken. Dazu „terms.yaml K2 entsprechend anpassen“; was genau, fragt F21.
- **F17:** Die Schweiz ruht bis A21e.
- **F19:** Löschen erst nach gelungenem Bau und nur Sätze, die nicht mehr in `boundaries.yaml` stehen.
- **Spitze:** `peak_mb` war bei allen drei Ebenen gleich (349 MB); je Ebene messen oder als Prozesswert benennen.
- **Für A21e:** Die größte Kachel der Gemeinden 2025 hat 438 KB, nahe an 500 KB (Grenze von `tippecanoe`). Ältere
  Stände haben mehr Gemeinden (vor den Gebietsreformen); dort kann die Grenze reißen, dann
  `--coalesce-densest-as-needed` (§15.5, `tool_failed`).
- **Migration:** Wer nach #560 gemergt wird, nummeriert um. #560 und danach #566 (Migration 054) kamen zuerst;
  die Grenzen haben `055`.

**Fragen nach dem Prüflauf (17.12.2026), beantwortet 17.12.2026 (unten).**

**F20 — Adressen der Stände 31.12.2018, 31.12.2022 und 31.12.2023 (F14, F15):** Das Verzeichnis des Archivs
`vg250_ebenen_1231` ist aus der Sitzung nicht erreichbar, das Muster seiner Adressen nicht belegt (§15.2). GeoPackage
gibt es seit 2022; 31.12.2018 ist vermutlich nur Shape [A].
1. Du nennst je Stand die Adresse (Verzeichnis des Archivs bei dir); 2022 und 2023 kommen mit Hash aus einem
   Prüflauf je Stand wie 2025. Gibt es 2018 nur als Shape, liest der Kern in einem Nachtrag auch Shape-ZIPs (eine
   `.shp` je Ebene) **(Empfehlung)**
2. nur 2022 und 2023 jetzt, 2018 mit A21e
3. die Adressen rät der Code nach dem Muster von `aktuell` und prüft sie im Prüflauf

**F21 — „terms.yaml K2 entsprechend anpassen“:** Der Vermerk der Karte steht je Quelle in `boundaries.yaml`
(`attribution`, `attribution_links`); `terms.yaml` liefert dafür nur die Lizenz und ihre Klasse K2. Der Eintrag
`dl-de-by-2.0` gilt für alle Herausgeber unter dieser Lizenz. Seine `matches` sind wörtlich gefundene Texte der Quellen,
darunter „Quellenvermerk: © GeoBasis-DE / BKG (Jahr des letzten Datenbezugs) dl-de/by-2-0“, kein Vermerk zum Anzeigen.
1. `terms.yaml` bleibt; der BKG-Wortlaut gilt nur für die Grenzen über `boundaries.yaml` **(Empfehlung)**
2. die Vorlagen `attribution_modified` und `attribution_unmodified` von `dl-de-by-2.0` auf die BKG-Form; sie gälten dann
   für jeden Herausgeber unter dl-de/by-2.0
3. ein eigener Eintrag für die Geodaten des BKG mit dieser Form; die Einstufung K2 bestätigst du

**F22 — Hinweis auf Veränderungen im Vermerk:** Die Nutzungsbedingungen nennen beim Vermerk einen Hinweis auf
Veränderungen (§15.2, F16). Die Kacheln sind gefiltert (`GF` 4) und von `tippecanoe` vereinfacht. Dein Wortlaut hat
keinen Hinweis; `boundaries.yaml` folgt ihm.
1. Der Vermerk bekommt einen Hinweis auf Veränderungen; den Wortlaut nennst du (etwa „Daten verändert“) **(Empfehlung)**
2. Der Vermerk bleibt wie er ist

**Antworten (Otto, 17.12.2026):**

- **F20:** auf A21e verschoben. In A21a nur der aktuelle Stand (31.12.2025); die Stände zu 2019, 2023 und 2024 kommen
  mit A21e, zusammen mit 2008 und 1998. **Shape-Lesen erst, wenn ein Stand es braucht**; bis dahin liest der Kern nur
  GeoPackage.
- **F21 = 1:** `terms.yaml` bleibt unverändert; der Vermerk der Grenzen kommt nur über `boundaries.yaml`.
- **F22:** Hinweis auf Veränderungen ergänzt. Wortlaut „© BKG (<Jahr>) dl-de/by-2-0 (Daten verändert), Datenquellen:
  <Link>“; die Links wie bisher über `attribution_links` („BKG“, „dl-de/by-2-0“).

## 14. Quellen

Websuche am 16.12.2026; die Seiten selbst wurden nicht abgerufen (Stufe S).

- Destatis, Gemeindeverzeichnis GV-ISys und Gebietseinheiten:
  https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/_inhalt.html,
  https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/Glossar/gebietseinheiten.html,
  Namens- und Gebietsänderungen:
  https://www.destatis.de/DE/Themen/Laender-Regionen/Regionales/Gemeindeverzeichnis/Namens-Grenz-Aenderung/namens-grenz-aenderung.html
- OSM-Wiki zu ARS und AGS: https://wiki.openstreetmap.org/DE:Key:de:regionalschluessel,
  https://wiki.openstreetmap.org/DE:Key:de:amtlicher_gemeindeschluessel
- Destatis, Zensus 2022, Vergleichbarkeit:
  https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Bevoelkerung/Zensus2022/Methoden/vergleichbarkeit.html
- BKG VG250: Nutzungsbedingungen https://sgx.geodatenzentrum.de/web_public/gdz/lizenz/deu/nutzungsbedingungen_vg250.pdf,
  Dokumentation https://sg.geodatenzentrum.de/web_public/gdz/dokumentation/deu/vg250.pdf, Kundeninformation
  https://sg.geodatenzentrum.de/public/gdz/dokumente/kundeninformation_vg_2022.pdf, VG5000
  https://sg.geodatenzentrum.de/public/gdz/dokumentation/deu/vg5000.pdf, VG-Hist
  https://sgx.geodatenzentrum.de/web_public/gdz/dokumentation/deu/VG-Hist.pdf
- Umschlüsselung: R-Paket `ags` https://r-packages.io/packages/ags; IWH Schlüsselbrücken
  https://www.iwh-halle.de/fileadmin/user_upload/data/gebietsstands-transformation/Schluesselbruecke-Gemeinden-Kreise-Deutschland.pdf;
  Statistikportal Rückrechnung https://www.statistikportal.de/de/veroeffentlichungen/rueckrechnung-bevoelkerungszahlen
- BFS, generalisierte Gemeindegrenzen:
  https://www.bfs.admin.ch/bfs/en/home/dienstleistungen/geostat/geodaten-bundesstatistik/administrative-grenzen/generalisierte-gemeindegrenzen.html;
  opendata.swiss https://ckan.opendata.swiss/perma/30486992@bundesamt-fur-statistik-bfs; historisiertes
  Gemeindeverzeichnis https://ckan.opendata.swiss/dataset/historisiertes-gemeindeverzeichnis-der-schweiz; eCH-0071
  https://ech.ch/sites/default/files/dosvers/hauptdokument/STAN_d_REP_2014-03-07_eCH-0071_V1.1_Datenstandard%20Historisiertes%20Gemeindeverzeichnis%20der%20Schweiz.pdf;
  Gemeindegrenzen seit 1850
  https://www.bfs.admin.ch/bfs/en/home/services/geostat/swiss-federal-statistics-geodata/administrative-boundaries/municipal-boundaries-time-series.html
- Statistik Austria, regionale Gliederungen:
  https://www.statistik.at/services/tools/regionale-internationale-daten/regionale-daten-und-gliederungen/regionale-gliederungen;
  Hinweis auf CC BY 4.0: https://github.com/ginseng666/GeoJSON-TopoJSON-Austria/
- Eurostat GISCO: https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units,
  https://ec.europa.eu/eurostat/en/web/gisco/geodata/statistical-units/local-administrative-units
- Zeichenerklärung: Destatis WISTA 1/2024
  https://www.statistischebibliothek.de/mir/servlets/MCRFileNodeServlet/DEAusgabe_derivate_00001745/wista-012024.pdf;
  Statistikportal https://www.statistikportal.de/de/nachhaltigkeit/abkuerzungsverzeichnis; Bundesagentur für Arbeit
  https://statistik.arbeitsagentur.de/DE/Statischer-Content/Grundlagen/Definitionen/Zeichenerklaerung.html
- GENESIS-Online: https://www.destatis.de/DE/Service/OpenData/genesis-api-webservice-oberflaeche.html,
  https://genesis.destatis.de/datenbank/online/docs/GENESIS-Webservices_Einfuehrung.pdf
- PX: Statistics Sweden https://scb.se/en/services/statistical-programs-for-px-files/px-file-format/mandatory-keywords,
  https://scb.se/globalassets/vara-tjanster/px-programmen/pc-axis_fileformat-2008.pdf; `pyaxis`
  https://github.com/icane/pyaxis; PxWeb-API https://pxdata.stat.fi:443/api1.html
- Klassierung: data.europa.eu https://data.europa.eu/apps/data-visualisation-guide/choropleth-classification-methods;
  Penn State GEOG 486 https://courses.ems.psu.edu/geog486/node/881; Kapitel „Data Classification“
  https://saylordotorg.github.io/text_essentials-of-geographic-information-systems/s10-03-data-classification.html
- Farben: ColorBrewer https://colorbrewer2.org/learnmore/schemes_full.html; Penn State
  https://courses.ems.psu.edu/geog486/book/export/html/878
- Tabelle an Kacheln: MapLibre `promoteId`
  https://maplibre.org/maplibre-compose/api/lib/maplibre-js-bindings/org.maplibre.kmp.js.stylespec.sources/-vector-source-specification/promote-id.html;
  Mapbox https://docs.mapbox.com/mapbox-gl-js/example/data-join; MapTiler
  https://docs.maptiler.com/guides/maps-apis/maps-platform/join-maptiler-countries-with-your-own-custom-data-and-make-a-choropleth-map
- Generalisierung: PostGIS `ST_CoverageSimplify` https://postgis.net/docs/ST_CoverageSimplify.html; tippecanoe
  gemeinsame Grenzen https://felt.com/blog/tippecanoe-polygons-shard-gaps, https://github.com/mapbox/tippecanoe/issues/562

---

## 15. A21a: Grenzen (Stand 17.12.2026)

### 15.1 Umsetzung PR 1

| Teil | Ort |
|---|---|
| Grenzsätze als Entscheidung in Git: je Quelle Land, Lizenz (nur K1/K2 aus `terms.yaml`), Vermerk mit `{year}`, Ebenen mit Layer, Feld für Schlüssel und Namen, Filter auf Gleichheit, Fläche des Landes; je Stand Adresse, `sha256`, Name der Datei im ZIP. Felder und Filter sind reine Bezeichner oder Zahlen, weil sie SQL eines Werkzeugs werden | `backend/catalog/boundaries.yaml`, `earthx/catalog/boundaries.py` |
| Schlüssel nach §3.1 an einer Stelle: ARS mit 12 Stellen (2, 3, 5, 9 Stellen mit Nullen gefüllt), `CH-<Nummer>` | `catalog/boundaries.py` (`normal_key`) |
| Tabellen `earthx_boundary_set` (Kopie aus Git und Zustand des Baus) und `earthx_boundary_key` (Schlüssel, Name, Fläche, Rahmen, Punkt für die Beschriftung), mit Rückweg | Migration `055_boundary.sql` |
| Kern: Datei über `fetch` (im Worker `gateway`), SHA-256 vor jedem Lesen, genau ein GeoPackage im ZIP, je Ebene `ogr2ogr` mit Filter nach FlatGeobuf (EPSG:4326, 2D, `-makevalid`), Fläche in EPSG:3035 vor jeder Vereinfachung, Teile eines Schlüssels mit gleichem Namen zu einer Fläche, `tippecanoe --detect-shared-borders` z0–z11 nur mit `key` und `name`, Prüfung nach §4.3 (Zahl wie in der Quelle, jede Kachel dekodierbar, Fläche ± 1 %) | `earthx/processing/boundary_import.py` |
| Aufzählung aller Kacheln eines Archivs für die Prüfung | `readers/pmtiles.py` (`tiles`, `read`) |
| Synthetische Grenzen: drei Gemeinden, gemeinsame Kante, Loch, Exklave (Schlüssel doppelt), Wasserteil mit `GF` 2 | `tests/fixtures/display/boundaries/` |

Codes eines Satzes: `layer_missing`, `field_missing`, `no_features`, `geometry_invalid`, `too_many`, `count_mismatch`,
`key_invalid`, `key_conflict`, `invalid_tile`, `empty`, `area_mismatch`. Codes der Datei: `config_invalid` (vor dem
Abruf: `job.json` ganz geprüft), `hash_mismatch`, `format_unknown`, `zip_none`, `zip_many`, `zip_unsafe`, `zip_invalid`,
`zip_too_large` und die der Werkzeuge (`tool_missing`, `tool_failed`, `crs_unknown`, `format_error`, `time_limit`,
`memory_limit`).

**Bekannte Grenze der Prüfung:** Zahl und Fläche der Gebiete misst der Kern an den Teilen vor `tippecanoe`. Dass jeder
Schlüssel auch in den Kacheln steht, prüft er nicht; die Kacheln prüft er nur auf Dekodierbarkeit, Layer und
Polygone. Ein Abgleich der Schlüssel in den Kacheln der höchsten Zoomstufe wäre möglich, kostet aber das Dekodieren
der Eigenschaften und bleibt offen.

**Abweichung vom Schnitt:** Die Hülle im Worker (Bau aus `earthx_boundary_set`, Upload, Schlüssel schreiben) und das
Schreiben der Kopie durch `catalog-load` kommen in PR 2, zusammen mit Route, Hosts und Probelauf, weil erst sie den
Kern benutzen. PR 1 ist trotzdem größer als 400 Zeilen: rund 850 Zeilen Code und Katalog (`boundaries.yaml`, Loader,
Migration, Kern, Leser), rund 770 Zeilen Tests und Fixture und rund 150 Zeilen Doku.

### 15.2 Befund an der Dokumentation [P: gelesen; P\*: Produktseite über ein zusammenfassendes Abrufwerkzeug; S]

Keine Datendatei, kein Archivverzeichnis und kein Katalog abgerufen (`adr/0002`).

| Frage | Befund | Stufe |
|---|---|---|
| Aktueller VG250-Stand | 31.12.2025 (veröffentlicht 10.06.2026); dazu Arbeitsstand 01.01.2026 | P\* |
| Adresse aktuell | `…/vg250_ebenen_1231/aktuell/vg250_12-31.utm32s.gpkg.ebenen.zip`; das Muster der Archivjahre ist nicht belegt | P\* |
| Archiv | „Historische Daten: Verfügbar ab 1997“; ob die Stände zu 2008 und 1998 (nach F15: 31.12.2008, 31.12.1997) da sind, offen (F14) | P (Doku), offen |
| GeoPackage | seit 2022 („von nun an auch als Geopackage“); ältere Jahre vermutlich nur Shape | P, A |
| Layer und Felder | GeoPackage `vg250_lan`, `vg250_krs`, `vg250_gem`; `ARS` (12 Stellen), `GEN` | P |
| `GF` | 4 Land mit Struktur, 2 Gewässer mit Struktur (Nord-, Ostsee, Bodensee); jede Einheit hat genau einen Satz mit `GF` 4 und kann einen mit `GF` 2 haben, beide mit demselben ARS. Filter `GF = 4` | P |
| VG-Hist | nur Kreise, Jahresscheiben zum 31.12. von 1945 bis heute, generalisiert, EPSG:5243, CC BY 4.0, Schlüssel `VGHID`/`SKZ` | P, P\* |
| Quellenvermerk | „© BKG (Jahr des letzten Datenbezugs) dl-de/by-2-0, Datenquellen: <Link>“ mit Veränderungshinweis (F16) | P |
| swissBOUNDARIES3D | jährlich, Stand 1.1.; Ausgabe 2027 vorhanden; 3D, LV95; Klassen `TLM_KANTONSGEBIET`, `TLM_BEZIRKSGEBIET`, `TLM_HOHEITSGEBIET`; Felder `KANTONSNUMMER`, `BEZIRKSNUMMER`, `BFS_NUMMER`, `NAME`, `OBJEKTART`, `ICC`; je Gemeinde ein MultiPolygon seit Modell 1.5; Layernamen im GeoPackage und Adresse nicht gefunden (F17) | P, P\* |

Quellen: BKG VG250-Doku (Stand 27.02.2026) https://sg.geodatenzentrum.de/web_public/gdz/dokumentation/deu/vg250.pdf;
VG-Hist https://sg.geodatenzentrum.de/web_public/gdz/dokumentation/deu/VG-Hist.pdf; Kundeninformation VG 2022
https://sg.geodatenzentrum.de/public/gdz/dokumente/kundeninformation_vg_2022.pdf; Nutzungsbedingungen VG250
https://sg.geodatenzentrum.de/web_public/gdz/lizenz/deu/nutzungsbedingungen_vg250.pdf; Produktseite VG250 31.12.
https://gdz.bkg.bund.de/index.php/default/verwaltungsgebiete-1-250-000-ebenen-stand-31-12-vg250-ebenen-31-12.html;
swissBOUNDARIES3D Produktinformation 2027-01
https://www.swisstopo.admin.ch/dam/de/sd-web/8MrSSW4PQcUM/2027-01%20sBOUND%20ProdInfo-DE.pdf; Produktseite
https://www.swisstopo.admin.ch/de/landschaftsmodell-swissboundaries3d.

### 15.3 Was in der Sitzung geprüft ist [M]

Der Kern lief mit `ogr2ogr` (GDAL 3.8.4) und `tippecanoe` 2.49 aus den Ubuntu-Paketen gegen die synthetischen Grenzen:
Flächen nach EPSG:3035 auf 0,5 % genau (das Loch abgezogen, die Exklave dazugezählt), nur `key` und `name` in den
Kacheln, Fehlerfälle mit ihren Codes. In der CI fehlen die Werkzeuge; diese Tests überspringt sie wie bei A4.


### 15.4 Umsetzung PR 2

| Teil | Ort |
|---|---|
| Kopie von `boundaries.yaml` durch `catalog-load`: eine Zeile je Satz und Stand. Ändern sich Datei oder Schnitt (Adresse, Name im ZIP, Layer, Felder, Filter, Fläche, ein anderer Hash als der gebaute), wird die Zeile neu als `pending` geschrieben, ihre Schlüssel gehen mit. Ein neuer Vermerk, eine neue Lizenz oder der beim `--pin`-Lauf gebaute Hash in Git behalten den Bau (F13). Zeilen, die die Datei nicht mehr nennt, gehen | `catalog/boundary_store.py`, `catalog/load.py` |
| Hosts: die Hosts der Stände gehören zur Prüfung von `hosts.yaml`; `daten.gdz.bkg.bund.de` mit einer Verbindung, 1 s Abstand | `catalog/boundaries.py` (`boundary_hosts`), `catalog/datasets.py`, `backend/catalog/hosts.yaml` |
| Ablage `reference/boundaries/<satz>/<stand>/` (`tiles.pmtiles`, `keys.json`), ohne `checked-at` und ohne Bucket-Regel; ein neuer Bau desselben Stands löscht die alten Dateien zuerst | `objectstore/reference.py` |
| Bau im Worker, von Hand: `python -m earthx.jobs.boundaries [--pin --out DIR] [--retry-failed]`. Je Datei ein Kind (`boundary_child`) mit dem Kern, Abruf über `gateway` im Takt des Hosts aus Postgres (wie der Import der Anzeige); Upload, Schlüssel nach `earthx_boundary_key`, Zeile `built` oder `failed` mit Code. Ohne Hash in Git nur mit `--pin`; der Hash geht in `boundary-pins.json`, nie in Ausgabe oder Log | `jobs/boundaries.py`, `jobs/boundary_child.py` |
| Probelauf ohne Datenbank und Speicher: `--trial <stand> --out DIR` schneidet alle Ebenen eines Stands aus `boundaries.yaml`, Takt im Prozess; Zahlen nach `boundaries.json`, Hash nach `boundary-pins.json` | `jobs/boundaries.py` (`trial`), `processing/boundary_import.py` (`registry_job`) |
| Route `GET /boundaries/<satz>/<stand>/{z}/{x}/{y}.mvt`: nur für eine Zeile `built`, Kachel per Range aus dem Speicher wie bei A4; `204` außerhalb von Rahmen und Zoomstufen der Zeile. Leser je Satz, Stand, Hash und Zeit des Baus. Proxy und Entwicklungsserver reichen `/boundaries` an `api`; die Access-Logs ersetzen Zoom, Spalte und Zeile | `api/boundary_tile_route.py`, `logging.py`, `deploy/proxy/Caddyfile`, `deploy/proxy/log-paths.txt`, `frontend/vite.config.ts` |
| Schutz des Baus: eine Zeile wird nur in der Generation geschlossen, die der Bau gelesen hat (`written_at`, Migration 055), sonst bleibt sie `pending` (`changed`); ein Bau zur Zeit (Advisory Lock, Exit-Code 4); Platz auf der Platte vor dem Abruf (`disk_space`, die Zeilen bleiben `pending`); Schlüssel oder Zahlen, die die Tabelle nicht nimmt, oder ein kaputtes `keys.json` lassen nur den Satz scheitern, vor dem Upload geprüft (`keys_rejected`); `boundary-pins.json` nach jeder Datei | `jobs/boundaries.py` |

**Abweichung vom Schnitt:** Der Prüflauf baut nicht aus `earthx_boundary_set`. Ein Block darf die lokale Datenbank nur
lesen und wendet keine Migration an (`docs/lokale-pruefung.md`); ohne Migration 055 und `catalog-load` des Branches gibt
es keine Zeile. Deshalb der Probelauf `--trial` wie `display_trial` von A4: derselbe Kern und dasselbe Kind, kein
Schreiben in Datenbank oder Objektspeicher. Er lädt eine Datei und schneidet alle drei Ebenen daraus, nicht nur die
Kreise. Das kostet keinen weiteren Abruf und misst auch die Gemeinden, den größten Satz. Der erste Bau in der Plattform
läuft erst nach dem Merge (F18).

PR 2 liegt über dem Richtwert von 400 Zeilen, weil Hülle und Kopie aus PR 1 hierher kamen (§15.1).

### 15.5 Prüflauf `a21-grenzen` (Otto)

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 565 -Name a21-grenzen`

Der Block baut das Image `worker` des Branches und lädt die VG250-Datei zum 31.12.2025 einmal über `gateway`. Er
schneidet Länder, Kreise und Gemeinden und schreibt nichts in Datenbank oder Objektspeicher. Er braucht weder Postgres
noch eine Migration. Die Ausgabe nennt Land, Ebene, Stand, Codes und Zahlen, keine Adresse, keinen Hash und keinen
Schlüssel; die Zeilen der Logger von `gateway` filtert der Block weg. Seit dem Prüflauf vom 17.12.2026 steht der Hash
in `boundaries.yaml` (F13, F18); der Lauf prüft die Datei gegen ihn. Nur für einen Stand ohne Hash schreibt er ihn nach
`boundary-pins.json` in `$out`.

**Die Adresse `aktuell` wandert:** Mit der nächsten Ausgabe (nach dem Muster Mitte 2027) zeigt sie auf den Stand
31.12.2026. Ein Lauf ohne Hash in Git würde dann unter dem Namen 2025-12-31 einen anderen Stand messen, einer mit Hash
endet als `hash_mismatch`. Deshalb gehört nach dem ersten Lauf der Hash, sobald bekannt, und später die Adresse des
Archivjahrs in `boundaries.yaml` (F13, F14).

<!-- local-check:a21-grenzen -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('grenzen.txt', 'boundaries.json', 'boundary-pins.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Grenzen-Probelauf: VG250 Stand 31.12.2025, eine Datei ueber gateway, drei Ebenen; die Ausgabe folgt Zeile fuer Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'grenzen.txt'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker python -m earthx.jobs.boundaries --trial 2025-12-31 --out /run 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
Get-Content (Join-Path $out 'dauer.txt')
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'grenzen.txt fehlt oder ist leer' }
if ($code -ne 0) { throw "boundaries --trial endete mit Exit-Code $code; Codes in grenzen.txt" }
if (-not (Test-Path -LiteralPath (Join-Path $out 'boundaries.json'))) { throw 'boundaries.json fehlt' }
```
<!-- /local-check -->

**Erwartung** [A, Zahlen aus der Doku des BKG und dem Gebietsstand, nicht gemessen]:
- Exit-Code 0. Je Ebene eine Zeile `built`; `Teile` gleich `Gebiete`, weil jedes Gebiet genau einen Satz mit `GF` 4 hat
  (§15.2).
- `DE state`: 16 Gebiete. `DE district`: 400 Gebiete. `DE municipality`: rund 10 750 bis 11 000; die gemeindefreien
  Gebiete haben in `vg250_gem` eigene Sätze mit `GF` 4 und zählen mit.
- Fläche je Ebene zwischen 354 012 und 361 164 km² (357 588 ± 1 %); sonst endet die Ebene als `area_mismatch`.
- Kacheln z0 bis z11; `größte Kachel` unter 500 KB (Grenze von `tippecanoe`). Größe des Archivs: Länder unter 5 MB,
  Kreise 5–15 MB, Gemeinden 20–60 MB. `Spitze` je Ebene (Werkzeuge dieser Ebene) und `Spitze des Imports` in der
  Zeile `Datei` unter 4096 MB.
- `Datei` rund 60–100 MB; Dauer wenige Minuten, die Gemeinden am längsten.
- Mögliche Codes und was sie heißen:
  - `hash_mismatch`: Die Datei ist eine andere als die mit dem Hash in Git, etwa weil `aktuell` schon auf den nächsten
    Stand zeigt. Dann braucht der Stand die Adresse seines Archivjahrs (F20).
  - `robots`, `crawl_delay`: Der Host verbietet den Abruf oder verlangt mehr Abstand; der Lauf hält sich daran.
  - `layer_missing`, `field_missing`: Die Namen der Layer oder Felder im GeoPackage sind andere als in
    `boundaries.yaml`.
  - `geometry_invalid`: Ein Teil hat keine Geometrie.
  - `disk_space`: Unter 8 GB frei im Arbeitsordner des Containers.
  - `key_invalid`: Ein `ARS` hat eine andere Form.
  - `zip_many`: Mehr als ein GeoPackage im ZIP; dann `member` in `boundaries.yaml`.
  - `tool_failed` bei den Gemeinden: `tippecanoe` schafft die Kacheln nicht unter 500 KB. Dann folgt ein Nachtrag mit
    `--coalesce-densest-as-needed`.

Was ich danach brauche: `grenzen.txt`, `boundaries.json` und `dauer.txt` (ohne Adressen und Hash). Ein
`boundary-pins.json` entsteht nur für einen Stand ohne Hash in `boundaries.yaml`; seinen Hash schickst du mir für den
Nachtrag.

### 15.6 Ergebnis des Prüflaufs und Nachträge (17.12.2026)

**Prüflauf `a21-grenzen` bei Otto, 17.12.2026 15:19, bestanden** [M, Otto]: Exit-Code 0, alle drei Ebenen `built`.

| Ebene | Gebiete (Teile) | Fläche km² | Kacheln | Archiv | größte Kachel |
|---|---|---|---|---|---|
| Länder | 16 (16) | 357 185 | 3 601 | 1,1 MB | 15 KB |
| Kreise | 400 (400) | 357 185 | 3 601 | 4,2 MB | 81 KB |
| Gemeinden | 10 949 (10 949) | 357 185 | 3 601 | 18,3 MB | 438 KB |

Datei 67,4 MB, Dauer 119 s, Spitze 349 MB (bei allen drei Ebenen gleich, siehe unten). Die Fläche liegt 0,1 % unter
357 588 km², Teile gleich Gebiete wie erwartet. Die Ausgabe nennt keine Adresse und keinen Hash; die Zeilen von
`gateway` filtert der Block.

**Nachträge in #565 nach Ottos Antworten (§13):**

| Teil | Ort |
|---|---|
| Hash des Stands 31.12.2025 aus `boundary-pins.json` in Git (F13 = 1, F18 = 1); Otto baut nach dem Merge ohne Schalter | `backend/catalog/boundaries.yaml` |
| Vermerk nach den Nutzungsbedingungen (F16 = 1) mit Hinweis auf Veränderungen (F22): „© BKG ({year}) dl-de/by-2-0 (Daten verändert), Datenquellen: <Link>“; `attribution_links` nennt die Wörter, die eine Webseite verlinkt (`BKG`, `dl-de/by-2-0`). Der Lader nimmt nur Wörter, die im Vermerk stehen, und nur https-Adressen; die Spalte `attribution_links` (jsonb, Objekt) kommt in Migration 055, eine Änderung behält den Bau | `catalog/boundaries.py`, `catalog/boundary_store.py`, Migration `055_boundary.sql` |
| Spitze je Ebene: Der Kern misst die Werkzeuge jeder Ebene für sich (`peak_mb` je Satz) und meldet die größte als Spitze des Imports. Die 349 MB des Prüflaufs waren der Wert des ganzen Imports, in jede Zeile kopiert. Der Probelauf nennt ihn jetzt in der Zeile `Datei` und als `peak_mb` oben in `boundaries.json` | `processing/boundary_import.py`, `jobs/boundaries.py` |
| Aufräumen (F19): Nach einem Lauf ohne fehlgeschlagenen Satz, und wenn keine Zeile mehr `failed` steht, löscht die Hülle die Dateien jedes Satzes und Stands ohne Zeile, also nicht mehr in `boundaries.yaml`, und nennt ihre Zahl (auch im Log, nur die Zahl). Sonst bleiben sie. Eine Zeile `pending`, auch eine ohne Hash, behält ihre Dateien. Als Satz gilt ein Präfix `<satz>/<stand>/` mit `tiles.pmtiles` oder `keys.json`; es gehört dann ganz dem Bau wie beim Neubau. Präfixe ohne diese Dateien und Schlüssel anderer Form findet die Hülle nicht und löscht sie nie. Der Stand wird als ISO-Datum gelesen, unabhängig vom DateStyle. Verweigert der Speicher das Aufräumen, endet der Bau mit Exit-Code 1 und nennt nur die Klasse | `objectstore/reference.py` (`stored_boundaries`), `jobs/boundaries.py` (`remove_stale`) |
| Der Block `a21-grenzen` verlangt `boundary-pins.json` nicht mehr, weil der Stand jetzt einen Hash hat | §15.5 |

Die Schweiz ruht bis A21e (F17), die älteren Stände 2019, 2023, 2024, 2008 und 1998 ebenso (F14, F20). F21 = 1:
`terms.yaml` bleibt. F22: Der Vermerk trägt „(Daten verändert)“. Keine Frage zu A21a offen.

## 16. A21b: Tabellen lesen (Stand 18.12.2026)

### 16.1 Umsetzung PR 1

Alles im Worker-Kern als reine Funktionen (kein Postgres, kein Objektspeicher, kein Abruf; `test_table_import_is_pure.py`
hält das). Die Hülle im Worker (Datei holen, Block schreiben) kommt mit A21c.

| Teil | Ort |
|---|---|
| Zelle mit Zustand statt `NaN`: `value`, `zero`, `confidential`, `not_applicable`, `unreliable`, `missing`, `text` und Vermerke `p r s e`; Dezimalzeichen je Spalte aus den Zellen bewiesen (nicht geraten); Formeln (`=…`) bleiben Text; Einheit aus Klammer, „in …“ oder GENESIS `CODE__Label__Einheit`; Zeitpunkt aus Jahr, Datum, Monat (§5.4) | `earthx/processing/table_cells.py` |
| Raster zur Tabelle: Vorspann, mehrzeilige Köpfe (Zellen nach rechts nur bei gleichem Pfad darüber), Fuß (`___`, `Stand:`, `©`, `Zeichenerklärung`, alleinstehende Fußnoten), Summenzeilen, Schlüsselspalte (≥ 10 verschiedene Schlüssel, ≥ 90 % gültig; verlorene führende Null nur mit Kopfhinweis oder als linkeste Spalte), breit, breit über die Zeit, lang, GENESIS-Tabellenausgabe und Flat-File (`_Code`/`_Label`), Schlüssel und Name in einer Zelle, Namenspfad ohne Schlüssel; Grenzen (50 MB, 1 Mio. Zeilen, 500 Spalten, 5 Mio. Zellen, 30 Messgrößen, 50 Zeitpunkte) | `earthx/processing/table_layout.py` |
| CSV: UTF-8 mit/ohne BOM, sonst cp1252; UTF-16 und NUL als `encoding`; HTML, XML, JSON, ZIP, PDF, gzip als `not_a_table`; Trenner `;` `,` Tab `\|` nach eigener Zählung | `earthx/processing/table_csv.py` |
| Schlüssel und Gebietsstand: `key_cell` (DE: ARS 2/3/5/8/9/12 Stellen, AGS; CH: BFS-Nummer), Reparatur der führenden Null (4→5, 7→8, 11→12 Stellen; einstellig nie), Namen normalisiert, `stated_stands` (F15), `match_regions` gegen die gebauten Sätze: die Notizen `no_region_key`, `key_duplicate`, `no_boundaries`, `stand_unclear`, **`stand_missing`**, `too_few_areas`, `keys_unmatched`, `names_ambiguous` | `earthx/processing/table_keys.py` |
| Klassen: Quantile, Fisher-Jenks (exakt bis 3000 verschiedene Werte, darüber gewichtet gruppiert, `exact=False`), gleiche Abstände, divergierend um 0; `rounded_bounds` nur für die Anzeige | `earthx/processing/table_classes.py` |
| Probe-Hülle ohne Schreiben (§16.4) | `earthx/jobs/table_trial.py` |
| Synthetische Tabellen (Schlüssel `99…`, ein Land, das es nicht gibt): Destatis-Tabellenausgabe, Bayern (cp1252, Schlüssel und Name in einer Zelle), Sachsen (Flat-File), IT.NRW, BFS-Art, von Excel (führende Null verloren), lang | `tests/fixtures/display/table/`, `tests/earthx/processing/tables.py` |

Tests: Zellen, CSV, Raster, Schlüssel und Stand, Klassen, Reinheit, Hülle der Probe; Fehlerfälle: HTML statt CSV,
Formel-Injektion als Text, abgeschnittener Kopf, Zeichen in jeder Spalte, falsche Kodierung, Summenzeile, doppelter
Schlüssel, leere Spalte, Bombe von Zeilen, verlorene Null ohne Treffer (wird nicht repariert), Tabelle mit Gebietsstand,
den es nicht gibt (`stand_missing`, nie eine falsche Zuordnung).

**Stand gegen 31.12.2025 (Auftrag):** Gebaut ist nur dieser Stand. Eine Tabelle, die einen anderen Gebietsstand nennt
(Datum nach F15 abgebildet), endet als `stand_missing` mit dem verlangten Datum in `wanted`, selbst wenn alle Schlüssel
auch im Satz 2025 stünden. Nennt sie nichts, „jeweiligen Gebietsstand“ oder „Stand: JJJJ“ (Zeitpunkt der Werte), wählt der Kern den Stand mit den meisten
Treffern (§3.4); mit einem Satz heißt das 2025, sofern 90 % der Schlüssel treffen.

**Abweichungen vom Plan:**
- Trenner nach eigener Zählung statt `csv.Sniffer` (der Sniffer rät bei Köpfen mit Texten falsch).
- Fisher-Jenks ab 3000 verschiedenen Werten gewichtet nach verschiedenen Werten (`exact=False`), damit 11 000 Gemeinden
  in unter einer Sekunde klassiert sind; darunter exakt.
- Dass `-` als `0` gilt (§5.4), schaltet nur „GENESIS in DE“ ein (Tabellencode, Wort „GENESIS“ oder „Zeichenerklärung“).
  Ob das für Bayern und IT.NRW stimmt, war F24 (= 1: Strich ist 0 nur bei Destatis-Zeichenschlüssel).
- Der Schlüssel „CH“ nimmt nur BFS-Nummern; Kantonskürzel und die Sätze der Schweiz kommen mit A21e.
- PR 1 hat rund 1 600 Zeilen Code und rund 1 000 Zeilen Tests und Fixtures, nicht 500 (Richtwert 400). Grund: Heuristiken
  für vier GENESIS-Hosts und die Excel-Fehlerbilder; die Teile hängen aneinander (Raster ↔ Schlüssel ↔ Zeichen) und
  lassen sich ohne Tests nicht schneiden. Migration: keine.

### 16.2 Nicht gelesen in PR 1

XLSX (`openpyxl`, ZIP-Grenzen), PX und JSON-stat kommen in PR 2; XLS, ODS und SDMX ruhen (§5.1). Die Probe liest nur `.csv`.

### 16.3 Fragen an Otto

**Antworten (Otto, 18.12.2026):** F23 wie unten, F24 = 1, F25 = 1 (PR 2 nach dem Merge von PR 1, in neuer Sitzung von `main`).
Vor „fertig“ ein `reviewer`-Durchgang (Opus) über den ganzen PR (§16.5).

**F23 — „Gebietsstand JJJJ“ (Otto: F15 gilt; Nachträge 18.12.2026):** „Gebietsstand 2023“ und „GS 2023“ (Abkürzung desselben)
heißen 31.12.2022 (31.12. des Vorjahrs), mit dem Stand 31.12.2025 allein also bis A21e meist `stand_missing`, nicht
`stand_unclear`. „Stand: 2023“ ohne „Gebietsstand“ oder „GS“ nennt keinen Gebietsstand: Es ist der Zeitpunkt der Werte,
wie das Jahr im Titel („Kreise 2023“) oder „Bevölkerungsstand 2023“ (auch als eigene Kopfzeile oder Spalte). Tests für
alle Fälle in `test_table_keys.py`.

**F26 = keine Karte (Otto, 18.12.2026):** `stand_unclear` gibt es nur, wenn „Gebietsstand“ oder „GS“ ohne lesbaren Stand
steht („Gebietsstand unbekannt“, ein Tag, den es nicht gibt) oder die Tabelle zwei verschiedene Stände nennt. „Gebietsstand
31.12.“ ohne Jahr und „jeweiliger Gebietsstand“ gelten wie bisher als der Stand der Zeitpunkte (§3.4, Stand mit den
meisten Treffern).

**F24 — Strich als `0` oder als fehlend bei Bayern und IT.NRW:** Bei Destatis steht `-` für „nichts vorhanden“ (also 0).
1. Der Strich ist 0 nur, wenn die Quelle als Destatis-Zeichenschlüssel bekannt ist; die Kennung kommt je Host aus dem
   Harvest (A21c), bis dahin erkennt der Kern ihn am Tabellencode und am Wort „GENESIS“ **(Empfehlung)**.
2. Strich ist überall fehlend; keine falsche 0, aber Lücken bei Zählungen mit echter Null.
3. Strich ist überall 0 (BFS: `-` heißt dort „nicht verfügbar“).

**F25 — PR 2 (XLSX, PX, JSON-stat):**
1. Nach dem Merge von PR 1 in einer eigenen Sitzung von `main` aus **(Empfehlung)**: sonst stapelt er auf
   ungemergtem Code, und ein Review-Punkt zu PR 1 verschiebt seine Basis.
2. Sofort auf einem zweiten Branch, der auf PR 1 aufbaut.

### 16.4 Prüflauf `a21-tabellen` (Otto)

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 583 -Name a21-tabellen`
(Draft-PR von A21b PR 2; für PR 1 war es `-Pr 577`, Ergebnis in §16.6).

Der Block baut zuerst das Image `worker` des Branches (die Ausgabe des Baus steht nur im Fehlerfall im Protokoll, nicht in `tabellen-fixtures.txt`) und liest die Tabellen eines Ordners nur lesend: seit PR 2 `.csv`, `.xlsx`, `.px` und `.json` (der Leser wählt das Format nach den Bytes, eine `.px`-Datei gilt als Schweiz). **Lauf 1** nimmt die
synthetischen Fixtures des Repos und kein Postgres; der Block prüft, dass er jede Datei des Ordners nennt. **Lauf 2** entfällt, wenn neben dem Checkout kein Ordner
`earthx-tabellen` liegt; sonst liest er dessen Tabellen in diesen vier Formaten (deine eigenen Downloads, bis zu einigen Dutzend; der Ordner
bleibt unverändert, er ist schreibgeschützt eingehängt) und ordnet sie den **gebauten** Sätzen der lokalen Datenbank zu
(nur `SELECT`, in einer Sitzung `read_only`). Der Block ruft keine Quelle ab, schreibt nichts in Datenbank oder
Objektspeicher und braucht keine Migration. Die Ausgabe nennt Dateien nur mit Nummer (Reihenfolge nach Dateiname), dazu
Codes und Zahlen: keinen Schlüssel, keinen Namen, keine Adresse.

<!-- local-check:a21-tabellen -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('tabellen-fixtures.txt', 'tabellen-eigene.txt', 'fixtures.json', 'eigene.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$utf8 = New-Object System.Text.UTF8Encoding $false
$start = Get-Date
$repo = (Get-Location).Path
$fix = Join-Path $repo 'backend\tests\fixtures\display\table'
if (-not (Test-Path -LiteralPath $fix)) { throw 'Ordner der Fixtures fehlt' }
Write-Host 'Image worker bauen (Ausgabe nur bei einem Fehler) ...'
$build = docker compose build worker 2>&1
$codeBuild = $LASTEXITCODE
if ($codeBuild -ne 0) {
    $build | Select-Object -Last 30 | ForEach-Object { "$_" }
    throw "docker compose build worker endete mit Exit-Code $codeBuild"
}
Write-Host 'Lauf 1: synthetische Tabellen, nur Lesen ...'
$log1 = Join-Path $out 'tabellen-fixtures.txt'
docker compose run --rm --no-deps -T -v "${fix}:/in:ro" -v "${out}:/run" worker python -m earthx.jobs.table_trial --in /in --out /run --result fixtures.json --no-boundaries 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log1, $text + "`n", $utf8)
    $text
}
$code1 = $LASTEXITCODE
$own = Join-Path (Split-Path $repo -Parent) 'earthx-tabellen'
$code2 = 0
if (Test-Path -LiteralPath $own) {
    Write-Host 'Lauf 2: eigene Tabellen, Zuordnung zu den gebauten Grenzen (nur lesen) ...'
    $log2 = Join-Path $out 'tabellen-eigene.txt'
    docker compose run --rm --no-deps -T -v "${own}:/in:ro" -v "${out}:/run" worker python -m earthx.jobs.table_trial --in /in --out /run --result eigene.json 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
        $text = "$_"
        [System.IO.File]::AppendAllText($log2, $text + "`n", $utf8)
        $text
    }
    $code2 = $LASTEXITCODE
} else {
    Write-Host 'Kein Ordner earthx-tabellen neben dem Checkout: Lauf 2 entfaellt.'
}
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
Get-Content (Join-Path $out 'dauer.txt')
if (-not (Test-Path -LiteralPath $log1) -or (Get-Item -LiteralPath $log1).Length -eq 0) { throw 'tabellen-fixtures.txt fehlt oder ist leer' }
if ($code1 -ne 0) { throw "Lauf 1 endete mit Exit-Code $code1; Zeilen in tabellen-fixtures.txt" }
$tables = @(Get-ChildItem -LiteralPath $fix -File | Where-Object { @('.csv', '.xlsx', '.px', '.json') -contains $_.Extension.ToLower() }).Count
$named = @(Get-Content -LiteralPath $log1 | Where-Object { $_ -match '^Tabelle \d+:' }).Count
if ($named -ne $tables) { throw "Lauf 1 nennt $named Tabellen, im Ordner liegen $tables" }
if ($code2 -notin 0, 1) { throw "Lauf 2 endete mit Exit-Code $code2; Zeilen in tabellen-eigene.txt" }
```
<!-- /local-check -->

**Erwartung Lauf 1 für PR 1** (gemessen und bestätigt, §16.6; die Erwartung für PR 2 mit zehn Dateien steht in §16.7):
Exit-Code 0, sieben Zeilen `Tabelle 1` bis `Tabelle 7` (Dateien nach Name sortiert), jede gelesen, keine mit
`nicht gelesen`:

| Nr. | Datei | Layout | Gebiete | Messgrößen × Zeitpunkte | Zellen |
|---|---|---|---|---|---|
| 1 | BFS-Art | `wide_time`, Schlüssel `repairable` | 12 | 2 × 2 | `value` 46, `missing` 2 |
| 2 | Excel, Null verloren | `wide`, `repairable` | 12 | 1 × 1 | `value` 12 |
| 3 | Bayern | `wide`, `strict`, Gebietsstand `date` | 12 | 3 × 1 | `value` 36 |
| 4 | Destatis | `wide` GENESIS, `strict`, `date` | 13 (1 Zeile ohne Schlüssel) | 3 × 1 | `value` 34, `confidential`, `not_applicable`, `unreliable`, `missing`, `zero` je 1 |
| 5 | IT.NRW | `wide`, `strict`, `date` | 12 | 2 × 2 | `value` 48 |
| 6 | Sachsen (Flat-File) | `wide_time` GENESIS, `strict` | 12 | 2 × 2 | `value` 48 |
| 7 | lang | `long`, `strict` | 12 | 2 × 2 | `value` 48 |

Weicht eine Zahl ab, ist das ein Fehler des Bildes oder des Branches, nicht der Quelle.

**Erwartung Lauf 2** [A]: Die erste Zeile nennt die gebauten Sätze mit Stand und Zahl der Gebiete: `de-state 2025-12-31
(16)`, `de-district 2025-12-31 (400)`, `de-municipality 2025-12-31 (10949)`, falls sie lokal gebaut sind. Je Datei:
- Eine Tabelle, die den Stand 31.12.2025 nennt oder keinen Stand, und deren Schlüssel auf einer Ebene stehen:
  `Zuordnung: de-… 2025-12-31 über Schlüssel`, `Treffer` nahe der Zahl der Zeilen dieser Ebene, Zeilen einer anderen
  Ebene (Summenzeile Land, Deutschland) getrennt gezählt.
- Eine Tabelle mit anderem Gebietsstand, etwa 31.12.2023: `keine Karte stand_missing (verlangt 2023-12-31)`, 0 Treffer.
  Das ist gewollt (A21e bringt die Stände).
- Eine Tabelle mit „Gebietsstand JJJJ“ (z. B. 2023): `stand_missing (verlangt 2022-12-31)`, F15, ebenso „GS JJJJ“;
  „Gebietsstand“ oder „GS“ ohne lesbaren Stand: `stand_unclear` (F26); „Stand: JJJJ“ nennt keinen Gebietsstand (F23).
- Eine Tabelle ohne Schlüsselspalte, Namen eindeutig: `über Namen`; mehrdeutig: `names_ambiguous`.
- `not_a_table`, `encoding`, `layout_unknown`, `too_large`: die Datei ist keine CSV-Tabelle, hat eine unbekannte
  Kodierung bzw. ein Layout, das der Leser nicht erkennt. Bei `layout_unknown` bitte die Nummer der Datei nennen,
  dann sehe ich mir den Kopf an (du schickst ihn nicht; ich brauche nur die Struktur: Zahl der Kopfzeilen, Trenner, ob
  Schlüssel und Name in einer Zelle stehen).
- `keys_unmatched`: unter 90 % der Schlüssel treffen den gebauten Satz; häufig ein Gebietsstand nach 2025 oder eine
  falsche Ebene.

Was ich danach brauche: `tabellen-fixtures.txt`, `tabellen-eigene.txt` (falls Lauf 2 lief) und `dauer.txt`. Die
JSON-Dateien enthalten nur dieselben Zahlen.

### 16.5 Review (`reviewer`, Opus, 18.12.2026) und was daraus wurde

Befunde, belegt mit synthetischen Eingaben, und ihre Behebung (je mit Test):

| Befund | Behebung |
|---|---|
| Ein lesbarer Gebietsstand wurde `undated` oder um ein Jahr verschoben und die Tabelle landete im Satz 2025: Punkt am Satzende (`Gebietsstand 01.01.2023.`), Datum in Worten (`1. Januar 2023`), ISO (`2022-12-31`, `2026-06-30`) | Datum mit Wort und ISO werden gelesen; der Punkt am Satzende gilt nicht als Fortsetzung der Zahl; „März“ ist ein Monat; ein Tag, den der Monat nicht hat, ist kein Datum |
| Regex-Backtracking in Zellen mit Klammer (10 Zeilen, 1,2 MB: 137 s) | Klammer ohne Regex; Zellen über 64 Zeichen sind Text |
| Fußzeilen-Suche über Leerzeilen quadratisch; eine Leerzeile nach jeder Zeile schnitt 9 von 30 Gebieten still ab | `bisect`; geschnitten wird nur, wo die Zeilen danach höchstens eine Zelle haben (Fußnote, kein Wert) |
| `0.125` als 125 (Tausendergruppe mit führender Null) | eine Tausendergruppe beginnt nie mit 0 |
| Derselbe Grenzschlüssel in zwei Schreibweisen (`01001`, `010010000000`) zählte nicht als doppelt | `key_duplicate` auch nach der Zuordnung, ebenso für Namen |
| `_pick_stand` stürzte bei Tabelle ohne Zeitpunkt oder mit `31.02.` im Kopf ab | `_end_of` gibt `None`, der Gleichstand fällt auf den jüngsten Stand |
| Ein Absturz bei einer Datei beendete die ganze Probe | je Datei abgefangen; die Ausgabe nennt nur den Typ der Ausnahme (`crashed_…`) |
| Zellgrenze galt nicht für das Raster | Summe aller Zellen gegen `max_cells` schon beim Lesen |
| `inf` und 1e300 als Wert | über 1e15 oder nicht endlich ist Text |
| Gebietsnamen nicht bereinigt, `normal_name` quadratisch bei vielen `(` | `clean_label` (200 Zeichen, keine Steuerzeichen); Klammer ohne Verschachtelung |
| Tote Reste, ein falsch benannter Test, Log-Zeile mit drei Spalten, README zu den Schlüsseln | bereinigt |

Offen gelassen:
- **F26** ist entschieden (siehe oben): `undated` ist `stand_unclear`.
- **„GS“ als Abkürzung** steht auch für Grundschule: „Schüler an Grundschulen (GS) 2023“ wird als Gebietsstand 31.12.2022
  gelesen (also meist `stand_missing`), „(GS)“ ohne Jahr als `stand_unclear`, und beide nennen keinen Zeitpunkt. Es
  entsteht keine falsche Karte, aber ein Verlust; Mitnahme in die Probe von A21c.
- Formeln in Messgrößen-Namen (`=cmd|…`) bleiben stehen (bewusst, §5.4). Ein Export oder die Hülle in A21c muss sie
  escapen: vorgemerkt.

### 16.6 Ergebnis des Prüflaufs `a21-tabellen` (Otto, 18.12.2026, 15:08)

**Lauf 1** (Fixtures, ohne Postgres): Exit-Code 0, sieben Tabellen, keine mit `nicht gelesen`. Alle sieben Zeilen und
`fixtures.json` stimmen mit der Erwartung in §16.4 überein: Layout, Schlüsselform, Zahl der Gebiete (12, bei Destatis 13
mit einer Zeile ohne Schlüssel), Messgrößen × Zeitpunkte und Zahl und Zustände der Zellen (Destatis: `value` 34,
`confidential`, `not_applicable`, `unreliable`, `missing`, `zero` je 1); `Gebietsstand genannt: date` bei Bayern,
Destatis und IT.NRW, sonst `nein`. Gemessen mit demselben Stand wie in der Sitzung (die Zeilen sind Zeichen für Zeichen
gleich); der Lauf hat den Zeilenende-Fix und das Image des Branches erprobt.

**Lauf 2** (eigene Tabellen gegen die gebauten Grenzen) entfiel: Es gab keinen Ordner `earthx-tabellen`. Damit ist die
Zuordnung gegen die echten Sätze (16 Länder, 400 Kreise, 10 949 Gemeinden) und gegen echte GENESIS-Dateien noch nicht
erprobt, nur gegen synthetische Sätze. **Lauf 2 ist keine Bedingung für den Merge** (Otto, 18.12.2026): Echte Tabellen prüft die Probe von A21c (`a21-probe`,
§11). Der Block bleibt für den, der ein paar echte `.csv`-Tabellen in `..\earthx-tabellen` legt (je eine von Destatis,
Bayern, Sachsen und IT.NRW, auf Kreis- und auf Gemeinde-Ebene); die Ausgabe nennt keine Dateinamen.

**Nachtrag zum Block:** Das Protokoll `tabellen-fixtures.txt` enthielt vor den sieben Zeilen rund 830 Zeilen Ausgabe des
Image-Baus (`--build`). Seitdem baut der Block das Image vorher mit `docker compose build worker`, zeigt dessen Ausgabe nur
bei einem Fehler und startet den Lauf ohne `--build`. Dieser geänderte Block ist nicht gelaufen.

### 16.7 Umsetzung PR 2 (Stand 18.12.2026, Draft-PR [#583](https://github.com/oscipal/earthX/pull/583))

Wieder alles im Worker-Kern als reine Funktionen auf Bytes (kein Postgres, kein Objektspeicher, kein Abruf;
`test_table_import_is_pure.py` nennt die neuen Module). Alle drei Leser liefern dieselbe `Table` wie PR 1; Schlüssel,
Gebietsstand (F15, F23, F26), Zuordnung und Klassen bleiben die von PR 1.

| Teil | Ort |
|---|---|
| XLSX: Blätter, Zahlen, Datum, verbundene Zellen, Formeln als Text, Grenzen gegen Bomben | `earthx/processing/table_xlsx.py` |
| Würfel (PX, JSON-stat) zur Tabelle: Gebiet, Zeitpunkt, Messgrößen; Schlüssel je Schema | `earthx/processing/table_cube.py` |
| PX: `CODEPAGE`, Kopf, `DATA`, `TIMEVAL`/`TLIST`, `CONTVARIABLE` mit `UNITS` | `earthx/processing/table_px.py` |
| JSON-stat 2.0: `dataset` mit `id`, `size`, `dimension`, `role`, `value`, `status` | `earthx/processing/table_jsonstat.py` |
| Leser nach den Bytes, nicht nach dem Format, das ein Portal nennt | `earthx/processing/table_formats.py` |
| Zahl aus einer Mappe (`Number`): gilt als ihr Wert, gleich welches Dezimalzeichen die Spalte hat | `earthx/processing/table_cells.py` |
| Probe liest `.csv`, `.xlsx`, `.px`, `.json` | `earthx/jobs/table_trial.py` |
| Fixtures (synthetisch, Schlüssel `99…`, NUTS `ZZ…`, ein Land, das es nicht gibt): Kreise als XLSX, Gemeinden in Art des BFS als PX (ISO-8859-1), NUTS-3-Regionen in Art von Eurostat als JSON-stat | `tests/fixtures/display/table/`; die XLSX erzeugt `xlsx_kreise()` in `tests/earthx/processing/tables.py`, ein Test hält beide gleich |

**Zeichen und Fehlwerte je Format** (Zustände aus PR 1, §5.4):

| Format | Eingabe | Zustand |
|---|---|---|
| XLSX | Zahl | `value` (kein Dezimalzeichen zu raten) |
| XLSX | Text | wie eine Zelle einer CSV (§5.4, F24), Rückfall Dezimalkomma in DE, sonst Punkt |
| XLSX | Formel | `text`, der gespeicherte Wert wird nicht gelesen (F27 = 1) |
| XLSX | Fehler (`#N/A`), Wahrheitswert | `text` |
| PX | Zahl mit Punkt | `value` |
| PX | `"."` bis `"......"`, `"-"` | `missing` (Bedeutung legt der Herausgeber fest; Strich nach F24; F28 = 1) |
| PX | `DATASYMBOL1` bis `DATASYMBOL6`, `DATASYMBOLNIL`, `DATASYMBOLSUM` im Kopf | nicht ausgewertet; als `Table.symbols` behalten (Hauptsprache, höchstens 20, je 200 Zeichen), die Probe zählt und zeigt sie (F28 = 1) |
| PX | `"x"`, `"/"`, `"*"` | `not_applicable`, `unreliable`, `confidential` wie §5.4 |
| JSON-stat | Zahl | `value`; `status` `u` → `limited`, `p` → `provisional`, `r` → `revised`, `e` `s` `f` → `estimated` [S, Flags von Eurostat] |
| JSON-stat | `null` | `status` `c` → `confidential`, `z` → `not_applicable`, sonst `missing` |
| JSON-stat | Zahl mit `status` `c` oder `z` | `confidential` bzw. `not_applicable`, der Wert wird nicht gezeigt |
| JSON-stat | Text, `NaN`, über 1e15 | Text wie in einer CSV; `NaN` `missing`, zu groß `text` |

**Schlüssel nicht auf ARS/AGS festgelegt:** Ein Würfel nimmt als Gebiet die Dimension mit Rolle `geo`; hat keine diese
Rolle, eine, deren Name ein ganzes Wort für Gebiete trägt (`Gemeinde`, `Kanton`, `Kreis`, `geo`, `NUTS`) und keines für
eine Klasse von Gebieten (`Gemeindegrößenklasse`, `Kreistyp`, `Land use`, `Partner region`); ein Alter 1–99 oder `TOTAL`
hätte die Form eines Schlüssels. Eine Schweizer Nummer ist nur in einer Dimension der Gemeinden ein Schlüssel (Kantone
1–26 und Bezirksnummern haben dieselbe Form; Kantone kommen mit A21e). Die Schlüssel kommen aus den Beschriftungen, wenn die meisten mit einer Nummer beginnen (BFS:
`......0261 Zürich`; die Summe `Schweiz` hat dann keine, gleich welcher Code), sonst aus den Codes. Jeder Schlüssel hat
ein **Schema**: `DE` (ARS/AGS nach §3.1), `CH` (BFS-Nummer), `EU` (NUTS-Code wie `DE111`, `AT130`, nicht Aggregate wie `EU27_2020`, `EA20` oder Wörter wie `TOTAL`) oder das Land der
Quelle für andere Ziffern (z. B. `AT` für die GKZ). Das Schema steht in `Table.country`; zugeordnet wird nur gegen Sätze
desselben Schemas, heute also nur DE-Tabellen gegen DE 31.12.2025. Alles andere endet ohne Karte: `no_boundaries`
(kein Satz des Schemas) oder, wenn die Tabelle einen anderen Gebietsstand nennt, `stand_missing` wie in PR 1. Andere
Schemata und Summen (`EU27_2020`, `Schweiz`) zählen als Zeilen ohne Schlüssel.

**Grenzen gegen Rechenzeit und Speicher** (§5.5, wie PR 1) [M, in der Sitzung gemessen, nach dem Review §16.9]:

| Fall | Grenze | gemessen |
|---|---|---|
| XLSX, Blatt entpackt 1 GB, gepackt 1 MB | 200 MB entpackt, beim Lesen gezählt (die Größen im ZIP gelten nicht) | `too_large` nach 0,6 s |
| XLSX, Mitglied mit bzip2 oder LZMA (entpackt ganze Blöcke vor dem Zählen) | nur gespeichert oder Deflate | `xlsx_invalid` sofort |
| XLSX, viele Mitglieder; Zentralverzeichnis größer als angesagt | 1000 Mitglieder und 1 KB je Mitglied, aus dem Ende des ZIP, bevor `zipfile` das Verzeichnis liest; ZIP64 | `zip_too_large`, 1 Mio. Einträge sofort |
| XLSX, DTD, Entitäten, Tiefe über 32, kaputtes XML, Zellbezug `B0` | `defusedxml` mit `forbid_dtd`, eigene Tiefe | `xlsx_invalid` |
| XLSX, 10 Mio. Kinder in einer Zelle, einem Text oder den Zellformaten | 1000 Elemente je Zelle und Text, 64 000 Zellformate | `xlsx_invalid` nach 0,01–0,2 s |
| XLSX, Elemente insgesamt | dreimal die Zellgrenze (15 Mio.) | 10 Mio. leere Elemente: gelesen nach 40 s; darüber `too_large` |
| XLSX, ein langer gemeinsamer Text in vielen Zellen | 32 767 Zeichen je Zelle (Grenze von Excel), alle Texte des Rasters zusammen 50 MB, kopierte Verbünde eingeschlossen | 1000 Zellen mit 4 MB Text: gelesen, 4,3 s, 540 MB |
| XLSX, Zelle `XFD1` oder Zeile 2 Mio. mit Wert | 500 Spalten, 1 Mio. Zeilen, 5 Mio. Zellen (alle Blätter zusammen); leere Zellen zählen nicht | `too_large` |
| XLSX, 10 000 Verbünde über das ganze Blatt | Bereich über 10 000 Zellen bleibt unverändert, doppelte zählen einmal; Zahlen werden nicht kopiert | gelesen, 1,7 s |
| XLSX, Makro (`vbaProject.bin`) als Bombe, auch als Blatt verlinkt | nur `.xml`-Teile werden geöffnet | gelesen bzw. `xlsx_invalid` |
| XLSX, 11 000 Gemeinden × 10 Merkmale | | 3,1 s |
| XLSX, 5 Mio. Zahlzellen (9,6 MB) | | 51 s, 783 MB (vor dem Review 2,8 GB) |
| JSON, eine Million verschachtelte Klammern | Pythons Parser (`RecursionError`) | `json_invalid` nach 0,01 s |
| JSON, 45 MB aus leeren Listen | 100 000 Objekte und Listen, auf den Bytes gezählt | `too_large` nach 0,07 s |
| JSON-stat `size` 100 000 × 100 000, 25 Dimensionen | Produkt gegen 5 Mio. Zellen, höchstens 20 Dimensionen, vor jedem Wert | `too_large` sofort |
| JSON-stat, 5 Mio. Werte (25 MB) | | gelesen, 5,8 s unter Speichermessung, Spitze 190 MB |
| PX, 3000 × 3000 Ausprägungen | Produkt vor `DATA` | `too_large` sofort |
| PX, Text aus 400 000 Stücken (1,6 MB) | Stücke als Liste, am Ende verbunden; Einträge des Kopfs gegen die Zellgrenze | 0,3 s (vor dem Review 4,6 s, quadratisch) |
| PX, 5 Mio. Werte | | gelesen, 7,3 s unter Speichermessung, Spitze 70 MB |

Die langsamsten Fälle innerhalb der Grenzen (rund 40–60 s) liegen unter der Zeitgrenze der Hülle (A21c, 5 min); der
Speicher bleibt unter 2 GB (§5.5).

Gelesen wird je Würfel nur, was die Tabelle behält (30 Messgrößen, 50 Zeitpunkte, die Gebiete).

**Abweichungen vom Plan:**
- **Kein `openpyxl`** (§5.1 nennt es): Ein eigener Leser mit `zipfile` und `defusedxml` (seit A4 direkte Abhängigkeit,
  `requirements.txt`, Lizenz PSF-2.0) reicht für das, was gelesen wird, und hält die Grenzen selbst in der Hand
  (gezählte entpackte Bytes, Tiefe, Zellen; `openpyxl` liest gemeinsame Texte und Stile ohne solche Grenzen). Damit
  kommt **keine neue Bibliothek** dazu, `requirements.lock` bleibt unverändert. Gegenprobe in der Sitzung: eine mit
  `openpyxl` geschriebene Mappe (verbundener Kopf, Datum, Formel) liest der Leser richtig; `openpyxl` lag dafür nur im
  Scratchpad, nicht im Repo.
- **Formeln:** §5.1 sagt „Formeln nur mit gespeichertem Wert“, der Auftrag „Formeln bleiben Text“. Umgesetzt ist der
  Auftrag: Eine Formelzelle ist `text`, ihr gespeicherter Wert wird nicht gelesen (F27).
- **XLS** (alte Mappe): `not_a_table`, ODS `xlsx_invalid` (beide ruhen, F7).
- **Englische Wörter für die Art des Werts** (§5.3): `percentage` ist `rate`, `number`, `persons`, `inhabitants` sind
  `count` (Einheiten von Eurostat).
- **Die Probe liest `.px` als Schweiz**, die übrigen Dateien wie bisher mit `--country` (DE). In A21c kommt das Land aus
  der Quelle.
- **Größe:** rund 1 220 Zeilen Code (mit Docstrings) und rund 920 Zeilen Tests und Hilfen, nicht 400. Grund: drei Formate
  mit je eigenen Grenzen gegen Bomben und ein gemeinsamer Würfel-Baustein; sie hängen an `Table` und lassen sich ohne
  Tests nicht schneiden. Migration: keine.

**Nicht gelesen in PR 2:** XLS, ODS, SDMX (ruhen, §5.1); PX mit `KEYS` (dünn besetzte Daten, `layout_unknown`) und
weitere Sprachen einer PX-Datei (nur die Hauptsprache); JSON-stat außer `dataset` (Version 1, `bundle`, `collection`:
`json_shape`); Kantonskürzel als Schlüssel (A21e).

**Erwartung Lauf 1 für PR 2** [M: dieselbe Hülle in der Sitzung gegen die Fixtures gemessen]: Exit-Code 0, zehn Zeilen
`Tabelle 1` bis `Tabelle 10` (Dateien nach Name sortiert), jede gelesen, keine mit `nicht gelesen`. Die sieben CSV
behalten ihre Zahlen aus §16.4; durch die Sortierung rückt `long_kreise.csv` von 7 auf 8. Seit dem Nachtrag
(§16.8, nach Ottos Prüflauf) nennt jede Zeile nach der Schlüsselform das Schema (`Schlüssel strict DE`, `strict CH`,
`strict EU`), und unter Tabelle 9 steht eine zweite Zeile `Zeichen im Kopf (nicht ausgewertet): 2: DATASYMBOL2 "Angabe
nicht verfügbar (synthetisch)"; DATASYMBOLNIL "Keine Angabe (synthetisch)"`. Der Block zählt nur Zeilen, die mit
`Tabelle` beginnen.

| Nr. | Datei | Layout | Gebiete | Messgrößen × Zeitpunkte | Zellen |
|---|---|---|---|---|---|
| 1 | `bfs_gemeinden.csv` (§16.4 Nr. 1, als DE gelesen) | `wide_time`, `repairable DE` | 12 | 2 × 2 | `value` 46, `missing` 2 |
| 2 | `excel_lost_zero.csv` | `wide`, `repairable DE` | 12 | 1 × 1 | `value` 12 |
| 3 | `genesis_bayern_gemeinden.csv` | `wide`, `strict DE`, `date` | 12 | 3 × 1 | `value` 36 |
| 4 | `genesis_destatis_kreise.csv` | `wide` GENESIS, `strict DE`, `date` | 13 (1 Zeile ohne Schlüssel) | 3 × 1 | `value` 34, `confidential`, `not_applicable`, `unreliable`, `missing`, `zero` je 1 |
| 5 | `genesis_nrw_gemeinden.csv` | `wide`, `strict DE`, `date` | 12 | 2 × 2 | `value` 48 |
| 6 | `genesis_sachsen_kreise_flat.csv` | `wide_time` GENESIS, `strict DE` | 12 | 2 × 2 | `value` 48 |
| 7 | `jsonstat_eurostat_nuts.json` | `cube`, `strict EU` | 13 (1 Zeile ohne Schlüssel) | 1 × 2 | `value` 24, `confidential` 1, `missing` 1 |
| 8 | `long_kreise.csv` | `long`, `strict DE` | 12 | 2 × 2 | `value` 48 |
| 9 | `px_bfs_gemeinden.px` (als CH gelesen) | `cube`, `strict CH`, zwei Zeichen im Kopf | 12 (2 Zeilen ohne Schlüssel) | 2 × 2 | `value` 44, `missing` 3, `not_applicable` 1 |
| 10 | `xlsx_kreise.xlsx` | `wide`, `strict DE` | 12 | 3 × 2 | `value` 34, `confidential` 1, `text` 1 |

Der Block bricht ab, wenn Lauf 1 nicht so viele Tabellen nennt, wie im Ordner liegen. **Erwartung Lauf 2** wie §16.4;
dazu: eine `.xlsx` wie eine CSV derselben Tabelle; eine `.px` des BFS ohne gebaute Sätze der Schweiz `no_boundaries`;
eine `.json` von Eurostat (NUTS) `no_boundaries`.

### 16.8 Fragen an Otto (PR 2) und Entscheidungen

**Entschieden (Otto, 18.12.2026):**
- **F27 = 1:** Formeln in XLSX bleiben Text; ein gespeichertes Ergebnis wird nicht gelesen. So gebaut.
- **F28 = 1:** In PX sind `"."`, `".."`, `"..."`, `"...."`, `"....."`, `"......"` und `"-"` `missing`, bis A21c an
  echten Dateien des BFS zeigt, was gemeint ist. **Zusatz:** Bedeutungen der Zeichen im Kopf werden nicht ausgewertet,
  aber behalten (`Table.symbols`) und in der Probe `table_trial` gezählt und als Text ohne Werte gezeigt, damit A21c die
  Regel festlegen kann. Die Schlüsselwörter heißen in der Spezifikation des PX-Formats (Statistics Sweden)
  `DATASYMBOL1` bis `DATASYMBOL6` (die Punkte), `DATASYMBOLNIL` (der Strich) und zusätzlich `DATASYMBOLSUM` (Zeichen
  einer Summe aus Zellen mit verschiedenen Zeichen); gelesen wird jedes Schlüsselwort, das mit `DATASYMBOL` beginnt
  [A: aus der Kenntnis der Spezifikation; deren Seite ist aus der Sitzung nicht erreichbar, A21c prüft an echten
  Dateien]. Anmerkungen je Zelle (`DATANOTECELL`, `DATANOTESUM`) zählen nicht dazu. Der Text erscheint in einer Zeile,
  Links als `[Link]`.
- **H6 und H11** bleiben vorgemerkt (A21f, A21c), §16.9.

**Prüflauf `a21-tabellen` (Otto, 18.12.2026, Stand `067d986c`):** Lauf 1 nennt zehn Tabellen, Exit-Code 0, 102 s; alle
zehn Zeilen stimmen mit der Erwartung oben überein (Layout, Schlüsselform, Gebiete, Zeilen ohne Schlüssel, Zellen,
Gebietsstand). Lauf 2 entfiel (kein Ordner). Kein Eintrag zeigte ein Schema CH: Die Probe nannte das Schema nur, wenn es
vom gelesenen Land abwich, und die PX-Datei (Tabelle 9, BFS-Nummern) wird als CH gelesen. Seitdem nennt jede Zeile das
Schema; Tabelle 9 zeigt `strict CH`, eine neue Fixture war nicht nötig. Geändert seither: Ausgabe der Probe (Schema,
Zeile der Zeichen) und die Fixture `px_bfs_gemeinden.px` (zwei Zeichen im Kopf, eines in zweiter Sprache); Lauf 1 ist
neu zu messen.


**F27 — Formeln in XLSX:** Eine Formelzelle trägt meist auch ihr zuletzt gerechnetes Ergebnis.
1. Formel bleibt Text, das gespeicherte Ergebnis wird nicht gelesen; die Zelle hat keinen Wert **(Empfehlung, so
   gebaut; wörtlich dein Auftrag)**. Kein Wert, den die Datei über eine Formel behauptet; Verlust nur bei Summenspalten.
2. Das gespeicherte Ergebnis gilt als Wert, die Formel wird nie gerechnet (§5.1). Mehr Werte; ein gefälschtes Ergebnis
   ist aber so leicht wie jede andere Zahl der Datei.

**F28 — Punkte und Strich in PX:** In PX legt der Herausgeber in einer Anmerkung fest, was `"."` bis `"......"` heißen.
1. Alle Punkte und der Strich sind `missing` („No data“), bis die Probe von A21c an echten Dateien des BFS zeigt, welche
   Bedeutung sie dort haben **(Empfehlung, so gebaut)**.
2. Wie bei Destatis: `.` ist `confidential`, `..` und `...` `missing`.

### 16.9 Review (`reviewer`, Opus, 18.12.2026) und was daraus wurde

Befunde, belegt mit synthetischen Eingaben (Reproduzierer in der Sitzung), und ihre Behebung (je mit Test):

| Befund | Behebung |
|---|---|
| B1: Mitglieder mit bzip2 oder LZMA entpacken ganze Blöcke, bevor das Budget zählt (2 KB → 2,3 GB, `MemoryError`) | nur gespeicherte und Deflate-Mitglieder, sonst `xlsx_invalid` |
| B2: ein gemeinsamer Text bis 200 MB in beliebig vielen Zellen und Verbünden (11 KB → `MemoryError`) | 32 767 Zeichen je Zelle; alle Texte des Rasters zusammen höchstens 50 MB, Kopien aus Verbünden eingeschlossen |
| B3: Unterbäume von Zelle, Text und Zellformaten ohne Grenze (40 KB → 1,1 GB) | 1000 Elemente je Zelle und Text, 64 000 Zellformate; Elemente insgesamt dreimal die Zellgrenze |
| B4: 10 000 gleiche Verbünde über das ganze Blatt, je 0,17 s | doppelte einmal; Bereiche über 10 000 Zellen bleiben unverändert |
| B5: PX-Kopf verband Textstücke quadratisch (1,6 MB: 4,6 s) | Stücke als Liste, ein `join`; Einträge des Kopfs zählen gegen die Zellgrenze |
| B6: `Gemeindegrößenklasse` mit Codes 01–11 wurde als Länder gelesen und dem Satz der Länder zugeordnet (falsche Karte) | Gebiet nur über ganze Wörter für Gebiete, nie mit `klasse`, `typ`, `gruppe`, `größe`, `art`, `partner`, `use` |
| S1: Mit Rolle `geo` (oft nur ein Land) wurde eine andere Dimension Gebiet; `TOTAL`, `EA20` galten als NUTS | gibt es die Rolle `geo`, gilt nur sie; NUTS ohne Wörter über drei Buchstaben und ohne Aggregate |
| S2: Codes 1–26 einer Dimension „Kanton“ wären BFS-Gemeindenummern (latent bis A21e) | Schweizer Nummern nur in einer Dimension der Gemeinden |
| S3: JSON-stat stürzte ab (`"²"` als Position, gemischter `index`, Ganzzahl mit 400 Stellen) | `json_shape` bzw. `text` |
| S4: Status `c` bei einem Wert als Text zeigte den Wert | `c` und `z` gehen jedem Wert vor |
| S5: 45 MB aus leeren Listen → 1,35 GB vor der Formprüfung | höchstens 100 000 Objekte und Listen, auf den Bytes gezählt |
| S6: `zipfile` las ein Verzeichnis mit 1 Mio. Einträgen, obwohl das Ende 1 nannte | Größe des Verzeichnisses aus dem Ende (1 KB je Mitglied); ZIP64 `zip_too_large` |
| S7: 5 Mio. Zahlzellen → 2,8 GB | `Number` ohne eigene Attribute, Zeilen als Listen: 783 MB; Elementgrenze |
| S8: Zeilennummern wirkten erst auf die nächste Zeile; `B0` überschrieb still die letzte Zeile | Zeile beim Anfang des Elements; ungültiger Bezug `xlsx_invalid` |
| H1, H2, H3, H4, H5, H7, H8, H9, H10 | §5.1 berichtigt; Docstrings; JSON mit führendem Leerraum und Arrays gehen an JSON-stat (`json_shape`); Wochen mit zwei Ziffern, `Q5` ist kein Zeitpunkt; `AREA_SHARE`; leere Zelle weit außen zählt nicht; nur `.xml`-Teile werden geöffnet; `ValueError` aus `read_grid` wird nicht mehr zu `xlsx_invalid`; Testnamen und Zeitgrenzen (5 s) |

Offen gelassen:
- **H6:** Die Zuordnung behandelt jedes Schema außer DE wie BFS-Nummern. Für `EU` und `AT` gibt es heute keinen Satz
  (`no_boundaries`); NUTS 0 bis 3 stehen in einer Tabelle nebeneinander. Mitnahme in A21f.
- **H11:** Die Probe liest `.json` als DE. Eine österreichische JSON-stat mit fünfstelliger GKZ hätte die Form deutscher
  Kreisschlüssel; es schützt nur die Schwelle von 90 %. In A21c kommt das Land aus der Quelle.

## 17. A21c: Harvest (Stand 20.12.2026, PR 1 gemergt, PR 2 im Bau)

- **Auftrag (Otto, 20.12.2026):** Tabellen von Statistikämtern ernten. Welche Einträge des Harvest Tabellen mit
  Gebietsschlüsseln sind (Format, Größe, Herausgeber); Abruf über `gateway` mit Takt je Adresse und den bestehenden
  Grenzen; Lesen mit den Lesern aus A21b im Worker unter dem gemeinsamen Deckel `EARTHX_DISPLAY_STORE_CAP_GB`; je
  Tabelle ein Block der Art `table` mit Zuordnung zu einem gebauten Grenzsatz oder einem Grund, warum nicht; Prüfblock
  für Ottos `local-check`, der an echten Tabellen aus dem Bestand zählt. Höchstens zwei Draft-PRs. Österreich und NUTS
  sind A21f (Otto, 19.12.2026), nicht Teil von A21c.
- **Stufe B**, Opus, high. §17.1–§17.4 sind der Stand vor den Antworten; was gilt, steht in §17.5, was gebaut ist, in
  §17.6. Der Code von PR 1 liegt im selben Draft-PR (wie M5-46).
- **Keine Quelle abgerufen** (`adr/0002`). Alles unten ist im Repo gelesen [P] oder abgeleitet [A].

### 17.1 Befund am Code seit dem Plan [P, `main` e286eb7]

| Thema | Stand | Folge für A21c |
|---|---|---|
| Block je Art (A23, Migrationen 057, 058) | Schlüssel `(dataset_id, art)` für Block und Prüfung; `art` ist der erste Teil von `kind`. Die Prüfungen von `art` kennen `table` schon (057), die von `kind` (042) nicht | Migration `060`: `kind` um `table`; dazu Grenzsatz und Stand am Block (§17.4). M5-46 PR 2 plant ebenfalls `060` (`check_tried_at`); wer später gemergt wird, nummeriert um |
| Nur Anzeigbares (A22) | `listed_visible: displayable`: ein Eintrag erscheint nur mit einem Block, den eine Route ausliefern kann (`listed_shown.py`) | Ein Tabellen-Block macht einen Eintrag erst mit A21d sichtbar (Route); bis dahin bleibt er unsichtbar, auch `published` |
| Warteschlange | liest nur `published` (`display_queue._ROWS`); ein Lauf nimmt je Eintrag einen Block, die Art, die am längsten nicht geprüft ist | Für F1 kommen Einträge in `not_geodata` dazu, gefiltert (§17.3, F30) |
| Probe einer Datei | `probe_vector_file`: ein `HEAD`, Fassung aus Adresse, `ETag`, `Last-Modified`, Größe (`vector_version`); Seite statt Datei `landing_page` | Vorlage für `table-file`; GENESIS siehe F32 |
| Auftrag | `earthx_display_import` (044): `done` verlangt Geometrieart, Zahl, Rahmen und Zoom; ein Faden (`DisplayImporter`) für alle Vektor-Importe, Kind `display_child` | Tabelle: `polygon`, Zahl der Gebiete mit Wert, Rahmen der getroffenen Gebiete, Zoom des Grenzsatzes [A]. Eigener Faden für `table-file` (§17.4) |
| Grenzen | gebaut nur DE 31.12.2025: Länder, Kreise, Gemeinden (§15.6). Schweiz ruht bis A21e (F17) | Jede Tabelle aus der Schweiz endet heute `no_boundaries` (F31) |
| Land der Quelle | `country` in `backend/catalog/sources/*.yaml` (`govdata` DE, `opendata-swiss` CH, `data-gv-at` AT) | `job.json` trägt das Land; der Leser bekommt es statt `--country` (vorgemerkt aus A21b: CSV in Art des BFS als CH; H11: JSON-stat aus AT nie als DE) |
| Leser | `table_formats.read_table(data, country=…)`, `table_keys.match_regions`, `table_classes` (A21b, reine Funktionen, keine neue Abhängigkeit) | Kern `processing/table_import.py` nimmt sie unverändert |
| Formeln in Namen von Messgrößen (§16.5) | bleiben Text | `values.json` ist JSON und wird als Text gezeigt; es gibt keinen Export (F12). Zu escapen erst mit einem Export |

### 17.2 Was der Prüfblock zählen soll (Auftrag) und was er nicht kann

Der Block `a21-probe` liest bei Otto die lokale Datenbank nur lesend, holt eine Stichprobe echter Tabellen über
`gateway` und liest jede mit den Lesern aus A21b in einem eigenen Prozess (Zeit, Spitze des Speichers). Er schreibt nichts
in Datenbank oder Objektspeicher und braucht keine Migration (wie `a21-grenzen`, `a14-probe`). Ausgabe nur mit Nummern,
Codes und Zahlen; keine Adresse, keine ID, kein Titel, kein Schlüssel, kein Gebietsname.

| Zahl | Zweck |
|---|---|
| Formate nach den Bytes, Größe, Herausgeber (nur Organisationen), Form der Adresse | Auftrag Punkt 1; §8.8 |
| `HEAD` je GENESIS-Host: Status, Medientyp, ob Größe, `ETag` oder `Last-Modified` kommen | F32 |
| Layout, Schlüsselform und Schema, Gebietsstand (genannt, Art) | Auftrag |
| Zuordnung gegen VG250 31.12.2025: Satz, Treffer, Zeilen anderer Ebene, Notiz (`no_region_key`, `keys_unmatched`, `stand_missing` …) | Auftrag; §3.2 |
| **„jeweiliger Gebietsstand“ und „Gebietsstand 31.12.“ ohne Jahr:** im ganzen Bestand nach Titel gezählt (je Ebene, jüngstes Jahr, ohne Download); in der Stichprobe je Tabelle und Zeitpunkt der Anteil der Schlüssel, die im Satz 2025 fehlen | vorgemerkt aus A21b (F26): wie oft der Stand „mit den meisten Treffern“ gewählt wird und wie oft er für ältere Zeitpunkte nicht passt |
| **„GS“ als Grundschule** (§16.5): Titel mit „(GS)“ oder „Grundschul“ neben „GS“ | ob die Abkürzung Tabellen verliert |
| **Zeichen im Kopf von PX** (`DATASYMBOL…`, F28) an Dateien des BFS: Schlüsselwort und Text, gezählt | Regel als Frage für A21e |
| Zeit und Spitze des Speichers je Tabelle, größte und Summe | §5.5 (5 min, 2 GB) |

**Grenze der Zählung [A]:** Was „falsch läge“, misst der Block nur an Schlüsseln, die im Satz 2025 fehlen (aufgelöste
Gemeinden). Eine Gemeinde, die eine andere aufgenommen hat, behält ihren Schlüssel und trifft, obwohl ihre Fläche für
ältere Zeitpunkte nicht stimmt. Das zeigt erst ein älterer Stand (A21e).

### 17.3 Schnitt (Vorschlag) und Fragen

| PR | Inhalt |
|---|---|
| **PR 1** (dieser Draft-PR) | Plan (dieser Abschnitt); nach den Antworten: Profil `table-file` (CSV, XLSX, PX, JSON-stat; nicht XLS, ODS, SDMX nach F7), Warteschlange mit `not_geodata` (F1, F30, F31, F33), Probe (F32), Migration `060` (§17.4), Auftrag in `earthx_display_import`, Zählung in `anzeige.md`, Notizen in `docs/harvest/befunde.md`, Nachtrag `adr/0033` §5/§8.5 und `geo_display_kinds: [table]` in `geodata.yaml` (Otto prüft mit `-Classify`), **Prüfblock `a21-probe`** (F29, F34) |
| **PR 2** (zweiter Branch nach dem Merge von PR 1) | Faden und Kind im Worker, Kern `processing/table_import.py` (Lesen, Schlüssel, Stand, Klassen, Dichte, `values.json`, `result.json`), Upload unter dem Deckel, Prüfung §8.4, Übernahme als Block, Geo-Signal (F1) im Lauf und im Bericht, Nachprüfung §8.7; Messung des Kinds im Prüflauf. Abweichungen der echten Dateien aus `a21-probe` (§5.6) behebt PR 2 |

**F29 — Wann läuft der Prüfblock?**
1. In PR 1, ohne die Hülle: dieselben Leser in einem Prozess je Tabelle mit Zeit und Speicher. Die Zahlen liegen vor dem
   Bau der Hülle vor; Abweichungen der echten Dateien und die Frage zu den Zeichen in PX kommen so früh **(Empfehlung)**.
2. Wie §11: in PR 2 mit Hülle und Kind; die Zahlen kommen erst mit dem letzten PR von A21c.

**F30 — Welche `published`-Einträge kommen in die Warteschlange?** §8.1 filtert nur `not_geodata` (Statistikamt und
Ebene im Titel). `published` mit Tabelle sind 20 299 (govdata) und 1 824 (opendata.swiss), davon mit Ebene im Titel 557
und 130 (§2.5).
1. Beide Zustände nur mit Ebene im Titel, für die ein Satz gebaut ist (Gemeinden, Kreise, Länder); `not_geodata`
   zusätzlich nur Statistikämter (F1). Umfang in DE unter 4 800 Einträge (§2.5). Der Prüfblock zählt an 10 `published` ohne
   Ebene, ob Option 2 sich lohnt **(Empfehlung)**.
2. Alle `published` mit Tabelle, `not_geodata` wie F1: rund 20 000 Abrufe mehr, die meisten vermutlich
   `no_region_key` [A].
3. Nur Statistikämter, in beiden Zuständen, mit Ebene im Titel.

**F31 — Länder ohne gebauten Grenzsatz (heute die Schweiz):**
1. Die Warteschlange nimmt nur Einträge aus Ländern mit einem gebauten Satz (`earthx_boundary_set`, `built`); die Schweiz
   kommt mit A21e von selbst dazu. Der Prüfblock liest trotzdem einige PX des BFS für die Zeichen im Kopf
   **(Empfehlung)**.
2. Auch die Schweiz; jede Tabelle endet `no_boundaries`: rund 380 Abrufe ohne Karte mit F30 = 1, rund 1 400 mit den PX
   ohne Ebene.

**F32 — Abruf von GENESIS-Oberflächen** (Form `genesis`; sie erzeugen die Tabelle beim Abruf). §8.2 lässt die Probe die
Datei laden (Fassung = Hash des Inhalts), §8.8 rechnet mit einem Download je Eintrag; beides zusammen ergäbe zwei, weil der
Worker die Datei selbst noch einmal holt (B9: kein Weg von `discovery` zum Kind).
1. Probe wie bei jeder Datei mit einem `HEAD`; der Import lädt einmal. Weil eine erzeugte Tabelle keine Fassung ohne
   Inhalt hat, macht die Nachprüfung alle 30 Tage einen neuen Import (§8.7). Der Prüfblock zählt, was `HEAD` an den fünf
   Hosts liefert **(Empfehlung)**.
2. Wie §8.2: Die Probe lädt die Datei, der Import lädt sie noch einmal; zwei Downloads je neue Fassung, keiner bei
   gleicher.
3. Keine Probe für `genesis`; Fassung aus Adresse und Monat, der Import lädt einmal.

**F33 — PX und JSON-stat ohne Ebene im Titel** (§8.1 lässt das Otto in A21c prüfen): Nach F31 = 1 betrifft das nur JSON
aus DE (Regionalstatistik 357, ob JSON-stat, misst erst der Leser).
1. Dieselbe Regel wie CSV (Ebene im Titel); der Prüfblock zählt an JSON der Statistikämter, ob sie JSON-stat mit Gebiet
   sind **(Empfehlung)**.
2. PX und JSON der Statistikämter immer, auch ohne Ebene.

**F34 — Stichprobe des Prüfblocks** (§11 nannte `--max-files 20`):
1. Höchstens 60 Tabellen, geschichtet: je GENESIS-Host (Destatis, Regionalstatistik, Bayern, Sachsen, IT.NRW) 4, je
   Kreise und Gemeinden; 10 Titel mit „jeweiliger Gebietsstand“ oder „Gebietsstand 31.12.“ ohne Jahr; 10 `published`
   ohne Ebene (F30); 6 XLSX bzw. JSON der Statistikämter (F33); 6 PX des BFS (Zeichen, F31). Höchstens 8 je Host, eine
   Verbindung, Abstand nach `hosts.yaml`, mindestens 1 s (QS-4 F21), `robots.txt` gilt; Abbruch nach 20 min. Die Auswahl
   ist zufällig mit festem Startwert, damit ein zweiter Lauf dieselben Einträge nimmt **(Empfehlung)**.
2. 20 Tabellen wie §11, mindestens eine je GENESIS-Host.
3. 150 Tabellen: genauere Anteile, gut doppelte Last an den GENESIS-Hosts.

### 17.4 Entwurf für den Bau (gilt mit den Antworten, Einwände im PR)

- **Migration `060`:** `earthx_listed_display.kind` um `table`; Spalten `boundary_set` und `boundary_stand` (Pflicht für
  `table`, sonst leer), damit A21d die Kacheln und `catalog-load` die Suchfläche (§9) ohne die Wertedatei findet;
  dieselben zwei Spalten in `earthx_display_import` als Ergebnis. Additiv, mit Rückweg. *(Gebaut mit einer eigenen
  Tabelle `earthx_table_import` statt `earthx_display_import`, siehe §17.6, Abweichung 1.)*
- **Faden:** ein eigener Faden im Worker für Aufträge mit Profil `table-file` (der Vektor-Faden nimmt sie nicht), damit
  eine Tabelle von Sekunden nicht hinter einem Vektor-Import von 30 Minuten wartet. Gleiche Regeln wie A4: Takt des Hosts
  aus Postgres, Deckel vor jedem Auftrag (`store_full`), Kind ohne Datenbank und Speicher; die Schlüssel der gebauten
  Sätze legt die Hülle als Datei ins Arbeitsverzeichnis (§8.3).
- **Geo-Signal (F1):** `classify` bleibt rein; der Lauf gibt ihm die Einträge mit bestandenem Tabellen-Block mit
  (`geo_display_kinds`). „Bestanden“ heißt Prüfung §8.4 bestanden und Block nicht verborgen, nicht schon freigegeben.
- **Ebene im Titel:** die Wörter aus `a21-bestand` (§2.2) an einer Stelle im Code, nur `municipality`, `district`,
  `state`; die übrigen Ebenen haben keinen Satz (A21f).
- **Statistikämter:** Liste `statistics_publishers` in `display_rules.yaml` mit den Namen aus §8.1, genau verglichen
  (klein, ohne Akzente); der Prüfblock zählt, welche Namen im Bestand treffen.

### 17.5 Antworten (Otto, 20.12.2026)

| Frage | Antwort | Folge |
|---|---|---|
| F29 | 1 | Prüfblock `a21-probe` schon in PR 1, mit denselben Lesern; Zeit und Spitzenspeicher je Tabelle |
| F30 | 1 | `published` nur mit Ebene im Titel (Gemeinden, Kreise, Länder); `not_geodata` zusätzlich nur von Statistikämtern |
| F31 | 1 | Nur Länder mit gebautem Grenzsatz (DE 31.12.2025). Der Prüfblock liest trotzdem einige PX des BFS für die Zeichen im Kopf. Österreich kommt mit A21f-AT (Statistik Austria), Europa mit A21f-EU (GISCO); dort nichts vorwegnehmen |
| F32 | 1 mit Zusatz | Probe per `HEAD`, der Import lädt einmal. Liefert der `HEAD` ein `ETag`, `Last-Modified` oder `Content-Length`, macht die Nachprüfung nach 30 Tagen erst einen `HEAD` und importiert nur bei Änderung; ohne solche Merkmale importiert sie alle 30 Tage neu. Der Prüfblock zählt je Host, welche dieser Header kommen. Grenzen der Anbieter nie umgehen; der Abstand kommt aus `hosts.yaml` |
| F33 | 1 | PX und JSON-stat nach derselben Regel wie CSV (Ebene im Titel) |
| F34 | 1 | Höchstens 60 Tabellen, geschichtet, höchstens 8 je Host, Abstand nach `hosts.yaml` (mindestens 1 s), Abbruch nach 20 min. Die Ausgaben gehen an Otto, nicht ins Repo; keine AOI, IDs, `href` oder signierten URLs |

Weiter (Otto, 20.12.2026): Migration `060` ist auch für M5-46 PR 2 geplant; wer später gemergt wird, nummeriert um.
Schnitt wie §17.3: PR 1 = #597 mit Code, PR 2 auf einem zweiten Branch nach dem Merge von PR 1; mehr als zwei PRs gibt
es nicht. Kein Force-Push, keine nachträglich geänderten Commits.

### 17.6 Umsetzung PR 1 (20.12.2026)

- **Art `table`:** `DisplayKind.TABLE`, Art `table` in `ARTS`, Profil `table-file` (CSV, TSV, XLSX, PX, PC-Axis,
  JSON-stat, JSON; nicht XLS, ODS, SDMX nach F7; `per_run` 200, `probe.max_bytes` 50 MB nach §5.5). Ein Tabellen-Block
  bleibt unsichtbar, bis A21d seine Route bringt (`listed_shown.NOT_YET_SHOWN`).
- **Migration `061`** (`061_table_import.sql`, Rückweg unter `down/`; `060` nahm M5-46 PR 2 mit #598, das zuerst gemergt wurde): `kind` um `table`; `boundary_set` und
  `boundary_stand` am Block, beide gesetzt oder beide leer, nur bei `table`, Pflicht für einen sichtbaren
  Tabellen-Block; neue Tabelle `earthx_table_import` (eine Zeile je Eintrag, Zustände wie 044, dazu `country`, Format,
  Satz, Stand, Zahlen der Zuordnung, Sekunden und Spitze des Speichers). Auf `main` liegt am 20.12.2026 als höchste
  Nummer `059`.
- **Warteschlange** (`display_queue`, `catalog/table_scope.py`): liest `published` und `not_geodata`; von einem
  verborgenen Eintrag nur die Tabelle, und nur, wenn der Herausgeber in `statistics_publishers` (`display_rules.yaml`)
  steht. Eine Tabelle geht, wenn ihr Titel eine Ebene nennt, für die im Land der Quelle ein Satz gebaut ist
  (`earthx_boundary_set`, `built`). Sonst: `published` stoppt mit `no_level` oder `no_boundaries` (gezählt unter
  „Gestoppt“), `not_geodata` wird nur gezählt (`tables_outside`: `not_statistics`, `no_level`, `no_boundaries`). Die
  Wörter der Ebenen sind die von `a21-bestand` (§2.2), an einer Stelle im Code. Von mehreren Tabellen eines Eintrags
  geht die erste in der Folge CSV, XLSX, PX, JSON-stat.
- **Probe** (`probe_table_file`): ein `HEAD`; Fassung wie bei Vektor-Dateien aus Adresse, `ETag`, `Last-Modified`,
  Größe. Notizen `http_<status>`, `not_a_table` (`html`, `pdf`), `too_large` (über 50 MB). Ohne `HEAD` (405, 501) oder
  ohne Merkmale bleibt nur die Adresse als Fassung; die Nachprüfung nach F32 baut PR 2.
- **Schritt** (`display_run`): Block mit Prüfung `import_pending`, Auftrag in `earthx_table_import` mit dem Land der
  Quelle (`sources/*.yaml`), das der Leser als Schema der Schlüssel nimmt (vorgemerkt aus A21b; behebt H11 für den
  Harvest). `anzeige.md`: „Tabellen-Importe“ und „Tabellen verborgener Einträge … nicht genommen“. Ohne Länder der
  Quellen geht keine Tabelle.

**Abweichungen vom Entwurf (§17.4, §8):**

1. **Eigene Tabelle `earthx_table_import` statt Profil in `earthx_display_import`.** 044 hat als Schlüssel nur
   `dataset_id`; ein Eintrag mit Vektor-Datei und Tabelle hätte eine Zeile für zwei Aufträge (A23 hat Block und
   Prüfung je Art getrennt, den Auftrag nicht). Die Tabelle trägt dazu ihre eigenen Ergebnisspalten (Satz, Stand,
   Treffer), die in 044 leer blieben.
2. **`statistics_publishers` nennt nur die Ämter in Deutschland** (Statistisches Bundesamt, Statistikamt Nord,
   Bayerisches Landesamt für Statistik, Information und Technik NRW, Statistisches Landesamt Sachsen, Hessisches
   Statistisches Landesamt). BFS, Liechtenstein, Zürich und Freiburg kommen mit ihren Sätzen (A21e); „Amt für
   Statistik“ allein wäre ohne Land mehrdeutig. Die Schreibweisen im Bestand sind ungeprüft: `a21-probe` zählt die
   Treffer je Name und nennt Organisationen mit „statist“ im Namen, die nicht treffen.
3. **Nächste Tabelle eines Eintrags (F11) nur am selben Host**, höchstens drei je Lauf: Die Höchstzahl je Host der
   Warteschlange rechnet mit dem Host der ersten Tabelle.
4. **Kein `GET` mit Range** (§8.2): Nach F32 = 1 fragt die Probe nur mit `HEAD`; eine Tabelle ohne Größe lädt der
   Import und bricht bei 50 MB ab.
5. **Nachtrag `adr/0033` und `geo_display_kinds` in `geodata.yaml` erst in PR 2:** Das Geo-Signal hängt an einem
   bestandenen Tabellen-Block (§17.4), und den gibt es erst mit dem Import aus PR 2. In PR 1 hätte der Schlüssel nichts
   zu tun.
6. **Ein Tabellen-Block ist in PR 1 nie fällig** (`due_blocks`): Er hat bis zum Import keine eigene Prüfung. Wäre er
   fällig, nähme er jedem anderen Block seines Eintrags den Platz, denn je Eintrag und Lauf ist nur ein Block fällig
   (A23). Diese Sperre hebt PR 2 auf, sobald der Import den Block prüft.
7. **`JSON` und `CSV` als Format überstimmen keine fremde Endung mehr.** Eine Tabelle, die über Format oder Medientyp
   erkannt wird, weicht der Endung einer anderen Form (`.geojson`, `.zip`, `.tif` …). Sonst würde aus einem GeoJSON mit
   Format `JSON` eine Tabelle.

Der Prüfblock nimmt den `Crawl-delay` aus `robots.txt`, den der `HEAD` in Stufe 1 liest, als Mindestabstand für Stufe 2
mit: Jedes Kind öffnet ein neues Gateway, das `robots.txt` erst beim Download liest.

**Bleibt für PR 2:** Faden und Kind des Imports im Worker unter dem Deckel `EARTHX_DISPLAY_STORE_CAP_GB`, Kern
`processing/table_import.py` (Klassen, Dichte, `values.json`), Prüfung §8.4, Übernahme in den Block (mit Satz und
Stand), Nachprüfung nach F32, Geo-Signal (F1, `geo_display_kinds`), Notizen in `docs/harvest/befunde.md`, Nachtrag
`adr/0033`. Abweichungen der echten Dateien aus `a21-probe` behebt PR 2.

Dazu kommen zwei Fragen aus dem Review, die PR 2 mit Optionen stellt, bevor es baut:
- `due_blocks`, `stack_rows`, `guard_checks` und `servable_sql` verlangen `e.state = 'published'`. Damit wird der
  Tabellen-Block eines verborgenen Eintrags (`not_geodata`, F1) nie geprüft, gestapelt oder gezeigt.
- `servable_sql` schließt die Art `table` nicht aus. In PR 1 greift das nicht, weil ein sichtbarer Tabellen-Block Satz
  und Stand braucht. A21d muss es vor der Route festlegen.

### 17.7 Prüfblock `a21-probe`

Läuft auf Ottos Rechner im Container des Workers (Stufe `worker`, mit seiner Speichergrenze), in zwei Schritten im
selben Container, wie `a14-probe` (§10a von A14):

1. **Bestand und Probe** (`earthx.discovery.table_trial_probe`): liest die lokale Datenbank nur lesend.
   - **Zählung nach Titel**, ohne Download, über alle `published` und `not_geodata` mit Tabelle: Ebene, ob die
     Warteschlange die Tabelle nähme, Gebietsstand des Titels je Ebene und jüngstem Jahr (`annual` = „jeweiliger
     Gebietsstand“ oder ein Tag ohne Jahr), „GS“ als Grundschule (`(GS)`, „Grundschul“) oder als Stand, Treffer je Name
     von `statistics_publishers` und bis zu 15 andere Herausgeber mit „statist“ im Namen.
   - **Herausgeber je Host eines Amts** (`www.landesdatenbank.nrw.de`, `www.statistik.sachsen.de`, GENESIS …):
     die fünf häufigsten Namen der Einträge mit einer Ressource dort, so geschrieben wie im Bestand.
   - **Stichprobe** von höchstens 60 Tabellen mit festem Startwert (`a21`), höchstens 8 je Host, die meisten aus dem,
     was die Warteschlange nimmt: GENESIS 16 (höchstens 4 je Host), Titel mit Stand ohne Jahr 8, XLSX oder JSON der
     Ämter 6 (F33), der Rest aus dem, was die Warteschlange nähme. Außerhalb der Warteschlange und in der Ausgabe so
     gekennzeichnet: `published` ohne Ebene 4 (F30). Die PX des BFS gibt es nur als Dienst, nicht als Datei; ihre
     Schicht ist entfallen (§17.8).
   - **`HEAD` je Tabelle** wie im Schritt, über `gateway`: eine Verbindung je Host, mindestens 1 s und der Abstand aus
     `hosts.yaml`, `robots.txt` gilt; je Host Status, Medientyp und welche von `ETag`, `Last-Modified`,
     `Content-Length` kommen (F32), Größe in KB. Die erste Tabelle jedes Hosts geht zuerst: Ruht ein Host, nennt die
     Ausgabe den Grund (seit PR 2 mit Wert, F39: `robots-503`, `robots-unreadable`, `crawl-delay-45`,
     `connect-failed`, `paused`, `crowded`, `address-busy`), seine übrigen Tabellen fallen weg, und andere derselben Schicht treten an ihre Stelle. Die Ruhe
     selbst bleibt. Antwortet ein Host zuerst mit einer Notiz (Seite, Umleitung), bleiben ihm höchstens 2 Tabellen.
     Höchstens 5 min und 90 `HEAD`.
2. **Lesen** (`earthx.jobs.table_harvest_trial`): jede Tabelle, die der `HEAD` durchließ, in einem eigenen Kind
   (`earthx.jobs.table_trial_child`): Download über `gateway` auf dem Takt des Hosts, mindestens im Abstand seines
   `Crawl-delay` (bis 30 s wird gewartet, nie aufgegeben; der erste einen Abstand nach dem `HEAD`), die Hosts im
   Wechsel, höchstens 50 MB und 5 min je Tabelle, Lesen mit den Lesern aus A21b im Schema des Landes der Quelle,
   Zuordnung gegen die gebauten Sätze (VG250 31.12.2025), bei mehreren Zeitpunkten je Zeitpunkt der Anteil der Zeilen
   mit Wert, deren Schlüssel im Satz fehlt (Grenze der Zählung: §17.2). Für jede gelesene Tabelle mit Ebene im Titel:
   Treffer je Zeile und die drei häufigsten Klassen der Nicht-Treffer (`level_mismatch`, `level_unbuilt`,
   `level_resting`, `key_length`, `not_in_set`; bei Namen `suffix`, `umlaut`, `ambiguous`, `absent`), ohne
   Gebietsnamen. Eine Datei, die der Leser ablehnt, wird nach ihrer Art benannt (`html`, `xml`, `json`, `text`,
   `empty` …); eine leere Antwort heißt `empty_file`. Sekunden (gesamt und nur Lesen) und Spitze des Speichers (`VmHWM` des Kinds). Beide Schritte
   zusammen brechen nach 20 min ab; was übrig ist, heißt „Zeit um“.

- **Schreibt nichts** in Postgres oder den Objektspeicher; braucht keine Migration dieses Branches. Die Entwürfe mit
  den Adressen liegen nur in `/tmp` des Containers und werden nach dem Lesen gelöscht.
- **Ausgaben** nennen Nummer der Stichprobe, Schicht, Host, Codes und Zahlen; Namen nur von Organisationen, die sich
  Statistikamt nennen; die Zeichen im Kopf von PX als Text (F28). Keine Adresse, keine ID, kein Titel, kein Schlüssel,
  kein Gebietsname; die Zeilen der einzelnen Anfragen des `gateway` bleiben heraus.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 597 -Name a21-probe
```

<!-- local-check:a21-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('a21-probe.txt', 'a21-probe-1.json', 'a21-probe-2.json', 'table-drafts.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Tabellen-Probe: erst Zaehlung und HEAD der Stichprobe, dann hoechstens 60 Tabellen je in einem Kind; hoechstens 20 min ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'a21-probe.txt'
$steps = 'python -m earthx.discovery.table_trial_probe --drafts /tmp/table-drafts.json --json /run/a21-probe-1.json && python -m earthx.jobs.table_harvest_trial --drafts /tmp/table-drafts.json --json /run/a21-probe-2.json --keep-drafts /run/table-drafts.json'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Tabellen-Probe endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'a21-probe.txt fehlt oder ist leer' }
foreach ($name in @('a21-probe-1.json', 'a21-probe-2.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

Erwartet: Zeilen „Bestand“ und „die Warteschlange naehme“, „Herausgeber an <Host>“, die
möglichen Tabellen je Schicht, je Tabelle eine Zeile des `HEAD` mit Host, Größe und Merkmalen (außerhalb der
Warteschlange gekennzeichnet), die Zählung je Host mit dem Grund einer Ruhe; dann „Grenzen“ (`de-state`, `de-district`,
`de-municipality` 2025-12-31) und je Tabelle eine Zeile mit Format, Schlüsselform, Gebietsstand, Zeit und Speicher,
darunter Treffer und Nicht-Treffer nach der Ebene des Titels und die Zuordnung oder ihr Grund; am Ende die Summen mit
„Was die Warteschlange naehme“ (Ziel: mindestens 15 gelesen mit Ebene) und „Nicht gelesene Dateien sehen aus wie“.
Dauer unter 20 min.

**Was ich danach brauche:** `a21-probe.txt`, `a21-probe-1.json` und `a21-probe-2.json`. Daraus folgen für PR 2: welche
Formate und Formen die Leser verfehlen (§5.6), ob die Namen der Ämter treffen (Abweichung 2), wie oft der Stand ohne
Jahr vorkommt und für ältere Zeitpunkte nicht passt (F26), welche Hosts Merkmale für die Nachprüfung liefern (F32), Zeit
und Speicher gegen §5.5, und die Zeichen im Kopf von PX als Frage für A21e.

#### 17.7.1 Erster Lauf (Otto, 20.12.2026 16:37, 706 s) und was sich danach geändert hat

Kein einziges Amt gelesen, die Zuordnung nicht geprüft; #597 so nicht gemergt. Befund und Änderung je Punkt:

1. **`crawl_delay` (GENESIS 8×, `opendata.schleswig-holstein.de` 3×):** Das Kind lud über den Download des
   Vektor-Imports, und der gibt bei einem `Crawl-delay` über 1 s auf, erst nach dem Download (A3 F11, die Regel der
   Kartenbilder). Eine Tabelle wird einmal gelesen und braucht diesen Takt nicht: Der Abruf der Tabelle wartet jetzt
   einen `Crawl-delay` bis zur Grenze des `gateway` (30 s) ab. Darüber lässt das `gateway` den Host ruhen, wie
   überall. Das `gateway` hält den Abstand zwischen zwei Anfragen des Kinds ein, Stufe 2 zwischen den Kindern
   (`Crawl-delay` aus dem `HEAD` als Mindestabstand). Der Import in PR 2 übernimmt das.
2. **`host_resting` (`www.regionalstatistik.de`, `www.landesdatenbank.nrw.de`):** Die Ruhe steht nicht in der
   Datenbank. Sie entsteht im `gateway` dieses Laufs, wenn `robots.txt` nicht lesbar ist (`429`, `5xx`, keine
   Verbindung, zu groß), einen `Crawl-delay` über 30 s verlangt, oder wenn die Adresse nach einem gescheiterten
   Verbindungsaufbau ruht. Sie gilt nur für diesen Lauf. Den Grund gab die Probe nicht aus; jetzt nennt sie ihn je
   Host. Ob die Ruhe berechtigt ist, zeigt erst dieser Grund im nächsten Lauf. Die Stichprobe fragt jetzt zuerst
   eine Tabelle je Host und ersetzt die Tabellen eines ruhenden Hosts durch andere derselben Schicht.
3. **Zuordnung nicht geprüft:** `wanted` ist in A21b der Stichtag, den eine Tabelle nennt und kein Satz hält, nicht
   die Ebene des Titels. Die Ebene gab Stufe 1 gar nicht weiter. Jetzt geht die Ebene des Titels in den Entwurf
   (`level`), und für jede gelesene Tabelle mit Ebene zählt Stufe 2 Treffer und Klassen der Nicht-Treffer. Die
   Stichprobe besteht zu 52 von 60 aus dem, was die Warteschlange nimmt. Ziel des nächsten Laufs: mindestens 15
   gelesene Tabellen mit Ebene im Titel (`queue.read_with_level` in `a21-probe-2.json`).
4. **PX des BFS:** keine in der Stichprobe. Die Schicht verlangt einen Eintrag eines Schweizer Herausgebers mit „BFS“
   im Namen und eine PX-Ressource. Die neue Zählung der Ressourcen des BFS nach Format und Endung zeigt, ob es solche
   Einträge im Bestand gibt. Die Schicht hat jetzt höchstens 4 Tabellen, von denen nur der Kopf gelesen wird.
5. **Ämterliste:** „Statistikamt Nord“ heißt jetzt so wie im Bestand: „Statistisches Amt für Hamburg und
   Schleswig-Holstein A.ö.R. (Statistikamt Nord)“ (159). „Information und Technik NRW“ und „Statistisches Landesamt
   Sachsen“ trafen nichts und sind herausgenommen. Ihre exakten Namen zählt der nächste Lauf je Host und trägt sie
   danach ein.
6. **GENESIS-Dateien mit 0,0 MB:** Die Ausgabe rundete auf zwei Stellen in MB, also ist alles unter 5 KB 0,0 MB.
   `Content-Length` kam bei allen acht. Jetzt steht die Größe in KB da. Liefert der Download 0 Byte, heißt das
   `empty_file`; lehnt der Leser eine Datei ab, nennt die Ausgabe ihre Art (`html`, `text` …). `Content-Length: 0`
   im `HEAD` liest der Schritt weiter als „Größe unbekannt“ (ein Skript, das keine Größe kennt).
7. **Kleineres:**
   - **`daten.transparenz.hamburg.de` antwortet auf `HEAD` mit 405:** F35 unten.
   - **`www.staedtebaufoerderung.info`:** Einträge mit Ebene im Titel und einer Ressource, die sich als CSV oder XLSX
     ausgibt, unter deren Adresse aber eine HTML-Seite liegt. Die Warteschlange nimmt sie auch; die Probe des Schritts
     macht daraus eine Notiz `not_a_table` ohne Block. In der Stichprobe hat ein Host, dessen erste Antwort eine
     Notiz ist, jetzt höchstens 2 Tabellen.
   - **`SyntaxWarning`** in `table_trial_probe.py`: Die SQL ist ein raw string.
   - **`published_no_level`:** höchstens 4 Tabellen, in der Ausgabe als „nicht Warteschlange“ gekennzeichnet.

**F35, Server ohne `HEAD` (Hamburg antwortet 405):**
1. Wie jetzt: Fassung nur aus der Adresse; der Import lädt einmal, die Nachprüfung importiert nach 30 Tagen neu (F32
   „ohne Merkmale“). Keine zusätzliche Anfrage. **(Empfehlung)**
2. `GET` mit `Range: bytes=0-0`: eine Anfrage, liefert oft `ETag` und Größe (`Content-Range`); die Nachprüfung
   könnte dann ohne Import entscheiden.
3. Probe überspringen und gleich importieren.

**Antwort F35 (Otto, 20.12.2026): Option 1.** Antwortet ein Server auf `HEAD` mit 405 oder 501, fällt die Probe aus;
die Fassung wird aus Adresse und Monat bestimmt, der Import lädt einmal, die Nachprüfung importiert alle 30 Tage neu.
Kein `GET` mit `Range`, auch nicht als Ersatz für `HEAD`. PR 1 bestimmt die Fassung ohne Merkmale noch aus der
Adresse allein (`judge_table_head`); den Monat nimmt PR 2 mit der Nachprüfung nach F32 dazu, für Tabellen ohne
`HEAD` und für solche, deren `HEAD` weder `ETag` noch `Last-Modified` noch eine Größe nennt.

### 17.8 Zweiter Lauf von `a21-probe` und Fragen für PR 2 (Otto, 20.12.2026)

**Befund (Otto, 20.12. 17:18, 284 s):** PR 1 reicht so. Erste Treffer: zwei Gemeindetabellen des Statistikamts Nord mit
1104 und 1098 von 1106 Zeilen. Einen neuen Prüflauf für PR 1 gibt es nicht.

**Noch in PR 1:**
- **`statistics_publishers`** um die exakten Namen ergänzt, die der Lauf je Host gezählt hat: „Information und Technik
  Nordrhein-Westfalen“, „Landesdatenbank NRW“, „Statistisches Landesamt des Freistaates Sachsen“, „Statistische Ämter
  des Bundes und der Länder“. Einträge ohne Herausgeber (an `www.regionalstatistik.de` „-“, 315) nimmt die Warteschlange
  nicht über ihren Host auf.
- **PX des BFS:** Der Lauf fand sie nur als Dienst (`SERVICE`, `px`, 1405), nicht als Datei. **Der PX-Teil von F31
  entfällt;** die Schicht `bfs_px`, das Lesen nur des Kopfs und die Zählung der Ressourcen des BFS sind aus dem Block
  genommen. Die Zeichen im Kopf (F28) bleiben eine Frage für A21e, wenn die Dienste des BFS angebunden werden.

**Was `level_resting` heißt (438 Zeilen):** Eine Zeile, deren Schlüssel nach seiner Form eine Ebene nennt, für die es
absichtlich keinen Grenzsatz gibt: ein **Regierungsbezirk** (3 Stellen, oder ein ARS mit Stelle 3 ungleich 0 und sonst
Nullen) oder ein **Gemeindeverband** (9 Stellen, oder ein ARS mit Stellen 6–9 ungleich 0 und den letzten drei 000),
etwa ein Amt in Schleswig-Holstein oder eine Verbandsgemeinde. Beide Ebenen sind A21f. In Gemeindetabellen stehen
solche Zeilen meist als Zwischensummen zwischen den Gemeinden; sie sind kein Fehler der Zuordnung, sondern eine andere
Ebene in derselben Tabelle. `level_mismatch` heißt dagegen: eine gebaute Ebene, aber nicht die des Titels (etwa ein
Kreis in einer Gemeindetabelle).

**Fragen für PR 2** (Prüfblock von PR 2 zählt, was die Antworten brauchen; Ausgaben wie §17.7, ohne Inhalt der Zellen):

**F36, GENESIS-CSV (5 von 8 `no_region_key`, „sieht aus wie text“):** Der Leser nimmt das Trennzeichen aus den Zeilen
der ersten 64 KB mit gleich vielen Feldern, lässt den Vorspann mit weniger Feldern liegen und sucht eine Spalte mit
Schlüsseln. Warum er bei GENESIS keine findet, zeigt der Lauf nicht.
1. Der Prüfblock gibt je abgelehnter GENESIS-Datei nur die Form aus: Trennzeichen, Zeilen des Vorspanns, Verteilung
   der Feldzahl, Zeile und Spalte der ersten Zelle mit Schlüsselform, ob Schlüssel und Name in einer Zelle stehen
   (`01001 Flensburg`), Zeilen der Fußzeile (`__________`, `©`). Danach synthetische Fixtures dieser Form und die
   Regel im Leser. **(Empfehlung)**
2. Gleich Regeln nach der Beschreibung des GENESIS-Formats einbauen (Schlüssel und Name in einer Zelle trennen,
   Fußzeilen ab der Trennlinie abschneiden), ohne Zählung.
3. Die GENESIS-Tabellen über die Schnittstelle als Flat-File laden statt als Tabellen-CSV (andere Adressen; Zugang und
   Grenzen der Schnittstelle entscheidet Otto).

**F37, doppelte Schlüssel (`key_duplicate` bei 4 von 9 Tabellen):** Der Leser zählt einen Schlüssel, der für einen
Zeitpunkt und eine Messgröße zweimal kommt, und die Zuordnung lehnt die Tabelle ab.
1. Der Prüfblock ordnet die Wiederholungen je Tabelle einer Ursache zu: eine weitere Textspalte unterscheidet sie
   (Untergliederung wie Geschlecht oder Alter), eine Spalte mit Jahren (Zeitpunkte, die der Leser nicht als Zeit
   erkannt hat), gleiche Werte (Kopie) oder eine Zeile „insgesamt“ (Summe). Danach macht der Leser aus einer
   unterscheidenden Spalte eine Dimension, die Messgröße wird je Ausprägung geteilt, und „insgesamt“ ist die
   Voreinstellung; eine Ursache, die er nicht kennt, bleibt `key_duplicate`. **(Empfehlung)**
2. Den ersten Wert je Schlüssel nehmen (einfach, aber oft der falsche).
3. `key_duplicate` bleibt ein Grund, die Tabelle wird nicht gezeigt.

**F38, XLSX des Statistikamts Nord (4 von 8 `no_region_key`):** Der Leser liest die sichtbaren Blätter der Reihe nach
(höchstens 20); das erste mit einer Spalte von Schlüsseln gewinnt, sonst das erste, das sich nach Namen liest. Bei den
vier fand er in keinem Blatt eine solche Spalte.
1. Der Prüfblock gibt je abgelehnter Mappe und Blatt nur die Form aus: Zeilen, Spalten, Zeilen des Kopfs bis zur
   ersten Datenzeile, ob eine Spalte Schlüsselform hat (auch als Zahl ohne führende Null oder mit Leerzeichen),
   verbundene Zellen im Kopf. Danach die Regel für Blatt und Kopf. **(Empfehlung)**
2. Jedes Blatt lesen und das mit den meisten Treffern gegen den Grenzsatz nehmen.
3. Blätter mit Namen wie „Inhalt“, „Impressum“, „Erläuterungen“ überspringen und sonst wie bisher.

**F39, `robots.txt` bei `www.regionalstatistik.de` und `www.landesdatenbank.nrw.de`:** Ein Verbot gilt; über einen
`Crawl-delay` über 30 s entscheidet Otto nach dem Lauf von PR 2. Offen ist nur, wie der Block den genauen Grund liest.
1. Das `gateway` gibt den Grund mit seiner Ruhe oder Ablehnung als Code und Wert heraus (`robots_disallow`,
   `robots_crawl_delay` mit Sekunden, `robots_unreadable_<Art>`, `robots_<Status>`), der Block zeigt ihn je Host;
   keine zusätzliche Anfrage, keine Adresse. **(Empfehlung)**
2. Der Block holt `robots.txt` selbst noch einmal über `gateway` und wertet sie aus (eine Anfrage mehr je Host, zweite
   Auswertung neben der des `gateway`).

**F40, Zeilen anderer Ebenen (`level_resting`) in einer Tabelle:**
1. Sie fallen aus der Karte und zählen nicht als Nicht-Treffer; der Block nennt sie getrennt. Die Tabelle wird
   gezeigt, wenn die Zeilen der Ebene des Titels treffen. **(Empfehlung)**
2. Sie zählen als Nicht-Treffer und drücken den Anteil der Treffer.
3. Gemeindeverbände und Regierungsbezirke schon in A21c als Grenzsätze bauen (das wäre A21f vorweggenommen).

**Antworten F36–F40 (Otto, 20.12.2026, nach dem Merge von PR 1 [#597](https://github.com/oscipal/earthX/pull/597)):**

| | Antwort | Festlegung |
|---|---|---|
| F36 | 1 | Der Prüfblock gibt zuerst die Form der abgelehnten GENESIS-CSV aus, ohne Inhalt; danach Fixtures und Regel |
| F37 | 1 | Jede Wiederholung bekommt eine Ursache; eine unterscheidende Spalte wird zur Dimension, „insgesamt“ ist die Voreinstellung. Gibt es kein „insgesamt“, wird nicht summiert: die Tabelle wird mit eigenem Code abgelehnt (`key_breakdown`) |
| F38 | 1 | Form je Blatt ausgeben, dann die Regel für Blatt und Kopf |
| F39 | 1 | Grund aus `robots.txt` als Code mit Wert, ohne zusätzliche Anfrage. Ein Verbot gilt immer; über einen `Crawl-delay` über 30 s entscheidet Otto nach dem Lauf |
| F40 | 1 | `level_resting` fällt aus der Karte, zählt nicht als Nicht-Treffer und wird getrennt genannt |

PR 2 liegt auf einem zweiten Branch von `main`; nächste freie Migration nach A24b: `063`.

### 17.9 PR 2: Entwurf und Fragen vor dem Bau (20.12.2026)

§17.6 sieht zwei Fragen aus dem Review vor, die PR 2 stellt, bevor es baut. Dazu kommt eine Frage zu den Prüfläufen.
Am Code bestätigt [P, `main` aad1e00]: `due_blocks`, `stack_rows`, `guard_checks` und `servable_sql`
(`catalog/display_checks.py`) verlangen `e.state = 'published'`. Die Einstufung R-G (`discovery/geodata.py`) ist rein
und läuft im Harvest; der Lauf müsste ihr die Einträge mit bestandenem Tabellen-Block mitgeben (§17.4, §8.5).

**Entwurf PR 2** (gilt mit den Antworten; Einwände im PR):
- **Faden und Kind im Worker** wie der Vektor-Import (A4: `jobs/display_imports.py`, `display_import.py`,
  `display_child.py`): eigener Faden für `earthx_table_import`, Deckel `EARTHX_DISPLAY_STORE_CAP_GB` vor jedem
  Auftrag, Takt des Hosts aus Postgres, Kind ohne Datenbank und Speicher (B9), Schlüssel der gebauten Sätze als Datei.
- **Kern `processing/table_import.py`:** Lesen (A21b), Schlüssel und Stand, F37 (Ursache je Wiederholung,
  `key_breakdown`), F40 (`level_resting` getrennt), Klassen aus `table_classes.py`, Dichte aus `area_km2` des Satzes,
  `values.json` (gzip) und `result.json`, Stichprobe von 3 Gebieten an Werten (§8.4).
- **Hülle:** Upload nach `display/{id}/{fassung}/values.json`, Ergebnis in `earthx_table_import`, Übernahme in den
  Block mit Satz und Stand; Prüfung §8.4; die Sperre aus §17.6 Abweichung 6 fällt.
- **Nachprüfung (F32, F35):** `HEAD`; mit Merkmalen nur bei Änderung neuer Import, ohne Merkmale Fassung aus Adresse und
  Monat.
- **Geo-Signal (F1):** `geo_display_kinds: [table]` in `geodata.yaml` (Otto prüft mit `-Classify`), Nachtrag
  `adr/0033` §5/§8.5, Zählung im Bericht; Notizen in `docs/harvest/befunde.md`.
- **Leser:** Regeln aus F36 und F38 nach dem ersten Prüflauf, mit synthetischen Fixtures der gezählten Form.
- **Migration `063`** nur, wenn der Bau eine Spalte braucht (etwa für die Ursache aus F37); sonst keine.
- **Größe [A]:** rund 1 500 bis 2 000 Zeilen ohne Tests und Doku, weit über dem Richtwert von 400. Mehr als zwei PRs
  gibt es nicht (Otto, 20.12.2026); die Abweichung steht im PR.

**F41, Tabellen-Blöcke verborgener Einträge (`not_geodata`, F1):** Heute wird ihr Block nie geprüft, gestapelt oder
gezeigt.
1. Prüfen und Deckel (`due_blocks`, `guard_checks`) auch für `not_geodata`, nur Art `table`. Stapeln und Zeigen bleiben
   bei `published`. Ein bestandener Block ist das Geo-Signal; der nächste Harvest stuft den Eintrag nach R-G neu ein, und
   erst als `published` kommt er wie jeder andere durch Linkprüfung, Regeln und Stapel **(Empfehlung)**.
2. Verborgene Einträge mit bestandenem Tabellen-Block in allen vier Abfragen wie `published` behandeln, ohne neue
   Einstufung durch R-G.
3. In PR 2 nur Tabellen von `published`-Einträgen; der Teil von F1 für verborgene Einträge ruht.

**F42, `servable_sql` und die Art `table`:** Ein sichtbarer Tabellen-Block braucht Satz und Stand, die PR 2 erstmals
setzt; ohne Route (A21d) darf er nirgends als zeigbar gelten.
1. PR 2 schließt `table` in `servable_sql` ausdrücklich aus, wie `NOT_YET_SHOWN` in `listed_shown`; A21d hebt beides
   mit seiner Route auf **(Empfehlung)**.
2. Nichts ändern; A21d legt es vor der Route fest.

**F43, Prüfläufe von PR 2:**
1. Zwei Läufe:
   - Erst `a21-probe` erweitert: Form der abgelehnten GENESIS-CSV (F36) und je Blatt der XLSX (F38), Ursache der
     Wiederholungen (F37), Grund aus `robots.txt` mit Wert (F39), `level_resting` getrennt (F40), dazu der Kern des
     Imports im Kind mit Zeit, Speicher und Größe von `values.json`. Schreibt nichts.
   - Nach den Regeln `a21-import`: ein begrenzter Lauf des Schritts mit höchstens 20 Tabellen auf Ottos lokaler
     Instanz, mit Block, `values.json` im lokalen Objektspeicher und Prüfung §8.4; Ausgabe ohne Adresse, ID oder
     Gebietsname. **(Empfehlung)**
2. Nur `a21-probe` erweitert, zweimal (vor und nach den Regeln); der ganze Weg erst bei A21d.
3. Nur `a21-import`; die Formen aus F36 und F38 zählt dann dieser Lauf.

**Antworten F41–F43 (Otto, 20.12.2026):**

| | Antwort | Festlegung |
|---|---|---|
| F41 | 1, mit Bedingung | Ein bestandener Tabellen-Block ist nur ein Geo-Signal: Er hebt die Verbergung auf, veröffentlicht aber nichts. Danach läuft der Eintrag wie jeder andere durch Lizenz-Einstufung und Freigabe nach `adr/0033` (Freigabedateien, Stichprobe, Ausschlüsse). Die Neueinstufung umgeht keine Freigabe und keinen Ausschluss, auch nicht W2 „Statistik“ in bestehenden Freigabedateien; ein Test sichert das ab, der Nachtrag zu `adr/0033` nennt es ausdrücklich |
| F42 | 1 | `table` in `servable_sql` bis A21d ausdrücklich ausgeschlossen, mit Test |
| F43 | 1 | Zuerst `a21-probe` erweitert (schreibt nichts), danach `a21-import` auf Ottos lokaler Instanz mit höchstens 20 Tabellen. Beide halten Takt und `robots.txt` ein; die Ausgaben gehen an Otto, nicht ins Repo |

Größe über dem Richtwert angenommen, weil es nur zwei PRs gibt; Commits thematisch getrennt (Kern, Worker und Kind,
Upload, Prüfung §8.4, Nachprüfung, Geo-Signal, Regeln F36/F38, Prüfblöcke). Migration nur, wenn nötig: `063`, falls
A24b mit `062` vorher gemergt wird, sonst die nächste freie Nummer auf `main`.

### 17.10 Umsetzung PR 2 bis zum Prüflauf (20.12.2026)

Stand des Branches `claude/a21c-pr2-1797786074` (#601), thematisch getrennte Commits; keine Migration (auf `main` ist
`061` die letzte Nummer, nichts braucht eine Spalte):

1. **F37, F40** (`table_layout.py`, `table_keys.py`): Jede Wiederholung eines Schlüssels bekommt eine Ursache
   (`periods`, `breakdown`, `copy`); eine unterscheidende Spalte wird zur Dimension mit „insgesamt“ als Voreinstellung,
   ohne „insgesamt“ wird nicht summiert, sondern abgelehnt (`key_breakdown`). Zeilen ruhender Ebenen
   (Regierungsbezirk, Gemeindeverband) zählen getrennt und nicht als Nicht-Treffer.
2. **Kern** `processing/table_import.py`: Lesen, Zuordnung, Messgrößen mit mindestens `MIN_AREAS` Gebieten, Klassen und
   Dichte, Prüfung §8.4 (`values_sparse`, `values_constant`, `no_extent`, Stichprobe von 3 Gebieten gegen die
   geschriebene Datei: `sample_differs`), `values.json.gz` höchstens 5 MB (letzte Messgrößen fallen, `truncated`),
   `result.json` nur mit Codes und Zahlen.
3. **Upload** (`objectstore/display.py`): `values.json.gz` neben den anderen Dateien der Anzeige; Löschen nur dieser
   Datei, wenn ein Block aufgegeben wird.
4. **Worker und Kind** (`jobs/table_imports.py`, `table_import.py`, `table_child.py`): eigener Faden für
   `earthx_table_import` wie beim Vektor-Import, Deckel vor jedem Auftrag, Takt des Hosts, `Crawl-delay` bis 30 s
   abgewartet; das Kind kennt weder Datenbank noch Speicher (B9) und bekommt die Schlüssel der gebauten Sätze des
   Landes als Datei (Name, km², Rahmen). Upload mit vollständigem Zurücklesen; Logs ohne Adresse, ID und Schlüssel.
5. **Prüfung §8.4 und Übernahme** (`discovery/display_table.py`, `catalog/table_imports.py`): Ein bestandener Import
   geht mit Satz, Stand, Rahmen und Legende in den Block; abgelehnt werden `boundary_gone`, `no_extent`,
   `outside_extent` und die Gründe des Imports. Tabellen-Blöcke von `not_geodata` werden geprüft (F41), gestapelt und
   gezeigt wird nur `published`. `table` ist in `servable_sql` bis A21d ausgeschlossen (F42), mit Test.
6. **Nachprüfung (F32, F35):** Die Fassung einer Tabelle ohne `ETag`, `Last-Modified` und Größe, oder ohne `HEAD`
   (405, 501), ist Adresse und Monat (`table_version`); sie wechselt also monatlich, und die Nachprüfung importiert neu.
   Mit Merkmalen importiert sie nur bei Änderung. Eine gezeigte Datei wird vor Ablauf der Frist bestätigt.
7. **Geo-Signal (F41)** (`discovery/geodata.py`, `report.py`, `geodata.yaml`): Ein bestandener Tabellen-Block ist ein
   starkes Signal `display:table` für R-G. Er hebt die Verbergung auf und veröffentlicht nichts; der Eintrag geht durch
   Lizenz-Einstufung und Freigabe nach `adr/0033`, W2 „Statistik“ schließt ihn in bestehenden Freigabedateien weiter
   aus. Ein Test sichert das ab; Nachtrag in `adr/0033` §5 und §8.5, Befund `H-2026-12-20-01` in
   `docs/harvest/befunde.md`.
8. **F39** (`gateway/errors.py`, `readers/vector_source.py`): Der Grund einer Ruhe geht als Detail `rest:<grund>` mit
   dem Fehler, aus dem `gateway` selbst und ohne zusätzliche Anfrage: `robots-<status>`, `robots-unreadable`,
   `crawl-delay-<sekunden>`, `connect-failed`, `paused`, `crowded`, `address-busy`. Ein Verbot bleibt der Code
   `robots` mit seiner Regel. Imports speichern das Detail, die Probe zählt es je Host.
9. **Prüfblock `a21-probe` erweitert** (F36–F40, F43; schreibt nichts in Postgres oder den Objektspeicher):
   - **Form einer abgelehnten Datei** (F36, F38), nur Zahlen: bei Text Trennzeichen, Zeilen mit Anführung, Zeilen,
     die häufigste Breite und ihr Anteil, Kopf (Zeilen vor der ersten Zeile dieser Breite) und Fuß (danach), leere
     Zeilen, Zeilen mit einer Zelle, Linien (`___`, `===`), je Spalte der ersten 12 die Art der Zellen (`k` Schlüssel,
     `kn` Schlüssel und Name in einer Zelle, `n` Zahl, `s` Zeichen, `t` Text, `b` leer) sowie die Spalte mit den
     meisten Schlüsseln und die mit den meisten Schlüsseln samt Name; bei XLSX dasselbe je sichtbarem Blatt. Als
     Schlüssel zählt eine Ziffernfolge der Länge 2, 3, 5, 8, 9 oder 12.
   - **Wiederholte Schlüssel** (F37): Ursache je Tabelle und Zahl der doppelten.
   - **Import-Prüfung im Kind** (F43): Für jede gelesene Tabelle läuft die Prüfung des Imports (§8.4) in einem
     temporären Ordner, der gleich wieder gelöscht wird: Grund, behaltene Messgrößen, Größe von `values.json.gz`,
     Sekunden. Die Sätze bekommt das Kind wie beim Import, je Land eine Datei.
   - **Ruhe** (F39): Grund mit Wert je Tabelle und summiert; Hosts mit `Crawl-delay` über 30 s stehen in einer eigenen
     Zeile „Otto entscheidet“. Ein Verbot gilt immer.
   - **`level_resting`** (F40) bleibt getrennt genannt.

**Abweichungen vom Entwurf §17.9:**
- Die Datei heißt `values.json.gz`, nicht `values.json`: Sie liegt gepackt im Speicher, die Route von A21d liefert sie
  aus.
- Die Ursache aus F37 steht als Detail (`repeats:…`, `resting:N`) in `earthx_table_import.detail`, nicht in einer neuen
  Spalte; deshalb keine Migration.
- `a21-import` ist noch nicht gebaut: Nach F36, F38 und F43 kommen erst die Formen aus dem Lauf unten, dann die Regeln
  mit synthetischen Fixtures, dann der Block `a21-import` mit höchstens 20 Tabellen auf Ottos lokaler Instanz.

#### 17.10.1 Prüflauf `a21-probe` für PR 2

Derselbe Block wie in §17.7 (`<!-- local-check:a21-probe -->`), jetzt mit PR 601. Höchstens 60 Tabellen, 8 je Host,
Abstand nach `hosts.yaml` (mindestens 1 s) und `Crawl-delay` bis 30 s, Abbruch nach 20 min; `robots.txt` gilt. Die
Ausgaben gehen an Otto, nicht ins Repo; keine Adresse, ID, kein Titel, Schlüssel oder Gebietsname.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 601 -Name a21-probe
```

Erwartet zusätzlich zu §17.7: „Grenzen DE: …“ mit den drei Sätzen 2025-12-31; unter einer abgelehnten CSV eine Zeile
„Form: Trennzeichen …“, unter einer abgelehnten XLSX je Blatt „Blatt <n>: …“; bei gelesenen Tabellen „doppelte
Schluessel <n>, Wiederholung <ursache>“ und, wo die Zuordnung trifft, „Import: Pruefung <grund>, <n> Messgroessen,
Werte <kb> KB, <s> s“; bei einem ruhenden Host `host_resting rest:<grund>`. Am Ende die Zeilen „Wiederholte
Schluessel“, „Import-Pruefung“ und „Ruhe der Hosts … Crawl-delay ueber 30 s (Otto entscheidet)“.

**Was ich danach brauche:** `a21-probe.txt`, `a21-probe-1.json`, `a21-probe-2.json`. Daraus folgen die Regeln für
GENESIS-CSV (F36) und Blatt und Kopf der XLSX (F38), mit synthetischen Fixtures derselben Form; danach `a21-import`.
Über Hosts mit `Crawl-delay` über 30 s entscheidet Otto nach dem Lauf.


### 17.11 Lauf von `a21-probe` für PR 2, Regeln F36/F38 und `a21-import` (Otto, 21.12.2026)

**Befund (Otto, 21.12. 18:50, 321 s):** Die Formen sind da. Gelesen 9 von 24, davon 8 mit Ebene im Titel, 2208 von
3907 Zeilen treffen; zwei Gemeindetabellen des Statistikamts Nord bekommen eine Karte. Sechs Punkte, je mit Erklärung
und Änderung:

1. **`robots` ohne Wert** (`www.regionalstatistik.de`, `www.landesdatenbank.nrw.de`): Stufe 1 fing nur die Ruhe eines
   Hosts ab (`HostResting`), nicht das Verbot (`RobotsDisallowed`). Das kam als Code `robots` ohne Detail, und die Zeile
   „Ruhe der Hosts“ zählt nur Stufe 2, die diese Tabellen gar nicht erreichen. Jetzt:
   - Stufe 1 nennt das Verbot mit seinem Wert: `disallow` mit der Art der Regel (`rule:root`, `rule:prefix`,
     `rule:pattern`, `depth:<n>`), nie den Pfad. Eine Ruhe bleibt `robots-<status>`, `robots-unreadable`,
     `crawl-delay-<s>` …
   - Ein Host mit Verbot gibt seine übrigen Tabellen an seine Schicht ab, wie ein ruhender.
   - Neue Zeilen „Ruhe der Hosts (Stufe 1)“ und „Verbot aus robots.txt“: Die zweite zählt je Host mit Verbot (jetzt
     gesehen oder aus dem Gedächtnis des Schritts, A3b F17) die Tabellen, die die Warteschlange dort nähme.
   - **Warteschlange:** Solange die `robots.txt`, die uns abwies, unverändert ist, nimmt sie keine Tabelle dieses Hosts
     (`robots_host`, je Host gezählt in `tables_robots` und im Bericht des Laufs). Der `HEAD` eines Tabellen-Blocks
     merkt sich eine Abweisung wie jeder andere Block, also bleibt nichts ewig fällig. Eine geänderte `robots.txt` gibt
     den Host frei; ein angehefteter Eintrag (`pin`) wird trotzdem gefragt.
   - **Grenze:** Gesperrt wird der ganze Host, auch wenn die Regel nur einen Teil des Pfads verbietet. Die Ausgabe nennt
     die Art der Regel; ist es `rule:prefix` mit großer Tiefe, wäre eine Sperre nach Pfad die genauere Lösung (Frage für
     A21e, falls es vorkommt).
2. **`genesis: false` bei genesis.destatis.de:** Das Kennzeichen kam nur aus Zeichen im Vorspann (Wort „GENESIS“,
   „Zeichenerklärung“ oder ein Tabellencode am Zeilenanfang). Die abgelehnten Dateien kamen gar nicht so weit; bei den
   gelesenen stand keines dieser Zeichen im Vorspann (den Inhalt sieht der Lauf nicht, nur die Form). **Regel F36:** Eine
   Datei mit `;`, einem Vorspann aus Zeilen mit höchstens einer Zelle, einer Linie aus Unterstrichen allein in ihrer
   Zeile und danach höchstens 8 Zeilen mit höchstens einer Zelle ist eine GENESIS-Ausgabe; sie wird an der Linie
   abgeschnitten, `genesis` ist gesetzt. Fixture `genesis_destatis_laender_jahre.csv` nach der gemessenen Form (Vorspann
   5, zweizeiliger Kopf mit leeren ersten Zellen, Name und Jahr in den ersten Spalten, Fuß aus Linie, Copyright,
   Zeichenerklärung).
3. **`key_duplicate` ohne Ursache (Tabellen 4 und 25):** Der Leser nahm eine Spalte mit Zählwerten als Schlüsselspalte.
   Zahlen mit 2, 3 oder 5 Ziffern haben die Länge eines Schlüssels. Die Namen der Gebiete standen links davon, die
   Tabellen haben keine Schlüssel. Gleiche Zahlen wurden „doppelte Schlüssel“, und F37 fand keine Ursache, weil sich die
   Zeilen nicht durch Zeitpunkt oder Untergliederung unterschieden, sondern durch den Namen. **Regel:** Eine
   Schlüsselspalte ohne Kopf, der sie nennt, zählt nur, wenn links von ihr keine Spalte mit Namen steht (Text in
   mindestens 80 % der Zeilen mit mindestens 10 verschiedenen Werten; eine gleichbleibende Beschriftung wie im
   Flat-File von Sachsen zählt nicht). Sonst wird die Tabelle nach Namen gelesen. Wiederholt sich ein Name je Jahr, ist
   das die Ursache `periods`, mit dem Jahr als Zeitpunkt.
4. **`resting` bei Ländertabellen (Tabelle 4: 81 von 94, Tabelle 26: 20 von 20):** Ja, dieselbe Ursache:
   Dreistellige Zählwerte galten als Schlüssel eines Regierungsbezirks. Die Regel aus Punkt 3 behebt beides; ein Test
   prüft Zahlen mit 3 und mit 5 Ziffern.
5. **XLSX des Statistikamts Nord (Daten auf Blatt 6–9):** **Regel F38:** Das Blatt mit den meisten Schlüsselzeilen
   gewinnt, sonst das mit den meisten Namen. Ein Blatt, auf dem Schlüssel und Name in einer Zelle stehen (Verzeichnis),
   zählt nur, wenn kein anderes Blatt eine Tabelle hat. **Abweichung:** nachrangig statt ganz ausgeschlossen, weil
   Bayern seine Tabellen in dieser Form liefert (Fixture `genesis_bayern_gemeinden.csv`) und eine Mappe nur mit einem
   solchen Blatt sonst nichts ergäbe. Die Datenblätter des Statistikamts Nord haben Namen in Spalte 0 und Zahlen
   dahinter; die Regel aus Punkt 3 verhindert, dass dort eine Zahlenspalte als Schlüssel gilt.
6. **Profil `table-file` fehlt:** Der Lauf zählt fällige Tabellen-Blöcke als `profile_missing` in „Tabellen-Importe“,
   statt still zu warten.

**Was das am Ergebnis ändert [A]:** Die gelesenen GENESIS-Tabellen ohne Schlüssel werden nach Namen zugeordnet (Länder
und Kreise mit eindeutigem Namen); Tabellen 4, 25 und 26 sollten statt `key_duplicate` und `resting` Treffer nach Namen
zählen. Die vier XLSX des Statistikamts Nord mit `no_region_key` lesen jetzt ein Datenblatt. Ob die Namen treffen, zeigt
erst der Lauf.

**Danach ein Lauf von `a21-probe`** (die Regeln haben sich geändert, also einmal):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 601 -Name a21-probe
```

Erwartet zusätzlich: „Ruhe der Hosts (Stufe 1)“ mit `disallow rule:… depth:…` für die beiden Hosts, „Verbot aus
robots.txt“ mit der Zahl der Tabellen je Host; bei GENESIS-Dateien `genesis` wahr und weniger `no_region_key`; keine
`key_duplicate` ohne Ursache.

#### 17.11.1 Prüfblock `a21-import`

Der ganze Weg auf Ottos lokaler Instanz, höchstens 20 Tabellen (F43). **Abweichung von `docs/lokale-pruefung.md`:** Der
Block schreibt in die lokale Datenbank und den lokalen Objektspeicher, wie es F43 verlangt („mit Block, `values.json`
im lokalen Objektspeicher und Prüfung §8.4“). Er wendet keine Migration an (keine in PR 2; `061` und `062` sind auf
`main`) und nutzt nur `docker compose run --rm --no-deps`. Drei Schritte, dann eine Zählung:

1. **Probe und Auftrag** (`harvest-display --tables-only --max-per-profile 20`): die Warteschlange nur mit dem Profil
   `table-file`, höchstens 20 neue Einträge, `HEAD` über `gateway` mit Takt und `robots.txt`; Block (`display_review`,
   unsichtbar) und Auftrag des Imports. Fällige Blöcke anderer Arten fragt er nicht. Er stapelt nichts und schreibt keine
   Freigabedatei.
2. **Import** (`worker`, `earthx.jobs.table_import_trial`): die wartenden Tabellen nacheinander durch den Import des
   Workers, höchstens 20 in 20 min: Kind ohne Datenbank, Download über `gateway` auf dem Takt des Hosts, `Crawl-delay`
   bis 30 s abgewartet, Deckel von `display/`, Upload von `values.json.gz` mit Zurücklesen. Je Tabelle eine Zeile mit
   Host, Ende, Prüfung, Format, Satz und Stand, Treffern, Messgrößen, Zeitpunkten, Größe von Quelle und Werten, Zeit,
   Spitze des Speichers und Details (`resting:N`, `repeats:…`).
3. **Übernahme** (`harvest-display --tables-only --checks-only`): kein neuer Eintrag; je Tabellen-Block ein `HEAD`, dann
   Prüfung §8.4 und Übernahme der bestandenen Importe in den Block mit Satz, Stand, Rahmen und Legende.
4. **Zählung** (`table_import_trial --blocks`, nur lesend): Tabellen-Blöcke je Zustand von Eintrag und Block, Satz,
   Legende und Rahmen.

- **Was bleibt:** Zeilen in `earthx_display_check`, `earthx_listed_display` (Art `table`, `display_review`),
  `earthx_table_import`, das Gedächtnis von `robots.txt`, `display/{id}/{fassung}/values.json.gz` (Regel des Buckets:
  31 Tage). Zu sehen ist nichts: `table` ist bis A21d aus `servable_sql` ausgeschlossen (F42). Der nächste volle Lauf
  des Schritts stapelt bestandene Blöcke von `published` wie jeden anderen Block; Otto entscheidet über den Stapel.
- **Ausgaben** nennen Nummer im Lauf, Host, Codes und Zahlen; keine Adresse, ID, kein Titel, Schlüssel oder
  Gebietsname. Die Zeilen des `gateway` (mit Pfaden in `harvest-display`) bleiben heraus.

Aufruf aus dem Wurzelverzeichnis, nach dem Lauf von `a21-probe` oben:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 601 -Name a21-import
```

<!-- local-check:a21-import -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('a21-import.txt', 'a21-import-1.json', 'a21-import-2.json', 'a21-import-3.json', 'a21-import-4.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
# B2: genau die Tabellen, die in a21-probe (gleicher PR) die Pruefung des Imports bestanden; nur lesend eingehaengt
$probeOut = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'a21-import$', 'a21-probe')
if (-not (Test-Path -LiteralPath (Join-Path $probeOut 'table-drafts.json'))) { throw 'table-drafts.json des Laufs a21-probe fehlt; erst a21-probe laufen lassen' }
Write-Host 'Tabellen-Import: Probe und Auftrag (die bestandenen Tabellen der Probe, hoechstens 20), Import im Worker, Uebernahme in den Block; hoechstens 40 min ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'a21-import.txt'
$start = Get-Date
$steps = @(
    @('Schritt 1: Probe und Auftrag', 'harvest-display', '--tables-only --from-drafts /probe/table-drafts.json --max-per-profile 20 --minutes 10 --json /run/a21-import-1.json', $true),
    @('Schritt 2: Import', 'worker', 'python -m earthx.jobs.table_import_trial --max-tables 20 --minutes 20 --json /run/a21-import-2.json', $false),
    @('Schritt 3: Uebernahme', 'harvest-display', '--tables-only --checks-only --minutes 10 --json /run/a21-import-3.json', $false),
    @('Schritt 4: Bloecke', 'worker', 'python -m earthx.jobs.table_import_trial --blocks --json /run/a21-import-4.json', $false)
)
foreach ($step in $steps) {
    [System.IO.File]::AppendAllText($log, '== ' + $step[0] + "`n", $utf8)
    Write-Host $step[0]
    $mounts = @('-v', "${out}:/run")
    if ($step[3]) { $mounts += @('-v', "${probeOut}:/probe:ro") }
    $arguments = @('compose', 'run', '--rm', '--no-deps', '-T', '--build') + $mounts + @($step[1]) + ($step[2] -split ' ')
    & docker @arguments 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
        $text = "$_"
        [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
        $text
    }
    if ($LASTEXITCODE -ne 0) { throw ($step[0] + " endete mit Exit-Code $LASTEXITCODE") }
}
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
foreach ($name in @('a21-import-1.json', 'a21-import-2.json', 'a21-import-3.json', 'a21-import-4.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

Erwartet: In Schritt 1 zuerst „Tabellen nur an den Hosts, die in der Probe bestanden: …“, dann die Zeilen des Laufs mit
„Tabellen-Importe: {'requested': n}“ (n höchstens 20) und „Tabellen
nicht genommen, weil robots.txt …“; in Schritt 2 „n warten“, je Tabelle eine Zeile und „Ergebnis: …“ mit Prüfung, Formaten
und Sätzen (`de-municipality 2025-12-31` …), Spitze unter rund 500 MB, Werte höchstens 5 MB; in Schritt 3 „Tabellen-Importe“
mit `confirmed` und `taken`; in Schritt 4 Blöcke mit Satz und Legende für die bestandenen, ohne Satz für die
abgelehnten. Dauer unter 40 min.

**Was ich danach brauche:** `a21-import.txt` und die vier JSON. Daraus folgt, ob der ganze Weg trägt (Block mit Satz,
`values.json.gz` im Speicher), wie lange ein Import braucht und wie viel Speicher, und was A21d für die Route
vorfindet.

### 17.12 Lauf von `a21-import` (Otto, 21.12.2026 20:21 und 20:28) und was sich danach geändert hat

**Befund:** Die Probe ist gut: GENESIS wird gelesen, 5 Karten, 4 Prüfungen `ok`, `robots` ist überall ein Verbot für
alles. Der Import scheitert aber fünfmal: 4× `keys_unmatched` bei `geoserver.digitale-mrn.de`, 1× `no_region_key`. Vor
dem Merge fehlt der Erfolgsweg. Sechs Punkte, je mit Erklärung und Änderung:

1. **A1 Erfolgsweg:** Die Warteschlange nahm die Tabellen in ihrer eigenen Reihenfolge, und die ersten waren die der
   Metropolregion. Jetzt nimmt Schritt 1 nur Tabellen der Hosts, deren Tabellen in `a21-probe-2.json` die Prüfung des
   Imports bestanden haben und in der Warteschlange liegen (`--from-probe`). Die Tabellen anderer Hosts zählt der Lauf
   als `host_not_chosen` unter „Tabellen außerhalb“. Er hält sie nicht als Stopp fest, damit sich kein Block an sie
   erinnert. Der Block kopiert `a21-probe-2.json` aus dem Ordner von `a21-probe` desselben PR nach `$out`. Fehlt die
   Datei, bricht er ab. Höchstens 20 Tabellen, Takt und `robots.txt` wie bisher; die Blöcke bleiben unsichtbar.
   **Grenze:** Der Filter wählt Hosts, nicht Tabellen. Die Ausgabe der Probe nennt mit Absicht keine Kennung. Die
   Warteschlange kann deshalb andere Tabellen desselben Hosts nehmen als die Probe. Bei den Gemeindetabellen des
   Statistikamts Nord bestanden 2 von 8. Mit A4 und A5 sollten es mehr werden. Ob es mindestens 2 werden, zeigt erst der
   Lauf.
2. **A2 Metropolregion (291 Gebiete, 0 Treffer, kein Satz):** Die neuen Ausgaben von 20:21 und 20:28 liegen mir nicht
   vor. Was im Code feststeht:
   - „0 Treffer“ und „kein Satz“ sind bei einer abgelehnten Tabelle nicht gemessen. Ohne Zuordnung schreibt der Import
     immer 0 und keinen Satz, gleich was die Schlüssel getroffen haben.
   - `keys_unmatched` und nicht `too_few_areas` heißt: Mindestens 10 verschiedene Schlüssel haben die Länge einer gebauten
     Ebene (2, 5, 8 oder 12 Ziffern, oder eine Ziffer weniger mit verlorener Null). Kein Satz hält davon mindestens 90 %.
   - Was die Schlüssel sind, zeigt der nächste Lauf: Das Ergebnis jedes Imports nennt jetzt als Details die Form
     (`form:strict|repairable|none`), die drei häufigsten Längen mit Anzahl (`keylen:8:290`) und je Ebene den besten
     Anteil eines Satzes in Prozent (`share:municipality:0`), ohne einen Schlüssel.
   - Steht dort eine Länge von 8 oder 12 Ziffern mit einem Anteil nahe 0, sind es eigene Kennungen der Metropolregion.
     Dann ist `keys_unmatched` richtig und bleibt so.
3. **A3 dieselbe Datei für zwei Einträge:** Zeigen zwei Einträge auf dieselbe Adresse, haben sie dieselbe Fassung (aus
   Adresse und Merkmalen des `HEAD`). Ist der Import des einen `done`, übernimmt der andere dessen Ergebnis (Detail
   `reused`, gleicher Zeitpunkt der Prüfung). Ist er bestanden, kopiert der Worker `values.json.gz` im Speicher unter das
   Präfix des anderen Eintrags und liest es zurück. Geladen wird die Datei nur einmal. Neu geladen wird, wenn die Datei des
   Zwillings fehlt oder sein Import mit einem Code endete (etwa ein Abruf, der scheiterte).
4. **A4 Statistikamt Nord, Tabellen 13/15/31/32:**
   - **Warum `no_region_key`:** Eine Spalte gilt erst ab 10 verschiedenen Schlüsseln als Schlüsselspalte (`MIN_AREAS`,
     §5.2). Mit 8 Schlüsseln las der Leser das Blatt nach Namen, und das scheiterte an weniger als 10 Zeilen. Dazu meldete
     die Mappe den Code ihres ersten abgelehnten Blatts, also des Deckblatts.
   - **Neu:** Hat ein Raster keine Schlüsselspalte, aber eine Spalte mit 3 bis 9 verschiedenen Schlüsseln, heißt das
     `too_few_areas`. Haben alle diese Schlüssel die Länge einer ruhenden Ebene (3 Ziffern für den Regierungsbezirk,
     9 für den Gemeindeverband), heißt es `level_resting`. Gezählt wird wie bei einer Schlüsselspalte: ganz links und
     fast jede Zelle mit Ziffern dazwischen ein Schlüssel. Wenige kleine Zahlen zwischen den Werten zählen also nicht.
   - Eine Mappe ohne Tabelle meldet jetzt den Code ihres aussagekräftigsten Blatts: wenige Schlüssel vor anderen Codes,
     vor `no_region_key` und `empty`.
   - **Hamburger Bezirke:** Hamburg hat 7 Bezirke. 8 Schlüssel passen zu den Bezirken mit einer Zeile für Hamburg. Die
     Bezirke haben aber keinen Schlüssel einer ruhenden Ebene, also wird das `too_few_areas`, nicht `level_resting`. Was
     es ist, zeigt der nächste Lauf.
5. **A5 `values_constant` (Tabelle 23):** Die Regel galt nur für die erste Messgröße im neuesten Zeitpunkt. War diese
   gleich für alle Gebiete, fiel die ganze Tabelle. Jetzt gilt sie je Messgröße:
   - Eine Messgröße mit einem einzigen Wert über alle Gebiete und Zeitpunkte fällt allein weg und wird gezählt (Detail
     `constant:<n>`).
   - Voreinstellung der Karte ist die erste Messgröße, die sich im neuesten Zeitpunkt unterscheidet. Sonst bleibt die
     Reihenfolge, „Insgesamt“ einer Untergliederung zuerst.
   - `values_constant` heißt es nur noch, wenn keine Messgröße bleibt oder auch die Voreinstellung im neuesten Zeitpunkt
     überall gleich ist.
6. **A6 `key_duplicate` bei Tabelle 2 (61 253) und 16 (360):** Ändert sich eine Textspalte innerhalb jeder Gruppe
   doppelter Schlüssel, ohne sie allein zu trennen, ist die Tabelle eine Langform mit mehr als einer weiteren Dimension
   (Ursache `dimensions`). Die Zuordnung lehnt sie als `extra_dimension` ab, nicht als `key_duplicate`. Das Lesen folgt in
   A21d/e. Ohne eine solche Spalte bleibt es `key_duplicate`.

Gebiete als Spalten (GENESIS 24/26) und ältere Grenzsätze (Stand 2023) bleiben bei A21d/e.

**Ein neuer Lauf von `a21-probe` ist für `a21-import` nicht nötig.** Die Regeln haben sich geändert:
- A4 und A6 benennen Ablehnungen genauer.
- A5 lässt mehr Tabellen bestehen.

Keine Änderung macht aus einem Host mit bestandener Tabelle einen ohne. Die Datei von 20:21 nennt also weiter die
richtigen Hosts. Die neuen Codes zeigt dann der Lauf von `a21-import` selbst (Details der Importe). Ein Lauf von
`a21-probe` zeigte sie nur für die Stichprobe.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 601 -Name a21-import
```

Erwartet: Wie in §17.11.1, und dazu:
- Schritt 1 nennt die Hosts der Probe.
- Mindestens 2 Importe `passed`.
- In Schritt 4 Blöcke mit Satz, Stand, Legende und Rahmen.
- Die Details der Importe mit `form`, `keylen` und `share`, bei zwei Einträgen derselben Adresse `reused`.


### 17.13 Lauf von `a21-import` (Otto, 22.12.2026 17:51) und was sich danach geändert hat

**Befund:** Mit `--from-probe` war wieder kein Import bestanden. Schritt 1 nahm 20 Tabellen an `genesis.destatis.de`
und `statistik-nord.de`. 18 davon schob er als `crawl_delay` auf, eine endete mit `http_404`. Importiert wurde nur eine
Tabelle des Statistikamts Nord, und sie endete mit `layout_unknown`.

1. **B1 `crawl_delay`:**
   - **Warum aufgeschoben:** Schritt 1 behandelte eine Tabelle wie eine Kartenebene. Eine Karte lädt viele Kacheln, deshalb
     nimmt der Schritt keinen Host, dessen `robots.txt` mehr als 1 s verlangt (`max_crawl_delay` in
     `display_rules.yaml`, F11). GENESIS nennt 2 s und liegt darüber.
   - **Neu:** Mit `--tables-only` wartet der Schritt einen Crawl-delay bis zur Grenze des `gateway` (30 s) ab, statt
     aufzuschieben. Eine Tabelle braucht nur einen `HEAD`. Das `gateway` hält den Abstand nach `robots.txt` und
     `hosts.yaml` wie bisher. Er wird nie kürzer, als `robots.txt` verlangt. Über 30 s schiebt auch der Prüflauf auf;
     dort ruht der Host im `gateway` ohnehin.
   - Ein Test hält die 30 s des Schritts und die des `gateway` gleich.
   - Die Notiz `crawl_delay` nennt jetzt den Wert (`delay:<s>`), auch bei der Prüfung eines Blocks.
   - **Nord ohne Crawl-delay:** Ohne Wert ist der Crawl-delay 0, und die Tabelle wird nicht aufgeschoben. Ob unter den
     18 auch Tabellen des Statistikamts Nord waren, steht nicht in den Ausgaben, die mir vorliegen. Der nächste Lauf zeigt
     es mit `delay:<s>` je Host.
   - Der volle Lauf des Anzeige-Schritts bleibt bei 1 s, auch für Tabellen. Ob das gelten soll, ist Frage F44 unten.
2. **B2 genau die bestandenen Tabellen:**
   - **Warum andere Tabellen:** Der Filter von A1 wählte Hosts, nicht Tabellen (§17.12, Grenze). Die Warteschlange nahm
     deshalb andere Tabellen derselben Hosts. Die Tabelle mit `layout_unknown` war also wohl keine, die die Probe gelesen
     hatte.
   - **Neu:** Stufe 1 von `a21-probe` trägt den Eintrag in ihre Entwürfe ein. Stufe 2 schreibt sie mit dem Ergebnis der
     Prüfung des Imports nach `table-drafts.json` im Ausgabeordner (`--keep-drafts`, nur für den Besitzer lesbar).
   - Die Datei hält Einträge und Adressen. Sie bleibt im Ausgabeordner, geht nicht ins Repo und nicht an Claude. Die
     Ausgaben `a21-probe.txt`, `a21-probe-1.json` und `a21-probe-2.json` nennen weiter keinen Eintrag und keine Adresse.
   - `a21-import` hängt den Ordner von `a21-probe` nur lesend ein und nimmt mit `--from-drafts` genau die Einträge, deren
     Tabelle bestanden hat und in der Warteschlange liegt, jeweils mit genau dieser Adresse.
   - Für diesen Lauf gelten sie als vorgezogen (`pin`). Eine Notiz eines früheren Laufs lässt sie also nicht warten.
     `robots.txt`, Takt und Abstand gelten wie bisher.
   - Die anderen Einträge zählt der Lauf unter „Tabellen außerhalb“ als `not_chosen`, ohne Stopp. Ist die gewählte Adresse
     nicht mehr im Eintrag, heißt das `chosen_gone`; hat der Eintrag schon einen Block, `chosen_with_block`.
   - `--from-probe` und der Filter nach Host sind entfernt.
3. **B3 Nord `layout_unknown`:**
   - **Wann der Code kommt:** Der Leser hat eine Schlüsselspalte gefunden, kann aber die übrigen Spalten nicht einteilen.
     Dafür gibt es zwei Fälle: Es gibt keine Spalte mit Werten, oder eine Spalte nennt die Messgröße (`Merkmal`,
     `Indikator`) und daneben stehen mehrere Spalten mit Werten. Der zweite Fall ist eine Kreuztabelle mit Messgrößen in
     den Zeilen und meist Jahren oder Untergliederungen in den Spalten.
   - Bei einer Mappe meldet der Leser den Code des aussagekräftigsten Blatts. `layout_unknown` geht dabei vor
     `no_region_key` von Deckblatt und Verzeichnis.
   - **Form der Datei:** Die liegt mir nicht vor. Die Probe gab die Form nur für Dateien ihrer Stichprobe aus, und diese
     Tabelle war nach B2 wohl nicht darunter.
   - **Neu:** `layout_unknown` nennt als Details die Ursache (`cause:no-values` oder `cause:label-values-<n>`), die
     Zahl der Spalten neben Schlüssel und Name (`cols:<n>`) und bei einer Mappe das Blatt, das den Code meldete, und die
     Zahl der Blätter (`sheet:<i>`, `sheets:<n>`). Es sind nur Zahlen, keine Zelle.
   - **Einordnung:** Bei `cause:label-values-<n>` gehört die Tabelle zu den Rezepten (A28) beziehungsweise zum Lesen von
     Kreuztabellen in A21d/e; der Code reicht. `cause:no-values` wäre ein Fehler des Lesers; das klärt der nächste Lauf.

**F44 = 1 (Otto, 22.12.2026), umgesetzt:** Für Tabellen gilt in jedem Lauf die Grenze des `gateway` (30 s), für
Karten weiter 1 s. Umsetzung:
- Die nächste Tabelle eines Hosts wartet dessen Crawl-delay ab, bevor sie einen der parallelen Plätze nimmt
  (`TableTurns`). Ein langsamer Host hält also die anderen nicht auf. Das `gateway` hält den Abstand nach `robots.txt`
  und `hosts.yaml` wie bisher; nie geht eine Anfrage früher, als sie verlangen.
- Das Zeitbudget des Laufs gilt weiter. Eine Tabelle, deren Zug erst nach dem Ende käme, wird nicht gefragt und
  bekommt keine Notiz. Der Lauf zählt sie als `probe_left` (Probe der Warteschlange) oder `head_left` (Prüfung eines
  Blocks); im nächsten Lauf ist sie wieder fällig.
- Über 30 s: Nach der ersten Tabelle, mit der das `gateway` die `robots.txt` liest, werden die weiteren dieses Hosts
  ohne Anfrage und ohne Warten als `crawl_delay` mit `delay:<s>` aufgeschoben. Über den Host entscheidet Otto.
- Tests: ein langsamer Host neben einem schnellen mit einem einzigen Platz, der Abstand nie kürzer als verlangt, das
  Budget mit `probe_left`, über 30 s nur eine Anfrage, beide Grenzen gleich.

Die Frage lautete: Der volle Lauf des Anzeige-Schritts schiebt Tabellen von Hosts mit
mehr als 1 s Crawl-delay weiter auf. Die Tabellen von GENESIS (2 s) kämen damit nur über den Prüflauf.
1. Für Tabellen gilt auch im vollen Lauf die Grenze des `gateway` (30 s), für Karten weiter 1 s; eine Tabelle braucht
   nur einen `HEAD` und einen Download. **(Empfehlung)**
2. Wie jetzt: nur der Prüflauf wartet.
3. Eine eigene Grenze für Tabellen in `display_rules.yaml`, etwa 10 s.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 601 -Name a21-probe
```

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 601 -Name a21-import
```

Erwartet:
- `a21-probe` wie in §17.11.1. Zusätzlich steht `table-drafts.json` im Ausgabeordner; diese Datei nicht weitergeben.
- Schritt 1 von `a21-import` nennt „Genau die <n> Tabellen, die in der Probe bestanden“ mit den Hosts, und alle
  angefragt, keine als `crawl_delay`.
- Mindestens 2 Importe bestanden.
- In Schritt 4 Blöcke mit Satz, Stand, Legende und Rahmen; die Blöcke bleiben unsichtbar.
- Ein `layout_unknown` mit `cause`, `cols`, `sheet` und `sheets`.

### 17.14 Lauf von `a21-import` (Otto, 22.12.2026 19:52): B4, ein Import wartete 10 min auf seinen Host

**Befund:** Der Erfolgsweg ist gezeigt. 4 von 5 Importen sind `ok`: 2× GENESIS mit `de-state` 16/16 und 2× Nord mit
`de-municipality`. Die Blöcke haben Satz, Stand und Rahmen, und keine Tabelle wurde wegen `crawl_delay` aufgeschoben.
Import 4 (`genesis.destatis.de`) lief aber 601,5 s, endete mit `host_resting` und steht wieder auf `queued`.

**Ursache:**
- **Die Frist:** 601,5 s sind die Frist `MAX_TURN_WAIT_S` (600 s) des Supervisors und ein wenig Anlauf. Das Kind bat um
  seinen ersten Zug am Host und bekam ihn in 10 min nicht.
- **Wovon der Zug abhängt:** Den Zug gibt der `TurnKeeper` nach dem gemeinsamen Stand in der Datenbank. Dazu gehören der
  Abstand des Hosts und seiner Adresse, eine Pause nach Fehlern oder nach `Retry-After` und ein freier Platz. Ein Host
  hat auf dem Anzeigeweg einen Platz.
- **Die Frist war nicht für Tabellen gedacht:** Sie stammt vom Vektor-Import. Dort darf ein Host eine Pause von einigen
  Minuten haben, bevor der Import aufgibt. Für Tabellen galt sie mit. Der einzige Faden der Tabellen-Importe wartete
  also 10 min, und die Tabellen anderer Hosts warteten mit ihm. Einen Platz an der Quelle hielt er dabei nicht, denn den
  gibt es erst mit dem Zug.
- **„Ruhend“ war nur der Name:** `host_resting` hieß bisher „Zug nicht in der Frist“. Der Code unterschied nicht, ob der
  Host wirklich pausierte oder ob ein anderer Halter seinen Platz hatte. Was es diesmal war, steht nicht in den Ausgaben,
  die mir vorliegen.
- **Zwei Möglichkeiten:** Eine Pause nach drei Fehlern von GENESIS (`PAUSE_S` 300 s, bei weiteren Fehlern länger). Oder
  ein zweiter Halter: Läuft der Dienst `worker` deiner Instanz neben dem Prüfblock, nimmt er Tabellen-Importe aus
  derselben Warteschlange und hält beim Download den einen Platz von GENESIS.
- **Warum `queued`:** `host_resting` ist wiederholbar. Der erste von zwei Versuchen war damit verbraucht, und der Import
  wäre eine Stunde später wieder fällig gewesen.

**Änderung:**
- **Kurze Frist:** Ein Tabellen-Import wartet höchstens 45 s auf seinen Zug (`TURN_WAIT_S`). Das ist der längste
  Crawl-delay, den er abwartet (30 s), und eine Zugabe für Abstand und Platz.
- **Sofort aufgeben:** Liegt der Zug schon beim Bitten weiter weg als die verbleibende Frist (eine Pause, ein ferner
  Zug), gibt der Import sofort auf. Er wartet nicht erst ab.
- **Grund mit Art:** Der Code nennt jetzt, was den Zug aufhielt:
  - `host_resting` mit `rest:pause` (Pause) oder `rest:turn` (Abstand oder Crawl-delay);
  - `host_busy` mit `rest:place` (alle Plätze des Hosts belegt) oder `rest:address` (die Plätze seiner Adresse).
- **Zurück in die Warteschlange:** Der Import geht wie `address_busy` sofort zurück, ohne einen Versuch zu verbrauchen.
  Er ist nach 10 min wieder fällig (`TURN_RETRY_S`), die Importe anderer Hosts gehen vor. Der Faden hält in der
  Zwischenzeit nichts.
- **Vektor-Importe:** Sie behalten ihre Frist von 600 s. Ein Zug, der schon jenseits davon liegt, lässt jetzt auch sie
  sofort aufgeben. `host_busy` ist wie `host_resting` wiederholbar.
- **Tests:** Eine Pause von einer Stunde gibt die Tabelle sofort zurück, schneller als die Frist und ohne Versuch, und
  sie ist erst später wieder fällig. Belegte Plätze geben sie nach der kurzen Frist mit `host_busy` und `rest:place`
  zurück. Der Grund wird je Art erkannt (Pause, Abstand, Platz).

Ein Prüfblock ist dafür nicht nötig, die Tests decken den Weg ab. Der nächste Lauf von `a21-import` zeigt bei einem
solchen Import den Grund (`rest:…`) in den Details.

### 17.15 Verweis: Leserezepte (A28, 23.12.2026)

Tabellen, die der Leser mit einem Layout-Code ablehnt (`no_region_key`, `layout_unknown`, `key_breakdown`,
`extra_dimension`, `key_duplicate`, `too_few_areas`, `keys_unmatched`), bekommen ab A28 PR 1 einen Layout-Abdruck
(`earthx_table_import.layout_print`, Migration `066`). Der Export `a28-export` gruppiert sie danach; Rezepte aus festen
Bausteinen folgen mit PR 2. Am Leser, an der Zuordnung und an der Prüfung §8.4 ändert PR 1 nichts. Plan:
`docs/plans/anzeige/a28-leserezepte.md`.
