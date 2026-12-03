# M6-07 — Deployment aus `main`

**Stand:** 01.12.2026, **Fassung 4, fertig** (Antworten Otto M1–M8, §9a, und M9, §9c, vom 01.12.2026; PR 1 und PR 2 umgesetzt, §10). **Aufgabe:** M6-07 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, zwei Draft-PRs auf `claude/`-Branches:

- **PR 1 (Images):** Workflow `.github/workflows/release.yml` mit dem Job `images`, die zwei Schritte aus M6-03 H4 im Job `compose-topology` von `ci.yml` (M2 = 1), Tests der Workflow-Definition, dieser Plan, eine Zeile im Entscheidungslog.
- **PR 2 (Deploy):** auf dem Branch von PR 1, Basis des PRs ist der Branch von PR 1 (M8 = 1); nach dem Merge von PR 1 stelle ich die Basis auf `main` um, bevor Otto merged. Job `deploy` im selben Workflow, `deploy/release.sh`, das Skript für den SSH-Aufruf aus dem Runner, Ergänzung von `deploy/setup.sh` (Benutzer `earthx` für den Deploy), Tests mit Attrappen, `docs/betrieb.md` (§2, §4, §9, §10), Nachträge in `adr/0042` und im M6-Plan.

**Grundlage:** `adr/0042` §5.2 (Prüfsummen, Nachtrag M6-05), §6.1, §6.2 (F5 = 1 mit Bedingung), §6.3 (Nachtrag M6-06); M6-Plan §4.3, §5 (M6-07 mit Nachträgen M6-05, M6-06), §9.1 Punkt 3; `docs/plans/m6/m6-03-produktions-compose.md` §5a, §5b (H2 = 1, H4 = 1); `docs/plans/m6/m6-04-proxy-tls.md` §8; `docs/plans/m6/m6-05-server-einrichten.md` §3.1, §3.3, §3.6 (J1 = 1, J3 = 1), §6.1, §6.2; `docs/plans/m6/m6-06-secrets.md` §5; `compose.prod.yaml`; `docker-compose.yml`; `deploy/setup.sh`; `deploy/check-secrets.sh`; `deploy/proxy/Caddyfile`; `docs/betrieb.md` §9, §10; `.github/workflows/ci.yml` (nur gelesen).

**Erlaubnis (Auftrag Otto, 01.12.2026):** neue Workflow-Dateien unter `.github/workflows/`; in `ci.yml` nur die zwei H4-Schritte im Job `compose-topology` (M2 = 1), sonst nichts, keine neuen Pflicht-Checks.

**Unverändert:** `ci.yml` außer den zwei Schritten, `live-smoke.yml`, `onboarding-check.yml`, der Branch-Schutz, `.claude/`, `CLAUDE.md`, `docker-compose.yml`, der Quelltext des Frontends. Keine Umgebung, kein Secret und keine Variable in GitHub angelegt, kein Konto, kein Server, kein kostenpflichtiger Dienst; kein Host, keine IP, keine Domain, keine Konto-ID im Repo, im PR oder in einem Log.

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Primärquelle über GitHub, **S** Doku bzw. Vorwissen, aus der Sitzung nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Ein Workflow, zwei Jobs.** `release.yml` startet per `workflow_run`, wenn der Workflow „CI“ auf `main` nach einem `push` grün endet, nie aus Pull-Requests oder Forks, nie mit `pull_request_target`. Job `images` (PR 1) baut `postgres`, `app`, `search` und `frontend` aus genau dem geprüften Commit, schiebt sie nach GHCR und gibt vier Referenzen mit Digest aus, je mit einer Herkunftsbescheinigung. Job `deploy` (PR 2) läuft in der Umgebung `production` und nur, wenn die Repo-Variable `EARTHX_DEPLOY` den Wert `on` hat; sonst ist er übersprungen, nicht rot.
2. **SSH mit erzwungenem Befehl.** Der Deploy-Schlüssel (S10) darf auf dem Server nur `deploy/release.sh` aufrufen (`command=…,restrict` in `authorized_keys` von `earthx`, dazu `ForceCommand` im SSH-Drop-in). Host und Schlüssel sind Secrets der Umgebung, der Host-Key ist eine Variable unter einem Alias ohne Adresse.
3. **`deploy/release.sh`:** prüft jedes Argument, nimmt die gemeinsame Sperre exklusiv (J3), holt den Commit, prüft Secrets (`check-secrets.sh`), holt die Images per Digest, prüft `SHOW data_checksums`, lässt `pgstac-migrate` und `catalog-load` einmal laufen, tauscht die Langläufer mit `up -d --wait`, prüft `/health` durch den Proxy und fällt bei einem Fehler auf die vorige Fassung zurück. Vorige und aktuelle Fassung stehen in `/var/lib/earthx/release/`.
4. **Migrationen sind nicht umkehrbar.** Der Rückweg tauscht nur Images und Compose-Dateien zurück, nie das Schema. Regel (M5 = 2): Migrationen sind additiv, die vorige Fassung läuft auf dem neuen Schema; vor jedem Release mit neuer Migration (eigene oder neues pgstac) schreibt `release.sh` einen `pg_dump -Fc` lokal auf den Server und behält die letzten zwei. Scheitert der Dump, gibt es keinen Release.
5. **Tests ohne Server:** pytest mit Attrappen für `docker`, `git`, `curl` und `ssh`; darunter ein absichtlich roter Release, der zurückfällt. Die Abnahme 9.1 Punkt 3 am echten Server steht als Schritt in `docs/betrieb.md` §10.

## 1. Umfang

| Teil | PR | Inhalt |
|---|---|---|
| Images | 1 | `release.yml`, Job `images`; Tests der Definition |
| H4 (M6-03) | 1 | zwei Schritte in `compose-topology` (`ci.yml`, M2 = 1): `docker compose … config` mit Platzhaltern und Bau von `frontend/Dockerfile`, vor dem Merge |
| Deploy-Job | 2 | Job `deploy` in `release.yml`; `deploy/ship.sh` (SSH-Aufruf aus dem Runner) |
| Server | 2 | `deploy/release.sh`; `deploy/setup.sh`: `earthx` in `earthx-ssh`, `Match User earthx` mit `ForceCommand`, Verzeichnis `/var/lib/earthx/release` |
| Handbuch | 2 | `docs/betrieb.md` §2 (Wieder ausführen), §4 (Update, Rückweg), §9 (S10), §10 (Go-Live: Umgebung, Schlüssel, erster Deploy, `data_checksums`, O-M1, Abnahme 9.1 Punkt 3) |
| Nicht hier | — | Umgebung, Secrets, Variablen und Paket-Sichtbarkeit in GitHub anlegen (Otto, §10); Harvest-Lauf und seine Sperre (M6-10); Alarm bei rotem Deploy (M6-09); Upload von Sicherungen (M6-08; der lokale Dump vor Migrationen ist hier, M5 = 2) |

## 2. PR 1 — Images

### 2.1 Auslöser und Schutz

```yaml
on:
  workflow_run:
    workflows: [CI]
    types: [completed]
    branches: [main]
permissions: {}
concurrency:
  group: release
  cancel-in-progress: false
```

Der Job `images` läuft nur, wenn alles gilt:

- `github.event.workflow_run.conclusion == 'success'`;
- `github.event.workflow_run.event == 'push'` (kein PR, kein Lauf von Hand);
- `github.event.workflow_run.head_branch == 'main'`;
- `github.event.workflow_run.head_repository.full_name == github.repository` (kein Fork).

`workflow_run` läuft immer mit der Workflow-Datei von `main` [S, docs.github.com]: Ein PR kann den Workflow für sich nicht ändern, und der Workflow wirkt erst nach dem Merge von PR 1. Ausgecheckt wird genau `github.event.workflow_run.head_sha`, also der Commit, den die CI geprüft hat, nicht die Spitze von `main`.

