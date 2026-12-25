# A27 — Download gelisteter Raster wie bei Sentinel-2

- **Aufgabe:** Auftrag von Otto vom 22.12.2026, Kürzel A27, Stufe B: zuerst nur dieser Plan mit Fragen, gebaut wird
  erst nach den Antworten, in höchstens zwei PRs.
- **Entschieden (Otto, 20.12.2026):**
  - Raster gelisteter Einträge (direkte COG und Kopien aus A14b) bekommen denselben Download wie Sentinel-2: die ganze
    Datei („Whole file“) oder einen Zuschnitt auf die AOI, über den bestehenden Weg (NM4-75, `adr/0028`).
  - „Whole file“ bei einer Datei, die unverändert an der Quelle liegt (direkter COG): Download der Originaldatei beim
    Herausgeber. Das lockert die Regel vom 08.12.2026 („nie Maschinen-Endpunkte“, Download nur zur Seite des
    Anbieters) **nur für diesen Fall**.
  - Sonst (Zuschnitt auf die AOI, oder es gibt nur eine umgewandelte Kopie bei EarthX): Download über EarthX mit
    Quellenvermerk und „Daten verändert“ (`attribution_modified`, z. B. dl-de/by).
  - Processing tritt zurück: Für das Processing wird nichts Neues gebaut; Bestehendes bleibt nutzbar.
