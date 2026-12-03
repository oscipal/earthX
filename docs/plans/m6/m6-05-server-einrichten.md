# M6-05 — Server einrichten und härten, Betriebshandbuch

**Stand:** 01.12.2026, **fertig** (Antworten Otto J1–J5 vom 30.11.2026, §4a). Der Server wird erst kurz vor dem Launch bestellt; alles, was ihn braucht, steht in Reihenfolge in §8 „Für die Go-Live-Anleitung (M6-13)“. **Aufgabe:** M6-05 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, ein Draft-PR.

**Grundlage:** `adr/0042` §4.2–§4.4, §5.2–§5.4, §6, §7.3, §8.1, §10; M6-Plan §4.2, §5 (M6-05); `docs/plans/m6/m6-03-produktions-compose.md`; `docs/plans/m6/m6-01-messung-rechenort.md` §9b.6; `docs/lokale-pruefung.md`; `KLAERUNGEN.md` B8.

**Im PR:** dieser Plan, `deploy/` (`setup.sh`, Firewall, systemd-Units, Ereignis-Skript), `backend/tests/test_deploy_setup.py`, `docs/betrieb.md`, Nachträge M6-05 in `adr/0042` §4.3 und §5.2 und im M6-Plan §5 (M6-07, M6-08, M6-10), zwei Zeilen im Entscheidungslog.
**Unverändert:** `backend/` außer dem Test, `frontend/`, `compose.prod.yaml`, `docker-compose.yml`, `.github/`, `.claude/`, `CLAUDE.md`. Nichts bestellt, kein Konto angelegt, kein Zugriff auf einen Server. Keine Adresse, kein Hostname eines Servers, kein Secret, keine Domain (`adr/0042` §7.2).

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Primärquelle als Rohdatei von GitHub gelesen, **S** Suchtreffer (Seite aus der Sitzung nicht abrufbar), **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Installation** über das Rettungssystem mit `installimage`, Software-RAID 1 über beide NVMe, Ubuntu 24.04 LTS (§2; J4 = 1, beim Go-Live gegen 26.04 neu prüfen). Otto führt alles aus; die Befehle stehen hier.
2. **`deploy/setup.sh`**, idempotent, zwölf Schritte (§3): Admin-Benutzer mit sudo, SSH nur mit Schlüssel und ohne root; Firewall des Rechners als eigene nftables-Tabelle (eingehend 22 gedrosselt, 80, 443); Container über die Kette `DOCKER-USER` ohne Zugang zu privaten Netzen und Metadaten-Adressen und von außen nur über 80/443; Sicherheitsupdates mit Neustart nur, wenn kein Harvest-Lauf und keine Sicherung die gemeinsame Sperre `/run/lock/earthx.lock` hält (§3.6); Docker aus dem Repo des Herstellers mit geprüftem Schlüssel; Swap; Zeit; RAID- und SMART-Ereignisse ins Journal; Verzeichnisse und zwei Klone.
3. **Geprüft in der Sitzung** [M]: `bash -n`, shellcheck, zwei Läufe von `setup.sh` in einem Ubuntu-24.04-Container (der zweite ändert nichts), beide Firewalls mit echten Paketen in Netz-Namespaces, der Neustart mit gehaltener und freier Sperre, 59 Tests (§7).
4. **Prüfungen nach der Einrichtung** (§5) als Bash-Blöcke auf dem Server und ein `local-check`-Block von Ottos Rechner. O-M2 (DNS/TLS zu EODC) läuft dort mit; O-M1 nach dem ersten Deploy aus M6-07, spätestens in M6-13 (§6.1). `SHOW data_checksums` prüft M6-07 beim ersten Start von Postgres (§6.2).
5. **Hetzner-Firewall** (Robot) als zweite Schicht: zustandslos, nur IPv4 sinnvoll filterbar; J2 = 1, die acht Regeln aus §3.5 sind Schritt 2 der Go-Live-Anleitung (§8).
6. **Go-Live (§8):** Bestellung, Installation, Prüfungen, O-M2 in Reihenfolge mit Dauer; rund 2 Stunden aktive Arbeit plus Lieferzeit.

## 1. Umfang

| Teil | hier | später |
|---|---|---|
| Installation, Härtung, Firewall, Docker, Verzeichnisse | §2, §3 | — |
| Werte der Secrets, `.env` auf dem Server | nur das Verzeichnis `EARTHX_SECRETS_DIR` (0700) | M6-06 |
| Images, erster Start, Deploy-Schlüssel des Benutzers `earthx` | — | M6-07 |
| Proxy, TLS, DNS | Hinweis auf DNS-Einträge (§6.3) | M6-04, M6-11 |
| Alarm bei RAID-, SMART-, Update-Ereignissen | Ereignisse ins Journal (Tag `earthx-hw`) | M6-09 |
| Harvest-Lauf | zweiter Klon `harvest`, Ordner für Ausgaben | M6-10 |

## 2. Installation (Otto)

Windows, PowerShell 5.1. Keine Adresse, kein Hostname und kein Schlüssel geht in den PR oder den Chat. Die Reihenfolge mit Dauer steht in §8; hier die Befehle.

### 2.1 Schlüssel und SSH-Einträge (einmal)

Ein eigener Schlüssel nur für diesen Server, **mit** Passphrase: Kein Block meldet sich damit ohne Otto an (§5.5).

```powershell
ssh-keygen -t ed25519 -f $HOME\.ssh\earthx-admin -C earthx-admin
```

In Robot: *Key management → New key*, Inhalt von `earthx-admin.pub`, Name `earthx-admin`. Mit diesem Schlüssel startet das Rettungssystem, und `installimage` übernimmt ihn ins neue System (`TAKE_OVER_RESCUE_SYSTEM_SSH_PUBLIC_KEYS`, Vorgabe `yes`) [P\*, `installimage/functions.sh`].

Nach der Lieferung die IPv4 aus Robot eintragen (`<IPv4>` ersetzen, `<admin>` ist der Benutzername aus §2.4; die Datei bleibt bei Otto):

