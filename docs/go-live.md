# Go-Live-Anleitung (M6-13a)

Alle Schritte vom ersten Konto bis zum Aufheben der Zugangssperre in einer Reihenfolge, die ihre Abhängigkeiten einhält. Die Befehle stehen im Betriebshandbuch `docs/betrieb.md` und in den Plänen M6-03 bis M6-12; hier stehen Reihenfolge, Fristen, erwartetes Ergebnis, Rückweg und Dauer.

- **Stand:** 03.12.2026, M6-13a (Entscheid Otto 03.12.2026: M6-13 geteilt, M6-13a ist diese Anleitung, M6-13b die Abnahme Teil 1 mit Belegen am Server). Antworten Otto G1–G10 vom 03.12.2026 (`docs/ENTSCHEIDUNGSLOG.md`). Nachtrag 05.12.2026 (M6-17a): Keycloak in P3.7a, P4.19, P5.2 und Phase P8. Nachtrag 17.12.2026 (M6-18, F9 = 1): Oberfläche der Konten in P8.13a.
- **Stufe C:** nur Dokumente. Nichts ist bestellt, kein Konto angelegt.
- **Grundlage:** `docs/betrieb.md` §9–§14; Pläne `docs/plans/m6/m6-03-produktions-compose.md` bis `docs/plans/m6/m6-12-oeffentlicher-betrieb.md`; `docs/adr/0042-betrieb-auf-einem-server.md`; M6-Plan `docs/plans/m6/m6-server-und-konten.md` §9.1, §11; Entscheidungslog.
- **Rangfolge:** `ENTSCHEIDUNGEN_2026-09-18.md` > `KLAERUNGEN.md` > Plandokumente und Handbuch > diese Anleitung. Weicht ein Plan von dieser Anleitung ab, nennt §6 die Stelle.
- **Nie hier und nie in einer Rückmeldung:** Adressen, Hostnamen, die Domain, Konto-, Bucket- oder Application-IDs, Namen, Schlüssel, Passwörter. Platzhalter: `<domain>` ist der Wert von `EARTHX_DOMAIN`, `<servername>` der von `EARTHX_SERVER_NAME`; beide stehen nur in `/etc/earthx/secrets/compose.env` und bei Otto.

## 0. Lesart

