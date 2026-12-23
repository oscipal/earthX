# Betriebshandbuch

Wie der Server von EarthX eingerichtet, neu gestartet, aktualisiert und wiederhergestellt wird. Für eine Person ohne Vorwissen über diesen Server (`adr/0042` §2, Z1).

- **Stand:** 02.12.2026, M6-05, M6-06 (Secrets, §9, §10), M6-07 (Deploy, §4.1, §10.1), M6-11 (ausgehende Anfragen, §10.2, §11), M6-08 (Sicherung, §10.3, §12), M6-09 (Überwachung, §10.4, §13), M6-10 (Harvest-Lauf mit Git-Weg, §9, §10.5, §14), M6-16 PR 1 (Logs ohne Kennungen, §15) und M6-29 (Abuse-Meldung des Hosters, §16). Teile, die erst spätere Aufgaben bauen, sind mit ihrer Nummer markiert und werden dort ergänzt.
- **Grundlage:** `adr/0042`; `docs/plans/m6/m6-05-server-einrichten.md` (Installation, Prüfungen); `deploy/setup.sh`; `compose.prod.yaml`.
- **Nie hier:** Adressen, Hostnamen, die Domain, Schlüssel, Passwörter, Konto-IDs. Sie liegen bei Otto: `~\.ssh\config` (Alias `earthx`), Passwortmanager, Notfallpaket (§9.4).

Befehle mit `sudo` laufen als Admin in der SSH-Sitzung (`ssh earthx`). Befehle für Compose laufen als Dienstbenutzer; `dc` steht im Folgenden für Compose mit der Überlagerung, den Einstellungen und den ausgerollten Images:

```bash
sudo -u earthx bash --norc
dc() { docker compose --project-directory /srv/earthx/betrieb -f /srv/earthx/betrieb/docker-compose.yml -f /srv/earthx/betrieb/compose.prod.yaml --env-file /etc/earthx/secrets/compose.env --env-file /var/lib/earthx/release/current.env "$@"; }
export -f dc
```

`export -f` macht `dc` auch in `bash -c '…'` und unter `flock … bash -c` bekannt (§4.1, §10.1). Die Einstellungen (Domain, Bucket, `EARTHX_SECRETS_DIR`) stehen in `/etc/earthx/secrets/compose.env` (Otto, §9); die Images des laufenden Release in `/var/lib/earthx/release/current.env`, die nur `deploy/release.sh` schreibt (M6-07, §4.1). Die spätere Datei gewinnt. Ohne `current.env` (vor dem ersten Deploy) bricht jeder Befehl mit „required variable EARTHX_IMAGE_…“ ab. Die Secrets bindet `compose.prod.yaml` als Dateien ein (§9). Vor jedem Start prüft `deploy/check-secrets.sh` beides (§9.2).

---

## 1. Überblick

| Was | Wo | Besitzer |
|---|---|---|
| Hardware | Hetzner AX42-1, FSN1, 2 × NVMe im Software-RAID 1 (`/proc/mdstat`) | Robot (Hetzner) |
| Betriebssystem | Ubuntu LTS aus `installimage`, Zeitzone UTC | |
| Admin | ein Benutzer mit SSH-Schlüssel, Passwort nur für `sudo` und Konsole, Gruppen `sudo`, `earthx-ssh` | Otto |
| Dienstbenutzer `earthx` | besitzt Klone, Secrets, Ausgaben; in `docker` | |
| Klon Betrieb | `/srv/earthx/betrieb`, steht auf dem ausgerollten Commit von `main` (`release.sh` checkt ihn aus); von hier startet Compose | `earthx` |
| Releases | `/var/lib/earthx/release`: `current.env`, `previous.env`, `history.log`, `last.log`, `dumps/` (§4.1) | `earthx` |
| Klon Harvest | `/srv/earthx/harvest` (Branches des Harvest-Laufs, M6-10) | `earthx` |
| Secrets und Einstellungen | `/etc/earthx/secrets` (0700), Secrets 0600, `compose.env` 0640 (§9) | `earthx` |
| Ausgaben | `/var/lib/earthx/ausgaben` (Harvest-Läufe, Messungen) | `earthx` |
| Daten von Postgres | Docker-Volume `earthx_postgres-data` | Docker |
| Objekte | Hetzner Object Storage, FSN1 (nicht auf dem Server) | Anbieter |
| Sicherung | Scaleway mit Object Lock (M6-08) | Anbieter |

**Units von EarthX:**

| Unit | Aufgabe | Quelle im Repo |
|---|---|---|
| `earthx-firewall.service` | Firewall des Rechners, Tabelle `inet earthx` | `deploy/firewall/host.nft` |
| `earthx-docker-user.service` | Regeln der Kette `DOCKER-USER` nach jedem Start von Docker | `deploy/firewall/docker-user.sh` |
| `mdmonitor`, `smartmontools` | melden RAID- und Plattenereignisse ins Journal, Tag `earthx-hw` | `deploy/monitoring/hw-event.sh` |
| `earthx-reboot.timer` | täglich 04:00 UTC: Neustart, wenn ein Update ihn verlangt und niemand die Sperre `/run/lock/earthx.lock` hält | `deploy/maintenance/reboot-if-needed.sh` |
| `earthx-backup.timer` | täglich 01:15 UTC: Sicherung der Datenbank zu Scaleway, hält die Sperre geteilt (§12) | `deploy/backup/earthx-backup.sh` |
| `earthx-restore-test.timer` | erster Sonntag im Monat 05:15 UTC: Restore-Test der neuesten Sicherung in einem Wegwerf-Container (§12.3) | `deploy/backup/earthx-backup.sh` |
| `earthx-watch.timer` | alle 5 min: Wächter, meldet an den externen Dienst (§13) | `deploy/monitoring/watch.sh`, `heartbeat.sh` |
| `earthx-harvest.timer` | täglich 20:15 UTC: Harvest-Lauf im Klon Harvest, hält die Sperre geteilt (§14); `setup.sh` schaltet ihn ein; solange der Schlüssel der GitHub-App leer ist, überspringt systemd den Lauf (§10.5) | `deploy/harvest-cycle.sh` |
| `earthx-harvest-prune.timer` | täglich 03:15 UTC: löscht Ausgaben des Harvest-Laufs nach 90 Tagen (§14); `setup.sh` schaltet ihn ein, kein Secret nötig; `Persistent` | `deploy/harvest-prune.sh` |
| `systemd-journald` | Journal mit allen Logs, auch der Container: 14 Tage, höchstens 4 GiB | `deploy/monitoring/journald.conf` |

Ereignisse ansehen: `journalctl -t earthx-hw`; Wächter: `journalctl -t earthx-watch -n 40`; Harvest: `journalctl -t earthx-harvest -n 60`; gesperrte Verbindungen aus Containern: `journalctl -k -g earthx-egress-blocked`.

## 2. Einrichten

Ganz neu (neuer Server, Umzug, Totalverlust): `docs/plans/m6/m6-05-server-einrichten.md` §2 Schritt für Schritt, danach §5 (Prüfungen). Kurz:

1. Robot: Schlüssel `earthx-admin` hinterlegt, Robot-Firewall nach Plan §3.5 (falls gewählt), Rettungssystem aktiv.
2. Im Rettungssystem `/autosetup` schreiben, `installimage`, Neustart (Plan §2.3).
3. Als root: Admin mit `adduser` anlegen, Repo nach `/root/earthX-setup` klonen, `bash /root/earthX-setup/deploy/setup.sh --admin <admin>` (Plan §2.4).
4. In einem zweiten Fenster `ssh earthx` und `sudo -v`; erst dann die root-Sitzung schließen.
5. Prüfungen aus Plan §5; danach Secrets (M6-06), erster Deploy (M6-07) mit `SHOW data_checksums` = `on`.

**Wieder ausführen** nach einer Änderung unter `deploy/`, sobald der Deploy des Merges grün war (er hat den Klon schon auf den Commit gesetzt, `release.sh status`):

```bash
sudo bash /srv/earthx/betrieb/deploy/setup.sh --admin "$USER"
```

Vor dem ersten Deploy steht der Klon auf dem Stand von `setup.sh`; dann vorher `sudo -u earthx git -C /srv/earthx/betrieb fetch -q origin main && sudo -u earthx git -C /srv/earthx/betrieb checkout -q --detach origin/main`.

`setup.sh` ändert nur, was abweicht, und gibt je Schritt eine Zeile aus. Optionen: `--swap-gib <n>`, `--reboot-time HH:MM|off` (Vorgabe 04:00 UTC); bei jedem Lauf dieselben Werte angeben wie beim ersten.

## 3. Neustart

**Ganzer Server:**

```bash
sudo systemctl reboot
```

Danach dauert es einige Minuten, bis SSH antwortet (die Hardware startet neu). Dann prüfen:

```bash
systemctl --failed
systemctl is-active earthx-firewall earthx-docker-user docker
cat /proc/mdstat
```

Die Container starten von selbst (`restart: unless-stopped`, M6-03); `… ps` zeigt, ob alle gesund sind.

**Automatisch:** Verlangt ein Sicherheitsupdate einen Neustart (`/run/reboot-required`), startet `earthx-reboot.timer` den Server um 04:00 UTC neu, aber nur, wenn kein Harvest-Lauf und keine Sicherung die Sperre `/run/lock/earthx.lock` hält; sonst am nächsten Tag zur selben Zeit (Plan §3.6). Verschobene Neustarts: `journalctl -t earthx-reboot`. Wer läuft gerade: `sudo fuser -v /run/lock/earthx.lock`.

**Von Hand während eines Laufs:** erst das Ende des Harvest-Laufs bzw. der Sicherung abwarten (`fuser` wie oben), dann neu starten.

**Ein Dienst:** `… restart <dienst>` (z. B. `tiler`). Einmal-Dienste (`pgstac-migrate`, `catalog-load`) nicht neu starten, sie laufen mit dem Deploy (M6-07).

**Server hängt** (kein SSH, kein Ping): Robot → *Reset* → zuerst *Strg+Alt+Entf senden*, dann *Hardware-Reset*. Bleibt er weg: Konsole (§7.1) oder Support.

## 4. Update

| Was | Wie | Wann |
|---|---|---|
| Sicherheitsupdates von Ubuntu | automatisch (`unattended-upgrades`) | täglich |
| übrige Pakete, Docker | von Hand, unten | monatlich und bei Sicherheitsmeldungen von Docker |
| Plattform (Images) | Deploy aus `main` nach grüner CI (M6-07, §4.1); zurück mit `release.sh rollback` | mit jedem Merge |
| Identity-Provider Keycloak und Caddy (ab M6-17a) | PR von Dependabot mit Tag und Digest, dann wie die Plattform (§4.2) | je Fassung; kritische Lücken bei Keycloak binnen 7 Tagen |
| Einrichtung (`deploy/`) | `setup.sh` erneut (§2) | nach einem Merge unter `deploy/` |
| Ubuntu-Fassung | Neuinstallation nach §6, nicht `do-release-upgrade` | vor Ende des Supports |

**Von Hand:**

```bash
sudo apt-get update && sudo apt-get full-upgrade
docker version --format '{{.Server.Version}}'
[ -f /run/reboot-required ] && echo 'Neustart noetig'
```

Ein Update von Docker startet den Daemon neu; die Container laufen dabei weiter (`live-restore`). Danach `systemctl is-active earthx-docker-user` und `sudo iptables -S DOCKER-USER | tail -n1` (erwartet `-A DOCKER-USER -j DROP`). Bricht `earthx-docker-user` ab („does not jump to DOCKER-USER“), hat Docker das Firewall-Backend gewechselt: Docker auf die vorige Fassung zurück (`apt-get install docker-ce=<fassung> docker-ce-cli=<fassung>`) und eine Aufgabe dazu anlegen.

**Neuer Schlüssel des Docker-Repos:** `setup.sh` bricht mit „unexpected fingerprint“ ab. Fingerabdruck in der Doku von Docker prüfen, dann `DOCKER_KEY_FINGERPRINT` per PR ändern.

### 4.1 Deploy und Rückweg (M6-07)

**Weg:** Merge in `main` → CI grün → Workflow `Release` baut die fünf Images (`earthx-postgres`, `-app`, `-worker`, `-search`, `-frontend`; `-worker` seit A4) in GHCR, je mit Digest und Herkunftsbescheinigung → Job `deploy` (Umgebung `production`, nur mit Repo-Variable `EARTHX_DEPLOY=on`) ruft per SSH als `earthx` `deploy/release.sh` auf. Der Schlüssel darf nichts anderes (`command=` in `authorized_keys`, `ForceCommand` in `00-earthx.conf`).

**Frist der Dumps (M6-16 E6, L8 = 1):** Ein Dump ist eine vollständige, unverschlüsselte Kopie der Datenbank. `deploy/dump-prune.sh` löscht täglich jeden Dump, dessen Zeit im **Namen** mehr als **14 Tage** zurückliegt, und alle bis auf die **zwei** jüngsten; ein liegengebliebenes `.partial` geht nach derselben Frist. Es läuft am Timer von M6-22 (`earthx-harvest-prune.timer`, 03:15 UTC) vor `harvest-prune.sh` in derselben Unit, ohne eigene Unit; Ausgabe nur Anzahl und Größe, je Ordner eine Zeile (`Dumps (release): …`, `Dumps (keycloak): …`): `journalctl -t earthx-harvest-prune -n 5`. Ein Fehler beim Löschen macht die Unit `failed`, und der Schritt der Harvest-Ausgaben läuft an dem Tag nicht. Andere Namen, Links und Ordner bleiben. Die Dumps von Keycloak vor einem neuen Image (M6-17a F12) liegen im Unterordner `dumps/keycloak/`; ein zweiter Aufruf desselben Skripts mit `EARTHX_DUMPS=/var/lib/earthx/release/dumps/keycloak` in derselben Unit hält für sie dieselbe Frist (14 Tage, höchstens zwei). Fehlt der Ordner, ist das kein Fehler (`Ordner fehlt, nichts zu tun`). Nach dem Merge `setup.sh` erneut (Tabelle oben), damit die geänderte Unit installiert wird.

**Was `release.sh deploy` tut** (Plan `docs/plans/m6/m6-07-deployment.md` §3.3): Sperre der Releases und gemeinsame Sperre `/run/lock/earthx.lock` exklusiv für die ganze Dauer (wartet bis 30 min auf Harvest-Lauf oder Sicherung); Commit aus `main` auschecken, der den laufenden enthält (nur vorwärts); Images nur aus dem GHCR-Konto des Repos (Besitzer aus `origin` des Klons); `check-secrets.sh`; Images per Digest holen; Postgres starten, `SHOW data_checksums` = `on`; bei neuer Migration oder neuem pgstac vorher `pg_dump -Fc` nach `dumps/` (die letzten zwei bleiben, jeder höchstens 14 Tage, unten; ohne Dump kein Release); bei neuem Image von Keycloak ebenso ein Dump der Datenbank `keycloak` nach `dumps/keycloak/` (§4.2); ab M6-17a `auth-db` (Rolle und Datenbank `keycloak`, `deploy/auth/db.sh`); `pgstac-migrate`, `catalog-load`; `postgres api tiler worker harvester proxy auth` mit `up -d --wait` (`auth-db` und `auth` nur, wenn die Fassung `auth` kennt); `/health` durch den Proxy; bei Fehler zurück auf die Fassung davor. Über SSH (ins öffentliche Log des Workflows) gehen nur die eigenen Zeilen von `release.sh` und von `check-secrets.sh`; die Ausgabe von Docker, Compose, `pgstac-migrate` und `catalog-load` steht nur in `last.log` auf dem Server.

**Ausgang** (Exit-Code; derselbe im Job `deploy`):

| Code | Bedeutung | Was tun |
|---|---|---|
| 0 | ausgerollt | — |
| 1 | vor dem Tausch gescheitert (Secrets, Pull, Prüfsummen, Dump, Migration, Commit nicht aus `main` oder ohne den laufenden); die laufende Fassung ist unverändert | Grund in der Ausgabe; beheben, Job neu starten bzw. nächster Merge. Nach einer gescheiterten Migration: Schema prüfen (unten) |
| 2 | nach dem Tausch rot, zurück auf der Fassung davor | Grund in `last.log`; der Merge bleibt in `main`, ein Fix kommt als neuer Merge |
| 3 | rot ohne Rückweg (erster Deploy) oder der Rückweg scheiterte auch | unten, „Exit 3“ |
| 4 | belegt (anderer Release, Harvest-Lauf oder Sicherung) | Job später neu starten („Re-run failed jobs“) |
| 64 | falsche Worte | nichts geändert; Aufruf prüfen |

**Nachsehen** (als `earthx`):

```bash
/srv/earthx/betrieb/deploy/release.sh status
tail -n 20 /var/lib/earthx/release/history.log
less /var/lib/earthx/release/last.log
journalctl -t earthx-release --since today
```

**Zurück von Hand** auf die Fassung vor der laufenden (gleiche Sperren; prüft die Secrets mit deren Images; die Prüfsummen nicht, die Datenbank bleibt dieselbe; tauscht `current` und `previous`):

```bash
/srv/earthx/betrieb/deploy/release.sh rollback
```

Ein Deploy aus GitHub geht nur vorwärts: der Commit muss den laufenden enthalten. Ein Re-run eines alten Laufs oder der Commit eines gemergten Branches ohne die laufende Fassung wird mit Exit 1 abgelehnt; zurück geht es nur so.

**Exit 3:** `dc ps` zeigt, welcher Dienst nicht gesund ist; `dc logs --tail 100 <dienst>`. Lief vorher ein Release: `release.sh rollback` bzw., wenn auch das scheitert, Ursache beheben (z. B. Platte, Secrets) und den Job neu starten. Beim ersten Deploy gibt es keinen Rückweg: Ursache beheben, Job neu starten.

**Migrationen** gehen nicht zurück (`adr/0042` §6.2, Nachtrag M6-07): Images und Compose-Dateien schon, das Schema nicht. Eigene Migrationen sind additiv, ab 042 mit Rückweg in `backend/earthx/catalog/migrations/down/`. Rückweg in drei Stufen:

1. `release.sh rollback` (die vorige Fassung läuft auf dem neuen Schema, weil die Migration additiv ist);
2. nur wenn nötig das `down/`-Skript der Migration von Hand, in einer Transaktion: `dc exec -T postgres sh -c 'psql -X -1 -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < /srv/earthx/betrieb/backend/earthx/catalog/migrations/down/<nnn>_<name>.sql`;
3. letzter Rückweg: der Dump von vor der Migration (`release.sh` schreibt ihn nur; nicht am Server geprüft; die Zeit misst der Restore-Test von M6-08). Es gibt ihn nur 14 Tage lang (Frist unten); danach bleibt die Sicherung (§12.4). Während der ganzen Wiederherstellung die gemeinsame Sperre halten, damit kein Harvest-Lauf, keine Sicherung und kein Deploy dazwischenkommt:

   ```bash
   ls -l /var/lib/earthx/release/dumps/
   flock -x /run/lock/earthx.lock bash -c '
     dc stop api tiler worker harvester &&
     dc exec -T -u postgres postgres bash -c "$(cat /usr/local/lib/earthx/backup-pg-steps.sh)" pg-steps restore < /var/lib/earthx/release/dumps/<datei>.dump &&
     dc up -d --wait --no-deps api tiler worker harvester'
   ```

   `dc` muss dafür in der Shell definiert sein (oben, `export -f dc`). Der Schritt `restore` von `pg-steps.sh` (M6-08, §12.4) ist derselbe wie im Restore-Test: `pg_restore -f -` als SQL mit `--clean --if-exists --create`, `search_path` `pgstac, public` vor den Daten, ein Strom ohne `--jobs` (pgstac partitioniert, paralleles Restore scheitert dort, M6-Plan §4.4). `pg_restore` allein setzt `search_path` leer und geht nur durch einen Nebeneffekt: `postgis_topology`, das das PostGIS-Image in jeder Datenbank anlegt, stellt beim Einspielen den `search_path` wieder her; fehlt es, scheitert `pgstac.collections` mit `function st_makeenvelope(…) does not exist` (Plan `docs/plans/m6/m6-08-sicherung.md` §3a). `--create` legt die Datenbank neu an, mit ihren `ALTER DATABASE`-Einstellungen aus dem Dump; die Rollen bleiben, wie sie im Cluster sind. Darum müssen die Dienste mit Verbindung gestoppt sein. Nicht in einer Transaktion: Scheitert der Schritt, nennt er SQLSTATE, Objekt und Ursache (§12.3), und die Datenbank ist dann nicht vollständig. Dann denselben Befehl nach Behebung wiederholen oder aus der Sicherung wiederherstellen (§12.4). Was nach dem Dump geschrieben wurde, ist verloren (Harvest holt es nach).

**Herkunft eines Images prüfen** (M6 = 1: nicht auf dem Server; auf Ottos Rechner mit `gh`; Referenz aus `release.sh status`):

```bash
gh attestation verify oci://<referenz mit @sha256:…> --repo oscipal/earthX
```

### 4.2 Identity-Provider Keycloak (ab M6-17 PR 0; `adr/0043` §4.7, I1)

**Regel für Go-Live und Betrieb (Otto, 03.12.2026).** Ohne alle drei Punkte kein `EARTHX_ACCESS=accounts` (Stufe 2) und keine offene Registrierung (Stufe 3):

| Pflicht | Wie |
|---|---|
| Image per Digest gepinnt | Fassung und Digest in `compose.prod.yaml`, wie beim Proxy; nie ein Tag ohne Digest |
| Update-Weg über Renovate oder Dependabot | ein PR je neuer Fassung mit neuem Digest; Review, CI und Deploy wie jeder PR (§4.1). Eingerichtet in M6-17 PR 0 |
| kritische Sicherheitslücken binnen 7 Tagen gepatcht | Frist ab Veröffentlichung der Meldung; hohe mit dem nächsten Release. Gibt es binnen 7 Tagen keinen Patch: `/auth/` am Proxy sperren; bestehende Sitzungen der Plattform laufen weiter, neue Anmeldungen nicht (`adr/0043` §7.4) |

Otto abonniert die Sicherheitsmeldungen von Keycloak (§10, P8).

**Vor dem ersten Deploy mit `auth`:** `setup.sh` erneut (§2), damit Kette `EARTHX-AUTH`, Timer und Wächter stehen. Ohne die Statusdatei `/run/earthx-auth-egress` bricht `release.sh` vor jedem Pull ab („the firewall of Keycloak is not set“, Exit 1), weil Keycloak sonst unter den allgemeinen Regeln jede öffentliche Adresse erreichte.

Gebaut mit M6-17a (Plan `docs/plans/m6/m6-17a-idp-betrieb.md`): Dienst `auth` in `compose.prod.yaml` (Image von `quay.io`, Tag und Digest), eigene Datenbank `keycloak` mit Rolle `keycloak` (`deploy/auth/db.sh`), Realm `earthx` aus `deploy/auth/realm/` (nur beim ersten Start), Theme `earthx`, Blacklist aus SecLists (MIT). Bis `EARTHX_ACCESS=accounts` (M6-17b, M6-12) liegt `/auth/` wie alles hinter der Basic Auth; der Proxy lässt nur `/auth/realms/earthx/` und `/auth/resources/` durch, der Rest von `/auth/` (Admin-Konsole, Realm `master`, `/auth/.well-known/`) ist `404`.

**Update-Weg.** `.github/dependabot.yml` schaut täglich nach neuen Fassungen von Keycloak und Caddy in den Compose-Dateien (`/`, `deploy/auth`, `deploy/proxy`) und öffnet je Fassung einen PR mit neuem Tag und Digest. Ein Update eines Images kommt immer als ein PR über alle Ordner (Dependabot-Gruppe je Image); Digest-Wechsel bei gleicher Fassung (Neubau des Herstellers) sind gewollt, Merge bei grüner CI. Review: Release Notes von Keycloak auf Migrationen und geänderte Standards lesen; CI; Merge; Deploy wie §4.1. Ein Sprung über eine Hauptfassung (z. B. 26 → 27) erst nach dem Probebetrieb aus Plan §5 mit der neuen Fassung. Keycloak migriert sein Schema beim Start selbst und nicht zurück; eine ältere Fassung startet auf dem neuen Schema nicht. Darum vor jedem solchen Merge eine Sicherung von Hand (§12.2), und ein Update von Keycloak nie im selben Release mit anderen Änderungen (Dependabot macht je Fassung einen PR). **Dump vor jedem neuen Image** (Plan M6-17a §7a, F5 = 1): Unterscheidet sich das Image von `auth` in der neuen Fassung von dem der laufenden, schreibt `release.sh deploy` vor `auth-db` einen `pg_dump -Fc` der Datenbank `keycloak` in den eigenen Ordner `/var/lib/earthx/release/dumps/keycloak/`, Name `<zeitpunkt>_<commit>.dump` (`<commit>` = die neue Fassung; dasselbe Muster wie in `dumps/`); ohne Dump kein Release. Höchstens zwei solche Dumps und keiner älter als 14 Tage; sie zählen getrennt von den Dumps vor Migrationen (§4.1). Gelöscht wird bei jedem Deploy und, sobald M6-16 gebaut ist, täglich mit `deploy/dump-prune.sh` (L8; der Zeitpunkt im Namen gilt), für diesen Ordner mit `EARTHX_DUMPS=/var/lib/earthx/release/dumps/keycloak` (Plan M6-17a §7a, F12). Eine Datenbank `keycloak`, die es noch nicht gibt, braucht keinen Dump.

**CSP von `/auth/` bei einem Update (M6-34, `docs/plans/m6/m6-34-csp-auth.md` §3).** Der Proxy erzwingt unter `/auth/` eine eigene CSP mit Hashes fester Inline-Teile von Keycloak; sechs Templates liegen als Kopien im Theme `earthx`. Ein PR von Dependabot mit neuer Fassung von Keycloak ist darum **rot** (`backend/tests/test_deploy_auth_csp.py`: die Liste `deploy/auth/csp/inline.tsv` nennt die alte Fassung), auch bei einer Nebenfassung. Otto gibt einer Sitzung diesen Auftrag, `<n>` = Nummer des PR von Dependabot, `<fassung>` = neue Fassung:

```text
Aufgabe: Dependabot-PR <n> hebt Keycloak auf <fassung>; test_deploy_auth_csp.py ist rot. Zieh die CSP von /auth/ nach
(docs/plans/m6/m6-34-csp-auth.md §2.2, §3, §1.5; docs/betrieb.md §4.2), Stufe A mit Bericht, ohne neuen Plan:
1. Eigener Branch vom Branch des PR <n>, Draft-PR darauf.
2. Distribution <fassung> von GitHub laden (Release-Asset keycloak-<fassung>.tar.gz des Repos keycloak/keycloak), dann
   python deploy/auth/csp/inventory.py <entpackt>/lib/lib/main/org.keycloak.keycloak-themes-<fassung>.jar --write
3. git diff deploy/auth/csp/inline.tsv lesen: geänderte Templates (Zeilen file), Teile mit Entscheidung "?".
4. Jede Kopie O1-O6 unter deploy/auth/theme/earthx/login/, deren Original sich geändert hat: neues Original holen,
   Änderungen übernehmen; abweichend bleiben nur die Stellen aus Plan §2.2 und §1.5; Fassung und sha256 im Kopf nachziehen.
5. Neue oder geänderte Teile nach Plan §2.2 einordnen (fester Text: Hash; Wert je Sitzung, Anfrage, Domain oder
   Datenbank: Kopie), Spalte decision setzen; Hashes in inline.tsv (Zeilen hash) und im Snippet csp_auth des
   deploy/proxy/Caddyfile in der Reihenfolge H1, H2, ... nachziehen. Einen nur messbaren Hash (wie H4) aus der Meldung
   von Chrome in der Probe übernehmen.
6. Im Diff der Tags auch ansehen: services/src/main/java/org/keycloak/services/util/BrowserHistoryHelper.java
   (Skript für den Verlauf, Plan §1.5), services/src/main/java/org/keycloak/services/resources/ThemeResource.java
   (Weiterleitung fremder Tags, Import-Map mit 00000), theme/keycloak.v2/login/theme.properties.
7. Tests: pytest backend/tests/compose/test_proxy.py backend/tests/test_deploy_auth.py
   backend/tests/test_deploy_auth_csp.py; ruff check backend.
8. Im Bericht und im PR die Probe nennen: Otto checkt den Branch aus und startet nacheinander
   scripts/local-check.ps1 -Pr 573 -Name m6-34-probe-start, dann -Name m6-34-probe-passkey nach E7, dann
   -Name m6-34-probe-end, mit den Schritten E1-E17 aus Plan §7; Merge erst nach grüner Probe, Otto merged.
```

