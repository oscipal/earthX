# M6-23 — Laufende Sicherung mit WAL-Archiv (Zeitpunkt-Wiederherstellung)

**Stand:** 18.12.2026, **Fassung 2: Antworten Ottos W1–W14 = 1 mit drei Auflagen** (§13a); **PR 1 gebaut** (§16) im selben
Draft-PR [#582](https://github.com/oscipal/earthX/pull/582). PR 2 (Wiederherstellung, Restore-Test, `local-check`) folgt.
**Aufgabe:** M6-23 laut Entscheidungslog vom 03.12.2026 („M6-23 für WAL mit pgBackRest vor Stufe 3“, bestätigt 05.12.2026)
und `adr/0043` §7.5 (I11): pgBackRest mit WAL-Archiv **vor der Öffnung für fremde Konten (Stufe 3)**. Auftrag Otto
18.12.2026, **Stufe B**: dieser Plan im Draft-PR, danach höchstens zwei Bau-PRs.

**Grundlage:** `adr/0042` §5.2, §5.3, §6.3 (K3, K4), §6.4 (F9 „Teil 2: pgBackRest mit WAL“, G2); `adr/0043` §5.2 (Bedingungen
für Stufe 3), §7.3 (Löschliste), §7.4 („mit WAL Minuten“), §7.5 (I11); `docs/plans/m6/m6-server-und-konten.md` §4.4 (Vergleich
der Werkzeuge, Stand 30.11.2026) und F9; `docs/plans/m6/m6-08-sicherung.md` (ganz: Dump mit age zu Scaleway, Object Lock,
Restore-Test, Sperre, Herzschlag, Kosten §8); `docs/plans/m6/m6-14-datenschutz.md` K8, E5, D3; `docs/plans/m6/m6-17a-idp-betrieb.md`
§3.2 (zweiter Dump `keycloak`, „der zweite Dump bleibt bis dahin“); `docs/plans/m6/m6-17b-konten-backend.md` A11 (Ausnahme von
„kein up/down“), A12 (Löschliste); `docs/plans/m6/m6-09-ueberwachung.md`; `KLAERUNGEN.md` B8 mit den Nachträgen I13–I15;
`compose.prod.yaml` (Dienst `postgres`, Netze, `secrets:`); `compose/postgres/Dockerfile`; `deploy/backup/`, `deploy/setup.sh`,
`deploy/check-secrets.sh`, `deploy/monitoring/watch.sh`, `deploy/firewall/docker-user.sh`, `deploy/systemd/`;
`docs/betrieb.md` §6, §9, §10.3, §12, §13; `docs/go-live.md` P0.10, P3, P5, P8; `docs/lokale-pruefung.md`.
Gelesen, nicht geändert: `.github/workflows/release.yml` (Bau von `compose/postgres`), `.github/workflows/ci.yml`
(Platzhalter der Secrets), `backend/tests/test_release_workflow.py`.

**Grenzen:** Modulgrenzen laut `architekturplan.md` 3.1: Es ändern sich nur `compose/postgres/`, `compose.prod.yaml`,
`deploy/`, Tests und Doku, kein Modul des Backends. Keine Secrets, IPs, Hostnamen, Domains, Konto-IDs, Bucket-Namen oder
E-Mail-Adressen im Repo oder PR, nur Variablen. Kein Konto, kein Bucket, kein kostenpflichtiger Dienst aus der Sitzung.
Keine realen Quellen (`adr/0002`). Keine Änderung an `.github/` (wo nötig: Frage W12).

**Belegstufen** wie in `adr/0042` und M6-08: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Primärquelle
selbst gelesen (hier: Quelltext und Doku-Quellen auf GitHub, Paketlisten von Debian), **S** Suchtreffer oder Vorwissen,
nicht selbst gelesen, **A** eigene Ableitung. `pgbackrest.org`, `postgresql.org`, `apt.postgresql.org` und
`security.debian.org` sind aus der Sitzung nicht erreichbar; die Doku von pgBackRest und PostgreSQL liegt als Quelltext im
jeweiligen Repo auf GitHub und ist dort gelesen (P\*), die Sicherheits-Updates von Debian über den Spiegel
`deb.debian.org/debian-security`.

---

## 0. Kurzfassung

1. **Werkzeug: pgBackRest 2.60.1** (16.11.2026) [P\*]. Das Projekt war vom 27.04. bis 18.05.2026 eingestellt und wird seither
   von einer Gruppe von Sponsoren getragen; seitdem fünf Releases. Es unterstützt PostgreSQL 9.6 bis 19, also unser 16 [P\*].
   **Mindestens 2.59.3**: Ältere Fassungen konnten in seltenen Fällen schwache Schlüssel für die Verschlüsselung erzeugen
   (Meldung vom 04.10.2026) [P\*]. Debian trixie hat nur 2.55.1, die Paketquelle von PostgreSQL (PGDG), die das Image schon
   eingetragen hat, die aktuelle Fassung [P\*, S]. WAL-G und Barman sind Alternativen, passen aber schlechter (§2).
2. **Ort: im Postgres-Image** (`compose/postgres/Dockerfile`, Paket aus PGDG mit fester Fassung). Der Workflow `release`
   baut das Image schon aus diesem Ordner und pinnt es per Digest (`EARTHX_IMAGE_POSTGRES`); er muss nicht geändert werden
   [P]. `archive_command` ruft pgBackRest im Container als Benutzer `postgres` auf. Die Secrets schreibt ein kleiner
   Einstieg beim Start als root in ein `tmpfs` (Muster `deploy/auth/start.sh`), nie in die Umgebung (§3).
3. **Zwei Ziele:** `repo1` lokal auf dem Server (Volume, schnelle Zeitpunkt-Wiederherstellung nach Bedienfehlern),
   `repo2` bei Scaleway in einem **neuen Bucket** mit Versionierung und Object Lock COMPLIANCE 30 Tage, aber **ohne**
   Ablaufregel für aktuelle Versionen. pgBackRests `expire` setzt dort nur Löschmarken (Recht `s3:DeleteObject`, nicht
   `s3:DeleteObjectVersion`); die gesperrten Versionen bleiben 30 Tage lesbar, und `--repo-target-time` liest das Repo wie zu
   einem früheren Zeitpunkt [P\*]. Verschlüsselung in `repo2` mit pgBackRest selbst (`aes-256-cbc`, eigene Passphrase im
   Notfallpaket); age geht mit pgBackRest nicht (§4).
4. **Plan:** je Ziel sonntags voll, sonst täglich differentiell; `repo1` hält 2, `repo2` 4 Vollsicherungen. `archive_timeout`
   60 s. **RPO ≤ rund 2 min**, solange beide Ziele erreichbar sind; **RTO der Datenbank** geschätzt 10–20 min heute,
   20–45 min bei 15 GB, ohne Neubau der Indizes [A]. **Kosten** bei Scaleway geschätzt 0,30–1,10 € je Monat heute und
   0,95–3,00 € bei 15 GB Datenbank, zusätzlich zum Dump; das WAL-Volumen ist der unsichere Teil und wird im ersten Monat
   gemessen (§5).
5. **Der nächtliche Dump bleibt** als zweiter, logischer Weg (anderes Werkzeug, unabhängig von der Fassung der Dateien) und
   für die Wiederherstellung einzelner Datenbanken aus einem festen Stand (§6).
6. **Restore-Test monatlich zusätzlich mit Zeitpunkt-Wiederherstellung** aus `repo2` in einen Wegwerf-Container: Marke A
   vor dem Ziel-Zeitpunkt muss da sein, Marke B danach nicht; dazu `pg_amcheck`, Prüfsummen, RTO. **Totalverlust:**
   `pgbackrest restore` aus `repo2` in das leere Volume, dann Wiederherstellung bis zum Ende des Archivs. **Nur `keycloak`:**
   Zeitpunkt-Wiederherstellung mit `--db-include=keycloak` in einen Wegwerf-Container, dann Dump und Einspielen nur dieser
   Datenbank, danach die Löschliste (§7).
7. **Sperre, Herzschlag, Alarm:** Sicherungen halten `/run/lock/earthx.lock` geteilt wie der Dump. Der Wächter meldet
   kritisch, wenn die älteste nicht archivierte WAL-Datei älter als 15 min ist; `archive-push-queue-max` begrenzt `pg_wal`,
   wenn Scaleway ausfällt, damit Postgres nie an einer vollen Platte stehen bleibt (§8).
8. **Lokale Prüfung bei Otto** in einem Wegwerf-Projekt `earthx-wal-check` mit MinIO (Versionierung, Object Lock) statt
   Scaleway, ohne veröffentlichte Ports; braucht wie A11 in M6-17b eine Ausnahme von „kein up/down“ (W13, §9).
9. **Zwei Bau-PRs:** PR 1 Archiv und Sicherung, PR 2 Restore-Test, Wiederherstellung und `local-check` (§12).
10. **Neu entschieden werden muss außer den Werkzeugfragen:** eine vierte, eng begrenzte Ausnahme von „nur über `gateway`“
    für den Weg des Postgres-Containers zu Scaleway (W9, Muster I13), und eine Zeile in `.github/workflows/ci.yml` für die
    Platzhalter der neuen Secrets (W12).

## 1. Ausgangslage [P]

| Teil | Stand |
|---|---|
| Postgres | `postgis/postgis:16-3.7` (Debian trixie, PGDG eingetragen) plus pgvector, gebaut aus `compose/postgres/Dockerfile`; auf dem Server per Digest `EARTHX_IMAGE_POSTGRES` aus GHCR (M6-07 H2). Cluster mit Prüfsummen (`POSTGRES_INITDB_ARGS`, G3), `shared_buffers=12GB`, `maintenance_work_mem=2GB`, `shm_size` 3 GB, Grenze 28 GB und 8 Threads, Volume `postgres-data` |
| Datenbanken im Cluster | `POSTGRES_DB` (pgstac, eigene Tabellen, ab M6-17b Schema `identity` mit Konten und Löschliste) und `keycloak` (M6-17a) |
| Sicherung heute | nächtlich 01:15 UTC `pg_dumpall --globals-only` plus `pg_dump -Fc` je Datenbank, mit age verschlüsselt, zu Scaleway (`fr-par`, Multi-AZ, Object Lock COMPLIANCE 30 Tage, Lebenszyklus 31 Tage); Restore-Test am ersten Sonntag im Monat 05:15 mit Zählung, `pg_amcheck`, `catalog-load`; Herzschläge S16, S17; Sperre geteilt |
| RPO heute | bis 24 h (Dump nächtlich); bei Konten heißt das: Konten und Löschungen eines Tages können verloren gehen (`adr/0043` §7.4) |
| Netz | `postgres` in `default` und `auth` (intern); Ausgang aus `default` zu öffentlichen Adressen technisch offen, Regeln für `gateway` im Code (B8); Keycloak hat ein eigenes Ausgangsnetz `auth-out` mit Liste erlaubter Ziele (I13) |
| Wächter | alle 5 min, prüft u. a. Platte (80 %, 40 GiB frei), Prüfsummen, fehlgeschlagene Units; liest Postgres über `docker exec … psql` |
| Zeiten | Harvest 20:15 UTC, Dump 01:15, Neustart-Fenster 04:00, Restore-Test erster Sonntag 05:15 |

Was mit Stufe 3 neu wird: Konten fremder Personen in `identity` und `keycloak`, die nur eine Sicherung zurückbringt
(`adr/0042` §5.5). Ein Verlust von bis zu 24 h hieße verlorene Registrierungen, Passwortwechsel und, schlimmer, verlorene
Löschungen (die die Löschliste nur teilweise auffängt, A12). Mit WAL-Archiv schrumpft das auf Minuten (`adr/0043` §7.4).

## 2. Stand der Technik (Auftrag Punkt 1)

### 2.1 pgBackRest

| Punkt | Befund | Beleg |
|---|---|---|
| Fassung | **2.60.1 vom 16.11.2026** ist aktuell; davor 2.60.0 (18.10.), 2.59.3 (04.10.), 2.59.2 (27.09.), 2.59.1 (17.08.), 2.59.0 (20.07.2026). Im Repo ist 2.61.0 angelegt | P\*, `doc/xml/news.xml`, `doc/xml/release.xml`, README |
| Pflege | 27.04.2026 „Is No Longer Being Maintained“ (der Hauptautor fand nach dem Verkauf von Crunchy Data keine Finanzierung); 04.05. „Maintenance Update“; **18.05.2026 „Will Continue!“**: Finanzierung durch eine Gruppe von Sponsoren (AWS, Supabase, pgEdge, Tiger Data, Percona, Eon; später dazu Xata, Dalibo, Data Egret), „no longer reliant on a single sponsor“, ein zweiter Maintainer ist angekündigt | P\*, `news.xml` |
| Lizenz | MIT | P\*, README |
| PostgreSQL | 2.60.1 kennt 9.6 bis 19 (`PG_VERSION_MAX` = 19), also auch 16 und ein späteres 18 | P\*, `src/postgres/version.auto.h` am Tag `release/2.60.1` |
| Sicherheitsmeldung | **„Weak Encryption Subkeys and Salts“ (04.10.2026):** Vor 2.59.3 prüfte pgBackRest nicht, ob OpenSSL Zufall bekam; dann entstanden Unterschlüssel aus Speicherinhalt. Betroffen nur verschlüsselte Repos, Ursachen selten (z. B. seccomp blockt `getrandom()`). Ein schwacher Unterschlüssel in `archive.info` oder `backup.info` legt WAL bzw. Sicherungen offen, auch nach einem Update, weil er bei `stanza-create` einmal entsteht. Abhilfe: ≥ 2.59.3 schon beim Anlegen | P\*, `news.xml` |
| Prüfsummen der Seiten | Prüft beim Sichern jede Seite, wenn der Cluster Prüfsummen hat; ab 2.60.0 bricht `restore` bei einer ungültigen Seite ab, und `expire` löscht nicht, wenn die älteste behaltene Sicherung Fehler hätte; Option `checksum-page-error` lässt auch die Sicherung abbrechen | P\*, README, `news.xml`, `doc/xml/reference.xml` |
| S3 | jede Anfrage mit Inhalt trägt `Content-MD5` (auch die Teile eines Multipart-Uploads); Löschen über `DeleteObjects` ohne Versions-ID; kein `AbortMultipartUpload` beim Fehler | P\*, `src/storage/s3/storage.c` Z. 584–590, `write.c` |
| Object Lock | „Ransomware & Malware Protection“: auf versioniertem Speicher liest `--repo-target-time` das Repo wie zu einem früheren Zeitpunkt; Object Lock wird dafür empfohlen | P\*, README, `reference.xml` (`repo-target-time`), User Guide §„Target Time for Repository“ |
| Mehrere Ziele | `archive-push` schickt jedes WAL an alle Ziele; ist eines nicht erreichbar, bekommt Postgres trotzdem einen Fehler und behält die Datei in `pg_wal` („It is important that PostgreSQL receives an error so it does not remove the WAL“); mit `archive-async=y` laufen die anderen Ziele weiter. Sicherungen plant man je Ziel | P\*, `src/command/archive/push/file.c`, User Guide §„Multiple Repositories“ |
| Pakete | Debian **trixie: 2.55.1-1** (ohne Korrektur aus 2.59.3; keine Sicherheits-Updates in `trixie-security`); forky und sid: 2.60.1-1. PGDG nennt pgBackRest als Bezugsweg; die Fassung dort für `trixie-pgdg` ist aus der Sitzung nicht prüfbar | P\*, Paketlisten auf `deb.debian.org`; S für PGDG |
| Sonst | Voll-, Differential- und Inkrementalsicherungen, Block-Inkrement, Bündeln kleiner Dateien, Kompression zstd, parallel, Fortsetzen abgebrochener Sicherungen, Wiederherstellung nur ausgewählter Datenbanken (`--db-include`); ab 2.59.0 laufen nur `restore` als root | P\*, README, `reference.xml`, `news.xml` |

### 2.2 WAL-G

- Ein Go-Binary; Voll- und Delta-Sicherungen, WAL-Archiv, Ziele S3 u. a. Getestet mit PostgreSQL 14–19 [P\*, `docs/PostgreSQL.md`].
- Verschlüsselung mit libsodium nur in einem Build mit `USE_LIBSODIUM`, alternativ OpenPGP oder Yandex KMS [P\*, `docs/README.md`].
  Ein Build ohne libsodium speicherte früher bei gesetztem Schlüssel still Klartext (CVE-2021-38599) [S, M6-Plan §4.4].
- Kein Paket in Debian [P\*, `deb.debian.org`]; Releases auf GitHub [S]. Die aktuelle Fassung ist aus der Sitzung nicht lesbar.
- Ein Ziel je Konfiguration; zwei Ziele heißen zwei Läufe mit eigener Konfiguration oder `wal-g copy` [P\*].
- Warnung der Doku: `retain` kann nach einem Major-Upgrade die neuen statt der alten Sicherungen löschen; Empfehlung
  eigenes Präfix je Major-Version [P\*, `docs/PostgreSQL.md`].

### 2.3 Barman

- Reif, von EDB gepflegt; Release-Notes im Repo bis **3.19.1 (26.05.2026)**, Debian forky und sid führen **3.21.0** [P\*].
- Der Server-Betrieb (`barman`) braucht einen eigenen Sicherungs-Host und SSH oder Streaming; seit 3.14 (05/2025) verschlüsselt
  er Tar-Sicherungen und WAL mit GPG [P\*, `RELNOTES.md`].
- `barman-cloud-*` (direkt aus dem Postgres-Host zu S3) verschlüsselt nur serverseitig beim Anbieter (`aws_encryption`) [P\*,
  `RELNOTES.md`; M6-Plan §4.4 S]. Für einen zweiten Anbieter mit Chiffrat auf unserer Seite passt das nicht.
- Python mit Abhängigkeiten im Postgres-Image (boto3) [S].

### 2.4 Vergleich

| Kriterium | pgBackRest 2.60.1 | WAL-G | Barman |
|---|---|---|---|
| Pflege | Sponsoren-Gruppe seit 05/2026, häufige Releases | aktiv [S] | EDB, aktiv |
| Zwei Ziele (lokal + S3) | eingebaut, ein Archiv-Befehl | zwei Konfigurationen | Server + Cloud getrennt |
| Verschlüsselung beim Client | AES-256-CBC eingebaut, ≥ 2.59.3 | libsodium (Build) oder PGP | Cloud: nein |
| Object Lock, Lesen früherer Stände | `repo-target-time` | nein [S] | nein [S] |
| Prüfsummen der Seiten | prüft, bricht Restore ab | prüft beim Sichern [S] | nein [S] |
| Paket für unser Image | PGDG (im Image eingetragen) | Binary von GitHub | PGDG/Debian |
| Nur eine Datenbank zurück | `--db-include` | nein [S] | nein [S] |

### 2.5 Empfehlung

**pgBackRest ab 2.60.1 aus PGDG, mit fester Fassung im Dockerfile und Prüfung ≥ 2.59.3 im Bau** (W1 = 1). Es ist das Werkzeug, das
`adr/0042` F9 schon nennt; die Unsicherheit der Pflege aus dem M6-Plan §4.4 ist mit der Finanzierung seit Mai und fünf
Releases seither kleiner geworden. Restrisiko [A]: ein Hauptautor; bei einem erneuten Ende bleiben die Fassung im Image und
das Repo-Format lesbar, und der Dump (§6) ist ein unabhängiger Weg.

## 3. Wo pgBackRest läuft (Auftrag Punkt 2)

| Option | `archive_command` | Rechte | Updates | Bewertung |
|---|---|---|---|---|
| **1. Im Postgres-Image** | `pgbackrest --stanza=earthx archive-push %p` im Container, als `postgres` (UID 999) | Konfiguration ohne Secrets aus `deploy/pgbackrest/pgbackrest.conf` (nur lesend eingebunden); Secrets über Compose `secrets:`, beim Start von einem Einstieg als root nach `/run/earthx-pgbackrest/` (`tmpfs`, `postgres`, 0600) geschrieben; Repo und Spool als Volumes | Fassung im Dockerfile gepinnt wie pgvector; neue Fassung = PR, CI baut, `release` pinnt den neuen Digest; Postgres startet dabei neu (Sekunden) | **Empfehlung**: ein Prozessraum mit Postgres, kein Netz zwischen Archiv und Datenbank, gleiche Fassung im Restore-Test (Image des laufenden `postgres`) |
| 2. Eigener Dienst | pgBackRest braucht trotzdem ein Binary im Postgres-Container für `archive-push` (es läuft immer auf dem Datenbank-Host); der Dienst wäre ein „Repo-Host“ mit TLS-Server und Zertifikaten | zwei Stellen mit Secrets | zwei Images im Gleichschritt | mehr Teile, kein Gewinn |
| 3. Auf dem Rechner | aus dem Container nicht aufrufbar; nur über einen Repo-Host per SSH/TLS wie 2 | Ubuntu 24.04 hat eine eigene, ältere Fassung [S] | `apt` des Rechners, andere Fassung als im Restore-Container | verworfen |

**Folgen von Option 1:**

- **Image:** `compose/postgres/Dockerfile` bekommt `apt-get install pgbackrest=<fassung>` aus der PGDG-Quelle, die das Basis-Image
  schon einträgt (`trixie-pgdg main 16` [P\*, `docker-library/postgres` `16/trixie/Dockerfile`]), und eine Prüfung wie bei
  pgvector: der Bau bricht ab unter 2.59.3. CI („Build images“) und `release` bauen denselben Ordner; **kein Workflow ändert sich**
  [P, `release.yml` `context: compose/postgres`]. Lokal bekommt Ottos Image pgBackRest mit, ohne es zu benutzen.
- **Einstieg:** `deploy/pgbackrest/start.sh` als `entrypoint` von `postgres` in `compose.prod.yaml`: liest die Secret-Dateien unter
  `/run/secrets/`, schreibt sie als INI-Zeilen nach `/run/earthx-pgbackrest/secrets.conf` und ruft dann `docker-entrypoint.sh`
  des Images mit dem bisherigen `command` auf. Nichts in der Umgebung, in `docker inspect` oder einer Befehlszeile
  (Regel aus M6-06). Nicht geheime Einstellungen (Bucket, Region, Endpunkt) kommen als `PGBACKREST_REPO2_…` aus `compose.env`.
- **Postgres-Einstellungen** in `compose.prod.yaml` (`command`): `archive_mode=${EARTHX_WAL_ARCHIVE:-off}` (Schalter W10),
  `archive_command`, `archive_timeout=60` (W5), `wal_compression=zstd` (komprimiert die ganzen Seiten im WAL, die mit
  Prüfsummen öfter anfallen, `adr/0042` §5.2 [P\*, `config.sgml` 16]; ob das PGDG-Postgres mit zstd gebaut ist, prüft der Test).
  `archive_mode` wirkt nur beim Start; `release.sh` startet `postgres` neu, wenn sich der `command` ändert [A].
- **Sicherungen** startet ein systemd-Timer auf dem Rechner mit `docker exec -u postgres <postgres> pgbackrest …` (wie der
  Dump über die Labels von Compose gefunden). Sie laufen in den Grenzen des Containers (28 GB, 8 Threads), `process-max` 2.
- **Restore** braucht einen gestoppten Postgres: über `docker compose run --rm --no-deps` mit demselben Einstieg und denselben
  Volumes (§7).
- **Updates:** wie jede Änderung am Image. Sicherheitsmeldungen von pgBackRest abonniert Otto auf GitHub (*Watch → Custom →
  Releases*), wie bei Keycloak (P8.1). Dependabot sieht Pakete aus `apt` nicht [S].
- **`.github/`:** Für den Bau nichts. Die neuen Secret-Dateien brauchen aber Platzhalter in `ci.yml` (Schritt „Production overlay
  resolves“), sonst ist `test_release_workflow.py` (`h4_problems`) rot: Frage W12.

## 4. Ziele, Ablauf mit Object Lock, Verschlüsselung (Auftrag Punkt 3)

### 4.1 `repo1` lokal

- Named Volume `pgbackrest-repo` des Projekts `earthx`, im Container unter `/var/lib/pgbackrest`; Spool für `archive-async` im
  Volume `pgbackrest-spool` (pgBackRest rät, ihn nicht in `pg_wal` zu legen [P\*]).
- Schützt gegen Bedienfehler, fehlerhafte Migrationen und kaputte Daten (Zeitpunkt-Wiederherstellung in Minuten ohne Download),
  **nicht** gegen den Verlust des Servers: Es liegt auf demselben RAID 1.
- **Unverschlüsselt** (W4 = 1): Es liegt neben `PGDATA`, das selbst unverschlüsselt ist; wer die Platte hat, hat beides [A].
- Platz: §5.3.

### 4.2 `repo2` bei Scaleway

**Neuer Bucket** im Projekt `earthx-sicherung` (M6-08), `fr-par`, Multi-AZ, Versionierung und Object Lock beim Anlegen, Standard-
Aufbewahrung COMPLIANCE 30 Tage wie beim Dump. **Nicht** der Bucket des Dumps, weil dessen Lebenszyklus aktuelle Versionen nach
31 Tagen ablaufen lässt: `archive.info` schreibt pgBackRest nur bei `stanza-create` und `stanza-upgrade` [P\*, Meldung vom
04.10.2026], es bekäme nach 31 Tagen eine Löschmarke, und das Archiv wäre kaputt [A]. Eigener Lebenszyklus:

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

Die dritte Regel räumt abgebrochene Multipart-Uploads auf; pgBackRest bricht sie selbst nicht ab [P\*, `write.c`], und der Schlüssel
bekommt `AbortMultipartUpload` nicht. Alle drei Elemente nennt Scaleway [P\*, `lifecycle-rules-reference.mdx`, 03.11.2026].

**Eigene Application `earthx-wal`** (nicht `earthx-backup`; W3): ihr Schlüssel liegt im Postgres-Container, der des Dumps auf dem
Rechner; so legt ein Einbruch in einen Teil nicht beide offen [A]. Bucket Policy, nur dieser Bucket:

| Recht | wofür | Beleg |
|---|---|---|
| `s3:ListBucket` | Liste der Dateien (Info, Restore, `expire`) | P\* |
| `s3:GetObject` | Lesen | P\* |
| `s3:PutObject` | Schreiben, auch Multipart-Teile | P\* |
| `s3:DeleteObject` | `expire` über `DeleteObjects` **ohne** Versions-ID: setzt nur Löschmarken | P\*, `s3-iam-permissions-equivalence.mdx`: `DeleteObjects` ohne `versionId` → `s3:DeleteObject`, mit → `s3:DeleteObjectVersion` |
| `s3:ListBucketVersions` | nur für `--repo-target-time`: listet die Versionen | P\*, `storage.c` Z. 801–980 (`?versions`); `s3-iam-permissions-equivalence.mdx`: `ListObjectVersions` → `s3:ListBucketVersions` |
| `s3:GetObjectVersion` | nur für `--repo-target-time`: liest eine alte Version | P\*, `storage.c` Z. 1097–1103 (`versionId`); dieselbe Quelle: `GetObject` mit `versionId` → `s3:GetObjectVersion` |

Ausdrücklich nicht: `s3:DeleteObjectVersion`, `PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention`,
`AbortMultipartUpload`, alles an Bucket, Lock, Policy und Lebenszyklus. Proben beim Anlegen wie M6-08 mit einem erweiterten
`probe-bucket.sh` (PR 1): zusätzlich „DELETE ohne Version geht und setzt eine Löschmarke“, „DELETE der Version wird abgelehnt“,
„Multipart-Upload mit `Content-MD5` je Teil geht“.

### 4.3 Ablauf und Löschen (`expire`) mit Object Lock

| Schritt | was passiert | Beleg |
|---|---|---|
| Sicherung oder WAL hochgeladen | jede Datei ist eine Version, 30 Tage COMPLIANCE gesperrt | P\*, M6-08 §7 |
| `backup.info` neu geschrieben | neue aktuelle Version; die alte ist nicht aktuell, aber 30 Tage gesperrt, danach entfernt sie Regel 1 nach einem Tag | P\*, A |
| `expire` nach einer Sicherung | pgBackRest löscht abgelaufene Sicherungen und das WAL, das keine behaltene Sicherung braucht, über `DeleteObjects` ohne Versions-ID → **Löschmarke**; die Datei ist für pgBackRest weg, die Version bleibt bis zum Ende der Sperre und wird dann von Regel 1 entfernt; die verwaiste Löschmarke von Regel 2 | P\* (`versioning.mdx`: „deleting without a version ID adds a delete marker … prior versions remain intact“), A |
| Angreifer mit dem Schlüssel | kann Löschmarken setzen und neue Dateien schreiben, aber keine Version löschen oder die Sperre kürzen; Wiederherstellung mit `--repo-target-time=<vor dem Angriff>` | P\*, User Guide |
| `expire` läuft nicht mehr (Fehler) | nichts läuft ab, der Bucket wächst (Kosten, Datenschutz); darum meldet der Restore-Test das Alter der ältesten Sicherung in `repo2` (§7.1) | A |

**Wie lange etwas in `repo2` liegt [A]:** höchstens Aufbewahrung von pgBackRest oder 30 Tage Sperre, je nachdem, was länger ist, plus
ein bis zwei Tage Lebenszyklus. Mit 4 wöchentlichen Vollsicherungen (W5 = 1) läuft die älteste mit rund 28 Tagen ab; ihre Versionen
bleiben bis Tag 30 gesperrt und gehen bis Tag 32. Eine Zeile, die zum Zeitpunkt t gelöscht wird, steckt in der letzten
Vollsicherung vor t und im WAL bis t; beide laufen spätestens 28 Tage nach dieser Vollsicherung ab, ihre Versionen gehen mit Sperre und
Lebenszyklus bis spätestens **t + 32 Tage**. `repo1` (lokal, ohne Sperre) hält sie bis t + 14 Tage.

**Abgleich mit `/privacy` (Auflage a, 18.12.2026) [P]:** `/privacy` ist noch nicht geschrieben (M6-12 Teil B). Fest ist bisher der Satz
aus M6-14 D3 = 1 „Sicherungen laufen nach spätestens 30 Tagen ab“ mit P19 „30 Tage, danach Lebenszyklus“. Das hält schon der Dump nicht
genau (Lebenszyklus 31 Tage plus ein Lauf, M6-08 §7), und kürzer als die Sperre von 30 Tagen geht keine Aufbewahrung. **Angepasst wird
darum der Text, nicht die Aufbewahrung:** „Sicherungen laufen spätestens 32 Tage nach einer Löschung ab“, für Dump und WAL gleich;
Nachtrag in M6-14 (D3, P19, K8, E5), danach übernimmt ihn M6-12 Teil B. Die Löschliste bei jeder Wiederherstellung bleibt (§7.4).
Rest [A]: Bis Autovacuum eine Seite bereinigt, kann eine gelöschte Zeile noch als tote Zeile in späterem WAL stehen (ganze Seiten nach
einem Checkpoint); auch dieses WAL läuft mit seiner Vollsicherung ab, die Frist verschiebt sich um die Zeit bis zum Vacuum (Stunden).

### 4.4 Verschlüsselung, Schlüssel, Notfallpaket (K3, K4)

- **`repo2`: `repo2-cipher-type=aes-256-cbc`** mit eigener Passphrase (S27, 64 Zeichen Base64 aus `openssl rand -base64 48`).
  pgBackRest verschlüsselt immer beim Client [P\*, `reference.xml`]; Bucket, Region und Anbieter sehen nur Chiffrat.
- **age geht nicht:** pgBackRest kennt nur seinen eigenen Cipher; age müsste jede Datei einzeln umhüllen, was `archive-push`,
  Bündel, Block-Inkrement und `restore` nicht vorsehen [A]. Die Folge ist ein zweites Schlüsselpaar neben S7; beides gehört ins
  Notfallpaket.
- **K3 gilt gleich:** Die Passphrase muss auf dem Server liegen, weil `archive-push` laufend verschlüsselt; wer den Server übernimmt,
  liest auch `repo2`. Wie bei age hingenommen; die neue Bewertung „mit Teil 2“ (`adr/0042` §6.3) steht damit an: Ein Angreifer
  auf dem Server hat die Live-Datenbank ohnehin, Object Lock schützt vor dem Löschen, nicht vor dem Lesen [A].
- **Weak-Subkey-Prüfung:** `stanza-create` erst mit ≥ 2.59.3 (Bau bricht sonst ab); zusätzlich prüft `earthx-wal info` die
  Unterschlüssel nach dem Verfahren der Meldung (Nullbytes je Schlüssel < 6) und gibt nur `subkeys ok` oder `subkeys weak` aus [P\*].
- **Notfallpaket (K4):** S26 (Schlüssel der Application) und S27 (Passphrase) kommen in Paket 6; ohne S27 ist `repo2` nicht
  lesbar. Prüfung des Pakets wie §9.4 im Handbuch, zusätzlich `pgbackrest info --repo=2` aus der Probe-Umgebung von §9.4.
- **Rotation:** Die Passphrase des Repos lässt sich nicht tauschen, ohne ein neues Repo (neue Stanza) anzulegen [S]. Rotation
  heißt also: neuer Pfad im Bucket, neue Stanza, Vollsicherung, das alte Präfix läuft mit der Sperre ab. Jährlich wie S6 ist dafür
  zu teuer; Vorschlag: nur bei Verdacht (W4).

### 4.5 Ausgehende Verbindung des Postgres-Containers (B8)

`archive-push` und Sicherungen verbinden **aus dem Postgres-Container** zu Scaleway. Heute verbindet nur der Rechner selbst (rclone)
dorthin. B8 kennt drei Ausnahmen von „nur über `gateway`“ (eigener Objektspeicher, I13 Keycloak zum Relay, I14/I15 `identity`).
Postgres ist wie Keycloak „kein Code der Plattform, sondern ein fremder Dienst“; der Endpunkt kommt nur aus der Konfiguration.
Vorschlag **I16** (W9 = 1): eigenes Netz `backup-out` (Brücke `br-earthx-bk`) für `postgres` mit `gw_priority`, damit sein
Standardweg dort hinaus geht (Muster `edge` in `compose.prod.yaml`, Docker ≥ 28); in `docker-user.sh` eine Kette
`EARTHX-BACKUP`: aus `br-earthx-bk` nur TCP 443 zu den Adressen von `s3.<region>.scw.cloud` und DNS zu den Resolvern, aufgelöst
wie das Relay alle 15 min (`--relay` wird zu einem gemeinsamen Lauf); alles andere wird protokolliert und abgewiesen.

**Heute (Auflage b) [P]:** `postgres` hängt an `default` und `auth`. `auth` ist `internal`, `default` nicht: Der Standardweg von
`postgres` geht heute über `default` hinaus, begrenzt nur durch `EARTHX-EGRESS` (keine privaten Netze). **Nach dem Bau:** `backup-out`
ist das einzige Netz von `postgres` mit `gw_priority`; Docker setzt den Standardweg nur über das Netz mit der höchsten Priorität,
`default` bleibt für die Nachbarn im eigenen Netz. Pakete aus `br-earthx-bk` gehen nur durch `EARTHX-BACKUP`; ohne `EARTHX_WAL_ARCHIVE=on`
oder ohne auflösbaren Endpunkt erlaubt die Kette nichts. Damit hat `postgres` keinen Weg nach außen außer zum Endpunkt der Sicherung,
auch solange das Archiv aus ist. Tests: `test_compose_prod.py` (Netze von `postgres`, Priorität, kein IPv6) und
`test_deploy_setup.py` (Kette im Namensraum).

## 5. Sicherungsplan, Aufbewahrung, RPO, RTO, Kosten (Auftrag Punkt 4)

### 5.1 Plan (W5 = 1)

| | `repo1` lokal | `repo2` Scaleway |
|---|---|---|
| Vollsicherung | sonntags 02:15 UTC | sonntags 02:45 UTC |
| Differential | Mo–Sa 02:15 | Mo–Sa 02:45 |
| Inkrementell | nein | nein |
| Aufbewahrung | `repo1-retention-full=2` (Anzahl) | `repo2-retention-full=4` (Anzahl) |
| WAL | so lange, wie eine behaltene Sicherung es braucht (Standard) | ebenso |
| Fenster der Zeitpunkt-Wiederherstellung | 7–14 Tage | 21–28 Tage (mit `--repo-target-time` bis 30) |
| `expire` | nach jeder Sicherung (`expire-auto`) | ebenso |

- **Warum differentiell statt inkrementell [A]:** Eine Wiederherstellung braucht höchstens Voll + eine Differential + WAL eines Tages;
  mit Block-Inkrement (`repo-block=y`, `repo-bundle=y`) bleibt die Differential klein. Inkrementelle Ketten sparen wenig Platz und
  verlängern das RTO.
- **Warum zwei getrennte Sicherungen:** pgBackRest plant Sicherungen je Ziel [P\*]; jede liest die Datenbank einmal (heute 4,2 GB,
  Minuten). Zeiten nach dem Dump (01:15), vor dem Neustart-Fenster (04:00) und weit nach dem Harvest-Start (20:15) [A].
- **`archive_timeout=60`:** PostgreSQL wechselt die WAL-Datei spätestens nach 60 s, wenn es Aktivität gab; „a minute or so is usually
  reasonable“, sehr kurze Werte blähen das Archiv, weil auch früh geschlossene Dateien 16 MB groß sind [P\*, `config.sgml` 16].
  Ob diese Dateien gut komprimieren, hängt davon ab, was hinter dem Wechsel in der Datei steht; das misst der `local-check` (§9).
- **Weitere Einstellungen:** `compress-type=zst`, `archive-async=y`, `archive-push-queue-max` (W11), `start-fast=y`,
  `checksum-page-error=y` (eine Seite mit falscher Prüfsumme lässt die Sicherung scheitern wie den Dump, Herzschlag bleibt aus, G4),
  `log-level-console=info` ohne Werte, `repo-retention-history` 30 Tage.

### 5.2 RPO und RTO

| Fall | RPO | RTO der Datenbank | Beleg |
|---|---|---|---|
| Bedienfehler, kaputte Migration, falsch gelöschte Daten | Zeitpunkt frei wählbar im Fenster; ab Ziel-Zeitpunkt alles danach verloren | 5–15 min aus `repo1` (kein Download) | A |
| Totalverlust, beide Ziele liefen | ≤ ~2 min (60 s `archive_timeout` + Upload) | 10–20 min heute, 20–45 min bei 15 GB (Download von Voll + Differential, Schreiben, WAL eines Tages abspielen; **kein Neubau der Indizes**, auch nicht HNSW) | A; Vergleich Dump: 9 min lokal ohne Download und ohne `catalog-load` (M6-08 §4d) |
| Totalverlust während Scaleway nicht erreichbar war | Zeit seit Beginn des Ausfalls; Alarm nach 15 min (§8) | wie oben | A |
| nur `keycloak` | Zeitpunkt frei wählbar | 15–30 min (Wegwerf-Restore mit `--db-include`, Dump, Einspielen) | A |

Hinzu kommt beim Totalverlust wie bisher der Server selbst (`setup.sh`, Secrets, Deploy): 2–4 h aktive Arbeit plus Lieferung
(M6-08 §4). Der Restore-Test misst das RTO der Datenbank aus `repo2` jeden Monat (§7.1) und ersetzt die Schätzung.

### 5.3 Größen und Kosten

Annahmen [A], weil es auf dem Server noch kein WAL gibt: Vollsicherung mit zstd 35–50 % der Clustergröße (Indizes sind dabei,
Vektoren komprimieren schlecht; der Dump ohne Indizes war 28,5 %, M6-08 §8); Differentiale einer Woche zusammen 0,6 × Voll;
**WAL komprimiert 0,3–2 GB je Tag** heute, 1–5 GB bei 15 GB (Harvest schreibt nachts viel, Prüfsummen erzeugen ganze Seiten im WAL,
`wal_compression` senkt das). Speicherzeit in `repo2` rund 31 Tage (§4.3). Preis Multi-AZ 0,0146 €/GB im Monat vor Steuern
(M6-08 §8, Ottos Zahl).

| Datenbank | Voll | `repo2` (4 Voll + Differentiale + 31 Tage WAL) | Kosten `repo2` je Monat | `repo1` auf der Platte (2 Voll + 14 Tage WAL) |
|---|---|---|---|---|
| **heute, 4,2 GB** (M6-08 §4d) | 1,5–2,1 GB | 19–75 GB | **0,28–1,10 €** | 9–35 GB |
| 10 GB [A] | 3,5–5 GB | 40–145 GB | 0,58–2,12 € | 20–65 GB |
| 15 GB (M6-Plan §3) [A] | 5,3–7,5 GB | 65–205 GB | **0,95–3,00 €** | 30–95 GB |

- **Zusammen mit dem Dump** (0,56 € heute, 2,00 € bei 15 GB, M6-08 §8): rund **0,85–1,65 €** heute, **2,95–5,00 €** bei 15 GB.
- **Ausgang:** Der monatliche Restore-Test lädt eine Voll, eine Differential und das WAL bis zum Ziel (heute 2–5 GB, bei 15 GB
  7–15 GB) plus den Dump (1,2–4,3 GB); die Freimenge ist 75 GB [S, M6-08 §8]. **`pgbackrest verify --repo=2` liest das ganze Repo**
  und läuft darum nicht monatlich, nur `--repo=1` (lokal) [A].
- **Anfragen:** frei [S]; mit 60 s und async bis ~1 500 PUT je Tag.
- **Platte:** 470 GB; `repo1` und `pg_wal` zusammen bleiben auch bei 15 GB unter ~130 GB, der Wächter meldet bei 80 % (§8).
- **WAL in Ruhe, gemessen [M]** (Block `m6-23-wal-groesse`, §17.4: alle 30 s eine kleine Schreibung, `archive_timeout=60`, zstd):
  11 WAL-Dateien in 600 s, je **64 KB** bei Otto (19.12.2026), also rund **64 KB je Minute, ≈ 90 MB je Tag**; in der Sitzung 205 KB je
  Datei (≈ 0,3 GB je Tag). Die Untergrenze der Annahme oben (0,3 GB je Tag) liegt damit eher zu hoch; mit Harvest und Nutzern kommt
  der eigentliche Anteil dazu. Die Kosten der Tabelle ändern sich dadurch nur am unteren Rand (Cent-Beträge).
- **Unsicher bleibt das WAL unter Last.** Nach dem ersten Monat zeigt `pgbackrest info` die Größe des Archivs; der Restore-Test gibt sie aus
  (`repo2: … GB, oldest backup … d`), und §5.3 wird mit dem Messwert neu gerechnet, wie M6-08 §8 nach dem `local-check`.

## 6. Verhältnis zum nächtlichen Dump (Auftrag Punkt 5)

| | Dump (M6-08) | pgBackRest |
|---|---|---|
| Art | logisch, je Datenbank | physisch, ganzer Cluster |
| Stand | nächtlich | jeder Zeitpunkt im Fenster |
| Abhängig von | nur `pg_restore` und gleichen Extensions | gleicher Major-Version, gleichem Image-Stand der Dateien |
| Fehlerbild | ein Bug in pgBackRest oder ein Fehler im Repo-Format trifft ihn nicht | eine logische Beschädigung (z. B. falsch geschriebene Zeilen) trifft beide; nur Zeitpunkt-Wiederherstellung hilft |
| einzelne Datenbank | direkt (`keycloak.dump`) | über Wegwerf-Restore |
| Kosten | 0,56–2,00 € | 0,30–3,00 € |

**Empfehlung W6 = 1: Der Dump bleibt** als zweiter, unabhängiger Weg mit anderem Werkzeug, anderem Schlüssel (age) und eigenem
Restore-Test; ebenso der zweite Dump `keycloak` (M6-17a §3.2 „bis dahin“ wird damit „dauerhaft“, Nachtrag dort). Der Aufwand ist
gebaut und läuft; die Kosten sind klein. Neu bewerten, wenn die Datenbank so groß wird, dass der Dump das Fenster der Nacht sprengt.

## 7. Restore-Test und Wiederherstellung (Auftrag Punkt 6)

### 7.1 Monatlicher Restore-Test mit Zeitpunkt-Wiederherstellung

`earthx-backup restore-test` (erster Sonntag, 05:15, nach der Vollsicherung von 02:15/02:45) prüft erst wie heute den Dump, dann,
wenn `EARTHX_WAL_ARCHIVE=on`, den neuen Teil `earthx-wal restore-test`. Ein Herzschlag (S17) für beides: nur wenn beide grün sind.

1. **Marken setzen** (W7 = 1): In einer kleinen Datenbank `earthx_pitr` (vom Test beim ersten Lauf angelegt, eine Tabelle
   `marker(id uuid, at timestamptz)`; nicht im Dump, nicht in pgstac) schreibt der Test Marke A, dann `pgbackrest check`
   (wechselt die WAL-Datei und wartet, bis sie in beiden Zielen liegt [P\*, `archive-timeout`]). Ziel-Zeitpunkt T = jetzt,
   2 s warten, Marke B schreiben, wieder `check`. Marken älter als 40 Tage löscht der Test.
2. **RTO beginnt.** Wegwerf-Container aus dem Image des laufenden `postgres`, Label `earthx.restore-test`, eigenes Volume, nur im Netz
   `backup-out` (er braucht `archive-get` aus `repo2` während der Wiederherstellung), `listen_addresses=''` (kein TCP; geprüft wird
   über `docker exec` und den Socket).
3. `pgbackrest --repo=2 --type=time --target=T --target-action=promote --archive-mode=off restore`: neueste passende Sicherung,
   dann WAL bis T. `--archive-mode=off`, damit die Kopie nie in die Stanza der Produktion schreibt [P\*, Option `archive-mode` von
   `restore`].
4. Postgres starten, warten bis `pg_is_in_recovery()` = `false`. **RTO endet.**
5. **Prüfen:** Marke A da, Marke B nicht; `pg_amcheck --install-missing --heapallindexed` über alle Datenbanken; `SHOW data_checksums`
   = `on`; Zahl der Tabellen und Zeilen je Datenbank (nur Zahlen); Abstand zwischen Marke A und letztem abgespieltem Commit.
6. **`repo1`:** `pgbackrest verify --repo=1` (liest alle Dateien des lokalen Repos und prüft ihre Prüfsummen) [P\*].
7. **Ausgabe:** RPO (Alter der letzten WAL-Datei in `repo2` zu Beginn), RTO, Phasen (Download und Schreiben, Abspielen), Größe
   von `repo1` und `repo2`, Alter der ältesten Sicherung je Ziel (über 35 Tage in `repo2` → `WARNING`: `expire` läuft nicht),
   Unterschlüssel `ok`/`weak` (§4.4).
8. **Aufräumen** über `trap` wie heute: Container, Volume, Arbeitsdateien; danach kein Container mit dem Label.

Der Dump-Teil prüft weiter `catalog-load` gegen seine Kopie; der Teil mit pgBackRest nicht, weil sein Container kein TCP hat und
die Dateien physisch gleich sind [A].

### 7.2 Wiederherstellung nach Totalverlust (`docs/betrieb.md` §6, §12.4)

Schritt 5 im Handbuch wird zweigeteilt: **5a pgBackRest (Regel)**, 5b Dump (Rückfall, wie heute).

1. Neuer Server, `setup.sh`, Secrets aus dem Notfallpaket (mit S26, S27), `check-secrets.sh`; Volume `postgres-data` leer.
2. `earthx-wal restore [--time <UTC>]` (exklusive Sperre): verweigert, wenn ein Container des Projekts läuft oder `PGDATA` nicht
   leer ist; `stanza` und `repo2` aus der Konfiguration; ohne `--time` bis zum Ende des Archivs (`--type=default`), mit `--time`
   bis dahin und dann `promote`. Läuft über `docker compose run --rm --no-deps` mit dem Einstieg von §3, also mit denselben Secrets.
3. `up -d postgres`: Postgres spielt das WAL aus `repo2` ab (`restore_command`, von pgBackRest gesetzt), beendet die Recovery,
   wechselt die Timeline und archiviert weiter in dieselbe Stanza [P\*, S]. **Der alte Server darf dann nicht mehr laufen**;
   pgBackRest erkennt zwei Schreiber an abweichenden Prüfsummen derselben WAL-Datei und meldet einen Fehler [P\*, `file.c`] —
   das Handbuch sagt es vorher.
4. `SHOW data_checksums` = `on` (physisch übernommen), Deploy (M6-07), danach sofort eine Vollsicherung in beide Ziele
   (`repo1` ist auf dem neuen Server leer).
5. Löschliste abspielen (§7.4).

### 7.3 Nur die Datenbank `keycloak` (W8 = 1)

Zum Beispiel nach einem fehlerhaften Update von Keycloak, wenn der lokale Dump vor dem Wechsel (§4.2 im Handbuch) nicht passt.

1. `earthx-wal restore-db keycloak --time <UTC>`: Wegwerf-Container wie §7.1, aber `--db-include=keycloak` (die übrigen
   Datenbanken entstehen als leere Dateien, Postgres kann trotzdem abspielen [P\*, User Guide §„Restore Selected Databases“]).
2. Darin `pg_dump -Fc keycloak` in den Strom; nichts unverschlüsselt auf der Platte außerhalb des Wegwerf-Volumes.
3. In der Produktion, unter exklusiver Sperre: `auth` stoppen, `DROP DATABASE keycloak WITH (FORCE)`, Einspielen über
   `pg-steps.sh restore` (der Weg mit gesetztem `search_path`, M6-08 §3a), `deploy/auth/db.sh` (Passwort der Rolle), `auth` starten.
4. Zählen gegen den Wegwerf-Container, dann Container weg.
5. **Folgen für Konten [A]:** Konten, die nach T in Keycloak entstanden, fehlen dort, stehen aber in `identity`; gelöschte Konten
   kommen in Keycloak zurück. Darum direkt danach `account_sweep` (Löschliste, `docs/betrieb.md` §12.4) und die Liste der Konten
   in `identity` ohne Benutzer im IdP (nur Zahl ausgeben; Behandlung von Hand nach Handbuch).

Rückfall: der zweite Dump `keycloak.dump` aus dem Satz der Nacht (gebaut in M6-17a für den Totalverlust, für diesen Weg fehlt nur
der Befehl).

### 7.4 Löschliste und Zeitpunkt-Wiederherstellung

`identity.deletion` liegt im selben Cluster; nach einer Zeitpunkt-Wiederherstellung kommt sie im Stand von T zurück. Was nach T
gelöscht wurde, steht nicht darin. Neu gegenüber dem Dump ist nur, dass die Lücke Minuten statt Stunden ist (A12). Der Ablauf im
Handbuch (§12.4: Löschanfragen seit dem Zeitpunkt prüfen, Konto erneut löschen, `account_sweep`) gilt für jede Wiederherstellung,
jetzt „seit dem Ziel-Zeitpunkt“ statt „seit dem Zeitpunkt des Satzes“.

## 8. Sperre, Herzschlag, Alarm, Platte (Auftrag Punkt 7)

- **Sperre:** `earthx-wal backup` und `restore-test` halten `/run/lock/earthx.lock` **geteilt** wie der Dump (N4 = 1): kein Neustart
  und kein Deploy mittendrin, ein Harvest-Lauf darf parallel laufen. `restore` und `restore-db` halten sie exklusiv. pgBackRest hat
  daneben eigene Sperren je Stanza und Ziel, die zwei gleichzeitige Sicherungen verhindern [S]. `archive-push` läuft dauernd aus
  Postgres und nimmt die Sperre nicht.
- **Herzschlag S28** `monitoring/wal_heartbeat_url` nach jeder erfolgreichen Sicherung (beide Ziele, `expire`, `check`); leer = aus.
  Bei healthchecks.io Periode 1 Tag, Gnade 2 h (Otto, wie S16).
- **Wächter** (`watch.sh`, alle 5 min), nur wenn `SHOW archive_mode` = `on`:

| Befund | Klasse | Abfrage |
|---|---|---|
| älteste nicht archivierte WAL-Datei älter als 15 min | **kritisch**: „WAL not archived for n min“ | `pg_ls_archive_statusdir()`: ältestes `*.ready` nach `modification` [P\*, `func.sgml` 16] |
| `pg_wal` größer als 8 GB | Warnung | `pg_ls_waldir()`, Summe |
| `archive_mode` `on`, aber Stanza fehlt oder `failed_count` steigt ohne Erfolg | kritisch, im ersten Befund enthalten | `pg_stat_archiver` |

  Kein `pgbackrest check` im Wächter: Es erzwingt einen WAL-Wechsel [P\*] und würde alle 5 min eine 16-MB-Datei erzeugen.
- **Platte bei Ausfall des Ziels:** Solange Scaleway fehlt, bleibt jede WAL-Datei in `pg_wal` (§2.1). `archive-push-queue-max=32GB`
  (W11): Darüber meldet pgBackRest Postgres die Dateien als archiviert, **verwirft sie** und schreibt eine Warnung; die Kette in
  dem Ziel ist dann unterbrochen, bis zur nächsten Vollsicherung [P\*, `reference.xml`]. „Better to lose the backup than have
  PostgreSQL go down“ [P\*]. **`repo1` bleibt dabei nicht lückenlos** (Annahme [A] widerlegt, §17.3 [M]): Die verworfenen Dateien
  fehlen zum Teil auch dort. Nach einem Ausfall darum eine Vollsicherung in **beide** Ziele (`docs/betrieb.md` §17.2). Bei 0,3–5 GB
  WAL je Tag reichen 32 GB für eine bis mehrere Wochen; der Alarm kommt nach 15 min.
- **Platte allgemein:** `repo1`, Spool und `pg_wal` liegen auf dem Root-Dateisystem; der Wächter meldet dort ab 80 % oder unter
  40 GiB frei (P6 = 1). Der Restore-Test prüft vorher freien Platz für eine Kopie (Größe × 1,5 + 2 GB wie M6-08 §4c).

## 9. Lokale Prüfung bei Otto (Auftrag Punkt 8)

Ein eigenes Compose-Projekt **`earthx-wal-check`** aus `deploy/pgbackrest/compose.check.yaml` (PR 2), getrennt von Ottos Stack:
eigene Volumes und Netze, **keine veröffentlichten Ports**; Compose nur über eine Variable `$dc` mit festem Projektnamen wie in M6-17b
§5.1. Dienste: `pg` (gebaut aus `compose/postgres` des Branches, also mit pgBackRest; Prüfsummen an), `s3` (MinIO mit Versionierung
und Object Lock COMPLIANCE, Bucket mit einer kurzen Sperre von 1 Tag; Image per Digest aus Ottos Pull, wie Keycloak K10 [S: die Pflege
der Community-Images von MinIO ist seit 2025 unsicher; für eine lokale Probe genügt ein fester Stand]). MinIO ist **nur Wegwerf-Ziel
in diesem Projekt**, mit festem Digest und ohne veröffentlichte Ports (Auflage c).

**Warum nicht Garage aus Ottos Stack (Auflage c):** Die Proben, auf die es ankommt, brauchen versionierte Buckets mit Object Lock:
`expire` darf unter Lock nur Löschmarken setzen, und `--repo-target-time` liest das Repo über `ListObjectVersions` und `GetObject`
mit `versionId` wie zu einem früheren Zeitpunkt (§4.2, §4.3). Garage (`dxflrs/garage:v2.4.1` in `docker-compose.yml`) unterstützt
weder Versionierung noch Object Lock [S: Garages Tabelle der S3-Kompatibilität; `garagehq.deuxfleurs.fr` ist aus der Sitzung nicht
erreichbar]. Ohne Versionen gäbe es keine Probe dieses Wegs. Dazu bliebe Ottos Garage unberührt: ein eigener Bucket dort hieße ein
Eingriff in den laufenden Stack, gegen „kein up/down“ außerhalb des Wegwerf-Projekts. Wegwerf-Secrets nur in `$out`.

Geplante Blöcke (geschrieben mit PR 2, dann mit Aufruf `-Pr <n> -Name …`):

| Block | Schritte | erwartet |
|---|---|---|
| `m6-23-wal-start` | `up -d`; Bucket mit Lock; `stanza-create`; `check`; Vollsicherung in `repo1` und `repo2`; Last mit `pgbench` (im Image) plus Marken | `stanza ok`, zwei `full backup`, Unterschlüssel `ok` |
| `m6-23-wal-pitr` | Wegwerf-Restore aus `repo2` und aus `repo1` auf einen Zeitpunkt zwischen zwei Marken; `--db-include` für eine Probe-Datenbank `keycloak` mit Dump und Einspielen; `pg_amcheck`, Prüfsummen | Marke A ja, B nein; `amcheck ok`, `checksums on`; Zeiten |
| `m6-23-wal-ausfall` | `s3` stoppen, Last erzeugen: Abfrage des Wächters meldet nach Ablauf der (im Test kurzen) Frist; `pg_wal` wächst; mit kleiner `archive-push-queue-max` verwirft pgBackRest; `s3` starten, Archiv holt auf; `expire` unter Lock setzt nur Löschmarken (Versionen bleiben, `mc ls --versions`); ein „Angriff“ mit dem Schlüssel löscht ohne Version, Restore mit `--repo-target-time` geht | Befund kritisch, dann `ok`; Lücke nur in `repo2`; Löschmarken > 0, Versionen unverändert; Restore ok |
| `m6-23-wal-groesse` | Größe der WAL-Dateien nach erzwungenem Wechsel mit `archive_timeout=60` (10 min, eine Schreibung je 30 s): komprimierte Größe je Datei | Zahl in MB je Datei (geht in §5.3) |
| `m6-23-wal-ende` | `down -v` nur für `earthx-wal-check`; prüft, dass kein Container, Volume oder Netz des Projekts übrig ist | nichts übrig |

Die Blöcke lesen Ottos Datenbank **nicht** und starten nichts aus Ottos Stack. Die Ausnahme von „kein up/down“ (nur dieses Projekt,
nur diese Aufgabe) steht im Kopf jedes Blocks und ist Frage W13. Optional (W13 Option 2): Größe einer Vollsicherung mit Ottos Daten,
über denselben Weg wie `m6-08-rundlauf` (Dump in eine Kopie im Wegwerf-Projekt, dann Vollsicherung der Kopie); das ersetzt die
Annahme „35–50 %“ in §5.3 durch einen Messwert.

## 10. Neue Secrets und Einstellungen

| # | Secret | Datei unter `EARTHX_SECRETS_DIR` | Liest | Form (`check-secrets.sh`) |
|---|---|---|---|---|
| S26 | Schlüssel der Application `earthx-wal` bei Scaleway | `wal/s3_access_key`, `wal/s3_secret_key` | `postgres` (Einstieg, Compose-Secret) | wie S6; verschieden von S6 und von allen Schlüsseln bei Hetzner |
| S27 | Passphrase von `repo2` | `wal/cipher_pass` | `postgres` | eine Zeile, 64+ Zeichen `A-Za-z0-9+/=` |
| S28 | Herzschlag der Sicherung mit WAL | `monitoring/wal_heartbeat_url` | `earthx-wal` (Rechner) | wie S16; leer = aus |

S26 und S27 dürfen leer sein, solange `EARTHX_WAL_ARCHIVE` nicht `on` ist (W10, Muster `CLIENT_FILES` bei `EARTHX_ACCESS`).

**Einstellungen** (`compose.env`, `.env.prod.example`): `EARTHX_WAL_ARCHIVE` (`on`/`off`, Standard `off`), `EARTHX_WAL_BUCKET`
(Pflicht bei `on`), Region aus `EARTHX_BACKUP_REGION` (dasselbe Projekt). In `compose.prod.yaml` als `${…:-}` statt `${…:?}`, damit
`ci.yml` keine neuen Variablen braucht; die Pflicht prüft `check-secrets.sh`. **Neu in `check-secrets.sh`:** `EARTHX_SIGNUP=open`
nur mit `EARTHX_WAL_ARCHIVE=on` (die Bedingung „Sicherung mit WAL“ aus `adr/0043` §5.2 wird so maschinell geprüft) [A].

Wie verlangt für jedes neue Secret: `check-secrets.sh` (Listen, Formen, Leer-Regeln), `.env.prod.example`, `test_release_workflow.py`
(prüft den Gleichlauf der Platzhalter) und Platzhalter in `ci.yml` (W12).

## 11. Tests

**In der CI (pytest, ohne Server, ohne Scaleway):**

| Datei | Fälle |
|---|---|
| `backend/tests/test_deploy_wal.py` (neu) | Attrappen für `docker` und `pgbackrest` wie `test_deploy_backup.py`: Sicherung voll/differential je nach Tag, beide Ziele, Herzschlag nur bei Erfolg; Fehler in einem Ziel → kein Herzschlag, Exit 1; Sperre geteilt, exklusiv gehalten → Exit 4; kein Wert (Schlüssel, Passphrase, Bucket, URL) in Ausgabe oder Befehlszeilen der Attrappen; `restore` verweigert bei laufendem Container oder nicht leerem Volume; `restore-db` nur `keycloak`; Unterschlüssel mit ≥ 6 Nullbytes → `weak`; falsche Argumente → Exit 2 |
| `test_deploy_wal.py`, mit Docker (sonst übersprungen, wie `test_the_copy_builds_an_index…`) | im Image `earthx-postgres:ci`: `pgbackrest version` ≥ 2.59.3; PG-Version unterstützt; `wal_compression=zstd` geht; echter Rundlauf mit `repo1` als Verzeichnis: `stanza-create`, Vollsicherung, Marken, Zeitpunkt-Wiederherstellung, Marke A ja, B nein; `--db-include`; ein Restore mit falscher Passphrase scheitert |
| `test_deploy_check_secrets.py` | S26–S28: fehlt, leer bei `on`, leer bei `off` erlaubt, Form, gleich S6; `EARTHX_WAL_ARCHIVE` nur `on`/`off`; `EARTHX_SIGNUP=open` ohne `on` → `FAIL` |
| `backend/tests/compose/test_compose_prod.py` | `postgres`: Einstieg, `archive_mode` aus der Variable, Volumes, Secrets, Netz `backup-out` mit `gw_priority`; kein Secret in `environment` |
| `test_deploy_watch.py` | ältestes `.ready` 16 min → kritisch, 14 min → ok; `pg_wal` 9 GB → Warnung; `archive_mode` aus → keine Prüfung |
| `test_deploy_setup.py` | Units `earthx-wal*` installiert und aktiviert; Firewall-Kette `EARTHX-BACKUP` mit 443 nur zu den aufgelösten Adressen, Rest geloggt und abgewiesen; kein Host und keine Adresse in den neuen Dateien |
| `test_release_workflow.py` | Platzhalter der neuen Dateien in `ci.yml` (bestehender Gleichlauf) |
| `test_deploy_backup.py` | `probe-bucket.sh` mit den neuen Proben (§4.2) |

**In der Sitzung [M] mit PR 1 und PR 2:** Rundlauf mit pgBackRest gegen den Postgres 16 der Sitzung (Verzeichnis als `repo1`, ein
lokaler S3-Ersatz als `repo2`, falls ein Image erreichbar ist), Gegenproben (Herzschlag trotz Fehler, Sperre nicht gehalten,
`archive-mode` nicht `off` in der Kopie). Die genaue Fassung aus PGDG zeigt erst der Bau in der CI, weil `apt.postgresql.org` aus der
Sitzung nicht erreichbar ist.

**Läufe vor „fertig“** (sortiert, nie zwei gleichzeitig): `backend/tests/compose/`, `backend/tests/test_decision_log_format.py`,
`test_deploy_backup.py`, `test_deploy_check_secrets.py`, `test_deploy_setup.py`, `test_deploy_wal.py`, `test_deploy_watch.py`,
`test_module_boundaries.py`, `test_plans_layout.py`, `test_release_workflow.py`; `ruff check backend`; `lint-imports`. Kein Frontend.

## 12. Schnitt (Auftrag Punkt 9)

| PR | Inhalt | Schätzung [A] |
|---|---|---|
| **Plan-PR** (dieser) | dieser Plan, Zeile im Entscheidungslog | — |
| **PR 1 Archiv und Sicherung** | `compose/postgres/Dockerfile`; `compose.prod.yaml` (`postgres`: Einstieg, `command`, Volumes, Secrets, Netz `backup-out`); `deploy/pgbackrest/` (`pgbackrest.conf`, `start.sh`), `deploy/backup/earthx-wal.sh` (`backup`, `check`, `info`), `deploy/systemd/earthx-wal.{service,timer}`; `setup.sh`; `check-secrets.sh`; `.env.prod.example`; `docker-user.sh` (Kette `EARTHX-BACKUP`); `watch.sh` (Archiv); `probe-bucket.sh`; Tests; `docs/betrieb.md` §9 (S26–S28), §10.6 (Go-Live WAL), §17 (Betrieb); `docs/go-live.md` (Phase P9 „Vor Stufe 3: WAL“); Nachträge `adr/0042` §6.4, `adr/0043` §7.5, `KLAERUNGEN.md` B8 (I16), M6-14 K8, M6-17a §3.2; Log; `ci.yml` nur nach W12 | ~450 Zeilen ohne Tests und Doku; über dem Richtwert, weil Firewall und Wächter dazukommen. Rückfall: Firewall in PR 2 |
| **PR 2 Wiederherstellung und Prüfung** | `earthx-wal.sh` (`restore-test`, `restore`, `restore-db`), Aufruf aus `earthx-backup restore-test`; `deploy/pgbackrest/compose.check.yaml`; Tests; `docs/betrieb.md` §6 (5a/5b), §12.3, §12.4; dieser Plan (§9 Blöcke, Befunde); Log | ~300 Zeilen ohne Tests und Doku |

**Reihenfolge am Server** (Go-Live, nach PR 1 und 2; nur Otto, Stufe 3 erst danach): Bucket, Application, Policy, Lebenszyklus,
Proben (Scaleway); S26–S28; Notfallpaket 6; `EARTHX_WAL_ARCHIVE=on`, Release (Neustart von Postgres); `earthx-wal stanza-create`;
`check`; Vollsicherungen in beide Ziele; Herzschlag S28 bei healthchecks.io; erster Restore-Test von Hand; erst dann
`EARTHX_SIGNUP=open` (Stufe 3).

## 13. Fragen an Otto

**W1 — Werkzeug?** (§2)
1. pgBackRest ≥ 2.60.1 aus PGDG im Image, Fassung fest, Bau bricht unter 2.59.3 ab **(Empfehlung)**
2. WAL-G (Binary von GitHub, libsodium); zwei Ziele als zwei Konfigurationen
3. Barman (Server-Betrieb mit GPG), `barman-cloud` nur mit serverseitiger Verschlüsselung

**W2 — Wo läuft es?** (§3)
1. Im Postgres-Image; `archive_command` im Container; Secrets über einen Einstieg ins `tmpfs`; `release.yml` unverändert **(Empfehlung)**
2. Eigener Dienst als Repo-Host mit TLS (braucht trotzdem pgBackRest im Image)
3. Auf dem Rechner (nur über Repo-Host per SSH erreichbar)

**W3 — Ziele und Schlüssel?** (§4.1, §4.2)
1. `repo1` lokal (Volume) und `repo2` in einem **neuen** Bucket im Projekt `earthx-sicherung` (Lock COMPLIANCE 30 Tage, Lebenszyklus ohne Ablauf aktueller Versionen, Abbruch unvollständiger Uploads), eigene Application `earthx-wal` mit `ListBucket`, `GetObject`, `PutObject`, `DeleteObject` sowie zum Lesen alter Versionen (`--repo-target-time`) `ListBucketVersions` und `GetObjectVersion` (nicht `DeleteObjectVersion`) **(Empfehlung)**
2. Nur `repo2` (kein lokales Repo; jede Zeitpunkt-Wiederherstellung lädt aus Scaleway)
3. Derselbe Bucket wie der Dump, eigenes Präfix; der Lebenszyklus wird je Präfix geteilt, dieselbe Application bekommt `DeleteObject`

**W4 — Verschlüsselung?** (§4.4)
1. `repo2` mit `aes-256-cbc` und eigener Passphrase S27 im Notfallpaket, `repo1` unverschlüsselt wie `PGDATA`; Rotation nur bei Verdacht (neue Stanza) **(Empfehlung)**
2. Beide verschlüsselt (gleiche Passphrase)
3. Beide verschlüsselt, Rotation jährlich mit neuer Stanza

**W5 — Plan, Aufbewahrung, RPO?** (§5)
1. Je Ziel sonntags voll, sonst täglich differentiell; `repo1` 2, `repo2` 4 Vollsicherungen (Fenster 7–14 bzw. 21–28 Tage, Daten in `repo2` höchstens ~32 Tage); `archive_timeout` 60 s, RPO ≤ ~2 min **(Empfehlung)**
2. Wie 1, aber `archive_timeout` 300 s (RPO ≤ ~6 min, weniger früh geschlossene WAL-Dateien)
3. `repo2` nach Zeit, 30 Tage (Fenster immer ≥ 30 Tage, Daten bis ~39 Tage; `/privacy` müsste das sagen)

**W6 — Nächtlicher Dump?** (§6)
1. Bleibt als zweiter Weg, auch der Dump `keycloak` **(Empfehlung)**
2. Fällt nach dem ersten grünen Restore-Test mit pgBackRest weg
3. Nur noch wöchentlich

**W7 — Nachweis der Zeitpunkt-Wiederherstellung im Restore-Test?** (§7.1)
1. Kleine Datenbank `earthx_pitr` mit zwei Marken vor und nach dem Ziel-Zeitpunkt; die Kopie muss A haben und B nicht **(Empfehlung)**
2. Nur ein benannter Wiederherstellungspunkt (`pg_create_restore_point`) ohne Daten; geprüft wird nur, dass die Recovery dort anhielt
3. Keine Zeitpunkt-Wiederherstellung im Test, nur bis zum Ende des Archivs

**W8 — Nur `keycloak` zurück?** (§7.3)
1. Zeitpunkt-Wiederherstellung mit `--db-include=keycloak` im Wegwerf-Container, dann Dump und Einspielen nur dieser Datenbank, danach `account_sweep` **(Empfehlung)**
2. Nur aus dem nächtlichen Dump `keycloak.dump` (Stand der Nacht), Befehl `earthx-backup restore-db keycloak`
3. Beides

**W9 — Ausnahme von „nur über `gateway`“ für den Weg zu Scaleway?** (§4.5)
1. **I16:** `postgres` (pgBackRest) nur zum S3-Endpunkt der Sicherung aus der Konfiguration, über ein eigenes Netz `backup-out` mit Liste erlaubter Adressen in `docker-user.sh` (Muster I13), Nachtrag in B8 **(Empfehlung)**
2. Ausnahme ohne eigene Firewall-Regel; `postgres` geht wie heute über `default` hinaus
3. Keine Ausnahme: pgBackRest nur mit `repo1`, ein Prozess auf dem Rechner kopiert `repo1` mit rclone zu Scaleway (selbst gebaute Konsistenz, RPO = Takt der Kopie)

**W10 — Einführung ohne Sperre der Deploys?** (§10)
1. Schalter `EARTHX_WAL_ARCHIVE` (`off` bis zum Go-Live); S26/S27 dürfen bei `off` leer sein; `EARTHX_SIGNUP=open` nur mit `on` **(Empfehlung)**
2. Ab Merge von PR 1 Pflicht wie bei M6-08 (Deploys brauchen dann Bucket und Schlüssel)

**W11 — Schwellen?** (§8)
1. Kritisch nach 15 min ohne Archivierung, Warnung ab 8 GB `pg_wal`, `archive-push-queue-max` 32 GB, Herzschlag S28 täglich **(Empfehlung)**
2. Kritisch nach 30 min, Warnung ab 16 GB, Queue 64 GB
3. Andere Werte (bitte nennen)

**W12 — Platzhalter in `.github/workflows/ci.yml`?** Der Schritt „Production overlay resolves“ legt für jede Secret-Datei aus `compose.prod.yaml` einen Platzhalter an; ohne die drei neuen Pfade (`wal/s3_access_key`, `wal/s3_secret_key`, `wal/cipher_pass`) ist `test_release_workflow.py` in PR 1 rot.
1. Freigabe für PR 1, genau diese drei Pfade in der Liste der Schleife zu ergänzen, sonst nichts unter `.github/` **(Empfehlung)**
2. Otto ergänzt die Zeile selbst im Branch von PR 1
3. Anderer Weg (bitte nennen)

**W13 — Lokale Prüfung?** (§9)
1. Ausnahme von „kein up/down“ nur für das Projekt `earthx-wal-check` und nur diese Aufgabe (wie A11 in M6-17b), mit MinIO per Digest aus Ottos Pull, ohne veröffentlichte Ports; Blöcke start, pitr, ausfall, groesse, ende **(Empfehlung)**
2. Wie 1, dazu ein Block mit der Größe einer Vollsicherung von Ottos Daten (Dump in eine Kopie im Wegwerf-Projekt, ~15 min)
3. Keine lokale Prüfung; nur Sitzung und erster Lauf am Server

**W14 — Schnitt?** (§12)
1. Zwei Bau-PRs: PR 1 Archiv und Sicherung, PR 2 Wiederherstellung, Restore-Test und `local-check` **(Empfehlung)**
2. Ein Bau-PR mit getrennten Commits (~750 Zeilen ohne Tests und Doku)

## 13a. Antworten Ottos (18.12.2026)

**W1–W14 = 1**, mit drei Auflagen und einer Freigabe:

- **a) W5:** Fristen der Sicherungen mit `/privacy` und M6-14 abgleichen; wenn „Daten in `repo2` bis ~32 Tage“ nicht passt, Text oder
  Aufbewahrung angleichen und im Plan nennen. **Umgesetzt:** der Text, §4.3 („spätestens 32 Tage nach einer Löschung“, Nachtrag M6-14).
