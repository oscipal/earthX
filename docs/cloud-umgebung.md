# EarthX — Was die Cloud-Umgebung bereitstellt

- **Stand:** 2026-09-18, gemessen in einer Claude-Code-Cloud-Sitzung.
- **Aufgabe:** M0 Schritt 2 laut `ENTSCHEIDUNGEN_2026-09-18.md` §6; beantwortet die
  Frage aus `projektplan.md` 2.3 ("ob in der Cloud-VM Docker bzw. ein lokales
  Postgres verfügbar ist").
- **Methode:** ausgeführt und beobachtet, nicht aus Dokumentation abgeleitet. Jede
  Zeile unten wurde in dieser Sitzung geprüft. Kein MAAP, kein BIOMASS, kein Token.
- **Gültigkeit:** eine Momentaufnahme **einer** Sitzung. Das Image und die
  Netz-Policy können sich ändern; bei Überraschungen neu messen.

---

## 1. Kurzfassung

| Frage | Antwort |
|---|---|
| Python | seit M3-03 **3.12** (Ubuntu-Paket im Image) im venv des Hooks; `python3` zeigt weiter auf 3.11.15; **kein** conda/mamba |
| Node | 22.22.2 mit npm 10.9.7; `npx`, `yarn`, `pnpm` vorhanden |
| Backend-Abhängigkeiten | installieren sich **vollständig per pip**, ohne System-GDAL |
| Docker | Daemon startbar; seit spätestens 2026-10-05 **`docker pull` möglich**, aber `docker build` scheitert am apt-Schritt (Debian-Spiegel `403`), siehe §4 |
| Postgres | 16.13 vorinstalliert, gestoppt; startet; PostGIS 3.4 nachinstallierbar |
| pgstac | 0.9.12 migriert erfolgreich in die lokale Datenbank |
| EO-Datenquellen | **keine erreichbar** |

Die wichtigste Abweichung von der Annahme in `projektplan.md` 2.3: Ein lokales
Postgres mit PostGIS **und** pgstac läuft in der Cloud-Sitzung. Die dort
genannte Rückfallebene (Integrationstests nur in GitHub Actions mit
Service-Containern) bleibt für CI richtig, ist für die Sitzung aber nicht nötig.
Umgekehrt ist Docker die Erwartung, die sich **nicht** erfüllt.

## 2. Laufzeiten und Werkzeuge

| Werkzeug | Version | Anmerkung |
|---|---|---|
| Betriebssystem | Ubuntu 24.04.4 LTS | 4 CPU, 15 GiB RAM, ~30 GiB freier Schreibplatz |
| Python | 3.12.3 (`/usr/bin/python3.12`, Ubuntu-Paket, mit `venv`) | Stand 2026-09-23 (M3-03). Das venv des Projekts wird damit angelegt, siehe §7 |
| Python, systemweit | 3.11.15 (`/usr/local/bin/python3 → /usr/bin/python3.11`) | `python3` und `python` zeigen darauf; im Image liegen außerdem 3.10 und 3.13. Nicht für das Projekt benutzen |
| conda / mamba / micromamba | — | nicht vorhanden und nicht installierbar ohne Netzausnahme |
| Node | 22.22.2, npm 10.9.7 | `npm ci` im Frontend: 56 Pakete, wenige Sekunden |
| Docker CLI | 29.3.1, Compose v5.1.1 | siehe Abschnitt 4 |
| Postgres | 16.13 (Ubuntu-Paket) | beim Sitzungsstart **gestoppt** |
| `apt-get` | funktioniert | Ubuntu-Archiv erreichbar; die PPAs `deadsnakes` und `ondrej` sind gesperrt (nur Warnungen) |

## 3. Backend-Abhängigkeiten: ja, per pip

`pip install -r backend/requirements.txt` läuft in einem frischen venv ohne
Fehler durch. Kein System-GDAL nötig — die Wheels bringen ihr eigenes mit:

| Paket | Version | Anmerkung |
|---|---|---|
| rasterio | 1.4.4 | GDAL 3.10.3 im Wheel |
| rio-tiler | 9.4.6 | deutlich neuer als die Untergrenze `>=6.4` |
| shapely | 2.1.2 | |
| pystac-client | 0.9.0 | |
| fastapi | 0.141.1 | |
| numpy | 2.4.6 | |

Geprüft wurde nicht nur der Import: eine Koordinatentransformation
EPSG:4326 → EPSG:3857 liefert das richtige Ergebnis, PROJ-Daten sind also
vollständig. Das venv belegt rund 310 MB.

**Folge für `environment.yml`:** Die conda-Datei beschreibt weiter Ottos lokale
Umgebung, ist in der Cloud aber wirkungslos. Der pip-Weg ist dort der einzige,
und CI geht denselben Weg — damit prüft CI, was die Sitzung benutzt.
*(Stand 2026-09-18. `environment.yml` ist mit dem Prototyp entfallen,
`adr/0008`; der pip-Weg ist seither überall der einzige. Die Tabelle oben ist
eine Messung unter 3.11; unter 3.12 lösen mehrere Pakete neuer auf,
`plans/m3/m3-03-python-312.md` §2.3.)*
*(Nachtrag 2026-10-02, M4-00b: CI, Image und Sitzung installieren seither aus
den Lock-Dateien `backend/requirements.lock` und `backend/requirements-dev.lock`
mit Hash-Prüfung, nicht mehr direkt aus den `.txt`-Dateien; siehe §7.)*

## 4. Docker: startbar, aber nutzlos

- Der Daemon läuft beim Sitzungsstart nicht; `/var/run/docker.sock` fehlt.
- `sudo` ist ohne Passwort möglich, und `sudo dockerd` startet sauber
  (Storage-Driver `overlayfs`, buildkit initialisiert).
- **Aber:** Jeder `docker pull` bricht ab. Die Registry-Indizes
  (`registry-1.docker.io`, `ghcr.io`) antworten, die Blob-CDNs
  (`production.cloudfront.docker.com`, `pkg-containers.githubusercontent.com`)
  antworten mit **403**. Schon `hello-world` lässt sich nicht laden.

> **Regel zur Allowlist (bestätigt am 18.09.2026):** Eine Egress-Freigabe wirkt
> erst in einer **neu gestarteten** Sitzung. Wird ein Host mitten in einer
> Sitzung eingetragen, antwortet er dort weiter mit 403 — das sagt dann nichts
> über die Freigabe aus. Prüfungen, die einen neu freigegebenen Host brauchen,
> gehören deshalb in die nächste Sitzung. Belegt an
> `sentinel.esa.int`, `sentinels.copernicus.eu` und `spacedata.copernicus.eu`
> (`adr/0003` §10.2, §11.3).

> **Nachtrag 2026-11-06 (M5-01b):** Eine über die Freigabekarte eingetragene
> Freigabe wirkte am 06.11.2026 **sofort in derselben Sitzung**: die 17 Hosts
> aus `adr/0023` §9.3 waren ohne Neustart erreichbar. Für diesen Weg gilt die
> Regel „erst in neu gestarteten Sitzungen“ nicht mehr. Quelle: Bericht M5-01b
> (PR #295).

Damit sind Testcontainer, `docker compose` und der lokale Runner als Container
in der Cloud-Sitzung nicht verfügbar. Selbst gebaute Images aus einem
`Dockerfile` scheitern am Basis-Image aus derselben Quelle. Das ist eine
Netz-Policy-Frage, keine Rechtefrage: Otto könnte die beiden Blob-Hosts der
Allowlist der Umgebung hinzufügen; ohne das bleibt Docker außen vor.

> **Nachtrag 2026-10-05 (M4-05, `adr/0016`):** Der Abschnitt oben ist
> überholt. Gemessen am 2026-10-05:
> - Nach `sudo dockerd` lädt `docker pull` Images, etwa `python:3.12-slim`
>   (Debian 13).
> - `docker build` mit `backend/Dockerfile` scheitert trotzdem am Schritt
>   `apt-get update`: `deb.debian.org` und `ftp.de.debian.org` antworten mit
>   **403** (über HTTPS ohne Antwort).
> - pip im Build erreicht PyPI, braucht dafür aber den CA-Bundle des Proxys im
>   Image.
> - Für eine Messung lässt sich das Image mit einer Kopie des `Dockerfile` im
>   Kratzverzeichnis bauen (apt-Schritt ersetzt, CA-Bundle für pip;
>   `adr/0016`, Methode). Für Tests, die das echte `Dockerfile` bauen, bleibt
>   die CI der Ort (`compose-topology`).

> **Nachtrag 2026-10-20 (M4-16b):** Mit `deb.debian.org` in der Allowlist
> läuft der `apt`-Schritt des `Dockerfile` durch [M]. Der Bau bricht jetzt beim
> `pip install` ab: `self-signed certificate in certificate chain`, weil das
> Image die CA des Session-Proxys nicht enthält. Das `Dockerfile` bleibt, wie
> es ist; für den Bau in einer Session fehlt der Zugang, nicht eine Zeile im
> Repo. Der Compose-Job der CI bleibt der Ort, der das Image baut.

## 5. Postgres, PostGIS, pgstac: ja

Vollständig geprüft, in dieser Reihenfolge:

1. `pg_ctlcluster 16 main start` → Cluster nimmt Verbindungen an.
2. `apt-get install postgresql-16-postgis-3` → PostGIS **3.4**
   (`USE_GEOS=1 USE_PROJ=1 USE_STATS=1`).
3. `pip install pypgstac[psycopg]`, dann `pypgstac migrate` gegen eine frische
   Datenbank → **pgstac 0.9.12**, fehlerfrei.

Beides kostet beim Sitzungsstart Zeit (Paketinstallation, Migration) und gehört
deshalb ins Setup-Skript, dessen Ergebnis zwischengespeichert wird.

> **Nachtrag 2026-11-27 (M5-43, `plans/m5/m5-43-postgres-pgvector.md`):** Die
> Sitzung braucht pgvector ≥ 0.8.4 (`adr/0026` §14); Ubuntu führt nur 0.6.0, und
> `apt.postgresql.org` ist gesperrt [gemessen]. Das Setup der Umgebung baut deshalb
> pgvector 0.8.7 aus dem GitHub-Tag. Otto trägt das Skript selbst ein; es gilt erst
> für neu gestartete Sitzungen. In einer Sitzung am 27.11.2026 als Ganzes
> ausgeführt: 19 s, Exit 0, danach `default_version = '0.8.7'`. Das Skript der
> Umgebung, vollständig (ersetzt das bisherige):
>
> ```bash
> #!/bin/bash
> {
>   apt-get update -qq || echo "WARN: apt-get update teilweise fehlgeschlagen"
>   DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql-16-postgis-3 \
>     || echo "ERROR: PostGIS-Installation fehlgeschlagen"
>   # M5-43: pgvector 0.8.7 aus dem GitHub-Tag (Ubuntu hat nur 0.6.0, PGDG ist gesperrt)
>   DEBIAN_FRONTEND=noninteractive apt-get install -y -qq postgresql-server-dev-16 build-essential \
>     && rm -rf /tmp/pgvector \
>     && git clone -q --depth 1 --branch v0.8.7 https://github.com/pgvector/pgvector.git /tmp/pgvector \
>     && make -C /tmp/pgvector OPTFLAGS="" \
>     && make -C /tmp/pgvector install \
>     && rm -rf /tmp/pgvector \
>     || echo "ERROR: pgvector-Installation fehlgeschlagen"
> } > /var/log/earthx-setup.log 2>&1
> exit 0
> ```
>
> Der Hook legt die Erweiterung nicht an; das tut die Migration von M5-23. Ob
> pgvector da ist, prüft der T-C-Test
> `backend/tests/integration/test_postgres_extensions.py`.

Nicht geprüft: ein S3-kompatibler Objektspeicher. MinIO wird üblicherweise als
Container ausgeliefert und ist damit aus dem Grund aus Abschnitt 4 nicht
verfügbar. Für Tests, die einen Objektspeicher brauchen, bleibt es bei der
Rückfallebene GitHub Actions — oder es wird ein reines Python-Double benutzt
(`moto`); das ist noch nicht entschieden und steht im Entscheidungslog.

## 6. Erreichbare Domains

Ausgehendes HTTPS geht über den Agent-Proxy der Umgebung. Gemessen:

| Erreichbar | Gesperrt (403 auf CONNECT) |
|---|---|
| `pypi.org`, `files.pythonhosted.org` | `planetarycomputer.microsoft.com` |
| `registry.npmjs.org` | `catalogue.dataspace.copernicus.eu` |
| `earth-search.aws.element84.com` (seit dem 18.09.2026 freigegeben, in Sitzungen vom 19.09.2026 erreichbar und gemessen) | `stac.eopf.copernicus.eu` |
| `api.github.com`, `github.com` | `tile.openstreetmap.org` |
| Ubuntu-Archiv (`apt`) | `data.maap-project.org`, `quay.io`, Container-Blob-CDNs |
| `mcr.microsoft.com` | `operations.osmfoundation.org`, `nominatim.org`, `osmfoundation.org`, `www.openstreetmap.org` (Doku-Seiten, Beleg `plans/m3/m3-07a-ortssuche-backend.md` §2) |
| `nominatim.openstreetmap.org` (seit dem 26.09.2026 freigegeben, für M3-07a gemessen, Beleg `plans/m3/m3-07a-ortssuche-backend.md` §3) | |
| `e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com` (tatsächlicher Asset-Host von `sentinel-2-c1-l2a`, Beleg `adr/0006`) | |
| `sentinel-s1-l1c.s3.eu-central-1.amazonaws.com` (Asset-Host von `sentinel-1-grd` nach der Abbildung von `s3://`, gemessen 26.10., 07.11. und 08.11.2026, Beleg `adr/0018` §3.1, `plans/ds/ds-04-s1-anbinden.md` §2) | |
| `data.geo.admin.ch` (STAC-API der FSDI und Asset-Host von `swissalti3d`, gemessen 06.11., 07.11. und 09.11.2026 mit `curl`; über `gateway` wie alle Quellen nicht erreichbar, Beleg `plans/m5/m5-08-stac-adapter-swissalti3d.md` §2, §13) | |
| `objects.eodc.eu`, **`data.eodc.eu`**, `stac.core.eopf.eodc.eu` (Beleg `adr/0007` §3.1, §12.1) | `download.user.eopf.eodc.eu`, `stac.browser.user.eopf.eodc.eu` (Beleg `adr/0007` §12.1) |

**Stand 19.09.2026: Earth Search v1 ist erreichbar.** Die Tabelle oben führte
`earth-search.aws.element84.com` bis dahin als gesperrt; das war der Stand der
Messung vom 18.09.2026, **vor** der Egress-Freigabe aus `adr/0003` §11. Seit dem
19.09.2026 ist der Host in mehreren Sitzungen gemessen — `adr/0004` §3 und
`adr/0005` §3 beruhen auf über 100 Metadaten-Anfragen dorthin. Zusammen mit dem
tatsächlichen Asset-Host ist damit der Weg des ersten Datensatzes in der
Cloud-Sitzung vollständig offen: Metadaten und Assets.

**Widerspruch beim Asset-Host von `sentinel-2-c1-l2a` — aufgelöst (2026-09-20,
`adr/0006`, PR #34):** Frühere Fassungen dieser Tabelle führten
`sentinel-cogs.s3.us-west-2.amazonaws.com` als den Asset-Host des ersten
Datensatzes. Gemessen und am Code geklärt: Die Assets von `sentinel-2-c1-l2a`
liegen auf `e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com`.
`sentinel-cogs...amazonaws.com` gehört zur **älteren** Earth-Search-Collection
`sentinel-2-l2a`, die Collection 1 ablöst (adr/0003 §3, Option B) — nicht zum
Datensatz, den `earthx` führt. Die Tabelle oben ist entsprechend korrigiert.

**EOPF-Hosts — Stand nach der Freigabe (2026-09-20, M2-03b, `adr/0007` §12.1; Historie: der Datensatz schied am 25.10.2026 aus, `adr/0017`, die Freigaben bleiben für Messungen):**
`data.eodc.eu` ist **freigegeben und gemessen erreichbar**; darauf liegen die
Zarr-v3-Produkte der Collection des EOPF-Dienstes (seit `adr/0017` vom 25.10.2026 kein Datensatz der Plattform mehr), die in `adr/0007` §12
durchgemessen sind. `objects.eodc.eu` (ältere Tutorial-Produkte, S1-SLC) und
`stac.core.eopf.eodc.eu` (die STAC-API) sind unverändert erreichbar; die Tabelle
oben führte die STAC-API bisher gar nicht.

**Gesperrt bleiben** `download.user.eopf.eodc.eu` und
`stac.browser.user.eopf.eodc.eu`, beides so gewollt: ganze gezippte Produkte
braucht die Plattform nie, und die Browser-Oberfläche ist keine Schnittstelle.
`stac.eopf.copernicus.eu` bleibt gesperrt — es ist nach `adr/0007` §3.1 nur die
zweite Adresse derselben STAC-API, die über EODC offen ist. **Achtung:** Die
Sperre von `download.user.eopf.eodc.eu` hält gezippte Produkte nicht mehr fern —
bei den aktuellen Items liegt das Asset `zipped_product` mit 1,2 GB auf dem jetzt
offenen `data.eodc.eu` (`adr/0007` §12.1). Fernhalten muss es der
Registry-Eintrag.

**Die Fassung von PR #35 ist damit überholt.** Sie führte `data.eodc.eu` als
gesperrt; das war der Stand **vor** der Freigabe aus `adr/0007` F1.

Das ändert nichts an der Testaufteilung. Seit dem 26.09.2026 ist
`nominatim.openstreetmap.org` erreichbar, nur für gedrosselte Messungen per
`curl` (M3-07a); Tests laufen weiter gegen synthetische Fixtures. Für CDSE gilt die Sperre
unverändert. Die Annahme, auf der `projektplan.md` 2.4
und `docs/adr/0002-testaufteilung.md` aufbauen — Tests laufen ohne Live-Quellen —,
bleibt bestehen: Erreichbarkeit ist die Grundlage für Spikes und Messungen, nicht
für Tests in CI oder PR-Läufen. Live-Zugriffe bleiben auf zeitgesteuerte
T-D-Smoke-Tests beschränkt (`adr/0002`), Fixtures bleiben synthetisch.

**Überholt ist dagegen der frühere Satz, die EOPF-Quelle lasse sich in einer
Cloud-Sitzung nicht ausprobieren, sondern nur lokal bei Otto.** Seit der
Freigabe geht es: `adr/0007` §12 hat Kachel, Statistik und AOI-Zuschnitt in
einer Cloud-Sitzung gegen die echte Quelle gemessen.

Eine Freigabe wirkt erst in **neu gestarteten** Sitzungen; eine mitten in der
Sitzung eingetragene Freigabe wirkt dort nicht (`adr/0003` §11.3). Eine über die
Freigabekarte eingetragene Freigabe wirkt dagegen sofort in derselben Sitzung
(Nachtrag M5-01b in §4).

## 7. Was daraus folgt

1. **Setup als SessionStart-Hook (Stand 2026-09-19):** Der ursprüngliche
   Vorschlag, `scripts/setup-cloud-session.sh` ins Umgebungsfeld der
   Cloud-Umgebung einzutragen, ist dort gescheitert: Pfadauflösung über
   `BASH_SOURCE` griff nicht, `sudo` lief als root ins Leere, und der
   Postgres-Start ging über den Cache-Snapshot der Sitzung verloren. Das
   Umgebungsfeld installiert seither nur noch PostGIS per `apt`; den Rest
   erledigt `scripts/setup-cloud-session.sh` jetzt als SessionStart-Hook
   (`.claude/settings.json`, Matcher `startup|resume`), wie in
   [Claude Code on the web](https://code.claude.com/docs/en/cloud-environments)
   beschrieben ("Install dependencies with a SessionStart hook"). Das Skript
   legt das venv an, installiert Frontend-Pakete (jeweils nur bei Bedarf,
   siehe Nachtrag 2026-09-26), startet Postgres per `service postgresql start` und
   richtet Rolle, Datenbank und PostGIS-Extension idempotent ein. Es läuft
   nur bei `CLAUDE_CODE_REMOTE=true`, verwendet `sudo` nicht, wenn die
   Sitzung schon als root läuft, und endet immer mit Exit 0 — ein
   fehlgeschlagener Schritt wird gemeldet, blockiert aber nie den
   Sitzungsstart. Am 2026-09-19 zweimal hintereinander in derselben Sitzung
   getestet: erster Lauf legt venv, Frontend-Abhängigkeiten, Postgres-Rolle
   und -Datenbank an; zweiter Lauf überspringt venv und Frontend-Pakete
   (bereits vorhanden) und meldet Rolle/Datenbank als bereits vorhanden.
   Die PostGIS-Extension schlug in dieser Sitzung fehl, weil das Paket hier
   noch nicht installiert war — erwartungsgemäß, da die apt-Installation
   erst mit der nächsten neu gestarteten Sitzung wirkt (siehe die
   Allowlist-Regel oben); für Freigaben über die Freigabekarte gilt der
   Nachtrag M5-01b in §4).
   **Nachtrag 2026-09-23 (M3-03, `plans/m3/m3-03-python-312.md`):** Der Hook
   legt das venv mit `/usr/bin/python3.12` an, über den absoluten Pfad: `python3`
   zeigt im Image auf 3.11, und ein `python3.12` im `PATH` kann ein anderer Build
   sein (`uv python install` legt einen nach `~/.local/bin`, vor `/usr/bin`). Ein
   venv mit anderer Version oder ein kaputtes venv wird ersetzt; fehlt der
   Interpreter, meldet der Hook `venv FEHLT` und weicht nicht auf 3.11 aus.
   Außerdem trägt er `.venv/bin` über `CLAUDE_ENV_FILE` in den `PATH` der
   Sitzung ein. Vorher war ein nacktes `pytest` in der Sitzung
   `/root/.local/bin/pytest`, ein Werkzeug des Images ohne die Backend-Pakete,
   das beim Sammeln abbrach; nur `.venv/bin/pytest` lief.
   **Nachtrag 2026-09-23, zweite Messung — in einer frisch gestarteten
   Sitzung bestanden:** `.venv/bin` steht vorn im `PATH`, ein nacktes `pytest`
   ist das des venv, 1087 Tests grün auf 3.12.3. In einer laufenden
   (fortgesetzten) Sitzung dagegen ist `$CLAUDE_ENV_FILE` leer — die Variable
   ist nur im Prozess des Hooks selbst gesetzt, nicht in der Shell, die
   Werkzeuge danach benutzen. Das ist kein Fehler des Hooks, sondern zeigt nur
   den Unterschied zwischen „neu gestartet“ und „fortgesetzt“, wie schon in
   §4 und §6 für Allowlist-Freigaben festgehalten (Ausnahme seit dem
   Nachtrag M5-01b in §4: Freigaben über die Freigabekarte). In der öffentlichen
   Dokumentation von Claude Code (claude-code-on-the-web, Abschnitt zu
   Umgebungsvariablen) ist `CLAUDE_ENV_FILE` nicht beschrieben; es steht nur
   in der eingebauten Skill-Datei `session-start-hook`. **Folge:** Findet eine
   Sitzung `pytest` außerhalb von `.venv` (z. B. `/root/.local/bin/pytest`
   ohne die Backend-Pakete), ist das kein neuer Fehler, sondern dieser bereits
   bekannte Fall — mit `.venv/bin/pytest` arbeiten oder eine neue Sitzung
   starten.
   **Nachtrag 2026-09-26 (M3-24):** Der Frontend-Teil prüfte bis dahin nur,
   ob `frontend/node_modules` existiert — nicht, ob es zum aktuellen
   `package-lock.json` passt. Ein `node_modules` aus einer älteren Sitzung
   überlebte damit einen geänderten Lockfile unbemerkt; `polyclip-ts` fehlte
   deshalb in zwei Sitzungen (M3-11c, M3-12). Der Hook vergleicht jetzt einen
   Hash von `frontend/package-lock.json` gegen den Stand der letzten
   erfolgreichen Installation (`frontend/node_modules/.package-lock.sha256`,
   geschrieben nach `npm ci`) und installiert nur bei Abweichung neu — wie das
   venv zu den Backend-Anforderungen. Die Vergleichslogik steht in
   `scripts/lib/frontend-deps.sh`, getrennt vom Hook, damit sie ohne Postgres
   und venv testbar ist (`backend/tests/test_frontend_deps_hook.py`).
   **Nachtrag 2026-10-02 (M4-00b, `plans/m4/m4-00b-lock-datei.md`):** Der Hook
   installiert die Backend-Pakete aus `backend/requirements-dev.lock` mit
   `--require-hashes`, wie die CI; das Image installiert aus
   `backend/requirements.lock`. Die `.txt`-Dateien sind nur noch die Eingabe
   für `scripts/lock-backend.sh` (mit `uv`, in der Sitzung unter
   `/root/.local/bin/uv` vorhanden). Erneuern: `README.md` §2, „Backend-
   Abhängigkeiten ändern oder erneuern“. Ein venv aus einer älteren Sitzung
   wird beim nächsten Start auf die Versionen der Lock-Datei gebracht; Pakete,
   die nicht mehr in der Lock-Datei stehen, bleiben darin liegen. In einer neu
   gestarteten Sitzung am 2026-10-02 belegt (PR #113): `venv ok`, und das venv
   stimmt mit der Lock-Datei überein, bis auf drei Pakete, die auf Linux per
   Marker entfallen.
2. **Testaufteilung:** `docs/adr/0002-testaufteilung.md`.
3. **Offen für Otto:**
   - Sollen `production.cloudfront.docker.com` und
     `pkg-containers.githubusercontent.com` in die Allowlist der Umgebung, damit
     Docker in Sitzungen nutzbar wird? Empfehlung: **vorerst nein** — die
     Testaufteilung kommt ohne aus, und in CI gibt es Service-Container.
     (Nachtrag 2026-10-05: `docker pull` geht inzwischen ohnehin, §4.)
   - Objektspeicher in Tests: `moto` im Prozess oder nur in CI? Empfehlung:
     **`moto`**, sobald der erste Test ihn braucht (nicht jetzt).
4. **Zeilenenden (M4-21):** `.gitattributes` erzwingt LF für alle Textdateien
   (`* text=auto eol=lf`), CRLF nur für `*.bat` und `*.cmd`. Nach dem Pull des
   Normalisierungs-Commits zeigt ein bestehender Checkout unter Umständen
   geänderte Dateien, obwohl nichts geändert wurde. Dann auf sauberem Stand
   einmal `git rm --cached -r . ; git reset --hard` (verwirft lokale
   Änderungen). Eine Sitzung mit einem Branch von vor dem Merge holt `main` und
   normalisiert ihn mit `git add --renormalize .`.
5. **Prototyp-Einträge (M5-13, `adr/0024` R10):** Cloud-Sitzungen dürfen
   Einträge unter `backend/catalog/prototype/` schreiben und ohne Netz prüfen
   (`backend/tests/catalog/test_registry_loading.py`), rufen die Quellen aber
   nicht ab; Messungen fürs Onboarding macht Otto lokal. Die Variable
   `EARTHX_PROTOTYPE_SOURCES` bleibt in Sitzungen und CI ungesetzt.
6. **Vermerk W2 (Betrieb in der Cloud, M6):** `WORKER_WORKDIR` nie zwischen Workern
   teilen. Das Dokument beschreibt sonst die Umgebung der Cloud-Sitzung; der Vermerk
   steht hier, weil `plans/m5/m5-27-abnahme.md` §15.4 ihn hier verlangt
   (`plans/m5/m5-35-skalierbarkeit.md` §7 W2, von Otto am 29.11.2026 nach M6
   zurückgestellt) und `adr/0042` §10.1 ihn als Voraussetzung eines zweiten Servers
   nennt. Der Grund: Beim Start löscht jeder Worker alle Lauf- und Pyramiden-Ordner
   unter `WORKER_WORKDIR` (`jobs/worker.py`, `_clear_workdir`). Zeigen mehrere Worker
   auf denselben Ordner, löscht ein neu gestarteter Worker die Arbeit der anderen.
   Ein Worker mit eigenem lokalen Ordner, wie heute, ist unbedenklich. Weitere Worker
   bekommen je einen eigenen lokalen Ordner, kein gemeinsames Netzlaufwerk und kein
   gemeinsames Volume. In Sitzungen und CI läuft kein zweiter Worker; der Vermerk
   betrifft nur den Betrieb.
7. **Gelernt aus den Läufen bis 05.12.2026 (Otto, 05.12.2026, F3 = 1):** Vier Regeln für Starttexte und Sitzungen, die Code oder Prüfläufe berühren.
   - **Wächtertests:** Die Tests unter `backend/tests/earthx/readers/` und `backend/tests/earthx/processing/` gehören in den Testsatz jeder Sitzung, die `processing` oder `readers` berührt (Anlass: #523, die CI war an `readers/test_cog.py::test_only_two_places_build_an_asset_path` und `processing/test_no_direct_open.py` rot).
   - **Images vom PR-Stand:** Vor einem Prüflauf, der neuen Code in Harvest-Profilen braucht, baut Otto die Images vom Stand des PR (`gh pr checkout`, `docker compose --profile harvest build`, zurück auf `main`); sonst läuft der Block mit altem Code.
   - **Platz lokal:** Der Build-Cache darf geleert werden (am 03.12.2026 von 32 auf 11 GB). **Volumes (Datenbank, Objektspeicher) nie leeren.**
   - **`shellcheck`:** Die CI nutzt 0.9.0, die Fassung der Sitzung weicht ab. Starttexte mit Shell-Skripten nennen die Fassung und vermeiden Muster wie SC2015 (zweimal erst in der CI rot: M6-07, M6-09).
