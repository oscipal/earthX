# A14 — Raster-Dateien gelisteter Einträge: Anzeige und Processing

- **Aufgabe:** Auftrag von Otto vom 03.12.2026 zur A-Reihe (`adr/0039`), Schwerpunkt Raster-Dateien: TIFF, GeoTIFF/COG,
  NetCDF, Zarr und ähnliche Dateien aus gelisteten Einträgen. Anders als WMS sind das echte Daten. Ziel sind Anzeige und
  Processing, soweit Lizenz und Technik es erlauben.
- **Anlass:** Im Harvest vom 01.12.2026 warteten **608 Raster-Dateien** im Stopp `display_probe` auf eine Probe, die es
  für Raster noch nicht gibt (`docs/harvest/laeufe/2026-12-01/anzeige.md`). Davon K1 379, K2 224, K1+K2 1, K3 2, K4 2.
- **Nummer:** A14 als nächste freie Nummer der A-Reihe (Vorgabe des Auftrags). `adr/0039` §10.2 vergibt A0 bis A13 mit
  A2a, A3b, A4b und A12a–A12e; A13 ist der Klick auf Kartenbilder (#505, #511). Inhaltlich ist A14 die Aufgabe **A6**
  aus `adr/0039` §10.2 („Raster: Profil `raster-file`, Wandlung nach COG, Kopie, Standard-Darstellung; NetCDF direkt“),
  erweitert um Zarr, HDF5, ZIP, Suche und Processing. Wie A6 und A14 zueinander stehen, fragt F1.
- **Autonomiestufe dieses Plans:** C, nur Dokumente.
  - Geändert sind nur dieser Plan und eine Zeile im Entscheidungslog.
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Migrationen, Registry, Profile, Fixtures, `adr/0039`, die
    Pläne A2, A4, A12, A13, der Leitfaden, `.github/`, `.claude/` und `CLAUDE.md`.
  - Die Aufgaben in §10 sind Stufe B, A14e ist Stufe C.
- **Status:** Entwurf, offen (Claude, 03.12.2026). Fragen F1–F12 in §13, alle beantwortet (Otto, 03.12.2026; F11 geändert), F13 beantwortet (Otto, 03.12.2026: kleine zuerst); O1 beantwortet: ein gemeinsamer Deckel `EARTHX_DISPLAY_STORE_CAP_GB` (§13a). Ergebnis des Prüflaufs `a14-bestand` in §2.5. Draft-PR [#514](https://github.com/oscipal/earthX/pull/514). A14a: Draft-PRs [#522](https://github.com/oscipal/earthX/pull/522) und [#523](https://github.com/oscipal/earthX/pull/523), Fragen F1–F9 beantwortet (Otto, 05.12.2026), Probelauf `a14-probe` in §10a, Messwerte in §4.3.
- **Grundlage:**
  - `ENTSCHEIDUNGEN_2026-09-18.md` §2 (AOI-Zuschnitt über partielle COG-Reads, zweistufige Anzeige, Darstellung mit
    „Apply“, Download des AOI-Zuschnitts), §4, §5; `KLAERUNGEN.md` B8 (mit Nachtrag zum Objektspeicher), B9, B10, B11
    (Nachträge 27.11. und 29.11.2026), B13 (Nachtrag 29.11.2026).
  - `adr/0002`, `adr/0007` (Zarr), `adr/0019` (Processing auf Ergebnis), `adr/0022` (Datennähe), `adr/0029` (Leseweg
    NetCDF), `adr/0032` (Bild bei jedem Zoom, §5.3 mit Nachtrag 01.12.2026), `adr/0033` (Freigabe gelisteter Einträge),
    `adr/0039` (§3, §6, §7, §8, §9, §10, §14), `adr/0041` (Standard-Look).
  - Pläne `docs/plans/anzeige/a2-pruefschritt.md`, `a4-vektor.md`, `a12-anzeige-in-der-suche.md` (§2.2, §4, §5, §10d),
    `a13-wms-klick.md`; `docs/lokale-pruefung.md`; `projektplan.md` 1.1, 1.2, 3.2, 3.3, §7.
  - Code auf `main` (419f6f0) wie in §1.2.
- **Keine Quelle abgerufen** (`adr/0002`): keine Datei, kein HEAD, kein Katalog. Die Aussagen zum Stand der Technik
  stammen aus einer Websuche nach Dokumentation (§1.4, Quellen in §14).

---

## Methode und Belegstufen

Belegstufen wie in `adr/0039`:

- **M:** in dieser Sitzung gemessen, Verfahren im Text. Gemessen ist nur die Wandlung synthetischer Raster nach COG
  (§4.3) und die Zählfunktion des Prüfblocks gegen synthetische Zeilen (§2.3). Ottos Zahlen stehen als „M, Ottos Lauf“.
- **P:** im Repo gelesen, mit Pfad.
- **S:** Suchtreffer oder Herstellerdokumentation, Wortlaut der Primärquelle nicht geprüft. Die Treiberseiten von GDAL
  (netCDF, HDF5, COG, `/vsizip/`) habe ich nicht vollständig gelesen; was davon den Bau trägt, prüft der Bau am Text
  (§10, A14a PR 1).
- **A:** eigene Ableitung, ein Argument und kein Beleg.

---

## 0. Kurzfassung

1. **Was heute fehlt [P]:** Das Profil `raster-file` erkennt TIFF, JPEG2000, ASCII-Grid und ERDAS IMG, hat aber keine
   Probe (`probe_from: A6`; `discovery/display_probe.py`, `PROBES` ohne `raster-file`). Daher der Stopp
   `display_probe`. **NetCDF, HDF5, Zarr und GRIB erkennt kein Anzeige-Profil**: Die 1 761 sichtbaren NetCDF-Einträge
   aus der Zählung von `adr/0039` (§10.1) kommen gar nicht erst in die Warteschlange. Raster in ZIP-Dateien mit
   Raster-Format (GeoTIFF, TIFF, ASCII-Grid) erkennt `raster-file`, weil `recognise` das Format vor der Endung liest
   (§2.5).
2. **Bestand (§2):** Ein Prüflauf `a14-bestand` zählt bei Otto je Gruppe (TIFF-Profil, NetCDF, HDF, Zarr, GRIB) Format,
   Endung, Lizenzklasse, Quelle, Zustand und Stand der Prüfung, dazu Größenklassen, Hosts, Dateien je Eintrag und
   Raster in ZIP. **Eine Größe aus `HEAD` ist nicht gespeichert** [P]; der Block liest stattdessen die Größe, die die
   Quelle in ihren Metadaten nennt (CKAN `size`, `byte_size`, STAC `file:size`), aus den Rohantworten. **Ergebnis
   (§2.5):** 1 736 Einträge im TIFF-Profil (1 582 mit genau einer Datei, 922 Zeilen `published`), 1 846 NetCDF (davon
   1 757 BSH-Zeitreihen mit 6–50 Dateien), 318 Raster in ZIP, rund 150 Scheinlinks auf HTML/PHP/PDF und 960 NetCDF auf
   XML; HDF 15, GRIB 4, Zarr 0.
3. **Lesbarkeit (§3):** COG und gekachelte GeoTIFF mit Übersichten liest der vorhandene `CogReader` direkt über
   `gateway`. GeoTIFF in Streifen oder ohne Übersichten, JPEG2000, ASCII-Grid, IMG, NetCDF-3 und Raster in ZIP brauchen
   eine Kopie als COG. NetCDF-4/HDF5 wird als **Kopie eines Zeitschritts einer Variable** angezeigt; gelesen wird dafür
   nur dieser Schritt über Range-Anfragen, wo der Server sie kann, und nur bei Einträgen mit einer Datei (rund 90).
   Zeitreihen aus vielen NetCDF-Dateien (BSH) sind ein späterer eigener Punkt (§3.5, A14h). Eine ZIP mit genau einem
   Raster geht in den Kopierweg (F11, A14g). Zarr und GRIB werden nur erkannt und gezählt.
4. **Kopie (§4):** verlustfrei nach `adr/0039` §6.2 unter `display/{dataset_id}/{fassung}/`, 30 Tage mit Verlängerung
   nach Prüfung der Fassung (`adr/0032` §5.3, Nachtrag 01.12.2026). Grenze 2 GB je Datei (F3). **Deckel für alles
   unter `display/`, Vektor und Raster zusammen (F12, O1, Otto): lokal 10 GB, auf dem Server 300 GB**, als ein Wert
   der Instanz (`EARTHX_DISPLAY_STORE_CAP_GB`, kommt mit der Vektor-Session). Gemessen: rund
   **10 s je GB** Wandlung mit 4 Kernen, Kopie 0,8–0,9-mal so groß wie die Quelle (synthetisch). Bekannte Größen
   (§4.5): 1 117 Dateien bis 2 GB mit zusammen 32 GB, 1 037 davon unter 10 MB; ein typischer Lauf belegt rund 2 GB,
   die 8 Dateien von 1–2 GB allein schon mehr als den lokalen Deckel. Lokal ist der Speicher der Engpass, auf dem
   Server Download und Last an der Quelle.
5. **Prüfung (§5):** wie A2/A3/A4: Probe im Harvest (HEAD und die ersten 16 KB), Job im Worker (lesen bzw. kopieren,
   dann Prüfung der Werte im Kern wie A4 F3), Stapel, Stichprobe, Freigabe nach `display_rules.yaml` ohne neue Regel.
   Zwei neue Tabellen statt einer Änderung von Migration 044 (die ist additiv festgeschrieben).
6. **Lizenz (§6):** Anzeige K1–K4 wie heute (`DisplayTier.allows`); K5 nie (nur Kartenbilder). Zuschnitt und Export
   der Werte nur K1/K2 (F12 von `adr/0039`). Processing heißt hier: ein gelisteter Raster wird Eingabe eines Rezepts.
   Das verlangt ein ADR (A14e), weil Rezept, Runner und Provenienz heute nur Registry-Einträge kennen [P].
7. **Anzeige (§7):** Standard-Look aus der Kopie bzw. Datei (Farbtabelle der Datei, sonst Graustufen 2.–98. Perzentil;
   drei Bänder `uint8` als RGB), nodata aus Datei bzw. `_FillValue`, Einheit aus CF `units` bzw. GDAL-`UNITTYPE`,
   „Apply“ wie bei vollen Einträgen. Zeit: zuerst nur der letzte Schritt (F7).
8. **Suche (§8):** eigene Kategorie „Raster“ wie „WMS“ (F9), je Zeile eine Marke mit dem Format („GeoTIFF“,
   „NetCDF“), Filter `display: ["raster"]`, „Add“ bis 1 000 (F10), „Show on map“, „Source“, Zuschnitt auf die AOI im
   Bild für alle Klassen, als Datei nur K1/K2.
9. **Schnitt (§10):** A14a Probe und Kopie TIFF (2 PRs), A14b Kachel und Karte (2 PRs), A14g Raster in ZIP (1 PR,
   direkt nach A14b), A14c NetCDF/HDF5 mit einer Datei (2 PRs), A14d Suche und Data catalogue (2 PRs), A14e ADR
   Processing (Stufe C), A14h NetCDF-Zeitreihen aus vielen Dateien (später). Reihenfolge A14a → A14b → A14g → A14c,
   A14d nach A14b, dann A14e.

---

## 1. Befund

### 1.1 Regeln [P]

| Regel | Inhalt | Folge für A14 |
|---|---|---|
| `adr/0039` §6.2 (F6 = 1) | gekachelt mit Übersichten direkt, sonst verlustfrei nach COG; ECW nie | gilt unverändert; A14 baut es |
| `adr/0039` §6.2, Grenzen | je Datei höchstens 2 GB; Datensätze aus vielen Dateien erst nach Messung | F3, F5 |
| `adr/0039` §6.2, Anzeige | Standard-Darstellung aus Metadaten, „Apply“; Statistik, Zuschnitt und Jobs beim vollen Weg | Zuschnitt/Export und Processing brauchen eine Entscheidung (§6, F8) |
| `adr/0039` §14, Folgeaufgabe (Otto 29.11.2026) | einfaches Processing für Raster aus dem Anzeige-Weg, nur K1/K2 mit bekannter Einheit: Statistik in der AOI, Zuschnitt, Export, Band-Rechnung | §6.2, A14e |
| `adr/0039` §10.2, A6 | „NetCDF direkt über den Leseweg aus `adr/0029` (Variable und Zeitschritt der Standardansicht im Plan zu klären)“ | §3.3, F6, F7 |
| `adr/0032` §5.3 mit Nachtrag 01.12.2026 | Frist 30 Tage mit Verlängerung nach Prüfung der Fassung gilt auch für `display/` | §4.4 |
| `adr/0029` (A2) | NetCDF-4/HDF5 über Verweise aus `h5py`, Range-GET mit `If-Match`; `h5py` nur in `discovery` | Verweise liegen dort im Item; für gelistete Einträge gibt es kein Item (§3.3) |
| `adr/0022` | Rechnen nah an den Daten heißt gleicher Kontinent; Objektspeicher in der Region des Rechenorts (§7.7); **keine Regel zu Kopien, Fristen oder Grenzen je Datei** | Kopie-Regeln kommen aus `adr/0039` §6.2 und `adr/0032` §5.3; §4.1 begründet die Kopie |
| `adr/0019` | Rezept kennt nur Registry-Eingaben; Runner bricht bei unbekanntem Datensatz oder Host mit Exit-Code 3 ab; Ergebnisse 7 Tage | Processing auf gelisteten Rastern braucht A14e |
| `KLAERUNGEN.md` B9 | Worker-Kern ohne Datenbank, Queue, Objektspeicher | Kopie liest der Kern aus dem Arbeitsordner, den die Hülle füllt (§5.3) |
| A1 Migrationen (F3) | jede Migration additiv, mit Rückweg unter `migrations/down/` | Migration 044 lässt sich nicht für Raster lockern (§5.3) |
| `projektplan.md` §7 | bei Compute-Relevanz Recherche mit Quellen im PR | §1.4, §14 |

### 1.2 Code [P]

| Stelle | Heute | Folge |
|---|---|---|
| `backend/catalog/profiles/display/raster-file.yaml` | erkennt `TIFF`, `GEOTIFF`, `COG`, `JPEG2000`, `JP2`, `ASCIIGRID`, `AAIGRID`, `IMG`, `HFA` …, `image/tiff`, `image/jp2`, Endungen `.tif .tiff .jp2 .asc .img`; `proprietary: [ECW, MRSID, SID]`; `cost: 2`, `per_run: 50`, `probe_from: A6` | Probe fehlt; `probe_from` wird `A14` (F1) |
| `discovery/display_probe.py`, `PROBES` | `map-wms`, `map-wmts`, `vector-file` | A14a hängt `raster-file` ein, A14c `raster-cube` |
| `discovery/display_queue.py`, `_decide` | Profil ohne Probe → Stopp `display_probe` (Abbruchregel 16); Stopps werden nur gezählt, nicht in `earthx_display_check` geschrieben | die 608 haben keine Zeile in `earthx_display_check` |
| Anzeige-Profile insgesamt | kein Profil erkennt `NETCDF`, `HDF5`, `ZARR`, `GRIB`, `.nc`, `.h5`, `.zarr` | neues Profil `raster-cube` (§5.1) |
| `discovery/probe.py`, `sniff` | liest aus den ersten 16 KB: TIFF/BigTIFF, COG-Notiz, Kachelung, Zahl der weiteren IFDs, EPSG der GeoKeys, nodata, Datentyp; NetCDF classic, HDF5, Zarr an der Adresse | die Probe von `raster-file` nutzt `sniff` unverändert |
| `discovery/netcdf_refs.py` | `h5py` auf `GatewayFile` (64-KiB-Seiten, 5–8 Anfragen je Datei); verweigert Filter außer shuffle/zlib, CF-Skalierung, Gitter ohne EPSG, ungleiche Abstände | taugt für die Probe (Variablen, Zeitachse, Gitter); für die Werte nimmt A14c die Kopie (§3.3) |
| `readers/cog.py` (`CogReader`, `asset_path`) | jede Adresse geht durch `check_url`; nur `https` | liest direkte Blöcke; Allowlist aus sichtbaren Blöcken wie A3 (`adr/0039` §8.6) |
| `readers/zarr_reader.py`, `readers/reference_store.py` | Zarr nur mit konsolidierten Metadaten, Namen aus dem Katalog, CRS aus dem Item; NetCDF-Verweise aus dem Item | für gelistete Einträge fehlt das Item; Zarr ruht (§3.4) |
| `catalog/migrations/042_listed_display.sql` | `kind` kennt `raster`; `artifact` `display/<id>/<fassung>/`; keine Spalten für Look, Variable, Zeitschritt | neue Tabelle `earthx_display_raster` (§5.3) |
| `catalog/migrations/044_display_import.sql` | Import-Tabelle mit Pflichtfeldern für Vektoren bei `done` (`geometry`, `features`) | eigene Tabelle `earthx_display_convert` (§5.3) |
| `discovery/display_check.py`, `VERDICTS` | `DisplayKind.RASTER: judge_images` (PNG-Prüfung) | Raster prüft der Kern an Werten, nicht am PNG (§5.4, F4) |
| `catalog/display_tiles.py`, `TILE_REQUESTS` | nur `map_wms`, `map_wmts` | Raster braucht keinen Eintrag, wenn F4 = 1 |
| `catalog/display.py` | `K1`, `K2`: `display`, Export ja; `K3`, `K4`: `display`, Export nein; `K5`: `display_unmodified` (nur Kartenbilder) | Raster K1–K4 sichtbar, Export K1/K2 |
| `jobs/display_import.py`, `processing/vector_import.py`, `objectstore/display.py` | Vektor-Import als Thread des Supervisors mit Kind-Prozess, Abstand je Host, Lease, Frist 30 Tage, `DISK_BYTES` 8 GB | Vorbild für die Raster-Kopie (§5.3) |
| `backend/Dockerfile`, Stufe `worker` | `gdal-bin` 3.10.3 (Debian trixie) neben dem GDAL 3.12.2 aus dem `rasterio`-Wheel | Wandlung mit dem Wheel-GDAL im Kind (§4.3), keine neue Abhängigkeit |
| `.importlinter` | `discovery` nur `adapters`, `catalog`, `gateway`; `processing` nur `access`, `readers`, `catalog`; `h5py` nur in `discovery` | Probe in `discovery`, Wandlung und Prüfung in `processing`, Hülle in `jobs`; keine Regel ändert sich |
| `earthx_listed_entry.content -> 'earthx:distributions'` | nur `href`, `format`, `media_type`, `title` | **keine Größe gespeichert**; die Rohantwort in `earthx_raw_record.raw_gzip` hat sie oft (§2.1) |

**Nachtrag A14a PR 2 (05.12.2026, Otto):** Der Kern öffnet keine Datei selbst und baut keinen Pfad (Wächter `processing/test_no_direct_open.py`, `readers/test_cog.py`; Erlaubnislisten unverändert). `readers/cog.py` bekommt dafür `local_path` (Pfad einer über `gateway` geholten Datei im Arbeitsordner: schlichter Name, kein `..`, kein Link) und `open_file` (öffnet mit dem einen Treiber, den der Aufrufer aus den ersten Bytes nennt; nur `GTiff`, `JP2OpenJPEG`, `HFA`, `AAIGrid`, kein VRT). Quelle, Kopie und direkte Lesung gehen darüber.

### 1.3 Zahlen [M, Ottos Lauf]

- **Lauf 01.12.2026** (`docs/harvest/laeufe/2026-12-01/anzeige.md`): `raster-file` erkannt K1 379, K1+K2 1, K2 224,
  K3 2, K4 2; **gestoppt `display_probe` 608**. Keine Probe, keine Prüfung, kein Block.
- **Zählung 28.11.2026** (`adr/0039` §10.1, berichtigt 29.11.): `raster_convert` (TIFF, JPEG2000, ASCII-Grid) 821
  sichtbar erlaubt, dazu 882 in `link_hidden`; `raster_read` (NetCDF) 1 761, dazu 71 in `link_hidden`;
  `raster_cube` (HDF, GRIB) 16; COG und Zarr als eigene Angabe **0**; `archive` (ZIP) 5 073.
- Die Zählung von `adr/0039` nimmt Format, Medientyp und Endung; die 821 der Zählung und die 608 des Laufs messen
  verschieden (Zählung inkl. Einträgen mit Kartendienst; der Lauf zählt je Eintrag nur das billigste Profil). Den
  Unterschied klärt `a14-bestand` (§2.5: die Warteschlange liest nur `published`).

### 1.4 Stand der Technik [S]

| Thema | Befund | Quelle |
|---|---|---|
| COG | Kopf und Übersichten vorn, Blöcke über HTTP-Range; GDAL-Treiber `COG` mit `BLOCKSIZE`, `OVERVIEW_RESAMPLING`, `PREDICTOR` (nicht bei LERC) | gdal.org COG; cogeo.org |
| GeoTIFF ohne COG | Streifen oder fehlende Übersichten: Herauszoomen liest große Teile der Datei | `adr/0039` §6.1; cogeo.org |
| JPEG2000 über Netz | Fensterlesen nicht verlässlich effizient (122 statt 2 Anfragen) | gdal-dev 11/2024 (in `adr/0039` §2.2) |
| NetCDF über HTTP | netCDF-C liest klassische Dateien über Byte-Ranges (`#mode=bytes`), braucht `Accept-Ranges` und `Content-Length`; GDAL meldet „Range downloading is not supported“ bei Servern ohne Range | docs.unidata.ucar.edu (byterange); gdal-dev 02/2024 |
| NetCDF-4/HDF5 in der Cloud | ohne „paged aggregation“ verstreute Metadaten und viele kleine Anfragen; Seiten 4 KB als Standard, für die Cloud 4–32 MB empfohlen; Chunks 1–4 MiB | guide.cloudnativegeo.org (HDF/NetCDF); NASA/HDF Group (ntrs.nasa.gov) |
| HDF5/NetCDF behalten oder wandeln | wenn HDF5/NetCDF nicht verlangt ist: Zarr erwägen; sonst virtuelle Zarr-Verweise (kerchunk, Icechunk) | guide.cloudnativegeo.org |
| Zarr / GeoZarr | GeoZarr ist OGC-Entwurf, nur Zarr v3; seit 10/2025 modulare Konventionen (u. a. `multiscales`), Ziel Candidate-Status; TiTiler-GeoZarr „experimental“ | zarr.dev/geozarr-spec; github.com/zarr-developers/geozarr-spec; ogc.org |
| ZIP über HTTP | `/vsizip//vsicurl/…` liest Dateien in ZIP ohne vollen Download; schnelles Springen in **komprimierten** Einträgen nur mit SOZip-Index | gdal.org Virtual File Systems |
| Speicher | Hetzner 1 TB im Grundpreis (Quellen widersprüchlich), danach 1 €/TB; Preis über 1 TB offen (`adr/0042` O-K3) | `adr/0039` §2.2; `adr/0042` |

---

## 2. Bestand: Prüflauf `a14-bestand`

### 2.1 Was gezählt wird

Gelesen wird nur die lokale Datenbank (Stand `main`), keine Quelle, kein Dienst wird gestartet. Gezählt werden
Einträge in `published`, `link_hidden`, `in_review` und `needs_rule` mit mindestens einer Raster-Ressource. Gruppen:

- `raster-file`: was das Profil heute erkennt (über `recognise` aus `catalog/display_profiles.py`, also genau wie die
  Warteschlange);
- `netcdf`, `hdf`, `zarr`, `grib`: Format, Medientyp oder Endung nach einer Liste im Block (kein Profil erkennt sie);
- Raster in ZIP: Importe von A4 mit `zip_none`/`zip_many`, deren Endungsliste Raster nennt.

| Datei | Spalten | Zweck |
|---|---|---|
| `bestand.csv` | Gruppe, Format laut Ressource, Endung, Lizenzklasse, Quelle, Zustand, Stand der Prüfung, Einträge | Punkt 1 des Auftrags; Stand `no_check` heißt: keine Zeile in `earthx_display_check` (so die 608 Stopps) |
| `groessen.csv` | Gruppe, Lizenzklasse, Größenklasse, Dateien, Summe MB | Speicher und Download (§4); `unknown`, wo die Quelle keine Größe nennt |
| `hosts.csv` | Gruppe, Host, Einträge (je Gruppe die 25 größten) | Last je Host (§4.5) |
| `vielfach.csv` | Gruppe, Raster-Ressourcen je Eintrag (`1`, `2-5`, `6-50`, `>50`), Einträge | F5 (Mosaik) |
| `zip.csv` | Grund, Endung, Importe | F11 (Raster in ZIP) |

**Größe:** `HEAD` speichert der Lauf für Raster nicht (Stopp vor der Probe), und `earthx:distributions` trägt keine
Größe [P]. Der Block entpackt deshalb `earthx_raw_record.raw_gzip` der gezählten Einträge und nimmt die Größe, die die
Quelle selbst nennt (CKAN `size`/`byte_size`, DCAT `byteSize`, STAC `file:size`), wenn sie neben derselben Adresse
steht. Das ist eine Angabe der Quelle, keine Messung; die Probe von A14a misst sie mit `HEAD`.

Ausgegeben werden nur Codes, Zahlen, Quellen-IDs und Hosts, wie in `a4-zaehlung` und `a13-bestand`; nie eine Adresse,
ein Titel oder eine ID eines Eintrags.

### 2.2 Block

Der Block gibt ein Python-Skript über die Standardeingabe an `python -` im Dienst `harvest-display`, mit dessen Image
und Mounts (`docker compose --profile harvest run --rm --no-deps -T`, wie `a4b-bestand` in #513). Das Skript liest mit
den Umgebungsvariablen `PG*` des Dienstes über eine Verbindung mit `read_only`, lädt Profile und Lizenzen wie der
Prüfschritt und schreibt CSV nach Standardausgabe; der Block legt sie in `$out` ab.

**Berichtigung 03.12.2026 (Ottos erster Lauf):** Im Dienst `harvest` warf `read_display_profiles` „display: the
directory cannot be read (FileNotFoundError)“. Die Profile unter `backend/catalog/profiles/display/` kommen nicht ins
Image; `harvest-display` bindet sie aus dem Checkout schreibgeschützt nach `/app/catalog/profiles/display` ein
(`docker-compose.yml`), ebenso `display_rules.yaml`, `onboarding.yaml` und `blocked.yaml`. Der Block schreibt nichts in
die Mounts. Es ist ASCII, weil Windows
PowerShell 5.1 Text an native Programme in `$OutputEncoding` (ASCII) schickt. Keine `"` in Argumenten an `docker`.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 514 -Name a14-bestand
```

<!-- local-check:a14-bestand -->
```powershell
$ErrorActionPreference = 'Stop'
$py = @'
import gzip
import json
import re
import sys
from collections import Counter, defaultdict

CUBE = {'NETCDF': 'netcdf', 'NC': 'netcdf', 'NETCDF4': 'netcdf', 'NETCDF3': 'netcdf', 'HDF': 'hdf', 'HDF5': 'hdf',
        'H5': 'hdf', 'HDF4': 'hdf', 'HDFEOS': 'hdf', 'ZARR': 'zarr', 'GRIB': 'grib', 'GRIB2': 'grib', 'GRB': 'grib'}
CUBE_MEDIA = {'application/x-netcdf': 'netcdf', 'application/netcdf': 'netcdf', 'application/x-hdf5': 'hdf',
              'application/x-hdf': 'hdf', 'application/x-grib': 'grib', 'application/wmo-grib': 'grib'}
CUBE_EXT = {'.nc': 'netcdf', '.nc4': 'netcdf', '.cdf': 'netcdf', '.h5': 'hdf', '.hdf': 'hdf', '.he5': 'hdf',
            '.hdf5': 'hdf', '.zarr': 'zarr', '.grib': 'grib', '.grb': 'grib', '.grb2': 'grib', '.grib2': 'grib'}
SIZE_KEYS = ('size', 'byte_size', 'byteSize', 'file:size', 'dcat:byteSize')
BUCKETS = ((10**7, 'a <10 MB'), (10**8, 'b 10-100 MB'), (10**9, 'c 100 MB-1 GB'), (2 * 10**9, 'd 1-2 GB'),
           (10**10, 'e 2-10 GB'), (None, 'f >10 GB'))
RASTER_EXT = ('.tif', '.tiff', '.jp2', '.asc', '.img', '.nc', '.h5', '.hdf', '.grib', '.grb', '.ecw', '.sid')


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


def group_of(resource, profiles, recognise):
    profile = recognise(resource, profiles)
    if profile is not None:
        return profile.name if profile.name == 'raster-file' else None
    fmt = token(resource.get('format'))
    if fmt in CUBE:
        return CUBE[fmt]
    media = str(resource.get('media_type') or '').split(';', 1)[0].strip().lower()
    if media in CUBE_MEDIA:
        return CUBE_MEDIA[media]
    return CUBE_EXT.get(extension(resource.get('href')))


def licence_class(ref, terms):
    if not ref:
        return 'none'
    classes = [term.licence_class if (term := terms.get(part)) else None for part in ref.split('+')]
    return 'unknown' if None in classes else '+'.join(sorted(set(classes)))


def sizes_in(raw):
    found = {}

    def walk(node):
        if isinstance(node, dict):
            href = node.get('url') or node.get('href') or node.get('accessURL') or node.get('downloadURL')
            for key in SIZE_KEYS:
                value = node.get(key)
                if isinstance(href, str) and isinstance(value, (int, float, str)) and str(value).strip().isdigit():
                    found[href.strip()] = int(str(value).strip())
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(raw)
    return found


def bucket(size):
    if size is None:
        return 'unknown'
    for limit, name in BUCKETS:
        if limit is None or size < limit:
            return name
    return 'unknown'


def host(href):
    found = re.match(r'^https?://([^/:?#@]+)', str(href or '').strip(), re.IGNORECASE)
    return found.group(1).lower() if found else '-'


def count(rows, raw_of, profiles, recognise, terms):
    bestand, sizes, hosts, many = Counter(), Counter(), defaultdict(Counter), Counter()
    mb = Counter()
    for dataset_id, source_id, key, state, ref, dists, outcome, reason, kind in rows:
        resources = [r for r in (dists or []) if isinstance(r, dict)]
        hits = [(g, r) for r in resources if (g := group_of(r, profiles, recognise))]
        if not hits:
            continue
        cls = licence_class(ref, terms)
        status = 'block:' + kind if kind else (f'{outcome}:{reason}' if outcome else 'no_check')
        known = sizes_in(raw_of(source_id, key)) if raw_of else {}
        seen = set()
        per_group = Counter(g for g, _ in hits)
        for g, n in per_group.items():
            many[(g, '1' if n == 1 else '2-5' if n <= 5 else '6-50' if n <= 50 else '>50')] += 1
        for g, r in hits:
            line = (g, token(r.get('format')) or '-', extension(r.get('href')), cls, source_id, state, status)
            if line not in seen:
                seen.add(line)
                bestand[line] += 1
            size = known.get(str(r.get('href') or '').strip())
            sizes[(g, cls, bucket(size))] += 1
            mb[(g, cls, bucket(size))] += (size or 0) / 1e6
        for g in per_group:
            hosts[g][host(next(r for gg, r in hits if gg == g).get('href'))] += 1
    return bestand, sizes, mb, hosts, many


SQL = """
SELECT e.dataset_id, e.source_id, e.source_key, e.state, e.license_ref, e.content -> 'earthx:distributions',
       c.outcome, c.reason, d.kind
FROM public.earthx_listed_entry e
LEFT JOIN public.earthx_display_check c ON c.dataset_id = e.dataset_id
LEFT JOIN public.earthx_listed_display d ON d.dataset_id = e.dataset_id
WHERE e.state IN ('published', 'link_hidden', 'in_review', 'needs_rule')
  AND jsonb_typeof(e.content -> 'earthx:distributions') = 'array'
"""
ZIP_SQL = """
SELECT reason, unnest(detail) AS ext, count(*) FROM public.earthx_display_import
WHERE reason IN ('zip_none', 'zip_many') GROUP BY 1, 2 ORDER BY 1, 3 DESC
"""


def main(what):
    import psycopg
    from earthx.catalog.display_profiles import read_display_profiles, recognise
    from earthx.catalog.licences import load_licences
    from earthx.catalog.sources import read_sources

    profiles = read_display_profiles()
    terms = load_licences(read_sources()).terms
    with psycopg.connect() as conn:
        conn.read_only = True
        if what == 'zip':
            print('reason,detail,imports')
            for reason, ext, n in conn.execute(ZIP_SQL):
                if any(str(ext).endswith(x) for x in RASTER_EXT):
                    print(f'{reason},{ext},{n}')
            return
        rows = conn.execute(SQL).fetchall()

        def raw_of(source_id, key):
            got = conn.execute('SELECT raw_gzip FROM public.earthx_raw_record WHERE source_id = %s AND source_key = %s',
                               (source_id, key)).fetchone()
            if not got or got[0] is None:
                return None
            try:
                return json.loads(gzip.decompress(got[0]))
            except (OSError, ValueError):
                return None

        bestand, sizes, mb, hosts, many = count(rows, raw_of if what == 'groessen' else None, profiles, recognise, terms)
    if what == 'bestand':
        print('group,format,ext,licence_class,source,state,status,entries')
        for line, n in sorted(bestand.items()):
            print(','.join(line) + f',{n}')
    elif what == 'groessen':
        print('group,licence_class,size,files,total_mb')
        for line, n in sorted(sizes.items()):
            print(','.join(line) + f',{n},{mb[line]:.0f}')
    elif what == 'hosts':
        print('group,host,entries')
        for g in sorted(hosts):
            for h, n in hosts[g].most_common(25):
                print(f'{g},{h},{n}')
    elif what == 'vielfach':
        print('group,raster_resources,entries')
        for (g, n_class), n in sorted(many.items()):
            print(f'{g},{n_class},{n}')
    else:
        raise SystemExit(f'unknown output {what}')


if __name__ == '__main__':
    main(sys.argv[1])
'@
$files = [ordered]@{
    'bestand'  = 'bestand.csv'
    'groessen' = 'groessen.csv'
    'hosts'    = 'hosts.csv'
    'vielfach' = 'vielfach.csv'
    'zip'      = 'zip.csv'
}
foreach ($what in $files.Keys) {
    $path = Join-Path $out $files[$what]
    Remove-Item -LiteralPath $path -ErrorAction SilentlyContinue
    Write-Host "Zaehle $what ..."
    $lines = $py | docker compose --profile harvest run --rm --no-deps -T --entrypoint python harvest-display - $what
    if ($LASTEXITCODE -ne 0) { throw "python endete mit Exit-Code $LASTEXITCODE bei $what" }
    $lines | Out-File -Encoding utf8 $path
    if (@($lines).Count -lt 1) { throw "$what ist leer" }
    Write-Host ('{0,-9} {1} Zeilen' -f $what, [math]::Max(0, @($lines).Count - 1))
}
Write-Host 'Fertig.'
```
<!-- /local-check -->

Erwartet: in `bestand.csv` je Gruppe die Formate (`GEOTIFF`, `TIFF`, `NETCDF` …) mit Klasse und Quelle, die 608 als
`raster-file` mit `no_check` in `published`; in `groessen.csv` ein großer Teil `unknown`.

### 2.3 Was davon geprüft ist [M]

Die Zählfunktion des Skripts (`count`) lief in dieser Sitzung gegen vier synthetische Zeilen mit den echten Profilen
aus `backend/catalog/profiles/display/`: GeoTIFF mit Größe aus einer CKAN-Rohantwort (Klasse `c 100 MB-1 GB`), zwei
NetCDF-Ressourcen in einem Eintrag (Gruppe `netcdf`, `2-5`), ZIP (fällt korrekt heraus, gehört zu `vector-file`),
JPEG2000 über den Medientyp mit Block. Ergebnisse wie erwartet. **Nicht gelaufen** sind die Abfragen gegen Postgres
und der PowerShell-Teil (keine Datenbank mit Inhalt und kein PowerShell in der Sitzung).

### 2.4 Wofür die Zahlen gebraucht werden

| Zahl | entscheidet |
|---|---|
| Anteil `GEOTIFF`/`TIFF` gegen `JPEG2000`, `ASC`, `IMG` | wie viel direkt bleiben könnte (nur TIFF kann COG sein); die Probe weiß es genau |
| Größenklassen | Grenze F3; wie schnell der gemeinsame Deckel (lokal 10 GB) voll ist; Dauer der ersten Läufe (§4.5) |
| Hosts | Takt und Budget je Host (§4.5) |
| `vielfach.csv` | F5: wie viele Einträge mehrere Dateien haben |
| `netcdf` je Quelle | ob A14c vor A14d kommt (Reihenfolge nach Zahl, `adr/0039` F13) |
| `zip.csv` | F11 |
| `zarr`, `grib`, `hdf` | ob sie ruhen dürfen (§3.4) |

### 2.5 Ergebnis [M, Ottos Lauf 03.12.2026]

Lauf von PR 514 auf Stand 976b336, alle fünf Ausgaben ohne Fehler: `bestand.csv` 97 Zeilen, `groessen.csv` 40,
`hosts.csv` 32, `vielfach.csv` 9, `zip.csv` 0. `groessen.csv` kam nachgereicht und ist in §4.5
ausgewertet.

**Lesart:** `bestand.csv` zählt je Zeile die Einträge mit dieser Kombination aus Format, Endung, Lizenz, Quelle und
Zustand. Ein Eintrag mit mehreren Ressourcen verschiedener Endung steht in mehreren Zeilen; die Summen je Gruppe (TIFF
1 788, NetCDF 2 739) liegen deshalb über der Zahl der Einträge aus `vielfach.csv`. `hosts.csv` und `vielfach.csv`
zählen jeden Eintrag einmal, über alle vier Zustände. Die Dateien beginnen mit einer BOM (`Out-File -Encoding utf8`
unter PowerShell 5.1); beim Einlesen `utf-8-sig`.

**Einträge je Gruppe** (`vielfach.csv`):

| Gruppe | Einträge | 1 Datei | 2–5 | 6–50 | >50 |
|---|---|---|---|---|---|
| `raster-file` | 1 736 | 1 582 | 117 | 37 | 0 |
| `netcdf` | 1 846 | 77 | 12 | 1 757 | 0 |
| `hdf` | 15 | 15 | 0 | 0 | 0 |
| `grib` | 4 | 1 | 3 | 0 | 0 |
| `zarr` | 0 | | | | |

**TIFF-Profil nach Endung und Zustand** (Zeilen von `bestand.csv`):

| Endung | `published` | `link_hidden` | `in_review` | `needs_rule` | zusammen |
|---|---|---|---|---|---|
| `.tif`, `.tiff` | 369 | 745 | 7 | 7 | 1 128 |
| ohne Endung | 156 | 27 | 3 | 1 | 187 |
| `.zip` | 293 | 14 | 1 | 10 | 318 |
| `.html`, `.php`, `.ashx`, `.pdf`, `.csv` | 104 | 46 | 0 | 2 | 152 |
| `.asc` | 0 | 2 | 0 | 1 | 3 |
| **zusammen** | **922** | **834** | **11** | **21** | **1 788** |

- **Format laut Quelle:** `TIFF` 1 401, `GEOTIFF` 317, `GRIDASCII` 36 (nur in ZIP), `BIN` 14, `TIF` 9, `JPEG2000` 2,
  Rest 9. Das Format der Quelle sagt wenig: `BIN`, `OCTET`, `UNKNOWN`, `PGPKEYS` kommen vor.
- **Lizenz:** K1 920, K2 826, K1+K2 3 (Anzeige mit Export, 1 749); K3 3, K4 7, K3+K4 8 (Anzeige ohne Export, 18);
  ohne Regel 21 (`needs_rule`); **K5 0**.
- **Quellen:** `govdata` 1 409, `opendata-swiss` 379.
- **Stand der Prüfung:** `no_check` 1 783, `block:map_wms` 4 (haben schon einen WMS-Block), `noted:layer_ambiguous` 1.
- **Hosts:** `opendata.schleswig-holstein.de` 540, `lahr.terragis.de` 245, `ge.ch` 169,
  `opendatarepo.lsh.uni-kiel.de` 161, `files.geo.so.ch` 69, `www.stadt-zuerich.ch` 55; die vier größten tragen 1 115
  der 1 736 Einträge (64 %).

**NetCDF:** 2 739 Zeilen, davon `.nc` 1 768, **`.xml` 960**, ohne Endung 8, `.csv` 3; K2 2 724; `govdata` 2 733;
`published` 2 645. Host `gdi.bsh.de` mit 1 832 Einträgen, dazu `opendata.dwd.de` 8 und `www.envidat.ch` 6. Die 1 757
Einträge mit 6–50 Dateien sind Zeitreihen des BSH, zusammen rund 74 000 Dateien (Otto).

**HDF:** 15 (`opendata.dwd.de` 12, `data.ub.uni-muenchen.de` 3; `HDF5` 12, `HDF` 3). **GRIB:** 4 (3 × `.grib2` aus
`fsdi-stac` auf `rgw.cscs.ch`, 1 aus `govdata`). **Zarr:** 0.

**ZIP:** `zip.csv` ist leer. Kein Vektor-Import (A4) endete bisher mit `zip_none` oder `zip_many` und einer
Raster-Endung.

**Was daraus folgt:**

1. **608 im Lauf gegen 922 `published`:** Die Warteschlange liest nur `published` (`discovery/display_queue.py:120`)
   und stoppt vor der Probe noch bei Lizenz, `http_only`, Zugangsdaten, gesperrtem Host, Konto und Wartezeit
   (`display_queue.py:226–252`) [P]. Dazu zählt `bestand.csv` Zeilen, nicht Einträge. Die 834 Zeilen in `link_hidden`
   (fast alle `.tif`, K1/K2) kommen erst in die Warteschlange, wenn ihr Eintrag wieder `published` ist; das ist Sache
   der Linkprüfung, nicht von A14.
2. **Kandidaten für die Probe:** 525 Zeilen `published` mit `.tif`/`.tiff` oder ohne Endung. Ob `direct` oder
   `convert`, sagt erst die Probe.
3. **Raster in ZIP:** 318 Zeilen (Otto: rund 330), 293 davon `published`, fast alle K2 (289); `GEOTIFF` 198, `TIFF` 81,
   `GRIDASCII` 36, `TIF` 3. Sie erreichen `vector-file` nie, weil `recognise` das Format vor der Endung liest
   (`catalog/display_profiles.py:155`) [P]; daher ist `zip.csv` leer. ZIP mit dem Format `ZIP` (5 073 in `adr/0039`
   §10.1) gehen weiter an `vector-file`; ein Raster darin endet dort mit `zip_none`. → F11 neu, A14g (§4.6).
4. **Scheinlinks:** 152 Zeilen mit TIFF-Format zeigen auf `.html` (89), `.php` (47), `.ashx` (10), `.pdf` (5) oder
   `.csv` (1); 960 NetCDF-Zeilen auf `.xml`; 2 `.asc` mit dem Format `PGPKEYS` sind Signaturen, kein ASCII-Grid.
   `.php` und `.ashx` können echte Downloads sein. → Probe prüft den Inhaltstyp (§5.2).
5. **NetCDF:** F6/F7 greifen nur für die rund 90 Einträge mit einer bis fünf Dateien; nach F5 kommen zuerst die 77
   mit genau einer dran, die 12 mit 2–5 bekommen `many_files`. Die BSH-Zeitreihen sind ein eigener späterer Punkt
   (§3.5).
6. **HDF, GRIB, Zarr** sind zu wenige für einen eigenen Weg; sie ruhen weiter (§3.4).
7. **Last und Läufe:** Mit `per_run` 50 braucht schon der veröffentlichte Teil ohne ZIP und Scheinlinks (525) gut zehn
   Läufe; `max_per_host` 500 (`display_rules.yaml`) greift erst danach. Ob der lokale Deckel von 10 GB für einen Lauf
   reicht, steht in §4.5: meist ja, außer der Lauf trifft die wenigen großen Dateien.
8. **Reihenfolge:** Nach Zahl (`adr/0039` F13) läge NetCDF vorn (1 846 gegen 1 736 Einträge), aber A14c erreicht
   nur rund 90 davon. Otto: A14b vor A14c (§10).

---

## 3. Lesbarkeit aus der Ferne

### 3.1 Übersicht

| Form | direkt über `gateway`? | Weg | Beleg |
|---|---|---|---|
| **COG** (Notiz `LAYOUT=IFDS_BEFORE_DATA`/`COG` im Kopf) | ja, 1–2 Range-Anfragen je Kachel | `CogReader` wie heute, Block ohne Kopie (`direct`) | P (`discovery/probe.py`, `readers/cog.py`); S (cogeo) |
| **GeoTIFF gekachelt mit Übersichten**, IFDs vorn | ja | wie COG | P (`sniff` zählt weitere IFDs); A |
| GeoTIFF gekachelt, Übersichten fehlen oder liegen hinter den Daten | volle Auflösung ja, Herauszoomen liest die ganze Datei | Kopie (F2) | `adr/0039` §6.1 |
| GeoTIFF in Streifen | nein | Kopie | `adr/0039` §6.1 |
| TIFF ohne GeoKeys (Scan, Bild mit `.tfw`) | — | Notiz `no_georef` (Regel 11); `.tfw` liegt nicht in der Ressource | P (`sniff` gibt `epsg: None`); A |
| BigTIFF | wie TIFF | wie TIFF | P (`sniff`) |
| JPEG2000, ASCII-Grid, ERDAS IMG | nein | Kopie | `adr/0039` §6.1 |
| ECW, MrSID | nie | Abbruchregel 12 (schon heute im Profil) | P |
| NetCDF-3 (classic) | Kopf in den ersten Bytes, Werte zusammenhängend je Variable bzw. verschränkt je Datensatz | Kopie eines Schritts (§3.3) | S (netCDF-C byterange); A |
| NetCDF-4/HDF5 | Range möglich, aber viele kleine Anfragen ohne „paged aggregation“ | Probe mit `h5py` (5–8 Anfragen), Kopie eines Schritts (§3.3) | P (`netcdf_refs.py`); S (cloudnativegeo) |
| HDF4, HDF-EOS | nein (GDAL-Treiber `HDF4` fehlt im Wheel) | gezählt, Notiz `driver_missing` (Regel 16) | M (`adr/0039`, 147 Treiber, `HDF5` ja, `HDF4` nicht gelistet) |
| Zarr | nur mit konsolidierten Metadaten und Namen aus einem Katalog | gezählt, ruht (§3.4) | P (`zarr_reader.py`); `adr/0007` |
| GRIB | Treiber vorhanden | gezählt, außerhalb des Schnitts (`adr/0039` §10.2 „Nicht im Schnitt“) | P |
| ZIP mit genau einem Raster (GeoTIFF, TIFF, ASCII-Grid) | `/vsizip//vsicurl/` springt nur in **unkomprimierten** Einträgen oder mit SOZip effizient | Kopie wie eine Datei ohne Kacheln: entpacken, dann COG; 2 GB entpackt (F11, A14g, §4.6) | S (gdal.org VFS) |
| ZIP mit mehreren Rastern | — | bleibt gelistet, Notiz `zip_many`, gezählt (F11) | Otto, 03.12.2026 |

**Regel für „direkt“ [A]:** Die Probe liest `Range: bytes=0-16383`. Nur wenn der Server `206` antwortet **und** `sniff`
COG oder „gekachelt mit mindestens einer weiteren IFD“ meldet, wird der Block `direct`. Ein Server ohne Range (`200`
mit ganzem Körper) liefert nie direkt; die Probe bricht das Lesen nach 16 KB ab, und die Datei wird kopiert, wenn sie
unter der Grenze liegt.

### 3.2 Direkt gelesen: was dabei gilt

- **Allowlist:** wie bei Kartenbildern aus den sichtbaren Blöcken in Postgres (`adr/0039` §8.6), je Prozess kurz
  gecacht; `CogReader` bekommt seine `AssetPath` nur über `check_url` [P].
- **Grenzen je Host:** der Zähler für GDAL-Verbindungen (`readers/limits.py`) gilt im `tiler` wie für volle Einträge;
  Hosts des Anzeige-Wegs bekommen die Vorgabewerte (2 Verbindungen, `adr/0039` §8.6).
- **Fassung:** `ETag`, `Last-Modified`, `Content-Length` als Hash wie `vector_version` (`display_probe.py`). Ändert die
  Quelle die Datei, ist der Block bis zur nächsten Prüfung veraltet; GDAL liest dann Blöcke einer anderen Datei. Dagegen:
  Nachprüfung je Lauf mit `HEAD` (wie Vektoren) und Verbergen bei geänderter Fassung, bis sie geprüft ist [A].
- **Last an der Quelle:** je angezeigter Kachel 1–2 Range-Anfragen; keine Vorab-Last.

### 3.3 NetCDF und HDF5

`adr/0029` liest NetCDF-4 über Verweise, die `discovery` je Zeitschritt ins **Item** schreibt. Gelistete Einträge
haben kein Item und keine Registry-Zeile; die Verweise müssten in Postgres liegen (je Chunk eine Zeile oder ein
JSON-Block je Schritt). Drei Wege [A]:

| | Weg | Bewertung |
|---|---|---|
| N-a | **Kopie eines Schritts:** Probe mit `h5py` (`discovery`), Job liest nur diesen Schritt über GDAL `/vsicurl/` (Range, 8–9 Anfragen) bzw. lädt die Datei bis zur Grenze, schreibt eine COG-Kopie | eine Pipeline mit TIFF; Kopie klein (195 KB bzw. 973 KB je Tag gemessen, `adr/0029` §4); Zeitachse nur ein Schritt |
| N-b | Verweise in Postgres, Leser `ReferenceStore` wie volle Einträge | alle Schritte, keine Kopie; neue Tabelle mit vielen Zeilen, `If-Match`-Pflicht, nur NetCDF-4 ohne CF-Skalierung (`netcdf_refs.py` verweigert sie) |
| N-c | alle Schritte als Bänder einer COG-Kopie | Zeitleiste im Bild möglich; Datei so groß wie die Quelle, ganzer Download |

**Empfehlung N-a** mit F6 (Variable) und F7 (Zeitschritt). GDAL im Wheel hat `netCDF` und `HDF5` [M, `adr/0039`] und
rechnet `scale_factor`/`add_offset`, `_FillValue` und `units` in die Metadaten der Kopie [S]. `/vsicurl/` an GDAL ist
nach `adr/0029` Option B „geduldet“; die Adresse passiert vorher `check_url` (B8). Die Probe in `discovery` liest:

- NetCDF-3: den Kopf aus den ersten 16 KB (Dimensionen, Variablen, Attribute); reicht er nicht, Notiz
  `header_too_large` [A];
- NetCDF-4/HDF5: mit `GatewayFile` aus `netcdf_refs.py` Gruppen, Variablen, Dimensionen, `grid_mapping`, Zeitachse.

Die Probe entscheidet nach CF: Datenvariablen mit zwei räumlichen Dimensionen (plus höchstens einer Zeitdimension),
ohne Koordinaten- und Grenzvariablen. Gitter: 1-D `lat`/`lon` gleichmäßig → EPSG:4326; `grid_mapping` mit EPSG-Code
oder `crs_wkt` → dieses; sonst Notiz `crs_unknown` (Regel 11); 2-D `lat`/`lon` (krummlinig) → Notiz
`grid_curvilinear`, gezählt. Weitere Dimensionen (Höhe, Ensemble) → Notiz `extra_dimension`, gezählt.

### 3.4 Was ruht

- **Zarr:** Bestand 0 in der Zählung von `adr/0039`. `zarr_reader.py` braucht Namen und CRS aus einem Katalog. Das
  Profil `raster-cube` erkennt Zarr und zählt nur (Stopp 16, „kommt mit A14f“), bis `a14-bestand` Einträge zeigt.
  Wiedervorlage wie A9. **Nachtrag A14a (F5, Otto 05.12.2026):** `zarr` steht bis A14f nicht in `sniffed`; ein
  Onboarding-Kandidat in Zarr wird wieder gelistet statt auf dem Anzeige-Weg gehalten. Gelistete Zarr-Einträge zählt
  der Anzeige-Schritt weiter über Format und Endung.
- **GRIB, HDF4/HDF-EOS:** erkannt und gezählt; GRIB bleibt nach `adr/0039` §10.2 außerhalb des Schnitts.
- **Mosaik aus vielen Dateien** (z. B. ein DGM aus Kacheln): F5; 154 TIFF-Einträge mit 2–50 Dateien (§2.5).

### 3.5 Später: NetCDF-Zeitreihen aus vielen Dateien (A14h)

Die 1 757 BSH-Einträge mit 6–50 NetCDF-Dateien (zusammen rund 74 000, §2.5) sind Zeitreihen: je Datei ein Zeitraum.
Für sie gelten F6/F7 nicht, und A14c baut sie nicht (Otto, 03.12.2026); bis dahin tragen sie die Notiz `many_files`.

Bezug ist `adr/0029`: Dort liest `discovery` NetCDF-4 über Verweise je Zeitschritt ins Item, und genau das bräuchte
eine Zeitreihe auch hier (Weg N-b aus §3.3, Verweise in Postgres statt im Item), dazu eine Zeitleiste. Offen für einen
eigenen Plan: ob die 960 `.xml`-Ressourcen derselben Einträge Kataloge der Dateien sind (dann liefern sie die Liste
ohne Raten) [A]; wie viele Zeilen Verweise bei rund 74 000 Dateien entstehen; ob gleiche Gitter je Reihe die Prüfung
auf eine Datei je Reihe verkürzen. Wiedervorlage nach A14c mit den Zahlen der ersten Läufe.

---

## 4. Umwandlung und Kopie

### 4.1 Wann eine Kopie nötig ist

Eine Kopie in den eigenen Objektspeicher entsteht nur, wo direktes Lesen keine brauchbaren Kacheln gibt (§3.1). Das
ist die Regel R-a aus `adr/0039` §6.2. `adr/0022` widerspricht nicht: Es regelt den Rechenort (EU/CH) und den
Objektspeicher in der Region des Rechenorts (§7.7), keine Kopien [P]. Eine Kopie verkürzt zudem die Kachelzeit, weil
der Objektspeicher neben dem `tiler` liegt (Q statt U+Q, `adr/0022` §3) [A].

**Verlustfrei** wie `adr/0039` §6.2: gleiche Werte, Datentyp, CRS, nodata, keine Neuabtastung; dazu nur Kachelung 512,
Kompression DEFLATE (Prädiktor 2 bei Ganzzahl, 3 bei Gleitkomma) und Übersichten (`average`, bei Farbtabelle oder
Ganzzahl mit höchstens 64 Werten `mode`). Bei NetCDF ist die Kopie ein Ausschnitt (eine Variable, ein Schritt); die
Werte des Schritts bleiben unverändert.

**Nachtrag A14a PR 1 (03.12.2026) [M]:** Die Treiberseiten auf gdal.org waren aus der Sitzung nicht erreichbar. Gelesen
ist stattdessen die Liste der Erstellungsoptionen, die der COG-Treiber des Wheels selbst meldet (GDAL 3.12.2 in
`rasterio` 1.5.2). Abweichend von dem, was der Plan stillschweigend annimmt, sind die Vorgaben dort: `COMPRESS` LZW,
`PREDICTOR` FALSE, `OVERVIEW_RESAMPLING` ohne genannte Vorgabe, `BLOCKSIZE` 512. Der Kern setzt
deshalb `COMPRESS=DEFLATE`, `PREDICTOR` (2 oder 3) und `OVERVIEW_RESAMPLING` (`average` oder `mode`) ausdrücklich;
`BLOCKSIZE=512` ebenfalls, damit eine andere Vorgabe späterer Fassungen nichts ändert. `/vsizip/` (SOZip) ist nicht am
Text geprüft; das holt A14g nach (Frage F1 im PR).

### 4.2 Grenzen je Datei (Vorschlag [A])

| Grenze | Wert | Grund |
|---|---|---|
| Größe der Quelle | 2 GB (`adr/0039` §6.2; F3); unbekannte Größe: Abbruch beim Lesen über 2 GB, Notiz `too_large`. Die Grenze gilt für Kopien: Eine Datei über 2 GB wird nur direkt gelesen, wenn sie direkt lesbar ist (§5.2 Schritt 4) **und** interne Übersichten hat; sonst `too_large` (A14a F4, Otto 05.12.2026) | `DISK_BYTES` 8 GB des Worker-Arbeitsordners (`jobs/display_import.py`): Quelle + Kopie + Übersichten |
| Pixel | höchstens 4·10⁹ Pixel je Band | Speicher von GDAL beim Bau der Übersichten [A] |
| Bänder | höchstens 16; mehr → Notiz `too_many_bands` | Anzeige nutzt 1 oder 3 |
| Zeit je Job | 30 min, dann `time_limit` (wie A4) | |
| Arbeitsspeicher | `GDAL_CACHEMAX` 512 MB im Kind; Abbruch durch die Grenze des Containers → `memory_limit` (wie A4 F2) | |
| ZIP | genau ein Raster (GeoTIFF, TIFF, ASCII-Grid), höchstens 2 GB entpackt, keine Pfade nach außen, höchstens 1 000 Einträge (Regeln von A4) | F11 (Otto, 03.12.2026); §4.6 |

### 4.3 Rechenzeit, Größe [M]

Gemessen am 03.12.2026 in der Sitzung mit `rasterio` 1.5.2 / GDAL 3.12.2 (dem GDAL, das die Kopie schreiben soll), 4
Kerne, synthetische Daten (Sinusmuster mit Rauschen), Quelle GeoTIFF in Streifen, unkomprimiert; Ziel COG, DEFLATE,
`BLOCKSIZE=512`, Übersichten `AVERAGE`, `NUM_THREADS=ALL_CPUS`:

| Quelle | Größe | COG | Verhältnis | Zeit | je GB |
|---|---|---|---|---|---|
| 8 000² × 1 Band `float32` | 256 MB | 230 MB | 0,90 | 2,6 s | ≈ 10 s |
| 8 000² × 3 Bänder `uint8` | 192 MB | 155 MB | 0,81 | 1,8 s | ≈ 9 s |

- Echte Höhen- und Bilddaten komprimieren meist besser als Rauschen, komprimierte Quellen (JPEG2000, LZW-TIFF) ergeben
  dagegen eine **größere** Kopie [A]. `adr/0039` §9 schätzte 1–3 min je GB; gemessen ist das Wandeln deutlich schneller.
  Ein Kern statt vier: etwa das Drei- bis Vierfache [A].
- Der Engpass ist der **Download**: 2 GB bei 20–50 MB/s sind 40–100 s, bei einem langsamen Amt mehr [A].

**Echte Dateien, Probelauf `a14-probe` (Ottos Rechner, 05.12.2026) [M]:** 6 Dateien von 4 Hosts, alle `passed`. Der
Probelauf kopiert jede Datei bis 2 GB, um zu messen; die drei Dateien von ge.ch hätte der Schritt **direkt** gelesen
(Probe `direct cog`), sie wären keine Kopie. Zeit mit Download, im Container des Workers.

| Host | Format (Probe) | Quelle | Kopie | Kopie/Quelle | Zeit | s je MB | Spitze Speicher |
|---|---|---|---|---|---|---|---|
| ge.ch | `cog` (direkt) | 9,7 MB | 6,4 MB | 0,66 | 6,7 s | 0,69 | 233 MB |
| ge.ch | `cog` (direkt) | 12,0 MB | 7,4 MB | 0,62 | 6,1 s | 0,51 | 234 MB |
| ge.ch | `cog` (direkt) | 70,4 MB | 129,7 MB | 1,84 | 32,5 s | 0,46 | 773 MB |
| data.geobasis-bb.de | `tiff_unread` | 202,6 MB | 274,6 MB | 1,36 | 53,7 s | 0,27 | 707 MB |
| geoportal.freiburg.de | `geotiff` | 221,3 MB | 206,8 MB | 0,93 | 34,7 s | 0,16 | 603 MB |
| www.geodaten-mv.de | `tiff_unread` (Größe unbekannt) | 2,0 MB | 3,9 MB | 1,95 | 4,8 s | 2,4 | 276 MB |
| **Summe** | | **518,0 MB** | **628,8 MB** | **1,21** | **138,5 s** | **0,27** | höchstens **773 MB** |

- **Kompression:** Die Kopie ist DEFLATE mit Prädiktor (2 bei Ganzzahl, 3 bei Gleitkomma), Kacheln 512, mit
  Übersichten (§4.1, `processing/raster_convert.py`). Die Kompression der **Quellen** hat der Probelauf **nicht
  gelesen**: Er gibt sie nicht aus, und die Probe hält sie nicht fest. Erklärung [A], nicht gemessen: Eine Kopie wird
  größer, wenn die Quelle verlustbehaftet (JPEG) oder stärker (ZSTD, LERC) komprimiert ist, und bei einer Quelle ohne
  Übersichten um bis zu rund ein Drittel. Bei sehr kleinen Dateien (2 MB) wiegen Kopf und Übersichten mehr.
- **Verhältnis:** im Mittel 1,21 (Summe Kopie/Summe Quelle), einzeln 0,62–1,95. Nur die drei Dateien, die auch der
  Schritt kopieren würde: 485,3 MB aus 425,9 MB, **1,14**.
- **Folge für den Deckel:** `EARTHX_DISPLAY_STORE_CAP_GB` ist lokal 10 GB, für Vektor- und Raster-Kopien zusammen.
  Bei 1,21 passen rund **8,3 GB Quellen** darunter (bei 1,14 rund 8,8 GB), im ungünstigsten gemessenen Fall (1,95) rund
  5,1 GB; abzüglich der Vektor-Kopien. In `compose.prod.yaml` (300 GB) entsprechend rund 250 GB Quellen. Sechs Dateien
  von vier Hosts sind wenig; die Zahl ersetzt keine Zählung im ersten Lauf (F7, A14b).
- **Zeit:** 0,27 s je MB über alles, einschließlich Download auf Ottos Leitung; kleine Dateien haben einen festen
  Anteil von rund 5 s (0,5–2,4 s je MB). Linear hochgerechnet braucht eine Datei von 2 GB rund 9 min [A], unter den
  30 min je Auftrag (§4.2).
- **Speicher:** Spitze 773 MB im Kind (ge.ch, 70 MB Quelle, 130 MB Kopie), 603–707 MB bei 200 MB Quellen. Die Spitze
  folgt nicht der Größe der Quelle; `GDAL_CACHEMAX` 512 MB ist ihr größter Teil [A]. Weit unter der Grenze des
  Containers (6 GB).

### 4.4 Lebenszyklus

- Ablage `display/{dataset_id}/{fassung}/data.tif` und `look.json` (Werte des Standard-Looks, §7.1); `artifact` im
  Block wie bei Vektoren (Migration 042).
- **Frist:** 30 Tage ab `checked-at`, Verlängerung durch eine Kopie auf sich selbst, wenn der Lauf dieselbe Fassung bei
  der Quelle bestätigt (`HEAD`, wie A4); sonst läuft sie ab. Netz darunter: Bucket-Regel `display-31d` [P,
  `objectstore/display.py`].
- **Neue Fassung:** neue Kopie unter neuem Präfix; der Block wechselt erst nach bestandener Prüfung; die alte läuft ab.
- **Direkte Blöcke** haben keine Dateien; nur ihre Fassung wird je Lauf mit `HEAD` bestätigt.

### 4.5 Kosten [M, Ottos Lauf 03.12.2026; Rest A, Preise S]

**Größen aus `groessen.csv`.** Gezählt sind Dateien (Ressourcen), nicht Einträge, über alle vier Zustände. Die Größe ist
die Angabe der Quelle in ihrer Rohantwort, keine Messung; MB = 10⁶ Byte.

| TIFF-Profil, Größe laut Quelle | Dateien | zusammen | davon K1–K4 (anzeigbar) |
|---|---|---|---|
| unter 10 MB | 1 041 | 2,4 GB | 1 037 Dateien, 2,4 GB (Mittel 2,3 MB) |
| 10–100 MB | 31 | 1,0 GB | 31, 1,0 GB |
| 100 MB–1 GB | 41 | 18,3 GB | 41, 18,3 GB |
| 1–2 GB | 10 | 13,6 GB | 8, 10,8 GB |
| 2–10 GB | 22 | 66,2 GB | 22, 66,2 GB → `too_large` (F3) |
| über 10 GB | 1 | 21,8 GB | 1 → `too_large` (F3) |
| unbekannt | 1 247 | — | 1 165 |
| **zusammen** | **2 393** | **123,2 GB bekannt** | **bis 2 GB: 1 117 Dateien, 32,4 GB** |

- Die bekannten Größen sind stark schief: 93 % der Dateien liegen unter 10 MB, aber 49 Dateien von 100 MB bis 2 GB
  tragen 29 GB der 32 GB. Mittel 29 MB, typische Datei 2–3 MB.
- Nur K1/K2: 1 067 Dateien bis 2 GB mit 22,6 GB; die K3/K4-Dateien sind groß (40 GB über 2 GB).
- 1 247 Dateien (52 %) ohne Angabe; 1 100 davon K2. Ob sie wie die bekannten verteilt sind, weiß erst die Probe.
- **NetCDF:** 73 946 von 73 964 Dateien ohne Angabe (die BSH-Reihen, §3.5). Bekannt: 11 Dateien bis 2 GB (0,4 GB)
  und 7 von 2–10 GB (30,8 GB, `too_large`). A14c kopiert ohnehin nur einen Schritt (0,2–1 MB, `adr/0029` §4).

| Posten | TIFF-Profil | NetCDF (A14c, rund 90 Einträge) |
|---|---|---|
| Speicher | Kopie 0,8–1,3 × Quelle; **bekannter Bestand bis 2 GB: 26–42 GB**; mit den unbekannten, wenn sie gleich verteilt sind, etwa das Doppelte | ein Schritt je Eintrag, 0,2–1 MB → unter 0,1 GB |
| erster Download | eine volle Datei je Kopie: 32 GB bekannt; direkte Blöcke: 16 KB | je Eintrag 8–9 Range-Anfragen und rund 1 MB, ohne Range die ganze Datei |
| laufend | 1 `HEAD` je 30 Tage, neue Kopie nur bei neuer Fassung | wie links; neue Schritte ändern die Fassung bei laufenden Reihen (F7) |
| Rechnen | ≈ 10 s/GB mit 4 Kernen → 32 GB in rund 5–6 min | vernachlässigbar |
| Egress der Plattform | wie heutige Raster-Kacheln, 20–80 KB je Kachel | wie links |
| Läufe | `per_run` 50; die 525 Kandidaten in `published` (§2.5) in gut zehn Läufen | `per_run` 200 → ein Lauf |

**Reicht der lokale Deckel von 10 GB für einen Lauf?** Ein Lauf legt höchstens 50 Raster-Aufträge an (`per_run`).

| Fall | Quelle | Kopie (× 0,8–1,3) | passt in 10 GB? |
|---|---|---|---|
| typisch: 50 Dateien wie der bekannte Bestand (Mittel 29 MB) | 1,5 GB | 1,2–1,9 GB | ja, etwa fünf solche Läufe, bevor Kopien ablaufen |
| nur kleine (unter 10 MB, Mittel 2,3 MB) | 0,1 GB | 0,1–0,15 GB | ja |
| der Lauf trifft alle 8 anzeigbaren Dateien von 1–2 GB | 10,8 GB | 8,6–14 GB | **nein**, schon diese 8 allein |
| ungünstigster Fall: 50 × 2 GB | 100 GB | 80–130 GB | nein |

- **Ergebnis:** Für einen gewöhnlichen Lauf reicht der Deckel, mit viel Abstand. Er reicht nicht, wenn ein Lauf an die
  großen Dateien gerät: die 49 Dateien von 100 MB bis 2 GB (29 GB) passen lokal nie alle, die 8 von 1–2 GB allein
  schon nicht. Den ganzen bekannten Bestand (26–42 GB als Kopie) zeigt die lokale Instanz nie auf einmal, der Server
  (300 GB, zusammen mit den Vektoren) schon.
- **Der Lauf scheitert daran nicht:** Der Deckel wird je Auftrag geprüft (Stand plus Quellgröße des neuen Auftrags).
  Ein großer wartet mit `store_full`, kleinere dahinter laufen weiter, solange Platz ist; der Bericht nennt Stand und
  Deckel. Ohne bekannte Größe zählt die Größe aus `HEAD` der Probe; fehlt auch die, bricht der Download beim Deckel ab
  wie bei der Grenze F3.
- **Reihenfolge (F13, Otto 03.12.2026): kleine Dateien zuerst.** Der Schritt legt die Raster-Aufträge eines Laufs nach
  der Größe aus `HEAD` der Probe an, aufsteigend; Aufträge ohne Größe kommen zuletzt. Der Worker nimmt sie in dieser
  Reihenfolge; wartende Aufträge früherer Läufe (`store_full`) ordnen sich nach derselben Regel ein. Gilt auf beiden
  Instanzen gleich, keine neue Einstellung. Lokal bekommen damit viele kleine Kopien Platz, bevor eine große den
  Deckel füllt; auf dem Server ändert sich nur die Reihenfolge.

- Zusammen mit den Vektoren (bis 300 GB, `adr/0039` §9) bleibt alles unter 1 TB; das ist bei Hetzner im Grundpreis
  [S]. Lokal (Garage) kostet es nichts. Den Preis über 1 TB fragt Otto vor A4/A6 bei Hetzner (`adr/0042` O-K3).
- **Deckel für den Speicher (F12, O1, Otto 03.12.2026):** ein einziger Wert für alles unter `display/`, Vektor- und
  Raster-Kopien zusammen: `EARTHX_DISPLAY_STORE_CAP_GB`, in `docker-compose.yml` `10`, in `compose.prod.yaml` `300`.
  Den Wert und die Prüfung baut die Vektor-Session für A4 (§13a); A14 legt keinen eigenen Wert an. Er ist eine
  Einstellung der Instanz, keine Regel in `display_rules.yaml` (die gilt über Git für alle Instanzen gleich).
- **Was A14 dazu beiträgt:** Raster-Kopien zählen mit. A14a nutzt dieselbe Prüfung wie A4 und sorgt dafür, dass die
  Kopien aus `earthx_display_convert` (Zustand `done`, Frist nicht abgelaufen) in den Stand eingehen, zusammen mit der
  Quellgröße des neuen Auftrags. Geprüft wird wie bei A4, bevor ein Auftrag entsteht und im Thread des Workers vor dem
  Upload (nicht im Kern, B9). Ist der Deckel erreicht, wartet ein neuer Raster-Auftrag mit derselben Notiz wie ein
  Vektor-Import (Vorschlag `store_full`; maßgeblich ist der Name aus der Vektor-Session); der Lauf-Bericht nennt Stand
  und Deckel. NetCDF-Schritte zählen mit; direkte Blöcke belegen keinen Platz.
- Lokal heißt das: 10 GB für Vektoren und Raster zusammen. Bei 200 MB im Mittel und ohne Vektoren passen rund 60
  Raster-Kopien, also gut ein Lauf mit `per_run` 50; mit Vektoren entsprechend weniger. Die übrigen warten, bis Kopien
  ablaufen oder Otto den Wert ändert. Für die Abnahme lokal reicht das.
- Last an den Quellen: Abstand 1 s je Host beim Download (A4), `max_per_host` wie A3; ein Landesamt mit 200 DGM-Kacheln
  zu je 500 MB lädt rund 100 GB, verteilt auf Läufe. Deshalb F5 = 1 vorerst.

### 4.6 Raster in ZIP (F11, A14g)

Otto, 03.12.2026: Eine ZIP mit genau einem Raster (GeoTIFF, TIFF, ASCII-Grid) geht in denselben Kopierweg wie eine
Datei ohne Kacheln: entpacken, dann COG. Grenze 2 GB entpackt. Mehrere Raster in einer ZIP bleiben gelistet und werden
gezählt. Bestand: 318 Zeilen, 293 `published` (§2.5).

- **Probe:** Die ersten Bytes `PK\x03\x04` machen den Entwurf `convert` mit `zip: true`. Kann der Server Range, liest
  die Probe zusätzlich das Ende der Datei (höchstens 64 KB: Verzeichnis am Ende) und entscheidet schon dort über
  `zip_none`, `zip_many` und `too_large` (Summe der entpackten Größen der Raster-Einträge laut Verzeichnis). Ist das
  Verzeichnis größer oder fehlt Range, entscheidet der Job [A].
- **Job:** Download bis 2 GB, dann die Prüfungen von A4 für ZIP (keine Pfade nach außen, höchstens 1 000 Einträge);
  Raster sind `.tif`, `.tiff`, `.asc`. Erlaubte Beidateien im selben Ordner: `.tfw`, `.prj`, `.aux.xml`, `.ovr`; sie
  liefern Lage und CRS, wo die Datei selbst keine hat. Andere Dateien (PDF, Text) stören nicht. Entpackt wird nur das
  Raster und seine Beidateien; das Entpacken bricht ab, sobald 2 GB überschritten sind, auch wenn das Verzeichnis
  weniger angab (`too_large`). Danach wie eine Datei ohne Kacheln (§4.1).
- **Notizen:** `zip_none` (kein Raster), `zip_many` (mehr als eines; bleibt gelistet, gezählt im Lauf-Bericht),
  `too_large`; ASCII-Grid ohne `.prj` → `crs_unknown` (Regel 11).
- **Platz:** ZIP 2 GB + Raster 2 GB + COG und Übersichten passen in `DISK_BYTES` 8 GB (`jobs/display_import.py`).

---

## 5. Prüfung beim Harvest (analog A2/A3/A4)

### 5.1 Profile

| Profil | erkennt | Kosten | je Lauf | Probe |
|---|---|---|---|---|
| `raster-file` (besteht) | wie heute | 2 | 50 | A14a |
| `raster-cube` (neu) | `NETCDF`, `NC`, `NETCDF4`, `HDF5`, `H5`, `ZARR`, `GRIB`, `GRIB2`; `application/x-netcdf`, `application/netcdf`, `application/x-hdf5`; `.nc`, `.nc4`, `.h5`, `.hdf5`, `.zarr`, `.grib`, `.grb2`; `sniffed: [netcdf, hdf5]` (Zarr nicht bis A14f, A14a F5) | 2 | 200 | A14c (NetCDF/HDF5); Zarr, GRIB nur gezählt |

`raster-cube` kommt in A14a PR 1 ohne Probe (nur zählen, Stopp 16), damit die Laufdateien NetCDF ab dem nächsten Lauf
zeigen. `probe_from` erlaubt das Muster `A[0-9]{1,2}`; A14 passt [P].

### 5.2 Probe (`discovery`)

1. `HEAD` (wie `probe_vector_file`): `200` sonst `http_<status>`; Größe über der Grenze → `too_large`. Fassung = Hash
   aus Adresse, `ETag`, `Last-Modified`, Länge. **Nachtrag A14a (F4, Otto 05.12.2026):** Über der Grenze wird eine
   Adresse auf `.tif`/`.tiff` noch mit 16 KB gelesen; `direct` mit mindestens einer internen Übersicht nach Schritt 4
   bleibt erlaubt, alles andere ist `too_large`.
2. **Scheinlinks (Otto, 03.12.2026; §2.5: rund 150 TIFF auf HTML/PHP/ASHX/PDF, 960 NetCDF auf XML):** Der
   `Content-Type` der `HEAD`-Antwort entscheidet vor jedem `GET`; Endung und Format der Quelle zählen dafür nicht.
   `text/html`, `application/xhtml+xml` → Notiz `landing_page`; `application/pdf`, `application/xml`, `text/xml`,
   `text/csv`, `application/json` → Notiz `not_raster` mit dem erkannten Typ als `detail` (`pdf`, `xml`, `csv`,
   `json`). Nichts wird geladen. Endungen `.php`, `.ashx` oder keine Endung sind kein Grund für eine Notiz: Ein Skript
   kann eine TIFF liefern.
3. `GET` mit `Range: bytes=0-16383` nur bei Raster-, ZIP- oder neutralem Typ (`image/tiff`, `image/jp2`,
   `application/zip`, `application/x-netcdf`, `application/octet-stream`, `text/plain`, fehlend). Die ersten Bytes
   entscheiden: TIFF/BigTIFF, JPEG2000-Signatur, `ncols` (ASCII-Grid), ZIP `PK\x03\x04`, NetCDF `CDF\x01`/`CDF\x02`,
   HDF5 `\x89HDF`. Beginnt der Körper mit `<` → `landing_page` bzw. `not_raster` (`xml`); `-----BEGIN PGP` →
   `not_raster` (`signature`, die 2 `.asc` mit `PGPKEYS`); sonst passt die Signatur nicht → `not_raster`. Antwortet
   der Server `200` mit ganzem Körper, bricht das Lesen nach 16 KB ab.
4. TIFF: `sniff`; ohne GeoKeys → `no_georef`; EPSG unbekannt → `crs_unknown`. COG oder gekachelt mit Übersichten und
   `206` → Entwurf `direct`, sonst `convert`. JPEG2000, ASCII-Grid, IMG → `convert`.
5. ZIP: bis A14g Notiz `raster_zip` (gezählt); ab A14g nach §4.6.
6. NetCDF/HDF5 (A14c): Kopf bzw. `h5py` nach §3.3, Entwurf mit Variable und Schritt oder Notiz `variable_ambiguous`,
   `grid_curvilinear`, `extra_dimension`, `crs_unknown`, `no_time_axis` (kein Hinweis, nur gezählt).
7. Eintrag mit mehreren Raster-Ressourcen: nach F5 Notiz `many_files`, gezählt (dazu die BSH-Zeitreihen, §3.5).

Alle Notizen stehen mit Zahl im Lauf-Bericht (`anzeige.md`) je Profil; `landing_page` und `not_raster` je Host, damit
eine Quelle mit vielen Scheinlinks auffällt. Tests mit nachgestellten Antworten: HTML, PDF, XML und PGP hinter `.tif`,
TIFF hinter `.php`, ASCII-Grid als `text/plain`, falscher `Content-Type` mit richtiger Signatur.

Der Entwurf ist noch kein Block: Wie bei Vektoren schreibt der Schritt einen Auftrag (§5.3); der Block entsteht erst,
wenn der Job ihn bestanden hat.

### 5.3 Auftrag, Job und Tabellen

- **`earthx_display_convert`** (neu, additiv, nächste freie Nummer; heute 049, weil A13a 048 belegt): eine Zeile je
  Eintrag wie Migration 044, mit `mode` (`direct`, `convert`), `variable`, `time_index`, Status `queued`, `running`,
  `done`, `failed`, `expired`, Lease, `reason`, `detail`, Messwerte (`source_bytes`, `seconds`, `peak_mb`), Ausdehnung,
  Zoomstufen, Ergebnis der Prüfung und `deep_outcome`. Eine eigene Tabelle, weil 044 bei `done` Vektor-Felder verlangt
  und eine Migration nichts Früheres ändern darf (A1 F3).
- **`earthx_display_raster`** (neu, additiv): je Block die Werte der Anzeige: `mode`, `format` (für die Marke, §8),
  Bänder, Datentyp, nodata,
  `scale`/`offset`, Einheit, Look (`rescale`, `colormap`, `rgb`), Variable, Zeitschritt und Zahl der Schritte,
  `has_colormap`. Fremdschlüssel auf `earthx_listed_display`.
- **Hülle (`jobs`):** ein zweiter Thread neben dem Vektor-Import, gleiches Muster: Lease, Abstand je Host (1 s),
  `DISK_BYTES`, Kind-Prozess, Upload von `data.tif` und `look.json`, Rücklesen mit Hash (A4 F3). Für `direct` lädt
  der Job nichts herunter und schreibt nichts in den Speicher.
- **Kern (`processing/raster_convert.py`):** liest die Quelle über `gateway` (Download in den Arbeitsordner bzw.
  `CogReader` für `direct`), schreibt die COG mit dem GDAL des Wheels, rechnet den Look (§7.1) und prüft (§5.4). Kennt
  weder Datenbank noch Speicher (B9).
- **Schritt im Lauf:** nimmt bestandene Aufträge wie `take_passed` der Vektoren und macht daraus Blöcke in
  `display_review`; danach Stapel und Freigabe ohne Änderung.

### 5.4 Prüfung eines Raster-Blocks

Die Prüfung läuft im Kern direkt nach Kopie bzw. Lesen, an **Werten** statt an einem PNG (F4). Grundlage ist die
Raster-Spalte der Tabelle in `adr/0039` §8.4.

| Prüfung | Regel |
|---|---|
| Kachel abrufen | 3 Kacheln im Zoom, bei dem die Ausdehnung 2–4 Kacheln breit ist (Mitte, Südwest, Nordost), aus Kopie bzw. Quelle mit `CogReader` |
| gültig | Datentyp wie Probe; CRS mit Transformation nach EPSG:4326 |
| nicht leer | mindestens 0,5 % gültige Pixel (nicht nodata, nicht maskiert) in mindestens einer Kachel (`min_cover_share`) |
| nicht konstant | Streuung > 0 über die gültigen Pixel; Ausnahme: Farbtabelle mit einer Klasse |
| richtige Lage | Ausdehnung der Datei schneidet die des Eintrags; bei `extent_basis` ohne Fußabdruck gegen die Region (`adr/0039` F11) |
| tiefer | 3 × 3 Kacheln in zwei weiteren Zoomstufen unter Kacheln mit Inhalt (A3b F15), **für jeden Block**, weil es keine Last an der Quelle kostet (Kopie) bzw. 18 Range-Anfragen (direkt) |
| Legende | aus dem Look; ohne Einheit nur Zahlen |

- Ergebnis-Codes wie A3: `empty`, `monochrome`, `outside`, `undecodable`, `crs_unknown`; zurückgestellt bei
  `unreachable`, `http_5xx`, `robots`.
- **Stichprobe:** wie A4 übernimmt sie das tiefe Urteil des Jobs (A4 §6). `sample_max_failed` und der Schutz je Host
  und Profil (`guard_*`) gelten unverändert.
- **Freigabe:** `display_rules.yaml` ohne neue Regel; Freigabedatei `approvals/display/<Tag>-<n>.yaml` im Lauf-PR.
- **Nachprüfung:** je `recheck_days` (30) ein `HEAD`; gleiche Fassung verlängert, neue Fassung erzeugt einen neuen
  Auftrag; ohne Antwort zählt es wie bei Kartenbildern.
- **Laufdateien:** `anzeige.md` bekommt je Profil Modus (`direct`, `convert`), Notizen, Größenklassen, Sekunden und
  MB je Job, neue Hosts. Sekunden und MB je Job kommen mit A14b (F7, §10).

---

## 6. Lizenz: Anzeige gegen Processing

### 6.1 Je Klasse [P, `catalog/display.py`; A, kein Rechtsrat]

| Klasse | Anzeige (Kachel, Look, „Apply“) | Zuschnitt im Bild (Maske der AOI) | Zuschnitt und Export als Datei | Processing (A14e) |
|---|---|---|---|---|
| K1 | ja | ja | ja (F8) | ja, nach A14e |
| K2 | ja, Vermerk; mit Look „modified“ | ja | ja (F8) | ja, nach A14e |
| K3 | ja, Vermerk | ja | **nein** (F7 von `adr/0039`) | nein |
| K4 | ja, bis `paid_offer: true` | ja | nein | nein |
| K5 | **nein**: `display_unmodified` erlaubt nur Kartenbilder; eine Kopie und eine Streckung wären Bearbeitung | — | — | — |
| K6, K7 | nein | — | — | — |

- **Vermerk:** Die Kachel trägt den Vermerk der Lizenz (`attribution_unmodified`) nur, wenn sie die Werte unverändert
  zeigt; jede Streckung oder Farbtafel ist eine Darstellung, also der Vermerk für geänderte Daten (`adr/0039` §6.2). Da
  ein Raster ohne Streckung meist nicht sichtbar ist, trägt die Raster-Ebene praktisch immer „modified“ [A].
- **Kopf:** `X-EarthX-Source: copy` bzw. `source` (direkt).

### 6.2 Was Processing auf einem gelisteten Raster heißt

Otto hat am 29.11.2026 die Richtung gesetzt (`adr/0039` §14): K1/K2, bekannte Einheit, Statistik in der AOI,
Zuschnitt, Export, Band-Rechnung, keine datensatzspezifischen Schritte. Heute fehlt dafür [P, `adr/0019` §1, §3.4]:

1. **Rezept:** Eine Eingabe ist ein Datensatz der Registry mit Items und Assets. Ein gelisteter Raster bräuchte eine
   eigene Art Eingabe, etwa `{"listed": "<dataset_id>", "version": "<fassung>"}`. `api` löst sie aus dem Block in
   Postgres auf, nie aus der Anfrage.
2. **Lesen im Kern:** `direct` liest der Kern über `gateway` (wie heute). Eine Kopie liegt im Objektspeicher, den der
   Kern nicht lesen darf (B9): die Hülle legt sie in den Arbeitsordner, wie der Vektor-Import `job.json` [A].
3. **Runner:** prüft Datensatz und Host gegen die Registry seines Images und bricht sonst mit Exit-Code 3 ab. Für
   gelistete Raster müsste das Rezept die geprüfte Adresse und die Fassung tragen, und der Runner läse die Quelle
   selbst (ohne Kopie). Ob das gewollt ist, gehört ins ADR.
4. **Provenienz:** `recipe.json` mit Eintrag, Fassung (Hash), Variable und Schritt; `attribution.txt` mit Vermerk
   „modified“, Herausgeber, Lizenz und Link „Source“ (Seite, nie die Datei, Regel vom 17.11.2026); `citation.bib` aus
   den Metadaten des Eintrags.
5. **Download des Ergebnisses:** wie heute als ZIP mit `result.tif`, `mask.tif`, QGIS-Stil (M5-64), 7 Tage.
6. **Bekannte Einheit:** NetCDF meist ja (`units`), TIFF selten (`UNITTYPE`). Ohne Einheit keine Statistik und keine
   Band-Rechnung (Ottos Vorgabe); ob Zuschnitt und Export der unveränderten Werte auch ohne Einheit gehen, fragt F8.

Das ist eine Architekturentscheidung (neue Eingabeart, Runner, B9) und kommt als **ADR-Entwurf A14e** (Stufe C), bevor
Code entsteht. Zuschnitt und Export allein (ohne Rezept) baut A14b über den `tiler` wie den AOI-Zuschnitt voller
Einträge (`ENTSCHEIDUNGEN` §2), wenn F8 = 1.

---

## 7. Anzeige

### 7.1 Standard-Look aus der Datei

Der Job rechnet den Look einmal aus der gröbsten Übersicht der Kopie bzw. Quelle und legt ihn in `look.json` und
`earthx_display_raster` ab (wie `adr/0041`: eine Kachel ohne Angaben zeigt den Standard-Look).

| Datei | Look |
|---|---|
| Farbtabelle (Palette-TIFF) | die Tabelle der Datei, Resampling `nearest` |
| 3 oder 4 Bänder `uint8` (Foto, Orthobild) | RGB(A) ohne Streckung |
| 1 Band Ganzzahl mit höchstens 64 Werten, ohne Tabelle | Klassen mit fester Palette des Leitfadens [A] |
| 1 Band sonst | Graustufen, 2.–98. Perzentil der gültigen Werte (`adr/0039` §6.2) |
| mehrere Bänder sonst | Band 1 grau wie oben; die übrigen wählbar |

- **Werte und Einheit:** Gestreckt wird in physikalischen Werten (`scale`/`offset` angewandt), wie `adr/0041` Punkt 2.
  Die Legende zeigt Bereich und Einheit, ohne Einheit nur den Bereich. Kein Hinweistext.
- **nodata:** aus der Datei (`GDAL_NODATA`, `_FillValue`, `missing_value`, interne Maske); fehlt alles, gibt es kein
  nodata und die Ränder bleiben sichtbar. Ein geratenes nodata (z. B. 0) gibt es nicht [A].
- **„Apply“:** Streckung, Farbtafel, Band wie bei vollen Einträgen; geänderte Werte gelten nur im Browser
  (Arbeitszustand), nie im Block.

### 7.2 Zeitachsen bei NetCDF und Zarr

- Gezeigt wird ein Schritt (F7, Empfehlung: der letzte). Im Layer steht sein Datum wie bei anderen Einzelbildern.
- Die Zahl der Schritte und die Spanne stehen im Block; die Suche filtert weiter nach dem Zeitraum des Eintrags
  (Metadaten der Quelle), nicht nach den Schritten.
- Eine Zeitleiste über alle Schritte ist eine Folgeaufgabe (N-b oder N-c in §3.3); sie hängt an der Zahl der Schritte
  aus den ersten Läufen.

### 7.3 Kachel und Karte (A14b)

- Route `GET /listed/{dataset_id}/raster/{z}/{x}/{y}.png` im `tiler` (`api`), dazu `…/tilejson.json`. Antwort `404`
  ohne sichtbaren Block, `410` bei Grabstein, wie die Route der Kartenbilder.
- `access` löst den Block auf (Kopie über den Leseschlüssel des `tiler` für `display/`, sonst `CogReader` mit der
  Allowlist aus §3.2) und rendert mit rio-tiler; keine neue Importregel. Den Leseschlüssel des `tiler` für `display/`
  prüft A14b PR 1 (`adr/0015`).
- Frontend: Ebene „Raster“ wie die Ebene voller Einträge mit Darstellungssteuerung und „Apply“, Legende aus dem Look,
  Marke mit dem Format (F9, §8). Kein Klick auf Werte in A14 (`adr/0039` §3 nennt Klick nur für Vektoren); ein Wert am Punkt
  wäre eine Folgeaufgabe.

---

## 8. Suche und Data catalogue

Wie bei WMS (A12e, Entscheidungen vom 02./03.12.2026), mit eigenem Namen:

| Stelle | WMS heute | Raster (Vorschlag) |
|---|---|---|
| Filter der Collection Search | `display: ["wms"]` | `display: ["raster"]` (in A12 §2.2 als spätere Art vorgesehen) |
| Kachel in „Search and area“ | „WMS“, einzelne WMS nach den Datensätzen | „Raster“ (F9), einzelne nach den WMS, vor „Add dataset“ |
| Abschnitt in „Search results“ | „WMS by fit“ / „by title“ | „Raster by fit“ / „by title“ |
| Gruppe im Data catalogue | „WMS“ mit Beschreibung rechts | „Raster“ mit kurzer englischer Beschreibung; zusätzlich in der Gruppe des Themas (A12e F4) |
| je Eintrag | „Add“, „Show on map“, „Source“; Marke „No legend“ | „Add“, „Show on map“, „Source“; Marke mit dem Format (F9); „No legend“ entfällt (Legende aus dem Look) |
| Grenze „Add“ | 1 000 WMS | eigene Grenze, 1 000 Raster (F10): „At most 1,000 raster files in Search and area“ |
| Zuschnitt auf die AOI | Maske im Bild (`cropToAoi`), K5 nur Umriss | Maske im Bild für K1–K4; Datei („Download“ des AOI-Zuschnitts) nur K1/K2 (F8) |
| `search_extent` | Hülle des Fußabdrucks, mit Region beschnitten | gleich; dazu die Ausdehnung der Datei aus der Probe, wenn der Eintrag keinen Fußabdruck hat |

„Addable only“ (A12e F5) zeigt die Gruppe „Raster“ wie „WMS“. Alle Texte englisch, Leitfaden §2 zuerst (A14d).

**Marke mit dem Format (F9, Otto 03.12.2026):** Wie „WMS“ bei Kartenbildern und „Vector“ bei Vektoren trägt jede Zeile
eine Marke (`Badge`), hier mit dem Format: „GeoTIFF“ (auch COG), „JPEG2000“, „ASCII Grid“, „ERDAS IMG“, „NetCDF“,
„HDF5“. Sie steht an der Zeile, an der Kachel eines einzelnen Rasters und an der Ebene. Das Format kommt aus der Probe
bzw. dem Job (`format` in `earthx_display_raster`), nie aus dem Format-Feld der Quelle (dort stehen `BIN`, `OCTET`,
`UNKNOWN`, §2.5); ein Raster aus einer ZIP trägt das Format des Rasters. Auslegung: keine zweite Marke „Raster“; die
Kategorie heißt „Raster“, die Marke nennt das Format. Die Wörter kommen vorher in Leitfaden §2.

---

## 9. Regeln und Dokumente, die sich ändern (mit dem Bau)

- `backend/catalog/profiles/display/raster-file.yaml` (`probe_from`), neu `raster-cube.yaml`.
- Migrationen `earthx_display_convert`, `earthx_display_raster` mit Rückweg unter `migrations/down/`.
- `display_rules.yaml`: `max_raster_bytes` (2 GB); sonst keine neue Regel.
- Kein neuer Wert in `docker-compose.yml` oder `compose.prod.yaml`: `EARTHX_DISPLAY_STORE_CAP_GB` kommt mit der
  Vektor-Session (F12, O1). A14a ergänzt nur die Dienste, die Raster-Aufträge anlegen oder ausführen, falls ihnen der
  Wert dort noch fehlt, und die Zählung der Raster-Kopien; `docs/betrieb.md` nennt dann beide Arten von Kopien.
- `adr/0039`: Nachtrag zu §6.2 (Prüfung an Werten, NetCDF als Kopie eines Schritts, ZIP mit einem Raster als Kopie,
  Zarr ruht) und zu §10.2 (A6 → A14, F1).
- Plan A2 §5 (Profil-Tabelle), Plan A12 §2.2 (`raster`), Leitfaden §2 (Kategorie „Raster“, Marken mit dem Format,
  Grenze von „Add“), `docs/harvest/befunde.md` (Notizen `landing_page`, `not_raster`, `raster_zip`, `zip_many`,
  `many_files`). **Nachtrag A14a (F3, Otto 05.12.2026):** `docs/harvest/laeufe/README.md` gibt es nicht; die Notizen
  stehen in einem Abschnitt von `docs/harvest/befunde.md`, keine neue README. `adr/0039`, Plan A2 §5 und A12 §2.2 sind
  mit A14a PR 2 nachgetragen; Leitfaden §2 bleibt bei A14d, wie §8 sagt (die Wörter vor der Oberfläche).
- **Keine Importregel ändert sich**; keine neue Abhängigkeit (GDAL des Wheels hat `GTiff`, `COG`, `JP2OpenJPEG`,
  `AAIGrid`, `HFA`, `netCDF`, `HDF5`, `Zarr`, `GRIB` [M, `adr/0039`]).

---

## 10. Schnitt in Aufgaben

Höchstens zwei PRs je Aufgabe. Modell und Effort nach `projektplan.md` 3.2: Umsetzung nach Plan Sonnet, high; Teile mit
fremden Binärdateien oder Entscheidungen Opus; Review mit `reviewer` (Opus, high); ADR mit `architect` (Opus, xhigh).

| | Aufgabe | Inhalt | PRs | Stufe | Modell, Effort | hängt ab von |
|---|---|---|---|---|---|---|
| **A14a** | Probe und Kopie (TIFF-Familie) | **PR 1:** Treiberseiten GDAL COG/GTiff/`/vsizip/` am Text prüfen und Abweichungen hier nachtragen; Profil `raster-cube` (nur zählen); Probe `raster-file` (§5.2); Migrationen `earthx_display_convert`, `earthx_display_raster`; Auftrag im Schritt; Zählung in `anzeige.md`. **PR 2** (gestapelt): Thread und Kind im Worker, Kern `processing/raster_convert.py` (Download, COG, Look, Prüfung an Werten), Upload und Rücklesen, Frist, `take_passed`, Probelauf `a14-probe` (`--max-files 10`) | 2 | B | Opus, high für PR 1 (Probe liest fremde Bytes); Sonnet, high für PR 2; Review beider mit `reviewer` (Opus, high) | F1–F5 (F12, O1 beantwortet); `a14-bestand`; Deckel `EARTHX_DISPLAY_STORE_CAP_GB` der Vektor-Session in `main` |
| **A14b** | Kachel und Karte | **PR 1:** Route `…/raster/…` und TileJSON im `tiler`, Allowlist aus Blöcken, Leseschlüssel `display/`, Köpfe und Vermerk; bei F8 = 1 Zuschnitt und Download K1/K2. **PR 2:** Frontend-Ebene „Raster“ mit Look, „Apply“, Legende; Browser-Check mit nachgestellter Route (hell, dunkel, 1280×800, 360×740) | 2 | B | Sonnet, high | A14a PR 2; F8 |
| **A14g** | Raster in ZIP | ein PR, direkt nach A14b: Probe liest das Verzeichnis am Ende (§4.6), Kern entpackt mit den ZIP-Regeln von A4 und gibt das Raster an den Kopierweg; Notizen `zip_none`, `zip_many`, `too_large`; Fixtures: ZIP mit einem TIFF, mit TIFF und `.tfw`, mit ASCII-Grid und `.prj`, mit zwei Rastern, Bombe (Verzeichnis lügt), Pfad nach außen | 1 | B | Opus, high (fremde ZIP); Review `reviewer` (Opus, high) | A14a PR 2; F11 |
| **A14c** | NetCDF und HDF5 mit einer Datei | **PR 1:** Probe `raster-cube` für NetCDF-3 und NetCDF-4/HDF5 (§3.3), Notizen, Zählung von Variablen, Gittern, Schritten; Einträge mit mehreren Dateien `many_files`. **PR 2:** Kopie eines Schritts im Kern (`/vsicurl/` mit Range, sonst Download bis zur Grenze), CF-Look und Einheit | 2 | B | Opus, high (CF, Gitter, fremde Dateien); Review `reviewer` (Opus, high) | A14g; F6, F7 |
| **A14d** | Suche und Data catalogue | **PR 1:** Backend `display: ["raster"]`, `search_extent` aus der Probe, Zählung. **PR 2:** Frontend wie A12e (Kachel, Abschnitt, Gruppe, „Add“, Marke), Leitfaden §2 zuerst | 2 | B | Sonnet, high | A14b PR 2; F9, F10 |
| **A14e** | ADR „Processing auf gelisteten Rastern“ | Eingabeart im Rezept, Runner, Kern ohne Objektspeicher, Provenienz, Grenzen, Einheit (§6.2); danach Bau als eigene Aufgabe | ADR | C | Opus, xhigh (`architect`) | A14b; F8 |
| **A14f** | ruht | Zarr, GRIB, HDF4, Mosaik vieler Dateien; je nach Zahlen der ersten Läufe | — | — | — | F5 |
| **A14h** | später: NetCDF-Zeitreihen aus vielen Dateien | eigener Plan mit Bezug `adr/0029` (§3.5), Zeitleiste | — | — | — | A14c; Zahlen der ersten Läufe |

- **Reihenfolge (Otto, 03.12.2026):** A14a PR 1 → A14a PR 2 mit Ottos Probelauf → A14b → A14g → A14c; A14d nach
  A14b PR 2; A14e nach A14b. A14b (GeoTIFF) kommt vor A14c (NetCDF), obwohl NetCDF mehr Einträge hat: A14c erreicht nur
  rund 90 davon (§2.5).
- **Warum ZIP nicht in A14b:** A14b sind Route und Frontend, je rund 350 Zeilen. Das Entpacken gehört zu Probe und Kern
  des Kopierwegs und brächte A14b PR 1 auf rund 600 Zeilen mit einem dritten Thema. Daher A14g als eigene kleine
  Aufgabe direkt danach (Ottos zweite Möglichkeit).
- **Größe [A]:** A14a PR 1 rund 400 Zeilen, PR 2 rund 500 (Kern und Fixtures), A14b je rund 350, A14c je rund 350,
  A14g rund 350, A14d je rund 300. Abweichungen über dem Richtwert stehen im PR.
- **Gesamtabnahme des Blocks** (A1 F7): nennt heute A6; mit F1 = 1 tritt A14a+A14b an seine Stelle.
- **Vorgemerkt für A14b (Otto, 05.12.2026; aus A14a):**
  - **F7:** Sekunden und MB je Auftrag in `anzeige.md` (§5.4 „Laufdateien“) zählt der Schritt bei der ersten Übernahme
    (Fassung des Blocks ≠ Fassung des Auftrags); keine neue Spalte.
  - **F8:** Ein direkter Block, dessen Fassung sich geändert hat, ist bis zur Prüfung verborgen (§3.2); das gehört zur
    Route im `tiler`, A14b PR 1. Bis dahin liest GDAL schon die neue Datei.
- **Reihenfolge F13** gehört zu A14a PR 1 (Auftrag im Schritt) und PR 2 (Worker nimmt in dieser Reihenfolge); Test:
  Aufträge mit 3 Größen und einer ohne Größe, Deckel knapp, die kleinen laufen, der große wartet mit `store_full`.
- **Tests beim Bau:** synthetische Fixtures unter `tests/fixtures/display/raster/` (COG, gekacheltes TIFF ohne
  Übersichten, Streifen-TIFF, TIFF ohne GeoKeys, BigTIFF-Kopf, JPEG2000 klein, ASCII-Grid, NetCDF-3 und NetCDF-4 mit
  CF, krummliniges Gitter, Datei mit falscher Signatur, abgeschnittene Datei, Scheinlinks nach §5.2, ZIP nach §4.6); Probe gegen
  nachgestellte Antworten ohne Range (`200`) und mit `206`; Prüfung leer, konstant, falsche Lage; Route mit jedem
  Zustand, `paid_offer` und K5. Keine reale Quelle (`adr/0002`).


### 10a. Probelauf `a14-probe` (A14a PR 2)

Läuft auf Ottos Rechner im Container des Workers (Stufe `worker`, mit seiner Speichergrenze), in zwei Schritten im
selben Container (P1, Otto 05.12.2026):

1. **Probe wie im Schritt** (`earthx.discovery.raster_trial_probe`): Rasterdateien veröffentlichter gelisteter
   Einträge, Adressen mit Raster-Endung zuerst und je Host eine vor einer zweiten (höchstens 3 je Host). Jede bekommt
   die Probe von §5.2 (`HEAD` und 16 KB) über `gateway` mit robots.txt, einer Verbindung je Host und den Grenzen aus
   `hosts.yaml`, bis 10 Entwürfe kopiert werden dürfen (höchstens 2 GB oder ohne Größe) oder 120 Dateien geprobt
   sind. Seiten, Scheinlinks, ZIP und Würfel enden hier als Notiz, ohne Download.
2. **Kind** (`earthx.jobs.raster_trial`): jeder Entwurf durch das echte Kind eines Raster-Auftrags, als Kopie
   (`convert`, der teurere Weg), kleine zuerst (F13); danach höchstens 2 Dateien über 2 GB als direktes Lesen (F4),
   die keine Kopie verdrängen.

Die Entwürfe mit den Adressen liegen nur in `/tmp` des Containers und werden nach dem Lesen gelöscht (`jobs` darf
`discovery` nicht importieren). Gibt der Bestand in 120 Proben keine 5 kopierbaren Entwürfe her, sagt es die Ausgabe.

- **Schreibt nichts** in Postgres (die Verbindungen sind nur lesend, der Takt je Host bleibt im Prozess) und nichts in
  den Objektspeicher; die Dateien liegen in einem temporären Ordner, der nach jeder Datei gelöscht wird. Braucht keine
  Migration dieses Branches.
- **Ausgaben** nennen Host, Format, Weg, Code und Zahlen (Sekunden, Spitze des Speichers, MB der Quelle und der
  Kopie), keine Adresse, keine Kennung und keinen Hash: Die Zeilen der einzelnen Anfragen des `gateway` bleiben aus
  `raster.txt` heraus.
- **Was er zeigt:** in `raster-probe.json` die Notizen der Probe je Code und Host; in `raster.json` wie oft `passed`,
  `empty`, `monochrome`, `crs_unknown`, `format_unknown`, `too_large`, `memory_limit`, `time_limit` usw. vorkommen, und
  Zeit, Speicher und Verhältnis Kopie/Quelle je Datei für §4.3.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 523 -Name a14-probe
```

<!-- local-check:a14-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('raster.txt', 'raster.json', 'raster-probe.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Raster-Probelauf: erst die Probe wie im Schritt, dann hoechstens 10 Kopien und 2 direkte Lesungen durch das Kind; die Ausgabe folgt Zeile fuer Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'raster.txt'
$steps = 'python -m earthx.discovery.raster_trial_probe --want 10 --max-probes 120 --drafts /tmp/raster-drafts.json --json /run/raster-probe.json && python -m earthx.jobs.raster_trial --drafts /tmp/raster-drafts.json --max-files 12 --json /run/raster.json'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Raster-Probelauf endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'raster.txt fehlt oder ist leer' }
foreach ($name in @('raster-probe.json', 'raster.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

Erwartet: je Probe eine Zeile mit Host und Weg oder Notiz, dann je Datei eine Zeile mit Host, Format, Weg, Code und
Zahlen, am Ende die Zählung je Code und die Summen. Bitte `raster.txt`, `raster-probe.json` und `raster.json` anhängen.

**Ergebnis des ersten Laufs (Ottos Lauf zu #523, noch ohne Probe) [M]:** 10 Dateien von 10 Hosts, **0 bestanden**, 0 MB geladen und kopiert:
`format_unknown` 6 (5 × `head:html`, 1 × `head:binary` nach 26,7 MB), `too_large` 1, `robots` 1, `http_403` 1,
`crawl_delay` 1. Kein Fehler des Kerns sichtbar; §4.3 ist damit **nicht gemessen**. Der Probelauf wählt nach dem
Format-Feld der Quelle und umgeht die Probe (§5.2): Die Seiten hätte schon die Probe als `landing_page` erkannt, ohne
etwas zu laden. `head:binary` ist vermutlich ein ZIP (A14g), das der Kern nicht beim Namen nennt.

**Zweiter Lauf, mit Probe (Ottos Lauf, 05.12.2026) [M]:** 44 Dateien geprobt: `landing_page` 15, `robots` 5,
`crawl_delay` 4, `http_403` 4, `raster_zip` 4, `host_resting` 3, `not_raster` 2, `no_georef` 1, **Entwürfe 6** (3 ×
`direct cog` von ge.ch, 3 × `convert`). Alle 6 als Kopie durch das Kind: **6 × `passed`**. Mehr als 6 gibt der Bestand
in der Auswahl nicht her (alle 44 Adressen der Auswahl von 19 Hosts, je Host höchstens 3). Messwerte in §4.3.

### 10b. Stand A14b (19.12.2026)

**Schnitt (Auftrag Otto, 19.12.2026):** PR 1 Backend (Route, TileJSON, Regel „Kachel möglich“, F7, Prüfblock), PR 2
Frontend (Ebene „Raster“, Data catalogue, „Show on map“, „Source“, Download zur Seite des Anbieters). Kein Processing
auf gelisteten Rastern (Otto, 19.12.2026: Anzeige hat Vorrang). Zuschnitt und Download K1/K2 aus der Zeile A14b oben
entfallen damit; der Download führt wie bei Vektoren zur Seite des Anbieters.

**Nachtrag A27 (Otto, 20.12. und 23.12.2026):** Der Download zur Seite des Anbieters wird für Raster-Blöcke ersetzt:
„Whole file“ (direkter COG beim Herausgeber, Kopie über EarthX bei K1/K2) und Zuschnitt auf die AOI bei K1/K2. Backend in
[#611](https://github.com/oscipal/earthX/pull/611), Frontend in einem zweiten PR; siehe
`docs/plans/anzeige/a27-download-gelisteter-raster.md`.

**Umgesetzt in PR 1:**

- Route im `tiler`: `GET /rasters/{dataset_id}/{z}/{x}/{y}.png` und `GET /rasters/{dataset_id}/tilejson.json`
  (`api/listed_raster_route.py`); Antworten `404` ohne Block, der gezeigt werden darf, `410` bei Grabstein, `204` ohne
  Daten, außerhalb der Ausdehnung oder über der letzten Stufe (F6 aus A14a: Stufe 0 bis zur Pixelgröße, die der Block
  trägt), `400` für einen Look, den der Block nicht nimmt, `502` für eine Datei, die nicht lesbar ist, oder eine Adresse,
  die `check_url` ablehnt, `503` ohne Datenbank oder Objektspeicher. Logs nennen nur die Klasse eines Fehlers.
- Kopie (`convert`): `display/{id}/{version}/data.tif` über eine signierte URL des Leseschlüssels `earthx-tiler`
  (adr/0015 §14c, KLAERUNGEN B8 Nachtrag), 10 Minuten wiederverwendet. Den Pfad baut `stored_path` in
  `api/result_tiles.py`, der zweiten erlaubten Stelle für `AssetPath` (Test `test_only_two_places_build_an_asset_path`
  bleibt unverändert).
- Datei an der Quelle (`direct`): nur über `readers.cog.asset_path` mit der Policy `listed_raster`
  (`readers.cog.listed_raster_policy`): Allowlist aus den Hosts der Raster-Blöcke, die gezeigt werden dürfen (eine
  Minute gemerkt, bei einem fehlenden Host sofort neu gelesen), Takt je Adresse (`group_by_address`), Plätze je Host
  nach `hosts.yaml` mit dem Anteil der Instanz, Lesezeit aus `hosts.yaml`. Jeder Leser hält einen Platz seines Hosts
  und seiner Adresse (`ReadSlots`); ist der Host auch Quelle eines vollen Eintrags, gilt der Zähler des Prozesses
  (`readers.limits`). Wie bei Kacheln voller Einträge gibt es keinen Abstand zwischen zwei Kacheln, nur die Plätze.
  Eintrag in `test_every_way_paced.py`.
- Look aus den Werten des Blocks (migration 050, §7.1): Farbtabelle, RGB, Klassen, Grau mit Streckung des Blocks in
  physikalischen Werten; „Apply“ darf Band, Streckung und Farbskala nennen, nur für Grau oder ein Band eines RGB-Bilds.
  TileJSON mit Stufen, Ausdehnung, Format, Bändern und Legende.
- **F8 aus A14a** sitzt in der einen Regel „Kachel möglich“ (`catalog.display_store.RASTER_READY`), die Route,
  Allowlist, Suche, A22 und `earthx:display` teilen: ein Raster-Block nur mit seinen Werten in der Fassung des Blocks,
  eine Kopie nur mit ihren Dateien, ein direkter Block nur, solange der Auftrag des Eintrags dieselbe Fassung trägt.
- A22: `NOT_YET_SHOWN` ist leer; ein Raster-Eintrag zählt, sobald sein Block besteht. Suche `display: ["raster"]`
  (Gruppe `raster`) und `earthx:display.format` (Marke, F9).
- **F7 aus A14a:** `anzeige.md` nennt je Profil und Weg die Aufträge, die der Schritt zum ersten Mal übernimmt, mit
  Median und Maximum von Sekunden und MB. Merkmal der ersten Übernahme ist die Werte-Zeile der Fassung, nicht die
  Fassung des Blocks: Die Probe schreibt die neue Fassung schon vor dem Auftrag in den Block.
- Proxy und Entwicklungsserver geben `/rasters` an den `tiler` (Caddyfile, `vite.config.ts`), die Logs ersetzen die
  Kennung durch `{listedID}` (`PATH_RULES`, Caddyfile, `log-paths.txt`).

**Umgesetzt in PR 2** ([#594](https://github.com/oscipal/earthX/pull/594), gestapelt auf PR 1):

- Ebene „Raster“ (`frontend/src/listedRaster.ts`): Kacheln der Route mit Ausdehnung und Stufen des Blocks, darüber
  zeichnet die Karte die letzte Stufe größer (F6); Zuordnung des Blocks und Name der Ebene aus dem Titel. Die Zeile im
  Layer-Manager trägt die Marke des Formats, hat kein Processing, „Zoom to layer“ und „Download at the provider“ (Link
  von „Source“). Die Legende kommt einmal aus der TileJSON: Klassen mit ihrer Farbe (nur der Wert, die Datei nennt
  keinen Namen) oder der graue Balken mit den Enden der Streckung; ein Farbbild hat keine. Ein zweites „Show on map“
  zeigt die Ebene wieder, ohne die TileJSON neu zu lesen.
- Data catalogue: ein gelisteter Eintrag mit Raster-Block zeigt „Show on map“ neben „Source“ und als einziger
  gelisteter Eintrag eine Marke, das Format nach F9 („GeoTIFF“ für COG und GeoTIFF, „JPEG2000“, „ASCII Grid“,
  „ERDAS IMG“, „NetCDF“, „HDF5“, sonst „Raster“). Die Suche über die AOI ist der vorhandene Filter „Filter by search
  panel“ mit `search_extent` der API.
- Leitfaden §2 (Begriff „Raster (Marke)“, „Download at the provider“, `Badge`) und Stand.
- Browser-Check `frontend/e2e/raster-layer.cjs` mit nachgestellter Route und TileJSON (hell, dunkel; 1280×800,
  1280×360, 360×740).
- **Nicht in A14b:** „Apply“ für den Look (die Route nimmt ihn an, die Oberfläche bietet ihn noch nicht an; die Zeile
  A14b oben nannte ihn), „Add“ und Gruppe „Raster“ (A14d, F-A14b-2), ein Klick auf ein Pixel.

**Auslegungen (bitte bestätigen oder ändern):**

- **A1 Pfad:** `/rasters/…` statt `/listed/{id}/raster/…` aus §7.3: Proxy und Entwicklungsserver geben `/listed` als
  Präfix an `api`; ein Pfad darunter für den `tiler` bräuchte in beiden eine eigene Regel und im Test des Proxys eine
  Ausnahme. Siehe F-A14b-1.
- **A2 Klassenfarben:** Klassen ohne eigene Farbtabelle in den 20 Farben von `tab20` (rio-tiler), in der Reihenfolge der
  Werte; der Leitfaden nennt keine Palette dafür.
- **A3 Lücke bei F8 (geschlossen in QS-6 PR 2, §4.2):** Meldet `request_convert` `kept` (neue Fassung innerhalb von 7 Tagen nach der letzten), behält der
  Auftrag die alte Fassung; der direkte Block bleibt dann sichtbar, obwohl die Quelle sich geändert hat, bis zum
  nächsten Auftrag. Siehe F-A14b-3.
- **A4 robots.txt:** Die Policy hat `obey_robots`, GDAL fragt robots.txt aber nicht je Kachel; die Prüfung des Blocks
  hat sie gelesen, der Schritt liest sie bei jeder Nachprüfung.

**Fragen an Otto** (beantwortet von Otto, 19.12.2026: alle mit 1):

**F-A14b-1 — Pfad der Route?**
1. `/rasters/{id}/…` im `tiler`, wie gebaut **(Empfehlung)**: ein Präfix mehr in Proxy und Entwicklungsserver
2. `/listed/{id}/raster/…` wie §7.3: Ausnahme im Proxy vor `@api`, Schlüssel als Muster in `vite.config.ts` und
   Erweiterung von `test_proxy.py`

→ **Antwort: 1.** Die Route bleibt unter `/rasters/…`.

**F-A14b-2 — „Add“ für Raster?** Bei Vektoren gibt es im Data catalogue „Show on map“ und „Source“, kein „Add“; „Add“
für gelistete Einträge kennt nur der WMS (A12e: Kachel und Abschnitt in „Search and area“). Ein „Add“ für Raster ist
nach §8 und §10 die Kachel „Raster“ in „Search and area“ mit Grenze 1.000 (A14d). Das verallgemeinert die WMS-Maschine
je Art (A12c §7) und passt nicht mehr in zwei PRs.
1. PR 2 baut Data catalogue (Einträge in der Gruppe ihres Themas, Filter über AOI und Zeitraum des Suchpanels),
   „Show on map“, „Source“, Download zur Seite des Anbieters, Ebene mit Legende; „Add“ in „Search and area“ und die
   eigene Gruppe „Raster“ bleiben A14d **(Empfehlung, so gebaut)**
2. PR 2 baut zusätzlich „Add“ in „Search and area“; PR 2 wird deutlich größer als 400 Zeilen
3. Ein dritter PR in A14b nur für „Add“

→ **Antwort: 1.** „Add“ und die Gruppe „Raster“ gehören zu A14d.

**F-A14b-3 — F8 bei einer neuen Fassung innerhalb von 7 Tagen?**
1. Der direkte Block wird auch dann verborgen; der Auftrag merkt sich die neue Fassung ohne neuen Lauf des Kerns
   **(Empfehlung)**: eigene kleine Aufgabe nach A14b
2. Bleibt so: höchstens 7 Tage lang liest GDAL eine Fassung, die noch nicht geprüft ist

→ **Antwort: 1**, als eigene kleine Aufgabe nach A14b. **Gebaut in QS-6 PR 2** (`qs6-kopf-direkter-cogs.md` §4): Der Lauf merkt die neue Fassung (Migration 064) und verbirgt den direkten Block. Sichtbare direkte Blöcke fragt der Lauf dafür höchstens einmal je 7 Tage per `HEAD` (§4.2).

**F-A14b-4 — „Apply“ für die Raster-Ebene?** Die Zeile A14b in §10 nennt „Apply“ (Band, Streckung, Farbskala); der
Auftrag vom 19.12. nennt es nicht, und eine gelistete Ebene hat bisher nichts einzustellen außer der Deckkraft. Die Route
nimmt die Parameter schon an.
1. Später, als eigener kleiner PR nach A14d, mit Leitfaden §7 zuerst **(Empfehlung)**
2. Als Nachtrag in PR 2 von A14b (rund 250 Zeilen mehr)
3. Gar nicht: der Standard-Look bleibt, die Parameter der Route fallen weg

→ **Antwort: 1.** „Apply“ kommt später als eigener PR nach A14d, Leitfaden §7 zuerst; bis dahin zeigt die Ebene
den Standard-Look.

**Anfragen je Kachel einer Datei an der Quelle (Schätzung, 19.12.2026).** Gemessen lokal, nicht an echten Daten: eine
synthetische COG (8192 × 8192 `uint16`, Blöcke 512, DEFLATE, Übersichten, 109 MB) auf einem Range-Server über die
Loopback-Adresse mit fester Verzögerung je Anfrage, gelesen wie im `tiler` (`tile_gdal_options`, `render_tile`). Ein
Lauf, keine Statistik.

- Erste Kachel einer Datei im Prozess: **3–4 Anfragen** (Größe, Kopf der Datei, ein bis zwei Bereiche der Blöcke),
  0,3–1,3 MB. Die Nachbarkachel derselben Datei: 0 Anfragen, solange ihre Blöcke im Cache von GDAL liegen (16 MB je
  Prozess, `TILER_CURL_CACHE_BYTES`).
- Ansicht mit 12 Kacheln (4 × 3) auf einer Stufe: **10–12 Anfragen** mit 1–2 Plätzen, 16–19 mit 6, weil parallele Leser
  dieselben Blöcke doppelt holen.
- Der Takt je Adresse begrenzt die Plätze (2 je Host ohne Zeile in `hosts.yaml`, Hosts auf einer Adresse teilen sie);
  zwischen zwei Anfragen liegt kein Abstand. Die Ladezeit der Ansicht folgt damit grob „Anfragen ÷ Plätze × Antwortzeit
  der Quelle“: bei 100 ms je Anfrage 1,7 s mit einem Platz, 1,3 s mit 2, 0,9 s mit 6; bei 300 ms 3,7–4,0 s, 2,6–3,2 s
  und 1,9–2,2 s. Mit 2 Plätzen dauert eine kalte Ansicht also etwa 1,4-mal so lange wie mit 6. Danach kommen die
  Kacheln aus dem Cache.
- Eine Datei mit kleinen Blöcken oder ohne Übersichten braucht mehr. A14a lässt ohne interne Übersichten keinen
  direkten Weg zu. Wie viele Anfragen echte Quellen brauchen, misst der Prüfblock unten.

**Prüflauf bei Otto** nach dem Merge oder nach dem nächsten Harvest. Der Block liest nur: Er zählt die Raster-Blöcke je
Zustand und Weg und die Einträge, die für A22 zählen. Für eine Stichprobe von höchstens 2 Einträgen je Weg fragt er zuerst
eine Ansicht ab, 12 Kacheln (4 × 3) um die Mitte der Ausdehnung auf einer mittleren Stufe, zugleich wie ein Browser, mit
Sekunden bis zur letzten, KB, Status und Anfragen von GDAL. Danach zeichnet er die Kachel in der Mitte auf der ersten,
einer mittleren und der letzten Stufe, kalt und warm, mit Status, Sekunden, KB und Anfragen. Zum Schluss stehen die
Anfragen je Host mit Zahl der Adressen und erlaubten Plätzen da. Kacheln einer Datei an der Quelle gehen über die Route
mit Policy und Plätzen des `tiler` (höchstens 18 Kacheln je Eintrag). So misst der Block an echten Daten, was oben
geschätzt ist: Anfragen je Kachel und die Ladezeit einer Ansicht unter dem Takt je Adresse. Keine Kennung, Adresse, AOI
oder URL in der Ausgabe.

**Aufruf** aus dem Wurzelverzeichnis (PR [#593](https://github.com/oscipal/earthX/pull/593)):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 593 -Name a14b-raster
```

<!-- local-check:a14b-raster -->
```powershell
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'raster-kacheln.txt'
Remove-Item -LiteralPath $log -ErrorAction SilentlyContinue
$start = Get-Date
docker compose run --rm --no-deps -T --build tiler python -m earthx.api.listed_raster_check --sample 2 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway|VSICURL|CPLE_' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Prüfung der Raster-Kacheln endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'raster-kacheln.txt fehlt oder ist leer' }
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

Erwartet: `Raster-Blöcke je Zustand` wie im Harvest (19.12.: 6 `display_visible`, 4 `display_review`), `Kacheln möglich`
mit den Einträgen, die für A22 zählen, je Weg, Format und Look; je Stichprobe Status `200` oder `204` mit Zeit und Größe,
warm schneller als kalt; je Host höchstens so viele Anfragen je Kachel, wie eine Kachel braucht (COG mit Übersichten:
wenige). Bitte `raster-kacheln.txt` anhängen.

**Nachtrag QS-6 (21.12.2026, PR [#603](https://github.com/oscipal/earthX/pull/603)):** Derselbe Block, erweitert um die
Zeilen aus `docs/plans/anzeige/qs6-kopf-direkter-cogs.md` §5: je Host „sendet no-cache: ja/nein“; je Kachel die Anfragen
an der Quelle kalt und warm, getrennt nach Größe und Bereichen; je direkter Stichprobe der Vergleich mit und ohne
Schalter (`EARTHX_RASTER_IGNORE_NO_CACHE`); am Ende der Speicher mit Treffern, Trefferquote und der Größe des Caches von
GDAL. Keine Adresse, Kennung oder Kopfzeile in der Ausgabe. Erwartet: Sendet ge.ch `no-cache`, steht die warme Kachel
mit Schalter bei 0 Anfragen und ohne ihn bei 4–5; warm im Lauf selbst 0 bis höchstens 1–2 Bereiche.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 603 -Name a14b-raster
```

---

## 11. Risiken und Grenzen

- **Unbekannte Größen:** 1 247 von 2 393 Dateien im TIFF-Profil (52 %) und fast alle NetCDF-Dateien nennen keine
  Größe (§4.5); erst die Probe misst. Der gemeinsame Deckel (10 GB lokal, 300 GB Server) und Grenze F3 fangen das ab.
- **Platz auf Ottos Rechner:** 33 GB frei (Otto, 03.12.2026). Garage, Docker-Images, Postgres und die Arbeitsordner
  des Workers teilen ihn. Vektor- und Raster-Kopien zusammen sind auf 10 GB gedeckelt (F12, O1).
- **Fremde Binärdateien:** TIFF, NetCDF und ZIP aus dem Netz werden von GDAL bzw. `h5py` geparst. Das geschieht nur im
  Kind-Prozess des Workers bzw. in der Probe mit Längenprüfung (`sniff`); GDAL-Treiber mit bekannten Lücken bleiben
  auf die Liste in §9 begrenzt. Review durch `reviewer` ist Pflicht (§10).
- **Direkte Blöcke und geänderte Dateien:** zwischen zwei Läufen kann eine Quelle eine Datei ersetzen; GDAL prüft kein
  `ETag` (`adr/0029` §5). Gegenmittel: tägliche Läufe mit `HEAD`; im Zweifel `convert` statt `direct` (F2).
- **Standard-Look ohne Kenntnis der Daten:** Perzentile machen jedes Raster sichtbar, aber nicht immer sinnvoll
  (z. B. Klassen ohne Tabelle). Die Prüfung erkennt leer und konstant, nicht „falsch gefärbt“.
- **NetCDF-Vielfalt:** Krummlinige Gitter, Ensembles und Höhenstufen bleiben vorerst ohne Bild; die Zählung zeigt, ob
  sich ein Weg lohnt. Der große Bestand (BSH-Zeitreihen) bleibt bis A14h ohne Bild.
- **Wenige große Hosts:** Vier Hosts tragen 64 % der TIFF-Einträge (§2.5). Fällt einer aus oder ändert seine Adressen,
  trifft es viele Blöcke auf einmal; der Schutz je Host und Profil (`guard_*`) hält dann die Freigabe an.
- **Scheinlinks hinter echten Endungen:** Eine Quelle kann HTML mit `image/tiff` ausliefern. Die Signatur in den
  ersten Bytes fängt das ab (§5.2 Schritt 3).
- **Stufe C:** Zeiten, Größen und Kosten außer §4.3 sind Schätzungen [A]; die Primärdokumente von GDAL sind nicht
  vollständig gelesen [S].

---

## 12. Folgen

- **Entscheidungslog:** eine Zeile für diesen Entwurf (offen).
- **Nach den Antworten:** Nachträge in `adr/0039` (§6.2, §10.2), Plan A2 §5, Plan A12 §2.2, Leitfaden §2.
- **Nach `a14-bestand`:** Auswertung in §2.5, Größen in §4.5.
- **M6:** Speicher für `display/` im Hetzner Object Storage zählt mit; Preis über 1 TB (`adr/0042` O-K3).

---

## 13. Fragen an Otto

**Antworten (Otto, 03.12.2026):** F1–F8 = 1. F9 = 1, dazu je Zeile eine Marke mit dem Format (§8). F10 = 1. F11
geändert (unten). F12 wie §13a: gemeinsamer Deckel `EARTHX_DISPLAY_STORE_CAP_GB`. Reihenfolge A14b vor A14c; F6/F7
nur für Einträge mit einer Datei, Zeitreihen aus vielen Dateien später (§3.5); die Probe erkennt Scheinlinks (§5.2).
Die Empfehlungen unten sind damit Beschluss, außer bei F11.

**F1 — Nummer und Verhältnis zu A6?** `adr/0039` §10.2 und die Gesamtabnahme (A1 F7) nennen A6 „Raster“.
1. A14 ersetzt A6: Nachtrag in `adr/0039` §10.2, die Abnahme nennt A14a+A14b statt A6 **(Empfehlung)**
2. A6 bleibt der Name der Aufgabe, A14 ist nur dieser Plan
3. A6 = nur TIFF-Familie, A14 = NetCDF, Suche und Processing

**F2 — Gekacheltes GeoTIFF ohne (vorn liegende) Übersichten (§3.1)?**
1. Kopie als COG bis zur Grenze, wie Streifen **(Empfehlung)**
2. Direkt lesen, Übersichten als eigene Pyramide nach `adr/0032`
3. Direkt lesen, erst ab einem Mindestzoom zeigen

**F3 — Grenze je Datei (§4.2)?**
1. 2 GB wie `adr/0039` §6.2; unbekannte Größe bricht beim Lesen über 2 GB ab **(Empfehlung)**
2. 1 GB wie bei Vektoren
3. 5 GB, dafür mehr Platz im Arbeitsordner

**F4 — Wo wird ein Raster-Block geprüft (§5.4)?** `discovery` darf `readers` nicht importieren.
1. Im Kern direkt nach Kopie bzw. Lesen, an Werten, wie A4 F3; die Stichprobe übernimmt das tiefe Urteil **(Empfehlung)**
2. Im Lauf über PNG-Kacheln der eigenen Route (`judge_images`); braucht die Route vor der Prüfung und einen Weg von
   `discovery` zum `tiler`
3. Beides

**F5 — Einträge mit mehreren Raster-Dateien (§3.4)?**
1. Vorerst nur Einträge mit genau einer Raster-Ressource; die übrigen bekommen die Notiz `many_files` und werden nach
   Zahl (`vielfach.csv`) gezählt; Mosaik ist A14f **(Empfehlung)**
2. Die größte bzw. erste Datei zeigen
3. Gleich ein Mosaik (VRT über die Kopien) bauen

**F6 — NetCDF: welche Variable (§3.3)?**
1. Nur wenn es genau eine Datenvariable mit zwei räumlichen Dimensionen gibt; sonst Notiz `variable_ambiguous`,
   gezählt **(Empfehlung)**
2. Die erste Datenvariable der Datei
3. Je Variable ein Block (braucht mehrere Blöcke je Eintrag)

**F7 — NetCDF: welcher Zeitschritt (§7.2)?**
1. Der letzte Schritt; Zahl und Spanne der Schritte stehen im Block; Zeitleiste später **(Empfehlung)**
2. Alle Schritte als Bänder einer Kopie (N-c), Zeitleiste gleich
3. Der erste Schritt

**F8 — Zuschnitt und Export als Datei für K1/K2 (§6.2)?** Deine Vorgabe vom 29.11. nennt „bekannte Einheit“.
1. Zuschnitt und Export der unveränderten Werte für K1/K2 auch ohne Einheit, mit A14b; Statistik und Band-Rechnung nur
   mit Einheit, nach A14e **(Empfehlung)**
2. Alles nur mit bekannter Einheit
3. Zuschnitt und Export erst mit A14e

**F9 — Name der Kategorie (§8)?**
1. „Raster“ **(Empfehlung)**
2. „Raster files“
3. „Data files“, gemeinsam mit Vektor-Dateien

**F10 — Grenze für „Add“ (§8)?**
1. Eigene Grenze, 1 000 Raster, wie WMS **(Empfehlung)**
2. Gemeinsame Grenze von 1 000 für WMS und Raster
3. Keine eigene Grenze

**F11 — Raster in ZIP-Dateien (§3.1)?** **Geändert beantwortet (Otto, 03.12.2026):** Die Zählung zeigt rund 330
Einträge mit Raster in einer ZIP (§2.5: 318 Zeilen). Eine ZIP mit genau einem Raster (GeoTIFF, TIFF, ASCII-Grid) geht
in denselben Kopierweg wie eine Datei ohne Kacheln (entpacken, dann COG), Grenze 2 GB entpackt; mehrere Raster bleiben
gelistet und werden gezählt. Umsetzung als A14g direkt nach A14b (§4.6, §10). Die Optionen waren: 1. zählen, dann
entscheiden (Empfehlung), 2. gleich in A14a über den Vektor-Import, 3. nie.

**F12 — Deckel für den Speicher (§4.5)?** **Beantwortet (Otto, 03.12.2026):** Lokal höchstens 10 GB, auf dem Server
300 GB, als Wert in der Konfiguration. Mit O1 (§13a) ist das ein gemeinsamer Wert für alles unter `display/`:
`EARTHX_DISPLAY_STORE_CAP_GB` (10 in `docker-compose.yml`, 300 in `compose.prod.yaml`); Raster-Kopien zählen mit
(§4.5). Inhaltlich bleibt F12 gleich. Die Optionen waren: 1. 300 GB
(Empfehlung), 2. kein Deckel, 3. 100 GB.

**F13 — Reihenfolge der Raster-Aufträge in einem Lauf (§4.5)?** **Beantwortet (Otto, 03.12.2026): 1.** Kleine
Dateien zuerst, nach der Größe aus `HEAD`, ohne Größe zuletzt, auf beiden Instanzen gleich (§4.5). Die Optionen waren:
1. kleine zuerst (Empfehlung), 2. Reihenfolge wie heute, 3. lokal eine kleinere Grenze je Datei.

### 13a. Punkt aus F12

**O1 — Deckel für die Vektor-Kopien von A4.** Geprüft am Code auf diesem Branch [P], Stand vor der Vektor-Session:
A4 hat **keinen Deckel für den ganzen Speicher**, nur Grenzen je Datei und je Import:

| Stelle | Wert | was sie begrenzt |
|---|---|---|
| `backend/earthx/discovery/display_probe.py`, `MAX_SOURCE_BYTES` | 1 GB | Größe einer Quelle laut `HEAD` in der Probe |
| `backend/earthx/jobs/display_import.py`, `DISK_BYTES` | 8 GB | freier Platz im Arbeitsordner des Workers vor einem Import, sonst `disk_space` |
| `backend/earthx/objectstore/display.py`, `DISPLAY_TTL`; Bucket-Regel `display-31d` | 30 Tage | wie lange eine Kopie ohne Verlängerung liegt |
| `docker-compose.yml`, Dienst `objectstore` (Garage), Volume `objectstore-data` | keine Grenze | Objektspeicher lokal |

Was alle Vektor-Kopien zusammen belegen, prüft keine Stelle; `adr/0039` §9 schätzt 100–300 GB. Lokal (33 GB frei)
kann das den Rechner füllen, bevor die Frist greift.
1. Ein gemeinsamer Deckel für `display/` (Vektor und Raster), `EARTHX_DISPLAY_STORE_CAP_GB`, lokal 10 GB, Server
   300 GB; A4 prüft ihn wie F12, Nachzug als kleiner PR vor A14a **(Empfehlung)**: ein Wert, ein Bericht, und lokal bleiben auch
   zusammen höchstens 10 GB.
2. Ein eigener Deckel für Vektoren (z. B. lokal 10 GB, Server 300 GB) neben F12; lokal zusammen bis 20 GB.
3. Kein Deckel für Vektoren; nur `per_run` und die Frist begrenzen.

**Beantwortet (Otto, 03.12.2026): 1, als ein einziger Wert.** Die Vektor-Session baut `EARTHX_DISPLAY_STORE_CAP_GB`
für alles unter `display/` (`docker-compose.yml` 10, `compose.prod.yaml` 300). Raster-Kopien zählen mit; einen
eigenen Wert für Raster gibt es nicht (§4.5, §9).

---

## 14. Quellen

**Im Repo [P]:** `CLAUDE.md`; `docs/ENTSCHEIDUNGEN_2026-09-18.md`; `docs/KLAERUNGEN.md` B8–B13; `docs/adr/0002`,
`0007`, `0015`, `0019`, `0022`, `0029`, `0032`, `0033`, `0039`, `0041`, `0042`; `docs/plans/anzeige/a2-pruefschritt.md`,
`a4-vektor.md`, `a12-anzeige-in-der-suche.md`, `a13-wms-klick.md`; `docs/lokale-pruefung.md`; `docs/projektplan.md`;
`docs/harvest/laeufe/2026-12-01/anzeige.md`. Code: `backend/catalog/profiles/display/*.yaml`,
`backend/catalog/display_rules.yaml`, `backend/earthx/catalog/display.py`, `display_profiles.py`, `display_tiles.py`,
`migrations/042`–`047`, `backend/earthx/discovery/display_probe.py`, `display_queue.py`, `display_check.py`,
`display_run.py`, `probe.py`, `netcdf_refs.py`, `extract.py`, `report.py`, `backend/earthx/readers/cog.py`,
`zarr_reader.py`, `reference_store.py`, `limits.py`, `backend/earthx/jobs/display_import.py`, `display_imports.py`,
`backend/earthx/processing/vector_import.py`, `backend/earthx/objectstore/display.py`, `backend/Dockerfile`,
`docker-compose.yml`, `.importlinter`.

**Stand der Technik [S]** (Suchtreffer am 03.12.2026):

- COG: https://gdal.org/drivers/raster/cog.html, https://www.cogeo.org/developers-guide.html,
  https://gdal.org/en/stable/drivers/raster/gtiff.html
- NetCDF über HTTP: https://docs.unidata.ucar.edu/netcdf-c/4.9.3/netcdf_byterange.html,
  https://lists.osgeo.org/pipermail/gdal-dev/2024-February/058464.html
- HDF5/NetCDF-4 in der Cloud: https://guide.cloudnativegeo.org/cloud-optimized-netcdf4-hdf5/,
  https://ntrs.nasa.gov/api/citations/20230016687/downloads/Optimizing_Jelenic.pdf,
  https://guide.cloudnativegeo.org/overview.html
- Zarr/GeoZarr: https://zarr.dev/geozarr-spec/documents/standard/template/geozarr-spec.html,
  https://github.com/zarr-developers/geozarr-spec,
  https://www.ogc.org/announcement/ogc-forms-new-geozarr-standards-working-group-to-establish-a-zarr-encoding-for-geospatial-data/
- ZIP: https://gdal.org/user/virtual_file_systems.html
- JPEG2000 über Netz und Preise: wie `adr/0039` §15