- **b) W9 / I16:** Nach dem Bau hat `postgres` keinen anderen Weg nach außen als `backup-out` zum Endpunkt der Sicherung; geht es heute
  über `default` hinaus, wird das geschlossen, mit Test, und im Nachtrag zu B8 beschrieben. **Umgesetzt:** §4.5, §16, B8 I16.
- **c) W13:** MinIO nur als Wegwerf-Ziel im Projekt `earthx-wal-check`, Image mit festem Digest, ohne veröffentlichte Ports; im Plan
  kurz begründen, warum nicht Garage. **Umgesetzt:** §9 (Blöcke mit PR 2).
- **W12:** Freigabe nur für PR 1 und nur dafür, die drei Pfade `wal/s3_access_key`, `wal/s3_secret_key`, `wal/cipher_pass` in der
  Liste der Schleife in `.github/workflows/ci.yml` zu ergänzen; sonst nichts unter `.github/`.

## 14. Reihenfolge

1. Dieser Plan im Draft-PR, Fragen W1–W14.
2. Nach den Antworten: Nachträge (`adr/0042` §6.4, `adr/0043` §7.5, B8, M6-14 K8, M6-17a §3.2), Log-Zeile mit den Antworten.
3. PR 1, Läufe nach §11.
4. PR 2 mit den `local-check`-Blöcken, Läufe nach §11.
5. Otto: `local-check`; Befunde in diesen Plan.
6. Go-Live am Server (§12), vor Stufe 3.

