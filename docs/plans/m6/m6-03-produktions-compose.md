# M6-03 — Produktions-Compose und Image des Frontends

**Stand:** 30.11.2026, **fertig** (Antworten Otto H1–H4 vom 30.11.2026, §5a). **Aufgabe:** M6-03 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, zwei Draft-PRs:

- **PR 1:** `compose.prod.yaml`, Test, dieser Plan, Nachtrag M6-03 in `adr/0042` §11, eine Zeile im Entscheidungslog.
- **PR 2:** `frontend/Dockerfile` und `frontend/.dockerignore`, auf einem eigenen Branch.

**Grundlage:** `adr/0042` §5.2, §6.1, §6.3, §9.1, §11; M6-Plan §2, §3, §5 (M6-03), §7; `adr/0012` K7; `adr/0015` §9.3; `docker-compose.yml`; `.env.example`; `backend/Dockerfile`; `frontend/vite.config.ts`; `docs/lokale-pruefung.md`.

**Unverändert:** `docker-compose.yml`, `backend/Dockerfile` (A4 ändert es), `.github/`, `.claude/`, `CLAUDE.md`, der Quelltext des Frontends. Kein Konto, kein Bucket, keine VM, keine Adresse unseres Servers, keine Domain.

Belegstufen wie in `adr/0042`: P im Repo gelesen, P\* Primärquelle über GitHub, S Suchtreffer oder Vorwissen, A eigene Ableitung, M in dieser Sitzung gemessen.

---

## 1. Umfang

### 1.1 PR 1 — `compose.prod.yaml`

Überlagerung im Wurzelverzeichnis:

```text
docker compose -f docker-compose.yml -f compose.prod.yaml <befehl>
```

Sie ändert nur, was auf dem Server anders ist:

| Punkt | Umsetzung |
|---|---|
| Images | `image:` aus einer Pflichtvariable, `build: !reset null` (§2.1) |
| Projekt | `name: earthx` (H1 = 1, §5a) |
| Ports | `ports: !reset []` bei jedem Dienst; Platz für den Proxy als Kommentar am Ende von `services:` (M6-04) |
| Neustart | `restart: unless-stopped` nur bei den Langläufern (§2.2) |
| Grenzen | `deploy.resources.limits` je Dienst (§2.3) |
| Logs | Treiber `local`, 20 MB × 5 Dateien je Container |
| Instanz | `EARTHX_PROFILE=cloud` überall, wo die Basis die Variable setzt; `EARTHX_HARVESTER_SCHEDULE=on` im `harvester`; `EARTHX_SOURCE_INSTANCES=1` in `api` und `tiler` |
| Postgres | Werte für 64 GB, `shm_size`, `stop_grace_period`, `POSTGRES_INITDB_ARGS=--data-checksums` (§2.4) |
| S3 | `objectstore`, `objectstore-secrets`, `objectstore-init` mit `!reset null` entfernt; Endpunkt und Region des Anbieters; Schlüssel als Compose-`secrets:` aus Dateien außerhalb des Checkouts (§2.5) |

Braucht Docker Compose **2.24.4 oder neuer** (`!reset`, `!override`) [S]. Geprüft mit Compose v5.7.1 in der Sitzung [M, §4.1]. M6-05 installiert Docker aus dem Paketquellen-Repo des Herstellers, also eine aktuelle Fassung.

### 1.2 PR 2 — Image des Frontends

`frontend/Dockerfile`, zwei Stufen:

1. **Bau:** `node:22.23.5-bookworm-slim` (per Digest gepinnt, Major wie `NODE_VERSION` der CI), `npm ci` aus `package-lock.json`, dann `vite build`.
   - Die Typprüfung (`tsc -b`) bleibt in der CI. Die Testdateien unter `src/` importieren Fixtures aus `backend/tests/fixtures/`, die außerhalb des Build-Kontexts `frontend/` liegen.
2. **Ausgabe:** `FROM scratch` mit nur `dist/` unter `/srv`. Kein Server im Image.

Der Proxy aus M6-04 nimmt die Dateien entweder per `COPY --from=<image>` in sein eigenes Image oder als Image-Mount (`type: image`, Docker Engine 28.1+, [S]); die Wahl trifft M6-04. Die Pfade bleiben relativ, `BASE` leer (M6-Plan §2), am Quelltext ändert sich nichts.

