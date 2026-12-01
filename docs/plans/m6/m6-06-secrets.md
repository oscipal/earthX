# M6-06 — Secrets und Konfiguration

**Stand:** 01.12.2026, **Fassung 2, fertig** (Antworten Otto K1–K4, §10a; umgesetzt). **Aufgabe:** M6-06 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, ein Draft-PR.

**Grundlage:** `adr/0042` §6.3 (F8 = 1), §6.4, §8.1; M6-Plan §4.5, §5 (M6-06, M6-07, M6-08, M6-09, M6-10); `docs/plans/m6/m6-03-produktions-compose.md` §2.5, §5 (H3 = 1); `docs/plans/m6/m6-04-proxy-tls.md` §2.7, §6.2, §8 (L1–L4); `docs/plans/m6/m6-05-server-einrichten.md` §3, §4a (J1–J5), §8; `compose.prod.yaml`; `deploy/setup.sh`; `deploy/proxy/Caddyfile`; `docs/betrieb.md`; `compose/objectstore/bootstrap.py` (Rechte je Schlüssel); `docs/lokale-pruefung.md`.

**Im PR:** dieser Plan; `deploy/check-secrets.sh`; `.env.prod.example`; `compose.prod.yaml` (Postgres-Passwort als Datei); `backend/earthx/api/main.py` (`postgres_settings`, K1 = 1); `deploy/setup.sh` (Verweis `.env`, Paket `age`); Tests (`backend/tests/test_deploy_check_secrets.py`, `test_deploy_setup.py`, `compose/test_compose_prod.py`, `earthx/api/test_postgres_password.py`, `integration/test_api_password_file.py`); `docs/betrieb.md` §9, §10; Nachtrag in `adr/0042` §6.3; eine Zeile im Entscheidungslog.
**Unverändert:** `docker-compose.yml`, `frontend/`, `.github/`, `.claude/`, `CLAUDE.md`, `.gitignore` (`.env` stand schon darin). Nichts bestellt, kein Konto, kein Server, kein Wert eines Secrets, keine Adresse, kein Hostname, keine Konto-ID, keine Domain.

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **S** Doku bzw. Vorwissen, aus der Sitzung nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Ein Ort:** alles Geheime liegt auf dem Server unter `EARTHX_SECRETS_DIR` (`/etc/earthx/secrets`, 0700, Besitzer `earthx` laut `setup.sh`), eine Datei je Wert, 0600. Nicht geheime Einstellungen (Bucket, Domain, Images) liegen in einer Datei daneben (K2), nie ein Secret darin.
2. **Postgres-Passwort als Datei (H3) geht fast ohne Backend-Änderung** [M, §2]: `postgres` liest `POSTGRES_PASSWORD_FILE`, alle Prozesse mit psycopg/libpq (auch `pypgstac`) lesen `PGPASSFILE`. **Nur `api`** braucht eine Zeile Code: der Pool von `stac-fastapi-pgstac` verlangt `PGPASSWORD` als Pflichtfeld (K1).
3. **Liste aller Secrets** (§3) mit Zweck, Ort, Rechten, Rotation und Folge bei Verlust; was erst M6-07 bis M6-10 brauchen, steht mit der Aufgabe darin.
4. **`deploy/check-secrets.sh`** (§5) meldet fehlende, leere, zu offen lesbare, falsch geformte oder widersprüchliche Pflichtwerte, ohne je einen Wert oder Hash auszugeben; Exit-Code ≠ 0 bei Fehler. Läuft in CI über pytest mit einem Wegwerf-Verzeichnis voller Zufallswerte, ohne Server. M6-07 ruft es vor jedem Start auf.
5. **`docs/betrieb.md`:** Anlegen, Rotation je Secret, Notfallpaket offline bei Otto (K4), Verlust eines Schlüssels, Go-Live-Schritte für M6-13.

## 1. Umfang

| Teil | hier | später |
|---|---|---|
| Liste aller Secrets, Ablage, Rechte, Rotation, Verlust | ja | Ergänzung der Einträge durch M6-07 bis M6-10 |
| Postgres-Passwort als Datei (H3) | ja | — |
| Prüfskript, `.env.prod.example` | ja | Aufruf vor jedem Start: M6-07 (`deploy/release.sh`) |
| Werte anlegen | nein: Otto, nach `docs/betrieb.md` (Go-Live) | — |
| Bucket, Policy je Schlüssel, Lebenszyklus beim Anbieter | Schritte im Handbuch | Prüfung am Testkonto: M6-03 §4.3 |
| Sicherung (age, Scaleway) | Ort und Rechte | Skript und Restore-Test: M6-08 |
| Deploy-Schlüssel mit erzwungenem Befehl | Ort, Rotation, Verlust | Schlüssel, `release.sh`, Workflow: M6-07 |
| GitHub-App des Harvest (F12) | Ort, Rotation, Verlust | App, Token-Tausch: M6-10 |
| Token der Überwachung | Ort, Rotation, Verlust | Dienst, Herzschläge: M6-09 |

