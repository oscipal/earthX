# Betriebshandbuch

Wie der Server von EarthX eingerichtet, neu gestartet, aktualisiert und wiederhergestellt wird. Für eine Person ohne Vorwissen über diesen Server (`adr/0042` §2, Z1).

- **Stand:** 01.12.2026, M6-05, M6-06 (Secrets, §9, §10), M6-07 (Deploy, §4.1, §10) und M6-09 (Überwachung, §10.3, §12). Teile, die erst spätere Aufgaben bauen, sind mit ihrer Nummer markiert und werden dort ergänzt.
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
| `earthx-watch.timer` | alle 5 min: Wächter, meldet an den externen Dienst (§12) | `deploy/monitoring/watch.sh`, `heartbeat.sh` |
| `systemd-journald` | Journal mit allen Logs, auch der Container: 14 Tage, höchstens 4 GiB | `deploy/monitoring/journald.conf` |

Ereignisse ansehen: `journalctl -t earthx-hw`; Wächter: `journalctl -t earthx-watch -n 40`; gesperrte Verbindungen aus Containern: `journalctl -k -g earthx-egress-blocked`.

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

**Weg:** Merge in `main` → CI grün → Workflow `Release` baut die vier Images (`earthx-postgres`, `-app`, `-search`, `-frontend`) in GHCR, je mit Digest und Herkunftsbescheinigung → Job `deploy` (Umgebung `production`, nur mit Repo-Variable `EARTHX_DEPLOY=on`) ruft per SSH als `earthx` `deploy/release.sh` auf. Der Schlüssel darf nichts anderes (`command=` in `authorized_keys`, `ForceCommand` in `00-earthx.conf`).

**Was `release.sh deploy` tut** (Plan `docs/plans/m6/m6-07-deployment.md` §3.3): Sperre der Releases und gemeinsame Sperre `/run/lock/earthx.lock` exklusiv für die ganze Dauer (wartet bis 30 min auf Harvest-Lauf oder Sicherung); Commit aus `main` auschecken, der den laufenden enthält (nur vorwärts); Images nur aus dem GHCR-Konto des Repos (Besitzer aus `origin` des Klons); `check-secrets.sh`; Images per Digest holen; Postgres starten, `SHOW data_checksums` = `on`; bei neuer Migration oder neuem pgstac vorher `pg_dump -Fc` nach `dumps/` (die letzten zwei bleiben; ohne Dump kein Release); `pgstac-migrate`, `catalog-load`; `postgres api tiler worker harvester proxy` mit `up -d --wait`; `/health` durch den Proxy; bei Fehler zurück auf die Fassung davor. Über SSH (ins öffentliche Log des Workflows) gehen nur die eigenen Zeilen von `release.sh` und von `check-secrets.sh`; die Ausgabe von Docker, Compose, `pgstac-migrate` und `catalog-load` steht nur in `last.log` auf dem Server.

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
3. letzter Rückweg: der Dump von vor der Migration (nicht am Server geprüft; die Zeit misst der Restore-Test von M6-08). Während der ganzen Wiederherstellung die gemeinsame Sperre halten, damit kein Harvest-Lauf, keine Sicherung und kein Deploy dazwischenkommt:

   ```bash
   ls -l /var/lib/earthx/release/dumps/
   flock -x /run/lock/earthx.lock bash -c '
     dc stop api tiler worker harvester &&
     dc exec -T postgres sh -c "pg_restore -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" --clean --if-exists --single-transaction" < /var/lib/earthx/release/dumps/<datei>.dump &&
     dc up -d --wait --no-deps api tiler worker harvester'
   ```

   `dc` muss dafür in der Shell definiert sein (oben, `export -f dc`). Ohne `--jobs` (pgstac partitioniert, paralleles Restore scheitert dort, M6-Plan §4.4); die Datenbank selbst bleibt, damit auch ihre `ALTER DATABASE`-Einstellungen. Was nach dem Dump geschrieben wurde, ist verloren (Harvest holt es nach).

**Herkunft eines Images prüfen** (M6 = 1: nicht auf dem Server; auf Ottos Rechner mit `gh`; Referenz aus `release.sh status`):