## 15. Quellen

**Im Repo (P):** wie unter „Grundlage“.

**P\* (pgBackRest, `https://raw.githubusercontent.com/pgbackrest/pgbackrest/…`, gelesen 18.12.2026):** `main/README.md`,
`main/doc/xml/news.xml` (Abschnitte `release-2-60-1`, `release-2-60-0`, `weak-encryption`, `release-2-59-0`, `will-continue`,
`maintenance-update`, `no-longer-maintained`), `main/doc/xml/release.xml`, `main/doc/xml/user-guide.xml` (Abschnitte `multi-repo`,
`repo-target-time`, Restore Selected Databases), `release/2.60.1/doc/xml/reference.xml`, `release/2.60.1/src/postgres/version.auto.h`,
`release/2.60.1/src/storage/s3/storage.c`, `release/2.60.1/src/storage/s3/write.c`,
`release/2.60.1/src/command/archive/push/push.c`, `release/2.60.1/src/command/archive/push/file.c`.

**P\* (Pakete):** `https://deb.debian.org/debian/pool/main/p/pgbackrest/`, `…/pool/main/b/barman/`;
`https://deb.debian.org/debian/dists/{trixie,trixie-updates,trixie-backports,forky,sid}/main/binary-amd64/Packages.xz`,
`https://deb.debian.org/debian-security/dists/trixie-security/main/binary-amd64/Packages.xz`; Changelog in
`pgbackrest_2.55.1-1.debian.tar.xz`; `https://raw.githubusercontent.com/docker-library/postgres/master/16/trixie/Dockerfile`.