- **Nummern:** Jede Phase zählt für sich (P0.1, P0.2, …). Die Spalte **Quelle** nennt die bisherige Nummer: „§10 S4“ ist `docs/betrieb.md` §10, Schritt 4; „§10.2 N6“, „§10.4 Ü7“ und „§10.5 H8“ sind die Schritte dort; „M6-04 S8“ ist `m6-04-proxy-tls.md` §6.2, Schritt 8; „M6-05 S9“ ist `m6-05-server-einrichten.md` §8, Schritt 9; „M6-12 G8“ ist `m6-12-oeffentlicher-betrieb.md` §7, Schritt G8.
- **Befehle (G2 = 1):** Mehrzeilige Blöcke stehen nur an der genannten Stelle (dort prüfen die Tests sie); hier stehen Einzeiler und Klickwege.
- **Wer:** jeder Schritt Otto. **Wo:** *PC* (Ottos Rechner, PowerShell), *SSH-Admin* (`ssh earthx`, Befehle mit `sudo`), *SSH-earthx* (Shell des Dienstbenutzers mit `dc` aus dem Kopf von `docs/betrieb.md`), *Secrets-Shell* (`docs/betrieb.md` §9: als `earthx`, `umask 077`, ohne History, in `/etc/earthx/secrets`), *Robot*, *Console* (Hetzner Console), *Scaleway*, *GitHub*, *Registrar*, *healthchecks.io*, *Better Stack*, *Telefon*.
- **Dauer:** aktive Arbeit, geschätzt [A] aus den Quellen; Wartezeiten stehen dabei.
- **Rückmeldung (G8 = 1):** Otto legt die Ausgaben je Schritt als Textdatei in `..\earthx-ausgaben\go-live\` ab (Name `<schritt>.txt`) und gibt sie gesammelt an die Sitzung von M6-13b. Nur Textausgaben (`ok`/`FEHLER`-Zeilen, Exit-Codes, Zeiten); Screenshots bleiben bei Otto und werden im Bericht nur beschrieben.
- **Abbruch:** Eine Zeile `FEHLER` oder `FAIL` oder ein anderes Ergebnis als erwartet hält die Phase an. Erst beheben (Rückweg der Zeile), sonst kein Go-Live dieses Teils; Rückmeldung ohne Werte.

## 1. Vorbedingungen und Fristen

| # | Vorbedingung | Stand | Frist | Wenn nicht erfüllt |
|---|---|---|---|---|
| V1 | **F14 Erstbefüllung:** neu ernten oder Dump der lokalen Datenbank (`m6-10-harvest-server.md` §8; Empfehlung dort: neu ernten, Dump nur als Rückfall) | offen (`adr/0042` §8.3, R11) | vor der Bestellung (P1.1) | keine Bestellung |
| V2 | **O4, Antwort des Hosters:** Ist ein höflicher Harvest über Tausende Hosts (HTTP, eigener User-Agent, `robots.txt`, Abstand je Host) mit den Regeln von Hetzner vereinbar? | offen (M6-Plan §11) | **vor der Bestellung** (G5 = 1; bisher „vor dem ersten Deploy“, `docs/betrieb.md` §10.2 N4) | bei „nein“ oder ohne Antwort: keine Bestellung, F1 (Hoster) neu entscheiden |
| V3 | **Werte:** Domain (gewählt, `adr/0042` §7.2 Nachtrag M6-04); Anzeigename `EARTHX_PUBLIC_NAME` und Crawler-Token `EARTHX_CRAWLER_AGENT` (fest seit 02.12.2026, `m6-11-ausgehende-ip.md` §7f; das Token danach nie ohne Übergang ändern, `docs/betrieb.md` §11; frühere Tokens in `EARTHX_CRAWLER_AGENT_FORMER`, bis zum ersten Wechsel leer, M6-32); Kontakt `EARTHX_CONTACT` (Funktionsadresse, §10.2 N2); Name des Servers `EARTHX_SERVER_NAME` (§10.2 N3) | Domain, Name, Token fest; Kontakt und Servername offen | Kontakt und Servername vor P0.11; alle Werte vor P3.1 | kein `compose.env`, kein Deploy |
| V4 | **Preis, Modell, Ubuntu:** AX42-1 in FSN1 im Konfigurator (O-K4); Ubuntu 24.04 gegen 26.04 neu prüfen (J4, M6-05 S4) | Preis P vom 30.11.2026; J4 offen | vor der Bestellung | Log-Zeile mit dem Ergebnis; bei 26.04 Zeile `IMAGE` in M6-05 §2.3 anpassen und `setup.sh` vorher in einem 26.04-Container prüfen |
| V5 | **O3, Lebenszyklus mit Präfix** am echten Bucket (M6-03 §4.3, Schritte 1–4) | erwartet erfüllt, nicht geprüft | vor der Bestellung (G4 = 1) | F17 neu entscheiden (`S3_LIFECYCLE_CHECK=off` oder anderer S3), keine Bestellung |
| V6 | **Freigabe der Anzeige auf dem Server:** Wer gibt Anzeige-Blöcke frei, die ein Harvest-Lauf des Servers prüft? Empfehlung: **nach Regeln wie lokal** (`adr/0039` Nachtrag 28.11.2026: `display_rules.yaml`, Freigabedatei mit `decided_by: rules` im Lauf-PR, den die App nach grünen Pflicht-Checks mergt) | **offen** (G6 = 1) | **vor H8** (P6.6) | S8 bleibt leer, kein Harvest-Lauf vom Server |
| V7 | **Takt je Adresse in `gateway`** (A13 F13, Log 03.12.2026): Nach dem ersten Lauf mit A13 entscheidet Otto, ob `gateway` je aufgelöster Adresse taktet (eigene Aufgabe) | gebaut (PR 1 und PR 2 QS-1b); offen bis zur Zählung nach dem nächsten Harvest | **vor H8** (P6.6) | wie V6 |
| V8 | **M6-10 PR 2 in `main`** (Check „Harvest data paths“ und sein Skript) | erfüllt (#506 gemergt) | vor P6.3 | — |
| V9 | **Anwalt gibt Pflichtenliste und Texte frei** (M6-12 §5 R1–R14; §7 G1–G4: Vertreter in der EU, AV-Verträge, Esri) | offen | vor P7 | Sperre bleibt; M6-13b nimmt mit aktiver Sperre ab (G7 = 1) |
| V10 | **M6-12 Teil B gebaut:** Seiten `/legal`, `/privacy`, `/terms`, `/source`, Grenzen je IP, Links im App-Rahmen (M6-12 §6.1, §6.5) | nicht gebaut | vor P7 | wie V9 |
| V11 | **Wiedervorlage ECC** (`adr/0042` §5.5, Nachtrag Otto 03.12.2026): Hardware-Entscheidung AX42-1 ohne ECC, AX42-2 (ECC) oder EX63-4 (ECC); Modelle und Preise im Konfigurator neu prüfen (O-K4) | offen | **vor der Bestellung** | keine Bestellung; bei ECC in P1.1 das gewählte Modell, Tabelle in `adr/0042` §11 neu rechnen |
| V12 | **Anwalt bestätigt die Weitergabe von Ergebnissen aus Daten mit Key** (M5-47 H5, Otto 20.12.2026; R28 in M6-12 §5): `results_shareable: true` für CDSE in `backend/catalog/providers.yaml` gilt bis zur Rechtsklärung; **Nachtrag Otto 23.12.2026 (M5-48 J7):** ab M5-48 PR 1 gilt bis zur Antwort `false` (nur der Eigentümer), danach neu entscheiden | offen | vor P7 | `results_shareable: false` für den Anbieter, Release; dann verlangt jeder weitergegebene Ergebnis-Link einen Key |

## 2. Phasen

| Phase | Inhalt | Wann | aktive Arbeit |
|---|---|---|---|
| P0 | ohne Server: V1, V2, V4, V5, V11, Konten, Buckets, Proben, Pakete, Namen | ~2 Wochen vor der Bestellung (G4 = 1) | ~4 h, dazu Wartezeiten |
| P1 | Bestellung, Installation, Härtung, Prüfungen, O-M2 | Bestelltag | ~2 h, dazu Lieferung |
| P2 | Adressen, DNS, Reverse-DNS | nach der Lieferung | ~30 min, dazu TTL |
| P3 | Secrets, Einstellungen, Notfallpaket 1 | vor dem ersten Deploy | ~2 h |
| P4 | Deploy-Zugang, erster Deploy, TLS, IPv6, O-M1, Abnahme Punkt 3, Infoseite | nach P3 | ~3,5 h |
| P5 | erste Sicherung, Restore-Test, Überwachung, signierte Links | nach P4 | ~2,5 h |
| P6 | Harvest mit GitHub-App, erster Lauf H8 | nach P5, V6 und V7 | ~2 h, dazu Lauf und Erstbefüllung |
| P7 | Aufheben der Zugangssperre | nach V9, V10; zuletzt | nach M6-12 §7 |
| P8 | Konten: dauerhafter Admin von Keycloak, Versanddienst, Relay (M6-17a) | nach P5; vor `EARTHX_ACCESS=accounts` (M6-17b) | ~2 h, dazu DNS-Wartezeit |
| P9 | Vor Stufe 3: WAL-Archiv mit pgBackRest (M6-23); Grenze je IP für Keys (M5-45) | nach P8 und M6-23 PR 2; vor `EARTHX_SIGNUP=open` | ~2 h |

Zwischen P1 und P5.1 endet `earthx-backup.service` jede Nacht mit Exit 1 (`setup.sh` schaltet den Timer ein, Secrets bzw. `postgres` fehlen); `systemctl --failed` zeigt das, erwartet. Der Wächter prüft keine Units und meldet nichts, solange seine URLs leer sind. `earthx-harvest.timer` wird übersprungen, solange S8 leer ist (`docs/betrieb.md` §10.5). `earthx-harvest-prune.timer` (Frist der Ausgaben, M6-22) läuft ab `setup.sh` ohne Secret und löscht erst nach 90 Tagen etwas; ein erfolgreicher Lauf (P6.6) hinterlässt `fertig` in seinem Ordner (`docs/betrieb.md` §14). Die Frist des Postfachs der Funktionsadresse (Entwurf, prüft der Anwalt) steht in `docs/betrieb.md` §11; sie ist kein Schritt dieser Anleitung.

### P0 — ohne Server

| # | Schritt (Befehl, Klickweg) | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P0.1 | V1 beantworten | — | Antwort im Log | — | — | §10.5 H2 |
| P0.2 | V2: Anfrage an den Hetzner-Support bzw. Vertrieb, ohne Domain und Namen | Hetzner | schriftliche Antwort, Datum notiert | „nein“: V2 | 15 min + Wartezeit | §10.2 N4 |
| P0.3 | V4 und V11: Konfigurator (AX42-1, AX42-2, EX63-4), Docker-Doku (Ubuntu 26.04 unterstützt?), Images in `installimage` | Robot, Web | Log-Zeilen: Modell mit oder ohne ECC; „24.04 bleibt“ oder „26.04“ | — | 35 min (+30 min bei 26.04) | M6-05 S3, S4; `adr/0042` §5.5 |
| P0.4 | Hetzner-Konto (Robot, Console) mit 2FA; Wiederherstellungscodes (S14) in Passwortmanager und auf Papier | Robot, Console | 2FA an, Codes an zwei Orten | — | 15 min | §10 S11, §9.1 S13, S14 |
| P0.5 | Schlüssel `earthx-admin` mit Passphrase erzeugen, in Robot hinterlegen (*Key management*) | PC, Robot | Schlüssel in Robot | neuer Schlüssel | 10 min | M6-05 S1, §2.1 |
| P0.6 | Robot-Firewall: Vorlage mit den acht Regeln (IPv4 eingehend, IPv6-Filter aus) | Robot | Vorlage gespeichert, noch keinem Server zugewiesen | Vorlage ändern | 15 min | M6-05 S2, §3.5 |
| P0.7 | Bucket in FSN1, Schlüssel des Besitzers (S11) in den Passwortmanager | Console | Bucket da | Bucket löschen (leer) | 10 min | §10 S1 |
| P0.8 | Drei Dienstschlüssel `api`, `tiler`, `jobs`; Bucket-Policy mit den Rechten aus `docs/betrieb.md` §9.1. Die Werte bis P3.3 in einem eigenen Eintrag des Passwortmanagers (die Console zeigt das Secret nur einmal), danach dort löschen | Console | Policy gespeichert | Schlüssel löschen, neu anlegen | 20 min | §10 S2 |
| P0.9 | **O3:** M6-03 §4.3 Schritte 1–4 (Regeln setzen und mit `s3-jobs` lesen, Rechte, Pfad-Stil); Schritt 5 (Testobjekt, offener Multipart-Upload) anstoßen | PC | Schritte 1–4 wie dort; Schritt 5 läuft | V5 | 15 min | §10 S3, M6-03 §4.3 |
| P0.10 | **Sicherung bei Scaleway:** `docs/betrieb.md` §10.3 Schritte 1–6 und 9 (Konto mit 2FA und Codes, Projekt, Bucket mit Object Lock, Schlüssel für einen Tag, Lock, Lebenszyklus, Policy, Application, Proben). Schritt 4, 5 und 9 am selben Tag (der Schlüssel läuft nach einem Tag ab). Dabei **O-S4** nachsehen: Mindestdauer der Speicherung auf der Preisseite, Ergebnis als Zeile | Scaleway, PC | `COMPLIANCE` und `30`; `probe: all as wanted`; O-S1 und O-S3 in der Ausgabe der Proben | Bucket mit Lock lässt sich 30 Tage nicht leeren; ein falscher Bucket kostet Cent-Beträge bis zum Ablauf | 60 min | §10.3 S1–S6, S9 |
| P0.11 | **Namen:** Funktionsadresse mit Weiterleitung beim Registrar (kostenpflichtig: erst Rückfrage), Probe-Mail von einem fremden Konto; Name des Servers festlegen | Registrar | Probe-Mail kommt an | Weiterleitung löschen | 25 min | §10.2 N2, N3 |
| P0.12 | **Pakete in GHCR:** *Your profile* → *Packages*: fünf Pakete `earthx-postgres`, `-app`, `-worker`, `-search`, `-frontend`; jedes *Private* auf *Public* (*Package settings* → *Danger Zone* → *Change visibility*). Gegenprobe ohne Anmeldung: `docker logout ghcr.io`, dann `docker pull <referenz mit @sha256:…>` je Paket | GitHub, PC | alle *Public*; jeder Pull geht | **nicht zurücknehmbar** (M1 = 1) | 20 min | §10.1 S14 |
| P0.13 | **Überwachung, Konten:** Bedingungen lesen, healthchecks.io mit 2FA und Mail-Erinnerung, ntfy-App mit Thema (S9d), Integrationen, Checks `watch-critical`, `watch-warning`, `backup`, `restore-test` | healthchecks.io, Telefon | Checks im Zustand „new“ (melden noch nicht) | Check löschen | 55 min | §10.4 Ü1–Ü5 |
| P0.14 | Better Stack: Konto mit 2FA (Monitor erst P4.14) | Better Stack | Konto da | — | 5 min | §10.4 Ü7 |
| P0.15 | **O3 Schritt 5 auswerten:** offener Upload nach 1–2 Tagen weg, Objekt nach 8–9 Tagen weg | PC | beides weg | V5 | 10 min | M6-03 §4.3 |

### P1 — Bestellung und Einrichtung

Erst wenn V1, V2, V4, V5 und V11 erfüllt sind.

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P1.1 | **Bestellen:** Modell nach V11 (heute AX42-1), FSN1, Rettungssystem mit `earthx-admin` | Robot | Lieferung (Minuten bis 1 Werktag [S]) | Kündigung 30 Tage zum Monatsende; die Einrichtung (49 €) ist weg | 10 min | M6-05 S5, §2.2 |
| P1.2 | Firewall-Vorlage aus P0.6 zuweisen, **vor** der ersten Anmeldung | Robot | Regeln aktiv | Zuweisung lösen | 5 min | M6-05 S6 |
| P1.3 | IPv4 in `~\.ssh\config` (Einträge `earthx`, `earthx-root`), `ssh earthx-root` | PC | Rettungssystem | — | 5 min | M6-05 S7, §2.1 |
| P1.4 | `installimage` mit `/autosetup`, Neustart | SSH-root | Ubuntu auf RAID 1 | Rettungssystem erneut, `/root/debug.txt` | 20 min | M6-05 S8, §2.3 |
| P1.5 | `ssh-keygen -R <IPv4>`; Admin anlegen, `setup.sh --admin <admin>` | SSH-root | je Schritt eine Zeile, kein `setup: …` | Fehler beheben, `setup.sh` erneut (idempotent) | 15 min | M6-05 S9, §2.4 |
| P1.6 | Zweites Fenster `ssh earthx`, `sudo -v`; dann root-Sitzung schließen, `sudo rm -rf /root/earthX-setup` | PC | Admin mit `sudo` | root-Sitzung offen lassen; sonst `docs/betrieb.md` §7.1 | 5 min | M6-05 S10 |
| P1.7 | Prüfungen RAID und Platten, Firewall, SSH, Updates, Zeit, Sperre privater Netze | SSH-Admin | nur `ok` | Zeile `FEHLER` als Aufgabe an `deploy/` | 15 min | M6-05 S11–S13, §5.1–§5.3 |
| P1.8 | Wegwerf-Container mit Port 8080, dann `local-check` `m6-05-von-aussen` (`scripts/local-check.ps1 -Pr 481 -Name m6-05-von-aussen`), danach `sudo docker rm -f probe-pub` | SSH-Admin, PC | 22 `offen`; 80, 443 `abgewiesen`; alle anderen `gefiltert`, auch 8080; ohne Schlüssel `Permission denied (publickey)` | Firewall prüfen (`docs/betrieb.md` §7.2) | 12 min | M6-05 S14, S15, §5.4, §5.5; M6-04 S1 |
| P1.9 | **O-M2:** DNS und TLS zu EODC | SSH-Admin | Zahlen; DNS im 1. Lauf unter 50 ms | DNS darüber und ein anderer Resolver deutlich schneller: Rückfrage (Resolver in `/etc/systemd/resolved.conf.d/`) | 15 min | M6-05 S16, S17, §5.6 |

### P2 — Adressen und DNS

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P2.1 | Ausgehende Adressen lesen, nur am eigenen Bildschirm: `ip -4 route get 192.0.2.1` und `ip -6 route get 2001:db8::1` (Wert nach `src`) | SSH-Admin | eine IPv4, eine IPv6 | — | 2 min | §10.2 (Adressen für N3, N5) |
| P2.2 | Beim Registrar, TTL 300 s: `A` und `AAAA` der Domain; `CAA 0 issue "letsencrypt.org"` und `CAA 0 issuewild ";"`; kein `www`; `A` und `AAAA` des Servernamens; DNSSEC an | Registrar | Einträge gespeichert | Einträge ändern oder löschen | 15 min | M6-04 S2, §6.1; §10.2 N3; M6-05 §6.3 |
| P2.3 | Reverse-DNS: PTR der IPv4 und IPv6 auf den Servernamen (*Server* → *IPs*) | Robot | gespeichert | PTR zurücksetzen | 10 min | §10.2 N5 |
| P2.4 | Nach der TTL: `read -rp 'Domain: ' d; for r in 1.1.1.1 9.9.9.9; do dig +short A "$d" @$r; dig +short AAAA "$d" @$r; dig +short CAA "$d" @$r; done; dig +dnssec "$d" @1.1.1.1 \| grep -c ' ad;'; unset d` | SSH-Admin | je Resolver die Adressen aus P2.1 und beide CAA; zuletzt `1` (DNSSEC gültig). Ausgabe nicht in die Rückmeldung, nur „ok“ | Einträge prüfen, TTL abwarten | 10 min | M6-04 S3 |

### P3 — Secrets und Einstellungen

Alles in der Secrets-Shell, wo nicht anders genannt. Befehle: `docs/betrieb.md` §9.2, §10, §10.3, §10.4.

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P3.1 | `compose.env` aus `.env.prod.example`: Werte aus V3, `EARTHX_DOMAIN`, **`EARTHX_ACME_CA` auf Staging** (`https://acme-staging-v02.api.letsencrypt.org/directory`), `S3_BUCKET`, `EARTHX_BACKUP_BUCKET`, `EARTHX_BACKUP_REGION=fr-par`, `EARTHX_SECRETS_DIR=/etc/earthx/secrets`; leer bleiben `POSTGRES_PASSWORD`, `EARTHX_HARVEST_APP_CLIENT_ID` und die Images (die setzt `release.sh`) | Secrets-Shell | Datei 0640 | Datei korrigieren | 15 min | §10 S4; M6-04 S5; §10.3 S7 (die zwei Zeilen der Sicherung hier statt mit `printf`) |
| P3.2 | S1 Postgres-Passwort und `pgpass` | Secrets-Shell | zwei Dateien | vor dem ersten Start: neu schreiben | 5 min | §10 S5 |
| P3.3 | S2–S4 aus dem Eintrag von P0.8 in die verdeckte Eingabe; danach den Eintrag im Passwortmanager löschen | Secrets-Shell | sechs Dateien | neuer Schlüssel (§9.3) | 10 min | §10 S6 |
| P3.4 | S5 Hash der Zugangssperre; Passwort in den Passwortmanager | Secrets-Shell | `proxy/basic_auth` | neuer Hash | 5 min | §10 S7; M6-04 S4 |
| P3.5 | Sicherung: S6 (Schlüssel der Application aus P0.10), S7 mit `age-keygen`, S16 und S17 leer | Secrets-Shell | Dateien unter `backup/`, `monitoring/` | §9.3 S6, S7 | 10 min | §10.3 S7 |
| P3.6 | Ü0: S9a–S9e leer anlegen | Secrets-Shell | `ok monitoring/…: empty, off` | — | 2 min | §10.4 Ü0 |
| P3.7 | S8 leer anlegen (GitHub-App aus) | Secrets-Shell | `empty, off` | — | 2 min | §9.2 |
| P3.7a | **Keycloak (M6-17a):** S18 und S19 mit `openssl rand -hex 32`, S20–S22 leer; `EARTHX_SMTP_HOST`, `EARTHX_SMTP_USER`, `EARTHX_MAIL_FROM` in `compose.env` leer; P3.8 prüft sie mit | Secrets-Shell | in P3.8 `ok` für die fünf Dateien und die drei Einstellungen (leer = aus), kein `FAIL` | Dateien neu schreiben (vor dem ersten Start) | 5 min | `docs/betrieb.md` §9.2 (S18–S22) |
| P3.8 | `/srv/earthx/betrieb/deploy/check-secrets.sh` | SSH-earthx | alles `ok` außer `EARTHX_IMAGE_…` (die gibt erst `release.sh`) | je Zeile `FAIL` den genannten Wert bzw. die Datei | 2 min | §10 S8, §10.3 S8 |
| P3.9 | **N6:** Reverse-DNS mit passendem Vorwärtseintrag | SSH-Admin | vier Zeilen `ok` | P2.2, P2.3, TTL | 5 min | §10.2 N6 |
| P3.10 | **age auf dem Server, Probe S7:** Zufallsdatei ver- und entschlüsseln | Secrets-Shell | `age-ok` | Paar neu (`age-keygen`), solange es keine Sicherung gibt | 5 min | §10 S12 |
| P3.11 | **Notfallpaket 1** (mit S7) und **Erstprobe mit age** auf Ottos Rechner: entschlüsseln, Liste gegen Manifest, `check-secrets.sh` gegen die Kopie | SSH-Admin, PC | `fc` ohne Unterschiede; Liste = Manifest; `all … checks passed` | kein Go-Live, Fehlermeldung ohne Werte | 45 min | §10 S9, S10, §9.4 |