---

## 2. Befund H3: Postgres-Passwort als Datei [M]

Gemessen in dieser Sitzung (Postgres 16 der Sitzung, Docker 29.9.3, `postgis/postgis:16-3.7`, `stac-fastapi.pgstac` 6.4.1); kein Wert ausgegeben.

| Prozess | Weg | Ergebnis |
|---|---|---|
| `postgres` (Image) | `POSTGRES_PASSWORD_FILE` auf eine Datei mit 0600 und fremdem Besitzer (UID 1001, wie `earthx` auf dem Server) | Cluster legt sich an; Anmeldung über das Netz mit dem Wert gelingt, mit falschem Wert `password authentication failed`. Das Entrypoint-Skript liest die Datei als root, bevor es zu `postgres` wechselt. `docker inspect` zeigt kein `POSTGRES_PASSWORD` |
| psycopg/libpq (`catalog-load`, `materialize`, alle `harvest-*`, `worker`, `tiler`, `harvester`, `measure-tiles`, Pools in `api`) | `PGPASSFILE`, `PGPASSWORD` nicht gesetzt | verbindet; libpq sucht im Format `host:port:db:user:password` |
| `pypgstac migrate` (`pgstac-migrate`) | wie psycopg (`dsn=""`, Verbindungsdaten aus der Umgebung) | P: Code von `pypgstac.db` |
| `api`, Pool von `stac-fastapi-pgstac` (asyncpg) | ohne `PGPASSWORD` | **startet nicht**: `PostgresSettings` hat `pgpassword` als Pflichtfeld (`missing`) |
| dasselbe mit `pgpassword = ""` als Vorgabe | asyncpg bekommt eine DSN ohne Passwort, findet kein `PGPASSWORD` und liest `PGPASSFILE` | verbindet |
| libpq mit `PGPASSFILE` in 0640 | — | **abgelehnt**: libpq (und asyncpg) ignorieren eine Passwortdatei, die die Gruppe lesen darf. Darum 0600 für diese Datei, ohne Ausnahme |

**Folgen:**

- Zwei Dateien für einen Wert: `postgres/password` (nur der Wert, für `POSTGRES_PASSWORD_FILE`) und `postgres/pgpass` (eine Zeile `postgres:5432:<db>:<user>:<wert>`). Das Prüfskript vergleicht beide, ohne sie auszugeben.
- `POSTGRES_PASSWORD_FILE` wirkt nur beim ersten Start (leeres Datenverzeichnis). Danach ändert nur `ALTER ROLE` das Passwort (Rotation, §6).
- Der Wert besteht aus `[0-9a-f]` (`openssl rand -hex 32`). So braucht er in `pgpass` und in der DSN von `api` kein Escaping; das Prüfskript verlangt diese Form.
- In `compose.prod.yaml`: je Dienst mit `PGPASSWORD` in der Basis `PGPASSWORD: !reset null`, `PGPASSFILE: /run/secrets/pgpass` und das Secret `pgpass`; bei `postgres` `POSTGRES_PASSWORD: !reset null`, `POSTGRES_PASSWORD_FILE` und das Secret `postgres-password`. `!reset` auf einem Schlüssel unter `environment` entfernt ihn [M, `docker compose config`].
- Die Basis interpoliert `${POSTGRES_PASSWORD}` weiter. Steht die Variable leer in der Datei der Einstellungen, warnt Compose nicht; das Prüfskript verlangt dort einen leeren Wert.

### 2.1 Unter welcher UID lesen die Dienste `PGPASSFILE`? [M, P]

Auftrag Otto (zu K1): libpq liest die Datei als Prozessbenutzer; lesen alle mit derselben UID, reicht eine Datei, sonst eine Kopie je UID.

| Dienste | Image (Stufe von `backend/Dockerfile`) | Benutzer im Container |
|---|---|---|
| `pgstac-migrate`, `materialize`, alle `harvest-*`, `harvester`, `tiler`, `worker`, `measure-tiles` | `app` | root (UID 0) |
| `api`, `catalog-load` | `search` (`FROM app`) | root (UID 0) |
| `postgres` (liest `POSTGRES_PASSWORD_FILE`) | `compose/postgres` (`postgis/postgis:16-3.7`) | Entrypoint als root, wechselt erst danach zu `postgres` |

