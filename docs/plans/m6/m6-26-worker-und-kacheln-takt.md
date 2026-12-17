# M6-26 — Aufträge des `worker` und Kachelroute an `hosts.yaml` und Takt je Adresse

**Stand:** 17.12.2026, **Fassung 2:** Antworten Otto F1–F8 = 1 (§7a); neu §3a (Herkunft der Werte in `hosts.yaml`) und Frage F9 (offen). Fassung 1 war der Plan mit F1–F8. Weiter kein Code. **Aufgabe:** M6-26 (= QS-2), Auftrag Otto vom 17.12.2026. **Stufe B**, höchstens zwei Bau-PRs auf `claude/`-Branches; dieser Draft-PR ist nur der Plan ([#567](https://github.com/oscipal/earthX/pull/567)).

**Bau erst nach dem Merge von M6-30 PR 2** (V3, V4, V5): Beide ändern den Weg zum Koordinator (`catalog/source_hosts.py`, Migrationen 053/054, `source_guard.yaml`) und `gateway`. Bis dahin bleibt es bei diesem Plan; die Antworten auf §7 kann Otto vorher geben.

**Grundlage:** `docs/plans/querschnitt/takt-je-adresse.md` §1.1, §3.3, §3.7 (F7), §12 (QS-1a #543, QS-1b #545, Abschnitt „QS-2“ und Backlog); `docs/plans/m6/m6-11-ausgehende-ip.md` §7c, §9; `docs/plans/m6/m6-29-harvest-ohne-scan.md` §1.2, §1.5 (F12); `docs/plans/m6/m6-30-harvest-ohne-scan-muster.md` §1.4, §2.1, §2.8 (F5 = 1, Schnittstelle `earthx_source_count`), §7a; `docs/plans/m5/m5-37-zeiger-je-host.md` (Takt des Pyramidenbaus über den Aufseher); `docs/plans/anzeige/a4-vektor.md` §6, `a4b-a12c-vektoren.md`, `a14-raster-dateien.md` (Regel `crawl_delay`); `backend/catalog/hosts.yaml`; `docs/lokale-pruefung.md`; `architekturplan.md` 3.1; `KLAERUNGEN.md` B8, B9, B13.

**Code gelesen [P]:** `backend/earthx/gateway/` (`client.py`, `coordinator.py`, `guard.py`, `slots.py`, `gdal.py`, `policy.py`), `backend/earthx/readers/` (`access.py`, `limits.py`, `cog.py`, `zarr_reader.py`, `failures.py`), `backend/earthx/processing/` (`core.py`, `mosaic.py`, `export.py`, `source.py`, `tile.py`, `overview.py`, `overview_build.py`, `plan.py`), `backend/earthx/jobs/` (`child.py`, `worker.py`, `overview_child.py`, `overview_builder.py`, `display_import.py`, `display_convert.py`, `source_hosts.py`, `submit.py`, `queue.py`, `config.py`, `main.py`), `backend/earthx/api/` (`dependencies.py`, `tiler.py`, `pass_filter.py`, `aoi_cloud_filter.py`, `map_image_route.py`), `backend/earthx/catalog/` (`hosts.py`, `registry.py`), Migrationen 006, 022, 023, 053, `deploy/proxy/about/crawler.html`, `frontend/src/components/ProcessingPanel.tsx`, `frontend/src/processingStore.ts`, `docker-compose.yml`, `compose.prod.yaml`.

**Grenzen:** keine Anfrage an eine Quelle (`adr/0002`), kein Code. Keine Adresse, kein exakter AOI, keine Kennung. Keine Änderung an `.github/`, `CLAUDE.md`, `.claude/`.

**Belegstufen** wie in M6-30: **P** im Repo gelesen, **M** in der Sitzung gemessen, **O** Angabe Otto, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Befund Aufträge [P]:** Läufe der Nutzer (Ausschnitt, Berechnung, Mosaik, Export) lesen über GDAL (`/vsicurl/`) und für Zarr über einen `Gateway` im Kind, beides ohne Platz je Host, ohne Abstand, ohne Unterbrecher und ohne Postgres. Grenze ist allein die Warteschlange: höchstens 2 laufende Läufe je Host und 4 insgesamt (Migration 006). Pyramidenbau sowie Download- und Wandel-Aufträge der Anzeige nehmen ihren Takt schon beim Aufseher aus Postgres (M5-37), die Anzeige-Aufträge aber mit festen Werten (1 Verbindung, 1 s), die eine strengere Zeile in `hosts.yaml` übergehen. Kein Auftrag zählt Fehlversuche für den Schutzschalter von M6-30.
2. **Befund Kachelroute [P]:** Jeder Host, den `tiler` und `api` für Kacheln, Suche und Wolkenfilter lesen, hat eine eigene Zeile in `hosts.yaml` (Pflicht laut `registry.py`), und Hosts mit Zeile werden nie nach Adresse gruppiert (Takt je Adresse §3.3). `group_by_address` in `policy_from_registry` zu setzen ändert heute **nichts**. Es lohnt sich trotzdem als Vorbereitung, wenn dabei die Reihenfolge der Plätze in `processing/tile.py`, `api/pass_filter.py` und `api/aoi_cloud_filter.py` richtig wird (§2.6, F6).
3. **Vorschlag:** Das Kind eines Laufs fragt vor jedem Lesevorgang über die Leitung den Aufseher um den Takt seines Hosts und rechnet danach die gezählten GDAL-Anfragen ab. Das ist das Muster des Pyramidenbaus (M5-37), jetzt je Lesevorgang statt je Datei. Der Aufseher nimmt Plätze, Abstand und Unterbrecher aus `hosts.yaml` über die Funktionen der Migration 022 und zählt Fehlversuche über `earthx_source_count('out:failed', …)` der Migration 053 mit, ohne vom Schalter gebremst zu werden (M6-30 F5 = 1). Das Kind kennt weiter keine Datenbank (B9).
4. **Nutzerwirkung [A]:** Sentinel-2, Copernicus DEM, WorldCover und Sentinel-1 liegen auf S3 mit 32 Verbindungen und ohne Abstand: Dort ändert sich praktisch nichts. Spürbar wird es auf `data.geo.admin.ch` und `data.bev.gv.at` (1 s Abstand): Ein Ausschnitt über 100 km² swissALTI3D braucht mindestens 5–13 min statt Sekunden, über 400 km² rund 20–45 min. Ohne Anpassung der Schätzung endet das in `runtime_exceeded` (Grenze 600 s). Vorschlag: Die Schätzung rechnet den Takt ein. Nutzer sehen ihn dann in der Dauer, die das Panel schon zeigt, ohne neuen Text (§3, F3). Die 1 s beider Hosts ist eigene Vorsicht, keine Vorgabe der Anbieter (§3a); F9 schlägt 0,25 s bzw. 0,5 s vor.
5. **Schnitt:** PR 1 Aufträge (Leitung, Aufseher, Grenzen aus `hosts.yaml` für alle Kinder, Fehlversuche, Schätzung). PR 2 Adresse für die Anzeige-Aufträge und Kachelroute (Gruppierung, Reihenfolge der Plätze, Verklemmungstest).
6. **Folge:** Mit PR 2 halten Anzeige-Aufträge `Crawl-delay` über alle Instanzen. Danach kann A4b Hosts mit längerem Abstand (heute Notiz `crawl_delay` ab 1 s) für Vektor- und Raster-Kopien freigeben (§8).

## 1. Ist-Zustand [P]

### 1.1 Lesewege des `worker`

| Auftrag | Kind | liest über | Grenze je Host | Abstand | Unterbrecher | Postgres | Fehlversuche für `out:failed` |
|---|---|---|---|---|---|---|---|
| **Lauf**: Ausschnitt, Berechnung, Mosaik (`processing.run`, `core.py`, `mosaic.py`) | `jobs/child.py` | `access.resolve.open_asset_ref` → `readers.cog.asset_path` (`check_url`) → `CogReader` → GDAL `/vsicurl/` | keine im Lauf (`readers.limits.read_slot` zählt nichts, weil der `worker` `limit_reads` nie setzt); Warteschlange: höchstens 2 Läufe je Host, 4 insgesamt (`earthx_job_limits`, `queue.py`) | keiner | keiner | nein | nein |
| **Export** (`export.py`, Ausgabe `crop`) | `jobs/child.py` | wie Lauf | wie Lauf | keiner | keiner | nein | nein |
| **Lauf auf Zarr** (`processing/source.py` → `ZarrReader`) | `jobs/child.py` | `Gateway` (httpx) im Kind über `shared_gateway`, ohne Koordinator und ohne `ReadSlots`; ein Schlüssel = eine Anfrage | Vorgabe der `Policy` (6), nur in diesem Prozess | keiner (Pyramiden ausgenommen) | nur im Objekt des Kinds | nein | nein |
| **Pyramidenbau** (`overview_build`, M5-37) | `jobs/overview_child.py` | GDAL; `PipePacer`: `("pace", host)` vor jeder Datei, `("account", host, requests, failed, retry_after)` danach | Zeile von `hosts.yaml` | Zeile, sonst 0,25 s | ja (022) | Aufseher (`TurnKeeper`) | nein |
| **Anzeige: Vektor-Import** (A4, `display_import.py`) | `display_child.py` | `readers/vector_source.py` über `Gateway` im Kind (mit `robots.txt`, `Crawl-delay` nur im Kind) | **fest 1** (`HostTurns(1, SPACING_S)`) | **fest 1 s**, auch wo `hosts.yaml` mehr verlangt | ja | Aufseher | nein |
| **Anzeige: Raster-Kopie** (A14, `display_convert.py`) | `raster_child.py` | `Gateway`-Download und GDAL in place | **fest 1** | **fest 1 s** | ja | Aufseher | nein |

**Was daraus folgt:**

- **An `gateway` vorbei** geht keine Anfrage: Grep über `processing/`, `readers/`, `access/` und `jobs/` findet kein `httpx`, `requests`, `urllib` oder `fsspec` außerhalb von `gateway`. Jede Adresse eines Laufs passiert `check_url`; GDAL löst danach aber selbst auf und folgt Weiterleitungen selbst. Das ist die bekannte Grenze aus B8 und `gateway/gdal.py`, nicht neu.
- **Ohne Takt** sind alle Läufe und Exporte. Die 6 Verbindungen, die die Infoseite nennt (`data-from="jobs.connections"`), sind die Vorgabe der `Policy`; GDAL zählt sie nicht. Tatsächlich liest ein Lauf seine Blöcke nacheinander im Hauptthread, und GDAL holt die Bereiche eines Blocks mit `GDAL_HTTP_MULTIRANGE=YES` parallel (`gateway/gdal.py`; ein Pool im Lesepfad nur in `access/aoi_clouds.py`, den nur `api` nutzt).
- **`timeout_s` aus `hosts.yaml`** gilt nicht für GDAL: `read_access_for` baut eine `Policy` mit den Vorgaben (Aufbau 5 s, Lesen 15 s). Bei `data.bev.gv.at` (30 s) betrifft das nur Dateien; die 30 s galten dem Feed.
- **Anzeige-Aufträge übergehen strengere Zeilen:** Liegt eine gelistete Datei auf einem Host mit Zeile und längerem Abstand (z. B. `dataset.api.hub.geosphere.at`, 16 s), schiebt der Auftrag den Zeiger nur um 1 s weiter. Der Abstand der Zeile hält dann nur zwischen Anfragen, die selbst 16 s nehmen.
- **Keine Adresse:** Kein Auftrag gruppiert. Für Läufe ist das ohne Folge (alle Hosts haben eine Zeile, §1.2). Für Anzeige-Aufträge auf gelisteten Hosts ist es die Lücke aus Takt je Adresse §3.7: Harvest und Import derselben Gemeinde-Adresse teilen sich heute keinen Takt.
- **Fehlversuche:** Die Gründe kennt das Kind. Für GDAL stehen sie nur im Text der Meldung (`readers/failures.py` macht aus „CURL error: Operation timed out“ `source_timeout`), für den `Gateway` im Kind als `gateway_error`. Der Aufseher erfährt bei Pyramide und Anzeige nur `failed`. Läufe melden gar nichts.
- **Laufzeit:** `max_seconds = max(600, 2 × Schätzung)` (`jobs/submit.py`). Die Schätzung (`processing/plan.py: estimate`) liest nichts und kennt keinen Abstand je Host. Überschreitung → `runtime_exceeded`, ohne zweiten Versuch. `source_timeout`, `source_5xx` und `lease_lost` werden wiederholt (30 s, doppelt je Versuch, höchstens 3 Versuche).

### 1.2 `tiler` und `api`

| Weg | Politik | Plätze | Abstand | geteilt | Adresse |
|---|---|---|---|---|---|
| Kacheln, AOI-Zuschnitt zur Anzeige, Mosaik-Kacheln (`api/tiler.py`, `processing/tile.py`) | `policy_from_registry`: Allowlist aus der Registry, Verbindungen aus `hosts.yaml` geteilt durch `EARTHX_SOURCE_INSTANCES` | `ReadSlots` je Prozess (`limit_reads`), je Datei von Öffnen bis Schließen | keiner (G3, M5-36) | nur im Prozess | `group_by_address` nicht gesetzt; der GDAL-Weg reicht die Adresse seit QS-1b durch (F16) |
| Suche, Wolkenfilter, Überflugfilter (`api`, `pass_filter.py`, `aoi_cloud_filter.py`) | dieselbe | `ReadSlots.slot(host)` ohne Adresse | keiner | im Prozess | nein |
| Kartenbilder und Klick (`map_image_route.py`, `readers/mapimage.py`) | `map_image_policy` | Postgres | Abfrage 1 s | Postgres | **ja** (QS-1b) |

- **Alle Hosts der vollen Einträge haben eine Zeile** (`registry.py`: „Every host an entry … reads from has its limits in hosts.yaml“). `address_separate_of` nimmt jeden Host mit Zeile und seine Subdomains von der Gruppierung aus (Takt je Adresse §3.3 Regel 2). In `policy_from_registry` gruppiert damit auch mit `group_by_address=True` **kein** Host. Nach Ottos Hinweis (M6-30 §7a b) fällt WMS ganz aus der Plattform. Die Kachelroute liest dann nur noch volle Einträge, bis der `tiler` einmal gelistete Raster direkt liest (A14 sieht heute die Kopie vor).
- **Reihenfolge der Plätze** (Takt je Adresse §12, QS-2), wirksam erst mit einer Gruppierung:
  - `processing/tile.py`, `OperatorTileReader._scene`: Ab der zweiten Szene öffnet `Source.open` die Dateien einer Szene nacheinander, und jeder `CogReader` nimmt `read_slot(host, address)`. Eine zweite Datei auf einem anderen Host derselben Adresse nimmt den Platz ihres Hosts, während der Kontext die Adresse schon hält. Die Regel „erst alle Hosts, dann alle Adressen“ ist verletzt, zwei Kacheln können aufeinander warten.
  - `pass_filter.py` und `aoi_cloud_filter.py` nehmen `self._slots.slot(host)` ohne Adresse. Jeder Thread hält höchstens einen Platz, also ohne Verklemmung, aber auch ohne Adresse.

## 2. Vorschlag

### 2.1 Takt je Lesevorgang über die Leitung (Läufe und Exporte)

- **Wo:** ein Haken in `readers/limits.py` neben `read_slot`, gesetzt nur im Kind eines Laufs (`jobs/child.py`), wie `limit_reads` im `tiler`: `read_turn(path)` als Kontext um **jeden Lesevorgang** einer entfernten Datei. Gemeint sind das Öffnen (`CogReader._open`: Größe und Kopf), jeder `read` eines Fensters (`core.py`, `mosaic.py`, `export.py`) und jede Anfrage des `ZarrReader`. Ohne gesetzten Haken (`tiler`, `runner`, Tests) tut er nichts.
- **Was er tut:** `("pace", host)` an den Aufseher, warten auf `("go",)`, lesen unter `counting_gdal_lines(own_thread_only=True)`, dann `("account", host, requests, failed, retry_after, kind)`. `kind` ist die Fehlerart nach M6-30 V1 oder `None` (F4). Das ist das Protokoll von `overview_child.PipePacer`, ergänzt um `kind`.
- **Warum je Lesevorgang und nicht je Datei:** Ein Lauf hält alle Dateien bis zum Ende offen (`ExitStack`). Ein Platz von Öffnen bis Schließen hielte bei einem Mosaik dutzende Plätze und stünde an einem Host mit 6 Verbindungen still. Die Blöcke liest der Lauf nacheinander im Hauptthread, also ist immer genau **ein** Takt unterwegs. Das passt zum `TurnKeeper` (ein Takt zugleich) ohne Umbau.
- **GDAL zählen:** wie im Pyramidenbau `CPL_DEBUG=ON` für den Lauf und `counting_gdal_lines`. Die Zeilen gehen nur an den Zähler, nie ins Log (`gateway/gdal.py`).
- **B9 bleibt:** Das Kind kennt keine Datenbank. `processing` importiert nicht `gateway` (der Haken liegt in `readers`). `jobs/child.py` setzt den Haken mit einem Objekt, das nur die Leitung kennt.

### 2.2 Aufseher: Grenzen aus `hosts.yaml` für alle Kinder

- `jobs/main.py` gibt dem Aufseher die Grenzen **aller** Hosts aus `hosts.yaml` als einfache Daten (wie `pyramid_source_limits`, neu `source_turn_limits` in `processing`): Verbindungen und Abstand. Fehlt `interval_s`, heißt das 0 für Läufe (Pyramiden behalten 0,25 s). Dazu die Werte von `failed_connects` aus `source_guard.yaml`.
- Der Rahmen von `overview_builder._turn` (Nachrichten lesen, `step`, Herzschlag) wandert in eine gemeinsame Hilfe für alle Kinder. `worker.py._take` nimmt `pace` und `account` an wie `progress`. Der `TurnKeeper` bekommt für Läufe eine eigene Wartegrenze (F2) statt `BUILD_MAX_WAIT_S` (2 h).
- **Fehlversuche:** Bei `account` mit `kind` aus `connect_timeout`, `refused`, `unreachable` ruft der Aufseher `earthx_source_count('out:failed', NULL, window, max, pause)` (053). Zählt der Schalter dabei über die Grenze, schreibt er wie `gateway` die Zeile `source guard tripped`. Er fragt nie `earthx_source_admit`: Aufträge werden vom Schalter nicht gebremst (M6-30 F5 = 1). Das gilt für Läufe, Pyramidenbau und Anzeige-Aufträge.
- **Anzeige-Aufträge (PR 1):** Grenze = strengere aus Zeile und Vorgabe der Anzeige (`min(connections, 1)`, `max(interval_s, 1 s)`), statt immer 1/1 s.

### 2.3 Warten, Pause, Fehlerart (F2)

- Der Takt wird abgewartet, solange die Laufzeit reicht. Ein Lauf wartet nie über seine Restlaufzeit hinaus.
- Ruht der Host (Unterbrecher, auch von Harvest oder einem anderen Lauf ausgelöst) länger als die Restlaufzeit, endet der Lauf mit **`source_timeout`**: bekannte Art, wird wiederholt (30 s, 60 s, …), kein neuer Text. Die Pause dauert 5 bis 60 min. Bei längeren Pausen braucht es den dritten Versuch oder einen neuen Auftrag.
- Platz und Abstand werden mit **allen** Prozessen geteilt, die denselben Host fragen: Harvest (Takt, `materialize`), Pyramidenbau, andere Läufe. Ein Lauf auf `data.geo.admin.ch` während des Harvest teilt sich 1 Anfrage je Sekunde mit ihm.

### 2.4 Schätzung und Laufzeitgrenze (F3)

- `processing.plan.estimate` rechnet einen Anteil für den Takt ein: Anfragen ≈ Dateien × 2 (Öffnen) + Fenster je Datei × 1. Das mal `interval_s` des Hosts ergibt Sekunden; bei S3 ist der Anteil 0. Dafür braucht `estimate` die Abstände je Host (aus `catalog.hosts`, wie `overview_build`).
- `max_seconds` bleibt `max(600, 2 × Schätzung)` und wächst damit mit dem Takt.
- **Sichtbar für Nutzer ohne neuen Text:** Das Processing-Panel zeigt die Schätzung schon („about … MP, … MB, *Dauer*, … units“, `ProcessingPanel.tsx`). Die Dauer wird länger, mehr nicht. Bei einem Abbruch bleibt der bekannte Text für `runtime_exceeded`.
- Die Startwerte (2 je Datei, 1 je Fenster) sind eine Annahme [A]. Sie werden mit der Log-Zeile aus §2.7 und Ottos Prüflauf nach PR 1 nachgestellt.
- **Kein Abbruch wegen des Takts (Auflage Otto zu F3, 17.12.2026):** Die Schätzung allein reicht dafür nicht, weil sich bis zu 2 Läufe (Warteschlange), der Harvest und ein Pyramidenbau denselben Abstand teilen. Deshalb verlängert der Aufseher die Frist eines Laufs um die Zeit, die er über den geschätzten Anteil hinaus auf Takte gewartet hat, höchstens bis zum Vierfachen von `max_seconds`. `runtime_exceeded` bleibt damit für Läufe, die selbst zu lange rechnen. Ruht der Host länger, als die verlängerte Frist reicht, gilt F2 (`source_timeout`, wird wiederholt). Diese Präzisierung gilt bis zu Ottos Widerspruch.

### 2.5 Adresse für Anzeige-Aufträge (PR 2)

- Das Kind kennt die Adresse aus `check_url` (`AssetPath.source_address()` bzw. der Prüfung im `Gateway`). Für einen Host, den die Politik gruppiert (gelistet, ohne Zeile, nicht in `address_separate`), schickt es `("pace", host, address)`. Die Adresse geht nur über die Leitung und nie in eine Zeile des Logs.
- Der `TurnKeeper` nimmt dann wie `gateway` (Takt je Adresse §3.1, F17): Platz des Hosts, Platz von `addr:<adresse>`, Takte im Wechsel, Adresse zuerst. Der Bericht an den Unterbrecher der Adresse folgt den Regeln von §3.4 dort (nur Fehler des Servers). Die Funktionen der 022 nehmen den Schlüssel unverändert, eine Migration ist nicht nötig.
- **`Crawl-delay`:** Das Kind schickt den `Crawl-delay` seines Hosts (aus `robots.txt` des `Gateway` im Kind, höchstens 30 s) mit. Der Aufseher nimmt `max(Abstand, Crawl-delay)` als Abstand des Hosts, für alle Instanzen.
- Läufe und Pyramiden schicken keine Adresse (alle Hosts mit Zeile).

### 2.6 Kachelroute (F6)

- `policy_from_registry` setzt `group_by_address=True` und `address_separate = address_separate_of(host_limits)`. Heute gruppiert das keinen Host (§1.2); ein Test hält fest, dass Kacheln voller Einträge unverändert je Host zählen.
- `processing/tile.py`: Szenen ab der zweiten öffnen ihre Dateien `uncounted` und lesen unter `read_slots(places)`, wie die erste Szene. Dann gilt „erst alle Hosts, dann alle Adressen, sortiert“ auch dort.
- `pass_filter.py`, `aoi_cloud_filter.py`: `ReadSlots.slot(host, address)` mit der Adresse aus `asset_path`.
- Verklemmungstest aus dem Backlog von Takt je Adresse: `read_slots` mit gegenläufigen Reihenfolgen von Host und Adresse in zwei Threads, mit Frist.
- **Kein Abstand für Kacheln** (G3 bleibt). Kacheln bleiben im Prozess (`ReadSlots`), ohne Postgres und ohne Unterbrecher.

### 2.7 Log

- Je Lauf eine Zeile beim Ende: `source turns` mit `host`, `requests`, `waited_s` (ganze Sekunden) und `turns`. Kein AOI, keine Adresse, keine Datei. Daraus stellt Otto die Startwerte von §2.4 nach.
- `source host paused` und `source guard tripped` wie bisher (Aufseher bzw. Schalter).

### 2.8 Was sich nicht ändert

- Allowlist und `check_url` je Adresse, `robots.txt`-Regeln, die Grenzen der Warteschlange (2 je Host, 4 gesamt).
- Kacheln und Suche ohne Abstand, Ergebnisse aus dem eigenen Speicher ohne Takt (adr/0015 §14c).
- `gateway` bleibt ohne Datenbank, `processing` ohne `gateway`, das Kind ohne Datenbank (B8, B9; Importregeln unverändert).

## 3. Auswirkung auf Nutzer [A]

Untergrenze des Takts eines Laufs, der **allein** am Host liest: Anfragen × Abstand. Anfragen je Datei 3–6 (Öffnen mit Größe und Kopf, dann Fenster; nicht gemessen, §6 und §2.7 liefern Zahlen). Mit Harvest oder einem zweiten Lauf am selben Host wird es entsprechend länger.

| Auftrag | Host (`hosts.yaml`) | heute | mit M6-26 | Timeout-Gefahr |
|---|---|---|---|---|
| Sentinel-2-Ausschnitt, ein Datum | `e84-earth-search-sentinel-data.s3…` (32, kein Abstand) | ohne Takt; höchstens 2 Läufe je Host | ein Takt je Lesevorgang über Postgres: rund 5 Anweisungen von ~1 ms; kein Warten auf Abstand | keine |
| Sentinel-2-Mosaik, 10–30 Szenen | dasselbe | dasselbe | dasselbe; Plätze reichen (32 > 2 Läufe) | keine; neu: ruht der Bucket nach 3 Fehlversuchen (5 min), wartet der Lauf bzw. endet als `source_timeout` und wird wiederholt |
| Copernicus DEM, WorldCover, Sentinel-1 | S3 (32, kein Abstand) | wie oben | wie oben | keine |
| swissALTI3D, 10 km² (≈ 10–20 Kacheln zu 1 km²) | `data.geo.admin.ch` (6, 1 s) | Sekunden | **+0,5–2 min** | keine |
| swissALTI3D, 100 km² (≈ 100–130 Kacheln) | dasselbe | Sekunden bis 1 min | **+5–13 min** | **ja** ohne F3 (Grenze 600 s) |
| swissALTI3D, 400 km² (≈ 400–450 Kacheln) | dasselbe | ~1–3 min | **+20–45 min** | **ja** ohne F3 |
| MeteoSwiss-Tagesraster, viele Tage (ein Datum je Datei) | `data.geo.admin.ch` | Sekunden je Datum | **+3–6 s je Datum**; 1 Jahr ≈ 18–36 min | **ja** ohne F3 |
| BEV ALS-DGM 1 m, 10 × 10 km | `data.bev.gv.at` (6, 1 s) | Dateiaufteilung nicht geprüft; bei großen COG rund 100 Fenster | **+2–7 min** | möglich ohne F3 |
| Export (ZIP) dieser Hosts | wie Ausschnitt | wie Ausschnitt | wie Ausschnitt | wie Ausschnitt |
| Kacheln, Suche, Wolkenfilter | alle | ohne Abstand | **unverändert** (G3; Gruppierung wirkungslos, §1.2) | keine |
| Vektor-Import, Raster-Kopie (Anzeige) | gelistete Hosts | 1 Verbindung, 1 s | Adresse und `Crawl-delay` über alle Instanzen: an geteilten Adressen langsamer | keine für Nutzer: Imports laufen im Hintergrund |

**Wie Nutzer es sehen (Vorschlag, ohne neuen Text):** die längere Dauer in der Schätzung im Panel (F3). Während des Wartens bleibt der Fortschrittsbalken stehen, der Auftrag ist `running`. Endet ein Lauf, weil der Host ruht, sieht der Nutzer `source_timeout` mit dem bekannten Titel, und der Lauf wird wiederholt. Ein eigener Hinweis „wartet auf die Quelle“ wäre neuer Text im Frontend und ist nicht vorgeschlagen.

## 3a. Herkunft der Werte in `hosts.yaml` für `data.geo.admin.ch` und `data.bev.gv.at` [P]

**Ergebnis: Beide Abstände (1 s) und beide Verbindungszahlen (6) sind eigene Vorsicht der Plattform. Keiner stammt aus einer Vorgabe von swisstopo oder BEV.**

| Host | Wert | Quelle | Entscheid |
|---|---|---|---|
| `data.geo.admin.ch` | 6 Verbindungen | Vorgabe der Plattform (`adr/0005` §6), nicht des Anbieters | M5-36 G2 = 1 (Otto, 16.11.2026, [#360](https://github.com/oscipal/earthX/pull/360)) |
| `data.geo.admin.ch` | `interval_s` 1.0 | Vorschlag „1 s“ für das **Blättern der STAC-API** in `materialize` (M5-08 §4.2: „rund 17 min für 1 000 Seiten“), begründet mit Fair Use der FSDI. `adr/0023` §3.1: „Die Limits wurden zum 05.01.2025 geändert. Zahlen sind nicht belegt [S]“; swisstopo kann bei übermäßiger Nutzung einschränken. Den festen Wert aus `materialize` (`ENDPOINT_INTERVALS_S`) übernahm M5-36 unverändert in `hosts.yaml` | M5-08 (Plan [#314](https://github.com/oscipal/earthX/pull/314)), M5-36 G2 = 1 |
| `data.bev.gv.at` | 6 Verbindungen, `interval_s` 1.0 | „wie die FSDI“ (M5-09 F3 = 1, §9); Begründung: ein Apache-Server ohne CDN für Feeds und Dateien, `no-cache` (M5-09 §2.4, R3 [M]) | M5-09 (Otto, 16.11.2026, [#362](https://github.com/oscipal/earthX/pull/362)) |
| `data.bev.gv.at` | `timeout_s` 30 | Dienst-Feed brauchte 13,8 s im ersten Live-Smoke (Otto, 28.11.2026) | Kommentar in `hosts.yaml` |

**Was dazu gehört [P, M]:**

- **Für Dateien der FSDI gibt es schon einen entschiedenen Wert:** `adr/0032` F4 (Otto, 11.11.2026): **0,25 s je Host** (höchstens 4 Anfragen je Sekunde) für den Pyramidenbau, mit derselben Begründung (Fair Use der FSDI). Seit M5-37 nimmt `pyramid_source_limits` aber den Wert aus `hosts.yaml`, wo er gesetzt ist, und das sind 1 s. Der Bau von swissALTI3D braucht damit nach der Rechnung von `adr/0032` §8.1 (45 000–90 000 Anfragen) rund 12,5–25 h statt 3,1–6,3 h [A aus P]. Ob das bemerkt und gewollt war, steht in keinem Dokument.
- **Die Dateien der FSDI kommen aus S3 hinter CloudFront** (`server: AmazonS3`, `via: … cloudfront.net`, `Cache-Control: max-age=7200`; `adr/0023` §3.1 [M]). Die STAC-API läuft über denselben Host. Ein Abstand je Host trifft beide.
- **BEV:** Dateien sind 50-km-Kacheln (0,09–8,15 GB, COG, Blöcke 512²); kalt rund 0,7 s je Datei, ein Server ohne CDN (M5-09 §2.4, §4 [M]).

**Wirkung je Wert [A]** (Anfragen je swissALTI3D-Datei 3–6; ein BEV-Ausschnitt von 20 × 20 km zu 1 m liest 1–4 Dateien und rund 400 Fenster zu 1024² mit je 1–2 Anfragen, Fenstergröße nicht geprüft; Lauf allein am Host):

| Auftrag | 1 s (heute) | 0,5 s | 0,25 s | 0,2 s |
|---|---|---|---|---|
| swissALTI3D 400 km² (400–450 Dateien, 1 200–2 700 Anfragen) | 20–45 min | 10–23 min | **5–11 min** | 4–9 min |
| swissALTI3D 100 km² | 5–13 min | 2,5–7 min | 1,3–3,3 min | 1–2,7 min |
| MeteoSwiss-Tagesraster, 1 Jahr (365 Dateien) | 18–37 min | 9–18 min | 4,5–9 min | 3,7–7,3 min |
| BEV ALS-DGM 400 km² (400–800 Anfragen) | 7–13 min | **3,5–7 min** | 1,7–3,3 min | 1,3–2,7 min |
| Harvest: 1 000 Seiten STAC-API der FSDI | 17 min | 8 min | 4 min | 3,3 min |
| Pyramidenbau swissALTI3D (45 000–90 000 Anfragen) | 12,5–25 h | 6,3–12,5 h | 3,1–6,3 h (`adr/0032` F4) | 2,5–5 h |

- **Ziel „400 km² unter ~10 min Zusatzzeit“:** Für swissALTI3D erreicht das 0,25 s bei 3 Anfragen je Datei sicher, bei 6 knapp nicht (11 min); 0,2 s erreicht es ganz. Für BEV reicht 0,5 s.
- **0,25 s statt 0,2 s für die FSDI:** Das ist der Wert, den Otto für Dateien der FSDI schon entschieden hat (F4). Er gälte dann wieder für den Pyramidenbau. Mit 0,2 s läge der Bau unter F4, oder `pyramid_source_limits` müsste `max(hosts.yaml, 0,25 s)` nehmen.
- **0,5 s für BEV:** ein einzelner Server ohne CDN; das halbiert den Abstand und lässt mehr Vorsicht als bei der FSDI hinter CloudFront.
- Mit einem zweiten Lauf oder dem Harvest am selben Host verdoppeln sich die Zeiten. Der Abbruch ist dann durch §2.4 ausgeschlossen, nicht durch den Wert.
- Ändert sich der Wert, ändert er sich für alle Wege dieses Hosts (Harvest, Takt, `materialize`, Pyramide, Aufträge). Kacheln und Suche halten weiter keinen Abstand (G3).

## 4. Schnitt, Reihenfolge, Modell

| PR | Inhalt | Dateien | Umfang [A] | Modell, Effort |
|---|---|---|---|---|
| **PR 1** Aufträge | §2.1–§2.4, §2.7: Haken `read_turn` in `readers/limits.py`, Aufrufe an den Lesestellen (`readers/cog.py`, `zarr_reader.py`, `processing/core.py`, `mosaic.py`, `export.py`), Leitung im Kind (`jobs/child.py`), gemeinsame Hilfe für `pace`/`account` (`jobs/source_hosts.py`, `worker.py`, `overview_builder.py`, `display_import.py`, `display_convert.py`), Zähler `out:failed`, Grenzen aus `hosts.yaml` für alle Kinder (`processing/overview_build.py` bzw. neues `source_turn_limits`, `jobs/main.py`), Fehlerart nach GDAL-Meldung (`readers/failures.py`), Schätzung (`processing/plan.py`); Infoseite (Satz zu Aufträgen, `data-from` neu), M6-11 §9, Entscheidungslog | ~400 Code, ~450 Tests | **Opus, high**: Nebenläufigkeit über Leitung und Postgres, Sicherheitsweg. Review `reviewer` (Opus, high) |
| **PR 2** Adresse und Kacheln | §2.5, §2.6: Adresse und `Crawl-delay` in `pace` der Anzeige-Aufträge, `TurnKeeper` mit Adresse (F17-Reihenfolge), `policy_from_registry` gruppiert, `tile.py`, `pass_filter.py`, `aoi_cloud_filter.py`, Verklemmungstest; Takt je Adresse §12 (QS-2 erledigt), `adr/0039` §8.4 Nachtrag | ~200 Code, ~300 Tests | **Opus, high**; Review `reviewer` (Opus, high) |

- **Reihenfolge:** M6-30 PR 2 gemergt → PR 1 → PR 2 (gestapelt auf PR 1) → Ottos Prüflauf nach PR 1 (§6, und die Log-Zeile §2.7 aus einem lokalen Lauf).
- PR 1 kommt ohne Migration aus (022, 023, 053 reichen). Verlangt M6-30 PR 2 eine geänderte Schnittstelle von `earthx_source_count`, folgt PR 1 ihr.
- Über 400 Zeilen bei PR 1 möglich (Lesestellen in drei Modulen); dann sage ich es im PR.

## 5. Tests (beim Bau)

Keine Quelle (`adr/0002`). Leitung mit `multiprocessing.Pipe` im Test, Aufseher gegen das Postgres der Sitzung (T-C), Uhr injiziert.

| Bereich | Fälle |
|---|---|
| Haken | ohne Haken kein `pace`; mit Haken genau ein `pace` je Lesevorgang und ein `account` danach, auch nach einem Fehler (`failed=True`) und bei Abbruch (`RunCancelled` während des Wartens: kein `account`, Platz kommt zurück); Datei im Arbeitsordner und Objektspeicher der Ergebnisse ohne `pace` |
| Läufe | Ausschnitt, Mosaik und Export über synthetische COGs (`tests/fixtures`) hinter einer Attrappe von `/vsicurl/`: Zahl der `pace` = Lesevorgänge; Zarr je Schlüssel ein `pace` |
| Aufseher | Abstand 1 s: zwei Läufe am selben Host starten ihre Lesevorgänge ≥ 1 s auseinander, an verschiedenen Hosts nicht; Verbindungen 1: zweiter wartet; Host ohne `interval_s`: kein Warten; Pause des Hosts länger als Restlaufzeit → `source_timeout`; Nachricht falscher Form → Lauf endet `rejected` wie bei der Pyramide |
| Fehlversuche | `connect_timeout`, `refused`, `unreachable` zählen unter `out:failed`; `read_timeout`, `tls`, `dns`, 5xx nicht; der 21. löst den Schalter aus, der Lauf wartet trotzdem nicht (`admit` nie gefragt) |
| GDAL-Meldungen | synthetische Texte je Art; dazu GDAL gegen `127.0.0.1` auf einem geschlossenen Port (`refused`) im Test, ohne Quelle |
| Anzeige-Aufträge | Zeile mit 16 s → 16 s; Zeile mit 6/1 s → 1/1 s; ohne Zeile → 1/1 s (PR 1); Adresse: zwei Hosts auf einer Adresse teilen Takt und Platz, Host mit Zeile nicht; `Crawl-delay` 5 s gilt für eine zweite Instanz (PR 2) |
| Schätzung | Anteil 0 auf S3; `data.geo.admin.ch`: wächst mit Dateien × Abstand; `max_seconds` folgt; ein Lauf, der wegen eines zweiten Laufs und des Harvest doppelt so lange auf Takte wartet wie geschätzt, endet erfolgreich und nicht mit `runtime_exceeded`; Frist höchstens 4 × `max_seconds` |
| Leitung | ein Lesevorgang an einem Host ohne Abstand wartet nicht auf die Schleife des Aufsehers (die fragt alle ≤ 0,5 s, M5-37 §6): `go` kommt in derselben Runde wie `pace` |
| Kacheln (PR 2) | `policy_from_registry` gruppiert, Host mit Zeile trotzdem je Host; `tile.py` zweite Szene mit zwei Hosts auf einer Adresse ohne Verklemmung (Frist); Verklemmungstest `read_slots` gegenläufig |
| Fangwerte | keine Adresse, kein `addr:`, keine Datei in Log und Fehlertext (`test_log_canaries.py`) |
| Grenzen | `test_module_boundaries.py`, `lint-imports` (Kind ohne `psycopg`, `processing` ohne `gateway`) |

Laufen lasse ich die Tests der geänderten Module: `backend/tests/earthx/gateway`, `…/jobs`, `…/processing`, `…/readers` samt Wächtertests, `…/api` (tiler, Filter), die Integrationstests der Hosts und des Schalters, `test_crawler_page.py`, `test_module_boundaries.py`, dazu `ruff check backend` und `lint-imports --config .importlinter` (`PYTHONPATH=backend`), nacheinander.

## 6. Prüflauf für Otto: `m6-26-auftraege`

**Wozu:** Zahlen für §3 aus Ottos lokalen Läufen statt nur aus Annahmen: je Host, wie viele Dateien ein Lauf liest und wie lange er dauerte, und wie viel Takt `hosts.yaml` dazulegen würde. Läuft jetzt, vor dem Bau.

**Was er tut:**

- Liest nur die lokale Datenbank über `docker compose exec -T postgres psql`: Läufe mit Start und Ende der letzten 180 Tage, je Lauf und Host die Zahl der Dateien (aus `earthx_recipe.body`, gezählt in SQL), Art des Lesers und der Ausgabe, Dauer, Laufzeitgrenze, Status, Fehlerart. Kein AOI, keine Kennung, keine Adresse einer Datei verlässt die Datenbank; `laeufe.csv` hat nur diese Spalten.
- Rechnet im Image des `worker` (`docker compose run --rm --no-deps`, ohne Netz zu einer Quelle) mit `hosts.yaml` aus dem Image: je Host Läufe, Dateien und Dauer (Median, 95 %, höchstens) und den Takt bei 3 bzw. 6 Anfragen je Datei, dazu wie viele erfolgreiche Läufe damit über ihrer Grenze lägen.
- Ruft keine Quelle ab, schreibt nichts in die Datenbank und nichts ins Repo.

Aufruf (Nummer dieses PR):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 567 -Name m6-26-auftraege
```

<!-- local-check:m6-26-auftraege -->
```powershell
# M6-26: Dateien und Dauer der lokalen Laeufe je Host, mit dem Takt nach hosts.yaml nachgerechnet. Liest nur.
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
foreach ($name in @('laeufe.csv', 'auftraege.txt', 'auftraege.py')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$sql = @'
WITH f AS (
  SELECT r.run_id, lower(split_part(split_part(e->'asset'->>'href', '/', 3), ':', 1)) AS host,
         coalesce(e->'asset'->>'reader', '-') AS reader, count(*) AS files
  FROM public.earthx_run r
  JOIN public.earthx_recipe rc USING (recipe_id)
  CROSS JOIN LATERAL jsonb_array_elements(rc.body->'inputs') AS i
  CROSS JOIN LATERAL jsonb_array_elements(i->'resolved') AS e
  WHERE r.status IN ('successful', 'failed') AND r.started_at IS NOT NULL AND r.finished_at IS NOT NULL
    AND r.finished_at > now() - interval '180 days'
  GROUP BY 1, 2, 3
)
SELECT f.host, f.reader, coalesce(rc.body->'output'->>'kind', '-') AS kind, f.files,
       greatest(0, round(extract(epoch FROM r.finished_at - r.started_at)))::int AS seconds, r.max_seconds,
       r.status, coalesce(r.error_kind, '-') AS error
FROM f
JOIN public.earthx_run r USING (run_id)
JOIN public.earthx_recipe rc USING (recipe_id)
ORDER BY 1;
'@
Write-Host 'Lese die Laeufe aus der lokalen Datenbank ...'
$lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -t -A -F , -P footer=off -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
$code = $LASTEXITCODE
if ($code -ne 0) { throw "psql endete mit Exit-Code $code" }
$rows = @($lines | Where-Object { $_ -ne '' })
[System.IO.File]::WriteAllLines((Join-Path $out 'laeufe.csv'), [string[]]$rows, $utf8)
Write-Host ('Zeilen: ' + $rows.Count)
$py = @'
import collections, csv, sys
from pathlib import Path
from earthx.catalog.hosts import load_host_limits

limits = load_host_limits(Path('/app/catalog/hosts.yaml'))
runs = collections.defaultdict(list)
with open('/aus/laeufe.csv', encoding='utf-8', newline='') as f:
    for row in csv.reader(f):
        if len(row) != 8:
            continue
        host, reader, kind, files, seconds, most, status, error = row
        runs[host].append((reader, kind, int(files), int(seconds), int(most), status, error))
if not runs:
    text = ['Keine Laeufe mit Start und Ende in den letzten 180 Tagen']
    with open('/aus/auftraege.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(text) + '\n')
    print('\n'.join(text))
    sys.exit(0)

def at(values, share):
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * share))]

text = ['Laeufe je Host (180 Tage), Takt nach hosts.yaml; eine Datei = 3 bzw. 6 Anfragen (Annahme, nicht gemessen)']
for host in sorted(runs):
    rows = runs[host]
    limit = limits.get(host)
    interval = 0.0 if limit is None or limit.interval_s is None else limit.interval_s
    files = [r[2] for r in rows]
    took = [r[3] for r in rows]
    kinds = collections.Counter('%s/%s' % (r[0], r[1]) for r in rows)
    errors = collections.Counter(r[6] for r in rows if r[5] == 'failed')
    text.append('%s: Zeile in hosts.yaml %s, Verbindungen %s, Abstand %.2f s' % (
        host, 'ja' if limit is not None else 'nein', '-' if limit is None else limit.connections, interval))
    text.append('  Laeufe %d (%s); gescheitert: %s' % (
        len(rows), ', '.join('%s %d' % kv for kv in kinds.most_common()),
        ', '.join('%s %d' % kv for kv in errors.most_common()) or 'keine'))
    text.append('  Dateien je Lauf: Median %d, 95%% %d, hoechstens %d' % (at(files, 0.5), at(files, 0.95), max(files)))
    text.append('  Dauer s: Median %d, 95%% %d, hoechstens %d; Laufzeitgrenze s: Median %d' % (
        at(took, 0.5), at(took, 0.95), max(took), at([r[4] for r in rows], 0.5)))
    for per_file in (3, 6):
        extra = [r[2] * per_file * interval for r in rows]
        over = sum(1 for r, e in zip(rows, extra) if r[5] == 'successful' and r[3] + e > r[4])
        text.append('  mit %d Anfragen je Datei: Takt mindestens s: Median %d, 95%% %d, hoechstens %d; '
                    'erfolgreiche Laeufe ueber ihrer Grenze: %d' % (
                        per_file, at(extra, 0.5), at(extra, 0.95), max(extra), over))
with open('/aus/auftraege.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(text) + '\n')
print('\n'.join(text))
'@
[System.IO.File]::WriteAllText((Join-Path $out 'auftraege.py'), $py, $utf8)
$aus = $out + ':/aus'
docker compose run --rm --no-deps -T --entrypoint python -e PYTHONPATH=/app -v $aus worker /aus/auftraege.py 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
if ($code -ne 0) { throw "Auswertung endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath (Join-Path $out 'auftraege.txt'))) { throw 'auftraege.txt fehlt' }
```
<!-- /local-check -->

Erwartet: `auftraege.txt` mit einem Absatz je Host (Hostnamen der vollen Einträge, Zahlen, kein AOI, keine Kennung), Exit-Code 0. `laeufe.csv` bleibt bei Otto (nur Host, Leser, Ausgabe, Zahlen, Status, Fehlerart). Ohne Läufe in 180 Tagen steht nur eine Zeile darin. Ein Lauf mit Dateien auf zwei Hosts zählt bei beiden mit seiner ganzen Dauer. Die Anfragen je Datei sind eine Annahme, gemessen werden sie erst mit der Log-Zeile von PR 1.

## 7. Fragen an Otto

**F1 — Wie fein wird ein Lauf getaktet?**
1. Je Lesevorgang (Öffnen, jedes Fenster, jeder Zarr-Schlüssel), über die Leitung zum Aufseher; danach die gezählten GDAL-Anfragen abrechnen wie beim Pyramidenbau (`earthx_source_account`) **(Empfehlung)**
2. Je Datei beim Öffnen, Platz bis zum Schließen (wie die Kacheln): einfacher, aber ein Mosaik hält viele Plätze, und ab mehr offenen Dateien als Verbindungen steht der Lauf
3. Nur Plätze (Verbindungen aus `hosts.yaml`) ohne Abstand für Läufe, wie die Kacheln (G3): Läufe blieben schnell, `interval_s` gälte für sie nicht

**F2 — Was tut ein Lauf, dessen Host ruht oder dessen Takt weit weg ist?**
1. Warten, solange die Restlaufzeit reicht; sonst endet er mit `source_timeout` (wird wiederholt, bekannter Text) **(Empfehlung)**
2. Wie der Pyramidenbau bis zu 2 h warten, notfalls über die Laufzeitgrenze hinaus verlängert
3. Neue Fehlerart `source_paused` mit eigenem Titel im Backend und Wiederholung nach dem Ende der Pause

**F3 — Laufzeitgrenze und was Nutzer sehen?**
1. Die Schätzung rechnet den Takt ein (Dateien × 2 + Fenster, mal `interval_s`). Damit wächst die Laufzeitgrenze, und die längere Dauer steht in der Schätzung, die das Panel schon zeigt; kein neuer Text **(Empfehlung)**
2. Nur die Laufzeitgrenze erhöhen (z. B. Mindestwert 1 800 s); die Schätzung bleibt ohne Takt
3. Zusätzlich ein Hinweis im Panel, dass eine Quelle Abstand verlangt (neuer Text im Frontend)

**F4 — Wie erkennt das Kind einen Fehlversuch bei GDAL?**
1. Aus der curl-Meldung in GDALs Fehlertext: „Connection refused“ → `refused`, „Connection timed out“ / „Connection timeout“ beim Aufbau → `connect_timeout`, „No route to host“, „Network is unreachable“, „Couldn't connect“ → `unreachable`, „Could not resolve host“ → `dns` (zählt nicht). Getestet mit festen Texten und gegen einen geschlossenen Port auf `127.0.0.1`. Der Text selbst geht nie über die Leitung **(Empfehlung)**
2. Jeder gescheiterte Lesevorgang ohne HTTP-Status zählt als Fehlversuch (gröber; zählt auch Lesefehler nach dem Aufbau)
3. Nur Fehler des `Gateway` im Kind (Zarr, Anzeige) zählen, GDAL nicht

**F5 — Grenzen der Anzeige-Aufträge (Vektor-Import, Raster-Kopie)?**
1. PR 1: die strengere aus Zeile in `hosts.yaml` und Vorgabe der Anzeige (1 Verbindung, 1 s). PR 2: Adresse wie im Harvest (`addr:`, F17-Reihenfolge) und `Crawl-delay` des Hosts für alle Instanzen **(Empfehlung)**
2. Nur die Zeile aus `hosts.yaml`, ohne Adresse und ohne `Crawl-delay` über Instanzen
3. Unverändert (1/1 s fest); die Adresse bleibt beim Harvest

**F6 — Kachelroute nach Adresse?** (Heute ohne Wirkung, weil alle Hosts der Kachelroute eine Zeile haben, §1.2.)
1. Gruppierung in `policy_from_registry` setzen und die Reihenfolge der Plätze in `tile.py`, `pass_filter.py`, `aoi_cloud_filter.py` richten, mit Verklemmungstest. Kein Abstand für Kacheln (G3) **(Empfehlung)**
2. Nicht setzen, nur die Reihenfolge in `tile.py` richten und die Wirkungslosigkeit in Takt je Adresse §12 festhalten
3. Wie 1, dazu Plätze der Kacheln über Postgres teilen statt je Prozess (geht über G3 und M5-36 hinaus, eigene Frage zur Latenz)

**F7 — `timeout_s` aus `hosts.yaml` auch für GDAL?** (Nebenbefund §1.1)
1. Ja, in PR 1: das Lesen eines Laufs nimmt `GDAL_HTTP_TIMEOUT` aus der Zeile seines Hosts (je Lesevorgang in `rasterio.Env`), die Kacheln nicht **(Empfehlung)**
2. Nein; die Infoseite sagt, dass der Timeout nur für Anfragen von `gateway` gilt
3. Ja, auch für die Kacheln

**F8 — Schnitt?**
1. PR 1 Aufträge (§2.1–§2.4, §2.7), PR 2 Adresse der Anzeige-Aufträge und Kachelroute (§2.5, §2.6) **(Empfehlung)**
2. PR 1 nur die Mechanik (Leitung, Aufseher, Zählen) für alle Kinder; PR 2 Schätzung, Adresse und Kachelroute

**F9 — Abstand für `data.geo.admin.ch` und `data.bev.gv.at` in `hosts.yaml`?** (neu, Fassung 2; Herkunft und Rechnung §3a. Änderung an `hosts.yaml` nur mit Ottos OK; Otto fragt ggf. bei swisstopo/BEV nach)
1. `data.geo.admin.ch` 0,25 s (der Wert aus `adr/0032` F4 für Dateien der FSDI), `data.bev.gv.at` 0,5 s; Verbindungen bleiben 6, `timeout_s` von BEV bleibt 30. Umsetzung in PR 1 mit geändertem `reason`. Antworten swisstopo oder BEV mit einer Zahl, gilt deren Zahl. 400 km² swissALTI3D: +5–11 min, BEV: +3,5–7 min **(Empfehlung)**
2. Beide 0,2 s: swissALTI3D 400 km² +4–9 min; der Pyramidenbau nimmt dann `max(hosts.yaml, 0,25 s)`, damit F4 hält
3. Bei 1 s bleiben, bis swisstopo und BEV antworten; Läufe dauern so lange wie in §3 (400 km² swissALTI3D 20–45 min), scheitern aber nicht (§2.4)
4. Eigener Abstand für Dateien (`file_interval_s`, z. B. 0,25 s) neben 1 s für die API desselben Hosts: Harvest bleibt bei 1 s; braucht ein zweites Feld in `hosts.yaml`, im Lader und in jeder Politik

## 7a. Antworten Otto (17.12.2026)

- **F1–F8 = 1**, jeweils die Empfehlung: Takt je Lesevorgang über die Leitung (F1); warten, solange die Laufzeit reicht, sonst `source_timeout` (F2); Schätzung mit Takt, sichtbar nur in der vorhandenen Dauer (F3); Fehlversuche aus der curl-Meldung (F4); Anzeige-Aufträge: strengere Grenze in PR 1, Adresse und `Crawl-delay` in PR 2 (F5); Kachelroute gruppiert mit Reihenfolge der Plätze, kein Abstand (F6); `timeout_s` je Lesevorgang für Läufe (F7); Schnitt PR 1 Aufträge, PR 2 Adresse und Kacheln (F8).
- **Auflage zu F3:** Die Schätzung muss den Takt so oder so einrechnen, damit kein Lauf an `runtime_exceeded` scheitert. Dazu die Präzisierung in §2.4 (Frist wächst um Wartezeit über dem geschätzten Anteil, höchstens 4 × `max_seconds`).
- **Nachfrage zur Herkunft der Abstände:** beantwortet in §3a (eigene Vorsicht). Der Vorschlag neuer Werte ist F9, **offen**. Änderung an `hosts.yaml` nur mit Ottos OK.
- **Bau erst nach dem Merge von M6-30 PR 2** (unverändert).

## 8. Folgen (nicht in dieser Aufgabe)

| Punkt | Wofür |
|---|---|
| **A4b und A14 dürfen Hosts mit längerem Abstand freigeben:** heute wird ein Block, dessen Host `Crawl-delay` über `max_crawl_delay` (1 s, `display_rules.yaml`) verlangt, zur Notiz `crawl_delay` (`display_vector.py`, `display_raster.py`, A3 F11). Für Kartenbilder bleibt die Regel (jede Kachel ginge an die Quelle). Vektor- und Raster-Kopien lesen die Quelle nur im Auftrag. Halten diese Aufträge nach PR 2 `Crawl-delay` über alle Instanzen, kann A4b für Kopien einen eigenen, höheren Wert setzen (z. B. bis 30 s). Den Wert entscheidet Otto | Anlass des Auftrags; `docs/plans/anzeige/a4b-a12c-vektoren.md`, A3 F11 |
| Kacheln direkt aus gelisteten Rastern im `tiler` (falls A14 das je vorsieht): erst dann wirkt die Gruppierung aus F6 | Takt je Adresse F19 |
| Postgres-Simulation gemischter Grenzen (Probe 1, Kachelroute 2) bleibt im Backlog von Takt je Adresse | F18 dort |
| Kalibrierung der Anfragen je Datei und Fenster (§2.4) nach der Log-Zeile aus §2.7 | F3 |

## 9. Dokumente, die sich beim Bau ändern

| Dokument | Änderung | PR |
|---|---|---|
| `backend/catalog/hosts.yaml` | nur nach F9: `interval_s` und `reason` von `data.geo.admin.ch` und `data.bev.gv.at` | PR 1 |
| `docs/adr/0032` §8.2 | nur nach F9 = 1: Nachtrag, dass F4 (0,25 s) über `hosts.yaml` wieder für den Bau gilt | PR 1 |
| `deploy/proxy/about/crawler.html` | Satz zu den Aufträgen: Datendateien für Ausschnitt und Berechnung halten die Verbindungen und den Abstand der Tabelle, über alle Instanzen; `data-from="jobs.connections"` entfällt bzw. zeigt auf die Tabelle | PR 1 |
| `docs/plans/m6/m6-11-ausgehende-ip.md` §9 | Zeilen „Takt je Adresse …“ und „Lesen der Datendateien in Aufträgen …“: gebaut mit M6-26 | PR 1, PR 2 |
| `docs/plans/querschnitt/takt-je-adresse.md` §12 | QS-2 erledigt, Verklemmungstest aus dem Backlog gebaut | PR 2 |
| `docs/plans/m6/m6-30-harvest-ohne-scan-muster.md` §2.8 | „M6-26 gebaut“ am Absatz F5 | PR 1 |
| `adr/0039` §8.4 | Nachtrag: Anzeige-Aufträge mit Adresse und `Crawl-delay` | PR 2 |
| `docs/ENTSCHEIDUNGSLOG.md` | dieser Plan; Antworten; je PR eine Zeile | alle |

## 10. Log-Zeile

| Datum | Kurzfassung | Status | Dokumente |
|---|---|---|---|
| 2026-12-17 | M6-26 Plan: Läufe und Exporte des `worker` lesen heute ohne Platz, Abstand und Unterbrecher; Vorschlag Takt je Lesevorgang über die Leitung zum Aufseher mit Grenzen aus `hosts.yaml` für alle Kinder, Fehlversuche unter `out:failed` ohne Bremse, Schätzung mit Takt; Kachelroute gruppiert (heute wirkungslos) mit Reihenfolge der Plätze; Bau nach M6-30 PR 2; Fragen F1–F8 | Vorschlag, Antworten offen | dieser Plan |
| 2026-12-17 | M6-26 Antworten Otto zu #567: F1–F8 = 1; Auflage zu F3: kein Lauf scheitert am Takt (Frist wächst um Wartezeit über der Schätzung, höchstens 4 × `max_seconds`); Herkunft der Abstände in `hosts.yaml` geklärt (§3a: eigene Vorsicht, FSDI 1 s aus dem Blättern der STAC-API in M5-08, BEV „wie die FSDI“ in M5-09); neue Frage F9 (FSDI 0,25 s wie `adr/0032` F4, BEV 0,5 s); Bau erst nach M6-30 PR 2 | F1–F8 fest, F9 offen | dieser Plan |

## 11. Prüfungen in der Sitzung

Nur Doku geändert; nacheinander:

| Lauf | Ergebnis |
|---|---|
| SQL des Blocks `m6-26-auftraege` gegen eine Wegwerf-Datenbank im Postgres der Sitzung mit nachgebauten Tabellen `earthx_run`/`earthx_recipe` und drei erfundenen Läufen (zwei Hosts in einem Lauf, Port in der Adresse, ein Lauf ohne Start) | drei Zeilen wie erwartet; Lauf ohne Start fehlt, `:443` abgeschnitten; Datenbank danach gelöscht |
| Auswertung des Blocks gegen diese CSV, mit `hosts.yaml` des Repos statt des Images | Exit 0; Abstand 1 s für `data.geo.admin.ch`, 0 für S3; kein AOI, keine Kennung in der Ausgabe |
| `ruff check --select F,E9` über die Auswertung | ohne Befund |
| `pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py backend/tests/test_local_check_script.py` | 111 passed |

Fassung 2: nur Doku; dieselben drei Testdateien erneut: 111 passed.

Kein Code geändert: kein `ruff check backend`, keine Importregeln, keine Modultests. Docker und PowerShell 5.1 gibt es in der Sitzung nicht; der Block läuft erst bei Otto.