### P4 — Deploy, TLS, erste Prüfungen

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P4.1 | **Sichtbarkeit der Pakete, Gegenprobe vom Server:** `sudo docker pull <referenz>` für jedes der fünf Images aus dem letzten Lauf von `Release`, danach `sudo docker image rm <referenz>` | SSH-Admin | jedes Image kommt ohne Anmeldung | „unauthorized“: P0.12 | 10 min | §10.1 S14 (3.) |
| P4.2 | Deploy-Schlüssel erzeugen (ohne Passphrase) | PC | `earthx-deploy`, `.pub` | löschen, neu | 5 min | §10.1 S15 |
| P4.3 | Öffentlichen Teil mit `command=…,restrict` eintragen, Host-Key lesen; **`Match`-Block von sshd prüfen** (`sshd -t`, `sshd -T` für `earthx` und den Admin) | SSH-Admin | `syntax-ok`; für `earthx` `forcecommand …/release.sh`, `permittty no`, `allowtcpforwarding no`, `x11forwarding no`, `permittunnel no`; für den Admin `forcecommand none`, `allowtcpforwarding local` | kein Go-Live: `setup.sh` erneut, Drop-in `00-earthx.conf` ansehen | 15 min | §10.1 S16 |
| P4.4 | Probe des Schlüssels: `status`, `bash`, `cat …`, `deploy 0 --probe-red`, ohne Befehl mit `-tt` | PC | erste `no release yet`; alle anderen `usage: release.sh …` (Exit 64), ohne Shell | wie P4.3 | 10 min | §10.1 S18 |
| P4.5 | Umgebung `production` (nur `main`, ohne Required reviewers): Secrets `DEPLOY_SSH_KEY`, `DEPLOY_HOST`; Variable `DEPLOY_KNOWN_HOST`; dann `Remove-Item $env:TEMP\earthx-deploy` | GitHub, PC | Umgebung da, lokaler privater Schlüssel weg | Secret ersetzen (§9.3 S10) | 10 min | §10.1 S17 |
| P4.6 | **Vor dem Schalter:** V2 erfüllt (ab dem ersten Start ruft der Takt Quellen ab), P2.4 und P3.9 grün, P3.8 ohne `FAIL`. Dann Repo-Variable `EARTHX_DEPLOY` = `on`, im letzten Lauf von `Release` *Re-run all jobs* | GitHub | Job `deploy` läuft | Variable `off`; der Takt läuft dann bis zum Stopp weiter: `dc stop harvester` | 5 min + Lauf | §10.1 S19; §10.2 N4 |
| P4.7 | **Erster Deploy:** im Log des Jobs `data_checksums: on`, `health via proxy: ok`, `rolled out <commit>`; auf dem Server `release.sh status`. Das Zertifikat ist von Staging (`release.sh` prüft dann mit `--insecure`) | GitHub, SSH-earthx | Exit 0 | Exit 3 beim ersten Deploy hat keinen Rückweg: Ursache in `last.log` (häufig DNS, Port 80, `AAAA` ohne IPv6, CAA, `proxy/basic_auth`), beheben, Job neu starten (§4.1). Prüfsummen `off`: Volume leeren, neu (`adr/0042` §5.2) | 15 min | §10.1 S20; M6-04 S6 |
| P4.8 | **Staging prüfen** (als `earthx`, `. /etc/earthx/secrets/compose.env`): `curl -sk -o /dev/null -w '%{http_code}\n' "https://$EARTHX_DOMAIN/health"`; `curl -skv "https://$EARTHX_DOMAIN/" 2>&1 \| grep -ci 'issuer:.*staging'`; `curl -s -o /dev/null -w '%{http_code}\n' "http://$EARTHX_DOMAIN/"` | SSH-earthx | `200`; `1`; `308` | `dc logs --tail 100 proxy` | 5 min | M6-04 S7 |
| P4.9 | **IPv6 am Server** (Netz `edge`, Standardroute, Sperre über IPv6) | SSH-Admin | nur `ok` | „IPv6-Standardroute fehlt“: `accept_ra=2` als Nachtrag zu `setup.sh`; bis dahin `AAAA` der Domain löschen (P4.10 braucht ein funktionierendes `AAAA`) | 10 min | M6-04 S6a, §6.6 (Server) |
| P4.10 | **Echtes Zertifikat:** in `compose.env` `EARTHX_ACME_CA=https://acme-v02.api.letsencrypt.org/directory`, dann als `earthx`: `flock -x /run/lock/earthx.lock bash -c 'dc up -d --no-deps proxy'` | Secrets-Shell, SSH-earthx | neuer Container, im Log `certificate obtained successfully` | Wert zurück auf Staging, gleicher Befehl; je verlorenem Volume `proxy-data` zählt ein Zertifikat gegen „5 je Woche“ (M6-04 §6.3) | 5 min | M6-04 S8 |
| P4.11 | **Zertifikat von außen:** `curl.exe -sv https://<domain>/health 2>&1 \| Select-String -Pattern 'issuer\|expire'`; im Browser ohne Warnung | PC | Let's Encrypt, Ablauf in ~90 Tagen (ab 10.02.2027: 64) | P4.10 Rückweg | 5 min | M6-04 S9 |
| P4.12 | `m6-05-von-aussen` erneut | PC | 80 und 443 jetzt `offen`, sonst wie P1.8 | Firewall prüfen | 10 min | M6-04 S10 |
| P4.13 | **Kopfzeilen und Sperre** am echten Stack: Block in §5, Kriterium 1 und 2; dazu Kachel `Cache-Control` wie vom `tiler` und Access-Log mit gekürzter IP nach M6-04 §6.5 | SSH-earthx | wie §5 | `dc logs --tail 100 proxy`; Caddyfile per PR | 15 min | M6-04 S11, §6.5 |
| P4.14 | **IPv6 von außen** (Handy im Mobilfunk), dann Log-Auszug | Telefon, SSH-Admin | mindestens eine Zeile `v6 …`; zurück nur „v6 ja“ | `edge` ist nicht das Gateway des Proxys: Rückfrage | 5 min | M6-04 S11a, §6.6 |
| P4.15 | Better Stack: HTTP-Monitor auf `https://<domain>/health`, Erwartung 200, Ablauf des Zertifikats an, ohne Zugangsdaten | Better Stack | Monitor grün | Monitor löschen | 10 min | §10.4 Ü7 |
| P4.16 | **O-M1:** `measure-tiles` mit `cop-dem-glo-30`, Rechteck aus M6-01 (nur aus Ottos Unterlagen), kalt und warm, dazu Q0 | SSH-earthx | Zahlen; Auswertung nach M6-05 §6.1 (+0,1 s je kalter Kachel abgeleitet) | — | 20 min | §10.1 S21 |
| P4.17 | **Abnahme 9.1 Punkt 3:** ein kleiner Doku-PR gemergt kommt ohne Handgriff an; dann `--probe-red` mit der laufenden Fassung (zu einer ruhigen Zeit; Dienste starten zweimal neu) | GitHub, SSH-earthx | Lauf `Release` beide Jobs grün, `release.sh status` zeigt den Commit; `exit 2`, `back on <commit>`, `unveraendert`, `probe-red <commit> back-on-current` | `release.sh rollback` (§4.1) | 25 min | §10.1 S22 |
| P4.18 | **N7–N9:** Infoseite ohne Anmeldung, User-Agent aller Dienste, Sperre privater Netze aus jedem Dienst | SSH-earthx, SSH-Admin | `200 text/html; charset=utf-8`, Zeilen = Hosts; je Dienst `ok`; 13 Zeilen `ok` | kein Go-Live bei `FEHLER`: `iptables -S DOCKER-USER`, `earthx-docker-user` | 20 min | §10.2 N7–N9 |
| P4.19 | **Keycloak (M6-17a, K2 = 1):** im Log des Jobs `auth-db`; als `earthx` `dc ps auth` (gesund), `sudo iptables -S EARTHX-AUTH \| tail -n1` und `cat /run/earthx-auth-egress`; durch den Proxy mit Basic Auth `/auth/admin/` und `/auth/realms/master/` | SSH-earthx, SSH-Admin, Browser | `healthy`; `-A EARTHX-AUTH -j EARTHX-AUTH-BLOCKED`; `relay=unset`, `allowed=0`, `resolvers=0`; beide `404`; `/auth/realms/earthx/.well-known/openid-configuration` zeigt JSON mit `issuer` = `https://<domain>/auth/realms/earthx` | `dc logs --tail 100 auth`; `dc stop auth` lässt die Plattform unberührt (Plan M6-17a §6) | 10 min | `docs/betrieb.md` §4.2 |

