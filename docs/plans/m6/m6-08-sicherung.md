# M6-08 — Sicherung und Wiederherstellung

**Stand:** 01.12.2026, **Fassung 1, Entwurf** (Fragen N1–N7 offen, §11). **Aufgabe:** M6-08 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, zwei Draft-PRs (N7).

**Grundlage:** `adr/0042` §5.3 (G4), §6.3 (K3), §6.4 (F9, G2), §13a; `adr/0033` §14 (Nachtrag M6-02); M6-Plan §4.4, §5 (M6-08, Nachtrag J3), §11 (O8); `docs/plans/m6/m6-05-server-einrichten.md` §3.6 (gemeinsame Sperre); `docs/plans/m6/m6-06-secrets.md` §3 (S6, S7), §5; `compose.prod.yaml`; `deploy/setup.sh`, `deploy/check-secrets.sh`, `deploy/firewall/`; `docs/betrieb.md` §6, §9, §10; `docs/lokale-pruefung.md`. Gelesen, nicht geändert: Draft-PRs von M6-07 ([#488](https://github.com/oscipal/earthX/pull/488), [#490](https://github.com/oscipal/earthX/pull/490)) mit `deploy/release.sh` und `docs/plans/m6/m6-07-deployment.md` (Stand 01.12.2026).

**In diesem ersten Commit:** nur dieser Plan und eine Zeile im Entscheidungslog. Gebaut wird nach Ottos Antworten.
**Nicht angefasst:** `deploy/release.sh`, `.github/`, `.claude/`, `CLAUDE.md`, `frontend/`, `backend/earthx/`. Nichts bestellt, kein Konto, kein Bucket. Kein Secret, keine Adresse, kein Hostname, keine Konto-ID, kein Bucket-Name im Repo, im PR oder in einer Ausgabe; nur Variablen.

Belegstufen wie in `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Quelle selbst gelesen (hier: Quelltext der Scaleway-Doku auf GitHub, `scaleway/docs-content`), **S** Suchtreffer oder Vorwissen, nicht selbst gelesen, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Nächtlich** (systemd-Timer, `setup.sh`): `pg_dumpall --globals-only --no-role-passwords` und `pg_dump -Fc` im laufenden Postgres-Container, beide direkt in `age` an den Empfänger (S7) verschlüsselt, nie unverschlüsselt auf der Platte; dazu ein **Manifest** mit der Zeilenzahl jeder Tabelle, gezählt **im selben Schnappschuss** wie der Dump (`pg_export_snapshot`, `pg_dump --snapshot`). Upload zu Scaleway in einen Bucket mit Object Lock COMPLIANCE, 30 Tage Standard-Aufbewahrung; das Manifest kommt zuletzt und macht den Satz vollständig. Danach ein Herzschlag (URL aus den Secrets, leer = aus).
2. **Monatlich Restore-Test:** neuesten vollständigen Satz holen, mit der Identität (K3) entschlüsseln, in einen **Wegwerf-Container** aus demselben Postgres-Image einspielen (eigenes internes Netz, keine Verbindung nach außen), Zeilen zählen und mit dem Manifest vergleichen (müssen gleich sein), `pg_amcheck`, `SHOW data_checksums`, dann `catalog-load` mit dem laufenden Image gegen die Kopie. Gemessen und ausgegeben: **RPO** (Alter der neuesten Sicherung, größte Lücke der letzten 30 Tage) und **RTO** der Datenbank (Download bis `catalog-load` fertig). Danach sind Container, Netz, Volume und Arbeitsdateien weg, auch nach einem Fehler.
3. **Wiederherstellung nach Totalverlust** (`docs/betrieb.md` §6 Schritt 5): derselbe Weg wie der Test, nur gegen den frisch angelegten Postgres-Container der Plattform; das Skript verweigert, wenn dort schon Tabellen liegen.
4. **Sperre:** die gemeinsame `/run/lock/earthx.lock` aus M6-05 (J3), keine neue. Neustart (`flock -n -x`) und Deploy (`release.sh` aus M6-07: `flock -x -w 1800`) laufen nie während Sicherung oder Restore-Test. Ob ein Harvest-Lauf parallel laufen darf: N4.
5. **Rechte des Schlüssels** (N1): eigenes Scaleway-Projekt, eine Application ohne IAM-Rechte, eine Bucket Policy erlaubt ihr nur `PutObject`, `GetObject`, `ListBucket`. Bei Scaleway wirken Deny-Regeln nicht, und das IAM-Set „Objekte schreiben“ enthielte `PutObjectRetention` und `PutBucketObjectLockConfiguration` [P\*]. Ob das so trägt, prüfen Proben beim Anlegen (§7).
6. **Tests ohne Server und ohne Scaleway:** pytest mit Attrappen für `docker`, `rclone`, `age`, `age-keygen` und `curl`; ein `local-check`-Block macht bei Otto einen echten Durchlauf gegen die lokale Datenbank (§9). Den echten Upload prüft Otto beim Go-Live (`docs/betrieb.md` §10).
7. **Kosten** bei Scaleway: rund 0,50–3 € je Monat netto, je nach Größe des Dumps (§8).

## 1. Umfang

| Teil | hier | später / anderswo |
|---|---|---|
| nächtliche Sicherung, Upload, Herzschlag | **PR 1** | Alarm bei > 26 h ohne Herzschlag: M6-09 |
| Restore-Test, Wiederherstellung nach Totalverlust, `local-check`-Block | **PR 2** | Restore-Test am Server zum ersten Mal: Otto, `docs/betrieb.md` §10 |
| systemd-Units, Einrichtung in `setup.sh` | PR 1 (Sicherung), PR 2 (Restore-Test) | — |
| neue Secrets in `check-secrets.sh` und in der Liste S… | PR 1 | Werte: Otto |
| Bucket, Projekt, Application, Policy, Lifecycle bei Scaleway | Schritte in `docs/betrieb.md` §10 | anlegen: Otto |
| lokaler Dump vor Releases mit Migration | nein | M6-07 (`release.sh`), nicht angefasst (§10) |
| pgBackRest mit WAL | nein | Teil 2, mit Konten (F9) |

## 2. Was gesichert wird und was nicht

**Gesichert:** die ganze Datenbank `POSTGRES_DB` (pgstac, eigene Tabellen, gelistete Einträge, Harvest-Zustand, Health- und Linkprüfungen, Suchindex mit Vektoren) und die Rollen des Clusters ohne Passwörter. Nicht nachholbar ist davon heute nichts, aber das Nachholen dauert Tage und Anfragen an fremde Hosts (`adr/0033` §14); mit Teil 2 kommen Konten und Keys, die nur die Sicherung zurückbringt.

**Nicht gesichert:**

| Was | Warum nicht | Was stattdessen |
|---|---|---|
| **Objektspeicher** (Ergebnisse 7 Tage, Übersichten 30 Tage, Anzeige-Dateien aus A4/A6 30 Tage) | F9 = 1: alles läuft ab und ist neu berechenbar; die Haltbarkeit trägt Hetzner, der Bucket liegt nicht auf dem Server (`adr/0042` §6.4) | nach einem Verlust rechnen Jobs und Harvest neu |
| **Ausgaben** `/var/lib/earthx/ausgaben` (Harvest-Berichte, Messungen) | Arbeitsdateien eines Laufs; was bleibt, steht danach in Git (Freigabedateien, PRs der App) bzw. im Plan der Messung | nächster Lauf schreibt neu |
| **Logs** (Journal, Container-Logs, Proxy-Log) | haben Fristen (Proxy 7 Tage, übrige 14 Tage, F10); eine Kopie mit 30 Tagen Object Lock würde die Frist unterlaufen, und das Proxy-Log enthält gekürzte IPs | nichts; Alarme kommen über M6-09 |
| **Secrets und `compose.env`** | gehören ins Notfallpaket (K4); läge die age-Identität in der Sicherung, könnte man sie nur mit sich selbst öffnen | Notfallpaket, `docs/betrieb.md` §9.4 |
| **Zustand der Releases** `/var/lib/earthx/release` (M6-07) | Digests stehen in GHCR und im Log des Workflows; die lokalen Dumps vor Migrationen sind ein Rückweg für den Server selbst | nächster Deploy aus `main` |
| **Images** | liegen per Digest in GHCR (M6-07) | — |
| **Zertifikate und Daten des Proxys** (`proxy-data`, `proxy-config`) | Caddy holt sie neu; ein Neuaufbau braucht ein Zertifikat, das liegt im Rahmen der Grenzen von Let's Encrypt [S] | — |
| **Einrichtung des Rechners** | `deploy/setup.sh` und `docs/betrieb.md` §2 bauen ihn neu | — |
| **WAL, Zeitpunkt-Wiederherstellung** | Teil 2 (F9) | — |

## 3. Ablauf der Sicherung (PR 1)

Ein Skript `deploy/backup/earthx-backup.sh` mit Unterbefehlen; `setup.sh` legt es als `/usr/local/sbin/earthx-backup` ab, wie `earthx-reboot-if-needed`. Es läuft als `earthx` (in der Gruppe `docker`, Besitzer der Secrets). Arbeitsverzeichnis über systemd `StateDirectory=earthx/sicherung` (0700); `setup.sh` legt dafür nichts an.

`earthx-backup backup`, in dieser Reihenfolge; jeder Fehler bricht ab, ohne Herzschlag, mit einer Zeile ins Journal (Tag `earthx-backup`):

1. **Vorprüfung:** Secret-Dateien und Einstellungen da (wie `check-secrets.sh`, Teilmenge, §5); `age-keygen -y` aus der Identität ergibt den Empfänger (sonst wären die Sicherungen mit dieser Identität nicht lesbar); Postgres-Container des Projekts `earthx` läuft (über die Labels von Compose, `docker ps --filter label=com.docker.compose.project=earthx --filter label=com.docker.compose.service=postgres`; ohne `compose.env` und ohne `current.env` aus M6-07, damit das Skript nicht an `release.sh` hängt); freier Platz im Arbeitsverzeichnis ≥ Größe der Datenbank / 2 + 2 GB [A, Dump komprimiert Faktor 3–5, M6-07 §3.4a].
2. **Sperre:** `flock` auf `/run/lock/earthx.lock`, Art und Wartezeit nach N4, gehalten bis zum Ende des Skripts.
3. **Schnappschuss und Zählung:** im Container eine `psql`-Sitzung `BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY; SELECT pg_export_snapshot();`, darin `count(*)` je Tabelle (`relkind = 'r'`, ohne Systemschemas; Partitionen einzeln, nie die Eltern, damit nichts doppelt zählt). Die Sitzung bleibt offen, bis der Dump fertig ist.
4. **Rollen:** `pg_dumpall --globals-only --no-role-passwords` → `age -R` → `globals.sql.age`. Ohne Passwort-Hashes: der Ziel-Cluster setzt das Passwort aus S1.
5. **Daten:** `pg_dump -Fc --snapshot=<id>` → `age -R` → `db.dump.age`, in Teilen zu höchstens 4 GiB (`split`), damit jeder Upload ein einzelner PUT mit `Content-MD5` bleibt (§6).
6. **Manifest:** Zeitpunkt des Schnappschusses (UTC), Fassung von Postgres, Image-Digest von Postgres, Größe der Datenbank, `checksum_failures` und die Zählung aus Schritt 3; mit `age -R` → `manifest.age`. Nur Namen von Tabellen und Zahlen, keine Werte aus Zeilen.
7. **Prüfen vor dem Upload:** `age -d` auf `db.dump.age` → `pg_restore --list` im Container: das Inhaltsverzeichnis ist lesbar und die Datei vollständig (age erkennt abgeschnittene oder veränderte Dateien selbst [S]).
8. **Upload** nach `s3://<bucket>/earthx/<zeitpunkt>/`: zuerst `globals.sql.age` und die Teile von `db.dump.age`, **zuletzt `manifest.age`**. Ein Satz ohne Manifest gilt als unvollständig und wird nie gewählt; löschen kann ihn ohnehin niemand, er läuft mit dem Lifecycle ab.
9. **Aufräumen:** Arbeitsverzeichnis leeren (auch nach Fehler, über `trap`).
10. **Herzschlag:** Inhalt von `monitoring/backup_heartbeat_url`; leer = aus. Aufruf mit `curl`, die URL über `-K -` von stdin, nie in einer Befehlszeile oder Ausgabe.
11. **Ausgabe:** eine Zeile mit Zahlen: Dauer je Schritt, Größe je Datei, Zahl der Tabellen und Zeilen.

**Was ein Fehler im Dump bedeutet:** Ist eine Seite auf der Platte beschädigt, scheitert `pg_dump` mit einem Prüfsummenfehler (`adr/0042` §5.3); der Herzschlag bleibt aus, M6-09 alarmiert.

## 4. Restore-Test und Wiederherstellung (PR 2)

`earthx-backup restore-test` (monatlich, Timer):

1. Vorprüfung wie oben; freier Platz für Download + Kopie (Größe der Datenbank × 2 + Satz) [A].
2. Sperre geteilt (wie die Sicherung): kein Neustart, kein Deploy mittendrin.
3. **RPO:** Liste des Buckets (`ListBucket`), vollständige Sätze der letzten 31 Tage. Ausgegeben: Alter des neuesten Satzes in Stunden und die größte Lücke zwischen zwei Sätzen bzw. bis jetzt. Dazu das Alter des ältesten Objekts: über 33 Tage heißt, der Lifecycle löscht nicht (offener Punkt O-S2, §7).
4. **RTO beginnt:** neuesten vollständigen Satz holen (`GetObject`).
5. **Wegwerf-Container:** `docker network create --internal`, dann `docker run -d` aus dem Image des laufenden `postgres` (gleiche Fassung von PostGIS, pgvector und pgstac-Schema; M6-Plan §4.4 „Extensions müssen auf dem Ziel in gleicher Fassung da sein“), mit `--data-checksums` wie in Produktion, `POSTGRES_HOST_AUTH_METHOD=trust` (nur im internen Netz, kein Passwort nötig), Grenzen 8 GB und 4 Threads, Label `earthx.restore-test`. Daten in einem anonymen Volume, das `docker rm -v` mit entfernt.
6. **Einspielen** genau wie beim Totalverlust: Rollen über `psql -v ON_ERROR_STOP=1` (die Zeile `CREATE ROLE <POSTGRES_USER>` entfällt, die Rolle legt das Image an), dann `pg_restore --clean --if-exists --create --exit-on-error -d postgres` aus `age -d` über stdin. `--create` bringt die Einstellungen der Datenbank mit (`ALTER DATABASE … SET`, u. a. `search_path`; M6-Plan §4.4); ohne `-j`, weil paralleles Einspielen partitionierter Tabellen scheitern kann (pgstac; O8). Nie entschlüsselt auf der Platte.
7. **Zählen** in der Kopie mit derselben Abfrage wie Schritt 3 der Sicherung, Vergleich mit dem Manifest: jede Tabelle gleich, keine fehlt, keine zu viel. Ausgabe nur Zahlen (Tabellen, Zeilen, Abweichungen).
8. **`pg_amcheck`** (`--install-missing`, Heap und B-Tree; G4) und `SHOW data_checksums` = `on` in der Kopie. Grenze [A]: Die Indizes der Kopie sind beim Einspielen neu gebaut; `pg_amcheck` prüft also Heap und Neubau, nicht die Indizes der Produktion (`adr/0042` §5.3).
9. **`catalog-load`** mit dem Image des laufenden `api` (Stufe `search`) gegen die Kopie, im internen Netz, `EARTHX_PROFILE=cloud`. Seine Ausgabe geht in eine Arbeitsdatei; ausgegeben werden nur Exit-Code und Dauer. **RTO endet** hier.
10. **Aufräumen** über `trap`, auch nach Fehler: Container mit Volume, Netz, Arbeitsverzeichnis; danach prüft das Skript, dass kein Container mit dem Label übrig ist.
11. **Ausgabe:** RPO, RTO und Dauer je Phase (Download, Rollen, Daten, `catalog-load`), Zählung, Ergebnis von `pg_amcheck`; Herzschlag `monitoring/restore_test_heartbeat_url` nach N6.

**RTO** hier ist die Zeit der Datenbank. Zur Wiederherstellung nach Totalverlust gehören dazu: Server, `setup.sh`, Secrets, Deploy (`docs/betrieb.md` §6), geschätzt [A] 2–4 Stunden aktive Arbeit, plus Lieferung des Servers.

`earthx-backup restore [<zeitpunkt>]` (nur von Hand, Totalverlust): Schritte 4, 6 und 7 gegen den Container `postgres` der Plattform, der nach §6 Schritt 5 allein läuft. Verweigert, wenn in `POSTGRES_DB` schon eine Tabelle außerhalb der Systemschemas liegt oder ein anderer Dienst des Projekts läuft; dann nichts geändert. Danach Deploy nach M6-07 (`pgstac-migrate`, `catalog-load`).

## 5. Neue Secrets und Einstellungen

| # | Secret | Datei unter `EARTHX_SECRETS_DIR` | Form (geprüft in `check-secrets.sh`) |
|---|---|---|---|
| S6 | Schlüssel der Application bei Scaleway | `backup/s3_access_key`, `backup/s3_secret_key` | Zugriffsschlüssel `SCW` + 17 Zeichen `[A-Z0-9]`, geheimer Schlüssel UUID [S, Form der Scaleway-Schlüssel]; verschieden von allen Schlüsseln von Hetzner |
| S7 | age-Schlüssel | `backup/age_recipient`, `backup/age_identity` | Empfänger eine Zeile `age1…`; Identität eine oder mehrere Zeilen `AGE-SECRET-KEY-1…` (die alte bleibt nach einer Rotation 30 Tage darin, `docs/betrieb.md` §9.3), Kommentare `#` erlaubt |
| S16 (neu) | Herzschlag der Sicherung | `monitoring/backup_heartbeat_url` | Datei muss da sein; leer = aus, sonst eine Zeile `https://…` |
| S17 (neu, N6) | Herzschlag des Restore-Tests | `monitoring/restore_test_heartbeat_url` | wie S16 |

S9 („Token bzw. Adressen der Herzschläge“, M6-09) bleibt für die übrigen Herzschläge; S16 und S17 sind die beiden der Sicherung, damit M6-08 sie prüfen kann, ohne die Dateien von M6-09 vorwegzunehmen.

**Einstellungen** (nicht geheim, in `compose.env` und `.env.prod.example`): `EARTHX_BACKUP_BUCKET`, `EARTHX_BACKUP_REGION` (`fr-par` oder `nl-ams`, N3; daraus der Endpunkt `https://s3.<region>.scw.cloud`).

**`check-secrets.sh`:** neue Liste `HOST_FILES` neben `SECRET_FILES` (die Dateien, die nicht Compose einbindet, sondern Prozesse auf dem Rechner lesen), eine Liste der Dateien, die leer sein dürfen, und die beiden Einstellungen in einer Liste `HOST_SETTINGS`. Der Gleichlauf-Test `SECRET_FILES` = `secrets:` von `compose.prod.yaml` bleibt unverändert grün. Die Identität bleibt im Skript in bash (Regel aus M6-06: kein Wert an ein anderes Programm); den Abgleich Empfänger ↔ Identität macht die Vorprüfung der Sicherung mit `age-keygen -y`, das die Datei selbst liest. Weil `release.sh` `check-secrets.sh` vor jedem Start aufruft, gehören Schlüssel und age-Paar ab dem Merge von PR 1 zu den Voraussetzungen eines Deploys; in `docs/betrieb.md` §10 stehen sie darum vor dem ersten Deploy.

## 6. Werkzeug für S3 (N2)

**Vorschlag: `rclone` aus Ubuntus Paketquelle** (24.04: 1.60.1 [P\*, packages.ubuntu.com]), installiert in `setup.sh` Schritt 2.

- Beim einzelnen PUT einer lokalen Datei setzt es `Content-MD5` [P\*, Quelltext `backend/s3/s3.go` v1.60.1]. AWS verlangt bei Object Lock eine Prüfsumme je PUT; ob Scaleway das auch tut, sagt die Doku nicht [P\*, offen]. Mit Teilen ≤ 4 GiB (§3 Schritt 5) bleibt jeder Upload ein einzelner PUT, also gibt es keinen abgebrochenen Multipart-Upload, den der Schlüssel aufräumen müsste (dafür bräuchte er `AbortMultipartUpload`, das bei Scaleway zum Set „Löschen“ gehört [P\*]).
- Konfiguration nur über Umgebungsvariablen des einen Aufrufs (`RCLONE_CONFIG_…`), Schlüssel aus den Dateien gelesen; `--s3-no-check-bucket`, damit es nie einen Bucket anlegen will.
- AWS CLI gibt es in 24.04 nicht als Paket [P\*]; ab v2.23 schickt sie CRC-Prüfsummen, die Scaleway laut Status-Meldung nicht annahm [S]. s3cmd 2.4.0 setzt beim PUT kein `Content-MD5` [P\*].

## 7. Bucket, Schlüssel und Rechte bei Scaleway (N1, N3)

Belege: Scaleway-Doku im Quelltext (`scaleway/docs-content`, Seiten zu Object Lock vom 21.05.2026, Bucket Policies vom 30.07.2025 und 03.11.2026, Permission Sets, Lifecycle vom 03.11.2026, API-Schlüssel, 2FA) [P\*].

- **Object Lock:** COMPLIANCE wird unterstützt; dann kann niemand vor Ablauf löschen, auch nicht der Besitzer [P\*]. Nur mit Versionierung, die sich danach nicht mehr abschalten lässt [P\*]. Aktivieren beim Anlegen des Buckets; die **Standard-Aufbewahrung** (COMPLIANCE, 30 Tage) lässt sich derzeit nur über die S3-API setzen, nicht in der Console [P\*]. Ob der Support von Scaleway löschen kann, steht nicht in der Doku (O-S1).
- **Rechte:** IAM-Rechte gelten je Projekt, nicht je Bucket. Das Set `ObjectStorageObjectsWrite` enthält `PutObjectRetention` und `PutBucketObjectLockConfiguration`, `ObjectStorageObjectsDelete` enthält `DeleteObject`, `DeleteObjectVersion`, `AbortMultipartUpload` [P\*]. Bucket Policies (Version `2023-04-17`) erlauben nur; „Deny statements are therefore useless“; sobald eine Policy da ist, hat nur Zugriff, wer darin steht, auch der Besitzer muss eingetragen sein, behält aber immer das Recht, die Policy zu ändern [P\*].
- **Daraus der Vorschlag (N1 = 1):** eigenes Projekt nur für die Sicherung; Application `earthx-backup` ohne Permission Set; Bucket Policy: Application nur `s3:PutObject`, `s3:GetObject` auf `<bucket>/*` und `s3:ListBucket` auf `<bucket>`; Otto als Benutzer mit `s3:*`. Bucket, Lock und Lifecycle ändert nur Otto, mit einem eigenen Schlüssel mit Ablauf nach einem Tag. API-Schlüssel der Application ohne Ablauf, Rotation jährlich (`adr/0042` §6.3), weil ein Ablauf die Sicherung still beenden würde; Scaleway kann Ablaufdaten erzwingen, aber nicht nachträglich ändern [P\*].
- **Lifecycle:** Regel 1 `Expiration` nach 31 Tagen (bei Versionierung entsteht nur eine Löschmarke), Regel 2 `NoncurrentVersionExpiration` nach 1 Tag, Regel 3 `ExpiredObjectDeleteMarker`; alle mit Prefix `earthx/` [P\*]. Wie Scaleway eine noch gesperrte Version behandelt, steht nicht in der Doku (O-S2); nach S3 bleibt sie bis zum Ablauf der Sperre [S]. Der Restore-Test meldet das Alter des ältesten Objekts (§4 Schritt 3).
- **Proben beim Anlegen** (Otto, `docs/betrieb.md` §10, mit dem Schlüssel der Application): PUT einer Probedatei geht; GET und LIST gehen; DELETE der Version, `PutObjectRetention` mit kürzerer Frist, `PutObjectLockConfiguration` und `PutBucketLifecycleConfiguration` werden abgelehnt; mit Ottos eigenem Schlüssel wird DELETE der Version wegen COMPLIANCE abgelehnt. Ein Fehlschlag einer Probe heißt: kein Go-Live der Sicherung, Rückmeldung an diese Sitzung. Gibt die Bucket Policy der Application ohne IAM-Set gar keinen Zugriff, ist der Ersatz `ObjectStorageObjectsRead` plus `ObjectStorageObjectsWrite` mit derselben Policy; ob die Policy dann `PutObjectRetention` sperrt, zeigt dieselbe Probe.
- **Konto:** eigenes Scaleway-Konto, nie über das Hetzner-Konto erreichbar (S13); 2FA (TOTP oder Passkey) für den Besitzer [P\*], Wiederherstellungscodes nach S14. Die Application kommt nicht in die Console [P\*].

**Offen, nur mit Konto prüfbar:** O-S1 Löschen durch den Support in COMPLIANCE; O-S2 Lifecycle gegen laufende Sperre; O-S3 ob ein PUT ohne `Content-MD5` abgelehnt wird (für rclone ohne Belang, es schickt ihn); O-S4 Preis netto und Mindestdauer (§8).

## 8. Kosten (N3)

Preise bei Scaleway [S, Suchtreffer der Preisseite, Ergebnisse widersprüchlich; Seite selbst aus der Sitzung nicht erreichbar]: Standard Multi-AZ 0,01606 €/GB im Monat, One Zone 0,00803 €/GB, Ausgang 75 GB im Monat frei, Anfragen frei; ältere Treffer nennen 0,0146 bzw. 0,012 €/GB. Netto oder brutto und eine Mindestdauer: nicht geklärt (O-S4).

Größe je Nacht [A, nach M6-07 §3.4a]: anfangs unter 1 GB, bei 10⁶ gelisteten Einträgen 3–6 GB. Im Bucket liegen rund 32 Sätze (30 Tage Sperre plus 1–2 Tage Lifecycle).

| Dump je Nacht | im Bucket | Multi-AZ | One Zone |
|---|---|---|---|
| 1 GB | ~32 GB | ~0,51 € | ~0,26 € |
| 3 GB | ~96 GB | ~1,54 € | ~0,77 € |
| 6 GB | ~192 GB | ~3,08 € | ~1,54 € |

Der monatliche Restore-Test lädt einen Satz (≤ 6 GB) und bleibt in der Freimenge. `adr/0042` §11 rechnete ~1,50 €; das passt für ~3 GB je Nacht.

## 9. Tests

**In der CI (pytest, ohne Server, ohne Scaleway, ohne Docker), neue Datei `backend/tests/test_deploy_backup.py`:** Attrappen als Skripte in einem `PATH`-Verzeichnis des Tests: `docker` (Postgres-Container, `psql` mit Schnappschuss, `pg_dump`, `pg_restore`, `pg_amcheck`, Wegwerf-Container, Netz), `rclone` (Bucket als Verzeichnis, mit Zähler der Aufrufe und ohne Löschbefehl), `age`/`age-keygen` (umkehrbar, mit falscher Identität scheitert es), `curl` (schreibt den Aufruf mit). Die Sperre ist eine Datei in `tmp_path`.

| Fall | erwartet |
|---|---|
| alles gut | Satz mit vier Objekten, Manifest zuletzt; Herzschlag genau einmal; Ausgabe nur Zahlen und feste Wörter |
| Herzschlag-Datei leer | kein `curl`, Exit 0 |
| `pg_dump` scheitert, `age` scheitert, Upload scheitert, `pg_restore --list` scheitert | Exit ≠ 0, kein Manifest im Bucket, kein Herzschlag, Arbeitsverzeichnis leer |
| Identität passt nicht zum Empfänger | Abbruch vor dem Dump |
| Secret fehlt, Einstellung fehlt, Container läuft nicht, zu wenig Platz | Abbruch mit Meldung, nichts hochgeladen |
| Sperre exklusiv gehalten (Deploy, Neustart) | wartet bis zur Frist, dann Abbruch ohne Upload |
| während der Sicherung | `flock -n -x` (Neustart) scheitert, ab Ende geht es |
| Dump > 4 GiB (kleiner Grenzwert im Test) | mehrere Teile, Restore setzt sie in Reihenfolge zusammen |
| kein Wert in der Ausgabe | weder Schlüssel, Identität noch Herzschlag-URL in stdout/stderr, auch nicht in Befehlszeilen der Attrappen |
| keine Löschung | die Attrappe `rclone` sieht nie `delete`, `purge`, `deletefile`, `rmdir`, `sync`, `move` |
| Restore-Test gut | RPO, RTO und Phasen ausgegeben, Zählung gleich, Container und Netz entfernt |
| Restore-Test: Zählung weicht ab, Tabelle fehlt, `pg_amcheck` meldet Fehler, Prüfsummen aus, `catalog-load` scheitert, Satz ohne Manifest | Exit ≠ 0, Container und Netz trotzdem entfernt, kein Herzschlag; ein Satz ohne Manifest wird übersprungen |
| `restore` gegen eine Datenbank mit Tabellen, oder `api` läuft | verweigert, nichts geändert |
| falsche Argumente | Exit 2 |
| `check-secrets.sh` | je neue Datei: fehlt, leer (wo nicht erlaubt), zu offen, falsche Form, Platzhalter, S6 gleich einem Hetzner-Schlüssel; Herzschlag leer erlaubt, `http://` abgelehnt |
| Gleichlauf | `setup.sh` installiert jede Unit unter `deploy/systemd/earthx-backup*`, `earthx-restore-test*`; `.env.prod.example` nennt die neuen Einstellungen; shellcheck (wenn da), `bash -n`, kein Host und keine Adresse in den neuen Dateien |

**In der Sitzung [M], vor PR 2:** derselbe Weg mit echtem `pg_dump`, `pg_restore`, `pg_amcheck` und `age` gegen den Postgres 16 der Sitzung (mit pgstac), in einen zweiten Cluster mit `initdb --data-checksums`; Ergebnis im Plan. Das beantwortet O8 (Partitionen von pgstac, Rollen, `search_path`) so weit, wie es die Sitzung zeigt.

**Bei Otto, `local-check`-Block (PR 2, Name `m6-08-rundlauf`):** echter Durchlauf Dump → Verschlüsseln → Einspielen → Zählen → `pg_amcheck` gegen Ottos lokale Datenbank, mit dem Image des lokalen Dienstes `postgres` über `docker compose run --rm --no-deps`, kein `up`. Der Container liest die laufende Datenbank über das Compose-Netz (`PGHOST=postgres`, nur lesend: Schnappschuss `READ ONLY`, `pg_dump`) und legt die Kopie in einem eigenen Cluster unter `/tmp` im Container an (`PGDATA` zeigt nie auf das Volume des Dienstes); `age` holt der Container aus den Paketquellen von Debian. Die Schritte im Container sind dieselbe Datei, die auf dem Server im Container läuft. Ausgabe nur Zahlen: Tabellen, Zeilen, Abweichungen, Größe, Dauer je Schritt, Ergebnis von `pg_amcheck`. Der Block kommt mit PR 2; Aufruf dann `scripts/local-check.ps1 -Pr <n> -Name m6-08-rundlauf`.

**Läufe vor „fertig“:** `backend/tests/test_deploy_backup.py`, `test_deploy_check_secrets.py`, `test_deploy_setup.py`, `backend/tests/compose/`, `test_module_boundaries.py`, `test_plans_layout.py`, `test_decision_log_format.py`, `ruff check backend`, `lint-imports`. Kein Frontend, also keine Typprüfung, kein Lint des Frontends, keine Browser-Checks.

## 10. Nebenläufigkeit mit M6-07

- **`release.sh` und `.github/` bleiben unberührt.** `release.sh` nimmt die gemeinsame Sperre schon exklusiv für die ganze Dauer und wartet bis 30 min [P, Branch von M6-07]; Sicherung und Restore-Test halten sie, also läuft ein Deploy nie in sie hinein. Belegt ein Deploy die Sperre, wartet die Sicherung (N4).
- **Dump-Funktion:** `release.sh` hat eine eigene `dump()` mit `dc exec -T postgres pg_dump -Fc` (lokal, ohne Upload). Eine gemeinsame Funktion ginge nur mit einer Änderung an `release.sh`; darum nicht. **Folge (für nach dem Merge beider):** `release.sh` könnte vor einer Migration `earthx-backup backup` aufrufen statt selbst zu dumpen; dann läge auch der Dump vor einer Migration verschlüsselt außer Haus. Vermerk im M6-Plan, Entscheidung später.
- **Compose ohne `current.env`:** Die Sicherung findet die Container über die Labels von Compose und nimmt die Images aus den laufenden Containern, nicht aus `compose.env` und `current.env` (M6-07, M3 = 1). So hängt sie nicht daran, wie M6-07 die Fassung speichert.
- **`setup.sh`:** M6-07 ändert Schritt 3, 4, 12 und den Kopf. M6-08 ändert nur die Paketzeile in Schritt 2 (`rclone`) und hängt in Schritt 8 (dort liegen Sperre und Neustart-Timer) die Units an; keine neue Schrittnummer, kein neues Verzeichnis in Schritt 12.
- **`docs/betrieb.md`:** M6-07 schreibt §4.1 und hängt §10.1 an. M6-08 ändert in §1 zwei Tabellenzeilen, in §6 Schritt 5, in §9.1 bis §9.5 die Zeilen S6, S7, S16, S17, und hängt §10.2 (Go-Live Sicherung) und §11 (Sicherung im Betrieb) an. Beim Zusammenführen stoßen nur die angehängten Abschnitte aneinander.

## 11. Fragen an Otto

**N1 — Rechte des Scaleway-Schlüssels?** (§7)
1. Eigenes Projekt; Application ohne IAM-Set; Bucket Policy erlaubt ihr nur `PutObject`, `GetObject`, `ListBucket`; Otto mit `s3:*` in der Policy; Lock und Lifecycle nur mit Ottos kurzlebigem Schlüssel; Proben beim Anlegen, sonst Ersatz mit IAM-Sets wie in §7 **(Empfehlung)**
2. Zwei Applications: eine nur `PutObject` (Sicherung), eine nur `GetObject`/`ListBucket` (Restore-Test). Beide Schlüssel lägen auf dem Server, darum kaum Gewinn
3. IAM-Sets `ObjectsRead` und `ObjectsWrite` ohne Bucket Policy: einfacher, aber der Schlüssel könnte die Standard-Aufbewahrung künftiger Objekte verkürzen

**N2 — Werkzeug für S3?** (§6)
1. `rclone` aus Ubuntus Paketquelle, Dateien ≤ 4 GiB je PUT mit `Content-MD5` **(Empfehlung)**
2. AWS CLI v2 als Container per Digest, mit `request_checksum_calculation=when_required`
3. `curl --aws-sigv4` ohne weiteres Paket; Liste und Teile selbst gebaut

**N3 — Region und Speicherklasse?** (§8)
1. `fr-par`, Standard Multi-AZ: drei Zonen, ~0,50–3 € je Monat **(Empfehlung)**
2. `fr-par` oder `nl-ams`, One Zone: halber Preis, eine Zone
3. `nl-ams`, Multi-AZ

**N4 — Sicherung und Harvest-Lauf gleichzeitig?** Der Auftrag sagt „Neustart, Harvest und Deploy laufen nicht gleichzeitig“; J3 hat die Sperre geteilt gemacht, „damit Harvest-Lauf und Sicherung einander nicht blockieren“ (`m6-05-server-einrichten.md` §3.6).
1. **Geteilt wie J3:** Neustart und Deploy nie während der Sicherung (beide nehmen die Sperre exklusiv); ein Harvest-Lauf darf parallel laufen. Der Dump liest einen festen Schnappschuss, die Zählung im Manifest gehört zu genau diesem Stand; ein Harvest, der Tage läuft (Erstbefüllung, F14), verhindert keine Sicherung. Die Sicherung wartet bis 2 h auf einen Deploy **(Empfehlung)**
2. **Exklusiv mit Wartezeit** (wie `release.sh`): nichts läuft parallel. Dauert ein Harvest-Lauf länger als die Wartezeit (z. B. 6 h), fällt die Sicherung dieser Nacht aus und M6-09 alarmiert nach 26 h
3. Harvest-Lauf und Sicherung als ein Ablauf: M6-10 ruft nach dem Lauf die Sicherung auf; geteilt gegen Neustart und Deploy

**N5 — Zeiten?** (alles UTC, Neustart-Fenster 04:00)
1. Sicherung täglich 01:15, nach einem Ausfall beim Start nachgeholt (`Persistent=true`); Restore-Test am ersten Sonntag im Monat 05:15 **(Empfehlung)**
2. Sicherung 02:15, Restore-Test am 1. des Monats 05:15
3. Andere Zeiten (bitte nennen; M6-10 legt die Zeit des Harvest-Laufs fest)

**N6 — Eigener Herzschlag für den Restore-Test?**
1. Ja, S17 `monitoring/restore_test_heartbeat_url`, leer = aus; M6-09 kann dann alarmieren, wenn der Test über 35 Tage ausbleibt **(Empfehlung)**
2. Nein, der Restore-Test meldet nur ins Journal

**N7 — Zuschnitt?**
1. Zwei PRs: PR 1 Sicherung (Skript, Units, `setup.sh`, `check-secrets.sh`, Handbuch §10.2, §11), PR 2 Restore-Test, `restore` und `local-check`-Block; geschätzt je ~350–450 Zeilen Code ohne Tests [A] **(Empfehlung)**
2. Ein PR mit getrennten Commits (~800 Zeilen Code ohne Tests)

## 12. Reihenfolge

1. Dieser Plan im Draft-PR, Fragen N1–N7.
2. Nach den Antworten: PR 1 (Sicherung, Secrets, Units, Handbuch), Läufe nach §9.
3. PR 2 (Restore-Test, Wiederherstellung, Sitzungslauf [M], `local-check`-Block), Läufe nach §9.
4. Nachträge: `adr/0042` §6.4 (Werkzeug, Rechte, Region), M6-Plan §5 M6-08 und §11 O8, Log-Zeile mit den Antworten.

## 13. Quellen

**Im Repo (P):** wie unter „Grundlage“; Branch `claude/m6-07-deploy` (`deploy/release.sh`, `docs/plans/m6/m6-07-deployment.md` §3.3, §3.4a, M4, M5), gelesen am 01.12.2026.

**P\* (Quelltext der Scaleway-Doku, `https://github.com/scaleway/docs-content`, Pfad `pages/…`, gelesen 01.12.2026):** `object-storage/data-protection/object-lock.mdx` (validiert 21.05.2026), `…/versioning.mdx`, `object-storage/access-control/bucket-policies.mdx` (30.07.2025), `…/bucket-policy-examples.mdx` (03.11.2026), `…/s3-iam-permissions-equivalence.mdx`, `…/understanding-access-control.mdx` (03.11.2026), `object-storage/storage-classes/lifecycle-rules-reference.mdx`, `…/lifecycle-rules.mdx` (03.11.2026), `object-storage/objects/checksums.mdx`, `object-storage/troubleshooting/deletion-and-billing.mdx` (13.10.2026), `object-storage/faq.mdx`, `account/login-credentials/use-2fa.mdx`, `iam/principals/users-groups-and-applications.mdx`, `iam/credentials/create-api-keys.mdx`, `iam/credentials/set-credentials-maximum-duration.mdx`.

**P\* (Pakete und Quelltext):** `https://packages.ubuntu.com/noble/rclone`, `…/noble/s3cmd`, Suche `awscli` in noble; `https://raw.githubusercontent.com/rclone/rclone/v1.60.1/backend/s3/s3.go`; `https://raw.githubusercontent.com/s3tools/s3cmd/v2.4.0/S3/S3.py`.

**S:** `https://www.scaleway.com/en/pricing/storage/` und Sprachfassungen (Preise), `https://www.scaleway.com/en/docs/object-storage/concepts/` (Endpunkte, Regionen), `https://status.scaleway.com/incidents/pfxfkq48n8q6` (AWS CLI ≥ 2.23), `https://docs.aws.amazon.com/sdkref/latest/guide/feature-dataintegrity.md`; age: Authentifizierung je Block (Vorwissen).