**P\* (WAL-G, Barman):** `https://raw.githubusercontent.com/wal-g/wal-g/master/docs/PostgreSQL.md`, `…/docs/README.md`;
`https://raw.githubusercontent.com/EnterpriseDB/barman/master/RELNOTES.md`.

**P\* (Scaleway, `https://raw.githubusercontent.com/scaleway/docs-content/main/pages/object-storage/…`):**
`access-control/bucket-policies.mdx` (30.07.2025), `access-control/s3-iam-permissions-equivalence.mdx`,
`data-protection/object-lock.mdx` (21.05.2026), `data-protection/versioning.mdx` (20.05.2026),
`storage-classes/lifecycle-rules-reference.mdx` (03.11.2026), `faq.mdx`.

**P\* (PostgreSQL 16, `https://raw.githubusercontent.com/postgres/postgres/REL_16_STABLE/doc/src/sgml/…`):** `config.sgml`
(`archive_mode`, `archive_timeout`, `wal_compression`), `func.sgml` (`pg_ls_archive_statusdir`).

**S:** Fassung von pgBackRest in PGDG für `trixie-pgdg`; aktuelle Fassung von WAL-G; CVE-2021-38599 (M6-Plan §4.4); Pflege der
Community-Images von MinIO; Object Lock in Garage; Sperren von pgBackRest; Rotation der Passphrase nur mit neuer Stanza; Preise
und Freimenge bei Scaleway (M6-08 §8).