**Parallele Läufe:** `concurrency: release` ohne Abbruch. GitHub hält je Gruppe einen laufenden und einen wartenden Lauf; ein neuer wartender ersetzt den älteren [S]. Bei mehreren Merges kurz hintereinander werden also Zwischenstände übersprungen, nie zwei Fassungen gleichzeitig gebaut oder ausgerollt, und nie eine ältere nach einer neueren (außer durch einen Re-run von Hand, §3.6).

### 2.2 Bau

Ein Job auf `ubuntu-24.04`, die vier Images (seit A4 fünf: dazu `worker`, `docs/plans/anzeige/a4-vektor.md`) nacheinander mit `docker/build-push-action` auf einem Buildx-Builder:

| Image | Kontext, Stufe | Name in GHCR | Variable auf dem Server |
|---|---|---|---|
| Postgres (H2 = 1) | `compose/postgres` | `ghcr.io/<owner>/earthx-postgres` | `EARTHX_IMAGE_POSTGRES` |
| App | `backend`, `app` | `ghcr.io/<owner>/earthx-app` | `EARTHX_IMAGE_APP` |
| Worker (A4, Nachtrag 01.12.2026) | `backend`, `worker` | `ghcr.io/<owner>/earthx-worker` | `EARTHX_IMAGE_WORKER` |
| Suche | `backend`, `search` | `ghcr.io/<owner>/earthx-search` | `EARTHX_IMAGE_SEARCH` |
| Frontend | `frontend` | `ghcr.io/<owner>/earthx-frontend` | `EARTHX_IMAGE_FRONTEND` |

- `<owner>` ist `github.repository_owner` in Kleinbuchstaben, im Workflow berechnet; kein Name steht fest im Repo.
- **Tag** je Image nur `sha-<40 Zeichen>` (zum Wiederfinden); kein `latest`. Was auf den Server geht, ist immer die Referenz **mit Digest** (`…@sha256:…`) aus der Ausgabe `digest` der Action.
- **Cache:** `type=gha` nur lesend: das Postgres-Image aus dem Scope `postgres`, die Stufe des Modells aus dem Scope des Modells, beide wie in `ci.yml`. Der Release schreibt keinen Cache, damit die 10 GB je Repo nicht die Caches der CI verdrängen [S]; die übrigen Schichten baut er neu (nach dem Merge, die Bauzeit wartet niemand ab).
- **Labels:** `org.opencontainers.image.source` (Repo-URL, verbindet das Paket mit dem Repo) und `…revision` (Commit).
- **Keine Secrets in Images oder Build-Argumenten:** keine `build-args`, keine `secrets:` der Action; `GITHUB_TOKEN` nur für `docker/login-action`. Test: kein `build-args`, kein `secrets` an den Bau-Schritten, kein `${{ secrets.… }}` außer `GITHUB_TOKEN` im Job.
- **Plattform:** nur `linux/amd64` (AX42-1).
- **Herkunft:** `provenance: false` an `build-push-action` (sonst legt BuildKit eine eigene Bescheinigung als zweites Manifest in den Index); stattdessen je Image `actions/attest` mit `subject-name`, `subject-digest` und `push-to-registry: true` (Build-Provenienz nach SLSA, signiert über Sigstore; bei einem öffentlichen Repo im öffentlichen Transparenz-Log) [S]. `attest-build-provenance` ist ab v4 nur ein Wrapper um `actions/attest` [P\*, M6-Plan §4.3]. `create-storage-record: false`: Speichereinträge gibt es nur für Repos einer Organisation, das Repo gehört einem Konto [P\*, README von `actions/attest` v4.2.2]; damit entfällt auch das Recht `artifact-metadata`.

### 2.3 Rechte, Pins, Ausgabe

- **Rechte:** Workflow `permissions: {}`; Job `images`: `contents: read`, `packages: write`, `id-token: write`, `attestations: write`. Job `deploy` (PR 2): `contents: read`.
- **Pins:** jede Action per vollem Commit-SHA mit dem Tag als Kommentar, z. B. `actions/checkout@<sha> # v6.1.0`. Fassungen: jeweils die neueste, die bei der Umsetzung mindestens 14 Tage alt ist; die SHAs aus `git ls-remote --tags` [M]. Ein Test prüft jedes `uses:` auf 40 Hex-Zeichen.
- **`actions/checkout`** mit `persist-credentials: false`.
- **Zeitgrenzen:** `timeout-minutes` je Job (Bau 60, Deploy 45).
- **Ergebnis:** vier Job-Ausgaben, seit A4 fünf (`postgres`, `app`, `worker`, `search`, `frontend`, je `ghcr.io/…@sha256:…`) für `deploy`, dazu eine Tabelle in `$GITHUB_STEP_SUMMARY` mit Commit und den vier Referenzen. Ein Schritt prüft vor der Ausgabe jede Referenz gegen `^ghcr\.io/[a-z0-9-]+/earthx-(postgres|app|search|frontend)@sha256:[0-9a-f]{64}$`.

### 2.4 H4 aus M6-03 (M2 = 1)

Zwei Schritte im Job `compose-topology` von `ci.yml` direkt nach „Build images“, damit ein Fehler in `compose.prod.yaml` oder `frontend/Dockerfile` vor dem Merge auffällt (jeder Merge wird ausgerollt); bei reinen Doku-PRs übersprungen wie die übrigen Schritte des Jobs:

1. **„Production overlay resolves (compose config)“:** `docker compose -f docker-compose.yml -f compose.prod.yaml config --quiet` mit Platzhaltern für alle Pflichtvariablen (`EARTHX_IMAGE_*` mit Null-Digest, `EARTHX_DOMAIN`, `EARTHX_ACME_CA`, `EARTHX_SECRETS_DIR`, `S3_BUCKET`) und Wegwerf-Dateien für die Secrets unter `$RUNNER_TEMP`; `POSTGRES_*` aus der Wegwerf-`.env` des Jobs.
2. **„Frontend image builds“:** `docker build --output type=cacheonly frontend` auf dem Builder des Jobs (ohne Push, ohne Image im Daemon).

Der Test `test_ci_checks_the_overlay_and_the_frontend_image_before_the_merge` hält beide fest: jede Pflichtvariable und jede Secret-Datei aus `compose.prod.yaml` hat im Schritt einen Platzhalter.

### 2.5 Tests (PR 1)

`backend/tests/test_release_workflow.py` liest `release.yml` mit PyYAML (der Schlüssel `on` kommt als `True`):

- Auslöser nur `workflow_run` auf `CI`, `completed`, `main`; kein `pull_request`, kein `pull_request_target`, kein `push`, kein `workflow_dispatch`, kein `schedule`.
- Die vier Bedingungen aus §2.1 im `if` von `images`; `checkout` mit `ref: ${{ github.event.workflow_run.head_sha }}` und `persist-credentials: false`.
- `permissions: {}` oben; je Job genau die Rechte aus §2.3, nie `write-all`, nie `contents: write`.
- `concurrency` mit festem Gruppennamen und `cancel-in-progress: false`.
- Jedes `uses:` mit 40 Hex-Zeichen; keine Action aus einem lokalen Pfad oder per Tag.
- Vier Bau-Schritte mit den Kontexten und Stufen aus §2.2, je mit `push: true`, `provenance: false`, ohne `build-args`/`secrets`; je ein `actions/attest` mit `push-to-registry: true` und dem Digest seines Bau-Schritts.
- Keine Secrets außer `GITHUB_TOKEN`, in keiner Form (`secrets.X`, `secrets['X']`, `toJSON(secrets)`); `${{ … }}` nie direkt in einem `run:` oder `script:` (Schutz vor Einschleusen über Ausdrücke), nur über `env:`.
- Kein `cache-to` (der Release schreibt keinen Cache), `create-storage-record: false` an jedem `actions/attest`; kein wiederverwendbarer Workflow (`uses:` auf Job-Ebene).
- Die Bedingung von `images` ist genau die vier Wächter mit `&&` (keine Verneinung, kein `||`).
- Der Schritt `refs` läuft im Test als Shell mit den Werten des Jobs: vier Referenzen in der Ausgabe; ohne Digest, mit verkürztem Digest, Tag statt Digest, Branch statt Commit oder fremder Registry bricht er ab.
- Gleichlauf: die Berechnung des Cache-Scopes des Modells ist in `release.yml` und `ci.yml` gleich (sonst verfehlt der Release den Cache still).
- Die zwei H4-Schritte in `ci.yml`: jede Pflichtvariable und jede Secret-Datei der Überlagerung mit Platzhalter, Bedingung wie die übrigen Schritte; je eine kaputte Kopie macht die Prüfung rot.
- Gegenprobe je Regel: eine absichtlich veränderte Kopie der Datei (z. B. `pull_request_target` dazu, ein Tag statt SHA, `contents: write`) macht genau den zugehörigen Test rot.

