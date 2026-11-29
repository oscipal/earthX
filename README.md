# EarthX

Web-Plattform für Geo- und Satellitendaten. Der frühere BIOMASS-Prototyp
(`backend/app/`) ist entfernt (`docs/adr/0008-prototyp-entfernen.md`); als
Referenz bleibt er über den Tag `prototype-biomass` abrufbar. Die
Zieltopologie unter `backend/earthx/` trägt jetzt die ganze Plattform.

**Planung und Entscheidungen liegen in [`docs/`](docs/)**, verbindlich in
dieser Reihenfolge: [`docs/ENTSCHEIDUNGEN_2026-09-18.md`](docs/ENTSCHEIDUNGEN_2026-09-18.md)
> [`docs/KLAERUNGEN.md`](docs/KLAERUNGEN.md) > Plandokumente
(`architekturplan.md`, `projektplan.md`, `projektuebersicht.md`) >
[`CLAUDE.md`](CLAUDE.md). Der laufende Aufgabenschnitt für den aktuellen
Meilenstein steht unter [`docs/plans/`](docs/plans/), jede Entscheidung als
Zeile in [`docs/ENTSCHEIDUNGSLOG.md`](docs/ENTSCHEIDUNGSLOG.md).

```
earthX/
  backend/
    earthx/            # Zieltopologie: gateway, catalog, adapters, api, …
                        # (Modulgrenzen: docs/architekturplan.md 3.1)
  frontend/             # React + TypeScript + Vite
  docker-compose.yml     # Zieltopologie: api, tiler, worker, harvester, postgres, objectstore
  compose/objectstore/    # Garage-Konfiguration und Bootstrap-Skripte (M3-23, adr/0012)
  docs/                  # Planung, Architektur, ADRs, Entscheidungslog
```

---

## 1. Stand (Meilenstein M4)

M4 macht aus der Betrachtungsplattform eine Rechenplattform: Ein **Rezept**
beschreibt eine Verarbeitung so vollständig, dass dieselbe Operator-Implementierung
sie als Vorschau im `tiler`, als Job im `worker` und offline im lokalen Runner mit
übereinstimmendem Ergebnis ausführt. Ein zweiter identischer Auftrag kommt aus
dem Cache, wenn alle Eingaben eine Fassung tragen.

- **Rezept und Operatoren** (`adr/0014`): Hash des kanonischen Rezepts nur
  intern; Operatoren **Band-Math**, **Reprojektion/Resampling** (mit weiteren
  Resampling-Methoden), **Masking** und **Normalisierung**; Statistik, Einheiten
  und Methodentext je Ergebnis; `recipe.json` und `citation.bib` in jedem ZIP.
- **Jobs** (`adr/0013`, `adr/0015`): Queue und Worker-Hülle in `jobs`, Job-Schnittstelle
  in der Form von OGC API – Processes unter `/processing` (ohne Konformitätsanspruch),
  Fortschritt per SSE, Ergebnisse privat im Objektspeicher, nur über signierte
  URLs, Ablauf nach 7 Tagen. **Export über dem Deckel** und **Mosaik ganzer Szenen
  je Überflug** laufen als Job.
- **Viewer:** Processing-Panel aus den Schemas der Operatoren mit
  Kostenschätzung, **Vorschau** (T1) auf der Karte, Job-Ergebnis als Layer,
  Batch, **Mosaik im Kachel-Pfad** je Überflug, Farbskala und Einheit aus der
  Statistik, **Permalink** („Share“) und „Load recipe…“.
- **Lokaler Runner** (`adr/0016`): `earthx.runner` und die Stufe `runner` im
  `Dockerfile`, offline, gehärtet; Ergebnisse sind `self_attested` und kommen nie
  in den Cache (siehe unten).
- **Umbau:** Adapter-Interface nach `adr/0011` (`AdapterSpec`), Lock-Datei für die
  Backend-Pakete, `.gitattributes` mit LF, Importverträge für `objectstore` und
  `runner` (16 Verträge).

Belege je Abnahmekriterium, die lokale Prüfanleitung und die Liste „Nach M4
vorgemerkt“: [`docs/plans/m4/m4-20-abnahme.md`](docs/plans/m4/m4-20-abnahme.md)
(Aufgabenschnitt: [`docs/plans/m4/m4-processing-kern.md`](docs/plans/m4/m4-processing-kern.md)).
Einen echten Job einmal durchspielen: `scripts/try-job.ps1` (Abschnitt
„Job-Schnittstelle“).

Noch **nicht** enthalten: Login und Quotas (M6); Datacube (M6); Health-Status,
Harvester-Zeitplan und Hybrid-Suche (M5); der neue App-Rahmen und die
Basiskarte mit Projektion (UI-01, UI-02, nach M4 geplant). Weitere Punkte stehen
unter „Nach M4 vorgemerkt“ im Abnahmebericht.

### Aus M3

M3 trägt **drei token-freie Datensätze** durch denselben Viewer, darunter die
erste Quelle ganz ohne Such-API:

- **Sentinel-2 L2A** (`sentinel-2-c1-l2a`), Earth Search v1 (Element 84),
  Format **COG**, föderierte Suche. Zoomstufen z0–z19, Quicklooks direkt vom
  Asset-Host (kein Proxy, D14).
- **Sentinel-2 L2A (Zarr3)**, EOPF Sentinel Zarr
  Samples Service (EODC), Format **Zarr** (v3), föderierte Suche. Zoomstufen
  z8–z14; die Quelle führt selbst den Status „staging“ (in Registry und
  Oberfläche sichtbar) und keinen Quicklook. Die Abnahme hängt nicht am
  Fortbestand dieser Quelle: Der Zarr-Lesepfad ist zusätzlich gegen ein
  synthetisches Mini-Zarr getestet, ohne jeden Netzzugriff (D24).
  **Seit dem 25.10.2026 nicht mehr im Katalog** (`docs/adr/0017-ein-sentinel-2-datensatz.md`):
  Seine ID antwortet mit `410 Gone`; der Zarr-Lesepfad bleibt und wird auf
  synthetischen Stores getestet.
- **Copernicus DEM GLO-30** (`cop-dem-glo-30`), direkt aus dem AWS-Open-Data-Bucket,
  Format **COG**, **ohne Such-API**: Die 26 450 Items erzeugt ein Einmal-Befehl
  aus der Kachelliste des Buckets und schreibt sie in den eigenen Katalog
  (pgstac; `adr/0009`). Keine Zeitachse: Der Datensatz wird nie nach Datum
  gefiltert; die Oberfläche nennt den Aufnahmezeitraum.

Was M3 dazu bringt:

- **Suche:** eine gemischte Suche über eigene und föderierte Collections mit
  einer STAC-Antwort und gekennzeichneten Teilergebnissen (`adr/0005`);
  Polygon-AOIs suchen über `intersects`, `ids` wird durchgereicht;
  Datensatz-Auswahl mit Umschalt-Knöpfen (Mehrfachauswahl), Dropdown der
  Treffer je Datensatz, „Load more“ und der Datums-Fallback (±7, ±30, ±90 Tage,
  `architekturplan.md` 5.2).
- **AOI:** Punkt, Rechteck, Polygon; **Upload** von **GeoJSON, KML und
  Shapefile (ZIP)** über das Backend (`POST /aoi/upload`, einheitliche
  Prüfung, nichts wird gespeichert); **Ortssuche** mit Umriss oder Bounding Box
  über Nominatim (`POST /geocode`, standardmäßig aus, siehe unten).
- **Ansicht und Download:** Die Vollauflösung zeigt mit AOI nur den Zuschnitt,
  ohne AOI die ganze Szene; der Download folgt der Ansicht, in **nativer
  Auflösung** (nie automatisch verkleinert, Deckel 500 MB) und mit einer
  **Maske** für die Fläche des AOI-Polygons (die Datendatei behält jedes Pixel
  der Quelle). Jede erzeugte Datei wird vor dem Ausliefern geprüft.
- **Coverage:** Heatmap je Datensatz, für den DEM die Fläche der Kacheln aus den
  eigenen Items; der Weltüberblick fragt den sichtbaren Ausschnitt ab.
- **Topologie:** **Garage** ersetzt MinIO als S3-kompatibler Objektspeicher
  (`adr/0012`); Python 3.12 in Backend, CI und Image; kein Prozess schreibt
  Koordinaten oder Query-Strings ins Log.
- **Architektur:** Das Adapter-Interface ist aus den drei Quellen abgeleitet
  (`adr/0011`, angenommen); der Umbau war der erste Schritt von M4.