- **Beleg:** `app` und `search` setzen kein `USER` (nur die Stufe `runner` des lokalen Runners setzt 10001, sie ist kein Compose-Dienst); das Basis-Image `python:3.12-slim` hat `User` leer [M, `docker image inspect`]; kein Dienst in `docker-compose.yml` oder `compose.prod.yaml` setzt `user:`, `cap_drop` oder `userns_mode` [P].
- **Probe [M]:** Datei 0600, Besitzer UID 1001: als root im Container lesbar; mit `--user 10001` und mit `--cap-drop DAC_OVERRIDE` nicht. Root liest sie über die Fähigkeit `DAC_OVERRIDE`, die Docker standardmäßig gibt; libpq und asyncpg prüfen nur die Rechte (keine Bits für Gruppe und andere), nicht den Besitzer.
- **Ergebnis:** alle lesen mit derselben UID 0, **eine Datei** reicht. Besitzer bleibt `earthx` statt root: `check-secrets.sh` (läuft als `earthx`, auch aus `release.sh`) muss sie lesen, um sie mit `postgres/password` zu vergleichen, und root liest sie ohnehin. **Abweichung vom Wortlaut** („Besitzer diese UID“), zur Bestätigung durch Otto.
- **Wächter:** `test_every_reader_of_the_password_file_runs_as_root` wird rot, sobald eine der beiden Stufen ein `USER` bekommt oder ein Dienst `user:`, `cap_drop` oder `userns_mode`. Dann braucht dieser Dienst eine Kopie mit seiner UID als Besitzer und `check-secrets.sh` eine Zeile dafür.

---

## 3. Liste aller Secrets

**Maßgeblich ist `docs/betrieb.md` §9.1** (dort mit den Antworten K3, K4: S14 Wiederherstellungscodes, S15 Passphrase). Diese Tabelle ist der Stand der Fassung 1.

**Ablage:** Unter `EARTHX_SECRETS_DIR` je Zweck ein Unterverzeichnis (0700), darin Dateien mit 0600, Besitzer `earthx:earthx` (`setup.sh` legt nur das Verzeichnis an). Die Container laufen als root und lesen die Dateien über Compose `secrets:` (Bind-Mount, Rechte und Besitzer bleiben). Kein Secret als Umgebungsvariable, keines in `docker inspect`.

### 3.1 Auf dem Server

| # | Secret | Zweck | Datei unter `EARTHX_SECRETS_DIR` | Wer liest | Aufgabe |
|---|---|---|---|---|---|
| S1 | Postgres-Passwort | Rolle `POSTGRES_USER` | `postgres/password`, `postgres/pgpass` | `postgres` (Init), alle Prozesse mit Datenbank | **M6-06** |
| S2 | S3-Schlüssel `api` | signiert GET-Links auf Ergebnisse, nur lesen | `s3-api/access_key`, `s3-api/secret_key` | `api` | **M6-06** (Pfade aus M6-03) |
| S3 | S3-Schlüssel `tiler` | liest Ergebnisse für Kacheln, nur lesen | `s3-tiler/access_key`, `s3-tiler/secret_key` | `tiler` | **M6-06** |
| S4 | S3-Schlüssel `jobs` | schreibt und löscht Ergebnisse, liest Lebenszyklus | `s3-jobs/access_key`, `s3-jobs/secret_key` | `worker` | **M6-06** |
| S5 | Basic Auth der Zugangssperre | `<benutzer> <bcrypt-hash>` bis M6-12 (F6 = 1) | `proxy/basic_auth` | `proxy` | **M6-06** (Format M6-04) |
| S6 | Schlüssel des Sicherungsziels bei Scaleway | Upload der Dumps in einen Bucket mit Object Lock | `backup/s3_access_key`, `backup/s3_secret_key` | Sicherung | M6-08 |
| S7 | age-Schlüssel der Sicherung | Empfänger (öffentlich) verschlüsselt die Dumps; Identität (privat) entschlüsselt; beide auf dem Server (K3 = 1). Wer den Server übernimmt, kann damit alte Sicherungen entschlüsseln: hingenommen, weil er die laufende Datenbank ohnehin hat; neu bewerten mit Teil 2 | `backup/age_recipient`, `backup/age_identity` | Sicherung, Restore-Test | M6-08 |
| S8 | privater Schlüssel der GitHub-App (F12) | kurzlebige Token für Branches `harvest/*` und PRs | `github-app/private_key.pem` | Harvest-Lauf | M6-10 |
| S9 | Token bzw. Adressen der Herzschläge | Takt, Harvest-Lauf, Sicherung melden sich beim externen Dienst; Schlüssel des Beszel-Agenten | `monitoring/…` | Zeitgeber, Agent | M6-09 |