```powershell
$c = "Host earthx`n  HostName <IPv4>`n  User <admin>`nHost earthx-root`n  HostName <IPv4>`n  User root`nHost earthx earthx-root`n  IdentityFile ~/.ssh/earthx-admin`n  IdentitiesOnly yes`n"
Add-Content -Path $HOME\.ssh\config -Value $c -Encoding ascii
```

`earthx-root` braucht es nur für das Rettungssystem und den ersten Lauf von `setup.sh`.

### 2.2 Bestellung und Rettungssystem

1. **Robot-Firewall** (J2 = 1): die acht Regeln aus §3.5 vorher als Vorlage anlegen und dem Server gleich nach der Lieferung zuweisen, vor der ersten Anmeldung.
2. **Bestellen:** AX42-1, FSN1, wie `adr/0042` §4.2. Als Betriebssystem das Rettungssystem (Linux) mit Schlüssel `earthx-admin` wählen, falls angeboten; sonst nach der Lieferung: *Server → Rescue → Linux, Schlüssel `earthx-admin` → Activate*, dann *Reset → Hardware-Reset* [S, docs.hetzner.com, Rescue System].
3. Anmelden: `ssh earthx-root`. Der Fingerabdruck gehört zum Rettungssystem; nach der Installation ändert er sich (§2.4).

### 2.3 `installimage` (Bash, im Rettungssystem)

Platten und Image ansehen:

```bash
lsblk -d -o NAME,SIZE,MODEL
ls -d /root/.oldroot/nfs/images/*buntu*
```

Erwartet: `nvme0n1` und `nvme1n1`, je rund 477 G; eine Datei `Ubuntu-2404-noble-amd64-base.tar.gz` [S, Name aus Vorwissen; der Pfad folgt aus `IMAGESPATH="$SCRIPTPATH/../images/"`, P\*]. Heißt sie anders, die Zeile `IMAGE` unten anpassen.

Konfiguration schreiben und installieren. `installimage` liest `/autosetup` ohne Menü [P\*, `installimage`]; im UEFI-Modus braucht es eine ESP, die es selbst als RAID 1 mit Metadaten 1.0 anlegt [P\*, `functions.sh`]. Kein Swap hier, `setup.sh` legt eine Datei an (§3).

```bash
read -r -p 'Hostname (kurz, ohne Domain): ' name
efi=''; [ -d /sys/firmware/efi ] && efi='PART /boot/efi esp 256M'
cat > /autosetup <<EOF
DRIVE1 /dev/nvme0n1
DRIVE2 /dev/nvme1n1
SWRAID 1
SWRAIDLEVEL 1
BOOTLOADER grub
HOSTNAME $name
$efi
PART /boot ext3 1024M
PART / ext4 all
IMAGE /root/.oldroot/nfs/images/Ubuntu-2404-noble-amd64-base.tar.gz
EOF
installimage && reboot
```

Dauer wenige Minuten [S]. Endet `installimage` mit Fehler, steht die Ursache in `/root/debug.txt`; Otto schickt die letzte Zeile ohne Adressen.

### 2.4 Erster Lauf von `setup.sh`

Auf Ottos Rechner den alten Fingerabdruck entfernen (`ssh-keygen -R <IPv4>`), dann `ssh earthx-root`. Als root auf dem Server:

```bash
read -r -p 'Name des Admin-Benutzers: ' admin
adduser --gecos '' "$admin"
apt-get update -q && apt-get install -y -q git
git clone -q https://github.com/oscipal/earthX.git /root/earthX-setup
bash /root/earthX-setup/deploy/setup.sh --admin "$admin"
```

- `adduser` fragt das Passwort. Es gilt nur für `sudo` und die Konsole in Robot (KVM), nie für SSH; es kommt in den Passwortmanager.
- `setup.sh` gibt je Schritt eine Zeile aus und bricht mit `setup: …` ab, wenn etwas nicht stimmt. Ein zweiter Lauf ändert nichts.

**Vor dem Schließen der root-Sitzung** in einem zweiten Fenster `ssh earthx`, dann `sudo -v` (Passwort). Klappt das, root-Sitzung schließen und `sudo rm -rf /root/earthX-setup`. Klappt es nicht, bleibt die root-Sitzung offen; ohne sie hilft nur das Rettungssystem (`docs/betrieb.md`, Notfall).

Später läuft `setup.sh` aus dem Klon des Betriebs: `sudo bash /srv/earthx/betrieb/deploy/setup.sh --admin <admin>` (`--reboot-time` und `--swap-gib` wie beim ersten Lauf).

## 3. Was `setup.sh` tut

| Schritt | Inhalt | Grund |
|---|---|---|
| 1 Vorbedingungen | root, Ubuntu 24.04 oder 26.04, Admin mit Passwort, RAID sichtbar | bricht ab, bevor etwas geändert ist |
| 2 Pakete | u. a. `nftables`, `unattended-upgrades`, `smartmontools`, `mdadm`, `bind9-dnsutils`, ohne Empfehlungen (kein Mailserver) | |
| 3 Benutzer | Admin in `sudo` und `earthx-ssh`; Schlüssel von root übernommen, falls er keinen hat; Dienstbenutzer `earthx` ohne Schlüssel; Passwort von root gesperrt | Admin nicht in `docker`: wer dort ist, ist faktisch root (M6-Plan §4.3) |
| 4 SSH | Drop-in `00-earthx.conf`: kein root, kein Passwort, nur Gruppe `earthx-ssh`, Tunnel nur zu `127.0.0.1`; `sshd -t` vor dem Neuladen, danach die wirksamen Werte gelesen | das erste Vorkommen gilt bei sshd, daher `00-` |
| 5 Firewall des Rechners | Tabelle `inet earthx` (§3.3), Unit `earthx-firewall.service`; `nftables.service` maskiert, `ufw` aus | |
| 6 Zeit | Zeitzone UTC, NTP an; chrony oder timesyncd muss laufen | Server von `installimage` bekommen die NTP-Server des Hosters [P\*, `config.sh`] |
| 7 Swap | `/swapfile` (Vorgabe 8 GiB), `vm.swappiness = 10`; vorhandener Swap bleibt | 64 GB RAM, Grenzen der Container (M6-03) |
| 8 Updates | `unattended-upgrades` nur aus Ubuntus Sicherheits-Origin, ohne eigenen Neustart; Neustart über `earthx-reboot.timer` um 04:00 UTC, nur bei freier Sperre (§3.6) | Docker nicht automatisch: ein Update startet den Daemon neu |
| 9 Docker | Repo `download.docker.com`, Schlüssel mit Fingerabdruck geprüft, Pakete wie in der Doku; `live-restore`, Log-Treiber `local`; Compose ≥ 2.24.4 | [P\*, Docker-Doku „Install Docker Engine on Ubuntu“]; M6-03 braucht `!reset` |
| 10 Container | Kette `DOCKER-USER` (§3.4), Unit `earthx-docker-user.service` nach jedem Start von Docker | |
| 11 RAID, SMART | `PROGRAM` in `mdadm.conf` und `smartd -M exec` rufen `earthx-hw-event` (Journal, Tag `earthx-hw`); Timer der monatlichen RAID-Prüfung an | Grundlage für M6-09 (`adr/0042` §5.4) |
| 12 Verzeichnisse | `/srv/earthx/betrieb`, `/srv/earthx/harvest` (Klone, Besitzer `earthx`), `/etc/earthx/secrets` (0700, `earthx`), `/var/lib/earthx/ausgaben` (0750) | M6-03 `EARTHX_SECRETS_DIR`, M6-10 |

### 3.1 Benutzer

- **Admin** (Name wählt Otto): SSH-Schlüssel, Passwort nur für `sudo` und die Konsole.
- **`earthx`**: besitzt die Klone, die Secrets und die Ausgaben, ist in `docker`, startet Compose. Kein Schlüssel in M6-05. M6-07 hängt den Deploy-Schlüssel mit `command=` an und nimmt ihn in `earthx-ssh` auf.

### 3.2 Zwei Klone, ein Compose-Projekt

`betrieb` bleibt auf `main` und ist der Ort für `docker compose`. `harvest` wechselt Branches (M6-10) und wird nie für den Betrieb genutzt. Weil `compose.prod.yaml` `name: earthx` setzt (M6-03 H1), sprechen beide dasselbe Projekt und dieselben Volumes an.

### 3.3 Firewall des Rechners (`deploy/firewall/host.nft`)

- Policy `drop` in `input`; erlaubt: bestehende Verbindungen, `lo`, ICMP/ICMPv6, TCP 22, TCP 80, TCP 443, UDP 443 (HTTP/3 des Proxys).
- **„22 eingeschränkt“** heißt hier: mehr als 10 neue Verbindungen je Minute (Burst 20) von einer Adresse werden verworfen, je IPv4 und IPv6; Anmeldung nur mit Schlüssel. Eine Liste erlaubter Adressen gibt es nicht, weil der Deploy (M6-07) von wechselnden Adressen der GitHub-Runner kommt und Ottos Adresse wechselt (J1).
- **Nur diese Tabelle**, nie `flush ruleset`: Docker legt seine Regeln über `iptables-nft` in denselben Kernel; ein `flush ruleset` (Vorgabe in `/etc/nftables.conf`) nähme sie mit. Darum eine eigene Unit statt `nftables.service`, und ohne `ExecStop`.
- **Docker-Hinweis:** Die Doku nennt Regeln „created with `nft`“ auf einem Docker-Rechner „not supported“ und verweist auf `DOCKER-USER` [P\*, Docker-Doku „Install … Firewall limitations“]. Die Tabelle hängt nur am Hook `input` und berührt `forward` nicht, wo Docker arbeitet; in der Sitzung laufen beide zusammen [M, §7]. Der Auftrag nennt nftables; die Alternative ist J5.

### 3.4 Container: Kette `DOCKER-USER` (`deploy/firewall/docker-user.sh`)

Docker wertet `DOCKER-USER` vor den eigenen Regeln aus und ändert sie nie [P\*, Docker-Doku „Docker with iptables“]. Für IPv4 und IPv6:

1. Antworten bestehender Verbindungen: weiter zu Dockers Regeln (`RETURN`).
2. **Ausgehend aus einem Container** (`docker0`, `br-+`): zu einem anderen Container auf Dockers Brücken weiter wie bisher; sonst gesperrt (`REJECT` mit „admin prohibited“, Log gedrosselt mit `earthx-egress-blocked:`) für `0.0.0.0/8`, `10/8`, `100.64/10`, `127/8`, `169.254/16` (Metadaten), `172.16/12`, `192.0.0/24`, `192.168/16`, `198.18/15`, Multicast und `240/4`; IPv6 `::/127`, `::ffff:0:0/96`, `fc00::/7` (darin die Metadaten-Adresse von AWS), `fe80::/10`, `ff00::/8`.
3. **Eingehend von außen zu einem Container:** nur Port 80/443 nach der ursprünglichen Zieladresse (`--ctorigdstport`, wie in der Docker-Doku); alles andere `DROP`. Das hält auch einen aus Versehen veröffentlichten Port zu.
4. Fehlt Dockers Sprung `FORWARD → DOCKER-USER` (anderes Firewall-Backend, z. B. das experimentelle nftables-Backend ab Docker 29, das keine `DOCKER-USER`-Kette kennt [P\*]), bricht das Skript ab, statt still nichts zu schützen.

**Nachtrag M6-04 (01.12.2026, L2 = 1):** Mit dem IPv6-Netz des Proxys sperrt die Liste für IPv6 zusätzlich `::/96` (statt `::/127`), NAT64 (`64:ff9b::/96`, `64:ff9b:1::/48`), 6to4 (`2002::/16`), `2001::/23` (u. a. Teredo, Benchmarking), `100::/64` und `fec0::/10`; `daemon.json` setzt `ip6tables` ausdrücklich (`docs/plans/m6/m6-04-proxy-tls.md` §2.11).

Das ist B8 Stufe 2 auf Netzebene ohne Code. Die Prüfungen des `gateway` bleiben; der Filter gilt auch für einen Prozess, der sie umgeht. Der Weg zum eigenen Objektspeicher (öffentlicher Endpunkt des Anbieters) ist nicht betroffen.

### 3.5 Hetzner-Firewall für dedizierte Server

**Befund** [S, docs.hetzner.com/robot/dedicated-server/firewall, Seite zuletzt 17.02.2023 geändert; Ansible-Modul `community.hrobot.firewall`]:

- kostenlos in Robot, filtert vor dem Server, also auch, wenn auf dem Server etwas falsch eingestellt ist;
- **zustandslos**: Antworten auf ausgehende Verbindungen brauchen eigene Regeln, sonst bricht der Harvest;
- IPv4 wird immer gefiltert, IPv6 nur mit eigenem Schalter; für IPv6 keine Adressfilter, ICMPv6 nicht filterbar;
- Regeln von oben nach unten, am Ende verwerfen; Zahl der Regeln begrenzt.

**Bewertung [A]:** sinnvoll als zweite Schicht für IPv4, weil sie Fehler auf dem Rechner abfängt (Unit startet nicht, ein Dienst lauscht auf allen Adressen) und schon vor `setup.sh` gilt. Für IPv6 bringt sie wenig. Kosten: Pflege an zwei Stellen, Risiko für ausgehende Verbindungen; beides fangen die Prüfungen in §5 ab.

**Regeln, falls J2 = 1** (Robot: *Firewall*, eingehend, IPv4; IPv6-Filter aus):

| # | Protokoll | Quellport | Zielport | TCP-Flags | Zweck |
|---|---|---|---|---|---|
| 1 | ICMP | | | | Ping, MTU |
| 2 | TCP | | 22 | | SSH |
| 3 | TCP | | 80 | | Proxy |
| 4 | TCP | | 443 | | Proxy |
| 5 | UDP | | 443 | | HTTP/3 |
| 6 | TCP | | 32768-65535 | ack | Antworten auf ausgehende TCP-Verbindungen |
| 7 | UDP | 53 | 32768-65535 | | Antworten des DNS |
| 8 | UDP | 123 | 32768-65535 | | Antworten des NTP |

Ausgehend keine Regel. Ports 32768–60999 sind der Linux-Bereich für ausgehende Verbindungen [A]; Docker maskiert Container in denselben Bereich [A].

### 3.6 Neustart nach Updates und gemeinsame Sperre (J3 = 1 mit Bedingung)

**Pfad der Sperre: `/run/lock/earthx.lock`.** `setup.sh` legt die Datei über `/etc/tmpfiles.d/earthx.conf` bei jedem Start an (0644, root); `/run` ist nach einem Neustart leer, eine liegengebliebene Sperre gibt es also nicht.

| Wer | Wie | Wirkung |
|---|---|---|
| Harvest-Lauf (M6-10) | hält die Sperre **geteilt**, solange er läuft: `flock -s /run/lock/earthx.lock <lauf>` | kein Neustart während des Laufs |
| Sicherung (M6-08) | ebenso: `flock -s /run/lock/earthx.lock <sicherung>` | kein Neustart während der Sicherung |
| `earthx-reboot.timer` (täglich 04:00 UTC, `--reboot-time`) | `earthx-reboot-if-needed`: nur wenn `/run/reboot-required` existiert; nimmt die Sperre **exklusiv ohne Warten** (`flock -n -x`) | frei: Neustart, die Sperre bleibt bis dahin gehalten, kein Lauf beginnt dazwischen; gehalten: Eintrag `earthx-reboot` im Journal, nächster Versuch am nächsten Tag zur selben Zeit |

- **Geteilt**, damit Harvest-Lauf und Sicherung einander nicht blockieren. Dass nie zwei Harvest-Läufe gleichzeitig laufen, regelt M6-10 mit einer eigenen Sperre.
- Lesend geöffnet genügt (`flock -s` auf eine Datei, die `earthx` nicht schreiben darf) [M, §7].
- Der Timer holt eine verpasste Zeit nicht nach (`Persistent=false`): Ein Neustart des Servers am Morgen startet ihn nicht ein zweites Mal.
- `unattended-upgrades` startet nie selbst neu (`Automatic-Reboot "false"`).
- Bleibt die Sperre tagelang gehalten (hängender Lauf), meldet M6-09 einen ausstehenden Neustart, der älter als 7 Tage ist [A].
- **Vermerk an M6-08 und M6-10:** Nachtrag im M6-Plan §5; die Zeit des Laufs frei wählbar, ein Lauf über 04:00 UTC verschiebt den Neustart nur.

## 4. Fragen an Otto

**J1 — SSH-Port 22 „eingeschränkt“: wie?**
1. Drossel je Adresse (10/min) und nur Schlüssel, keine Liste erlaubter Adressen; Deploy aus GitHub (M6-07) bleibt möglich **(Empfehlung)**
2. Liste erlaubter Adressen: Ottos Adresse und die Bereiche der GitHub-Runner (lange, wechselnde Liste)
3. Nur Ottos Adresse; Deploy dann nicht per SSH aus GitHub (M6-07 neu planen)

**J2 — Hetzner-Firewall zusätzlich?**
1. Ja, nur IPv4 eingehend, die acht Regeln aus §3.5, vor dem ersten Start **(Empfehlung)**
2. Nein, nur die Firewall des Rechners

**J3 — Neustart nach Kernel-Updates?**
1. Automatisch, wenn ein Update ihn verlangt, um 04:00 UTC; M6-08 und M6-10 legen Sicherung und Harvest-Lauf nicht auf diese Zeit **(Empfehlung)**
2. Von Hand: `setup.sh --reboot-time off`, M6-09 meldet einen ausstehenden Neustart

**J4 — Ubuntu-Fassung?**
1. 24.04 LTS: gleiche Fassung wie R-H in M6-01, reif; Standard-Support bis 2029, Wechsel auf 26.04 als Neuinstallation nach dem Handbuch, spätestens beim Umzug aus der Wiedervorlage ECC (`adr/0042` §5.5) **(Empfehlung)**
2. 26.04 LTS: länger unterstützt, Docker unterstützt sie [P\*]; neuere Standardwerkzeuge (z. B. chrony statt timesyncd [S]), in der Sitzung nicht geprüft. `setup.sh` nimmt beide

**J5 — Firewall des Rechners mit nftables trotz Docker-Hinweis (§3.3)?**
1. Eigene Tabelle nur für `input`, Container über `DOCKER-USER` mit `iptables` (so umgesetzt) **(Empfehlung)**
2. Alles über `iptables` (`INPUT` und `DOCKER-USER`), ganz im von Docker unterstützten Weg; `host.nft` entfällt

## 4a. Antworten Otto (30.11.2026, 18:43)

- **Vorgabe:** Der Server wird erst kurz vor dem Launch bestellt, also in einigen Monaten. M6-05 ist damit ohne Server fertig; alles, was ihn braucht, steht in §8 für die Go-Live-Anleitung (M6-13).
- **J1 = 1:** Drossel je Adresse, nur Schlüssel, keine Liste erlaubter Adressen (§3.3, wie umgesetzt).
- **J2 = 1:** Hetzner-Firewall zusätzlich, nur IPv4 eingehend; die acht Regeln aus §3.5 sind Schritt 2 der Go-Live-Anleitung (§8).
- **J3 = 1 mit Bedingung:** automatischer Neustart um 04:00 UTC **nur, wenn kein Harvest-Lauf (M6-10) und keine Sicherung (M6-08) läuft**, über eine gemeinsame Sperre; sonst am nächsten Tag zur selben Zeit. Umgesetzt mit `earthx-reboot.timer` und der Sperre `/run/lock/earthx.lock` (§3.6); `unattended-upgrades` startet nicht mehr selbst neu. Vermerk für M6-08 und M6-10 im M6-Plan §5.
- **J4 = 1:** Ubuntu 24.04 LTS. **Beim Go-Live wird 24.04 gegen 26.04 neu geprüft** (§8, Schritt 4): Unterstützung durch Docker und `installimage`, Stand von 26.04.x, Werkzeuge mit geändertem Standard. `setup.sh` nimmt beide Fassungen.
- **J5 = 1:** eigene nftables-Tabelle nur für `input`, Container über `DOCKER-USER` (wie umgesetzt).

## 5. Prüfungen nach der Einrichtung

Jeder Block gibt nur `ok …` oder `FEHLER …` mit Zahlen aus, keine Adressen. Otto schickt die Zeilen an die Sitzung, die die Go-Live-Anleitung begleitet (M6-13). Auf dem Server als Admin in der SSH-Sitzung (`ssh earthx`), `sudo` fragt einmal nach dem Passwort.

### 5.1 RAID und Platten

```bash
(
ok() { echo "ok      $*"; }; bad() { echo "FEHLER  $*"; }
n=$(grep -c '^md' /proc/mdstat); uu=$(grep -c '\[UU\]' /proc/mdstat)
[ "$n" -ge 2 ] && [ "$uu" -eq "$n" ] && ok "RAID: $n Arrays, alle [UU]" || bad "RAID: $n Arrays, $uu mit [UU]"
for md in /dev/md[0-9]*; do sudo mdadm --detail --test "$md" >/dev/null && ok "$md sauber" || bad "$md: sudo mdadm --detail $md"; done
for d in /dev/nvme0 /dev/nvme1; do
  sudo smartctl -H "$d" | grep -q PASSED && ok "$d SMART PASSED" || bad "$d SMART"
  sudo smartctl -j -a "$d" | jq -r '.nvme_smart_health_information_log | "        verbraucht \(.percentage_used) %, Medienfehler \(.media_errors)"'
done
sudo mdadm --monitor --scan --oneshot --test >/dev/null 2>&1; sleep 2
[ "$(journalctl -t earthx-hw --since -1min | grep -c TestMessage)" -ge 1 ] && ok "mdadm meldet ins Journal" || bad "kein TestMessage unter earthx-hw"
systemctl -q is-active smartmontools && ok "smartd laeuft" || bad "smartd"
systemctl -q is-enabled mdcheck_start.timer && ok "monatliche RAID-Pruefung an" || bad "mdcheck_start.timer"
)
```

### 5.2 Firewall, SSH, Updates, Zeit (innen)

```bash
(
ok() { echo "ok      $*"; }; bad() { echo "FEHLER  $*"; }
sudo nft list chain inet earthx input | grep -q 'policy drop' && ok "Tabelle inet earthx, policy drop" || bad "inet earthx fehlt"
systemctl -q is-enabled earthx-firewall && ok "earthx-firewall beim Start" || bad "earthx-firewall nicht enabled"
for t in iptables ip6tables; do
  [ "$(sudo $t -S DOCKER-USER | tail -n1)" = '-A DOCKER-USER -j DROP' ] && ok "$t DOCKER-USER gesetzt" || bad "$t DOCKER-USER"
  sudo $t -C FORWARD -j DOCKER-USER 2>/dev/null && ok "$t FORWARD springt nach DOCKER-USER" || bad "$t ohne Sprung"
done
ports=$(sudo ss -Htlnu | awk '$5 !~ /^(127\.|\[::1\]|\[::ffff:127\.)/ { n = split($5, a, ":"); print $1 "/" a[n] }' | sort -u | paste -sd' ')
[ "$ports" = 'tcp/22' ] && ok "lauscht nach aussen nur auf tcp/22" || bad "lauscht nach aussen: $ports"
eff=$(sudo sshd -T)
for w in 'permitrootlogin no' 'passwordauthentication no' 'allowgroups earthx-ssh'; do grep -qx "$w" <<<"$eff" && ok "sshd $w" || bad "sshd ohne $w"; done
[ "$(sudo passwd -S root | awk '{print $2}')" = L ] && ok "Passwort von root gesperrt" || bad "root hat ein Passwort"
[ "$(apt-config dump | awk -F'"' '/^Unattended-Upgrade::Automatic-Reboot /{print $2}')" = false ] && ok "unattended-upgrades startet nicht selbst neu" || bad "Automatic-Reboot nicht false"
systemctl -q is-enabled earthx-reboot.timer && ok "Neustart-Timer an ($(systemctl show -p TimersCalendar --value earthx-reboot.timer | grep -oE '[0-9]{2}:[0-9]{2}:[0-9]{2}' | head -n1) UTC)" || bad "earthx-reboot.timer"
[ -f /run/lock/earthx.lock ] && ok "gemeinsame Sperre vorhanden" || bad "/run/lock/earthx.lock fehlt"
systemctl -q is-enabled apt-daily-upgrade.timer && ok "Update-Timer an" || bad "apt-daily-upgrade.timer"
[ "$(timedatectl show -p NTPSynchronized --value)" = yes ] && ok "Zeit synchron" || bad "Zeit nicht synchron"
ok "Swap $(swapon --noheadings --show=SIZE | paste -sd+)"
)
```

### 5.3 Sperre privater Netze aus einem Container, Docker

Je Ziel ein `wget` aus einem Container im Standardnetz und in einem eigenen Netz wie dem von Compose. „Abgewiesen“ zählt nur, wenn der Zähler der Sperre dabei steigt: Die Ziele gibt es ohnehin nicht, ein Fehlschlag von `wget` allein beweist nichts (Gegenprobe in der Sitzung, §7). Gegenproben: ein öffentlicher Host und ein Container im selben Netz sind erreichbar.

```bash
(
ok() { echo "ok      $*"; }; bad() { echo "FEHLER  $*"; }
img=busybox:1.37
systemctl -q is-active docker && ok "Docker $(sudo docker version --format '{{.Server.Version}}'), Compose $(sudo docker compose version --short)" || bad "Docker laeuft nicht"
[ "$(sudo docker info --format '{{.LiveRestoreEnabled}} {{.LoggingDriver}}')" = 'true local' ] && ok "live-restore, Log-Treiber local" || bad "daemon.json"
id -nG earthx | grep -qw docker && ok "earthx in docker" || bad "earthx nicht in docker"
[ "$(sudo stat -c '%a %U' /etc/earthx/secrets)" = '700 earthx' ] && ok "Secrets-Ordner 0700 earthx" || bad "Secrets-Ordner"
for c in betrieb harvest; do sudo -u earthx git -C /srv/earthx/$c rev-parse -q --verify HEAD >/dev/null && ok "Klon $c" || bad "Klon $c"; done
sudo docker pull -q "$img" >/dev/null
sudo docker network create earthx-probe >/dev/null
sudo docker run -d --rm --name probe-web --network earthx-probe "$img" sh -c 'echo ok > /tmp/i; httpd -f -p 8080 -h /tmp' >/dev/null
blocked() { sudo iptables -L EARTHX-BLOCKED -v -n -x | awk '/REJECT/ { print $1 }'; }
for net in bridge earthx-probe; do
  for t in 10.0.0.1 172.16.0.1 192.168.0.1 100.64.0.1 169.254.169.254; do
    before=$(blocked)
    sudo docker run --rm --network "$net" "$img" wget -q -T 5 -O /dev/null "http://$t/" >/dev/null 2>&1 && r=erreichbar || r=nicht
    [ "$(blocked)" -gt "$before" ] && ok "$net -> $t von der Sperre abgewiesen" || bad "$net -> $t $r erreichbar, aber nicht von der Sperre abgewiesen"
  done
done
sudo docker run --rm --network earthx-probe "$img" wget -q -T 10 -O /dev/null http://example.com/ && ok "oeffentlicher Host erreichbar" || bad "oeffentlicher Host nicht erreichbar"
sudo docker run --rm --network earthx-probe "$img" wget -q -T 5 -O /dev/null http://probe-web:8080/i && ok "Container zu Container" || bad "Container zu Container"
sudo docker rm -f probe-web >/dev/null; sudo docker network rm earthx-probe >/dev/null
)
```

### 5.4 Ein Port aus Versehen veröffentlicht

Vor §5.5 auf dem Server einen Wegwerf-Container mit veröffentlichtem Port 8080 starten:

```bash
sudo docker run -d --rm --name probe-pub -p 8080:8080 busybox:1.37 sh -c 'echo ok > /tmp/i; httpd -f -p 8080 -h /tmp'
```

Nach §5.5 wieder weg: `sudo docker rm -f probe-pub`. Erwartet in §5.5: 8080 `gefiltert`, obwohl Docker den Port veröffentlicht.

### 5.5 Von außen: `local-check` auf Ottos Rechner

Der Block löst nur die Adresse aus `~\.ssh\config` (`ssh -G earthx`, keine Verbindung), versucht je Port eine TCP-Verbindung (3 s) und prüft, dass SSH ohne Schlüssel nichts anbietet. Ausgabe nur Port und Ergebnis.

- `offen`: Verbindung steht. `abgewiesen`: der Server antwortet mit RST, die Firewall lässt durch, niemand lauscht. `gefiltert`: keine Antwort.
- Erwartet: 22 `offen`; 80 und 443 `abgewiesen` bis M6-04, danach `offen`; alle anderen `gefiltert`, auch 8080 aus §5.4.
- Die Anmeldung ohne Schlüssel (`PubkeyAuthentication=no`) muss mit `Permission denied (publickey)` enden: Der Server bietet nur Schlüssel an.

Was nicht ganz zu `docs/lokale-pruefung.md` passt: Der Block öffnet Verbindungen zu Ottos eigenem Server, aber keine SSH-Sitzung mit Schlüssel und keinen Tunnel; er braucht weder Docker noch die lokale Datenbank. Sonst hält er die Regeln ein (nur `$out`, keine Rückfrage, PowerShell 5.1, kein `"` in Argumenten an `ssh`, `-n`).

Aufruf im Repo:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 481 -Name m6-05-von-aussen
```

<!-- local-check:m6-05-von-aussen -->
```powershell
# M6-05 von aussen (Plan 5.5): Ports des Servers von Ottos Rechner und Anmeldung ohne Schluessel.
# Der Server heisst hier nur earthx (Eintrag in ~\.ssh\config); seine Adresse wird nicht ausgegeben.
$Alias = 'earthx'
$Ports = @(22, 80, 443, 2375, 2376, 3000, 3900, 5432, 6379, 8000, 8001, 8002, 8003, 8080, 8090, 9090, 45876)
$Expect = @{ 22 = 'offen'; 80 = 'abgewiesen|offen'; 443 = 'abgewiesen|offen' }
$cfg = & ssh -G $Alias
if ($LASTEXITCODE -ne 0) { throw 'ssh -G fehlgeschlagen' }
$addr = (($cfg | Where-Object { $_ -like 'hostname *' }) -replace '^hostname ', '')
if (-not $addr -or $addr -eq $Alias) { throw "Kein HostName fuer $Alias in ~\.ssh\config (Plan 2.1)" }

function Test-Port([string]$Address, [int]$Port) {
  $c = New-Object System.Net.Sockets.TcpClient
  try {
    $t = $c.BeginConnect($Address, $Port, $null, $null)
    if (-not $t.AsyncWaitHandle.WaitOne(3000)) { return 'gefiltert' }
    try { $c.EndConnect($t); return 'offen' }
    catch {
      $e = $_.Exception
      while ($e.InnerException) { $e = $e.InnerException }
      if ($e -is [System.Net.Sockets.SocketException] -and $e.SocketErrorCode -eq 'ConnectionRefused') { return 'abgewiesen' }
      return 'Fehler'
    }
  } finally { $c.Close() }
}

$rows = New-Object System.Collections.ArrayList
$bad = 0
foreach ($p in $Ports) {
  $r = Test-Port $addr $p
  $want = 'gefiltert'
  if ($Expect.ContainsKey($p)) { $want = $Expect[$p] }
  $ok = $r -match "^($want)$"
  if (-not $ok) { $bad++ }
  Write-Host ('{0,-6} {1,-11} {2}' -f $p, $r, $(if ($ok) { 'ok' } else { "FEHLER, erwartet $want" }))
  [void]$rows.Add([pscustomobject]@{ Port = $p; Ergebnis = $r; Erwartet = $want; Ok = $ok })
}
$rows | Export-Csv -Path (Join-Path $out 'ports.csv') -NoTypeInformation -Encoding UTF8

Write-Host 'SSH ohne Schluessel'
$sshArgs = @('-n', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', '-o', 'PubkeyAuthentication=no', '-o', 'PreferredAuthentications=password,keyboard-interactive', '-l', 'root', $Alias, 'true')
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$msg = (& ssh @sshArgs 2>&1 | ForEach-Object { "$_" }) -join ' '
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
if ($code -ne 0 -and $msg -match 'Permission denied \(publickey\)') {
  Write-Host 'ok     Server bietet nur Schluessel an'
} else {
  $bad++
  Write-Host "FEHLER Exit $code; Meldung von ssh in lauf.txt"
}
if ($bad) { throw "$bad Abweichung(en)" }
```
<!-- /local-check -->

Danach liegen `ports.csv` und `lauf.txt` in `..\earthx-ausgaben\481-m6-05-von-aussen\`. `lauf.txt` kann Meldungen von `ssh` mit der Adresse enthalten und bleibt bei Otto; zurück geht nur die Tabelle.

IPv6 prüft der Block nicht (Ottos Anschluss hat sie vielleicht nicht). Die Regeln sind für beide Familien gleich und in der Sitzung mit Paketen geprüft (§7).

### 5.6 O-M2: DNS und TLS zu EODC

`adr/0042` §4.3: Q1 zu EODC war 205 ms bei Q0 10 ms. Der Block trennt die Zeiten mit `curl -w` und vergleicht den Resolver des Hosters (zwei Einträge aus `installimage` [P\*, `config.sh`]) mit drei öffentlichen, je kalt (nach Leeren des Caches bzw. erste Anfrage) und warm.

```bash
(
h=stac.core.eopf.eodc.eu
ms() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%4.0f", (b - a) * 1000 }'; }
echo "== curl (Resolver des Systems), 1. Lauf nach Leeren des Caches"
sudo resolvectl flush-caches
for i in 1 2 3 4 5; do
  read -r dns tcp tls first < <(curl -s -o /dev/null --max-time 20 -w '%{time_namelookup} %{time_connect} %{time_appconnect} %{time_starttransfer}\n' "https://$h/")
  echo "Lauf $i: DNS $(ms 0 "$dns") ms  TCP $(ms "$dns" "$tcp") ms  TLS $(ms "$tcp" "$tls") ms  erstes Byte $(ms "$tls" "$first") ms"
done
echo "== dig je Resolver: 1. und 2. Anfrage, TTL"
i=0
for r in $(resolvectl dns | grep -oE '[0-9a-f.:]{7,}' | sort -u) dns.quad9.net one.one.one.one dns.google; do
  case $r in *.*.*.* | *:*) i=$((i + 1)); label="hoster-$i" ;; *) label=$r ;; esac
  q1=$(dig +tries=1 +time=3 @"$r" "$h" A | awk '/Query time/ { print $4 }')
  q2=$(dig +tries=1 +time=3 @"$r" "$h" A | awk '/Query time/ { print $4 }')
  ttl=$(dig +tries=1 +time=3 +noall +answer @"$r" "$h" A | awk 'NR == 1 { print $2 }')
  echo "$label: ${q1:-?} ms / ${q2:-?} ms, TTL ${ttl:-?} s"
done
)
```

**Auswertung [A]:** DNS im 1. Lauf über 50 ms und ein anderer Resolver deutlich schneller → Frage an Otto, den Resolver über `/etc/systemd/resolved.conf.d/` zu wechseln (Nachtrag in diesem PR; Container nutzen dieselben Resolver des Hosts). TLS über 50 ms bei TCP um 10 ms → kein DNS-Thema, Vermerk für M6-13. Kurze TTL heißt: Der Cache hilft nur kurz, der kalte Wert zählt öfter.

### 5.7 Rückmeldung

An die Sitzung, die M6-13 begleitet: die `ok`/`FEHLER`-Zeilen aus §5.1–§5.3, die Tabelle aus §5.5, die Zahlen aus §5.6. Vorher prüfen: keine IP, kein Hostname, kein Schlüssel. Die Ergebnisse kommen in den Abnahmebericht von M6-13; ein `FEHLER` geht als Aufgabe an `deploy/`.

## 6. Was an andere Aufgaben geht

### 6.1 O-M1: P1/P2 mit einem EU-Datensatz

**Wann:** nach dem ersten grünen Deploy aus M6-07, bevor M6-10 den ersten Harvest-Lauf auf dem Server startet (ruhiger Server); **spätestens in M6-13**. Vorher läuft der Stack nicht: Images (M6-07), Secrets und Bucket (M6-06) fehlen.

**Wie [A]:** `measure-tiles` mit `cop-dem-glo-30` (Bucket in AWS `eu-central-1`) über dasselbe Rechteck wie M6-01, Zoomstufen 8–12, kalt und warm, dazu Q0 zum Host des Buckets mit `curl -w` wie in `messung.sh`. Die abgeleiteten +0,1 s prüft: Zahl der Anfragen je kalter Kachel × (Q0 von FSN1 − 1 ms). Der genaue Befehl kommt in den Plan von M6-07, weil er Images und `.env` des Servers braucht.

### 6.2 `SHOW data_checksums`

`adr/0042` §5.2 und M6-03 nannten M6-05 für die Prüfung. Postgres startet aber erst mit M6-07. **Prüfschritt in M6-07** nach dem ersten Start, vor dem ersten Harvest-Lauf: `SHOW data_checksums` = `on`; sonst Volume leeren und neu anlegen (`adr/0042` §5.2). Nachtrag in `adr/0042` §5.2 und im M6-Plan §5 (M6-07).

### 6.3 DNS-Einträge für M6-04 und M6-11 (Hinweis, Otto)

Ohne Namen (`adr/0042` §7.2):

| Eintrag | Für | Wann |
|---|---|---|
| `A` und `AAAA` der Domain auf die IPv4 und IPv6 des Servers | Proxy, TLS (M6-04) | vor M6-04; TTL anfangs kurz (z. B. 300 s) |
| `CAA` mit `issue "letsencrypt.org"` | nur diese CA darf Zertifikate ausstellen (M6-04, falls Caddy mit Let's Encrypt) | mit A/AAAA |
| Reverse-DNS (PTR) für IPv4 und IPv6 in Robot auf den Namen, passend zum `A`/`AAAA` | erkennbare Ausgangsadresse (M6-11, `adr/0042` §7.3) | vor dem ersten Harvest vom Server |
| DNSSEC beim Registrar | F7 | mit der Domain |
| ggf. `MX` für die Funktionsadresse | Kontakt der Infoseite (M6-11) | M6-11 entscheidet |

Weitere Namen (z. B. `www`) nur, wenn M6-04 sie braucht: ein Ursprung ohne Subdomains (`adr/0042` §7.2).

## 7. In der Sitzung geprüft [M]

- `bash -n` und shellcheck 0.10.0 für `setup.sh`, `docker-user.sh`, `hw-event.sh`: keine Funde. `nft -c` für `host.nft`.
- **`setup.sh` zweimal** in einem Container mit Ubuntu 24.04 (Paketquellen über den Proxy der Sitzung), mit Attrappen nur für `systemctl`, `timedatectl`, `sysctl`, `nft`, `swapon`, `mkswap`, `fallocate`, `docker`, `ufw`. Echt liefen: Pakete aus Ubuntu und `download.docker.com` samt Prüfung des Schlüssels, Benutzer, `sshd -t` und `sshd -T`, Klone. Lauf 1 durch alle zwölf Schritte; **Lauf 2 schrieb keine Datei**. Danach: `permitrootlogin no`, `passwordauthentication no`, `allowgroups earthx-ssh`, `permitopen 127.0.0.1:*`, root gesperrt, Secrets-Ordner `700 earthx`, `earthx` in `docker`, Admin nicht.
- **`host.nft` mit Paketen** in einem Netz-Namespace (Container mit `NET_ADMIN`, ohne Netz nach außen), zweimal geladen: von außen 22, 80, 443 offen, 5432 und 8000 verworfen; 40 neue SSH-Verbindungen in Folge: 22 angenommen, der Rest verworfen.
- **`docker-user.sh` mit Paketen:** Namespace als Host mit Dockers Sprung, ein „Container“ hinter `br-test`, eine „Welt“ mit privater und öffentlicher Adresse. Container → privat: abgelehnt (`No route to host`, Zähler 1); → öffentlich: offen. Welt → Container Port 80: offen; 8080 und 5432: verworfen. Ohne Dockers Sprung bricht das Skript ab.
- **Block §5.3 gegen den Docker-Daemon der Sitzung** (Docker 29.9.3, Backend iptables, `docker-user.sh` dort angewandt; ohne die Zeilen, die systemd, den Benutzer `earthx` oder Internet im Container brauchen): alle zehn Ziele „von der Sperre abgewiesen“, Container zu Container erreichbar. **Gegenprobe** mit leerer `DOCKER-USER`: jedes Ziel `FEHLER`. Die erste Fassung des Blocks hatte hier „gesperrt“ gemeldet, weil `wget` auch ohne Sperre scheitert; seitdem zählt nur der Zähler der Sperre.
- **Neustart mit Sperre** (`reboot-if-needed.sh` mit Attrappe für `systemctl reboot`): ohne `/run/reboot-required` kein Neustart; mit: Neustart; mit einem geteilt gehaltenen Halter (auch nur lesend geöffnet) „postponed“. `systemd-analyze calendar '*-*-* 04:00:00 UTC'` nimmt die Zeitangabe des Timers an.
- `backend/tests/test_deploy_setup.py`: 59 Tests. Gegenprobe: ein zusätzlicher offener Port in `host.nft`, `10.0.0.0/8` aus der Sperre entfernt, `PermitRootLogin prohibit-password`, Port 8000 eingehend zu Containern: je genau ein Test rot.
- Der `local-check`-Block besteht die Vorprüfung aus `test_local_check_script.py`. In PowerShell 5.1 ist er nicht gelaufen (kein PowerShell in der Sitzung).

**Nicht geprüft:** `installimage`, das echte `systemd`, `mdadm`/`smartd` mit Platten, Docker-Daemon mit `live-restore`, Ubuntu 26.04. Das tun §2 und §5 auf dem Server.

## 8. Für die Go-Live-Anleitung (M6-13)

**Vermerk M6-13a (03.12.2026):** zusammengeführt in `docs/go-live.md`; dort gelten Reihenfolge und Nummern (Zuordnung in deren Spalte „Quelle“, Abweichungen in deren §6).

Alles aus M6-05, was den echten Server braucht, in der Reihenfolge der Ausführung. Die Befehle stehen in den genannten Abschnitten; Dauer je Schritt geschätzt [A], ohne Wartezeit auf Hetzner. Aktive Arbeit zusammen rund **2 Stunden**.

| # | Schritt | Wo | Dauer |
|---|---|---|---|
| 1 | Schlüssel `earthx-admin` erzeugen, in Robot hinterlegen | §2.1 | 10 min |
| 2 | **Robot-Firewall (J2 = 1):** Vorlage mit den acht Regeln aus §3.5 anlegen (IPv4, eingehend, IPv6-Filter aus) | §3.5 | 15 min |
| 3 | Preis und Modell prüfen (AX42-1, FSN1; `adr/0042` §4.2, O-K4) | Konfigurator | 10 min |
| 4 | **Ubuntu 24.04 gegen 26.04 neu prüfen (J4):** unterstützt Docker 26.04, bietet `installimage` sie an, gibt es 26.04.1 oder später; Ergebnis als Log-Zeile. Bei 26.04: Zeile `IMAGE` in §2.3 anpassen und vor dem Go-Live einmal `setup.sh` in einem 26.04-Container laufen lassen (wie §7) | Docker-Doku, Robot | 15 min (+ 30 min bei 26.04) |
| 5 | Bestellen, Rettungssystem mit `earthx-admin` | §2.2 | 10 min; Lieferung Minuten bis 1 Werktag [S] |
| 6 | Firewall-Vorlage dem Server zuweisen, bevor sich jemand anmeldet | §3.5 | 5 min |
| 7 | IPv4 in `~\.ssh\config` eintragen, `ssh earthx-root` | §2.1, §2.2 | 5 min |
| 8 | `installimage` mit `/autosetup`, Neustart | §2.3 | 15–20 min |
| 9 | Admin anlegen, `setup.sh` | §2.4 | 15 min |
| 10 | zweites Fenster: `ssh earthx`, `sudo -v`; root-Sitzung schließen, `/root/earthX-setup` löschen | §2.4 | 5 min |
| 11 | Prüfungen RAID und Platten | §5.1 | 5 min |
| 12 | Prüfungen Firewall, SSH, Updates, Zeit (innen) | §5.2 | 5 min |
| 13 | Sperre privater Netze aus Containern, Docker | §5.3 | 5 min |
| 14 | Wegwerf-Container mit Port 8080 starten | §5.4 | 2 min |
| 15 | `local-check` `m6-05-von-aussen` auf Ottos Rechner; danach den Container aus Schritt 14 entfernen | §5.5 | 10 min |
| 16 | O-M2: DNS und TLS zu EODC | §5.6 | 5 min |
| 17 | Rückmeldung der Zeilen; ggf. Resolver nach §5.6 wechseln | §5.7 | 10 min |

**Danach, aus anderen Aufgaben:** DNS-Einträge (§6.3, M6-04/M6-11), Secrets (M6-06), erster Deploy mit `SHOW data_checksums` und O-M1 (§6.1, §6.2, M6-07), Sicherung und Harvest mit der Sperre `/run/lock/earthx.lock` (§3.6, M6-08, M6-10).

**Wenn es hakt:** `installimage` → `/root/debug.txt`; `setup.sh` bricht mit `setup: …` ab und läuft nach der Korrektur einfach erneut; ausgesperrt → `docs/betrieb.md` §7.1.

## 9. Quellen

**Im Repo (P):** `adr/0042`; M6-Plan; `docs/plans/m6/m6-03-produktions-compose.md`; `docs/plans/m6/m6-01-messung-rechenort.md` (§4, §5, §9b.6); `docs/lokale-pruefung.md`; `compose.prod.yaml`; `docker-compose.yml` (`measure-tiles`); `backend/catalog/datasets/cop-dem-glo-30.yaml`.

**P\* (Rohdateien von GitHub, gelesen am 30.11.2026):**
- Hetzner `installimage`: https://github.com/hetzneronline/installimage/blob/master/functions.sh (`SWRAID`, ESP als RAID 1 mit Metadaten 1.0, Übernahme der Schlüssel aus dem Rettungssystem), …/config.sh (`IMAGESPATH`, Resolver, NTP-Server), …/installimage (`/autosetup`)
- Docker-Doku: https://github.com/docker/docs/blob/main/content/manuals/engine/install/ubuntu.md (Repo, Pakete, unterstützte Fassungen bis 26.04, „Firewall limitations“), …/engine/network/packet-filtering-firewalls.md, …/engine/network/firewall-iptables.md (`DOCKER-USER`, `--ctorigdstport`), …/engine/network/firewall-nftables.md (kein `DOCKER-USER`, experimentell ab 29.0)
- Schlüssel des Docker-Repos: https://download.docker.com/linux/ubuntu/gpg, Fingerabdruck in der Sitzung mit `gpg --show-keys` gelesen [M]

**S (Suchtreffer, 30.11.2026; Seiten aus der Sitzung nicht abrufbar):**
- Robot-Firewall: https://docs.hetzner.com/robot/dedicated-server/firewall/, https://docs.hetzner.com/de/robot/dedicated-server/firewall/, https://docs.ansible.com/projects/ansible/latest/collections/community/hrobot/firewall_module.html
- installimage, RAID, Plattentausch: https://docs.hetzner.com/robot/dedicated-server/operating-systems/installimage/, https://docs.hetzner.com/robot/dedicated-server/raid/software-raid/, https://docs.hetzner.com/robot/dedicated-server/raid/exchanging-hard-disks-in-a-software-raid
- Rettungssystem: https://docs.hetzner.com/robot/dedicated-server/troubleshooting/hetzner-rescue-system/