```bash
gh attestation verify oci://<referenz mit @sha256:…> --repo oscipal/earthX
```

## 5. RAID und Platten

**Zustand:** `cat /proc/mdstat` zeigt je Array `[UU]`; `[U_]` oder `[_U]` heißt: ein Spiegel fehlt. `sudo smartctl -H /dev/nvme0` (bzw. `nvme1`) muss `PASSED` zeigen. Monatlich prüft `mdcheck` die Spiegel; Fehler stehen im Journal (`earthx-hw`). Der Wächter meldet ein unvollständiges Array und jedes Ereignis als kritisch, ein Ereignis so lange, bis es quittiert ist (§12).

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
5. **Postgres zurück** aus der letzten Sicherung (M6-08). Der Ziel-Cluster entsteht leer mit Prüfsummen (`POSTGRES_INITDB_ARGS` in `compose.prod.yaml`); danach `SHOW data_checksums` = `on` (`adr/0042` §5.2).
6. **Plattform** mit dem letzten Digest aus `main` (M6-07), Prüfungen des Deploys.
7. **Harvest** läuft mit dem nächsten Takt weiter (M6-10); was seit der Sicherung geerntet wurde, holt er nach.

Ohne Sicherung: Erstbefüllung durch neues Ernten (`adr/0042` §8.3, F14); dauert Tage. Wie lange die Wiederherstellung dauert (RTO) und welcher Stand verloren geht (RPO), misst der monatliche Restore-Test (M6-08).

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

Logs liegen im Journal, höchstens 4 GiB und 14 Tage (`journalctl --disk-usage`). Alte Ausgaben unter `/var/lib/earthx/ausgaben` löschen (Frist setzt M6-10), alte Images mit `sudo docker image prune`, das Journal mit `sudo journalctl --vacuum-time=14d`. Volumes nie mit `prune` löschen.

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
| S6 | Schlüssel des Sicherungsziels (Scaleway, eigenes Konto, getrennt von Hetzner) | Upload der Dumps | `backup/…` | Sicherung | M6-08 |
| S7 | age-Schlüssel der Sicherung | Empfänger verschlüsselt, Identität entschlüsselt (K3 = 1: beide auf dem Server, für den Restore-Test) | `backup/age_recipient`, `backup/age_identity` | Sicherung, Restore-Test | M6-08 |
| S8 | privater Schlüssel der GitHub-App (F12) | Token für `harvest/*` und PRs | `github-app/private_key.pem` | Harvest-Lauf | M6-10 |
| S9 | Token bzw. Adressen der Herzschläge, Schlüssel des Beszel-Agenten | Überwachung | `monitoring/…` | Zeitgeber, Agent | M6-09 |

**Hingenommen und vorgemerkt (K3 = 1):** Wer den Server übernimmt, kann mit der age-Identität auch alte Sicherungen entschlüsseln. Das ist hingenommen, weil er die laufende Datenbank ohnehin hat. Neu bewerten mit Teil 2 (Konten, Keys).

**Nicht auf dem Server:**

| # | Secret | Wo | Aufgabe |
|---|---|---|---|
| S10 | privater Deploy-Schlüssel (ed25519, ohne Passphrase) | nur Secret `DEPLOY_SSH_KEY` der GitHub-Umgebung `production` (nicht rücklesbar); auf dem Server der öffentliche Teil in `~earthx/.ssh/authorized_keys` mit `command="/srv/earthx/betrieb/deploy/release.sh",restrict`. Daneben in der Umgebung: Secret `DEPLOY_HOST` (Adresse), Variable `DEPLOY_KNOWN_HOST` (Host-Key als `earthx-prod <typ> <schlüssel>`, keine Secrets) | M6-07 |
| S11 | S3-Schlüssel des Besitzers (Hetzner) | Passwortmanager; legt Bucket, Policy, Lebenszyklus an | M6-06 |
| S12 | Admin-SSH-Schlüssel mit Passphrase, Passwort des Admins | Ottos Rechner, Passwortmanager (§8) | M6-05 |
| S13 | Zugänge zu Hetzner (Robot, Console), Scaleway, Registrar, GitHub, Überwachungsdienst | Passwortmanager, je mit 2FA | Otto |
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