Nicht geheim, aber nicht ins Repo (Bucket-Name, Domain, Images, App- und Installations-ID der GitHub-App, Benutzer- und Datenbankname): Datei der Einstellungen nach K2, Vorlage `.env.prod.example`.

### 3.2 Nicht auf dem Server

| # | Secret | Wo | Aufgabe |
|---|---|---|---|
| S10 | privater Deploy-Schlüssel (SSH, Ed25519) | nur als Secret der GitHub-Umgebung `production` (nicht rücklesbar); auf dem Server nur der öffentliche Teil in `authorized_keys` von `earthx` mit `command="…/deploy/release.sh",restrict` | M6-07 |
| S11 | S3-Schlüssel des Besitzers (Hetzner) | Passwortmanager; legt Bucket, Policy und Lebenszyklus an, nie auf dem Server | **M6-06** |
| S12 | Admin-SSH-Schlüssel und Passphrase, Passwort des Admins | Ottos Rechner, Passwortmanager (`docs/betrieb.md` §8) | M6-05 |
| S13 | Zugänge zu Hetzner (Robot, Console), Scaleway, Registrar, GitHub, Überwachungsdienst, je mit 2FA | Passwortmanager; Scaleway mit eigenem Konto, nie über das Hetzner-Konto erreichbar | Otto |
| S14 | Wiederherstellungscodes der 2FA (Hetzner, Scaleway, GitHub, Registrar) | Passwortmanager und Papier; nie auf dem Server, nie im Notfallpaket; halbjährlich geprüft (K4) | Otto |
| S15 | Passphrase des Notfallpakets | Papier an einem dritten Ort; nicht auf den USB-Sticks, nicht im Eintrag des Pakets (K4) | Otto |

### 3.3 Rechte, Rotation, Folge bei Verlust und Leck

| # | Rechte beim Anbieter | Rotation | Verlust (Wert weg) | Leck (Wert bekannt) |
|---|---|---|---|---|
| S1 | Rolle nur im Compose-Netz erreichbar (kein Port) | jährlich, bei Verdacht | kein Datenverlust: neuer Wert per `ALTER ROLE` über den lokalen Socket im Container | Zugriff nur aus einem Container; drehen |
| S2, S3 | lesen, nur Bucket der Plattform (`bootstrap.py`: `read`) | jährlich, bei Verdacht | neuer Schlüssel beim Anbieter | Ergebnisse lesbar; sofort drehen |
| S4 | lesen, schreiben, löschen; kein Besitz | jährlich, bei Verdacht | wie S2 | Ergebnisse änderbar oder löschbar; sofort drehen |
| S5 | — | bei jeder Weitergabe des Passworts, sonst jährlich | neuer Hash | Fremde sehen die gesperrte Seite; drehen |
| S6 | nur dieser Bucket; schreiben (lesen nach M6-08); Object Lock im Modus Compliance verhindert Löschen | jährlich | neuer Schlüssel bei Scaleway | Chiffrate lesbar (ohne S7 nutzlos), nicht löschbar; Kosten durch Füllen möglich; drehen |
| S7 | — | jährlich; **alte Identität bleibt im Notfallpaket, bis die letzte damit verschlüsselte Sicherung abgelaufen ist** (30 Tage Object Lock) | **ohne Identität sind alle Sicherungen unlesbar** → darum zweifach offline (§7) | mit S6 sind die Dumps lesbar; neues Paar, alte Sicherungen laufen nach 30 Tagen ab |
| S8 | App: `contents`, `pull_requests`, nur dieses Repo | jährlich, bei Verdacht | neuer Schlüssel in den Einstellungen der App | Branches und PRs im Namen der App; Merge nur nach den Pflicht-Checks; alten Schlüssel löschen |
| S9 | je Prüfung | bei Verdacht | neu erzeugen | falsche Herzschläge verdecken einen Ausfall; drehen |
| S10 | `command=` erzwingt `release.sh` mit einem Digest | jährlich | neues Paar | nur `release.sh`; welche Digests es nimmt, regelt M6-07; Schlüssel austauschen |
| S11 | Besitzer | jährlich | neuer Schlüssel in der Console | Bucket ganz offen; sofort drehen |