**P\* (Docker, für §16):** `https://raw.githubusercontent.com/docker/docs/main/content/reference/compose-file/container-spec.md`
(`gw_priority`), `…/content/manuals/engine/release-notes/28.md` (28.0.0: `gw-priority`, `GwPriority`);
`https://raw.githubusercontent.com/docker/compose/v2.32.4/go.mod` und `…/v2.33.0/go.mod` (compose-go 2.4.7 und 2.4.8),
`https://raw.githubusercontent.com/compose-spec/compose-go/v2.4.8/schema/compose-spec.json` (`gw_priority`, in 2.4.7 nicht).

## 16. Bau PR 1 (18.12.2026)

Gebaut im selben Draft-PR #582 wie der Plan: Die Sitzung darf nur ihren eigenen Branch pushen, ein zweiter PR aus ihm ginge nicht.
PR 2 kommt in eine neue Sitzung oder auf Ottos Wunsch auf diesen Branch nach dem Merge.

### 16.1 Was gebaut ist

| Teil | Dateien |
|---|---|
| Image | `compose/postgres/Dockerfile`: pgBackRest und `ca-certificates` aus PGDG; der Bau bricht unter 2.59.3 ab (Meldung vom 04.10.2026) und legt Repo, Spool und Log für `postgres` an |
| Compose | `compose.prod.yaml` (`postgres`): Einstieg `deploy/pgbackrest/start.sh`, `archive_mode` aus `EARTHX_WAL_ARCHIVE` (Standard `off`), `archive_command`, `archive_timeout=60`, `wal_compression=zstd`; Volumes `pgbackrest-repo`, `pgbackrest-spool`; tmpfs `/etc/pgbackrest/conf.d`; Secrets S26, S27; Netz `backup-out` (Bridge `br-earthx-bk`) mit `gw_priority` |
| pgBackRest | `deploy/pgbackrest/pgbackrest.conf` (`repo1`, Async, Warteschlange 32 GiB, zst, `[global:backup]`); `deploy/pgbackrest/start.sh` (schreibt die Rolle und mit `on` `repo2` samt Schlüsseln ins tmpfs, nur für `postgres` lesbar, dann `docker-entrypoint.sh`) |
| Rechner | `deploy/backup/earthx-wal.sh` (`backup`, `check`, `info`, `stanza-create`), `deploy/systemd/earthx-wal.{service,timer}` (02:15 UTC), `setup.sh` (Installation, Timer, Mindestfassungen), `check-secrets.sh` (S26–S28, Schalter, `EARTHX_SIGNUP=open` nur mit `on`), `.env.prod.example` |
| Firewall | `deploy/firewall/docker-user.sh`: Kette `EARTHX-BACKUP` (nur 443 zum Endpunkt und DNS, nichts bei `off`), aufgefrischt mit `--relay` (Timer `earthx-auth-egress`) |
| Wächter | `deploy/monitoring/watch.sh`: kritisch ab 15 min ohne Archivierung und bei `on` ohne `archive_mode`, Warnung ab 8 GiB `pg_wal` |
| CI | `.github/workflows/ci.yml`: nur die drei Pfade in der Schleife der Platzhalter (W12) |
| Doku | `docs/betrieb.md` §9.1 (S26–S28), §9.4, §10.6, §17; `docs/go-live.md` P9; Nachträge `adr/0042` §6.4, `adr/0043` §7.5, `KLAERUNGEN.md` B8 (I16), M6-14 K8, M6-17a §3.2; Log |

### 16.2 Abweichungen vom Plan

1. **Fassung nicht exakt gepinnt:** PGDG hält je Paket nur die neueste Fassung; ein Pin auf `2.60.1-…` bräche den Bau beim nächsten
   Update. Fest sind die Untergrenze 2.59.3 im Bau und der Digest von `EARTHX_IMAGE_POSTGRES` auf dem Server (M6-07).