Die Probe liest die Blöcke aus dem gemergten Plan-PR (#573) von `main` und läuft mit dem Code des ausgecheckten Branches (`docs/lokale-pruefung.md`, „Gemergter PR“). **Operator und OTP (M6-34 F3 = 1):** Der Operator hält höchstens ein OTP-Gerät; zweiter Faktor sonst über den Security Key. Mit mehreren Geräten sperrt die CSP die Auswahl auf der OTP-Seite (Handler mit Kennung je Gerät), das Standardgerät geht weiter.

**Rückweg über ein Update von Keycloak.** `release.sh rollback` und der automatische Rückweg nach einem roten Deploy lassen `auth` auf seinem neuen Image (Zeile `auth stays on its image: no way back over a migration of Keycloak`); nur die Plattform geht zurück. Ist das Update fehlerhaft: **Image zurück plus den Dump von davor einspielen**, in dieser Reihenfolge:

1. Den Dump wählen: der jüngste `<zeitpunkt>_<commit des Updates>.dump` im Ordner `dumps/keycloak/` (dort nur Dumps von Keycloak, höchstens zwei, keiner älter als 14 Tage).

   ```bash
   ls -l /var/lib/earthx/release/dumps/keycloak/
   ```

2. Keycloak stoppen und den Dump unter der gemeinsamen Sperre einspielen (dieselbe Stufe `restore` wie §4.1, Rückweg Stufe 3; `--create` legt `keycloak` neu an, darum darf nichts verbunden sein):

   ```bash
   flock -x /run/lock/earthx.lock bash -c '
     dc stop auth &&
     dc exec -T -u postgres -e PGDATABASE=keycloak postgres bash -c "$(cat /usr/local/lib/earthx/backup-pg-steps.sh)" pg-steps restore < /var/lib/earthx/release/dumps/keycloak/<datei>.dump'
   ```

   `auth` bleibt gestoppt; Anmeldungen gehen bis Schritt 3 nicht, die Plattform läuft weiter.
3. Das alte Image zurück: den Commit des Dependabot-PR per Revert-PR zurücknehmen, CI, Merge, Deploy wie §4.1. Der Deploy schreibt wieder einen Dump (jetzt des alten Schemas) und startet `auth` mit dem alten Image.

Was nach dem Dump in Keycloak geschrieben wurde (Konten, Passwörter, Faktoren), ist verloren. Nicht in umgekehrter Reihenfolge: Ein Deploy des alten Images vor dem Einspielen startet das alte Keycloak auf dem neuen Schema und endet rot.

**Notweg ohne Patch** (kritische Lücke, nach 7 Tagen kein Patch): PR, der im `Caddyfile` den Block `handle @auth_public` durch `respond 404` ersetzt; Merge und Deploy wie §4.1. Neue Anmeldungen gehen nicht mehr, bestehende Sitzungen der Plattform laufen weiter (`adr/0043` §7.4). `dc stop auth` wirkt schneller, ist aber nur bis zum nächsten Deploy von Dauer.

**Admin-Zugang (K6 = 1).** Die Admin-Konsole und der Realm `master` sind von außen nie erreichbar; Keycloak lauscht für den Admin nur auf `127.0.0.1:18081` des Servers. Von Ottos Rechner:

```bash
ssh -N -L 18081:127.0.0.1:18081 earthx
```

Dann im Browser `http://localhost:18081/auth/admin/`. Der Bootstrap-Admin (`bootstrap-admin`, Passwort S19) gilt nur bis zum dauerhaften Admin mit zweitem Faktor (P8); danach wird er gelöscht. S19 bleibt als Datei liegen, Keycloak liest sie nach dem ersten Start nicht mehr.

**Realm ändern (K5 = 1).** Der Import läuft nur beim ersten Start; eine spätere Änderung an `deploy/auth/realm/earthx-realm.json` wirkt auf dem Server nicht von selbst. Darum kommt jede Änderung als PR mit beidem: der geänderten Datei (für einen Neuaufbau) und dem `kcadm`-Schritt, der sie auf dem laufenden Realm nachzieht. Nach dem Deploy, in der Shell aus §9.3:

```bash
dc exec auth /opt/keycloak/bin/kcadm.sh config credentials --config /tmp/kcadm.config --server http://localhost:8080/auth --realm master --user <admin>
dc exec auth /opt/keycloak/bin/kcadm.sh update realms/earthx --config /tmp/kcadm.config -s '<feld>=<wert>'
dc exec auth rm -f /tmp/kcadm.config
```

`kcadm` fragt das Passwort verdeckt ab; es steht nie in einer Befehlszeile. Offen (prüft P8): Ob `kcadm` sich mit dem dauerhaften Admin samt zweitem Faktor noch anmelden kann; die Anmeldung über die Befehlszeile fragt keinen Code ab [S]. Geht es nicht, macht Otto denselben Schritt in der Admin-Konsole über den Tunnel; der `kcadm`-Schritt im PR beschreibt dann, was zu ändern ist.

**Realm-Schritt von M6-37** (P8.11b): sperrt „Forgot password?“ für Operatoren auf einem schon importierten Realm. Ohne ihn genügt das Postfach eines Operators, um sich ohne zweiten Faktor anzumelden. In der Shell aus §9.3, nach dem Deploy mit M6-37:

```bash
dc exec auth /opt/keycloak/bin/kcadm.sh config credentials --config /tmp/kcadm.config --server http://localhost:8080/auth --realm master --user <admin>
dc exec -T auth bash -s < /srv/earthx/betrieb/deploy/auth/reset-flow.sh
dc exec auth rm -f /tmp/kcadm.config
```

Erwartet: `reset flow: built and bound` (rund 30 s), bei einem zweiten Lauf `reset flow: already bound, as expected`. Jede andere Zeile heißt: nicht umgestellt, der alte Ablauf gilt weiter; den Befehl wiederholen. Rückweg (öffnet die Lücke wieder): `update realms/earthx … -s 'resetCredentialsFlow=reset credentials'` wie oben. Geht `kcadm` nicht (P8.4), in der Admin-Konsole [A]: *Authentication → reset credentials → Duplicate flow* als `earthx reset credentials`; darin nach „Send Reset Email“ einen Unterablauf `earthx operator reset` (*Conditional*) mit „Condition - user role“ (Rolle `operator`) und „Deny access“, beide *Required*; dann *Bind flow → Reset credentials flow*.

**Operatoren: einrichten und zurücksetzen (M6-37).** Nur per Mail aus der Admin-Konsole (Tunnel wie oben, Realm `earthx`; braucht P8.7). Der Link richtet ein, meldet aber niemanden an, und endet mit „Account updated“; bricht man ab, geht derselbe Link bis zum Ablauf noch einmal. Bis Stufe `accounts` fragt der Link zuerst nach der Basic Auth.

| Fall | In der Admin-Konsole | Danach |
|---|---|---|
| **Neuer Operator** | *Users → Create user*: E-Mail, *Email verified* an, keine *Required user actions*; *Role mapping → Assign role → operator*. **Kein** Passwort setzen. Dann *Credentials → Credential Reset*: *Update Password* und *Webauthn Register* (oder *Configure OTP*), *Expires In* 1 Stunde, *Send Email* | Link öffnen, Passwort setzen, Key anlegen; dann anmelden: Passwort und Key |
| **Bestehendes Konto wird Operator** | erst *Sessions → Logout all sessions* und die Rolle geben, dann die Mail wie oben, ohne *Update Password*, falls das Passwort bleibt | wie oben |
| **Passwort vergessen** | *Credential Reset* nur mit *Update Password* | anmelden mit neuem Passwort und dem vorhandenen Faktor |
| **Key oder OTP verloren** | unter *Credentials* den verlorenen Faktor löschen, dann *Credential Reset* mit *Webauthn Register* (oder *Configure OTP*) | bis der neue Faktor steht, geht keine Anmeldung |

Wer als Operator „Forgot password?“ nimmt, bekommt die Mail „Reset password“; ihr Link endet bei jedem Öffnen mit „Access denied“. Jedes Öffnen zählt als Fehlversuch; nach zehn (oder zwei binnen einer Sekunde) ist die Anmeldung mit Passwort 1 bis 15 min gesperrt, aufheben mit *Users → Unlock all users*. Die Mail zum Einrichten heißt **„Update Your Account“**, ihr Link geht auch danach und beginnt mit „Perform the following action(s)“. „We are sorry… Invalid username or password“ nach dem richtigen Passwort heißt: Das Konto hat die Rolle, aber keinen Faktor; dann die Mail mit *Webauthn Register* schicken.

**Ausgang nur zum Relay (I13, K3 = 1).** Keycloak hat zwei Netze: `auth` (intern, ohne Weg nach außen) und `auth-out` (Bridge `br-earthx-kc`). Die Kette `EARTHX-AUTH` (aus `DOCKER-USER`, vor allen anderen Regeln) lässt von dort nur TCP 587 zu den Adressen von `EARTHX_SMTP_HOST` hinaus und, solange davon eine erlaubt ist, UDP und TCP 53 zu den Resolvern des Servers (KLAERUNGEN B8, Nachtrag 05.12.2026, F4): Keycloak findet das Relay über das DNS von Docker, das aus dem Netz von Keycloak fragt. Die Resolver liest das Skript wie Docker aus `/etc/resolv.conf`, hinter dem Stub `127.0.0.53` von systemd-resolved aus `/run/systemd/resolve/resolv.conf`; nur öffentliche IPv4-Adressen, nie aus dem Repo. Alles andere wird geloggt und abgewiesen. `earthx-docker-user` löst den Host beim Start von Docker auf und liest die Resolver, `earthx-auth-egress.timer` alle 15 min; neue Freigaben kommen zuerst dazu, alte gehen danach. Leerer oder nicht auflösbarer Host: keine Erlaubnis (auch kein DNS), keine Mail, der Rest läuft. Kein Lauf nennt den Host, einen Resolver oder eine Adresse.

```bash
sudo iptables -S EARTHX-AUTH
cat /run/earthx-auth-egress
systemctl list-timers earthx-auth-egress.timer
journalctl -t earthx-auth-egress -n 5 --no-pager
journalctl -q -k -g earthx-auth-blocked --since today | wc -l
```

Erwartet: die Kette endet mit `-j EARTHX-AUTH-BLOCKED`, darüber je Adresse des Relays eine Zeile `--dport 587 … -j RETURN` und je Resolver zwei Zeilen `-p udp`/`-p tcp … --dport 53 … -j RETURN` (ohne Relay keine); die Statusdatei `relay=set|unset`, `allowed=<zahl>` und `resolvers=<zahl>`, nicht älter als 15 min; keine Zeile `earthx-auth-blocked`. Jede solche Zeile heißt: Keycloak wollte woandershin als zum Relay; den Zeitpunkt mit `dc logs --since … auth` vergleichen, die Kernel-Zeilen (enthalten Adressen) nicht weitergeben. Nach einem Wechsel des Relays oder der Resolver des Servers: `compose.env` bzw. die Resolver ändern, dann `sudo systemctl start earthx-auth-egress.service`.

**Port 587 der übrigen Container (I15, M6-17b §4.4a).** `identity.mailer` in `api` schickt die Mails der App über dasselbe Relay. Die Kette `EARTHX-SMTP` (aus `DOCKER-USER`, nach `EARTHX-AUTH` und vor den übrigen Regeln der Netze) lässt TCP 587 aus jedem Netz der Container nur zu denselben Adressen des Relays hinaus; über IPv6 gar nicht. Sie gilt für alle Container, weil das Netz von `api` sie nicht von ihren Nachbarn unterscheidet; kein anderer Dienst schickt Mail. Andere Ports bleiben unberührt. Liste, Nachführung und Statusdatei sind dieselben wie oben (`allowed` zählt beide Ketten).

```bash
sudo iptables -S EARTHX-SMTP
journalctl -q -k -g earthx-smtp-blocked --since today | wc -l
```

Erwartet: dieselben Zeilen `--dport 587 … -j RETURN` wie in `EARTHX-AUTH`, keine für Port 53, am Ende `-j EARTHX-SMTP-BLOCKED`; keine Zeile `earthx-smtp-blocked`. Jede solche Zeile heißt: ein Container wollte auf Port 587 woandershin; mit `dc logs --since … api` vergleichen, die Kernel-Zeilen nicht weitergeben. Fehlt die Kette (Server vor M6-17b PR 2), bricht `earthx-auth-egress.service` mit „EARTHX-SMTP is missing“ ab: `sudo deploy/setup.sh` erneut (idempotent, P8.15).

**Nach einem Rückweg auf eine Fassung vor M6-17a** (`release.sh rollback`): `release.sh` startet `auth` nur, wenn die Fassung den Dienst kennt; ein schon laufender Container `auth` bleibt aber stehen und läuft weiter. Er verliert seine Datenbank, sobald die alte Fassung `postgres` ohne das Netz `auth` neu erzeugt, und der Wächter (aus `setup.sh`, kennt `auth`) meldet ihn kritisch. Darum `docker rm -f earthx-auth-1`; der Wächter meldet dann `service auth: no container` bis zum nächsten Deploy mit `auth`, das ist erwartet. Die Datenbank `keycloak` bleibt.

**Wiederherstellen der Datenbank `keycloak`:** §12.4. Danach legt der nächste Deploy (Schritt `auth-db`) das Passwort der Rolle aus S18 neu an; `globals.sql` der Sicherung enthält keine Passwörter.

### 4.3 Konten in `api` (ab M6-17b; `adr/0043` §7, Plan `docs/plans/m6/m6-17b-konten-backend.md`)

`api` ist Backend for Frontend: Anmeldung über Keycloak, danach eine eigene Sitzung im Cookie `__Host-earthx-session` (in Postgres nur ihr Hash, Schema `identity`, Rolle `earthx_identity` mit S24). Routen unter `/account`; der Proxy leitet sie an `api` und antwortet für die Konto-Konsole von Keycloak (`/auth/realms/earthx/account…`) mit `404` (A7).

**Schalter in `compose.env`** (`check-secrets.sh` prüft die Form):

| Einstellung | Werte | Wirkung |
|---|---|---|
| `EARTHX_ACCESS` | leer oder `locked`; `accounts` | `locked`: jede Route unter `/account` `404`, keine Aufräumrunde, Basic Auth vor allem außer `/health` und `/about/crawler` (Stand vor M6-17b). `accounts`: Anmelden und Konto-Seite, braucht S21 und S22; der Proxy lässt `/processing`, `/aoi/upload` und `/auth/` ohne Basic Auth durch, dort verlangt `api` eine Sitzung (Jobs am Konto, M6-17b PR 2); Karte, Katalog und Kacheln bleiben hinter der Basic Auth. Ein anderer Wert lässt den Proxy nicht starten. `public` baut M6-12 Teil B |
| `EARTHX_ACCOUNTS` | `sub` von Keycloak (UUID), mit Komma, ohne Leerzeichen | nur diese Konten dürfen sich anmelden (Stufe 2, `adr/0043` §5.2); die `sub` steht in der Admin-Konsole unter *Users → <Konto> → Details → ID* |
| `EARTHX_SIGNUP` | leer; `open` | `open`: jedes bestätigte Konto (Stufe 3); nur nach Ottos Schritt aus `adr/0043` §5.2 |
| `EARTHX_TERMS_VERSION` | leer; Fassung der Nutzungsbedingungen, z. B. `2027-01` (1–32 Zeichen aus Buchstaben, Ziffern, `.`, `-`, `_`) | leer: niemand wird gefragt (Stand bis M6-12 Teil B). Gesetzt: Jedes Konto stimmt dieser Fassung im Dialog der Oberfläche zu, bevor es Jobs startet, schätzt, einen Permalink anlegt oder eine AOI hochlädt (sonst `403`); eine neue Fassung fragt erneut (M6-18 §2.7, `adr/0043` T4). Erst setzen, wenn `/terms` den Text zeigt |
| `EARTHX_OPERATORS` | wie `EARTHX_ACCOUNTS` | Rolle `operator` nur mit Eintrag hier **und** Realm-Rolle `operator` in Keycloak (A6) |
| `EARTHX_IDENTITY_SMTP_USER` | Benutzer des eigenen Zugangs am Relay; leer = keine Mail | mit S25: Hinweis an die alte Adresse und Vorwarnung vor dem Löschen ruhender Konten (I15); ohne Mail wird kein ruhendes Konto gelöscht |

Nach jeder Änderung: `check-secrets.sh`, dann `dc up -d --force-recreate api` (oder ein Release); nach einer Änderung von `EARTHX_ACCESS` auch `proxy`.

**Realm-Schritte von M6-17b** (P8.11; K5 wie in §4.2: die Datei im Repo ist geändert, auf dem laufenden Realm zieht sie dieser Schritt nach). In der Shell aus §9.3, `<id>` ist die Ausgabe des dritten Befehls:

```bash
dc exec auth /opt/keycloak/bin/kcadm.sh config credentials --config /tmp/kcadm.config --server http://localhost:8080/auth --realm master --user <admin>
dc exec auth /opt/keycloak/bin/kcadm.sh update realms/earthx --config /tmp/kcadm.config -s eventsEnabled=true -s 'enabledEventTypes=["UPDATE_EMAIL"]' -s eventsExpiration=604800 -s 'eventsListeners=[]' -s 'passwordPolicy=length(12) and notUsername and notEmail and passwordBlacklist(xato-net-1000000-min12.txt) and hashAlgorithm(argon2)'
dc exec auth /opt/keycloak/bin/kcadm.sh get clients --config /tmp/kcadm.config -r earthx -q clientId=earthx-api --fields id
dc exec auth /opt/keycloak/bin/kcadm.sh create clients/<id>/protocol-mappers/models --config /tmp/kcadm.config -r earthx -s 'name=earthx roles' -s protocol=openid-connect -s protocolMapper=oidc-usermodel-realm-role-mapper -s 'config."claim.name"=earthx_roles' -s 'config."jsonType.label"=String' -s config.multivalued=true -s 'config."id.token.claim"=true' -s 'config."access.token.claim"=false' -s 'config."userinfo.token.claim"=false' -s 'config."introspection.token.claim"=false'
dc exec auth /opt/keycloak/bin/kcadm.sh add-roles --config /tmp/kcadm.config -r earthx --uusername service-account-earthx-admin-api --cclientid realm-management --rolename view-events
dc exec auth /opt/keycloak/bin/kcadm.sh get realms/earthx --config /tmp/kcadm.config --fields eventsEnabled,enabledEventTypes,eventsExpiration,eventsListeners,passwordPolicy
dc exec auth rm -f /tmp/kcadm.config
```

Erwartet zuletzt: `eventsEnabled` `true`, nur `UPDATE_EMAIL`, `604800` (7 Tage: so lange hält Keycloak alte und neue Adresse für den Hinweis an die alte), keine Listener (kein Ereignis im Log von Keycloak), die Policy mit `xato-net-1000000-min12.txt`. Danach kann `deploy/auth/blacklist/10k-most-common.txt` mit einem späteren PR gehen.

**Zugang des Dienstkontos zur Admin-API** (P8.11a, M6-35; K5 wie oben: die Realm-Datei hat es ab M6-35, ein schon importierter Realm braucht diesen Schritt). Keycloak 26.8 prüft bei jedem Aufruf der Admin-API Audience und Scope des Tokens; ohne den Client-Scope `kc-admin-api` endet jeder Aufruf von `api` mit `401`, und `GET /account` antwortet `503` (in der Gesamtprobe gefunden, mit 26.8.3 gemessen). Zugleich geht „Full scope allowed“ aus (in Keycloak abgekündigt), das Token trägt dann nur die drei Rollen des Dienstkontos. In der Shell aus §9.3; `<client>`, `<rm>` und `<scope>` sind die Ausgaben des zweiten, dritten und vierten Befehls (`<scope>`: die `id` der Zeile mit `name` `kc-admin-api`):

```bash
dc exec auth /opt/keycloak/bin/kcadm.sh config credentials --config /tmp/kcadm.config --server http://localhost:8080/auth --realm master --user <admin>
dc exec auth /opt/keycloak/bin/kcadm.sh get clients --config /tmp/kcadm.config -r earthx -q clientId=earthx-admin-api --fields id
dc exec auth /opt/keycloak/bin/kcadm.sh get clients --config /tmp/kcadm.config -r earthx -q clientId=realm-management --fields id
dc exec auth /opt/keycloak/bin/kcadm.sh get client-scopes --config /tmp/kcadm.config -r earthx --fields id,name
dc exec auth /opt/keycloak/bin/kcadm.sh update clients/<client>/default-client-scopes/<scope> --config /tmp/kcadm.config -r earthx
printf '[{"name":"manage-users"},{"name":"view-users"},{"name":"view-events"}]' | dc exec -T auth /opt/keycloak/bin/kcadm.sh create clients/<client>/scope-mappings/clients/<rm> --config /tmp/kcadm.config -r earthx -f -
dc exec auth /opt/keycloak/bin/kcadm.sh update clients/<client> --config /tmp/kcadm.config -r earthx -s fullScopeAllowed=false
dc exec auth /opt/keycloak/bin/kcadm.sh get clients/<client> --config /tmp/kcadm.config -r earthx --fields fullScopeAllowed,defaultClientScopes
dc exec auth /opt/keycloak/bin/kcadm.sh get clients/<client>/scope-mappings/clients/<rm> --config /tmp/kcadm.config -r earthx --fields name
dc exec auth rm -f /tmp/kcadm.config
```

Erwartet zuletzt: `fullScopeAllowed` `false`, `kc-admin-api` unter `defaultClientScopes`, als Scope genau `manage-users`, `view-users`, `view-events`. Die Reihenfolge hält den Zugang durchgehend: erst Scope und Rollen, dann „Full scope“ aus. Die übrigen Standard-Scopes des Clients dürfen bleiben. Rückweg: `fullScopeAllowed=true`; der Scope `kc-admin-api` bleibt (ohne ihn geht die Admin-API nicht). Danach zeigt `GET /account` angemeldet `200` (P8.13); `dc exec -T api python -m earthx.api.account_sweep` ohne `idp_failed`.

**Aufräumrunde.** Läuft in `api` unter `accounts`: alle 5 min abgelaufene Login-Vorgänge (spätestens 15 min nach dem Start eines nie abgeschlossenen Logins weg) und die Hinweise an alte Adressen, einmal am Tag abgelaufene Sitzungen, Audit älter als 90 Tage, unbestätigte Konten nach 7 Tagen, ruhende Konten nach 730 Tagen (Vorwarnung 30 Tage vorher, ohne Mail keine Löschung) und offene Löschungen. Eine Sperre in Postgres hält parallele Runden auseinander. Von Hand: `dc exec -T api python -m earthx.api.account_sweep`; Ausgabe sind Zähler wie `expired_sessions`, `deleted_again`, `idp_failed`, `mail_failed` als JSON, nie Kennungen oder Adressen. `idp_failed` oder `mail_failed` über mehrere Tage: Keycloak bzw. Relay prüfen (§4.2).

**Grenzen je Konto** (M6-17b PR 2, `adr/0043` §6.2, §6.3). Werte stehen nur in der einen Zeile von `earthx_account_limits`, nicht im Code; `api` liest sie bei jeder Prüfung, ein Neustart ist nicht nötig. Ein Operator hat keine (die Grenze je Host der Queue gilt weiter).

| Spalte | Start | Bedeutung |
|---|---|---|
| `running` | 1 | laufende Läufe je Konto (die Queue nimmt keinen weiteren auf) |
| `waiting` | 3 | wartende Jobs je Konto beim Annehmen eines neuen |
| `daily_slot_seconds` | 3600 | Rechenzeit seit 00:00 UTC, Sekunden |
| `window_slot_seconds`, `window_days` | 36000, 30 | Rechenzeit im Fenster |
| `result_bytes` | 10 GB | Größe der nicht abgelaufenen Ergebnisse |
| `egress_bytes` | 50 GB | ausgestellte Downloads im Fenster |
| `permalinks` | 50 | aktive Permalinks |

Lesen und ändern (Beispiel: zwei wartende Jobs); jeder Wert muss größer als 0 sein, `waiting` darf 0 sein:

```bash
echo 'SELECT * FROM public.earthx_account_limits;' | dc exec -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
echo 'UPDATE public.earthx_account_limits SET waiting = 2;' | dc exec -T postgres sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Rechenzeit zählt die Wanduhr der Datenbank, ein Versuch aber höchstens `max_seconds` seines Laufs (M6-36): Ruht der Rechner oder die VM mitten im Lauf, kostet das Konto höchstens diese Grenze, und der Lauf beginnt nach dem Aufwachen neu (`lease_lost`). Eine Ablehnung ist `429` mit Grund und, wo bekannt, dem Zeitpunkt; den Verbrauch zeigt `GET /account` unter `usage`. Die Zeilen der Downloads (`earthx_egress`) löscht der stündliche Aufräumer nach 30 Tagen.

**Rückweg:** `EARTHX_ACCESS=locked`, Release (P8, Rückweg). Konten, Sitzungen und die Löschliste bleiben; niemand wird mehr angenommen. Jobs behalten ihren Eigentümer, sind aber für alle hinter der Basic Auth wieder über die Kennung lesbar.

## 5. RAID und Platten

**Zustand:** `cat /proc/mdstat` zeigt je Array `[UU]`; `[U_]` oder `[_U]` heißt: ein Spiegel fehlt. `sudo smartctl -H /dev/nvme0` (bzw. `nvme1`) muss `PASSED` zeigen. Monatlich prüft `mdcheck` die Spiegel; Fehler stehen im Journal (`earthx-hw`). Der Wächter meldet ein unvollständiges Array und jedes Ereignis als kritisch, ein Ereignis so lange, bis es quittiert ist (§13).

**Eine Platte fällt aus** (Ablauf nach Hetzner, „Exchanging hard disks in a Software-RAID“ [S]; vor dem Tausch die aktuelle Seite lesen):

1. Defekte Platte bestimmen: `cat /proc/mdstat`, `sudo smartctl -a /dev/nvmeX`. Seriennummern beider Platten notieren (`sudo smartctl -i /dev/nvme0`, `… nvme1`).
2. Ihre Partitionen aus allen Arrays nehmen: je Array `sudo mdadm /dev/mdN --fail /dev/nvmeXn1pK --remove /dev/nvmeXn1pK`.
3. Robot → *Support* → Plattentausch, mit der Seriennummer der **defekten** und der **intakten** Platte. Der Server läuft auf einer Platte weiter.
4. Nach dem Tausch: Partitionstabelle von der intakten Platte kopieren (GPT: `sudo sgdisk -R /dev/<neu> /dev/<alt>` und `sudo sgdisk -G /dev/<neu>`), dann je Array `sudo mdadm /dev/mdN --add /dev/<neu>pK`. Fortschritt in `/proc/mdstat`.
5. Bootloader auf die neue Platte: ohne UEFI `sudo grub-install /dev/<neu>`; mit UEFI ist die ESP ein Array (Metadaten 1.0) und wird in Schritt 4 mit gespiegelt.
6. Prüfung wie Plan §5.1.

Fallen beide Platten aus: §6.

## 6. Wiederherstellen nach Totalverlust

Totalverlust heißt: Server weg oder Daten auf beiden Platten verloren. Was nicht auf dem Server liegt, überlebt: Repo (GitHub), Images (GHCR), Objekte (Object Storage), Sicherung (Scaleway), Notfallpaket (Otto).

1. **Server:** reparierter oder neuer Server (Bestellung durch Otto, Einrichtungsgebühr je Bestellung, `adr/0042` §5.5).
2. **Einrichten** nach §2 und Plan §5 (Prüfungen).
3. **Adressen:** Hat sich die IP geändert: DNS `A`/`AAAA`, Reverse-DNS in Robot (M6-11), `~\.ssh\config` bei Otto, alter Fingerabdruck aus `known_hosts`.
4. **Secrets** aus dem Notfallpaket nach `/etc/earthx/secrets` (§9.4, Wiederherstellen), dann `check-secrets.sh` (§9.2). Den Deploy-Schlüssel neu anlegen (§9.5).
5. **Postgres zurück** (§12.4), ab dem Go-Live des WAL-Archivs (§10.6) auf zwei Wegen:
   - **5a pgBackRest (Regel):** `earthx-wal restore` aus dem Archiv, bis zum Ende oder zu einem Zeitpunkt; Verlust wenige Minuten. Die Prüfsummen kommen mit dem Cluster; danach `SHOW data_checksums` = `on`.
   - **5b Dump (Rückfall, wie vor M6-23):** `earthx-backup restore` aus dem Satz der Nacht. Der Ziel-Cluster entsteht leer mit Prüfsummen (`POSTGRES_INITDB_ARGS` in `compose.prod.yaml`); danach `SHOW data_checksums` = `on` (`adr/0042` §5.2).
6. **Plattform** mit dem letzten Digest aus `main` (M6-07), Prüfungen des Deploys.
7. **Harvest** läuft mit dem nächsten Takt weiter (M6-10); was seit der Sicherung geerntet wurde, holt er nach.

Ohne Sicherung: Erstbefüllung durch neues Ernten (`adr/0042` §8.3, F14); dauert Tage. Wie lange die Wiederherstellung dauert (RTO) und welcher Stand verloren geht (RPO), misst der monatliche Restore-Test (M6-08, mit WAL M6-23).

## 7. Notfall

### 7.1 Kein SSH mehr

1. **Konsole:** Robot → *Server* → *Support* → KVM-Konsole anfordern [S]; Anmeldung als Admin mit Passwort (nicht root, dessen Passwort ist gesperrt).
2. **Rettungssystem**, wenn die Konsole nicht reicht: Robot → *Rescue* → Linux mit Schlüssel `earthx-admin` → *Activate*, dann *Reset* → *Hardware-Reset*; `ssh earthx-root`. Dann:

   ```bash
   mdadm --assemble --scan
   cat /proc/mdstat
   mount /dev/mdN /mnt
   ```

   `mdN` ist das größte Array (Wurzel). Danach je nach Ursache: Schlüssel in `/mnt/home/<admin>/.ssh/authorized_keys`, SSH-Drop-in `/mnt/etc/ssh/sshd_config.d/00-earthx.conf`, Firewall `/mnt/etc/earthx/firewall.nft`. `umount /mnt`, `reboot` (das Rettungssystem gilt nur für einen Start).

### 7.2 Firewall sperrt zu viel

Aus der Konsole oder einer bestehenden Sitzung, gilt bis zum nächsten Neustart:

```bash
sudo nft delete table inet earthx
```

Wieder an: `sudo systemctl restart earthx-firewall`. Die Container-Regeln: `sudo iptables -F DOCKER-USER` (öffnet die Sperre der Container) bzw. `sudo systemctl restart earthx-docker-user`. Die Robot-Firewall (falls genutzt) ändert Otto in Robot.

### 7.3 Verdacht auf Einbruch

1. Nichts löschen. Robot-Firewall auf „nur SSH von Ottos Adresse“ stellen oder den Server in Robot ausschalten.
2. Alle Secrets drehen (§9.3), Deploy-Schlüssel und GitHub-App-Schlüssel (M6-10) widerrufen, Admin-Schlüssel neu (§8). Wer den Server hatte, kann alte Sicherungen mit der age-Identität entschlüsseln (§9.1, S7): neues Schlüsselpaar.
3. Server neu aufsetzen nach §6, nicht bereinigen.
4. Meldung nie als öffentliches Issue (`ENTSCHEIDUNGEN_2026-09-18.md` §4, `SECURITY.md`).

### 7.4 Platte voll

```bash
df -h / && sudo du -xsh /var/lib/docker /var/lib/earthx/ausgaben /var/log
sudo docker system df
```

Logs liegen im Journal, höchstens 4 GiB und 14 Tage (`journalctl --disk-usage`). Alte Ausgaben unter `/var/lib/earthx/ausgaben` löscht `earthx-harvest-prune.timer` nach 90 Tagen von allein; sofort: `sudo systemctl start earthx-harvest-prune.service` (die Frist bleibt 90 Tage; ein früherer Ordner im Muster `<Tag>_<HHmm>` nur von Hand, nie bei laufendem Lauf) (§14), alte Images mit `sudo docker image prune`, das Journal mit `sudo journalctl --vacuum-time=14d`. Volumes nie mit `prune` löschen.

## 8. Rotation

| Was | Wie | Wann |
|---|---|---|
| SSH-Schlüssel des Admins | neuen Schlüssel erzeugen (Plan §2.1), an `~/.ssh/authorized_keys` anhängen, mit `ssh -i <neu>` prüfen, alten entfernen; in Robot den Schlüssel tauschen | jährlich, bei Verlust sofort |
| Passwort des Admins | `passwd`; Passwortmanager | jährlich, bei Verdacht |
| Secrets der Plattform, Deploy-Schlüssel, GitHub-App, Sicherung, Überwachung | je Secret in §9.3 | jährlich, bei Verdacht (`adr/0042` §6.3) |

Nach jeder Rotation: Notfallpaket neu und prüfen (§9.4).

## 9. Secrets

Grundlage: `adr/0042` §6.3 (F8 = 1); Plan `docs/plans/m6/m6-06-secrets.md` (Befund, Fragen K1–K4). Otto legt jeden Wert selbst an; kein Wert steht im Repo, im Chat, in einem PR oder in einem Log.

**Regeln:**

- Jedes Secret ist eine Datei unter `/etc/earthx/secrets` (`EARTHX_SECRETS_DIR`), in einem Unterverzeichnis je Zweck (0700), Rechte 0600, Besitzer `earthx`. Die Container lesen sie über Compose `secrets:`; sie laufen als root und lesen damit auch Dateien von `earthx` (Plan §2.1).
- Nicht geheime Einstellungen stehen in `/etc/earthx/secrets/compose.env` (0640), Vorlage `.env.prod.example`. Darin steht nie ein Secret; `check-secrets.sh` meldet Namen wie `…_KEY`, `…_TOKEN`, `…PASSWORD…` mit Wert, Schlüssel, Hashes und den Inhalt jeder Secret-Datei.
- Werte entstehen auf dem Server (`openssl rand`) oder werden in eine verdeckte Eingabe eingefügt (`read -rs`); sie erscheinen nie auf dem Bildschirm, in der History oder in einer Befehlszeile.
- Shell für alle Schritte auf dem Server, als Dienstbenutzer:

  ```bash
  sudo -u earthx bash --norc
  umask 077 && set +o history && cd /etc/earthx/secrets
  ```

### 9.1 Liste

**Auf dem Server** (Datei relativ zu `/etc/earthx/secrets`):

| # | Secret | Zweck | Datei | Liest | Aufgabe |
|---|---|---|---|---|---|
| S1 | Postgres-Passwort | Rolle `POSTGRES_USER` | `postgres/password` (nur der Wert), `postgres/pgpass` (`postgres:5432:<db>:<user>:<wert>`) | `postgres` beim ersten Start; alle Dienste mit Datenbank über `PGPASSFILE` | M6-06 |
| S2 | S3-Schlüssel `api` | signiert GET-Links, nur lesen | `s3-api/access_key`, `s3-api/secret_key` | `api` | M6-06 |
| S3 | S3-Schlüssel `tiler` | liest Ergebnisse, nur lesen | `s3-tiler/…` | `tiler` | M6-06 |
| S4 | S3-Schlüssel `jobs` | schreibt und löscht Ergebnisse | `s3-jobs/…` | `worker` | M6-06 |
| S5 | Basic Auth der Zugangssperre | `<benutzer> <bcrypt-hash>`, bis M6-12 | `proxy/basic_auth` | `proxy` | M6-06 |
| S6 | Schlüssel der Application `earthx-backup` bei Scaleway (eigenes Konto, getrennt von Hetzner) | Upload und Lesen der Sicherung; darf nur `PutObject`, `GetObject`, `ListBucket` (§10.3) | `backup/s3_access_key`, `backup/s3_secret_key` | Sicherung, Restore-Test | M6-08 |
| S7 | age-Schlüssel der Sicherung | Empfänger verschlüsselt, Identität entschlüsselt (K3 = 1: beide auf dem Server, für den Restore-Test) | `backup/age_recipient`, `backup/age_identity` | Sicherung, Restore-Test | M6-08 |
| S8 | privater Schlüssel der GitHub-App (F12) | Token für `harvest/*` und PRs | `github-app/private_key.pem` | Harvest-Lauf | M6-10 |
| S9a | Herzschlag „kritisch“ des Wächters: eine URL, leer = aus | Dienste, Platte, Prüfsummen, RAID/SMART, Zertifikat, Deploy (§13) | `monitoring/watch_critical_heartbeat_url` | Wächter | M6-09 |
| S9b | Herzschlag „Warnung“ des Wächters: eine URL, leer = aus | Neustart, Takt, Inodes, Beszel (§13) | `monitoring/watch_warning_heartbeat_url` | Wächter | M6-09 |
| S9c | Herzschlag des Harvest-Laufs: eine URL, leer = aus | Haken für M6-10 (`earthx-heartbeat harvest …`) | `monitoring/harvest_heartbeat_url` | Harvest-Lauf | M6-09, M6-10 |
| S9d | Thema auf ntfy.sh: 32 bis 64 Zeichen `A-Z a-z 0-9 _ -`, leer = aus. Auf ntfy.sh ist der Name das Passwort | Rückfallweg kritischer Befunde, wenn healthchecks.io nicht erreichbar ist (§13) | `monitoring/ntfy_topic` | Wächter | M6-09 |
| S9e | öffentlicher Schlüssel des Beszel-Hubs (`ssh-ed25519 …`), leer = Beszel noch nicht eingerichtet; kein Geheimnis | der Agent nimmt nur diesen Schlüssel an (§13.1) | `monitoring/beszel_hub_key` | Beszel-Agent | M6-09 |
| S16 | Herzschlag der Sicherung: eine URL, leer = aus | M6-09 alarmiert, wenn er über 26 h ausbleibt | `monitoring/backup_heartbeat_url` | Sicherung | M6-08 |
| S17 | Herzschlag des Restore-Tests: eine URL, leer = aus | M6-09 alarmiert, wenn er über 35 Tage ausbleibt | `monitoring/restore_test_heartbeat_url` | Restore-Test | M6-08 |
| S18 | Passwort der Rolle `keycloak` in Postgres: 32+ Zeichen `0-9a-f`, nicht gleich S1 | Verbindung von Keycloak zu seiner Datenbank | `auth/db_password` | `auth`; `release.sh` (Schritt `auth-db`) | M6-17a |
| S19 | Passwort des Bootstrap-Admins: 32+ Zeichen `0-9a-f` | nur der erste Start von Keycloak; ab dem dauerhaften Admin (§10, P8) ohne Wirkung | `auth/admin_password` | `auth` | M6-17a |
| S20 | Schlüssel des Mail-Relays (eine Zeile), leer = keine Mail; mit `EARTHX_SMTP_HOST`, `EARTHX_SMTP_USER`, `EARTHX_MAIL_FROM` alle oder keiner | Mails von Keycloak (Bestätigung, Zurücksetzen) | `auth-vault/earthx_smtp__password` (Name nach dem Vault von Keycloak: Realm `earthx`, Schlüssel `smtp_password`) | `auth` | M6-17a |
| S21 | Secret des Clients `earthx-api`: 32+ Zeichen `A-Za-z0-9._~-`, wie Keycloak es zeigt; leer bis zur Stufe `accounts` | Anmeldung über `api` (BFF) | `auth/client_secret` | `api` (`EARTHX_IDP_CLIENT_SECRET_FILE`) | M6-17b |
| S22 | Secret des Dienstkontos `earthx-admin-api`, Form wie S21; leer bis zur Stufe `accounts` | Admin-API: Profil, Passkeys, Löschen, Abmelden beim IdP, Ereignisse `UPDATE_EMAIL` | `auth/service_secret` | `api` (`EARTHX_IDP_SERVICE_SECRET_FILE`) | M6-17b |
| S24 | Passwort der Rolle `earthx_identity` in Postgres: 32+ Zeichen `0-9a-f`, nicht gleich S1 oder S18; dazu dieselbe Zeile als pgpass `postgres:5432:<POSTGRES_DB>:earthx_identity:<passwort>` | Verbindung von `identity` zum Schema `identity` (A5) | `identity/db_password`, `identity/pgpass` | `postgres` (Wert, für `deploy/identity/db.sh`); `api` (pgpass) | M6-17b |
| S25 | Schlüssel des eigenen Zugangs von `identity` am Mail-Relay (eine Zeile), leer = keine Mail der App; mit `EARTHX_IDENTITY_SMTP_USER` beide oder keiner, nur mit dem Relay aus S20 und nie derselbe Zugang wie Keycloak | Hinweis an die alte Adresse, Vorwarnung vor dem Löschen ruhender Konten (I15) | `identity/smtp_password` | `api` (`EARTHX_IDENTITY_SMTP_PASSWORD_FILE`) | M6-17b |
| S23 | Schlüssel des Caches der Ortssuche: 64 Zeichen `0-9a-f` | Schlüssel der Cache-Zeilen als HMAC statt Hash des Suchtexts (M6-16 E4); ohne gültige Datei bleibt die Ortssuche aus | `geocode/cache_key` | `api` (`EARTHX_GEOCODE_KEY_FILE`) | M6-16 |
| S26 | Schlüssel der Application `earthx-wal` bei Scaleway (eigene Application, verschieden von S6 und von allen Schlüsseln bei Hetzner); leer erlaubt, solange `EARTHX_WAL_ARCHIVE` nicht `on` ist | WAL-Archiv und Sicherungen in `repo2`; darf nur `ListBucket`, `ListBucketVersions`, `GetObject`, `GetObjectVersion`, `PutObject`, `DeleteObject` (§10.6) | `wal/s3_access_key`, `wal/s3_secret_key` | `postgres` (Einstieg `deploy/pgbackrest/start.sh`, schreibt sie in ein tmpfs für pgBackRest) | M6-23 |
| S27 | Passphrase von `repo2`: eine Zeile, 64+ Zeichen `A-Za-z0-9+/=` (`openssl rand -base64 48`); leer erlaubt wie S26 | pgBackRest verschlüsselt `repo2` mit AES-256 beim Server; ohne sie ist `repo2` nicht lesbar | `wal/cipher_pass` | `postgres` | M6-23 |
| S28 | Herzschlag der Sicherung mit WAL: eine URL, leer = aus | M6-09 alarmiert, wenn er über 26 h ausbleibt (Periode 1 Tag, Gnade 2 h) | `monitoring/wal_heartbeat_url` | `earthx-wal` | M6-23 |
| S29 | Instanzschlüssel der Keys der Nutzer: ein bis drei Zeilen `<fassung> <64 Zeichen 0-9a-f>`, die höchste Fassung verschlüsselt; leer = Keys aus (`/keys` antwortet `404`) | Schlüssel der hinterlegten Keys (AES-256-GCM, `adr/0034` §5.2, `adr/0043` I6 = 1, §13d: ohne Gerätecookie, die Datei allein öffnet sie zusammen mit der Datenbank); nie in der Datenbank, nie in deren Sicherung | `identity/user_keys` | `api` (`EARTHX_USER_KEYS_FILE`) | M5-45 |
**Hingenommen und vorgemerkt (K3 = 1):** Wer den Server übernimmt, kann mit der age-Identität auch alte Sicherungen entschlüsseln. Das ist hingenommen, weil er die laufende Datenbank ohnehin hat. Neu bewerten mit Teil 2 (Konten, Keys). **Nachtrag M6-23 (W4 = 1):** Für S27 gilt dasselbe; `archive-push` verschlüsselt laufend, die Passphrase muss also auf dem Server liegen. Object Lock schützt `repo2` vor dem Löschen, nicht vor dem Lesen.

**Nicht auf dem Server:**

| # | Secret | Wo | Aufgabe |
|---|---|---|---|
| S10 | privater Deploy-Schlüssel (ed25519, ohne Passphrase) | nur Secret `DEPLOY_SSH_KEY` der GitHub-Umgebung `production` (nicht rücklesbar); auf dem Server der öffentliche Teil in `~earthx/.ssh/authorized_keys` mit `command="/srv/earthx/betrieb/deploy/release.sh",restrict`. Daneben in der Umgebung: Secret `DEPLOY_HOST` (Adresse), Variable `DEPLOY_KNOWN_HOST` (Host-Key als `earthx-prod <typ> <schlüssel>`, keine Secrets) | M6-07 |
| S11 | S3-Schlüssel des Besitzers (Hetzner) | Passwortmanager; legt Bucket, Policy, Lebenszyklus an | M6-06 |
| S12 | Admin-SSH-Schlüssel mit Passphrase, Passwort des Admins | Ottos Rechner, Passwortmanager (§8) | M6-05 |
| S13 | Zugänge zu Hetzner (Robot, Console), Scaleway, Registrar, GitHub, Überwachungsdienst; ab P8 Versanddienst und dauerhafter Admin von Keycloak (Passwort, TOTP) | Passwortmanager, je mit 2FA | Otto |
| S14 | **Wiederherstellungscodes der 2FA** von Hetzner, Scaleway, GitHub und Registrar | **Passwortmanager und Papier**; nie auf dem Server, nie im Notfallpaket; halbjährlich geprüft (§9.4) | Otto |
| S15 | Passphrase des Notfallpakets | **Papier an einem dritten Ort**; nicht auf den USB-Sticks, nicht im Eintrag des Pakets im Passwortmanager | Otto |

**Rechte beim Anbieter** (nach `compose/objectstore/bootstrap.py`, `SERVICE_KEYS`; geprüft in M6-03 §4.3): `api` und `tiler` lesen (`GetObject`, `ListBucket`); `jobs` liest, schreibt und löscht (`GetObject`, `PutObject`, `DeleteObject`, `ListBucket`, `AbortMultipartUpload`, `ListBucketMultipartUploads`, `GetLifecycleConfiguration`) [A, Namen der Aktionen nach S3]; kein Dienst besitzt den Bucket.

### 9.2 Anlegen

Reihenfolge und Dauer: §10. Je Schritt in der Shell oben.

**Einstellungen:** Vorlage kopieren und ausfüllen; `POSTGRES_PASSWORD` bleibt leer, `EARTHX_SECRETS_DIR=/etc/earthx/secrets`.

```bash
cp /srv/earthx/betrieb/.env.prod.example compose.env && chmod 0640 compose.env && nano compose.env
```

**S1 Postgres** (vor dem ersten Start; `<db>` und `<user>` wie `POSTGRES_DB` und `POSTGRES_USER`):

```bash
mkdir -p postgres && openssl rand -hex 32 > postgres/password
printf 'postgres:5432:%s:%s:%s\n' '<db>' '<user>' "$(cat postgres/password)" > postgres/pgpass
```

**S2–S4 S3-Schlüssel:** In der Hetzner Console je Prozess einen Schlüssel anlegen und in der Bucket-Policy mit den Rechten aus §9.1 freigeben. Jeden Wert in die verdeckte Eingabe einfügen (`s3-api` dann `s3-tiler`, `s3-jobs`):

```bash
p=s3-api; mkdir -p $p; read -rsp 'access key: ' v; printf '%s\n' "$v" > $p/access_key; read -rsp 'secret key: ' v; printf '%s\n' "$v" > $p/secret_key; unset v; echo
```

**S5 Basic Auth:** Der Hash erscheint nur im eigenen Terminal; das Passwort fragt Caddy verdeckt ab.

```bash
cd /srv/earthx/betrieb && docker run --rm -it "$(grep -m1 -o 'caddy:[^ ]*' compose.prod.yaml)" caddy hash-password
cd /etc/earthx/secrets && mkdir -p proxy && read -rp 'Benutzer: ' u && read -rsp 'Hash: ' h && printf '%s %s\n' "$u" "$h" > proxy/basic_auth; unset h; echo
```

**S23 Schlüssel der Ortssuche** (M6-16; S18–S22 vergibt M6-17a, #525):

```bash
mkdir -p geocode && openssl rand -hex 32 > geocode/cache_key
```

**Prüfen** (als `earthx`; Exit-Code 0 und `all … checks passed`, sonst je Fehler eine Zeile `FAIL`, nie ein Wert):

```bash
/srv/earthx/betrieb/deploy/check-secrets.sh
```

Die Images stehen nicht in `compose.env`: `release.sh` gibt sie dem Skript über die Umgebung (M6-07, M3 = 1). Von Hand meldet das Skript `EARTHX_IMAGE_…` deshalb als fehlend; nach dem ersten Deploy mit den laufenden Images: `env $(grep '^EARTHX_IMAGE_' /var/lib/earthx/release/current.env) /srv/earthx/betrieb/deploy/check-secrets.sh`. `release.sh` ruft das Skript vor jedem Start auf und bricht bei einem Fehler ab.

**S6, S7, S16, S17 (Sicherung):** §10.3. **S9a–S9e (Überwachung):** vor dem ersten Deploy leer anlegen (§10.4, Ü0), die Werte nach §10.4.

**S8 GitHub-App (Harvest-Lauf):** vor dem ersten Deploy leer anlegen; `check-secrets.sh` verlangt die Datei, leer heißt „aus“: systemd überspringt dann den Harvest-Lauf (`ConditionFileNotEmpty`). `EARTHX_HARVEST_APP_CLIENT_ID` bleibt in `compose.env` leer. Der Wert kommt mit §10.5 H5.

```bash
mkdir -p -m 0700 github-app && { [ -e github-app/private_key.pem ] || : > github-app/private_key.pem; }
/srv/earthx/betrieb/deploy/check-secrets.sh | grep -e github-app -e APP_CLIENT
```

Erwartet: `ok` mit `empty, off` für die Datei und die Einstellung, keine Zeile `FAIL`.

**S18–S22 Keycloak** (M6-17a; vor dem ersten Deploy mit `auth`). S18 und S19 entstehen hier, S20–S22 bleiben leer, bis der Relay (§10, P8) bzw. M6-17b sie füllt; `EARTHX_SMTP_HOST`, `EARTHX_SMTP_USER` und `EARTHX_MAIL_FROM` bleiben in `compose.env` leer:

```bash
mkdir -p -m 0700 auth auth-vault && openssl rand -hex 32 > auth/db_password && openssl rand -hex 32 > auth/admin_password
for f in auth-vault/earthx_smtp__password auth/client_secret auth/service_secret; do [ -e "$f" ] || : > "$f"; done
/srv/earthx/betrieb/deploy/check-secrets.sh | grep -e auth -e SMTP -e MAIL_FROM
```

Erwartet: `ok` für alle fünf Dateien und die drei Einstellungen (leer = aus), keine Zeile `FAIL`. Den Schlüssel des Relays später wie S2 über die verdeckte Eingabe: `read -rsp 'smtp key: ' v; printf '%s' "$v" > auth-vault/earthx_smtp__password; unset v; echo` (ohne Zeilenumbruch am Ende: `check-secrets.sh` lehnt ihn ab).

**S21, S22, S24, S25 Konten** (M6-17b; vor dem ersten Deploy mit M6-17b). S24 entsteht hier; S21, S22 und S25 bleiben leer bis §10, P8.10 bzw. bis zum eigenen Zugang am Relay. `EARTHX_ACCESS` bleibt leer (= `locked`):

```bash
mkdir -p -m 0700 identity && umask 077 && openssl rand -hex 32 > identity/db_password
printf 'postgres:5432:%s:earthx_identity:%s\n' "$(sed -n 's/^POSTGRES_DB=//p' compose.env)" "$(cat identity/db_password)" > identity/pgpass
for f in identity/smtp_password; do [ -e "$f" ] || : > "$f"; done
/srv/earthx/betrieb/deploy/check-secrets.sh | grep -e identity -e client_secret -e service_secret -e ACCESS
```

Erwartet: `ok` für `identity/db_password: form`, `identity/pgpass: agrees …`, `empty, off` für S21, S22, S25 und `settings: EARTHX_ACCESS locked`; keine Zeile `FAIL`. Den Schlüssel von S25 später wie S2 über die verdeckte Eingabe nach `identity/smtp_password`, dazu `EARTHX_IDENTITY_SMTP_USER` in `compose.env`.

**S29 Keys der Nutzer** (M5-45, `docs/plans/m5/m5-45-keys-am-konto.md` §3; vor dem ersten Deploy mit M5-45 leer anlegen, sonst bricht `check-secrets.sh` ab). Leer heißt „Keys aus“; der Wert kommt mit `docs/go-live.md` P8.16:

```bash
[ -e identity/user_keys ] || install -m 0600 /dev/null identity/user_keys
/srv/earthx/betrieb/deploy/check-secrets.sh | grep user_keys
```

Erwartet: `ok    identity/user_keys: empty, off`. Einschalten (der Wert erscheint nicht auf dem Bildschirm):

```bash
umask 077 && printf '1 %s\n' "$(openssl rand -hex 32)" > identity/user_keys
/srv/earthx/betrieb/deploy/check-secrets.sh | grep user_keys
```

Erwartet: `ok    identity/user_keys: 1 version(s)`; danach Notfallpaket (§9.4). **Ohne diese Datei sind alle hinterlegten Keys unbrauchbar** (§9.5).

**Danach:** Notfallpaket (§9.4).

### 9.3 Rotation

Jährlich und bei Verdacht (`adr/0042` §6.3); nach jeder Rotation `check-secrets.sh` und ein neues Notfallpaket (§9.4). In der Shell aus §9 steht `dc` für Compose mit der Überlagerung:

```bash
dc() { docker compose --project-directory /srv/earthx/betrieb -f /srv/earthx/betrieb/docker-compose.yml -f /srv/earthx/betrieb/compose.prod.yaml --env-file /etc/earthx/secrets/compose.env --env-file /var/lib/earthx/release/current.env "$@"; }
```

| # | Ablauf | Ausfall |
|---|---|---|
| S1 | `new=$(openssl rand -hex 32)`; `printf "ALTER ROLE %s PASSWORD '%s';\n" '<user>' "$new" \| dc exec -T postgres psql -U '<user>' -d '<db>' -v ON_ERROR_STOP=1` (über stdin, nie in einer Befehlszeile); dann beide Dateien wie in §9.2 neu schreiben (`printf '%s\n' "$new" > postgres/password`, `pgpass` mit `"$new"`), `unset new`; `check-secrets.sh`; `dc up -d --force-recreate api tiler worker harvester`. Einmal-Schritte lesen die Datei beim nächsten Lauf | Sekunden |
| S2–S4 | neuen Schlüssel in der Console, in der Bucket-Policy mit denselben Rechten freigeben; Dateien schreiben (§9.2); `check-secrets.sh`; `dc up -d --force-recreate <api\|tiler\|worker>`; danach den alten Schlüssel aus der Policy nehmen und löschen | keiner |
| S5 | neuer Hash (§9.2), `dc up -d --force-recreate proxy`; das neue Passwort an alle, die Zugang haben sollen | keiner |
| S23 | Datei neu schreiben wie in §9.2, `check-secrets.sh`, `dc up -d --force-recreate api`. **Ein Wechsel leert den Cache faktisch:** Keine alte Zeile wird mehr gefunden; die Ortssuche fragt wieder die Quelle (höchstens eine Anfrage je Sekunde), die alten Zeilen löscht die stündliche Runde nach ihrem Ablauf (höchstens 30 Tage) | keiner; bis der Cache wieder gefüllt ist, antwortet die Ortssuche langsamer |
| S6 | neuen API-Schlüssel der Application `earthx-backup` anlegen (die Bucket Policy nennt die Application, nicht den Schlüssel), Dateien wie in §10.3 Schritt 7 schreiben, `check-secrets.sh`, `sudo systemctl start earthx-backup` und im Journal `done` abwarten (§12.2), dann den alten Schlüssel löschen | keiner |
| S7 | neues Paar mit `age-keygen`; der neue Empfänger gilt ab der nächsten Sicherung. **Die alte Identität bleibt auf dem Server und im Notfallpaket, bis die letzte damit verschlüsselte Sicherung abgelaufen ist** (30 Tage Object Lock), sonst sind diese Sicherungen unlesbar (M6-08) | keiner |
| S8 | in den Einstellungen der App einen neuen privaten Schlüssel erzeugen, Datei schreiben, nächsten Harvest-Lauf abwarten, alten Schlüssel in GitHub löschen (M6-10) | keiner |
| S9a–S9c | beim Dienst der Überwachung je Check die Ping-URL neu erzeugen, Datei schreiben (wie §10.4, Ü6) | keiner |
| S9d | neues Thema im Passwortmanager erzeugen, in der ntfy-App abonnieren, in healthchecks.io bei der Integration ntfy ändern, Datei schreiben (§10.4, Ü6); altes Thema in der App abbestellen | keiner |
| S9e | entsteht beim Einrichten des Hubs; nur neu, wenn der Hub neu eingerichtet wird (§13.1, Schritt 3–4) | keiner |
| S16, S17 | beim Dienst der Überwachung neu erzeugen, Datei schreiben (`printf '%s\n' "$v" > monitoring/…` aus der verdeckten Eingabe wie in §9.2) | keiner |
| S18 | `openssl rand -hex 32 > auth/db_password`; `check-secrets.sh`; als `earthx` den Schritt `auth-db` von Hand: `dc exec -T postgres bash -s < /srv/earthx/betrieb/deploy/auth/db.sh` (setzt das Passwort der Rolle aus der Datei); dann `dc up -d --force-recreate auth` | Anmeldung rund 1–2 min; die Plattform läuft weiter |
| S19 | entfällt nach P8 (der Bootstrap-Admin ist gelöscht); davor wie S18 schreiben und `dc up -d --force-recreate auth` | Anmeldung 1–2 min |
| S20 | neuen Schlüssel beim Versanddienst, Datei über die verdeckte Eingabe (§9.2) schreiben, in der Admin-Konsole (Tunnel, §4.2) *Realm settings → Email → Test connection*; danach den alten Schlüssel beim Dienst löschen | keiner |
| S21, S22 | in der Admin-Konsole (Tunnel, §4.2) Client `earthx-api` bzw. `earthx-admin-api` → *Credentials → Regenerate*; Wert über die verdeckte Eingabe (§9.2) in die Datei; `check-secrets.sh`; `dc up -d --force-recreate api` | zwischen *Regenerate* und dem Neustart scheitern neue Anmeldungen (S21) bzw. Löschen, Konto-Seite und Aufräumrunde (S22, die Runde holt nach); bestehende Sitzungen laufen weiter |
| S24 | `openssl rand -hex 32 > identity/db_password`, pgpass neu wie §9.2; `check-secrets.sh`; als `earthx` den Schritt `identity-db` von Hand: `dc exec -T postgres bash -s < /srv/earthx/betrieb/deploy/identity/db.sh`; dann `dc up -d --force-recreate api` | Konten rund 1 min; die übrige Plattform läuft weiter |
| S29 | neue Fassung **anhängen**, die Nummer höher als jede frühere (`n=2`, …): `umask 077 && printf '%d %s\n' "$n" "$(openssl rand -hex 32)" >> identity/user_keys`; `check-secrets.sh` (`2 version(s)`), `dc up -d --force-recreate api`, Notfallpaket. Ab dann verschlüsselt die neue Fassung, und die erste Runde der Konten nach dem Neustart (nach etwa einer Minute, danach alle 5 Minuten) verschlüsselt alle Keys der alten Fassung in Stapeln neu: im Log von `api` die Zeile `user keys` mit dem Zähler `keys_resealed` (`dc logs api | grep 'user keys'`). **Danach** die alte Zeile entfernen (`sed -i '/^<alt> /d' identity/user_keys`), `check-secrets.sh`, `dc up -d --force-recreate api`. Nennt eine Runde `keys_unopened`, öffnet die alte Zeile diese Keys nicht (falscher Wert in der Datei); sie fallen mit dem Entfernen der alten Zeile (`keys_retired`), die Nutzer geben sie neu ein. Höchstens drei Zeilen (M5-45, Otto 19.12.2026) | keiner |
| S25 | neuen Schlüssel für den Zugang von `identity` beim Versanddienst, Datei über die verdeckte Eingabe schreiben, `dc up -d --force-recreate api`; danach den alten Schlüssel beim Dienst löschen | keiner (eine Mail in der Lücke holt die nächste Runde nach) |
| S10 | neues Paar wie §10 Schritt 15, neue Zeile in `authorized_keys` dazu, Secret `DEPLOY_SSH_KEY` ersetzen, mit §10 Schritt 18 prüfen, alte Zeile entfernen, lokale Kopie löschen | keiner |
| S11 | neuer Schlüssel in der Console, Passwortmanager, alten löschen | keiner |
| S12 | §8 | keiner |
| S13, S14 | Passwort bzw. Codes beim Anbieter neu erzeugen; Passwortmanager und Papier ersetzen | keiner |
| S15 | neues Notfallpaket mit neuer Passphrase; alte Kopien auf den Sticks und im Passwortmanager ersetzen, altes Papier vernichten | keiner |

### 9.4 Notfallpaket

**Inhalt:** das ganze Verzeichnis `/etc/earthx/secrets` (Secrets und `compose.env`; ab M6-08 mit der age-Identität, nach einer Rotation von S7 auch mit der alten, solange Sicherungen damit leben; ab M6-23 mit S26 und S27, Paket 6: ohne S27 ist `repo2` nicht lesbar; ab M5-45 mit S29, Paket 7: ohne S29 sind die hinterlegten Keys unbrauchbar). Daneben, unverschlüsselt, ein Manifest: Dateinamen und Datum der letzten Änderung, keine Werte. **Nicht hinein:** Passphrase (S15), Wiederherstellungscodes (S14), Deploy-Schlüssel (S10, wird neu erzeugt), Admin-Schlüssel (S12). Wie wiederhergestellt wird, steht in §6.

**Erstellen** (als Admin auf dem Server; `age -p` fragt die Passphrase zweimal verdeckt ab, nie leer lassen, sonst erzeugt age selbst eine):

```bash
d=$(date +%F); sudo tar -C /etc/earthx -cf - secrets | age -p -o ~/notfall-$d.tar.age
sudo find /etc/earthx/secrets -type f -printf '%P  %TY-%Tm-%Td\n' | sort > ~/notfall-$d.manifest.txt
```

Auf Ottos Rechner (PowerShell) holen, dann auf dem Server löschen (`rm ~/notfall-*`):

```powershell
scp earthx:notfall-<datum>.* .
```

**Ablage:** die verschlüsselte Datei und das Manifest im Passwortmanager (Anhang eines eigenen Eintrags) und auf zwei USB-Sticks an zwei Orten. Die Passphrase auf Papier an einem **dritten** Ort; nicht auf den Sticks, nicht im Eintrag des Pakets. Ältere Pakete ersetzen.

**Prüfen** nach jedem neuen Paket und halbjährlich, auf Ottos Rechner mit Docker. Beide Sticks gleich, dann in einem Wegwerf-Container entschlüsseln (Passphrase vom Papier), entpacken und mit `check-secrets.sh` aus dem Checkout prüfen; die Images ersetzt ein Prüfwert, sie liegen in GHCR, nicht im Paket. Nach dem Container bleibt nichts auf der Platte.

```powershell
fc.exe /b E:\notfall-<datum>.tar.age F:\notfall-<datum>.tar.age
docker run --rm -it -v ${PWD}:/p:ro -v C:\<checkout>\deploy:/d:ro alpine:3.22 sh -c 'apk add -q age bash coreutils tar && mkdir -p /etc/earthx && age -d /p/notfall-<datum>.tar.age | tar -x --no-same-owner -C /etc/earthx && ls -R /etc/earthx/secrets && env EARTHX_IMAGE_POSTGRES=pruefung EARTHX_IMAGE_APP=pruefung EARTHX_IMAGE_WORKER=pruefung EARTHX_IMAGE_SEARCH=pruefung EARTHX_IMAGE_FRONTEND=pruefung bash /d/check-secrets.sh --owner root'
```

Erwartet: `fc` meldet keine Unterschiede; die Dateiliste entspricht dem Manifest; `all … checks passed`. Halbjährlich dazu die **Wiederherstellungscodes (S14)**: je Konto (Hetzner, Scaleway, GitHub, Registrar) ein Eintrag im Passwortmanager und das Papier vorhanden, beide mit demselben Stand, mindestens drei unbenutzte Codes; sonst beim Anbieter neu erzeugen und beides ersetzen.

**Wiederherstellen** auf einem neu eingerichteten Server (§6, nach `setup.sh`), Datei per `scp` in das Home des Admins:

```bash
age -d ~/notfall-<datum>.tar.age | sudo tar -x -C /etc/earthx --same-owner && rm ~/notfall-<datum>.tar.age
sudo -u earthx /srv/earthx/betrieb/deploy/check-secrets.sh
```

Hat `earthx` auf dem neuen Server eine andere UID, meldet das Skript den Besitzer: `sudo chown -R earthx:earthx /etc/earthx/secrets`.

### 9.5 Verlust eines Schlüssels

**Verlust** heißt: der Wert ist weg. **Leck** heißt: jemand anderes kennt ihn. Bei einem Leck immer zuerst drehen (§9.3), dann beim Anbieter nachsehen, was mit dem Schlüssel geschah, dann ein neues Notfallpaket. Bei Verdacht auf Einbruch in den Server: §7.3.

| # | Verlust | Leck |
|---|---|---|
| S1 | kein Datenverlust: neuen Wert wie in §9.3 setzen; `psql` im Container braucht über den lokalen Socket kein Passwort | Postgres ist nur im Compose-Netz erreichbar; drehen |
| S2–S4 | neuer Schlüssel (§9.3) | `api`/`tiler`: Ergebnisse lesbar; `jobs`: Ergebnisse änderbar und löschbar; sofort drehen |
| S5 | neuer Hash | Fremde sehen die gesperrte Seite; drehen |
| S6 | neuer Schlüssel bei Scaleway | Chiffrate lesbar (ohne S7 nutzlos), wegen Object Lock nicht löschbar; Kosten durch Füllen möglich; drehen |
| S7 | **ohne Identität sind alle Sicherungen unlesbar.** Kopie aus dem Notfallpaket; ist auch die weg: sofort neues Paar und eine neue Sicherung, die alten sind verloren | mit S6 sind die Dumps lesbar; neues Paar, alte Sicherungen laufen nach 30 Tagen ab |
| S8 | neuer Schlüssel in der App | Branches und PRs im Namen der App; Merge nur nach den Pflicht-Checks; alten Schlüssel in GitHub löschen |
| S9a–S9c | neu erzeugen | falsche Herzschläge können einen Ausfall verdecken; drehen |
| S9d | neu erzeugen (§9.3) | wer das Thema kennt, liest die Push-Nachrichten mit und kann falsche schicken; drehen |
| S9e | Hub neu einrichten (§13.1) | öffentlich, kein Leck möglich; nur bei Verlust des Volumes des Hubs neu |
| S16, S17 | neu erzeugen; bis dahin leer = kein Alarm aus diesem Herzschlag | falsche Herzschläge verdecken eine ausgefallene Sicherung; drehen |
| S10 | neues Paar (§9.3) | erzwungener Befehl: nur `release.sh` mit `status`, `rollback` oder `deploy` eines Commits aus `main`, der den laufenden enthält, mit fünf Images per Digest aus dem GHCR-Konto des Repos. Wer ihn hat, kann `rollback` auslösen und Images dieses Kontos ausrollen, auch ältere; eigene Images bringt er nur mit Schreibrecht an den Paketen dorthin. Austauschen |
| S11 | neuer Schlüssel in der Console | Bucket ganz offen; sofort drehen |
| S12 | §8, Konsole (§7.1) | §8 sofort |
| S13, S14 | Wiederherstellung beim Anbieter mit den Codes bzw. dem Ablauf des Anbieters | Passwort und 2FA sofort neu, Codes neu |
| S29 | **alle hinterlegten Keys sind unbrauchbar**; die Nutzer geben sie neu ein. Neue Datei mit einer Fassung höher als jede frühere (§9.2, Nummer statt `1`), `dc up -d --force-recreate api`; die Runde löscht die alten Zeilen (`keys_retired`) | allein nutzlos, aber zusammen mit der Datenbank oder einer Sicherung, auch einer älteren, öffnet sie alle Keys ihrer Fassung (`adr/0034` T13). Deshalb sofort: neue Fassung anhängen **und** die alte Zeile entfernen, ohne die Runde abzuwarten (§9.3); alle Keys sind dann weg, die Nutzer geben sie neu ein und widerrufen die alten beim Anbieter. **Verdacht auf S29 und Datenbank zusammen** (auch eine Sicherung): alle Nutzer mit hinterlegtem Key per Mail informieren, dass sie ihren Key beim Anbieter widerrufen sollen, und prüfen, ob Art. 33/34 DSGVO greift (Meldung an die Aufsicht, Benachrichtigung der Betroffenen; `docs/plans/m6/m6-14-datenschutz.md` §5.2, F1 und F2; Otto 19.12.2026) |
| S15 | Paket mit der alten Passphrase ist unbrauchbar: sofort neues Paket mit neuer Passphrase (der Server hat die Werte) | neues Paket mit neuer Passphrase, alte Kopien ersetzen |

## 10. Go-Live: Secrets und Einstellungen (für M6-13)

**Reihenfolge, Fristen und Vorbedingungen aller Go-Live-Schritte:** `docs/go-live.md` (M6-13a). Die Abschnitte §10–§10.5 enthalten die Befehle; die Anleitung ordnet sie und nennt je Schritt die Nummer hier. Rückmeldungen gehen an die Sitzung von M6-13b.

Nach M6-05 §8 (Server eingerichtet) und vor dem ersten Start (M6-07). M6-04 §6.2 Schritt 4 (Hash der Sperre) und 5 (`.env`) sind hier Schritt 7 und 4. Dauer geschätzt [A], aktive Arbeit rund 2,5 Stunden.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| 1 | Hetzner Console: Bucket in FSN1 anlegen, Schlüssel des Besitzers (S11) in den Passwortmanager | Console | 10 min |
| 2 | drei Dienstschlüssel (`api`, `tiler`, `jobs`), Bucket-Policy mit den Rechten aus §9.1 | Console | 20 min |
| 3 | Lebenszyklus setzen und prüfen nach M6-03 §4.3 (Ergebnis des Ablaufs nach 1–9 Tagen) | Ottos Rechner | 15 min + Wartezeit |
| 4 | `compose.env` aus `.env.prod.example` (§9.2), mit den Werten aus §10.2 N1–N3 | Server | 10 min |
| 5 | S1 Postgres-Passwort und `pgpass` | Server | 5 min |
| 6 | S2–S4 in die Dateien | Server | 10 min |
| 7 | S5 Basic Auth; Passwort in den Passwortmanager; S23 Schlüssel der Ortssuche | Server | 5 min |
| 8 | `check-secrets.sh`: alles bis auf die Images `ok` | Server | 2 min |
| 9 | Notfallpaket erstellen, Passwortmanager und zwei Sticks; Passphrase auf Papier am dritten Ort | Server, Ottos Rechner | 30 min |
| 10 | **Erstprobe mit age** (in der Sitzung von M6-06 nicht gelaufen, unten): das Paket aus Schritt 9 auf einem zweiten Rechner entschlüsseln, Dateiliste gegen das Manifest, `check-secrets.sh` gegen die entpackte Kopie (§9.4) | Ottos Rechner | 15 min |
| 11 | Wiederherstellungscodes (S14) von Hetzner, Scaleway, GitHub, Registrar in Passwortmanager und auf Papier | Konten | 20 min |
| 12 | **Probe des age-Schlüssels der Sicherung**, sobald M6-08 ihn angelegt hat (unten) | Server | 5 min |
| 13 | Rückmeldung an die Sitzung von M6-13: Ausgabe von `check-secrets.sh` (enthält keine Werte), Datum des Pakets, Ergebnis von Schritt 10 und 12 | — | 5 min |

**Schritt 10, Erstprobe mit age:** `age` lief in der Sitzung von M6-06 nicht (Paketquellen gesperrt); geprüft waren nur Entpacken und `check-secrets.sh` gegen eine Kopie. Darum einmal den ganzen Weg:

1. Auf dem Server das Paket mit `age -p` erzeugen und das Manifest schreiben (§9.4, „Erstellen“), beides auf Ottos Rechner holen.
2. Auf Ottos Rechner, dem zweiten Rechner, mit dem Container aus §9.4 („Prüfen“) entschlüsseln; die Passphrase vom Papier.
3. Die Ausgabe von `ls -R` Datei für Datei mit `notfall-<datum>.manifest.txt` vergleichen: jede Datei des Manifests da, keine mehr.
4. `check-secrets.sh` gegen die entpackte Kopie: `all … checks passed`.

Scheitert ein Schritt: kein Go-Live, Fehlermeldung (ohne Werte) an die Sitzung von M6-13.

**Schritt 12, Probe des age-Schlüssels der Sicherung** (S7, nach M6-08): in der Shell aus §9 eine Zufallsdatei mit dem Empfänger ver- und mit der Identität entschlüsseln und vergleichen; erwartet `age-ok`. Die Testdateien liegen nur in einem temporären Verzeichnis und werden gelöscht.

```bash
t=$(mktemp -d) && head -c 1M /dev/urandom > $t/probe && age -R backup/age_recipient -o $t/probe.age $t/probe && age -d -i backup/age_identity -o $t/probe.out $t/probe.age && cmp -s $t/probe $t/probe.out && echo age-ok; rm -rf $t
```

**Danach, aus anderen Aufgaben:** Deploy (M6-07, §10.1), Scaleway und age (M6-08, §10.3; vor dem ersten Deploy), Überwachung (M6-09, §10.4; Ü0 vor dem ersten Deploy), GitHub-App (M6-10). Jede trägt ihre Dateien in `SECRET_FILES` (Compose) bzw. `HOST_FILES` (Prozesse auf dem Rechner) von `check-secrets.sh` ein; danach ein neues Notfallpaket.

### 10.1 Go-Live: Deploy (M6-07)

Nach Schritt 13, vor dem ersten Harvest-Lauf (M6-10). Plan `docs/plans/m6/m6-07-deployment.md` §6. Dauer geschätzt [A], aktive Arbeit rund 1,5 Stunden.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| 14 | Nach dem ersten Lauf des Workflows `Release` (er baut ab dem Merge von M6-07 bei jedem Merge, ohne Deploy): prüfen, ob die fünf Pakete öffentlich sind (seit A4 auch `earthx-worker`), sonst auf **Public** stellen (M1 = 1; **nicht zurücknehmbar**), unten | GitHub, Server | 15 min |
| 15 | Deploy-Schlüssel auf Ottos Rechner erzeugen, unten | Ottos Rechner | 5 min |
| 16 | Öffentlichen Teil auf dem Server eintragen, Host-Key lesen, `Match`-Block von sshd prüfen, unten | Server | 15 min |
| 17 | Umgebung `production` anlegen, unten | GitHub | 10 min |
| 18 | Probe des Schlüssels: `status` geht, jeder andere Befehl wird abgewiesen, unten | Ottos Rechner | 10 min |
| 19 | Repo-Variable `EARTHX_DEPLOY` = `on` (*Settings* → *Secrets and variables* → *Actions* → *Variables*, Reiter *Repository*); dann im letzten Lauf von `Release` *Re-run all jobs* (oder nächster Merge) | GitHub | 5 min + Lauf |
| 20 | Erster Deploy grün; im Log des Jobs `deploy` stehen `data_checksums: on` und `rolled out <commit>`; auf dem Server `release.sh status` | GitHub, Server | 15 min |
| 21 | **O-M1** (M6-05 §6.1), unten | Server | 20 min |
| 22 | **Abnahme 9.1 Punkt 3**, unten | GitHub, Server | 20 min |
| 23 | Rückmeldung an M6-13: Ausgabe von `release.sh status`, Exit-Codes aus 20 und 22, Zeilen aus `history.log` (enthalten keine Secrets, keine Domain) | — | 5 min |

**Schritt 14, Pakete öffentlich** (Bezeichnungen der Oberfläche nach der Doku von GitHub [S], in der Sitzung nicht gesehen):

1. **Prüfen:** GitHub → Profilbild oben rechts → *Your profile* → Reiter *Packages*. Jedes der fünf Pakete `earthx-postgres`, `earthx-app`, `earthx-worker`, `earthx-search`, `earthx-frontend` steht dort mit der Marke *Public* bzw. *Private*. Ein Paket fehlt: der Lauf von `Release` war nicht grün, erst das klären.
2. **Umstellen**, je Paket mit der Marke *Private*: Paket anklicken → rechts *Package settings* → ganz unten *Danger Zone* → *Change visibility* → *Public* wählen → den Namen des Pakets zur Bestätigung eintippen → *I understand the consequences, change package visibility*. Das lässt sich nicht zurücknehmen.
3. **Gegenprobe vom Server** (als Admin, ohne Anmeldung bei GHCR; die Referenzen stehen in der Zusammenfassung des Laufs von `Release`): für jede der fünf Referenzen `sudo docker pull <referenz mit @sha256:…>`. Erwartet: jedes Image kommt; „unauthorized“ oder „denied“ heißt, das Paket ist noch privat. Danach die Images wieder entfernen: `sudo docker image rm <referenz>`.

**Schritt 15, Schlüssel** (PowerShell; ohne Passphrase, weil der Workflow ihn ohne Eingabe nutzt; er darf auf dem Server nur `release.sh`):

```powershell
ssh-keygen -t ed25519 -N '' -C earthx-deploy -f $env:TEMP\earthx-deploy
```

**Schritt 16, auf dem Server** (als Admin). Die Zeile in `authorized_keys` hat die Form `command="/srv/earthx/betrieb/deploy/release.sh",restrict ssh-ed25519 AAAA… earthx-deploy`. Den öffentlichen Teil (`earthx-deploy.pub`, kein Secret) an der Eingabe einfügen:

```bash
sudo -u earthx bash --norc -c 'umask 077 && mkdir -p ~/.ssh && read -rp "public key: " k && printf "command=\"/srv/earthx/betrieb/deploy/release.sh\",restrict %s\n" "$k" >> ~/.ssh/authorized_keys'
sudo -u earthx cat /home/earthx/.ssh/authorized_keys | cut -c1-60
awk '{ print "earthx-prod", $1, $2 }' /etc/ssh/ssh_host_ed25519_key.pub
```

Die letzte Zeile ist der Wert für `DEPLOY_KNOWN_HOST` (nur der Alias `earthx-prod`, keine Adresse). Den Host-Key auf dem Server lesen, nicht per `ssh-keyscan` über das Netz.

Dann den `Match`-Block von sshd prüfen (`setup.sh` bricht schon ab, wenn er nicht wirkt; das hier ist die Gegenprobe von Hand):

```bash
sudo sshd -t && echo syntax-ok
sudo sshd -T -C user=earthx,host=localhost,addr=127.0.0.1 | grep -E '^(forcecommand|permittty|allowtcpforwarding|x11forwarding|permittunnel) '
sudo sshd -T -C user="$USER",host=localhost,addr=127.0.0.1 | grep -E '^(forcecommand|allowtcpforwarding) '
```

Erwartet: `syntax-ok`; für `earthx` `forcecommand /srv/earthx/betrieb/deploy/release.sh`, `permittty no`, `allowtcpforwarding no`, `x11forwarding no`, `permittunnel no`; für den Admin `forcecommand none` und `allowtcpforwarding local`. Weicht etwas ab: kein Go-Live, `setup.sh` erneut und den Drop-in `/etc/ssh/sshd_config.d/00-earthx.conf` ansehen.

**Schritt 17, Umgebung** (*Settings* → *Environments* → *New environment* `production`):

- *Deployment branches and tags*: *Selected branches and tags*, Regel `main`; **keine** *Required reviewers* (F5 = 1);
- *Environment secrets*: `DEPLOY_SSH_KEY` = Inhalt von `earthx-deploy` (privat), `DEPLOY_HOST` = Adresse des Servers;
- *Environment variables*: `DEPLOY_KNOWN_HOST` = Zeile aus Schritt 16;
- danach die lokale Kopie des privaten Schlüssels löschen: `Remove-Item $env:TEMP\earthx-deploy`. Den öffentlichen Teil behalten (Rotation, §9.3).

**Schritt 18, Probe** (vor dem Löschen in Schritt 17, mit dem privaten Schlüssel; `earthx` ist der Eintrag aus `~\.ssh\config`, nur Adresse und Port werden genutzt):

```powershell
ssh -n -o ConnectTimeout=15 -i $env:TEMP\earthx-deploy -o IdentitiesOnly=yes earthx@earthx status
ssh -n -o ConnectTimeout=15 -i $env:TEMP\earthx-deploy -o IdentitiesOnly=yes earthx@earthx bash
ssh -n -o ConnectTimeout=15 -i $env:TEMP\earthx-deploy -o IdentitiesOnly=yes earthx@earthx cat /etc/hostname
ssh -n -o ConnectTimeout=15 -i $env:TEMP\earthx-deploy -o IdentitiesOnly=yes earthx@earthx deploy 0 --probe-red
ssh -n -tt -o ConnectTimeout=15 -i $env:TEMP\earthx-deploy -o IdentitiesOnly=yes earthx@earthx
```

`-n` nach `docs/lokale-pruefung.md` (Blöcke mit SSH): ohne wartet `ssh` unter PowerShell 5.1 nach dem Ende auf die Konsole; `-tt` verlangt das Terminal trotzdem.

Erwartet: die erste zeigt `no release yet`; alle anderen enden mit `usage: release.sh …` (Exit 64), ohne Shell und ohne Ausgabe des Befehls; die letzte meldet zusätzlich, dass kein Terminal vergeben wird. Bekommt eine davon eine Shell oder führt sie den Befehl aus: Schritt 16 und `setup.sh` prüfen, kein Go-Live.

**Schritt 21, O-M1:** `measure-tiles` mit `cop-dem-glo-30` über das Rechteck aus M6-01 (aus Ottos Unterlagen, nie im Repo oder Log; das Skript gibt es nicht aus), Zoom 8–12, zweimal hintereinander (kalt, dann warm); dazu Q0 zum Host des Buckets wie `messung.sh` in M6-01. Als `earthx` mit `dc` aus dem Kopf dieses Handbuchs, die gemeinsame Sperre gehalten:

```bash
read -rp 'W,S,E,N: ' box
flock -s /run/lock/earthx.lock bash -c 'for run in kalt warm; do echo "== $run"; dc --profile measure run --rm measure-tiles cop-dem-glo-30 --bbox "$0" --zooms 8-12; done' "$box"; unset box
```

Auswertung nach M6-05 §6.1; Ergebnis als Zeile in die Rückmeldung (Schritt 23).

**Schritt 22, Abnahme 9.1 Punkt 3:**

1. **Ohne Handgriff:** einen kleinen PR (z. B. Doku) mergen; nach grüner CI zeigt der Lauf `Release` beide Jobs grün und `release.sh status` den neuen Commit.
2. **Absichtlich rot** (M9 = 1): auf dem Server als `earthx` die laufende Fassung mit `--probe-red`. Das Skript läuft alle Schritte (Secrets, Pull, Prüfsummen, Einmal-Läufe; ohne Dump, weil nichts neu ist), startet die Dienste mit denselben Images neu, wertet den Health-Check danach als rot und geht den echten Rückweg, wieder mit Neustart. Über SSH lehnt es den Schalter ab.

   ```bash
   . /var/lib/earthx/release/current.env
   /srv/earthx/betrieb/deploy/release.sh status > /tmp/vorher.txt
   /srv/earthx/betrieb/deploy/release.sh deploy "$EARTHX_RELEASE_COMMIT" "$EARTHX_IMAGE_POSTGRES" "$EARTHX_IMAGE_APP" "$EARTHX_IMAGE_WORKER" "$EARTHX_IMAGE_SEARCH" "$EARTHX_IMAGE_FRONTEND" --probe-red; echo "exit $?"
   /srv/earthx/betrieb/deploy/release.sh status | diff /tmp/vorher.txt - && echo unveraendert; rm /tmp/vorher.txt
   tail -n 1 /var/lib/earthx/release/history.log
   ```

   Erwartet: `exit 2`, „probe-red: the health check counts as red“ und „back on <commit>“, `unveraendert`, in `history.log` `probe-red <commit> back-on-current`, `dc ps` alle Dienste gesund. Die Dienste starten zweimal neu (Sekunden bis wenige Minuten Ausfall); darum zu einer ruhigen Zeit.
3. Danach `release.sh status`: der Commit aus 1 läuft.

### 10.2 Go-Live: ausgehende Adresse und Infoseite (M6-11)

Plan `docs/plans/m6/m6-11-ausgehende-ip.md`. Die Schritte tragen das Präfix N, damit sie nicht mit den Nummern anderer Aufgaben kollidieren. Dauer geschätzt [A], aktive Arbeit rund 1,5 Stunden.

Der `harvester` ruft mit `EARTHX_HARVESTER_SCHEDULE=on` ab dem ersten Start Quellen ab (Takt, Health-Check, `materialize`). Darum gilt „vor dem ersten Harvest vom Server“ schon für den ersten Deploy (Schritt 19). N1–N3 kommen vor §10 Schritt 4, weil die Werte in `compose.env` gehören: `check-secrets.sh` (Schritt 8) verlangt sie, und das Notfallpaket (Schritt 9) enthält sie dann.

| # | Schritt | Wo | vor | Dauer |
|---|---|---|---|---|
| N1 | **Anzeigename und Crawler-Token fest** (Q1 = 1, getrennt am 02.12.2026, `docs/ENTSCHEIDUNGSLOG.md`): `EARTHX_PUBLIC_NAME` ist der Anzeigename auf der Seite (ein Buchstabe, dann Buchstaben, Ziffern, `.`, `_`, `-`; bis 32 Zeichen). `EARTHX_CRAWLER_AGENT` ist das Token im User-Agent und das, was Betreiber in `robots.txt` schreiben: nur `A`–`Z`, `a`–`z`, `_`, `-`, 1 bis 32 Zeichen, **kein Punkt** (RFC 9309 §2.2.1). Beide Werte nur als Variablen in `compose.env`, nicht im Repo, in Issues oder Rückmeldungen; `check-secrets.sh` prüft die Form. Das Token danach nicht mehr ohne Übergang ändern (§11); `EARTHX_CRAWLER_AGENT_FORMER` bleibt bis zum ersten Wechsel leer, das Token der lokalen Läufe zählt von selbst (M6-32); der Anzeigename darf sich ändern; er steht auch im Titel und in den Meta-Angaben von `index.html` (der Proxy setzt ihn bei jedem Aufruf escaped ein), in den Datensatz-Seiten und in den Texten der Downloads, so dass `api`, `tiler`, `worker` und `proxy` ihn brauchen (`compose.prod.yaml`) | Otto | Schritt 4 | — |
| N2 | **Funktionsadresse** unter der Domain mit Weiterleitung an Ottos Postfach beim Registrar (Q3 = 1); Probe-Mail von einem fremden Konto. Ist die Weiterleitung nicht kostenlos: erst Rückfrage. Wert: `EARTHX_CONTACT` | Registrar | Schritt 4 | 15 min |
| N3 | **Name des Servers** (Q6 = 2): eine Subdomain nur für den Server, nicht die Domain selbst; Wert `EARTHX_SERVER_NAME`. Beim Registrar `A` und `AAAA` dieses Namens auf die Adressen, mit denen der Server hinausgeht (unten). Kein Zertifikat, keine Seite unter diesem Namen | Registrar, Server | Schritt 4 | 10 min |
| N4 | **Antwort des Hosters zu O4** liegt vor: Ist ein höflicher Harvest über Tausende Hosts mit den Regeln von Hetzner vereinbar (M6-Plan §11)? Ohne Antwort oder bei „nein“ kein Deploy mit Takt; Rückmeldung an M6-13. **Frist seit 03.12.2026: vor der Bestellung** (`docs/go-live.md` V2) | Hetzner-Support | Bestellung | Wartezeit |
| N5 | **Reverse-DNS** in Robot (*Server* → *IPs*): PTR derselben IPv4 und IPv6 auf den Namen aus N3 | Robot | Schritt 19 | 10 min |
| N6 | **Prüfbefehl** unten, nach Ablauf der TTL: vier Zeilen `ok` | Server | Schritt 19 | 5 min + TTL |

**Nachtrag N4 (M6-29 F1 = 1, Otto 16.12.2026; eingetragen mit M6-30):** Die Antwort des Hosters liegt vor (Crawling erlaubt, solange Gepflogenheiten und `robots.txt` eingehalten werden; Scannen fremder IPs verboten). N4 gilt als erfüllt, **wenn vor dem ersten Deploy mit Takt und Harvest** V1–V4 aus `docs/plans/m6/m6-29-harvest-ohne-scan.md` §4 (Aufgabe M6-30, `docs/plans/m6/m6-30-harvest-ohne-scan-muster.md`) und V8 (M6-31, gebaut in #555) gebaut sind. Stand 17.12.2026: V8 gebaut (#555), V1 und V2 gebaut (#560), V3, V4 und dazu V5 gebaut mit PR 2 von M6-30; N4 ist erfüllt, sobald dieser auf `main` liegt. Fehlt eines davon, ist N4 nicht erfüllt: kein Deploy mit Takt.

**Adressen für N3 und N5** (als Admin, nur am eigenen Bildschirm; nicht in Rückmeldungen, Issues oder das Repo). `ip route get` auf eine Dokumentationsadresse sendet nichts; `src` ist die Adresse, mit der der Server hinausgeht:

```bash
ip -4 route get 192.0.2.1 | sed -n 's/.* src \([^ ]*\).*/\1/p'
ip -6 route get 2001:db8::1 | sed -n 's/.* src \([^ ]*\).*/\1/p'
```

**N7–N10 nach Schritt 20** (erster Deploy grün):

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| N7 | Seite ohne Anmeldung, unten | Server | 2 min |
| N8 | User-Agent der Dienste, unten | Server | 5 min |
| N9 | **Abnahme 9.1 Punkt 9:** Sperre privater Netze aus jedem Dienst mit ausgehenden Anfragen, unten | Server | 10 min |
| N10 | Rückmeldung an M6-13: die `ok`-/`FEHLER`-Zeilen aus N6, N7, N8, N9 (enthalten keine Adresse und keinen Namen), Datum der Antwort aus N4 | — | 5 min |

**N6, Reverse-DNS mit passendem Vorwärtseintrag** (als Admin; liest den Namen aus `compose.env`, gibt weder ihn noch eine Adresse aus).

```bash
(
name=$(sudo sed -n 's/^EARTHX_SERVER_NAME=//p' /etc/earthx/secrets/compose.env)
for fam in 4 6; do
  rr=A; probe=192.0.2.1; [ "$fam" = 6 ] && { rr=AAAA; probe=2001:db8::1; }
  ip=$(ip -"$fam" route get "$probe" | sed -n 's/.* src \([^ ]*\).*/\1/p')
  for r in 1.1.1.1 9.9.9.9; do
    ptr=$(dig +short -x "$ip" @"$r" | sed 's/\.$//')
    if [ -n "$name" ] && [ "$ptr" = "$name" ] && dig +short "$rr" "$name" @"$r" | grep -qxF "$ip"; then
      echo "ok      IPv$fam ueber $r: PTR zeigt auf den Servernamen, $rr zeigt zurueck"
    else
      echo "FEHLER  IPv$fam ueber $r: PTR oder $rr passt nicht"
    fi
  done
done
)
```

**N7, Seite** (als `earthx` mit `dc` aus dem Kopf dieses Handbuchs): erwartet `200 text/html; charset=utf-8` ohne Anmeldung und so viele Zeilen wie Hosts in `hosts.yaml`.

```bash
. /etc/earthx/secrets/compose.env
curl -s -o /tmp/crawler.html -w '%{http_code} %{content_type}\n' "https://$EARTHX_DOMAIN/about/crawler"
echo "Zeilen $(grep -c '^<tr><td>' /tmp/crawler.html), Hosts $(grep -c '^  [a-z0-9.-]*:$' /srv/earthx/betrieb/backend/catalog/hosts.yaml)"; rm /tmp/crawler.html
```

**N8, User-Agent** (als `earthx`): jeder Dienst trägt das Crawler-Token, den Commit des Release und den Link auf die Seite. `release.sh` setzt den Commit beim Tausch der Dauerdienste (Q8 = 1); ein Dienst mit `…/dev (…)` läuft noch aus einem Start ohne `release.sh`.

```bash
. /etc/earthx/secrets/compose.env; . /var/lib/earthx/release/current.env
want="$EARTHX_CRAWLER_AGENT/$EARTHX_RELEASE_COMMIT (+https://$EARTHX_DOMAIN/about/crawler)"
for s in api tiler worker harvester; do
  [ "$(dc exec -T "$s" printenv EARTHX_USER_AGENT)" = "$want" ] && echo "ok      $s" || echo "FEHLER  $s"
done
[ "$(dc --profile harvest run --rm --no-deps --entrypoint printenv harvest-linkcheck EARTHX_USER_AGENT)" = "$want" ] && echo "ok      harvest-linkcheck" || echo "FEHLER  harvest-linkcheck"
```

**N9, Sperre aus den Diensten** (als Admin). Wie M6-05 §5.3 zählt „abgewiesen“ nur, wenn der Zähler der Sperre dabei steigt; ein Fehlschlag der Verbindung allein beweist nichts. Geprüft werden die laufenden Dienste, ein Einmal-Lauf mit dem Image des Release im Netz des Projekts (wie ein Harvest-Schritt) und der Proxy, dieser auch über IPv6.

```bash
(
blocked() { sudo "$1" -L EARTHX-BLOCKED -v -n -x | awk '/REJECT/ { print $1 }'; }
probe() {
  local what=$1 ipt=$2 target=$3 before; shift 3
  before=$(blocked "$ipt")
  "$@" >/dev/null 2>&1
  if [ "$(blocked "$ipt")" -gt "$before" ]; then echo "ok      $what -> $target abgewiesen"; else echo "FEHLER  $what -> $target nicht abgewiesen"; fi
}
py='import socket, sys; s = socket.socket(); s.settimeout(5); s.connect_ex((sys.argv[1], 80))'
app=$(sudo sed -n 's/^EARTHX_IMAGE_APP=//p' /var/lib/earthx/release/current.env)
for t in 10.0.0.1 169.254.169.254; do
  for s in api tiler worker harvester; do probe "$s" iptables "$t" sudo docker exec "earthx-$s-1" python -c "$py" "$t"; done
  probe einmal-lauf iptables "$t" sudo docker run --rm --network earthx_default --entrypoint python "$app" -c "$py" "$t"
  probe proxy iptables "$t" sudo docker exec earthx-proxy-1 wget -q -T 5 -O /dev/null "http://$t/"
done
probe proxy ip6tables fc00::1 sudo docker exec earthx-proxy-1 wget -q -T 5 -O /dev/null 'http://[fc00::1]/'
)
```

Erwartet: 13 Zeilen `ok`. Eine Zeile `FEHLER`: kein Go-Live; `sudo iptables -S DOCKER-USER`, `systemctl status earthx-docker-user` und das Netz des Dienstes (`sudo docker inspect -f '{{json .NetworkSettings.Networks}}' earthx-<dienst>-1`) ansehen.

### 10.3 Go-Live: Sicherung (M6-08)

Schritte 1–9 nach §10 Schritt 8 und **vor dem ersten Deploy (§10.1)**: `check-secrets.sh` verlangt ab M6-08 die Dateien der Sicherung, und `release.sh` (M6-07) startet ohne sie nicht. Schritte 10 und 11 **nach dem ersten Deploy**: Die Sicherung liest aus dem laufenden `postgres` (`docs/go-live.md` P5.1). Plan: `docs/plans/m6/m6-08-sicherung.md` (§7 Rechte, §6 Werkzeug). Bucket-Name, Konto- und Application-ID stehen nur im Passwortmanager und in `compose.env`, nie im Repo oder Chat. Dauer geschätzt [A], aktive Arbeit rund 1,5 Stunden.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| 1 | **Konto bei Scaleway**, eigenes, nicht über das Hetzner-Konto erreichbar (S13); 2FA an (TOTP oder Passkey), Wiederherstellungscodes in Passwortmanager und auf Papier (S14) | Console | 15 min |
| 2 | **Projekt** `earthx-sicherung`, nur für die Sicherung (IAM-Rechte gelten je Projekt) | Console | 2 min |
| 3 | **Bucket** in `fr-par`, Klasse Standard (Multi-AZ); **beim Anlegen Versionierung und Object Lock aktivieren** | Console | 5 min |
| 4 | **eigener API-Schlüssel** für die Einrichtung, im Projekt, **Ablauf nach einem Tag** | Console | 3 min |
| 5 | Standard-Aufbewahrung, Lebenszyklus, Bucket Policy mit dem Schlüssel aus 4 (unten) | Ottos Rechner | 20 min |
| 6 | **Application** `earthx-backup` ohne Policy (kein Permission Set), ein API-Schlüssel **ohne Ablauf** (Rotation jährlich, §9.3); Application-ID in den Passwortmanager und in `policy.json` | Console | 5 min |
| 7 | S6, S7, S16, S17 und die Einstellungen auf dem Server (unten) | Server | 10 min |
| 8 | `check-secrets.sh`: alles `ok` bis auf die Images | Server | 2 min |
| 9 | **Proben** mit `deploy/backup/probe-bucket.sh` (unten): `probe: all as wanted` | Ottos Rechner | 10 min |
| 10 | **erste Sicherung von Hand** (§12.2), im Journal `done`; danach Notfallpaket neu (§9.4, jetzt mit der age-Identität) | Server | 10 min |
| 11 | Rückmeldung an die Sitzung von M6-13: Ausgabe von Schritt 8, 9 und 10 (enthält keine Werte) | — | 5 min |
| 12 | **nach 33 Tagen (O-S2):** mit einem neuen kurzlebigen Schlüssel prüfen, dass es keine Version älter als 33 Tage gibt (unten); sonst löscht der Lebenszyklus nicht | Ottos Rechner | 10 min |

**Schritt 5, auf Ottos Rechner.** Drei Dateien in einem Ordner `scaleway` neben dem Checkout anlegen; `<bucket>`, `<application-id>` und `<user-id>` (Ottos eigene, Console → IAM) ersetzen. Die Application-ID entsteht in Schritt 6: Schritt 6 vor dem Schreiben von `policy.json` erledigen.

`lock.json` — jede neue Version ist 30 Tage im Modus COMPLIANCE gesperrt:

```json
{"ObjectLockEnabled": "Enabled", "Rule": {"DefaultRetention": {"Mode": "COMPLIANCE", "Days": 30}}}
```

`lifecycle.json` — nach 31 Tagen wird die aktuelle Version zur alten (Löschmarke), alte Versionen gehen einen Tag später, verwaiste Löschmarken danach (Versionierung, Zusatz Otto zu N1):

```json
{"Rules": [
  {"ID": "expire-after-lock", "Status": "Enabled", "Filter": {"Prefix": ""},
   "Expiration": {"Days": 31}, "NoncurrentVersionExpiration": {"NoncurrentDays": 1}},
  {"ID": "orphaned-delete-markers", "Status": "Enabled", "Filter": {"Prefix": ""},
   "Expiration": {"ExpiredObjectDeleteMarker": true}}
]}
```

`policy.json` — die Application darf nur hochladen, lesen und auflisten. Nicht darin und damit verboten (Scaleway erlaubt nur, was genannt ist; Deny wirkt dort nicht): `PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention`, `DeleteObject`, `DeleteObjectVersion`, `AbortMultipartUpload`, alles an Bucket, Lock, Policy und Lebenszyklus. rclone braucht nicht mehr: jede Datei ist ein einzelner PUT (Teile ≤ 4 GiB, also kein Multipart), ohne Anlegen oder Prüfen des Buckets und ohne HEAD vor oder nach dem PUT (`--s3-no-check-bucket`, `--no-check-dest`, `--s3-no-head`); Lesen braucht `GetObject` (HEAD und GET) und `ListBucket` (Plan §6). Otto steht mit allen Rechten darin, sonst sperrt die Policy auch ihn aus:

```json
{"Version": "2023-04-17", "Id": "earthx-backup", "Statement": [
  {"Sid": "Owner", "Effect": "Allow", "Principal": {"SCW": "user_id:<user-id>"},
   "Action": "s3:*", "Resource": ["<bucket>", "<bucket>/*"]},
  {"Sid": "BackupList", "Effect": "Allow", "Principal": {"SCW": "application_id:<application-id>"},
   "Action": "s3:ListBucket", "Resource": "<bucket>"},
  {"Sid": "BackupObjects", "Effect": "Allow", "Principal": {"SCW": "application_id:<application-id>"},
   "Action": ["s3:PutObject", "s3:GetObject"], "Resource": "<bucket>/*"}
]}
```

Dann in PowerShell, im Checkout (die AWS CLI 2.22.35 schickt bei Lock, Lebenszyklus und Policy `Content-MD5`; ab 2.23 schickt sie CRC-Prüfsummen, die Scaleway laut einer Status-Meldung nicht annahm [S]):

```powershell
docker run --rm -it -v ${PWD}\..\scaleway:/s:ro -v ${PWD}\deploy\backup:/b:ro --entrypoint bash amazon/aws-cli:2.22.35@sha256:6977c83ae3dc99f28fcf8276b9ea5eec33833cd5be40574b34112e98113ec7a2
```

Im Container (Schlüssel aus Schritt 4 verdeckt eingeben):

```bash
read -rsp 'access key: ' AWS_ACCESS_KEY_ID; echo; read -rsp 'secret key: ' AWS_SECRET_ACCESS_KEY; echo; export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION=fr-par
s3() { aws --endpoint-url https://s3.fr-par.scw.cloud s3api "$@"; }
s3 put-object-lock-configuration --bucket '<bucket>' --object-lock-configuration file:///s/lock.json
s3 put-bucket-lifecycle-configuration --bucket '<bucket>' --lifecycle-configuration file:///s/lifecycle.json
s3 put-bucket-policy --bucket '<bucket>' --policy file:///s/policy.json
s3 get-object-lock-configuration --bucket '<bucket>'
```

Erwartet: drei Befehle ohne Ausgabe, der letzte zeigt `COMPLIANCE` und `30`. Den Ordner `scaleway` danach löschen (die IDs stehen im Passwortmanager).

**Schritt 7, auf dem Server**, in der Shell aus §9:

```bash
mkdir -p backup monitoring && read -rsp 'access key: ' v && printf '%s\n' "$v" > backup/s3_access_key && read -rsp 'secret key: ' v && printf '%s\n' "$v" > backup/s3_secret_key; unset v; echo
age-keygen -o backup/age_identity && age-keygen -y backup/age_identity > backup/age_recipient
: > monitoring/backup_heartbeat_url && : > monitoring/restore_test_heartbeat_url
printf 'EARTHX_BACKUP_BUCKET=%s\nEARTHX_BACKUP_REGION=fr-par\n' '<bucket>' >> compose.env
/srv/earthx/betrieb/deploy/check-secrets.sh
```

`age-keygen` zeigt nur den öffentlichen Schlüssel. Die beiden Herzschläge bleiben leer (aus), bis M6-09 die URLs liefert (S16, S17).

**Schritt 9, Proben** (Zusatz Otto zu N1), im Container aus Schritt 5; das Skript fragt Region, Bucket, den Schlüssel von `earthx-backup` (Schritt 6, aus dem Passwortmanager) und den eigenen Schlüssel (Schritt 4) verdeckt ab und gibt je Probe `ok` oder `FAIL` aus, nie einen Schlüssel oder den Bucket:

```bash
bash /b/probe-bucket.sh
```

| Probe | erwartet |
|---|---|
| Versionierung, Standard-Aufbewahrung, Lebenszyklus (alte Versionen, verwaiste Löschmarken) | wie in Schritt 5 gesetzt |
| PUT ohne `Content-MD5` (O-S3) | nur notiert, beides ist `ok` |
| PUT mit `Content-MD5`, GET, LIST durch `earthx-backup` | geht; das Objekt ist ≥ 29 Tage COMPLIANCE gesperrt |
| DELETE (Löschmarke und Version), kürzere Sperrfrist, Legal Hold, Lock-Konfiguration, Lebenszyklus, Policy, Versionierung durch `earthx-backup` | abgelehnt. Jeder Versuch sendet, was schon da ist; geht einer wider Erwarten durch, ändert er nichts |
| PUT mit kürzerer Sperrfrist im Kopf (`x-amz-object-lock-retain-until-date`, 1 Tag) | abgelehnt oder ignoriert: das Objekt hat danach die Standardfrist |
| DELETE der gesperrten Version mit Ottos Schlüssel, auch mit Bypass (O-S1) | abgelehnt |

Bei einem `FAIL`: kein Go-Live der Sicherung, Ausgabe an die Sitzung von M6-08 bzw. M6-13. Gibt die Bucket Policy der Application ohne Permission Set gar keinen Zugriff (PUT `FAIL` mit `AccessDenied`): der Application `ObjectStorageObjectsRead` und `ObjectStorageObjectsWrite` im Projekt geben und die Proben wiederholen; die Policy muss dann die Proben „kürzere Sperrfrist“, „Legal Hold“ und „Lock-Konfiguration“ weiter ablehnen, sonst Rückmeldung (Plan §7). Die Probeobjekte liegen unter `probe/` und laufen nach 30 Tagen mit dem Lebenszyklus ab.

**Schritt 12, nach 33 Tagen (O-S2):** wie Schritt 5 in den Container, mit einem neuen kurzlebigen eigenen Schlüssel:

```bash
s3 list-object-versions --bucket '<bucket>' --query "length(Versions[?LastModified<='$(date -u -d '-33 days' +%Y-%m-%dT%H:%M:%S)'])"
```

Erwartet `0`. Eine größere Zahl heißt, der Lebenszyklus löscht nicht: Rückmeldung, dann die Regeln prüfen. Der Restore-Test (M6-08 PR 2) meldet das Alter des ältesten Objekts danach jeden Monat.

### 10.4 Go-Live: Überwachung (M6-09)

Ü0 vor dem ersten Deploy (§10.1 Schritt 19), alles Übrige danach. Plan `docs/plans/m6/m6-09-ueberwachung.md` §3, §7, §8. Dauer geschätzt [A], aktive Arbeit rund 1,5 Stunden. Kein Name des Servers, keine Domain und keine Adresse in Namen oder Beschreibungen der Checks.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| Ü0 | **Vor dem ersten Deploy:** die Dateien S9a–S9e leer anlegen, unten. `check-secrets.sh` verlangt sie, und `release.sh` bricht ohne sie ab; leer heißt aus | Server | 2 min |
| Ü1 | Bedingungen der Gratis-Tarife lesen (healthchecks.io: Nutzung durch ein öffentliches Projekt, sonst Business für Open Source; Better Stack: „personal projects“); Preise prüfen | Ottos Rechner | 10 min |
| Ü2 | Konto bei healthchecks.io mit 2FA (S13); unter *Account Settings* → *Email Reports* stündliche Erinnerung, solange ein Check rot ist | healthchecks.io | 10 min |
| Ü3 | ntfy-App auf dem Telefon; Thema im Passwortmanager erzeugen: zufällig, 32 bis 64 Zeichen aus `A-Z a-z 0-9 _ -` (S9d; auf ntfy.sh ist der Name das Passwort); in der App abonnieren (Server ntfy.sh) | Telefon | 10 min |
| Ü4 | In healthchecks.io die Integrationen *Email* und *ntfy* (Server `https://ntfy.sh`, das Thema aus Ü3) anlegen | healthchecks.io | 10 min |
| Ü5 | Checks anlegen, je mit beiden Integrationen: `watch-critical` und `watch-warning` (Periode 5 min, Schonfrist 10 min); `backup` (1 Tag, 2 h; S16); `restore-test` (30 Tage, 5 Tage; S17). `harvest` legt M6-10 an | healthchecks.io | 15 min |
| Ü6 | Die Ping-URLs auf den Server, unten | Server | 10 min |
| Ü7 | Better Stack: Konto mit 2FA, ein HTTP-Monitor auf `https://<domain>/health`, Erwartung 200, Ablauf des Zertifikats an, Alarm per E-Mail; **keine Zugangsdaten** im Monitor (der Proxy nimmt `/health` von der Sperre aus) | Better Stack | 15 min |
| Ü7b | Beszel einrichten (§13.1) | Server, Ottos Rechner | 20 min |
| Ü8 | Probe, unten | Server, Telefon | 10 min |
| Ü9 | **Abnahme 9.1 Punkt 7**, unten | Server, Telefon | 40 min |
| Ü10 | Rückmeldung an M6-13: Uhrzeiten der Alarme und Entwarnungen aus Ü9 (aus Mail und App), Ausgabe von Ü8 (enthält keine Domain, keine URL) | — | 5 min |

**Ü0, leere Dateien** (in der Shell aus §9):

```bash
mkdir -p -m 0700 monitoring
for f in watch_critical_heartbeat_url watch_warning_heartbeat_url harvest_heartbeat_url ntfy_topic beszel_hub_key; do [ -e monitoring/$f ] || : > monitoring/$f; done
/srv/earthx/betrieb/deploy/check-secrets.sh | grep monitoring/
```

Erwartet: je Datei `ok    monitoring/…: empty, off`.

**Ü6, URLs auf den Server** (in der Shell aus §9; je URL aus healthchecks.io in die verdeckte Eingabe; leer lassen schaltet einen Herzschlag aus):

```bash
mkdir -p -m 0700 monitoring
for name in watch_critical watch_warning backup restore_test; do read -rsp "$name: " v; echo; printf '%s\n' "$v" > monitoring/${name}_heartbeat_url; done; unset v
ls -l monitoring
```

Die Dateien von S16 und S17 legt M6-08 schon leer an (§10.3), die von S9a und S9b Ü0; die Schleife überschreibt sie. `harvest_heartbeat_url` (S9c) bleibt leer, bis M6-10 den Check anlegt. Dann das Thema aus Ü3 für den Rückfallweg (S9d) und die Prüfung:

```bash
read -rsp 'ntfy topic: ' v; echo; printf '%s\n' "$v" > monitoring/ntfy_topic; unset v
/srv/earthx/betrieb/deploy/check-secrets.sh | grep monitoring/
```

Erwartet: `form` für jede gefüllte Datei, keine Zeile `FAIL` (zwei gleiche URLs meldet das Skript).

**Ü8, Probe:**

```bash
sudo -u earthx earthx-watch --dry-run; echo "exit $?"
sudo systemctl start earthx-watch.service && journalctl -t earthx-watch -n 5 --no-pager
systemctl list-timers earthx-watch.timer --no-pager
```

Erwartet: `exit 0` und nur `ok`-Zeilen (sonst erst die Befunde lösen, §13); danach `heartbeat watch_critical: ok sent` und `heartbeat watch_warning: ok sent`; in healthchecks.io beide Checks grün; der Timer läuft. Better Stack zeigt den Monitor grün.

**Ü9, Abnahme 9.1 Punkt 7.** Jeder Teil erwartet eine Mail und eine Push-Nachricht, danach die Entwarnung. Zu einer ruhigen Zeit.

1. **Gestoppter Dienst** (als `earthx` mit `dc` aus dem Kopf dieses Handbuchs; Jobs warten nur):

   ```bash
   dc stop worker
   ```

   Erwartet nach höchstens 5 min: `watch-critical` rot, im Text `service worker: exited`. Dann `dc start worker`; nach dem nächsten Lauf grün.
2. **Ausgebliebener Herzschlag:** `sudo systemctl stop earthx-watch.timer`. Erwartet nach 15 min: `watch-critical` und `watch-warning` rot (kein Signal mehr). Dann `sudo systemctl start earthx-watch.timer`; nach dem nächsten Lauf beide grün.
3. **Fast volle Platte, gefahrlos:** eine eigene `tmpfs` von 64 MiB im RAM, zu 95 % gefüllt; die echte Platte und die Plattform bleiben unberührt:

   ```bash
   sudo mkdir -p /mnt/earthx-fill && sudo mount -t tmpfs -o size=64m earthx-fill /mnt/earthx-fill
   sudo fallocate -l 61m /mnt/earthx-fill/probe
   sudo -u earthx earthx-watch --extra-disk /mnt/earthx-fill; echo "exit $?"
   sudo umount /mnt/earthx-fill && sudo rmdir /mnt/earthx-fill
   ```

   Erwartet: `exit 1`, `CRITICAL  disk /mnt/earthx-fill: 95 % used, 0 GiB free`, `watch-critical` rot; der nächste Lauf des Timers meldet grün.

Kommt eine Nachricht nicht an: in healthchecks.io unter dem Check die Pings und das Protokoll der Benachrichtigungen ansehen; Integration testen (*Test!*). Kein Go-Live der Überwachung, bis alle drei Teile ankommen.

### 10.5 Go-Live: Harvest (M6-10)

Plan `docs/plans/m6/m6-10-harvest-server.md` §7.4, §8. Nach §10.1 (erster Deploy) und §10.4 (Überwachung). Der Timer läuft seit `setup.sh`; solange S8 leer ist, überspringt systemd jeden Start (`ConditionFileNotEmpty` in `earthx-harvest.service`): kein Lauf, keine Ernte, keine Unit in `systemctl --failed`, kein Befund des Wächters, kein Herzschlag. Im Journal steht dann je Nacht nur `… was skipped because of an unmet condition check` (`journalctl -u earthx-harvest -n 5`). Die App kommt darum erst nach der Entscheidung F14 (H2). Der Takt im `harvester` ruft dagegen schon ab dem ersten Deploy Quellen ab (§14). Dauer geschätzt [A], aktive Arbeit rund 2 Stunden ohne die Erstbefüllung.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| H1 | **Vorher:** O4 (Antwort von Hetzner zum Harvest über viele Hosts) liegt vor; `SHOW data_checksums` ist `on` (§10.1); M6-10 PR 2 ist in `main` (der Check „Harvest data paths“ liegt dort) | Ottos Rechner, Server | 5 min |
| H2 | **Entscheidung F14 abfragen** (Erstbefüllung, unten). Frist: vor der Bestellung. Ohne Entscheidung kein Schritt ab H3 | — | — |
| H3 | **Erstbefüllung** nach H2: bei Weg 2 den Dump jetzt einspielen (unten); bei Weg 1 oder 3 nichts, die Läufe ab H8 sind die Erstbefüllung | Server | 0 bzw. 1–2 h |
| H4 | **Ruleset `main`:** PR Pflicht; **keine** Pflicht-Freigabe durch ein Review (sonst lehnt GitHub jeden Merge der App ab, M5-67 §11); Pflicht-Checks die vier aus `ci.yml` und „Harvest data paths“; kein Force-Push, kein Löschen; keine Ausnahme für die App | GitHub | 10 min |
| H5 | **GitHub-App anlegen** und nur in diesem Repo installieren (unten); privaten Schlüssel nach S8, Client-ID in `compose.env`; `check-secrets.sh`; neues Notfallpaket (§9.4) | GitHub, Server | 30 min |
| H6 | **Repo-Variable** `HARVEST_APP_LOGIN` = `<slug>[bot]` (unten) | GitHub | 2 min |
| H7 | Check `harvest` beim Herzschlag-Dienst (§10.4 Ü5): Periode **1 Tag**, Schonfrist **10 h**, beide Integrationen; URL nach S9c, unten | healthchecks.io, Server | 10 min |
| H8 | **Ein Lauf von Hand** und das Ergebnis prüfen, mit O13 und R12 (unten) | Server, GitHub | 15 min + Lauf |
| H9 | **Doppelklick umstellen** (eigener kleiner Auftrag, erst jetzt): kleinste Änderung unten | Repo | Auftrag |
| H10 | **Ruleset `harvest/*`:** Anlegen, Ändern, Löschen nur für die App (Bypass-Liste) und Otto. Erst nach H9, solange der Doppelklick noch pusht | GitHub | 5 min |

**H2, Erstbefüllung (F14, offen):** Otto hat F14 am 30.11.2026 18:43 wieder geöffnet (`adr/0042` §8.3). Beide Wege und ihre Folgen stehen im Plan M6-10 §8. Kurz zur Antwort:

1. **Neu ernten, Dump nur als Rückfall** (Empfehlung im Plan): Die Läufe ab H8 ernten vom leeren Cluster aus; grob 1–2 Wochen, bis alles geprüft ist. Bleibt die Ernte hängen (O4, Sperren durch Quellen), wird ein Dump nach Weg 2 eingespielt.
2. **Dump der lokalen Datenbank:** am selben Tag; Weg wie Stufe 3 des Rückwegs (`m6-08-sicherung.md` §3a, §4c; §12.4). Vorher prüfen und bereinigen, was nicht auf den Server darf (Einträge mit `EARTHX_PROFILE=local`, BIOMASS, Testdaten).
3. **Neu ernten ohne Rückfall.**

**H5, GitHub-App** (Plan M6-10 §7.1; die Bezeichnungen der Oberfläche können abweichen):

1. Unter *Settings → Developer settings → GitHub Apps → New GitHub App*: Name frei (daraus wird der Slug), Homepage die Adresse des Repos, **Webhook aus** (*Active* abwählen), installierbar nur in Ottos Konto.
2. Rechte unter *Repository permissions*: **Contents** und **Pull requests** *Read and write*, **Metadata** *Read-only*; alles andere *No access*, insbesondere **kein Workflows** (die App darf `.github/workflows/` nicht ändern, Plan §7.3). Kein Recht **Checks** (R12 = 2, Plan §12b): Das Repo ist öffentlich, und Check-Runs öffentlicher Repos lassen sich ohne dieses Recht lesen.
3. *Install App* → nur dieses Repo (*Only select repositories*).
4. Auf der Seite der App: die **Client-ID** notieren, *Generate a private key*; der Browser lädt eine `.pem`-Datei.
5. Auf dem Server, in der Shell aus §9: die Client-ID in `compose.env` eintragen (`nano compose.env`, Zeile `EARTHX_HARVEST_APP_CLIENT_ID=`), dann den Schlüssel einfügen. Er erscheint dabei im eigenen Terminal wie der Hash bei S5; danach `clear`.

```bash
cat > github-app/private_key.pem
```

Den Inhalt der `.pem`-Datei einfügen, dann `Strg-D`. Prüfen:

```bash
/srv/earthx/betrieb/deploy/check-secrets.sh | grep -e github-app -e APP_CLIENT
```

Erwartet: `ok` für Datei und Einstellung, keine Zeile `FAIL`. Halbe Angaben (nur Schlüssel oder nur Client-ID) und ein Schlüssel ohne die Form `-----BEGIN … PRIVATE KEY-----` sind `FAIL`. Danach ein neues Notfallpaket (§9.4) und die heruntergeladene `.pem`-Datei auf Ottos Rechner löschen; der Schlüssel steht dann nur auf dem Server und im Paket.

**H6, Repo-Variable:** *Settings → Secrets and variables → Actions → Variables → New repository variable*, Name `HARVEST_APP_LOGIN`, Wert `<slug>[bot]` mit dem Slug aus H5 (er steht in der Adresse der App-Seite). Kein Secret: Der Check „Harvest data paths“ erkennt daran PRs der App auch außerhalb von `harvest/*` (R9).

**H7, URL des Herzschlags** (in der Shell aus §9):

```bash
read -rsp 'harvest: ' v; echo; printf '%s\n' "$v" > monitoring/harvest_heartbeat_url; unset v
/srv/earthx/betrieb/deploy/check-secrets.sh | grep monitoring/harvest
```

Erwartet: `form` für die Datei, keine Zeile `FAIL`.

**H8, ein Lauf von Hand** (der Timer ist seit `setup.sh` an):

```bash
sudo systemctl start --no-block earthx-harvest.service
journalctl -t earthx-harvest -f
```

Erwartet: `Harvest-Lauf …`, je Quelle `Ernte …`, `PR <n> offen, warte auf die Pflicht-Checks …`, am Ende `FERTIG: PR <n> gemergt. …`; der erste Lauf ist ein Probelauf (Titel `… (trial)`, nichts freigegeben). In GitHub ist der PR von `<slug>[bot]`, die fünf Pflicht-Checks sind grün, der Merge ist ein Merge-Commit, der Branch ist gelöscht, und der Workflow `Release` deployt danach wie bei jedem Merge. In healthchecks.io der Check `harvest` erst „started“, dann grün; `systemctl list-timers earthx-harvest.timer --no-pager` nennt den nächsten Lauf um 20:15 UTC. Zwei Punkte zeigt erst dieser Lauf:

- **O13, CI für PRs der App:** Erwartet ist, dass sie anlaufen: Nur Ereignisse des eingebauten `GITHUB_TOKEN` starten keine Workflows, das Token einer eigenen App ist davon nicht betroffen (Plan §12b). Laufen die Checks im PR trotzdem nicht an, endet der Lauf nach 90 min mit `FEHLER in Checks: nicht gruen (pending)`; der PR bleibt offen, nichts gemergt. Dann den PR von Hand ansehen und an die Sitzung von M6-13 melden.
- **R12, Lesen der Checks:** Erwartet ist, dass das Token die Check-Runs ohne eigenes Recht liest (R12 = 2, Plan §12b). Endet der Lauf trotzdem sofort mit `FEHLER in Checks: nicht lesbar (HTTP …, Recht der App?)`, ist **R12 = 1 der Rückweg**: der App *Checks: Read-only* geben, in der Installation die neuen Rechte annehmen und in einem kleinen Folge-PR das Token in `app_token` auch mit `checks: "read"` anfordern (das Token bekommt nur die Rechte, die der Lauf verlangt). Den offenen PR mergt Otto bis dahin von Hand, wenn er grün ist.

Bei anderem `FEHLER` oder `BELEGT`: §14.

**H9, kleinste Änderung am Doppelklick** (`scripts/harvest-cycle.ps1`; bis dahin bleibt er der einzige Harvest-Weg und erzeugt PRs). Ziel: Ottos Lauf ist nur noch ein Probelauf; er pusht nichts, öffnet und schließt keine PRs und braucht `gh` nicht mehr. Die Folge der Compose-Dienste bleibt gleich (der Gleichlauf-Test in `backend/tests/test_deploy_harvest.py` prüft sie; der Test `test_the_windows_script_is_left_alone` dort wird mit diesem Auftrag angepasst).

1. **Prüfen:** `gh` aus der Liste der Werkzeuge nehmen und die Zeile mit `gh auth status` streichen; ebenso in `Install`.
2. **Aufräumen:** den Schritt mit `Close-EarlierRuns` und die Funktion streichen; frühere PRs schließt nur noch der Server.
3. **Laufdateien:** die Zeile mit `gh pr list … head:harvest/` und `offene-prs.txt` streichen.
4. **Git:** im Zweig mit neuen Commits statt Push, PR, Checks und Merge nur `git switch main`, `$Message = "FERTIG als Probelauf: Branch $Branch liegt lokal, kein Push. $result"` und `$Branch = $null`. Die Konstante `$CheckMinutes` und `Get-CheckState` fallen weg.
5. **Fehler:** im `catch` die Fehlerdateien weiter lokal committen, aber ohne `git push` und ohne Draft-PR; Meldung „Branch … liegt lokal.“
6. **Hilfe:** `.SYNOPSIS` und `.DESCRIPTION` auf „Probelauf ohne PR“ ändern; `docs/plans/m5/m5-67-harvest-automatisch.md` §11 bekommt einen Vermerk.

Lokale Branches `harvest/*` bleiben liegen; Otto löscht sie bei Bedarf mit `git branch -D`. `git pull --ff-only` am Anfang holt weiter die Merges des Servers.

### 10.6 Go-Live: WAL-Archiv (M6-23)

**Vor Stufe 3** (`EARTHX_SIGNUP=open`, `adr/0043` §7.5, I11), nach M6-23 PR 1 und PR 2 (Restore-Test mit Zeitpunkt). Plan:
`docs/plans/m6/m6-23-sicherung-wal.md` (§4 Ziele und Rechte, §5 Plan, §8 Alarm). Bucket-Name und Application-ID stehen nur im
Passwortmanager und in `compose.env`. Bis Schritt 9 bleibt `EARTHX_WAL_ARCHIVE` aus; `earthx-wal.timer` endet bis dahin jede Nacht mit
`WAL archive off …; nothing to do` und Exit 0. Aktive Arbeit rund 2 Stunden [A].

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| 1 | **Zweiter Bucket** im Projekt `earthx-sicherung`, `fr-par`, Standard (Multi-AZ); **beim Anlegen Versionierung und Object Lock aktivieren**. Nicht der Bucket des Dumps: dessen Lebenszyklus ließe `archive.info` nach 31 Tagen ablaufen (Plan §4.2) | Console | 5 min |
| 2 | eigener API-Schlüssel für die Einrichtung, **Ablauf nach einem Tag** | Console | 3 min |
| 3 | **Application** `earthx-wal` ohne Policy, ein API-Schlüssel ohne Ablauf (S26); Application-ID in den Passwortmanager | Console | 5 min |
| 4 | Standard-Aufbewahrung, Lebenszyklus, Bucket Policy mit dem Schlüssel aus 2 (unten), wie §10.3 Schritt 5 | Ottos Rechner | 20 min |
| 5 | **Proben** des Buckets: `bash /b/probe-bucket.sh --wal` wie §10.3 Schritt 9, mit dem Schlüssel von `earthx-wal` (unten) | Ottos Rechner | 10 min |
| 6 | S26, S27, S28 und `EARTHX_WAL_BUCKET` auf dem Server (unten); `check-secrets.sh`: `settings: EARTHX_WAL_ARCHIVE off`, kein `FAIL` | Server | 10 min |
| 7 | **Notfallpaket 6** (mit S26, S27), prüfen (§9.4) | Server, PC | 30 min |
| 8 | `sudo /srv/earthx/betrieb/deploy/setup.sh` erneut: Kette `EARTHX-BACKUP`, `earthx-wal` und Timer | SSH-Admin | 10 min |
| 9 | **Einschalten** (unten): `EARTHX_WAL_ARCHIVE=on`, `check-secrets.sh`, Freigabe der Firewall, Release (Postgres startet neu), gleich danach `earthx-wal stanza-create` | Server, Deploy | 20 min |
| 10 | **erste Sicherung von Hand** (§17.2): beide Ziele voll | SSH-Admin | 30 min |
| 11 | S28 bei healthchecks.io (Periode 1 Tag, Gnade 2 h, wie S16), URL in die Datei; Wächter `--dry-run`: `ok wal: archived` | healthchecks.io, Server | 10 min |
| 12 | **erster Restore-Test von Hand** mit Zeitpunkt-Wiederherstellung: `sudo systemctl start earthx-restore-test` (§12.3), `markers: A yes, B no` | SSH-Admin | 30 min |
| 13 | erst danach Stufe 3 (`EARTHX_SIGNUP=open`); `check-secrets.sh` lehnt `open` ohne `EARTHX_WAL_ARCHIVE=on` ab | Server | — |

**Schritt 4.** `lock.json` wie in §10.3. Dazu im Ordner `scaleway`:

`lifecycle-wal.json` — anders als beim Dump läuft keine aktuelle Version ab; das macht `expire` von pgBackRest mit einer Löschmarke.
Alte Versionen gehen einen Tag nach dem Ende ihrer Sperre, verwaiste Löschmarken danach, abgebrochene Uploads nach einem Tag:

```json
{"Rules": [
  {"ID": "noncurrent-after-lock", "Status": "Enabled", "Filter": {"Prefix": ""},
   "NoncurrentVersionExpiration": {"NoncurrentDays": 1}},
  {"ID": "orphaned-delete-markers", "Status": "Enabled", "Filter": {"Prefix": ""},
   "Expiration": {"ExpiredObjectDeleteMarker": true}},
  {"ID": "incomplete-uploads", "Status": "Enabled", "Filter": {"Prefix": ""},
   "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}}
]}
```

`policy-wal.json` — `DeleteObject` ohne Versions-ID setzt unter der Sperre nur eine Löschmarke; `ListBucketVersions` und
`GetObjectVersion` braucht nur die Wiederherstellung über `--repo-target-time`. Nicht darin: `DeleteObjectVersion`,
`PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention`, `AbortMultipartUpload`, alles an Bucket, Lock, Policy und
Lebenszyklus:

```json
{"Version": "2023-04-17", "Id": "earthx-wal", "Statement": [
  {"Sid": "Owner", "Effect": "Allow", "Principal": {"SCW": "user_id:<user-id>"},
   "Action": "s3:*", "Resource": ["<bucket>", "<bucket>/*"]},
  {"Sid": "WalList", "Effect": "Allow", "Principal": {"SCW": "application_id:<application-id>"},
   "Action": ["s3:ListBucket", "s3:ListBucketVersions"], "Resource": "<bucket>"},
  {"Sid": "WalObjects", "Effect": "Allow", "Principal": {"SCW": "application_id:<application-id>"},
   "Action": ["s3:PutObject", "s3:GetObject", "s3:GetObjectVersion", "s3:DeleteObject"], "Resource": "<bucket>/*"}
]}
```

Gesetzt wie §10.3 Schritt 5, mit `lifecycle-wal.json` und `policy-wal.json`.

**Schritt 6, auf dem Server**, in der Shell aus §9:

```bash
mkdir -p -m 0700 wal && read -rsp 'access key: ' v && printf '%s\n' "$v" > wal/s3_access_key && read -rsp 'secret key: ' v && printf '%s\n' "$v" > wal/s3_secret_key; unset v; echo
openssl rand -base64 48 | tr -d '\n' > wal/cipher_pass && echo >> wal/cipher_pass
: > monitoring/wal_heartbeat_url
printf 'EARTHX_WAL_ARCHIVE=off\nEARTHX_WAL_BUCKET=%s\n' '<bucket>' >> compose.env
/srv/earthx/betrieb/deploy/check-secrets.sh
```

Die Region ist die des Dumps (`EARTHX_BACKUP_REGION`). `check-secrets.sh` lehnt S26 ab, wenn es gleich S6 oder einem Schlüssel bei
Hetzner ist, und `EARTHX_WAL_BUCKET`, wenn es der Bucket des Dumps oder der Plattform ist.

**Schritt 9, Einschalten.** `EARTHX_WAL_ARCHIVE=on` in `compose.env` (Zeile ersetzen), dann:

```bash
/srv/earthx/betrieb/deploy/check-secrets.sh
sudo systemctl start earthx-auth-egress.service && sudo iptables -S EARTHX-BACKUP | grep -c -- '--dport 443'
```

Erwartet: `settings: EARTHX_WAL_ARCHIVE on`, kein `FAIL`; eine Zahl ≥ 1 (Adressen des Endpunkts, ohne sie zu nennen). Dann ein Release
(§4.1), damit Postgres mit `archive_mode=on` startet, und **gleich danach**, bevor der Wächter nach 15 min meldet:

```bash
sudo -u earthx earthx-wal stanza-create
```

Erwartet: `subkeys repo2: ok` und `stanza-create: done`. Bis dahin sammelt Postgres das WAL in `pg_wal`; danach schiebt es nach.
Der `check` darin dauert meist Sekunden, bis zu 60 s sind erwartet: Nach den Fehlern vor der Stanza nimmt der Archiver von Postgres die
Arbeit spätestens mit seinem Weckintervall von 60 s wieder auf (Plan §16.3). Im Journal stehen bis dahin Zeilen `archive command
failed`, erwartet; `terminating any other active server processes` darf dabei **nicht** stehen (dann fehlt `init: true`, Plan §16.3).
**Rückweg:** `EARTHX_WAL_ARCHIVE=off`, Release. Was in den Zielen liegt, läuft mit Aufbewahrung und Sperre ab.

## 11. Ausgehende Anfragen (M6-11)

Wie die Plattform Quellen abruft und was dabei für den Betrieb gilt. Plan `docs/plans/m6/m6-11-ausgehende-ip.md`, Entscheidung `adr/0042` §7.3 (F11 = 1).

- **Eine Ausgangsadresse für alles.** Anfragen an Quellen kommen nur aus Containern; die sind (bis auf den Proxy) nur über IPv4 angebunden und gehen per Masquerade über die IPv4 des Servers hinaus. Programme des Rechners (`git`, `apt`, `curl`) nehmen nach `/etc/gai.conf` ebenfalls IPv4 zuerst (`setup.sh`, Schritt 5); GitHub ist nur über IPv4 erreichbar [S].
- **Keine Rotation, keine zweite Adresse,** kein Proxy, kein VPN und kein zweiter Server, um Grenzen zu verteilen. Eine zusätzliche IP beim Hoster nur mit eigener Entscheidung und nie für Anfragen an Quellen.
- **Grenzen je Ziel-Host, nie je Adresse:** `backend/catalog/hosts.yaml` und die Plätze je Host in Postgres (M5-36, M5-37). Die Seite `/about/crawler` zeigt die Tabelle des laufenden Release.
- **Erkennbar:** jede Anfrage trägt `EARTHX_USER_AGENT` = `<Token>/<Commit> (+https://<Domain>/about/crawler)` (`compose.prod.yaml`); der Reverse-DNS beider Adressen zeigt auf den Namen des Servers, der zurück auf sie zeigt (§10.2 N3, N5, N6).
- **Token nicht still ändern.** Betreiber sperren in `robots.txt` gegen das Token (`EARTHX_CRAWLER_AGENT`) vor dem ersten `/`. `gateway` beachtet auch die Gruppen früherer Tokens (M6-32, `docs/plans/m6/m6-32-robots-fruehere-tokens.md`): die aus `EARTHX_CRAWLER_AGENT_FORMER` (optional, durch Komma getrennt, höchstens 8, Form wie das Token) und von selbst das Token der lokalen Läufe (Vorgabe in `gateway/policy.py`). Gruppen eines unserer Tokens gehen `*` vor; unter ihnen gilt die strengste Antwort und der längste `Crawl-delay`. **Wechsel:** bisheriges `EARTHX_CRAWLER_AGENT` an `EARTHX_CRAWLER_AGENT_FORMER` anhängen, neues Token setzen, `check-secrets.sh` (lehnt das aktuelle Token in der Liste ab), Deploy. Ein früheres Token nicht entfernen, solange Betreiber es nutzen könnten (keine Frist entschieden). Gemerkte Ablehnungen der Anzeige-Probe werden nach einer Änderung der Liste einmal neu geprüft. Die Seite `/about/crawler` nennt alle früheren Tokens. Der Anzeigename (`EARTHX_PUBLIC_NAME`) steht nur auf der Seite und darf sich ändern.
- **Vor dem ersten Harvest vom Server** liegt die Antwort des Hosters zu O4 vor (§10.2 N4); das gilt schon für den ersten Deploy, weil der Takt mit ihm startet.
- **Meldet ein Betreiber eine Grenze oder Beschwerde** (Funktionsadresse): Grenze in `hosts.yaml` per PR eintragen (`interval_s` bis 300 s, `connections`) und ausrollen; antworten, sobald sie läuft. Einen Schalter, der einen Host sofort ganz von allen Abrufen ausnimmt, gibt es heute nicht (`backend/catalog/blocked.yaml` blendet Einträge aus, sperrt aber keine Abrufe); das ist eine Folge im Plan §9. Keine Mail-Adresse und keinen Namen eines Betreibers ins Repo.
- **Postfach der Funktionsadresse: Frist (M6-22, Befund E10, Zeile P23 in M6-14).** **Entwurf, prüft der Anwalt** (Frage R25 in `docs/plans/m6/m6-12-oeffentlicher-betrieb.md` §5; kein Rechtsrat). Bis zur Antwort gilt der Entwurf; Otto setzt ihn von Hand um, am besten mit einer Wiedervorlage im Kalender im Januar und im Juli. (1) Mails von Betreibern der Quellen und von Nutzern: **12 Monate** nach der letzten Mail des Vorgangs, dann löschen (auch aus „Gesendet“, „Papierkorb“ und den Sicherungen des Mail-Anbieters, soweit er eine Frist bietet). (2) Eine Anfrage nach Auskunft, Berichtigung oder Löschung: nach Erledigung die Mail löschen und einen **Nachweis ohne Inhalt** führen (Datum, Art der Anfrage, Datum der Erledigung; kein Name, keine Adresse, kein Wortlaut), **3 Jahre**. (3) Ein laufender Streit, eine Meldung einer Behörde oder eines Betreibers mit Frist oder ein Bug-Report, der noch offen ist, hält die Frist an, bis er erledigt ist; Grund im Nachweis, nicht in der Mail. (4) Kein Weiterleiten der Mails an andere Konten oder in Issues; Namen und Adressen von Betreibern nie ins Repo (§11). Das Postfach beim Registrar und bei Ottos Mail-Anbieter ist ausgelagert (Weiterleitung, §10.2 N2); die Frist gilt für beide Orte.
- **Abuse-Meldung des Hosters** (Scan-Verdacht): §16 (M6-29).
- **Gesperrte Verbindungen aus Containern** in private Netze: `journalctl -k -g earthx-egress-blocked` (§1).

## 12. Sicherung (M6-08)

Grundlage: `adr/0042` §6.4 (F9 = 1, G2 = 1), Plan `docs/plans/m6/m6-08-sicherung.md`.

### 12.1 Was läuft

- **Täglich 01:15 UTC** `earthx-backup.timer` → `earthx-backup.service` (als `earthx`) → `/usr/local/sbin/earthx-backup backup`. Nach einem Ausfall des Servers holt systemd die verpasste Sicherung beim Start nach.
- Hält die Sperre `/run/lock/earthx.lock` **geteilt**: kein Neustart (§3) und kein Deploy (M6-07) während der Sicherung; ein Harvest-Lauf darf parallel laufen (N4 = 1), der Dump liest einen festen Schnappschuss. Hält ein Deploy die Sperre, wartet die Sicherung bis 2 h, dann Exit 4.
- **Ein Satz je Nacht** unter `earthx/<zeitpunkt>/` im Bucket: `globals.sql.age` (Rollen ohne Passwörter), `db.dump.age.000` … (`pg_dump -Fc`, Teile ≤ 4 GiB), `manifest.age` (Zeitpunkt, Fassung, Zeilen je Tabelle aus demselben Schnappschuss). Ab M6-17a dazu, wenn die Datenbank `keycloak` existiert und eine Tabelle hat (sonst Zeile `keycloak: no table yet; not in this set`), `keycloak.dump.age.000` … aus einem eigenen Schnappschuss; ihre Zeilen im Manifest beginnen mit `keycloak:`. Sätze von vorher haben ihn nicht und bleiben lesbar. Alles mit age an `backup/age_recipient` verschlüsselt, schon im Container-Strom; unverschlüsselt liegt nichts auf der Platte. Das Manifest kommt zuletzt: Ein Satz ohne Manifest ist unvollständig.
- Danach der Herzschlag (S16), wenn die Datei eine URL hat.
- **Nicht gesichert:** Objektspeicher, Ausgaben, Logs, Secrets (Notfallpaket), Zustand der Releases, Images (Plan §2).

### 12.2 Von Hand, Ergebnis, Fehler

```bash
sudo systemctl start earthx-backup && journalctl -u earthx-backup -n 15 --no-pager
systemctl list-timers earthx-backup.timer
```

Erwartet im Journal: `backup <zeitpunkt>: done in … s`. Die Zeilen nennen Größen, Zahl der Tabellen und Zeilen und Zeiten, nie einen Wert, den Bucket oder eine URL.

| Exit | Meldung (Beispiel) | Was tun |
|---|---|---|
| 1 | `secret backup/… missing`, `setting EARTHX_BACKUP_… missing` | §10.3 Schritt 7, `check-secrets.sh` |
| 1 | `backup/age_recipient belongs to no key in backup/age_identity` | Empfänger passt nicht zur Identität: §9.3 S7, nie die Identität ersetzen, ohne den Empfänger neu zu erzeugen |
| 1 | `dump: pg_dump or age failed` (darüber die Meldung von `pg_dump`) | bei einem Prüfsummenfehler (`checksum verification failed`): Seite auf der Platte beschädigt (`adr/0042` §5.3); nicht neu starten, Rückmeldung; die Sicherungen der letzten 30 Tage sind die Rückfallebene |
| 1 | `not enough space` | §7.4 |
| 1 | `upload of … failed` | Netz oder Schlüssel; der Satz bleibt ohne Manifest und läuft ab; nächste Nacht oder von Hand neu |
| 4 | `busy: a deploy or a reboot still holds …` | später von Hand starten (`fuser -v /run/lock/earthx.lock` zeigt, wer hält) |
| 0 | `heartbeat: FAILED (curl exit …)` | Sicherung ist da; URL in S16 prüfen (M6-09) |

### 12.3 Restore-Test

**Am ersten Sonntag im Monat 05:15 UTC** `earthx-restore-test.timer` → `earthx-backup restore-test` (als `earthx`, hält die Sperre geteilt: kein Neustart, kein Deploy mittendrin). Ablauf (Plan §4):

1. Liste des Buckets; **RPO**: Alter des neuesten vollständigen Satzes und größte Lücke der letzten 31 Tage; Zahl der Sätze und Alter des ältesten (über 33 Tage: `WARNING`, Lebenszyklus prüfen, §10.2 Schritt 12).
2. Neuesten vollständigen Satz holen; **RTO** beginnt.
3. Wegwerf-Container aus dem Image des laufenden `postgres` (mit Prüfsummen, 8 GB, 4 Threads) in einem internen Netz ohne Weg nach außen, Label `earthx.restore-test`.
4. Rollen und Datenbank einspielen, entschlüsselt nur im Datenstrom; ab M6-17a auch die Datenbank `keycloak` (Zeile `data keycloak: … s`).
5. Zeilen jeder Tabelle gegen das Manifest (gleich), `pg_amcheck` (Heap und B-Tree), `SHOW data_checksums` = `on`; für `keycloak` dasselbe, die Zeilen beginnen mit `keycloak:`. Ein Satz von vor M6-17a meldet `keycloak: not in this set (before M6-17a)`.
6. `catalog-load` mit dem Image des laufenden `api` gegen die Kopie; **RTO** endet. Es ist die Zeit der Datenbank; Server, `setup.sh`, Secrets und Deploy kommen beim Totalverlust dazu (§6).
7. Container, Volume und Netz entfernen (auch nach einem Fehler; ein Rest eines abgebrochenen Laufs wird beim nächsten entfernt).
8. **Mit WAL-Archiv** (M6-23, §17; aus: Zeile `WAL archive off … nothing to do`): `earthx-wal restore-test`, Plan M6-23 §7.1.
   Zwei Marken in der Datenbank `earthx_pitr` mit dem Zeitpunkt T dazwischen; Wiederherstellung aus `repo2` bis T in einen
   Wegwerf-Container (Image des laufenden `postgres`, 8 GB, 4 Threads, Netz `backup-out`, Label `earthx.restore-test=wal`);
   **RPO** = Alter der neuesten archivierten WAL-Datei, **RTO** = Start der Kopie bis Ende ihrer Wiederherstellung. Geprüft:
   Marke A da, B nicht; `pg_amcheck`; Prüfsummen; Zeilen der Plattform und von `keycloak`; danach `verify` von `repo1`, Bestand und
   Alter je Ziel, Teilschlüssel von `repo2`.
9. Herzschlag S17, erst wenn beide Teile ok sind.

```bash
sudo systemctl start earthx-restore-test && journalctl -u earthx-restore-test -n 45 --no-pager
```

Erwartet: `restore-test <zeitpunkt>: ok; the throwaway container and its network are removed`, mit WAL-Archiv danach
`markers: A yes, B no`, `restore-test: ok; the throwaway container is removed` und zuletzt `heartbeat: sent`. Die Zeilen nennen
Zahlen (Tabellen, Zeilen, Abweichungen, Sekunden, MB), nie einen Wert, eine Tabelle oder den Bucket.

| Meldung | Bedeutung, was tun |
|---|---|
| `differences n (rows …, missing …, extra …)` mit n > 0 | die Kopie hat andere Zeilen als beim Dump gezählt: Sicherung nicht vertrauenswürdig; den Satz davor von Hand prüfen (`restore` in eine Probe, unten), Rückmeldung |
| `amcheck failed:…` | Heap oder Index der Kopie beschädigt; Rückmeldung, ebenso |
| `checksums off` | das Image legt den Cluster ohne Prüfsummen an; `compose.prod.yaml` prüfen |
| `catalog-load: FAILED` | Schema der Sicherung passt nicht zum laufenden Release; Rückmeldung (Ausgabe von `catalog-load` liegt nur während des Laufs vor) |
| `the throwaway postgres did not start`, `not enough space for the copy` | §7.4; Docker prüfen |
| `restore: database failed with SQLSTATE … (…), line … of the script`, `restore: object …`, `restore: server: …` | SQLSTATE mit Klasse, das Objekt des Skripts und die Zeile des Servers; `53100` mit `… MB free where the cluster lies`: Platte voll (§7.4); mit `/dev/shm holds … MB; a dynamic shared memory segment of … MB did not fit`: `COPY_OPTIONS` in `pg-steps.sh` bzw. `shm_size` in `compose.prod.yaml` prüfen (Plan §4c); sonst Rückmeldung mit diesen Zeilen (sie enthalten keine Werte) |
| `shm: an index build needs about … MB in /dev/shm` (nur `restore`) | `shm_size` von `postgres` in `compose.prod.yaml` kleiner als `maintenance_work_mem` + 64 MB; nichts geändert. Beide Werte angleichen, dann erneut |
| `the api container does not run` | Plattform läuft nicht; erst Deploy (M6-07) |
| `busy` (Exit 4) | ein Deploy oder Neustart hielt die Sperre; von Hand später |
| `restore-test with pgBackRest: FAILED; no heartbeat` | der Dump ist ok, der Teil mit WAL nicht; die Zeilen davor nennen den Grund (unten) |
| `markers: FAILED (x y)` | die Kopie endet nicht bei T: `1 1` = WAL über T hinaus genommen, `0 0` = T nicht erreicht. Rückmeldung mit `earthx-wal info` |
| `restore-test: FAILED (amcheck …)`, `checksums off` | wie oben für den Dump, aber in der Kopie aus dem Archiv |
| `verify repo1: FAILED` | eine Datei in `repo1` ist beschädigt; `sudo -u earthx earthx-wal backup` mit `EARTHX_WAL_WEEKDAY=7` (§17.2), Rückmeldung |
| `the throwaway postgres did not end its recovery` (davor `copy: server: …`) | WAL fehlt in `repo2` (Lücke nach Ausfall, §17.2) oder ist nicht lesbar (Schlüssel, `wal/cipher_pass`); Vollsicherung in beide, dann erneut |
| `the restore in the throwaway container failed` | `repo2` nicht erreichbar oder Schlüssel falsch; `earthx-wal check` |
| `WARNING: a backup in repo2 is older than 35 days; expire does not run` | §17.2; die Frist der Datenschutzerklärung wird überschritten |
| `the network backup-out of project earthx is missing` | Plattform nicht mit `compose.prod.yaml` gestartet; Deploy |

### 12.4 Wiederherstellen nach Totalverlust

Schritt 5 aus §6, nach `setup.sh`, Secrets aus dem Notfallpaket und `check-secrets.sh`.

**5a Aus dem WAL-Archiv** (Regel, sobald §10.6 durch ist; Plan M6-23 §7.2). `repo1` ist mit dem Server weg, also kommt alles aus
`repo2`. Kein Container des Projekts darf laufen, das Volume von `postgres` muss leer sein (sonst Exit 3, nichts geändert):

```bash
sudo -u earthx earthx-wal restore                               # bis zum Ende des Archivs
sudo -u earthx earthx-wal restore --time 2026-12-18T09:30:00Z   # oder bis zu einem Zeitpunkt (UTC)
cd /srv/earthx/betrieb && sudo -u earthx docker compose -f docker-compose.yml -f compose.prod.yaml up -d postgres
```

- `restore` startet `postgres` einmal über `docker compose run`; die Images kommen aus `current.env` des Releases. Auf einem neuen
  Server fehlt sie (§0): dann die fünf Digests der letzten Fassung aus dem Release-Workflow (M6-07) vorne mitgeben,
  `sudo -u earthx env EARTHX_IMAGE_POSTGRES=… EARTHX_IMAGE_APP=… EARTHX_IMAGE_WORKER=… EARTHX_IMAGE_SEARCH=… EARTHX_IMAGE_FRONTEND=… earthx-wal restore`,
  ebenso beim `up -d postgres`. Nicht zuerst deployen: Der Deploy legt einen leeren Cluster an, und `restore` verweigert dann.
- Eine Warnung zu `repo1` (`FileMissingError`, leeres Ziel) ist erwartet, danach nimmt pgBackRest `repo2`.
- `up -d postgres` holt die WAL-Dateien aus `repo2` und beendet die Wiederherstellung (eine neue Zeitlinie beginnt). Danach
  `SHOW data_checksums` = `on`, Deploy der letzten Fassung (M6-07), dann `sudo -u earthx earthx-wal stanza-create` und eine
  Vollsicherung in beide Ziele: `sudo -u earthx env EARTHX_WAL_WEEKDAY=7 earthx-wal backup`.
- Exit 1 mit `may hold a part`: Volume von `postgres` entfernen, dann erneut.
- Löschanfragen seit dem Zeitpunkt: wie unten.

**5b Aus dem Dump** (Rückfall; bis zum Go-Live von §10.6 der einzige Weg). Weg und Prüfung sind dieselben wie im Restore-Test. Als Admin, der Dienstbenutzer startet Compose (§0):

```bash
cd /srv/earthx/betrieb && sudo -u earthx docker compose -f docker-compose.yml -f compose.prod.yaml up -d postgres
sudo -u earthx env STATE_DIRECTORY=/var/lib/earthx/sicherung /usr/local/sbin/earthx-backup restore
```

- Ohne Angabe nimmt `restore` den neuesten vollständigen Satz; einen bestimmten mit `restore <zeitpunkt>` (`YYYYMMDDTHHMMSSZ`, wie im Journal der Sicherung).
- Es verweigert, solange ein anderer Container des Projekts läuft oder in der Datenbank schon eine Tabelle liegt (außer denen der Extensions des Images), und ändert dann nichts; ebenso, wenn die Datenbank `keycloak` schon existiert (dann lief ein Deploy; ihre Rolle hielte das Einspielen der Rollen an). Es hält die Sperre exklusiv.
- Enthält der Satz die Datenbank `keycloak` (M6-17a), spielt es sie mit ein und vergleicht ihre Zeilen; die Rolle `keycloak` kommt aus `globals.sql` ohne Passwort.
- Danach `SHOW data_checksums` = `on` (`adr/0042` §5.2) und der Deploy der letzten Fassung (M6-07): `auth-db` setzt das Passwort der Rolle `keycloak` aus S18, `pgstac-migrate` und `catalog-load` bringen das Schema auf den Stand des Releases.
- **Löschanfragen seit der Sicherung** (M6-17b, A12): Die Löschliste `identity.deletion` liegt in derselben Datenbank und kommt im Stand der Sicherung zurück. Nach jeder Wiederherstellung, sobald `api` läuft: die Löschanfragen seit dem Zeitpunkt des Satzes prüfen (Mails an die Kontaktadresse, Audit von Keycloak, Notizen) und jedes betroffene Konto erneut löschen, in der Admin-Konsole von Keycloak (Tunnel, §4.2); dann die Runde von Hand, die jeden Eintrag der Liste in `api` und im IdP erneut löscht und offene Löschungen nachholt: `dc exec -T api python -m earthx.api.account_sweep` (Ausgabe: Zählerstände als JSON, keine Kennungen). Ohne `EARTHX_ACCESS=accounts` gibt es nichts zu tun (Exit 1, „accounts are off“).
- **Nur die Datenbank `keycloak` zurück** (z. B. nach einem Update von Keycloak oder einem Fehler in der Admin-Konsole): mit
  WAL-Archiv auf einen Zeitpunkt, während die Plattform läuft (Plan M6-23 §7.3):

  ```bash
  sudo -u earthx earthx-wal restore-db keycloak --time 2026-12-18T09:30:00Z
  ```

  Es holt in einem Wegwerf-Container nur `keycloak` aus `repo1` (Teil-Wiederherstellung), hält `auth` an, ersetzt die Datenbank
  über `pg_dump`/`pg_restore`, setzt die Rolle (`deploy/auth/db.sh`), vergleicht die Zeilen und startet `auth`. Bei einem Fehler
  bleibt `auth` angehalten (`auth stays stopped`); dann erneut oder Dump aus §4.2. Zuletzt nennt es `accounts: n in identity without
  a user in keycloak`: Konten, die nach dem Zeitpunkt angelegt wurden. Danach die Löschanfragen seit dem Zeitpunkt (oben) und
  `account_sweep`. Ohne WAL-Archiv: aus dem lokalen Dump vor dem Wechsel des Images (§4.2).
- Gemessene Dauer: RTO des letzten Restore-Tests (Journal).

**Einen lokalen Dump vor einer Migration (M6-07, unverschlüsselt) einspielen:** §4.1, Rückweg Stufe 3, über dieselbe Stufe `pg-steps.sh restore`.

## 13. Überwachung (M6-09)

Plan `docs/plans/m6/m6-09-ueberwachung.md`. Der Wächter `earthx-watch` läuft alle 5 min als `earthx` und meldet auf zwei Checks beim externen Dienst: **kritisch** und **Warnung**, in jedem Lauf beide, der kritische zuerst. Ohne Befund ein Ping, sonst `/fail` mit einer Zeile je Befund; die Zeile steht in der Mail. Bleibt der Wächter aus (Server weg, Timer tot), meldet der Dienst nach 15 min. Erreicht der Wächter den Dienst nicht, schickt er kritische Befunde direkt an das ntfy-Thema (S9d), höchstens einmal je Stunde; Titel „EarthX critical (heartbeat service not reached)“. Im Journal: `ntfy: critical sent`. Better Stack prüft `/health` und das Zertifikat von außen.

**Ansehen:** `journalctl -t earthx-watch -n 40` (letzte Läufe), `sudo -u earthx earthx-watch --dry-run` (jetzt, ohne Meldung).

| Befund | Klasse | Was tun |
|---|---|---|
| `service <name>: exited`, `restarting`, `unhealthy`, `no container` | kritisch | `dc ps`, `dc logs --tail 100 <name>`; `dc up -d <name>` bzw. Ursache; bei einem roten Deploy §4.1 |
| `health through the proxy: HTTP …` | kritisch | `dc logs --tail 100 proxy api` |
| `disk <ort>: … % used` oder `… GiB free` | kritisch | §7.4 |
| `inodes <ort>: … % used` | ab 80 % Warnung, ab 90 % kritisch | `sudo find <ort> -xdev -type f \| cut -d/ -f2-4 \| sort \| uniq -c \| sort -n \| tail` |
| `postgres: … checksum failures` oder `data checksums are off` | kritisch | nichts schreiben lassen; letzte Sicherung prüfen (M6-08), `adr/0042` §5.3; Platten (§5) |
| `raid …: degraded`, `failed member` | kritisch | §5 |
| `hw: <n> event(s) since the last ack: …` | kritisch | `journalctl -t earthx-hw` (voller Text), §5; danach `sudo -u earthx earthx-watch ack hw` |
| `cert: <n> days left`, `cert: not readable` | kritisch | `dc logs --tail 200 proxy` (ACME), DNS und CAA (M6-04) |
| `deploy: last deploy ended …` | kritisch | §4.1; bleibt rot bis zum nächsten erfolgreichen Deploy |
| `unit earthx-<name>.service: failed` (M6-25), `units: systemctl not reachable` | Warnung | `systemctl status <unit>` und `journalctl -u <unit> -n 50` (Ursache, z. B. Prune §14, Sicherung §12); die Warnung verschwindet, sobald die Unit wieder erfolgreich lief oder nach `sudo systemctl reset-failed <unit>`; nur der Name der Unit steht in der Meldung, Units ohne Präfix `earthx-` zählen nicht |
| `reboot: pending for <n> days` | Warnung | eine Sperre hängt? `cat /proc/locks`, laufende Sicherung oder Harvest-Lauf; §3 |
| `schedule: last health run <n> h ago` | Warnung | `dc logs --tail 100 harvester` (Takt, M5-24) |
| `lock: held exclusively for <n> min` | Warnung | `release.sh status`, `last.log` (§4.1) |
| `mail: the firewall allows no address of the relay; Keycloak sends no mail` | Warnung (nur mit `EARTHX_SMTP_HOST`) | Relay löst nicht oder nur privat auf: `journalctl -t earthx-auth-egress -n 5`; Host in `compose.env` prüfen; §4.2 |
| `mail: the firewall allows no resolver of the server; Keycloak cannot look up the relay` | Warnung (nur mit `EARTHX_SMTP_HOST`) | kein öffentlicher IPv4-Resolver in `/etc/resolv.conf` bzw. `/run/systemd/resolve/resolv.conf` (`resolvectl status`); `journalctl -t earthx-auth-egress -n 5`; §4.2 |
| `harvest: immediate stop set since <Tag> (earthx-harvest resume)` (M6-31) | Warnung | gewollt, solange eine Abuse-Meldung offen ist (§16); sonst `earthx-harvest status`, lösen mit `sudo earthx-harvest resume` |
| `netblock: <n> line(s) of the list not applied (earthx-block list)` (M6-31) | Warnung | eine Zeile in `/etc/earthx/blocked-nets` ist kein zulässiges Netz (von Hand geändert?): `sudo earthx-block list`, die Zeile mit `earthx-docker-user --valid <netz>` prüfen und korrigieren, dann `sudo earthx-docker-user --nets` |
| `netblock: no status of the chain; <n> network(s) listed (earthx-docker-user)` (M6-31) | Warnung | die Kette wurde seit dem Start nicht gesetzt: `systemctl status earthx-docker-user`, `sudo systemctl restart earthx-docker-user`; §16 |
| `mail: no status of the relay's allows (earthx-auth-egress.timer)`, `mail: the status … is older than 60 min` | Warnung (nur mit `EARTHX_SMTP_HOST`) | `systemctl status earthx-auth-egress.timer`; `sudo systemctl start earthx-auth-egress.service`; §4.2 |

**Logs:** Alle Container schreiben ins Journal (`docker logs` und `dc logs` lesen weiter), Tag = Name des Containers: `journalctl -t earthx-api-1 --since -1h`. Frist 14 Tage, höchstens 4 GiB, 20 GiB bleiben frei. Ein Container, der vor dem Wechsel erzeugt wurde, schreibt bis zum nächsten Deploy noch mit `local`. Das Access-Log des Proxys bleibt eine Datei im Volume `proxy-logs`, 7 Tage, mit gekürzter IP (M6-04). Kennungen in Pfaden ersetzen beide durch Platzhalter (M6-16, §15).

**Herzschlag aus eigenen Läufen** (M6-10): `earthx-heartbeat <name> [ok|fail|start|log] [--body <datei>]` liest `monitoring/<name>_heartbeat_url`; leer = aus. Der Body nennt keine Adresse, keinen Host und keinen Pfad mit Kennungen. Fangwert-Tests prüfen das (M6-16 E9): `watch.sh` filtert jede Befundzeile (IPv4, IPv6, Domain aus `EARTHX_DOMAIN`, langes Hex, Wörter ab 20 Zeichen mit Ziffer werden `<ip>`, `<domain>`, `<hex>`, `<id>`); `harvest-cycle.sh` schreibt in den Body nur Schritt und Zeit, `redact` filtert die Zeilen fürs Journal ebenso nach IPv6 und der Domain.

### 13.1 Beszel

Ansicht und Verlauf von CPU, RAM, Platten, Netz und Containern; **keine Alarme** in Beszel (P4 = 1), die kommen vom Wächter. Eigenes Compose-Projekt `earthx-monitoring` aus `deploy/monitoring/compose.yaml`, unabhängig von Deploy und Rückweg. Hub nur auf `127.0.0.1:8090`, Agent ohne Port (Unix-Socket im gemeinsamen Volume), beide per Digest. Als `earthx`:

```bash
dm() { docker compose -f /srv/earthx/betrieb/deploy/monitoring/compose.yaml --env-file /etc/earthx/secrets/compose.env "$@"; }
```

**Zugang** von Ottos Rechner über einen Tunnel (der Admin darf Tunnel nur zu `127.0.0.1`, M6-05), dann im Browser `http://localhost:8090`:

```powershell
ssh -N -L 8090:127.0.0.1:8090 earthx
```

**Einrichten (Ü7b, einmal):**

1. Die Datei des Schlüssels liegt seit §10.4 Ü0 leer da (sonst: `: > monitoring/beszel_hub_key` in der Shell aus §9). Nur den Hub starten: `dm up -d hub`.
2. Tunnel öffnen, im Browser den ersten Benutzer anlegen; Passwort in den Passwortmanager (S13).
3. *Add System*: Name `server` (kein Hostname), bei *Host / IP* `/beszel_socket/beszel.sock`. Den angezeigten **öffentlichen Schlüssel** (`ssh-ed25519 …`) kopieren; er ist kein Geheimnis.
4. Auf dem Server (Shell aus §9) eintragen und alles starten:

   ```bash
   read -rp 'public key: ' k && printf '%s\n' "$k" > monitoring/beszel_hub_key; unset k
   dm up -d && dm ps
   ```

5. Im Browser erscheint das System nach höchstens einer Minute mit Werten. `hub` und `agent` sind in `dm ps` `healthy`. Ab jetzt prüft der Wächter beide (Warnung, wenn einer fehlt oder steht).

**Neue Fassung:** kommt per PR als neuer Digest in `compose.yaml`. Nach dem nächsten Deploy liegt die Datei im Klon „Betrieb“; dann `dm pull && dm up -d`. Die Daten des Hubs bleiben im Volume `earthx-monitoring_hub-data`; ein Verlust kostet nur den Verlauf (neu einrichten wie oben).

## 14. Harvest-Lauf (M6-10)

Plan `docs/plans/m6/m6-10-harvest-server.md`. `earthx-harvest.timer` startet jeden Tag um 20:15 UTC `deploy/harvest-cycle.sh` aus dem Klon „Betrieb“ als `earthx` (Unit `earthx-harvest.service`, Oneshot, höchstens 14 h). Der Lauf ist das Gegenstück zu Ottos Doppelklick (`scripts/harvest-cycle.ps1`, M5-67): dieselben Compose-Dienste in derselben Reihenfolge (Takt, Ernte je Quelle, Lizenzen, Bericht, Linkprüfung, Anzeige, Kandidaten, Register, Freigabe, Laufdateien), ein Test hält das.

- **Klon:** nur `/srv/earthx/harvest`, nie der Klon „Betrieb“. Basis ist der Commit des laufenden Release (`EARTHX_RELEASE_COMMIT` in `current.env`), nicht das neueste `main`; so passen Images und Regeldateien zusammen. Der Commit muss auf `main` liegen.
- **Compose:** jeder Schritt `run --rm --no-deps` mit den Images des Release; der Lauf startet die Plattform nie und baut nichts. Ohne laufendes `postgres` beginnt er nicht. Nach dem Schritt „Lizenzen“ lesen die Schritte die Lizenzdateien des Klons (schreibgeschützt eingebunden).
- **Schutz vor dem Muster eines Scans (M6-30, Plan `docs/plans/m6/m6-30-harvest-ohne-scan-muster.md`):** Der Lauf exportiert seinen Zeitstempel als `EARTHX_HARVEST_RUN`; `compose.prod.yaml` reicht ihn an jeden Schritt (`x-harvest-env`). Alle Schritte zählen ihre Fehlversuche (`gateway_error` `connect_timeout`, `refused`, `unreachable`) gemeinsam in Postgres; mehr als 20 in 60 s halten 10 min lang jeden ersten Abruf des Laufs an eine neue Adresse eines fremden Hosts an (Linkprüfung, Anzeige, Kandidaten, Register), bekannte Adressen und Quellen aus `hosts.yaml` laufen weiter. Bei der dritten Pause im Lauf nimmt er keine neue Adresse mehr: Grund `guard_closed`, `unchecked` wie `address_busy`, der Link oder Dienst kommt im nächsten Lauf. Für dieselben fremden Hosts gilt außerdem: Ein Fehlversuch wird nicht wiederholt, die Adresse ruht bis Laufende für jeden Host auf ihr (`host_resting`); neue Adressen eines /24 kommen höchstens alle 10 s, neue Adressen aller Schritte zusammen höchstens alle 2 s; nach 3 Adressen eines /24 ohne Verbindung in 10 min nimmt das Netz 60 min keine neue Adresse (Grund `net_resting`, behandelt wie `guard_closed`). Wer länger als 10 min auf seinen Takt warten müsste, kommt im nächsten Lauf (`address_busy`). Linkprüfung und Anzeige nennen im Bericht „Schutz des Laufs: Pausen *n*, davon in diesem Schritt *m*“. Werte in `backend/catalog/source_guard.yaml`, Änderung mit dem nächsten Release. Ein Schritt von Hand ohne die Variable ist sein eigener Lauf.
- **Sperren:** eine eigene (`/var/lib/earthx/ausgaben/lauf.lock`) gegen einen zweiten Lauf; die gemeinsame `/run/lock/earthx.lock` geteilt, bis zu 2 h Warten. Neben der Sicherung darf er laufen, nie neben Deploy oder Neustart. Ein Deploy während eines Laufs wartet bis 30 min (§4.1); ein Lauf über 04:00 UTC verschiebt den Neustart um einen Tag.
- **Ausgaben:** `/var/lib/earthx/ausgaben/<Tag>_<Zeit>/` (im Container `/lauf`, nicht `/run` wie lokal: dort liegen auf dem Server die Secrets; ein zweiter Lauf in derselben Minute bekommt `-2`): `protokoll.txt` (alles, auch die vollen Zeilen der Container), je Schritt eine Datei, `pr-body.md`, `ergebnis.txt`, bei Fehlern `lauf-fehler.txt` und die Dateien `*-fehler.txt`; endet der Lauf mit Exit 0, liegt zuletzt eine leere Datei `fertig` darin (M6-22). Ins Journal (`journalctl -t earthx-harvest`) kommen nur die Zeilen des Laufs, Adressen als `<url>`, Hostnamen als `<host>`, IPv4 als `<ip>` und lange Hex-Folgen als `<hex>`; das fängt das Übliche, nicht jeden Wortlaut einer Quelle.
- **Frist der Ausgaben (M6-22, Befund E10 aus M6-14, Plan `docs/plans/m6/m6-22-frist-harvest-ausgaben.md`):** `earthx-harvest-prune.timer` startet täglich um 03:15 UTC `deploy/harvest-prune.sh` (Unit `earthx-harvest-prune.service`, als `earthx`, `Persistent=true`: ein verpasster Start wird nach dem Hochfahren nachgeholt). Das Skript löscht Ordner unter `/var/lib/earthx/ausgaben`, deren Name genau `<yyyy-mm-dd>_<HHmm>` oder `<yyyy-mm-dd>_<HHmm>-<n>` lautet und dessen **Tag im Namen** (nicht die Änderungszeit) mehr als **90 Tage** zurückliegt (`EARTHX_HARVEST_KEEP_DAYS`, nur für Versuche). Der **jüngste Lauf mit `fertig` bleibt immer**, auch über der Frist; Läufe ohne `fertig` (Fehler, Abbruch, „BELEGT“) sind nach der Frist löschbar wie alle anderen. Alles andere bleibt: Dateien, Links (auch ein Link mit dem Namen eines Laufs; ein Link im Ordner eines Laufs wird als Link entfernt, nie verfolgt), andere Namen, `lauf.lock`. Gelöscht wird nie, solange ein Lauf läuft (`lauf.lock`, `flock -n`) oder ein Deploy oder Neustart die gemeinsame Sperre hält (bis 10 min Warten); dann steht „Uebersprungen“ im Journal, und der nächste Tag holt nach. Ausgabe nur Anzahl und Größe, nie ein Name: `journalctl -t earthx-harvest-prune -n 5`. Ein Fehler beim Löschen (Exit 1) macht die Unit `failed` (`systemctl --failed`); der Wächter prüft keine Units, und es gibt keinen Herzschlag dafür (F6 = 1). Von Hand: `sudo systemctl start earthx-harvest-prune.service`. Gilt nur für diesen Ordner, nicht für den PR-Text und `docs/harvest/` auf GitHub. Dieselbe Unit löscht vorher die Dumps vor Migrationen nach ihrer Frist (§4.1, M6-16).
- **Ottos lokaler Ordner `..\earthx-ausgaben\`** (neben dem Checkout; `scripts/harvest-cycle.ps1` legt dort `<Tag>_<HHmm>\` an, `scripts/local-check.ps1` die Prüfläufe `<pr>-<name>\` und Ottos Go-Live-Rückmeldungen `go-live\`): Die Skripte löschen nichts und bleiben unverändert. Dieselbe Frist, von Hand, etwa einmal im Monat. Die Zeile löscht nur Ordner im Namensmuster der Läufe (`<Tag>_<HHmm>`, nach dem Tag im Namen) und der Prüfläufe (`<pr>-<name>`, nach der Änderungszeit), keine Links, nichts anderes (`go-live\`, `lauf.lock` bleiben). Sie steht mit `-WhatIf` da und zeigt zuerst nur, was sie löschen würde; zum Löschen `-WhatIf` entfernen. Nicht ausführen, solange ein Harvest-Lauf oder ein Prüflauf läuft. Die Zeile enthält kein doppeltes Anführungszeichen (PowerShell 5.1):

```powershell
Get-ChildItem -LiteralPath ..\earthx-ausgaben -Directory | Where-Object { -not $_.Attributes.HasFlag([IO.FileAttributes]::ReparsePoint) -and (($_.Name -match '^(\d{4}-\d{2}-\d{2})_\d{4}(-\d+)?$' -and [datetime]::ParseExact($Matches[1], 'yyyy-MM-dd', $null) -lt (Get-Date).AddDays(-90)) -or ($_.Name -match '^\d+-[a-z0-9][a-z0-9-]*$' -and $_.LastWriteTime -lt (Get-Date).AddDays(-90))) } | Remove-Item -Recurse -Force -WhatIf
```

- **Herzschlag** `harvest` (S9c, §13): `start` nach den Sperren, `ok` bei „FERTIG“, `fail` bei jedem Fehler, bei „GESTOPPT“ (§16) und bei „BELEGT“ durch Deploy oder Neustart, mit einer Zeile ohne Adressen. Kein Herzschlag bei „Ein Lauf laeuft schon“: der laufende meldet selbst. Check beim Dienst: Periode 1 Tag, Schonfrist 10 h (§10.5 H7).
- **Takt:** `EARTHX_HARVESTER_SCHEDULE: "on"` im `harvester` (`compose.prod.yaml`) ruft **ab dem ersten Deploy** stündlich Quellen ab (Health-Check, fällige `materialize`), nicht erst mit dem ersten Harvest-Lauf. Der Schritt „Takt“ im Lauf endet sofort, wenn der `harvester` gerade taktet.
- **Git-Weg** (Plan §7; wie der Doppelklick nach M5-67): Der Lauf meldet sich als GitHub-App an (S8, `EARTHX_HARVEST_APP_CLIENT_ID`; ohne Schlüssel startet systemd ihn nicht, ohne Client-ID endet er in „Pruefen“, §10.5) und holt ein Token, das 1 h gilt, nur für dieses Repo und nur mit `contents` und `pull_requests`. Token und Kennungen stehen nie auf einer Befehlszeile oder im Log. Nach dem Takt schließt er eigene PRs früherer Läufe, die kein Lauf mehr fertig macht (Draft `… (failed)` oder ein Pflicht-Check rot), mit Kommentar und löscht ihren Branch. Nach den Commits: Push `harvest/<Tag>-<HHMM>`, PR `Harvest run <Tag> <HH:MM>` mit `pr-body.md` und der Liste jeder Änderung in `licenses/` (R8; höchstens 200 Zeilen und die Zahl der übrigen, der ganze Text unter 60 000 Zeichen, sonst lehnt GitHub ihn ab); die gemeinsame Sperre gibt er dann frei, ein Deploy muss nicht auf die Checks warten. Er wartet bis 90 min auf die vier Pflicht-Checks aus `ci.yml` und „Harvest data paths“; nur `success` zählt, ein roter beendet das Warten. Grün: Merge-Commit genau des geprüften Commits, Branch löschen; den Deploy macht der Workflow `Release`. Nie Squash, Rebase, Force oder eine Ausnahme vom Branch-Schutz.
- **Fehler:** Vor dem Push werden die Dateien des Laufs committet, gepusht und als Draft `Harvest run … (failed)` geöffnet; nichts gemergt. Ab dem PR bleibt er offen, wie er ist. Der Klon steht danach immer wieder auf seiner Basis; ein Branch, der nicht gepusht werden konnte, bleibt im Klon.
- **Check „Harvest data paths“** (`.github/workflows/harvest-paths.yml`, Logik `deploy/harvest-paths.py` aus dem Stand von `main`): bei PRs von `harvest/*` und bei PRs, die die App geöffnet hat oder in die sie zuletzt gepusht oder deren Base sie geändert hat (Autor oder Absender des Ereignisses = Repo-Variable `HARVEST_APP_LOGIN`; eine neue Base prüft der Check neu), nur Dateien unter `backend/catalog/{approvals,candidates,source_candidates,licenses}/` und `docs/harvest/`, keine Links, nichts Ausführbares; die App nur auf `harvest/<Tag>-<HHMM>`; in `licenses/` nur neue Schreibweisen und neue Herausgeber nach R8, verglichen mit der Merge-Basis (der Branch beginnt beim Release, `main` kann weiter sein). Jeder andere PR ist sofort grün; das entscheidet der erste Schritt ohne Checkout und ohne Skript. Fehlt das Skript in `main`, ist der Check für PRs eines Harvest-Laufs rot.

**Von Hand** (wie der Timer, Ausgabe im Journal):

```bash
sudo systemctl start --no-block earthx-harvest.service
journalctl -t earthx-harvest -f
```

| Letzte Zeile | Exit | Was tun |
|---|---|---|
| `FERTIG: nichts Neues, kein PR.` | 0 | nichts |
| `FERTIG: PR <n> gemergt. …` | 0 | nichts; die Befunde stehen im PR und in `docs/harvest/` |
| `BELEGT: Ein Lauf laeuft schon.` | 4 | ein zweiter Start neben einem laufenden; nichts tun |
| `BELEGT: …` | 4 | Deploy oder Neustart hielt die Sperre über 2 h: `release.sh status`, `cat /proc/locks`; der nächste Lauf holt nach |
| `GESTOPPT: Sofortstopp gesetzt, Lauf in <Schritt> beendet (earthx-harvest status).` | 5 | der Sofortstopp steht (§16): nichts committet und gepusht, halbe Dateien im Klon verworfen, Herzschlag `fail`; nach `sudo earthx-harvest resume` läuft der nächste Lauf normal (M6-31) |
| `FEHLER in Pruefen: die GitHub-App des Laufs ist nicht eingerichtet …` | 1 | Schlüssel da, Client-ID fehlt oder hat die falsche Form: S8 und `EARTHX_HARVEST_APP_CLIENT_ID` mit `check-secrets.sh` prüfen (§10.5 H5) |
| kein Lauf, im Journal `… skipped because of an unmet condition check` | — | vor dem Go-Live erwartet (S8 leer); sonst ist die Schlüsseldatei leer geworden (§10.5 H5) |
| `FEHLER in Pruefen: …` | 1 | die Zeile nennt den Grund: Klon mit Änderungen (`sudo -u earthx git -C /srv/earthx/harvest status`), kein Release (§4.1), Release-Commit nicht auf `main`, fehlende Einstellungen oder Werkzeuge (§9, `setup.sh`), `origin` kein Repo auf GitHub über https |
| `FEHLER in Git: …` | 1 | Anmeldung der App, Installation, Token oder Push: die Zeile nennt den HTTP-Status, beim Push steht der Grund in `protokoll.txt`. 401: Schlüssel oder Client-ID falsch oder der Schlüssel in GitHub gelöscht (§9.3 S8); 404 bei der Installation: App nicht in diesem Repo installiert. Ein nicht gepushter Branch liegt im Klon |
| `FEHLER in PR: anlegen gescheitert (HTTP …). Branch … ist gepusht.` | 1 | PR von Hand aus dem Branch öffnen oder den Branch löschen; der nächste Lauf macht die Dateien neu |
| `FEHLER in Checks: nicht gruen (fail). PR <n> bleibt offen, nichts gemergt.` | 1 | den roten Check im PR ansehen; der nächste Lauf schließt den PR |
| `FEHLER in Checks: nicht gruen (pending). …` | 1 | nach 90 min kein Ergebnis: CI hängt oder läuft für PRs der App nicht (O13, §10.5 H8); PR von Hand prüfen |
| `FEHLER in Checks: nicht lesbar (HTTP …, Recht der App?). …` | 1 | das Token darf die Checks doch nicht lesen: Rückweg R12 = 1, *Checks: Read-only* für die App und Folge-PR für `checks: "read"` in `app_token` (§10.5 H8) |
| `FEHLER in Merge: abgelehnt (HTTP …, Branch-Schutz?). PR <n> bleibt offen.` | 1 | Ruleset `main` verlangt mehr als die fünf Checks, etwa ein Review (§10.5 H4); PR von Hand mergen oder das Ruleset anpassen |
| `FEHLER in Plattform: postgres laeuft nicht.` oder `… docker compose ps gescheitert.` | 1 | `dc ps`, §13 |
| `FEHLER in <Schritt>: Abbruch durch ein Signal …` | 143 | Zeitlimit (14 h) oder `systemctl stop`; unten |
| `FEHLER in <Schritt>: … Branch … mit Draft-PR.` | 1 | `lauf-fehler.txt` und `protokoll.txt` im genannten Ordner; die Dateien des Laufs stehen im Draft-PR, den der nächste Lauf schließt |

Eine gescheiterte oder pausierte Quelle, eine gescheiterte Linkprüfung, Anzeige, Kandidaten- oder Registersuche beenden den Lauf nicht; sie stehen als `*-fehler.txt` bzw. `quellen-pause.txt` im Ordner und im Bericht des Laufs. Pausen (Exit 75) setzt der nächste Lauf fort.

**Nach einem Abbruch durch ein Signal** (Zeitlimit, `systemctl stop`, Neustart von Hand): Der Lauf startet keinen Container mehr, committet und pusht nichts; ein offener PR bleibt, wie er ist. Die Container von `compose run` laufen unter Docker, nicht in der Unit, und können die Sperren überdauern. Daher zuerst `docker ps --filter name=-run-` und laufende Schritte mit `docker stop` beenden. Danach `sudo -u earthx git -C /srv/earthx/harvest status`: Halbe Dateien eines Schritts verwirft Otto mit `sudo -u earthx git -C /srv/earthx/harvest checkout -- . && sudo -u earthx git -C /srv/earthx/harvest clean -fd backend/catalog docs/harvest`, sonst meldet der nächste Lauf „ungesicherte Aenderungen“.

## 15. Logs ohne Kennungen (M6-16)

Plan `docs/plans/m6/m6-16-logs-ohne-kennungen.md`, Befunde E1–E4, E6 und E9 aus `docs/plans/m6/m6-14-datenschutz.md`, `adr/0043` §10. Eine Logzeile nennt keine Szene, keine Auswahl, keinen Job, keinen Permalink, kein Bündel, kein Ergebnis, keinen Ort und keinen Suchtext. Was übrig bleibt, reicht für die Fehlersuche: Datensatz, Zoomstufe, Asset, Status, Dauer, Request-ID, Zeit.

- **Pfade:** `api`, `tiler`, `worker` und `harvester` schreiben je Request eine Zeile mit dem Pfad ohne Query (`request handled`). Kennungen stehen darin als Platzhalter: `{itemID}`, `{selectionID}` (Mosaik und Übersicht; die Kennung ist ein Hash über die Szenen und ließe sich zurückrechnen), `{x}/{y}` einer Kachel, `{lon},{lat}` eines Punkts, `{jobID}`, `{permalinkID}`, `{bundleID}`, `{resultID}`, `{listedID}`. Datensatz und Zoomstufe bleiben.
- **Proxy:** Das Access-Log (Volume `proxy-logs`, 7 Tage, IP gekürzt, ohne Query) ersetzt dieselben Kennungen mit denselben Regeln (`deploy/proxy/Caddyfile`, Snippet `redacted`). Eine neue Route mit Kennung braucht eine Zeile in `deploy/proxy/log-paths.txt`, sonst schlägt die CI fehl; Backend und Caddyfile prüft `backend/tests/test_log_paths_match.py`, den echten Proxy der Prüflauf `m6-16-proxy-log` (Plan §7).
- **Request-ID:** Eine mitgeschickte `X-Request-ID` wird nur übernommen, wenn sie genau 32 Zeichen `0-9a-f` hat (die Form, die das Backend selbst erzeugt); jede andere wird ersetzt. Das Frontend schickt keine.
- **`gateway`:** Statt Pfad und Query stehen `gateway_path_hmac` und `gateway_query_sha` in der Zeile: HMAC-SHA256, 12 Hex-Zeichen, mit einem **Tagesschlüssel**. Der Schlüssel ist zufällig, gilt für einen Prozess und einen UTC-Tag und liegt nur im Speicher, nie in einer Datei, einem Log, der Datenbank oder einer Sicherung. **Pseudonym, nicht anonym:** Wer den Schlüssel hätte, könnte den Wert für jede bekannte Szene nachrechnen. Gleiche Abrufe erkennt man innerhalb eines Tages und eines Prozesses wieder, über einen Neustart oder Mitternacht UTC hinweg nicht. Eine bestimmte Szene lässt sich im Log daher nicht suchen; dafür Datensatz, Zeit und Request-ID nehmen.
- **Ausnahme Harvest:** Nur die Schritte des Harvest-Laufs (`harvest`, `harvest-tick`, `harvest-linkcheck`, `harvest-display`, `harvest-propose`, `harvest-registers`) und der Dienst `harvester` setzen `EARTHX_GATEWAY_LOG_PATHS=on` (Compose) und schreiben den Pfad: Sie lesen öffentliche Kataloge, für niemanden. Die Einstellung nie bei `api`, `tiler` oder `worker` setzen; nur der genaue Wert `on` schaltet ein.
- **Annahme eines Auftrags:** Die Warnung „no version for an input“ nennt die Szene als `order_item_hmac` (derselbe Tagesschlüssel). `order_recipe_id` bleibt im Klartext: Sie gibt keinen Zugriff auf ein Ergebnis und ist die Kennung, die ein Bug-Report nennt (`adr/0014` F15).
- **Fristen:** Journal 14 Tage (§13), Access-Log des Proxys 7 Tage. Such- und Ortssuche-Cache: Zeilen nach ihrem Ablauf (`expires_at`), gelöscht von der stündlichen Aufräumrunde des `worker` (`jobs/cleanup.py`). Dumps vor Migrationen und vor einem neuen Image von Keycloak: höchstens 14 Tage und höchstens zwei je Art, täglich `deploy/dump-prune.sh` (§4.1). Ausgaben des Harvest-Laufs: 90 Tage (§14).
- **Ortssuche:** Der Schlüssel einer Cache-Zeile ist ein HMAC-SHA256 über den Suchtext mit dem Secret S23 (`geocode/cache_key`, §9); ein einfacher Hash ließe sich durch Ausprobieren prüfen. Auch das ist **pseudonym, nicht anonym**.
- **Herzschläge:** Bodies an den Dienst und an ntfy.sh nennen keine Adresse, keine Domain und keinen Pfad mit Kennungen (§13). `watch.sh` filtert jede Befundzeile (`scrub`), `harvest-cycle.sh` schreibt in den Body nur Schritt und Zeit, `redact` hält Adressen und die Domain aus dem Journal. Das Journal des Harvest-Laufs darf Szenen und Datensätze öffentlicher Kataloge nennen; Nutzerdaten berührt der Lauf nicht.
- **Noch nicht abgedeckt:** Sitzung, Konto, E-Mail und das Log von Keycloak (`adr/0043` §10) kommen mit M6-17b in den Fangwert-Test (`backend/tests/test_log_canaries.py`, Liste `LATER`).

## 16. Abuse-Meldung des Hosters (M6-29)

**Entschieden (Otto, 16.12.2026, F5–F10 = 1;** Plan `docs/plans/m6/m6-29-harvest-ohne-scan.md` §5, §7a). Sofortstopp und Sperre sind seit M6-31 Befehle (`earthx-harvest`, `earthx-block`, Plan `docs/plans/m6/m6-31-sofortstopp-sperre.md`); die Schutzschalter des Laufs baut M6-30 (§14). Wie oft der Schalter auslöste, steht im Protokoll des Laufs (Zeilen `source guard tripped` und `source guard closed for the run`, ohne Host und Adresse); ruhende Adressen und Netze stehen als `source address rests for the run` und `source net paused` (mit dem Host, nie Adresse oder Netz), die Pausen eines Laufs auch in den Berichten der Linkprüfung und der Anzeige. Anlass: Der Hoster erlaubt Crawling mit `robots.txt` und den üblichen Regeln, verbietet das Scannen fremder IPs und erkennt es automatisch; ein falsch eingestellter Crawler kann als Scanner gelten, eine gesperrte IP bleibt gesperrt bis zur Stellungnahme (Angaben Otto, 16.12.2026). Eine Sperre trifft die eine Ausgangsadresse (§11), also auch die Seite für Nutzer.

**Eingang und Frist.** Meldungen kommen als Mail an die Kontakt-Adresse des Kontos beim Hoster (Otto), mit einer Nummer im Betreff [nicht geprüft: ob sie auch in Robot erscheinen]. Die Frist steht in der Mail [nicht geprüft]; Ziel ist die Stellungnahme am selben Tag. Aufs Handy: eine Regel in Ottos Mail-App für Mails des Hosters mit eigenem Ton, auch nachts (F6).

**Sofort, in dieser Reihenfolge** (als Admin in `ssh earthx`; `dc` wie oben):

1. **Sofortstopp** setzen:

   ```bash
   sudo earthx-harvest stop
   earthx-harvest status
   ```

   Ab jetzt startet der Harvest-Lauf keinen Schritt mehr, und weder seine Schritte noch der `harvester` öffnen eine Verbindung zu einer Quelle; ein laufender Abruf endet in etwa einer Sekunde, ohne Wiederholung und ohne Fehler eines Hosts. Ein laufender Lauf endet mit `GESTOPPT` (§14), committet und pusht nichts. `status` nennt die Zeit und zählt laufende Schritte; steht dort nach einer Minute noch eine Zahl über 0, die Schritte mit `docker ps --filter name=-run- --format '{{.Names}}'` und `docker stop <name>` beenden. Timer und `harvester` bleiben an: Ein Lauf des Timers endet sofort mit `GESTOPPT` (Herzschlag `fail`, jede Nacht, solange der Schalter steht), der `harvester` lässt jeden Takt aus. Der Wächter warnt, solange der Schalter steht (§13). Kacheln aus dem eigenen Speicher, Suche, Aufträge und Live-Abrufe für Nutzer laufen weiter (F1 = 1); soll auch das ruhen, nur über die Netzsperre in Schritt 3.
2. **Meldung lesen:** Zeitraum (in UTC umrechnen), Zielnetz oder Ziel-IPs, Art (Scan, Port, Anzahl). Mit `protokoll.txt` des Laufs in `/var/lib/earthx/ausgaben/<Tag>_<Zeit>/` abgleichen; welcher Schritt lief zu der Zeit (§14), wie viele Zeilen mit `gateway_error` dort. Ziel-IPs und Hostnamen bleiben auf dem Server und im Postfach, nie im Repo, in einem Issue oder im Chat.
3. **Gemeldetes Netz sperren** (F5 = 1): für jedes Netz aus der Meldung

   ```bash
   sudo earthx-block add <netz>
   sudo earthx-block list
   ```

   `<netz>` in CIDR, IPv4, /8 bis /32, ohne gesetzte Host-Bits (eine einzelne Adresse als `/32`); der Befehl sagt, was nicht passt. Gilt sofort für alle Container (auch `api` und `tiler`), auch für eine schon offene Verbindung, und bleibt über jeden Neustart von Docker und des Servers: Die Liste liegt in `/etc/earthx/blocked-nets` (nur auf dem Server), `earthx-docker-user` setzt die Kette `EARTHX-NETBLOCK` daraus bei jedem Start von Docker neu. IPv6 braucht es nicht: Kein Container, der Quellen abruft, hat IPv6 (ein Test hält das). `list` zeigt die Netze und was die Kette hält; Zeilen, die nicht angewendet sind, meldet auch der Wächter. Aufheben, wenn die Ursache behoben ist: `sudo earthx-block remove <netz>`. Ins Journal kommt nur die Anzahl, nie ein Netz.
4. **Stellungnahme** über den Weg, den die Mail nennt (Antwort oder Formular), auf Englisch mit der Vorlage unten. Werte aus `compose.env` und `/about/crawler`, nie geraten.
5. **Nachweis:** Mail bleibt im Postfach mit der Frist aus §11 (12 Monate, ein offener Vorgang hält sie an). Ins Repo nur eine Zeile im Entscheidungslog: Datum, Art der Ursache, Maßnahme; kein Ziel, keine IP, kein Hostname, kein Wortlaut (F10).

**Vorlage** (Platzhalter in spitzen Klammern; ohne Absätze, die nicht zutreffen):

```text
Subject: Re: <number of the report> - <server name>

Hello,

thank you for the report. The traffic comes from <public name>, a catalogue of public geodata
and satellite data that runs on this server. It is not a scan: we only open HTTPS connections
(TCP port 443) to host names that public open-data catalogues publish, to check their links and
map services. We never connect to addresses taken from data, and no other port.

Every request carries the User-Agent "<token>/<version> (+https://<domain>/about/crawler)". That
page describes what we fetch, our limits per host and how to block us. We obey robots.txt
(RFC 9309), keep to one connection and one request per second per unknown host, and the reverse
DNS of the address points to <server name>.

Cause: <one sentence, e.g. many dead links of one catalogue pointed to hosts in the reported
network, and our link check tried each of them within a few minutes.>

What we did: we stopped the harvest on <date> at <time> UTC and blocked the reported network on
our side. We will resume only after <measure, e.g. a limit of new hosts per minute and a stop of
the run after repeated failed connections>.

Please let us know if you need anything else.

Kind regards,
<name>
<contact>
```

**Wieder an** erst mit einer Maßnahme gegen die Ursache (Grenze oder Sperre in `hosts.yaml`, Sperre des Netzes, M6-30), dann `sudo earthx-harvest resume`, den ersten Lauf von Hand starten und beobachten (§14). Der `harvester` nimmt den Takt mit dem nächsten Puls wieder auf (höchstens 1 h). Nicht während die IP gesperrt ist: Die Stellungnahme kommt zuerst.

**Host sperren** (M6-31, F3 = 1): Ein Host einer Quelle, dessen Betreiber uns fernhalten will oder der sich schädlich verhält, kommt in die Liste `blocked` in `backend/catalog/hosts.yaml`, mit `reason` (`provider_request`, `misbehaving` oder `other`) und `blocked_on` (Tag), sonst nichts; per PR wie jede Änderung am Katalog. `gateway` lehnt den Host und seine Subdomains vor jeder Auflösung ab, für alle Dienste; Aufrufer führen ihn wie einen ruhenden Host. Ein voller Eintrag auf dem Host scheitert dann und wird im selben oder nächsten PR ausgeschieden (`retired.yaml`). **Die Liste wirkt erst mit dem nächsten Release.** Für Eiliges ist die Netzsperre da (Schritt 3), bis das Release läuft. Ziele aus einer Abuse-Meldung kommen nie in diese Liste (F10): Für sie gilt nur die Netzsperre.

**Wiederholung** (F8): Eine zweite Meldung in 90 Tagen heißt, Linkprüfung, Anzeige, Register und Kandidaten laufen nicht mehr vom Server, sondern wieder lokal (Rückfall R1 im Plan), bis die Schutzschalter (M6-30) gebaut und gemessen sind. Nach einer dritten: eigener Ausgang für den Harvest (R3 oder R4), Entscheidung Otto.

## 17. WAL-Archiv (M6-23)

Grundlage: `adr/0042` §6.4 (F9, Teil 2), `adr/0043` §7.5 (I11), Plan `docs/plans/m6/m6-23-sicherung-wal.md`. Neben dem nächtlichen
Dump (§12), der als zweiter Weg bleibt (W6 = 1).

### 17.1 Was läuft

- **Laufend:** Postgres archiviert jede WAL-Datei mit pgBackRest aus dem eigenen Image (`archive_command`), über eine Warteschlange
  unter `/var/spool/pgbackrest` (`archive-async`) in beide Ziele: `repo1` im Volume `pgbackrest-repo` auf der Platte und `repo2` im
  eigenen Bucket bei Scaleway, dort mit AES-256 verschlüsselt (S27). `archive_timeout=60`: auch ohne Last spätestens jede Minute eine
  Datei. Verlust bei Totalverlust: wenige Minuten (RPO, Plan §5.2).
- **Täglich 02:15 UTC** `earthx-wal.timer` → `earthx-wal.service` (als `earthx`) → `earthx-wal backup`: sonntags voll, sonst
  differentiell, erst `repo1`, dann `repo2`; ein Ziel, das ausfällt, hält das andere nicht auf. Danach `check` (ein WAL-Wechsel kommt in
  beiden an) und der Herzschlag S28. pgBackRest läuft im Container von `postgres`, als `postgres`.
- **Aufbewahrung:** `repo1` 2 Vollsicherungen (rund 14 Tage), `repo2` 4 (rund 28 Tage, mit Sperre und Lebenszyklus bis 32 Tage nach
  einer Löschung, Plan §4.3). `expire` läuft nach jeder Sicherung und setzt in `repo2` nur Löschmarken.
- **Init:** `postgres` läuft unter dem Init von Docker (`init: true`). Ohne ihn räumt der Postmaster die Hintergrundprozesse von
  `archive-async` ab und startet bei jedem Fehler des Archivs alle Prozesse neu (Plan §16.3).
- **Sperre** `/run/lock/earthx.lock` geteilt wie der Dump; hält ein Deploy sie, wartet `earthx-wal` bis 2 h, dann Exit 4.
- **Ausgang:** `postgres` erreicht draußen nur TCP 443 des Endpunkts `s3.<region>.scw.cloud` und, solange der erlaubt ist, DNS der
  Resolver (Netz `backup-out`, Bridge `br-earthx-bk`, Kette `EARTHX-BACKUP`; KLAERUNGEN B8 I16). Bei `EARTHX_WAL_ARCHIVE=off` nichts.
  `earthx-auth-egress.timer` löst den Endpunkt alle 15 min neu auf.
- **Wächter (§13):** kritisch `wal: not archived for n min` ab 15 min, kritisch `wal: EARTHX_WAL_ARCHIVE=on, but archive_mode is off`;
  Warnung `wal: pg_wal holds n GiB` ab 8 GiB.

### 17.2 Von Hand, Ergebnis, Fehler

```bash
sudo systemctl start earthx-wal && journalctl -u earthx-wal -n 20 --no-pager
sudo -u earthx earthx-wal check
sudo -u earthx earthx-wal info
```

Erwartet: `backup repo1: done`, `backup repo2: done`, `backup: done in both repositories`; bei `info` die Sicherungen je Ziel und
`subkeys repo2: ok`. Die Ausgabe ist die von pgBackRest, mit `<bucket>` statt des Buckets; Schlüssel nennt pgBackRest nicht.

| Exit | Meldung (Beispiel) | Was tun |
|---|---|---|
| 0 | `WAL archive off (EARTHX_WAL_ARCHIVE in compose.env); nothing to do` | erwartet bis §10.6 Schritt 9 |
| 1 | `archive_mode is off in the running postgres` | Schalter gesetzt, aber noch kein Release: Release (§4.1) |
| 1 | `backup failed in repo2; no heartbeat` | darüber die Meldung von pgBackRest; Netz, Schlüssel (S26) oder Scaleway; `repo1` ist gesichert. Nächste Nacht oder von Hand neu |
| 1 | `check after the backups failed: WAL does not reach both repositories` | wie die Zeile darüber; `dc exec -u postgres postgres pgbackrest --stanza=earthx check` zeigt das Ziel |
| 1 | `subkeys repo2: … weak` | Meldung von pgBackRest vom 04.10.2026: neue Stanza in einem neuen Pfad (Plan §4.4, Rotation), Rückmeldung |
| 4 | `busy: another run holds …` | später von Hand starten |
| 0 | `heartbeat: FAILED (curl exit …)` | Sicherung ist da; URL in S28 prüfen |

**Ziel fällt aus** (Scaleway nicht erreichbar): `archive-push` meldet Postgres die Dateien erst als archiviert, wenn sie in beiden
Zielen sind; bis dahin bleiben sie in `pg_wal`, der Wächter meldet nach 15 min. Über 32 GiB in der Warteschlange
(`archive-push-queue-max`) verwirft pgBackRest die WAL-Dateien, damit die Platte nicht vollläuft, und schreibt
`WARN: dropped WAL file '…' because archive queue exceeded …` ins Journal von `postgres`. Die Lücke liegt dann in `repo2` **und zum
Teil auch in `repo1`** (gemessen in zwei Läufen: von 40 verworfenen Dateien fehlten 12–16 auch in `repo1`, Plan §17.3): Bis zur nächsten Vollsicherung geht keine Zeitpunkt-Wiederherstellung über sie hinweg.
Nach der Störung darum eine Vollsicherung in beide Ziele (`EARTHX_WAL_WEEKDAY=7` macht aus dem Lauf den des Sonntags):

```bash
sudo -u earthx env EARTHX_WAL_WEEKDAY=7 earthx-wal backup
```

**Wiederherstellen:** monatlich geprüft im Restore-Test (§12.3); nach Totalverlust `earthx-wal restore`, nur die Datenbank
`keycloak` mit `earthx-wal restore-db` (§12.4).