---

## 4. Konfiguration auf dem Server

- **`.env.prod.example`** im Repo: jede Variable, die `compose.prod.yaml` als Pflicht verlangt (`${X:?…}`), dazu `POSTGRES_USER`, `POSTGRES_DB` und `POSTGRES_PASSWORD` (bleibt leer, mit Grund). Nur `NAME=` und Kommentare; Spätere mit ihrer Aufgabe (`EARTHX_USER_AGENT` M6-11, IDs der GitHub-App M6-10).
- **Datei der Einstellungen** (K2 = 1): `EARTHX_SECRETS_DIR/compose.env` (0640), in beiden Klonen ein Verweis `.env` darauf (`setup.sh` Schritt 12; bricht ab, wenn Git `.env` nicht ignoriert oder schon eine andere `.env` dort liegt). `check-secrets.sh` meldet darin bekannte Secret-Namen mit Wert, Schlüssel, Hashes und den Inhalt jeder Secret-Datei.
- **Keine Werte im Repo:** ein Test prüft, dass `.env.prod.example` nur leere Werte hat und jede Pflichtvariable aus `compose.prod.yaml` nennt.

## 5. Prüfskript `deploy/check-secrets.sh`

**Aufruf:** `deploy/check-secrets.sh [--dir <verzeichnis>] [--env-file <datei>] [--owner <benutzer>]`; Vorgaben `/etc/earthx/secrets`, die Datei aus K2, `earthx`. Bash, ohne Abhängigkeiten außer coreutils; liest die Datei der Einstellungen als Text, führt sie nie aus (`source`).

**Prüft:**

| Fall | Meldung (Beispiel) |
|---|---|
| Verzeichnis fehlt, ist kein Verzeichnis, nicht 0700 oder falscher Besitzer | `secrets dir: mode 0755, want 0700` |
| Pflichtdatei fehlt, ist ein Link oder keine reguläre Datei | `postgres/pgpass: missing` |
| leer oder nur Leerzeichen, mehr als eine Zeile | `s3-api/secret_key: empty` |
| zu offen: Bits für andere, Schreibrecht der Gruppe; 0600 Pflicht für alle Secrets, 0640 erlaubt nur für die Datei der Einstellungen | `proxy/basic_auth: mode 0644, want 0600` |
| falscher Besitzer | `s3-jobs/access_key: owner root, want earthx` |
| Form: Postgres-Wert nur `[0-9a-f]`, mindestens 32 Zeichen; `pgpass` mit Host `postgres`, Port 5432, Benutzer und Datenbank wie in den Einstellungen; Basic Auth genau `<benutzer> <bcrypt-hash>`; S3-Schlüssel ohne Leerraum | `postgres/pgpass: user differs from POSTGRES_USER` |
| Widerspruch: Passwort in `pgpass` ≠ `postgres/password`; zwei Prozesse mit demselben S3-Schlüssel | `s3-api and s3-tiler share an access key` |
| Platzhalter statt Wert (`changeme`, `<…>`, `example`, `placeholder`, `xxx`) | `s3-api/access_key: looks like a placeholder` |
| Einstellungen: Pflichtvariable fehlt oder leer (aus der Datei oder der Umgebung, damit `release.sh` Images übergeben kann); `EARTHX_SECRETS_DIR` ≠ geprüftes Verzeichnis; `POSTGRES_PASSWORD` nicht leer; ein Name mit `PASSWORD`, `SECRET`, `TOKEN` oder `KEY` (außer `*_FILE`) mit Wert | `settings: S3_BUCKET is empty` |

**Ausgabe:** je Prüfung eine Zeile `ok` bzw. der Fehler; nie ein Wert, nie ein Hash, nie ein Teil davon, auch nicht in Fehlern von Werkzeugen (Vergleiche mit `cmp -s` bzw. in der Shell, ohne Ausgabe). Am Ende `n problems` und Exit-Code 1; Aufrufehler 2; alles gut 0.

**Liste der Pflichtwerte:** genau das, was `compose.prod.yaml` heute einbindet (S1–S5). M6-08, M6-09 und M6-10 tragen ihre Dateien mit ihrem Secret ein; ein Test hält Skript, `compose.prod.yaml` und `.env.prod.example` gleich.