### P5 — Sicherung, Überwachung, signierte Links

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P5.1 | **Erste Sicherung von Hand:** `sudo systemctl start earthx-backup && journalctl -u earthx-backup -n 15 --no-pager` (braucht ein laufendes `postgres`, darum erst hier) | SSH-Admin | `backup <zeitpunkt>: done in … s` | Tabelle in `docs/betrieb.md` §12.2 | 10 min | §10.3 S10 |
| P5.2 | **Restore-Test von Hand:** `sudo systemctl start earthx-restore-test && journalctl -u earthx-restore-test -n 25 --no-pager` | SSH-Admin | `restore-test …: ok`, `differences 0`, RPO und RTO als Zahlen; ab M6-17a auch Zeilen `keycloak: …` mit `differences 0` (P5.1 hat dann `dump keycloak:`) | Tabelle in §12.3 | 20 min | §12.3 |
| P5.3 | **Ü6:** Ping-URLs S9a, S9b, S16, S17 und das ntfy-Thema S9d auf den Server; S9c bleibt leer | Secrets-Shell | `form` je gefüllter Datei, kein `FAIL` | Datei leeren (= aus) | 15 min | §10.4 Ü6 |
| P5.4 | **Beszel** (Hub, Tunnel, System `server`, Schlüssel S9e) | SSH-earthx, PC | System mit Werten, `hub` und `agent` `healthy` | `dm down`, Datei S9e leeren | 20 min | §10.4 Ü7b, §13.1 |
| P5.5 | **Ü8 Probe:** `sudo -u earthx earthx-watch --dry-run; echo "exit $?"`, Timer | SSH-Admin | `exit 0`, nur `ok`; beide Herzschläge `ok sent`; Checks grün | Befunde nach §13 lösen | 10 min | §10.4 Ü8 |
| P5.6 | **Ü9, Abnahme 9.1 Punkt 7:** Dienst gestoppt, Herzschlag ausgeblieben, Platte fast voll (tmpfs) | SSH-earthx, SSH-Admin, Telefon | je Teil Mail und Push, danach Entwarnung | Integration testen (*Test!*); kein Go-Live der Überwachung ohne alle drei | 40 min | §10.4 Ü9 |
| P5.7 | **Signierte Ergebnis-Links:** ein kleiner Job (mit Login), Ergebnis herunterladen, Netzwerk-Reiter | Browser | `303`, `Location` im Pfad-Stil, `200` mit `Content-Disposition`, kein `Authorization`, kein CSP-Bericht; nach 16 min `403` | Abweichungen nach M6-04 §6.4 | 15 min | M6-04 S12, §6.4 |
| P5.8 | **Notfallpaket 2** (jetzt mit den URLs), prüfen | SSH-Admin, PC | wie P3.11 | — | 30 min | §9.4 |

