# ADR 0042 — Betrieb auf einem Server

- **Status:** **Angenommen** von Otto am 2026-11-30 (§13a): G1–G6 jeweils Option 1 (Empfehlung), dazu drei Ergänzungen:
  - O-M2 hängt an M6-05 (Einrichtung des Resolvers), M6-13 prüft nur nach (§4.3);
  - O-K2 ist erledigt (§11);
  - AX42-2 und EX63-4 sind durch Ottos Screenshots belegt (P), vor der Wiedervorlage ECC neu zu prüfen (O-K4).
  - Die Antworten F1–F17 aus dem M6-Plan (§12a) und die Serverwahl vom 30.11.2026 sind Ottos Entscheidungen; dieses ADR hält sie mit Gründen fest.
- **Datum:** 2026-11-30
- **Aufgabe:** M6-02 laut `docs/plans/m6/m6-server-und-konten.md` §5. Die Nummer 0042 war beim Start frei: Auf `main` endet die Reihe mit 0041, die offenen PRs ([#473](https://github.com/oscipal/earthX/pull/473), [#476](https://github.com/oscipal/earthX/pull/476)) legen kein ADR an.
- **Autonomiestufe:** C. Kein Produktivcode.
  - Geändert sind dieses ADR, je ein „Nachtrag M6-02“ in den Dokumenten aus §14 und zwei Zeilen im Entscheidungslog.
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, `compose/`, `docker-compose.yml`, `.github/`, `.claude/`, `CODEOWNERS` und `CLAUDE.md`. Nichts ist bestellt, kein Konto angelegt, keine Quelle abgefragt (`adr/0002`).
- **Grundlage:**
  - M6-Plan, ganz, vor allem §3, §4, §10–§12a; `docs/plans/m6/m6-01-messung-rechenort.md` §9a, §9b.
  - `adr/0012` (K7), `adr/0015` §9.3, `adr/0022` §7.6, §8.5, `adr/0025` §6.5, `adr/0033` §13, §14.
  - `architekturplan.md` 12.1, 12.2, 15.3; `projektuebersicht.md` §16; `projektplan.md` §1.1; `KLAERUNGEN.md` B8, B9, B13.
- **Betroffen:** die Nachträge aus §14; die Aufgaben M6-03 bis M6-13 setzen dieses ADR um.

## Methode und Belegstufen

Belegstufen wie im M6-Plan und in `adr/0034`:

- **M:** in dieser Sitzung gemessen. In diesem ADR kommt M nicht vor; die Messwerte aus M6-01 hat Otto erhoben und stehen im Repo (dort P).
- **P:** am Primärdokument gelesen; im Repo mit Pfad. Abweichend davon zählen Ottos Angaben aus Produktseite und Konfigurator von Hetzner vom 30.11.2026 als P (Vorgabe Otto im Auftrag zu M6-02), Zitat „Otto, Konfigurator 30.11.2026“; die Screenshots liegen nicht im Repo. Der M6-Plan §10 führte frühere Preisangaben Ottos aus Suchtreffern noch als S.
- **P\*:** Primärseite über einen Hilfsagenten oder als Rohdatei von GitHub gelesen; Zitate sinngemäß, vor einer Annahme an der Quelle prüfen.
- **S:** Suchtreffer, Drittseite oder Vorwissen; Wortlaut nicht geprüft.
- **A:** eigene Ableitung.

Die Seiten `hetzner.com`, `docs.hetzner.com`, `postgresql.org` und `backblaze.com` waren aus der Sitzung nicht abrufbar (Verbindung abgelehnt, geprüft am 30.11.2026). Was nur dort steht, ist **S**. Die Doku von PostgreSQL und des Docker-Images ist als Quelltext auf GitHub gelesen (P\*). Preise stehen mit dem Datum der Quelle, alle netto.

---

## 0. Kurzfassung

1. **Ein dedizierter Server bei Hetzner:** AX42-1 in Falkenstein (FSN1), AMD Ryzen 7 PRO 8700GE mit 8 Kernen und 16 Threads, 64 GB DDR5 **ohne ECC**, 2 × 512 GB NVMe im RAID 1 (mdadm), 1 Gbit/s, Traffic unbegrenzt. Preis 97,30 € plus 1,70 € für die IPv4, also **99,00 € je Monat**, einmalig 49 € Einrichtung [P, Otto, Konfigurator 30.11.2026] (§4).
2. **ECC fehlt bewusst:** ECC kostet bei Hetzner in jeder Klasse rund 90 € je Monat mehr. Ausgleich: Postgres mit Daten-Prüfsummen ab dem ersten Start, nächtliche Sicherung mit Object Lock, monatlicher Restore-Test. **Wiedervorlage ECC vor der Bestellung** (§5.5, Nachtrag M6-13a vom 03.12.2026; vorher „in M6-14/M6-15, vor dem ersten Konto“).
3. **Standort gemessen (M6-01):** Von FSN1 sind AWS Frankfurt 5 ms, Wien 10 ms und Warschau 22 ms entfernt. Nachteil gegenüber Frankfurt: **+0,8 s nur bei kalten Kacheln aus Oregon**; für EU-Quellen abgeleitet rund +0,1 s (§4.3).
4. **Betrieb wie lokal:** Docker Compose mit Überlagerung für Produktion, Images aus GHCR per Digest, Deployment aus `main` nach grüner CI, Secrets als Dateien auf dem Server, Überwachung von außen plus Beszel, Proxy mit TLS (§6, §7).
5. **Harvest auf dem Server** über eine eigene GitHub-App (`adr/0025` §6.5 P2), täglich nachts; Erstbefüllung durch neues Ernten (§8; wieder offen, Vermerk in §8.3).
6. **Objektspeicher:** Hetzner Object Storage als verwalteter S3 (`adr/0012` K7) (§9).
7. **Skalierung:** in die Breite mit zustandslosen `worker` und `tiler` auf weiteren Servern, Postgres vertikal per Umzug. Wie ein dedizierter Server privat mit weiteren Servern verbunden wird, steht als Recherche in §10, ohne Entscheidung.
8. **Kosten Teil 1:** rund **107–108 € je Monat** netto, dazu 49 € einmalig (§11). Die Werte im M6-Plan §4.1 und §10 (46–57 € für den Server) sind überholt.
9. **Antworten Otto (30.11.2026):** G1–G6 = 1 (§13a): Bucket in FSN1, Sicherung bei Scaleway, Prüfsummen nur in Produktion, Alarm auf Prüfsummenfehler und `pg_amcheck`, `licenses/` ohne Einstufungen im Check der App.

---

## 1. Kontext und Frage

M6 Teil 1 bringt die Plattform auf einen Server (M6-Plan §1). Der Plan hat siebzehn Fragen gestellt; Otto hat sie am 30.11.2026 beantwortet (M6-Plan §12a). Am selben Tag wählte Otto einen konkreten Server (14:55) und bestätigte ihn nach der Messung M6-01 (VMs 15:26–16:40 MEZ; M6-01 F5 = 1). Dieses ADR fasst alles als Architekturentscheidung zusammen (`CLAUDE.md`: Architekturentscheidungen als ADR) und nennt, was offen bleibt.

Fest vorgegeben sind:

- Modulgrenzen und Importregeln (`architekturplan.md` 3.1);
- ausgehende Requests nur über `gateway`, außer zum eigenen Objektspeicher (B8, `adr/0015`);
- ein zustandsloser Worker-Kern (B9);
- keine Secrets, Adressen oder Domain im Repo;
- Deployment, Secrets und kostenpflichtige Dienste nie ohne Otto (Projektplan §1.1).

## 2. Kriterien

| # | Kriterium |
|---|---|
| Z1 | Eine Person betreibt alles; jeder Schritt ist im Handbuch und als Skript wiederholbar |
| Z2 | Lokal und Server gleich aufgebaut (`architekturplan.md` 12.1) |
| Z3 | Kosten im Verhältnis zum Bedarf aus M6-Plan §3 (10⁶ gelistete Einträge, A-Reihe bis ~1 TB Objekte) |
| Z4 | Nähe zu den EU-Quellen (`adr/0022` F1) |
| Z5 | Was nicht nachholbar ist, überlebt den Verlust des Servers |
| Z6 | Kein Lock-in: Umzug zu einem anderen Server oder Anbieter mit denselben Bausteinen |
| Z7 | Datenschutz: Anbieter in der EU mit AVV; keine Personendaten in Drittländern |

---

## 3. Entscheidungen im Überblick

Fragen im Wortlaut: M6-Plan §12. „= 1“ heißt Empfehlung angenommen.

| Frage | Antwort (Otto, 30.11.2026) | Abschnitt |
|---|---|---|
| F1 Anbieter | **2:** Hetzner Dedicated (AX) mit Hetzner Object Storage | §4.1 |
| F2 Messung | **1:** R1, R2 und R-H am Standort FSN1; gelaufen am 30.11.2026 | §4.3 |
| F3 Größe | **abweichend, neu 14:55:** AX42-1, 64 GB ohne ECC, 2 × 512 GB NVMe | §4.2, §5 |
| F4 Form | 1: Compose mit `compose.prod.yaml`, Images per Digest, systemd-Timer | §6.1 |
| F5 Deployment | 1, mit Bedingung: Workflow erst mit dem Auftrag der Aufgabe | §6.2 |
| F6 Öffentlichkeit | 1: Zugangssperre bis M6-12, dann lesen öffentlich | §7.1 |
| F7 Domain | 1: Otto wählt Namen und Registrar (EU, DNSSEC), ein Ursprung | §7.2 |
| F8 Secrets | 1: Dateien außerhalb des Checkouts, Notfallpaket, Deploy-Schlüssel nur in `production` | §6.3 |
| F9 Backups | 1: nächtlicher Dump mit Object Lock bei einem zweiten Anbieter; WAL erst in Teil 2 | §6.4 |
| F10 Überwachung | 1: externer Dienst und Beszel; Proxy-Log 7 Tage mit gekürzter IP | §6.5 |
| F11 Ausgehende IP | 1: eine feste Adresse, Reverse-DNS, Infoseite, keine Rotation | §7.3 |
| F12 Git-Weg | 1: P2 mit eigener GitHub-App, Pflicht-Check auf Datenpfade | §8.1 |
| F13 Takt | 1: täglich nachts; Doppelklick nur noch als Probelauf | §8.2 |
| F14 Erstbefüllung | 1: neu ernten; wieder offen (Otto, 30.11.2026 18:43, Vermerk M6-10) | §8.3 |
| F15 Vektorsuche | 1: Modell bleibt im Prozess `api` | §9.2 |
| F16 Rest von M6 | 1: eigener Teil 3 nach Teil 2 | §12 |
| F17 Objektspeicher | 1: Hetzner Object Storage (`adr/0012` K7) | §9.1 |

Aus M6-01 (`m6-01-messung-rechenort.md` §9a): **F4 = 1** (Option 1 aus `adr/0022` bleibt, Sentinel-2 bis EOPF-Zarr bei Earth Search) und **F5 = 1** (AX42-1 in FSN1 bleibt, Abstand als Nachteil in dieses ADR).

---

## 4. Anbieter, Server, Standort

### 4.1 Anbieter: Hetzner Dedicated (F1 = 2)

**Entscheidung:** dedizierter Server bei Hetzner, Objektspeicher bei Hetzner Object Storage, Sicherung bei einem zweiten Anbieter.

**Gründe:**

- Deutscher Anbieter mit AVV (Z7) [S, M6-Plan §4.1].
- Je Euro viel mehr RAM und eigene Kerne als in der Cloud. Seit der Preisrunde vom 15.06.2026 kostet CCX33 (8 vCPU, 32 GB) rund 138 € [S, M6-Plan §4.1]; der AX42-1 hat für 99 € doppelt so viel RAM (§4.2).
- Server und S3 beim selben Anbieter, am selben Standort FSN1 (§9.1, G1 = 1).

**Verworfen:**

| Option | Grund |
|---|---|
| Hetzner Cloud CCX (Empfehlung der Fassung 1) | 32 GB für ~138 €, 64 GB (CCX43) für ~276 € [S]; Vorteile (Snapshot, Umbau der Größe, stündliche Abrechnung) wiegen den Preis nicht auf |
| netcup Root Server | Preise nach der Erhöhung 09/2026 unklar, kein S3 gefunden [S] |
| Anbieter in Frankfurt (IONOS, UpCloud, Exoscale, AWS) | 1,5- bis 2,5-facher Preis [S]; spart laut M6-01 nur bei kalten Kacheln aus Oregon rund 0,8 s (§4.3) |
| Verwaltetes Postgres | bei Hetzner nicht angeboten [S]; pgstac, pgvector-Fassung und Messwerte hängen am eigenen Image (M5-43). Postgres läuft im Compose wie lokal |

### 4.2 Server: AX42-1 ohne ECC (F3, neu)

**Entscheidung (Otto, 30.11.2026, 14:55):** Hetzner Dedicated **AX42-1** in **FSN1**.

| Merkmal | Wert |
|---|---|
| CPU | AMD Ryzen 7 PRO 8700GE, 8 Kerne / 16 Threads |
| RAM | 64 GB DDR5, **ohne ECC** |
| Platten | 2 × 512 GB NVMe, RAID 1 mit mdadm |
| Netz | 1 Gbit/s, Traffic unbegrenzt |
| Preis | 97,30 € + IPv4 1,70 € = **99,00 € je Monat**; Einrichtung 49 € einmalig |
| Beleg | Produktseite und Konfigurator, Screenshots Otto 30.11.2026 [P, „Otto, Konfigurator 30.11.2026“] |

Das **ersetzt** „64 GB ECC, ≥ 1 TB NVMe“ aus F3 (M6-Plan §12a).

**Warum ohne ECC** [P, Otto, Konfigurator bzw. Produktseite 30.11.2026]:

| Modell | ECC | Platten | €/Monat |
|---|---|---|---|
| **AX42-1** | nein | 2 × 512 GB | **97,30** |
| AX42-2 | ja | — | 187,30 |
| EX63-1 | nein | 2 × 1 TB | 147,30 |
| EX63-4 | ja | — | 237,30 |
| Serverbörse, SSD + ECC + 64 GB | ja | — | ab ~314 |

- ECC kostet in jeder Klasse rund **90 € je Monat** mehr.
- AX52 ist nicht mehr im Angebot. AX42 gibt es nur in HEL1 und FSN1; FSN1 ist der gemessene Standort (§4.3).

**Passt der Bedarf?** Nach M6-Plan §3 reichen 64 GB und rund 0,5 TB lokale Platte. Die Objekte (Ergebnisse, Übersichten, Anzeige-Dateien aus A4/A6, bis ~1 TB) liegen im Hetzner Object Storage (F17), nicht auf dem Server [A]. Lokal liegen Postgres (10–15 GB bei 10⁶ Einträgen), WAL, Arbeitsordner der Worker (~10 GB), Images und Ausgaben der Harvest-Läufe. „≥ 1 TB“ kam aus der ersten Fassung von F3 und hatte keinen Bedarf als Grund.

**Folge für den Plan:** M6-Plan §4.1, §4.2, §10, §11 und §12a tragen einen Nachtrag (§14); wo §0 und §3 noch „64 GB ECC, ≥ 1 TB“ nennen, gilt der Nachtrag in §4.2. Der Treffer „AX42-1 187,30 €“ aus M6-Plan §4.1 war der Preis des AX42-2; die Spanne „46–57 €“ ist überholt [A, Vergleich mit dem Konfigurator].

### 4.3 Standort FSN1 und gemessener Nachteil (M6-01)

Messung am 30.11.2026 mit drei Test-VMs (`m6-01-messung-rechenort.md` §9b, `adr/0022` §8.5) [P]:

| | R1 AWS Frankfurt | R-H Hetzner FSN1 |
|---|---|---|
| Q0 zu AWS `eu-central-1` | 1 ms | **5 ms** |
| Q0 zu Wien (EODC) | 12 ms | **10 ms** |
| Q0 zu Warschau (CDSE) | 32 ms | **22 ms** |
| P1 kalte Sentinel-2-Kachel serverseitig (Quelle `us-west-2`) | 4,67 s | **5,45 s** |
| P2 warme Kachel serverseitig | 262 ms | 237 ms |
| P3 Zuschnitt serverseitig | 2980 ms | 2961 ms |

**Gemessener Nachteil des Standorts:** **+0,8 s nur bei kalten Kacheln aus Oregon** (Sentinel-2 von Earth Search). Die Kette von rund 25 Rundläufen ist an beiden Orten gleich, nur der Rundlauf nach Oregon ist von FSN1 aus 35 ms länger. Für EU-Quellen ist der Unterschied Q0 5 gegen 1 ms; abgeleitet sind das rund **+0,1 s** je kalter Kachel [A, nicht gemessen]. Warm und beim Rechnen ist FSN1 nicht langsamer. Formal verfehlt R-H damit S1-H (P1 ≤ 4 s) und S4 (höchstens 0,5 s über R1); S2-H nur wegen Q1 zu EOPF (205 ms, DNS oder TLS, O-M2).

**Entschieden (Otto, M6-01 F5 = 1):** AX42-1 in FSN1 bleibt. **M6-01 F4 = 1:** Option 1 aus `adr/0022` bleibt ohne Änderung; Sentinel-2 bleibt bis EOPF-Zarr bei Earth Search (kalt 4,7–5,4 s), kein JP2-Lesepfad, kein Worker-Pool in Oregon.

**Damit liegt der Rechenort nicht in Frankfurt selbst,** wie `adr/0022` F1 („EU im Raum Frankfurt“) und `architekturplan.md` 12.2 es nennen, sondern in Falkenstein, 5 ms von AWS Frankfurt. Den Nachtrag tragen `architekturplan.md` 12.2 und `adr/0022` §7.6 (§14).

**Offene Punkte aus der Messung**, mit diesem ADR an Aufgaben gehängt:

| # | Punkt | Aufgabe |
|---|---|---|
| O-M1 | P1/P2 mit einem EU-Datensatz (z. B. Copernicus DEM) auf dem AX-Server nachmessen; prüft die abgeleiteten +0,1 s und S3 für EU-Quellen | **M6-05** (erste Messung nach der Einrichtung) |
| O-M2 | Zeiten von DNS und TLS zu EODC einzeln messen (Q1 205 ms bei Q0 10 ms); bei langsamem DNS einen anderen Resolver prüfen | **M6-05** (Einrichtung des Resolvers); **M6-13** prüft nur nach |

Die Zuordnung ist Ottos Vorgabe (Auftrag M6-02, 30.11.2026; für O-M2 präzisiert in den Antworten, §13a). Sie ersetzt „M6-05 oder M6-13“ bzw. „M6-05“ aus `m6-01-messung-rechenort.md` §9b.6 und `adr/0022` §8.5; die beiden Stellen bleiben im Wortlaut, der Nachtrag in `adr/0022` §7.6 verweist hierher.

**Nachtrag M6-05 (30.11.2026):** O-M2 läuft mit den Prüfungen nach der Einrichtung (`docs/plans/m6/m6-05-server-einrichten.md` §5.6); ein Wechsel des Resolvers folgt nur aus dem Ergebnis. O-M1 braucht den laufenden Stack: nach dem ersten Deploy aus M6-07, vor dem ersten Harvest-Lauf auf dem Server, spätestens in M6-13 (ebd. §6.1).

### 4.4 Nachteile des dedizierten Servers

Wie M6-Plan §4.2: kein Snapshot, kein Umbau auf eine andere Größe, Einrichtungsgebühr je Server, Ausfall heißt Wiederherstellen. Ausgleich: Images per Digest, Einrichtung als Skript (`deploy/setup.sh`, M6-05), nächtliche Sicherung und Restore-Test (M6-08), RAID 1, Objektspeicher getrennt beim verwalteten S3. Ohne ECC kommt ein Punkt hinzu (§5).

---

## 5. Ausgleich ohne ECC

### 5.1 Was ECC schützt und was nicht [A]

- ECC-RAM korrigiert einzelne gekippte Bits im Speicher und meldet doppelte. Ohne ECC bleibt ein gekipptes Bit unbemerkt.
- Trifft es eine Seite von Postgres im Speicher, **bevor** sie geschrieben wird, rechnet Postgres die Prüfsumme über die schon falsche Seite. Die Prüfsumme passt dann, der Fehler bleibt unerkannt. Gegen diesen Fall hilft nur ECC.
- Prüfsummen erkennen alles, was **nach** dem Schreiben passiert: Seiten-Cache des Kernels, Controller, Platte. PostgreSQL nennt den Zweck so: „help detect corruption by the I/O system that would otherwise be silent“ [P\*, `initdb`-Doku 16].
- RAID 1 mit mdadm hilft gegen den Ausfall einer Platte. Weichen beide Spiegel ab, sagt mdadm nicht, welcher stimmt [S, Vorwissen].

Der Ausgleich verringert also das Risiko, hebt es aber nicht auf. Darum gibt es die Wiedervorlage (§5.5).

### 5.2 Postgres mit Daten-Prüfsummen

**Stand der Technik** [P\*, Quelltext der Doku auf GitHub, gelesen 30.11.2026]:

- **Beim Anlegen:** `initdb --data-checksums` (`-k`). Prüfsummen gelten dann für alle Objekte in allen Datenbanken. Fehler zählt `pg_stat_database.checksum_failures`; ohne Prüfsummen ist der Wert `NULL`. Die Doku warnt vor einer „noticeable performance penalty“ [P\*, `ref/initdb.sgml`, `monitoring.sgml`, REL_16_STABLE].
- **Nachträglich:** `pg_checksums --enable`, nur bei sauber gestopptem Server. Bei großen Clustern dauert das lange, und währenddessen darf nichts in das Datenverzeichnis schreiben. Ein Abbruch lässt den alten Zustand stehen, der Lauf lässt sich wiederholen [P\*, `ref/pg_checksums.sgml`, REL_16_STABLE].
- **Prüfen:** `SHOW data_checksums` [P\*, `wal.sgml`]. Geprüft wird jede Seite beim Lesen von der Platte; nur Datenseiten, keine internen Strukturen und keine temporären Dateien [P\*, `wal.sgml`].
- **Kosten im WAL:** Mit Prüfsummen schreibt Postgres Änderungen an Hint-Bits immer ins WAL, wie bei `wal_log_hints = on` [P\*, `config.sgml`]. Bei nächtlichem Dump ohne WAL-Archiv (Teil 1) kostet das nur Schreiblast [A].
- **PostgreSQL 18** legt Cluster ab Werk mit Prüfsummen an (`--no-data-checksums` schaltet sie ab); `pg_upgrade` verlangt bei altem und neuem Cluster dieselbe Einstellung [P\*, `release-18.sgml`]. Ein Cluster mit Prüfsummen passt also zum späteren Upgrade.

**Mit dem heutigen Image** (`compose/postgres/Dockerfile`, Basis `postgis/postgis:16-3.7`, darunter `postgres:16-trixie`) [P, P\*]:

- Das Entrypoint-Skript des offiziellen Images reicht `POSTGRES_INITDB_ARGS` an `initdb` weiter; die Doku des Images nennt genau `POSTGRES_INITDB_ARGS="--data-checksums"` als Beispiel [P\*, `docker-library/postgres` `16/trixie/docker-entrypoint.sh`, `docker-library/docs` `postgres/content.md`].
- **Die Variable wirkt nur bei leerem Datenverzeichnis.** Ein bestehendes Volume bleibt unberührt [P\*, ebd.: „only have an effect if you start the container with a data directory that is empty“].
- Umsetzung [A]: `POSTGRES_INITDB_ARGS: "--data-checksums"` im Dienst `postgres` von `compose.prod.yaml` (M6-03); am Image ändert sich nichts. Nach dem ersten Start prüft M6-05 `SHOW data_checksums` = `on`; M6-13 nimmt es in die Abnahme. `docker-compose.yml` bekommt die Variable nicht (G3 = 1): Lokal und in der CI bleibt es ohne Prüfsummen.

**Folge für die Erstbefüllung (F14 = 1)** [A]:

- Der Server erntet neu, sein Cluster entsteht also leer. `initdb` läuft beim ersten Start mit Prüfsummen, ohne Lauf von `pg_checksums` und ohne Ausfallzeit.
- Wird der Server einmal ohne die Variable angelegt, bleiben zwei Wege: `pg_checksums --enable` bei gestopptem Postgres (dauert mit der Größe) oder das Volume leeren und neu ernten. Darum prüft M6-05 den Wert, bevor der erste Harvest-Lauf startet.
- Ein Dump trägt die Einstellung nicht. Jede Wiederherstellung (Restore-Test, Umzug) legt den Ziel-Cluster deshalb mit derselben Variable an.
- Ottos lokale Datenbank bleibt ohne Prüfsummen; sie wird nicht übertragen (F14).

**Nachtrag M6-05 (30.11.2026):** Postgres startet auf dem Server erst mit M6-07. Die Prüfung `SHOW data_checksums` = `on` macht deshalb **M6-07** nach dem ersten Start, vor dem ersten Harvest-Lauf, nicht M6-05 (`docs/plans/m6/m6-05-server-einrichten.md` §6.2).

### 5.3 Sicherung mit Object Lock und Restore-Test

Wie F9 = 1 (§6.4): nächtlicher Dump, verschlüsselt, bei einem zweiten Anbieter mit Object Lock (Compliance, 30 Tage); monatlicher Restore-Test mit Zählung der Zeilen und Zeitmessung (M6-08).

Ohne ECC hat das zwei zusätzliche Aufgaben [A]:

- **Der Dump liest jede Tabellenseite.** Ist eine Seite auf der Platte beschädigt, scheitert der Dump mit einem Prüfsummenfehler, und der Herzschlag der Sicherung bleibt aus (M6-09). Indizes liest der Dump nicht; sie prüft `pg_amcheck` (B-Tree) [P\*, `ref/pg_amcheck.sgml`]. HNSW- und GIN-Indizes prüft es nicht; sie entstehen beim Restore neu.
- **30 Tage Object Lock** heißen: Ein Fehler, der binnen 30 Tagen auffällt, lässt sich auf einen Stand davor zurücksetzen. Gelistete Einträge und Harvest-Zustand sind außerdem nachholbar (`adr/0033` §4); nicht nachholbar sind erst Konten und Keys aus Teil 2.

**Entschieden (G4 = 1):** `pg_stat_database.checksum_failures` als Alarm in M6-09 (jeder Wert über 0) und `pg_amcheck` für B-Tree-Indizes im monatlichen Restore-Test (M6-08).

### 5.4 Platten und RAID

M6-05 und M6-09 (M6-Plan §4.2): mdadm mit regelmäßiger Prüfung der Spiegel, SMART-Werte beider NVMe, Zustand des RAID in der Überwachung [A].

### 5.5 Wiedervorlage ECC

**Wann:** in **M6-14** (Datenschutzprüfung) bzw. **M6-15** (ADR „Identität und Konten“), **vor dem ersten Konto**.

**Nachtrag M6-13a (Otto, 03.12.2026):** Die Wiedervorlage kommt vor: Sie ist eine Hardware-Entscheidung und fällt **vor der Bestellung** in Phase 0 der Go-Live-Anleitung (`docs/go-live.md`, V11), nicht in M6-14/M6-15. Optionen und Prüfung der Preise (O-K4) bleiben wie unten.

*Nachtrag M6-17a (05.12.2026):* Die Wiedervorlage bleibt vor der Bestellung (`docs/go-live.md` V11); `adr/0043` §0 Punkt 6 verweist darauf, die Konten ändern daran nichts.

**Warum dort:** Bis dahin ist alles auf dem Server nachholbar oder liegt in Git. Ab dem ersten Konto liegen Daten auf dem Server, die nur die Sicherung zurückbringt. Dann kommt mit F9 auch pgBackRest mit WAL dazu.

**Optionen:**

1. Umzug auf **AX42-2** (ECC, 187,30 €, +90 € je Monat);
2. Umzug auf **EX63-4** (ECC, 237,30 €);
3. AX42-1 behalten, mit Begründung aus den Betriebsdaten bis dahin (z. B. keine Prüfsummenfehler, Restore-Tests grün).

Ein Umzug ist eine Wiederherstellung nach dem Handbuch (M6-05, M6-08) plus eine neue Einrichtungsgebühr: Sie fällt je Bestellung an, also beim Umzug erneut [A]; beim AX42-1 49 € [P]. Den Server kündigt Otto mit 30 Tagen zum Monatsende, ohne Mindestlaufzeit [S] (O-K2). AX42-2 und EX63-4 belegen Ottos Screenshots vom 30.11.2026 [P]; Suchtreffer widersprechen teils, darum prüft Otto Modelle und Preise vor der Wiedervorlage neu (O-K4).

---

## 6. Betrieb

### 6.1 Form: Compose mit Überlagerung (F4 = 1)

**Entscheidung:** `docker compose -f docker-compose.yml -f compose.prod.yaml`, Images aus GHCR per Digest, Einmal-Jobs und Zeitpläne über systemd-Timer; der Takt bleibt im `harvester` (M5-24). Ohne Pooler auf einem Server bleibt die Sitzungssperre des Takts gültig.

**Verworfen:** `docker-rollout` für `api` und `tiler` (F4 Option 2; Ausfall beim Deploy sind Sekunden); Kamal 2 (eigenes Modell, keine Zeitpläne); k3s, Nomad, Swarm, Coolify (Aufwand bzw. Angriffsfläche für eine Person). Watchtower ist archiviert [P\*, M6-Plan §4.3].

### 6.2 Deployment aus `main` (F5 = 1 mit Bedingung)

**Entscheidung:** Nach grüner CI auf `main` automatisch, Umgebung `production` nur mit Branch-Regel `main`, ohne Freigabe von Hand; Rückweg per Digest; Deploy-Schlüssel mit `command=`-Beschränkung auf `deploy/release.sh`. **Bedingung:** Den neuen Workflow unter `.github/workflows/` erlaubt Otto erst mit dem Auftrag von M6-07 (bzw. den Pflicht-Check aus F12 mit M6-10).

**Verworfen:** Freigabe je Deploy (F5 Option 2; bremst jeden Merge); nur von Hand (Option 3). Self-hosted Runner auf dem Server ist ausgeschlossen (`adr/0025` §6.5, Nachtrag 24.11.).

**Nachtrag M6-07 (01.12.2026, Otto M1–M8):** Umgesetzt in `docs/plans/m6/m6-07-deployment.md`; Betrieb in `docs/betrieb.md` §4.1, Go-Live in §10.1.

- **Weg:** `.github/workflows/release.yml` per `workflow_run` nach grüner CI für einen Push auf `main`; Job `images` baut `postgres` (H2 = 1), `app`, `search`, `frontend`, schiebt sie nach GHCR (öffentlich, M1 = 1) und bescheinigt die Herkunft mit `actions/attest`; Job `deploy` in der Umgebung `production`, übersprungen ohne Repo-Variable `EARTHX_DEPLOY=on`; SSH als `earthx` mit erzwungenem `deploy/release.sh` (`command=`, `restrict`, dazu `ForceCommand`), Host-Key unter einem Alias ohne Adresse.
- **`release.sh`:** hält die gemeinsame Sperre `/run/lock/earthx.lock` exklusiv für die ganze Dauer (M4 = 1 mit Ergänzung), prüft `SHOW data_checksums` bei jedem Release (§5.2), fällt nach dem Tausch bei rotem Health auf die Fassung davor zurück; nur vorwärts (der Commit muss den laufenden enthalten), zurück nur mit `rollback`; Images nur aus dem GHCR-Konto des Repos. Die ausgerollten Images stehen in `/var/lib/earthx/release/current.env`, zweites `--env-file` neben `compose.env` (M3 = 1).
- **Regel für Migrationen (M5 = 2):** Jede Migration ist **additiv**, die vorige Fassung läuft auf dem neuen Schema; für eigene Migrationen gilt das seit 042 (mit `down/`-Skript, `backend/earthx/catalog/migrations/README.md`), für ein neues pgstac (`pypgstac`) ebenso, sonst sagt es der PR und Otto rollt es bewusst aus. Vor jedem Release mit neuer Migration oder neuem pgstac schreibt `release.sh` einen `pg_dump -Fc` lokal auf den Server, die letzten zwei bleiben, nichts wird hochgeladen (das bleibt M6-08); ohne Dump kein Release. Der Rückweg tauscht Images und Compose-Dateien, nie das Schema.

### 6.3 Secrets (F8 = 1)

**Entscheidung:** Dateien außerhalb des Checkouts (0600), eingebunden über Compose `secrets:` bzw. `*_FILE`; Notfallpaket im Passwortmanager plus Offline-Kopie bei Otto; Deploy-Schlüssel nur in der Umgebung `production`; Rotation jährlich und bei Verdacht. Otto legt jeden Wert selbst an.

**Verworfen:** `.env` mit allen Werten (in `docker inspect` sichtbar); sops + age im Repo (widerspricht `CLAUDE.md`); verwalteter Secret-Dienst (überdimensioniert bei ~10 Secrets).

**Nachtrag M6-06 (01.12.2026, Otto K1–K4):** Umgesetzt in `docs/plans/m6/m6-06-secrets.md`; Liste, Anlegen, Rotation, Notfallpaket und Verlust in `docs/betrieb.md` §9, §10.

- **Postgres-Passwort als Datei (H3):** `postgres` über `POSTGRES_PASSWORD_FILE`, alle Dienste mit Datenbank über `PGPASSFILE`; `PGPASSWORD` und `POSTGRES_PASSWORD` entfernt die Überlagerung. `api` braucht dafür eine Backend-Änderung (K1 = 1): ohne `PGPASSWORD` und mit `PGPASSFILE` ein leeres Passwort in der DSN, asyncpg liest die Datei; ohne beide bricht der Start ab. Alle Leser laufen als root, eine Datei mit 0600 reicht.
- **Einstellungen (K2 = 1):** `EARTHX_SECRETS_DIR/compose.env`, ohne Secret, über einen Verweis `.env` in beiden Klonen.
- **Prüfung:** `deploy/check-secrets.sh` vor jedem Start (M6-07), ohne Werte oder Hashes in der Ausgabe.
- **Sicherung (K3 = 1):** die age-Identität liegt auch auf dem Server; wer ihn übernimmt, kann alte Sicherungen entschlüsseln. Hingenommen, neu bewerten mit Teil 2.
- **Nachtrag M6-17a (05.12.2026):** Secrets S18–S22 für Keycloak (Passwort der Datenbank, Bootstrap-Admin, Schlüssel des Mail-Relays, ab M6-17b zwei Client-Secrets); Liste, Anlegen und Rotation in `docs/betrieb.md` §9.
- **Notfallpaket (K4 = 1):** auf dem Server mit `age -p` verschlüsselt, im Passwortmanager und auf zwei USB-Sticks; Passphrase auf Papier an einem dritten Ort; Wiederherstellungscodes der Konten nicht im Paket, sondern im Passwortmanager und auf Papier; Prüfung nach jedem neuen Paket und halbjährlich.

### 6.4 Sicherung (F9 = 1)

**Entscheidung:** Teil 1 nächtlich `pg_dump -Fc` plus `pg_dumpall --globals-only`, auf dem Server mit age verschlüsselt, zu einem **anderen** Anbieter mit Object Lock (Compliance, 30 Tage); kein Backup der S3-Nutzdaten (Haltbarkeit trägt der Anbieter, die Objekte sind neu berechenbar); monatlicher Restore-Test. Teil 2 (Konten, Keys): dazu pgBackRest mit WAL.

**Verworfen:** gleich pgBackRest mit WAL (Aufwand vor dem Bedarf); Kopie der Übersichten und Anzeige-Dateien (Option 3).

**Sicherungsziel (G2 = 1):** **Scaleway Object Storage** (Paris oder Amsterdam), Sitz in der EU. Den Modus Compliance des Object Lock prüft Otto vor M6-08 [S].

**Nachtrag M6-08 (01.12.2026, Otto N1–N7):** Umgesetzt in `docs/plans/m6/m6-08-sicherung.md`; Betrieb in `docs/betrieb.md` §10.3, §12. Scaleway `fr-par`, Standard Multi-AZ (N3); Object Lock COMPLIANCE mit 30 Tagen Standard-Aufbewahrung, Lebenszyklus löscht danach auch alte Versionen und verwaiste Löschmarken. Eigenes Projekt, Application `earthx-backup` nur mit `PutObject`, `GetObject`, `ListBucket` über die Bucket Policy (N1); Proben beim Anlegen. Upload mit `rclone` aus Ubuntu 24.04 (1.60.1), je Datei ein PUT mit `Content-MD5` (N2, gemessen). Täglich 01:15 UTC, Restore-Test am ersten Sonntag im Monat (N5); Sperre geteilt wie J3, ein Harvest-Lauf darf parallel laufen (N4). **Befund [M]:** `pg_restore` setzt `search_path` leer; ein Dump mit pgstac 0.9.12 geht damit nur durch, wenn `postgis_topology` (vom PostGIS-Image in jeder Datenbank angelegt) beim Einspielen den `search_path` wiederherstellt, sonst scheitert die generierte Spalte `geometry` von `pgstac.collections`. Der Weg über SQL mit `search_path` `pgstac, public` hängt nicht daran (Plan §3a, Nachtrag 02.12.).

**Nachtrag M6-23 (18.12.2026, Otto W1–W14 = 1; Teil 2 von F9):** pgBackRest (ab 2.59.3, aus PGDG im Postgres-Image) mit WAL-Archiv in zwei Ziele: `repo1` auf der Platte, `repo2` in einem eigenen Bucket bei Scaleway mit Object Lock COMPLIANCE 30 Tage und eigener Application `earthx-wal`, dort mit AES-256 verschlüsselt (eigene Passphrase im Notfallpaket). Sonntags voll, sonst differentiell; `repo1` 2, `repo2` 4 Vollsicherungen; `archive_timeout` 60 s. Der nächtliche Dump bleibt als zweiter Weg (W6). Postgres erreicht nur den Endpunkt der Sicherung (KLAERUNGEN B8 I16). Umgesetzt in `docs/plans/m6/m6-23-sicherung-wal.md`; Betrieb in `docs/betrieb.md` §10.6, §17; Go-Live P9 vor Stufe 3.

### 6.5 Überwachung und Logs (F10 = 1)

**Entscheidung:** externer Dienst für HTTP, Zertifikat und Herzschläge (Takt, Harvest-Lauf, Sicherung), dazu Beszel auf dem Server; Alarm per E-Mail und Push an Otto; Proxy-Log mit gekürzter IP, 7 Tage; übrige Logs 14 Tage.

**Verworfen:** Uptime Kuma auf einer zweiten VM; Prometheus/Grafana von Anfang an (sechs Teile zu pflegen). Standort und AVV des externen Dienstes klärt M6-09 (M6-Plan §11, O11).

**Nachtrag M6-09 (01.12.2026, Otto P1–P10):** Umgesetzt in `docs/plans/m6/m6-09-ueberwachung.md`; Betrieb in `docs/betrieb.md` §10.4, §13. Externer Dienst healthchecks.io für die Herzschläge, Better Stack nur für `/health` und das Zertifikat von außen (P1 = 1), Push über ntfy.sh mit zufälligem Thema als Secret (P2 = 1). Ein Wächter (`earthx-watch`, alle 5 min) meldet auf zwei Checks, „kritisch“ und „Warnung“, damit ein kritischer Befund nie hinter einer Warnung verschwindet; Alarm auf `checksum_failures` (G4) dort. Beszel nur über SSH-Tunnel und ohne eigene Alarme (P3, P4 = 1). Alle Logs im Journal: 14 Tage, höchstens 4 GiB (P7 = 1). Beim Dienst liegen nur Namen der Checks, Zeitpunkte, die Adresse des Servers und Befunde ohne Werte, keine Daten von Nutzern; ein AVV ist darum voraussichtlich nicht nötig [A, kein Rechtsrat], O11 bleibt für M6-12/M6-14.

---

## 7. Öffentlichkeit, Domain, ausgehende IP

### 7.1 Ab wann öffentlich (F6 = 1)

**Entscheidung:** Bis M6-12 fertig ist, Zugangssperre am Proxy; Sitemap nicht angemeldet. Danach lesen öffentlich (Katalog, Suche, Kacheln, Seiten der Datensätze) mit Grenzen je IP; Processing und Jobs nur für Otto bis zu den Kontingenten aus Teil 2.

**Verworfen:** sofort öffentlich lesen (Option 2) oder alles öffentlich (Option 4), beides ohne Rechtstexte; nie öffentlich bis Teil 2 (Option 3, kein Nutzen aus M5-25).

### 7.2 Domain (F7 = 1)

**Entscheidung:** Otto wählt Namen und Registrar, Anbieter in der EU mit DNSSEC; ein Ursprung ohne Subdomains, Pfade wie im Entwicklungsserver. Kein Name in Repo, Logs oder PRs.

**Verworfen:** Domain beim Hoster (Bindung an den Server-Anbieter); Subdomain einer bestehenden Domain Ottos.

**Nachtrag M6-04 (01.12.2026, Otto):** Otto hat die Domain gewählt (Registrar in der EU, DNSSEC an). Im Repo steht sie nur als Pflichtvariable `EARTHX_DOMAIN` in `compose.prod.yaml`; `EARTHX_PUBLIC_URL` und `EARTHX_TILER_URL` leiten sich daraus ab. Abweichend von „kein Name im Repo“ darf der Name im Plan `docs/plans/m6/m6-04-proxy-tls.md` als Beispiel stehen (Anweisung Otto, 01.12.2026); in Code, Commits, Logs und PR-Texten steht er nicht.

### 7.3 Ausgehende IP (F11 = 1)

**Entscheidung:** eine feste IPv4 und IPv6 für alles, Reverse-DNS, Infoseite `/about/crawler`, Kontakt über Funktionsadresse oder Formular, keine Rotation; Grenzen je Ziel-Host wie heute.

**Verworfen:** zweite IP nur für Harvest (wirkt wie Verteilen von Grenzen); ohne Reverse-DNS und Infoseite.

**Offen:** ob ein Harvest über Tausende Hosts mit den Regeln von Hetzner vereinbar ist; Otto fragt den Support vor M6-10 (M6-Plan §11, O4).

**Nachtrag M6-11 (01.12.2026, Otto, Q1–Q7):** Reverse-DNS der IPv4 und IPv6 zeigt auf einen **eigenen Namen des Servers** unter der Domain (`EARTHX_SERVER_NAME`, `A`/`AAAA` darauf), nicht auf die Domain selbst: ein späteres CDN vor der Domain (F16) würde sonst Rückwärts- und Vorwärtseintrag trennen. Der Name trägt keine Seite und kein Zertifikat; „ein Ursprung ohne Subdomains“ (§7.2) gilt weiter für alles, was Besucher erreichen. Kontakt über eine Funktionsadresse unter der Domain (`EARTHX_CONTACT`); öffentlicher Name als Pflichtvariable `EARTHX_PUBLIC_NAME`, fest vor dem ersten Harvest vom Server. Weil der Takt mit dem ersten Deploy startet, gilt das und die Antwort zu O4 schon vor dem ersten Deploy (`docs/betrieb.md` §10.3). Einzelheiten: `docs/plans/m6/m6-11-ausgehende-ip.md`.

**Nachtrag M6-11 (02.12.2026, Otto):** Anzeigename und Crawler-Token sind getrennt. `EARTHX_PUBLIC_NAME` ist nur der Name, den die Seite `/about/crawler` zeigt; `EARTHX_CRAWLER_AGENT` (Pflichtvariable) ist der Anfang des User-Agent und das Kennwort, das Betreiber in `robots.txt` schreiben. Ein Name darf einen Punkt enthalten, ein Token nicht (RFC 9309 §2.2.1: nur `a`–`z`, `A`–`Z`, `_`, `-`). `gateway` bleibt unverändert: Der User-Agent ist für es ein Wert. Das Token wird vor dem ersten Harvest vom Server festgelegt und danach nicht mehr ohne Übergang geändert (`docs/betrieb.md` §11). Einzelheiten: `docs/plans/m6/m6-11-ausgehende-ip.md` §7f.

---

## 8. Harvest auf dem Server

### 8.1 Git-Weg (F12 = 1)

**Entscheidung:** `adr/0025` §6.5 **P2 mit einer eigenen GitHub-App** nur für dieses Repo:

- Rechte `contents` und `pull_requests`, Branches `harvest/*`;
- privater Schlüssel als Secret auf dem Server (F8), kurzlebige Token;
- dazu ein Pflicht-Check, dass PRs der App nur Datenpfade ändern (`backend/catalog/approvals/`, `candidates/`, `source_candidates/`, `licenses/`, `docs/harvest/`), weil jeder Merge nach F5 deployt wird;
- Merge nur nach den vier Pflicht-Checks aus M5-67 und dem neuen Check auf Datenpfade.

Drei Folgen [A]:

- Den PR öffnet der Harvest-Lauf auf dem Server (`deploy/harvest-cycle.sh`, M6-Plan §5 M6-10), nicht der Prozess `harvester`, wie der Wortlaut von P2 in `adr/0025` §6.5 es beschreibt.
- Der private Schlüssel der App ist ein neues Secret auf dem Server. Für den Server-Weg ersetzt das „Kein neues Secret der Plattform“ aus dem Nachtrag vom 24.11. in `adr/0025` §6.5.
- `licenses/` steht in Ottos Liste der Datenpfade. PRs der App werden automatisch gemergt, eine Lizenz-Einstufung geht aber nie ohne Otto (`CLAUDE.md`, `adr/0033` §8.5). **Entschieden (G5 = 1):** Der Check lässt in `licenses/` nur Änderungen zu, die nach `adr/0033` §8.5 keine Einstufung sind (z. B. eine neue Schreibweise einer eingestuften Lizenz); Einstufungen kommen weiter nur über Ottos eigenen PR. Den Check baut M6-10.

**Verworfen:**

- P2 mit fein begrenztem Token von Ottos Konto (merged als Otto);
- P3, ein geplanter Workflow (braucht SSH zum Server; Ereignisse des eingebauten Tokens starten die CI nicht);
- P1 bleibt (Ottos Rechner bliebe im Lauf).

**Verworfen zu F13:** zweimal je Woche bzw. wöchentlich (längere Wartezeit für neue Einträge und Sperren).

**Offen:** ob PRs der App die Pflicht-Checks auslösen (M6-Plan §11, O13) klärt M6-10.

**Vermerk M6-10 PR 2 (02.12.2026):** gebaut nach `docs/plans/m6/m6-10-harvest-server.md` §7, §12b. Token der Installation nur für dieses Repo mit `contents` und `pull_requests`, 1 h gültig; Pflicht-Check „Harvest data paths“ (`.github/workflows/harvest-paths.yml`, Logik `deploy/harvest-paths.py` aus dem Stand von `main`), in `licenses/` nur neue Schreibweisen und neue Herausgeber (R8 = 1, G5 = 1), jede Änderung dort als Liste im PR-Text. Merge mit Merge-Commit des geprüften Commits nach den vier Pflicht-Checks und dem neuen. App, Repo-Variable und Rulesets legt Otto im Go-Live an (`docs/betrieb.md` §10.5). O13 erwartet erfüllt, R12 = 2 (kein Recht *Checks*, das Repo ist öffentlich; Rückweg R12 = 1); beides bestätigt der erste Lauf.

### 8.2 Takt (F13 = 1)

**Entscheidung:** Harvest-Lauf täglich nachts, ein Lauf ohne Neues öffnet keinen PR; Ottos Doppelklick läuft danach nur noch als lokaler Probelauf ohne Push und PR.

### 8.3 Erstbefüllung (F14 = 1)

**Entscheidung:** neu ernten auf dem Server (`adr/0033` §13, Zeile „M6 oder später“); die ersten Läufe dauern länger, Linkprüfung und Anzeige-Prüfung holen über mehrere Läufe auf. Folge für die Prüfsummen: §5.2.

**Verworfen:** Dump von Ottos lokaler Datenbank (trägt lokalen Zustand mit).

**Vermerk M6-10 (02.12.2026): wieder offen** (Otto, 30.11.2026 18:43, mit dem Entscheid „Teil 1 ohne Server vorbereiten“); Entscheid vor der Bestellung. Beide Wege mit Dauer und Folgen in `docs/plans/m6/m6-10-harvest-server.md` §8, Empfehlung „neu ernten, Dump nur als Rückfall“; der Go-Live-Schritt in `docs/betrieb.md` §10.5 fragt die Entscheidung ab. Bis dahin gelten die Folgen oben (§5.2) als Folgen der Empfehlung.

---

## 9. Objektspeicher und Vektorsuche

### 9.1 Hetzner Object Storage (F17 = 1)

**Entscheidung:** `adr/0012` K7 bleibt: verwalteter S3, Anbieter **Hetzner Object Storage**. Ohne Codeänderung nach `adr/0015` §9.3: `S3_ENDPOINT`, `S3_PUBLIC_ENDPOINT`, `S3_REGION` und Schlüssel des Anbieters; die Dienste `objectstore*` fallen in Produktion weg.

- Rechte je Schlüssel über Bucket-Policy mit freigegebenen Schlüsseln, Object Lock vorhanden (Otto, laut Hetzner-Doku) [S, aus der Sitzung nicht lesbar].
- Lebenszyklus mit Präfix und Abbruch offener Multipart-Uploads bestätigt M6-03 am Testkonto (M6-Plan §11, O3).

**Verworfen:** Garage auf dem Server (ändert `adr/0012` K7; Metadaten auf einem Knoten anfällig, M6-Plan §4.4); S3 eines anderen Anbieters (Ausgang zwischen Anbietern, zweiter Vertrag).

Bestätigt M6-03 den Lebenszyklus mit Präfix nicht, gilt `adr/0015` §9.3: Der Aufräumer trägt den Ablauf allein, `jobs` startet mit `S3_LIFECYCLE_CHECK=off`. F17 setzte O3 voraus; Otto entscheidet dann neu.

**Standort des Buckets (G1 = 1):** FSN1, wie der Server. Ob der Traffic zwischen Bucket und dediziertem Server frei ist, fragt Otto bei Hetzner (O-K1).

### 9.2 Modell der Vektorsuche (F15 = 1)

**Entscheidung:** bleibt im Prozess `api` (~0,7 GB je Instanz); auf einem Server läuft eine Instanz. Neu entscheiden mit einem zweiten Server (§10).

**Verworfen:** eigener Dienst für Einbettungen (ein Dienst mehr für eine Instanz).

---

## 10. Skalierung (Recherche, keine Entscheidung)

### 10.1 Richtung

Richtung nach Ottos Vorgabe (Auftrag M6-02, 30.11.2026); die Wege dahin sind nicht entschieden. Dass `worker` und `tiler` in die Breite skalieren, stand schon in `architekturplan.md` 12.2; neu ist „Postgres vertikal per Umzug“.

- **In die Breite:** weitere Server mit zustandslosen `worker` und `tiler`. Sie halten keinen Zustand, der sie an eine Instanz bindet (M5-35 §4.1), und der Worker-Kern nutzt keine Plattformdienste (B9).
- **Postgres vertikal per Umzug:** größerer dedizierter Server, Wiederherstellung nach dem Handbuch (M6-08).

**Was ein zweiter Server voraussetzt** [P, M5-35 §7, §10; A]:

- private Verbindung zu Postgres (§10.2); der Objektspeicher ist ohnehin über seinen Endpunkt erreichbar;
- Pooler für Postgres (W1). Die Sitzungssperre des Takts und `LISTEN` brauchen dann direkte Verbindungen oder Session-Pooling;
- Grenzen der Job-Queue je Pool und Host statt einer Zeile (B6);
- `WORKER_WORKDIR` nie zwischen Workern teilen (W2);
- neue Entscheidung zum Modell der Vektorsuche je `api` (F15).

### 10.2 Private Vernetzung: dedizierter Server und Hetzner Cloud

Alle Angaben **S**: Suchtreffer zu `docs.hetzner.com`, Seiten aus der Sitzung nicht lesbar, Datum nicht erkennbar. Ausnahme ist die Doku des Terraform-Providers [P\*].

**Weg laut Hetzner-Doku: vSwitch plus Cloud Network.**

1. In Robot einen vSwitch anlegen und den dedizierten Server zuweisen.
2. In der Cloud-Konsole ein Network anlegen, darin ein Subnetz vom Typ `vswitch` mit dem vSwitch verbinden.
3. „Expose routes to vSwitch“ einschalten.
4. Auf dem dedizierten Server ein VLAN-Interface von Hand einrichten: statische Adresse, MTU 1400.

[S, docs.hetzner.com/cloud/networks/connect-dedi-vswitch]. Der Terraform-Provider kennt die Subnetz-Typen `server`, `cloud` und `vswitch`; bei `vswitch` ist `vswitch_id` Pflicht, `network_zone` immer [P\*, hetznercloud/terraform-provider-hcloud, `docs/resources/network_subnet.md`].

| Punkt | Befund | Beleg |
|---|---|---|
| Zone | nur Subnetze der Zone `eu-central`; alle Subnetze eines Networks in derselben Zone | S, networks/faq |
| Standorte von `eu-central` | FSN1, NBG1, HEL1 | S, nur Vorwissen |
| Grenzen Cloud | 1 vSwitch je Network, 50 Subnetze, 100 Routen, 100 Server je Network | S, networks/overview |
| Grenzen Robot | 100 Server je vSwitch, 5 vSwitches je Server; Grenze je Konto nicht gefunden | S, robot/…/vswitch |
| VLAN-ID, MTU | 4000–4091; MTU 1400 | S, ebd. |
| Routing | nur Cloud-Server als Gateway einer Route, dedizierte Server nicht | S, networks |
| Konfiguration | Cloud-Seite automatisch, dedizierte Seite von Hand; DHCP nicht erwähnt | S |
| Kosten | Cloud Networks frei, Traffic auf privaten Interfaces frei; **Preis des vSwitch nicht gefunden**. Öffentliche Subnetze am vSwitch: 1 TB/Monat inklusive, dann 1 €/TB. Privater Traffic zwischen Cloud und dediziertem Server laut Forum frei (Aussage des Supports, 2023) | S, networks/faq, robot/…/vswitch, lowendtalk.com |
| Latenz, Durchsatz, Redundanz | **nicht gefunden** | — |

**Andere Wege** [A, nicht recherchiert]:

- weitere dedizierte Server am selben vSwitch, ohne Cloud;
- WireGuard über die öffentlichen Adressen: verschlüsselt und ohne Bindung an Hetzner, kostet aber Pflege je Server und läuft über den öffentlichen Traffic.

Für Postgres über ein privates Netz wäre zu klären, ob TLS zwischen den Servern nötig ist; ein VLAN verschlüsselt nicht [A].

**Offen, falls ein zweiter Server kommt:** Preis des vSwitch, Anrechnung des privaten Traffics, Latenz und Ausfallverhalten. Das prüft eine Sitzung mit Zugang zu `docs.hetzner.com` oder Otto beim Support. Eine Entscheidung trifft dieses ADR nicht.

---

## 11. Kosten Teil 1

Netto je Monat, Stand 30.11.2026. Die Werte im M6-Plan §4.1 und §10 (Server 46–57 €, Summe 55–67 €) sind **überholt**.

| Posten | Wahl | €/Monat | Beleg, Stand |
|---|---|---|---|
| Server | AX42-1, FSN1 | **97,30** | P, Otto, Konfigurator 30.11.2026; Treffer auf der Preisseite passen (S) |
| IPv4 | eine primäre IPv4 | **1,70** | P, Otto, Konfigurator 30.11.2026; S, docs.hetzner.com/general/infrastructure-and-availability/ipv4-pricing (von der Runde 06/2026 ausgenommen) |
| Objektspeicher | Hetzner Object Storage, Grundpreis inkl. 1 TB Speicher und 1 TB Ausgang | **6,49** | S, hetzner.com/storage/object-storage/pricing (Treffer); +30 % ab 01.04.2026, vorher 4,99 € |
| Sicherung | ~0,1 TB rotierende Dumps bei Scaleway (G2 = 1) | **~1,50** | S: Scaleway ~14,6 €/TB (Preisseite, Treffer, undatiert) |
| Domain | eine Domain, Registrar nach F7 | **0,30–1,00** | S: .de rund 3,30 €/Jahr, .eu rund 12 €/Jahr (hetzner.com/registrationrobot, domainoffer.net, Treffer 11/2026) |
| Überwachung | Gratis-Stufe eines externen Dienstes; Beszel | 0 | S, M6-Plan §4.8 |
| Images | GHCR, öffentliches Repo | 0 | S, Vorwissen |
| **Summe Teil 1** | | **rund 107–108** | A |
| Mit der A-Reihe | Objektspeicher bis ~1 TB mehr (`adr/0039` §9) | +5–9 | S, widersprüchlich: 0,0067 €/TB·h (2024, ~4,9 €/TB) bis 8,70 €/TB (2026) |
| Einmalig | Einrichtung AX42-1 | **49** | P, Otto, Konfigurator 30.11.2026 |
| Einmalig | Messung M6-01 | < 1,50 | P, `m6-01-messung-rechenort.md` §9b (R-H 0,33 €, AWS erwartet unter 1 $) |
| Zum Vergleich | ECC: AX42-2 statt AX42-1 | +90,00 | P, Otto, Konfigurator 30.11.2026 |

Nicht enthalten: Umsatzsteuer, Rechtsrat (M6-12, M6-14), Teil 2.

*Nachtrag M6-17a (05.12.2026):* Teil 2 bringt Keycloak (2 GB RAM und 2 CPU als Grenze auf demselben Server, keine Mehrkosten) und den Versanddienst für Mails (beim Start im freien Kontingent 0 €, bei 10 000 Mails rund 2,50 € je Monat [S], `adr/0043` §7.6).

**Offene Punkte zu Preisen und Vertrag:**

| # | Punkt | Stand | Wer, wann |
|---|---|---|---|
| O-K1 | Ist Traffic zwischen Object Storage und einem dedizierten Server frei? Die Doku nennt internen Traffic in `eu-central` frei, sagt aber nichts zu Robot-Servern | S | Otto fragt bei Hetzner, vor M6-03 |
| O-K2 | ~~Mindestlaufzeit, Kündigung, Einrichtung beim Umzug~~ **erledigt** (Otto, 30.11.2026): laut Produktseite AX42 keine Mindestlaufzeit, Kündigung 30 Tage zum Monatsende [S]; Einrichtungsgebühr je Bestellung, beim Umzug (§5.5) also erneut [A] | S, A | — |
| O-K3 | Preis je TB über 1 TB im Object Storage 2026 | S, widersprüchlich | Otto fragt bei Hetzner, vor A4/A6 |
| O-K4 | ECC-Varianten: Eine FAQ von Hetzner nimmt den AX42 von den ECC-Optionen aus, die AX-Tabelle nennt ECC als RAM-Option; AX42-2, EX63-1 und EX63-4 fanden sich in keinem Treffer. **Belegt** durch Ottos Konfigurator-Screenshots vom 30.11.2026: AX42-2 (ECC, 187,30 €), EX63-4 (ECC, 237,30 €) [P, Otto] | P | Otto prüft vor der Wiedervorlage §5.5 neu |

O1 aus dem M6-Plan §11 ist damit erledigt bis auf den Preis des Object Storage über 1 TB (O-K3); der Grundpreis bleibt S.

**Nachtrag M6-03 (30.11.2026):**

- **O-K1 erledigt:** Traffic innerhalb der Netzwerkzone `eu-central` ist kostenlos, Eingang am dedizierten Server frei (Otto, 30.11.2026, docs.hetzner.com, Object Storage Overview) [P\*]. Der Weg zwischen Bucket in FSN1 (G1) und AX42-1 kostet also nichts.
- **O-K3 erledigt:** Grundpreis 6,49 € je Monat inklusive 1 TB Speicher und 1 TB Ausgang; darüber 6,26 € je TB Speicher und 1,00 € je TB Ausgang, netto (Preisseite, Screenshot Otto 30.11.2026) [P].
- **Folge für die Tabelle oben:**
  - Die Zeile „Objektspeicher“ (6,49 €) ist jetzt P statt S.
  - Die Zeile „Mit der A-Reihe“ wird: bis ~1 TB mehr Objekte rund **+6,26 €** je Monat [A]. Damit ist es das untere Ende der Spanne +5–9 €.
  - Die Summe Teil 1 bleibt rund 107–108 €.
- Umsetzung der Überlagerung: `compose.prod.yaml`, Plan `docs/plans/m6/m6-03-produktions-compose.md`. Den Lebenszyklus mit Präfix (O3, §9.1) prüft Otto am echten Bucket nach Plan §4.3.

---

## 12. Was nicht zu Teil 1 gehört (F16 = 1)

**Entscheidung:** Processing Units, Quota-Ledger, Grenzen je Nutzer, Egress-Proxy, CDN, OpenTelemetry, Lasttest, öffentliche API-Doku, Python-Client, QGIS, Datacube und `paid_offer` kommen in einen **Teil 3 von M6** nach Teil 2, mit eigenem Plan. Die Abnahme des Projektplans (Lasttest, externer Python-Client) gilt für Teil 3. B6, W1–W4 und W6 aus M5-35 ruhen, bis ein zweiter Server oder eine zweite Instanz kommt.

**Verworfen:** alles in Teil 2 (Teil 2 würde zu groß); nach M7 verschieben (die Abnahme des Projektplans für M6 bliebe offen).

**Weiter offen** (nicht mit diesem ADR entschieden):

- Rechtsfragen: Datenhaltung in der Schweiz (`adr/0022` F7), CLOUD Act, Frist für Zugriffslogs mit IP (M6-Plan §11, O9, O10) → M6-12, M6-14, Rechtsrat.
- Identity-Provider (`architekturplan.md` 15.3) → M6-15.

---

## 13. Fragen an Otto

**G1 — Standort des Buckets im Hetzner Object Storage?** (Standorte FSN1, NBG1, HEL1 [S])
1. FSN1 wie der Server: kurzer Weg für `tiler` und `worker`, interner Traffic in `eu-central` laut Doku frei (O-K1 klärt den Fall des dedizierten Servers) **(Empfehlung)**
2. NBG1 oder HEL1: übersteht einen Ausfall in FSN1. Die Sicherung liegt ohnehin beim zweiten Anbieter, und die Objekte sind neu berechenbar

**G2 — Sicherungsziel mit Object Lock (F9; M6-Plan §11, O7)?**
1. Scaleway Object Storage (Paris oder Amsterdam): Sitz in der EU; bei ~0,1 TB rund 1,50 € je Monat; den Modus Compliance prüft Otto vor M6-08 [S] **(Empfehlung)**
2. Backblaze B2: Object Lock im Modus Compliance belegt, rund 0,70 $ je Monat; US-Konzern, EU-Region und Mindestdauer nicht bestätigt [S]. Die Dumps sind vorher mit age verschlüsselt
3. Erst in M6-08 entscheiden

**G3 — Prüfsummen auch lokal und in der CI?**
1. Nur Produktion: `POSTGRES_INITDB_ARGS` in `compose.prod.yaml` (M6-03); `docker-compose.yml` bleibt, wie der M6-Plan §7 es vorsieht **(Empfehlung)**
2. Auch in `docker-compose.yml`: gilt dann für die CI und neue lokale Volumes; Ottos bestehendes Volume bleibt ohne

**G4 — Zusätzliche Prüfung ohne ECC?**
1. `pg_stat_database.checksum_failures` als Alarm in M6-09 (jeder Wert über 0) und `pg_amcheck` für B-Tree-Indizes im monatlichen Restore-Test (M6-08) **(Empfehlung)**
2. Nur Prüfsummen und Sicherung wie in Ottos Vorgabe

**G5 — `licenses/` im Check auf Datenpfade (F12)?** PRs der App werden ohne Otto gemergt; eine Lizenz-Einstufung ist „nie ohne Otto“.
1. Der Check lässt in `licenses/` nur Änderungen zu, die nach `adr/0033` §8.5 keine Einstufung sind (z. B. eine neue Schreibweise einer eingestuften Lizenz); Einstufungen kommen weiter nur über Ottos eigenen PR. Den Check baut M6-10 **(Empfehlung)**
2. Wie Ottos Text zu F12, ohne Einschränkung

**G6 — Annahme dieses ADR?**
1. Angenommen wie vorliegend, mit den Antworten auf G1–G5 **(Empfehlung)**
2. Mit Änderungen (bitte nennen)

## 13a. Antworten Otto (30.11.2026)

- **G1 = 1:** Bucket in FSN1 (§9.1).
- **G2 = 1:** Sicherung bei Scaleway Object Storage (§6.4).
- **G3 = 1:** Prüfsummen nur in `compose.prod.yaml`; `docker-compose.yml` bleibt (§5.2).
- **G4 = 1:** Alarm auf `checksum_failures` (M6-09), `pg_amcheck` im Restore-Test (M6-08) (§5.3).
- **G5 = 1:** Der Check der App lässt in `licenses/` keine Einstufung durch (§8.1).
- **G6 = 1:** ADR angenommen.
- **Ergänzungen:** O-M2 an M6-05 (Einrichtung des Resolvers), M6-13 prüft nur nach (§4.3). O-K2 erledigt (§11). O-K4: AX42-2 und EX63-4 als P (Otto) belegt, vor der Wiedervorlage ECC neu prüfen. O-K1 und O-K3 fragt Otto bei Hetzner.

---

## 14. Nachträge mit diesem ADR

Je ein Abschnitt „Nachtrag M6-02 (30.11.2026)“ in:

| Dokument | Stelle | Inhalt |
|---|---|---|
| `docs/plans/m6/m6-server-und-konten.md` | §4.1, §4.2, §10, §11, §12a | Serverwahl AX42-1, ohne ECC; Preise überholt; Kosten neu; O1 erledigt |
| `docs/architekturplan.md` | 12.1, 12.2, 15.3 | Topologie in Produktion; Standort FSN1; Cloud-Anbieter entschieden |
| `docs/projektuebersicht.md` | §16 | Cloud-Provider entschieden |
| `docs/adr/0012-objektspeicher.md` | §8 Punkt 5 (K7) | Anbieter des verwalteten S3 |
| `docs/adr/0022-datennaehe.md` | §7.6 | Shortlist überholt |
| `docs/adr/0025-harvest-pipeline.md` | §6.5 | P2 mit eigener GitHub-App entschieden |
| `docs/adr/0033-freigabe-gelisteter-eintraege.md` | §14 | Sicherung, Erstbefüllung neu ernten, Prüfsummen |
| `docs/ENTSCHEIDUNGSLOG.md` | zwei Zeilen | dieses ADR; Server ohne ECC |

Bewusst nicht nachgetragen, weil nicht Teil von M6-02 (M6-Plan §5, §13): `projektplan.md` §4 (Stand von M6), `docs/cloud-umgebung.md` (Vermerk W2), `m6-01-messung-rechenort.md` §9b.6 (die Zuordnung von O-M1 und O-M2 steht hier in §4.3).

---

## 15. Quellen

**Im Repo (P):** M6-Plan; `docs/plans/m6/m6-01-messung-rechenort.md`; `adr/0012`, `adr/0015`, `adr/0022`, `adr/0025`, `adr/0033`; `architekturplan.md`; `projektuebersicht.md`; `projektplan.md`; `compose/postgres/Dockerfile`; `docker-compose.yml`; `docs/plans/m5/m5-35-skalierbarkeit.md` §7.

**Otto (P):** Produktseite und Konfigurator von Hetzner, Screenshots vom 30.11.2026 (AX42-1, AX42-2, EX63-1, EX63-4, Serverbörse, Standorte des AX42).

**P\* (Rohdateien auf GitHub, gelesen am 30.11.2026):**
- PostgreSQL 16, Doku-Quelltext: https://github.com/postgres/postgres/blob/REL_16_STABLE/doc/src/sgml/ref/initdb.sgml, …/ref/pg_checksums.sgml, …/ref/pg_amcheck.sgml, …/wal.sgml (Abschnitt „Data Checksums“), …/config.sgml (`wal_log_hints`), …/monitoring.sgml (`checksum_failures`)
- PostgreSQL 18, Release Notes: https://github.com/postgres/postgres/blob/REL_18_STABLE/doc/src/sgml/release-18.sgml
- Docker-Image: https://github.com/docker-library/postgres/blob/master/16/trixie/docker-entrypoint.sh, https://github.com/docker-library/docs/blob/master/postgres/content.md
- PostGIS-Image: https://github.com/postgis/docker-postgis/blob/master/16-3.7/Dockerfile

**P\* (Hetzner auf GitHub):** https://github.com/hetznercloud/terraform-provider-hcloud/blob/main/docs/resources/network_subnet.md

**S (Suchtreffer über einen Hilfsagenten, 30.11.2026; Seite selbst nicht gelesen, Datum meist nicht erkennbar):**
- vSwitch und Networks: https://docs.hetzner.com/cloud/networks/connect-dedi-vswitch, https://docs.hetzner.com/networking/networks/connect-dedi-vswitch, https://docs.hetzner.com/cloud/networks/overview/, https://docs.hetzner.com/cloud/networks/faq, https://docs.hetzner.com/networking/networks/faq, https://docs.hetzner.com/robot/dedicated-server/network/vswitch, https://lowendtalk.com/discussion/comment/3644286/
- Object Storage: https://www.hetzner.com/storage/object-storage/pricing/, https://hetzner.com/pressroom/object-storage, https://docs.hetzner.com/storage/object-storage/overview, https://docs.hetzner.com/storage/object-storage/faq/general/, https://docs.hetzner.com/de/storage/object-storage/howto-protect-objects/protect-object-lock-retention, https://docs.hetzner.com/de/storage/object-storage/howto-protect-objects/manage-lifecycle, https://www.ifun.de/30-prozent-aufschlag-hetzner-erhoeht-server-preise-ab-april-275083/, https://dev.to/devopsdaily/hetzner-doubled-its-prices-again-the-ai-memory-crunch-is-why-64b
- Dedicated, IPv4, ECC, Vertrag: https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/, https://docs.hetzner.com/general/infrastructure-and-availability/ipv4-pricing, https://docs.hetzner.com/general/infrastructure-and-availability/faq-standardization-and-price-adjustment/, https://docs.hetzner.com/robot/dedicated-server/server-lines/ax-server, https://docs.hetzner.com/robot/dedicated-server/faq/faq, https://www.hetzner.com/news/new-ax42, https://docs.hetzner.com/de/general/billing-and-account-management/cancellation/cancellations-robot, https://docs.hetzner.com/robot/general/server-auction-faqs, https://webhosting.today/hetzner-has-now-raised-prices-three-times-in-2026/
- Sicherungsziele: https://upstash.com/blog/backblaze-b2-pricing-explained-2026, https://www.backblaze.com/docs/cloud-storage-object-lock, https://www.scaleway.com/fr/tarifs/storage, https://www.scaleway.com/en/docs/object-storage/api-cli/object-lock/
- Domain: https://www.hetzner.com/registrationrobot, https://domainoffer.net/tld/eu/inwx
- Übrige Anbieter, Deployment, Überwachung: wie M6-Plan §14.