**Vor jedem Start:** M6-07 ruft das Skript in `deploy/release.sh` vor `up -d` auf und bricht bei Exit-Code ≠ 0 ab. Ein Neustart über `restart: unless-stopped` braucht es nicht, weil sich dabei keine Datei ändert.

## 6. Rotation (Ablauf im Handbuch)

- **S1:** neuen Wert in beide Dateien, `ALTER ROLE … PASSWORD` über `psql` im Container, Prüfskript, alle Dienste mit Datenbank neu erzeugen (Sekunden Ausfall). Dateien in place schreiben (`>`), nicht ersetzen: ein Bind-Mount hängt am Inode.
- **S2–S4:** neuen Schlüssel beim Anbieter mit denselben Rechten, Dateien schreiben, Prüfskript, den einen Dienst neu erzeugen, alten Schlüssel löschen. Kein Ausfall.
- **S5:** `caddy hash-password` wie M6-04 §6.2 Schritt 4, Datei schreiben, `proxy` neu erzeugen.
- **S6–S11:** Ablauf mit der jeweiligen Aufgabe; das Handbuch hat je eine Zeile mit Verweis.
- **Nach jeder Rotation:** Notfallpaket neu (§7), Datum im Manifest.

## 7. Notfallpaket (offline bei Otto)

**Inhalt:** Kopie von `EARTHX_SECRETS_DIR` mit Datei der Einstellungen; age-Identität der Sicherung (S7, auch die vorige, solange Sicherungen damit leben); Wiederherstellungscodes der Konten (S13); ein Manifest (Dateiliste, Datum der letzten Rotation je Secret, **keine Werte**); Verweis auf `docs/betrieb.md` §6 (Wiederherstellen). Nicht hinein: S10 (wird neu erzeugt), Admin-Schlüssel (liegt ohnehin auf Ottos Rechner; S12 im Passwortmanager).

**Form und Prüfung (K4 = 1 mit Ottos Änderungen):** `docs/betrieb.md` §9.4. Die Passphrase liegt auf Papier an einem dritten Ort, nicht beim Paket; die Wiederherstellungscodes kommen nicht ins Paket, stehen als S14 in der Liste und gehören zur halbjährlichen Prüfung. `age` installiert `setup.sh` (Schritt 2).

## 8. Tests (geplant)

| Test | Fehlerfall |
|---|---|
| `check-secrets.sh` gegen ein Wegwerf-Verzeichnis mit Zufallswerten (pytest `tmp_path`, `--owner` = Benutzer des Tests): Exit 0 | Skript meldet Fehler, wo keiner ist |
| je Fall aus §5 eine Gegenprobe (Datei fehlt, leer, zwei Zeilen, 0644, 0640 bei `pgpass`, Link, falscher Besitzer nur wo prüfbar, Passwort ≠ `pgpass`, gleicher S3-Schlüssel, Platzhalter, Pflichtvariable leer, Secret in den Einstellungen, `POSTGRES_PASSWORD` mit Wert): Exit 1 und genau die Meldung | stiller Fehler, falsche Meldung |
| **kein Wert und kein Hash in der Ausgabe:** stdout und stderr aller Läufe enthalten keinen der Werte, keinen Teil ab 6 Zeichen, keinen bcrypt-Präfix | Wert im Log |
| falsche Argumente: Exit 2, nichts geprüft | — |
| `bash -n`, shellcheck (wie `test_deploy_setup.py`), kein Host, keine Adresse | — |
| `compose.prod.yaml`: kein Dienst mit `PGPASSWORD`, jeder Dienst mit Datenbank hat `PGPASSFILE` und das Secret `pgpass`; `postgres` mit `POSTGRES_PASSWORD_FILE` ohne `POSTGRES_PASSWORD`; alle Secrets unter `EARTHX_SECRETS_DIR` | Passwort als Umgebungsvariable |
| Gleichlauf: Pflichtvariablen von `compose.prod.yaml` = Namen in `.env.prod.example` = Liste im Skript; Dateien der `secrets:` = Dateien im Skript | neues Secret ohne Prüfung |
| `.env.prod.example`: nur leere Werte | Beispielwert im Repo |
| nach K1 = 1: `api` ohne `PGPASSWORD` baut eine DSN ohne Passwort; mit `PGPASSWORD` wie bisher | Rückfall auf Pflichtfeld |

**In der Sitzung zusätzlich gelaufen [M]:**