**Prüfen** (als `earthx`; Exit-Code 0 und `all … checks passed`, sonst je Fehler eine Zeile `FAIL`, nie ein Wert):

```bash
/srv/earthx/betrieb/deploy/check-secrets.sh
```

Die Images stehen nicht in `compose.env`: `release.sh` gibt sie dem Skript über die Umgebung (M6-07, M3 = 1). Von Hand meldet das Skript `EARTHX_IMAGE_…` deshalb als fehlend; nach dem ersten Deploy mit den laufenden Images: `env $(grep '^EARTHX_IMAGE_' /var/lib/earthx/release/current.env) /srv/earthx/betrieb/deploy/check-secrets.sh`. `release.sh` ruft das Skript vor jedem Start auf und bricht bei einem Fehler ab.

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
| S6 | neuer Schlüssel bei Scaleway mit denselben Rechten, Dateien schreiben, nächste Sicherung abwarten, alten löschen (Einzelheiten M6-08) | keiner |
| S7 | neues Paar mit `age-keygen`; der neue Empfänger gilt ab der nächsten Sicherung. **Die alte Identität bleibt auf dem Server und im Notfallpaket, bis die letzte damit verschlüsselte Sicherung abgelaufen ist** (30 Tage Object Lock), sonst sind diese Sicherungen unlesbar (M6-08) | keiner |
| S8 | in den Einstellungen der App einen neuen privaten Schlüssel erzeugen, Datei schreiben, nächsten Harvest-Lauf abwarten, alten Schlüssel in GitHub löschen (M6-10) | keiner |
| S9 | je Prüfung beim Dienst neu erzeugen, Datei schreiben (M6-09) | keiner |
| S10 | neues Paar wie §10 Schritt 15, neue Zeile in `authorized_keys` dazu, Secret `DEPLOY_SSH_KEY` ersetzen, mit §10 Schritt 18 prüfen, alte Zeile entfernen, lokale Kopie löschen | keiner |
| S11 | neuer Schlüssel in der Console, Passwortmanager, alten löschen | keiner |
| S12 | §8 | keiner |
| S13, S14 | Passwort bzw. Codes beim Anbieter neu erzeugen; Passwortmanager und Papier ersetzen | keiner |
| S15 | neues Notfallpaket mit neuer Passphrase; alte Kopien auf den Sticks und im Passwortmanager ersetzen, altes Papier vernichten | keiner |

### 9.4 Notfallpaket

**Inhalt:** das ganze Verzeichnis `/etc/earthx/secrets` (Secrets und `compose.env`; ab M6-08 mit der age-Identität, nach einer Rotation von S7 auch mit der alten, solange Sicherungen damit leben). Daneben, unverschlüsselt, ein Manifest: Dateinamen und Datum der letzten Änderung, keine Werte. **Nicht hinein:** Passphrase (S15), Wiederherstellungscodes (S14), Deploy-Schlüssel (S10, wird neu erzeugt), Admin-Schlüssel (S12). Wie wiederhergestellt wird, steht in §6.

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
docker run --rm -it -v ${PWD}:/p:ro -v C:\<checkout>\deploy:/d:ro alpine:3.22 sh -c 'apk add -q age bash coreutils tar && mkdir -p /etc/earthx && age -d /p/notfall-<datum>.tar.age | tar -x --no-same-owner -C /etc/earthx && ls -R /etc/earthx/secrets && env EARTHX_IMAGE_POSTGRES=pruefung EARTHX_IMAGE_APP=pruefung EARTHX_IMAGE_SEARCH=pruefung EARTHX_IMAGE_FRONTEND=pruefung bash /d/check-secrets.sh --owner root'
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
| S9 | neu erzeugen | falsche Herzschläge können einen Ausfall verdecken; drehen |
| S10 | neues Paar (§9.3) | erzwungener Befehl: nur `release.sh` mit `status`, `rollback` oder `deploy` eines Commits aus `main`, der den laufenden enthält, mit vier Images per Digest aus dem GHCR-Konto des Repos. Wer ihn hat, kann `rollback` auslösen und Images dieses Kontos ausrollen, auch ältere; eigene Images bringt er nur mit Schreibrecht an den Paketen dorthin. Austauschen |
| S11 | neuer Schlüssel in der Console | Bucket ganz offen; sofort drehen |
| S12 | §8, Konsole (§7.1) | §8 sofort |
| S13, S14 | Wiederherstellung beim Anbieter mit den Codes bzw. dem Ablauf des Anbieters | Passwort und 2FA sofort neu, Codes neu |
| S15 | Paket mit der alten Passphrase ist unbrauchbar: sofort neues Paket mit neuer Passphrase (der Server hat die Werte) | neues Paket mit neuer Passphrase, alte Kopien ersetzen |

