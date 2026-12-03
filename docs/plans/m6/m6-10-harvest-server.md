# M6-10 — Takt und Harvest auf dem Server

**Stand:** 03.12.2026, **Fassung 4** (Antworten Otto R1–R11, §12a, und R12, §12b; PR 1 [#503](https://github.com/oscipal/earthX/pull/503) und PR 2 [#506](https://github.com/oscipal/earthX/pull/506) gebaut). **Aufgabe:** M6-10 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, zwei Draft-PRs auf `claude/`-Branches: PR 1 Lauf auf Linux, PR 2 Git-Weg und Abschluss.

**Grundlage:** M6-Plan §2, §5 (M6-10 und die Nachträge von M6-05, M6-07, M6-09), §7, §11 (O4, O13), §12 (F12–F14), §12a; `adr/0042` §5.2, §8.1–§8.3, §13a (G5 = 1); `adr/0025` §6.5 mit Nachträgen; `adr/0033` §8.5; `docs/plans/m5/m5-67-harvest-automatisch.md` §3, §10, §22–§22b (Regeln zum Mergen); `docs/plans/m6/m6-05-server-einrichten.md` §3.6 (J3); `m6-06-secrets.md` §3 (S8); `m6-07-deployment.md` §3 (M3, M4); `m6-08-sicherung.md` §3a, §4c, §11a (N4 = 1); `m6-09-ueberwachung.md` §7 (S9c); `m6-11-ausgehende-ip.md` §0 Punkt 5; `scripts/harvest-cycle.ps1`; `compose.prod.yaml`, `docker-compose.yml`; `deploy/setup.sh`, `check-secrets.sh`, `release.sh`, `backup/`, `monitoring/heartbeat.sh`, `monitoring/watch.sh`; `docs/betrieb.md`; `docs/lokale-pruefung.md`; `backend/Dockerfile`; `backend/earthx/discovery/schedule.py` (nur gelesen).

**Geplant in PR 1:** dieser Plan; `deploy/harvest-cycle.sh`; `deploy/systemd/earthx-harvest.{service,timer}`; `deploy/setup.sh` (Units installieren); Tests (`backend/tests/test_deploy_harvest.py` mit dem Gleichlauf-Test, `test_deploy_setup.py`); `docs/betrieb.md` §1, §14 (neu), §10.5 (Herzschlag, Timer, Doppelklick, F14); Vermerk „wieder offen“ in `adr/0042` §8.3 (R11); Zeilen im Entscheidungslog. **Geplant in PR 2:** Git-Weg in `deploy/harvest-cycle.sh`; genau eine neue Datei `.github/workflows/harvest-paths.yml` mit dem Prüfskript außerhalb von `.github/`; `deploy/check-secrets.sh` (S8, Einstellung der App); `.env.prod.example`; `docs/betrieb.md` §9.1, §10.5; Nachträge in `adr/0042` §8 und im M6-Plan §5, §11 (O13); Zeilen im Entscheidungslog. **Nicht angefasst:** `scripts/harvest-cycle.ps1` (R10), `backend/earthx/` (auch `discovery`), `frontend/`, `ci.yml`, `release.yml`, `.claude/`, `CLAUDE.md`, GitHub selbst (keine App, kein Ruleset, keine Einstellung). Kein Konto, keine Quelle abgerufen (`adr/0002`).

Belegstufen wie in `adr/0042`: **M** in der Sitzung gemessen, **P** im Repo gelesen, **S** Suchtreffer oder Vorwissen, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Takt:** `EARTHX_HARVESTER_SCHEDULE: "on"` steht schon im `harvester` von `compose.prod.yaml`, ein Test hält es [P]. M6-10 ändert dort nichts. **Vermerk:** Der Takt ruft ab dem ersten Deploy Quellen ab (Health-Check, `materialize`), nicht erst mit dem ersten Harvest-Lauf (M6-11 §0 Punkt 5).
2. **`deploy/harvest-cycle.sh`** macht dieselben Schritte wie `scripts/harvest-cycle.ps1` über dieselben Compose-Dienste in derselben Reihenfolge, im Klon `/srv/earthx/harvest`, mit Ausgaben unter `/var/lib/earthx/ausgaben/<Tag>_<Zeit>/`. Wo der Server anders ist, weicht das Skript bewusst ab (§3): Die Plattform startet es nicht, es baut keine Images, und jeder Schritt läuft mit `--no-deps`.
3. **Gleichlauf-Test:** liest beide Skripte und vergleicht die Folge der Compose-Dienste (bei `harvest-cycle` mit Unterbefehl). Fügt die A-Reihe einen Schritt in `harvest-cycle.ps1` ein, wird er rot. Ein zweiter Test führt das Bash-Skript mit Attrappen aus und prüft, dass es die Folge wirklich so aufruft.
4. **Zeitgeber:** `earthx-harvest.timer` täglich nachts (R5). **Sperren:** eigene Sperre `lauf.lock` gegen zwei Läufe; die gemeinsame Sperre `/run/lock/earthx.lock` geteilt (N4 = 1: parallel zur Sicherung, nie mit Deploy oder Neustart). **Herzschlag** `earthx-heartbeat harvest start|ok|fail`.
5. **Git-Weg (PR 2):** Token einer eigenen GitHub-App, nur für dieses Repo, kurzlebig; der Lauf pusht `harvest/<Tag>-<HHmm>`, öffnet den PR, wartet auf die vier Pflicht-Checks und den neuen Check und merged mit Merge-Commit, wie M5-67. Den Deploy danach macht der Workflow `Release` wie bei jedem Merge.
6. **Neuer Pflicht-Check** `harvest-paths.yml`: PRs der App ändern nur die Datenpfade aus F12; in `licenses/` nur neue Schreibweisen und neue Herausgeber nach `grant-to-all.yaml`, keine Einstufung (G5 = 1). Die Prüflogik läuft aus dem Stand von `main`, nicht aus dem PR.
7. **Für Otto, ohne Änderung an GitHub durch mich:** App anlegen, Rulesets für `main` und `harvest/*`, Check als Pflicht aufnehmen, Herzschlag-Check beim Dienst: Go-Live in `docs/betrieb.md` §10.5.
8. **F14 bleibt offen** (Otto, 30.11.2026 18:43: „Teil 1 ohne Server vorbereiten“, Entscheid vor der Bestellung). Beide Wege in §8, Empfehlung „neu ernten, Dump nur als Rückfall“; ein Go-Live-Schritt fragt die Entscheidung ab.
9. **Doppelklick bleibt unverändert** (R10): Bis zum Go-Live ist er der einzige Harvest-Weg und erzeugt weiter PRs. Die Umstellung auf den Probelauf steht als Go-Live-Schritt im Handbuch und wird dann als eigener kleiner Auftrag gebaut.
10. **Antworten R1–R11 in §12a.**

---

## 1. Umfang

| Teil | PR | Inhalt |
|---|---|---|
| Plan, Fragen | 1 | dieser Plan; Log-Zeile |
| Lauf | 1 | `deploy/harvest-cycle.sh` bis einschließlich der Commits auf dem lokalen Branch; ohne Git-Weg endet er dort (R6) |
| Zeitgeber, Sperren, Herzschlag | 1 | `deploy/systemd/earthx-harvest.{service,timer}`; `setup.sh` Schritt 8 installiert sie; mit PR 2 ist der Timer an, ohne App erntet ein Lauf nichts (R6) |
| Tests | 1, 2 | `backend/tests/test_deploy_harvest.py` (Gleichlauf, Lauf mit Attrappen, Sperren, Herzschlag, Ausgaben), `test_deploy_setup.py` (shellcheck, Units), Prüfskript des Checks |
| Git-Weg | 2 | Token der App, Push, PR, Warten auf Checks, Merge, Aufräumen früherer Läufe; alles über `api.github.com` mit `curl` und `jq` (beide installiert `setup.sh` schon) |
| Pflicht-Check | 2 | `.github/workflows/harvest-paths.yml` (einzige Datei unter `.github/`), Prüfskript `deploy/harvest-paths.py` (R9) |
| Secrets | 2 | S8 `github-app/private_key.pem` und die Einstellung `EARTHX_HARVEST_APP_CLIENT_ID` in `check-secrets.sh`, `.env.prod.example`, `docs/betrieb.md` §9.1 |
| Doppelklick | — | `scripts/harvest-cycle.ps1` bleibt in diesem Auftrag unverändert (R10); die kleinste Änderung zum Probelauf steht als Go-Live-Schritt in `docs/betrieb.md` §10.5 |
| Handbuch | 1, 2 | `docs/betrieb.md` §1 (Units), §10.5 (Go-Live Harvest), §14 (Harvest-Lauf im Betrieb) |
| Nicht hier | — | App, Rulesets, Pflicht-Checks, Checks beim Dienst anlegen (Otto); Erstbefüllung entscheiden und ausführen (Go-Live, F14 offen); Umstellung des Doppelklicks (eigener Auftrag); O4 (Otto fragt Hetzner) |

---

## 2. Ausgangslage [P]

| Stelle | Stand | Folge |
|---|---|---|
| Takt | `harvester` mit `EARTHX_HARVESTER_SCHEDULE: "on"` in `compose.prod.yaml`; `test_compose_prod.py` hält es; der Takt nimmt ein Advisory-Lock und endet sofort, wenn ein anderer Durchgang es hält (`schedule.py`) | nichts zu bauen; Vermerk im Handbuch |
| Klone | `setup.sh` legt `/srv/earthx/betrieb` und `/srv/earthx/harvest` an, je mit `.env` → `compose.env`; `compose.prod.yaml` setzt `name: earthx`, beide Klone sprechen dasselbe Projekt an | Lauf nur im Klon `harvest` |
| Images | auf dem Server nur per Digest (`build: !reset null`), aus `current.env` (`EARTHX_IMAGE_*`, `EARTHX_RELEASE_COMMIT`), geschrieben nur von `release.sh` | kein `--build`, kein `build`; Code = ausgerollter Commit |
| Lizenzen im Image | `backend/Dockerfile` kopiert `catalog/licenses`; `harvest-report` bindet sie nicht ein. `harvest-cycle.ps1` baut deshalb nach dem Schritt „Lizenzen“ die Images neu, damit der Bericht die neuen Schreibweisen und Freigaben kennt | auf dem Server geht das nicht (R2) |
| Abhängigkeiten | jeder `harvest*`-Dienst hängt an `catalog-load` (`service_completed_successfully`) | `run` ohne `--no-deps` würde `catalog-load` aus dem Harvest-Klon starten; darum `--no-deps` wie im Handbuch (`betrieb.md` §10.2) |
| Sperre | `/run/lock/earthx.lock`: Sicherung und Restore-Test geteilt mit 2 h Warten, Deploy exklusiv mit 30 min Warten, Neustart exklusiv ohne Warten | Harvest geteilt (J3, N4 = 1) |
| Herzschlag | `earthx-heartbeat harvest [ok\|fail\|start] [--body <datei>]`, S9c `monitoring/harvest_heartbeat_url`, leer = aus | Aufruf aus dem Lauf |
| Deploy nach Merge | jeder Push auf `main` → CI → `Release` (Images, Deploy über `release.sh`, das `catalog-load` laufen lässt) | der Lauf startet die Plattform nach dem Merge nicht selbst |
| Pflicht-Checks | vier Namen aus `ci.yml` (M5-67, Otto 24.11.2026) | dazu der neue Check |

---

## 3. Der Lauf auf dem Server (PR 1)

### 3.1 Schritte im Vergleich

| # | `harvest-cycle.ps1` | `deploy/harvest-cycle.sh` | Grund der Abweichung |
|---|---|---|---|
| 1 | Sperrdatei, Standby aus | eigene Sperre `flock -n` auf `/var/lib/earthx/ausgaben/lauf.lock`; gemeinsame Sperre geteilt (§4) | Linux, systemd |
| 2 | `git`, `gh`, sauberer Checkout, `main`, `pull` | `git`, `docker`, `flock`, `earthx-heartbeat` (`curl`, `jq`, `openssl` mit PR 2); Klon ist `/srv/earthx/harvest`, nie `betrieb`; sauber; `git fetch`; Branch-Basis nach R1 | kein `gh` auf dem Server; R1 |
| 3 | Docker starten, `compose up -d --build` | prüft nur, dass `postgres` des Projekts läuft und `current.env` da ist; startet nichts | die Plattform gehört dem Klon `betrieb` und `release.sh` |
| 4 | Takt `harvest-tick` | gleich, ohne `--build` (R3) | |
| 5 | frühere eigene PRs schließen | PR 2 (Git-Weg) | |
| 6 | Branch `harvest/<Tag>-<HHmm>` | gleich | |
| 7 | `build` der Harvest-Images | entfällt | Images per Digest |
| 8 | `harvest-cycle sources`, je Quelle `harvest` (75 = Pause, Erfolg) | gleich | |
| 9 | `sources --listing`, `harvest-spellings`, `harvest-grants`, Images neu bauen | gleich ohne Neubau; ab hier `licenses` aus dem Klon schreibgeschützt eingebunden (R2) | |
| 10 | `harvest-report` je Quelle, `--classify` | gleich | |
| 11 | `harvest-linkcheck`, `harvest-display`, `harvest-propose`, `harvest-registers` (je Fehler = Befund, Lauf geht weiter) | gleich | |
| 12 | `harvest-cycle decide`, `offene-prs.txt` (`gh pr list`), `summary` | gleich; `offene-prs.txt` erst mit PR 2 (API), `summary` liest sie optional | kein `gh` |
| 13 | fünf Commits | gleich, dieselben Pfade und Nachrichten | |
| 14 | Push, PR, Checks, Merge, `pull`, `compose up -d --build` | PR 1: Ende mit „Branch liegt lokal“ (R6); PR 2: Push, PR, Checks, Merge; kein `up` | Deploy über `Release` |
| 15 | Fehler: Draft-PR mit `lauf-fehler.txt` | PR 1: Branch bleibt lokal; PR 2: Draft-PR wie M5-67 | |

**Jeder Compose-Aufruf** wie `dc` im Handbuch, aber mit dem Harvest-Klon als Projektverzeichnis: `docker compose --project-directory /srv/earthx/harvest -f docker-compose.yml -f compose.prod.yaml --env-file /etc/earthx/secrets/compose.env --env-file /var/lib/earthx/release/current.env --progress quiet run --rm --no-deps …`. Der Ordner des Laufs liegt im Container unter `/lauf`, nicht unter `/run` wie lokal: Auf dem Server bindet jeder Schritt `/run/secrets/pgpass` ein, und Docker legte den Einhängepunkt sonst als root im Ordner des Laufs an (Review, 02.12.2026). Schritte, die in den Klon oder den Ordner des Laufs schreiben, laufen mit `--user <uid>:<gid>` des Dienstbenutzers wie `$AsOwner` in `harvest-cycle.ps1` unter Linux; sonst gehörten die Dateien root, und der nächste `git switch` scheiterte.

**Wer das Skript aufruft:** `earthx-harvest.service` startet `/srv/earthx/betrieb/deploy/harvest-cycle.sh`, also die Fassung des laufenden Release, und das Skript arbeitet im Klon `harvest`. Der ganze Ablauf steht in einer Funktion, die Bash vor dem ersten Schritt vollständig liest: Ein Deploy, der den Klon `betrieb` während der Wartezeit auf die Checks auscheckt (§4), ändert den laufenden Lauf nicht [A].

### 3.2 Ausgaben, Logs

- `/var/lib/earthx/ausgaben/<Tag>_<HHmm>/` (0750, `earthx`; `setup.sh` legt `ausgaben/` schon an): `protokoll.txt` mit der Ausgabe jedes Schritts, dieselben Dateien wie heute (`takt.txt`, `harvest-<quelle>.txt`, `quellen-fehler.txt`, `pr-body.md`, `ergebnis.txt` …). Nie im Repo, außer über die Commits.
- **Journal** (Standardausgabe der Unit): nur die Zeilen des Fensters, also Schritt, Quelle, Exit-Code. Die Zeile „Grund:“ aus der Ausgabe eines Containers geht dort nur bereinigt hin: Adressen (`…://…`), Hostnamen mit gängiger Endung, IPv4 und lange Hex-Folgen werden durch `<url>`, `<host>`, `<ip>` bzw. `<hex>` ersetzt [A]; nicht jeder Wortlaut einer Quelle ist damit erfasst. Volle Zeilen bleiben in `protokoll.txt`.
- **Herzschlag-Body** bei Fehler: eine feste Zeile `FEHLER in <Schritt> (Exit <n>), Lauf <Tag>_<HHmm>` ohne Zeile aus einem Container.
- Alte Ordner unter `ausgaben/`: bleiben; M6-09 zählt den Platz. Aufräumen nach 30 Tagen als Vorschlag im Handbuch, nicht automatisch.

### 3.3 Fehlerfälle

Wie M5-67 §10, angepasst: kein Docker-Start; „Plattform läuft nicht“ (kein laufender `postgres`), „kein Release“ (`current.env` fehlt), „Klon nicht sauber“, „Klon ist der Betrieb“ brechen vor jeder Änderung ab. Eine gescheiterte Quelle, Linkprüfung, Anzeige-Prüfung, Kandidaten und Register sind Befunde, kein Abbruch. Exit-Codes: 0 fertig (auch „nichts Neues“), 1 Fehler, 4 Sperre belegt (wie Sicherung und Deploy), 2 falscher Aufruf.

---

## 4. Zeitgeber und Sperren

- **`earthx-harvest.timer`:** täglich zur Zeit aus R5, `Persistent=true` wie die Sicherung. Die Unit ist `Type=oneshot`, `User=earthx`, `Nice=10`, `TimeoutStartSec` 14 h; systemd startet einen Oneshot nicht doppelt.
- **Eigene Sperre** `flock -n` auf `/var/lib/earthx/ausgaben/lauf.lock`: auch ein Lauf von Hand neben dem Timer gibt „Ein Lauf läuft schon“ und Exit 4.
- **Gemeinsame Sperre geteilt** (`flock -s -w`), so lange wie in R4; damit nie während Deploy oder Neustart, aber parallel zur Sicherung (N4 = 1, der Dump liest einen Schnappschuss). Hält ein Deploy oder Neustart sie länger als die Wartezeit, endet der Lauf mit Exit 4 und Herzschlag `fail`.
- **Folge für Deploys:** Ein Merge auf `main` während der Compose-Schritte eines Laufs wartet bis 30 min und endet sonst mit „busy“ (M6-07 M4, Alarm des Wächters). Nachts selten; der eigene Merge des Laufs kommt erst nach Freigabe der Sperre.
- **Neustart:** Läuft der Lauf über 04:00 UTC, verschiebt `earthx-reboot` den Neustart um einen Tag (J3).

---

## 5. Herzschlag und Wächter

- `earthx-heartbeat harvest start` nach dem Nehmen der Sperren, `ok` bei „FERTIG“ (auch ohne PR), `fail --body <datei>` bei jedem Fehler und bei Exit 4. Ohne URL in S9c: aus, der Lauf geht weiter.
- **Check beim Dienst** (Otto, §10.5): Periode 1 Tag, Schonfrist 10 h (längster Lauf mit 90 min Warten auf Checks [A]). Nach `start` meldet der Dienst einen Lauf, der nicht in der Schonfrist endet; ein ausbleibender Lauf meldet sich nach Periode + Schonfrist.
- **Wächter:** kein neuer Befund (R7). Ausbleiben, Fehler und Hänger meldet der Herzschlag; eine tagelang gehaltene Sperre zeigt der Wächter schon als `reboot: pending for <n> days`; den Takt prüft er an `earthx_schedule_run` (P5).

---

## 6. Gleichlauf-Test

- **Statisch:** Aus beiden Skripten (ohne Kommentare) die Folge der Compose-Dienste in der Reihenfolge des Textes, je als `'<dienst>'` in einfachen Anführungszeichen; bei `harvest-cycle` mit dem nächsten Wort (`sources`, `decide`, `summary`). Aus `harvest-cycle.ps1` fallen nur `$HarvestServices` und `'--profile', 'harvest'` (Build-Schritte) heraus. Die Folgen müssen gleich sein; jeder Dienst muss in `docker-compose.yml` im Profil `harvest` stehen.
- **Rot bei neuem Schritt:** Ein Dienst, der neu in `harvest-cycle.ps1` steht (A3 Probe, A4 Import), fehlt in der Folge des Bash-Skripts. Gegenprobe im Test selbst: ein eingefügter Schritt `'harvest-probe'` im Text macht den Vergleich ungleich.
- **Dynamisch:** Das Bash-Skript läuft mit Attrappen (`docker`, `earthx-heartbeat`; `git` und `flock` echt, wie `test_deploy_release.py`); die aufgerufene Folge, zusammengefasst über Wiederholungen je Quelle, entspricht der statischen.
- `harvest-cycle.ps1` ändert PR 1 nicht.

---

## 7. Git-Weg (PR 2)

### 7.1 Token der App

- Einstellung `EARTHX_HARVEST_APP_CLIENT_ID` in `compose.env` (kein Secret, aber eine Kennung: nie im Repo, nur auf dem Server); S8 `github-app/private_key.pem` (0600, `earthx`).
- Das Skript baut ein JWT (RS256, `openssl dgst -sha256 -sign`, 9 min gültig), holt die Installation des Repos (`GET /repos/<owner>/<repo>/installation`) und ein Installations-Token, eingeschränkt auf dieses Repo und `contents: write`, `pull_requests: write` (`POST /app/installations/<id>/access_tokens`). Installations-ID und App-ID stehen nirgends; das Token gilt 1 h und wird vor jedem Abschnitt erneuert, wenn es älter als 45 min ist.
- **Nie auf einer Befehlszeile, nie im Log:** `curl` liest Kopfzeile und URL von stdin (`-K -`, wie `heartbeat.sh`); `git push` bekommt das Token über einen Credential-Helper aus der Umgebung des Kindprozesses. Owner und Repo aus `git remote get-url origin`.

### 7.2 Ablauf nach den Commits (M5-67)

1. Frühere eigene PRs prüfen und schließen wie `Close-EarlierRuns`: nur PRs der App (`user.login` = `<slug>[bot]`, Slug aus `GET /app`), Branch `harvest/<Tag>[-…]`, Titel `Harvest run …`; Draft mit `(failed)` oder ein Pflicht-Check `failure` → Kommentar mit Grund, schließen, Branch löschen.
2. Push `harvest/<Tag>-<HHmm>`; PR mit Titel `Harvest run <Tag> <HH:mm>` und `pr-body.md`. Darunter hängt der Lauf eine Liste **jeder Änderung in `licenses/`** an (R8): je Datei die neuen Schreibweisen (Lizenz, Regel, Wortlaut gekürzt) bzw. die neuen Herausgeber mit ihren Lizenzen, damit Otto sie sieht.
3. Warten bis 90 min, alle 30 s: Check-Runs des Head-Commits (`GET …/commits/<sha>/check-runs`); nur `success` zählt; die vier Namen aus `ci.yml` und der neue; ein roter sofort.
4. Merge mit Merge-Commit (`PUT …/pulls/<n>/merge`, `merge_method: merge`, `sha` = geprüfter Head), dann Branch löschen. Kein `--admin`, kein Squash, kein Rebase, kein Force.
5. Nach einem Fehler vor Schritt 2: Laufdateien committen, pushen, Draft-PR `… (failed)`; nichts gemergt.
6. **O13** (ob PRs eines App-Tokens die CI auslösen): laut Doku ja [S]; der erste Lauf nach Go-Live zeigt es. Wenn nicht: Lauf endet nach 90 min mit „Checks nicht grün (pending)“, nichts gemergt.

### 7.3 Pflicht-Check `harvest-paths.yml` (R8, R9)

- Auslöser `pull_request` (nie `pull_request_target`), `permissions: contents: read`, keine Secrets, kein `vars` außer dem Login der App (R9).
- Ein Job **„Harvest data paths“** läuft bei jedem PR, damit der Pflicht-Check nie fehlt; streng für PRs der App und für Branches `harvest/*`, sonst sofort grün.
- Checkout von **Base** (`main`) für die Prüflogik, der Head nur als Daten (`git diff --raw base…head`). Die App kann den Workflow selbst nicht ändern: Dateien unter `.github/workflows/` verlangen das Recht `workflows`, das die App nicht hat [S]; das Prüfskript läuft aus `main`.
- Regeln: jeder geänderte Pfad unter `backend/catalog/approvals/`, `candidates/`, `source_candidates/`, `licenses/` oder `docs/harvest/`; keine Symlinks, keine Ausführbarkeit; Branch der App nur `harvest/*`; in `licenses/` nach R8.

### 7.4 Go-Live für Otto (`docs/betrieb.md` §10.5, nur beschrieben)

Mit PR 2 schaltet `setup.sh` den Timer ein (R6 = 1). Solange der Schlüssel der App (S8) leer ist, überspringt systemd den Start (`ConditionFileNotEmpty`, Otto 03.12.2026): kein Lauf, keine gescheiterte Unit, kein Befund; darum kommt die App erst nach F14. Reihenfolge in `docs/betrieb.md` §10.5:

1. **H1** Vorher: O4, `SHOW data_checksums` = `on`, PR 2 in `main`.
2. **H2** Entscheidung F14 abfragen (§8; vor der Bestellung); **H3** Erstbefüllung danach (bei „neu ernten“ sind es die Läufe ab H8).
3. **H4 Ruleset `main`:** PR Pflicht, kein Pflicht-Review (sonst kein Merge der App, M5-67 §11), Pflicht-Checks die vier plus „Harvest data paths“, kein Force-Push, kein Löschen, keine Ausnahme für die App.
4. **H5** GitHub-App anlegen (nur dieses Repo; `contents` und `pull_requests` Lesen und Schreiben, `metadata` Lesen, kein `workflows`, kein `checks` (R12 = 2), kein Webhook); Client-ID in `compose.env`, Schlüssel nach S8; `check-secrets.sh`; Notfallpaket neu.
5. **H6** Repo-Variable `HARVEST_APP_LOGIN` (R9). **H7** Check `harvest` beim Herzschlag-Dienst (§5), URL nach S9c.
6. **H8** Ein Lauf von Hand; bestätigt O13 und R12 (§12b).
7. **H9** Doppelklick umstellen (R10, eigener kleiner Auftrag, erst jetzt). **H10** Ruleset `harvest/*`: Anlegen, Ändern, Löschen nur für die App (Bypass-Liste) und Otto.

---

## 8. Erstbefüllung (F14)

**Stand: offen.** `adr/0042` §8.3 hielt „F14 = 1: neu ernten“ fest. Otto hat F14 am 30.11.2026 18:43 mit dem Entscheid „Teil 1 ohne Server vorbereiten“ wieder geöffnet; entschieden wird vor der Bestellung (R11). `adr/0042` §8.3 trägt den Vermerk; ein Go-Live-Schritt (`docs/betrieb.md` §10.5) fragt die Entscheidung ab.

| | **A — neu ernten auf dem Server** | **B — Dump der lokalen Datenbank** |
|---|---|---|
| Weg | Timer an; die Läufe ernten vom leeren Cluster aus. `catalog-load` legt die vollen Einträge beim Deploy an | Bei Otto `pg_dump -Fc` (mit `--globals-only` für Rollen) aus dem lokalen `postgres`, mit `age` an den Empfänger S7 verschlüsselt, per `scp` auf den Server; dort nur `postgres` laufen lassen und über `pg-steps.sh restore` einspielen: SQL mit `search_path` `pgstac, public` (`m6-08-sicherung.md` §3a), Prüfung von `/dev/shm` vor dem Bau der HNSW-Indizes (§4c), wie Stufe 3 des Rückwegs (`betrieb.md` §4.1, §12.4); dann Deploy (`pgstac-migrate`, `catalog-load`) und `SHOW data_checksums` |
| Dauer bis zum Stand von heute | Ernte des Bestands über einen bis mehrere Läufe (Pausen mit Exit 75 setzen fort); Linkprüfung 4–10 h für den Bestand bei 180 min je Lauf, also 2–4 Nächte (M5-67 §4b); Anzeige-Prüfung mit 60 min je Lauf über viele Nächte. Grob **1–2 Wochen**, bis alles geprüft ist [A] | Arbeit für Otto ~1 h; Einspielen ~9 min für 4,2 GB (lokal gemessen, M6-08 §4d) plus Transfer von ~1,2 GB [A]. **Am selben Tag** |
| Sichtbar am ersten Tag | nur volle Einträge; gelistete erst nach bestandener Linkprüfung (`adr/0033` §8.5) | alles, was bei Otto sichtbar ist |
| Prüfsummen | Cluster von Anfang an mit Prüfsummen | Ziel-Cluster entsteht ebenfalls mit Prüfsummen, ein Dump trägt die Einstellung nicht (`adr/0042` §5.2) |
| Mitgetragener Zustand | keiner | alles aus Ottos Datenbank: Zustände der Linkprüfung, Takt, Proben, Testdaten, Einträge mit `EARTHX_PROFILE=local` (Prototyp-Quellen, möglicherweise BIOMASS, `ENTSCHEIDUNGEN` §1: „BIOMASS kommt dort nicht vor“), lokale Jobs. Vor dem Dump wäre zu prüfen und zu bereinigen, was davon nicht auf den Server darf [A] |
| Abrufe vom Server | viele, über alle Hosts, in den ersten Nächten gebündelt (O4) | wenige, nur der laufende Takt |
| Risiko | lange Wartezeit, O4 offen | lokaler Zustand im Betrieb; Fassung der Migrationen muss passen (lokal = `main` zum Dump-Zeitpunkt) |
| Rückfall | jederzeit B | jederzeit A (Volume leeren) |

**Empfehlung: A, neu ernten; B nur als Rückfall** (Otto, R11 = Option 3 als Empfehlung): kein lokaler Zustand, keine Prototyp-Daten im Betrieb, Prüfsummen von Anfang an, und der Server erreicht denselben Stand ohne Ottos Rechner. Die Wartezeit fällt vor dem öffentlichen Start (Zugangssperre bis M6-12, F6). Rückfall B, wenn die Erstbefüllung über zwei Wochen dauert, und nur nach einer Prüfung, dass Ottos Datenbank keine Einträge der lokalen Profile enthält.

Der Weg zum Einspielen steht in `m6-08-sicherung.md` §3a, §4c und `docs/betrieb.md` §12.4 (Otto, 02.12.2026).

---

## 9. Tests und Prüfläufe

- `backend/tests/test_deploy_harvest.py`: Gleichlauf statisch und dynamisch (§6); Lauf mit Attrappen in `tmp_path` (Ursprung als nacktes Repo, Harvest-Klon, `current.env`, `compose.env`): Folge der Dienste, `--no-deps`, Überlagerung und beide `--env-file`, Projektverzeichnis = Harvest-Klon, `--user` bei schreibenden Schritten, Mount von `licenses` nach dem Schritt „Lizenzen“; Basis des Branches nach R1; eigene Sperre (zweiter Lauf Exit 4); gemeinsame Sperre exklusiv gehalten (Exit 4 nach kurzer Wartezeit, Herzschlag `fail`); Herzschlag `start`/`ok`; eine Quelle mit Exit 1 bzw. 75; „nichts Neues“ ohne Branch; Abbruch bei fehlendem `current.env`, laufendem `postgres` nicht da, schmutzigem Klon, Klon `betrieb`; Journal ohne Adresse aus einer Container-Zeile; Ausgaben nur im Ordner des Laufs; PR 1 pusht nie.
- PR 2 dazu: JWT mit einem Wegwerf-Schlüssel des Tests geprüft; API über eine Attrappe für `curl` (Folge der Aufrufe, Token nie auf der Befehlszeile oder in der Ausgabe); Merge nur nach grün, mit `merge`; Schließen früherer PRs; Liste der Änderungen in `licenses/` im PR-Text; Prüfskript des Checks mit erlaubten und verbotenen Änderungen (fremder Pfad, Symlink, `terms.yaml`, neue Schreibweise auf unbekannte Lizenz, Grant mit Lizenz außerhalb von `grant-to-all.yaml`, geänderte alte Zeile); Workflow ohne `pull_request_target`, ohne `secrets.`, Checkout von Base.
- Lokal in der Sitzung: die Tests der geänderten Module, `test_module_boundaries.py`, `ruff check backend`, `lint-imports`, `shellcheck` 0.9.0 wie in der CI, nie zwei Läufe gleichzeitig.
- **Kein `local-check`-Block** vorgesehen: Der Lauf ruft echte Quellen ab (`adr/0002`) und ist auf dem Server zu prüfen (Go-Live §10.5 Schritt 6). Braucht R10 einen Blick auf Ottos Rechner, kommt ein Block mit `docker compose run --rm --no-deps` nach.

---

## 10. Überschneidungen

- **A-Reihe:** `harvest-cycle.ps1` bleibt unverändert (R10); der Gleichlauf-Test zeigt jeden neuen Schritt. `discovery` unberührt.
- **`setup.sh`:** nur Zeilen in Schritt 8 (neben den Units der Sicherung). **`check-secrets.sh`:** ein Eintrag S8 und eine Einstellung (PR 2). **`docs/betrieb.md`:** neue Abschnitte §10.5 und §14, Zeilen in §1 und §9.1.
- **`.github/`:** genau `harvest-paths.yml` neu (Erlaubnis im Auftrag); `ci.yml`, `release.yml` unverändert.

---

## 11. Reihenfolge

1. Dieser Plan im Draft-PR 1, Fragen R1–R11.
2. Nach den Antworten: PR 1 bauen, Tests nach §9, Push.
3. PR 2 auf einem zweiten `claude/`-Branch: Git-Weg, Check, Secrets, Handbuch, Nachträge.
4. Bericht mit den gelaufenen Prüfungen.

---

## 12. Fragen an Otto

**R1 — Von welchem Commit geht der Lauf aus?** Der Code kommt aus den Images des Release, die Regeldateien aus dem Klon.
1. Vom ausgerollten Commit (`EARTHX_RELEASE_COMMIT` aus `current.env`); Code und Dateien passen immer zusammen, auch wenn ein Deploy hängt. Der PR geht trotzdem gegen `main` **(Empfehlung)**
2. Von `origin/main`; ist `main` weiter als der ausgerollte Commit, bricht der Lauf ab
3. Von `origin/main` ohne Prüfung (wie heute lokal)

**R2 — Neue Lizenzen für den Bericht?** Lokal baut der Lauf die Images nach „Lizenzen“ neu; auf dem Server gibt es keinen Build.
1. Ab dem Schritt „Lizenzen“ bekommen die folgenden Schritte `backend/catalog/licenses` aus dem Klon schreibgeschützt eingebunden (`-v …:/app/catalog/licenses:ro`), im Skript, ohne Änderung an Compose **(Empfehlung)**
2. Den Mount fest in `docker-compose.yml` für die Harvest-Dienste (dann entfiele auch lokal der Neubau; ändert die Topologie)
3. Kein Ersatz: neue Herausgeber warten bis zum Lauf nach dem nächsten Deploy

**R3 — Takt-Schritt `harvest-tick` auf dem Server?** Der `harvester` taktet dort schon stündlich.
1. Bleibt (Gleichlauf; ein gehaltenes Lock oder nichts Fälliges macht den Schritt leer) **(Empfehlung)**
2. Entfällt auf dem Server; der Gleichlauf-Test kennt diese eine Ausnahme

**R4 — Wie lange hält und wartet der Lauf die gemeinsame Sperre?**
1. Geteilt, Warten bis 2 h wie die Sicherung; gehalten bis nach dem Push, **vor** dem Warten auf die Checks freigegeben, damit ein Deploy in diesen bis 90 min nicht scheitert **(Empfehlung)**
2. Wie 1, aber gehalten bis zum Ende des Laufs (Wortlaut J3)
3. Kein Warten: belegt → Exit 4 sofort

**R5 — Uhrzeit des Laufs (UTC)?** Sicherung 01:15, Neustart 04:00, Restore-Test 1. Sonntag 05:15.
1. Täglich **20:15 UTC**: endet meist vor 04:00; der Merge und Deploy fallen in die Nacht **(Empfehlung)**
2. Täglich 23:15 UTC
3. Andere Zeit (bitte nennen)

**R6 — Zuschnitt PR 1 / PR 2?**
1. PR 1 installiert Units, der Timer bleibt aus; der Lauf endet nach den Commits, der Branch bleibt lokal, der Klon geht zurück auf die Basis. PR 2 bringt den Git-Weg und schaltet den Timer in `setup.sh` ein **(Empfehlung)**
2. Timer schon in PR 1 an, mit Bedingung „Schlüssel der App vorhanden“

**R7 — Braucht der Wächter einen Befund zum Harvest?**
1. Nein: Herzschlag `start`/`ok`/`fail` mit Schonfrist 10 h deckt Ausbleiben, Fehler und Hänger; Sperre und Takt prüft der Wächter schon **(Empfehlung)**
2. Ja, zusätzlich „harvest: letzter Lauf rot“ aus einer Statusdatei

**R8 — Was darf ein PR der App in `licenses/` ändern (G5 = 1)?**
1. Nur neue Zeilen in `spellings.yaml` (Lizenz steht in `terms.yaml`, Regel S1–S3, keine alte Zeile geändert oder gelöscht) und neue Herausgeber in `grants/<quelle>.yaml` mit Lizenzen nur aus `grant-to-all.yaml`, Quelle vorhanden; alles andere in `licenses/` rot (`terms.yaml`, `grant-to-all.yaml`, `not_a_licence.yaml`, geänderte alte Zeilen, neue Dateien) **(Empfehlung)**
2. Nur `terms.yaml`, `grant-to-all.yaml` und `not_a_licence.yaml` gesperrt, sonst nur Pfade

**R9 — Wie erkennt der Check PRs der App, und wo liegt die Prüflogik?**
1. Streng für jeden PR von `harvest/*` und für jeden PR, dessen Autor der Login in der Repo-Variable `HARVEST_APP_LOGIN` ist (App auf anderem Branch = rot); Logik in `deploy/harvest-paths.py`, ausgeführt aus dem Stand von `main` **(Empfehlung)**
2. Nur Branches `harvest/*`, ohne Variable
3. Logik ganz im Workflow (ohne Tests in `backend/tests`)

**R10 — Doppelklick als Probelauf (F13): wie und wann?**
1. In PR 2 die kleinste Änderung am Git-Schritt: immer Probelauf, kein Push, kein PR, kein Schließen früherer PRs, `gh` nicht mehr nötig; der Branch bleibt lokal, zurück auf `main`. Kollidiert ein A-PR, löse ich den Konflikt im PR 2 **(Empfehlung)**
2. Wie 1, mit Schalter `-Publish` für den alten Weg als Notfall (braucht dann eine Ausnahme im Ruleset `harvest/*` für Otto)
3. Erst nach dem Merge von A3/A4 in einem eigenen kleinen PR

**R11 — F14 Erstbefüllung (§8)?** `adr/0042` §8.3 führt F14 = 1 als entschieden; der Auftrag nennt F14 offen.
1. **A, neu ernten** bleibt (wie `adr/0042` §8.3) **(Empfehlung)**
2. B, Dump von Ottos Datenbank nach Prüfung auf Einträge der lokalen Profile; `adr/0042` §8.3 bekommt einen Nachtrag
3. A, und B nur als Rückfall, falls die Erstbefüllung über zwei Wochen dauert

---

## 12a. Antworten Otto (02.12.2026)

- **R1–R7 = 1, R9 = 1.**
- **R8 = 1 mit Zusatz:** Jede Änderung in `licenses/` steht als Liste im PR-Text der App, damit Otto sie sieht; alles andere ist rot (§7.2, §7.3).
- **R10 abweichend:** keine Änderung an `scripts/harvest-cycle.ps1` in diesem Auftrag. Bis zum Go-Live ist Ottos Doppelklick der einzige Harvest-Weg und erzeugt weiter PRs. Die Umstellung auf reinen Probelauf steht als Go-Live-Schritt in `docs/betrieb.md` §10.5 mit genauer Beschreibung der kleinsten Änderung und wird erst dann als kleiner Auftrag gebaut.
- **R11: F14 bleibt offen.** Otto hat F14 am 30.11.2026 18:43 mit „Teil 1 ohne Server vorbereiten“ wieder geöffnet (Frist: vor der Bestellung); das liegt nach `adr/0042` und gilt. Beide Wege bleiben im Plan (§8), Empfehlung Option 3 („neu ernten, Dump nur als Rückfall“); `adr/0042` §8.3 bekommt den Vermerk „wieder offen“, ein Go-Live-Schritt fragt die Entscheidung ab.
- **Hinweis:** Der Weg zum Einspielen eines Dumps steht in `m6-08-sicherung.md` §3a, §4c und `docs/betrieb.md` §12.4.

---

## 12b. PR 2: Umsetzung, Annahmen, neue Frage

**Gebaut** wie §7: Git-Weg in `deploy/harvest-cycle.sh`; `.github/workflows/harvest-paths.yml` und `deploy/harvest-paths.py`; S8 und `EARTHX_HARVEST_APP_CLIENT_ID` in `check-secrets.sh` und `.env.prod.example` (beides leer heißt „aus“, halbe Angaben sind `FAIL`); `setup.sh` schaltet den Timer ein; `api.github.com` als öffentlicher Host im Test von `setup.sh`. Abweichungen von §7: Endet das Lesen der Checks mit 401, 403 oder 404, wartet der Lauf nicht 90 min, sondern endet sofort mit „Checks: nicht lesbar“, PR offen, nichts gemergt (R12). Die Seiten der Doku von GitHub waren in der Sitzung nicht erreichbar (Netz der Umgebung); darum sind folgende Punkte **Annahmen [A]**, die erst H8 prüft:

- Das JWT trägt die Client-ID als `iss` (GitHub nennt Client-ID oder App-ID als zulässig).
- Der Rumpf `{repositories: [<name>], permissions: {contents: write, pull_requests: write}}` beim Holen des Tokens; Antwort 201.
- Merge über `PUT …/pulls/<n>/merge` mit `merge_method: merge` und `sha`: 200 heißt gemergt; 405 oder 409 heißen abgelehnt.

Scheitert eine Annahme, endet der Lauf mit `FEHLER in Git` bzw. `Merge` und dem HTTP-Status; nichts wird ohne grüne Checks gemergt.

**Nach dem Review (Subagent, 02.12.2026):**
- Der Check ist auch dann streng, wenn die App **Absender** des Ereignisses ist (Push in einen fremden PR, neue Base). Er läuft bei `edited` neu, so dass ein Wechsel der Base auf `main` neu geprüft wird.
- Die alten Zeilen in `licenses/` kommen aus der **Merge-Basis**, `terms.yaml` und `grant-to-all.yaml` aus `main`. Der Branch beginnt beim Release, und eine neue Zeile in `main` war sonst eine falsche Ablehnung.
- **PR-Text:** höchstens 200 Zeilen Lizenzänderungen, das Ganze unter 60 000 Zeichen. Ein neu geschriebenes `grants/*.yaml` sprengte sonst das Limit von GitHub (422), und der Branch blieb ohne PR.
- Der Credential-Helper antwortet nur für `https://github.com`; `origin` muss https sein.
- Die Client-ID wird gelesen wie in `check-secrets.sh` (Anführungszeichen, CR).
- Es zählen nur Check-Runs von GitHub Actions; Nummer und sha aus der API werden vor der Nutzung geprüft.
- Beim gescheiterten Push steht der Grund in `protokoll.txt` statt einer fremden Zeile.
- Bei R12 Option 1 gehört der Folge-PR zum Go-Live (`docs/betrieb.md` §10.5 H8); mit R12 = 2 ist er nur noch der Rückweg.

**R12 — Darf die App die Checks lesen?** Der Lauf liest `GET /repos/…/commits/<sha>/check-runs` mit dem Token der Installation (nur `contents` und `pull_requests`).

**Antwort Otto (03.12.2026): R12 = 2, kein Recht *Checks* für die App.** Begründung: Die REST-Doku zu Check-Runs (https://docs.github.com/en/rest/checks/runs, Abschnitt „List check runs for a Git reference“) sagt, dass der Endpunkt ohne Anmeldung bzw. ohne die genannten Rechte nutzbar ist, wenn nur öffentliche Ressourcen abgefragt werden; das Repo ist öffentlich. Das Handbuch nennt *Checks: Read-only* nicht mehr, `app_token` fordert es nicht an. **Rückweg:** Schlägt das Lesen im ersten Lauf (H8) trotzdem fehl („Checks: nicht lesbar“), gilt R12 = 1 (Recht für die App, Folge-PR für `checks: "read"` in `app_token`); so in `docs/betrieb.md` §10.5 H8 und §14.

**O13, Erwartung (Otto, 03.12.2026):** Laut Doku erzeugen nur Ereignisse des eingebauten `GITHUB_TOKEN` keine neuen Workflow-Läufe (https://docs.github.com/en/actions/using-workflows/triggering-a-workflow, „Triggering a workflow from a workflow“); das Installations-Token einer eigenen App ist nicht gemeint. Erwartet ist also, dass PRs der App die vier Checks aus `ci.yml` und „Harvest data paths“ auslösen. Die Bestätigung bleibt H8.

**Check ohne Skript (Otto, 03.12.2026, nach rotem Check in #506):** Das Skript kommt aus `main` (R9) und lag dort vor dem Merge dieses PRs nicht; der Check lief auch für einen `claude/`-Branch. Jetzt entscheidet der erste Schritt des Workflows ohne Checkout und ohne Skript, ob der PR von `harvest/*` oder (als Autor oder Absender) von der App kommt; sonst ist der Check sofort grün. Für PRs eines Harvest-Laufs ist er rot mit klarer Meldung, solange `main` das Skript nicht hat (geschlossen). Tests führen die Schritte des Workflows aus und halten seine Wahl gleich der des Skripts.

**Umgebung des Checks (Otto, 03.12.2026, nach rotem CI in #506):** Das Skript braucht PyYAML; ein `python` aus dem PATH hat es nicht sicher (in den Tests verlor ein Symlink auf den Interpreter seine venv). Entschieden: PyYAML behalten, nicht auf die Standardbibliothek umbauen. Die Lizenzdateien schreibt das Backend mit PyYAML; ein eigener Parser im Pflicht-Check wäre ein zweiter Leser, der dieselbe Datei anders verstehen kann. Der Workflow legt eine eigene venv an, mit PyYAML in der Fassung des Locks (`--require-hashes`, `--only-binary :all:`, `--no-deps`, nur der Paketindex), und ruft das Skript ausdrücklich mit deren Interpreter auf. Python wie in `ci.yml`, Actions per Commit-SHA (checkout v4.4.0, setup-python v5.6.0, die Commits der bisherigen Tags `v4` und `v5`). Fehlt PyYAML trotzdem, endet das Skript mit Exit 2 (rot). Tests: die Fremd-Importe des Skripts sind genau `yaml`, der Schritt installiert genau `pyyaml` aus dem Lock, der Lauf nutzt nur den venv-Interpreter, die Python-Fassung gleicht `ci.yml`; die Workflow-Tests starten das Skript mit dem Interpreter der Tests.

**Timer vor dem Go-Live (Otto, 03.12.2026):** `earthx-harvest.service` trägt `ConditionFileNotEmpty` auf den Schlüssel der App. Solange S8 leer ist, überspringt systemd jeden Start, statt ihn jede Nacht als `failed` enden zu lassen; der Wächter prüft keine Units und meldet daraus nichts. Ein Test prüft die Bedingung mit `systemd-analyze condition` und den Pfad gegen den des Skripts.