- `docker compose -f docker-compose.yml -f compose.prod.yaml --profile '*' config` mit Platzhaltern, einmal mit `--env-file`, einmal über einen Verweis `.env`: Exit 0, keine Warnung; 18 Dienste mit `PGPASSFILE` und Secret `pgpass`, keiner mit `PGPASSWORD`; `postgres` mit `POSTGRES_PASSWORD_FILE`, ohne `POSTGRES_PASSWORD`.
- Gegenproben am Compose-Test: `PGPASSWORD` nicht entfernt → 19 rot; `POSTGRES_PASSWORD` nicht entfernt → 1 rot; `api` ohne Secret `pgpass` → 2 rot. Am Test von `api` ohne die Änderung in `main.py`: 4 rot.
- `check-secrets.sh` gibt testweise acht Zeichen eines Werts aus → der Test auf Werte in der Ausgabe wird rot.
- Schritt 12 von `setup.sh` in einem Wegwerf-Klon: legt den Verweis an, zweiter Lauf ändert nichts, `git status` bleibt leer, eine vorhandene `.env` stoppt den Lauf.
- Prüfung des Notfallpakets ohne `age`: Archiv mit Besitzer UID 1001 in `python:3.12-slim` mit `--no-same-owner` entpackt, `check-secrets.sh --owner root` → alles `ok`. `age` selbst und `apk add` ließen sich in der Sitzung nicht holen (Paketquellen gesperrt) [S].

**Kein `local-check`-Block:** Alles Prüfbare läuft in pytest und damit in der CI; auf Ottos Rechner gibt es nichts, was ein Block mit `docker compose run --rm --no-deps` hier zusätzlich zeigen würde.

**Läufe vor „fertig“:** Tests der geänderten Module (`backend/tests/test_deploy_*.py`, `backend/tests/compose/`, nach K1 `backend/tests/earthx/api/` für die Einstellungen), `test_module_boundaries.py`, `ruff check backend`, `lint-imports`. Kein Frontend.

## 9. Umfang des PR

Geschätzt waren rund 450 Zeilen Code und Tests [A]. **Gezählt** (`git diff --numstat` gegen `main`): Code rund 375 Zeilen (`check-secrets.sh` 260, `compose.prod.yaml` 52, `.env.prod.example` 32, `setup.sh` 18, `api/main.py` 12), Tests rund 530 (davon `test_deploy_check_secrets.py` 373: je Fehlerfall aus §5 eine Gegenprobe), Dokumente rund 450. Über dem Richtwert; Otto hat einen PR mit getrennten Commits freigegeben (§10a).

---

## 10. Fragen an Otto

**K1 — Postgres-Passwort für `api`: Backend-Code nötig.** Alles andere geht ohne (§2). `api` startet ohne `PGPASSWORD` nicht, weil `stac-fastapi-pgstac` es als Pflichtfeld liest.
1. Kleinste Änderung in `backend/earthx/api/main.py` (`postgres_settings()`): fehlt `PGPASSWORD`, gilt ein leeres Passwort, und asyncpg liest `PGPASSFILE` selbst. Rund 5 Zeilen plus Test; lokal und in der CI ändert sich nichts, weil `PGPASSWORD` dort gesetzt ist **(Empfehlung)**
2. Ohne Backend-Code: `compose.prod.yaml` startet `api` über `sh -c`, das die Datei in `PGPASSWORD` liest. Der Wert steht dann in der Umgebung des Prozesses (nicht in `docker inspect`), und der Startbefehl der Basis steht doppelt in der Überlagerung
3. `api` behält `PGPASSWORD` als Umgebungsvariable (widerspricht `adr/0042` §6.3 für diesen Dienst)

**K2 — Datei der nicht geheimen Einstellungen (Bucket, Domain, Images, Benutzer- und Datenbankname): wo, und wie findet Compose sie?**
1. `EARTHX_SECRETS_DIR/compose.env` (0640), in beiden Klonen ein Verweis `.env` darauf, den `setup.sh` anlegt (Schritt 12, drei Zeilen). Compose liest sie ohne Schalter für Betrieb, Deploy (M6-07) und Harvest (M6-10); `.env` ist in `.gitignore` **(Empfehlung)**
2. Dieselbe Datei, aber jeder Aufruf mit `--env-file` (Handbuch, `release.sh`, `harvest-cycle.sh`); `setup.sh` bleibt
3. Eine `.env` je Klon (zwei Kopien gleich halten)