## 10. Go-Live: Secrets und Einstellungen (für M6-13)

Nach M6-05 §8 (Server eingerichtet) und vor dem ersten Start (M6-07). M6-04 §6.2 Schritt 4 (Hash der Sperre) und 5 (`.env`) sind hier Schritt 7 und 4. Dauer geschätzt [A], aktive Arbeit rund 2,5 Stunden.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| 1 | Hetzner Console: Bucket in FSN1 anlegen, Schlüssel des Besitzers (S11) in den Passwortmanager | Console | 10 min |
| 2 | drei Dienstschlüssel (`api`, `tiler`, `jobs`), Bucket-Policy mit den Rechten aus §9.1 | Console | 20 min |
| 3 | Lebenszyklus setzen und prüfen nach M6-03 §4.3 (Ergebnis des Ablaufs nach 1–9 Tagen) | Ottos Rechner | 15 min + Wartezeit |
| 4 | `compose.env` aus `.env.prod.example` (§9.2) | Server | 10 min |
| 5 | S1 Postgres-Passwort und `pgpass` | Server | 5 min |
| 6 | S2–S4 in die Dateien | Server | 10 min |
| 7 | S5 Basic Auth; Passwort in den Passwortmanager | Server | 5 min |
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

**Danach, aus anderen Aufgaben:** Deploy (M6-07, §10.1), Scaleway und age (M6-08), Überwachung (M6-09), GitHub-App (M6-10). Jede trägt ihre Dateien in `SECRET_FILES` von `check-secrets.sh` ein; danach ein neues Notfallpaket.

### 10.1 Go-Live: Deploy (M6-07)

Nach Schritt 13, vor dem ersten Harvest-Lauf (M6-10). Plan `docs/plans/m6/m6-07-deployment.md` §6. Dauer geschätzt [A], aktive Arbeit rund 1,5 Stunden.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| 14 | Nach dem ersten Lauf des Workflows `Release` (er baut ab dem Merge von M6-07 bei jedem Merge, ohne Deploy): prüfen, ob die vier Pakete öffentlich sind, sonst auf **Public** stellen (M1 = 1; **nicht zurücknehmbar**), unten | GitHub, Server | 15 min |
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