`frontend/.dockerignore` hält `node_modules/`, `dist/`, `e2e/`, `.env*`, `*.local` und Logs aus dem Build-Kontext. Vite liest `.env`-Dateien beim Bau; lokale Werte kommen so nie ins Image.

`backend/tests/test_frontend_image_definition.py` hält die Definition fest: Node der CI mit Digest, ein `npm ci`, letzte Stufe nur `dist/`, `.dockerignore`.

---

## 2. Entscheidungen in der Umsetzung

### 2.1 Platzhalter für die Images

**Gewählt:** je Image eine Pflichtvariable mit der ganzen Referenz samt Digest:

| Variable | Image | Dienste |
|---|---|---|
| `EARTHX_IMAGE_POSTGRES` | `compose/postgres/Dockerfile` | `postgres` |
| `EARTHX_IMAGE_APP` | `backend/Dockerfile`, Stufe `app` | alle übrigen aus `./backend` |
| `EARTHX_IMAGE_SEARCH` | `backend/Dockerfile`, Stufe `search` | `api`, `catalog-load` |
| `EARTHX_IMAGE_WORKER` | `backend/Dockerfile`, Stufe `worker` (Nachtrag A4, 01.12.2026: mit `ogr2ogr` und `tippecanoe`) | `worker` |

Schreibweise `${EARTHX_IMAGE_APP:?…}`. Fehlt der Wert oder ist er leer, bricht **jeder** Compose-Befehl mit der Überlagerung ab und nennt die Variable [M, §4.1].

**Gründe:**

- Kein Wert im Repo: weder Digest noch Name der Registry. Beides legt erst M6-07 fest; `deploy/release.sh` schreibt dann die Referenzen in eine Datei auf dem Server (M6-06, M6-07).
- Kein stiller Rückfall: Ohne `build:` und ohne Vorgabe kann der Server nie aus dem Checkout bauen.
- Der Test prüft, dass jeder Dienst die Variable seiner Bau-Stufe nimmt. Ein Dienst mit `target: search` kann also nicht versehentlich das Image ohne Modell bekommen.

**Verworfen:**

- `ghcr.io/<owner>/<name>@${DIGEST:?…}`: erzwingt die Form mit Digest schon in Compose, legt aber Namen und Ort der Images vor M6-07 fest.
- Platzhalter-Digest im Repo (z. B. lauter Nullen): Ein vergessener Ersatz fällt erst beim Pull auf.

Dass der Wert wirklich `…@sha256:…` ist, prüft das Skript aus M6-06 bzw. `deploy/release.sh` (M6-07), nicht Compose.

### 2.2 Neustart

`unless-stopped` haben die Dienste mit Healthcheck in der Basis: `postgres`, `api`, `tiler`, `worker`, `harvester`.

Die Einmal-Schritte behalten `restart: "no"`. Mit einer Neustart-Regel liefen `pgstac-migrate` und `catalog-load` nach jedem Ende wieder an.

Die Dienste für `docker compose run` bekommen keine Regel; `run --rm` nutzt sie ohnehin nicht.

### 2.3 Grenzen für Speicher und CPU

AX42-1: 8 Kerne / 16 Threads, 64 GB (`adr/0042` §4.2). `cpus` zählt Threads. Werte nach M6-Plan §3 [A]:

| Dienst | Speicher | CPUs | Grund |
|---|---|---|---|
| `postgres` | 28 GB | 8 | 12 GB `shared_buffers`, 3 GB `/dev/shm`, Verbindungen, Seiten-Cache |
| `api` | 4 GB | 4 | Modell der Vektorsuche ~0,7 GB (M5-23) |
| `tiler` | 6 GB | 6 | GDAL-Cache, Fäden; wartet als einziger auf Nutzer |
| `worker` | 8 GB | 4 | 2 Slots à 1,5 GB (M5-30), Supervisor, Pyramiden; seit A4 dazu der Vektor-Import (eigene Grenze 4 GB RSS). Das lokale `mem_limit` der Basis (A4 F2, 6 GB) setzt die Überlagerung mit `!reset` zurück, weil Compose zwei verschiedene Grenzen ablehnt (Nachtrag 01.12.2026) |
| `harvester` | 4 GB | 2 | Takt mit `materialize` |
| **Langläufer zusammen** | **50 GB** | | |
| `catalog-load` | 4 GB | 4 | Einbetten neuer Einträge (64 Texte/s auf 4 Kernen) |
| Schritte `harvest*`, `onboarding-queue` | 4 GB bzw. 1 GB | 2 bzw. 1 | laufen nacheinander (M6-10) |
| `materialize`, Messdienste | 2 GB | 2 | von Hand |
| `pgstac-migrate` | 1 GB | 1 | Einmal-Schritt |