## 3. PR 2 — Deploy

### 3.1 Job `deploy`

```yaml
deploy:
  needs: images
  if: vars.EARTHX_DEPLOY == 'on'
  environment: production
  permissions:
    contents: read
```

- **Abgeschaltet bis zum Go-Live:** Ohne die Repo-Variable `EARTHX_DEPLOY=on` ist der Job „skipped“, der Lauf grün. Eine Repo-Variable, keine Variable der Umgebung: Variablen der Umgebung sind im `if` eines Jobs noch nicht lesbar [S].
- **Umgebung `production`** (Otto legt sie an, §10): nur Branch `main` (Deployment-Branch-Regel), keine Freigabe von Hand (F5 = 1: „ohne Freigabe von Hand“). Darin:
  - Secret `DEPLOY_SSH_KEY`: privater Schlüssel (ed25519, ohne Passphrase; S10);
  - Secret `DEPLOY_HOST`: Adresse oder Name des Servers (als Secret, damit GitHub ihn in Logs maskiert);
  - Variable `DEPLOY_KNOWN_HOST`: die Zeile des Host-Keys unter dem Alias `earthx-prod`, ohne Adresse (`earthx-prod ssh-ed25519 AAAA…`); `ssh` vergleicht über `HostKeyAlias=earthx-prod`.
- **Schritte:** Checkout desselben Commits; `deploy/ship.sh` mit den vier (seit A4 fünf) Referenzen aus `needs.images.outputs` und dem Commit, alles über `env:`, nie als `${{ }}` im Befehl.

### 3.2 `deploy/ship.sh` (Runner)

- schreibt Schlüssel und Host-Key in ein temporäres Verzeichnis (0700/0600), löscht es beim Ende (`trap`);
- `ssh -i <key> -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=<datei> -o HostKeyAlias=earthx-prod -o LogLevel=ERROR -o ConnectTimeout=20 -o ServerAliveInterval=30 earthx@"$DEPLOY_HOST" deploy <commit> <postgres> <app> <search> <frontend>`;
- prüft jedes Argument vorher mit denselben Mustern wie `release.sh` (§3.3); fehlt ein Wert, Abbruch mit Name, nie mit Wert;
- gibt den Exit-Code von `release.sh` weiter (0 ausgerollt, 1 Fehler vor dem Tausch, 2 zurückgefallen, 3 Rückweg gescheitert, 4 belegt; §3.3), damit der Job rot ist, wenn nicht ausgerollt wurde.

Die Adresse des Servers erscheint nie in der Ausgabe: `LogLevel=ERROR`, kein `-v`, eigene Meldungen ohne Host, und GitHub maskiert das Secret.

### 3.3 `deploy/release.sh` (Server)

**Aufruf:** nur über den erzwungenen Befehl; die Argumente kommen aus `SSH_ORIGINAL_COMMAND`, werden in Wörter geteilt, nie ausgewertet (`read -ra`, kein `eval`), und jedes muss sein Muster erfüllen:

| Form | Muster |
|---|---|
| `deploy <commit> <postgres> <app> <worker> <search> <frontend>` (`<worker>` seit A4, Nachtrag 02.12.2026) | Commit `^[0-9a-f]{40}$`; jedes Image `^ghcr\.io/[a-z0-9-]+/earthx-<name>@sha256:[0-9a-f]{64}$`, der Besitzer bei allen fünf gleich |
| `rollback` | auf die vorige Fassung (Otto von Hand, §4 im Handbuch) |
| `status` | aktuelle und vorige Fassung, ohne Domain |

Andere Wörter, mehr oder weniger Argumente, ein Zeichen außerhalb der druckbaren (Zeilenumbruch, Tabulator), ein Image eines anderen GHCR-Kontos als des Repos: Exit 64, nichts geändert. Von Hand ruft Otto dasselbe Skript als `sudo -u earthx /srv/earthx/betrieb/deploy/release.sh <form>`. Das Skript läuft nur als `earthx`.

**Ablauf `deploy`:**

1. **Sperren:** eigene Sperre gegen zwei Releases (`flock -n` auf `/var/lib/earthx/release/lock`); dann die gemeinsame Sperre `/run/lock/earthx.lock` **exklusiv** (J3), mit Warten bis 30 min (M4 = 1, `flock -x -w 1800`). Beide hält das Skript **für die ganze Dauer** bis zum Exit, auch beim Rückweg (Ergänzung Otto zu M4): ein Harvest-Lauf (M6-10), eine Sicherung (M6-08) und `earthx-reboot` (J3) beginnen nicht mitten in einem Deploy. Belegt nach 30 min bzw. zweiter Release: Exit 4, nichts geändert.
2. **Commit holen:** `git fetch origin main` im Klon des Betriebs; der Commit muss in `origin/main` enthalten sein (`git merge-base --is-ancestor`) und darf nicht älter sein als der laufende (§3.6), der Arbeitsbaum sauber (`git status --porcelain` leer; `.env` ist ignoriert). Dann `git checkout --detach <commit>`. Der Klon steht damit immer auf dem ausgerollten Commit, nicht auf der Spitze von `main` (Folge für das Handbuch §2: `setup.sh` ohne `git pull`, §3.7).
3. **Images setzen:** die vier (seit A4 fünf) Referenzen in die Umgebung (die Umgebung gewinnt über die Dateien, [M] mit Compose v5.7.1), dann `check-secrets.sh`; Exit ≠ 0: Klon zurück auf den vorigen Commit, Exit 1.
4. **Holen:** `docker compose pull` (alle Dienste der Überlagerung, auch der Proxy mit seinem gepinnten Caddy). Fehler: zurück wie 3, Exit 1.
5. **Postgres:** `up -d --wait postgres` (startet beim ersten Mal den Cluster mit `--data-checksums`, sonst nur bei neuem Postgres-Digest neu). Dann `SHOW data_checksums` über `exec -T postgres psql`: nicht `on` → Exit 1 mit dem Hinweis aus `adr/0042` §5.2 (Volume leeren und neu anlegen); bei jedem Release, nicht nur beim ersten, weil auch eine Wiederherstellung ohne die Variable auffallen soll.
6. **Dump vor neuer Migration (M5 = 2):** Bringt der Commit gegenüber `current.env` eine neue oder geänderte Datei unter `backend/earthx/catalog/migrations/` (ohne `down/` und `README.md`) oder eine andere Zeile `pypgstac` in `backend/requirements.txt` (`git diff` zwischen den beiden Commits), schreibt das Skript vorher `pg_dump -Fc` über `exec -T postgres` (lokaler Socket, ohne Passwort) nach `/var/lib/earthx/release/dumps/<zeit>_<commit>.dump` (0600), zuerst als `.partial`, nach Erfolg umbenannt; behalten werden die letzten zwei. Vorher prüft es den Platz: frei auf dem Dateisystem mindestens Größe der Datenbank (`pg_database_size`) plus 5 GB. Kein Platz oder Dump gescheitert: Exit 1, kein Release, die `.partial` gelöscht. Beim ersten Deploy (keine `current.env`) gibt es nichts zu sichern. Hochgeladen wird nichts (das bleibt M6-08). Platz und Dauer: §3.4a.
7. **Einmal-Läufe:** `run --rm pgstac-migrate`, dann `run --rm --no-deps catalog-load`. Fehler: Exit 1. Die laufenden Dienste sind bis hier unberührt (alte Images), nur das Schema kann schon neuer sein (§3.4).
8. **Tausch:** `up -d --wait --wait-timeout 300 --no-deps` mit der Liste der Langläufer (`postgres`, `api`, `tiler`, `worker`, `harvester`, `proxy`). `--no-deps`, damit die Einmal-Läufe aus Schritt 7 nicht ein zweites Mal laufen; ein Test hält die Liste gleich mit den Diensten, die in `compose.prod.yaml` `restart: unless-stopped` tragen.
9. **Prüfen:** `--wait` wartet auf die Health-Checks von `postgres`, `api`, `tiler`, `worker`, `harvester` [P, `docker-compose.yml`]. Dazu `/health` durch den Proxy, wie ihn Besucher erreichen: `curl --resolve <domain>:443:127.0.0.1 https://<domain>/health`, bis 120 s (Zertifikat beim ersten Start). Mit der Staging-CA (`EARTHX_ACME_CA` enthält `staging`) ohne Prüfung des Zertifikats, sonst mit. `curl -s`, eigene Meldung ohne Domain.
10. **Erfolg:** `previous.env` ← bisherige `current.env`; `current.env` ← Commit und vier (seit A4 fünf) Referenzen; je atomar (temporäre Datei, `mv`). Eine Zeile in `history.log` (Zeit, Commit, Ergebnis, Digests) und im Journal (`logger -t earthx-release`). Images, die weder in `current` noch in `previous` stehen und aus diesem Skript stammen, entfernt es mit `docker image rm` (keine Volumes, kein `prune`). Exit 0.
11. **Fehler in 8 oder 9:** zurück auf die Fassung, die vor diesem Deploy lief (`current.env`, unverändert): Klon auf deren Commit, deren Images, `up -d --wait --no-deps` mit derselben Liste, Prüfung wie 9. Gelingt das: Exit 2 („zurückgefallen“, Job rot), `current.env` bleibt die vorige Fassung, Zeile in `history.log`. Scheitert auch das: Exit 3 („Rückweg gescheitert, Handbuch §4“). Gibt es keine vorige Fassung (erster Deploy): Exit 3 ohne Rückweg, der Stack bleibt, wie er ist.