- **Status:** Otto hat am 23.12.2026 geantwortet (§11): F1–F3 und F5–F9 = 1, F4 = 2, mit Bedingungen zu F3 und F4.
  PR 1 (Backend mit Prüfwerkzeug und Prüfblock, §8) ist gebaut, [#611](https://github.com/oscipal/earthX/pull/611);
  was der Bau anders macht als hier geplant, steht in §4.4. PR 2 (Frontend) erst nach dem Merge von PR 1 (F8).
- **Autonomiestufe dieses Plans:** nur Dokumente. Geändert sind dieser Plan und zwei Zeilen im Entscheidungslog;
  `backend/`, `frontend/`, Migrationen, Registry, Leitfaden, `.github/`, `.claude/`, `CLAUDE.md` bleiben unverändert.
- **Grundlage:** `KLAERUNGEN.md` B8 (mit Nachträgen), B9, B11 (Nachträge 27.11. und 29.11.2026); `adr/0002`,
  `adr/0028`, `adr/0039` §5.6, §7 (F7, F8, F12); Plan A14 (`a14-raster-dateien.md` §4, §6, §10b, F8); Plan QS-6
  (`qs6-kopf-direkter-cogs.md` §4, `newer_version`); Log-Zeile vom 08.12.2026 „Download zur Seite des Anbieters“;
  `docs/ui/leitfaden.md` §2; `docs/lokale-pruefung.md`. Code auf `main` (e4adb34).
- **Keine Datenquelle abgerufen** (`adr/0002`). Gelesen wurden nur Quelltext und Dokumente im Repo.

Belegstufen wie in `adr/0039`: **P** im Repo gelesen (mit Pfad), **A** eigene Ableitung, **M** gemessen (hier nichts;
gemessen wird im Bau lokal und im Prüfblock bei Otto).

---

## 0. Kurzfassung

- **Heute [P]:** Gelistete Raster haben nur Kacheln (`GET /rasters/{id}/…`) und im Layer-Manager „Download at the
  provider“ (Link auf die Seite des Anbieters). Die Adresse der Datei verlässt den Server nie (Migration 042,
  `catalog/display_store.py`). Der Zuschnitt voller Einträge läuft synchron im `tiler`
  (`POST /collections/{dataset}/download`), die ganze Szene lädt der Browser direkt an der Quelle.
- **Vorschlag:** Drei neue Routen im `tiler` neben den Kacheln, keine neue Importregel, kein Worker-Job, keine
  Migration:
  - `GET /rasters/{id}/download.json`: was angeboten wird (ganze Datei an der Quelle oder als Kopie, Zuschnitt), mit
    Größe und Grund, ohne Adresse;
  - `GET /rasters/{id}/file`: die ganze Datei. Beim direkten COG prüft ein `HEAD` über `gateway` die Fassung, dann
    leitet `303` zur Originaldatei; bei einer Kopie ein ZIP mit der Kopie und dem Vermerk, gestreamt aus dem
    Objektspeicher;
  - `POST /rasters/{id}/download`: der Zuschnitt auf die AOI als ZIP, im CRS und Pixelraster der Datei, Werte
    unverändert, mit `ATTRIBUTION.txt` („modified“), `BANDS.txt`, Maske und Stil.
- **Lizenz (F1):** Den Link zur Originaldatei bekommt jede Klasse, deren Raster gezeigt wird (K1–K4). Download über
  EarthX gibt es nur, wo `DisplayGrant.export` wahr ist (K1/K2). Das ist die bestehende Regel aus `adr/0039` F12 und
  A14 F8. Eingestuft wird nichts neu.
- **Grenzen (F4–F6):** Zuschnitt wie bei vollen Einträgen (500 MB roh, geschätzt 60 s). Bei direkten COG höchstens ein
  Zuschnitt je Host zugleich, damit den Kacheln ein Platz bleibt. Eine ganze Kopie bis 2 GB, über 100 MB eine zugleich
  je Prozess.
- **Frontend (F7):** Der Download-Dialog bekommt einen Zweig „Whole file“ / „AOI crop“; der Knopf der Raster-Ebene
  öffnet ihn statt des Links. Texte englisch, Leitfaden §2 zuerst.
- **Schnitt (F8):** PR 1 Backend mit Prüfwerkzeug, PR 2 Frontend. Migration 066 wird nicht gebraucht.

---

## 1. Befund

### 1.1 Download voller Einträge [P]

- **Zuschnitt:** `POST /collections/{dataset}/download` (`api/tiler.py`, `download_crop`), synchron im `tiler`. Er
  verlangt die Stufe `processing` (403 sonst) und prüft vor jedem Lesen AOI, Items, Größe
  (`MAX_TOTAL_OUTPUT_BYTES` 500 MB roh, `access/download.py`) und geschätzte Dauer (`MAX_CROP_SECONDS` 60 s,
  `api/tiler.py`). Über 100 MB roh (`LARGE_DOWNLOAD_THRESHOLD_BYTES`) läuft je Prozess nur ein Zuschnitt zugleich. Ist
  er zu groß, bietet die Antwort einen Export-Job im Worker an (`X-Export-Job`, bis `MAX_JOB_BYTES` 5 GB).
- **Ausgabe** (`adr/0028`, M5-62, M5-64): ZIP mit COG (DEFLATE) im CRS und Pixelraster der Quelle
  (`crop_rules.source_crop_grid`), Maske je Datei, `ATTRIBUTION.txt` (`NOTICE_FILENAME`, `build_notice_text`; ein
  Zuschnitt gilt immer als verändert, also `attribution_modified`), `BANDS.txt`, Stil `.qml` oder SLD, `recipe.json`,
  AOI als GeoJSON.
- **GDAL-Profil:** `crop_gdal_options` (`gateway/gdal.py`), Adressen über `check_url`, Plätze je Host über
  `ReadSlots`.
- **Ganze Szene:** Das Frontend verlinkt die Asset-Adressen der Items (`frontend/src/download.ts`); kein Byte läuft über
  die Plattform. Tooltip heute: „Download the original files, straight from the source“ (`LayerDownload.tsx`).

### 1.2 Gelistete Raster [P]

- **Route:** nur Kacheln und TileJSON (`api/listed_raster_route.py`). Den Block gibt `servable_block`
  (`catalog/display_checks.py`) nach der Regel aller Anzeige-Routen: sichtbar, mit Stufe und Freigabe, Lizenz
  **jetzt** erlaubt (`grant_of_ref` aus `license_ref` des Eintrags, `terms.yaml` und `display_rules.yaml` des Images),
  Host nicht gesperrt, und `RASTER_READY` (Werte in der Fassung des Blocks; direkt nur, solange der Auftrag dieselbe
  Fassung trägt und keine neuere gemerkt ist, QS-6 PR 2).
- **Export-Recht:** `DisplayGrant.export` ist für K1/K2 wahr, für K3, K4 und K5 falsch (`catalog/display.py`). Die Route
  liest heute nur `tier`; `export` nutzt noch keine Route.
- **Datei:** `earthx_display_convert` (Migration 049, 064) hält Adresse (`source`), Weg (`direct`/`convert`), Fassung,
  `source_bytes` und `newer_version`. Kopien liegen als COG unter `display/{id}/{fassung}/data.tif`. Der `tiler` liest
  sie über eine signierte URL seines Leseschlüssels (`objectstore/display.py`). Direkte Dateien liest er über
  `readers.cog.asset_path` mit der Policy `listed_raster` und Plätzen je Host und Adresse (`ReadSlots`).
- **Adresse:** „The address, the layer and the files stay with the server (B8)“ (`display_store.py`), ebenso der
  Kommentar zu `endpoint` in Migration 042.
- **Vermerk:** `terms.yaml` hat je Lizenz `attribution_unmodified` und `attribution_modified` mit `{publisher}`. Bei
  dl-de/by-2.0 lautet der Text „{publisher}, Datenlizenz Deutschland – Namensnennung – Version 2.0 (modified)“.
  `build_notice_text` nimmt ein `Attributable` (`catalog/registry.py`); einen gelisteten Eintrag kennt es noch nicht.
- **Crawl-delay:** Ein Host, dessen robots.txt mehr als `max_crawl_delay` (1 s, `display_rules.yaml`) verlangt, bekommt
  keinen Raster-Block (`discovery/display_raster.py`).

### 1.3 Frontend [P]

- `layerDownloadKind` (`download.ts`) gibt für eine gelistete Ebene `null`. `LayerDownload.tsx` zeigt dann den Link
  `providerPageOf` (`layers.ts`) mit „Download at the provider“, ohne Link gesperrt mit „No page at the provider to
  download from“ (Log-Zeile 08.12.2026).
- `DownloadDialog.tsx` kennt Szenen mit Bandtabelle, Formen und „Download crop“ / „Download full scene(s)“ (Leitfaden §2).
  Das Wort „Whole file“ gibt es im Frontend noch nicht.

### 1.4 Logs [P]

- Der Proxy löscht die Antwort-Kopfzeilen aus dem Access-Log (`deploy/proxy/Caddyfile`, `resp_headers delete`).
- Das Access-Log der App schreibt Methode, Pfad, Status und Dauer, den Pfad mit `{listedID}` statt der Kennung
  (`earthx/logging.py`, `PATH_RULES`). Eine `Location` landet damit in keinem Log; der Bau hält das mit einem Test fest.

---

## 2. Lizenzstufen (F1)

Eingestuft wird nichts: Die Klasse kommt aus `terms.yaml` (Ottos Einstufung). Es geht nur darum, welche Klasse welchen
Weg bekommt.

| Klasse | Raster gezeigt | ganze Datei, direkter COG (Link zum Herausgeber) | ganze Datei, nur Kopie (über EarthX) | Zuschnitt auf die AOI (über EarthX) |
|---|---|---|---|---|
| K1 | ja | ja | ja | ja |
| K2 | ja, Vermerk | ja | ja, „modified“ | ja, „modified“ |
| K3 (gleiche Bedingungen) | ja, Vermerk | ja | nein → „Download at the provider“ | nein |
| K4 (nicht kommerziell) | ja, bis `paid_offer` | ja | nein → „Download at the provider“ | nein |
| K5 (keine Bearbeitung) | nein (nur Kartenbilder) | — | — | — |
| K6, K7 | nein | — | — | — |

- **Link zum Herausgeber [A, kein Rechtsrat]:** EarthX gibt dabei nichts weiter. Der Browser lädt beim Herausgeber, wie
  bei der ganzen Szene voller Einträge. B11 erlaubt das schon der Stufe „Katalogeintrag“ („Link bzw. Weiterleitung
  zum Download bei der Quelle“). Deshalb gilt der Link für alle Klassen mit gezeigtem Raster. Nach `paid_offer` ist
  ein K4-Block verborgen; dann gibt es auch den Link nicht.
- **Über EarthX:** Kopie und Zuschnitt sind Weitergabe einer Bearbeitung. Das erlaubt `adr/0039` §7 nur K1/K2: F12
  für Vektoren, A14 F8 für Raster, K3 „Anzeige ja, kein Export“ (F7), K4 „kein Export“ (F8). Maßgeblich ist
  `DisplayGrant.export`, je Anfrage aus `license_ref` gerechnet wie `tier`. Bei mehreren Lizenzen gilt die engste
  (`display_grant`). Eine Änderung in `terms.yaml` wirkt mit dem nächsten Image, wie bei der Anzeige.
- **Auch K1 „modified“:** K1 verlangt keinen Vermerk. `ATTRIBUTION.txt` nennt trotzdem Herausgeber, Lizenz, Link
  „Source“ und was verändert ist, wie beim Zuschnitt voller Einträge. Wo `attribution_modified` leer ist, steht nur der
  Teil ohne Vermerk.

---

## 3. Ganze Datei an der Quelle (F2, F3)

### 3.1 Wie die Adresse zum Browser kommt (F2)

Den direkten Download gibt es nur, wenn der Browser die Adresse der Datei kennt. Das ist die Lockerung vom 20.12.

- **Vorschlag (F2 = 1):** `GET /rasters/{id}/file` antwortet `303 See Other` mit `Location` auf `endpoint` des Blocks.
  Dazu `Cache-Control: no-store` und `Referrer-Policy: no-referrer`. Im Frontend ist es ein gewöhnlicher Link auf die
  eigene Route. Die Adresse steht nie in einer JSON-Antwort, nie in `earthx:display`, Suche, TileJSON oder Permalink,
  nie im Arbeitszustand und in keinem Log (§1.4). Sie kommt nur aus dem geprüften Block, nie aus der Anfrage (B8).
- **Alternative (F2 = 2):** `download.json` nennt die Adresse und das Frontend öffnet sie. Das ist einfacher, legt die
  Adresse aber in eine Antwort, die der Browser speichert, und schon beim Öffnen des Dialogs, nicht erst beim Klick.
- Robots.txt gilt für den Browser des Nutzers nicht. Der Nutzer lädt selbst; für EarthX bleibt es der eine `HEAD` aus
  §3.2.

### 3.2 Prüfung beim Klick (F3)

Der Block wurde geprüft, aber die Datei kann sich seitdem geändert haben. Die Nachprüfung fragt sichtbare direkte
Blöcke nur einmal je 7 Tage (QS-6 §4.2). Vorschlag (F3 = 1):

1. `servable_block` mit Art `raster`, Weg `direct` und `RASTER_READY`; sonst `404` (`410` beim Grabstein). Damit
   bekommt ein Block mit `newer_version` keinen Link: Er ist verborgen, bis die neue Fassung geprüft ist (QS-6 PR 2).
2. Ein `HEAD` auf `endpoint` über `gateway`, mit Policy `listed_raster`, eigenen Plätzen und robots.txt;
   Weiterleitungen nur zu Hosts der Allowlist, wie bei der Probe. Daraus kommt die Fassung, genau so gerechnet wie bei
   der Probe (`ETag`, `Last-Modified`, `Content-Length`; die Formel liegt jetzt in
   `catalog.listed_raster.raster_file_version`, die Probe ruft sie auch). Ohne `HEAD` (`405`, `501`) oder ohne Größe
   fragt der Bau wie die Probe das erste Byte (`Range: bytes=0-0`).
3. Gleiche Fassung: `303`. Andere Fassung: `409` `source_changed`. Der Dialog nennt dann „The file at the source has
   changed since it was checked“ und bietet „Download at the provider“ an. Geschrieben wird nichts; der nächste Lauf
   merkt die Fassung und verbirgt den Block (QS-6 PR 2). Antwortet die Quelle nicht oder verbietet robots.txt das
   `HEAD`: `502` bzw. `503` wie bei den Kacheln.

- **Gemerkt (Bedingung zu F3, Otto 23.12.2026):** Das Ergebnis des `HEAD` (gleiche Fassung, neue Fassung) merkt der
  `tiler` je Block und Fassung **10 Minuten** (`EARTHX_LISTED_HEAD_TTL_S`, Vorgabe 600), damit wiederholte Klicks die
  Quelle nicht erneut fragen. Gemerkt wird nur das Ergebnis, nie eine Kopfzeile. Fehler (`502`, `503`) merkt er nicht.
  Die Adresse steht nur in der Weiterleitung, nie in einem Log.
- **Größe:** `download.json` nennt `source_bytes` des Auftrags (aus der Probe). Der Dialog zeigt sie („GeoTIFF ·
  71 MB“). Eine Grenze gibt es nicht, weil kein Byte über EarthX läuft. Eine direkte Datei kann über 2 GB groß sein
  (A14a F4).
- **Gleiche Datei:** Der Link zeigt auf genau die Adresse, die die Probe gelesen hat. Leitet der Herausgeber weiter
  (signierte Adresse eines Speichers), folgt der Browser. `gateway` folgt beim `HEAD` nur innerhalb der Allowlist;
  die Fassung wird für die Adresse des Blocks gerechnet, wie bei der Probe (F3).
- **Kosten:** ein `HEAD` je Klick an der Quelle, mit Plätzen und Takt; keine Bytes über EarthX.
- **Alternativen:** F3 = 2 schreibt bei `409` sofort `note_newer` (Spalten aus Migration 064). Das verbirgt den Block
  ohne Warten, braucht aber Schreibrecht des `tiler` auf `earthx_display_convert`; heute liest er dort nur. F3 = 3
  prüft beim Klick nicht und verlässt sich auf `RASTER_READY` und die Nachprüfung je 7 Tage.

---

## 4. Über EarthX: ganze Kopie und Zuschnitt (F4–F6)

### 4.1 Ganze Kopie (`convert`, F6)

- `GET /rasters/{id}/file` liefert für einen Block mit Weg `convert` und `export` ein ZIP: `data.tif` (die Kopie, COG
  DEFLATE, verlustfrei nach A14 §4.1), `ATTRIBUTION.txt`, `BANDS.txt` und Stil (`.qml` oder SLD wie M5-64, Wahl
  `style` wie heute). Das ZIP ist ungepackt (`stored`): Die COG ist schon komprimiert, und so lässt sich das ZIP mit
  bekannter Länge streamen.
- **Lesen:** aus dem Objektspeicher über den Leseschlüssel des `tiler`, wie bei den Kacheln (`adr/0015` §14c). Kein
  Byte von der Quelle.
- **Vermerk:** „modified“ mit dem Grund „converted to a Cloud Optimized GeoTIFF, values unchanged“. Bei NetCDF/HDF5
  (A14c) ist die Kopie ein Zeitschritt einer Variable, und der Grund nennt Variable und Schritt.
- **Grenze (F6 = 1):** jede Kopie (höchstens 2 GB nach A14 F3). Über 100 MB läuft je Prozess nur ein solcher Download
  zugleich, sonst `429` mit `Retry-After`, wie `LARGE_DOWNLOAD_THRESHOLD_BYTES`.
- **Kosten [A]:** Egress der Plattform je Download in Größe der Kopie. Die bekannten Kopien sind meist unter 10 MB
  (A14 §4.5); 49 Dateien zwischen 100 MB und 2 GB tragen den Großteil.

### 4.2 Zuschnitt (F4)

- `POST /rasters/{id}/download` mit `aoi` und `style`, nur bei `export` (sonst `403`, wie `download_crop`).
- **Gitter:** CRS und Pixelraster der Datei (wie `adr/0028` §2). Ausdehnung ist die Hüllbox von AOI ∩ Ausdehnung der
  Datei im CRS der Datei, nach außen aufs Raster gerundet. Es gibt keine Neuabtastung und eine Datei. Die Formfrage
  von NM4-75 entfällt, weil eine Datei nur eine Auflösung hat. Die Maske zeigt die AOI.
- **Werte:** unverändert, Datentyp, nodata, `scale`/`offset` und Einheit wie im Block. `BANDS.txt` je Band mit Name
  (Beschreibung der Datei, sonst „Band n“), Datentyp, nodata, Skalierung, Offset und Einheit. Stil aus dem Look des
  Blocks.
- **Kein `recipe.json`:** Rezept und Runner kennen nur Registry-Einträge (A14 §6.2), und Processing tritt zurück.
  `ATTRIBUTION.txt` nennt den Grund als Code (`recipe_omitted_cause`, `listed_entry`), wie heute bei einem fehlenden
  Rezept.
- **Lesen:** Kopie aus dem Objektspeicher. Direkter COG über `readers.cog.asset_path` (Policy `listed_raster`,
  `check_url`), Profil `listed_crop_gdal_options`, eigene Plätze (§4.4); vor dem Lesen derselbe `HEAD` wie §3.2.
  Die Fassung beim Lesen prüft GDAL nicht. Die Lücke ist dieselbe wie bei den Kacheln (QS-6 §3.3) und auf die Dauer
  eines Zuschnitts begrenzt.
- **Grenzen (F4 = 2, Otto 23.12.2026):** aus direkten COG vorerst höchstens **100 MB roh**, aus Kopien **500 MB
  roh**, jeweils geschätzte Dauer 60 s. Die Grenze für direkte COG passt Otto nach den Zahlen von `a27-download` an
  (F9).
- **Eigener Pool (Bedingung zu F4):** Zuschnitte laufen getrennt vom Kachelweg in einem eigenen, begrenzten Pool von
  Threads, mit einer festen Obergrenze für das ganze System (`EARTHX_LISTED_CROPS`, Vorgabe 2 zugleich), zusätzlich zu
  höchstens einem je Host und Adresse (F5). Eine Kachel wartet nie auf einen Zuschnitt: Ein Zuschnitt, der keinen
  Platz bekommt, antwortet sofort `429`, statt zu warten. Ein Test hält das fest.
- **Zu groß:** `413` mit „Choose a smaller AOI or download the whole file“. Es gibt keinen Export-Job, weil ein Job
  eine gelistete Eingabe im Rezept bräuchte (A14e), und Processing tritt zurück.
- **Code:** im Bau anders als geplant, siehe §4.4.

### 4.3 Kosten des Zuschnitts direkter COG über `gateway` (F5)

Schätzung [A], gemessen wird im Bau lokal (Range-Server, synthetische COG) und im Prüfblock an echten Dateien (§8):

| Zuschnitt (1 Band `uint16`, Blöcke 512) | roh | von der Quelle gelesen (DEFLATE 0,5–0,9) | Bereichsanfragen | Zeit bei 20–50 MB/s |
|---|---|---|---|---|
| 1 024² | 2 MB | 1–2 MB | 3–6 (Kopf + 2–4 Zeilen von Blöcken) | unter 1 s |
| 4 096² | 32 MB | 16–29 MB | 10–20 | 1–2 s |
| 16 384² (Grenze 500 MB) | 512 MB | 250–460 MB | 35–70 | 5–25 s |

- Anfragen: GDAL fasst Blöcke einer Zeile zusammen, wenn sie in der Datei aufeinander folgen; in einer COG ist das die
  Regel. Ohne Zusammenfassen wären es bis zu ein Bereich je Block (1 024 bei 16 384²) [A]. Der Bau misst das mit
  `crop_gdal_options` und setzt, wenn nötig, `GDAL_HTTP_MERGE_CONSECUTIVE_RANGES` nur im Zuschnitt gelisteter Raster.
- **Plätze:** Ein Host ohne Zeile in `hosts.yaml` hat 2 Plätze, die die Hosts einer Adresse teilen (Takt je Adresse).
  Ein Zuschnitt hält einen davon bis zu 60 s. Vorschlag (F5 = 1): **höchstens ein Zuschnitt je Host und Adresse
  zugleich**, damit die Kacheln immer einen Platz behalten; ein zweiter bekommt `429` „The source is busy — try again
  in a moment“ (Wort wie im Leitfaden). Im Bau nimmt der Zuschnitt keinen dieser Plätze, sondern einen eigenen (§4.4).
- **Crawl-delay:** Direkte Blöcke gibt es nur bei Hosts mit höchstens 1 s Crawl-delay (§1.2). Für eine Kachel ist das
  belanglos, für 35–70 Anfragen am Stück nicht. Vorschlag (F5 = 1): Verlangt die robots.txt des Hosts einen
  Crawl-delay über 0, gibt es keinen Zuschnitt des direkten COG. `download.json` sagt das, und die ganze Datei beim
  Herausgeber bleibt. `gateway` kennt robots.txt je Host schon aus dem `HEAD` (§3.2) [A, prüft der Bau]. Ein Abstand
  zwischen GDALs Anfragen ginge nur über einen Opener wie `readers/keyed.py` (QS-6 §3.5); das wäre viel größer.
- Kopien kosten an der Quelle nichts; dort gelten nur die Grenzen aus F4.

**Gemessen im Bau [M, lokal]:** synthetischer COG 8 192² `uint16`, DEFLATE mit Prädiktor, Blöcke 512 (55 MB), über
`/vsicurl/` von einem Server auf der Loopback-Adresse (`tests/s3_fixture.py`), Median aus drei Läufen. „roh“ ist Daten
und Maske; die Zeit ist hier vor allem das Schreiben der COG, nicht das Netz.

| Zuschnitt | roh | ZIP | von der Quelle | Anfragen | Zeit seriell (parallel) |
|---|---|---|---|---|---|
| 1 024² | 3,2 MB | 1,3 MB | 3,8 MB | 10 | 0,9 s (0,6 s) |
| 4 096² | 50,5 MB | 19,5 MB | 19,8 MB | 50 | 5,8 s (3,6 s) |
| 5 196² (größter unter 100 MB) | 81,2 MB | 32,1 MB | 27,3 MB | 71 | 8,1 s (5,3 s) |

Die Zahl der Anfragen ist mit und ohne `GDAL_HTTP_MULTIRANGE=SERIAL` gleich; seriell hält nur eine Verbindung zum Host
(F5) und kostet hier gut die Hälfte mehr Zeit. Die echten Zahlen bringt `a27-download` (§8).

### 4.4 Was der Bau anders macht [P]

- **Module:** Statt `crop_file` in `access/listed_raster.py` gibt es `access/listed_raster_download.py` (`plan_crop`,
  `crop_zip`, `copy_zip`, `notice_text`) und die Routen in `api/listed_raster_download.py`, eingebunden im `tiler`
  neben den Kacheln. Keine neue Importregel; `lint-imports` hält.
- **Vermerk:** ein eigener `ATTRIBUTION.txt` für gelistete Einträge statt eines `Attributable` in `build_notice_text`,
  der nach Items und Szenen gebaut ist. Er nennt Titel, je Lizenz `attribution_modified` (sonst `unmodified`) mit
  ersetztem `{publisher}`, Name und Adresse der Lizenz, Hinweis auf Nutzungsbedingungen, Herausgeber, die Seite „Source“
  (nie die Adresse der Datei), was EarthX verändert hat, die Dateien, die Maske und den Grund `listed_entry` für das
  fehlende `recipe.json`.
- **Schreiben:** Blockweise Kopie der Pixel im Fenster (`dataset.read(window=…)`), keine `WarpedVRT`. Die COG schreibt
  GDALs eigener Treiber `COG` (DEFLATE, Blöcke 512, Übersichten „nearest“): `rio-cogeo` verliert die Einheit eines Bandes.
  Eine Datei, die nicht nordorientiert ist, bekommt keinen Zuschnitt: `422` mit einem Code (`rotated`, `south_up`,
  `no_crs`, `crs_unusable`), den auch das Prüfwerkzeug ausgibt. Drehglieder, die über die ganze Datei weniger als ein
  Tausendstel Pixel verschieben, gelten als 0 (`ROTATION_SLACK`, E1 unten).
- **Zuschnitte nehmen keinen Platz der Kacheln (Auslegung der Bedingung zu F4):** Ein Zuschnitt hält weder einen Platz
  aus `ReadSlots` der Kacheln noch einen Thread ihres Pools. Er hat eigene Plätze: höchstens `EARTHX_LISTED_CROPS` je
  System (Anteil dieser Instanz über `instance_share`), einen je Host und einen je Adresse; alle werden ohne Warten
  genommen, sonst `429` mit `Retry-After: 30`. Den Platz gibt der Thread des Zuschnitts zurück, auch wenn die Anfrage
  vorher abbricht. Folge: Ein Host sieht höchstens seine Plätze der Kacheln **plus eine** Verbindung eines Zuschnitts.
- **Der `HEAD` beim Klick** läuft über ein eigenes, langlebiges `Gateway` mit eigenen Plätzen; es liest robots.txt je Host
  einmal (höchstens 24 h) und wird neu gebaut, wenn sich die Hosts der Raster-Blöcke ändern.
- **Takt:** `listed_crop_gdal_options` = `crop_gdal_options` mit `GDAL_HTTP_MULTIRANGE=SERIAL` (§4.3).
- **Gestreamte Kopie:** ZIP64 mit Datenbeschreibung, Stücke von 8 MB aus dem Objektspeicher; die Länge steht nicht im
  Kopf der Antwort. Den Platz einer Kopie über 100 MB gibt der Strom zurück, auch wenn er nie anläuft (Browser schon
  weg).
- **Maske der Datei:** Eine Datei ohne nodata, aber mit eigener Maske (COG mit Maskenband), behält sie im Zuschnitt.
- **Größe beim Klick:** dieselbe Regel wie die Probe (`raster_file_size`): `Content-Length: 0` oder ein kodierter
  Körper zählen nicht als Größe; dann das erste Byte. Verbietet robots.txt die Datei: `503`.
- **„Source“ gleich der Datei:** Ist die Seite „Source“ des Eintrags die Adresse der Datei selbst, nennt der Vermerk sie
  nicht.
- **Speicher:** Der Zuschnitt liegt vor der COG komprimiert im Speicher, höchstens in seiner Rohgröße (Grenze F4);
  zwei Zuschnitte aus Kopien zugleich können so bis etwa 1–2 GB im `tiler` halten.
- **Dauer:** Die Schätzung (1 s + 0,034 s je MB) bleibt bei 500 MB unter 18 s; wirksam sind die Bytegrenzen. Eine
  Grenze der tatsächlichen Laufzeit gibt es nicht.
- **Mehrere Instanzen (F10 = 1, Otto 23.12.2026):** Geprüft, ob `gateway` die Plätze je Host und Adresse schon über
  Postgres teilt [P]. **Nein, nicht für diese Wege:**
  - Geteilte Takte, Plätze und Sperren über Postgres gibt es (`gateway/coordinator.py`, `PostgresHostCoordinator` in
    `catalog/source_hosts.py`, M5-37). Sie gelten aber nur für Anfragen über ein `Gateway`, dem der Aufrufer einen
    solchen Koordinator übergibt: heute die Läufe (`discovery/source_gateway.py`) und die Kartenbilder der `api`
    (`api/map_image_route.py`). Im `tiler` übergibt niemand einen.
  - Kacheln und Zuschnitte lesen über GDAL; ihr Zähler `ReadSlots` gilt nur im eigenen Prozess
    (`gateway/slots.py`). Die Kacheln teilen die Plätze eines Hosts fest durch `EARTHX_SOURCE_INSTANCES`
    (`instance_share`, M5-36 §5.1). Den einen Platz je Host und Adresse eines Zuschnitts kann man so nicht teilen; mit
    `N` Instanzen sieht eine Quelle bis zu `N` Zuschnitte zugleich. Auch der `HEAD` beim Klick hat nur Plätze im Prozess.
  - **Folge:** Der `tiler` darf erst in mehreren Instanzen laufen, wenn diese Plätze geteilt sind (Option 3). Steht
    `EARTHX_SOURCE_INSTANCES` über 1, sagt das eine Warnung beim Start. Ist `EARTHX_LISTED_CROPS` kleiner als die Zahl der
    Instanzen, warnt der Start zusätzlich, weil das System dann mehr Zuschnitte zugleich laufen lässt als die Grenze.
- **E1, Zuschnitt aus der Kopie mit `422` (Prüfblock 23.12.2026):**
  - Befund: `422` mit 0 Anfragen bei allen drei Größen. Der Fehler fällt also vor dem ersten Lesen eines Blocks, in
    der Prüfung des Gitters (`source_crop_grid`: kein CRS oder nicht nordorientiert); den Kopf der Datei hatte das
    Werkzeug kurz vorher schon gelesen.
  - Lokal nachgestellt: Eine Datei, deren Lage als volle Matrix steht (`ModelTransformationTag`), trägt in den
    Drehgliedern Reste wie 1e-13. Die strenge Prüfung `transform.b or transform.d` lehnt sie ab, mit genau diesem
    Bild. Die Kopie übernimmt die Lage unverändert (`raster_convert._layout`).
  - Behoben: Solche Reste gelten als 0, der Zuschnitt liegt dann auf dem nordorientierten Gitter derselben Pixel.
    Echte Drehung oder ein südorientiertes Raster bleiben `422`, jetzt mit Code. Ob die Kopie der Stichprobe genau
    diesen Fall hat, zeigt erst der nächste Lauf von `a27-download`: Er nennt bei `422` den Code.
  - Test: Zuschnitt einer Kopie unter `display/` mit Farbtabelle, gelesen über eine URL des Objektspeichers und
    `/vsicurl/` wie im `tiler`, nordorientiert und mit Resten der Matrix.
  - Zweiter Lauf (23.12.2026, 18:51): weiter `422 (rotated)` bei allen Größen. Die Kopie ist also wirklich gedreht.
- **E2, gedrehte und südorientierte Raster (Otto 23.12.2026):**
  - Sie bekommen keinen Zuschnitt auf die AOI. `download.json` bietet dann nur „Whole file“ an (Kopie als ZIP bzw.
    Link zum Herausgeber), mit `crop: false` und dem Code des Gitters in `reason`, damit das Frontend „AOI crop“ gar
    nicht zeigt. Die Route des Zuschnitts bleibt bei `422` mit Code.
  - Das Angebot liest dafür nur den Kopf der Datei, und nur, wenn sonst ein Zuschnitt angeboten würde (Export, kein
    Crawl-delay):
    - bei der Kopie aus dem Objektspeicher;
    - beim direkten COG an der Quelle, mit den Optionen des Zuschnitts. Vorher prüft der `HEAD` des Klicks über
      `gateway` die Fassung (mit robots.txt und Ruhezeit des Hosts, 10 min gemerkt wie beim Klick). Erst danach wird
      gelesen, im einen Platz je Host und Adresse des Zuschnitts.
  - Gelesen wird in einem eigenen kleinen Pool, nie in dem der Kacheln. Gleichzeitige Angebote eines Blocks teilen
    sich ein Lesen.
  - Das Ergebnis wird je Block und Fassung ohne Frist gemerkt, denn eine Fassung ist eine Datei. Ein Zuschnitt, der den
    Grund schon kennt, antwortet `422`, ohne die Datei zu öffnen. Die Route merkt sich selbst nur Gründe, die allein
    vom Kopf abhängen (`no_crs`, `rotated`, `south_up`), nicht `crs_unusable`, das von der AOI abhängen kann.
  - Ist der Kopf nicht lesbar, ist der Platz belegt, hat sich die Fassung geändert oder lehnt die Quelle ab, bleibt
    der Zuschnitt angeboten, und nichts wird gemerkt. Die Route antwortet dann wie bei jeder solchen Datei.
  - Das Werkzeug gibt je Stichprobe den Drehwinkel aus, auf ganze Grad gerundet und gegen den Uhrzeigersinn (0 bei
    nord- und südorientierten Rastern), und die Zeile des Angebots: Weg der ganzen Datei, Zuschnitt ja/nein mit Code.
  - Nicht jetzt: nordorientierte Kopien beim Anlegen (A14b); mögliche spätere Aufgabe.

---

## 5. Antwort `download.json` [A]

```json
{"whole": "source", "crop": true, "bytes": 70400000, "format": "cog", "crop_max_bytes": 100000000, "reason": null}
```

- `crop_max_bytes` (im Bau ergänzt): die Grenze des Zuschnitts roh für den Weg des Blocks (F4 = 2), damit der Dialog
  sie nennen kann.

- `whole`: `source` (direkter COG), `copy` (Kopie mit `export`) oder `null`.
- `crop`: wahr bei `export`, bei direktem COG ohne Crawl-delay, und bei einem Gitter, das ohne Umrechnung
  zugeschnitten werden kann (E2).
- `reason`, wo etwas fehlt: `licence` (K3/K4: nur der Link bzw. die Seite des Anbieters), `crawl_delay` oder der Code
  des Gitters (`rotated`, `south_up`, `no_crs`, `crs_unusable`; E2, §4.4).
- Keine Adresse, Kennung oder Kopfzeile. `404`/`410` wie bei den Kacheln.

---

## 6. Frontend (F7)

### 6.1 Was sich ändert

- **`download.ts`:** `layerDownloadKind` gibt für eine Raster-Ebene (`listedRaster`) `dialog`, wenn `download.json`
  etwas anbietet; sonst bleibt der Link „Download at the provider“ wie heute.
- **`LayerDownload.tsx`:** Der Tooltip nennt, was der Dialog anbietet („Download the whole file or an AOI crop“).
- **`DownloadDialog.tsx`, ein Zweig für eine Datei:** Titel „Download file“, Segment „Whole file“ / „AOI crop“ (ohne
  AOI ist „AOI crop“ gesperrt, Grund „Draw an AOI to crop this file“). Darunter eine Zeile, woher die Datei kommt:
  - „From the publisher, unchanged · GeoTIFF · 71 MB“ (direkt);
  - „From EarthX, converted to COG — marked as modified“ (Kopie);
  - „From EarthX, cropped — marked as modified“ (Zuschnitt).
  Dazu „Style file“ wie heute für Kopie und Zuschnitt. Bandtabelle und Formfrage entfallen. Fehlt `export` (K3/K4),
  steht statt „AOI crop“ der Grund „The licence allows the original file only“ und der Link „Download at the
  provider“.
  Nennt `reason` einen Code des Gitters (E2), fehlt „AOI crop“; es bleibt „Whole file“. Ob und wie der Dialog den
  Grund nennt, legt PR 2 zuerst im Leitfaden §2 fest.
- **Fehler:** `409` „The file at the source has changed since it was checked“, `413` wie §4.2, `429` wie §4.3, `502`
  „The source did not answer“ mit „Retry“.
- **`docs/ui/leitfaden.md` §2 zuerst:** neue Begriffe „Whole file“, „AOI crop“ (bei einer Datei; bei Szenen bleibt
  „Download crop“) und „From the publisher“. Die Zeile „Download at the provider“ wird ergänzt: Bei einer Raster-Ebene
  bleibt sie nur, wo der Dialog nichts anbietet.
- **Browser-Check:** `frontend/e2e/raster-layer.cjs` um den Dialog erweitert (hell, dunkel; 1280×800, 360×740).

### 6.2 Berührungspunkte mit der UI-Runde von M6

Damit keine Doppelarbeit entsteht, ändert A27 nur Inhalt und Zweige, kein Layout, keine Farben, keine Bauteile:

| Stelle | A27 ändert | bleibt der UI-Runde |
|---|---|---|
| `DownloadDialog.tsx` | ein Zweig „eine Datei“, Texte, Fehler | Aufbau, Abstände, Schließen, Segment-Bauteil |
| `LayerDownload.tsx`, `download.ts` | Art `dialog` für Raster-Ebenen, Tooltip | Platz und Symbol in der Zeile |
| `layers.ts` (`providerPageOf`) | unverändert | — |
| Leitfaden §2 | drei Begriffe, eine Zeile ergänzt | alle übrigen Abschnitte |
| `raster-layer.cjs` | ein Schritt mit dem Dialog | — |

Kommt die UI-Runde zuerst und ändert den Dialog, baut PR 2 auf ihrem Stand. Kommt A27 zuerst, übernimmt die Runde den
Zweig unverändert.

### 6.3 Was der Bau von PR 2 anders macht (24.12.2026)

- **Abgleich mit M6 (Otto 24.12.2026):** UI-14 berührt `DownloadDialog.tsx`, `LayerDownload.tsx` und `download.ts`
  nicht. M5-48 PR 2 ändert später `DownloadDialog.tsx` und Leitfaden §2 (Daten mit Key) und baut auf diesem Stand auf.
  Darum steht der Raster-Zweig in einer eigenen Komponente `RasterFileDialog.tsx`, mit eigenem Zustand und der Logik in
  `rasterDownload.ts`. `DownloadDialog.tsx` bekommt nur eine Zeile, die zu ihm verzweigt; der Store bleibt unverändert.
  Der ⚠ von M5-47 sitzt links neben dem Stift, der Platz des Downloads bleibt, wo er ist.
- **`download.ts`** bleibt unverändert. Eine Raster-Ebene öffnet mit dem Knopf der Zeile immer „Download file“
  (Tooltip „Download this file“). Erst der offene Dialog fragt `download.json`, je Eintrag höchstens einmal in 10 min
  (Browser). Bietet es nichts an oder antwortet es nicht, zeigt der Dialog den Link „Download at the provider“.
- **G1 = 2 (Otto 24.12.2026):** Otto wollte G1 = 1 (Angebot schon in der Zeile) nur, wenn `download.json` die Quelle
  nie selbst fragt. Geprüft: Heute fragt es bei einem direkten COG mit Export robots.txt (Crawl-delay), den `HEAD` der
  Fassung und den Kopf der Datei (Drehung, E2). Gespeichert sind weder die Drehung eines direkten COG noch der genaue
  Crawl-delay; der Lauf verwirft nur Hosts über `max_crawl_delay`. Beides zu speichern hieße Migration, Änderung der
  Probe in `discovery` und ein neuer Lauf. Das ist der große Umbau, darum gilt G1 = 2: Das Zeigen einer Ebene fragt
  weder den Server noch die Quelle (Test), die Fragen an die Quelle entstehen erst nach dem Klick.
- **„Whole file“ beim Herausgeber:** Der Browser fragt die Route zuerst ohne der Weiterleitung zu folgen. Erst wenn sie
  weiterleitet, öffnet er sie in einem neuen Tab; die Adresse sieht nur der Browser. So erscheint `409` „The file at the
  source has changed since it was checked“ im Dialog statt als Seite. Die Kopie lädt der Browser direkt als ZIP.
- **Ohne „AOI crop“** steht an seiner Stelle der Grund (Leitfaden §2): „This file can't be cropped to an AOI“ (Gitter),
  „The publisher's server asks to be read slowly, so this file can't be cropped“ (Crawl-delay), „The licence allows the
  original file only“ mit dem Link „Download at the provider“ (K3/K4).
- **Tests:** `rasterDownload.test.ts` (Angebot, Herkunftszeile, Gründe, Antworten der Routen, Merken) und
  `components/RasterFileDialog.test.tsx` (direkt, Kopie, gedreht, K3/K4, leeres und fehlendes Angebot, Knopf der Ebene
  ohne Anfrage). Der Browser-Check
  `raster-layer.cjs` öffnet den Dialog in hell und dunkel bei 1280×800, 1280×360 und 360×740.

---

## 7. Tests

Standardsatz mit Fehlerfällen, fehlerhaften Eingaben und zweckfremder Nutzung. Alles läuft mit synthetischen Dateien,
einem Range-Server auf der Loopback-Adresse (wie `tests/earthx/readers/measure_keyed_cost.py`) und Hosts unter
`example.org`:

- **Lizenz:** K1/K2 mit allen Wegen; K3/K4 nur Link bzw. `403` auf Kopie und Zuschnitt; K4 mit `paid_offer` `404`;
  gemischte Lizenzen nach der engsten. Eine geänderte Klasse in `terms.yaml` wirkt ohne Neustart der Datenbank.
- **Link:** `303` nur bei gleicher Fassung; `409` bei neuer; `404` bei `newer_version`, Weg `convert`, verborgenem,
  gesperrtem Host oder fehlendem Block; `410` beim Grabstein. Kein `endpoint` in JSON, Logs, Fehlertexten; `Location`
  nur bei `303`, mit `no-store` und `no-referrer`. Eine Adresse oder Weiterleitung aus der Anfrage wirkt nie.
- **Zuschnitt:** Pixel gleich der Quelle (bitgleich im Fenster), CRS und Raster der Datei, Maske, `BANDS.txt`, Stil,
  `ATTRIBUTION.txt` mit „modified“ und `{publisher}` ersetzt; AOI außerhalb der Datei `400`, kaputte AOI `400`, zu groß
  `413`, zweiter Zuschnitt am selben Host `429`, Crawl-delay ohne Zuschnitt. Fehler nennen nur die Klasse.
- **Ganze Kopie:** ZIP gestreamt (ohne Länge im Kopf, §4.4), Inhalt bitgleich zur Kopie, Vermerk; über 100 MB nur einer
  zugleich.
- **Wächter:** `test_every_way_paced.py` (der Zuschnitt nutzt die Policy `listed_raster`, kein neuer Weg),
  `test_no_outbound_outside_gateway.py`, `test_module_boundaries.py` mit `lint-imports --config .importlinter`,
  `test_only_two_places_build_an_asset_path`, `test_log_paths_match.py`, `test_plans_layout.py`, Proxy-Test für
  `/rasters`.
- **Frontend:** Dialog je Fall (`DownloadDialog.test.tsx`), Knopf der Ebene (`LayerProviderDownload.test.tsx`), keine
  Literale einer Quelle (`test_frontend_no_dataset_literals`), `npm run lint`, `npx tsc -b`.

Läufe nacheinander: `ruff check backend`, `pytest`, `lint-imports --config .importlinter` (mit `PYTHONPATH=backend`),
im Frontend `npm run lint`, `npx tsc -b --pretty false`.

---

## 8. Prüfblock `a27-download` (F9)

Reale Quellen braucht es für zwei Zahlen: wie viele Anfragen und Sekunden ein Zuschnitt eines echten direkten COG
kostet, und ob die Fassung beim `HEAD` des Klicks zur Fassung des Blocks passt. PR 1 bringt dafür
`python -m earthx.api.listed_raster_download_check --sample 2`. Das Werkzeug läuft im Container des `tiler` mit dessen
Policy und Plätzen; es liest die Datenbank und schreibt nichts. Ausgabe nur Zahlen:

- je Weg (`direct`, `convert`) und Lizenzgruppe (Export ja/nein) die Zahl der Blöcke mit Link, Kopie und Zuschnitt;
- je Stichprobe: Fassung beim `HEAD` gleich (ja/nein), Größenklasse der Datei;
- je Stichprobe drei Zuschnitte um die Mitte (1 024², 4 096², größter unter der Grenze): Status, MB roh, MB von der
  Quelle, Bereichsanfragen, Sekunden;
- je Host die Zahl der Adressen, Plätze und ob ein Crawl-delay gesetzt ist (ja/nein).

Keine URL, Kennung, AOI, Hash, Kopfzeile oder Cookie; `CPL_CURL_VERBOSE` bleibt aus (wie QS-6 §5), und ein Test prüft
die Ausgabe auf solche Muster. Stichproben sind nur Einträge mit Export (K1/K2), je Weg bis zu `--sample`; Hosts heißen
`host <n>`.

Aufruf (PR 1, #611): `scripts/local-check.ps1 -Pr 611 -Name a27-download`. Format und Regeln: `docs/lokale-pruefung.md`.

<!-- local-check:a27-download -->
```powershell
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'download.txt'
Remove-Item -LiteralPath $log -ErrorAction SilentlyContinue
$start = Get-Date
docker compose run --rm --no-deps -T --build tiler python -m earthx.api.listed_raster_download_check --sample 2 2>&1 | Where-Object { "$_" -notmatch 'earthx\.|VSICURL|CPLE_|http' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Prüfung des Downloads endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'download.txt fehlt oder ist leer' }
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Lauf vom 23.12.2026 (Otto):** direkte COG in Ordnung: 1 024² mit 6 Anfragen, etwa 5 MB, 2–4 s; 2 605² mit 16
Anfragen, 8–9 MB, 6–9 s. Die Fassung beim Klick passt und wird gemerkt. Die Grenze von 100 MB für direkte COG bleibt
(F9). Zuschnitt aus der Kopie: `422` mit 0 Anfragen (E1, §4.4). Zweiter Lauf 18:51: `422 (rotated)`, also eine
echte Drehung (E2).

Erwartet: je Weg die Blöcke mit und ohne Export; je direkter Stichprobe „Fassung beim Klick gleich … erste Frage ja,
gemerkt ja“ (gemerkt in unter 0,01 s), „Crawl-delay: nein“ und drei Zuschnitte mit Status `200`, „MB roh“ unter 100,
Anfragen etwa wie in §4.3; je Kopie Zuschnitte mit Status `200` ohne Anfragen an eine Quelle. Je Stichprobe „Drehwinkel: n Grad“ und „Angebot:
…“; bei einem gedrehten Raster „Zuschnitt nein (rotated)“ und Zuschnitte mit `422 (rotated)`. Status `429` heißt: ein
anderer Zuschnitt lief zugleich. Bitte `download.txt` anhängen.

---

## 9. Schnitt und Migration (F8)

| PR | Inhalt | Umfang [A] |
|---|---|---|
| 1 | Backend: `download.json`, `file` (Link und ganze Kopie), Zuschnitt, Vermerk des gelisteten Eintrags, eigener Pool und Plätze, Prüfwerkzeug und Prüfblock, Tests, Nachträge in `adr/0028` §6 und A14 §10b, Log-Zeile | ~450 Zeilen geplant; gebaut siehe PR |
| 2 | Frontend: Leitfaden §2, `download.ts`, `LayerDownload.tsx`, Zweig in `DownloadDialog.tsx`, Tests, Browser-Check | ~300 Zeilen |

- Beide als Draft, gemergt nur von Otto. PR 2 braucht PR 1 auf `main` oder wird darauf gestapelt.
- **Migration:** keine. `export` kommt je Anfrage aus `license_ref` und `terms.yaml` (§2), Größe und Fassung stehen in
  `earthx_display_convert`, `newer_version` gibt es seit 064. Erst F3 = 2 bräuchte ein Schreibrecht des `tiler`, aber
  keine Spalte. 066 bleibt frei; 065 ist für #608 belegt. Brauchte der Bau doch eine, wird die Nummer direkt vor dem
  Merge gegen `main` geprüft.
- **Dokumente mit dem Bau:** `adr/0028` §6 (Nachtrag gelistete Raster), A14 §10b (Download ersetzt den Link zur
  Anbieterseite, wo angeboten), `KLAERUNGEN.md` B8 nur als Hinweis auf die Lockerung der Regel vom 08.12. für den
  direkten COG (Text von Otto), Leitfaden §2.

---

## 10. Risiken und Grenzen

- **Adresse beim Nutzer:** Mit dem Link sieht der Browser die Adresse der Datei. Das ist die Lockerung vom 20.12. Sie
  gilt nur für direkte COG und nur nach der Prüfung beim Klick, und die Adresse steht nur in der Weiterleitung.
- **Fassung beim Zuschnitt:** Ändert sich die Datei zwischen `HEAD` und dem Lesen, liest GDAL Bytes einer neuen
  Fassung. Das Fenster ist so lang wie ein Zuschnitt (höchstens etwa 60 s).
- **Plätze:** Ein langer Zuschnitt hält eine Verbindung zum Host, neben den Plätzen der Kacheln, nie einen von ihnen
  (§4.4). Der Host sieht also bis zu eine Verbindung mehr als die Kacheln allein.
- **Egress:** Ganze Kopien bis 2 GB laufen über die Plattform. Eine Grenze je Tag gibt es nicht; die Zahl der
  Downloads zeigt erst der Betrieb.
- **Schätzung:** Die Zahlen in §4.3 sind abgeleitet. Weicht der Prüfblock stark ab, passt der Bau die Grenze für direkte
  COG an und fragt nach.

---

## 11. Fragen an Otto

*Antworten von Otto, 23.12.2026: F1 = 1, F2 = 1, F3 = 1, F4 = 2, F5 = 1, F6 = 1, F7 = 1, F8 = 1, F9 = 1.*

- *F3, Bedingung: Das Ergebnis des `HEAD` beim Klick wird je Block kurz gemerkt (10 min), damit wiederholte Klicks die
  Quelle nicht erneut fragen; die Adresse steht nur in der Weiterleitung, nie in einem Log (§3.2).*
- *F4 = 2: Zuschnitt aus direkten COG vorerst höchstens 100 MB roh, aus Kopien 500 MB, jeweils geschätzt 60 s; die
  Grenze für direkte COG wird nach den Zahlen von `a27-download` angepasst (F9). Bedingung: Zuschnitte laufen getrennt
  vom Kachelweg (eigener begrenzter Pool) mit einer festen Obergrenze im ganzen System (2 zugleich), zusätzlich zu
  höchstens 1 je Host und Adresse (F5); Kacheln warten nie auf einen Zuschnitt; ein Test dazu (§4.2).*
- *F7: Die neuen Begriffe zuerst in `docs/ui/leitfaden.md` §2, Oberflächentexte englisch.*
- *F8: PR 2 (Frontend) erst nach dem Merge von PR 1; Otto gleicht die Berührungspunkte aus §6.2 vorher mit dem M6-Chat
  ab.*
- *F9: `a27-download` mit PR 1; Ausgabe nur Zahlen, ohne URLs, IDs, Hashes, Cookies und ohne Rohlog von curl.*

**F1 — Welche Klassen bekommen welchen Weg (§2)?**
1. Link zur Originaldatei für K1–K4 (jede Klasse mit gezeigtem Raster); Kopie und Zuschnitt über EarthX nur K1/K2
   (`export`), K3/K4 sonst „Download at the provider“ **(Empfehlung)**: folgt B11 (Link schon im Katalog erlaubt) und
   `adr/0039` F7, F8, F12
2. Alles nur für K1/K2; K3/K4 behalten nur „Download at the provider“
3. Wie 1, dazu der Zuschnitt für K3 unter derselben Lizenz (bei Vektoren in F12 nicht gewählt)

**F2 — Wie kommt die Adresse der Originaldatei zum Browser (§3.1)?**
1. Weiterleitung `303` von `GET /rasters/{id}/file` erst beim Klick, nach der Prüfung, mit `no-store` und
   `no-referrer` **(Empfehlung)**: Die Adresse steht in keiner JSON-Antwort und keinem Log
2. `download.json` nennt die Adresse, das Frontend verlinkt sie

**F3 — Eigene Prüfung beim Klick und neue Fassung (§3.2)?**
1. `HEAD` über `gateway` je Klick, Fassung wie die Probe; bei Abweichung `409` und „Download at the provider“, nichts
   schreiben, der nächste Lauf verbirgt den Block **(Empfehlung)**
2. Wie 1, dazu schreibt der `tiler` sofort `note_newer` und verbirgt den Block (Schreibrecht auf
   `earthx_display_convert`)
3. Keine Prüfung beim Klick; es gilt nur `RASTER_READY` mit der Nachprüfung je 7 Tage

**F4 — Grenzen des Zuschnitts (§4.2)?**
1. Wie voller Einträge: 500 MB roh, geschätzt 60 s, über 100 MB einer zugleich je Prozess; kein Export-Job
   **(Empfehlung)**
2. Für direkte COG enger (100 MB roh), für Kopien wie 1
3. Zuschnitt nur aus Kopien, nie direkt an der Quelle

**F5 — Takt und Plätze beim Zuschnitt direkter COG (§4.3)?**
1. Höchstens ein Zuschnitt je Host und Adresse zugleich; bei einem Crawl-delay über 0 kein Zuschnitt, nur die ganze
   Datei beim Herausgeber **(Empfehlung)**
2. Wie die Kacheln: nur die Plätze, kein Unterschied für Crawl-delay
3. Zuschnitt mit Abstand je Anfrage nach Crawl-delay über einen Opener wie `readers/keyed.py` (deutlich größer, eigener
   PR)

**F6 — Ganze Kopie über EarthX (§4.1)?**
1. ZIP mit Kopie, Vermerk, `BANDS.txt` und Stil, gestreamt aus dem Objektspeicher, für jede Kopie bis 2 GB, über 100 MB
   einer zugleich je Prozess **(Empfehlung)**
2. Wie 1, aber nur bis 500 MB; größere Kopien nur als Zuschnitt
3. Keine ganze Kopie; nur Zuschnitt und „Download at the provider“

**F7 — Wörter im Frontend (§6.1)?**
1. Titel „Download file“, Wahl „Whole file“ / „AOI crop“, Herkunft „From the publisher, unchanged“ bzw. „From
   EarthX, … — marked as modified“ **(Empfehlung)**
2. Wie bei Szenen: „Download crop“ / „Download whole file“ als zwei Knöpfe ohne Segment
3. andere Wörter

**F8 — Schnitt (§9)?**
1. Zwei PRs: PR 1 Backend mit Prüfwerkzeug, PR 2 Frontend; keine Migration **(Empfehlung)**
2. Ein PR mit beidem (~750 Zeilen)

**F9 — Prüfblock (§8)?**
1. Ja, `a27-download` mit PR 1, nach dem Merge bei dir; die Grenze für direkte COG passt der Bau danach an
   **(Empfehlung)**
2. Kein Prüfblock; es reichen die lokalen Messungen gegen synthetische Dateien

**F10 — Zuschnitte bei mehreren Instanzen des `tiler` (§4.4, im Bau gefunden)?** Heute läuft eine Instanz; die Grenzen
gelten je Prozess.
1. So lassen: je Instanz einer je Host und Adresse, Warnung beim Start, wenn die Grenze kleiner ist als die Zahl der
   Instanzen; geteilte Plätze erst, wenn mehr als eine Instanz läuft **(Empfehlung)**
2. Bei mehr als einer Instanz keinen Zuschnitt eines direkten COG
3. Geteilte Plätze in Postgres wie der Takt der Läufe (M6-26), schon jetzt

*Antwort Otto 23.12.2026: F10 = 1, Warnung beim Start; vorher prüfen, ob `gateway` die Plätze schon über Postgres
teilt. Ergebnis (§4.4): nein, nicht für die Wege des `tiler`. Deshalb läuft der `tiler` erst mit geteilten Plätzen
(Option 3) in mehreren Instanzen, und das steht in der Warnung. Umfang: so lassen.*