Rest: 50 GB Langläufer plus ein Schritt mit 4 GB lassen rund 10 GB für den Proxy (M6-04), Beszel (M6-09), das System und den Seiten-Cache außerhalb der Container. Der Test hält die Summe unter 56 GB.

CPU-Grenzen sind Obergrenzen, keine Reservierung; sie dürfen zusammen über 16 liegen.

### 2.4 Postgres

| Einstellung | Wert | Begründung |
|---|---|---|
| `shared_buffers` | 12GB | M6-Plan §3: 10–15 GB Daten bei 10⁶ Einträgen, 8–16 GB empfohlen. HNSW (1,1 GB) und heiße Heaps bleiben im Speicher; der Durchsatz bricht ein, wenn der Index nicht hineinpasst (M5-41) |
| `effective_cache_size` | 20GB | Hinweis für den Planer: `shared_buffers` plus der Seiten-Cache, der im 28-GB-Limit übrig bleibt. Der Seiten-Cache zählt gegen das Limit des Containers [A] |
| `maintenance_work_mem` | 2GB | Der Graph des HNSW für 10⁶ Zeilen passt ganz hinein; laut pgvector baut der Index dann deutlich schneller [S, pgvector README]. Autovacuum nutzt den Wert auch, in PG 16 aber höchstens 1 GB je Worker [S] |
| `work_mem` | 64MB | Breite Sortierungen der Suche bleiben im Speicher (lokal 16MB, M5-66 F7). Selbst 16 Abfragen mit je einem Knoten brauchen nur 1 GB |
| `shm_size` | 3g | Docker gibt nur 64 MB `/dev/shm`. Paralleler Bau des HNSW und parallele Abfragen nehmen dort ihren Speicher [S, pgvector README] |
| `stop_grace_period` | 60s | Zeit für den Checkpoint beim schnellen Herunterfahren; sonst endet ein Deploy in einer Wiederherstellung nach Absturz [A] |
| `POSTGRES_INITDB_ARGS` | `--data-checksums` | `adr/0042` §5.2, G3 = 1, nur hier. Wirkt nur bei leerem Datenverzeichnis, also beim ersten Start; M6-05 prüft `SHOW data_checksums` |

Die Werte stehen wie in der Basis auf der Kommandozeile. Ein späterer Umbau gilt damit auch für das bestehende Volume.

### 2.5 S3 und Schlüssel

- **Endpunkt:** `S3_ENDPOINT` und `S3_PUBLIC_ENDPOINT` = `https://fsn1.your-objectstorage.com`, `S3_REGION` = `fsn1` [S, Hetzner-Doku laut `adr/0042` §9.1]. Das ist der öffentliche Endpunkt des Anbieters, keine Adresse von uns. Signierte Links erreicht der Browser dort direkt. M6-04 setzt nur noch `EARTHX_PUBLIC_URL` und `EARTHX_TILER_URL` und nimmt den Endpunkt in die CSP.
- **Bucket:** `S3_BUCKET` als Pflichtvariable; Otto legt Namen und Bucket an (M6-06).
- **Pfad-Stil und Lebenszyklus-Prüfung:** bleiben bei ihren Vorgaben (`S3_ADDRESSING_STYLE=path`, `S3_LIFECYCLE_CHECK=required`), bis der Prüfschritt in §5 etwas anderes ergibt.
- **Schlüssel:** sechs Compose-`secrets:`. Jede Datei liegt unter `${EARTHX_SECRETS_DIR:?…}/s3-{api,tiler,jobs}/{access_key,secret_key}`. Eingebunden werden sie an genau den Pfaden, die `S3_*_KEY_FILE` in `docker-compose.yml` nennt; die Variablen bleiben also unverändert. Jeder Prozess sieht nur sein Paar wie lokal (M4-06).
  - Ein absolutes `target:` funktioniert ohne Swarm [M, §4.1].
  - Die Dateien legt Otto mit Rechten 0600 an (M6-06). Lesbar müssen sie für den Benutzer im Container sein; die Images laufen als root.