**Was nie in der Ausgabe steht:** Werte von Secrets (die gibt `check-secrets.sh` nicht aus), die Domain (Schritt 9 meldet nur „health via proxy: ok/failed“), Adressen. Die Ausgabe von Compose nennt Dienste, Container und Images; ein Test prüft, dass `release.sh` die Domain aus den Einstellungen in keiner seiner eigenen Zeilen ausgibt.

**Wo die Fassung steht:** `/var/lib/earthx/release/` (0750, `earthx`, von `setup.sh`): `current.env` und `previous.env` (je `EARTHX_RELEASE_COMMIT` und die vier, seit A4 fünf `EARTHX_IMAGE_*`; eine Datei ohne `EARTHX_IMAGE_WORKER` gilt als ungültig, Exit 3), `history.log`, `dumps/`. Handgriffe und der Harvest-Lauf (M6-10) lesen `current.env` als zweites `--env-file` nach `compose.env` (M3 = 1, [M] §5); `release.sh` schreibt nie in `compose.env`.

### 3.4 Rückweg bei Migrationen: Grenzen

Was zurückgeht und was nicht [A]:

| Teil | geht zurück | Grund |
|---|---|---|
| Images aller Dienste | ja | `current.env` (beim Deploy) bzw. `previous.env` (`rollback`), Digests liegen in GHCR |
| `compose.prod.yaml`, Caddyfile | ja | Klon auf den vorigen Commit |
| Schema von pgstac (`pypgstac migrate`) | **nein** | pgstac kennt keine Rückwärts-Migration [S] |
| eigene Migrationen (`catalog-load`) | **nicht automatisch** | der Läufer kennt nur vorwärts und hält je Datei eine Prüfsumme; ab 042 bringt jede Migration einen Rückweg `down/<nnn>_<name>.sql` mit, von Hand (`psql -1 -f`) [P, `backend/earthx/catalog/migrations/README.md`, Regeln; A1-Plan F3 = 1] |
| von `catalog-load` geladene Collections | nein | bleiben stehen; die vorige Fassung liest sie |
| Daten, die die neue Fassung schon geschrieben hat | nein | |

**Folge:** Der Rückweg ist nur dann ein Rückweg, wenn die vorige Fassung auf dem neuen Schema läuft. Für eine Spalte, Tabelle oder einen Index, der dazukommt, gilt das in der Regel [A]; für Umbenennen, Löschen, geänderte Typen oder ein neues pgstac mit geänderten Funktionen nicht. Fällt eine Migration in Schritt 7 aus, laufen die alten Dienste weiter (sie sind noch nicht getauscht); ob sie mit einem halb migrierten Schema richtig arbeiten, hängt von der Migration ab (unsere Migrationen laufen je Datei samt Buchungszeile in einer Transaktion [P, Migrations-README], eine halbe gilt nie als erledigt; für pgstac nehme ich dasselbe an [S]).

`release.sh` vermerkt dazu im Log und in der Zusammenfassung, ob der Commit gegenüber der vorigen Fassung Migrationen (`backend/earthx/catalog/migrations/`) oder ein anderes `pypgstac` (`backend/requirements*.txt`) mitbringt; ein Rückfall nach so einem Commit meldet „schema newer than the previous release“ und nennt den Dump aus Schritt 6.

**Regel (M5 = 2), Nachtrag in `adr/0042` §6.2:**

- Jede Migration ist **additiv**: die vorige Fassung läuft auf dem neuen Schema (für eigene Migrationen gilt das seit 042 schon, mit `down/`-Skript; der Nachtrag dehnt es auf neue pgstac-Fassungen aus: ein Wechsel von `pypgstac` nur, wenn die vorige Fassung von `api` auf dem neuen pgstac-Schema läuft, sonst im PR-Text gesagt und von Otto bewusst ausgerollt).
- Vor jedem Release mit neuer Migration ein lokaler `pg_dump -Fc` (Schritt 6), die letzten zwei bleiben; ohne Dump kein Release.
- Rückweg in drei Stufen: (1) Images zurück, automatisch (Schritt 11); (2) bei Bedarf das `down/`-Skript der eigenen Migration von Hand; (3) letzter Rückweg: Wiederherstellung aus dem lokalen Dump (Handbuch §4, mit den Grenzen aus M6-Plan §4.4: Extensions in gleicher Fassung, `search_path`, kein paralleles Restore der Partitionen von pgstac), sonst aus der Sicherung (M6-08).

### 3.4a Platz und Dauer des Dumps [A]

| Größe | Grundlage | Dump `-Fc` | Dauer |
|---|---|---|---|
| heute bis zum Go-Live | Katalog ohne Erstbefüllung, wenige 100 MB | < 0,5 GB | < 1 min |
| 10⁶ gelistete Einträge | 10–15 GB Daten (M6-Plan §3), Indizes nicht im Dump (HNSW allein 1,1 GB, M5-41) | ~3–6 GB: JSON und Text komprimieren gut (Faktor 3–5), die Vektoren kaum | ~3–8 min: `-Fc` komprimiert in einem Faden, ~30–60 MB/s Eingang |