Vollständige Belege je Abnahmekriterium und die Liste der offenen Punkte:
[`docs/plans/m3/m3-15-abnahme.md`](docs/plans/m3/m3-15-abnahme.md) (Aufgabenschnitt:
[`docs/plans/m3/m3-dritte-quelle-und-interface.md`](docs/plans/m3/m3-dritte-quelle-und-interface.md)).
Die Belege für M2 stehen in
[`docs/plans/m2/m2-12-abnahme.md`](docs/plans/m2/m2-12-abnahme.md).

---

## 2. Lokal starten: die neue Topologie

Die Zieltopologie braucht **Docker** (Docker Desktop oder Docker Engine mit
dem `compose`-Plugin) und sonst nichts — kein Python, kein Node, kein Konto
und kein Token. Alles läuft in Containern.

1. **Repo klonen und hineinwechseln**, falls noch nicht geschehen:
   ```bash
   git clone <URL-dieses-Repos>
   cd earthX
   ```
2. **`.env` aus der Vorlage anlegen.** Sie enthält nur lokale Platzhalter,
   keine echten Zugangsdaten:
   ```bash
   cp .env.example .env
   ```
3. **Alles starten:**
   ```bash
   docker compose up
   ```
   Das baut beim ersten Mal die Images (dauert ein paar Minuten) und startet
   dann sechs Dienste: `postgres`, `objectstore` (Garage, M3-23), sowie die
   vier Prozesse `api`, `tiler`, `worker`, `harvester`. Vier weitere Schritte
   laufen einmalig vorweg und beenden sich danach von selbst: `pgstac-migrate`
   (richtet das STAC-Schema in Postgres ein), `catalog-load` (schreibt die
   Sentinel-2-Collection und die Cache-Tabelle hinein), `objectstore-secrets`
   (legt beim ersten Start Zugangsdaten für den Objektspeicher an, seit M4-06
   auch je einen Schlüssel für `worker` und `api`, seit M4-13c-5 auch für
   `tiler`, in eigenen Volumes) und
   `objectstore-init` (legt darüber die Schlüssel und den Bucket an und setzt
   die Ablaufregel für `results/`: 7 Tage, offene Multipart-Uploads nach
   1 Tag). Das ist normal — nur die sechs Dienste oben sollen dauerhaft
   laufen. `worker` startet nur, wenn die Ablaufregel am Bucket steht und die
   Tabellen der Warteschlange da sind (Migration `006`, angewandt von
   `catalog-load`; seit M4-08a). Eine
   bestehende Datenbank braucht nach M3-11a (neues Feld
   `earthx:source.item_holding`) einmal einen neuen Lauf von `catalog-load`,
   damit die Collection-Dokumente das Feld tragen; ein normaler
   `docker compose up` erledigt das von selbst.
4. **Warten, bis es bereit ist.** Im Terminal laufen die Logs aller Dienste
   durch. Es ist fertig, wenn keine Fehler mehr erscheinen und `api` seine
   Startzeile zeigt (z. B. `Uvicorn running on http://0.0.0.0:8000`). Im
   Zweifel in einem zweiten Terminal prüfen:
   ```bash
   docker compose ps
   ```
   Alle Dienste sollten `healthy` zeigen.
5. **Zum Beenden:** <kbd>Ctrl+C</kbd> im laufenden Terminal, danach optional
   ```bash
   docker compose down
   ```
   um die Container zu entfernen (die Daten in den Volumes `postgres-data`,
   `objectstore-data`, `objectstore-secrets`, `objectstore-key-jobs`,
   `objectstore-key-api` und `objectstore-key-tiler` bleiben dabei erhalten;
   `docker compose down -v` löscht auch sie).
6. **Zugangsdaten des Objektspeichers auslesen** (z. B. für die `aws`-CLI),
   ohne die Topologie neu zu starten:
   ```bash
   docker compose run --rm --no-deps objectstore-secrets show
   ```
   Gibt `S3_ACCESS_KEY`, `S3_SECRET_KEY` und `S3_BUCKET` auf dem eigenen
   Terminal aus, sonst nirgends; dazu die drei Dienstschlüssel
   (`S3_JOBS_*`, `S3_API_*`, `S3_TILER_*`). `.env` legt nur den ersten fest, die
   Dienstschlüssel werden immer erzeugt.
7. **Ablaufregel prüfen** (M4-06):
   ```bash
   docker compose logs objectstore-init
   ```
   zeigt `lifecycle rule results-7d set (prefix results/, expire after 7 days,
   abort multipart after 1 day)` — ohne Schlüssel oder Secret.
8. **Worker prüfen** (M4-08a):
   ```bash
   docker compose ps worker
   docker compose logs worker
   ```
   `worker` zeigt `healthy`, das Log `worker started with 2 slots` und keine
   Fehler. Er holt Läufe aus Postgres ab, höchstens 4 gleichzeitig und 2 je
   Quell-Host (die Zeile `earthx_job_limits`), und rechnet jeden in einem
   eigenen Kindprozess. Routen zum Einreihen folgen mit M4-08b.

### Einen STAC-Browser auf den eigenen Katalog richten

Sobald `docker compose up` läuft, ist der Katalog unter
**`http://localhost:8000/stac`** als STAC-API lesbar. Ein "STAC-Browser" ist
nur eine Web-Oberfläche, die diese Adresse anspricht und Collections/Items
grafisch anzeigt — er läuft selbst **nicht** in diesem Repo, sondern separat
(z. B. als eigener Docker-Container):

1. In einem **neuen, zweiten Terminal** (die Topologie aus Schritt 2 muss
   weiterlaufen) den offiziellen STAC-Browser starten. Die Katalog-Adresse
   wird über die Umgebungsvariable `SB_catalogUrl` gesetzt (kein CLI-Flag):

   **Unter Docker Desktop (Windows/macOS)** sieht der Browser-Container den
   Host nicht als `localhost`, sondern als `host.docker.internal`:
   ```bash
   docker run --rm -p 8080:8080 -e SB_catalogUrl="http://host.docker.internal:8000/stac" ghcr.io/radiantearth/stac-browser:latest
   ```

   **Unter Linux** (Docker Engine ohne Docker Desktop) funktioniert
   `localhost` direkt:
   ```bash
   docker run --rm -p 8080:8080 -e SB_catalogUrl="http://localhost:8000/stac" ghcr.io/radiantearth/stac-browser:latest
   ```
2. Im Browser **`http://localhost:8080`** öffnen.
3. Es erscheint die Landing Page des Katalogs mit den Collections:
   **Sentinel-2 L2A** (`sentinel-2-c1-l2a`, COG) und **Copernicus DEM GLO-30**
   (`cop-dem-glo-30`, COG; Items erst nach dem Schritt unten). Auf eine Collection klicken
   zeigt ihre Beschreibung und Lizenz; **„Items"** öffnet die Suche und
   zeigt Treffer aus der jeweiligen Quelle, durch den eigenen Katalog
   gereicht.
4. Fertig — das ist die Abnahme aus `docs/plans/m1/m1-fundament.md` Abschnitt 5,
   Punkt 1: ein STAC-Browser kann den eigenen Katalog lesen, jetzt für alle
   Datensätze.

Ohne einen separaten Browser lässt sich die API auch direkt ansehen:
`http://localhost:8000/stac` liefert die Landing Page als JSON,
`http://localhost:8000/stac/collections/sentinel-2-c1-l2a/items` bzw.
`.../collections/cop-dem-glo-30/items` je eine Trefferliste (JSON in
einem Browser-Tab ist weniger übersichtlich als ein STAC-Browser, aber ohne
einen zweiten Container zu prüfen).

### Den dritten Datensatz laden: Copernicus DEM GLO-30 (M3-11b)

Anders als die beiden Sentinel-2-Einträge hat der DEM keine eigene Such-API
(`adr/0009`): Seine 26 450 Items entstehen einmalig aus der Kachelliste des
AWS-Buckets und werden in den eigenen Katalog geschrieben. `catalog-load`
kennt die Collection selbst schon (Schritt 3 oben), aber ohne diesen Schritt
liefert eine Suche danach `0` Treffer.

1. Die Zieltopologie muss laufen (`docker compose up`).
2. In einem **neuen Terminal**:
   ```bash
   docker compose run --build --rm materialize cop-dem-glo-30
   ```
   Das läuft einmalig durch (rund 30 Anfragen an den Bucket, keine Bilddaten)
   und endet mit einer Zeile wie `cop-dem-glo-30: loaded (source version …);
   26450 items written, 0 deleted; …`. Ein erneuter Lauf ohne Änderung an der
   Quelle endet stattdessen mit `unchanged` und schreibt nichts.
