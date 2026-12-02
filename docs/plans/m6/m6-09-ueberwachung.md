# M6-09 — Überwachung und Alarme

**Stand:** 01.12.2026, **Fassung 4** (Antworten Otto P1–P11, §11a; PR 1 gebaut: Wächter, Herzschläge, Logs, Rückfallweg an ntfy.sh, nach dem Merge von #491 auch `check-secrets.sh` und `docs/betrieb.md` §9 mit S9a–S9d; PR 2 Beszel mit S9e). **Aufgabe:** M6-09 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, höchstens zwei Draft-PRs; PR 1 [#493](https://github.com/oscipal/earthX/pull/493).

**Grundlage:** M6-Plan §4.8 (Empfehlung Überwachung), §5 (M6-09 und die Nachträge von M6-05, M6-06, M6-07), §9.1 Punkt 7, §11 (O11); `adr/0042` §5.3, §5.4 (G4 = 1: Alarm auf `checksum_failures`), §6.5 (F10 = 1), §13a; `compose.prod.yaml`; `deploy/setup.sh`, `deploy/check-secrets.sh`, `deploy/monitoring/hw-event.sh`, `deploy/maintenance/reboot-if-needed.sh`, `deploy/proxy/Caddyfile`, `deploy/release.sh` (nur gelesen); `docs/betrieb.md` §1, §5, §7.4, §9, §10; `docs/plans/m6/m6-04-proxy-tls.md` §2.9, §8; `m6-05-server-einrichten.md` §3.6, §3.7; `m6-06-secrets.md` §3, §5; `m6-07-deployment.md` §1; `backend/earthx/catalog/migrations/041_schedule_run.sql`; `docs/lokale-pruefung.md`. Gelesen, nicht geändert: die offenen Draft-PRs von M6-08 ([#491](https://github.com/oscipal/earthX/pull/491), [#492](https://github.com/oscipal/earthX/pull/492)) mit `deploy/backup/`, `docs/plans/m6/m6-08-sicherung.md` und den Herzschlägen S16, S17 (Stand 01.12.2026).

**In PR 1:** dieser Plan; `deploy/monitoring/watch.sh`, `deploy/monitoring/heartbeat.sh`, `deploy/monitoring/journald.conf`; `deploy/systemd/earthx-watch.{service,timer}`; `deploy/setup.sh` (Schritt 9 `daemon.json`, Schritt 11); `deploy/monitoring/hw-event.sh` (nur Kommentar); `compose.prod.yaml` (`x-logging`); Tests (`backend/tests/test_deploy_watch.py`, `test_deploy_setup.py`, `compose/test_compose_prod.py`); `docs/betrieb.md` §1, §5, §7.4, §10.4, §13; Zeilen im Entscheidungslog. **Nicht angefasst und auch später nicht:** `deploy/backup/`, `deploy/release.sh`, `.github/`, `.claude/`, `CLAUDE.md`, `frontend/`, `backend/earthx/`. Nichts bestellt, kein Konto angelegt, keine Quelle abgerufen (`adr/0002`). Kein Secret, keine Adresse, kein Hostname, keine Konto-ID, keine E-Mail-Adresse im Repo, im PR oder in einer Ausgabe; die Domain nur als `EARTHX_DOMAIN`.

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Primärquelle selbst gelesen (hier: Quelltext und Doku auf GitHub über `raw.githubusercontent.com`), **S** Suchtreffer oder Vorwissen, nicht selbst gelesen, **A** eigene Ableitung. Die Seiten der Anbieter (`healthchecks.io`, `betterstack.com`, `uptimerobot.com` u. a.) waren aus der Sitzung nicht abrufbar (DNS gesperrt), genau wie in M6-02; alle Preise und Bedingungen der Anbieter sind darum **S** und vor dem Anlegen der Konten von Otto zu prüfen (§10).

---

## 0. Kurzfassung

1. **Ein Weg für alle Pflicht-Alarme:** ein **Wächter** auf dem Server (`earthx-watch`, systemd-Timer alle 5 min, Bash wie die übrigen Skripte unter `deploy/`) prüft Dienste, Platte, Postgres, RAID und SMART, Zertifikat, ausstehenden Neustart, letzten Deploy und den Takt. Er meldet sich bei einem **externen Herzschlag-Dienst** auf **zwei Checks**, „kritisch“ und „Warnung“ (Otto, §11a): je Check ohne Befund ein Ping, sonst `/fail` mit einer Zeile je Befund; der kritische zuerst. Ein kritischer Befund verschwindet so nie hinter einer offenen Warnung. Der Dienst schickt E-Mail und Push an Otto, auch wenn der Wächter ganz ausbleibt (Server weg, Timer tot).
2. **Externer Dienst (P1 = 1):** **healthchecks.io** (Gratis-Stufe 20 Checks [S]; Herzschläge mit `/fail`, Text im Body, der in der Alarm-Mail steht [P\*]; Push über ntfy, Pushover, Signal oder Telegram [P\*]; Betrieb in Deutschland bei Hetzner [S]) für Herzschläge **plus** der Gratis-Stufe eines zweiten Dienstes nur für den Blick von außen (`/health` und Zertifikat), Better Stack. healthchecks.io prüft selbst keine URL [P\*]. Reichen 20 Checks nicht: Business-Tarif, für Open-Source-Projekte kostenlos [S, Preisseite und FAQ]. Better Stack erreicht `/health` ohne Zugangsdaten, weil der Proxy den Pfad schon von der Sperre ausnimmt (§3.3).
3. **Herzschläge:** Sicherung (S16, 26 h) und Restore-Test (S17, 35 Tage) aus M6-08 nutzen ihre vorhandenen Haken unverändert; dazu der Wächter (neu) und der Harvest-Lauf als Haken für M6-10 (neu, leer = aus). Den **Takt** prüft der Wächter an `earthx_schedule_run` (P5).
4. **Beszel** (P3, P4) als eigenes Compose-Projekt `earthx-monitoring` neben der Plattform, damit ein Deploy es nicht anfasst: Hub und Agent per Digest gepinnt, kein offener Port, Zugang nur über SSH-Tunnel auf `127.0.0.1`. Beszel ist Ansicht und Verlauf für CPU, RAM, Platte und Container; die Pflicht-Alarme laufen über den Wächter.
5. **Schwellen (P6 = 1):** Platte ab 80 % belegt oder unter 40 GiB frei (kritisch), Inodes ab 80 % Warnung, ab 90 % kritisch; Zertifikat unter 10 Tagen; Neustart seit 7 Tagen ausstehend; Takt ohne Health-Lauf seit 26 h; `checksum_failures` > 0 oder `data_checksums` ≠ `on`.
6. **Logs (P7 = 1):** Container-Logs ins Journal (Treiber `journald`), Journal mit 14 Tagen Frist, höchstens 4 GiB und 20 GiB immer frei; damit füllen Logs nie die Platte. Das Access-Log des Proxys (7 Tage, gekürzte IP) bleibt wie in M6-04.
7. **Abnahme 9.1 Punkt 7** als Schritte in `docs/betrieb.md` §10: `worker` stoppen, den Timer des Wächters anhalten, eine kleine `tmpfs` auf 95 % füllen und den Wächter einmal auf sie zeigen lassen (P8). Nichts davon füllt die echte Platte.
8. **Kosten:** 0 € je Monat in den Gratis-Stufen [S]; Push über die ntfy-App mit ntfy.sh 0 € (P2 = 1; Thema zufällig, mindestens 32 Zeichen, als Secret).
9. **Antworten P1–P11 in §11a.** Die Einträge in `check-secrets.sh` und §9.1 sind nach dem Merge von #491 nachgezogen.

---

## 1. Umfang

| Teil | PR | Inhalt |
|---|---|---|
| Plan, Fragen | 1 | dieser Plan; Log-Zeile |
| Wächter | 1 | `deploy/monitoring/watch.sh` (als `earthx-watch`), `deploy/systemd/earthx-watch.{service,timer}`; `setup.sh` Schritt 11 installiert sie |
| Herzschläge | 1 | `deploy/monitoring/heartbeat.sh` (als `earthx-heartbeat <name> [ok\|fail\|start\|log] [--body <datei>]`, auch für M6-10); neue Secret-Dateien unter `monitoring/` (§7); Eintrag in `check-secrets.sh` und §9.1 nach dem Merge von #491 (P9 = 1) |
| Logs | 1 | Journal-Frist (`/etc/systemd/journald.conf.d/`), Log-Treiber nach P7 in `compose.prod.yaml` (`x-logging`) und `daemon.json` |
| Beszel | 2 | `deploy/monitoring/compose.yaml` (Projekt `earthx-monitoring`), Unit oder Befehl zum Start, Tunnel-Zugang |
| Handbuch | 1, 2 | `docs/betrieb.md` §1 (Units), §5 (RAID: Alarm), §7.4 (Platte voll), §9.1 (S9 aufgeteilt), §10.4 (Go-Live Überwachung und Abnahme 9.1 Punkt 7), neuer §13 „Überwachung“ |
| Nicht hier | — | Konten beim Dienst, Checks, Push-App (Otto, §10.4); Herzschlag des Harvest-Laufs aufrufen (M6-10); Prometheus, Grafana, OpenTelemetry, Lasttest (F16 = 1); Frist für Zugriffslogs nach Rechtsrat (O9, M6-12/M6-14) |

**Überschneidungen klein gehalten:** `setup.sh` bekommt nur Zeilen in Schritt 11 (heute „RAID and SMART“, künftig „monitoring“) und in Schritt 9 (`daemon.json`, nur bei P7 = 1); `docs/betrieb.md` neue Abschnitte §10.4 und §13 statt Umbau bestehender (§10.2 und §11 bringt M6-11, §10.3 und §12 M6-08); `check-secrets.sh` und §9.1 erst nach dem Merge von #491 (P9 = 1).

---

## 2. Befund: was schon da ist [P]

| Stelle | Stand | Was M6-09 daraus macht |
|---|---|---|
| `deploy/monitoring/hw-event.sh` | `mdadm` (`PROGRAM`) und `smartd` (`-M exec`) schreiben Ereignisse mit Tag `earthx-hw`, Priorität `alert` ins Journal; kein Mailversand auf dem Server | Wächter liest neue Einträge seit dem letzten Lauf (Cursor) und meldet sie; sie bleiben gemeldet, bis Otto sie quittiert (§5.4). Das Skript bleibt unverändert |
| `mdcheck_*.timer` | monatliche Prüfung der Spiegel | Ergebnis kommt über `mdadm`-Ereignisse und `/proc/mdstat` |
| `/health` am Proxy | einziger Pfad außerhalb der Zugangssperre, prüft Proxy, TLS und `api`; wird nicht geloggt (M6-04 §2.9) | Ziel des Checks von außen und des Checks vom Server über den öffentlichen Namen |
| ACME ohne E-Mail | Let's Encrypt mailt nicht mehr vor dem Ablauf (M6-04 §2.4) | Wächter und Check von außen prüfen den Ablauf |
| `compose.prod.yaml` `x-logging` | Treiber `local`, 20 MB × 5 je Container; Kommentar: „die 14 Tage … sind M6-09s“ | P7 |
| `daemon.json` (`setup.sh` Schritt 9) | dieselbe Rotation für Container außerhalb von Compose | P7 |
| Journal | keine Einstellung in `setup.sh`: Vorgabe von systemd, Obergrenze 10 % des Dateisystems bis 4 GiB, keine Frist [S] | Drop-in mit 14 Tagen und Obergrenze (§6) |
| Access-Log des Proxys | Datei im Volume `proxy-logs`, täglich gerollt, 6 Tage behalten; IP gekürzt, ohne Query | bleibt; Größe begrenzt `roll_size 50MiB` × Vorgabe `roll_keep` 10 [S] ≈ 0,5 GB |
| Sperre `/run/lock/earthx.lock` | `release.sh` und der Neustart nehmen sie exklusiv, Sicherung und Harvest-Lauf geteilt (M6-05 §3.6) | Wächter prüft Dienste nicht, solange sie exklusiv gehalten ist (Deploy, Neustart), meldet aber einen Deploy, der länger als 60 min hält |
| `/run/reboot-required` | `earthx-reboot.timer` startet nur neu, wenn niemand die Sperre hält; M6-05 §3.6: „meldet M6-09 einen ausstehenden Neustart, der älter als 7 Tage ist“ | Schwelle 7 Tage (Alter der Datei) |
| `release.sh` | `history.log` mit einer Zeile je Lauf: `<zeit> <aktion> <commit> <ergebnis> …`; Journal-Tag `earthx-release` | Wächter meldet, solange die letzte `deploy`- oder `rollback`-Zeile nicht `ok` ist (M6-07-Nachtrag „Alarm bei einem Deploy mit Exit ≠ 0“); `probe-red back-on-current` ist erwartet und kein Alarm |
| `/var/lib/earthx/release/dumps`, `last.log` | lokale Dumps vor Migrationen, zwei bleiben | zählen beim Plattenplatz mit (liegen auf `/`) |
| M6-08 (offen) | `monitoring/backup_heartbeat_url` (S16), `monitoring/restore_test_heartbeat_url` (S17), leer = aus; Aufruf mit `curl -K -`, URL nie in einer Befehlszeile; nur Erfolg wird gemeldet, ein Fehler lässt den Herzschlag ausbleiben | Checks beim Dienst: Sicherung Periode 1 Tag, Schonfrist 2 h (zusammen 26 h); Restore-Test Periode 30 Tage, Schonfrist 5 Tage (35 Tage). Nichts an `deploy/backup/` |
| Takt (`harvester`) | Tabelle `earthx_schedule_run`, eine Zeile je Aufgabe; `health` läuft einmal am Tag | Wächter fragt `finished_at` von `health` ab (P5) |
| `data_checksums` | `release.sh` prüft bei jedem Release; `compose.prod.yaml` legt den Cluster mit Prüfsummen an | Wächter: `SHOW data_checksums` = `on` und `sum(checksum_failures)` = 0 (G4 = 1) |

---

## 3. Externer Dienst

### 3.1 Was er leisten muss

- **Herzschläge** mit eigener Periode und Schonfrist: Wächter (5 min), Sicherung (26 h), Restore-Test (35 Tage), Harvest-Lauf (M6-10). Ein Signal „Fehler“ (`/fail`) mit kurzem Text, damit der Wächter nicht erst ausbleiben muss.
- **Blick von außen** auf `https://$EARTHX_DOMAIN/health` und das Zertifikat: deckt ab, was der Server von sich selbst nicht sieht (DNS beim Registrar, Routing, Firewall von Hetzner, IPv6).
- **E-Mail und Push** an Otto. Push soll laut sein dürfen, E-Mail mit dem Text des Befunds.
- Keine Daten von Nutzern beim Dienst: Er sieht die Adresse des Servers, Namen der Checks, Zeitpunkte und den Text des Wächters (Befunde ohne Werte, Adressen oder Kennungen). Darum ist ein AVV nach Art. 28 DSGVO voraussichtlich nicht nötig [A, kein Rechtsrat]; die Frage bleibt bei M6-12/M6-14 (O11).

### 3.2 Vergleich

| | **healthchecks.io** | **Better Stack Uptime** | **UptimeRobot** | **Hyperping** |
|---|---|---|---|---|
| Art | nur Herzschläge (Cron-Überwachung); prüft keine URL [P\*, Doku des Projekts] | HTTP-Monitore und Herzschläge [S] | HTTP-Monitore; Herzschläge nur bezahlt [S, widersprüchlich] | HTTP-Monitore; Cron-Monitore im Gratis-Tarif unklar [S] |
| Gratis-Stufe | Hobbyist 0 $, 20 Checks, 100 Einträge Verlauf je Check [S, healthchecks.io/pricing] | 0 $, 10 Monitore und Herzschläge zusammen, Intervall 3 min [S] | 0 $, Grenzen widersprüchlich [S] | 0 $, 20 Monitore, 5 min [S] |
| Kleinste bezahlte | Supporter 5 $ (gleiche Grenzen), Business 20 $ (100 Checks) [S] | nicht belegt | Solo 7 $ bzw. 9 € [S, uneinig] | 14 $ bzw. 24 $ [S, uneinig] |
| Zertifikat | nein [A, kein URL-Check] | nicht belegt | nur bezahlt [S, Drittquelle] | nicht belegt |
| Nutzung im Gratis-Tarif | Firmen geduldet, Aufforderung zum Upgrade; Business gratis für Open Source und gemeinnützig [S, FAQ] | „Free for personal projects“ [S] | „hobby and non-profit“ gegen „any use“ [S, widersprüchlich] | nicht belegt |
| Sitz, Hosting | Hosting in Deutschland bei Hetzner [S, sekundär]; Sitz Lettland [S, Vorwissen] | nicht belegt (Vorwissen: Prag) | nicht belegt | Frankreich [S] |
| Push | Pushover (mit Notfall-Priorität: wiederholt alle 5 min bis quittiert), Signal, Telegram, Apprise, Matrix, Discord, Shell [P\*, README]; ntfy [S] | Gratis: E-Mail, Slack; App/Push nur On-Call [S, unklar] | nicht belegt | nicht belegt |
| E-Mail mit Text | ja: die Alarm-Mail enthält „Last Ping Body“ (bis 10 000 Byte) [P\*, `alert-body-html.html`] | nicht belegt | — | — |
| Herzschlag-API | `…/<uuid>` bzw. `…/<ping-key>/<slug>` mit `/start`, `/fail`, `/log`, `/<exit-status>`; Body als Text gespeichert; Periode und Schonfrist je Check; Cron- und OnCalendar-Pläne; Erinnerung stündlich/täglich per Mail, solange ein Check rot ist [P\*] | nicht belegt | — | — |
| Selbst betreibbar | ja, BSD-3 [P\*, README]; auf dem eigenen Server aber nicht „extern“ [A] | nein | nein | nein |

Quellen der Spalte healthchecks.io [P\*]: `README.md`, `templates/docs/http_api.md`, `templates/docs/configuring_checks.md`, `templates/docs/configuring_notifications.md`, `templates/emails/alert-body-html.html` im Repo `healthchecks/healthchecks` (Branch `master`, gelesen 01.12.2026). Sie beschreiben die Software; dass der Dienst healthchecks.io dieselbe Fassung betreibt, ist [A].

### 3.3 Folgerung [A]

- Kein Anbieter deckt im Gratis-Tarif belegt alles ab (Herzschläge mit `/fail` und Text, HTTP von außen, Zertifikat, E-Mail und Push).
- **healthchecks.io** passt für die Herzschläge am besten: belegte API, Text in der Mail, viele Push-Wege, EU-Hosting [S], 20 Checks reichen (heute 4–8 nach P4). Das Zertifikat prüft der Wächter vom Server aus (§5.6), mit Alarm über denselben Weg.
- **Ausweg bei mehr als 20 Checks:** healthchecks.io gibt den Business-Tarif (100 Checks) Open-Source-Projekten kostenlos [S, Preisseite und FAQ; Vermerk Otto, P1 = 1]; EarthX ist öffentlich unter AGPL.
- **Blick von außen** braucht einen zweiten Dienst. Better Stack (1 Monitor von 10) ist der Kandidat mit belegtem HTTP-Check im Gratis-Tarif; seine Bedingung „für persönliche Projekte“ prüft Otto vor dem Anlegen.
- **Better Stack und die Zugangssperre [P]:** Der Proxy nimmt `/health` schon seit M6-04 von der Basic Auth aus (`@locked not path /health` im `Caddyfile`; Test `test_everything_but_the_health_check_is_locked`), loggt den Pfad nicht und antwortet nur `{"status":"ok","service":"api"}` (`backend/earthx/api/main.py`). **Empfehlung:** dabei bleiben; der Monitor bekommt **keine Zugangsdaten**, der Proxy keine weitere Ausnahme. Zugangsdaten im Monitor hießen: das Passwort der Sperre liegt bei einem Dritten und muss bei jeder Rotation von S5 dort mit; ohne Gewinn, weil `/health` ohnehin offen ist. Das Zertifikat prüft Better Stack über dieselbe Verbindung. Fällt er weg, bleibt: Server ganz weg → Herzschlag des Wächters bleibt aus (gleiche Wirkung); nur ein Fehler, der allein von außen sichtbar ist (DNS, Routing), fiele nicht auf.
- Die Herzschlag-URLs stehen als **ganze URL je Datei** auf dem Server (wie S16, S17), nicht als Ping-Key mit Slugs: so bleibt der Wechsel des Anbieters eine Änderung von Dateien, kein Code [A].

---

## 4. Beszel auf dem Server

### 4.1 Befund

Quellen [P\*] sind die Doku `henrygd/beszel-docs` (`en/guide/…`) und der Quelltext `henrygd/beszel` (`internal/…`), Branch `main`, gelesen 01.12.2026; die Seite `beszel.dev` war nicht abrufbar.

- **Fassung:** 0.21.2 vom 12.11.2026, MIT [P\*, Release]. Images auf Docker Hub `henrygd/beszel` (Hub) und `henrygd/beszel-agent` (Agent, auch `-alpine`); Digests [M, Registry-API von Docker Hub, 01.12.2026]: Hub `0.21.2` `sha256:b0be90bd4aee2993fde763032a5098ce4386fba43cfe5031ec017b8d9e8c97a2`, Agent `0.21.2` `sha256:343254226ae57a5cc6f8c23c755b1464730aba2abc7043116a2e222711ec6e1a`, Agent `0.21.2-alpine` `sha256:2ea69d4c9a6690d07368d50762cf606281d96b447cdd411855c87ff4027465d9`. Kein Image bei GHCR [S].
- **Aufbau:** Hub ist eine PocketBase-Anwendung (Port 8090, Daten in `/beszel_data`), der Agent sammelt. Auf demselben Rechner verbindet die Doku beide über einen **Unix-Socket** in einem gemeinsamen Volume (`LISTEN=/beszel_socket/beszel.sock`, im Hub als „Host / IP“ eingetragen); dann lauscht der Agent auf keinem Port [P\*, `parts/hub-docker-instructions.md`, `agent-installation.md`]. Der Agent nimmt nur den Schlüssel des Hubs an (`KEY`, öffentlicher Ed25519-Schlüssel) und bietet keine Shell; `TOKEN` und `HUB_URL` dienen der Anmeldung beim Hub [P\*, `security.md`, `environment-variables.md`].
- **Rechte des Agenten:** `network_mode: host` (sonst keine Netzstatistik) und der Docker-Socket `:ro` [P\*]. `:ro` am Socket begrenzt die API nicht [A]: Der Agent hat damit dieselbe Macht wie die Gruppe `docker`. S.M.A.R.T. bräuchte zusätzlich das Image `-alpine`, die Geräte `/dev/nvme*` und `cap_add: SYS_RAWIO, SYS_ADMIN`; systemd-Dienste den D-Bus-Socket [P\*, `smart-data.md`, `systemd.md`].
- **Kennzahlen:** CPU, RAM, Swap, Platte je Dateisystem, Platten-I/O, Netz, Last, Temperatur; je Container CPU, RAM, Netz, Zustand; optional S.M.A.R.T. und mdraid über sysfs, systemd-Dienste [P\*, `what-is-beszel.md`].
- **Alarme:** System down, CPU, RAM, Platte, Bandbreite, Temperatur, Last, I/O-Wait, Container „unhealthy“, systemd „failed“, S.M.A.R.T., TLS-Ablauf von Netz-Monitoren; je Alarm Schwelle und Fenster in Minuten [P\*, `internal/alerts/alerts_system.go`, `alerts_status.go`]. **Ein gestoppter Container löst keinen Alarm aus**, nur ein laufender mit Health `unhealthy` [P\*, `alerts_container.go`, Zeile 75]; die Nachricht hängt dann Zeilen aus seinem Log an [P\*].
- **Wege:** E-Mail über SMTP in den Einstellungen von PocketBase, Push über Shoutrrr-URLs (ntfy, Pushover, Telegram, Gotify, …) [P\*, `notifications/index.md`]. Alarme und SMTP lassen sich nur in der Oberfläche setzen; `config.yml` gleicht nur die Liste der Systeme ab [P\*, `internal/hub/config/config.go`].
- **Hub:** Bindung über `--http` (Vorgabe `0.0.0.0:8090`) bzw. Port-Veröffentlichung; hinter einem Proxy am einfachsten als eigene Subdomain, Unterpfad mit `APP_URL` möglich, WebSocket nötig [P\*, `reverse-proxy.md`, `hub-installation.md`]. Benutzer mit Rollen, OIDC optional, erster Benutzer per `USER_EMAIL`/`USER_PASSWORD` [P\*].
- **Herzschlag des Hubs:** `HEARTBEAT_URL` pingt einen externen Dienst [P\*, `heartbeat.md`].
- **Speicher:** keine Zahl des Projekts; Erfahrungsberichte 10–50 MB je Teil [S].

**Alternativen** [P\* README, sofern nicht anders]: Netdata (Agent GPL, Oberfläche proprietär, ~200 MB RAM laut Hersteller, viel mehr als nötig); Glances (Ansicht, Alarme schwach); Uptime Kuma (nur Erreichbarkeit, keine Kennzahlen, M6-Plan F10 Option 2 verworfen); Monit (AGPL, kein Docker eingebaut [S]). **Folgerung [A]:** Beszel bleibt (F10 = 1), als Ansicht und Verlauf; die Lücke „gestoppter Container“ schließt der Wächter (§5.2).

### 4.2 Vorschlag

- **Eigenes Compose-Projekt** `earthx-monitoring` in `deploy/monitoring/compose.yaml`, nicht in `compose.prod.yaml`: `release.sh` startet und tauscht nur die Dienste der Plattform (Liste `LONG_RUNNING`, Gleichlauf-Test), ein Deploy oder Rückweg lässt die Überwachung laufen, und `release.sh` bleibt unberührt.
- **Hub:** Image per Digest, `restart: unless-stopped`, Port nur `127.0.0.1:8090:8090` (P3 = 1), Volume `beszel-data`, `APP_URL=http://localhost:8090`, Grenze 256 MB; Health-Check `/beszel health` wie im Beispiel der Doku.
- **Agent:** Image per Digest, `network_mode: host`, `LISTEN` auf den Socket im gemeinsamen Volume, Docker-Socket `:ro`, `KEY` aus einer Datei, Grenze 128 MB; **ohne** S.M.A.R.T., Geräte und zusätzliche Capabilities (P4 = 1): RAID und SMART meldet schon `mdadm`/`smartd` über den Wächter, der Agent bekäme sonst `SYS_ADMIN`.
- **Start (umgesetzt):** keine eigene Unit und keine Zeile in `setup.sh`. Die Compose-Datei liegt im Klon „Betrieb“; `restart: unless-stopped` startet beide nach jedem Neustart von Docker. Einmal von Hand: Hub starten, über den Tunnel anmelden, Benutzer anlegen, System mit dem Socket anlegen, öffentlichen Schlüssel in `monitoring/beszel_hub_key`, alles starten (`docs/betrieb.md` §12.1). Der Wächter prüft `hub` und `agent` als **Warnung**, sobald die Datei des Schlüssels einen Wert hat; vorher nicht, damit der Check „Warnung“ vor dem Einrichten grün bleibt.
- **Zugang (P3 = 1):** `ssh -N -L 8090:127.0.0.1:8090 earthx` von Ottos Rechner, dann `http://localhost:8090`. `setup.sh` erlaubt dem Admin heute schon `AllowTcpForwarding local` mit `PermitOpen 127.0.0.1:*` [P]; nichts zu ändern.
- **Alarme in Beszel (P4 = 1):** keine. Die Pflicht-Alarme laufen über den Wächter, damit es einen Weg gibt, der im Repo steht und getestet ist; Beszel zeigt Verlauf und Ursache. Der Wächter prüft, dass Hub und Agent laufen.
- **Ausgehend:** Der Hub braucht ohne eigene Alarme keine Verbindung nach außen [A]; die Kette `DOCKER-USER` sperrt ohnehin private Netze (M6-05).
- **Aktualisierung:** neue Fassung = neuer Digest per PR, wie das Image des Proxys.

---

## 5. Der Wächter `earthx-watch`

### 5.1 Ablauf

- **Unit:** `earthx-watch.service` (`Type=oneshot`, `User=earthx`, `SupplementaryGroups=systemd-journal` zum Lesen von `earthx-hw`, `StateDirectory=earthx/watch` für Cursor und Zustand, `SuccessExitStatus=1 3`: ein Befund ist kein Fehler der Unit), `earthx-watch.timer` alle 5 min zur Minute 2, 7, … (`OnCalendar=*:2/5`), damit er nie mit dem Neustart um 04:00 zusammenfällt.
- **Ausgabe:** je Prüfung eine Zeile `ok …`, `CRITICAL …` oder `WARNING …` ins Journal (Tag `earthx-watch`), am Ende `earthx-watch: <n> critical, <m> warning`. Keine Werte von Secrets, keine Adresse, keine Domain, kein Pfad mit Kennungen.
- **Melden auf zwei Checks** (Otto, §11a): `watch_critical` und `watch_warning`, **jeder in jedem Lauf**, der kritische zuerst. Ohne Befund seiner Klasse ein Ping, sonst `/fail` mit den Zeilen dieser Klasse als Body. Ein kritischer Befund landet damit nie im Body der Warnung und wartet nie, bis eine Warnung grün wird. Über `earthx-heartbeat`: URL über `curl -K -` (stdin), 10 s, zwei Wiederholungen; leer oder fehlende Datei = aus. Scheitert ein Signal, steht es im Journal; der Exit-Code bleibt der des Befunds.
- **Rückfallweg (P11 = 1):** Kommt das `/fail` von „kritisch“ nicht beim Dienst an (`earthx-heartbeat` mit Exit 1 nach den Wiederholungen), schickt der Wächter dieselben Zeilen direkt an `https://ntfy.sh/<thema>` (S9d), Titel ohne Namen des Servers, Priorität hoch, **höchstens einmal je Stunde** (Zeitpunkt in `ntfy-last` im Zustand; ein gescheiterter Versuch zählt nicht). Das Thema geht an curl nur über stdin. Warnungen nehmen diesen Weg nie. Ohne Datei oder leer: aus. Es ist der einzige Weg vom Rechner nach außen, den M6-09 neu öffnet; die Firewall des Rechners filtert nur eingehend [P, `host.nft`].
- **Exit:** 0 nichts; 1 mindestens ein kritischer Befund; 3 nur Warnungen; 2 falsche Argumente oder Zustandsverzeichnis fehlt.
- **Von Hand:** `earthx-watch` (ein Lauf mit Meldung), `--dry-run` (ohne Meldung), `--extra-disk <pfad>` (zusätzliches Dateisystem, für die Abnahme, §8), `earthx-watch ack hw` (gemeldete Hardware-Ereignisse quittieren).

| Klasse | Befunde |
|---|---|
| **kritisch** | Dienst fehlt, gestoppt, startet neu oder `unhealthy`; `/health` über den Proxy ≠ 200; Platte ab 80 % oder unter 40 GiB frei; Inodes ab 90 %; `checksum_failures` > 0 oder Prüfsummen aus; Postgres antwortet nicht; Array nicht vollständig oder Mitglied `(F)`; neues Ereignis von `mdadm`/`smartd` bis zur Quittung; Zertifikat unter 10 Tagen oder nicht lesbar; letzter Deploy oder Rückweg nicht `ok`; Docker nicht erreichbar |
| **Warnung** | Neustart seit 7 Tagen ausstehend; Takt ohne `health`-Lauf seit 26 h; Inodes ab 80 %; Sperre seit 60 min exklusiv gehalten; kein Array in `/proc/mdstat`; Journal nicht lesbar |

**Grenze des Dienstes [P\*]:** healthchecks.io meldet nur den Wechsel eines Checks. Kommt ein zweiter kritischer Befund dazu, während `watch_critical` schon rot ist, steht er im Body der folgenden `/fail` und in der stündlichen Erinnerung (Kontoeinstellung „Email Reports“, beim Einrichten an), aber nicht als neue Push-Nachricht [A].

### 5.2 Dienste gestoppt oder ungesund

Je Dienst mit `restart: unless-stopped` in `compose.prod.yaml` (`postgres api tiler worker harvester proxy`; ein Test hält die Liste gleich, wie für `release.sh`) und mit PR 2 je Dienst des Projekts `earthx-monitoring` (P4 = 1, Warnung): Container des Projekts über die Labels von Compose (`com.docker.compose.project`, `…service`), wie M6-08. **Alarm**, wenn kein Container läuft, er `exited`, `dead` oder `restarting` ist, oder sein Health-Check `unhealthy` meldet; `starting` ist kein Alarm. Hält jemand die gemeinsame Sperre exklusiv (Deploy, Neustart), entfallen Dienste, `/health`, Zertifikat und Postgres; hält er sie länger als 60 min am Stück: Warnung. Der Wächter **nimmt die Sperre nie**, sondern liest sie aus `/proc/locks`: Hielte er sie auch nur einen Augenblick geteilt, könnte `flock -n -x` des Neustarts scheitern und den Neustart um einen Tag verschieben (M6-05 §3.6).

Zusätzlich **vom Server über den öffentlichen Namen:** `curl --resolve "$EARTHX_DOMAIN:443:127.0.0.1" https://$EARTHX_DOMAIN/health` muss `200` liefern (Proxy, TLS, `api`). Die Domain liest der Wächter aus `compose.env`, ausgegeben wird sie nie.

### 5.3 Platte

Für jedes Dateisystem vom Typ `ext4`, `xfs`, `btrfs` (Wurzel, `/boot`, Docker, `/var/lib/earthx`) und für `--extra-disk`: **kritisch** ab 80 % belegt **oder** unter 40 GiB frei (nur für Dateisysteme ab 100 GiB); Inodes ab 80 % Warnung, ab 90 % kritisch (P6 = 1; „Inodes knapp, solange unkritisch“ als Warnung, Auslegung Claude). Die Meldung nennt Einhängepunkt, Prozent und freie GiB. Was auf `/` liegt: Docker (Volume von Postgres, Images, Container-Logs), Releases mit Dumps, Arbeitsverzeichnis der Sicherung (braucht Größe der Datenbank / 2 + 2 GB, M6-08 §3), Ausgaben des Harvest-Laufs.

**Größenordnung [A]:** 2 × 512 GB im RAID 1, nach Swap und `/boot` rund 460 GiB für `/`. 80 % lassen rund 90 GiB, mehr als ein Monat Wachstum nach M6-Plan §3 (Postgres 10–15 GB bei 10⁶ Einträgen).

### 5.4 RAID und SMART

- `/proc/mdstat`: **kritisch**, wenn ein Array nicht alle Spiegel hat (`[U_]`, `[_U]`) oder ein Mitglied `(F)` ist; `resync`/`check` ist kein Alarm.
- Journal `-t earthx-hw` seit dem gespeicherten Cursor: jedes neue Ereignis (z. B. `DegradedArray`, `Fail`, SMART `FailedHealthCheck`, `ErrorCount`) wird **kritisch und bleibt es**, bis `earthx-watch ack hw` es quittiert. Grund: ein SMART-Ereignis ist ein Zeitpunkt, kein Zustand; ohne Haltung käme nach 5 min die Entwarnung [A]. In den Body kommen nur Art und Gerät (Text vor dem ersten `:`), weil die Meldung von `smartd` eine Seriennummer tragen kann; den vollen Text zeigt `journalctl -t earthx-hw`. Beim ersten Lauf liest der Wächter die letzten 24 h.
- `smartctl` braucht root; der Wächter ruft es nicht auf. `smartd` prüft alle 30 min [S, Vorgabe] und meldet über `hw-event.sh`.

### 5.5 Postgres

Im laufenden Container `postgres` (über `docker exec`, `psql` mit `POSTGRES_USER` und `POSTGRES_DB` des Containers über den lokalen Socket, wie `release.sh`):

- `SELECT coalesce(sum(checksum_failures), -1) FROM pg_stat_database` → **kritisch** bei > 0 (G4 = 1); `-1` (ohne Prüfsummen ist die Spalte `NULL` [P\*, `monitoring.sgml`, REL_16_STABLE]) ebenfalls.
- `SHOW data_checksums` ≠ `on` → **kritisch**.
- **Takt** (P5 = 1): `SELECT extract(epoch FROM now() - coalesce(finished_at, started_at)) FROM earthx_schedule_run WHERE task = 'health'` → **Warnung**, wenn älter als 26 h, oder wenn die Zeile fehlt und der erste Deploy (`history.log`) älter als 26 h ist (vorher gab es keinen Lauf).

### 5.6 Zertifikat, Neustart, Deploy

- **Zertifikat:** `openssl s_client -connect 127.0.0.1:443 -servername "$EARTHX_DOMAIN"`, Ende der Gültigkeit → **kritisch** unter 10 Tagen oder nicht lesbar (P6 = 1). Caddy erneuert bei einem Drittel Restlaufzeit [S]: 64 Tage → nach ~43, 45 Tage → nach 30; 10 Tage lassen mehrere Versuche.
- **Neustart ausstehend:** `/run/reboot-required` älter als 7 Tage → **Warnung** (M6-05 §3.6).
- **Deploy:** letzte Zeile mit Aktion `deploy` oder `rollback` in `history.log`; Ergebnis ≠ `ok` → **kritisch** bis zum nächsten `ok`. `probe-red` zählt nicht.

### 5.7 Was der Wächter nicht prüft

CPU, RAM, Last, Netz (Ansicht in Beszel, Alarm nach P4); Inhalte der Plattform (Health der Einträge, Linkprüfung: Harvest-Bericht); Kosten beim Anbieter; GitHub (der rote Job `deploy` mailt GitHub ohnehin [S]).

---

## 6. Logs

| Log | heute | Lücke | Vorschlag |
|---|---|---|---|
| Access-Log des Proxys | Datei, 7 Tage, IP gekürzt (M6-04) | keine | bleibt |
| Fehler-Log des Proxys (stderr) | Docker `local`, 20 MB × 5, gefiltert | keine Frist | wie alle Container-Logs (P7) |
| Container-Logs | `local`, 20 MB × 5 je Container, nur Größe [S, docs.docker.com: `local` kennt `max-size`, `max-file`, `compress`, keine Frist] | bei wenig Verkehr älter als 14 Tage | P7 |
| Journal (System, `earthx-*`, `earthx-hw`, `earthx-release`, `earthx-backup`) | Vorgabe von systemd, keine Frist | keine Frist | `/etc/systemd/journald.conf.d/50-earthx.conf`: `MaxRetentionSec=14day`, `SystemMaxUse=4G`, `SystemKeepFree=20G` |
| `history.log`, `last.log` (M6-07) | `last.log` wird je Lauf geleert (`: >"$LOG"`) [P]; `history.log` wächst um eine Zeile je Release | keine nennenswerte | bleibt; `release.sh` wird nicht angefasst |

**Umgesetzt (P7 = 1):** Treiber `journald` für alle Container (`x-logging` in `compose.prod.yaml`, `log-driver` in `daemon.json`), Tag = Name des Containers; `docker logs` liest weiter [S]. Drop-in `deploy/monitoring/journald.conf` → `/etc/systemd/journald.conf.d/50-earthx.conf`:

| Einstellung | Wert | Grund |
|---|---|---|
| `MaxRetentionSec` | `14day` | F10 = 1; gilt für das ganze Journal [P\*, `journald.conf.xml`] |
| `SystemMaxUse` | **`4G`** (Vorschlag, Otto: „Wert vorschlagen“) | knapp 1 % von `/` (~460 GiB). Heute halten die Container mit `local` höchstens 100 MB je Container, bei ~15 Containern 1,5 GB komprimiert [A]; 4 GiB lassen für 14 Tage rund 290 MB je Tag. Die 14 Tage sind eine Höchstfrist: Wird die Grenze früher erreicht, fallen die ältesten Zeilen früher weg, nie zu spät |
| `SystemKeepFree` | `20G` | das Journal wächst nie in die letzten 20 GiB; der Wächter warnt schon bei 40 GiB frei, die Sicherung braucht Platz für den Dump (M6-08) |
| `RateLimitBurst` | `100000` je 30 s | alle Container schreiben über `dockerd`, also zählt die Drosselung je Unit für alle zusammen (Vorgabe 10 000 [S]); im Betrieb nachsehen (`journalctl -u systemd-journald -g Suppressed`) |

Bestehende Container behalten ihren Treiber, bis sie neu erzeugt werden; der nächste Deploy erzeugt sie mit `journald` (`docs/betrieb.md` §13).

---

## 7. Secrets und Einstellungen

Alle unter `/etc/earthx/secrets`, Unterverzeichnis `monitoring/` (0700), Dateien 0600, Besitzer `earthx`. Die Herzschläge je eine Zeile `https://…`, **leer = aus**, damit die Plattform vor dem Konto beim Dienst startet und ein fehlender Herzschlag nie einen Deploy blockiert. Name der Datei immer `<name>_heartbeat_url`, wie S16, S17.

| # | Datei | Zweck | Liest | Leer erlaubt |
|---|---|---|---|---|
| S9a | `monitoring/watch_critical_heartbeat_url` | Check „kritisch“ des Wächters | `earthx-watch` | ja |
| S9b | `monitoring/watch_warning_heartbeat_url` | Check „Warnung“ des Wächters | `earthx-watch` | ja |
| S9c | `monitoring/harvest_heartbeat_url` | Haken für den Harvest-Lauf (M6-10: `earthx-heartbeat harvest start`, dann `ok` oder `fail --body …`) | `earthx-heartbeat` | ja |
| S9d | `monitoring/ntfy_topic` | Thema der Push-Nachrichten auf ntfy.sh, zufällig, 32 bis 64 Zeichen `A-Z a-z 0-9 _ -` (P2 = 1; mehr als 64 nimmt der Wächter nicht an [A]). Auf ntfy.sh ist ein Thema öffentlich, sein Name ist das Passwort [S, docs.ntfy.sh/terms, nach Otto]; darum ein Secret. Auf dem Server für den **Rückfallweg** (P11 = 1, §5.1) | `earthx-watch` | ja (Rückfallweg aus) |
| S9e | `monitoring/beszel_hub_key` (PR 2) | öffentlicher Schlüssel des Hubs (`ssh-ed25519 …`), den der Agent als einzigen annimmt (`KEY_FILE` [P\*, `environment-variables.md`]); kein Geheimnis, liegt aber als Wert des Servers neben den anderen. Über den Socket braucht der Agent weder `TOKEN` noch `HUB_URL` [A, im Bau zu prüfen] | Agent | ja, bis Beszel eingerichtet ist |
| S16, S17 | wie M6-08 | Sicherung, Restore-Test | M6-08 | ja |

**Meldungen** (P2 = 1, Otto): ohne Hostnamen, IPs und Pfade mit Kennungen. Der Wächter nennt nur Dienste, Einhängepunkte, Arrays, Geräte, Zahlen und das Ergebnis von `release.sh`; die Tests prüfen, dass weder Domain noch URL in Ausgabe, Body oder Befehlszeile stehen. Die Texte der Checks beim Dienst (Name, Beschreibung) setzt Otto ebenso ohne Namen des Servers.

- **Nicht auf dem Server:** Konto beim Dienst (S13, mit 2FA), Zugang der Push-App, Passwort des Beszel-Hubs (Passwortmanager; liegt gehasht in der Datenbank des Hubs im Volume).
- **`check-secrets.sh` (umgesetzt nach dem Merge von #491, P9 = 1):** S9a–S9d in `HOST_FILES` und in die Liste „leer erlaubt“, die Herzschläge in einer Liste `HEARTBEATS` zusammen mit S16, S17; Form der Herzschläge: leer oder eine Zeile `https://…` ohne Leerzeichen, `http://` abgelehnt; alle Herzschlag-URLs verschieden (ein Check für zwei Zwecke verdeckt einen Ausfall) [A]; S9d leer oder 32 bis 64 Zeichen `A-Z a-z 0-9 _ -`. `earthx-heartbeat` prüft die Form zusätzlich selbst und sendet nichts an eine falsche Adresse. Weil `release.sh` `check-secrets.sh` vor jedem Start aufruft, gehören die vier Dateien ab dem Merge zu den Voraussetzungen eines Deploys: `docs/betrieb.md` §10.4 Ü0 legt sie vor dem ersten Deploy leer an. S9e (Beszel) trägt PR 2 ein.
- **Rotation:** je URL beim Dienst neu erzeugen, Datei schreiben (§9.3 von `docs/betrieb.md`); Leck: falsche Pings könnten einen Ausfall verdecken, also drehen.
- **Einstellungen:** keine neuen. Schwellen sind Konstanten im Skript (Änderung per PR, nachvollziehbar); die Domain kommt aus `EARTHX_DOMAIN`.

---

## 8. Abnahme 9.1 Punkt 7 (Schritte für `docs/betrieb.md` §10.4)

Nach dem Go-Live der Überwachung (Konto, Checks, URLs, `check-secrets.sh` grün). Jeder Schritt erwartet **eine Mail und eine Push-Nachricht** bei Otto, danach die Entwarnung.

1. **Gestoppter Dienst:** als `earthx` `dc stop worker` (Jobs warten nur, Nutzer sehen nichts). Erwartet nach höchstens 5 min: Check „kritisch“ rot mit „service worker: exited“. Dann `dc start worker`; nach dem nächsten Lauf Entwarnung.
2. **Ausgebliebener Herzschlag:** `sudo systemctl stop earthx-watch.timer`. Erwartet nach Periode + Schonfrist (5 + 10 min): beide Checks des Wächters rot, ohne Body („down“, kein Signal mehr). Dann `sudo systemctl start earthx-watch.timer`.
3. **Fast volle Platte, gefahrlos (P8 = 1):** eine eigene `tmpfs` von 64 MiB, zu 95 % gefüllt, ein Lauf des Wächters mit `--extra-disk`; die echte Platte und die Plattform bleiben unberührt, die Datei liegt im RAM und ist mit `umount` weg:

   ```bash
   sudo mkdir -p /mnt/earthx-fill && sudo mount -t tmpfs -o size=64m earthx-fill /mnt/earthx-fill
   sudo fallocate -l 61m /mnt/earthx-fill/probe
   sudo -u earthx earthx-watch --extra-disk /mnt/earthx-fill; echo "exit $?"
   sudo umount /mnt/earthx-fill && sudo rmdir /mnt/earthx-fill
   ```

   Erwartet: `exit 1`, Check „kritisch“ rot mit „disk /mnt/earthx-fill: 95 % used“; der nächste Lauf des Timers (ohne `--extra-disk`) meldet Entwarnung.
4. **Zusätzlich, ohne Punkt 7:** den Check des Zertifikats sieht Otto im Journal (`ok cert: <n> days left`).
5. **Rückmeldung an M6-13:** Uhrzeit der drei Alarme und Entwarnungen (aus der Mail), `journalctl -t earthx-watch --since …` ohne Domain.

---

## 9. Tests (ohne Server, ohne Dienst)

`backend/tests/test_deploy_watch.py`: beide Skripte laufen echt, `docker`, `curl`, `openssl`, `journalctl` und `df` sind Attrappen auf dem `PATH`, die aus Dateien antworten und ihre Aufrufe mitschreiben; Pfade (`/proc/mdstat`, `history.log`, `/run/reboot-required`, Zustand, Sperre) über Umgebungsvariablen. Die Sperre ist ein echtes `flock(2)`, gelesen aus `/proc/locks`. Keine Verbindung ins Netz.

| Fall | erwartet |
|---|---|
| alles gut | Exit 0; Ping auf „kritisch“, dann auf „Warnung“; keine URL und keine Domain in Ausgabe oder Befehlszeilen |
| je kritischer Befund (Dienst `exited`, `restarting`, `unhealthy`, fehlt; `/health` 502; Platte 80 %, unter 40 GiB frei; Inodes 90 %; `checksum_failures` 1; ohne Prüfsummen; Prüfsummen aus; Zertifikat 9 Tage, nicht lesbar; Postgres antwortet nicht; Deploy mit jedem roten Ergebnis, Rückweg rot; `[U_]`; `(F)`) | Exit 1; `/fail` nur auf „kritisch“, mit dieser Zeile; „Warnung“ bekommt `ok` |
| Warnungen (Neustart 7 Tage; Takt 27 h; keine Zeile des Takts einen Tag nach dem ersten Deploy; Inodes 85 %; kein Array; Journal nicht lesbar) | Exit 3; `/fail` nur auf „Warnung“ |
| **Warnung offen, dann kritischer Befund** | beide `/fail`, „kritisch“ zuerst; der kritische Befund steht nur im Body von „kritisch“, die Warnung nur in „Warnung“ |
| „Warnung“ ausgeschaltet (Datei leer) | „kritisch“ wird trotzdem gesendet |
| Grenzfälle | 79 % ok; unter 40 GiB auf einem Dateisystem unter 100 GiB ok; `resync` ok; `probe-red` ok; Neustart 6 Tage ok; Takt ohne Zeile vor dem ersten Tag ok; Deploy wieder `ok` |
| Sperre exklusiv gehalten | Dienste nicht geprüft; nach 60 min Warnung; danach wieder geprüft; geteilt gehalten stört nicht; der Wächter ruft nie `flock` |
| Hardware-Ereignis | kritisch über mehrere Läufe, bis `ack hw`; Cursor geht weiter; die Seriennummer aus der Meldung von `smartd` steht nirgends |
| `--extra-disk` mit 95 % | Exit 1, Zeile mit dem Einhängepunkt |
| `--dry-run` | kein Signal |
| Dateien leer, Dienst antwortet nicht | kein Signal bzw. Zeile „not sent“, Exit nach Befund, kein Wert in der Ausgabe |
| falsche Argumente, Zustandsverzeichnis fehlt | Exit 2, keine Prüfung |
| Rückfallweg an ntfy.sh | kritisch und Dienst nicht erreicht → ein Post an ntfy.sh mit dem Body, Thema weder in Ausgabe noch Befehlszeile; innerhalb einer Stunde nicht noch einmal, danach wieder; gescheiterter Versuch wird im nächsten Lauf wiederholt; Dienst erreicht, nur Warnung oder kein Thema → nichts; Thema falsch geformt → nichts, Zeile im Journal |
| `earthx-heartbeat` | `http://`, Leerzeichen, `"`, ohne Schema → Exit 1 ohne Wert; `start`/`fail` hängen an; Body auf 10 000 Byte gekürzt; fehlende Datei = aus; falsche Argumente Exit 2 |
| Gleichlauf | Liste der Dienste = `unless-stopped` in `compose.prod.yaml`; `setup.sh` installiert Wächter, Helfer, Units, Drop-in und setzt `journald` in `daemon.json`; Unit als `earthx` mit `SuccessExitStatus=1 3`; Timer `*:2/5`; Container mit `journald`; `bash -n`, shellcheck, keine Adresse und kein Host in den neuen Dateien (bestehende Tests in `test_deploy_setup.py`) |

Dazu die vorhandenen Tests von `deploy/` (`test_deploy_setup.py`, `test_deploy_check_secrets.py`, `test_deploy_release.py`), `backend/tests/compose/`, `test_module_boundaries.py`, `ruff`, `lint-imports`. Kein Frontend.

Kein `local-check`-Block in PR 1: Der Wächter braucht den Server (RAID, Journal, Zertifikat, `/proc/locks` mit der Sperre); was er dort tut, prüft Otto beim Go-Live (`docs/betrieb.md` §10.4). Für PR 2 prüft höchstens ein Block, dass die Images von Beszel per Digest starten (`docker compose run --rm --no-deps`).

---

## 10. Kosten [S, vor dem Anlegen prüfen]

| Posten | €/Monat | Quelle |
|---|---|---|
| healthchecks.io Hobbyist | 0 | healthchecks.io/pricing (Treffer 01.12.2026) |
| Better Stack Free (1 Monitor) | 0 | betterstack.com/pricing (Treffer) |
| Push: ntfy-App mit ntfy.sh | 0 (ntfy Pro ~12 $ je Monat nur bei Bedarf) | P\*: ntfy-FAQ; S: Preis ntfy Pro, Drittseite |
| Push: Pushover | einmalig ~5 $ je Plattform | S: pushover.net/pricing (Treffer) |
| Beszel | 0 (MIT), läuft auf dem Server, ~0,4 GB unter den Grenzen aus §4.2 | P\*, §4.1 |

Bedingungen der Gratis-Tarife (Nutzung durch ein Projekt, das öffentlich läuft) prüft Otto vor dem Anlegen; reicht der Gratis-Tarif nicht, ist healthchecks.io Supporter 5 $ bzw. Business 20 $ je Monat der Rückweg [S].

---

## 11. Fragen an Otto

Fassung 1, beantwortet in §11a.

**P1 — Externer Dienst?**
1. **healthchecks.io** (Hobbyist, 0 $) für alle Herzschläge **plus Better Stack Free** nur für `/health` und das Zertifikat von außen; zwei Konten, beide 0 €. Bedingungen der Gratis-Tarife („personal projects“ bei Better Stack) prüft Otto vor dem Anlegen **(Empfehlung)**
2. Nur healthchecks.io: Zertifikat und `/health` prüft der Wächter vom Server; ein Ausfall des Servers fällt über den ausbleibenden Herzschlag auf; DNS- oder Routing-Fehler, die nur von außen sichtbar sind, nicht
3. Nur Better Stack Free (10 Monitore und Herzschläge zusammen, Push im Gratis-Tarif nicht belegt, Text bei `/fail` nicht belegt)
4. healthchecks.io Business (20 $ je Monat) statt Hobbyist, falls Otto den Gratis-Tarif für ein öffentliches Projekt nicht nutzen will; dazu 1 oder 2

**P2 — Push-Kanal (eingerichtet beim Dienst, nicht auf dem Server)?**
1. **ntfy-App** mit dem öffentlichen Server ntfy.sh, Thema mit zufälligem Namen (das Thema ist das Geheimnis); 0 €, Open Source, Nachrichten 12 h gespeichert, Betrieb auf einem Droplet bei DigitalOcean [P\*, ntfy-FAQ]; später selbst betreibbar **(Empfehlung)**
2. Pushover (einmalig ~5 $ je Plattform [S]; Notfall-Priorität wiederholt alle 5 min bis zur Quittung [P\*]; Sitz USA [S]); ob healthchecks.io es gehostet anbietet, ist S
3. Signal oder Telegram über healthchecks.io [P\* README, gehostet S]

**P3 — Zugang zu Beszel?**
1. **Nur über SSH-Tunnel** auf `127.0.0.1:8090`; keine Änderung an Proxy, DNS oder `setup.sh` **(Empfehlung)**
2. Eigene Subdomain hinter dem Proxy mit Basic Auth (DNS-Eintrag, eigenes Zertifikat, Block im `Caddyfile`, WebSocket); bequemer am Handy, aber öffentlich erreichbar
3. Beszel weglassen; nur der Wächter (weicht von F10 = 1 ab)

**P4 — Umfang von Beszel?**
1. **Ansicht und Verlauf**, Agent ohne S.M.A.R.T. und ohne zusätzliche Capabilities, keine Alarme in Beszel; alle Pflicht-Alarme über den Wächter **(Empfehlung)**
2. Wie 1, dazu Alarme in Beszel für CPU, RAM und Last über eine ntfy-URL (in der Oberfläche, nicht im Repo; Alarmtexte enthalten Log-Zeilen des Containers)
3. Agent mit S.M.A.R.T. und mdraid (`-alpine`, Geräte, `SYS_RAWIO`, `SYS_ADMIN`) und Alarmen in Beszel zusätzlich zum Wächter

**P5 — Takt?**
1. **Der Wächter prüft `earthx_schedule_run`** (letzter `health`-Lauf nicht älter als 26 h); kein Code und kein ausgehender Request aus dem `harvester` **(Empfehlung)**
2. Eigener Herzschlag aus dem Takt, den M6-10 baut (ein ausgehender Request aus dem `harvester` müsste über `gateway`, B8)

**P6 — Schwellen?**
1. **Platte ab 80 % belegt oder unter 40 GiB frei** (nur Dateisysteme über 100 GiB), Inodes ab 80 %; **Zertifikat unter 10 Tagen**; Neustart seit 7 Tagen ausstehend; Takt 26 h; Deploy-Sperre 60 min; Wächter-Herzschlag Periode 5 min, Schonfrist 10 min **(Empfehlung)**
2. Zweistufig: Warnung ab 80 %, Alarm ab 90 % (zwei Checks nötig, weil der Dienst keine Stufen kennt)
3. Andere Werte (bitte nennen)

**P7 — Logs mit 14 Tagen Frist (F10 = 1)?**
1. **Container-Logs ins Journal** (Treiber `journald`), Journal mit `MaxRetentionSec=14day`, `SystemMaxUse=4G`, `SystemKeepFree=20G`; Access-Log des Proxys bleibt Datei mit 7 Tagen **(Empfehlung)**
2. Container-Logs bleiben bei `local` (nur Größe, 100 MB je Container), nur das Journal bekommt die Frist; Abweichung von „übrige Logs 14 Tage“ als Vermerk in `adr/0042` §6.5
3. Wie 2, dazu ein täglicher Timer, der Container ohne Neustart seit 14 Tagen neu erzeugt (leert ihr Log; kurze Unterbrechung)

**P8 — Volle Platte für die Abnahme vortäuschen?**
1. **Eigene `tmpfs` von 64 MiB, zu 95 % gefüllt, ein Lauf mit `--extra-disk`** (§8); echte Platte und Plattform unberührt **(Empfehlung)**
2. Ein Lauf mit gesenkter Schwelle (`--disk-alarm-pct 1`) gegen die echte Wurzel; nichts wird geschrieben, aber die Schwelle ist künstlich
3. Echte Datei auf `/` bis über 80 % (`fallocate`); prüft auch Beszel, nimmt aber Platz, den Postgres und Sicherung brauchen

**P9 — Überschneidung mit M6-08 (#491, #492 offen) in `check-secrets.sh` und `docs/betrieb.md` §9?** M6-08 führt dort `HOST_FILES` und „leer erlaubt“ ein, genau was M6-09 braucht.
1. **PR 1 auf `main`; Wächter, Units, Logs, Tests sofort; die Zeilen in `check-secrets.sh` und §9.1 erst, wenn #491 gemergt ist** (dann `main` in den Branch, nur Einträge in die vorhandenen Listen) **(Empfehlung)**
2. PR 1 auf den Branch von #492 stapeln; Merge erst nach M6-08
3. Eigene Listen auf `main` jetzt; den Konflikt löst, wer als Zweiter merged

**P10 — Zuschnitt?**
1. **Zwei PRs:** PR 1 Wächter, Herzschläge, Secrets, Logs, Handbuch §10.4 und §13 (geschätzt ~350 Zeilen Code ohne Tests [A]); PR 2 Beszel (~120 Zeilen) **(Empfehlung)**
2. Ein PR mit getrennten Commits

## 11a. Antworten Otto (01.12.2026)

- **P1 = 1** mit Vermerk: healthchecks.io gibt den Business-Tarif Open-Source-Projekten kostenlos (Preisseite, FAQ), Ausweg bei mehr als 20 Checks (§3.3). Prüfauftrag: wie Better Stack `/health` hinter der Basic Auth erreicht. Ergebnis §3.3: Der Proxy nimmt `/health` seit M6-04 aus; keine Zugangsdaten im Monitor, keine im Repo.
- **P2 = 1** mit Auflage: Thema zufällig, mindestens 32 Zeichen, als Secret in der Liste und in `check-secrets.sh` (S9d, §7); Meldungen ohne Hostnamen, IPs, Pfade mit Kennungen. Begründung Otto: Themen auf ntfy.sh sind öffentlich, der Name ist das Passwort (docs.ntfy.sh/terms).
- **P3 = 1, P4 = 1, P5 = 1, P6 = 1.**
- **P7 = 1** mit Auflage: Obergrenze für das Journal; Vorschlag `SystemMaxUse=4G` mit `SystemKeepFree=20G` (§6).
- **P8 = 1, P9 = 1, P10 = 1.**
- **Kein einzelner Check:** zwei Checks im Wächter, „kritisch“ (Dienst gestoppt oder ungesund, Platte, `checksum_failures`, RAID/SMART, Zertifikat, Deploy rot) und „Warnung“ (Neustart > 7 Tage, Takt, Inodes knapp, solange unkritisch). Ein kritischer Befund darf nie hinter einer offenen Warnung verschwinden; Test dafür (§5.1, §9).

- **P11 = 1** (Otto, 01.12.2026): Rückfallweg an ntfy.sh, höchstens einmal je Stunde (§5.1). **Auslegungen** unten: von Otto bestätigt. **Wackel-Test** in `test_deploy_release.py` (Zufallstreffer zwischen einem Hex-Secret und einem Commit-Hash) deterministisch beheben, nur die Testdatei: erledigt, die Prüfung sucht jetzt den ganzen Wert und jeden Teil zwischen `:` und Leerzeichen.

**Auslegungen beim Bau (Claude, von Otto am 01.12.2026 bestätigt):** Inodes ab 80 % Warnung, ab 90 % kritisch; `/health` über den Proxy, „Postgres antwortet nicht“ und „Docker nicht erreichbar“ sind kritisch (Dienst ungesund); „Sperre 60 min exklusiv“, „kein Array“ und „Journal nicht lesbar“ sind Warnungen.

### P11 — Wofür liegt das ntfy-Thema (S9d) auf dem Server?

Die Push-Nachrichten schickt healthchecks.io an ntfy.sh; dort trägt Otto das Thema ein. Auf dem Server braucht es das Thema nur, wenn der Server selbst an ntfy.sh sendet. Das wäre ein neuer Weg vom Rechner nach außen, nicht aus einem Container; die Firewall des Rechners filtert nur eingehend [P, `host.nft`].

1. **Rückfallweg:** Scheitert das Signal „kritisch“ an healthchecks.io (kein Ping nach den Wiederholungen), schickt der Wächter dieselben Zeilen direkt an ntfy.sh, höchstens einmal je Stunde. Sonst geht alles über healthchecks.io **(Empfehlung)**
2. **Nur Ablage:** Das Thema liegt auf dem Server, damit es im Notfallpaket ist und `check-secrets.sh` die Form prüft; der Server sendet nie an ntfy.sh
3. **Zweiter Weg immer:** jeder neue kritische Befund geht direkt an ntfy.sh und an healthchecks.io (zwei Push-Nachrichten je Befund, auch neue Befunde bei schon rotem Check)

---

## 12. Reihenfolge

1. Dieser Plan im Draft-PR, Fragen P1–P10. ✔
2. Nach den Antworten: PR 1 (Wächter, Herzschläge, Logs, Handbuch §10.4, §13). ✔ Läufe nach §9.
3. Nach dem Merge von #491 (02.12.2026): `main` in PR 1 gemergt, Abschnitte des Handbuchs auf §10.4 und §13 verschoben (M6-08 und M6-11 belegen §10.2, §10.3, §11, §12); `check-secrets.sh` und `docs/betrieb.md` §9 mit S9a–S9d in PR 1, S9e in PR 2. ✔
4. PR 2 (Beszel): `deploy/monitoring/compose.yaml` (Digests aus §4.1, an der Registry nachgeprüft [M]: Image-Index `0.21.2` beider Images), Prüfung im Wächter, Tests, `docs/betrieb.md` §13.1, Schritt Ü7b. ✔
5. Nachträge: `adr/0042` §6.5, M6-Plan §5 M6-09 und §11 O11, Log-Zeile mit den Antworten. ✔ (mit PR 1)

## 13. Quellen

**Im Repo (P):** wie unter „Grundlage“.

**P\*:** `https://raw.githubusercontent.com/healthchecks/healthchecks/master/` `README.md`, `templates/docs/http_api.md`, `templates/docs/configuring_checks.md`, `templates/docs/configuring_notifications.md`, `templates/docs/introduction.md`, `templates/emails/alert-body-html.html` (gelesen 01.12.2026).

**P\* (Beszel, gelesen 01.12.2026):** `https://raw.githubusercontent.com/henrygd/beszel-docs/main/en/guide/` `what-is-beszel.md`, `security.md`, `environment-variables.md`, `parts/hub-docker-instructions.md`, `agent-installation.md`, `hub-installation.md`, `reverse-proxy.md`, `smart-data.md`, `systemd.md`, `heartbeat.md`, `user-accounts.md`, `notifications/index.md`, `notifications/ntfy.md`; `https://raw.githubusercontent.com/henrygd/beszel/main/internal/alerts/` `alerts_system.go`, `alerts_status.go`, `alerts_container.go`, `alerts.go`, `…/internal/hub/config/config.go`; `https://github.com/henrygd/beszel/releases/tag/v0.21.2`. **M:** Tags und Digests über `https://hub.docker.com/v2/repositories/henrygd/beszel{,-agent}/tags`.

**P\* (übrige):** Docker-Doku als Quelltext `https://raw.githubusercontent.com/docker/docs/main/content/manuals/engine/logging/drivers/local.md`, `…/journald.md`, `…/logging/configure.md`; `https://raw.githubusercontent.com/systemd/systemd/main/man/journald.conf.xml`; `https://raw.githubusercontent.com/postgres/postgres/REL_16_STABLE/doc/src/sgml/monitoring.sgml` (`checksum_failures`, NULL ohne Prüfsummen); ntfy `docs/faq.md`, `docs/privacy.md` im Repo `binwiederhier/ntfy`; READMEs von `netdata/netdata`, `nicolargo/glances`, `louislam/uptime-kuma`, `gotify/server`.

**S (Suchtreffer, Seiten selbst nicht abrufbar, 01.12.2026):** `https://pushover.net/pricing`, `https://toolradar.com/tools/ntfy/pricing`, `https://en.wikipedia.org/wiki/Monit`; `https://healthchecks.io/pricing`, `https://healthchecks.io/faq`, `https://slack.com/marketplace/A1PP4K7CG-healthchecksio`; `https://betterstack.com/pricing`, `https://betterstack.com/uptime/pricing`, `https://betterstack.com/community/comparisons/better-stack-vs-uptimerobot/`; `https://uptimerobot.com/pricing/`, `https://dev.to/velprove/uptimerobot-commercial-use-free-alternatives-for-business-sites-in-2026-5d75`, `https://dev.to/r0tten0x/uptimerobot-free-plan-in-2026-the-limits-thatll-actually-bite-you-445g`; `https://hyperping.com/pricing`, `https://european-alternatives.eu/product/hyperping`; `https://ohdear.app/pricing`; `https://updown.io/`.
