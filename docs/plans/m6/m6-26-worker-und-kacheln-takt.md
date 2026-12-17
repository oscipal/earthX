# M6-26 — Aufträge des `worker` und Kachelroute an `hosts.yaml` und Takt je Adresse

**Stand:** 17.12.2026, **Fassung 7:** PR 2 gebaut ([#572](https://github.com/oscipal/earthX/pull/572), §2.5a, §2.6a); Block `m6-26-takte` repariert (Rezept über `earthx_recipe`, §6c), Aufruf mit `-Pr 572`. **Fassung 6:** Antworten Otto zu den Fragen 1–4 aus #571 (§7a); `m6-26-takte` nach dem Merge mit dem `worker` von `main` (§6c). **Fassung 5:** PR 1 gebaut ([#571](https://github.com/oscipal/earthX/pull/571)), Prüfblock `m6-26-takte` für danach (§6c). **Fassung 4:** Antworten Otto F9 = 1 vorläufig und F10 = eigene Aufgabe M6-36 (§7a); Reihenfolge neu (§4). **Fassung 3:** Ergebnis von Ottos Prüflauf `m6-26-auftraege` (§3b) und Befund zum Lauf mit 13 192 s bei einer Grenze von 600 s (§3c), dazu Prüfblock `m6-26-langlaeufer` (§6b) und Frage F10 (offen). Fassung 2: Antworten Otto F1–F8 = 1 (§7a), §3a (Herkunft der Werte in `hosts.yaml`), Frage F9 (offen). Fassung 1 war der Plan mit F1–F8. Weiter kein Code. **Aufgabe:** M6-26 (= QS-2), Auftrag Otto vom 17.12.2026. **Stufe B**, höchstens zwei Bau-PRs auf `claude/`-Branches; dieser Draft-PR ist nur der Plan ([#567](https://github.com/oscipal/earthX/pull/567)).

**Bau von PR 1 erst, wenn M6-30 PR 2 ([#566](https://github.com/oscipal/earthX/pull/566)) und M6-36 gemergt sind; Otto meldet sich** (Fassung 4). M6-30 PR 2 (V3, V4, V5) ändert wie PR 1 den Weg zum Koordinator (`catalog/source_hosts.py`, Migrationen 053/054, `source_guard.yaml`) und `gateway`; #566 ist am 17.12.2026 gemergt. M6-36 (aus F10, §3c) ändert wie PR 1 `jobs/worker.py` und `jobs/child.py`. Bis dahin bleibt es bei diesem Plan.

**Grundlage:** `docs/plans/querschnitt/takt-je-adresse.md` §1.1, §3.3, §3.7 (F7), §12 (QS-1a #543, QS-1b #545, Abschnitt „QS-2“ und Backlog); `docs/plans/m6/m6-11-ausgehende-ip.md` §7c, §9; `docs/plans/m6/m6-29-harvest-ohne-scan.md` §1.2, §1.5 (F12); `docs/plans/m6/m6-30-harvest-ohne-scan-muster.md` §1.4, §2.1, §2.8 (F5 = 1, Schnittstelle `earthx_source_count`), §7a; `docs/plans/m5/m5-37-zeiger-je-host.md` (Takt des Pyramidenbaus über den Aufseher); `docs/plans/anzeige/a4-vektor.md` §6, `a4b-a12c-vektoren.md`, `a14-raster-dateien.md` (Regel `crawl_delay`); `backend/catalog/hosts.yaml`; `docs/lokale-pruefung.md`; `architekturplan.md` 3.1; `KLAERUNGEN.md` B8, B9, B13.

**Code gelesen [P]:** `backend/earthx/gateway/` (`client.py`, `coordinator.py`, `guard.py`, `slots.py`, `gdal.py`, `policy.py`), `backend/earthx/readers/` (`access.py`, `limits.py`, `cog.py`, `zarr_reader.py`, `failures.py`), `backend/earthx/processing/` (`core.py`, `mosaic.py`, `export.py`, `source.py`, `tile.py`, `overview.py`, `overview_build.py`, `plan.py`), `backend/earthx/jobs/` (`child.py`, `worker.py`, `overview_child.py`, `overview_builder.py`, `display_import.py`, `display_convert.py`, `source_hosts.py`, `submit.py`, `queue.py`, `config.py`, `main.py`), `backend/earthx/api/` (`dependencies.py`, `tiler.py`, `pass_filter.py`, `aoi_cloud_filter.py`, `map_image_route.py`), `backend/earthx/catalog/` (`hosts.py`, `registry.py`), Migrationen 006, 022, 023, 053, `deploy/proxy/about/crawler.html`, `frontend/src/components/ProcessingPanel.tsx`, `frontend/src/processingStore.ts`, `docker-compose.yml`, `compose.prod.yaml`.

**Grenzen:** keine Anfrage an eine Quelle (`adr/0002`), kein Code. Keine Adresse, kein exakter AOI, keine Kennung. Keine Änderung an `.github/`, `CLAUDE.md`, `.claude/`.

**Belegstufen** wie in M6-30: **P** im Repo gelesen, **M** in der Sitzung gemessen, **O** Angabe Otto, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Befund Aufträge [P]:** Läufe der Nutzer (Ausschnitt, Berechnung, Mosaik, Export) lesen über GDAL (`/vsicurl/`) und für Zarr über einen `Gateway` im Kind, beides ohne Platz je Host, ohne Abstand, ohne Unterbrecher und ohne Postgres. Grenze ist allein die Warteschlange: höchstens 2 laufende Läufe je Host und 4 insgesamt (Migration 006). Pyramidenbau sowie Download- und Wandel-Aufträge der Anzeige nehmen ihren Takt schon beim Aufseher aus Postgres (M5-37), die Anzeige-Aufträge aber mit festen Werten (1 Verbindung, 1 s), die eine strengere Zeile in `hosts.yaml` übergehen. Kein Auftrag zählt Fehlversuche für den Schutzschalter von M6-30.
2. **Befund Kachelroute [P]:** Jeder Host, den `tiler` und `api` für Kacheln, Suche und Wolkenfilter lesen, hat eine eigene Zeile in `hosts.yaml` (Pflicht laut `registry.py`), und Hosts mit Zeile werden nie nach Adresse gruppiert (Takt je Adresse §3.3). `group_by_address` in `policy_from_registry` zu setzen ändert heute **nichts**. Es lohnt sich trotzdem als Vorbereitung, wenn dabei die Reihenfolge der Plätze in `processing/tile.py`, `api/pass_filter.py` und `api/aoi_cloud_filter.py` richtig wird (§2.6, F6).
3. **Vorschlag:** Das Kind eines Laufs fragt vor jedem Lesevorgang über die Leitung den Aufseher um den Takt seines Hosts und rechnet danach die gezählten GDAL-Anfragen ab. Das ist das Muster des Pyramidenbaus (M5-37), jetzt je Lesevorgang statt je Datei. Der Aufseher nimmt Plätze, Abstand und Unterbrecher aus `hosts.yaml` über die Funktionen der Migration 022 und zählt Fehlversuche über `earthx_source_count('out:failed', …)` der Migration 053 mit, ohne vom Schalter gebremst zu werden (M6-30 F5 = 1). Das Kind kennt weiter keine Datenbank (B9).
4. **Nutzerwirkung [A]:** Sentinel-2, Copernicus DEM, WorldCover und Sentinel-1 liegen auf S3 mit 32 Verbindungen und ohne Abstand: Dort ändert sich praktisch nichts. Spürbar wird es auf `data.geo.admin.ch` und `data.bev.gv.at` (1 s Abstand): Ein Ausschnitt über 100 km² swissALTI3D braucht mindestens 5–13 min statt Sekunden, über 400 km² rund 20–45 min. Ohne Anpassung der Schätzung endet das in `runtime_exceeded` (Grenze 600 s). Vorschlag: Die Schätzung rechnet den Takt ein. Nutzer sehen ihn dann in der Dauer, die das Panel schon zeigt, ohne neuen Text (§3, F3). Die 1 s beider Hosts ist eigene Vorsicht, keine Vorgabe der Anbieter (§3a); Nach F9 = 1 gelten vorläufig 0,25 s bzw. 0,5 s, bis swisstopo und BEV antworten.
5. **Schnitt:** PR 1 Aufträge (Leitung, Aufseher, Grenzen aus `hosts.yaml` für alle Kinder, Fehlversuche, Schätzung). PR 2 Adresse für die Anzeige-Aufträge und Kachelroute (Gruppierung, Reihenfolge der Plätze, Verklemmungstest).
6. **Folge:** Mit PR 2 halten Anzeige-Aufträge `Crawl-delay` über alle Instanzen. Danach kann A4b Hosts mit längerem Abstand (heute Notiz `crawl_delay` ab 1 s) für Vektor- und Raster-Kopien freigeben (§8).
7. **Prüflauf und Befund (Fassung 3):** Ottos Datenbank hat in 180 Tagen nur 2 Läufe, beide auf S3 (§3b). Die Zeiten für `data.geo.admin.ch` und `data.bev.gv.at` bleiben Schätzung. Einer der beiden lief laut Datenbank 13 192 s bei einer Grenze von 600 s und endete mit `unknown`. Nach dem Code war er weder verwaist noch spät verbucht. Am wahrscheinlichsten ist, dass Wanduhr und monotone Uhr auseinanderliefen, etwa weil der Rechner ruhte (§3c). Das ist ein eigener Befund und hängt nicht am Takt. Die Behebung ist die eigene Aufgabe M6-36 (F10 = 1), vor PR 1.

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
- **Uhr der Frist (Fassung 3, aus §3c):** Der Aufseher misst die Wartezeit auf Takte mit derselben monotonen Uhr wie die Grenze (`worker.py:469`). Zeitstempel aus Postgres (`next_start`) zählen dafür nicht, sonst verlängert oder verkürzt ein Sprung der Wanduhr die Frist. Test in §5.

### 2.5 Adresse für Anzeige-Aufträge (PR 2)

- Das Kind kennt die Adresse aus `check_url` (`AssetPath.source_address()` bzw. der Prüfung im `Gateway`). Für einen Host, den die Politik gruppiert (gelistet, ohne Zeile, nicht in `address_separate`), schickt es `("pace", host, address)`. Die Adresse geht nur über die Leitung und nie in eine Zeile des Logs.
- Der `TurnKeeper` nimmt dann wie `gateway` (Takt je Adresse §3.1, F17): Platz des Hosts, Platz von `addr:<adresse>`, Takte im Wechsel, Adresse zuerst. Der Bericht an den Unterbrecher der Adresse folgt den Regeln von §3.4 dort (nur Fehler des Servers). Die Funktionen der 022 nehmen den Schlüssel unverändert, eine Migration ist nicht nötig.
- **`Crawl-delay`:** Das Kind schickt den `Crawl-delay` seines Hosts (aus `robots.txt` des `Gateway` im Kind, höchstens 30 s) mit. Der Aufseher nimmt `max(Abstand, Crawl-delay)` als Abstand des Hosts, für alle Instanzen.
- Läufe und Pyramiden schicken keine Adresse (alle Hosts mit Zeile).

### 2.5a Gebaut in PR 2 (Abweichungen)

- **`Crawl-delay` mit der Abrechnung, nicht mit dem Takt:** Das Kind kennt den `Crawl-delay` erst, wenn sein `Gateway` `robots.txt` gelesen hat, also nach dem ersten Takt. Es schickt ihn deshalb mit `account` (8 Felder: Host, Anfragen, Fehlversuche, `Retry-After`, Fehlerart, Fehler der Adresse, `Crawl-delay`). Der Aufseher dehnt ab dann den Abstand des Hosts auf `max(Abstand, Crawl-delay)`, höchstens 30 s, für alle Instanzen. Den Abstand der Adresse dehnt er nicht. **Wirkung heute klein (Review):** Der Wert gilt je Kopie; andere Kopien lesen `robots.txt` selbst. Eine Vektorkopie bricht über 1 s ohnehin ab (`vector.max_crawl_delay_s`), eine Rasterkopie liest `robots.txt` nicht und schickt keinen. Spürbar wird es erst mit einem höheren Wert für Kopien (§8, A4b).
- **Adresse aus `Gateway.address_of(host, ungrouped=True)`:** Das Gateway im Kind gruppiert selbst nicht (sonst endete ein Abruf mit `AddressBusy`, wo der Aufseher den Platz schon hält). Die Adresse geht nur als Schlüssel `addr:…` über die Leitung.
- **Welche Hosts einen Takt der Adresse bekommen:** nur Hosts ohne Zeile in `hosts.yaml` (auch nicht über eine Eltern-Domain) und nicht in `address_separate` (`keeps_address_turn`). Läufe und Pyramiden schicken weiter keine Adresse.
- **Fehler der Adresse** wie Takt je Adresse §3.4: 429, 502–504, keine Verbindung und Timeout zählen; 500, TLS-Fehler, ein Name ohne Auflösung und „nichts gesendet“ weder zählen noch setzen zurück; jede andere Antwort (auch 404 und eine Antwort von `robots.txt`) setzt zurück. Für GDAL (Rasterkopie) liest `readers.failures.address_failure` den Status aus dem Text wie `source_failure_kind`. Ist `robots.txt` nicht lesbar, gibt das `gateway` die Ursache an `HostResting` weiter (`__cause__`), damit Aufseher und Unterbrecher sehen, dass der Server nicht antwortete.
- **Plätze von Host und Adresse zusammen oder keiner (Review):** Ist der Platz der Adresse belegt, gibt der Aufseher den des Hosts sofort zurück und fragt nach 0,25–1 s beide neu. Sonst verlängerte er den Platz des Hosts nicht, und der verfiele nach 30 s an einen anderen.
- **Fehlerart der Kinder (Antwort 1 zu #571):** Pyramidenbau, Rasterkopie und Vektorkopie schicken die Fehlerart mit; ihre Fehlversuche zählen damit unter `out:failed` wie die der Läufe.

### 2.6 Kachelroute (F6)

- `policy_from_registry` setzt `group_by_address=True` und `address_separate = address_separate_of(host_limits)`. Heute gruppiert das keinen Host (§1.2); ein Test hält fest, dass Kacheln voller Einträge unverändert je Host zählen.
- `processing/tile.py`: Szenen ab der zweiten öffnen ihre Dateien `uncounted` und lesen unter `read_slots(places)`, wie die erste Szene. Dann gilt „erst alle Hosts, dann alle Adressen, sortiert“ auch dort.
- `pass_filter.py`, `aoi_cloud_filter.py`: `ReadSlots.slot(host, address)` mit der Adresse aus `asset_path`.
- Verklemmungstest aus dem Backlog von Takt je Adresse: `read_slots` mit gegenläufigen Reihenfolgen von Host und Adresse in zwei Threads, mit Frist.
- **Kein Abstand für Kacheln** (G3 bleibt). Kacheln bleiben im Prozess (`ReadSlots`), ohne Postgres und ohne Unterbrecher.

### 2.6a Gebaut in PR 2

- Statt die Dateien der zweiten Szene `uncounted` zu öffnen, hält `_scene` alle Plätze der Szene mit `read_slots` und öffnet die Dateien darin. Eine Datei findet ihren Host schon gehalten und nimmt keinen Platz mehr (`read_slot` zählt nichts doppelt). Die Wirkung ist dieselbe.
- Test mit zwei Kacheln, deren zweite Szene zwei Hosts auf einer Adresse in gegenläufiger Reihenfolge öffnet (`test_tile_address_places.py`): ohne die Änderung verklemmt, mit ihr in Frist fertig. Der Verklemmungstest für `read_slots` aus dem Backlog von Takt je Adresse besteht seit QS-1b in `test_limits_addresses.py`.
- Der Wächtertest `test_address_separate.py` führt `policy_from_registry` jetzt unter den gruppierenden Politiken und prüft, dass jeder Host eines vollen Eintrags je Host zählt.

### 2.7 Log

- Je Lauf eine Zeile beim Ende: `source turns` mit `host`, `requests`, `waited_s` (ganze Sekunden) und `turns`. Kein AOI, keine Adresse, keine Datei. Daraus stellt Otto die Startwerte von §2.4 nach.
- `source host paused` und `source guard tripped` wie bisher (Aufseher bzw. Schalter).

### 2.8 Was sich nicht ändert

- Allowlist und `check_url` je Adresse, `robots.txt`-Regeln, die Grenzen der Warteschlange (2 je Host, 4 gesamt).
- Kacheln und Suche ohne Abstand, Ergebnisse aus dem eigenen Speicher ohne Takt (adr/0015 §14c).
- `gateway` bleibt ohne Datenbank, `processing` ohne `gateway`, das Kind ohne Datenbank (B8, B9; Importregeln unverändert).

## 3. Auswirkung auf Nutzer [A]

Alle Zeiten für `data.geo.admin.ch` und `data.bev.gv.at` sind gerechnet, nicht gemessen: Ottos lokale Datenbank hat keinen Lauf auf diesen Hosts (§3b).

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

## 3b. Prüflauf `m6-26-auftraege` (Otto, 17.12.2026, 15:05) [O]

- Läufe mit Start und Ende in 180 Tagen: **2**, beide auf `e84-earth-search-sentinel-data` (S3, 32 Verbindungen, kein Abstand), Leser und Ausgabe `cog/raster`, je 10 Dateien.
- Einer endete erfolgreich nach 45 s. Der andere endete `failed` nach **13 192 s** bei `max_seconds` 600 mit `error_kind` `unknown` (§3c).
- **Kein Lauf auf `data.geo.admin.ch` oder `data.bev.gv.at`:** Die Zeiten in §3 und §3a bleiben Schätzung [A]. Gemessen werden sie erst mit der Log-Zeile `source turns` aus PR 1 (§2.7) und einem Prüflauf danach.
- Für S3 bestätigt der Lauf mit 45 s die Annahme in §3, dass der Takt dort nichts ändert: Abstand 0, also 0 s Takt bei 3 oder 6 Anfragen je Datei.

## 3c. Befund: Lauf mit 13 192 s bei einer Grenze von 600 s, Ende `unknown`

**Wie die Zeiten entstehen [P]:**

| Was | Wo | Uhr |
|---|---|---|
| `started_at` wird bei **jedem** Versuch neu gesetzt, `error_kind` geleert | `jobs/queue.py:104` (Aufnahme) | Wanduhr von Postgres (`clock_timestamp()`) |
| `finished_at` wird nur gesetzt, wenn kein weiterer Versuch folgt; `slot_seconds` wächst um `clock_timestamp() − started_at` | `queue.py` `_END_ATTEMPT_SQL`, `SLOT_SQL` (`:68`) | Wanduhr von Postgres |
| Laufzeitgrenze: Der Aufseher vergleicht alle ≤ 0,5 s `time.monotonic() − started` mit `max_seconds`, tötet das Kind und schreibt `runtime_exceeded` | `jobs/worker.py:469` | monotone Uhr des `worker` |
| Hat das Kind schon `("failed", kind)` geschickt, gilt das vor der Grenze | `worker.py:460` | – |
| Herzschlag alle 15 s (monoton) verlängert die Lease um 60 s und **prüft nicht**, ob sie schon abgelaufen ist | `queue.py:159` | Wanduhr von Postgres |
| Der Kehrer stellt alle 15 s (monoton) Läufe mit abgelaufener Lease zurück, als `lease_lost` | `queue.py:374`, `worker.py:312` | Wanduhr von Postgres |

Der Prüflauf rechnet `finished_at − started_at`, also die Wanduhr des **letzten** Versuchs.

**Ausgeschlossen nach dem Code [P]:**

1. **Verwaist beim Neustart und spät verbucht:** Diesen Lauf beendet der Kehrer eines neuen `worker` oder `release` beim Herunterfahren. Beide schreiben `lease_lost`, nie `unknown`. Ist noch ein Versuch übrig, startet der nächste mit neuem `started_at`. Die 13 192 s gehören also zu **einem** Versuch, und den hat ein Aufseher beendet, der von seinem Kind `unknown` bekam. Wahrscheinlich ist das ein Lesefehler, den `failure_kind` nicht erkennt. In Frage kommen auch die beiden Fälle `unknown` beim Hochladen (`worker.py` `_upload_and_finish`: `OSError` oder unerwartete Dateien), nur ohne Bezug zur Dauer.
2. **Grenze nicht durchgesetzt, während der `worker` lief:** Die Prüfung liegt im Aufseher, nicht im Kind. Ein hängendes GDAL im Kind hält sie nicht auf. Nach höchstens 600,5 s auf der monotonen Uhr hätte der Aufseher `runtime_exceeded` geschrieben. Das geschah nicht. Also hat er weniger als 600 s gemessen, oder seine Schleife hing selbst so lange in einem Aufruf an Postgres (der hat keine Frist). Der zweite Fall ist möglich, aber unwahrscheinlich: Postgres läuft im selben Compose.

**Wahrscheinlichste Ursache [A]:** Wanduhr und monotone Uhr liefen um rund 3,5 h auseinander.

- Das passiert, wenn die VM von Docker Desktop stillsteht, etwa wenn der Laptop schläft, im Ruhezustand ist oder die VM angehalten wird. Die monotone Uhr zählt die Ruhe nicht mit. Die Wanduhr springt beim Aufwachen nach dem Abgleich der Zeit nach vorn.
- Danach sieht der Aufseher eine Laufzeit unter 600 s.
- Die Lease ist nach der Wanduhr abgelaufen. Kam der Herzschlag vor dem Kehrer, hat er sie trotzdem verlängert, und der Versuch lief weiter. Kam der Kehrer zuerst, hätte der nächste Versuch neu begonnen; der Wert von 13 192 s spricht dagegen.
- Das Kind las dann über Verbindungen weiter, die während der Ruhe abgebrochen waren. Der Fehler beim Lesen eines Blocks trägt oft nicht die curl-Meldung: Die ist ein früherer GDAL-Fehler, rasterio meldet den letzten. Deshalb erkennt `source_failure_kind` ihn nicht (`readers/failures.py:47`), und `failure_kind` gibt `unknown`.
- Aus der Datenbank allein lässt sich das nicht belegen. Ein Lauf schreibt die Art seines Fehlers nicht ins Log, nur der Pyramidenbau tut das (`child.guard` mit `detail`).

**Wie es sich belegen lässt:** Prüfblock `m6-26-langlaeufer` (§6b).

- Er stellt die Sekunden, die der `worker` selbst gemessen hat (`run ended` → `seconds`, monotone Uhr), gegen die Wanduhr der Datenbank.
- Dazu liest er die Ereignisse „Energiesparmodus“, „Aufwachen“ und „Zeit geändert“ aus dem Systemprotokoll von Windows in dieser Zeit.
- Liegt `seconds` unter 600 und gibt es eine Ruhephase, ist die Ursache belegt [O].
- Liegt `seconds` bei rund 13 192, hat die Grenze nicht gegriffen. Dann ist die Ursache eine andere, und ich plane den Befund neu.

**Was das für Nutzer bedeutet [P/A]:**

- **Kontingent:** `slot_seconds` zählt die Wanduhr, also 13 192 s. Ein Konto hat 3 600 s je Tag und 36 000 s in 30 Tagen (Startwerte der Migration 052). Ein Lauf, der über eine Ruhephase hängt, sperrt damit das Konto für den Rest des Tages und verbraucht 37 % des 30-Tage-Fensters, ohne Ergebnis.
- **Keine Wiederholung:** `unknown` ist nicht wiederholbar. Ein Neubeginn nach der Ruhe wäre hier richtig gewesen, als `lease_lost` mit frischen Verbindungen.
- **Im Betrieb:** Auf einem Server schläft nichts. Derselbe Weg öffnet sich aber, wenn eine VM angehalten oder verschoben wird, oder wenn die Uhr beim Abgleich springt. Lokal tritt er bei jedem Schlaf des Laptops während eines Laufs auf.

**Nachtrag 17.12.2026: Behoben mit M6-36 ([#569](https://github.com/oscipal/earthX/pull/569)).** Herzschlag und Ende wegen Fehler verlängern bzw. schreiben keine abgelaufene Lease mehr; ein Versuch zählt höchstens `max_seconds` in `slot_seconds`; `run ended` nennt `error_class`, Lesefehler nach Abbruch heißen `source_read_failed`. F10 = 1 ist damit gebaut. Prüflauf `m6-26-langlaeufer` (17.12.): Ursache bestätigt, `slot_seconds` blieb dort 0 (vermutlich älteres Image).

**Zuordnung (F10 = 1, Otto 17.12.2026): eigene Aufgabe M6-36, vor M6-26 PR 1.** Das ist **nicht M6-26**. Der Fehler entsteht heute ohne jeden Takt und liegt nicht in F2 oder F3. Er ist ein **eigener Befund** zur Warteschlange (`jobs/queue.py`, `jobs/worker.py`, `jobs/child.py`). M6-26 berührt er nur an einer Stelle, und die kommt in PR 1: Die verlängerte Frist aus §2.4 misst die Wartezeit auf Takte auf derselben monotonen Uhr wie die Grenze, im Aufseher. Zeitstempel aus Postgres (`next_start`) zählen dafür nicht, damit ein Sprung der Wanduhr die Frist weder verlängert noch verkürzt.

**Vorschlag zur Behebung (F10), etwa 80–120 Zeilen mit Tests:**

1. **Herzschlag:** Er verlängert die Lease nur, solange sie nicht abgelaufen ist, und meldet sonst „nicht mehr dein Lauf“. Der Aufseher tötet dann das Kind wie bei `lost`. Der Kehrer verbucht `lease_lost`, und der Lauf beginnt nach dem Aufwachen neu, mit frischen Verbindungen.
2. **Kontingent:** Ein Versuch zählt höchstens `max_seconds` (`least(max_seconds, Wanduhr)` in `SLOT_SQL`). Eine Ruhephase kostet das Konto dann höchstens die Grenze.
3. **Diagnose:** Das Kind eines Laufs schickt wie der Pyramidenbau die **Klasse** des Fehlers mit, nie den Text (Q8). Der Aufseher schreibt sie in `run ended`. So ist `unknown` künftig zuzuordnen. Ob `failure_kind` den Lesefehler nach einer Ruhe besser benennen soll, entscheidet sich erst mit dieser Zeile.

## 4. Schnitt, Reihenfolge, Modell

| PR | Inhalt | Dateien | Umfang [A] | Modell, Effort |
|---|---|---|---|---|
| **PR 1** Aufträge | §2.1–§2.4, §2.7: Haken `read_turn` in `readers/limits.py`, Aufrufe an den Lesestellen (`readers/cog.py`, `zarr_reader.py`, `processing/core.py`, `mosaic.py`, `export.py`), Leitung im Kind (`jobs/child.py`), gemeinsame Hilfe für `pace`/`account` (`jobs/source_hosts.py`, `worker.py`, `overview_builder.py`, `display_import.py`, `display_convert.py`), Zähler `out:failed`, Grenzen aus `hosts.yaml` für alle Kinder (`processing/overview_build.py` bzw. neues `source_turn_limits`, `jobs/main.py`), Fehlerart nach GDAL-Meldung (`readers/failures.py`), Schätzung (`processing/plan.py`); Infoseite (Satz zu Aufträgen, `data-from` neu), M6-11 §9, Entscheidungslog | ~400 Code, ~450 Tests | **Opus, high**: Nebenläufigkeit über Leitung und Postgres, Sicherheitsweg. Review `reviewer` (Opus, high) |
| **PR 2** Adresse und Kacheln | §2.5, §2.6: Adresse und `Crawl-delay` in `pace` der Anzeige-Aufträge, `TurnKeeper` mit Adresse (F17-Reihenfolge), `policy_from_registry` gruppiert, `tile.py`, `pass_filter.py`, `aoi_cloud_filter.py`, Verklemmungstest; Takt je Adresse §12 (QS-2 erledigt), `adr/0039` §8.4 Nachtrag | ~200 Code, ~300 Tests | **Opus, high**; Review `reviewer` (Opus, high) |

- **Reihenfolge (Fassung 4):** M6-30 PR 2 (#566, gemergt) und M6-36 gemergt → Otto meldet sich → PR 1 auf dem Stand von `main` → PR 2 (gestapelt auf PR 1) → Ottos Prüflauf nach PR 1 (§6, und die Log-Zeile §2.7 aus einem lokalen Lauf).
- PR 1 baut auf M6-36 auf: Die Klasse des Fehlers in `run ended` kommt von dort, PR 1 nimmt die Leitung des Kinds in `jobs/child.py` und die Schleife in `jobs/worker.py` so, wie M6-36 sie hinterlässt.
- PR 1 setzt F9 um: `interval_s` 0,25 s für `data.geo.admin.ch` und 0,5 s für `data.bev.gv.at` in `hosts.yaml`, je mit dem Kommentar „vorläufig, Anfrage offen“ und angepasstem `reason`.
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
| Uhr der Frist | Wanduhr (Postgres) springt während des Wartens um 1 h: Die verlängerte Frist ändert sich nicht, gemessen wird mit der injizierten monotonen Uhr |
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

## 6b. Prüflauf für Otto: `m6-26-langlaeufer`

**Wozu:** belegen oder widerlegen, was §3c ableitet. Läuft jetzt, vor dem Bau.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 567 -Name m6-26-langlaeufer
```

**Was er tut:**

- Liest aus der lokalen Datenbank die Läufe der letzten 180 Tage, deren letzter Versuch nach der Wanduhr länger lief als `max_seconds`: Versuch, Status, Fehlerart, Grenze, `slot_seconds`, Fortschritt, Start und Ende.
- Liest für jeden davon die Zeilen des `worker` aus `docker compose logs` in dieser Zeit: `run ended` dieses Laufs mit `seconds` (monotone Uhr), `outcome` und `exitcode`, dazu Start, Ende, Fehler und Kehrer des `worker`.
- Liest aus dem Systemprotokoll von Windows die Ereignisse Energiesparmodus (Kernel-Power 42, 506), Aufwachen (Kernel-Power 107, 507; Power-Troubleshooter 1) und geänderte Systemzeit (Kernel-General 1) in dieser Zeit.
- Gibt Zeiten in UTC, Zahlen und Namen von Ereignissen aus. Keine Kennung eines Laufs (er heißt „Lauf 1“), kein AOI, keine Adresse. Liest nur, ruft keine Quelle ab, schreibt nichts in die Datenbank und nichts ins Repo.

<!-- local-check:m6-26-langlaeufer -->
```powershell
# M6-26 §3c: Laeufe, deren letzter Versuch laenger lief als seine Grenze; dazu die Zeilen des worker und die Ruhezeiten von Windows. Liest nur.
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$file = Join-Path $out 'langlaeufer.txt'
Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
$sql = @'
SELECT run_id, attempt, max_attempts, status, coalesce(error_kind, '-'), max_seconds, slot_seconds, progress,
       floor(extract(epoch FROM started_at))::bigint, ceil(extract(epoch FROM finished_at))::bigint,
       round(extract(epoch FROM finished_at - started_at))::int
FROM public.earthx_run
WHERE started_at IS NOT NULL AND finished_at IS NOT NULL AND finished_at > now() - interval '180 days'
  AND finished_at - started_at > make_interval(secs => max_seconds)
ORDER BY started_at;
'@
Write-Host 'Lese die Laeufe aus der lokalen Datenbank ...'
$lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -t -A -F , -P footer=off -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
$code = $LASTEXITCODE
if ($code -ne 0) { throw "psql endete mit Exit-Code $code" }
$rows = @($lines | Where-Object { $_ -ne '' })
$text = New-Object System.Collections.Generic.List[string]
if ($rows.Count -eq 0) { $text.Add('Kein Lauf in 180 Tagen, dessen letzter Versuch laenger lief als seine Grenze') }
$worker = @('worker stopped', 'worker database error', 'slot failed', 'runs with a lost lease handled', 'maintenance failed', 'listener failed')
$n = 0
foreach ($row in $rows) {
    $n = $n + 1
    $f = $row.Split(',')
    if ($f.Count -ne 11) { throw "unerwartete Zeile mit $($f.Count) Feldern" }
    $run = [long]$f[0]
    $most = [int]$f[5]
    $from = [DateTimeOffset]::FromUnixTimeSeconds([long]$f[8]).UtcDateTime
    $to = [DateTimeOffset]::FromUnixTimeSeconds([long]$f[9]).UtcDateTime
    $text.Add("Lauf ${n}: Versuch $($f[1]) von $($f[2]), $($f[3]), Fehlerart $($f[4]), Grenze $most s, Wanduhr $($f[10]) s, slot_seconds $($f[6]), Fortschritt $($f[7]) %")
    $text.Add('  Start ' + $from.ToString('yyyy-MM-dd HH:mm:ss') + ' UTC, Ende ' + $to.ToString('yyyy-MM-dd HH:mm:ss') + ' UTC')
    $since = $from.AddSeconds(-120).ToString('yyyy-MM-ddTHH:mm:ssZ')
    $until = $to.AddSeconds(120).ToString('yyyy-MM-ddTHH:mm:ssZ')
    Write-Host "Lese die Zeilen des worker fuer Lauf $n ..."
    $log = docker compose logs --no-color --no-log-prefix --since $since --until $until worker 2>$null
    $code = $LASTEXITCODE
    if ($code -ne 0) { throw "docker compose logs endete mit Exit-Code $code" }
    $measured = $null
    $found = 0
    foreach ($line in @($log)) {
        $j = $null
        try { $j = ConvertFrom-Json -InputObject ([string]$line) } catch { continue }
        if ($null -eq $j -or $null -eq $j.message) { continue }
        $msg = [string]$j.message
        $mine = ($null -ne $j.run) -and ([long]$j.run -eq $run)
        if (-not $mine -and -not ($worker -contains $msg) -and -not $msg.StartsWith('worker started')) { continue }
        $found = $found + 1
        $parts = @($j.timestamp, $msg)
        foreach ($key in @('attempt', 'outcome', 'seconds', 'exitcode', 'signal', 'peak_mb', 'blocks', 'error', 'runs', 'where')) {
            if ($null -ne $j.$key) { $parts += ($key + '=' + $j.$key) }
        }
        $text.Add('  worker: ' + ($parts -join ' | '))
        if ($mine -and $msg -eq 'run ended' -and [string]$j.attempt -eq $f[1]) { $measured = [double]$j.seconds }
    }
    if ($found -eq 0) { $text.Add('  worker: keine Zeile in dieser Zeit (Container seither neu angelegt?)') }
    $events = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; Id = @(1, 42, 107, 506, 507); StartTime = $from.ToLocalTime().AddMinutes(-2); EndTime = $to.ToLocalTime().AddMinutes(2) } -ErrorAction SilentlyContinue |
        Where-Object { $_.ProviderName -in @('Microsoft-Windows-Kernel-Power', 'Microsoft-Windows-Power-Troubleshooter', 'Microsoft-Windows-Kernel-General') } |
        Sort-Object TimeCreated)
    foreach ($e in $events) {
        $text.Add('  Windows: ' + $e.TimeCreated.ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ss') + ' UTC | ' + $e.ProviderName + ' ' + $e.Id)
    }
    if ($events.Count -eq 0) { $text.Add('  Windows: kein Ereignis zu Ruhe, Aufwachen oder Systemzeit in dieser Zeit') }
    if ($null -eq $measured) {
        $text.Add('  Ergebnis: keine Zeile run ended zu diesem Versuch; Uhr des worker unbekannt')
    } elseif ($measured -lt $most) {
        $text.Add("  Ergebnis: worker mass $measured s (monoton) unter der Grenze, Wanduhr $($f[10]) s: die Uhren liefen auseinander")
    } else {
        $text.Add("  Ergebnis: worker mass $measured s (monoton), mindestens die Grenze: die Grenze griff nicht")
    }
}
[System.IO.File]::WriteAllLines($file, [string[]]$text, $utf8)
$text | ForEach-Object { Write-Host $_ }
```
<!-- /local-check -->

Erwartet: `langlaeufer.txt` mit einem Absatz je Lauf, Exit-Code 0. Zeiten in UTC. Die Kennung des Laufs bleibt im Block. Das Systemprotokoll von Windows lesen geht ohne Adminrechte. Sind die Zeilen des `worker` weg, weil der Container seither neu angelegt wurde, sagen die Ereignisse von Windows allein noch, ob der Rechner in dieser Zeit ruhte.

## 6c. Prüflauf für Otto nach PR 1: `m6-26-takte`

**Reparatur (Fassung 7):** Ottos Lauf am 17.12. (20:00, `main` fd9a2a79) endete mit `column "recipe" does not exist`. Das Rezept liegt in `earthx_recipe.body`; der Block liest es jetzt über `recipe_id` wie `m6-26-auftraege`. Das SQL lief vorher gegen eine Wegwerf-Datenbank mit den echten Migrationen (§11). Aufruf mit der Nummer von PR 2.

**Wozu:** die Startwerte der Schätzung (§2.4: 2 Anfragen je Datei, 1 je Block) mit echten Zahlen vergleichen und sehen, wie lange Läufe auf Takte warten. Läuft nach dem Merge von PR 1 ([#571](https://github.com/oscipal/earthX/pull/571)), mit einem `worker` von `main` (Fassung 6).

**Vorher, von Hand und außerhalb des Blocks:** den `worker` von `main` nach dem Merge von PR 1 bauen und starten, dann im Frontend ein oder zwei Ausschnitte rechnen, am besten einer auf Sentinel-2 und einer auf swissALTI3D oder dem DGM des BEV. Der Block selbst startet nichts und ruft keine Quelle ab.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 572 -Name m6-26-takte
```

**Was er tut:**

- Liest die Zeilen des laufenden `worker` der letzten 24 Stunden aus `docker compose logs`: `run ended`, `source turns`, `source host paused`, `source guard tripped`.
- Liest aus der lokalen Datenbank für diese Läufe Grenze (`max_seconds`) und Zahl der Dateien (`resolved` im Rezept, `earthx_recipe.body` über `recipe_id`, wie `m6-26-auftraege`).
- Gibt je Lauf aus: Ende, Laufzeit nach der Uhr des `worker`, Grenze, Dateien, und je Host Takte, Anfragen und gewartete Sekunden; dazu Anfragen je Takt und den Anteil der Wartezeit an der Laufzeit. Hostnamen und Zahlen; keine Kennung eines Laufs (er heißt „Lauf 1“), kein AOI, keine Adresse, keine Datei. Liest nur.

<!-- local-check:m6-26-takte -->
```powershell
# M6-26 §2.4, §2.7: Takte, Anfragen und Wartezeit der Laeufe der letzten 24 Stunden. Liest nur.
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$file = Join-Path $out 'takte.txt'
Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue
Write-Host 'Lese die Zeilen des worker der letzten 24 Stunden ...'
$log = docker compose logs --no-color --no-log-prefix --since 24h worker 2>$null
$code = $LASTEXITCODE
if ($code -ne 0) { throw "docker compose logs endete mit Exit-Code $code" }
$ended = @{}
$turns = @{}
$events = New-Object System.Collections.Generic.List[string]
foreach ($line in @($log)) {
    $j = $null
    try { $j = ConvertFrom-Json -InputObject ([string]$line) } catch { continue }
    if ($null -eq $j -or $null -eq $j.message) { continue }
    $msg = [string]$j.message
    if ($msg -eq 'run ended' -and $null -ne $j.run) {
        $ended[[string]$j.run + '-' + [string]$j.attempt] = $j
    } elseif ($msg -eq 'source turns' -and $null -ne $j.run) {
        $key = [string]$j.run + '-' + [string]$j.attempt
        if (-not $turns.ContainsKey($key)) { $turns[$key] = New-Object System.Collections.Generic.List[object] }
        $turns[$key].Add($j)
    } elseif ($msg -eq 'source host paused' -or $msg -eq 'source guard tripped') {
        $parts = @($j.timestamp, $msg)
        foreach ($k in @('host', 'pause_s', 'guard_failed', 'guard_window_s', 'guard_pause_s')) {
            if ($null -ne $j.$k) { $parts += ($k + '=' + $j.$k) }
        }
        $events.Add('  ' + ($parts -join ' | '))
    }
}
$text = New-Object System.Collections.Generic.List[string]
if ($ended.Count -eq 0) { $text.Add('Kein Lauf in den letzten 24 Stunden beendet (worker von main nach dem Merge von PR 1 gestartet?)') }
$n = 0
foreach ($key in @($ended.Keys | Sort-Object)) {
    $n = $n + 1
    $e = $ended[$key]
    $run = [long]([string]$e.run)
    $sql = "SELECT r.max_seconds, (SELECT count(*) FROM jsonb_array_elements(CASE jsonb_typeof(rc.body->'inputs') WHEN 'array' THEN rc.body->'inputs' ELSE '[]'::jsonb END) i, jsonb_array_elements(CASE jsonb_typeof(i->'resolved') WHEN 'array' THEN i->'resolved' ELSE '[]'::jsonb END) e) FROM public.earthx_run r JOIN public.earthx_recipe rc USING (recipe_id) WHERE r.run_id = $run;"
    $row = $sql | docker compose exec -T postgres sh -c 'psql -X -q -t -A -F , -P footer=off -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    $code = $LASTEXITCODE
    if ($code -ne 0) { throw "psql endete mit Exit-Code $code" }
    $f = ([string]$row).Trim().Split(',')
    $most = '-'
    $files = '-'
    if ($f.Count -eq 2) { $most = $f[0]; $files = $f[1] }
    $seconds = [double]$e.seconds
    $text.Add("Lauf ${n}: Versuch $($e.attempt), $($e.outcome), $([math]::Round($seconds)) s nach der Uhr des worker, Grenze $most s, Dateien $files")
    if (-not $turns.ContainsKey($key)) { $text.Add('  keine Zeile source turns: kein Host mit Zeile in hosts.yaml gelesen, oder worker von vor PR 1'); continue }
    foreach ($t in $turns[$key]) {
        $perTurn = '-'
        if ([int]$t.turns -gt 0) { $perTurn = [math]::Round([double]$t.requests / [double]$t.turns, 1) }
        $share = '-'
        if ($seconds -gt 0) { $share = [math]::Round(100 * [double]$t.waited_s / $seconds) }
        $text.Add("  $($t.host): Takte $($t.turns), Anfragen $($t.requests), je Takt $perTurn, gewartet $($t.waited_s) s ($share % der Laufzeit)")
    }
}
if ($events.Count -gt 0) {
    $text.Add('Pausen und Schalter in dieser Zeit:')
    foreach ($line in $events) { $text.Add($line) }
}
[System.IO.File]::WriteAllLines($file, [string[]]$text, $utf8)
$text | ForEach-Object { Write-Host $_ }
```
<!-- /local-check -->

Erwartet: `takte.txt` mit einem Absatz je Lauf, Exit-Code 0. Auf Sentinel-2 (S3, kein Abstand) sollte „gewartet“ nahe 0 liegen; auf `data.geo.admin.ch` etwa Takte × 0,25 s, auf `data.bev.gv.at` Takte × 0,5 s, mehr, wenn der Harvest zugleich läuft. „Anfragen je Takt“ deutlich über 1 hieße: Die Startwerte der Schätzung sind zu niedrig, ich stelle sie nach (F3, §8).

**Ergebnis (Otto, 17.12.2026, 20:27, Block aus #572, `worker` von `main`) [O]:** Lauf 1, erfolgreich, 8 s nach der Uhr des `worker`, Grenze 600 s, 1 Datei. `data.geo.admin.ch`: 5 Takte, 28 Anfragen (5,6 je Takt), 4 s gewartet (48 % der Laufzeit). Damit ist belegt: Der reparierte Block läuft, und der Takt aus PR 1 greift für Läufe auf der FSDI.

- **Anfragen je Takt:** 5,6 statt der angenommenen 1 je Takt. GDAL bündelt in einem Takt mehrere Bereichsanfragen. Für die Wartezeit zählen die Takte, nicht die Anfragen. Die Schätzung (§2.4) rechnet aber mit Anfragen und überschätzt die Wartezeit damit eher. Für eine Kalibrierung reicht ein einzelner Lauf nicht; sie bleibt Folge (F3, §8).
- **Gewartet:** 4 s statt etwa 5 × 0,25 s. Die Ursache ist offen: Möglich sind ein gleichzeitiger Harvest auf demselben Host oder die Wartezeit bis zum ersten Takt nach einem früheren Abruf. Weitere Läufe zeigen es; die Frist des Laufs wächst ohnehin um die Wartezeit (§2.4).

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

**F9 — Abstand für `data.geo.admin.ch` und `data.bev.gv.at` in `hosts.yaml`?** (beantwortet: 1, vorläufig, §7a; neu in Fassung 2; Herkunft und Rechnung §3a. Änderung an `hosts.yaml` nur mit Ottos OK; Otto fragt ggf. bei swisstopo/BEV nach)
1. `data.geo.admin.ch` 0,25 s (der Wert aus `adr/0032` F4 für Dateien der FSDI), `data.bev.gv.at` 0,5 s; Verbindungen bleiben 6, `timeout_s` von BEV bleibt 30. Umsetzung in PR 1 mit geändertem `reason`. Antworten swisstopo oder BEV mit einer Zahl, gilt deren Zahl. 400 km² swissALTI3D: +5–11 min, BEV: +3,5–7 min **(Empfehlung)**
2. Beide 0,2 s: swissALTI3D 400 km² +4–9 min; der Pyramidenbau nimmt dann `max(hosts.yaml, 0,25 s)`, damit F4 hält
3. Bei 1 s bleiben, bis swisstopo und BEV antworten; Läufe dauern so lange wie in §3 (400 km² swissALTI3D 20–45 min), scheitern aber nicht (§2.4)
4. Eigener Abstand für Dateien (`file_interval_s`, z. B. 0,25 s) neben 1 s für die API desselben Hosts: Harvest bleibt bei 1 s; braucht ein zweites Feld in `hosts.yaml`, im Lader und in jeder Politik

**F10 — Befund §3c (Lauf mit 13 192 s bei einer Grenze von 600 s, Ende `unknown`): wohin mit der Behebung?** (beantwortet: 1, eigene Aufgabe M6-36, §7a; neu in Fassung 3; gilt, wenn `m6-26-langlaeufer` die Ursache bestätigt: `seconds` unter 600 und eine Ruhephase. Zeigt der Block etwas anderes, plane ich den Befund neu und frage erneut)
1. Eigene kleine Aufgabe, ein PR, Stufe B, Nummer von Otto: Herzschlag ohne Verlängerung einer abgelaufenen Lease, Kontingent je Versuch höchstens `max_seconds`, Klasse des Fehlers in `run ended` (§3c, 80–120 Zeilen). Sie berührt weder `gateway` noch den Koordinator und braucht deshalb M6-30 PR 2 nicht. Sie kommt **vor** M6-26 PR 1, weil beide `jobs/worker.py` und `jobs/child.py` ändern. Die Uhr der Frist (§2.4) bleibt in M6-26 PR 1 **(Empfehlung)**
2. In M6-26 PR 1: ein PR weniger, aber PR 1 wächst über 400 Zeilen und mischt Takt mit Lease und Kontingent
3. Nur die Diagnose (Klasse des Fehlers in `run ended`) jetzt als kleiner PR, Lease und Kontingent erst, wenn es im Betrieb auftritt

## 7a. Antworten Otto (17.12.2026)

- **F1–F8 = 1**, jeweils die Empfehlung: Takt je Lesevorgang über die Leitung (F1); warten, solange die Laufzeit reicht, sonst `source_timeout` (F2); Schätzung mit Takt, sichtbar nur in der vorhandenen Dauer (F3); Fehlversuche aus der curl-Meldung (F4); Anzeige-Aufträge: strengere Grenze in PR 1, Adresse und `Crawl-delay` in PR 2 (F5); Kachelroute gruppiert mit Reihenfolge der Plätze, kein Abstand (F6); `timeout_s` je Lesevorgang für Läufe (F7); Schnitt PR 1 Aufträge, PR 2 Adresse und Kacheln (F8).
- **Auflage zu F3:** Die Schätzung muss den Takt so oder so einrechnen, damit kein Lauf an `runtime_exceeded` scheitert. Dazu die Präzisierung in §2.4 (Frist wächst um Wartezeit über dem geschätzten Anteil, höchstens 4 × `max_seconds`).
- **Nachfrage zur Herkunft der Abstände:** beantwortet in §3a (eigene Vorsicht).
- **Bau erst nach dem Merge von M6-30 PR 2** (Fassung 2; durch die Reihenfolge unten ergänzt).

**Fassung 4 (17.12.2026, zu Fassung 3):**

- **F9 = 1, vorläufig:** `data.geo.admin.ch` 0,25 s, `data.bev.gv.at` 0,5 s; Verbindungen bleiben 6, `timeout_s` von BEV bleibt 30. Otto fragt bei swisstopo und BEV nach. Bis zur Antwort gelten diese Werte. In `hosts.yaml` stehen sie mit dem Kommentar „vorläufig, Anfrage offen“ (in Englisch wie die übrigen Kommentare der Datei: `provisional, request to the provider open`). Antwortet ein Anbieter mit einer Zahl, gilt dessen Zahl, und der Kommentar entfällt. Umgesetzt in PR 1 (§4, §9).
- **F10 = eigene Aufgabe M6-36**, vor M6-26 PR 1: Der Herzschlag verlängert keine abgelaufene Lease, ein Versuch belastet das Konto höchstens mit `max_seconds`, und `run ended` nennt die Klasse des Fehlers (§3c). In M6-26 PR 1 bleibt nur die monotone Uhr der verlängerten Frist (§2.4).
- **Reihenfolge:** PR 1 startet erst, wenn #566 und M6-36 gemergt sind; Otto meldet sich. #566 ist am 17.12.2026 gemergt.
- **Prüfblock `m6-26-langlaeufer`** (§6b) bleibt; sein Ergebnis gehört zu M6-36. Zeigt er, dass die Grenze nicht griff (`seconds` ≥ 600), ändert sich der Inhalt von M6-36, nicht dieser Plan.

**Fassung 6 (17.12.2026, Antworten zu den Fragen in [#571](https://github.com/oscipal/earthX/pull/571)):** alle = Empfehlung.

- **1:** Pyramiden- und Anzeige-Kinder schicken die Fehlerart erst mit PR 2; bis dahin zählen nur Läufe und Exporte Fehlversuche unter `out:failed`.
- **2:** Wiederholungen des `gateway` bei Zarr bleiben in einem Takt (bis zu 3 Versuche zählen als 1 Anfrage); beobachtet wird mit der Log-Zeile `source turns` (§2.7).
- **3:** Wartet ein Lauf auf einen Takt, der nicht mehr in die Frist passt, endet er weiter als `source_timeout`; keine eigene Art, kein neuer Text im Frontend.
- **4:** Der Takt-Anteil der Schätzung zählt gegen das Tageskontingent des Kontos.
- **Prüflauf `m6-26-takte`** (§6c): macht Otto nach dem Merge von PR 1 mit dem `worker` von `main`.

**Antworten zu #572 (PR 2), 17.12.2026:**
- **1 = 1:** Ungenutzte Takte beim Wechsel von Adresse und Host bleiben, beobachtet mit `source turns`.
- **2 = 1:** Die doppelte Log-Zeile `dns` und die mögliche andere Adresse bei DNS mit Round-Robin bleiben so.
- Beide Punkte kommen als Beobachtungspunkte auf die Merkliste des M6-Chats; eine Folgeaufgabe gibt es jetzt nicht.
- Der wacklige Test `test_boundary_build.py::test_a_second_build_at_the_same_time_ends_before_it_reads` stammt aus A21a (#565) und geht an den A-Chat, nicht in PR 2. Die Größe von PR 2 über dem Richtwert ist in Ordnung.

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
| `backend/catalog/hosts.yaml` | F9 = 1 vorläufig: `interval_s` 0,25 s (`data.geo.admin.ch`) und 0,5 s (`data.bev.gv.at`), angepasster `reason`, Kommentar „vorläufig, Anfrage offen“ | PR 1 |
| `docs/adr/0032` §8.2 | F9 = 1: Nachtrag, dass F4 (0,25 s) über `hosts.yaml` wieder für den Bau gilt | PR 1 |
| `deploy/proxy/about/crawler.html` | Satz zu den Aufträgen: Datendateien für Ausschnitt und Berechnung halten die Verbindungen und den Abstand der Tabelle, über alle Instanzen; `data-from="jobs.connections"` entfällt bzw. zeigt auf die Tabelle | PR 1 |
| `docs/plans/m6/m6-11-ausgehende-ip.md` §9 | Zeilen „Takt je Adresse …“ und „Lesen der Datendateien in Aufträgen …“: gebaut mit M6-26 | PR 1, PR 2 |
| `docs/plans/querschnitt/takt-je-adresse.md` §12 | QS-2 erledigt, Verklemmungstest aus dem Backlog gebaut (seit QS-1b vorhanden, mit PR 2 für die Kacheln ergänzt) | PR 2 |
| `docs/plans/m6/m6-30-harvest-ohne-scan-muster.md` §2.8 | „M6-26 gebaut“ am Absatz F5 | PR 1 |
| `adr/0039` §8.4 | Nachtrag: Anzeige-Aufträge mit Adresse und `Crawl-delay` | PR 2 |
| `docs/ENTSCHEIDUNGSLOG.md` | dieser Plan; Antworten; je PR eine Zeile | alle |
| `docs/betrieb.md` (Kontingent, §4.3) | ein Versuch zählt höchstens `max_seconds` | M6-36, nicht hier |

## 10. Log-Zeile

| Datum | Kurzfassung | Status | Dokumente |
|---|---|---|---|
| 2026-12-17 | M6-26 Plan: Läufe und Exporte des `worker` lesen heute ohne Platz, Abstand und Unterbrecher; Vorschlag Takt je Lesevorgang über die Leitung zum Aufseher mit Grenzen aus `hosts.yaml` für alle Kinder, Fehlversuche unter `out:failed` ohne Bremse, Schätzung mit Takt; Kachelroute gruppiert (heute wirkungslos) mit Reihenfolge der Plätze; Bau nach M6-30 PR 2; Fragen F1–F8 | Vorschlag, Antworten offen | dieser Plan |
| 2026-12-17 | M6-26 Antworten Otto zu #567: F1–F8 = 1; Auflage zu F3: kein Lauf scheitert am Takt (Frist wächst um Wartezeit über der Schätzung, höchstens 4 × `max_seconds`); Herkunft der Abstände in `hosts.yaml` geklärt (§3a: eigene Vorsicht, FSDI 1 s aus dem Blättern der STAC-API in M5-08, BEV „wie die FSDI“ in M5-09); neue Frage F9 (FSDI 0,25 s wie `adr/0032` F4, BEV 0,5 s); Bau erst nach M6-30 PR 2 | F1–F8 fest, F9 offen | dieser Plan |
| 2026-12-17 | M6-26 Fassung 3: Prüflauf `m6-26-auftraege` (Otto): 2 Läufe in 180 Tagen, beide S3; FSDI und BEV bleiben Schätzung. Befund: ein Lauf mit 13 192 s Wanduhr bei 600 s Grenze, Ende `unknown`; nach dem Code weder verwaist noch spät verbucht (das schriebe `lease_lost`), wahrscheinlich liefen Wanduhr (Postgres) und monotone Uhr (Grenze) auseinander, etwa durch Ruhe des Rechners; der Herzschlag verlängert eine abgelaufene Lease; `slot_seconds` belastet das Konto mit der Wanduhr. Eigener Befund, nicht M6-26; nur die Uhr der Frist kommt in PR 1. Prüfblock `m6-26-langlaeufer`; Frage F10 | Befund, F10 offen | dieser Plan |
| 2026-12-17 | M6-26 Antworten Otto zu Fassung 3: F9 = 1 vorläufig (FSDI 0,25 s, BEV 0,5 s, Kommentar „vorläufig, Anfrage offen“ in `hosts.yaml`, Otto fragt bei swisstopo und BEV nach); F10 = eigene Aufgabe M6-36 vor PR 1; PR 1 startet erst, wenn #566 und M6-36 gemergt sind | fest (F9 vorläufig) | dieser Plan |
| 2026-12-17 | M6-26 Antworten Otto zu #572: Frage 1 = 1 (ungenutzte Takte im Wechsel bleiben, Beobachtung mit `source turns`), Frage 2 = 1 (doppelte Zeile `dns`, Round-Robin bleiben); beides Beobachtungspunkte auf der Merkliste des M6-Chats, keine Folgeaufgabe; wackliger Test der Grenzen an den A-Chat; Größe ok | fest | dieser Plan §7a |
| 2026-12-17 | M6-26 Prüflauf `m6-26-takte` (Otto, 20:27, Block aus #572): 1 Lauf auf `data.geo.admin.ch`, 8 s, 5 Takte, 28 Anfragen, 4 s gewartet; Block repariert und Takt belegt; Kalibrierung der Schätzung bleibt Folge | Beleg | dieser Plan §6c |
| 2026-12-17 | M6-26 PR 2 gebaut (#572): Anzeige-Aufträge mit Takt der Adresse (Hosts ohne Zeile, nicht in `address_separate`) und `Crawl-delay` über alle Instanzen (mit der Abrechnung, höchstens 30 s); Kinder von Pyramidenbau und Kopien schicken die Fehlerart; Kachelroute gruppiert (heute ohne Wirkung), zweite Szene nimmt alle Plätze auf einmal, Filter mit Adresse; Block `m6-26-takte` repariert | gebaut, Review offen | dieser Plan, Takt je Adresse §12, `adr/0039` §8.4, M6-11 §9 |
| 2026-12-17 | M6-26 Antworten Otto zu #571 (PR 1), Fragen 1–4 = Empfehlung: Fehlerart der Pyramiden- und Anzeige-Kinder in PR 2; Zarr-Wiederholungen bleiben in einem Takt, beobachtet mit `source turns`; `source_timeout` bleibt; Takt-Anteil zählt gegen das Kontingent. `m6-26-takte` nach dem Merge mit dem `worker` von `main` | fest | dieser Plan |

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

Fassung 3, nur Doku:

| Lauf | Ergebnis |
|---|---|
| SQL des Blocks `m6-26-langlaeufer` gegen eine Wegwerf-Datenbank mit nachgebauter `earthx_run` und vier erfundenen Läufen (über der Grenze, unter der Grenze, älter als 180 Tage, noch laufend) | nur der erste, 11 Felder; Datenbank danach gelöscht |
| Regeln der Vorprüfung aus `scripts/local-check.ps1` (die drei Muster, in Python nachgebildet) über beide Blöcke | keiner abgelehnt; zwei Blöcke, zwei Marker |
| dieselben drei Testdateien wie oben | siehe PR-Text |

Nicht geprüft: Der PowerShell-Teil (Zeilen von `docker compose logs`, `Get-WinEvent`) läuft erst bei Otto.

Fassung 6, nur Doku: `pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py backend/tests/test_local_check_script.py` (Ergebnis im PR-Text).
| SQL des reparierten Blocks `m6-26-takte` (Fassung 7) gegen eine Wegwerf-Datenbank mit allen Migrationen des Repos (`apply_migrations`), ein Lauf mit Rezept, einer mit kaputten `inputs`, einer fehlend | `600,3`, `600,0`, leer; das alte SQL endet dort mit Ottos Fehler; Datenbank danach gelöscht |