1. **Prüfen:** GitHub → Profilbild oben rechts → *Your profile* → Reiter *Packages*. Jedes der vier Pakete `earthx-postgres`, `earthx-app`, `earthx-search`, `earthx-frontend` steht dort mit der Marke *Public* bzw. *Private*. Ein Paket fehlt: der Lauf von `Release` war nicht grün, erst das klären.
2. **Umstellen**, je Paket mit der Marke *Private*: Paket anklicken → rechts *Package settings* → ganz unten *Danger Zone* → *Change visibility* → *Public* wählen → den Namen des Pakets zur Bestätigung eintippen → *I understand the consequences, change package visibility*. Das lässt sich nicht zurücknehmen.
3. **Gegenprobe vom Server** (als Admin, ohne Anmeldung bei GHCR; die Referenzen stehen in der Zusammenfassung des Laufs von `Release`): für jede der vier Referenzen `sudo docker pull <referenz mit @sha256:…>`. Erwartet: jedes Image kommt; „unauthorized“ oder „denied“ heißt, das Paket ist noch privat. Danach die Images wieder entfernen: `sudo docker image rm <referenz>`.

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
   /srv/earthx/betrieb/deploy/release.sh deploy "$EARTHX_RELEASE_COMMIT" "$EARTHX_IMAGE_POSTGRES" "$EARTHX_IMAGE_APP" "$EARTHX_IMAGE_SEARCH" "$EARTHX_IMAGE_FRONTEND" --probe-red; echo "exit $?"
   /srv/earthx/betrieb/deploy/release.sh status | diff /tmp/vorher.txt - && echo unveraendert; rm /tmp/vorher.txt
   tail -n 1 /var/lib/earthx/release/history.log
   ```

   Erwartet: `exit 2`, „probe-red: the health check counts as red“ und „back on <commit>“, `unveraendert`, in `history.log` `probe-red <commit> back-on-current`, `dc ps` alle Dienste gesund. Die Dienste starten zweimal neu (Sekunden bis wenige Minuten Ausfall); darum zu einer ruhigen Zeit.
3. Danach `release.sh status`: der Commit aus 1 läuft.

### 10.3 Go-Live: Überwachung (M6-09)

Nach §10.1 (erster Deploy). Plan `docs/plans/m6/m6-09-ueberwachung.md` §3, §7, §8. Dauer geschätzt [A], aktive Arbeit rund 1,5 Stunden. Kein Name des Servers, keine Domain und keine Adresse in Namen oder Beschreibungen der Checks.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| Ü1 | Bedingungen der Gratis-Tarife lesen (healthchecks.io: Nutzung durch ein öffentliches Projekt, sonst Business für Open Source; Better Stack: „personal projects“); Preise prüfen | Ottos Rechner | 10 min |
| Ü2 | Konto bei healthchecks.io mit 2FA (S13); unter *Account Settings* → *Email Reports* stündliche Erinnerung, solange ein Check rot ist | healthchecks.io | 10 min |
| Ü3 | ntfy-App auf dem Telefon; Thema im Passwortmanager erzeugen: zufällig, 32 bis 64 Zeichen aus `A-Z a-z 0-9 _ -` (S9d; auf ntfy.sh ist der Name das Passwort); in der App abonnieren (Server ntfy.sh) | Telefon | 10 min |
| Ü4 | In healthchecks.io die Integrationen *Email* und *ntfy* (Server `https://ntfy.sh`, das Thema aus Ü3) anlegen | healthchecks.io | 10 min |
| Ü5 | Checks anlegen, je mit beiden Integrationen: `watch-critical` und `watch-warning` (Periode 5 min, Schonfrist 10 min); `backup` (1 Tag, 2 h; S16); `restore-test` (30 Tage, 5 Tage; S17). `harvest` legt M6-10 an | healthchecks.io | 15 min |
| Ü6 | Die Ping-URLs auf den Server, unten | Server | 10 min |
| Ü7 | Better Stack: Konto mit 2FA, ein HTTP-Monitor auf `https://<domain>/health`, Erwartung 200, Ablauf des Zertifikats an, Alarm per E-Mail; **keine Zugangsdaten** im Monitor (der Proxy nimmt `/health` von der Sperre aus) | Better Stack | 15 min |
| Ü7b | Beszel einrichten (§12.1) | Server, Ottos Rechner | 20 min |
| Ü8 | Probe, unten | Server, Telefon | 10 min |
| Ü9 | **Abnahme 9.1 Punkt 7**, unten | Server, Telefon | 40 min |
| Ü10 | Rückmeldung an M6-13: Uhrzeiten der Alarme und Entwarnungen aus Ü9 (aus Mail und App), Ausgabe von Ü8 (enthält keine Domain, keine URL) | — | 5 min |

**Ü6, URLs auf den Server** (in der Shell aus §9; je URL aus healthchecks.io in die verdeckte Eingabe; leer lassen schaltet einen Herzschlag aus):

```bash
mkdir -p -m 0700 monitoring
for name in watch_critical watch_warning backup restore_test; do read -rsp "$name: " v; echo; printf '%s\n' "$v" > monitoring/${name}_heartbeat_url; done; unset v
ls -l monitoring
```

Die Dateien von S16 und S17 legt M6-08 schon leer an (§10.2); die Schleife überschreibt sie. Dann das Thema aus Ü3 für den Rückfallweg (S9d):

```bash
read -rsp 'ntfy topic: ' v; echo; printf '%s\n' "$v" > monitoring/ntfy_topic; unset v
```

**Ü8, Probe:**

