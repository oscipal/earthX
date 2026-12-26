# M6-35 — Lokale Gesamtprobe über HTTPS (Oberfläche, `api`, Keycloak)

**Stand:** 19.12.2026, **Fassung 2: PR 1 gebaut, Probe grün in Lauf 4** (Grundgerüst, §11), Antworten Ottos F1–F11 = 1 mit den Auflagen a–c
(§8a). Fassung 1 war der Plan mit den Fragen (§8). Draft-PR [#581](https://github.com/oscipal/earthX/pull/581); PR 2
(Jobs und Übergabe) folgt auf einem zweiten `claude/`-Branch (Auflage c).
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
**A** eigene Ableitung. In der Sitzung läuft kein Docker-Daemon; gemessen ist nur, was Caddy 2.11.9 als Programm und
Python ohne Docker zeigen (§11).

---

## 0. Kurzfassung

Ein eigenes Wegwerf-Projekt `earthx-stack-probe` auf Ottos Rechner: Proxy mit der echten `Caddyfile` in Stufe
`accounts`, Keycloak, eine eigene Postgres mit den Migrationen von pgstac und den eigenen, `api` aus dem Image `search`
des Branches, die gebaute Oberfläche des Branches und Mailpit. Erreichbar unter **`https://earthx.localhost`** auf
`127.0.0.1:443`. Das Zertifikat für `earthx.localhost` (etwa 1 Jahr) signiert eine eigene Wurzel der Probe, deren
Schlüssel danach gelöscht und nie gespeichert wird (Auflage a); Otto vertraut der Wurzel im Zertifikatspeicher seines
Windows-Benutzers. Caddy lädt das fertige Zertifikat und verwaltet selbst keines. Kein `worker`, kein `tiler`, kein
Harvest, kein Weg ins Netz für die Dienste der Probe. Jobs am Konto zeigen Stand-ins in der Datenbank der Probe (PR 2).

Wichtigster Befund (§1.2): **Auch `https://earthx.localhost:18443` fällt durch `_PUBLIC_URL`**, weil die Regel keinen
Port zulässt. Ohne Lockerung geht nur Port 443. Darum Name und Port als eigene Frage (F1).

Blöcke (§10): `m6-35-ca` (Zertifikat anlegen oder erneuern), `m6-35-probe-start`, `m6-35-probe-end` (mit `down -v` und
Kontrolle), `m6-35-ca-remove`; in PR 2 dazu die Job-Stand-ins. Die Logik steht in `scripts/stack-probe.ps1` (F10 = 1),
die dauerhafte Ausnahme von „kein up/down“ in `docs/lokale-pruefung.md` (F7 = 1).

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
- **Zertifikat:** Ohne eigenes Zertifikat stellt Caddy für `*.localhost` mit seiner internen CA aus [M, §11], deren
  Wurzel samt Schlüssel im Volume `/data` läge. Mit Auflage a lädt Caddy stattdessen ein fertiges Zertifikat, dessen
  Wurzel keinen Schlüssel mehr hat (§2.1). WebAuthn verweigert Chrome bei Zertifikatsfehlern; ein weggeklicktes
  Warnfenster reicht für D3–D5 nicht [S].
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
  Der Startblock prüft vor allem anderen, ob auf 443 schon etwas lauscht, nennt dann den Prozess und bricht ab, ohne
  etwas zu bauen oder zu starten (Auflage b).
- **Werte:** `EARTHX_DOMAIN=earthx.localhost` für Proxy und Keycloak (`KC_HOSTNAME=https://earthx.localhost/auth`),
  `EARTHX_PUBLIC_URL=https://earthx.localhost` für `api`. `identity/config.py` unverändert.
- **Zertifikat (F2 = 1 mit Auflage a):**
  - Block `m6-35-ca` baut das Image `app` des Branches und lässt darin ohne Netz `deploy/probe/tls.py` laufen: eine
    Wurzel (EC P-256, `CA:true`, `pathlen 0`, **Namensbeschränkung** nur `DNS:earthx.localhost`, kritisch) und ein
    Zertifikat für `earthx.localhost` (365 Tage, `serverAuth`, SAN `earthx.localhost`). Der Schlüssel der Wurzel
    existiert nur im Speicher des Prozesses und wird **nie geschrieben**; geschrieben werden `root.crt`,
    `earthx.localhost.crt` und `earthx.localhost.key` (0600) nach `..\earthx-ausgaben\probe-ca\`, danach nur für Ottos
    Konto lesbar (`icacls`). Mit der Wurzel lässt sich also nichts weiter signieren.
  - Derselbe Block legt die Wurzel mit `certutil -user -addstore Root` in `Cert:\CurrentUser\Root` (ohne Admin;
    Windows fragt selbst mit dem Fingerabdruck nach) und nimmt jede ältere Wurzel der Probe (Subjekt
    `EarthX stack probe root …`) mit `certutil -user -delstore Root` heraus. Läuft das Zertifikat in weniger als
    30 Tagen ab oder fehlt die Wurzel im Speicher, erzeugt ein erneuter Lauf eine neue Wurzel; sonst tut er nichts.
  - Caddy lädt das fertige Zertifikat über `deploy/probe/probe.Caddyfile`: die echte `Caddyfile` per `import`, dazu ein
    zweiter Block für denselben Namen auf dem nicht veröffentlichten Port 9443 mit `tls <crt> <key>`. Ein so geladenes
    Zertifikat liegt für alle Blöcke im Speicher von Caddy, und Caddy verwaltet keinen Namen, für den es schon eines hat
    [M, §11]. Kein ACME, keine eigene CA von Caddy, `Caddyfile` unverändert.
  - Die Namensbeschränkung bleibt zweite Sicherung. **Ob Chrome sie bei lokal installierten Wurzeln durchsetzt, ist
    offen** [S]; die Probe setzt es nicht voraus und prüft es nicht.
  - **Entfernen:** Block `m6-35-ca-remove` nimmt jede Wurzel der Probe aus dem Speicher und löscht den Ordner.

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
- Keycloak und Caddy laufen in den Images, die `compose.prod.yaml` per Digest festlegt; das Skript liest sie dort und
  gibt sie als Variablen an Compose (§11, Dependabot).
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
  Bildschirm; `PGPASSFILE` wie am Server (`compose.prod.yaml`, M6-06). Die beiden Passdateien kopiert ein Schritt
  `secrets-init` mit Modus 0600 in ein Volume der Probe (§11).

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

Jeder Block ist der Kopf mit der Ausnahme (F7 = 1, `docs/lokale-pruefung.md`, „Gesamtprobe“) und ein Aufruf von
`scripts/stack-probe.ps1` dieses Standes. Ausgaben nur Zahlen, `ok`/`FEHLER`-Zeilen und Adressen der Probe.

| Block | wann | tut |
|---|---|---|
| `m6-35-ca` | einmal, dann nach etwa 11 Monaten | Zertifikat und Wurzel (§2.1); nichts, wenn es noch über 30 Tage gilt und die Wurzel im Speicher ist |
| `m6-35-probe-start` | je Probe | **zuerst** Port 443 (Auflage b: belegt → Prozess nennen, Abbruch ohne Bau und Start); dann nichts vom Projekt übrig, Zertifikat gültig und Wurzel vertraut; baut `postgres`, `search` und das Frontend; kopiert nach `$out\probe`; Wegwerf-Secrets; Datenbank (Rollen, Passdateien, pgstac, Katalog mit Migrationen); startet `auth`, `api`, `proxy`, `mailpit`; Realm und Client-Secrets; prüft über `curl.exe` mit dem Speicher von Windows `/health`, `/account` (`401`), den Issuer von Keycloak, CSP und Oberfläche unter `/`; schreibt `urls.txt` |
| `m6-35-probe-end` | je Probe, auch nach Fehler | Mails, Konten in `identity`, Fangmuster in den Logs von `api`, `auth`, `proxy` und im Access-Log (nur Zahlen); dann `down -v`, Reste nach Label, Images der Probe entfernen, Kontrolle „nichts übrig“, Kopie mit Secrets löschen |
| `m6-35-ca-remove` | wenn Otto die Probe nicht mehr braucht | Wurzeln der Probe aus dem Speicher, Ordner `probe-ca` löschen |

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
- **Logik:** `scripts/stack-probe.ps1` (PowerShell 5.1) mit `ca`, `ca-remove`, `start`, `end` (PR 2: `jobs`) und
  `-Overlay <name>` (nimmt `deploy/probe/compose.<name>.yaml` dazu, auch beim Ende); es kopiert,
  baut, startet, prüft und räumt auf. Der Block einer Aufgabe ist dann der Kopf mit der Ausnahme und ein Aufruf
  (etwa 10 Zeilen); Otto liest die Logik im PR im Skript. Die Ausnahme gilt nur für das Projekt `earthx-stack-probe`,
  seine Images und den Ordner `probe-ca` (F7).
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

- **PR 1 — Grundgerüst** (in #581 wie M6-34 in #573): `deploy/probe/compose.yaml`, `deploy/probe/probe.Caddyfile`,
  `deploy/probe/tls.py`, `scripts/stack-probe.ps1` (`ca`, `ca-remove`, `start`, `end`), `deploy/auth/probe/clients.sh`,
  `PROBE_ORIGIN` in `setup.sh`, Regel in `docs/lokale-pruefung.md`, Blöcke und Browser-Schritte in §10, Tests. Danach
  läuft D1–D10 ohne Job-Stand-ins. Dazu, nach den Läufen bei Otto: Healthcheck von Postgres über TCP, Zugang des
  Dienstkontos zur Admin-API (Realm-Datei, P8.11a), Prüfkonto im Startblock, Labels als JSON im Endblock (§11), und
  P8.13a in `docs/go-live.md` auf die Spalte „am Server“ aus §2.7 gekürzt (Otto, 19.12.2026, nach Lauf 4).
- **PR 2 — Jobs und Übergabe** auf einem zweiten `claude/`-Branch dieser Sitzung (Auflage c): `stack-probe.ps1 jobs`
  und Block `m6-35-jobs`, Zählung der Jobs im Endblock, Hinweis in M6-18 §6 und §9.
  **Nachtrag (M5-48 J12 = 1, Otto 23.12.2026; 25.12.2026):** PR 2 entfällt. Echte Jobs statt Stand-ins bringt das
  Overlay `keys` mit `worker` und einem zweiten Silo als Objektspeicher; „Delete account“ (D9) mit Jobs prüft dessen
  Endblock (`0` Jobs, `0` Läufe eines Kontos, `0` offene Tickets, `0` Keys), siehe
  `docs/plans/m5/m5-48-jobs-mit-key.md` §9c. `stack-probe.ps1` bekommt kein `jobs`.

## 4. Dateien

| Datei | PR | neu/geändert |
|---|---|---|
| `deploy/probe/compose.yaml`, `deploy/probe/probe.Caddyfile`, `deploy/probe/tls.py` | 1 | neu |
| `scripts/stack-probe.ps1` | 1, 2 | neu |
| `deploy/auth/probe/clients.sh` | 1 | neu |
| `deploy/auth/probe/setup.sh` | 1 | `PROBE_ORIGIN`, erwarteter Rücksprung aus `EARTHX_DOMAIN` |
| `backend/tests/test_deploy_probe.py` | 1, 2 | neu |
| `backend/tests/test_deploy_setup.py` | 1 | Name der Probe, Platzhalter von Caddy |
| `docs/lokale-pruefung.md` | 1 | Abschnitt „Gesamtprobe“ |
| `docs/plans/m6/m6-35-lokale-gesamtprobe.md`, `docs/ENTSCHEIDUNGSLOG.md` | 1, 2 | Antworten, Blöcke, Ergebnisse |
| `docs/go-live.md` | 1 | P8.11a, P8.13a gekürzt |
| `docs/betrieb.md` | 1 | §4.3 Zugang des Dienstkontos zur Admin-API |
| `deploy/auth/realm/earthx-realm.json`, `docker-compose.yml`, `deploy/auth/compose.probe.yaml`, `deploy/auth/probe/check-account.sh` | 1 | Befunde der Läufe (§11) |
| `docs/plans/m6/m6-18-login-frontend.md` | 2 | Verweise |

## 5. Tests

- `test_deploy_probe.py` (neu): Projektname und Images nur unter `earthx-stack-probe-*`; Keycloak und Caddy mit
  denselben Digests wie in `compose.prod.yaml`; kein `env_file`, nur die zwei Variablen `EARTHX_PROBE_IMAGE_*`; Ports
  nur `127.0.0.1:443` und `127.0.0.1:18026`; nur `proxy` und `mailpit` an `front`; Volumes und Netze nur des
  Projekts; Migrationen nur im Profil `setup`. **Die Umgebung von `api` aus der Datei geht mit Wegwerf-Dateien durch
  `identity.config` und `objectstore.config`, wie sie sind** (Stufe `accounts`, Issuer
  `https://earthx.localhost/auth/realms/earthx`); dieselbe Adresse mit Port wird weiter abgelehnt. Proxy, Keycloak
  und `api` nennen denselben Ursprung und dieselben Client-Secrets.
- `probe.Caddyfile`: importiert das echte `Caddyfile` und fügt nur Zertifikat und Antwort `404` hinzu.
- `tls.py`: genau ein privater Schlüssel wird geschrieben (der des Zertifikats, `0600`); die Kette prüft; Wurzel ist
  CA nur für `earthx.localhost` (kritisch) und läuft länger als ihr Zertifikat; Laufzeit 365 Tage; ein Ordner mit
  Zertifikat, ein fehlender Ordner und falsche Eingaben werden abgelehnt, ohne etwas zu schreiben.
- `clients.sh` mit Stand-in für `kcadm`: Secrets nur über stdin, nie in Argumenten oder Ausgabe; unbrauchbare Werte
  und fehlende Datei brechen ab. `setup.sh` behält ohne `PROBE_ORIGIN` den Ursprung der alten Probe.
- `stack-probe.ps1`: ASCII, keine Syntax von PowerShell 7 (Scanner aus `test_local_check_script.py`); die Prüfung von
  Port 443 steht vor jedem Bau, Start und Schreiben; Compose immer mit `-p earthx-stack-probe`, `run` immer mit
  `--no-deps`; Images nur unter dem Präfix; `Remove-Item` nur in `$out`, `probe-ca` und der Kopie; `certutil` nur
  mit `-user`.
- `test_deploy_setup.py`: Namen der Probe als erlaubte Hosts, Platzhalter von Caddy (`{$…}`) sind keine Hosts.
- Blöcke: die Vorprüfung über `test_local_check_script.py`.
- Die Probe selbst läuft nur auf Ottos Rechner; in der Sitzung gibt es keinen Docker-Daemon und kein Windows.

## 6. Risiken und Annahmen

- **Port 443 belegt** (IIS, VPN-Client, andere Tools): Startblock bricht ab und nennt den Prozess, sonst nichts. Ohne
  Lockerung gibt es keinen anderen Port (F1).
- **Schannel und Chrome mit der Wurzel** [S]: dass Windows die Kette mit EC-Schlüsseln und kritischer
  Namensbeschränkung annimmt, zeigt erst der Startblock (`curl.exe` ohne `--cacert`). Sperrlisten gibt es keine; darum
  `--ssl-no-revoke` [S].
- **Namensbeschränkung im Browser:** offen (Auflage a), nicht vorausgesetzt, nicht geprüft.
- **Passkey bleibt im Authentikator:** D5 nimmt ihn aus Keycloak, nicht aus Windows Hello oder vom Handy; Otto löscht
  ihn dort bei Bedarf selbst (Windows: Einstellungen → Konten → Passkeys).
- **Speicher:** Keycloak 2 GB, `api` mit Modell bis 4 GB, Postgres ~1 GB; Docker Desktop braucht etwa 8 GB frei [A].
- **Gleichzeitig mit dem Harvest:** `local-check.ps1` gibt das Harvest-Lock nach dem Block frei; die Probe läuft
  weiter. Sie teilt nur CPU und Speicher, keine Datei und keinen Port mit dem Stack.
- **HSTS** für `earthx.localhost` bleibt im Browser (§1.2), harmlos.

## 7. Größe

Plan-PR: dieses Dokument. Bau siehe §3; Richtwert 400 Zeilen je PR ohne generierte Dateien.

**PR 1 liegt über dem Richtwert** (gemessen, ohne Plan und Doku): etwa 840 Zeilen Code und Konfiguration
(`stack-probe.ps1` 380, `compose.yaml` 267, `tls.py` 123, `clients.sh` 36, `probe.Caddyfile` 12, `setup.sh` und
`test_deploy_setup.py` 24) und 394 Zeilen Tests. Die Schätzung lag bei 600–700 Zeilen für beide PRs zusammen. Was
dazukam: Auflagen a und b (Wurzel ohne gespeicherten Schlüssel, Wechsel nach Ablauf, Prüfung von Port 443),
`secrets-init` für `pgpass` (§11), das Aufräumen nach dem Label auch nach einem halben Start, `-Overlay` und die
vollständige Umgebung von `api` mit Stufe `accounts`. Ein weiterer Schnitt (Zertifikat für sich) würde den ersten Lauf
nicht prüfbar machen; darum bleibt es bei einem Bau-PR für das Grundgerüst.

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

## 8a. Antworten (Otto, 18.12.2026)

F1–F11 = 1, mit drei Auflagen und der Fassung von F7:

- **Auflage a (F2):** Der private Schlüssel der Wurzel wird nach dem Signieren des Zertifikats für `earthx.localhost`
  gelöscht und nie gespeichert; das Zertifikat läuft etwa ein Jahr (365 Tage). Danach erzeugt der Block `m6-35-ca` eine
  neue Wurzel, entfernt die alte aus `Cert:\CurrentUser\Root` und importiert die neue. Die Namensbeschränkung bleibt
  als zweite Sicherung; ob Chrome sie bei lokal importierten Wurzeln durchsetzt, ist **offen** (§6) und wird in der
  Probe nicht vorausgesetzt.
- **Auflage b (F1):** Der Startblock prüft vor allem anderen, ob `127.0.0.1:443` frei ist; wenn nicht, nennt er den
  Prozess (`Get-NetTCPConnection`, `Get-Process`) und bricht ab, ohne etwas zu bauen oder zu starten.
- **Auflage c (F11):** PR 2 kommt auf einen zweiten `claude/`-Branch dieser Sitzung.
- **F7:** Die dauerhafte Ausnahme gilt nur für das Projekt `earthx-stack-probe`, seine Images und den Ordner
  `..\earthx-ausgaben\probe-ca\`; als Regel in `docs/lokale-pruefung.md` („Gesamtprobe“) und im Kopf jedes Blocks.

Eingetragen in `docs/ENTSCHEIDUNGSLOG.md` (18.12.2026).

## 9. Offen, nicht in M6-35

- Garage, `tiler` und `worker` in der Probe (für Aufgaben mit Ergebnissen, etwa M5-48) als Overlay.
- Ein synthetischer Datensatz für echte Jobs in der Probe (bräuchte einen Eintrag im Image; eigene Frage).
- Firefox als zweiter Browser (M6-34 E17 übersprungen).

## 10. Prüfung auf Ottos Rechner

Regel: `docs/lokale-pruefung.md`, Abschnitt „Gesamtprobe“ (F7). Alle Blöcke rufen nur `scripts/stack-probe.ps1` auf;
was er tut, steht dort und im Kopf des Blocks. Reihenfolge beim ersten Mal: `m6-35-ca`, `m6-35-probe-start`, die
Browser-Schritte D1–D10 (§10.2), `m6-35-probe-end`. Danach je Probe nur Start, Schritte, Ende; `m6-35-ca` erst wieder,
wenn der Startblock sagt, das Zertifikat ende, oder einmal im Jahr. `m6-35-ca-remove` nur, wenn die Probe nicht mehr
gebraucht wird.

### 10.1 Blöcke

**Zertifikat** (einmal; Windows zeigt den Fingerabdruck und fragt, ob du der Wurzel „EarthX stack probe root <Datum>“
trauen willst: mit dem Fingerabdruck in der Ausgabe vergleichen, dann „Ja“). Dauer beim ersten Mal etwa 5–10 min (Bau des
Images `app`).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 581 -Name m6-35-ca
```

<!-- local-check:m6-35-ca -->
```powershell
# M6-35 Gesamtprobe, Zertifikat (Plan 2.1, 8a Auflage a): erzeugt eine Wurzel, die nur fuer earthx.localhost gilt, und
# ein Zertifikat fuer 365 Tage; der Schluessel der Wurzel bleibt im Speicher von tls.py und wird nie geschrieben. Die
# Wurzel kommt nach Cert:\CurrentUser\Root (ohne Admin, Windows fragt), alte Wurzeln der Probe kommen dort heraus.
# Gilt das Zertifikat noch mehr als 30 Tage und ist die Wurzel vertraut, tut der Block nichts.
# AUSNAHME (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur das Projekt
# earthx-stack-probe, seine Images earthx-stack-probe-* und der Ordner probe-ca neben $out. Hier: Bau und Entfernen
# des Images earthx-stack-probe-app:local, Schreiben nach probe-ca. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action ca -Out $out
```
<!-- /local-check -->

**Start** (prüft zuerst Port 443; baut Postgres, `api` und die Oberfläche aus dem Branch, startet die Probe und prüft
Health, Stufe, Issuer und CSP; dann meldet er das Prüfkonto `pruef@probe.invalid` über `/account/login` an, erwartet
`GET /account` `200` mit dessen Adresse und löscht es mit `DELETE /account` (`204`), also den Weg von D2 und D9 einmal
ohne Browser). Dauer kalt 15–25 min, mit Cache 2–5 min [S]; Platz 3–4 GB, bis zum Ende. Am Schluss
stehen Adressen und Wegwerf-Adressen in `$out\urls.txt`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 581 -Name m6-35-probe-start
```

<!-- local-check:m6-35-probe-start -->
```powershell
# M6-35 Gesamtprobe, Start (Plan 2.2-2.6, 8a Auflage b): prueft vor allem anderen, ob 127.0.0.1:443 frei ist, und
# bricht sonst mit dem Prozess ab, ohne etwas zu bauen oder zu starten. Dann: Kopie von deploy\probe, deploy\auth und
# Caddyfile nach $out\probe, Wegwerf-Secrets dort, Bau der Images earthx-stack-probe-postgres, -search und der
# Oberflaeche, eigene Datenbank mit allen Migrationen, Keycloak mit Registrierung und Mailpit, api in der Stufe
# accounts, proxy mit dem echten Caddyfile auf https://earthx.localhost (127.0.0.1:443), Mailpit auf 127.0.0.1:18026.
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur das Projekt
# earthx-stack-probe, seine Images earthx-stack-probe-* und der Ordner probe-ca neben $out (hier nur gelesen). Eigene
# Volumes und Netze, kein Wert aus .env, keine Quelle. Ottos Stack bleibt unberuehrt. Ende mit m6-35-probe-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out
```
<!-- /local-check -->

**Ende** (nach D10, auch nach einem Fehler beim Start): zählt Mails und Konten, sucht in den Logs nach Adressen,
Codes, Cookies und Basic Auth, dann `down -v`, Entfernen der Images und die Kontrolle, dass nichts übrig ist.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 581 -Name m6-35-probe-end
```

<!-- local-check:m6-35-probe-end -->
```powershell
# M6-35 Gesamtprobe, Ende (Plan 2.6): liest Zahl der Mails und der Konten (nach D9: 0), sucht in den Logs von api,
# auth und proxy nach Wegwerf-Adressen, code=, session_state, Cookies von Keycloak, Basic Auth und Query im Pfad, und
# entfernt danach, auch nach einem Fehler, die Probe: down -v, Reste nach dem Label des Projekts, Images der Probe,
# Kontrolle nichts uebrig, Loeschen der Kopie mit den Wegwerf-Secrets.
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur das Projekt
# earthx-stack-probe und seine Images earthx-stack-probe-*. Zertifikat und Wurzel bleiben. Ottos Stack bleibt
# unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->

**Wurzel entfernen** (nur wenn die Probe nicht mehr gebraucht wird; die nächste Probe braucht dann wieder
`m6-35-ca`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 581 -Name m6-35-ca-remove
```

<!-- local-check:m6-35-ca-remove -->
```powershell
# M6-35 Gesamtprobe, Wurzel entfernen (Plan 2.1): nimmt jede Wurzel der Probe (EarthX stack probe root) aus
# Cert:\CurrentUser\Root und loescht den Ordner probe-ca neben $out. Windows fragt je Wurzel.
# AUSNAHME (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur der Ordner probe-ca und die
# Wurzeln der Probe im Speicher des Benutzers. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action ca-remove -Out $out
```
<!-- /local-check -->

Von Hand, falls ein Block nicht mehr läuft: `certmgr.msc` → Vertrauenswürdige Stammzertifizierungsstellen →
Zertifikate → „EarthX stack probe root <Datum>“ löschen; den Ordner `..\earthx-ausgaben\probe-ca\` löschen.

### 10.2 Browser-Schritte D1–D10

In Chrome oder Edge, nach `m6-35-probe-start`. App: `https://earthx.localhost` (Basic Auth `probe` / `probe`),
Mailpit: `http://127.0.0.1:18026`. Wegwerf-Adressen: `konto@probe.invalid` (D2), `konto-neu@probe.invalid` (D6);
Passwort frei wählbar, nur für die Probe. Der Schloss-Knopf in der Adresszeile zeigt eine gültige Verbindung ohne
Warnung; sonst abbrechen und `m6-35-ca` laufen lassen.

| # | Schritt | Erwartung |
|---|---|---|
| D1 | Seite öffnen, Basic Auth; Panel „Account“; Processing und Upload ansehen | Zertifikat gültig; „Sign in“; Processing-Knöpfe gesperrt mit „Sign in to run jobs“; Upload mit „Sign in to upload an AOI“; Liste der Jobs „Sign in to see your jobs“ |
| D2 | „Sign in“ → „Register“ mit `konto@probe.invalid`; Mail in Mailpit öffnen, Link bestätigen | Formular unter `https://earthx.localhost/auth/…`; zurück in der App, Panel mit der Adresse, keine Passkeys, Zähler „0 of … min today“ |
| D3 | „Add passkey“, Dialog von Windows Hello **abbrechen** | „No new passkey was saved. …“ |
| D4 | „Add passkey“, mit Windows Hello (PIN) durchführen | „Passkey added: …“, Zeile mit Datum |
| D5 | Mülleimer am Passkey, bei Keycloak bestätigen | „Passkey removed“ |
| D6 | „Change email“ → `konto-neu@probe.invalid`; Mail in Mailpit bestätigen | Rückfrage nach dem Passwort, danach Hinweis auf die Bestätigung; nach dem Link die neue Adresse im Panel |
| D7 | „Export my data“ | Datei `account.json` mit der Adresse; danach löschen |
| D8 | „Sign out“, dann „Sign in“ mit der neuen Adresse | Panel abgemeldet, dann wieder angemeldet, ohne Registrierung |
| D9 | „Delete account“, **später als 10 min** nach der letzten Anmeldung | „For safety, sign in once more first.“, nach der Anmeldung zweite Rückfrage, danach „Account deleted.“ und „Sign in“ |
| D10 | Konsole (F12) offen bei D1–D9, auf Karte, Panels und den Seiten unter `/auth/` | keine CSP-Meldung; Suche in Sentinel-2 entfällt lokal (keine Quelle), bleibt in P8.13a |

Rückmeldung je Schritt: `D<n>: ok` oder `D<n>: FEHLER <Kurzfassung>`, dazu `$out\lauf.txt` von Start und Ende.

Nach D4 bleibt der Passkey in Windows Hello, auch nach D5 und D9 (Keycloak löscht nur seine Seite). Entfernen: Windows
11 Einstellungen → Konten → Passkeys → Eintrag `earthx.localhost`; unter Windows 10 Chrome → Einstellungen → Passwörter
und Autofill → Passkeys verwalten.

Jobs am Konto (drei Stand-ins, „Usage“ mit Minuten) folgen mit PR 2 (§3).

## 11. Befunde beim Bau

- **Caddy lädt das Zertifikat der Probe ohne Änderung am `Caddyfile`** [M, Caddy 2.11.9 in der Sitzung]: Ein
  zweiter Block für denselben Namen auf Port 9443 mit `tls <crt> <key>` lädt das Zertifikat; Caddy meldet „skipping
  automatic certificate management because one or more matching certificates are already loaded“ und liefert es auf
  443 aus, ohne `pki`-Ordner und ohne ACME. Mit einem anderen Namen im Zusatzblock stellte Caddy dagegen selbst aus.
- **`pgpass` braucht `0600`:** libpq und asyncpg übergehen eine Datei, die Gruppe oder andere lesen können; Bind-Mounts
  unter Windows zeigen weite Rechte. Der Einmal-Schritt `secrets-init` kopiert die Dateien darum mit `install -m 0600`
  in das Volume `pgpass`.
- **Keycloak und Caddy per Variable:** `test_deploy_auth.py` verlangt, dass nur die Compose-Dateien, die Dependabot
  liest, diese Images nennen; ein neuer Eintrag in `.github/dependabot.yml` ist ausgeschlossen. `stack-probe.ps1`
  setzt `EARTHX_PROBE_IMAGE_AUTH` und `…_PROXY` aus `compose.prod.yaml`; ein Test prüft dieselben Digests.
- **Client-Secrets:** Der Realm-Import enthält keine Secrets; `clients.sh` setzt die Wegwerfwerte über
  `kcadm … -f -` (stdin).
- **PowerShell 5.1:** Der Alias `curl` geht einer Funktion gleichen Namens vor (Funktion heißt `Fetch`, Aufruf von
  `curl.exe` mit `--resolve`); `Invoke-WebRequest` löst `.localhost` nicht sicher auf [S].
- **Erster Lauf (18.12.2026, Stand `96c10b59`):** `m6-35-ca` ok; `m6-35-probe-start` scheiterte an `deploy/auth/db.sh`
  mit „the database system is shutting down“ [M, Otto]. `pg_isready` ohne `-h` meldete schon den Zwischenserver des
  Entrypoints (nur Socket) als bereit. Der Healthcheck fragt jetzt über TCP (`-h 127.0.0.1`), wo der Zwischenserver
  nicht lauscht; keine Wartezeit im Skript. Gleich mitgezogen: `deploy/auth/compose.probe.yaml` und
  `docker-compose.yml` (den erbt `compose.prod.yaml`). Die Service-Container in `.github/workflows/` haben dasselbe
  Muster; dort ohne Rückfrage keine Änderung (bisher dort kein Fehler bekannt).
- **Zweiter Lauf (18.12.2026, Stand `49fee22b`):** Start und D1 ok; nach D2 `GET /account` `503`, im Log von `api`
  `service-token 200`, `admin-user 401` [M, Otto]. Ursache [M, Keycloak 26.8.3 in der Sitzung, gleicher Realm und
  dieselben Einstellungen für den Hostnamen]: Keycloak 26.8 prüft bei jedem Aufruf der Admin-API Audience
  (`https://<name>/auth/admin/realms/earthx`) und Scope `kc-admin-api` des Tokens (`AdminRoot`, Schalter
  `admin.audienceCheckEnabled`, Vorgabe an). Den Client-Scope `kc-admin-api` legt Keycloak beim Import an, hängt ihn
  aber nur an seine eigenen Clients (`admin-cli`, `security-admin-console`). Das Token von `earthx-admin-api` hatte
  `aud` `realm-management` und `scope` `profile email`: jeder Aufruf `401`. Nicht die Ursache: Aussteller und
  Hostname (`iss` ist immer der öffentliche Name, auch über `http://auth:8080`; die Prüfung nimmt ebenfalls den
  öffentlichen Namen), `hostname-backchannel-dynamic`, „Full scope allowed“ (das hätte `403` gegeben, nicht `401`).
  **Am Server dasselbe:** gleiches Image, gleiche Realm-Datei; ohne P8.11a wäre jeder Aufruf der Admin-API `401` und
  `GET /account` `503` gewesen (P8.13). Behoben in `earthx-realm.json`: `defaultClientScopes` `basic`,
  `service_account`, `kc-admin-api`; `fullScopeAllowed` `false`; die drei Rollen als `clientScopeMappings`. Gemessen
  danach: `users/<id>`, `users`, `events`, `credentials` `200`, `DELETE users/<id>` `204`, `DELETE sessions/<x>` `404`,
  `clients` `403`; die WARN zu „Full scope allowed“ kommt nicht mehr. Dieselben Schritte mit `kcadm` auf einen schon
  importierten Realm (alte Fassung der Datei) ergeben dasselbe; sie stehen in `docs/betrieb.md` §4.3 und als P8.11a.
  Der Startblock prüft den Weg jetzt selbst mit einem Prüfkonto (§10.1); Anmeldeformular und Rücksprung mit `code`
  sind mit 26.8.3 gemessen, der Teil mit `curl.exe` ist [A].
- **Dritter Lauf (19.12.2026, Stand `935ef5f7`):** Start ok (Prüfkonto: `GET /account` `200`, `DELETE` `204`),
  D1–D9 ok, D10 ohne CSP-Meldung [M, Otto]. Der Endblock prüfte nichts: `docker ps --format '{{.Label "…"}}'`
  kam ohne die inneren Anführungszeichen bei `docker` an (Windows PowerShell 5.1 entfernt sie bei nativen Programmen),
  `docker` endete mit `template: function "com" not defined`, und der Block hielt das für „kein Projekt“ und räumte nur
  auf [M, am Rechner nachgestellt]. Jetzt: Container über `docker ps -aq`, ihre Labels mit `docker inspect --format
  '{{json .Config.Labels}}'` als JSON (`.Labels` von `docker ps` ist eine Zeichenkette mit Kommas, die Dateien enthalten
  selbst Kommas). Nur ohne jeden Container des Projekts räumt der Block ohne Befund auf; Labels nicht lesbar,
  verschiedene Dateien, fehlende Dateien oder `docker ps` ohne Antwort sind `FEHLER`, die Prüfungen laufen dann nicht.
  Ein Test lehnt `"` in Argumenten nativer Aufrufe des Skripts ab; sonst hatte keiner eins (die Blöcke rufen nur das
  Skript). Mit pwsh und einem Stand-in für `docker` geprüft [M]; PowerShell 5.1 selbst [A].
- **Vierter Lauf, kurz** (nur der Endblock ist neu): `m6-35-probe-end` (Rest von Lauf 3, falls noch etwas steht),
  `m6-35-probe-start`, D2, D6, D9 **gleich danach** (die Rückfrage nach 10 min lief in Lauf 3 schon), `m6-35-probe-end`,
  dann `m6-35-probe-end` **noch einmal**. Erwartet beim ersten Ende: `mails:` mindestens 2 (D2, D6), `konten in
  identity: 0`, jede Suche in den Logs `0 Treffer`, `down -v`, „nichts uebrig“, kein `FEHLER`. Beim zweiten Ende nur
  „Kein Container des Projekts; es wird nur aufgeraeumt.“ und „nichts uebrig“, ohne `FEHLER`.
- **Vierter Lauf (19.12.2026 17:00, Stand `9ecb4851`): grün** [M, Otto]. Start ok; D2, D6, D9 ok. Erstes Ende:
  `mails` 2, `konten in identity` 0, in den Logs von `api`, `auth`, `proxy` und in `access.log` je 0 Treffer für
  Mail-Adresse, `code=`, `session_state`, Cookie von Keycloak, Wert der Basic Auth und Query im Pfad; `down -v` ok,
  nichts übrig (Container, Volumes, Netze, Images 0/0/0/0), Kopie mit Wegwerf-Secrets gelöscht. Zweites Ende: „Kein
  Container des Projekts; es wird nur aufgeraeumt.“, nichts übrig, kein `FEHLER`. Mit Lauf 3 (D1–D10, CSP 0) ist
  D1–D10 lokal geprüft; P8.13a ist auf den Teil am Server gekürzt (F8 = 1).
- **In der Sitzung nicht prüfbar** (kein Docker, kein Windows): Schannel mit der Wurzel, Dialog von `certutil`,
  `Get-NetTCPConnection`, Bau und Start der Images; geprüft durch Ottos Läufe 1–4 (oben).
