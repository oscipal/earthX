# Betriebshandbuch

Wie der Server von EarthX eingerichtet, neu gestartet, aktualisiert und wiederhergestellt wird. Für eine Person ohne Vorwissen über diesen Server (`adr/0042` §2, Z1).

- **Stand:** 30.11.2026, M6-05. Teile, die erst spätere Aufgaben bauen, sind mit ihrer Nummer markiert und werden dort ergänzt.
- **Grundlage:** `adr/0042`; `docs/plans/m6/m6-05-server-einrichten.md` (Installation, Prüfungen); `deploy/setup.sh`; `compose.prod.yaml`.
- **Nie hier:** Adressen, Hostnamen, die Domain, Schlüssel, Passwörter. Sie liegen bei Otto: `~\.ssh\config` (Alias `earthx`), Passwortmanager, Notfallpaket (M6-06).

Befehle mit `sudo` laufen als Admin in der SSH-Sitzung (`ssh earthx`). Befehle für Compose laufen als Dienstbenutzer im Klon des Betriebs:

```bash
cd /srv/earthx/betrieb && sudo -u earthx docker compose -f docker-compose.yml -f compose.prod.yaml <befehl>
```

Die Werte für die Pflichtvariablen der Überlagerung (Images, Bucket, `EARTHX_SECRETS_DIR`) liest Compose ab M6-06/M6-07 aus einer Datei auf dem Server; bis dahin startet der Stack dort nicht.

---

## 1. Überblick

| Was | Wo | Besitzer |
|---|---|---|
| Hardware | Hetzner AX42-1, FSN1, 2 × NVMe im Software-RAID 1 (`/proc/mdstat`) | Robot (Hetzner) |
| Betriebssystem | Ubuntu LTS aus `installimage`, Zeitzone UTC | |
| Admin | ein Benutzer mit SSH-Schlüssel, Passwort nur für `sudo` und Konsole, Gruppen `sudo`, `earthx-ssh` | Otto |
| Dienstbenutzer `earthx` | besitzt Klone, Secrets, Ausgaben; in `docker` | |
| Klon Betrieb | `/srv/earthx/betrieb` (immer `main`); von hier startet Compose | `earthx` |
| Klon Harvest | `/srv/earthx/harvest` (Branches des Harvest-Laufs, M6-10) | `earthx` |
| Secrets | `/etc/earthx/secrets` (0700), Dateien 0600 (M6-06) | `earthx` |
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

Ereignisse ansehen: `journalctl -t earthx-hw`; gesperrte Verbindungen aus Containern: `journalctl -k -g earthx-egress-blocked`.

## 2. Einrichten

Ganz neu (neuer Server, Umzug, Totalverlust): `docs/plans/m6/m6-05-server-einrichten.md` §2 Schritt für Schritt, danach §5 (Prüfungen). Kurz:

1. Robot: Schlüssel `earthx-admin` hinterlegt, Robot-Firewall nach Plan §3.5 (falls gewählt), Rettungssystem aktiv.
2. Im Rettungssystem `/autosetup` schreiben, `installimage`, Neustart (Plan §2.3).
3. Als root: Admin mit `adduser` anlegen, Repo nach `/root/earthX-setup` klonen, `bash /root/earthX-setup/deploy/setup.sh --admin <admin>` (Plan §2.4).
4. In einem zweiten Fenster `ssh earthx` und `sudo -v`; erst dann die root-Sitzung schließen.
5. Prüfungen aus Plan §5; danach Secrets (M6-06), erster Deploy (M6-07) mit `SHOW data_checksums` = `on`.

**Wieder ausführen** nach einer Änderung unter `deploy/` (nach dem Merge):

```bash
sudo -u earthx git -C /srv/earthx/betrieb pull --ff-only
sudo bash /srv/earthx/betrieb/deploy/setup.sh --admin "$USER"
```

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
| Plattform (Images) | Deploy aus `main` (M6-07); zurück auf den vorigen Digest | mit jedem Merge |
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

## 5. RAID und Platten

**Zustand:** `cat /proc/mdstat` zeigt je Array `[UU]`; `[U_]` oder `[_U]` heißt: ein Spiegel fehlt. `sudo smartctl -H /dev/nvme0` (bzw. `nvme1`) muss `PASSED` zeigen. Monatlich prüft `mdcheck` die Spiegel; Fehler stehen im Journal (`earthx-hw`). Den Alarm baut M6-09.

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
4. **Secrets** aus dem Notfallpaket nach `/etc/earthx/secrets` (M6-06).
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
2. Alle Secrets drehen (Liste aus M6-06), Deploy-Schlüssel und GitHub-App-Schlüssel (M6-10) widerrufen, Admin-Schlüssel neu (§8).
3. Server neu aufsetzen nach §6, nicht bereinigen.
4. Meldung nie als öffentliches Issue (`ENTSCHEIDUNGEN_2026-09-18.md` §4, `SECURITY.md`).

### 7.4 Platte voll

```bash
df -h / && sudo du -xsh /var/lib/docker /var/lib/earthx/ausgaben /var/log
sudo docker system df
```

Container-Logs rotieren (20 MB × 5 je Container). Alte Ausgaben unter `/var/lib/earthx/ausgaben` löschen (Frist setzt M6-10), alte Images mit `sudo docker image prune`, das Journal mit `sudo journalctl --vacuum-time=14d`. Volumes nie mit `prune` löschen.

## 8. Rotation

| Was | Wie | Wann |
|---|---|---|
| SSH-Schlüssel des Admins | neuen Schlüssel erzeugen (Plan §2.1), an `~/.ssh/authorized_keys` anhängen, mit `ssh -i <neu>` prüfen, alten entfernen; in Robot den Schlüssel tauschen | jährlich, bei Verlust sofort |
| Passwort des Admins | `passwd`; Passwortmanager | jährlich, bei Verdacht |
| Secrets der Plattform | Liste und Ablauf aus M6-06 | jährlich, bei Verdacht (`adr/0042` §6.3) |
| Deploy-Schlüssel | M6-07 | jährlich |
| Schlüssel der GitHub-App | M6-10 | jährlich |

Nach jeder Rotation: Notfallpaket aktualisieren (M6-06).