### P6 — Harvest

Erst mit V6 und V7. Reihenfolge innerhalb der Phase geändert gegenüber §10.5: Sobald S8 nicht mehr leer ist, startet der Timer den nächsten Lauf um 20:15 UTC. Darum kommen App, Variable und Herzschlag vor den Schlüssel, und P6.5 und P6.6 am selben Tag vor 20:15 UTC.

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P6.1 | **Vorher:** V2, V6, V7, V8 erfüllt; `SHOW data_checksums` = `on` (P4.7) | — | alle erfüllt | — | 5 min | §10.5 H1 |
| P6.2 | **Erstbefüllung** nach V1: bei Dump jetzt einspielen (`m6-10-harvest-server.md` §8, `docs/betrieb.md` §12.4), vorher bereinigen, was nicht auf den Server darf (lokale Profile, BIOMASS, Testdaten); bei „neu ernten“ nichts | SSH-earthx | Zeilen wie lokal bzw. nichts | Volume leeren, neu ernten | 0 bzw. 1–2 h | §10.5 H2, H3 |
| P6.3 | **Ruleset `main`:** PR Pflicht, kein Pflicht-Review, Pflicht-Checks die vier aus `ci.yml` und „Harvest data paths“, kein Force-Push, kein Löschen, keine Ausnahme für die App | GitHub | Ruleset aktiv | Ruleset ändern | 10 min | §10.5 H4 |
| P6.4 | **GitHub-App** anlegen und nur in diesem Repo installieren (H5 Schritte 1–4: Contents und Pull requests *Read and write*, Metadata *Read-only*, kein Workflows, kein Checks, kein Webhook); Repo-Variable `HARVEST_APP_LOGIN` = `<slug>[bot]`; Check `harvest` (1 Tag, Schonfrist 10 h) mit URL nach S9c | GitHub, healthchecks.io, Secrets-Shell | App installiert; Variable da; `form` für `monitoring/harvest_heartbeat_url` | App deinstallieren | 40 min | §10.5 H5 (1–4), H6, H7 |
| P6.5 | **Schlüssel der App** (S8) und Client-ID in `compose.env`; `check-secrets.sh`; `.pem` auf Ottos Rechner löschen | Secrets-Shell | `ok` für Datei und Einstellung, kein `FAIL` | Datei leeren: der Timer überspringt wieder | 10 min | §10.5 H5 (5) |
| P6.5a | **Sofortstopp und Netzsperre** (M6-31, Plan `m6-31-sofortstopp-sperre.md` §5): (1) `sudo earthx-block add 192.0.2.0/24` (Dokumentationsnetz), `sudo iptables -S DOCKER-USER \| head -n 4`, `sudo iptables -S EARTHX-NETBLOCK`; (2) `time dc run --rm --no-deps --entrypoint python harvest -c 'import socket; socket.create_connection(("192.0.2.1", 443), 5)'`; (3) `sudo systemctl restart docker`, dann (1) ohne `add`; (4) `sudo earthx-block remove 192.0.2.0/24`, dann (2); (5) `sudo earthx-harvest stop`, `sudo -u earthx earthx-watch --dry-run`, `sudo systemctl start earthx-harvest.service`, `journalctl -t earthx-harvest -n 3`; (6) `sudo earthx-harvest resume`, Wächter | SSH-Admin | (1) Sprünge nach `EARTHX-NETBLOCK` als erste Regeln (`docker0`, `br-+`), vor `ESTABLISHED`; das Netz in der Kette. (2) sofort `OSError` (No route to host), deutlich unter 5 s; `sudo journalctl -k -g earthx-netblock -n 1` zeigt eine Zeile. (3) Kette und Netz wieder da. (4) `TimeoutError` nach 5 s. (5) `WARNING   harvest: immediate stop set since …`; letzte Zeile `GESTOPPT: Sofortstopp gesetzt, Lauf in Pruefen beendet …`, Exit 5, Unit nicht `failed`. (6) keine Warnung mehr | `sudo earthx-block remove 192.0.2.0/24`; `sudo earthx-harvest resume` | 20 min | `docs/betrieb.md` §16 |
| P6.6 | **Erster Lauf H8 von Hand:** `sudo systemctl start --no-block earthx-harvest.service; journalctl -t earthx-harvest -f` | SSH-Admin, GitHub | `FERTIG: PR <n> gemergt.`; PR von `<slug>[bot]`, Titel `… (trial)`, fünf Pflicht-Checks grün (**O13**), Checks lesbar ohne Recht *Checks* (**R12**), Merge-Commit, Branch gelöscht, `Release` deployt; Check `harvest` erst „started“, dann grün | O13: nach 90 min `nicht gruen (pending)`, PR ansehen, Rückmeldung. R12: `nicht lesbar` → R12 = 1 (Recht *Checks: Read-only*, Folge-PR). Andere Fehler: §14 | 15 min + Lauf | §10.5 H8 |
| P6.7 | **Notfallpaket 3** (mit S8), prüfen | SSH-Admin, PC | wie P3.11 | — | 30 min | §10.5 H5, §9.4 |
| P6.8 | **Doppelklick umstellen** (eigener kleiner Auftrag, erst jetzt) | Repo | `scripts/harvest-cycle.ps1` nur noch Probelauf | Auftrag zurücknehmen | Auftrag | §10.5 H9 |
| P6.9 | **Ruleset `harvest/*`:** Anlegen, Ändern, Löschen nur für die App und Otto | GitHub | aktiv | Ruleset löschen | 5 min | §10.5 H10 |

### P7 — Aufheben der Zugangssperre (zuletzt)

Erst mit V9 und V10; Schritte M6-12 §7 G1–G10, jeder durch Otto. Bis dahin bleibt die Sperre; M6-13b nimmt mit aktiver Sperre ab (G7 = 1). Kurz: Freigabe des Anwalts, Vertreter in der EU und AV-Verträge nach R1/R6, Esri nach R7, Werte `EARTHX_LEGAL_*` in `compose.env`, Seiten und Links live, Grenzen je IP mit Probe `429`, dann `EARTHX_ACCESS=public` mit Release. Rückweg: `EARTHX_ACCESS=locked`, Release (Sekunden).

### P8 — Konten: Keycloak, Versanddienst, Relay (M6-17a)