- **Abhängigkeiten:** `depends_on` von `api`, `tiler`, `worker` und `harvester` ohne `objectstore*` (`!override`).
- **Lebenszyklus:** Die Regeln aus `compose/objectstore/bootstrap.py` (`results/` 7 Tage, `overviews/` 31 Tage, seit A4 auch `display/` 31 Tage, je mit Abbruch offener Uploads nach 1 Tag) setzt in Produktion niemand automatisch. Otto setzt sie mit dem Bucket (M6-06). Ohne sie startet `worker` nicht.

### 2.6 Was die Überlagerung nicht tut

- **Postgres-Passwort:** bleibt wie in der Basis eine Umgebungsvariable; als Datei mit M6-06 (H3 = 1, §5b).
- **`EARTHX_PUBLIC_URL`, `EARTHX_TILER_URL`:** bleiben bei den Vorgaben der Basis; sie setzt M6-04.
- **`EARTHX_USER_AGENT`:** setzt M6-11.
- **Messdienste** (`measure-tiles`, `bev-probe`, `m5-21-capture`, `meteoswiss-probe`) bekommen das Image wie alle anderen. `measure-tiles` braucht M6-05 für O-M1 auf dem Server.

---

## 3. Tests

`backend/tests/compose/test_compose_prod.py` liest beide Dateien als YAML; Docker läuft in den Test-Jobs der CI nicht (`adr/0002` §1). Ein eigener Loader liest `!reset` und `!override` als Marker. Geprüft wird:

| Test | Fehlerfall, den er fängt |
|---|---|
| jeder Dienst der Basis hat einen Eintrag oder steht mit Grund in `WITHOUT_ENTRY` (heute leer) | neuer Dienst der A-Reihe (A4, A6) ohne Image, Grenzen, Logs (M6-Plan §7) |
| fester Projektname `earthx` nur in der Überlagerung | zweiter Klon auf dem Server startet auf eigenen, leeren Volumes |
| keine Dienste, die die Basis nicht hat (`OWN_SERVICES`, M6-04 trägt dort den Proxy ein) | Tippfehler im Namen erzeugt einen halben neuen Dienst |
| Garage entfernt, niemand hängt per `depends_on` oder Volume daran | Start scheitert am fehlenden Dienst |
| je Dienst `build` entfernt und die Image-Variable der eigenen Bau-Stufe | Bau auf dem Server; `api` ohne Modell |
| kein Dienst veröffentlicht einen Port, kein `network_mode: host` | offene Ports an Proxy und Firewall vorbei |
| Grenzen und Log-Rotation je Dienst; Summe passt auf 64 GB | ungebremster Dienst; volle Platte durch Logs |
| Neustart nur für Langläufer | Einmal-Schritt in Schleife |
| Profil `cloud`, Takt nur im `harvester`, eine Instanz | Prototyp-Quellen in Produktion; doppelter Takt |
| Postgres-Werte in Spannen, `shm_size` > `maintenance_work_mem`, Prüfsummen nur hier | Abbruch beim Bau des HNSW; Prüfsummen lokal (G3) |
| S3 des Anbieters, ein Schlüsselpaar je Prozess aus Dateien unter `EARTHX_SECRETS_DIR`, kein anderer Dienst mit Schlüssel | Schlüssel im Klartext, falscher Schlüssel je Prozess |
| keine Variable mit KEY, SECRET, PASSWORD oder TOKEN im Namen gesetzt (außer `*_FILE`) | Wert eines Secrets im Repo |
| jede Variable der Überlagerung ist Pflicht (`${X:?…}`) | stiller Rückfall auf eine Vorgabe |

Gegenprobe in der Sitzung: Ein entfernter Eintrag, ein Port im `harvester`, `restart` an `pgstac-migrate` und `${S3_BUCKET:-…}` lassen je den passenden Test rot werden [M].

---

## 4. Prüfschritte

### 4.1 In der Sitzung gelaufen [M]

- `docker compose -f docker-compose.yml -f compose.prod.yaml --profile '*' config` mit Platzhaltern für die Pflichtvariablen. Ergebnis:
  - kein `build:`, kein `ports:`, kein Dienst `objectstore*`;
  - die Grenzen, Log-Optionen und Secrets wie oben.
- Ohne die Variablen bricht derselbe Befehl ab und nennt jede fehlende.
- Ein Wegwerf-Container (busybox) mit `secrets:` und absolutem `target:`, `shm_size`, Treiber `local` und Grenzen. `docker inspect` zeigt die Werte, die Secret-Datei liegt am Zielpfad.
- PR 2, Bau des Frontend-Images:
  - Ergebnis: Image 3,7 MB, nur `/srv` mit `index.html`, zwei SVG und `assets/`.
  - Ein Wegwerf-Container mit Image-Mount (`type: image`, `subpath: srv`) sieht die Dateien.
  - Die CA und den Proxy der Sitzung bekam nur das Node-Image der Sitzung über `--build-context`; das Dockerfile bleibt ohne.

