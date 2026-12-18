# M6-35 — Lokale Gesamtprobe über HTTPS (Oberfläche, `api`, Keycloak)

**Stand:** 18.12.2026, **Fassung 1: Plan mit Fragen (§8), wartet auf Otto.** Noch kein Bau. Draft-PR [#581](https://github.com/oscipal/earthX/pull/581).
**Aufgabe:** M6-35, vorgemerkt in `docs/plans/m6/m6-18-login-frontend.md` §8c (F9, Option 2) und §9. Auftrag Otto
18.12.2026, **Stufe B**, höchstens zwei Bau-PRs neben diesem Plan-PR. Erster Einsatz: D1–D10 aus M6-18 §6 auf Ottos
Rechner (heute P8.13a in `docs/go-live.md`); danach für M5-45 (Keys speichern) und weitere Aufgaben.

**Grundlage:** `docs/plans/m6/m6-18-login-frontend.md` §6, §8c, §9; `deploy/auth/compose.probe.yaml` und
`deploy/auth/probe/`; die Probe-Blöcke aus `docs/plans/m6/m6-17b-konten-backend.md` §5.1 (A11) und
`docs/plans/m6/m6-34-csp-auth.md` §7 (F8); `docker-compose.yml`; `compose.prod.yaml` (Dienste `api`, `auth`, `proxy`,
Migrationsschritte); `deploy/proxy/Caddyfile` (Stufen `access-*`, CSP); `backend/earthx/identity/config.py`;
`backend/earthx/api/main.py` (`_lifespan`); `deploy/auth/db.sh`, `deploy/identity/db.sh`; `deploy/auth/realm/earthx-realm.json`;
`backend/Dockerfile`, `frontend/Dockerfile`, `compose/postgres/Dockerfile`; `.github/workflows/release.yml` (nur gelesen);
`scripts/local-check.ps1`, `docs/lokale-pruefung.md`; `docs/go-live.md` P8.10, P8.13a, P0.12.

**Grenzen:** Modulgrenzen laut `architekturplan.md` 3.1: Die Probe ändert kein Modul des Backends und lockert keine
Regel im Code der Plattform; `identity/config.py` bleibt, wie es ist. Neu sind nur Dateien unter `deploy/` und
`scripts/`, Tests und Dokumente. Keine Secrets, IPs, Hostnamen, Domains, Konto-IDs oder Mail-Adressen im Repo, nur
Variablen und Wegwerfwerte der Probe (`earthx.localhost`, `*.probe.invalid`, `probe`/`probe`). Keine Änderung an
`.github/`. Kein Dienst der Probe erreicht eine reale Quelle (`adr/0002`). Oberflächentexte nur Englisch.

**Belegstufen** wie `adr/0042`: **M** gemessen, **P** im Repo gelesen, **S** Vorwissen, Wortlaut nicht geprüft,
**A** eigene Ableitung. In dieser Sitzung läuft kein Docker-Daemon; nichts hier ist gemessen.

---

## 0. Kurzfassung

Ein eigenes Wegwerf-Projekt `earthx-stack-probe` auf Ottos Rechner: Proxy mit der echten `Caddyfile` in Stufe
`accounts`, Keycloak, eine eigene Postgres mit den Migrationen von pgstac und den eigenen, `api` aus dem Image `search`
des Branches, die gebaute Oberfläche des Branches und Mailpit. Erreichbar unter **`https://earthx.localhost`** auf
`127.0.0.1:443`. Das Zertifikat stellt Caddy mit einer eigenen Wurzel-CA der Probe aus, die nur für `earthx.localhost`
gilt und der Otto einmal im Zertifikatspeicher seines Windows-Benutzers vertraut. Kein `worker`, kein `tiler`, kein
Harvest, kein Weg ins Netz für die Dienste der Probe. Jobs am Konto zeigen Stand-ins in der Datenbank der Probe.

Wichtigster Befund (§1.2): **Auch `https://earthx.localhost:18443` fällt durch `_PUBLIC_URL`**, weil die Regel keinen
Port zulässt. Ohne Lockerung geht nur Port 443. Darum Name und Port als eigene Frage (F1).

Blöcke: Wurzel-CA einmal anlegen, Start, Job-Stand-ins (nach D2), Ende mit `down -v` und Kontrolle. Die Ausnahme von
„kein up/down“ ist eine eigene Frage (F7). Zwei Bau-PRs (F11).

## 1. Befund [P]

### 1.1 Warum Teil B von M6-18 entfiel

- `api` startet mit `EARTHX_ACCESS=accounts` nur, wenn `EARTHX_PUBLIC_URL` auf `_PUBLIC_URL` passt:
  `https://`, dann mindestens zwei Namensteile mit Punkt, **ohne Port, Pfad, Query** (`identity/config.py`,
  Kommentar „https and a host name, nothing else: no port …“). `http://localhost:18080` der bisherigen Probe fällt
  durch: Schema und Name ohne Punkt.
- `api` braucht beim Start (`api/main.py` `_lifespan`): Postgres mit pgstac und den eigenen Migrationen, den Katalog
  von `catalog-load` (sonst bricht `check_item_holdings` bzw. `check_search_index` ab), die Vektoren des Modells
  (`check_embeddings`, Image `search`), die Werte des Objektspeichers (`Store.from_environ`, nur Konfiguration, keine
  Verbindung beim Start), die Einstellungen von `identity` samt zwei Client-Secrets, Passdatei der Rolle
  `earthx_identity` und interner Adresse von Keycloak.
- Die bisherige Probe (`deploy/auth/compose.probe.yaml`) hat Postgres aus `postgres:16-alpine` (ohne PostGIS und
  pgvector), keinen Migrationsschritt und keine `api`.

### 1.2 Neu gefunden

- **Port:** `_PUBLIC_URL` lässt keinen Port zu. `https://earthx.localhost:18443` (Vorschlag aus M6-18 F9) scheitert
  wie `http://localhost:18080`. Die öffentliche Adresse muss also auf Port 443 liegen, sonst stimmen `iss` von
  Keycloak (`KC_HOSTNAME`), Rücksprung `…/account/callback` und Adresse im Browser nicht überein [A].
- **Name:** `earthx.localhost` passt auf `_PUBLIC_URL` (zwei Teile mit Punkt) [P]. Namen unter `.localhost` lösen
  Chrome, Edge und Firefox selbst auf `127.0.0.1` auf, ohne `hosts`-Datei [S, RFC 6761]; `curl.exe` von Windows
  ebenso [S]. PowerShell (`Invoke-WebRequest`) nutzt den Resolver von Windows, der Unternamen von `localhost` nicht
  sicher auflöst [S]; Prüfungen im Block laufen darum mit `curl.exe --resolve` oder im Container.
- **Zertifikat:** Für `*.localhost` nimmt Caddy seine interne CA statt ACME, auch mit `acme_ca` in den globalen
  Optionen [S, im Bau zu messen]. Die Wurzel liegt sonst im Volume `/data` und wäre nach `down -v` bei jedem Start neu.
  Caddy übernimmt eine vorhandene Wurzel aus `/data/caddy/pki/authorities/local/root.crt` und `root.key` [S].
  WebAuthn verweigert Chrome bei Zertifikatsfehlern; ein weggeklicktes Warnfenster reicht für D3–D5 nicht [S].
- **HSTS:** Die `Caddyfile` setzt `Strict-Transport-Security: max-age=31536000` auf jede Antwort [P]. Der Browser merkt
  sich das für `earthx.localhost` ein Jahr (ohne Unternamen). Folge nur: `http://earthx.localhost` wird zu `https://`;
  Entfernen in `chrome://net-internals/#hsts` [S].
- **Realm:** Rücksprung und Ursprung des Clients `earthx-api` stehen als `https://${EARTHX_DOMAIN}/…` im Realm [P];
  mit `EARTHX_DOMAIN=earthx.localhost` passen sie schon beim Import. `deploy/auth/probe/setup.sh` setzt sie fest auf
  `http://localhost:18080` und erwartet nach dem Import `https://localhost:18080/account/callback` [P]: wird
  parametrisiert, die alten Proben bleiben gleich.
- **Client-Secrets:** Der Realm bringt keine Secrets mit; am Server setzt Otto sie in P8.10 [P]. In der Probe setzt
  ein Skript im Container `auth` beide Secrets mit `kcadm` auf Wegwerfwerte aus Dateien, die auch `api` liest [A].
- **Jobs:** Ein Job über die Oberfläche braucht eine Szene aus der Suche, und die Suche fragt eine Quelle. Ohne Weg
  nach draußen gibt es in der Probe keine Szene, also keinen echten Job [A]. Ohne `worker` liefe auch keiner.
- **Frontend:** `compose.prod.yaml` hängt das Image des Frontends als `type: image` ein (Docker Engine ab 28.1) [P].
  Die Probe nimmt stattdessen `docker build --output type=local` in einen Ordner und hängt ihn als `/srv` ein: kein
  Image, keine Abhängigkeit von der Engine-Version [A].
- **`.env`:** `docker-compose.yml` liest Ottos `.env` (`${POSTGRES_USER}` usw.) [P]. Die Probe nutzt
  `docker-compose.yml` darum nicht als Basis, sondern eine eigene Datei, die im Ordner der Kopie liegt, wo keine
  `.env` ist [A].
- **`local-check.ps1`:** Schritt 7 baut die Dienste des lokalen Stacks neu, deren Image-ID sich geändert hat [P]. Die
  Probe baut unter eigenen Namen (`earthx-stack-probe-*`), die Images des Stacks bleiben unberührt [A].
- **Vorprüfung:** `catalog-load`, `pgstac-migrate`, `pypgstac`, `up`, `down` im Text eines Blocks lehnt die Vorprüfung
  ab [P]. Wie in M6-17b und M6-34 läuft Compose über `$dc` mit festem Projektnamen; die Migrationsschritte startet
  `up` über `depends_on`, der Block nennt sie nicht. Das steht offen im Kopf jedes Blocks (F7).

## 2. Vorschlag

### 2.1 Name, Port, Zertifikat (F1, F2)

- **Adresse:** `https://earthx.localhost`, Proxy veröffentlicht nur `127.0.0.1:443:443`. Kein Port 80 nach außen.
  Der Startblock prüft vorher, ob auf 443 schon etwas lauscht, und bricht dann ab.
- **Werte:** `EARTHX_DOMAIN=earthx.localhost` für Proxy und Keycloak (`KC_HOSTNAME=https://earthx.localhost/auth`),
  `EARTHX_PUBLIC_URL=https://earthx.localhost` für `api`. `identity/config.py` unverändert.
- **Wurzel-CA der Probe (Empfehlung F2 = 1):**
  - Ein eigener Block `m6-35-ca` legt sie einmal an: RSA- oder EC-Schlüssel, Wurzel mit
    **Namensbeschränkung** (`nameConstraints`, erlaubt nur `DNS:earthx.localhost`), Laufzeit 2 Jahre, erzeugt mit
    `openssl` in einem Container (Image per Digest, im Bau festgelegt). Ablage in einem festen Ordner
    `..\earthx-ausgaben\probe-ca\` (`root.crt`, `root.key`), Rechte nur für Ottos Konto (`icacls`).
  - Caddy bekommt `root.crt` und `root.key` als Dateien in `/data/caddy/pki/authorities/local/` und stellt damit
    Zwischen- und Blattzertifikate aus. Die `Caddyfile` bleibt unverändert.
  - Otto vertraut der Wurzel **einmal** im Speicher seines Benutzers (`Cert:\CurrentUser\Root`, ohne Admin). Windows
    fragt dabei selbst mit Fingerabdruck nach; darum macht das Otto mit einem Einzeiler aus dem Plan, nicht der Block.
    Chrome, Edge und Windows Hello übernehmen ihn [S]; Firefox nur mit `security.enterprise_roots.enabled` [S].
  - **Entfernen:** Block `m6-35-ca-remove` nennt den Fingerabdruck, Otto löscht mit
    `certutil -user -delstore Root <Fingerabdruck>`, der Block löscht danach den Ordner und prüft, dass der
    Fingerabdruck im Speicher fehlt.
  - Ein gestohlener `root.key` taugt wegen der Namensbeschränkung nur für `earthx.localhost` [S: Windows CryptoAPI und
    Chromes Prüfung werten `nameConstraints` aus; im Bau mit einem Blatt für einen fremden Namen zu prüfen, das der
    Browser ablehnen muss].

### 2.2 Dienste (F3)

| Dienst | in der Probe | woraus | Netz |
|---|---|---|---|
| `proxy` | ja, echte `Caddyfile`, `EARTHX_ACCESS=accounts`, Basic Auth `probe`/`probe` | `caddy` per Digest (wie `compose.prod.yaml`) | `probe`, `front` (Port 443) |
| `auth` | ja, Realm, Theme, Blacklist aus `deploy/auth`, `start.sh` | `keycloak` per Digest | `probe` |
| `postgres` | ja, PostGIS und pgvector | Image `earthx-postgres` des Branches | `probe` |
| Migration pgstac | ja, einmal | Image `search` des Branches, `pypgstac migrate` | `probe` |
| Katalog und eigene Migrationen | ja, einmal | Image `search`, `python -m earthx.catalog.load`, `EARTHX_PROFILE=cloud` | `probe` |
| `api` | ja, Stufe `accounts` | Image `search` des Branches | `probe` |
| Frontend | ja, statische Dateien unter `/srv` des Proxys | `docker build --output` aus `frontend/` | — |
| `mailpit` | ja, statt Relay | `mailpit` per Digest | `probe`, `front` (`127.0.0.1:18026`) |
| Objektspeicher | **nur Werte** (`S3_ENDPOINT=http://objectstore.invalid`, Wegwerf-Schlüssel) | — | — |
| `tiler`, `worker`, `harvester`, Harvest-Schritte, Garage, Messdienste | nein | — | — |

- Das Netz `probe` ist `internal`: kein Dienst der Probe erreicht eine Quelle; nur Proxy und Mailpit hängen zusätzlich
  an `front`, wegen ihrer Ports.
- Ohne `tiler` antworten `/collections`, `/results`, `/colormaps` mit `502`; die Karte zeigt keine Datensatz-Kacheln.
  Die Suche nach Szenen endet mit einem Fehler der Quelle. Beides ist für D1–D10 und M5-45 ohne Belang.
- Die Basiskarte (Hosts in `connect-src`) lädt Ottos Browser selbst, wie bei `npm run dev`; sie ist keine Quelle
  eines Datensatzes.
- Mailpit auf `18026`, damit die Probe neben der alten `earthx-auth-probe` (18025) nicht kollidiert [A].
- `identity` verschickt in der Probe keine eigene Mail (`EARTHX_IDENTITY_SMTP_USER` leer, §3.7 von M6-17b); die
  Mails von Keycloak (Bestätigung, neue Adresse) gehen an Mailpit.

### 2.3 Jobs am Konto (F4)

Empfehlung: **Stand-ins in der Datenbank der Probe.** Ein Block `m6-35-jobs` nach D2 sucht das eine Konto der Probe in
`identity` und legt in den Tabellen von `jobs` drei Jobs an (fertig mit Laufzeit, fehlgeschlagen, wartend); Werte
synthetisch, keine AOI außer einem festen Rechteck im Meer. Damit zeigen „Jobs“ und „Usage“ echte Zeilen der `api`,
und D9 („Delete account“) muss sie mitnehmen: Der Endblock zählt danach `0` Jobs des gelöschten Kontos (Schritt 2 des
Löschens, M6-17b §3.6). Die Spalten und Zustände liest der Bau aus den Migrationen 052 ff.; geschrieben wird nur über
`psql` in der Postgres der Probe.

### 2.4 Datenbank (F5)

- Eigene Postgres der Probe aus `compose/postgres` des Branches, Datenverzeichnis im Volume des Projekts
  `earthx-stack-probe` (entfällt mit `down -v`). Kein Volume, kein Netz, keine Datei und kein Port von Ottos Stack;
  Postgres ohne veröffentlichten Port.
- Reihenfolge beim Start: `postgres` gesund → `deploy/auth/db.sh` (Rolle und Datenbank `keycloak`) und
  `deploy/identity/db.sh` (Login der Rolle `earthx_identity`; legt sie an, wenn Migration 051 noch nicht lief [P]) →
  `up` des Rests: Migration pgstac → Katalog mit den eigenen Migrationen (Schema `identity` mit 051, Jobs am Konto mit
  052) → `auth`, `api`, `proxy`, `mailpit`.
- Wegwerf-Secrets wie bisher: Dateien in der Kopie unter `$out\probe\…\probe-secrets`, 32 Byte hex, nie auf dem
  Bildschirm; `PGPASSFILE` wie am Server (`compose.prod.yaml`, M6-06).

### 2.5 Bau der Images (F6)

Empfehlung: **lokal aus dem Branch, unter eigenen Namen.**

- `docker build` für `earthx-stack-probe-postgres:local` (`compose/postgres`) und `earthx-stack-probe-search:local`
  (`backend`, Ziel `search`); das Frontend als Ordner (`docker build --output type=local frontend`). Der Build-Cache
  des lokalen Stacks wird mitgenutzt, dessen Images bleiben unberührt.
- **Dauer [A]:** kalt 15–25 min (Abhängigkeiten von `backend`, Modell aus Hugging Face beim Bau, pgvector), mit Cache
  2–5 min. Erster Start von Keycloak 2–4 min, Katalog mit Einbettungen 1–5 min.
- **Platz [A]:** etwa 3–4 GB solange die Probe steht (Image `search` mit Modell rund 2,5 GB, Postgres 0,7 GB,
  Keycloak 0,5 GB); mit Cache des Stacks deutlich weniger neu. Der Endblock entfernt die Images der Probe, der
  Build-Cache bleibt (Dockers eigener, `docker builder prune`).
- GHCR (Images von `main` per Digest) wäre kein Bau, prüft aber nur `main` und taugt nicht für den Branch einer
  Aufgabe wie M5-45; die Sichtbarkeit der Pakete ist noch offen (`docs/go-live.md` P0.12).

### 2.6 Blöcke (F7)

Alle Blöcke mit dem Kopf „AUSNAHME von kein up/down (F7 = …)“, Compose über `$dc` mit festem Projektnamen
`earthx-stack-probe`, Ausgaben nur Zahlen, `ok`/`FEHLER`-Zeilen und Adressen der Probe.

| Block | wann | tut |
|---|---|---|
| `m6-35-ca` | einmal | Wurzel-CA mit Namensbeschränkung nach `..\earthx-ausgaben\probe-ca\`; bricht ab, wenn sie schon da ist; gibt Fingerabdruck und Einzeiler zum Import aus |
| `m6-35-probe-start` | je Probe | prüft: nichts vom Projekt übrig, CA da und im Speicher, Port 443 frei; baut Images und Frontend; kopiert `deploy/auth`, `deploy/probe`, `Caddyfile`, `deploy/proxy/about`, `backend/catalog` nach `$out\probe`; Wegwerf-Secrets; startet; setzt Realm und Client-Secrets; prüft `https://earthx.localhost/health`, Stufe `accounts` an `/account`, Zertifikatskette bis zur Wurzel der Probe, CSP auf App- und `/auth/`-Seite; schreibt `urls.txt` |
| `m6-35-jobs` | nach D2 | Job-Stand-ins für das eine Konto (§2.3) |
| `m6-35-probe-end` | je Probe, auch nach Fehler | zählt Mails, Konten, Jobs des gelöschten Kontos, sucht Fangwerte in den Logs wie M6-17b Teil 4; dann `down -v --remove-orphans`, Images der Probe entfernen, Kontrolle „nichts übrig“ (Container, Volumes, Netze, Images), Kopie mit Secrets löschen |
| `m6-35-ca-remove` | wenn Otto die Probe nicht mehr braucht | Fingerabdruck nennen, nach Ottos `certutil` prüfen, Ordner `probe-ca` löschen |

Aufrufe stehen im Bau mit PR-Nummer im Plan, z. B.
`powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr <n> -Name m6-35-probe-start`.

### 2.7 Browser-Schritte (F8, F9)

Lokal mit Mailpit statt Relay und Registrierung an (Realm: `setup.sh` wie bisher; `api`: F9).

| # | lokal | was am Server bleibt (P8.13a) |
|---|---|---|
| D1 | ja | ja, kurz (Stufe 2 am echten Image) |
| D2 | ja, als **Registrierung** mit Wegwerf-Adresse und Bestätigung in Mailpit | ja, **Sign in mit dem Testkonto aus der Admin-Konsole** (Doppelschloss Stufe 2: Registrierung aus, `EARTHX_ACCOUNTS`) |
| D3 | ja | nein |
| D4 | ja | ja: Passkey an der echten Domain (andere RP-ID, Zertifikat von Let's Encrypt) |
| D5 | ja | nein |
| D6 | ja (Mail in Mailpit) | nein (Mail über Relay prüft P8 schon) |
| D7 | ja | nein |
| D8 | ja | nein |
| D9 | ja, dazu Zählung der Jobs im Endblock | ja (löscht das Testkonto) |
| D10 | ja, ohne Sentinel-2: CSP der App-Seiten und von `/auth/` | ja, **mit** Suche in Sentinel-2, Quicklooks und Vorschaubildern fremder Hosts (lokal keine Quelle) |

Neu lokal dazu: „Jobs“ mit drei Zeilen und „Usage“ mit Minuten aus den Stand-ins (nach `m6-35-jobs`).

### 2.8 Wiederverwendung (F10)

- **Compose:** `deploy/probe/compose.yaml` ist die Basis; eine spätere Aufgabe legt `deploy/probe/compose.<aufgabe>.yaml`
  als Overlay daneben (z. B. M5-45: was die Ablage der Keys braucht; eine Gegenstelle für den Prüfaufruf eines Anbieters
  nur als Stand-in im Netz `probe`, nie der echte Host). Die Basis ändert sich dafür nicht.
- **Logik:** `scripts/stack-probe.ps1` (PowerShell 5.1) mit `start`, `jobs`, `end` und `-Overlay <name>`; es kopiert,
  baut, startet, prüft und räumt auf. Der Block einer Aufgabe ist dann der Kopf mit der Ausnahme und ein Aufruf
  (etwa 10 Zeilen); Otto liest die Logik im PR im Skript. Die Ausnahme gilt nur für das Projekt `earthx-stack-probe`
  und den Ordner `probe-ca` (F7).
- **Setup im Container:** `deploy/auth/probe/setup.sh` bekommt die Herkunft als Variable (`PROBE_ORIGIN`, Standard wie
  heute), ein neues `deploy/auth/probe/clients.sh` setzt die Client-Secrets. Eine Aufgabe fügt eigene Skripte unter
  `deploy/probe/` hinzu.
- **Browser-Schritte:** je Aufgabe in ihrem Plan; die Grundschritte (Anmelden, Abmelden, Konto löschen) verweisen auf
  diesen Plan.
- **Doku:** ein Abschnitt „Gesamtprobe“ in `docs/lokale-pruefung.md`: Zweck, Ausnahme, Ports, CA, wie man erweitert.

### 2.9 Was sich nicht ändert

`identity/config.py`, `Caddyfile`, Realm, Theme, `compose.prod.yaml`, `docker-compose.yml`, `scripts/local-check.ps1`
und seine Vorprüfung, `.github/`. Die alte Probe `earthx-auth-probe` bleibt für Keycloak allein bestehen.

## 3. Schnitt (F11)

- **PR 1 — Grundgerüst** (dieser PR, auf dem Branch der Sitzung wie M6-34 in #573): `deploy/probe/compose.yaml`,
  `scripts/stack-probe.ps1` (`start`, `end`), `deploy/auth/probe/clients.sh`, `PROBE_ORIGIN` in `setup.sh`, Blöcke
  `m6-35-ca`, `m6-35-probe-start`, `m6-35-probe-end`, `m6-35-ca-remove` in diesem Plan, Tests. Danach läuft D1–D10
  ohne Jobs. Schätzung [A]: 350–400 Zeilen.
- **PR 2 — Jobs und Übergabe:** `m6-35-jobs` mit `stack-probe.ps1 jobs`, Zählung im Endblock, P8.13a in
  `docs/go-live.md` auf die Spalte „am Server“ aus §2.7 kürzen, Hinweis in M6-18 §6 und §9, Abschnitt „Gesamtprobe“ in
  `docs/lokale-pruefung.md`, Zeile im Entscheidungslog. Schätzung [A]: 200–300 Zeilen. Eigener Branch und PR; die
  Sitzung pusht nur auf ihren eigenen Branch, PR 2 braucht also eine neue Sitzung oder Ottos Freigabe für einen
  zweiten Branch.

## 4. Dateien (Vorschau)

| Datei | PR | neu/geändert |
|---|---|---|
| `deploy/probe/compose.yaml` | 1 | neu |
| `scripts/stack-probe.ps1` | 1, 2 | neu |
| `deploy/auth/probe/setup.sh` | 1 | `PROBE_ORIGIN` |
| `deploy/auth/probe/clients.sh` | 1 | neu |
| `deploy/probe/jobs.sql` | 2 | neu |
| `backend/tests/test_deploy_probe.py` | 1, 2 | neu |
| `backend/tests/test_deploy_auth.py` | 1 | `PROBE_ORIGIN` |
| `docs/plans/m6/m6-35-lokale-gesamtprobe.md` | 1, 2 | Blöcke, Ergebnisse |
| `docs/go-live.md`, `docs/plans/m6/m6-18-login-frontend.md`, `docs/lokale-pruefung.md`, `docs/ENTSCHEIDUNGSLOG.md` | 2 | geändert |

## 5. Tests

- `test_deploy_probe.py`: Compose-Datei parst; Projektname fest; jeder Port nur `127.0.0.1`; `probe` ist `internal`,
  nur `proxy` und `mailpit` an `front`; keine Volumes, Netze oder Images mit Namen des lokalen Stacks, kein `env_file`,
  keine `${…}` aus `.env`; jedes fremde Image per Digest, dieselben Digests wie in `compose.prod.yaml`; **die Umgebung
  von `api` aus der Datei geht mit Wegwerf-Dateien durch `identity.config.from_environ`** (Stufe `accounts`, Issuer
  `https://earthx.localhost/auth/realms/earthx`); Proxy und Keycloak nennen denselben Namen.
- `stack-probe.ps1`: ASCII, keine Syntax von PowerShell 7 (Scanner aus `test_local_check_script.py`), Projektname nur
  `earthx-stack-probe`, nichts außer `$out` und `probe-ca` wird geschrieben.
- `setup.sh`/`clients.sh` mit Stand-ins für `kcadm` (wie `test_deploy_auth.py`): ohne `PROBE_ORIGIN` wie bisher;
  Secrets nie auf der Kommandozeile, nie in der Ausgabe.
- Blöcke: die Vorprüfung über `test_local_check_script.py`.
- Bei Dateien unter `deploy/` immer `backend/tests/test_deploy_setup.py`; `ruff check backend`; `shellcheck` über
  geänderte Skripte. Nie zwei Läufe gleichzeitig; die volle Suite prüft die CI.
- Die Probe selbst läuft nur auf Ottos Rechner; in der Sitzung gibt es keinen Docker-Daemon.

## 6. Risiken und Annahmen

- **Port 443 belegt** (IIS, VPN-Client, andere Tools): Startblock bricht ab und nennt den Prozess, sonst nichts. Ohne
  Lockerung gibt es keinen anderen Port (F1).
- **Caddy mit eigener Wurzel** [S]: Übernimmt Caddy `root.crt`/`root.key` nicht oder lehnt es die Wurzel mit
  Namensbeschränkung ab, hält PR 1 an dieser Stelle an und fragt; eine Wurzel ohne Beschränkung kommt nicht ohne Otto.
- **Namensbeschränkung im Browser** [S]: im Bau mit einem Blatt für einen fremden Namen geprüft, das abgelehnt werden
  muss (Teil des Startblocks).
- **Speicher:** Keycloak 2 GB, `api` mit Modell bis 4 GB, Postgres ~1 GB; Docker Desktop braucht etwa 8 GB frei [A].
- **Gleichzeitig mit dem Harvest:** `local-check.ps1` gibt das Harvest-Lock nach dem Block frei; die Probe läuft
  weiter. Sie teilt nur CPU und Speicher, keine Datei und keinen Port mit dem Stack.
- **HSTS** für `earthx.localhost` bleibt im Browser (§1.2), harmlos.

## 7. Größe

Plan-PR: dieses Dokument. Bau siehe §3; Richtwert 400 Zeilen je PR ohne generierte Dateien.

## 8. Fragen an Otto

**F1 — Name und Port.**
1. **`https://earthx.localhost` auf `127.0.0.1:443`** (Empfehlung: einziger Weg ohne Lockerung, weil `_PUBLIC_URL`
   keinen Port zulässt; keine `hosts`-Datei, Browser lösen `.localhost` selbst auf).
2. Ein eigener Name über `C:\Windows\System32\drivers\etc\hosts` (Admin, Änderung am Rechner), auch auf 443.
3. `https://earthx.localhost:18443`: geht nur mit Port in `_PUBLIC_URL`, also Lockerung (ausgeschlossen).

**F2 — Vertrauen ins Zertifikat.**
1. **Eigene Wurzel-CA der Probe mit Namensbeschränkung auf `earthx.localhost`, einmal in `Cert:\CurrentUser\Root`
   importiert (ohne Admin), Ablage `..\earthx-ausgaben\probe-ca\`, Entfernen mit Block und `certutil -user -delstore`**
   (Empfehlung: gültig für Chrome, Edge und Windows Hello, also Passkeys; ein gestohlener Schlüssel nützt nur für
   diesen Namen; einmal statt je Probe).
2. Nur im Browser: eigenes Firefox-Profil mit der Wurzel in dessen eigenem Speicher; Windows bleibt unverändert,
   Entfernen = Profil löschen. Nachteil: frühere Proben und P8.13a laufen in Chrome.
3. Caddys interne CA ohne Beschränkung, bei jedem Start neu und neu importiert (nicht empfohlen).
4. Chrome mit eigenem Profil und `--ignore-certificate-errors-spki-list` (keine Änderung am Rechner; ob WebAuthn
   damit geht, ist offen [S]).

**F3 — Dienste.**
1. **Wie §2.2: Proxy, Keycloak, Postgres, Migrationen, `api`, Frontend, Mailpit; Objektspeicher nur als Werte; kein
   `tiler`, `worker`, Harvest; Netz der Dienste ohne Weg nach draußen** (Empfehlung).
2. Dazu Garage wie im lokalen Stack (erst sinnvoll mit `worker`, etwa für M5-48).
3. Dazu `tiler` (ohne Quelle keine Kacheln; ohne Nutzen hier).

**F4 — Jobs am Konto.**
1. **Drei Job-Stand-ins in der Datenbank der Probe nach D2; Endblock zählt nach D9 `0`** (Empfehlung: „Jobs“, „Usage“
   und das Löschen sind mit echten Zeilen der `api` sichtbar).
2. Keine Jobs: Liste leer; Jobs am Konto bleiben in P8.13a am Server.
3. Kleiner echter Job: braucht `worker` und eine Quelle; eine reale Quelle ist ausgeschlossen, eine synthetische
   bräuchte einen Eintrag im Image (nicht empfohlen).

**F5 — Datenbank.**
1. **Eigene Postgres aus `compose/postgres` des Branches, Volume nur des Projekts, Migrationen von pgstac und die
   eigenen nur dort, nichts von Ottos Stack** (Empfehlung).
2. Wie 1, aber Datenverzeichnis als `tmpfs` (gar kein Volume; weg bei jedem Neustart von Docker Desktop).

**F6 — Bau.**
1. **Lokal aus dem Branch unter eigenen Namen; kalt 15–25 min, mit Cache 2–5 min; 3–4 GB, Images am Ende entfernt**
   (Empfehlung: prüft den Stand der Aufgabe, auch später für M5-45).
2. Images von `main` aus GHCR per Digest (kein Bau, aber nur `main`; Sichtbarkeit der Pakete offen, P0.12).

**F7 — Ausnahme von „kein up/down“.**
1. **Dauerhaft, aber nur für das Projekt `earthx-stack-probe` (Bau unter eigenen Namen, `up`, `exec`, Schreiben in
   dessen Datenbank, `down -v`, Entfernen seiner Images) und den Ordner `..\earthx-ausgaben\probe-ca\`; als Regel in
   `docs/lokale-pruefung.md`, jeder Block nennt sie im Kopf** (Empfehlung: M5-45 und spätere Aufgaben brauchen keine
   neue Frage, die Grenze bleibt eng).
2. Nur für M6-35, jede spätere Aufgabe fragt neu (wie A11 und F8 bisher).

**F8 — Was P8.13a am Server behält.**
1. **Lokal D1–D10 ohne Sentinel-2; am Server nur noch D1, D2 (Testkonto aus der Admin-Konsole), D4, D9 und D10 mit
   Sentinel-2** (Empfehlung: am Server nur, was lokal nicht geht: Doppelschloss, echte Domain für Passkeys, fremde
   Hosts).
2. Lokal alles, P8.13a bleibt unverändert (doppelt).
3. P8.13a entfällt (nicht empfohlen).

**F9 — Doppelschloss in der Probe.**
1. **`api` der Probe mit `EARTHX_SIGNUP=open`: wer sich registriert, darf hinein** (Empfehlung: einfach; die Liste
   prüfen Tests und P8.13a).
2. Wie Stufe 2: Liste leer, nach der Registrierung trägt ein Zwischenblock den `sub` ein und startet `api` neu.

**F10 — Wiederverwendung.**
1. **Logik in `scripts/stack-probe.ps1` mit `-Overlay`, Basis `deploy/probe/compose.yaml`, Overlays je Aufgabe;
   Blöcke je Aufgabe nur Kopf und Aufruf** (Empfehlung).
2. Blöcke je Aufgabe vollständig (je 150–250 Zeilen, wie M6-17b und M6-34).

**F11 — Schnitt.**
1. **PR 1 Grundgerüst (D1–D10 ohne Jobs) in diesem PR, PR 2 Jobs und Übergabe (go-live, Doku)** (Empfehlung).
2. Alles in einem PR (über dem Richtwert, etwa 600–700 Zeilen).

## 9. Offen, nicht in M6-35

- Garage, `tiler` und `worker` in der Probe (für Aufgaben mit Ergebnissen, etwa M5-48) als Overlay.
- Ein synthetischer Datensatz für echte Jobs in der Probe (bräuchte einen Eintrag im Image; eigene Frage).
- Firefox als zweiter Browser (M6-34 E17 übersprungen).