Nach P5, vor M6-17b live (`EARTHX_ACCESS=accounts`). Bis dahin läuft Keycloak hinter der Sperre ohne Mail. Befehle: `docs/betrieb.md` §4.2.

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P8.1 | **Sicherheitsmeldungen** von Keycloak abonnieren (GitHub, Repo von Keycloak: *Watch → Custom → Security alerts*); prüfen, dass Dependabot `compose.prod.yaml` liest (*Insights → Dependency graph → Dependabot*) | GitHub | Abo aktiv; Dependabot listet `compose.prod.yaml`, `deploy/auth/compose.probe.yaml`, `deploy/proxy/compose.check.yaml` | — | 10 min | `docs/betrieb.md` §4.2; Plan M6-17a §3.9 |
| P8.2 | **Admin-Tunnel** (K6 = 1): `ssh -N -L 18081:127.0.0.1:18081 earthx`, dann `http://localhost:18081/auth/admin/`, Anmeldung als `bootstrap-admin` mit S19 | PC | Admin-Konsole, Realm `master` | Tunnel zu, nichts geändert | 5 min | §4.2 |
| P8.3 | **Dauerhafter Admin:** im Realm `master` Benutzer anlegen, Rolle `admin`, Pflichtaktion *Configure OTP*; abmelden, als neuer Admin mit TOTP anmelden; `bootstrap-admin` löschen; Passwort und TOTP-Wiederherstellung in den Passwortmanager | Browser (Tunnel), Telefon | Anmeldung nur mit TOTP; `bootstrap-admin` weg | solange `bootstrap-admin` noch da ist: neu anlegen | 15 min | `adr/0043` I3; Plan M6-17a §3.1 |
| P8.4 | **`kcadm` mit dem dauerhaften Admin** (Plan M6-17a §8): Anmeldung nach §4.2 versuchen | SSH-earthx | geht, oder Meldung zum zweiten Faktor; Ergebnis als Zeile | geht nicht: Realm-Änderungen nach K5 in der Admin-Konsole | 5 min | §4.2 |
| P8.5 | **Versanddienst:** Konto mit 2FA und AV-Vertrag (kostenpflichtig: erst Rückfrage); Absender unter der Domain; SPF, DKIM, DMARC beim Registrar | Versanddienst, Registrar | Domain beim Dienst bestätigt | Einträge löschen, Konto kündigen | 45 min + DNS | `adr/0043` §7.6 |
| P8.6 | **Relay eintragen:** `EARTHX_SMTP_HOST`, `EARTHX_SMTP_USER`, `EARTHX_MAIL_FROM` in `compose.env`; S20 über die verdeckte Eingabe; `check-secrets.sh`; `sudo systemctl start earthx-auth-egress.service`; `cat /run/earthx-auth-egress` | Secrets-Shell, SSH-Admin | kein `FAIL`; `relay=set`, `allowed=` und `resolvers=` je mindestens 1 | alle vier leeren, Dienst erneut starten | 15 min | §4.2, §9.2 |
| P8.7 | **SMTP im Realm `earthx`:** Admin-Konsole → *Realm settings → Email*: Host, Port 587, StartTLS, Benutzer, Absender wie in `compose.env`, Passwort `${vault.smtp_password}`; *Test connection* an die Funktionsadresse | Browser (Tunnel) | Testmail kommt an; `journalctl -q -k -g earthx-auth-blocked --since -10min \| wc -l` = `0` | Felder leeren | 15 min | Plan M6-17a §3.5 (SMTP) |
| P8.8 | **Wächter:** `sudo -u earthx earthx-watch --dry-run` | SSH-Admin | `ok mail: the firewall allows … address(es) of the relay and … resolver(s)`, kein Befund zu `auth` | §13 | 5 min | `docs/betrieb.md` §13 |
| P8.9 | **Notfallpaket 4** (mit S18–S20), prüfen | SSH-Admin, PC | wie P3.11 | — | 30 min | §9.4 |

**Nachtrag 08.12.2026 (M6-17b, Plan `docs/plans/m6/m6-17b-konten-backend.md` §6):** Konten in `api`. S24 legt §9.2 schon vor dem ersten Deploy mit M6-17b an (sonst bricht `check-secrets.sh` ab); die Schritte hier schalten die Konten ein. Befehle: `docs/betrieb.md` §4.3.

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P8.10 | **Client-Secrets:** Admin-Konsole (Tunnel) → Clients `earthx-api` → *Credentials → Regenerate*, Wert über die verdeckte Eingabe in `auth/client_secret` (S21); ebenso `earthx-admin-api` nach `auth/service_secret` (S22); `check-secrets.sh` | Browser (Tunnel), Secrets-Shell | `ok auth/client_secret: form`, `ok auth/service_secret: form`, kein `FAIL` | Dateien leeren | 15 min | `docs/betrieb.md` §9.2, §9.3 |
| P8.11 | **Realm-Schritte von M6-17b** mit `kcadm` (Mapper `earthx_roles`, Ereignisse `UPDATE_EMAIL` 7 Tage ohne Listener, Rolle `view-events` des Dienstkontos, neue Blacklist) | SSH-earthx | die letzte Abfrage wie in §4.3 erwartet | Felder zurücksetzen wie im Realm vor M6-17b | 15 min | `docs/betrieb.md` §4.3 |
| P8.11a | **Admin-API für das Dienstkonto (M6-35):** mit `kcadm` nach §4.3 „Zugang des Dienstkontos zur Admin-API“: Client-Scope `kc-admin-api` als Default an `earthx-admin-api`, die drei Rollen von `realm-management` als Scope, „Full scope allowed“ aus. Nötig, weil Keycloak 26.8 Audience und Scope prüft (sonst `401` der Admin-API, `GET /account` `503`) und der Realm am Server nach dem ersten Import nicht neu eingelesen wird | SSH-earthx | `fullScopeAllowed` `false`; `kc-admin-api` unter `defaultClientScopes`; Scope genau `manage-users`, `view-users`, `view-events` | `fullScopeAllowed=true` | 10 min | `docs/betrieb.md` §4.3; Plan M6-35 §11 |
| P8.11b | **„Forgot password?“ für Operatoren sperren (M6-37):** mit `kcadm` und `deploy/auth/reset-flow.sh` nach §4.2 „Realm-Schritt von M6-37“. Pflicht vor P8.13: Ohne ihn genügt das Postfach eines Operators, um sich ohne zweiten Faktor anzumelden | SSH-earthx | `reset flow: built and bound`; zweiter Lauf `reset flow: already bound, as expected` | `resetCredentialsFlow=reset credentials` (öffnet die Lücke wieder) | 5 min | `docs/betrieb.md` §4.2; Plan M6-37 |
| P8.12 | **Eigenes Konto:** in der Admin-Konsole nach §4.2 „Operatoren“ (neuer Operator): Konto mit E-Mail, Realm-Rolle `operator`, **kein** Passwort und keine Pflichtaktion; dann *Credential Reset* mit *Update Password* und *Webauthn Register* (oder *Configure OTP*); den Link der Mail öffnen, Passwort und Faktor einrichten (ein Passwort ohne Faktor führt nur auf eine Fehlerseite). Dann die `sub` in `EARTHX_ACCOUNTS` und `EARTHX_OPERATORS` in `compose.env`; optional `EARTHX_IDENTITY_SMTP_USER` mit S25 (eigener Zugang am Relay, I15); `check-secrets.sh` | Browser (Tunnel), Secrets-Shell | „Account updated“ nach dem Faktor; unter *Credentials* Passwort und Faktor; kein `FAIL`; `settings: EARTHX_ACCOUNTS form` | Konto löschen, Listen leeren | 20 min | §4.3 |
| P8.13 | **Stufe `accounts`** (erst nach P8.11b)**:** `EARTHX_ACCESS=accounts`, Release; Probe: `GET /account` mit Basic Auth `401`, Anmelden über `/account/login`, `GET /account` `200` mit Rolle `operator`, Abmelden (`POST /account/logout`); mit M6-17b PR 2 ein Job ohne Basic Auth | Browser, Deploy | wie beschrieben; `journalctl -t earthx-auth-egress` ohne Befund | `EARTHX_ACCESS=locked`, Release | 20 min | Plan M6-17b §6; nur nach den Pflichten aus §4.2 (Image per Digest, Update-Weg, Frist 7 Tage) |
| P8.13a | **Oberfläche der Konten am Server (M6-18; gekürzt nach M6-35 F8 = 1):** D1–D10 laufen lokal in der Gesamtprobe (Plan M6-35 §10.2; grün in Lauf 3 und 4 am 19.12.2026). Am Server bleibt, was lokal nicht geht: Doppelschloss Stufe 2, Passkey an der echten Domain, fremde Hosts. Mit dem Image ab M6-18 PR 1, nach P8.11a, vor dem ersten fremden Eintrag in `EARTHX_ACCOUNTS`. Zweites eigenes Testkonto in der Admin-Konsole (Pflichtaktion Passwort, ohne Rolle `operator`, `sub` in `EARTHX_ACCOUNTS`, Release); dann im Browser mit Basic Auth: D1 abgemeldet das Panel „Account“; D2 „Sign in“ mit dem Testkonto (keine Registrierung); D4 „Add passkey“ durchführen; D9 „Delete account“; D10 Konsole (F12) bei D1–D9 und bei einer Suche in Sentinel-2. Ergebnis je Schritt als Zeile `D<n>: ok` oder `D<n>: FEHLER <Kurzfassung>` | Browser, Admin-Konsole (Tunnel), Deploy | D1 Knöpfe gesperrt mit „Sign in to run jobs“; D2 angemeldet mit der Adresse des Testkontos und „Usage“ „0 of 60 min today“ (ab M6-18 PR 2); D4 „Passkey added: …“ mit der echten Domain als Ziel des Passkeys; D9 „Account deleted.“ (nach mehr als 10 min erst „For safety, sign in once more first.“); D10 keine Verletzung der erzwungenen CSP, weder auf den App-Seiten noch unter `/auth/`, auch nicht bei Quicklooks auf der Karte und Vorschaubildern in der Liste (fremde Hosts, `img-src https:`) | Testkonto in der Admin-Konsole löschen, falls D9 nicht lief; `sub` aus `EARTHX_ACCOUNTS`, Release; den Passkey im Gerät entfernen. Ein Befund hält die Freigabe fremder Konten an, bis er behoben ist | 15 min | Plan M6-18 §6, §8c; Plan M6-35 §2.7, §10.2 |
| P8.14 | **Notfallpaket 5** (mit S21, S22, S24, S25), prüfen | SSH-Admin, PC | wie P3.11 | — | 30 min | §9.4 |
| P8.15 | **Firewall von M6-17b PR 2:** nach dem Release `sudo deploy/setup.sh` erneut (setzt `docker-user.sh` mit der Kette `EARTHX-SMTP`); dann die Prüfung „Port 587 der übrigen Container“ | SSH-Admin | `EARTHX-SMTP` mit denselben Adressen wie `EARTHX-AUTH`, keine Zeile `earthx-smtp-blocked` | `setup.sh` erneut (idempotent) | 10 min | `docs/betrieb.md` §4.2 |