### 4.2 Was nicht in die Regeln der lokalen Prüfung passt

Die Regeln in `docs/lokale-pruefung.md` und der Auftrag erlauben im `local-check`-Block nur `docker compose run --rm --no-deps`. Zwei sinnvolle Schritte sind etwas anderes:

- `docker compose … config` startet keinen Container und liest keine Datenbank, ist aber kein `run`.
- `docker build` für das Frontend-Image ist ebenfalls kein `run`.

Darum hat dieser Plan **keinen** `local-check`-Block. Beide Schritte kommen mit M6-07 als CI-Schritte (H4 = 1, §5b).

### 4.3 Lebenszyklus am echten Bucket (O3), von Otto

Otto führt den Schritt aus, nachdem er den Bucket in FSN1 angelegt hat (M6-06). In dieser Aufgabe läuft er nicht; Zugangsdaten nennt der Plan nicht.

**Was:** ob der Hetzner Object Storage die Voraussetzungen aus `adr/0015` §9.3 erfüllt:

- Lebenszyklus mit Präfix;
- Abbruch offener Multipart-Uploads;
- Pfad-Stil;
- SigV4-signierte Links;
- Rechte je Schlüssel.

**Womit:** AWS CLI v2 (`aws s3api`) mit `--endpoint-url https://fsn1.your-objectstorage.com --region fsn1`, je Schritt mit dem genannten Schlüssel als Profil der CLI, nie im Befehl. Die Regeln als JSON mit demselben Inhalt wie `LIFECYCLE_RULES` in `compose/objectstore/bootstrap.py`.

**Schritte und erwartetes Ergebnis:**

1. **Regeln setzen:** `put-bucket-lifecycle-configuration` mit dem Schlüssel des Besitzers. Erwartet: Erfolg.
2. **Regeln lesen:** `get-bucket-lifecycle-configuration` mit dem Schlüssel von `worker` (`s3-jobs`). Erwartet:
   - beide Regeln mit `Status: Enabled`;
   - `Filter` nur mit `Prefix` (`results/` bzw. `overviews/`);
   - `Expiration.Days` 7 bzw. 31;
   - `AbortIncompleteMultipartUpload.DaysAfterInitiation` 1.

   Genau so erkennt `earthx.objectstore.results.is_expiry_rule` die Regel. Steht dort ein weiteres Feld im `Filter`, startet `worker` nicht.
3. **Rechte:** mit dem Schlüssel von `api` bzw. `tiler` ein `put-object` unter `results/`. Erwartet: `AccessDenied`. Mit dem Schlüssel von `worker`: Erfolg, danach `delete-object` ebenfalls Erfolg.
4. **Pfad-Stil und Signatur:** `aws s3 presign` für das Objekt aus Schritt 3 mit `addressing_style = path`. Erwartet: die URL hat die Form `https://fsn1.your-objectstorage.com/<bucket>/results/…`, und ein `curl` darauf liefert 200.
5. **Ablauf:**
   - ein Testobjekt unter `results/` hochladen;
   - einen Multipart-Upload unter `results/` beginnen und nicht abschließen (`create-multipart-upload`).

   Erwartet: Der offene Upload fehlt nach 1–2 Tagen in `list-multipart-uploads`, das Objekt nach 8–9 Tagen in `list-objects-v2`. Hetzner arbeitet Regeln täglich ab, daher die Spanne [S].

**Ausgang:**

- **Alles wie erwartet:** O3 erledigt; `S3_LIFECYCLE_CHECK` bleibt `required`.
- **Schritt 2 weicht nur in der Form ab:** Otto entscheidet mit der Ausgabe ohne Schlüssel und Bucket-Namen.
- **Schritt 4 nur mit virtuellem Stil:** `S3_ADDRESSING_STYLE=virtual` in die Überlagerung.
- **Kein Lebenszyklus mit Präfix:** `adr/0015` §9.3 und `adr/0042` §9.1. Dann gilt `S3_LIFECYCLE_CHECK=off` für `worker`, und Otto entscheidet F17 neu.

---

## 5. Offene Fragen an Otto