2. **Ein Timer** um 02:15 UTC für beide Ziele nacheinander statt zweier Zeiten (§5.1): Ein Ziel, das ausfällt, hält das andere nicht
   auf, und beide liegen sicher hinter dem Dump (01:15).
3. **`repo2` nur in `start.sh`:** Jede Option `repo2-*` lässt pgBackRest ein `repo2` erwarten; darum steht in `pgbackrest.conf` nur
   `repo1`, und `repo2` schreibt `start.sh` erst mit `on` in `/etc/pgbackrest/conf.d` (tmpfs, statt `/run/earthx-pgbackrest`).
4. **`probe-bucket.sh` kommt mit PR 2,** zusammen mit dem Restore-Test; der Bucket wird ohnehin erst nach PR 2 angelegt (`go-live.md` P9).
5. **Keine Statusdatei für `EARTHX-BACKUP`:** Anders als beim Relay hält `release.sh` nicht an, wenn die Kette fehlt; ohne Kette fehlt
   `postgres` nur der Weg zu Scaleway, und der Wächter meldet das Archiv nach 15 min. Ohne die Kette greift für `br-earthx-bk` wie für
   jede Bridge `EARTHX-EGRESS` (keine privaten Netze).
6. **Mindestfassungen:** `gw_priority` gibt es ab Compose 2.33.0 (compose-go 2.4.8) und Docker 28.0 [P\*]. `setup.sh` verlangt jetzt
   Compose 2.33.0 (statt 2.24.4) und prüft Docker 28.1, das das Image-Mount des Proxys schon brauchte.
7. **`.env.prod.example`:** `EARTHX_WAL_ARCHIVE=` leer (der Test erlaubt dort keine Werte); leer heißt `off`, überall.
8. **`EARTHX_WAL_OWNER`** nimmt `user:group` (Standard `postgres:postgres`), damit der Test als beliebiger Nutzer läuft.
9. **`init: true` für `postgres`** (19.12.2026, nach Ottos Lauf): Der Init von Docker ist PID 1, nicht der Postmaster; sonst
   startet jeder Fehler von `archive-async` Postgres neu (§16.3).

### 16.3 Befunde in der Sitzung [M]

Gemessen mit Postgres 16.16 aus `postgis/postgis:16-3.7` und pgBackRest 2.60.1, das die Sitzung selbst gebaut hat, weil
`apt.postgresql.org` aus ihr nicht erreichbar ist (Quelltext `pgbackrest_2.60.1.orig.tar.gz` aus `deb.debian.org`). Ob der Bau aus PGDG
geht, zeigt erst die CI (Job mit `earthx-postgres:ci`) und Ottos Block unten.

- **`repo1`:** `stanza-create`, `check`, Voll- und Differentialsicherung mit `start.sh` und `pgbackrest.conf` des Branches; Wiederherstellung
  auf einen Zeitpunkt zwischen zwei Marken: die erste da, die zweite nicht, Cluster aus der Recovery. Derselbe Lauf ist jetzt
  `test_the_image_archives_with_start_sh_and_restores_to_a_point_in_time` (76 s ohne Init, 18 s mit Init, unten).
- **`repo2` gegen ein Wegwerf-S3** mit Versionierung und Object Lock COMPLIANCE (1 Tag), TLS, einem Schlüssel nur mit den sechs Rechten
  aus §4.2: `stanza-create` in beiden Zielen, Voll- und Differentialsicherung, Cipher `aes-256-cbc` nur in `repo2`; Unterschlüssel:
  2 gefunden, 0 schwach; Zeitpunkt-Wiederherstellung aus `repo2` (`--repo=2 --type=time`) mit derselben Prüfung der Marken. `expire`
  unter der Sperre: 11 Löschmarken, 73 Versionen bleiben, **ohne** `DeleteObjectVersion`. Der erste `check` dauerte 60 s (erklärt unten:
  Absturz ohne Init).
- **`earthx-wal`** gegen diesen Container: `check`, `info` (`subkeys repo2: ok`), `backup` (beide Ziele, `check`, `heartbeat: off`),
  je Exit 0; pgBackRest gibt Schlüssel als `<redacted>` aus, das Skript den Bucket als `<bucket>`.
- **`gw_priority`:** Container an `default`, einem internen Netz und `out` (`gw_priority: 1`): genau ein Standardweg, über `out`.
- **Wächter:** Die Abfrage läuft gegen Postgres 16 (`on|-1|117440886`); Ziel gestoppt, WAL-Wechsel: die älteste `.ready` war nach 75 s
  79 s alt; nach dem Start des Ziels holte das Archiv auf (`-1`).
- **Absturz von Postgres ohne Init (19.12.2026, nach Ottos Lauf):** Im Container war der Postmaster PID 1. `archive-async` startet einen
  Hintergrundprozess von pgBackRest, der seinen Elternprozess überlebt; als Waise fällt er an PID 1. Endet er mit einem Fehler (hier 103,
  Stanza fehlt oder Ziel nicht erreichbar), meldet Postgres `server process (PID …) exited with exit code 103` und `terminating any other
  active server processes` und startet alle Prozesse neu: Der Postmaster hält jeden Kindprozess, der nicht mit 0 oder 1 endet, für
  abgestürzt [P\*, `postmaster.c` REL_16_STABLE, `CleanupBackend` → `HandleChildCrash`]. Gemessen: Ziel gesperrt (`chmod 000` auf das
  Archiv), WAL-Wechsel, 20 s gewartet: ohne Init **3 Abstürze**, mit Init (`docker-init` als PID 1) **0** [M]. Am Server hätte jede
  Störung bei Scaleway Postgres wiederholt neu gestartet. **Behoben in PR 1:** `init: true` für `postgres` in `compose.prod.yaml`; Test
  in `test_compose_prod.py`, und der Test mit dem Image läuft mit `--init` und prüft genau diesen Fall (ohne `--init` rot, gegengeprüft).
  Der Block `m6-23-wal-repo1` startet seinen Container jetzt ebenfalls mit `--init`.
- **Die 60 s von `stanza-create` und `check` (Frage Ottos):** Folge desselben Fehlers, nicht von `archive_timeout`. Beim ersten Start
  archiviert Postgres schon WAL, bevor es die Stanza gibt; `archive-push` scheitert, die Waise endet mit 103, Postgres stürzt ab und
  startet neu (im Fenster nicht sichtbar, weil der Block nur die Zeilen von `pitr.sh` zeigt; das Log des Containers liegt in `postgres.txt` des Laufs). Nach `stanza-create` wartet `check`
  auf das WAL seines eigenen Wechsels; der neue Archiver nahm die Arbeit erst nach seinem Weckintervall wieder auf
  (`PGARCH_AUTOWAKE_INTERVAL` 60 s [P\*, `pgarch.c`]; dass ihn der Wechsel nicht früher weckte, ist Ableitung [A]). Gemessen [M]: ohne Init
  `check` 60 s, auch mit `archive_timeout=30` (also nicht `archive_timeout`); mit Init `check` **1 s**, die Wiederherstellung im Test mit
  dem Image dauert damit 18 s statt 76 s. **Am Server** (mit `init: true`) ist beim ersten Einschalten (`docs/betrieb.md` §10.6 Schritt 9)
  `check` darum in Sekunden zu erwarten; bis zu 60 s sind möglich, wenn der Archiver nach den Fehlern vor der Stanza gerade wartet.
- **MinIO:** `minio/minio` gibt es auf Docker Hub nicht mehr („repository does not exist“). Die Sitzung nahm den Fork `pgsty/minio`;
  das Image für Ottos Prüfung in PR 2 ist Frage P1 unten.

### 16.4 Lokale Prüfung von PR 1