**Nachtrag 19.12.2026 (M5-45, Plan `docs/plans/m5/m5-45-keys-am-konto.md` §3):** Keys der Nutzer am Konto. S29 legt `docs/betrieb.md` §9.2 schon vor dem ersten Deploy mit M5-45 leer an (sonst bricht `check-secrets.sh` ab); bis P8.16 bleiben die Keys aus und `/keys` antwortet `404`. Einen Anbieter gibt es erst mit M5-47; bis dahin ist die Liste der Keys leer.

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P8.16 | **Keys einschalten:** nach P8.13, S29 mit einer Fassung wie in §9.2 („Einschalten“); `check-secrets.sh`; Release | Secrets-Shell, Deploy | `ok identity/user_keys: 1 version(s)`; angemeldet im Browser `GET /account` mit `"keys": true`, `GET /keys` `200` mit `{"keys": []}`; abgemeldet `GET /keys` `401` | Datei leeren (`: > identity/user_keys`), Release; hinterlegte Keys bleiben unbrauchbar liegen, bis die Runde sie nach 30 Tagen löscht | 10 min | `docs/betrieb.md` §9.2; Plan M5-45 §3.3 |
| P8.17 | **Notfallpaket 7** (mit S29), prüfen | SSH-Admin, PC | wie P3.11 | — | 30 min | §9.4 |

### P9 — Vor Stufe 3: WAL-Archiv (M6-23)

Nach P8 und nach M6-23 PR 2, vor `EARTHX_SIGNUP=open` (`adr/0043` §7.5, I11). P9.10a gehört nicht zum WAL-Archiv; es steht hier, weil es ebenso vor Stufe 3 erledigt sein muss (Plan M5-45 §9a). Befehle und Dateien: `docs/betrieb.md` §10.6, Betrieb
§17. Bis P9.7 bleibt `EARTHX_WAL_ARCHIVE` aus; `earthx-wal.timer` endet bis dahin mit `nothing to do`.

| # | Schritt | Wo | Erwartet | Rückweg | Dauer | Quelle |
|---|---|---|---|---|---|---|
| P9.1 | Zweiter Bucket mit Versionierung und Object Lock, kurzlebiger eigener Schlüssel, Application `earthx-wal` mit Schlüssel ohne Ablauf | Scaleway | Bucket, Application-ID im Passwortmanager | Bucket leer löschen, Application löschen | 15 min | §10.6 Schritte 1–3 |
| P9.2 | Sperre, Lebenszyklus, Policy (`lifecycle-wal.json`, `policy-wal.json`) | Ottos Rechner | drei Befehle ohne Ausgabe, `COMPLIANCE` und `30` | wie §10.3 Schritt 5 | 20 min | §10.6 Schritt 4 |
| P9.3 | Proben mit `probe-bucket.sh --wal` | Ottos Rechner | `probe: all as wanted` | kein Go-Live des Archivs, Rückmeldung | 10 min | §10.6 Schritt 5 |
| P9.4 | S26, S27, S28 (leer), `EARTHX_WAL_BUCKET`; `check-secrets.sh` | Secrets-Shell | `settings: EARTHX_WAL_ARCHIVE off`, kein `FAIL` | Dateien leeren | 10 min | §10.6 Schritt 6 |
| P9.5 | **Notfallpaket 6** (mit S26, S27), prüfen | SSH-Admin, PC | wie P3.11 | — | 30 min | §9.4 |
| P9.6 | `setup.sh` erneut | SSH-Admin | Kette `EARTHX-BACKUP`, `earthx-wal.timer` aktiv | `setup.sh` erneut (idempotent) | 10 min | §10.6 Schritt 8 |
| P9.7 | **Einschalten:** `EARTHX_WAL_ARCHIVE=on`, `check-secrets.sh`, `earthx-auth-egress.service`, Release, sofort `earthx-wal stanza-create` | Secrets-Shell, Deploy, SSH-Admin | `settings: EARTHX_WAL_ARCHIVE on`; Zahl ≥ 1 der Regeln für Port 443; `subkeys repo2: ok`, `stanza-create: done` | `EARTHX_WAL_ARCHIVE=off`, Release | 20 min | §10.6 Schritt 9 |
| P9.8 | erste Sicherung von Hand | SSH-Admin | `backup: done in both repositories` (beide voll) | §17.2 | 30 min | §17.2 |
| P9.9 | S28 bei healthchecks.io (1 Tag, Gnade 2 h); `earthx-watch --dry-run` | healthchecks.io, SSH-Admin | `heartbeat: sent` beim nächsten Lauf; `ok wal: archived` | Datei leeren | 10 min | §10.6 Schritt 11 |
| P9.10 | **Restore-Test von Hand** mit Zeitpunkt-Wiederherstellung (`earthx-restore-test`) | SSH-Admin | `markers: A yes, B no`, `restore-test: ok`, `heartbeat: sent` | Tabelle in §12.3 | 30 min | §12.3 |
| P9.10a | **Grenze je IP für `PUT /keys/*` (M5-45, Auflage zu F6):** am Proxy eine eigene Gruppe von `caddy-ratelimit` für `PUT /keys/*`, 10 je Stunde und Adresse; sie kommt mit M6-12 Teil B oder, wenn Teil B noch aussteht, mit einer eigenen Aufgabe vorher. Probe aus einem Browser mit Konto: elf Eingaben in einer Stunde, die elfte (bzw. die sechste über die Grenze je Konto) `429` | Deploy, Browser | `429` mit `Retry-After` spätestens bei der elften Eingabe derselben Adresse, auch über zwei Konten | Gruppe entfernen, Release; dann bleibt Stufe 3 zu | 20 min | Plan M5-45 §5, §9a; Plan M6-12 §6.3 |
| P9.11 | erst danach Stufe 3 (`EARTHX_SIGNUP=open`), nicht ohne P9.10a | Secrets-Shell | `check-secrets.sh` ohne `FAIL` | `EARTHX_SIGNUP` zurück | — | `adr/0043` §5.2 |

## 3. Offene Prüfpunkte am Server

| Punkt | Was | Schritt |
|---|---|---|
| O3 | Lebenszyklus mit Präfix, Rechte, Pfad-Stil, Ablauf | P0.9, P0.15 |
| O-S1 | Löschen einer Version in COMPLIANCE, auch mit Bypass | P0.10 (Probe) |
| O-S3 | PUT ohne `Content-MD5` (nur notiert) | P0.10 (Probe) |
| O-S4 | Mindestdauer der Speicherung bei Scaleway | P0.10 (Preisseite) |
| J4 | Ubuntu 24.04 gegen 26.04 | P0.3 |
| Sichtbarkeit der Pakete in GHCR | *Public*, Pull ohne Anmeldung | P0.12, P4.1 |
| O-M2 | DNS und TLS zu EODC, Resolver | P1.9 |
| age auf dem Server | erstes echtes `age` aus Ubuntu (`setup.sh`), Empfänger und Identität, Paket mit Passphrase | P3.10, P3.11 |
| sshd-`Match`-Block | wirksame Werte für `earthx` und Admin | P4.3, P4.4 |
| `data_checksums` | `on` nach dem ersten Start | P4.7 |
| IPv6 (L2) | Netz `edge`, Besucher als /48 | P4.9, P4.14 |
| O-M1 | P1/P2 mit `cop-dem-glo-30` | P4.16 |
| O13, R12 | CI für PRs der App; Lesen der Checks ohne Recht | P6.6 |
| Sofortstopp und Netzsperre (M6-31) | Kette als erste Regel, nach Neustart von Docker wieder da, Abweisung sofort; Lauf endet mit `GESTOPPT` | P6.5a |
| erster Lauf H8 | Git-Weg, Annahmen aus M6-10 §12b (Client-ID als `iss`, Rumpf des Tokens, Merge mit `sha`) | P6.6 |
| O-S2 | Lebenszyklus gegen Sperre, alte Versionen, Löschmarken | D3 |
| Keycloak am Server (M6-17a) | erster Start mit `start` (Dauer), Netz `auth-out` mit Bridge `br-earthx-kc`, `kcadm` mit zweitem Faktor | P4.19, P8.4 |
| WAL-Archiv (M6-23) | `gw_priority` von `backup-out` als einziger Standardweg von `postgres`, Kette `EARTHX-BACKUP`, Rechte von `earthx-wal` bei Scaleway (Löschmarke statt Löschen), erste Sicherung beider Ziele | P9.3, P9.7, P9.8 |
| Oberfläche der Konten (M6-18) | lokal D1–D10 in der Gesamtprobe (M6-35, grün am 19.12.2026); am Server Doppelschloss Stufe 2 mit Testkonto aus der Admin-Konsole, Passkey an der echten Domain, Löschen, CSP mit fremden Hosts | P8.13a |

## 4. Nach dem Go-Live