- **Platz:** zwei Dumps plus einer während des Schreibens, also bis ~18 GB bei 10⁶ Einträgen, auf 2 × 512 GB im RAID 1 (rund 470 GB nutzbar). Die Prüfung in Schritt 6 verlangt die volle Datenbankgröße plus 5 GB frei, deutlich mehr als der Dump braucht.
- **Dauer:** ein Release mit Migration dauert um diese Zeit länger; die Dienste laufen währenddessen weiter (der Dump liest einen Schnappschuss). `timeout-minutes` des Jobs `deploy` (45) reicht.
- Belastbare Zahlen misst der erste Restore-Test (M6-08); bis dahin sind die Zeilen Schätzungen.

### 3.5 SSH auf dem Server (`setup.sh`, Schritt 3, 4 und 12)

- `earthx` kommt in `earthx-ssh` (M6-05 §3.1 hat das für M6-07 vorgesehen).
- Drop-in `00-earthx.conf` bekommt am Ende:

  ```text
  Match User earthx
      ForceCommand /srv/earthx/betrieb/deploy/release.sh
      PermitTTY no
      AllowTcpForwarding no
      X11Forwarding no
      PermitTunnel no
  ```

  `AuthenticationMethods publickey` und `AllowGroups` gelten global, auch für `earthx`. `setup.sh` liest die Wirkung über `sshd -T -C user=earthx,…` zurück und bricht ab, wenn `forcecommand` fehlt.

  Damit führt jeder Schlüssel von `earthx` nur `release.sh` aus, auch einer, der ohne `command=` in `authorized_keys` gelangt. In `authorized_keys` steht der Schlüssel trotzdem mit `command="/srv/earthx/betrieb/deploy/release.sh",restrict` (doppelt, falls das Drop-in einmal fehlt). Ein `from=` gibt es nicht, weil die Runner wechselnde Adressen haben (J1 = 1).
- `/var/lib/earthx/release` (0750, `earthx`).
- `authorized_keys` legt Otto an (§10); `setup.sh` schreibt keinen Schlüssel.

**Welches `release.sh` läuft:** das aus dem Klon, also die Fassung des **vorigen** Deploys; Schritt 2 checkt den neuen Commit aus, während das laufende Skript seine schon geöffnete Datei weiterliest (Git ersetzt die Datei, statt sie zu überschreiben [S]). Eine Änderung an `release.sh` wirkt damit ab dem nächsten Deploy. Das ist gewollt einfach; die Alternative (ein zweiter Lauf des neuen Skripts) wäre mehr Logik an der heikelsten Stelle [A].

### 3.6 Rückweg von Hand

- **Auf dem Server:** `sudo -u earthx /srv/earthx/betrieb/deploy/release.sh rollback` setzt `previous.env` wie Schritt 11 (gleiche Sperren, gleiche Prüfungen; tauscht `current` und `previous`).
- **Aus GitHub nur nach vorn:** `release.sh deploy` lehnt einen Commit ab, der älter ist als der laufende (Vorfahr von `current.env`, Exit 1). Sonst würde ein Re-run eines älteren CI-Laufs auf `main`, der grün wird, still eine ältere Fassung ausrollen (Befund des Reviews zu PR 1). Derselbe Commit mit neuen Images ist erlaubt. Ein Re-run nach Exit 4 („belegt“) rollt den Commit nach; zurück geht es nur mit `rollback` auf dem Server.

### 3.7 Handbuch (`docs/betrieb.md`)

- §1/Kopf: der Klon des Betriebs steht auf dem ausgerollten Commit (nicht „immer `main`“); `dc` mit `compose.env` und `current.env` (M3 = 1); §4 Rückweg mit Dump (M5 = 2).
- §2 „Wieder ausführen“: nach einem Merge unter `deploy/` hat der Deploy den Klon schon auf den Commit gesetzt; nur noch `setup.sh` (kein `git pull`).
- §4 Update: Zeile „Plattform“ mit `release.sh status` / `rollback`; Exit-Codes; was bei Exit 3 zu tun ist.
- §9.1 S10, §9.3 S10, §9.5 S10: Schlüssel, Rotation, Leck („nur `release.sh` mit Commit und Digests aus `main`“).
- §10 neue Zeilen nach Schritt 13 (§6).

### 3.8 Tests (PR 2)

`backend/tests/test_deploy_release.py`: `release.sh` in `tmp_path` mit einem Wegwerf-Klon (lokales Git-Repo als `origin`, zwei Commits auf `main`, einer daneben), einem Wegwerf-Secrets-Verzeichnis (wie `test_deploy_check_secrets.py`) und Attrappen in `PATH`:

- `docker`: schreibt jeden Aufruf in ein Protokoll; antwortet nach Szenario (z. B. `up --wait` scheitert, wenn `EARTHX_IMAGE_APP` eine bestimmte „rote“ Referenz ist; `psql` liefert `on` oder `off`; `pull` scheitert);
- `curl`: Erfolg oder Fehler nach Szenario;
- `flock`, `logger`: echt bzw. Attrappe. Pfade (`/var/lib/earthx/release`, Klon, Sperre, Secrets) per Umgebungsvariable nur für Tests überschreibbar, mit Vorgaben wie auf dem Server.

Fälle:

1. erster Deploy grün: Reihenfolge `check-secrets` → `pull` → `up postgres` → `SHOW data_checksums` → `pgstac-migrate` → `catalog-load --no-deps` → `up --wait --no-deps <Langläufer>` → Health; `current.env` geschrieben, kein `previous.env`.
2. zweiter Deploy grün: `previous.env` = erste Fassung.
3. **absichtlich roter Release** (Health scheitert beim neuen App-Image): Rückfall, zweites `up` mit den vorigen Digests, Klon auf dem vorigen Commit, `current.env` unverändert, Exit 2.
4. Rückweg scheitert auch: Exit 3. Erster Deploy rot: Exit 3 ohne Rückweg.
5. `data_checksums = off`: Exit 1, kein Einmal-Lauf, kein Tausch.
5a. **Dump (M5 = 2):** Commit mit neuer Migration bzw. neuem `pypgstac` → `pg_dump` vor `pgstac-migrate`, Datei 0600 unter `dumps/`; beim dritten Release mit Migration bleiben zwei; Commit ohne Migration → kein Dump; Dump scheitert oder zu wenig Platz → Exit 1, kein Einmal-Lauf, keine `.partial` übrig; erster Deploy → kein Dump.
6. Migration scheitert: Exit 1, kein `up` der Langläufer.
7. `check-secrets.sh` rot, `pull` rot: Exit 1, Klon zurück.
8. Sperre gehalten (geteilt von einem Halter im Test, Wartezeit im Test auf 1 s gesetzt): Exit 4, nichts geändert. Zweites `release.sh` gleichzeitig: Exit 4.
8a. **Sperre über die ganze Dauer (Ergänzung zu M4):** Die Attrappe `docker` hält an einem Schritt an (wartet auf eine Datei des Tests); in dieser Zeit scheitert `flock -n -s /run/lock/earthx.lock` (wie Harvest, Sicherung) und `flock -n -x` (wie `earthx-reboot`); geprüft am Anfang (Pull), beim Dump, beim Tausch und beim Rückweg. Nach dem Exit sind beide Sperren frei.
9. Fehlerhafte Eingaben: falsches Wort, fehlendes oder zusätzliches Argument, Tag statt Digest, fremde Registry, `;`, `$(…)`, Zeilenumbruch und Tabulator im Argument, Commit mit 39 Zeichen, gemischte Besitzer, über SSH ein Image an falscher Stelle: je Exit 64 und kein Aufruf von `docker` oder `git checkout`. Commit nicht in `main` oder älter als der laufende: Exit 1, ebenfalls ohne `docker`.
10. Ausgabe: weder Domain noch ein Secret-Wert in stdout/stderr eines Laufs.
11. `rollback` und `status`.
12. Hinweis „schema newer“ nur, wenn zwischen den Commits eine Migration dazukam.

`backend/tests/test_deploy_ship.py`: `ship.sh` mit einer Attrappe `ssh`, die ihre Argumente protokolliert: Optionen aus §3.2 vollständig, Befehl genau `deploy <commit> <4 refs>`, Schlüsseldatei 0600 und nach dem Lauf weg, Exit-Code von `ssh` durchgereicht; fehlende Variable → Abbruch ohne Wert in der Ausgabe.