```bash
sudo -u earthx earthx-watch --dry-run; echo "exit $?"
sudo systemctl start earthx-watch.service && journalctl -t earthx-watch -n 5 --no-pager
systemctl list-timers earthx-watch.timer --no-pager
```

Erwartet: `exit 0` und nur `ok`-Zeilen (sonst erst die Befunde lösen, §12); danach `heartbeat watch_critical: ok sent` und `heartbeat watch_warning: ok sent`; in healthchecks.io beide Checks grün; der Timer läuft. Better Stack zeigt den Monitor grün.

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

## 12. Überwachung (M6-09)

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
| `reboot: pending for <n> days` | Warnung | eine Sperre hängt? `cat /proc/locks`, laufende Sicherung oder Harvest-Lauf; §3 |
| `schedule: last health run <n> h ago` | Warnung | `dc logs --tail 100 harvester` (Takt, M5-24) |
| `lock: held exclusively for <n> min` | Warnung | `release.sh status`, `last.log` (§4.1) |

**Logs:** Alle Container schreiben ins Journal (`docker logs` und `dc logs` lesen weiter), Tag = Name des Containers: `journalctl -t earthx-api-1 --since -1h`. Frist 14 Tage, höchstens 4 GiB, 20 GiB bleiben frei. Ein Container, der vor dem Wechsel erzeugt wurde, schreibt bis zum nächsten Deploy noch mit `local`. Das Access-Log des Proxys bleibt eine Datei im Volume `proxy-logs`, 7 Tage, mit gekürzter IP (M6-04).

**Herzschlag aus eigenen Läufen** (M6-10): `earthx-heartbeat <name> [ok|fail|start|log] [--body <datei>]` liest `monitoring/<name>_heartbeat_url`; leer = aus. Der Body nennt keine Adresse, keinen Host und keinen Pfad mit Kennungen.

### 12.1 Beszel

Ansicht und Verlauf von CPU, RAM, Platten, Netz und Containern; **keine Alarme** in Beszel (P4 = 1), die kommen vom Wächter. Eigenes Compose-Projekt `earthx-monitoring` aus `deploy/monitoring/compose.yaml`, unabhängig von Deploy und Rückweg. Hub nur auf `127.0.0.1:8090`, Agent ohne Port (Unix-Socket im gemeinsamen Volume), beide per Digest. Als `earthx`:

```bash
dm() { docker compose -f /srv/earthx/betrieb/deploy/monitoring/compose.yaml --env-file /etc/earthx/secrets/compose.env "$@"; }
```

**Zugang** von Ottos Rechner über einen Tunnel (der Admin darf Tunnel nur zu `127.0.0.1`, M6-05), dann im Browser `http://localhost:8090`:

```powershell
ssh -N -L 8090:127.0.0.1:8090 earthx
```

**Einrichten (Ü7b, einmal):**

1. Datei des Schlüssels leer anlegen (Shell aus §9): `: > monitoring/beszel_hub_key`. Dann nur den Hub starten: `dm up -d hub`.
2. Tunnel öffnen, im Browser den ersten Benutzer anlegen; Passwort in den Passwortmanager (S13).
3. *Add System*: Name `server` (kein Hostname), bei *Host / IP* `/beszel_socket/beszel.sock`. Den angezeigten **öffentlichen Schlüssel** (`ssh-ed25519 …`) kopieren; er ist kein Geheimnis.
4. Auf dem Server (Shell aus §9) eintragen und alles starten:

   ```bash
   read -rp 'public key: ' k && printf '%s\n' "$k" > monitoring/beszel_hub_key; unset k
   dm up -d && dm ps
   ```

5. Im Browser erscheint das System nach höchstens einer Minute mit Werten. `hub` und `agent` sind in `dm ps` `healthy`. Ab jetzt prüft der Wächter beide (Warnung, wenn einer fehlt oder steht).

**Neue Fassung:** kommt per PR als neuer Digest in `compose.yaml`. Nach dem nächsten Deploy liegt die Datei im Klon „Betrieb“; dann `dm pull && dm up -d`. Die Daten des Hubs bleiben im Volume `earthx-monitoring_hub-data`; ein Verlust kostet nur den Verlauf (neu einrichten wie oben).
