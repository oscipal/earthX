# M6-08 — Sicherung und Wiederherstellung

**Stand:** 02.12.2026, **Fassung 6, fertig** (Antworten Otto N1–N7, §11a; PR 1 und PR 2 gebaut; `local-check` bei Otto: erster Lauf Platte §4b, zweiter `/dev/shm` §4c, dritter grün §4d; Kosten mit Ottos Zahlen bestätigt §8). **Aufgabe:** M6-08 laut `docs/plans/m6/m6-server-und-konten.md` §5. **Stufe B**, zwei Draft-PRs (N7 = 1): PR 1 Sicherung ([#491](https://github.com/oscipal/earthX/pull/491)), PR 2 Restore-Test und Wiederherstellung ([#492](https://github.com/oscipal/earthX/pull/492)).

**Grundlage:** `adr/0042` §5.3 (G4), §6.3 (K3), §6.4 (F9, G2), §13a; `adr/0033` §14 (Nachtrag M6-02); M6-Plan §4.4, §5 (M6-08, Nachtrag J3), §11 (O8); `docs/plans/m6/m6-05-server-einrichten.md` §3.6 (gemeinsame Sperre); `docs/plans/m6/m6-06-secrets.md` §3 (S6, S7), §5; `compose.prod.yaml`; `deploy/setup.sh`, `deploy/check-secrets.sh`, `deploy/firewall/`; `docs/betrieb.md` §6, §9, §10; `docs/lokale-pruefung.md`. Gelesen, nicht geändert: Draft-PRs von M6-07 ([#488](https://github.com/oscipal/earthX/pull/488), [#490](https://github.com/oscipal/earthX/pull/490)) mit `deploy/release.sh` und `docs/plans/m6/m6-07-deployment.md` (Stand 01.12.2026).

**In PR 1:** dieser Plan; `deploy/backup/earthx-backup.sh`, `deploy/backup/pg-steps.sh`, `deploy/backup/probe-bucket.sh`; `deploy/systemd/earthx-backup.{service,timer}`; `deploy/setup.sh` (Paket `rclone`, Units in Schritt 8); `deploy/check-secrets.sh` (`HOST_FILES`, `HOST_SETTINGS`); `.env.prod.example`; Tests (`backend/tests/test_deploy_backup.py`, `test_deploy_check_secrets.py`, `test_deploy_setup.py`); `docs/betrieb.md` §1, §6, §9, §10.2, §11; Nachträge in `adr/0042` §6.4 und im M6-Plan §5, §11; Zeilen im Entscheidungslog.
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
7. **Kosten** bei Scaleway, mit Ottos Datenbank gemessen (`local-check`): heute rund 0,56 € je Monat vor Steuern (Dump 1,19 GB je Nacht), bis rund 2 € bei 15 GB Datenbank (§8). **Erster Messwert RTO** (lokal, 4,2 GB): rund 9 Minuten für Dump und Einspielen, Zählung und `pg_amcheck` (§4d).
8. **Befund [M]:** `pg_restore` setzt `search_path` leer; ein Dump mit pgstac geht damit nur durch einen Nebeneffekt von `postgis_topology` durch, ohne es scheitert er. Der Weg über SQL mit gesetztem `search_path` geht immer (§3a). Das betrifft auch den lokalen Dump vor Migrationen aus M6-07 (§10).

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

## 3a. Befund: Dump und Einspielen mit pgstac [M]

Gemessen am 01.12.2026 in der Sitzung mit Postgres 16.15, PostGIS 3.4.2, pgstac 0.9.12 (`pypgstac migrate`), echtem `age` 1.1 und `earthx-backup backup` (nur `docker` durch einen lokalen Aufruf und der Upload durch ein Verzeichnis ersetzt). Probedaten synthetisch: eine Collection mit 400 Items in 14 Monats-Partitionen (`partition_trunc = month`, zwei Ebenen) und eine Tabelle mit 50 000 Zeilen; während der Sicherung schrieb ein zweiter Prozess 40 × 1000 Zeilen in dieselbe Tabelle.

| Schritt | Ergebnis |
|---|---|
| Sicherung | Exit 0; 31 Tabellen, 102 959 Zeilen im Manifest; der Dump liest den Schnappschuss der Zählung |
| Prüfung vor dem Upload, erste Fassung | **scheiterte** ab ~1,5 MB: `pg_restore --list` liest nur das Inhaltsverzeichnis, `age` starb an SIGPIPE. Behoben: der Schritt liest den Rest mit (`pg-steps.sh toc`); Test mit 5 MB |
| `pg_restore --clean --if-exists --create` in einen neuen Cluster mit `--data-checksums` | **scheitert**: `function st_makeenvelope(…) does not exist` beim Anlegen von `pgstac.collections`. Der Dump setzt beim Einspielen `search_path` leer; die generierte Spalte `geometry` ruft `pgstac.collection_geom`, die PostGIS ohne Schema aufruft |
| `pg_restore -f -` (SQL), darin die Zeile `SELECT pg_catalog.set_config('search_path', '', false);` durch `'pgstac, public'` ersetzt, dann `psql -v ON_ERROR_STOP=1` | geht; 0,6 s |
| Zählung der Kopie gegen das Manifest | **gleich**: 31 Tabellen, 102 959 Zeilen, obwohl die Quelle inzwischen weitergeschrieben hatte (Schnappschuss) |
| `pg_amcheck --install-missing --heapallindexed` | Exit 0 |
| `SHOW data_checksums` in der Kopie | `on` |
| `search_path` der Rollen `pgstac_*` | in Quelle und Kopie `pgstac, public` (aus `pg_dumpall --globals-only`) |
| Indizes in `pgstac`, Suche über pgstac (`search`, Collection mit 400 Items) | 65 und 400 in Quelle und Kopie |

**Nachtrag 02.12.2026 (Eingrenzung [M]):** Der Fehler hängt nicht an der Fassung, sondern an `postgis_topology`. Das Image `postgis/postgis` legt beim ersten Start in `POSTGRES_DB` auch `postgis_topology` an; dessen Installationsskript stellt beim Einspielen den `search_path` der Sitzung auf `"$user", public, topology` zurück, und weil die Erweiterung im Dump vor pgstac steht, findet `collection_geom` danach PostGIS. Gemessen im Image der Plattform (PostgreSQL 16.16, PostGIS 3.7.0): `pg_restore` direkt, mit und ohne `--create`, geht bei einer Datenbank mit `postgis_topology`. Dieselbe Datenbank nach `DROP EXTENSION postgis_topology` scheitert genauso wie oben. Die Probedatenbank der Sitzung hatte kein `postgis_topology`. Die Plattform und Ottos lokale Datenbank haben es, dort ginge `pg_restore` allein heute also durch, aber nur durch diesen Nebeneffekt. Der Weg über SQL mit gesetztem `search_path` hängt nicht daran und bleibt.

**Rückweg von M6-07 mit dem neuen Befehl [M]** (`docs/betrieb.md` §4.1, Stufe 3; 02.12.2026): Im Image der Plattform lag eine gefüllte Datenbank mit pgstac, einer Collection, 60 000 Vektoren mit HNSW-Index und `ALTER DATABASE … SET search_path`. Der Dump entstand wie in `release.sh` (`pg_dump -Fc`), danach wurden 59 900 Zeilen gelöscht. `pg-steps.sh restore` über die bestehende Datenbank: Exit 0 in 7 s; danach 60 000 Zeilen, die Collection, der HNSW-Index und die Einstellung der Datenbank wieder da.

**Folgen:** PR 2 spielt über das SQL ein, ersetzt die Zeile nur vor den ersten Daten (sie steht dort zweimal: am Anfang und nach `\connect`) und prüft, dass sie ersetzt wurde. Ein Satz Rollen braucht beim Ziel nur das Weglassen von `CREATE ROLE <POSTGRES_USER>;`. Das beantwortet O8 (M6-Plan §11) für pgstac 0.9.12; der `local-check` mit Ottos Datenbank prüft es mit echten Daten nach.

## 4. Restore-Test und Wiederherstellung (PR 2)

**In PR 2:** `deploy/backup/earthx-backup.sh` (`restore-test`, `restore`), `deploy/backup/pg-steps.sh` (`count`, `restore-globals`, `restore`, `check`, `empty`, `roundtrip`, `compare`), `deploy/systemd/earthx-restore-test.{service,timer}`, `deploy/setup.sh` (Units), Tests, `docs/betrieb.md` §1, §12.3, §12.4, dieser Plan (§4a, §9).

`earthx-backup restore-test` (monatlich, Timer):

1. Vorprüfung wie oben; freier Platz für Download + Kopie (Größe der Datenbank × 2 + Satz) [A].
2. Sperre geteilt (wie die Sicherung): kein Neustart, kein Deploy mittendrin.
3. **RPO:** Liste des Buckets (`ListBucket`), vollständige Sätze der letzten 31 Tage. Ausgegeben: Alter des neuesten Satzes in Stunden und die größte Lücke zwischen zwei Sätzen bzw. bis jetzt. Dazu das Alter des ältesten Objekts: über 33 Tage heißt, der Lifecycle löscht nicht (offener Punkt O-S2, §7).
4. **RTO beginnt:** neuesten vollständigen Satz holen (`GetObject`).
5. **Wegwerf-Container:** `docker network create --internal`, dann `docker run -d` aus dem Image des laufenden `postgres` (gleiche Fassung von PostGIS, pgvector und pgstac-Schema; M6-Plan §4.4 „Extensions müssen auf dem Ziel in gleicher Fassung da sein“), mit `--data-checksums` wie in Produktion, `POSTGRES_HOST_AUTH_METHOD=trust` (nur im internen Netz, kein Passwort nötig), Grenzen 8 GB und 4 Threads, Label `earthx.restore-test`. Daten in einem anonymen Volume, das `docker rm -v` mit entfernt.
6. **Einspielen** genau wie beim Totalverlust: Rollen über `psql -v ON_ERROR_STOP=1` (die Zeile `CREATE ROLE <POSTGRES_USER>` entfällt, die Rolle legt das Image an), dann `age -d` → `pg_restore -f - --clean --if-exists --create` → `search_path` gesetzt (§3a) → `psql -v ON_ERROR_STOP=1 -d postgres`. `--create` bringt die Einstellungen der Datenbank mit (`ALTER DATABASE … SET`; M6-Plan §4.4); ein Strom, also nie parallel (paralleles Einspielen partitionierter Tabellen kann scheitern; O8). Nie entschlüsselt auf der Platte.
7. **Zählen** in der Kopie mit derselben Abfrage wie Schritt 3 der Sicherung, Vergleich mit dem Manifest: jede Tabelle gleich, keine fehlt, keine zu viel. Ausgabe nur Zahlen (Tabellen, Zeilen, Abweichungen).
8. **`pg_amcheck`** (`--install-missing`, Heap und B-Tree; G4) und `SHOW data_checksums` = `on` in der Kopie. Grenze [A]: Die Indizes der Kopie sind beim Einspielen neu gebaut; `pg_amcheck` prüft also Heap und Neubau, nicht die Indizes der Produktion (`adr/0042` §5.3).
9. **`catalog-load`** mit dem Image des laufenden `api` (Stufe `search`) gegen die Kopie, im internen Netz, `EARTHX_PROFILE=cloud`. Seine Ausgabe geht in eine Arbeitsdatei; ausgegeben werden nur Exit-Code und Dauer. **RTO endet** hier.
10. **Aufräumen** über `trap`, auch nach Fehler: Container mit Volume, Netz, Arbeitsverzeichnis; danach prüft das Skript, dass kein Container mit dem Label übrig ist.
11. **Ausgabe:** RPO, RTO und Dauer je Phase (Download, Rollen, Daten, `catalog-load`), Zählung, Ergebnis von `pg_amcheck`; Herzschlag `monitoring/restore_test_heartbeat_url` nach N6.

**RTO** hier ist die Zeit der Datenbank. Zur Wiederherstellung nach Totalverlust gehören dazu: Server, `setup.sh`, Secrets, Deploy (`docs/betrieb.md` §6), geschätzt [A] 2–4 Stunden aktive Arbeit, plus Lieferung des Servers.

`earthx-backup restore [<zeitpunkt>]` (nur von Hand, Totalverlust): Schritte 4, 6 und 7 gegen den Container `postgres` der Plattform, der nach §6 Schritt 5 allein läuft. Verweigert, wenn in `POSTGRES_DB` schon eine Tabelle außerhalb der Systemschemas liegt oder ein anderer Dienst des Projekts läuft; dann nichts geändert. Danach Deploy nach M6-07 (`pgstac-migrate`, `catalog-load`).

## 4a. Befund PR 2 [M]

**Rundlauf** (`pg-steps.sh roundtrip`, derselbe Code wie im `local-check`) in der Sitzung gegen die Probedatenbank aus §3a: 31 Tabellen, 138 960 Zeilen, `differences 0`, `amcheck ok`, `checksums on`, 2 s. Dabei gefunden und behoben:

- **`GRANT … GRANTED BY postgres` scheitert** mit SQLSTATE 42501 („permission denied to grant privileges as role postgres“), wenn der Bootstrap-Superuser der Quelle im Ziel nicht der Bootstrap-Superuser ist (PostgreSQL 16). Auf dem Server ist es derselbe (`POSTGRES_USER`), in der Sitzung nicht. `restore-globals` lässt `GRANTED BY` weg; dann gewährt der Superuser, der einspielt.
- **Ein Fehler beim Einspielen ging durch:** `( … ) || …` hebt in bash `set -e` im Block auf. Jetzt je Schritt ein `if !`; Gegenprobe im Test.

**Mit echtem Docker 29.9.3** (Images von Docker Hub nur teilweise erreichbar, 429): „Produktion“ als Container aus `postgis/postgis:16-3.7` plus pgvector 0.8.7 der Sitzung, mit den Labels von Compose, `pypgstac migrate` und echtem `catalog-load` (72 Tabellen, darunter 14 Partitionen von pgstac, 63 717 Zeilen); der Bucket ein Verzeichnis über rclones Backend `alias`; für `catalog-load` im Wegwerf-Netz ein Stand-in, das die Kopie über das interne Netz liest (die Images `app`/`search` ließen sich ohne Docker Hub nicht bauen).

| Lauf | Ergebnis |
|---|---|
| `backup` | Exit 0; 3,2 MB in drei Objekten, 789 Einträge im Inhaltsverzeichnis |
| `restore-test` | Exit 0 in 7 s; RPO 0 h; Wegwerf-Container aus demselben Image im internen Netz, `differences 0`, `amcheck ok`, `checksums on`, Stand-in erreicht die Kopie; RTO 5 s; danach kein Container, kein Netz, kein Volume übrig (Zahl der Volumes vor und nach gleich) |
| `restore` mit laufendem `api` | verweigert, nichts geändert |
| `restore` in die gefüllte Datenbank | verweigert („holds 71 table(s)“: ohne `spatial_ref_sys`, die PostGIS gehört) |
| `restore` in einen neuen, leeren Container | Exit 0; `differences 0`. Danach echt `pypgstac migrate` und `catalog-load` gegen die Wiederherstellung: Exit 0; `data_checksums` `on`, 400 Items, `search_path` der Rollen `pgstac_*`, Suche über pgstac 400 Treffer |

Nicht in der Sitzung: echtes `catalog-load` im Image `search` im Wegwerf-Netz, echtes Scaleway, die Größe von Ottos Daten. Das zeigen der `local-check` (Daten) und der erste Restore-Test auf dem Server (`docs/betrieb.md` §10.3 Schritt 10, §12.3).

## 4b. Befund `local-check` bei Otto (01.12.2026) und Behebung

**Lauf** `m6-08-rundlauf`, Stand `1bebcd1` [M, Otto]: Dump und Verschlüsselung gingen (Zahlen §8), dann `ERROR:  53100`, `restore: the database failed`, Exit 1.

**Ursache:** SQLSTATE **53100 ist `disk_full`** (Klasse 53, insufficient resources). Der Rundlauf legte unter `/tmp` im Container zugleich den verschlüsselten Dump (1,18 GB) und die Kopie ab: eine Datenbank von 4,2 GB mit allen Indizes, dazu WAL und temporäre Dateien beim Bau der Indizes. `/tmp` liegt in der Schicht des Containers, also auf der Platte von Docker Desktop. Geprüft, was es sonst hätte sein können [A]:

| Kandidat | Befund |
|---|---|
| Erweiterungen und ihre Fassungen | ausgeschlossen: Quelle und Kopie laufen aus demselben Image (`docker compose run … postgres`) |
| Migrationen der A-Reihe | nicht die Ursache: ein Fehler im Schema hätte eine SQLSTATE der Klasse 42 oder 0A, keine 53 |
| Rollen | ausgeschlossen: der Schritt der Rollen lief vorher ohne Fehler |
| Platz unter `/tmp` | **Ursache**: 53100 |

**Server, gleiche Lage:** Der Restore-Test legt die Kopie im Wegwerf-Container in Dockers Verzeichnis ab. Er prüfte dort schon vorher Platz (Größe × 2 + 2 GB, §4); bei 4,2 GB sind das rund 10,4 GB auf ~470 GB.

**Behoben in `pg-steps.sh`:**

1. **Grund bei jedem Fehler beim Einspielen:** SQLSTATE mit Klasse in Worten, Zeile des Skripts und das betroffene Objekt aus dem Kopf `-- Name: …; Type: …; Schema: …` des Skripts von `pg_restore` (ohne Besitzer), dazu der freie Platz beim Cluster. Verliert `psql` den Server (eine volle Platte beim WAL endet in `PANIC`, nicht in einem `ERROR`), folgen die Zeilen `PANIC`/`No space left on device` aus dem Log des Servers; auf dem Server dasselbe aus `docker logs` des Containers. Nie ein Wert: `psql` meldet mit `VERBOSITY=sqlstate`, aus dem Log nur diese Zeilen.
2. **Platz vor dem Einspielen geprüft:** frei unter `/tmp` mindestens Größe × 1,5 + 1 GB, sonst Abbruch mit `space: … MB free under /tmp, … MB wanted` und dem Hinweis auf die Platte von Docker. Für Ottos Datenbank: rund 7,2 GB.
3. **Weniger Platz:** Der Dump wird nicht mehr abgelegt; er fließt von `pg_dump` durch `age` (ver- und entschlüsseln) direkt ins Einspielen, `tee` zählt die verschlüsselten Bytes für §8. Der Cluster der Kopie läuft mit `wal_level=minimal`, `max_wal_senders=0`, `max_wal_size=256MB` (auf dem Server 1GB).
4. Aufräumen hält vorher den Server der Kopie an, auch nach einem Absturz.

**In der Sitzung geprüft [M]** mit Docker 29.9.3, Container wie im Block, Quelle 150 MB mit pgstac: `/tmp` 150 MB → Abbruch vor dem Einspielen mit `space: 149 MB free under /tmp, 1238 MB wanted`. Mit überbrückter Prüfung und `/tmp` 200 MB: `restore: object Data for Name: m608_probe; Type: TABLE DATA; Schema: public`, `13 MB free where the cluster lies`, `restore: server: … PANIC:  could not write to file "pg_wal/xlogtemp.122": No space left on device`. Genug Platz: `differences 0`, `amcheck ok`, `checksums on`. Tests: SQLSTATE, Klasse und Objekt je für 42883, 53100, 58P01; Server verloren; Rollen mit 42501.

## 4c. Befund zweiter `local-check` (02.12.2026): `/dev/shm` statt Platte

**Lauf** `m6-08-rundlauf`, Stand `f2b062e`, zweimal gleich [M, Otto]: Quelle 4 195 761 175 Byte; `space: 913498 MB free, 7026 MB wanted`; dann SQLSTATE 53100 am Objekt `INDEX public.earthx_dataset_search_embedding_idx`, 910 599 MB frei; Server: `could not resize shared memory segment … to 533762240 bytes: No space left on device`.

**Ursache (Otto):** nicht die Platte, sondern `/dev/shm`, das Docker einem Container mit 64 MB gibt. Der HNSW-Index der Suche (M5-41) wird parallel gebaut. Dabei liegt der Graph in einem Segment dynamischen gemeinsamen Speichers von etwa `maintenance_work_mem` (damals 512 MB), und das liegt bei `dynamic_shared_memory_type=posix` in `/dev/shm`. Der Restore-Test auf dem Server war genauso betroffen: Sein Container lief mit `--shm-size 1g` und `maintenance_work_mem=1GB`, also ebenfalls zu knapp.

**Gemessen [M]** (Sitzung, Docker 29.9.3, `postgis/postgis:16-3.7` mit pgvector 0.8.7 wie `compose/postgres`, 20 000 Vektoren mit 64 Dimensionen, parallel mit 2 Workern):

| `/dev/shm` | `maintenance_work_mem` | `dynamic_shared_memory_type` | Ergebnis |
|---|---|---|---|
| 64 MB | 256 MB | posix | 53100, Segment 265 325 888 Byte |
| 64 MB | 256 MB | mmap | gebaut |
| 64 MB | 2 GB | posix | 53100, Segment 2 144 374 080 Byte |
| 3 GB | 2 GB | posix | gebaut |

Das Segment ist also so groß wie `maintenance_work_mem` (minus rund 3 MB).

**1. Wegwerf-Cluster unabhängig von `/dev/shm`:** Beide Kopien (Rundlauf und Restore-Test) laufen mit denselben Einstellungen aus einer Stelle, `COPY_OPTIONS` in `pg-steps.sh`. Der Restore-Test holt sie mit `pg-steps.sh copy-options`:
- `dynamic_shared_memory_type=mmap`, `maintenance_work_mem=1GB`, `wal_level=minimal`, `max_wal_senders=0`, `max_wal_size=1GB`.
- Mit `mmap` ist das Segment eine Datei unter `pg_dynshmem` im Datenverzeichnis, also auf der Platte. Die Platzprüfung rechnet sie mit: Rundlauf Größe × 1,5 + 2 GB, Restore-Test Größe × 2 + 3 GB.
- PostgreSQL rät für die Produktion von `mmap` ab, weil der Kernel die Seiten zurückschreiben kann. Für eine Kopie, die eine Stunde lebt, kostet das nur Schreiblast.
- Warum nicht `--shm-size`: `docker compose run` kennt den Schalter nicht, und der Dienst `postgres` in `docker-compose.yml` hat kein `shm_size`. Für ein gleiches Ergebnis lokal und auf dem Server bleibt nur die Einstellung im Cluster selbst. Der Restore-Test startet darum ohne `--shm-size`.

**2. `earthx-backup restore` in den Postgres der Plattform:** `compose.prod.yaml` gibt `shm_size: 3g` und `maintenance_work_mem=2GB`. Das Segment ist dann rund 2045 MB, es bleiben rund 1 GB für die kleinen Segmente paralleler Abfragen. Beim Einspielen laufen keine, weil nur `postgres` läuft und Indizes einer nach dem anderen gebaut werden. Das reicht [M]: Wiederherstellung einer Datenbank mit einem HNSW-Index (60 000 Vektoren, 17 MB, parallel gebaut) in einen Container mit 3 GB `/dev/shm` und 2 GB `maintenance_work_mem` ergab `differences 0`, Index da. `restore` prüft das jetzt vor dem Einspielen (`pg-steps.sh shm`): bei `posix` muss `/dev/shm` ≥ `maintenance_work_mem` + 64 MB sein, sonst Abbruch ohne Änderung. Probe mit 64 MB: `shm: an index build needs about 2112 MB in /dev/shm`, nichts geändert. Wer eines der beiden Werte in `compose.prod.yaml` ändert, sieht es dort.

**3. Meldung:** Steht in der Zeile des Servers `shared memory`, nennt die Meldung `/dev/shm` und die verlangte Größe statt des freien Platzes, etwa `restore: /dev/shm holds 64 MB; a dynamic shared memory segment of 1021 MB did not fit`. Sonst bleibt es der freie Platz beim Cluster. Auf dem Server kommt die Zeile aus `docker logs`, die Einordnung aus dem Container.

**4. Test, der es ohne echte Daten zeigt:** `test_the_copy_builds_an_index_whose_segment_is_bigger_than_dev_shm` baut im Image der Plattform (in der CI `earthx-postgres:ci`, ohne Docker oder Image übersprungen) in einem Container mit `--shm-size 64m` einen HNSW-Index (20 000 Vektoren, `maintenance_work_mem` 256 MB, 2 Worker) mit `COPY_OPTIONS`: muss gehen. Als Kontrolle derselbe Bau ohne `mmap`: muss mit `could not resize shared memory segment` scheitern, sonst trifft der Test die Grenze nicht. Gegenprobe: `mmap` aus `COPY_OPTIONS` entfernt → 12 Tests rot, darunter dieser.

**Dabei gefunden:** Der Rundlauf endete auch bei `roundtrip: ok` mit Exit 1. Das Aufräumen in der Trap hielt den schon gestoppten Server mit `pg_ctl stop` an, das schlug fehl, und unter `set -e` setzte das den Exit-Code. Behoben (`|| true`); dein nächster Lauf wäre sonst trotz Erfolg rot gewesen.

**Nachgestellt mit Docker [M]:** Quelle mit HNSW-Index wie oben. `backup`, dann `restore-test` mit dem Standard-`/dev/shm` (64 MB): `differences 0`, `amcheck ok`. Rundlauf wie im Block (64 MB): `roundtrip: ok`, Exit 0. Derselbe Rundlauf ohne `mmap` gibt genau deinen Fehler mit der neuen Meldung (`object Name: m608_vectors_hnsw; Type: INDEX`, `segment of 1021 MB`).

## 4d. Dritter `local-check` (02.12.2026): grün, erster Messwert für RTO

**Lauf** `m6-08-rundlauf`, Stand `0d8b246`, auf Ottos Rechner (Docker Desktop) [M, Otto]:

| Zeile | Wert |
|---|---|
| Quelle | 4 195 834 903 Byte (4,2 GB, `pg_database_size` mit Indizes), 65 Tabellen, 1 306 606 Zeilen |
| Platz | 910 737 MB frei unter `/tmp`, 8 050 MB verlangt |
| Dump verschlüsselt | 1 191 458 947 Byte (1,19 GB), Rollen 1 592 Byte |
| Dump und Einspielen | 522 s, in einem Strom (`pg_dump` → `age` → `age -d` → Einspielen mit Neubau aller Indizes, darunter HNSW) |
| Kopie | 2 971 819 031 Byte (3,0 GB; kleiner als die Quelle, weil neu gebaute Tabellen und Indizes keinen Leerraum haben) |
| Zählung | 1 306 606 = 1 306 606, `differences 0` |
| Prüfung | `amcheck ok`, `checksums on`; Zählung und Prüfung 19 s |
| Gesamt | `roundtrip: ok`, 565 s |

**Erster Messwert RTO (lokal, Datenbank 4,2 GB): rund 9 Minuten** (522 s Dump und Einspielen, 565 s mit Zählung und `pg_amcheck`). Grenzen des Werts [A]:
- Laptop mit Docker Desktop, nicht der AX42-1.
- Dump und Einspielen laufen hier zugleich. Beim Restore nach Totalverlust kommt statt des Dumps der Download aus Scaleway (1,19 GB; der erste Lauf brauchte für den Dump allein 149 s).
- `catalog-load` und die Schritte am Server (§6 im Handbuch: Server, `setup.sh`, Secrets, Deploy) sind nicht enthalten.

Den Wert für den Server misst der Restore-Test jeden Monat (`rto: … s`, Plan §4, Handbuch §12.3); der erste ersetzt diese Zahl.

## 5. Neue Secrets und Einstellungen

| # | Secret | Datei unter `EARTHX_SECRETS_DIR` | Form (geprüft in `check-secrets.sh`) |
|---|---|---|---|
| S6 | Schlüssel der Application bei Scaleway | `backup/s3_access_key`, `backup/s3_secret_key` | je eine Zeile, mindestens 16 Zeichen `A-Z a-z 0-9 + / = . _ -` (die genaue Form bei Scaleway ist nur S, darum nicht enger); verschieden von allen Schlüsseln von Hetzner |
| S7 | age-Schlüssel | `backup/age_recipient`, `backup/age_identity` | Empfänger eine Zeile `age1…`; Identität eine oder mehrere Zeilen `AGE-SECRET-KEY-1…` (die alte bleibt nach einer Rotation 30 Tage darin, `docs/betrieb.md` §9.3), Kommentare `#` erlaubt |
| S16 (neu) | Herzschlag der Sicherung | `monitoring/backup_heartbeat_url` | Datei muss da sein; leer = aus, sonst eine Zeile `https://…` |
| S17 (neu, N6) | Herzschlag des Restore-Tests | `monitoring/restore_test_heartbeat_url` | wie S16 |

S9 („Token bzw. Adressen der Herzschläge“, M6-09) bleibt für die übrigen Herzschläge; S16 und S17 sind die beiden der Sicherung, damit M6-08 sie prüfen kann, ohne die Dateien von M6-09 vorwegzunehmen.

**Einstellungen** (nicht geheim, in `compose.env` und `.env.prod.example`): `EARTHX_BACKUP_BUCKET`, `EARTHX_BACKUP_REGION` (`fr-par` oder `nl-ams`, N3; daraus der Endpunkt `https://s3.<region>.scw.cloud`).

**`check-secrets.sh`:** neue Liste `HOST_FILES` neben `SECRET_FILES` (die Dateien, die nicht Compose einbindet, sondern Prozesse auf dem Rechner lesen), eine Liste der Dateien, die leer sein dürfen, und die beiden Einstellungen in einer Liste `HOST_SETTINGS`. Der Gleichlauf-Test `SECRET_FILES` = `secrets:` von `compose.prod.yaml` bleibt unverändert grün. Die Identität bleibt im Skript in bash (Regel aus M6-06: kein Wert an ein anderes Programm); den Abgleich Empfänger ↔ Identität macht die Vorprüfung der Sicherung mit `age-keygen -y`, das die Datei selbst liest. Weil `release.sh` `check-secrets.sh` vor jedem Start aufruft, gehören Schlüssel und age-Paar ab dem Merge von PR 1 zu den Voraussetzungen eines Deploys; in `docs/betrieb.md` §10 stehen sie darum vor dem ersten Deploy.

## 6. Werkzeug für S3 (N2)

**Entschieden (N2 = 1 mit Bedingung): `rclone` aus Ubuntus Paketquelle**, 24.04 „noble“, universe, Paket `rclone` **1.60.1+dfsg-3ubuntu0.24.04.6** (`rclone version`: `v1.60.1-DEV`) [P\*, packages.ubuntu.com; M], installiert in `setup.sh` Schritt 2.

**Bedingung geprüft [M]:** Das Paket lief in der Sitzung gegen einen lokalen Mitschreib-Server (S3-API, gibt jede Kopfzeile aus). Mit den Schaltern des Skripts schickt rclone je Datei **genau einen PUT mit `Content-MD5`**, der zum Inhalt passt (3 MB und 300 MB), ohne `x-amz-checksum-*`, ohne Lock-Kopfzeilen, ohne `Transfer-Encoding`, ohne HEAD vor oder nach dem PUT. Ohne `--no-check-dest --s3-no-head` kommt je ein HEAD davor und danach dazu (`GetObject`, erlaubt, aber unnötig). Lesen: `ListBucket` (Liste), HEAD und GET. Das offizielle Image per Digest ist damit nicht nötig.

- Beim einzelnen PUT einer lokalen Datei setzt es `Content-MD5` [P\*, Quelltext `backend/s3/s3.go` v1.60.1]. AWS verlangt bei Object Lock eine Prüfsumme je PUT; ob Scaleway das auch tut, sagt die Doku nicht [P\*, offen]. Mit Teilen ≤ 4 GiB (§3 Schritt 5) bleibt jeder Upload ein einzelner PUT, also gibt es keinen abgebrochenen Multipart-Upload, den der Schlüssel aufräumen müsste (dafür bräuchte er `AbortMultipartUpload`, das bei Scaleway zum Set „Löschen“ gehört [P\*]).
- Konfiguration nur über Umgebungsvariablen des einen Aufrufs (`RCLONE_CONFIG_…`), Schlüssel aus den Dateien gelesen; `--s3-no-check-bucket`, damit es nie einen Bucket anlegen will.
- AWS CLI gibt es in 24.04 nicht als Paket [P\*]; ab v2.23 schickt sie CRC-Prüfsummen, die Scaleway laut Status-Meldung nicht annahm [S]. s3cmd 2.4.0 setzt beim PUT kein `Content-MD5` [P\*].

## 7. Bucket, Schlüssel und Rechte bei Scaleway (N1, N3)

Belege: Scaleway-Doku im Quelltext (`scaleway/docs-content`, Seiten zu Object Lock vom 21.05.2026, Bucket Policies vom 30.07.2025 und 03.11.2026, Permission Sets, Lifecycle vom 03.11.2026, API-Schlüssel, 2FA) [P\*].

- **Object Lock:** COMPLIANCE wird unterstützt; dann kann niemand vor Ablauf löschen, auch nicht der Besitzer [P\*]. Nur mit Versionierung, die sich danach nicht mehr abschalten lässt [P\*]. Aktivieren beim Anlegen des Buckets; die **Standard-Aufbewahrung** (COMPLIANCE, 30 Tage) lässt sich derzeit nur über die S3-API setzen, nicht in der Console [P\*]. Ob der Support von Scaleway löschen kann, steht nicht in der Doku (O-S1).
- **Rechte:** IAM-Rechte gelten je Projekt, nicht je Bucket. Das Set `ObjectStorageObjectsWrite` enthält `PutObjectRetention` und `PutBucketObjectLockConfiguration`, `ObjectStorageObjectsDelete` enthält `DeleteObject`, `DeleteObjectVersion`, `AbortMultipartUpload` [P\*]. Bucket Policies (Version `2023-04-17`) erlauben nur; „Deny statements are therefore useless“; sobald eine Policy da ist, hat nur Zugriff, wer darin steht, auch der Besitzer muss eingetragen sein, behält aber immer das Recht, die Policy zu ändern [P\*].
- **Entschieden (N1 = 1):** eigenes Projekt nur für die Sicherung; Application `earthx-backup` ohne Permission Set; Bucket Policy: Application nur `s3:PutObject`, `s3:GetObject` auf `<bucket>/*` und `s3:ListBucket` auf `<bucket>`; Otto als Benutzer mit `s3:*`. **Was rclone zwingend braucht, einzeln [M, §6]:** Hochladen nur `PutObject` (ein PUT je Datei; kein Multipart, also weder `ListMultipartUploadParts` noch `AbortMultipartUpload`; `--s3-no-check-bucket` statt `CreateBucket`/`HeadBucket`); Lesen `GetObject` (HEAD, GET) und `ListBucket` (Liste der Sätze). Ausdrücklich nicht: `PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention`, alles an Bucket, Lock, Policy und Lebenszyklus. Bucket, Lock und Lifecycle ändert nur Otto, mit einem eigenen Schlüssel mit Ablauf nach einem Tag. API-Schlüssel der Application ohne Ablauf, Rotation jährlich (`adr/0042` §6.3), weil ein Ablauf die Sicherung still beenden würde; Scaleway kann Ablaufdaten erzwingen, aber nicht nachträglich ändern [P\*].
- **Lifecycle** (mit dem Zusatz von Otto): Regel 1 `Expiration` nach 31 Tagen (bei Versionierung entsteht nur eine Löschmarke) und `NoncurrentVersionExpiration` nach 1 Tag, Regel 2 `ExpiredObjectDeleteMarker` (verwaiste Löschmarken); für den ganzen Bucket, damit auch die Probeobjekte unter `probe/` ablaufen [P\*]. Wortlaut in `docs/betrieb.md` §10.3. Wie Scaleway eine noch gesperrte Version behandelt, steht nicht in der Doku (O-S2); nach S3 bleibt sie bis zum Ablauf der Sperre [S]. Der Restore-Test meldet das Alter des ältesten Objekts (§4 Schritt 3).
- **Proben beim Anlegen** (Otto, `docs/betrieb.md` §10.3 Schritt 9, Skript `deploy/backup/probe-bucket.sh` im Container der AWS CLI 2.22.35 per Digest): PUT mit `Content-MD5`, GET und LIST gehen, das neue Objekt ist ≥ 29 Tage COMPLIANCE gesperrt; DELETE (Löschmarke und Version), kürzere Sperrfrist, Legal Hold, Lock-Konfiguration, Lebenszyklus, Policy und Versionierung werden abgelehnt (jeder Versuch sendet, was schon da ist, und ändert darum nichts, falls er durchgeht); **ein PUT mit kürzerer Sperrfrist im Kopf (`x-amz-object-lock-retain-until-date`) wird abgelehnt oder ignoriert, danach zeigt das Objekt die Standardfrist** (Zusatz Otto); mit Ottos eigenem Schlüssel wird DELETE der Version wegen COMPLIANCE abgelehnt, auch mit Bypass. Ein Fehlschlag einer Probe heißt: kein Go-Live der Sicherung, Rückmeldung an diese Sitzung. Gibt die Bucket Policy der Application ohne IAM-Set gar keinen Zugriff, ist der Ersatz `ObjectStorageObjectsRead` plus `ObjectStorageObjectsWrite` mit derselben Policy; ob die Policy dann `PutObjectRetention` sperrt, zeigt dieselbe Probe.
- **Konto:** eigenes Scaleway-Konto, nie über das Hetzner-Konto erreichbar (S13); 2FA (TOTP oder Passkey) für den Besitzer [P\*], Wiederherstellungscodes nach S14. Die Application kommt nicht in die Console [P\*].

**Offen, nur mit Konto prüfbar:** O-S1 Löschen in COMPLIANCE: laut Scaleway-Doku (Object Storage Concepts) löschen nur der Ablauf der Sperre oder das Löschen des Kontos (Otto, 01.12.2026); die Probe beim Anlegen bleibt. O-S2 Lifecycle gegen laufende Sperre, alte Versionen und verwaiste Löschmarken: Prüfung nach 33 Tagen (`docs/betrieb.md` §10.3 Schritt 12), danach monatlich im Restore-Test. O-S3 ob ein PUT ohne `Content-MD5` abgelehnt wird: nur notiert, rclone schickt ihn. O-S4 Mindestdauer (§8).

## 8. Kosten (N3)

Preise bei Scaleway **laut Preisseite, vor Steuern** (Otto, 01.12.2026; korrigiert gegenüber Fassung 1): Standard Multi-AZ **0,0146 €/GB** im Monat, One Zone **0,012 €/GB** (nicht die Hälfte); Ausgang 75 GB im Monat frei, Anfragen frei [S]. Mindestdauer: offen (O-S4).

**Gerechnet mit dem `local-check` `m6-08-rundlauf` bei Otto** (PR [#492](https://github.com/oscipal/earthX/pull/492); Auftrag Otto) [M, Otto]: erster Lauf (Stand `1bebcd1`, 01.12.2026) Datenbank **4 161 002 519 Byte** (`pg_database_size`, mit Indizes), 64 Tabellen, 1 294 229 Zeilen, Dump verschlüsselt **1 184 191 179 Byte** (Rollen 1 592 Byte), 149 s. **Bestätigt im dritten, grünen Lauf** (Stand `0d8b246`, 02.12.2026): Datenbank 4 195 834 903 Byte, Dump verschlüsselt **1 191 458 947 Byte** (1,19 GB). Der Dump ist damit 28,4–28,5 % der Datenbank (Indizes sind nicht im Dump, JSON und Text komprimieren).

| | je Nacht | im Bucket (32 Sätze: 30 Tage Sperre, 1–2 Tage Lebenszyklus) | Multi-AZ (0,0146 €/GB) | One Zone (0,012 €/GB) |
|---|---|---|---|---|
| **Stand von Ottos Datenbank** (dritter Lauf) | **1,19 GB** | **38,1 GB** | **0,56 €** | 0,46 € |
| Hochrechnung: Datenbank 10 GB [A, gleicher Anteil 28,5 %] | 2,85 GB | 91 GB | 1,33 € | 1,09 € |
| Hochrechnung: Datenbank 15 GB (M6-Plan §3, 10⁶ gelistete Einträge) [A] | 4,27 GB | 137 GB | 2,00 € | 1,64 € |

Der Ausgang bleibt frei: Der monatliche Restore-Test lädt einen Satz (1,2 GB heute, ≤ 4,3 GB hochgerechnet), die Freimenge ist 75 GB. Anfragen sind frei. **Ergebnis, bestätigt mit 1,19 GB: heute rund 0,56 € je Monat vor Steuern, bis rund 2 € bei 15 GB Datenbank.** `adr/0042` §11 rechnete ~1,50 € (S); das liegt in der Spanne. Der Server beginnt leer (F14) und erreicht Ottos Stand erst nach einigen Harvest-Läufen. Mindestdauer bleibt offen (O-S4). Multi-AZ kostet gegenüber One Zone heute rund 0,10 € je Monat mehr (N3 = 1).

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
| Prüfung vor dem Upload | `pg-steps.sh toc` liest einen Strom von 5 MB bis zum Ende, auch wenn `pg_restore` früher aufhört (sonst SIGPIPE, §3a) |
| `probe-bucket.sh` (Attrappe `aws`) | alles wie gewollt → Exit 0; je eine Probe, die durchgeht (DELETE, kürzere Sperrfrist, Lock, Lebenszyklus, kurze Frist im Kopf wirkt, Otto löscht eine gesperrte Version) → `FAIL`, Exit 1; kurze Frist im Kopf abgelehnt → `ok`; kein Schlüssel und kein Bucket in der Ausgabe |
| Restore-Test (PR 2) | RPO und Sätze aus der Liste, Zählung gleich, `amcheck ok`, `catalog-load` im internen Netz mit dem Image von `api`, RTO, danach weder Container noch Netz; Herzschlag S17 |
| Restore-Test, Fehler | Zeile zu wenig, Tabelle fehlt, `pg_amcheck` meldet, `catalog-load` scheitert, Postgres startet nicht, Rollen oder Daten scheitern, Download scheitert → Exit 1, Container und Netz trotzdem weg, kein Herzschlag; ein Satz ohne Manifest wird übersprungen; ein Satz über 33 Tage → `WARNING`; Rest eines früheren Laufs wird entfernt; ohne `api` Abbruch; Sperre exklusiv gehalten → Exit 4 |
| `restore` (PR 2) | verweigert bei laufendem anderem Container und bei Tabellen in der Datenbank, nichts eingespielt; benannter Satz, unbekannter Satz; hält die Sperre exklusiv |
| `pg-steps.sh` (PR 2) | Rollen ohne `CREATE ROLE <POSTGRES_USER>` und ohne `GRANTED BY`; `search_path` von pgstac nur vor den Daten gesetzt, nie in einer Zeile der Daten; ohne die Zeile scheitert das Einspielen; ein Fehler von `psql` (nur SQLSTATE) scheitert; der Vergleich gibt nur Zahlen aus, keine Namen |
| Gleichlauf | `setup.sh` installiert jede Unit unter `deploy/systemd/earthx-backup*`, `earthx-restore-test*`; `.env.prod.example` nennt die neuen Einstellungen; shellcheck (wenn da), `bash -n`, kein Host und keine Adresse in den neuen Dateien |

**In der Sitzung [M], gelaufen mit PR 1:** derselbe Weg mit echtem `pg_dump`, `pg_restore`, `pg_amcheck` und `age` gegen den Postgres 16 der Sitzung (mit pgstac), in einen zweiten Cluster mit `initdb --data-checksums`; Ergebnis §3a. rclone 1.60.1 gegen einen Mitschreib-Server: §6.

**Gegenproben PR 2 [M]:** `search_path` nicht ersetzt → 1 rot; `GRANTED BY` nicht entfernt → 2 rot; Wegwerf-Container beim Abbruch nicht entfernt → 7 rot.

**Gegenproben PR 1 [M]:** Manifest zuerst hochgeladen → 2 Tests rot; Sperre nicht gehalten → 2 rot; Sperre exklusiv statt geteilt → 1 rot (Harvest-Lauf blockiert die Sicherung); `pg-steps.sh toc` ohne Lesen des Rests → 1 rot.

**Bei Otto, `local-check`-Block `m6-08-rundlauf` (unten):** echter Durchlauf Dump → Verschlüsseln → Einspielen → Zählen → `pg_amcheck` gegen Ottos lokale Datenbank, mit dem Image des lokalen Dienstes `postgres` über `docker compose run --rm --no-deps`, kein `up`. Der Container liest die laufende Datenbank über das Compose-Netz (`PGHOST=postgres`, nur lesend: Schnappschuss `READ ONLY`, `pg_dump`) und legt die Kopie in einem eigenen Cluster unter `/tmp` im Container an. Das Volume des Dienstes hängt `run` mit ein; der Rundlauf benutzt es nie (eigenes Datenverzeichnis, verweigert das des Dienstes). `age` holt der Container aus den Paketquellen von Debian. Die Schritte sind dieselbe Datei `pg-steps.sh`, die auf dem Server im Container läuft (`dump`, `restore-globals`, `restore`, `check`). Ausgabe nur Zahlen und feste Wörter: Größe, Tabellen, Zeilen, Abweichungen, Dauer je Schritt, Ergebnis von `pg_amcheck` und der Prüfsummen. **Aus der Zeile `dump: … bytes encrypted` rechnet §8 die Kosten neu** (Auftrag Otto).

Aufruf (im Checkout, sauberer Arbeitsstand; Postgres läuft lokal aus `main`):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 492 -Name m6-08-rundlauf
```

<!-- local-check:m6-08-rundlauf -->
```powershell
# M6-08 Rundlauf (Plan 9): Dump -> age -> Einspielen -> Zaehlen -> pg_amcheck gegen die lokale Datenbank.
# Ein Container aus dem Image des Dienstes postgres, ohne up und ohne Abhaengigkeiten. Er liest die laufende
# Datenbank nur (Schnappschuss READ ONLY, pg_dump) und legt die Kopie in einem eigenen Cluster unter /tmp im
# Container an; das Volume des Dienstes haengt mit, wird aber nie benutzt. age kommt aus den Paketquellen von Debian.
# Ausgabe nur Zahlen und feste Woerter.
$steps = (Resolve-Path .\deploy\backup).Path
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$lines = & docker compose run --rm --no-deps --entrypoint bash -e PGHOST=postgres -v "${steps}:/b:ro" postgres /b/pg-steps.sh roundtrip 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
$lines | Set-Content -Path (Join-Path $out 'rundlauf.txt') -Encoding UTF8
$lines | Where-Object { $_ -match '^(source|space|dump|restore|count|differences|amcheck|checksums|roundtrip)' } | ForEach-Object { Write-Host $_ }
if ($code -ne 0) { throw "Rundlauf mit Exit $code; Einzelheiten in rundlauf.txt" }
```
<!-- /local-check -->

Platz: frei auf der Platte von Docker Desktop mindestens Größe der Datenbank × 1,5 + 2 GB (bei 4,2 GB rund 8,3 GB; `/dev/shm` des Containers spielt keine Rolle mehr, §4c); die Zeile `space:` sagt es vor dem Einspielen, sonst bricht der Block dort ab (§4b). Erwartet: `differences 0 (rows 0, missing 0, extra 0)`, `amcheck ok`, `checksums on`, zuletzt `roundtrip: ok, … s in all`. Scheitert das Einspielen, nennen die Zeilen `restore:` SQLSTATE, Klasse, Objekt und freien Platz. Die Ausgabe liegt danach in `..\earthx-ausgaben\492-m6-08-rundlauf\rundlauf.txt` und enthält keine Werte aus der Datenbank und keine Namen von Tabellen.

**Läufe vor „fertig“:** `backend/tests/test_deploy_backup.py`, `test_deploy_check_secrets.py`, `test_deploy_setup.py`, `backend/tests/compose/`, `test_module_boundaries.py`, `test_plans_layout.py`, `test_decision_log_format.py`, `ruff check backend`, `lint-imports`. Kein Frontend, also keine Typprüfung, kein Lint des Frontends, keine Browser-Checks.

## 10. Nebenläufigkeit mit M6-07

- **`release.sh` und `.github/` bleiben unberührt.** `release.sh` nimmt die gemeinsame Sperre schon exklusiv für die ganze Dauer und wartet bis 30 min [P, Branch von M6-07]; Sicherung und Restore-Test halten sie, also läuft ein Deploy nie in sie hinein. Belegt ein Deploy die Sperre, wartet die Sicherung (N4).
- **Dump-Funktion:** `release.sh` hat eine eigene `dump()` mit `dc exec -T postgres pg_dump -Fc` (lokal, ohne Upload). Eine gemeinsame Funktion ginge nur mit einer Änderung an `release.sh`; darum nicht.
- **Folge für den Rückweg von M6-07 (§3a) [M]:** `pg_restore` allein spielt den lokalen Dump vor einer Migration nur durch den Nebeneffekt von `postgis_topology` ein (§3a, Nachtrag 02.12.). PR 2 ersetzt darum den Befehl der Stufe 3 in `docs/betrieb.md` §4.1 durch `pg-steps.sh restore`; `release.sh` bleibt unverändert (es schreibt den Dump nur). **Folge (für nach dem Merge beider):** `release.sh` könnte vor einer Migration `earthx-backup backup` aufrufen statt selbst zu dumpen; dann läge auch der Dump vor einer Migration verschlüsselt außer Haus. Vermerk im M6-Plan, Entscheidung später.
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
1. Zwei PRs: PR 1 Sicherung (Skript, Units, `setup.sh`, `check-secrets.sh`, Handbuch §10.3, §12), PR 2 Restore-Test, `restore` und `local-check`-Block; geschätzt je ~350–450 Zeilen Code ohne Tests [A] **(Empfehlung)**
2. Ein PR mit getrennten Commits (~800 Zeilen Code ohne Tests)

## 11a. Antworten Otto (01.12.2026)

- **N1 = 1 mit Zusätzen:** Bucket Policy nur `PutObject`, `GetObject`, `ListBucket` und was rclone zwingend braucht, einzeln begründet (§7: nichts weiter). Ausdrücklich nicht: `PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention`, alles an Bucket, Lock, Policy und Lebenszyklus. Zusätzliche Probe: Upload mit kürzerer Sperrfrist im Kopf wird abgelehnt oder ignoriert, danach zeigt das Objekt die Standardfrist (§7, `probe-bucket.sh`).
- **N2 = 1 mit Bedingung:** prüfen, ob rclone aus Ubuntu LTS beim Upload in einen Bucket mit Object Lock `Content-MD5` bzw. eine Prüfsumme mitschickt; wenn nicht sicher, offizielles Image per Digest. Geprüft [M]: ja, jeder PUT mit passendem `Content-MD5` (§6); Fassung und Quelle in §6.
- **N3 = 1:** Paris, Multi-AZ. Preise korrigiert (One Zone ~0,012 statt ~0,0146 €/GB, nicht die Hälfte; vor Steuern), §8.
- **N4 = 1, N5 = 1, N6 = 1, N7 = 1.**
- **Zusatz Lebenszyklus:** Regel entfernt auch alte Versionen und verwaiste Löschmarken, Probe in O-S2 (§7, `docs/betrieb.md` §10.3 Schritt 12). **Kosten** mit der Größe aus dem `local-check`, nicht geschätzt (§8, mit PR 2).
- **O-S1:** laut Scaleway-Doku löschen in COMPLIANCE nur der Ablauf der Sperre oder das Löschen des Kontos; Probe bleibt.

## 12. Reihenfolge

1. Dieser Plan im Draft-PR, Fragen N1–N7. ✔
2. Nach den Antworten: PR 1 (Sicherung, Secrets, Units, Handbuch), Läufe nach §9. ✔
3. PR 2 (Restore-Test, Wiederherstellung, Sitzungslauf [M], `local-check`-Block), Läufe nach §9. ✔
3a. Otto: `local-check` `m6-08-rundlauf`: erster Lauf Platte (§4b), zweiter `/dev/shm` (§4c), beide behoben; dritter Lauf grün, RTO lokal (§4d) ✔; §8 mit 1,19 GB bestätigt ✔.
4. Nachträge: `adr/0042` §6.4 (Werkzeug, Rechte, Region), M6-Plan §5 M6-08 und §11 O8, Log-Zeile mit den Antworten. ✔

## 13. Quellen

**Im Repo (P):** wie unter „Grundlage“; Branch `claude/m6-07-deploy` (`deploy/release.sh`, `docs/plans/m6/m6-07-deployment.md` §3.3, §3.4a, M4, M5), gelesen am 01.12.2026.

**P\* (Quelltext der Scaleway-Doku, `https://github.com/scaleway/docs-content`, Pfad `pages/…`, gelesen 01.12.2026):** `object-storage/data-protection/object-lock.mdx` (validiert 21.05.2026), `…/versioning.mdx`, `object-storage/access-control/bucket-policies.mdx` (30.07.2025), `…/bucket-policy-examples.mdx` (03.11.2026), `…/s3-iam-permissions-equivalence.mdx`, `…/understanding-access-control.mdx` (03.11.2026), `object-storage/storage-classes/lifecycle-rules-reference.mdx`, `…/lifecycle-rules.mdx` (03.11.2026), `object-storage/objects/checksums.mdx`, `object-storage/troubleshooting/deletion-and-billing.mdx` (13.10.2026), `object-storage/faq.mdx`, `account/login-credentials/use-2fa.mdx`, `iam/principals/users-groups-and-applications.mdx`, `iam/credentials/create-api-keys.mdx`, `iam/credentials/set-credentials-maximum-duration.mdx`.

**P\* (Pakete und Quelltext):** `https://packages.ubuntu.com/noble/rclone`, `…/noble/s3cmd`, Suche `awscli` in noble; `https://raw.githubusercontent.com/rclone/rclone/v1.60.1/backend/s3/s3.go`; `https://raw.githubusercontent.com/s3tools/s3cmd/v2.4.0/S3/S3.py`.

**S:** `https://www.scaleway.com/en/pricing/storage/` und Sprachfassungen (Preise), `https://www.scaleway.com/en/docs/object-storage/concepts/` (Endpunkte, Regionen), `https://status.scaleway.com/incidents/pfxfkq48n8q6` (AWS CLI ≥ 2.23), `https://docs.aws.amazon.com/sdkref/latest/guide/feature-dataintegrity.md`; age: Authentifizierung je Block (Vorwissen).