`test_release_workflow.py` (aus PR 1) dazu: `deploy` mit `needs: images`, `if: vars.EARTHX_DEPLOY == 'on'`, `environment: production`, nur `contents: read`, Werte nur über `env:`.

`test_deploy_setup.py` dazu: `earthx` in `earthx-ssh`, `Match User earthx` mit `ForceCommand` auf `release.sh` am Ende des Drop-ins, Verzeichnis `release`.

Alle Tests laufen in der CI im Job „Backend — lint and tests“ (pytest), ohne Docker, ohne Server, ohne Netz.

## 4. Größe

**PR 1 gezählt** (ohne `docs/`): `release.yml` 201, `ci.yml` +24, Test 415, zusammen 640 Zeilen, davon zwei Drittel Test; über dem Richtwert, weil jede Regel des Workflows eine Gegenprobe hat (Review). Geschätzt [A]: PR 2 ~250 Zeilen `release.sh`, ~50 `ship.sh`, ~40 Workflow, ~20 `setup.sh`, ~450 Tests, ~80 Handbuch. **PR 2 gezählt** (ohne `docs/`, gegen den Branch von PR 1, nach dem Review): 1685 Zeilen, davon 537 Code und Workflow (`release.sh` 422, `ship.sh` 59, `release.yml`, `setup.sh`) und 1148 Tests. Weit über dem Richtwert; jeder Ausgang von `release.sh` (Exit 0–4, 64), jeder Dump-Fall, die Sperre in jeder Phase und jeder Befund des Reviews haben einen eigenen Fall. Teilen würde `release.sh` von seinen Tests trennen; darum ein PR, die Größe steht im PR-Text.

## 5. In der Sitzung geprüft [M]

- Compose v5.7.1 liest zwei `--env-file`, die spätere Datei gewinnt, eine Variable der Umgebung gewinnt über beide (Wegwerf-Datei, `docker compose config`).
- Tags und SHAs der Actions per `git ls-remote --tags` erreichbar (`actions/checkout`, `docker/setup-buildx-action`, `docker/login-action`, `docker/build-push-action`, `actions/attest`).
- Kein Docker-Daemon in der Sitzung; `docker compose config` braucht keinen.
- Der Schritt „Production overlay resolves“ aus `ci.yml` lief in der Sitzung mit derselben Wegwerf-`.env` wie der Job: grün. Ohne die Platzhalter meldet Compose jede fehlende Pflichtvariable und bricht ab.
- Fassungen der Actions (Datum des Tags, alle älter als 14 Tage): `actions/checkout` v7.0.1 (17.07.2026), `docker/setup-buildx-action` v4.4.1 (16.09.2026), `docker/login-action` v4.8.0 (05.11.2026), `docker/build-push-action` v7.4.0 (15.09.2026), `actions/attest` v4.2.2 (04.08.2026); Eingaben von `actions/attest` und `build-push-action` aus deren `action.yml` gelesen.

## 6. Go-Live (Schritte für `docs/betrieb.md` §10, PR 2)

**Vermerk M6-13a (03.12.2026):** zusammengeführt in `docs/go-live.md`; dort gelten Reihenfolge und Nummern (Zuordnung in deren Spalte „Quelle“, Abweichungen in deren §6).

Nach §10 Schritt 13 (Secrets fertig), in dieser Reihenfolge [A]:

| # | Schritt | Wo |
|---|---|---|
| 14 | nach dem ersten Lauf von `release.yml`: die vier Pakete `earthx-postgres`, `earthx-app`, `earthx-search`, `earthx-frontend` (seit A4 dazu `earthx-worker`) je auf „Public“ stellen (M1 = 1; nicht zurücknehmbar) | GitHub |
| 15 | Deploy-Schlüssel auf Ottos Rechner erzeugen (`ssh-keygen -t ed25519 -N ""`), öffentlichen Teil mit `command="/srv/earthx/betrieb/deploy/release.sh",restrict` in `~earthx/.ssh/authorized_keys` (0600) | Ottos Rechner, Server |
| 16 | Host-Key als Zeile `earthx-prod ssh-ed25519 …` aus `/etc/ssh/ssh_host_ed25519_key.pub` (auf dem Server gelesen, nicht per `ssh-keyscan` aus dem Netz) | Server |
| 17 | Umgebung `production`: nur `main`, ohne Freigabe; Secrets `DEPLOY_SSH_KEY`, `DEPLOY_HOST`; Variable `DEPLOY_KNOWN_HOST`; lokale Kopie des privaten Schlüssels löschen | GitHub |
| 18 | Probe des Schlüssels: `ssh` mit dem Schlüssel und dem Befehl `status` → Ausgabe „no release yet“; mit `bash` als Befehl → Exit 64 | Ottos Rechner |
| 19 | Repo-Variable `EARTHX_DEPLOY=on`, dann den letzten Lauf von `release.yml` neu starten (oder nächster Merge) | GitHub |
| 20 | Erster Deploy grün; `SHOW data_checksums` = `on` steht im Log des Laufs (Schritt 5) | GitHub |
| 21 | **O-M1** (M6-05 §6.1): `measure-tiles` mit `cop-dem-glo-30` über das Rechteck aus M6-01, Zoom 8–12, kalt und warm; Befehl im Handbuch, das Rechteck nur aus Ottos Unterlagen | Server |
| 22 | **Abnahme 9.1 Punkt 3:** ein Merge kommt ohne Handgriff an (`release.sh status` zeigt den Commit); ein absichtlich roter Release fällt zurück (M9 = 1: `release.sh deploy … --probe-red` von Hand mit der laufenden Fassung, erwartet Exit 2, §9c) | GitHub, Server |
| 23 | Rückmeldung an M6-13: Ausgabe von `status`, Exit-Codes aus 20 und 22 | — |

## 7. Reihenfolge

1. Plan, Fragen, Draft-PR 1 nur mit dem Plan (Fassung 1).
2. Nach den Antworten: PR 1 umsetzen (Workflow, Tests, H4 in `ci.yml`), Log-Zeile, Plan auf Fassung 2.
3. PR 2 auf einem zweiten Branch auf PR 1 (M8 = 1), umsetzen, Handbuch, Nachträge in `adr/0042` §6.2 und M6-Plan §5. Nach dem Merge von PR 1 Basis von PR 2 auf `main` umstellen; nur wenn nötig `main` hineinmergen (kein Rebase mit Force-Push, `CLAUDE.md`), bevor Otto merged.
4. Prüfung durch den Subagenten `reviewer` je PR; Tests, `ruff`, `lint-imports`, `test_module_boundaries.py`.

## 8. Risiken

- **`workflow_run` erst ab `main`:** Den Job `images` sieht man erst nach dem Merge von PR 1 laufen. Bis dahin prüfen nur die Tests die Definition. Abhilfe [A]: Der erste Lauf auf `main` ist ungefährlich, solange `EARTHX_DEPLOY` fehlt (nur Bau und Push).
- **Bauzeit:** `search` holt das Modell aus dem GHA-Cache; bei einem Fehlschlag des Caches aus Hugging Face (wie die CI) [P, `ci.yml`].
- **`postgis/postgis:16-3.7` ohne Digest** in `compose/postgres/Dockerfile` [P]: Zwei Bauten desselben Commits können verschiedene Basis-Images haben. Ausgerollt wird trotzdem genau ein Digest; ein Pin der Basis ist eine eigene Aufgabe (Vorschlag, nicht hier).
- **Hängender Deploy:** `timeout-minutes` beendet den Job, nicht `release.sh` auf dem Server; der läuft zu Ende und hält so lange die Sperren [A]. `ServerAliveInterval` erkennt eine tote Verbindung.

## 9. Fragen an Otto (beantwortet, §9a)