**K3 — age-Identität der Sicherung (privater Schlüssel) auch auf dem Server?** Der Empfänger (öffentlich) liegt in jedem Fall dort.
1. Ja, `backup/age_identity` (0600) und im Notfallpaket: der monatliche Restore-Test (M6-08) läuft dann ohne Otto. Wer den Server hat, hat ohnehin die Datenbank; die Zugangsdaten von Scaleway allein entschlüsseln nichts **(Empfehlung)**
2. Nein, nur im Notfallpaket und Passwortmanager: der Restore-Test braucht dann jeden Monat Otto, der die Identität kurz bereitstellt
3. In M6-08 entscheiden (Liste und Handbuch nennen beide Wege)

**K4 — Form und Prüfung des Notfallpakets offline?**
1. Eine Datei, auf dem Server mit `age -p` (Passphrase) verschlüsselt, ohne dass ein Wert den Server unverschlüsselt verlässt; Kopien im Passwortmanager (Anhang) und auf zwei USB-Sticks an zwei Orten; die Passphrase nur im Passwortmanager und auf Papier am zweiten Ort. Prüfung nach jeder Rotation und halbjährlich: auf Ottos Rechner entschlüsseln (age für Windows oder Docker), Dateiliste gegen das Manifest, `check-secrets.sh` gegen die entpackte Kopie in einem Wegwerf-Container, danach die Kopie löschen **(Empfehlung)**
2. Ausdruck auf Papier (Werte als Text bzw. QR) im Tresor, dazu Passwortmanager
3. Nur Passwortmanager, keine Offline-Kopie (weicht von `adr/0042` §6.3 ab)

---

## 10a. Antworten Otto (01.12.2026)

- **K1 = 1 mit Bedingung:** Das leere Passwort gilt nur, wenn `PGPASSFILE` gesetzt ist; fehlen `PGPASSWORD` und `PGPASSFILE`, bricht der Start mit klarer Meldung ab. Test für beide Fälle. OK nur für diese Backend-Änderung. Umgesetzt in `postgres_settings()`: Meldung nennt beide Variablen; ein leeres `PGPASSFILE` zählt als fehlend.
- **Zusatz zu 0600:** UID je Dienst prüfen; Ergebnis §2.1 (eine Datei, alle lesen als root).
- **K2 = 1:** `.env` steht in `.gitignore` (Test mit `git check-ignore`; `setup.sh` prüft es im Klon); `check-secrets.sh` meldet bekannte Secret-Namen in `compose.env`.
- **K3 = 1:** in die Liste mit dem Vermerk: Wer den Server übernimmt, kann alte Sicherungen entschlüsseln; hingenommen, weil er die laufende Datenbank ohnehin hat; zur Neubewertung vorgemerkt für Teil 2.
- **K4 = 1 mit zwei Änderungen:** Passphrase nicht beim Paket (nicht auf den Sticks, nicht im selben Eintrag des Passwortmanagers), auf Papier an einem dritten Ort. Wiederherstellungscodes (2FA von Hetzner, Scaleway, GitHub, Registrar) nicht auf dem Server und nicht im Paket; in der Liste mit Ort (Passwortmanager plus Papier), halbjährlich geprüft.
- **PR:** einer, mit getrennten Commits.

## 11. Reihenfolge

1. Dieser Plan im Draft-PR, Fragen K1–K4. ✔
2. Nach den Antworten (✔): `compose.prod.yaml` und ggf. `api` (K1) mit Tests; `check-secrets.sh` mit Tests; `.env.prod.example`; ggf. `setup.sh` (K2); `docs/betrieb.md`; Nachtrag `adr/0042` §6.3; Log-Zeile.
3. Läufe nach §8, Bericht, Plan auf „fertig“. ✔

## 12. Quellen

**Im Repo (P):** wie unter „Grundlage“; dazu `docker-compose.yml`, `.env.example`, `backend/earthx/api/main.py` (`postgres_settings`), `backend/earthx/objectstore/config.py` (`*_FILE`), `compose/objectstore/bootstrap.py` (`SERVICE_KEYS`).

**In der Sitzung (M):** `stac_fastapi.pgstac.config.PostgresSettings` und `db._create_pool` (6.4.1), `asyncpg.connect_utils._parse_connect_dsn_and_args` (Reihenfolge Passwort → `PGPASSWORD` → `PGPASSFILE`), `pypgstac.db.PgstacDB`; Proben mit Postgres 16 der Sitzung und `postgis/postgis:16-3.7` unter Docker 29.9.3, Compose v5.7.1.

**S:** Docker-Doku zu Compose `secrets:` ohne Swarm (Bind-Mount, `mode` wird ignoriert); PostgreSQL-Doku „The Password File“ (Rechte 0600); Doku des Postgres-Images zu `*_FILE`.