**H1 — Fester Projektname in `compose.prod.yaml`?** Ohne `name:` heißt das Compose-Projekt wie der Ordner des Checkouts. M6-05 plant zwei Klone (Betrieb und Harvest). Ein Klon mit anderem Ordnernamen spricht ein anderes Projekt mit eigenen, leeren Volumes an; ein Harvest-Schritt liefe dann gegen eine leere Datenbank.
1. `name: earthx` in `compose.prod.yaml`, nachgetragen in PR 1 (eine Zeile, Test dazu) **(Empfehlung)**
2. in M6-05/M6-10 entscheiden

**H2 — Postgres-Image in GHCR?** M6-07 PR 1 nennt die Images `app`, `search` und Frontend, nicht `compose/postgres` (pgvector aus Quelle).
1. M6-07 baut und pinnt auch das Postgres-Image (`EARTHX_IMAGE_POSTGRES`) **(Empfehlung)**
2. Postgres auf dem Server bauen: `build:` bliebe für `postgres`, gegen „Images per Digest“

**H3 — Postgres-Passwort als Datei?** Heute steht es als Umgebungsvariable in `.env` und ist in `docker inspect` sichtbar (`adr/0042` §6.3 verwirft das). Für `postgres` gäbe es `POSTGRES_PASSWORD_FILE`. Die App-Prozesse lesen `PGPASSWORD`; libpq kennt keine Variante `_FILE`, nur `PGPASSFILE`.
1. in M6-06 lösen, zusammen mit der Liste aller Secrets **(Empfehlung)**
2. jetzt in PR 1

**H4 — Prüfschritte mit Docker außerhalb von `run --rm --no-deps`** (`config` mit Überlagerung, Bau des Frontend-Images)?
1. als Schritte in der CI (Job `compose-topology` bzw. neuer Bau-Job), mit M6-07, das `.github/workflows/` ohnehin ändert; bis dahin die Läufe in der Sitzung (§4.1) und der pytest **(Empfehlung)**
2. Regel in `docs/lokale-pruefung.md` um `docker compose … config` und `docker build` erweitern (startet nichts, liest keine Datenbank) und einen Block nachreichen
3. nur Sitzung und pytest, nichts weiter

## 5a. Antworten Otto (30.11.2026)

- **H1 = 1:** `name: earthx` in `compose.prod.yaml`, in PR 1 nachgetragen. Der Test `test_the_project_name_is_fixed_on_the_server_only` prüft den Namen und dass `docker-compose.yml` keinen hat; lokal benennt weiter der Ordner das Projekt. Geprüft [M]: Mit der Überlagerung heißt das Projekt auch aus einem anders benannten Ordner `earthx`, das Volume `earthx_postgres-data`.
- **H2 = 1:** M6-07 baut und pinnt auch das Postgres-Image.
- **H3 = 1:** das Postgres-Passwort in M6-06.
- **H4 = 1:** `config` und Bau des Frontend-Images als CI-Schritte mit M6-07.

## 5b. Offene Punkte an andere Aufgaben

| # | Punkt | Aufgabe |
|---|---|---|
| H2 | `compose/postgres` im Workflow bauen, nach GHCR schieben und per Digest pinnen; die Referenz kommt als `EARTHX_IMAGE_POSTGRES` auf den Server, wie `app` und `search` | **M6-07** (PR 1) |
| H3 | Postgres-Passwort in die Liste der Secrets: für `postgres` als `POSTGRES_PASSWORD_FILE`, für die App-Prozesse über `PGPASSFILE` oder einen anderen Weg ohne Wert in der Umgebung; heute steht es in `.env` und ist in `docker inspect` sichtbar (`adr/0042` §6.3) | **M6-06** |
| H4 | als CI-Schritte: `docker compose -f docker-compose.yml -f compose.prod.yaml config` mit Platzhaltern für die Pflichtvariablen, und der Bau von `frontend/Dockerfile`; Änderung an `.github/workflows/` mit dem Auftrag von M6-07 | **M6-07** |

---

## 6. Reihenfolge

1. PR 1: Plan, `compose.prod.yaml`, Test, Nachtrag in `adr/0042`, Log-Zeile.
2. PR 2: `frontend/Dockerfile`, `.dockerignore`, Bau in der Sitzung.
3. Nach Ottos Antworten: H1 in PR 1 nachgetragen (`name: earthx` mit Test), H2–H4 als offene Punkte an M6-06 und M6-07 (§5b), Plan auf „fertig“.