**M1 — Sichtbarkeit der Pakete in GHCR?**
1. **Öffentlich** **(Empfehlung)**: Der Server holt ohne Anmeldung, kein neues Secret auf dem Server. Die Images enthalten nur, was das öffentliche Repo ohnehin enthält, dazu Fremdsoftware mit `backend/THIRD_PARTY_NOTICES.md` und das Modell der Suche (Granite, Apache-2.0 [S]). Otto stellt jedes der vier Pakete nach dem ersten Lauf einmal auf „Public“; **das lässt sich nicht zurücknehmen** [S, docs.github.com].
2. Privat: Der Server braucht ein Token mit `read:packages`. Fein granulare Tokens können das für Pakete nicht; ein klassisches Token gilt für **alle** Pakete und Repos des Kontos [S]. Neues Secret S16 auf dem Server, Rotation, Notfallpaket.

**M2 — Wo laufen die H4-Schritte (`compose … config` mit Überlagerung, Bau von `frontend/Dockerfile`)?**
1. **Zwei Schritte im bestehenden Job `compose-topology` in `ci.yml`** (Pflicht-Check, rund 1–2 min mehr; Docker ist dort schon da): fängt Fehler vor dem Merge **(Empfehlung)**
2. Neuer Workflow `prod-config.yml` auf `pull_request`: `ci.yml` bleibt unberührt, aber kein Pflicht-Check, bis Otto ihn in den Branch-Schutz aufnimmt
3. Nur in `release.yml` nach dem Merge: ein Fehler stoppt den Bau vor dem Push, der Server bleibt auf der vorigen Fassung, `main` ist dann aber schon rot für den Deploy

**M3 — Woher liest Compose die ausgerollten Images bei Handgriffen und im Harvest-Lauf (M6-10)?**
1. **Aus `/var/lib/earthx/release/current.env`** als zweites `--env-file` neben `compose.env` (geprüft [M], §5); `dc()` im Handbuch und M6-10 nutzen beide Dateien. `compose.env` bleibt Ottos Datei, `release.sh` schreibt nie hinein **(Empfehlung)**
2. `release.sh` schreibt die vier Zeilen `EARTHX_IMAGE_*` in `compose.env` (fester Block); jeder Befehl findet sie über `.env` ohne Zusatz, aber das Skript ändert Ottos Datei mit den Einstellungen, und das Notfallpaket enthält dann veraltete Digests

**M4 — Ein Deploy trifft auf einen laufenden Harvest-Lauf oder eine Sicherung (gemeinsame Sperre, J3).**
1. **Bis 30 min auf die Sperre warten**, dann Exit 4 ohne Änderung, Job rot mit „busy“; nachholen per Re-run oder mit dem nächsten Merge. Während ein Deploy die Sperre hält, wartet ein Harvest-Lauf bzw. die Sicherung (Verhalten regeln M6-08, M6-10) **(Empfehlung)**
2. Sofort Exit 4, nicht warten
3. Auf den Server einen „ausstehenden Deploy“ schreiben, den M6-10 nach dem Lauf ausführt (enger an M6-10 gekoppelt, mehr Logik)

**M5 — Rückweg bei Migrationen (§3.4: Migrationen gehen nicht zurück).**
1. **Nur vorwärts, Regel „additiv“:** eine Migration darf die vorige Fassung nicht brechen (neue Spalten, Tabellen, Indizes ja; Umbenennen, Löschen, Typwechsel erst in einem späteren PR, wenn kein Code sie mehr braucht). Ein PR, der das nicht einhält, sagt es im Text; Otto rollt ihn bewusst aus, und der letzte Rückweg ist die Sicherung (M6-08). Regel als Nachtrag in `adr/0042` §6.2 **(Empfehlung)**
2. Wie 1, dazu ein `pg_dump` vor jedem Release mit Migration (Dauer Minuten, bei 10–15 GB eher länger [A]; Platz auf dem Server; Wiederherstellung dauert Stunden)
3. Rückwärts-Migrationen schreiben: pgstac hat keine [S], unsere Migrationen müssten umgebaut werden; hoher Aufwand

**M6 — Herkunftsbescheinigung auf dem Server prüfen?**
1. **Nein in Teil 1:** Der Digest kommt nur aus dem Workflow über den erzwungenen Befehl; Otto kann jede Bescheinigung von Hand prüfen (`gh attestation verify oci://… --repo …`, Befehl im Handbuch) **(Empfehlung)**
2. `release.sh` prüft vor dem Pull mit `gh attestation verify`: neues Paket auf dem Server, Zugriff auf die API von GitHub bei jedem Deploy

**M7 — Wie wird der „absichtlich rote Release“ der Abnahme 9.1 Punkt 3 am Server erzeugt?**
1. **Von Hand auf dem Server:** `release.sh deploy` mit dem aktuellen Commit und dem Frontend-Image an der Stelle des App-Images (startet nicht, Health scheitert), erwartet Exit 2 und die vorige Fassung laufend; kein Eingriff in `main` **(Empfehlung)**
2. Ein echter PR mit absichtlich rotem `/health`, gemergt und danach zurückgenommen (prüft den ganzen Weg, aber `main` ist zweimal geändert und ein Deploy geht rot)
3. Ein `workflow_dispatch` mit Schalter für einen roten Release (mehr Fläche im Workflow, die nur der Abnahme dient)

**M8 — Branch von PR 2?**
1. **Auf dem Branch von PR 1 aufgesetzt, Basis des PRs der Branch von PR 1:** der Diff zeigt nur PR 2; nach dem Merge von PR 1 auf `main` umstellen **(Empfehlung)**
2. Eigener Branch von `main` erst nach dem Merge von PR 1 (dann nicht in dieser Sitzung)

**Ohne Frage entschieden (bis Otto widerspricht):** Name `release.yml` und `EARTHX_DEPLOY`; Alias `earthx-prod` für den Host-Key; `ForceCommand` zusätzlich zu `command=`; `data_checksums` bei jedem Release; kein `workflow_dispatch` (Re-run statt dessen); `provenance: false` an Buildx zugunsten von `actions/attest`; nur `linux/amd64`.

## 9a. Antworten Otto (01.12.2026)

- **M1 = 1:** Pakete öffentlich; Otto stellt sie nach dem ersten Lauf um (§6 Schritt 14). Kein Token auf dem Server.
- **M2 = 1:** zwei Schritte im Job `compose-topology` von `ci.yml`; das ist die Erlaubnis für `ci.yml`, beschränkt auf diese zwei Schritte. Sonst nichts an `ci.yml`, keine neuen Pflicht-Checks (§2.4).
- **M3 = 1:** `current.env` als zweites `--env-file`; `compose.env` bleibt Ottos Datei (§3.3).
- **M4 = 1 mit Ergänzung:** bis 30 min warten, dann Exit 4; **`release.sh` hält die gemeinsame Sperre selbst für die ganze Dauer**, damit Harvest, Sicherung und der Neustart nach J3 nicht in einen Deploy laufen; Test dafür (§3.3 Schritt 1, §3.8 Fall 8a).
- **M5 = 2:** Regel „additiv“ als Nachtrag in `adr/0042`; vor jedem Release mit neuer Migration (eigene oder neue pgstac-Fassung) ein `pg_dump -Fc` lokal auf dem Server, die letzten zwei behalten, nicht hochladen (bleibt M6-08); scheitert der Dump, kein Release; Platz und Dauer in den Plan (§3.3 Schritt 6, §3.4, §3.4a).
- **M6 = 1:** keine Prüfung der Bescheinigung auf dem Server; Befehl für Otto im Handbuch.
- **M7 = 1:** roter Release von Hand auf dem Server (§6 Schritt 22). Trug so nicht; ersetzt durch M9 = 1 (§9b, §9c).
- **M8 = 1:** PR 2 auf dem Branch von PR 1. Nach dem Merge von PR 1 setze ich PR 2 auf `main` um (Basis ändern, angleichen falls nötig), bevor Otto merged; steht in beiden PR-Texten.
- Sonst wie geplant (§9, „Ohne Frage entschieden“).