Der Block baut das Postgres-Image des Branches unter eigenem Namen, startet daraus einen Wegwerf-Container **ohne Netz und ohne Ports**
mit `start.sh` und `pgbackrest.conf` des Branches und prüft `repo1`: Fassung, Stanza, Voll- und Differentialsicherung, Zeitpunkt-
Wiederherstellung, Prüfsummen, `pg_amcheck`. Kein `docker compose`, nichts aus Ottos Stack, keine Datenbank Ottos; Image und Container
heißen `earthx-wal-check…` und werden am Ende entfernt (Ausnahme W13 = 1, nur für dieses Projekt). `repo2` gegen MinIO, Ausfall und
Größe kommen mit PR 2 (§9).

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 582 -Name m6-23-wal-repo1`

<!-- local-check:m6-23-wal-repo1 -->
```powershell
# M6-23 PR 1 (Plan 16.4): pgBackRest im Postgres-Image des Branches; repo1, Voll- und Differentialsicherung, Zeitpunkt.
# Ausnahme W13 = 1: ein Wegwerf-Image earthx-wal-check/postgres:pr1 und ein Wegwerf-Container earthx-wal-check-pg, ohne
# Netz, ohne Ports, ohne compose; Ottos Stack und seine Datenbank bleiben unberuehrt. Am Ende wird beides entfernt.
# Ausgabe nur feste Woerter, Zahlen und Zeiten.
$image = 'earthx-wal-check/postgres:pr1'
$name = 'earthx-wal-check-pg'
$repo = (Get-Location).Path
$script = @'
set -euo pipefail
q() { psql -X -A -t -q -v ON_ERROR_STOP=1 -U t -d t -c "$1"; }
r() { psql -X -A -t -q -h /tmp -p 5499 -U t -d t -c "$1"; }
pgbr() { pgbackrest --stanza=earthx "$@"; }
pgbackrest version
echo "checksums $(q 'SHOW data_checksums')"
echo "archive $(q 'SHOW archive_mode') compression $(q 'SHOW wal_compression')"
t=$(date +%s); pgbr stanza-create >/dev/null; pgbr check >/dev/null; echo "stanza: ok, $(( $(date +%s) - t )) s"
t=$(date +%s); pgbr --repo=1 --type=full backup >/dev/null; echo "backup full: ok, $(( $(date +%s) - t )) s"
q 'CREATE TABLE marker (word text)'
q "INSERT INTO marker SELECT 'A' || g FROM generate_series(1, 100000) g"
sleep 1
target=$(q "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")
sleep 1
q "INSERT INTO marker VALUES ('B')"
t=$(date +%s); pgbr check >/dev/null; echo "archive: B archived, $(( $(date +%s) - t )) s"
t=$(date +%s); pgbr --repo=1 --type=diff backup >/dev/null; echo "backup diff: ok, $(( $(date +%s) - t )) s"
echo "backups $(pgbr --repo=1 info | grep -c 'backup: ')"
t=$(date +%s)
pgbr --repo=1 --type=time "--target=$target" --target-action=promote --pg1-path=/tmp/pitr restore >/dev/null
pg_ctl -D /tmp/pitr -l /tmp/pitr.log -w start -o "-c port=5499 -c listen_addresses='' -k /tmp -c archive_mode=off" >/dev/null
for _ in $(seq 1 120); do [ "$(r 'SELECT pg_is_in_recovery()')" = f ] && break; sleep 1; done
echo "restore: ok, $(( $(date +%s) - t )) s"
echo "recovery $(r 'SELECT pg_is_in_recovery()')"
echo "markers A $(r "SELECT count(*) FROM marker WHERE word LIKE 'A%'") B $(r "SELECT count(*) FROM marker WHERE word = 'B'")"
echo "checksums restored $(r 'SHOW data_checksums')"
pg_amcheck -h /tmp -p 5499 -U t -d t --install-missing >/dev/null && echo 'amcheck: ok'
pg_ctl -D /tmp/pitr -m fast -w stop >/dev/null
'@
[IO.File]::WriteAllText((Join-Path $out 'pitr.sh'), $script.Replace("`r`n", "`n"))
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
try {
  Write-Host 'build: Image des Branches mit pgBackRest (einige Minuten)'
  $t = Get-Date
  & docker build -t $image .\compose\postgres 2>&1 | ForEach-Object { "$_" } | Set-Content -Path (Join-Path $out 'build.txt') -Encoding UTF8
  if ($LASTEXITCODE -ne 0) { throw "build mit Exit $LASTEXITCODE; Einzelheiten in build.txt" }
  Write-Host ('build: ok, {0:N0} s' -f ((Get-Date) - $t).TotalSeconds)
  & docker rm -f -v $name 2>&1 | Out-Null
  & docker run -d --name $name --init --network none -e POSTGRES_USER=t -e POSTGRES_PASSWORD=t -e POSTGRES_DB=t -e POSTGRES_INITDB_ARGS=--data-checksums -v "${repo}\deploy\pgbackrest\start.sh:/earthx/pgbackrest-start.sh:ro" -v "${repo}\deploy\pgbackrest\pgbackrest.conf:/etc/pgbackrest/pgbackrest.conf:ro" -v "${out}:/p:ro" --tmpfs /etc/pgbackrest/conf.d:mode=0700 --entrypoint bash $image /earthx/pgbackrest-start.sh postgres -c archive_mode=on -c 'archive_command=pgbackrest --stanza=earthx archive-push %p' -c archive_timeout=60 -c wal_compression=zstd | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "docker run mit Exit $LASTEXITCODE" }
  $ready = $false
  for ($i = 0; $i -lt 120; $i++) {
    $logs = & docker logs $name 2>&1 | Out-String
    if ($logs -match 'PostgreSQL init process complete') {
      & docker exec $name pg_isready -q -U t -d t
      if ($LASTEXITCODE -eq 0) { $ready = $true; break }
    }
    Start-Sleep -Seconds 1
  }
  if (-not $ready) { throw 'postgres startet nicht; Einzelheiten in postgres.txt' }
  if ($logs -match 'postgres start: WAL archive off') { Write-Host 'start: ok, WAL archive off (repo2 aus)' } else { throw 'start.sh lief nicht' }
  $lines = & docker exec -u postgres $name bash /p/pitr.sh 2>&1 | ForEach-Object { "$_" }
  $code = $LASTEXITCODE
  $lines | Set-Content -Path (Join-Path $out 'pitr.txt') -Encoding UTF8
  $lines | Where-Object { $_ -match '^(pgBackRest|checksums|archive|stanza|backup|restore|recovery|markers|amcheck)' } | ForEach-Object { Write-Host $_ }
  if ($code -ne 0) { throw "pitr mit Exit $code; Einzelheiten in pitr.txt" }
} finally {
  & docker logs $name 2>&1 | ForEach-Object { "$_" } | Set-Content -Path (Join-Path $out 'postgres.txt') -Encoding UTF8
  & docker rm -f -v $name 2>&1 | Out-Null
  & docker image rm $image 2>&1 | Out-Null
  $ErrorActionPreference = $previous
}
$left = & docker ps -a -q --filter "name=$name"
if ($left) { throw 'Container ist noch da' }
Write-Host 'ende: Container und Image entfernt'
```
<!-- /local-check -->

Erwartet: `pgBackRest 2.59.3` oder neuer, `checksums on`, `archive on compression zstd`, `stanza: ok`, `backup full: ok`,
`archive: B archived`, `backup diff: ok`, `backups 2`, `restore: ok`, `recovery f`, `markers A 100000 B 0`, `checksums restored on`,
`amcheck: ok`, `ende: …`. Die Sekunden gehen als Messwert in §5.2. Zurück an die Sitzung: das Fenster oder `lauf.txt` (keine Werte).

### 16.4a Ergebnis Ottos (19.12.2026, 00:09, Stand `a4b84afa`)

**Grün.** `build` 13 s; `start: WAL archive off (repo2 aus)`; `pgBackRest 2.60.1`; `checksums on`; `archive on`, `compression zstd`;
`stanza: ok, 60 s`; `backup full` 1 s; `archive B` 0 s; `backup diff` 2 s; `backups 2`; `restore` 4 s; `recovery f`;
`markers A 100000 B 0`; `checksums restored on`; `amcheck ok`; Container und Image entfernt. Damit ist der Bau aus PGDG auf Ottos
Rechner belegt [M, Otto]. Die 60 s führten zum Befund „Absturz ohne Init“ (§16.3). Der Block hat seitdem `--init`; ein neuer Lauf
ist nicht nötig, er sollte dann `stanza: ok` in wenigen Sekunden zeigen.

### 16.5 Was lief

Ein Lauf mit den betroffenen Tests, Pfade sortiert: `backend/tests/compose/`, `test_ci_backend_shards.py`, `test_ci_model_cache.py`,
`test_ci_scope.py`, `test_decision_log_format.py`, `test_deploy_auth.py`, `test_deploy_auth_csp.py`, `test_deploy_backup.py`,
`test_deploy_check_secrets.py`, `test_deploy_dump_prune.py`, `test_deploy_harvest.py`, `test_deploy_harvest_prune.py`,
`test_deploy_release.py`, `test_deploy_setup.py`, `test_deploy_stop_and_block.py`, `test_deploy_wal.py`, `test_deploy_watch.py`,
`test_plans_layout.py`, `test_release_workflow.py`: **1707 bestanden, 6 übersprungen, 1 fehlgeschlagen**. Fehlgeschlagen ist
`test_deploy_backup.py::test_the_dump_uses_the_snapshot_of_the_count` (Fake mit `pg-steps.sh`, das dieser PR nicht ändert); allein und
die Datei dreimal hintereinander grün, also ein Wackler unter Last [M]. Übersprungen u. a. der Test mit dem Image (`earthx-postgres:ci`
fehlt in der Sitzung); mit dem Image der Sitzung (`EARTHX_TEST_POSTGRES_IMAGE`) bestanden, 18 s mit `--init`. `ruff check backend` ohne Befund;
`lint-imports` 19 Verträge eingehalten. `shellcheck` 0.12 der Sitzung: in den geänderten Skripten nichts außer SC2337, je Datei so oft
wie auf `main` (die CI hat eine ältere Fassung ohne diese Regel).

### 16.6 Fragen zu PR 2

**P1 — Image von MinIO für die lokale Prüfung (Auflage c):** `minio/minio` ist auf Docker Hub nicht mehr zu holen [M].
1. `pgsty/minio` (gepflegter Fork, Stand `RELEASE.2026-08-04`, mit `mc`), Digest aus Ottos Pull wie K10 **(Empfehlung)**
2. `quay.io/minio/minio`, falls Otto es noch holen kann (aus der Sitzung nicht erreichbar), Digest aus Ottos Pull
3. ein anderes S3 mit Object Lock (z. B. `versity/versitygw`), erst nach einer Probe in der Sitzung

**P2 — `CLAUDE.md`:** Dort stehen unter „Unverrückbar“ die Ausnahmen I13 bis I15; I16 steht nur in `KLAERUNGEN.md` B8 (Rang höher).
1. Otto ergänzt die Zeile selbst oder gibt sie frei („I13 bis I16“) **(Empfehlung)**
2. bleibt, wie es ist; B8 genügt

### 16.7 Antworten Ottos zu P1, P2 (18.12.2026)

- **P1:** `pgsty/silo`, der Nachfolger von `pgsty/minio`, mit dem Digest aus Ottos Pull. Der Block von PR 2 holt das Image per Digest,
  nur im Wegwerf-Projekt `earthx-wal-check`, ohne veröffentlichte Ports. Bedingung: Fehlen Versionierung oder Object Lock, meldet die
  Sitzung das vor PR 2.
  **Probe in der Sitzung [M]** (`pgsty/silo`, `RELEASE.2026-12-16T00-00-00Z`, Wegwerf-Container ohne Ports, danach entfernt): Bucket mit
  `mc mb --with-lock` hat Versionierung an; Standard-Aufbewahrung COMPLIANCE 1 Tag gesetzt und gelesen; zwei PUT ergeben zwei Versionen,
  jede COMPLIANCE gesperrt; DELETE ohne Version setzt eine Löschmarke; DELETE der gesperrten Version scheitert („WORM protected“), auch
  mit `--bypass` und mit dem Root-Zugang; eine alte Version ist mit `--version-id` lesbar (Weg von `--repo-target-time`); die Regeln
  „alte Versionen nach 1 Tag“ und „verwaiste Löschmarken“ nimmt der Lebenszyklus an. **Versionierung und Object Lock sind da;** PR 2
  kann auf Silo bauen. Das Image enthält `mc`. Offen für PR 2: Rechte eines eigenen Nutzers mit den sechs Aktionen aus §4.2 und TLS für
  pgBackRest (in der Sitzung mit `pgsty/minio` geprüft, §16.3).
- **P2 = 1:** Freigabe, in `CLAUDE.md` unter „Unverrückbar“ nur „I13 bis I15“ zu „I13 bis I16“ zu ändern, mit Verweis auf B8; sonst
  nichts an `CLAUDE.md`. Umgesetzt.
- **Wackler** `test_deploy_backup.py::test_the_dump_uses_the_snapshot_of_the_count`: im PR-Text als Beobachtung vermerkt; wird er in
  der CI rot, sichert Otto das Log vor einem neuen Lauf.

## 17. Bau PR 2 (19.12.2026)

Draft-PR [#584](https://github.com/oscipal/earthX/pull/584), Branch `claude/wal-restore-17976361557242`, gestapelt auf PR 1 (#582);
nach dessen Merge zeigt der PR auf `main`.

### 17.1 Was gebaut ist

- **`earthx-wal restore-test`** (§7.1): Marken in `earthx_pitr`, Wiederherstellung aus `repo2` bis T in einen Wegwerf-Container
  (Image und pgBackRest-Einstellungen des laufenden `postgres`, Netz `backup-out`, `--init`, 8 GB, 4 Threads, kein TCP), Prüfung
  Marke A ja / B nein, `pg_amcheck`, Prüfsummen, Zeilen von Plattform und `keycloak`, `verify --repo=1`, Bestand und Alter je
  Ziel (Warnung über 35 Tage in `repo2`), Unterschlüssel. RPO aus `pg_stat_archiver`, RTO vom Start der Kopie bis zum Ende ihrer
  Wiederherstellung. Geteilte Sperre; die Kopie wird immer entfernt.
- **`earthx-backup restore-test`** ruft den Teil nach dem Dump auf; scheitert er, kein Herzschlag S17 (§7.1: einer für beides).
  Bei `EARTHX_WAL_ARCHIVE=off` meldet `earthx-wal` „nothing to do“ mit Exit 0, der Dump-Teil allein zählt.
- **`earthx-wal restore [--time <UTC>]`** (§7.2): exklusive Sperre, verweigert bei laufendem Container des Projekts; ein
  `docker compose run --rm --no-deps -T postgres` mit Einstellungen und `current.env` des Releases. Darin verweigert ein kleines
  Skript ein nicht leeres `PGDATA` (Exit 3, nichts geändert), sonst `pgbackrest restore`; danach `up -d postgres` von Hand.
- **`earthx-wal restore-db keycloak --time <UTC>`** (§7.3): Wegwerf-Container mit `--db-include=keycloak`, `auth` anhalten,
  `DROP DATABASE … WITH (FORCE)`, `pg_dump -Fc` aus der Kopie in `pg-steps.sh restore`, `deploy/auth/db.sh`, Zeilen gleich, `auth`
  starten; jeder Fehler danach lässt `auth` angehalten. Zuletzt die Zahl der Konten in `identity` ohne Benutzer in `keycloak`.
- **`probe-bucket.sh --wal`** (§10.6 Schritt 5): dazu die Regel für abgebrochene Uploads, ein Upload in Teilen, DELETE ohne Version
  setzt eine Löschmarke (aktuell weg, Version lesbar), Liste der Versionen; DELETE einer Version weiter verweigert.
- **Lokale Prüfung:** `deploy/pgbackrest/compose.check.yaml` (Projekt `earthx-wal-check`, `pgsty/silo` per Digest, TLS mit
  Wegwerf-Zertifikat, beide Netze `internal`, keine Ports), `check.sh` (Schritte), `check-policy.json` (die sechs Aktionen aus §4.2);
  Blöcke §17.4.
- **Doku:** `docs/betrieb.md` §6 (5a/5b), §10.6 Schritte 5 und 12, §12.3 (Schritte 8, 9, Meldungen), §12.4 (5a, `restore-db`),
  §17.2 (Ausfall: Vollsicherung in beide); `docs/go-live.md` P9.3, P9.10.

### 17.2 Abweichungen vom Plan

- **Kopie ohne die `COPY_OPTIONS` von `pg-steps.sh`:** Sie setzen `wal_level=minimal`; damit verweigert Postgres das Abspielen
  („recovery aborted because of insufficient parameter settings“) [M]. Die Kopie startet nur mit `listen_addresses=''` und
  `archive_mode=off`.
- **`restore` ohne `--repo`:** pgBackRest nimmt die neueste passende Sicherung aus `repo1`, sonst `repo2`; nach Totalverlust warnt es
  zu `repo1` (`FileMissingError`) und nimmt `repo2` [M]. Der Restore-Test nimmt fest `--repo=2` (Nachweis des Ziels außer Haus).
- **`restore-db` liest aus `repo1`**, das Volume nur lesend in der Kopie; fehlt dort die passende Sicherung, nimmt pgBackRest `repo2`.
- **Die Kopie bekommt die `PGBACKREST_`-Variablen** des laufenden `postgres` (in der Produktion keine; die lokale Prüfung setzt
  Endpunkt und Port von Silo so).
- **Nicht gebaut:** Phasen des RTO (Download, Abspielen) und Abstand Marke A zum letzten Commit (§7.1 Schritte 5, 7); das Journal
  nennt das RTO gesamt. Der Image-Test von PR 1 bleibt ohne `--db-include` und ohne falsche Passphrase; beides deckt die lokale
  Prüfung bzw. die Sitzung [M].
- **`earthx_pitr`** hat die Spalten `id uuid` (Vorgabe `gen_random_uuid()`) und `at timestamptz`; die lokale Prüfung nimmt eine
  eigene Datenbank `earthx_check`, damit sich beide nicht stören.

### 17.3 Befunde in der Sitzung [M]

Gegen das Projekt `earthx-wal-check` mit einem in der Sitzung gebauten Image (pgBackRest 2.60.1, PGDG aus der Sitzung nicht
erreichbar) und Silo:

| Lauf | Ergebnis |
|---|---|
| `earthx-wal restore-test` | ok; RTO **5 s für 397 MB**; Marke A ja, B nein; `amcheck` ok; Prüfsummen an; `verify repo1` ok; Unterschlüssel ok |
| `earthx-wal restore-db keycloak --time` | ok; eine Zeile nach T war weg, 200 022 Zeilen gleich, `db.sh` lief |
| Totalverlust (Volumes `postgres-data`, `repo1`, Spool entfernt), `restore` | aus `repo2`, Warnung zu `repo1`; nach `up -d postgres` Recovery in 1 s beendet, letzte Zeile da, Zeitlinie 2, Prüfsummen an; `stanza-create` und `check` ok |
| `restore` mit Daten / falschem Datum / laufendem Container | Exit 3 / 2 / verweigert, nichts geändert |
| Blöcke `start` … `ausfall` (in Bash nachgestellt) | Stanza 2 s; Voll in beide; PITR aus `repo2` 2 s, aus `repo1` 3 s; `keycloak` allein 200 000 Zeilen gleich |
| `groesse` (alle 30 s eine Zeile, `archive_timeout=60`) | 11 WAL-Dateien in 600 s, **205 KB je Datei** nach zstd (bei Otto 64 KB, §17.6) |
| `ausfall` (Warteschlange 64 MiB) | 40 WAL-Dateien verworfen; danach `check` und `verify` beider Ziele ok, aber **Lücken: `repo1` 16, `repo2` 40 Dateien**; Vollsicherungen; `expire` 3 → 1 Voll; Angriff: Löschmarken ja, Löschen einer Version verweigert; Restore mit `--repo-target-time` ok, 2 000 000 Zeilen |

- **`repo1` bekommt beim Verwerfen auch Lücken.** Von 40 verworfenen Dateien fehlten **12–16** auch im lokalen Ziel (16 in der
  Sitzung, 12 bei Otto, §17.6), obwohl es erreichbar war; vermutlich gilt die Warteschlange für den asynchronen Upload als Ganzes, nicht je Ziel [A]. §8 und `docs/betrieb.md` §17.2 sind angepasst: nach einem Ausfall eine Vollsicherung in beide Ziele.
- **`verify` findet keine Lücken im WAL**, nur beschädigte Dateien. `check.sh gaps` zählt fehlende Segmente je Zeitlinie über
  `repo-ls`; auf dem Server zeigt die Warnung `dropped WAL file` im Journal von `postgres` den Fall.
- **WAL in Ruhe:** 205 KB je erzwungenem Wechsel in der Sitzung, 64 KB bei Otto; bei einer Schreibung je Minute 0,09–0,3 GB je
  Tag (§5.3).
- **Die 60 s aus PR 1** sind mit `init: true` weg: Stanza und `check` in 2 s.
- Der Bucket-Name erscheint in Zeilen von pgBackRest im Log der Kopie; `earthx-wal` gibt davon nur `FATAL`/`PANIC` weiter, gekürzt.

### 17.4 Lokale Prüfung von PR 2

Fünf Blöcke, in dieser Reihenfolge: `m6-23-wal-start`, `m6-23-wal-pitr`, `m6-23-wal-groesse`, `m6-23-wal-ausfall`, `m6-23-wal-ende`.
Sie laufen im Wegwerf-Projekt `earthx-wal-check` aus `deploy/pgbackrest/compose.check.yaml`: `postgres` mit dem Image des Branches,
`start.sh` und `pgbackrest.conf` des Branches, Archiv an; `s3` ist `pgsty/silo` per Digest (P1) als `repo2`, mit Versionen und
Object Lock COMPLIANCE (1 Tag), über TLS mit eigenem Zertifikat. **Keine veröffentlichten Ports**, beide Netze `internal`, eigene
Volumes; Ottos Stack und seine Datenbank bleiben unberührt. Compose läuft nur über `$dc` mit festem Projektnamen (Ausnahme W13 = 1,
nur für dieses Projekt). Die Schritte stehen in `deploy/pgbackrest/check.sh`, der Block ruft sie auf und zeigt die Zeilen. Der Block
`ausfall` setzt im Bucket Löschmarken mit dem Schlüssel von `earthx-wal` („Angriff“); danach ist `repo2` des Projekts nur noch über
`--repo-target-time` lesbar, darum kommt er zuletzt vor `ende`. `earthx-wal` selbst (läuft auf dem Server unter Linux) prüft die
Sitzung gegen dasselbe Projekt (§17.3).

Aufrufe, nacheinander:

- `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 584 -Name m6-23-wal-start`
- `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 584 -Name m6-23-wal-pitr`
- `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 584 -Name m6-23-wal-groesse`
- `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 584 -Name m6-23-wal-ausfall`
- `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 584 -Name m6-23-wal-ende`

<!-- local-check:m6-23-wal-start -->
```powershell
# M6-23 PR 2, Teil 1 von 5 (Plan 17.4): baut das Postgres-Image des Branches, startet das Wegwerf-Projekt earthx-wal-check,
# legt den Bucket mit Object Lock und den Nutzer earthx-wal an, Stanza, Daten, Vollsicherung in repo1 und repo2.
# AUSNAHME von kein up (W13 = 1, nur dieses Projekt): eigener Projektname, keine veroeffentlichten Ports, interne Netze,
# eigene Volumes. Ottos Stack bleibt unberuehrt. Compose laeuft ueber $dc mit festem Projektnamen.
# Die Dateien kommen nach $out\wal-check, damit das Projekt nach dem Rueckweg des Skripts weiterlaeuft; die Secrets dort
# sind Wegwerfwerte. Am Ende entfernt Teil 5 (m6-23-wal-ende) alles mit down -v.
function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $script:Lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
}
function Show { $script:Lines | Where-Object { $_ -match '^(bucket|stanza|checksums|data|backup|subkeys)' } | ForEach-Object { Write-Host $_ } }

foreach ($kind in @(@('ps', '-aq'), @('volume', 'ls', '-q'), @('network', 'ls', '-q'))) {
    Run (@('docker') + $kind + @('--filter', 'label=com.docker.compose.project=earthx-wal-check'))
    if ($script:Code -ne 0) { throw 'Docker antwortet nicht.' }
    if (@($script:Lines | Where-Object { $_ }).Count) { throw "Vom Projekt earthx-wal-check ist noch etwas da ($($kind[0])); erst Teil 5 (m6-23-wal-ende)." }
}

$check = Join-Path $out 'wal-check'
$secrets = Join-Path $check 'check-secrets'
New-Item -ItemType Directory -Force -Path $secrets | Out-Null
foreach ($name in @('compose.check.yaml', 'check.sh', 'check-policy.json', 'start.sh', 'pgbackrest.conf')) {
    Copy-Item -Path (Join-Path 'deploy\pgbackrest' $name) -Destination $check
}
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$noBom = New-Object System.Text.UTF8Encoding $false
function Put([string]$Name, [string]$Value) { [System.IO.File]::WriteAllText((Join-Path $secrets $Name), $Value, $noBom) }
function Bytes([int]$N) { $b = New-Object byte[] $N; $rng.GetBytes($b); $b }
function Hex([int]$N) { -join (Bytes $N | ForEach-Object { $_.ToString('x2') }) }
Put 's3_root_user' (Hex 12)
Put 's3_root_password' (Hex 24)
Put 's3_access_key' (Hex 12)
Put 's3_secret_key' (Hex 24)
Put 'auth_db_password' (Hex 32)
Put 'cipher_pass' ([Convert]::ToBase64String((Bytes 48)))