3. Danach zeigt `http://localhost:8000/stac/collections/cop-dem-glo-30/items`
   Treffer, und der Viewer findet den Datensatz über die Datensatz-Knöpfe in
   der Suchkachel (M3-10).

Absichtlich **kein** Compose-Dienst, der bei `docker compose up` mitläuft
(`profiles: ["materialize"]`): Der Befehl reicht bis zu einer echten externen
Quelle, und weder ein gewöhnlicher lokaler Start noch die CI sollen sie
anfragen.

### swissALTI3D laden (M5-08)

Auch swissALTI3D (`swissalti3d`) hat Items im eigenen Katalog: rund 45 000 Kacheln zu 1 km
mit je einem bis drei Ständen, aus der STAC-API der FSDI (`data.geo.admin.ch`). Geladen wird
je Kachel nur der jüngste Stand. Der Lauf liest nur Metadaten, rund 1 000 Seiten zu 100 Items
mit 1 s Abstand, also etwa 17 Minuten. In PowerShell 5.1, bei laufender Topologie:

```powershell
docker compose run --build --rm materialize swissalti3d
```

Der Bericht nennt ersetzte Stände unter `withheld`. Ein zweiter Lauf ohne Änderung der
Collection (`ETag` und `updated`, ohne bedingte Anfrage gelesen) endet mit `unchanged`;
`--force` hinter der ID lädt trotzdem neu. Der Live-Smoke prüft die Quelle mit neun Anfragen.
Er läuft täglich in GitHub
Actions (Workflow „Live smoke“, von Hand über „Run workflow“) oder lokal aus der Repo-Wurzel in
einer Python-Umgebung mit `backend/requirements-dev.lock`:

```powershell
python -m pytest backend/tests_live/test_swissalti3d_smoke.py
```

### Quellen ernten (M5-19)

Der Harvest liest die Kataloge der Quellen unter `backend/catalog/sources/` (je Quelle eine YAML-Datei,
Felder in `backend/catalog/sources/README.md`) und hält je Fund die Rohantwort, ihren Hash und eine
Zwischenform in Postgres (`earthx_record_state`, Migration `024`). Sichtbar wird davon nichts: Lizenz,
Freigabe und Eintrag im „Data catalogue“ kommen mit M5-20. Der Lauf geht über `gateway` an echte Quellen
und läuft deshalb wie `materialize` nur unter einem Profil, bei laufender Topologie, nie aus der CI. In
PowerShell 5.1:

```powershell
docker compose run --build --rm harvest fsdi-stac
docker compose run --rm harvest opendata-swiss
```

- **STAC-API** (`fsdi-stac`, `earth-search`): jeder Lauf liest die ganze Collection-Liste; eine Liste auf
  einer Seite wird mit ihrem `ETag` gefragt (`304`: nichts zu tun).
- **CKAN** (`govdata`, `opendata-swiss`): gelesen nach Schlüssel (Keyset): sortiert nach `id`, jede Seite ab
  `start=0` mit den ids nach der zuletzt gelesenen, nie mit einem Versatz (opendata.swiss antwortet auf tiefe Versätze
  mit `429`). Der erste Lauf und danach einer alle `full_every_days` (7) liest
  alle Pakete, je `rows_per_page` (sonst 100) je Anfrage mit 1 s Abstand (GovData rund 3 300 Seiten zu 50, auf
  mehrere Läufe verteilt).
  Dazwischen fragt ein Lauf nur nach Paketen, die seit dem Beginn des letzten erfolgreichen Laufs bzw.
  vollen Durchgangs (eine Stunde Überlappung) geändert wurden. `--full` hinter der ID erzwingt einen vollen Lauf. Nur ein voller Lauf
  setzt verschwundene Pakete auf `gone`, und nur, wenn er mindestens ein Paket gelesen hat; Pakete, die während
  eines Durchgangs kommen oder gehen, verschieben dabei keine Seite.
- `robots.txt` gilt streng. Nur wo die Seed-Datei `robots_exception` nennt (Pfad der Metadaten-API und Beleg in
  der Doku des Anbieters), liest der Harvest diesen einen Pfad trotz `Disallow`; der Bericht nennt das.
  `Crawl-delay` gilt immer: Bei opendata.swiss (10 s) dauert ein voller Durchgang rund eine Stunde. GovData
  wird über den API-Host `ckan.govdata.de` gefragt; beide haben eine Ausnahme für ihre Metadaten-API.
- `data-gv-at` steht auf `enabled: false`: data.gv.at läuft nicht mehr auf CKAN, sondern auf piveau (Otto,
  19.11.2026); ein eigener Adapter kommt mit M5-63. Der Befehl lehnt die Quelle ab.
- Antwortet eine Quelle nicht in der Zeit, gar nicht oder mit `5xx`, fragt der Lauf dieselbe Seite nach 1, 2, 4, 8 min
  erneut, solange in den letzten 30 min eine Seite kam, höchstens 60 min lang; danach endet er `interrupted` mit Stand.
- Antwortet eine Quelle mit `429`, wartet der Lauf nach ihrem `Retry-After`, sonst 2 min und danach jeweils
  doppelt so lang (bis 30 min); nach 60 min Warten insgesamt endet er `interrupted` (`rate_limited`).
- `max_pages_per_run` in der Quell-Datei begrenzt die Seiten eines Laufs (opendata.swiss und GovData: 400 Seiten zu
  50 Paketen). Ist die Grenze erreicht, endet der Lauf `interrupted`
  (`page_budget`), und der nächste setzt fort; ein voller Durchgang verteilt sich so über mehrere Tage.
- Endet ein Lauf `rate_limited`, ruht die Quelle bis zu ihrem `Retry-After`, sonst bis 00:00 UTC des nächsten
  Tages. Davor startet kein Lauf und kein `--measure`; der Befehl nennt die Uhrzeit. Von Hand aufheben:
  `UPDATE earthx_harvest_source SET rest_until = NULL WHERE source_id = '<id>';`
- Ein CKAN-Lauf, voll oder inkrementell, darf über mehrere Läufe gehen: Bricht er ab, hält die Datenbank die zuletzt gelesene id fest,
  und der nächste Lauf (auch mit `--full`) setzt dort fort; der Bericht nennt die Stelle. `gone` gibt es erst,
  wenn der Durchgang ganz durchgelaufen ist.
- `--measure` hinter einer CKAN-Quelle stellt sechs Anfragen: die erste Seite wie der Harvest, die zweite Seite
  abwechselnd zweimal per Versatz und zweimal per Keyset (mit Zeiten), die erste mit `fl` (nur die Indexfelder des
  Extract); es zeigt Zeiten, Größen und die größten Felder, speichert nichts.
- `rows_per_page` in der Quell-Datei setzt die Pakete je Seite (CKAN, `null` = 100; opendata.swiss 50), und
  `timeout_s` in `hosts.yaml` den Lese-Timeout eines Hosts (ohne Feld 15 s; `ckan.opendata.swiss` und `ckan.govdata.de` 60 s).
- Der Bericht nennt bei geänderten Funden die Felder, in denen sie sich unterscheiden (Zwischenform und Rohantwort),
  nur mit Namen und Zahl. Buchhaltung wie `metadata_modified` zählt nicht als Änderung der Rohantwort, die Reihenfolge
  von Schlagworten, Lizenzangaben und Distributionen nicht als Änderung der Zwischenform.
- `--explain-links` hinter einer CKAN-Quelle schlüsselt aus den gespeicherten Rohantworten auf, warum Funde nur die
  Katalogseite als Link „Source“ haben (Zahl und drei Beispiele je Grund), ohne Anfrage an die Quelle.
- `--reextract` leitet die Zwischenform aus den gespeicherten Rohantworten neu ab, ohne Anfrage; nach einer
  Änderung am Extraktor macht das auch der nächste gewöhnliche Lauf für jeden betroffenen Fund.
- Der Bericht nennt Art und Ausgang des Laufs, Anfragen, Funde neu/geändert/unverändert/weg und den Stand der
  Quelle (gültig, davon „Ausdehnung unbekannt“, ungültig mit Grund), nie Adressen. Rückgabe 0 nur bei `done`.
- Hält ein Host still (Unterbrecher, `robots.txt`) oder ist die Obergrenze an Anfragen erreicht, endet der
  Lauf `interrupted` und ändert nichts an Funden, die er nicht gesehen hat; später erneut starten.

### Harvest mit einem Doppelklick (M5-67)