## 9b. Neue Frage an Otto (nach dem Review von PR 2; beantwortet, §9c)

**M9 — Wie wird der rote Release der Abnahme 9.1 Punkt 3 am Server erzeugt?** M7 = 1 trägt nicht: Mit dem Frontend-Image (`FROM scratch`) an der Stelle des App-Images laufen auch `pgstac-migrate` und `catalog-load` mit ihm, scheitern, und `release.sh` endet mit Exit 1 vor dem Tausch. Der Rückweg nach dem Tausch wird so nie geprüft (Befund des Reviews; meine Lockerung „von Hand jedes Image an jeder Stelle“ ist deshalb wieder heraus).

1. **Schalter nur von Hand:** `release.sh deploy … --probe-red` läuft ganz normal (echte Images, echte Einmal-Läufe, echter Tausch) und wertet danach den Health-Check als rot, also echter Rückweg mit echtem `up`; über SSH abgewiesen (Exit 64). Erwartet Exit 2. Kleiner Code nur für die Abnahme, aber er prüft genau den Mechanismus **(Empfehlung)**
2. Ein echter PR, der `/health` absichtlich rot macht, gemergt und mit dem nächsten Merge zurückgenommen (prüft den ganzen Weg aus GitHub; `main` zweimal geändert, ein Deploy geht rot)
3. Von Hand ohne Einmal-Läufe (`--skip-one-shots`) und das Frontend-Image als App-Image (zwei Schalter statt einem, prüft den Rückfall bei einem Image, das nicht startet)

## 9c. Antwort Otto (01.12.2026)

- **M9 = 1:** `release.sh deploy <commit> <4 Images> --probe-red`, nur von Hand, über SSH abgewiesen (Exit 64). Es rollt die **gerade laufenden** Digests erneut aus (andere: Exit 1); die Regel „nur vorwärts“ gilt dafür nicht, nur für diesen Schalter; keine neue Migration, also kein Dump. Umgesetzt: alle Schritte wie ein Deploy, der Tausch und der Rückweg mit `--force-recreate` (sonst wären beide ohne Wirkung, weil sich an den Diensten nichts ändert), nach dem Tausch gilt der Health-Check als rot. Erwartet Exit 2, danach läuft dieselbe Fassung, `current` und `previous` unverändert, Zeile `probe-red … back-on-current` in `history.log`. Tests: `test_probe_red_rolls_the_running_release_out_again_and_back`, `test_probe_red_is_refused_over_ssh`, `…_only_with_the_running_release`, `…_only_as_the_last_word`, `…_without_a_running_release_changes_nothing`, `test_a_normal_deploy_does_not_recreate`.
- **Handbuch §10.1:** Schritt 22.2 mit dem Befehl geschlossen; Schritt 14 mit Prüfung und genauem Weg in der Oberfläche (Pakete öffentlich); Schritt 16 und 18 mit der Prüfung des `Match`-Blocks (`sshd -t`, `sshd -T` für `earthx` und den Admin, Versuche mit dem Deploy-Schlüssel, die etwas anderes als `release.sh` ausführen wollen).

## 10. Umsetzung (PR 1 und PR 2)

**PR 1** ([#488](https://github.com/oscipal/earthX/pull/488), Branch `claude/zen-mayer-k6a6h3`, gemergt am 01.12.2026): `release.yml` mit dem Job `images`, zwei Schritte in `ci.yml`, `test_release_workflow.py`, dieser Plan, Log-Zeile. Nach dem Review nachgeschärft (§2.5).

**PR 2** ([#490](https://github.com/oscipal/earthX/pull/490), Branch `claude/m6-07-deploy`; bis zum Merge von PR 1 auf dessen Branch, danach mit `main` zusammengeführt und auf `main` umgestellt, M8 = 1): `deploy/release.sh`, `deploy/ship.sh`, Job `deploy`, `setup.sh` (Benutzer `earthx` in `earthx-ssh`, `Match User earthx` mit `ForceCommand`, Verzeichnis `release`), Tests `test_deploy_release.py`, `test_deploy_ship.py`, Ergänzungen in `test_release_workflow.py` und `test_deploy_setup.py`; `docs/betrieb.md` Kopf, §1, §2, §4.1, §9, §10.1; Nachträge in `adr/0042` §6.2 und M6-Plan §5; Log-Zeile.

**Abweichungen vom Plan, beim Bauen entschieden:**

- `release.sh` geht nur vorwärts: der Commit muss den laufenden enthalten (Review PR 1; Review PR 2 ergänzte Commits gemergter Branches, die weder älter noch neuer sind).
- Images nur aus dem GHCR-Konto des Repos, abgeleitet aus der eingetragenen `origin`-URL des Klons in Kleinbuchstaben (Review PR 2, Blocker: vorher genügte ein beliebiges, einheitliches Konto).
- Über SSH gehen nur die eigenen Zeilen von `release.sh` und `check-secrets.sh`; die Ausgabe von Docker und Compose steht nur in `last.log` (das Log des Workflows ist öffentlich). Ein abgewiesener Lauf (Exit 4) lässt `last.log` des laufenden stehen.
- `rollback` prüft die Secrets mit den Images der Fassung, auf die es geht; die Prüfsummen nicht (dieselbe Datenbank).
- `new_migration` nimmt im Zweifel eine Migration an (Fehler von `git` → Dump); `previous.env` wird vor dem Tausch gelesen; Images eines roten Release werden entfernt; `history.log` nennt die Images; `ssh -n`, stdin von `/dev/null`, `LC_ALL=C`; `git` ohne Hintergrundpflege, damit kein Kindprozess die Sperren über das Ende hält; `timeout-minutes` des Jobs `deploy` 75.
- Alle Ausgabe von `release.sh` läuft über `tee -p` nach `last.log`, Hangups werden ignoriert: ein begonnener Deploy endet auch, wenn die SSH-Verbindung des Workflows abbricht (§8 „Hängender Deploy“).
- Ein Fehler nach dem Start eines **neuen** Postgres-Images, aber vor dem Tausch (Dump, Migration), startet Postgres wieder mit dem Image der laufenden Fassung.
- Der Test fand einen Fehler, bevor er ausgeliefert war: `df -P` mit `--output` ist unzulässig, die Platzprüfung vor dem Dump lief deshalb ins Leere. Jetzt `df --output=avail` und Abbruch, wenn der freie Platz keine Zahl ist.

**Nicht geprüft:** echter Server, echter Docker-Daemon, echtes GHCR und echte Umgebung (§10.1 im Handbuch); `sshd -t`/`-T` für den `Match`-Block (kein `sshd` in der Sitzung, Paketquellen nicht erreichbar; der Test läuft nur, wo `/usr/sbin/sshd` da ist); der Workflow selbst (`workflow_run` wirkt erst ab `main`).

## 11. Quellen

**Im Repo (P):** wie „Grundlage“ oben; `backend/Dockerfile`, `compose/postgres/Dockerfile`, `frontend/Dockerfile`, `backend/tests/test_deploy_check_secrets.py`, `test_deploy_setup.py`.

**In der Sitzung (M):** §5.

**Doku bzw. Vorwissen, nicht aus der Sitzung geprüft (S):** GitHub-Doku zu `workflow_run` (Workflow-Datei vom Standard-Branch, Forks), `concurrency`, Umgebungen (Branch-Regeln, Secrets, Variablen), Ausdrücken im `if` eines Jobs, Re-runs, GHCR (Sichtbarkeit, Tokens), Artefakt-Bescheinigungen (`actions/attest`, Sigstore); OpenSSH zu `command=`, `restrict`, `ForceCommand`, `HostKeyAlias`; Docker Compose zu `up --wait`, `--no-deps`, `run --rm`; pgstac (keine Rückwärts-Migration).