Write-Host 'build: Image des Branches mit pgBackRest'
$t = Get-Date
Run @('docker', 'build', '-t', 'earthx-wal-check/postgres:pr2', '.\compose\postgres')
if ($script:Code -ne 0) { throw "build mit Exit $($script:Code); Einzelheiten in docker.txt" }
Write-Host ('build: ok, {0:N0} s' -f ((Get-Date) - $t).TotalSeconds)

$dc = @('compose', '-p', 'earthx-wal-check', '-f', (Join-Path $check 'compose.check.yaml'))
$t = Get-Date
Run (@('docker') + $dc + @('up', '-d', '--wait', '--wait-timeout', '300', 'postgres'))
if ($script:Code -ne 0) { throw 'Das Projekt wurde nicht gesund (docker.txt); danach Teil 5.' }
Write-Host ('up: ok, {0:N0} s' -f ((Get-Date) - $t).TotalSeconds)
Run (@('docker') + $dc + @('logs', '--no-color', 'postgres'))
if (@($script:Lines | Where-Object { $_ -match 'postgres start: WAL archive on, repo1 and repo2' }).Count) { Write-Host 'start: WAL archive on, repo1 and repo2' } else { throw 'start.sh hat repo2 nicht geschrieben (docker.txt).' }
Run (@('docker') + $dc + @('exec', '-T', 's3', 'bash', '/earthx/check.sh', 'bucket'))
Show
if ($script:Code -ne 0) { throw 'Bucket ist gescheitert (docker.txt); danach Teil 5.' }
Run (@('docker') + $dc + @('exec', '-T', '-u', 'postgres', 'postgres', 'bash', '/earthx/check.sh', 'start'))
Show
if ($script:Code -ne 0) { throw 'start ist gescheitert (docker.txt); danach Teil 5.' }
Write-Host 'teil 1: ok; weiter mit m6-23-wal-pitr'
```
<!-- /local-check -->

Erwartet: `build: ok`, `up: ok`, `start: WAL archive on, repo1 and repo2`, `bucket: versioning Enabled`, `bucket: lock COMPLIANCE 1DAYS`,
`bucket: user earthx-wal with six rights`, `stanza: ok` in wenigen Sekunden, `checksums on, archive on, compression zstd`,
`data: … MB`, `backup full repo1: ok`, `backup full repo2: ok`, `subkeys repo2: 2 of 2`, `teil 1: ok`.

<!-- local-check:m6-23-wal-pitr -->
```powershell
# M6-23 PR 2, Teil 2 von 5 (Plan 17.4): Marken A und B um einen Zielzeitpunkt; der Cluster auf den Zeitpunkt aus repo2 und
# aus repo1, dann nur keycloak (--db-include), gedumpt und neben dem Original eingespielt und gezaehlt.
# Nur im Wegwerf-Projekt earthx-wal-check aus Teil 1 (W13 = 1), keine Ports; Ottos Stack bleibt unberuehrt.
function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $script:Lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
}
$start = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'm6-23-wal-pitr$', 'm6-23-wal-start')
$file = Join-Path $start 'wal-check\compose.check.yaml'
if (-not (Test-Path -LiteralPath $file)) { throw 'Keine Dateien von Teil 1 (m6-23-wal-start) gefunden.' }
$dc = @('compose', '-p', 'earthx-wal-check', '-f', $file)
Write-Host 'pitr: repo2, repo1, dann keycloak allein'
Run (@('docker') + $dc + @('exec', '-T', '-u', 'postgres', 'postgres', 'bash', '/earthx/check.sh', 'pitr'))
$script:Lines | Where-Object { $_ -match '^(markers|pitr|keycloak|slow)' } | ForEach-Object { Write-Host $_ }
if ($script:Code -ne 0) { throw "pitr mit Exit $($script:Code) (docker.txt)" }
Write-Host 'teil 2: ok; weiter mit m6-23-wal-groesse'
```
<!-- /local-check -->

Erwartet: `markers: A, target, B; archived`; je für `repo2` und `repo1`: `pitr repoN: … s (restore … s, start and recovery … s), recovery f, markers A`,
`checksums on`, `amcheck ok`; `keycloak alone: … s (…), dumped and restored, 200000 rows equal`; `teil 2: ok`. Dauert bei einer
Kopie Start und Recovery über 10 s, folgen Zeilen `slow <kopie>: …` aus ihrem Log (Zeitstempel der Phasen, Warnungen, langsame
`archive-get`), ohne Werte.

<!-- local-check:m6-23-wal-groesse -->
```powershell
# M6-23 PR 2, Teil 3 von 5 (Plan 17.4): 10 Minuten lang alle 30 s eine kleine Schreibung, archive_timeout=60; Groesse jeder
# archivierten WAL-Datei nach zstd (Messwert fuer Plan 5.3). Nur im Wegwerf-Projekt earthx-wal-check (W13 = 1).
function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $script:Lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
}
$start = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'm6-23-wal-groesse$', 'm6-23-wal-start')
$file = Join-Path $start 'wal-check\compose.check.yaml'
if (-not (Test-Path -LiteralPath $file)) { throw 'Keine Dateien von Teil 1 (m6-23-wal-start) gefunden.' }
$dc = @('compose', '-p', 'earthx-wal-check', '-f', $file)
Write-Host 'size: 10 Minuten'
Run (@('docker') + $dc + @('exec', '-T', '-u', 'postgres', 'postgres', 'bash', '/earthx/check.sh', 'size', '600'))
$script:Lines | Where-Object { $_ -match '^size' } | ForEach-Object { Write-Host $_ }
if ($script:Code -ne 0) { throw "size mit Exit $($script:Code) (docker.txt)" }
Write-Host 'teil 3: ok; weiter mit m6-23-wal-ausfall'
```
<!-- /local-check -->

Erwartet: `size: n WAL files in 600 s, … MB, … KB each (compressed)` mit n um 10; `teil 3: ok`. Die KB je Datei gehen in §5.3.

<!-- local-check:m6-23-wal-ausfall -->
```powershell
# M6-23 PR 2, Teil 4 von 5 (Plan 17.4): repo2 faellt aus. Postgres neu mit kleiner Warteschlange (64 MiB), s3 gestoppt, Last;
# die Abfragen des Waechters; pgBackRest verwirft ueber der Grenze; s3 wieder an, Aufholen, Luecken je Ziel, Vollsicherungen;
# expire unter Object Lock (nur Loeschmarken); Angriff mit dem Schluessel von earthx-wal (Loeschmarken, Version geschuetzt);
# Restore aus repo2 mit --repo-target-time vor dem Angriff. Nur im Wegwerf-Projekt earthx-wal-check (W13 = 1).
function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $script:Lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
}
function Show { $script:Lines | Where-Object { $_ -match '^(status|catchup|verify|gaps|backup|expire|versions|attack|restore|slow)' } | ForEach-Object { Write-Host $_ } }
$start = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'm6-23-wal-ausfall$', 'm6-23-wal-start')
$file = Join-Path $start 'wal-check\compose.check.yaml'
if (-not (Test-Path -LiteralPath $file)) { throw 'Keine Dateien von Teil 1 (m6-23-wal-start) gefunden.' }
$dc = @('compose', '-p', 'earthx-wal-check', '-f', $file)
$pg = @('docker') + $dc + @('exec', '-T', '-u', 'postgres', 'postgres', 'bash', '/earthx/check.sh')
$s3 = @('docker') + $dc + @('exec', '-T', 's3', 'bash', '/earthx/check.sh')

$env:EARTHX_WAL_CHECK_QUEUE_MAX = '64MiB'
Run (@('docker') + $dc + @('up', '-d', '--wait', '--wait-timeout', '300', 'postgres'))
Remove-Item Env:EARTHX_WAL_CHECK_QUEUE_MAX
if ($script:Code -ne 0) { throw 'postgres mit kleiner Warteschlange wurde nicht gesund (docker.txt)' }
Run (@('docker') + $dc + @('stop', 's3'))
if ($script:Code -ne 0) { throw 's3 hielt nicht an (docker.txt)' }
Write-Host 'ausfall: s3 gestoppt, 90 s Last'
Run ($pg + @('load', '90'))
Show
Run (@('docker') + $dc + @('logs', '--no-color', 'postgres'))
Write-Host ('drop: {0} WAL-Dateien verworfen' -f @($script:Lines | Where-Object { $_ -match 'dropped WAL file' }).Count)
Run (@('docker') + $dc + @('start', 's3'))
if ($script:Code -ne 0) { throw 's3 startete nicht (docker.txt)' }
Run ($pg + @('catchup'))
Show
if ($script:Code -ne 0) { throw "catchup mit Exit $($script:Code) (docker.txt)" }
Run ($pg + @('expire'))
Show
Run ($s3 + @('versions'))
Show
Run ($pg + @('now'))
$before = @($script:Lines | Where-Object { $_ -match '^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\+00$' })[0]
if (-not $before) { throw 'Keine Zeit aus dem Container (docker.txt)' }
Start-Sleep -Seconds 2
Run ($s3 + @('attack'))
Show
Run ($s3 + @('versions'))
Show
Run ($pg + @('rtt', $before))
Show
if ($script:Code -ne 0) { throw "rtt mit Exit $($script:Code) (docker.txt)" }
Write-Host 'teil 4: ok; weiter mit m6-23-wal-ende'
```
<!-- /local-check -->

Erwartet: `status: oldest .ready … s, pg_wal … MB, failed …` mit wachsendem `failed`; `drop: n WAL-Dateien verworfen` mit n > 0;
`catchup: check ok`; `verify repo1: ok`, `verify repo2: ok`; `gaps repo1: …`, `gaps repo2: …` (Lücken nach dem Verwerfen, in der
Sitzung in beiden, §17.3); `backup full repo1: ok`, `backup full repo2: ok`; `expire repo2: 3 full backups before, 1 after`;
`versions: … object versions, … delete markers`; `attack: delete without a version by earthx-wal: every backup file has a delete
marker`, `attack: delete of a version by earthx-wal refused`; danach mehr Löschmarken, gleich viele Versionen;
`restore with repo-target-time: … s (…), recovery f, 2000000 rows`; `teil 4: ok`.

<!-- local-check:m6-23-wal-ende -->
```powershell
# M6-23 PR 2, Teil 5 von 5 (Plan 17.4): entfernt das Wegwerf-Projekt earthx-wal-check mit down -v und das Image des Branches.
# AUSNAHME von kein down (W13 = 1, nur dieses Projekt). Ottos Stack bleibt unberuehrt; das Image pgsty/silo bleibt.
function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $script:Lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
}
$start = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'm6-23-wal-ende$', 'm6-23-wal-start')
$file = Join-Path $start 'wal-check\compose.check.yaml'
# Ohne die Dateien von Teil 1 kennt Compose das Projekt nur am Namen; down geht auch so.
if (Test-Path -LiteralPath $file) { $dc = @('compose', '-p', 'earthx-wal-check', '-f', $file) } else { $dc = @('compose', '-p', 'earthx-wal-check') }
Write-Host 'ende: entferne das Projekt earthx-wal-check'
Run (@('docker') + $dc + @('down', '-v', '--remove-orphans'))
if ($script:Code -ne 0) { throw "down mit Exit $($script:Code) (docker.txt)" }
foreach ($kind in @(@('ps', '-aq'), @('volume', 'ls', '-q'), @('network', 'ls', '-q'))) {
    Run (@('docker') + $kind + @('--filter', 'label=com.docker.compose.project=earthx-wal-check'))
    if (@($script:Lines | Where-Object { $_ }).Count) { throw "Vom Projekt ist noch etwas da ($($kind[0]))." }
}
Run @('docker', 'image', 'rm', 'earthx-wal-check/postgres:pr2')
Write-Host 'ende: kein Container, kein Volume, kein Netz des Projekts; Image entfernt'
```
<!-- /local-check -->

Erwartet: `ende: …`. Zurück an die Sitzung: das Fenster oder `lauf.txt` der fünf Läufe (keine Werte).

### 17.5 Was lief

- Ein Lauf, Pfade sortiert: `backend/tests/compose/`, `test_decision_log_format.py`, `test_deploy_backup.py`,
  `test_deploy_check_secrets.py`, `test_deploy_setup.py`, `test_deploy_wal.py`, `test_deploy_watch.py`, `test_local_check_script.py`,
  `test_plans_layout.py`, `test_release_workflow.py`: 1420 bestanden, 5 übersprungen (shellcheck nicht im PATH, Image
  `earthx-postgres:ci`, sshd, root).
- `ruff check backend` ohne Befund; `lint-imports` 19 Verträge eingehalten; `shellcheck` auf den geänderten Skripten ohne neuen
  Befund (SC2337 in `earthx-backup.sh` gab es vorher).
- Die Läufe aus §17.3 in der Sitzung; das Projekt `earthx-wal-check` und die Images der Sitzung sind danach entfernt.

### 17.6 Ergebnis Ottos (19.12.2026, 16:14–16:38, Stand `181e42eb`)

Alle fünf Blöcke grün, Projekt danach entfernt.

| Block | Ergebnis |
|---|---|
| `start` | Bau 2 s, `up` 13 s; Archiv an mit `repo1` und `repo2`; Bucket mit Versionierung, Sperre COMPLIANCE 1 Tag, Nutzer `earthx-wal` mit sechs Rechten; Stanza 1 s; 397 MB; Voll `repo1` 3 s, `repo2` 2 s; Unterschlüssel 2 von 2 |
| `pitr` | aus `repo2` **8 s**, aus `repo1` **46 s** (je Recovery beendet, Marke A, Prüfsummen an, `amcheck` ok); `keycloak` allein 45 s, 200 000 Zeilen gleich |
| `groesse` | 11 WAL-Dateien in 600 s, je **64 KB** komprimiert (§5.3) |
| `ausfall` | `pg_wal` 672 MB, 81 Fehlversuche, 40 Dateien verworfen; Aufholen ok; `verify` beider Ziele ok, aber **Lücken `repo1` 12, `repo2` 40**; Voll in beide ok; `expire` in `repo2` 3 → 1; 116 Versionen, 74 Löschmarken; Angriff: Löschmarken ja, Löschen einer Version verweigert; danach 116 / 91; Restore mit `--repo-target-time` 54 s, 2 000 000 Zeilen |
| `ende` | alles entfernt |

**Frage 1: Warum ist PITR aus `repo1` (46 s) langsamer als aus `repo2` (8 s)?** In der Sitzung nicht nachzustellen [M]: Mit demselben
Stand des Branches dauerten alle Kopien 2–4 s, aufgeteilt in Wiederherstellung 1–2 s und Start mit Recovery 2–3 s, auch `repo1` direkt
nach `repo2` und umgekehrt. An `repo1` selbst liegt es nach Ottos Zahlen nicht: Schnell war nur die **erste** Kopie des Laufs (`repo2`,
8 s); alle späteren brauchten 45–54 s, auch die aus `repo2` (`--repo-target-time`, 54 s). `keycloak` allein liest ebenfalls aus `repo1`.
Gemeinsam ist den späteren Kopien, dass sie im **selben Container** wie die vorige laufen, mit demselben Spool und derselben Sperre von
pgBackRest. Nach dem Anhalten einer Kopie läuft deren `archive-get` im Hintergrund noch weiter [M]. In der Sitzung bremste das die
nächste Kopie nicht; ob es auf Docker Desktop die 40 s sind (Warten auf die Sperre bzw. `archive-timeout`), ist nicht belegt [A].
`check.sh` nennt darum jetzt die beiden Phasen je Kopie und bei über 10 s die Zeilen ihres Logs (`slow …`).
**Am Server so nicht zu erwarten [A]:** `earthx-wal restore-test` und `restore-db` machen je Lauf genau eine Kopie, in einem eigenen
Container mit eigenem Spool, eigener Sperre und eigenem `/tmp`. Das entspricht der ersten Kopie hier (8 s für 397 MB). Das RTO am
Server misst der monatliche Restore-Test (`rto: …` im Journal).

**Frage 2:** Lücken in `repo1` als Bereich 12–16 von 40 in §17.3 und `docs/betrieb.md` §17.2.
**Frage 3:** Messwert in §5.3.