| # | Schritt | Wann | Erwartet | Quelle |
|---|---|---|---|---|
| D1 | Takt sieben Tage ohne Eingriff (Kriterium 4) | 7 Tage nach P4.7 | §5, Kriterium 4 | M6-Plan §9.1 |
| D2 | erster automatischer Restore-Test | erster Sonntag im Monat, 05:15 UTC | `ok`, Check `restore-test` grün | §12.3 |
| D3 | **O-S2:** keine Version älter als 33 Tage | 33 Tage nach P5.1 | `0` | §10.3 S12 |
| D4 | Notfallpaket und Wiederherstellungscodes prüfen | halbjährlich | wie P3.11 | §9.4 |
| D5 | Grenzen je IP anhand der `429` im Access-Log prüfen | erster Monat nach P7 | Werte passen oder Vorschlag | M6-12 §6.3 |

## 5. Belege für M6-13b (Abnahme Teil 1, M6-Plan §9.1)

Nur Text: Statuscodes, `ok`/`FEHLER`-Zeilen, Exit-Codes, Zahlen, Uhrzeiten, Commit-Hashes und PR-Nummern. Keine Adresse, kein Hostname, keine Domain, keine Konto-ID; Befehle lesen die Domain aus `compose.env` und geben sie nicht aus. Screenshots bleiben bei Otto (G8 = 1).

| # | Kriterium (kurz) | Beleg | aus |
|---|---|---|---|
| 1 | Domain mit gültigem TLS; alle Pfade über einen Ursprung | Ausgabe P4.11 (Aussteller, Ablauf) ohne Domain; Statuscodes aus dem Block unten; CI-Lauf mit `test_the_proxy_passes_on_the_same_paths_as_the_dev_server` grün auf dem ausgerollten Commit (`release.sh status`); Screenshot Browser ohne Warnung (beschrieben) | P4.11, P4.13 |
| 2 | Sitemap und `robots.txt` nennen die öffentliche Adresse; JSON-LD gültig | Block unten (mit Login, weil die Sperre beide sperrt, L1) | P4.13 |
| 3 | Merge ohne Handgriff; roter Release fällt zurück | Commit und Lauf von `Release` (beide Jobs grün), `release.sh status`; `exit 2`, Zeile aus `history.log` | P4.17 |
| 4 | Takt sieben Tage ohne Eingriff; „Last checked“ | `journalctl -t earthx-watch --since '-7 days' \| grep -c 'WARNING   schedule'` → `0` und `… \| grep -c 'ok        schedule'` > 0; Check `watch-warning` ohne Ausfall in 7 Tagen (Text aus dem Protokoll); Screenshot „Last checked“ mit Datum (beschrieben) | D1 |
| 5 | Harvest-Lauf mit Anzeige-Prüfung, PR nach M5-67 gemergt, ohne Ottos PC | letzte Zeile `FERTIG: PR <n> gemergt.`; PR-Nummer, Autor `<slug>[bot]`, Merge-Commit, fünf Checks grün; Datei des Schritts „Anzeige“ im Ausgabeordner vorhanden (`ls /var/lib/earthx/ausgaben/<lauf>/`) | P6.6 |
| 6 | Wiederherstellung in leeren Container; Zeilen stimmen; RPO, RTO | Zeilen des Restore-Tests: `differences 0`, RPO in h, RTO in s | P5.2 |
| 7 | drei Alarme | Uhrzeiten von Alarm und Entwarnung je Teil (Mail und Push) | P5.6 |
| 8 | kein Secret im Repo, in Logs der Actions, im PR; Liste vollständig | GitHub *Security* → *Secret scanning*: „0 open alerts“; **gitleaks** über die ganze History als `local-check` in M6-13b (G9 = 2: Image per Digest, Compose-Datei, `docker compose run --rm --no-deps`, Ausgabe nur Zahl der Funde und Regel-IDs); `check-secrets.sh` ohne `FAIL`; Manifest des Notfallpakets (nur Dateinamen) gegen die Liste in `docs/betrieb.md` §9.1; Log des Jobs `deploy` enthält nur Zeilen von `release.sh` und `check-secrets.sh` | P3.8, P6.7, M6-13b |
| 9 | feste Adresse mit Reverse-DNS; Infoseite; private Netze gesperrt | `ok`-Zeilen aus N6, N7, N8, N9 | P3.9, P4.18 |
| 10 | Sperre aktiv oder Rechtstexte und Grenzen live | Statuscodes aus dem Block unten: `/` ohne Login `401`, `/health` `200` | P4.13 |

**Block für Kriterium 1, 2 und 10** (als `earthx`; das Passwort der Sperre liegt nur während des Blocks in einer Datei für `curl -K`, nie in einer Befehlszeile):

```bash
(
. /etc/earthx/secrets/compose.env; u="https://$EARTHX_DOMAIN"; a=$(mktemp)
read -rp 'Benutzer: ' n; read -rsp 'Passwort: ' p; echo; printf 'user = "%s:%s"\n' "$n" "$p" > "$a"; unset p
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
echo "/health ohne Login $(code "$u/health"), / ohne Login $(code "$u/"), / mit Login $(code -K "$a" "$u/")"
echo "sitemap ohne Login $(code "$u/sitemap.xml"), robots ohne Login $(code "$u/robots.txt")"
curl -sI "$u/health" | grep -i '^strict-transport-security' | cut -d: -f1
curl -sI -K "$a" "$u/" | grep -iE '^(content-security-policy|x-content-type-options|cache-control):' | cut -d: -f1
curl -s -o /dev/null -D - -H 'Accept-Encoding: zstd, gzip' -K "$a" "$u/stac" | grep -i '^content-encoding'
curl -s -K "$a" "$u/robots.txt" | grep -qF "Sitemap: $u/" && echo "ok      robots.txt nennt die oeffentliche Adresse" || echo "FEHLER  robots.txt"
curl -s -K "$a" "$u/sitemap.xml" | grep -qF "<loc>$u/" && echo "ok      sitemap.xml nennt die oeffentliche Adresse" || echo "FEHLER  sitemap.xml"
page=$(curl -s -K "$a" "$u/sitemaps/datasets-1.xml" | grep -o "<loc>$u/datasets/[^<]*" | head -n1 | sed 's/<loc>//')
curl -s -K "$a" "$page" | python3 -c 'import json, re, sys; m = re.search(r"<script type=\"application/ld\+json\">(.*?)</script>", sys.stdin.read(), re.S); d = json.loads(m.group(1)); print("ok      JSON-LD", d["@type"])' 2>/dev/null || echo "FEHLER  JSON-LD"
rm -f "$a"
)
```

Erwartet: `/health ohne Login 200, / ohne Login 401, / mit Login 200`; `sitemap ohne Login 401, robots ohne Login 401` (L1 = 1, bis P7); die Namen `Strict-Transport-Security`, `Content-Security-Policy` (erzwungen seit M6-18 PR 2), `X-Content-Type-Options`, `Cache-Control`; `content-encoding: zstd` oder `gzip`; drei Zeilen `ok`, zuletzt `ok      JSON-LD Dataset`. Ist die Sitemap noch leer (Erstbefüllung läuft), zeigt die letzte Zeile `FEHLER`; dann nach dem ersten Harvest-Lauf wiederholen.

## 6. Zusammengeführt und berichtigt

| Stelle | Was | Hier |
|---|---|---|
| M6-04 §6.2 S1 und M6-05 §8 S15 | dieselbe Prüfung von außen | P1.8, P4.12 |
| M6-04 §6.1 und M6-05 §6.3 | dieselben DNS-Einträge | P2.2 |
| M6-04 §6.2 S4 und `docs/betrieb.md` §10 S7 | Hash der Sperre | P3.4 |
| M6-04 §6.2 S5 und §10 S4 | `.env`: **überholt** für `EARTHX_IMAGE_FRONTEND`; Images kommen aus `current.env` (M3 = 1) | P3.1 |
| M6-04 §6.2 S6 | `up -d proxy` vor dem ersten Deploy geht nicht (`current.env` fehlt); das Staging-Zertifikat entsteht mit dem ersten Deploy, dessen Prüfung `/health` über den Proxy DNS und Port 80 verlangt | P2, P4.7 |
| M6-07 §6 und `docs/betrieb.md` §10.1 | dieselben Schritte 14–23 | P4 |
| `docs/betrieb.md` §10 S9, §10.3 S10, §10.5 H5, §9.3 | Notfallpaket an vier Stellen | P3.11, P5.8, P6.7 |
| `docs/betrieb.md` §10.3 | „vor dem ersten Deploy“ gilt nur für Schritte 1–9; Schritt 10 (erste Sicherung) und 11 brauchen ein laufendes `postgres` | P3.5, P5.1; in §10.3 berichtigt |
| `docs/betrieb.md` §10.1 S22 und §9.4 („Prüfen“) | das Image `worker` fehlte (seit A4 verlangt `release.sh` fünf Images, `check-secrets.sh` ebenso) | in `docs/betrieb.md` berichtigt |
| `docs/betrieb.md` §10.2 N4, §11 | O4 jetzt vor der Bestellung (G5 = 1) | V2 |
| `docs/betrieb.md` §10.5 H5–H8 | Reihenfolge: App, Variable, Herzschlag vor dem Schlüssel, Lauf am selben Tag | P6.4–P6.6 |
| `docs/betrieb.md` §10.3 S7 | die zwei Zeilen der Sicherung in `compose.env` gleich beim Anlegen | P3.1 |