Ein Lauf über alle freigegebenen Quellen ohne Terminal: ernten, Bericht, Linkprüfung, Freigabe nach festen Regeln,
ein PR, Merge nach grünen Pflicht-Checks, Neustart der Plattform (Plan `docs/plans/m5/m5-67-harvest-automatisch.md`,
`docs/adr/0033-freigabe-gelisteter-eintraege.md` §8.5). Lizenzen stuft weiter nur Otto ein.

**Einmal einrichten** (Windows PowerShell 5.1, im Checkout):

```powershell
winget install --id GitHub.cli -e
gh auth login
gh auth setup-git
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\harvest-cycle.ps1 -Install
```

Danach startet „EarthX Harvest“ auf dem Desktop einen Lauf. Das Fenster sagt am Ende in einer Zeile, was geschehen
ist. Der erste Lauf ist ein Probelauf: Er verbirgt nichts und gibt nichts frei, die Zahlen stehen im PR.

- **Ausgaben:** das volle Protokoll unter `..\earthx-ausgaben\<Tag>_<Uhrzeit>\`, nie im Repo; im Repo nur die
  bereinigten Laufdateien unter `docs/harvest/laeufe/<Tag>/` und die Befundliste `docs/harvest/befunde.md`.
- **Bei einem Fehler** wird nichts gemergt; der Branch bleibt, wenn möglich mit Draft-PR und `fehler.log`.
- **Zurücknehmen:** `revoked_on` in einer Freigabedatei, `blocked.yaml`, `cleared` in `backend/catalog/flags.yaml`,
  `withdrawn_on` in `backend/catalog/licenses/spellings.yaml`. Am Handy im Editor von GitHub; der nächste Lauf wendet
  es an.
- **Regeln** in `backend/catalog/approval_rules.yaml` (Größe eines Stapels), `linkcheck.yaml`, `flags.yaml`.
- **Kandidaten des vollen Wegs:** Jeder Lauf schreibt nach der Linkprüfung bis zu 20 Kandidaten je Quelle nach
  `backend/catalog/candidates/<Quelle>/` (sichtbare Raster in COG/GeoTIFF, NetCDF/HDF5 oder Zarr mit Lizenz der Klassen
  K1/K2; Prüfung der Dateien mit `HEAD` und den ersten 16 KB). Sie kommen mit eigenem Commit in den PR des Laufs; den
  vollen Eintrag schreibt das Onboarding. Von Hand: `docker compose run --build --rm harvest-propose [<Quelle>...]`.
  Siehe `backend/catalog/candidates/README.md`.

### Takt: Health-Check und `materialize` (M5-24)

Ein **Durchgang des Takts** führt aus, was fällig ist: den Health-Check jedes vollen Eintrags (Katalog, ein Item, ein
`Range`, wie der Live-Smoke) einmal je Tag und `materialize` je Datensatz nach `updates.cadence` der Registry
(MeteoSchweiz täglich, swissALTI3D und BEV monatlich, DEM und WorldCover alle 28 Tage für ihre Pyramide). Das Ergebnis
des Health-Checks zeigt der Data catalogue unter „Last checked“. Plan `docs/plans/m5/m5-24-takt-und-health.md`.

- **Lokal** (Schalter aus): Der Doppelklick „EarthX Harvest“ macht vor dem Harvest einen Durchgang; die Ausgabe steht in
  `takt.txt` und `takt.json` im Ordner des Laufs. Von Hand: `docker compose run --build --rm harvest-tick`.
- **Auf dem Server** (M6): `EARTHX_HARVESTER_SCHEDULE=on`; der Prozess `harvester` macht dann stündlich einen Durchgang.
  Ein Durchgang, der einen anderen laufen sieht, endet sofort.
- Nur der Health-Check: `docker compose run --build --rm --entrypoint python harvest-tick -m earthx.discovery.health
  [--share all]`.

### Geerntete Einträge freigeben (M5-20)

Aus den Funden eines Harvest-Laufs werden gelistete Einträge im „Data catalogue“, aber erst nach deiner Freigabe
(`docs/adr/0033-freigabe-gelisteter-eintraege.md`, Plan `docs/plans/m5/m5-20-freigabe-geernteter-eintraege.md`).
Der Bericht fragt keine Quelle. In PowerShell 5.1, aus dem Checkout auf `main`, nach `docker compose up -d`:

```powershell
docker compose run --build --rm harvest govdata
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\harvest-report.ps1 -Source govdata -Classify
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\harvest-report.ps1 -Source govdata
```

- **`-Classify`** schreibt nichts. Es zeigt, was die Regel für Nicht-Geodaten (`backend/catalog/geodata.yaml`),
  das Ortsverzeichnis (`backend/catalog/place_names.yaml`) und die Lizenzregeln aus der Quelle machen: Zahlen,
  Signale, je 30 Funde, die verborgen würden, und 30 Grenzfälle, die Ortstexte ohne Treffer und die größten
  Paare aus Herausgeber und Lizenzangabe ohne Regel. Danach Listen schärfen; der Merge von `geodata.yaml` gibt
  die Regel frei.
- **Ohne `-Classify`** legt das Skript den Branch `harvest/<Tag>-<Quelle>` an. Im Container leitet der Bericht
  dann je Fund eine Zeile ab: Sperrliste, Ausdehnung in Stufen (Geometrie, Ortstext, Herausgeber, Staat des
  Katalogs), Regel, Lizenzregel und Dubletten über alle Quellen.
  - Einträge mit Lizenzregel kommen in einen Stapel. Ist der Stapel neu, schreibt der Bericht
    `backend/catalog/approvals/<Tag>-<Quelle>.md` (Bericht) und `.yaml` (Freigabedatei, `decision: pending`),
    und das Skript committet beide. Gepusht wird nie.
  - Ohne neuen Stapel löscht das Skript den Branch wieder.
- **Freigeben:** `git push -u origin harvest/<Tag>-<Quelle>`, Draft-PR öffnen und die Stichprobe in der `.yaml`
  abhaken (`ok: true`/`false` je Eintrag). Dann `decision: approved` und `decided_on` setzen und mergen. Danach
  `git pull`, `docker compose build` und `docker compose up -d`: `catalog-load` macht den Stapel sichtbar.
  - `excluded_rules` lässt einzelne Lizenzregeln draußen.
  - `revoked_on` nimmt die Freigabe zurück.
  - Ein späterer Bericht derselben Quelle ersetzt einen nicht freigegebenen Stapel; dessen Datei gilt dann nicht mehr.
- **Linkprüfung (M5-67):** Sichtbar wird ein Eintrag nur, wenn sein eigener Link die automatische Prüfung bestanden
  hat (`backend/catalog/linkcheck.yaml`, Plan `docs/plans/m5/m5-67-harvest-automatisch.md` §4). Vor dem Merge einer
  Freigabe deshalb prüfen; `--dry-run` zählt nur, was verborgen und was sichtbar würde:

  ```powershell
  docker compose run --build --rm harvest-linkcheck --dry-run
  docker compose run --build --rm harvest-linkcheck
  ```

  Ein veröffentlichter Eintrag ohne bestandene Prüfung seines Links (durchgefallen oder ungeprüft) wird verborgen,
  nicht gelöscht, und kommt mit einer bestandenen Prüfung zurück. Links auf die Katalogseite von GovData prüft der
  Lauf über die CKAN-API, sobald `catalog_page_check.form_confirmed_on` in `backend/catalog/sources/govdata.yaml`
  steht (Tag, an dem du die Adressform im Browser bestätigt hast). Funde mit Warnzeichen (`backend/catalog/flags.yaml`) stehen in `excluded_entries`
  der Freigabedatei und warten.
- **Lizenzen:** Ohne Einträge in `backend/catalog/licenses/terms.yaml` und `grants/<Quelle>.yaml` wartet jeder
  Fund (`needs_rule`), und es entsteht kein Stapel. Die Einstufung jeder Lizenz machst du.
- **Freigaben je Herausgeber:** `harvest-grants` schreibt `grants/<Quelle>.yaml` aus den Herausgebern der
  geernteten Funde in der Datenbank. Jeder Herausgeber bekommt die Lizenzen aus
  `backend/catalog/licenses/grant-to-all.yaml` (Plan §13f). Ein zweiter Lauf behält die vorhandenen Zeilen und
  ergänzt neue Herausgeber. Funde ohne Herausgeber warten. Committen und mergen wie jede Freigabe; erst das neu
  gebaute Image sieht die Datei.

  ```powershell
  docker compose --progress quiet run --build --rm harvest-grants govdata opendata-swiss fsdi-stac
  ```

  Unter Linux mit `--user "$(id -u):$(id -g)"` nach `--rm`, damit die Dateien dir gehören.
- **Bei der Quelle verschwunden:** Ein veröffentlichter Eintrag wird beim ersten vollen Durchgang ohne ihn
  markiert. Fehlt er beim nächsten wieder, wird er Grabstein (`410`); dafür braucht es keine Freigabe.
- **Gemeinden der Schweiz:** `scripts/write-municipality-outlines.py` reduziert eine lokale GeoPackage-Datei von
  swissBOUNDARIES3D (© swisstopo) auf `backend/catalog/municipalities.json`; Aufruf im Image in Plan §16. Ohne die Datei
  treffen Gemeindenamen in Ortstexten nicht.
- **Ausgabe in eine Datei (Windows PowerShell 5.1):** Das Skript stellt seine eigene Konsole auf UTF-8, nicht aber die
  äußere Pipe. Für `Tee-Object` vorher in derselben Sitzung:

  ```powershell
  [Console]::OutputEncoding = [Text.Encoding]::UTF8
  powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\harvest-report.ps1 -Source govdata -Classify | Tee-Object classify-govdata.txt
  ```

  Das Image baut das Skript vorher leise (`--progress quiet`); `-NoBuild` (bash: `--no-build`) überspringt das.
- **Linux:** Die Skripte starten den Bericht als Besitzer des Checkouts (`--user`), damit die Freigabedatei ohne
  `sudo` bearbeitbar bleibt.
- **Prüfen in der Datenbank:**

```powershell
"SELECT source_id, state, waiting_reason, extent_basis, count(*) FROM earthx_listed_entry WHERE source_id <> 'listed' GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4;" | docker compose exec -T postgres sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB'
```

### Kachelzeiten messen (M5-30b)

Für die Budgets der Mosaik-Kachel (`docs/adr/0032-bild-bei-jedem-zoom.md` §8.5) misst ein
Einmal-Befehl je Zoomstufe eine Kachel über der Mitte eines Rechtecks: berührte Dateien, Zeit
kalt und warm, Anfragen und MB an der Quelle, Größe als GeoTIFF. Er liest echte Dateien, läuft
deshalb wie `materialize` nur unter einem Profil, bei laufender Topologie:

```powershell
docker compose run --rm measure-tiles swissalti3d --bbox <W,S,E,N> --zooms 6-14
```

`--datetime A/B` grenzt Szenen-Datensätze auf einen Zeitraum ein, `--asset` wählt ein anderes
Asset, `--max-files` (Vorgabe 64) ist die Zahl der Dateien, über der eine Kachel nicht gelesen
wird, `--format json` gibt JSON statt einer Markdown-Tabelle aus. Das Rechteck wählt nur den
Überflug und das Asset; jede Zoomstufe holt die Items im Ausschnitt ihrer eigenen Kachel (bis
`--max-items`, Vorgabe 500; ist die Liste voll, steht `over items cap` statt einer zu kleinen
Zahl). `--threads N` (1 bis 16, Vorgabe wie die Kachel-Route) setzt, wie viele Dateien der
Mosaik-Leser gleichzeitig öffnet. Die Ausgabe nennt weder das Rechteck noch Adressen oder
Item-IDs.

### Registry-Einträge ändern (seit M5-13)

Jeder Datensatz ist eine YAML-Datei unter `backend/catalog/datasets/<dataset_id>.yaml`,
ausgeschiedene Datensätze stehen in `backend/catalog/retired.yaml` (KLAERUNGEN B13,
`docs/adr/0025-harvest-pipeline.md` §7). Die Felder sind die von `DatasetConfig` in
`backend/earthx/catalog/registry.py`, alle ohne Vorgabe; `earthx.catalog.entry_files` liest
streng (YAML 1.2: nur `true`/`false` sind Wahrheitswerte, keine Anker, keine doppelten
Schlüssel; ein unbekanntes oder fehlendes Feld ist ein Fehler mit Datei und Feldpfad). Eine
Änderung wirkt nach `docker compose build` und einem neuen `catalog-load`; die Tests unter
`backend/tests/catalog` laden dieselben Dateien.

**Suchindex (M5-22b):** `catalog-load` schreibt neben den Collections den Index der
Datensatzsuche (Tabelle `earthx_dataset_search`, Migration `016`) aus dem Suchtext jedes Eintrags:
Kennung und Titel, Schlagworte, Ortsbegriffe aus der Ausdehnung (Natural Earth, `backend/catalog/places.json`),
Beschreibung, Bänder, Quick processings. `api` startet nicht, wenn der Index nicht zum Suchtext der Registry
passt; ein neuer Lauf von `catalog-load` behebt das (in Compose läuft er ohnehin vor `api`). Gleichbedeutende
Begriffe (deutsch und englisch, Kürzel) stehen in `backend/catalog/glossary.yaml`: eine Gruppe je Bedeutung,
nur Begriffe, die wirklich dasselbe meinen (ein Oberflächenmodell ist kein Geländemodell). Das Glossar wirkt
nur auf die Anfrage und braucht keinen neuen Index; Begriffe zu Operatoren je Capability stehen in
`backend/catalog/capability_terms.yaml`.

**Datensatzsuche über die STAC-API (M5-22c):** `/stac/collections` ist STAC Collection Search mit `q`.
Ohne Parameter kommen wie bisher alle Collections. `GET /stac/collections?q=Höhenmodell` sucht im Index
(Volltext deutsch und englisch mit Glossar, Trigramme für Tippfehler) und liefert die Collections in der
Rangfolge, höchstens 20 je Seite mit `next`-Link; dazu `bbox`, `datetime`, `limit`, `offset`. Eine Fläche als
Geometrie geht nur im Body von `POST /stac/collections` (`intersects`, sonst dieselben Felder), damit sie nicht in
einer URL steht. Ein Komma in `q` trennt nur Wörter (keine Free-text-Syntax), die Landing Page erklärt deshalb
Collection Search, aber nicht Free-text. Die Zahl eines nummerierten Namens bleibt Bedingung: `q=Sentinel-3` liefert
eine leere Liste, solange kein Sentinel-3 im Katalog steht; eine Zahl mit Einheit (`q=ESA 10 m`) oder ein Jahr nicht.

**Grenzen je Host (M5-36):** `backend/catalog/hosts.yaml` nennt für jeden Host, den ein Eintrag liest,
die gleichzeitigen Verbindungen und, wo die Quelle eine Regel hat, den Mindestabstand — für alle Instanzen
zusammen. `api` und `tiler` teilen die Verbindungen durch `EARTHX_SOURCE_INSTANCES` (Zahl der Prozesse beider
zusammen, leer = 1; abgerundet, mindestens 1 je Host): Wer mehr Instanzen startet, setzt die Zahl mit. Ein Lesen
wartet auf einen freien Platz, es wird nie abgewiesen. Kacheln und Suche halten keinen Abstand; den nutzt
`materialize`.

**Zeiger und Unterbrecher je Host (M5-37):** `materialize` (später auch der Harvester) hält Abstand und
Verbindungen eines Hosts zusammen mit allen anderen Läufen und Instanzen, über die Tabellen `earthx_source_host`
und `earthx_source_lease` (Migration 022) auf einer eigenen Verbindung. Nach 3 Fehlern in Folge ruht ein Host
5 min, jede weitere Pause direkt danach doppelt so lang bis 60 min. Ist sein nächster Platz mehr als 60 s
entfernt, endet `materialize` mit „rests for this run“ und schreibt nichts; später erneut starten.

`backend/catalog/prototype/` hält Einträge von Quellen mit unklarer Rechtslage
(`docs/adr/0024-prototyp-quellen.md`). Das Verzeichnis kommt nie ins Image; geladen wird es
nur mit `EARTHX_PROTOTYPE_SOURCES` (Pfad), `EARTHX_PROFILE=local` und ohne `CI`. Jede andere
Einstellung mit gesetztem Pfad und jedes unbekannte `EARTHX_PROFILE` (erlaubt: `local`, `ci`,
`cloud`) hält `catalog-load`, `materialize`, `api` und `tiler` beim Start an. Der lokale Runner
liest Prototyp-Einträge nie.

### Ortssuche lokal einschalten (M3-07a)

Standardmäßig **aus**: `POST /geocode` antwortet `503`, solange
`EARTHX_GEOCODER_URL` in `.env` leer ist — die sichere Voreinstellung, dieselbe
wie bei einer leeren Allowlist. Zum Einschalten in `.env`:

```
EARTHX_GEOCODER_URL=https://nominatim.openstreetmap.org
```

und `docker compose up` neu starten (oder nur `api` neu bauen/starten). Das
ist der öffentliche Nominatim-Dienst, dessen Nutzungsbedingung höchstens eine
Anfrage pro Sekunde über alle Prozesse hinweg erlaubt und eine eigene
Kennung verlangt — beides setzt `earthx.adapters.nominatim` bereits um. Die
Kennung ist der `User-Agent` der Instanz aus `EARTHX_USER_AGENT` (leer = die
eingebaute `EarthX/0.1 (+https://github.com/oscipal/earthX)`), den `gateway` auf
jede Anfrage setzt; `EARTHX_GEOCODER_USER_AGENT` wird nicht mehr gelesen (M5-18).
Die Bedingung erlaubt außerdem, den Dienst jederzeit
zu wechseln, ohne einen Release zu brauchen — daher die Umgebungsvariable statt
einer festen Adresse im Code. Ein ungültiger Wert (kein `https`, ein
Portname, eine eigene Anfrage) schaltet nur die Ortssuche ab, nicht den
ganzen Prozess (Log-Zeile ohne den Wert selbst).

Test per `curl`, sobald `EARTHX_GEOCODER_URL` gesetzt ist:

```bash
curl -X POST http://localhost:8000/geocode -H 'content-type: application/json' -d '{"q": "Berlin"}'
```

Die erste Anfrage geht an Nominatim (gedrosselt, höchstens 1/s über alle
`api`-Prozesse); dieselbe Anfrage kurz danach kommt aus dem Postgres-Cache
(`from_cache` steht nicht in der Antwort, aber nur die erste braucht die
volle Sekunde). Die Antwort trägt `attribution`/`attribution_url`/`license`
— das Frontend zeigt „© OpenStreetMap contributors" unter den Treffern, und
stammt die AOI eines Downloads aus der Ortssuche, steht der Hinweis samt
Lizenz (ODbL-1.0) in `ATTRIBUTION.txt` des ZIP (M3-07b). Im Viewer gibt es ein
eigenes Feld „Place" im AOI-Abschnitt der Suchkachel.

### AOI-Datei hochladen (M3-06a, M3-06b)

Im AOI-Abschnitt der Suchkachel lässt sich eine Datei wählen: **GeoJSON**
(`.geojson`, `.json`), **KML** (`.kml`) oder **Shapefile** als **ZIP** (`.zip`
mit `.shp`, `.shx`, `.dbf` und **`.prj`**; fehlt die `.prj`, wird abgewiesen,
das Koordinatensystem wird nie geraten). Das Frontend schickt die Datei an
`POST /aoi/upload`; das Backend prüft sie einheitlich und gibt eine Geometrie
in EPSG:4326 zurück. Nichts wird gespeichert, auch nicht vorübergehend auf
der Platte. Grenzen: Upload höchstens 1 MiB, ein ZIP höchstens 10 Einträge
und 20 MiB entpackt, höchstens 20 000 Stützpunkte. Die Fehlermeldung nennt den
Grund auf Englisch. Die zuletzt verwendete AOI merkt sich der Browser.

### Den Viewer starten (Frontend)

Der Viewer ist die eigentliche Bedienoberfläche (Suche, Quicklooks,
Zeitleiste, Kacheln, Coverage-Heatmap, Zuschnitt-Download) und läuft separat
vom Backend, damit er im Entwicklungsmodus schnell neu lädt:

1. Die Zieltopologie aus Schritt 2 muss laufen (`docker compose up`).
2. In einem **neuen Terminal**:
   ```bash
   cd frontend
   npm install   # einmalig
   npm run dev
   ```
3. **`http://localhost:5173`** öffnen. Der Dev-Server leitet `/stac` und
   `/coverage` an `api` (Port 8000) weiter, `/collections` (Kacheln,
   Statistik) an `tiler` (Port 8001) — voreingestellt in
   `frontend/vite.config.ts`, überschreibbar über `VITE_API_PROXY` /
   `VITE_TILER_PROXY`.
4. In der Suchkachel einen oder mehrere Datensätze mit den Umschalt-Knöpfen
   wählen (Mehrfachauswahl, gemischte Suche), eine AOI zeichnen (Punkt,
   Rechteck, Polygon), eine Datei hochladen oder einen Ort suchen, oder einen
   Szenennamen eingeben (M2-17), suchen. Das Dropdown über der Trefferliste
   wählt den Datensatz, dessen Treffer die Karte zeigt; „Load more" lädt
   weitere Seiten. Der DEM hat keine Zeitachse
   und erscheint bei jedem Zeitraum.
5. In „Layers" die Coverage-Heatmap einschalten (standardmäßig aus, D26) —
   das ist die einzige Stelle, an der ihre Qualität außerhalb dieser
   Abnahme geprüft werden kann.
6. „Crop & merge to AOI" zeigt von den gewählten Szenen nur den Teil in der
   AOI, „View full selection" die ganzen Szenen. „Download" in der
   Auswahl-Leiste bzw. im Layer-Manager öffnet den Dialog mit Attribution,
   `terms_notice` und der Wahl der Auflösung (Native, 2×, 4×, 10×), vor dem
   eigentlichen Download. Der Download folgt der Ansicht (Zuschnitt: ein ZIP
   mit Datei und Maske je Gruppe, `aoi.geojson` und `ATTRIBUTION.txt`).

Vollständige Bedienung und alle Nachbesserungen aus Ottos Durchsicht:
`docs/plans/m2/m2-format-und-viewer.md`, Aufgaben V-1 bis V-4 und ihre
Nachbesserungsrunden.

### Backend-Abhängigkeiten ändern oder erneuern (M4-00b)

`backend/requirements.txt` und `backend/requirements-dev.txt` sagen, was das
Backend braucht. Installiert wird aber überall — CI, Image, Cloud-Sitzung — aus
den Lock-Dateien `backend/requirements.lock` und
`backend/requirements-dev.lock`: feste Versionen, jede Datei gegen einen Hash
geprüft. Eine neue Veröffentlichung irgendwo im Abhängigkeitsbaum ändert damit
nichts, bis die Lock-Dateien bewusst erneuert werden.

Erzeugt werden sie mit [`uv`](https://pypi.org/project/uv/) (in der
Cloud-Sitzung vorhanden, lokal z. B. `pip install uv`), aus der Repo-Wurzel:

```bash
scripts/lock-backend.sh            # nach einer Änderung an einer .txt-Datei
scripts/lock-backend.sh --upgrade  # alles auf die neuesten erlaubten Versionen
```

Ohne `--upgrade` bleiben alle schon gesperrten Versionen stehen; nur was die
`.txt`-Dateien neu verlangen, kommt dazu. Danach
`pytest backend/tests/test_backend_lock.py` und die ganze Suite. Ein Erneuern
mit `--upgrade` ist ein eigener PR, der die neuen Pakete im Baum nennt. Nach dem
Merge einer neuen Lock-Datei lokal einmal `docker compose build --no-cache`.

### Job-Schnittstelle (seit M4-08b)

`api` (Port 8000) trägt unter `/processing` die Schnittstelle für Rechenaufträge.
Sie folgt der Form von OGC API – Processes und erhebt **keinen Anspruch auf
Konformität** (`/processing/conformance` ist leer): Eingaben werden nur inline
angenommen, nie als Link. Ansehen ohne Auftrag:

```bash
curl http://localhost:8000/processing/                      # Einstieg mit Links
curl http://localhost:8000/processing/processes/recipe      # Prozess mit dem Schema des Auftrags
curl "http://localhost:8000/processing/processes/recipe?dataset=cop-dem-glo-30"
```

Einen Auftrag stellt das Processing-Panel (M4-13); der Rumpf von
`POST /processing/processes/recipe/execution` ist
`{"inputs": {"recipe": <Auftrag>}}`. Die `jobID` ist der Zugang zum Ergebnis:
Sie steht in keinem Log, und ohne Konten gibt es keine Job-Liste.

**Einen echten Job einmal durchspielen (PowerShell, Windows PowerShell 5.1):**
`scripts/try-job.ps1` sucht gegen `http://localhost:8000` genau ein Item für
eine kleine, ausgedachte Fläche (höchstens 2 × 2 km), schickt eine
Reprojektion davon, wartet auf das Ende,
holt `result.tif`, `mask.tif` und `recipe.json` nach `.\try-job-output\`,
sendet denselben Auftrag noch einmal (muss ein Cache-Treffer sein), verwirft
beide Jobs und sucht in `docker compose logs api` nach den `jobID`s. Jeder
Schritt steht als `OK` oder `FEHLER` da, am Ende eine Zusammenfassung; der
Exit-Code ist `1`, sobald ein Schritt fehlschlägt.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\try-job.ps1
```

Ohne Angaben läuft Sentinel-2 (`sentinel-2-c1-l2a`) über eine Fläche von rund
0,7 × 1,1 km auf freiem Land im Inland, Juli 2025 (dort gibt es 18 Szenen), und
braucht nichts weiter. Gesucht wird wie im Viewer: `POST /stac/search` mit
`collections`, `bbox`, `datetime` und `limit`.
Mit Parametern: `-Dataset`, `-Bbox "West,Süd,Ost,Nord"` (Dezimalpunkt, in
Anführungszeichen, höchstens 2 × 2 km), `-Datetime 2025-07-01/2025-07-31`
(für den DEM ohne Wirkung), dazu `-Asset`, `-Resolution`, `-TargetCrs`,
`-BaseUrl`. `-SearchOnly` führt nur die Suche aus (Item gefunden oder nicht),
`-Verbose` gibt jede gesendete Anfrage samt Rumpf und die Größe jeder Antwort
aus (dann steht auch die Fläche auf dem Bildschirm).
Beschreibung: `Get-Help .\scripts\try-job.ps1 -Full`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\try-job.ps1 -SearchOnly -Verbose -Bbox "8.535,47.365,8.545,47.372" -Datetime 2025-06-01/2025-08-31
```

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\try-job.ps1 -Dataset cop-dem-glo-30
```

Der DEM hat keine Live-Suche: Ohne ein materialisiertes Item für die Fläche
sagt das Skript, welche Kachel es braucht und was
`docker compose run --build --rm materialize cop-dem-glo-30` lädt — immer den ganzen
Datensatz (26 450 Items, keine Bilddaten), rund 30 Anfragen an den Bucket,
rund 5 Minuten (Listing etwa 45 s, Schreiben der Items etwa 4 Minuten; beides
gemessen, das Schreiben in der Postgres einer Sitzung).

Fläche, Zeitraum, Ziel-CRS und Auflösung sind Parameter, Resampling und
Zeitlimit Variablen oben im Skript. Es braucht laufende Dienste `api` und
`worker` und für den Download den veröffentlichten Port 3900 des
Objektspeichers.

**Der Link `tiles` im Ergebnisdokument (NM4-03):** `GET /processing/jobs/{jobID}/results`
nennt unter `tiles` den TileJSON-Link des `tiler` (Port 8001) als absolute URL, damit
ein API-Client ohne den Proxy des Frontends ihn findet. Die Basis kommt allein aus
`EARTHX_TILER_URL` (`.env`, Vorgabe in `docker compose`: `http://localhost:8001`),
nie aus dem `Host`-Header der Anfrage. Erlaubt sind nur `http` und `https` mit Host,
ohne Zugangsdaten, Query und Fragment; ein unbrauchbarer Wert steht nie im Log, `api`
meldet nur, dass er unbrauchbar ist. Ohne gültigen Wert (außerhalb von `docker compose`)
bleibt der Link ein Pfad (`/results/…`). Der Viewer liest nur den Pfad und holt die
Kacheln weiter über seinen eigenen Proxy.

### Seiten je Datensatz und Sitemap (M5-25)

Für Suchmaschinen liefert `api` je vollem Datensatz eine kleine Seite mit
JSON-LD nach schema.org `Dataset` unter `/datasets/{id}`, dazu `/sitemap.xml`
(Sitemap-Index, Teildateien `/sitemaps/datasets-{n}.xml` mit höchstens 50 000
Adressen) und `/robots.txt` (`docs/plans/m5/m5-25-json-ld-sitemap.md`). Lokal
sind sie über den Viewer erreichbar, z. B. `http://localhost:5173/sitemap.xml`.
Die absoluten Adressen kommen allein aus `EARTHX_PUBLIC_URL` (Vorgabe in
`docker compose`: `http://localhost:5173`), nie aus dem `Host`-Header; ohne Wert
gibt es keine Sitemap und kein `robots.txt`, ein unbrauchbarer Wert stoppt den
Start von `api`.

### Lokaler Runner (seit M4-16)

Der Runner rechnet die `recipe.json` eines Ergebnisses noch einmal auf dem
eigenen Rechner (`docs/adr/0016-lokaler-runner.md`). Er liest die Daten selbst
bei der Quelle, von der eigenen IP-Adresse, und schickt nichts an die
Plattform. Er rechnet in M4 nur Ergebnisse der Ausgabe `raster` (auch das
Mosaik eines Überflugs); ein Zuschnitt (`crop`) kommt von der Plattform.

**Einmal bauen** (im Wurzelverzeichnis des Repos; der Tag ist die Version, nie
`latest`; es gibt kein `docker push`):

```bash
docker build --target runner --build-arg EARTHX_COMMIT=$(git rev-parse --short HEAD) -t earthx-runner:0.5.2 backend
```

**Rechnen.** Die `recipe.json` stammt aus dem Download eines Ergebnisses (sie
liegt neben `result.tif`); sie liegt hier in `./in`, das Ergebnis kommt nach
`./out`. Eine Zeile, damit PowerShell sie nicht anders liest:

```bash
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --user "$(id -u):$(id -g)" -v "$PWD/in:/in:ro" -v "$PWD/out:/out" earthx-runner:0.5.2 run /in/recipe.json
```

In PowerShell ohne `--user` und mit `${PWD}\in:/in:ro` bzw. `${PWD}\out:/out`.
`--user` braucht nur Linux mit nativem Docker, damit `./out` beschreibbar ist;
das Image läuft sonst als UID 10001.

Weitere Unterbefehle, gleiche Optionen ohne `-v ...:/out`:

- `check /in/recipe.json` prüft das Rezept, nennt die Hosts, von denen es
  lesen würde (einer je Zeile), und liest nichts.
- `versions` gibt die Versionen aus, die ein Ergebnis bestimmen (GDAL,
  rasterio, numpy, numexpr), die Version des Runners und die Plattform.

**Ergebnis.** Jeder Lauf legt einen neuen Ordner `out/<zufälliger Name>/` an und
überschreibt nie etwas: `result.tif`, `mask.tif`, `recipe.json` (unverändert)
und `provenance.json` mit `"execution": "local"` und `"self_attested": true`.
Eine `citation.bib` liegt nicht dabei; sie stammt aus dem Download. Bricht ein
Lauf ab, bleibt ein Ordner ohne `provenance.json` zurück.

Images, die vor dem Feld `provenance.methods` gebaut wurden, weisen eine neue
`recipe.json` mit Exit-Code 2 ab: neu bauen. Dasselbe gilt für Images vor 0.5.0
und eine `recipe.json` der Rezeptversion 2 (Bänder in `output.bands`). Umgekehrt
liest der Runner ab 0.5.0 auch eine `recipe.json` der Version 1 dauerhaft; hat sie
einen Schritt `reproject` der Version 2 oder 3, kann ein Wert abweichen, und der
Runner sagt es und nennt den Tag für bitgleiche Werte (`docs/adr/0016-lokaler-runner.md`,
Nachtrag NM4-43c).

**Exit-Codes:**

| Code | Bedeutung |
|---|---|
| 0 | fertig |
| 2 | Rezept ungültig oder nicht von diesem Runner gerechnet (Version, Ausdruck, `crop`) |
| 3 | vor dem Lesen abgewiesen: Datensatz oder Host steht nicht in der Registry des Images |
| 4 | beim Lesen gescheitert: Quelle nicht erreichbar, Zeitüberschreitung, Fehler der Quelle, auch ohne Netz |
| 5 | alles andere, auch ein Ausgabeordner, der nicht beschreibbar ist |

**Gleiche Bits** sagt das Projekt zu, wenn Image und Maschine dieselben sind
wie beim Rechnen in der Cloud; auf einem anderen Prozessor kann sich das letzte
Bit unterscheiden. Auf ARM baut das Image nativ (`python:3.12-slim` ist ein
Multi-Arch-Digest), liegt aber außerhalb dieser Zusage.

**Umgebungen.**

- *Windows:* Docker Desktop mit WSL2. Pfade im Windows-Dateisystem schreibt WSL2
  langsamer als solche im Linux-Dateisystem. Docker Desktop hat Lizenzschwellen
  für größere Organisationen; wer darüber liegt, nimmt ein Abonnement oder
  Podman. Das ist keine Lizenzeinstufung des Projekts.
- *Podman:* derselbe Befehl mit `podman` statt `docker`; nicht geprüft.

### Fehlersuche

- **Port belegt** (`address already in use`): Ein anderer Prozess nutzt
  5432, 8000–8003 oder 3900. Ihn beenden oder in `docker-compose.yml`
  ein anderes Host-Port-Mapping wählen (das Format ist `"host:container"`,
  nur die linke Zahl ändern).
- **Ein Dienst wird nicht `healthy`:** Logs des einzelnen Diensts ansehen,
  z. B. `docker compose logs api`. Ein Neustart eines einzelnen Diensts
  lässt die anderen unberührt: `docker compose restart api`.
- **`catalog-load` ist fehlgeschlagen:** `docker compose logs catalog-load`.
  Meist reicht ein sauberer Neustart mit leeren Volumes:
  `docker compose down -v && docker compose up`.
- **`api` startet nicht, im Log steht „S3_… is not set“ oder „… must be …“
  (seit M4-08b):** `api` signiert die Ergebnis-Links der Job-Schnittstelle und
  braucht dafür die `S3_*`-Angaben des Objektspeichers (in `docker-compose.yml`
  gesetzt, Schlüssel nur lesend). Die Meldung nennt die Variable, nie ihren Wert.
- **Update einer bestehenden Installation auf M4-13c-5:** Der `tiler` liest die
  Ergebnisse der Jobs mit einem eigenen Schlüssel (`earthx-tiler`, nur lesen).
  Ein vorhandenes Volume `objectstore-secrets` bekommt ihn beim nächsten
  `docker compose up -d --build` von selbst: kein `down`, kein `-v`, kein
  Handgriff; Bucket, Objekte, die übrigen Schlüssel und die Ablaufregel bleiben.
  `docker compose logs objectstore-secrets objectstore-init` zeigt dazu
  `service key for tiler created` und `imported service key for tiler`, für
  `jobs` und `api` `already present, unchanged` und `already imported`. Ergebnisse
  der letzten 7 Tage bleiben abrufbar und lassen sich als Layer zeigen.
- **`tiler` zeigt Ergebnisse nicht, im Log steht „job results are not served:
  S3_… is not set“:** Dem Prozess fehlen die `S3_*`-Angaben des Objektspeichers
  (in `docker-compose.yml` gesetzt). Alle Quellen laufen ohne sie weiter; die
  Routen unter `/results` antworten dann mit `503`.
- **`worker` wird nicht `healthy`, im Log steht „worker not started: the
  bucket has no enabled lifecycle rule …“:** Die Regel für `results/` fehlt
  oder wurde geändert (z. B. mit der `aws`-CLI und dem Besitzerschlüssel).
  `docker compose up -d objectstore-init` setzt sie neu, danach
  `docker compose restart worker`.
- **Garage zeigt keine einzelnen Anfragen im Log (seit M4-06):** Absicht —
  diese Zeilen nennen die Schlüssel-ID jeder Anfrage, und `docker compose logs`
  landet in der CI im öffentlichen Log. Zum Nachsehen lokal einmal mit
  geändertem `RUST_LOG` starten (in `docker-compose.yml` beim Dienst
  `objectstore` `garage_api_common=error` weglassen), danach zurücksetzen.
- **Umstieg von MinIO (M3-23):** Ein alter `minio`-Container aus einem
  Checkout vor M3-23 stört einen neuen Start nicht; einmal
  `docker compose up -d --remove-orphans` räumt ihn auf. Das alte Volume
  `minio-data` bleibt dabei bestehen, bis man es selbst löscht
  (`docker volume rm earthx_minio-data`) — es enthält keine Daten, die der
  neue Objektspeicher braucht.
- **`objectstore-secrets` oder `objectstore-init` schlägt fehl mit „already
  exists with a different secret“:** `S3_ACCESS_KEY`/`S3_SECRET_KEY` in
  `.env` weichen von den beim ersten Start erzeugten Werten ab. Entweder die
  Zeilen in `.env` wieder leeren oder das Volume `objectstore-secrets`
  löschen, um mit den `.env`-Werten neu zu beginnen (löscht nur
  Zugangsdaten, keine Objekte).

### Zeilenenden (seit M4-21)

Im Repo und in jedem Checkout gelten LF-Zeilenenden; `.gitattributes` legt das
fest (nur `*.bat` und `*.cmd` behalten CRLF). Nach dem ersten `git pull` mit
dieser Datei: Zeigt `git status` geänderte Dateien, obwohl du nichts geändert
hast, einmal `git rm --cached -r . ; git reset --hard` ausführen. Das verwirft
lokale Änderungen, also nur auf sauberem Stand.

---

## 3. Attribution

- **Sentinel-2 L2A** (`sentinel-2-c1-l2a`, Earth Search v1 / Registry of Open
  Data on AWS, Format COG): Copernicus-Sentinel-Daten. Bei Weitergabe
  **veränderter** Daten: „Contains modified Copernicus Sentinel data [Jahr]",
  bei unveränderten: „Copernicus Sentinel data [Jahr]"
  (`docs/adr/0003-erster-datensatz.md` §11.2).
  Nutzung unterliegt zusätzlich dem
  [Sentinel Data Legal Notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice)
  (kein Gewährleistungsversprechen, Anspruchsverzicht des Nutzers). Zitierangabe
  (`cite-as` der Quell-Collection):
  Sentinel-2 L2A [doi.org/10.5270/S2_-742ikth](https://doi.org/10.5270/S2_-742ikth).
  Der ausgeschiedene Zarr-Datensatz (Sentinel-2 L2A (Zarr3),
  [doi.org/10.5270/S2_-znk9xsj](https://doi.org/10.5270/S2_-znk9xsj)) behält
  Attribution, Nutzungsbedingungen und Zitat in den Dateien fertiger Jobs, bis
  diese ablaufen (`backend/catalog/retired.yaml`, `docs/adr/0017-ein-sentinel-2-datensatz.md` Regel III).
- **Copernicus DEM GLO-30** (`cop-dem-glo-30`, direkt aus dem AWS-Open-Data-Bucket,
  Format COG; **M3-11b**, muss vor der ersten Anzeige erst über
  `docker compose run --build --rm materialize cop-dem-glo-30` geladen werden, siehe
  Abschnitt 2): „© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH
  2014-2018 provided under COPERNICUS by the European Union and ESA; all
  rights reserved"; bei Weitergabe **veränderter** Daten zusätzlich „produced
  using Copernicus WorldDEM-30" (`docs/adr/0003-erster-datensatz.md` §11.1).
  Nutzung unterliegt der
  [Licence for Copernicus DEM instance COP-DEM-GLO-30-F Global 30m Full, Free & Open](https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf)
  (Haftungsausschluss der Copernicus-Trägerorganisationen). Zitierangabe:
  [doi.org/10.5270/ESA-c5d3d65](https://doi.org/10.5270/ESA-c5d3d65).
- **swissALTI3D** (`swissalti3d`, STAC-API der FSDI von swisstopo, Format COG;
  **M5-08**, muss vor der ersten Anzeige über
  `docker compose run --build --rm materialize swissalti3d` geladen werden, siehe Abschnitt 2):
  „©swisstopo“, bei Weitergabe **veränderter** Daten „©swisstopo (modified)“. Nutzung
  unterliegt den
  [Terms of use for free geodata and geoservices (OGD) from swisstopo](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices)
  (Quellenangabe Pflicht, Zugang bei übermäßiger Nutzung einschränkbar). Zitierangabe:
  Federal Office of Topography swisstopo: swissALTI3D,
  [swisstopo.admin.ch/de/hoehenmodell-swissalti3d](https://www.swisstopo.admin.ch/de/hoehenmodell-swissalti3d).
- **Ortssuche** (`POST /geocode`, nur wenn eingeschaltet): „© OpenStreetMap
  contributors" (Daten unter der Open Database License, ODbL-1.0;
  [openstreetmap.org/copyright](https://www.openstreetmap.org/copyright)),
  über den öffentlichen Nominatim-Dienst. Die Nutzungsbedingungen des Dienstes
  sind vor dem ersten öffentlichen Deployment noch zu klären
  (`docs/ENTSCHEIDUNGSLOG.md`).
- **Basiskarte**: Esri World Imagery — *Esri, Maxar, Earthstar
  Geographics, and the GIS User Community*.

---

## 4. Lizenz

Anwendungscode: **AGPL-3.0-or-later**, siehe [`LICENSE`](./LICENSE). Vor
2026-09-18 veröffentlichte Releases bleiben unter der MIT-Lizenz verfügbar,
unter der sie erschienen sind.

Die AGPL deckt nur diesen Code, **nicht** die Satellitendaten oder
Basiskarten-Ergebnisse Dritter (siehe Abschnitt 3).

Hinweis zu AGPL §13: Wer eine veränderte Version dieser Software betreibt und
Nutzer darauf über ein Netzwerk zugreifen lässt, muss ihnen Zugang zum
zugehörigen Quellcode anbieten.
