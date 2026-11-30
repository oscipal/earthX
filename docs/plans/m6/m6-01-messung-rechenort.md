# M6-01 — Rechenort messen (`adr/0022` Stufe 2): Plan

**Stand:** 30.11.2026, Fassung 3 (Ergebnis und Auswertung, §9b), Stand von `main` nach #475 (`dfd9ac8`). Messung am 30.11.2026 gelaufen.
**Aufgabe:** M6-01 aus `docs/plans/m6/m6-server-und-konten.md` §5 (Auftrag Otto, 30.11.2026). **Stufe C:** nur Dokumente, ein Draft-PR.
**Grundlage:** `adr/0022` §3, §8.1–§8.4; M6-Plan §4.1, §10, §11 (O5), §12a (F1 = 2, F2 = 1, F3); `projektplan.md` §1.1; `adr/0002`; `docs/lokale-pruefung.md`; Backlog Nr. 48 (Zahlen der Stufe 1).
**Geändert in diesem PR:** dieser Plan, „Nachtrag M6-01“ in `adr/0022` (§8.5, Statuszeile, §10) und eine Zeile im Entscheidungslog (Teil 2, §8). Unverändert bleiben `backend/`, `frontend/`, `scripts/`, `compose/`, `docker-compose.yml`, `.github/`, `.claude/`, `CLAUDE.md`, Backlog und die übrigen ADRs.

**Belegstufen** wie im M6-Plan: **M** in dieser Sitzung gemessen (nur an Stubs und Konfiguration, nie an einer Quelle); **P** im Repo gelesen (mit Pfad); **P\*** Primärseite über einen Hilfsagenten gelesen; **S** Suchtreffer oder Drittseite, Wortlaut nicht geprüft; **A** eigene Ableitung. Aus der Sitzung ist keine Quelle abgefragt (`adr/0002`), kein Konto angelegt, nichts bestellt.

---

## 0. Kurzfassung

1. **Drei VMs, je rund 3 h, parallel:** R1 AWS `eu-central-1` und R2 AWS `us-west-2` mit `m7i.xlarge`, R-H Hetzner Cloud `CCX23` in Falkenstein. Alle x86-64, 4 vCPU, 16 GB, Ubuntu 24.04 LTS (§2).
2. **Kosten:** rund **2,20 €** brutto bei 3 h je VM, rund **4,40 €** bei 6 h (Obergrenze), Dollar 1 : 1 als Euro gerechnet; unter 10 €, keine Kürzung nötig (§2.3). Preise S, außer IPv4 und Ausgang bei AWS (P\*).
3. **Der Block aus `adr/0022` §8.2 B läuft auf `main` nicht mehr:** Die Mosaik-Kachel braucht seit M5-30b eine Auswahl (`POST /collections/{dataset}/mosaic`), die Kachel-URL trägt nur noch deren ID. P1 misst deshalb zwei Anfragen, Auswahl und Kachel (§3).
4. **Messung auf der VM** mit zwei Bash-Dateien, die die VM aus diesem Plan zieht (§4.2); **Nutzersicht** mit einem `local-check`-Block auf Ottos Rechner über einen SSH-Tunnel (§4.4). Der Block hält die Regeln aus `docs/lokale-pruefung.md` ein; drei Punkte passen nicht ganz, Vorschlag in §4.5.
5. **Auswertung:** S1–S3 für R1 wie `adr/0022` §8.4, S1 und S3 auf die Summe aus Auswahl und Kachel; für R-H S1/S2 wie R1 plus S4 „R-H höchstens 0,5 s langsamer als R1“; verfehlt R-H S4, nennt der Bericht die Folgen als Optionen (§6). O5 beantwortet Q0/Q1 von R-H (§7).
6. **Freigabe (Otto, 30.11.2026):** F1 = 1 (höchstens 6 € brutto), F2 = 1 ergänzt, F3 = 1 mit eigenem Wegwerf-Schlüssel (§9a).
7. **Ergebnis (§9b):** S2 erfüllt (Q1 von Frankfurt zu ES-S1, DEM, EOPF 44–56 ms). S1 und S3 verfehlt: Kalte Sentinel-2-Kachel von Frankfurt 4,7 s, Oregon ist aus Ottos Sicht schneller (3,0 gegen 4,8 s). Die Kipp-Schwellen sind nicht erreicht, **Option 1 hält eingeschränkt**. R-H (FSN1) liegt 0,78 s über R1, ganz durch den längeren Weg nach Oregon; für EU-Quellen ist der Unterschied Q0 5 gegen 1 ms. O5: FSN1 → Frankfurt 5 ms, Wien 10 ms, Warschau 22 ms. Otto: F4 = 1 (Option 1 bleibt, Sentinel-2 bis EOPF bei Earth Search), F5 = 1 (AX42-1 in FSN1 bleibt, Abstand als Nachteil in M6-02).

---

## 1. Ausgangslage

| Punkt | Stand | Beleg |
|---|---|---|
| Stufe 1 (Ottos Rechner) | gelaufen am 30.10. (abends, schlechtes Netz) und am 01.11.2026 (tagsüber). 01.11.: Q1 ES-S2 1057 ms, EU-Quellen 130–173 ms; Q3 Oregon 3,6 MB/s, EU 7,8–12 MB/s; P1 kalt 6,7–7,3 s, P2 0,27 s, P3 4,3 s. S2-JP2 in Frankfurt anonym lesbar (`206`). | P, Backlog Nr. 48 |
| Was Stufe 1 nicht sagt | wie schnell der Server selbst an den Quellen ist (Q ohne Ottos Leitung), ob Frankfurt für Sentinel-2 aus Oregon trägt (S1), ob ein Standort bei Hetzner die EU-Quellen so nah hat wie AWS Frankfurt (O5) | `adr/0022` §8.4 |
| Umfang Stufe 2 | R1 und R2 (F2 = 1 vom 30.10.), dazu R-H im Rechenzentrum des geplanten AX-Servers (F2 = 1 mit Präzisierung, 30.11.) | `adr/0022` §9; M6-Plan §12a |
| R3, R4 | entfallen: R3 nur mit `adr/0022` F4 = 1 (beantwortet mit 2), R4 nur mit F6 = 2 (beantwortet mit 1) | `adr/0022` §8.3, §9 |
| Standort R-H | vorläufig Falkenstein (`fsn1`), endgültig dort, wo das AX-Modell bestellbar ist (Otto, 30.11.). R-H muss dort stehen, wo der AX-Server hinkommt (Otto, 30.11., Ergänzung a). AX42 laut Treffern in FSN1 und HEL1 bestellbar, NBG1 nicht belegt | Otto; S: docs.hetzner.com/general/others/order-processing (undatiert), Pressemitteilung AX42 (04/2024) |
| Kosten | bis 10 € grundsätzlich freigegeben; auf diesen Plan freigegeben: höchstens 6 € brutto (F1 = 1, 30.11.2026) | Otto, 30.11.; `projektplan.md` §1.1 |

---

## 2. VMs, Dauer und Kosten

### 2.1 Die drei VMs

| | R1 | R2 | R-H |
|---|---|---|---|
| Rolle (`adr/0022` §8.3) | Kern der Empfehlung (Frankfurt) | Gegenprobe Oregon | Standort des AX-Servers (O5) |
| Anbieter, Region | AWS `eu-central-1` | AWS `us-west-2` | Hetzner Cloud, Falkenstein `fsn1` |
| Typ | `m7i.xlarge`: 4 vCPU (Intel, 2 Kerne mit Hyperthreading), 16 GB | wie R1 | **`CCX23`**: 4 dedizierte vCPU (AMD), 16 GB, 160 GB lokal |
| Abbild | Ubuntu Server 24.04 LTS, x86-64 | wie R1 | Ubuntu 24.04, x86 |
| Platte | 30 GiB gp3 als Wurzel, „Delete on termination“ an | wie R1 | lokal im Typ enthalten |
| Netz | öffentliche IPv4, Security Group nur TCP 22 von Ottos IPv4 | wie R1 | Primäre IPv4 und IPv6, Cloud-Firewall nur TCP 22 von Ottos IPv4 |
| Dauer | geplant 3 h, Obergrenze 6 h | wie R1 | wie R1 |

**Warum diese Typen [A]:**

- **x86-64 ist Pflicht:** Das Postgres-Image baut pgvector für x86-64 (`compose/postgres/Dockerfile:20`); ARM-Typen (Graviton, Hetzner CAX) fallen weg.
- **R1/R2 `m7i.xlarge`:** genau 4 vCPU und 16 GB wie `adr/0022` §8.3 und wie die Rechnung im M6-Plan §4.1. `m6a.xlarge` wäre rund 15 % billiger [S], aber eine andere CPU-Familie; bei Kosten unter 1 € je VM zählt der Vergleich mit den bisherigen Zahlen mehr.
- **R-H `CCX23` (dediziert):** Bei Hetzner Cloud gibt es 4 vCPU mit 16 GB nur als CCX23 [S, sparecores.com]. Die geteilten Typen mit 16 GB haben 8 vCPU (CX43, CPX42) [S]. Dediziert passt außerdem zum AX-Server, der eigene Kerne hat (M6-Plan §4.2): P1 misst dann den Standort und nicht die Nachbarn auf demselben Host. Der Aufpreis gegenüber CX43 liegt für 3 h bei rund 0,30 € [A].
- **Ausweichregel für R-H (Otto, 30.11.2026, Ergänzung a): zuerst der Standort, dann der Typ.** Hetzner meldet seit 26.06.2026 „Limited availability“ für manche Neukunden [S, betterstack.com, pulsetic.com]. Reihenfolge: CCX23 in `fsn1`, dann CPX42 in `fsn1` (8 geteilte vCPU, 16 GB). `nbg1` nur, wenn das AX-Modell dort bestellbar ist; R-H steht immer dort, wo der AX-Server hinkommt. Entschieden ist Falkenstein oder Nürnberg (M6-Plan §12a, F3); ein anderer Standort wäre eine neue Entscheidung Ottos, wird nicht gemessen und im Bericht höchstens als Option 3 genannt (Otto, 30.11.2026, Korrektur zu a). Jede Abweichung kommt in die Ergebnistabelle.
- **Ubuntu 24.04 statt 26.04:** Das Installationsskript von Docker (`get.docker.com`) unterstützt 24.04 sicher [S, Vorwissen]; für 26.04 ist das hier nicht geprüft. Der Messwert hängt nicht an der Fassung.

### 2.2 Preise

| Posten | Preis | Quelle, Stand | Stufe |
|---|---|---|---|
| `m7i.xlarge` On-Demand Linux, `eu-central-1` | 0,2415 $/h | doit.com/compute/spot/eu-central-1/m7i.xlarge (undatiert; devzero.io und cloudprice.net gleich) | S |
| `m7i.xlarge`, `us-west-2` | 0,2016 $/h | doit.com/compute/spot/us-west-2/m7i.xlarge (undatiert) | S |
| Öffentliche IPv4 bei AWS | 0,005 $/h | AWS Price List, AmazonVPC, Fassung vom 29.11.2026, beide Regionen | P\* |
| Ausgang ins Internet bei AWS | 0,09 $/GB nach 100 GB frei je Monat und Konto (alle Regionen zusammen) | AWS Price List, AWSDataTransfer, Fassung vom 19.11.2026, gültig ab 01.11.2026 („beyond the global free tier“); die 100 GB nur S | P\*, 100 GB S |
| gp3, `us-west-2` | 0,08 $/GB·Monat | aws.amazon.com/ebs/pricing (Suchtreffer) | S |
| gp3, `eu-central-1` | nicht gefunden; gerechnet mit 0,12 $/GB·Monat als Obergrenze | — | A |
| `CCX23` | 85,99 €/Monat netto seit 15.06.2026; 0,1667 €/h brutto (21 %) → rund **0,138 €/h netto** | docs.hetzner.com/general/infrastructure-and-availability/price-adjustment (Suchtreffer), northflank.com, trackvps.com, webhosting.today vom 18.06.2026 | S |
| Primäre IPv4 bei Hetzner | 0,50 €/Monat netto; IPv6 frei | docs.hetzner.com/general/infrastructure-and-availability/ipv4-pricing (Suchtreffer) | S |
| Abrechnung Hetzner Cloud | stündlich, angefangene Stunde voll, Monatsdeckel; eine ausgeschaltete VM kostet weiter, bis sie gelöscht ist | docs.hetzner.com/cloud/billing/faq (Suchtreffer) | S |
| Traffic Hetzner | 20 TB inklusive (für CCX nicht gefunden) | Suchtreffer | S |

Veraltet und **nicht** verwendet: CCX23 23,99 € (vor 01.04.2026) und 31,49 € (01.04.–14.06.2026) [S]. Alle Seiten von `hetzner.com`, `docs.hetzner.com` und `aws.amazon.com` waren aus der Sitzung nicht abrufbar (DNS gesperrt), lesbar war nur die Preis-API von AWS. **Otto sieht den Preis beim Anlegen in der Konsole; der gilt.**

### 2.3 Kosten je VM und Summe

Rechnung [A]: Stunden × Stundenpreis, dazu IPv4 und Platte anteilig. Dollar ist zur Sicherheit **1 : 1 in Euro** gerechnet (Obergrenze; der Kurs ist nicht nachgeschlagen). AWS stellt in der EU Umsatzsteuer in Rechnung; gerechnet mit 19 % [A].

| VM | 3 h netto | 6 h netto (Obergrenze) |
|---|---|---|
| R1 `m7i.xlarge` | 0,72 + IPv4 0,02 + gp3 0,01 = **0,75** | 1,45 + 0,03 + 0,03 = **1,51** |
| R2 `m7i.xlarge` | 0,60 + 0,02 + 0,01 = **0,63** | 1,21 + 0,03 + 0,02 = **1,26** |
| R-H `CCX23` | 0,41 + IPv4 < 0,01 = **0,42** | 0,83 + < 0,01 = **0,84** |
| Ausgang AWS | < 0,1 GB (Kacheln, ein Zuschnitt, SSH) → im Freikontingent; ohne Freikontingent < 0,01 | gleich |
| **Summe netto** | **≈ 1,80 €** | **≈ 3,61 €** |
| **Summe brutto** (bis 21 %) | **≈ 2,20 €** | **≈ 4,40 €** |

Die Freigabe in F1 (höchstens 6 €) lässt darüber Luft für angefangene Stunden und eine längere Bauzeit. **Unter 10 €; eine Kürzung ist nicht nötig.** Wollte Otto trotzdem sparen: R2 weglassen (spart ein Drittel), dann entfällt S3 (§6).

Nicht berechnet: Eingang (bei AWS und Hetzner frei [S]), Docker-Images und Modell der Vektorsuche (Eingang). Neue AWS-Konten haben seit 07/2025 ein Startguthaben [S], das die Kosten decken kann; `m7i.xlarge` ist im „Free Plan“ vermutlich nicht zugelassen [S, unbelegt], deshalb rechnet der Plan ohne Guthaben.

---

## 3. Abgleich mit `main` (Stand `dfd9ac8`)

Jede Zeile ist am Code geprüft [P], außer wo „nicht prüfbar“ steht.

| Was `adr/0022` §8.2 B / §8.3 annimmt | Stand `main` | Folge im Plan | Beleg |
|---|---|---|---|
| Datensatz-ID `sentinel-2-c1-l2a` | gilt (gleiche ID wie die Collection bei Earth Search), föderiert, Lizenzstufe `processing` | unverändert | `backend/catalog/datasets/sentinel-2-c1-l2a.yaml:11`, `:92`, `:144` |
| Suche `POST /stac/search` mit `query` `eo:cloud_cover` `lte`, `limit` 100 | gilt: `query` oder `query_by_collection`; `eo:cloud_cover` ist Filter des Datensatzes; `limit` höchstens 100 | unverändert | `backend/earthx/api/main.py:98`, `backend/earthx/api/search_filters.py:49`, `backend/earthx/adapters/federated_search.py:55`, Datensatz `:376` |
| Überflug = Tag + `s2:datatake_id` | gilt: `results_group_by: [datetime, 's2:datatake_id']`, Datum als UTC-Tag | unverändert; die Auswahl bestimmt jetzt die VM (§4.2), Ottos Rechner liest sie von dort | Datensatz `:200`; `backend/earthx/catalog/registry.py:988` |
| Kachel `GET /collections/{ds}/mosaic/tiles/…?item=…&asset=…` | **geändert (M5-30b):** zuerst `POST /collections/{ds}/mosaic` mit `{"items": […], "assets": […]}` (2–2000 Szenen eines Überflugs, 1–4 Assets) → `201` (neu) oder `200` (gab es schon) mit `tiles`; dann `GET /collections/{ds}/mosaic/{auswahl}/tiles/WebMercatorQuad/{z}/{x}/{y}.png`. `item` und `asset` stehen nicht mehr in der URL. | P1 = Auswahl anlegen + erste Kachel, beide Zeiten getrennt und als Summe; P2 nur die Kachel | `backend/earthx/api/tiler.py:191`, `:1118`, `:1077`; `backend/earthx/api/mosaic_tiles.py:99`, `:118`, `:121`, `:141`; `frontend/src/api.ts:543` |
| Darstellung `op=band_math&op_version=1&params=…&rescale=-1,1&colormap_name=rdylgn&tilesize=512` | gilt: Operator-Schritte an der Mosaik-Kachel wie an einer Szene; `band_math` Version 1 weiter angenommen; `rdylgn` vorhanden; `tilesize` 256 oder 512 | unverändert, `params` fest kodiert statt `EscapeDataString` (gleiche URL auf beiden Seiten) | `backend/tests/earthx/api/test_tiler_mosaic_operator.py:193`, `:313`; `backend/tests/earthx/processing/version_1_mosaic_cases.py:14`; `backend/earthx/access/colormaps.py:72`; `backend/earthx/access/tiles.py:59` |
| Kachel z10 über 7,0° O / 46,0° N | `10/531/364` (Formel aus `Get-Tile`, in der Sitzung nachgerechnet) | fest im Skript | M |
| Zuschnitt `POST /collections/{ds}/download` mit `groups`, `assets`, `aoi`, `resolution: 1` | gilt; `resolution` nur noch 1 | unverändert | `backend/earthx/api/tiler.py:205`, `:1829` |
| Kalt: `delete from earthx_search_cache; delete from earthx_stats_cache` | beide Tabellen heißen so (Migrationen 002, 003); `earthx_search_cache` ist auch der Item-Cache der Mosaik-Kachel. **Neu:** `earthx_mosaic_selection` (Migration 017) hält die Auswahl 7 Tage; ohne Löschen wäre der zweite „kalte“ Lauf ein `200` ohne Anfrage an die Quelle | `kalt.sh` löscht alle drei, schema-qualifiziert | `backend/earthx/catalog/migrations/002_search_cache.sql:13`, `003_stats_cache.sql:19`, `017_mosaic_selection.sql:14`; `backend/earthx/api/mosaic_tiles.py:301`, `:348` |
| `tiler` neu starten, `/health` abwarten | gilt (`GET /health`) | unverändert | `backend/earthx/api/tiler.py:2694` |
| P4 `try-job.ps1` | liest lokale Logs (§8.3 Schritt 4) | entfällt wie in `adr/0022` | `adr/0022` §8.3 |
| `docker compose up -d --build` | startet heute zehn Dienste ohne Profil, darunter `worker` und `harvester`; Ports 5432, 3900, 8000–8003 auf allen Adressen | **auf der VM nur `api` und `tiler`** mit ihren Abhängigkeiten: `postgres`, `pgstac-migrate`, `catalog-load`, `objectstore-secrets`, `objectstore`, `objectstore-init` (in der Sitzung aus `docker compose config` abgeleitet [M]). `worker` und `harvester` braucht keine Messung; Profile `harvest`, `measure`, `materialize` bleiben aus. Ports nur auf `127.0.0.1` (§4.1) | `docker-compose.yml:15`–`:747` |
| `.env` aus `.env.example` | gilt; alle Werte leer oder lokale Platzhalter; `EARTHX_PROFILE` leer (keine Prototyp-Quellen), `EARTHX_HARVESTER_SCHEDULE` leer = `off` | unverändert | `.env.example`, README Schritt 2 |
| Bau der Images | `catalog-load` und `api` bauen die Stufe `search` und laden dabei das Modell der Vektorsuche von Hugging Face; `postgres` baut pgvector aus dem Quelltext | auf der VM erlaubt (Wegwerf-VM, kein Abruf aus der Sitzung); Bauzeit grob 10–20 min [A] | `backend/Dockerfile:98`–`:119`, `compose/postgres/Dockerfile` |
| Adressen der Quellen in §8.3 Schritt 2 (Q1–Q4) | nicht prüfbar (`adr/0002`); Stufe 1 lief am 01.11. mit denselben Mustern (S1 über `s3://`-Umschreibung, DEM, JP2, EOPF-Zip, PC mit anonymem Token) | übernommen; ergänzt um S2-JP2 und die Suchen von EOPF und PC (wie Stufe 1) und um **Q0** (§5) | Backlog Nr. 48 |

---

## 4. Befehle

### 4.1 Auf der VM einrichten (Bash, in der SSH-Sitzung)

Auf AWS ist der Nutzer `ubuntu`, auf Hetzner `root`; die Befehle sind für beide gleich. `docker compose up` ist hier erlaubt (Wegwerf-VM).

**V1 — Pakete und Docker** (danach neu anmelden, damit die Gruppe `docker` gilt):

```bash
sudo apt-get update -q && sudo apt-get install -y -q git jq curl
curl -fsSL https://get.docker.com -o get-docker.sh && sudo sh get-docker.sh
sudo usermod -aG docker "$USER"
exit
```

**V2 — Repo, Messdateien aus diesem Plan, Stack starten.** Der Stack läuft auf `main`; die Messdateien kommen aus dem Branch dieses PR. Die Schleife zieht jede Datei zwischen ihren Markern `vm-datei` heraus (§4.2, §4.3).

```bash
(
  set -e
  git clone -q --depth 1 https://github.com/oscipal/earthX.git ~/earthX
  mkdir -p ~/m6-01
  git -C ~/earthX fetch -q --depth 1 origin claude/gracious-goodall-im1byg
  git -C ~/earthX show FETCH_HEAD:docs/plans/m6/m6-01-messung-rechenort.md > ~/m6-01/plan.md
  for n in kalt.sh messung.sh docker-compose.override.yml; do
    awk -v n="$n" '$0 == "<!-- vm-datei:" n " -->" { f = 1; next } f && /^<!-- \/vm-datei -->/ { f = 0 } f && !/^```/' ~/m6-01/plan.md > ~/m6-01/"$n"
    test -s ~/m6-01/"$n"
  done
  mv ~/m6-01/docker-compose.override.yml ~/earthX/
  cp ~/earthX/.env.example ~/earthX/.env
  cd ~/earthX && docker compose up -d --build --wait api tiler
  docker compose ps --format 'table {{.Service}}\t{{.Status}}'
)
```

`--wait` kehrt erst zurück, wenn `api` und `tiler` gesund sind. Bricht V2 ab, steht der Fehler darüber; Otto schickt die letzte Zeile ohne Adressen.

**Die Überlagerung** bindet die veröffentlichten Ports an `127.0.0.1`, zusätzlich zur Firewall des Anbieters. Docker umgeht eine Firewall auf dem Rechner selbst (ufw), deshalb ist die Firewall des Anbieters die eigentliche Sperre (§5, Schritt 2). Compose liest `docker-compose.override.yml` neben `docker-compose.yml` von selbst; `!override` ersetzt die Liste, statt sie zu ergänzen. In der Sitzung mit `docker compose config` geprüft [M]: `api` 127.0.0.1:8000, `tiler` 127.0.0.1:8001, `postgres` 127.0.0.1:5432, `objectstore` 127.0.0.1:3900.

<!-- vm-datei:docker-compose.override.yml -->
```yaml
# M6-01, nur auf der Test-VM: die Ports von docker-compose.yml nur auf localhost.
services:
  postgres:
    ports: !override ["127.0.0.1:5432:5432"]
  objectstore:
    ports: !override ["127.0.0.1:3900:3900"]
  api:
    ports: !override ["127.0.0.1:8000:8000"]
  tiler:
    ports: !override ["127.0.0.1:8001:8000"]
```
<!-- /vm-datei -->

### 4.2 Messdateien auf der VM

`kalt.sh` stellt den kalten Zustand her (`adr/0022` §8.3 Schritt 3, um die Auswahl ergänzt). `messung.sh` misst Q0–Q4 je Quelle und P1–P3 aus Sicht des Servers (§8.3 Schritte 2 und 3; dort kopierte Otto die Kachel-URL von Hand, das entfällt). Es schreibt die Auswahl und den Zuschnitt nach `~/m6-01/`, damit Ottos Rechner dieselben Szenen misst (§4.4), und hängt seine Ausgabe an `~/m6-01/ergebnis.txt` an.

<!-- vm-datei:kalt.sh -->
```bash
#!/usr/bin/env bash
# M6-01: kalter Zustand fuer P1 und P3 (adr/0022, 8.3 Schritt 3): tiler neu gestartet, Item- und Statistik-Cache leer,
# keine gespeicherte Mosaik-Auswahl. Gibt nichts aus, wenn alles klappt.
set -euo pipefail
cd "$HOME/earthX"
docker compose restart tiler >/dev/null 2>&1 || { echo 'kalt: Neustart des tiler fehlgeschlagen' >&2; exit 1; }
docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "delete from public.earthx_search_cache; delete from public.earthx_stats_cache; delete from public.earthx_mosaic_selection;"' >/dev/null
for _ in $(seq 120); do
  curl -sf -o /dev/null http://localhost:8001/health && exit 0
  sleep 0.5
done
echo 'kalt: tiler nach 60 s nicht gesund' >&2
exit 1
```
<!-- /vm-datei -->

<!-- vm-datei:messung.sh -->
```bash
#!/usr/bin/env bash
# M6-01 (adr/0022, 8.1 und 8.3): Messung auf einer Test-VM. Aufruf: bash ~/m6-01/messung.sh <R1|R2|R-H> [quellen|plattform]
# Ausgabe nur Kuerzel, Status, ms und MB/s; nie Adressen, Item-IDs, Tokens oder Koordinaten.
set -uo pipefail
ort=${1:?Kuerzel des Orts fehlt: R1, R2 oder R-H}
teil=${2:-alles}
dir=$HOME/m6-01
box=6.9,45.9,7.1,46.1
per=2025-07-01T00:00:00Z/2025-08-31T23:59:59Z
es=https://earth-search.aws.element84.com/v1
eopf=https://stac.core.eopf.eodc.eu
pc=https://planetarycomputer.microsoft.com
cdse=https://stac.dataspace.copernicus.eu/v1
dem=https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N46_00_E007_00_DEM/Copernicus_DSM_COG_10_N46_00_E007_00_DEM.tif
api=http://localhost:8000
tiler=http://localhost:8001
ds=sentinel-2-c1-l2a
tile=10/531/364
look='op=band_math&op_version=1&params=%7B%22expression%22%3A%22(nir-red)%2F(nir%2Bred)%22%7D&rescale=-1,1&colormap_name=rdylgn&tilesize=512'
exec > >(tee -a "$dir/ergebnis.txt") 2>&1

ms() { awk -v s="${1:-}" 'BEGIN { if (s == "") print "-"; else printf "%.0f", s * 1000 }'; }
median() { sort -n | awk 'NF { v[++n] = $1 } END { if (n) print v[int(n / 2) + 1] }'; }
first() { curl -s --max-time 60 "$1" | jq -r "$2" 2>/dev/null; }

probe() {   # $1 Kuerzel, $2 Adresse (nie ausgegeben). Q0 TCP-Aufbau, Q1 neue Verbindung, Q2 offene Verbindung, Q3 16 MiB
  if [ -z "$2" ]; then printf '%-22s keine Adresse (Suche ohne Treffer oder Fehler)\n' "$1"; return; fi
  local code runs tcp cold warm mbs args=()
  code=$(curl -s -o /dev/null --max-time 60 -r 0-16383 -w '%{http_code}' "$2")
  runs=$(for _ in 1 2 3; do curl -s -o /dev/null --max-time 60 -r 0-16383 -w '%{time_starttransfer} %{time_connect} %{time_namelookup}\n' "$2"; done)
  tcp=$(awk '{ print $2 - $3 }' <<<"$runs" | median)
  cold=$(awk '{ print $1 }' <<<"$runs" | median)
  for _ in $(seq 10); do args+=(-o /dev/null "$2"); done
  warm=$(curl -s --max-time 120 -r 16384-32767 -w '%{time_starttransfer}\n' "${args[@]}" | tail -n 9 | median)
  mbs=$(curl -s -o /dev/null --max-time 300 -r 0-16777215 -w '%{speed_download}' "$2")
  printf '%-22s Status=%s Q0=%s ms Q1=%s ms Q2=%s ms Q3=%s MB/s\n' "$1" "$code" "$(ms "$tcp")" "$(ms "$cold")" "$(ms "$warm")" \
    "$(awk -v b="${mbs:-0}" 'BEGIN { printf "%.1f", b / 1048576 }')"
}

search() {   # $1 Kuerzel, $2 Adresse. Q0 TCP-Aufbau, Q4 Suche mit limit=1
  local code runs
  code=$(curl -s -o /dev/null --max-time 60 -w '%{http_code}' "$2")
  runs=$(for _ in 1 2 3 4 5; do curl -s -o /dev/null --max-time 60 -w '%{time_total} %{time_connect} %{time_namelookup}\n' "$2"; done)
  printf '%-22s Status=%s Q0=%s ms Q4=%s ms\n' "$1" "$code" "$(ms "$(awk '{ print $2 - $3 }' <<<"$runs" | median)")" \
    "$(ms "$(awk '{ print $1 }' <<<"$runs" | median)")"
}

quellen() {
  local s2 s1 jp ez tok b04
  s2=$(first "$es/search?collections=sentinel-2-c1-l2a&bbox=$box&datetime=$per&limit=1" '.features[0].assets.red.href // empty')
  s1=$(first "$es/search?collections=sentinel-1-grd&bbox=$box&datetime=$per&limit=1" '.features[0].assets.vv.href // empty' \
    | sed 's#^s3://sentinel-s1-l1c/#https://sentinel-s1-l1c.s3.eu-central-1.amazonaws.com/#')
  jp=$(first "$es/search?collections=sentinel-2-l2a&bbox=$box&datetime=$per&limit=1" '.features[0].assets["red-jp2"].href // empty' \
    | sed 's#^s3://sentinel-s2-l2a/#https://sentinel-s2-l2a.s3.eu-central-1.amazonaws.com/#')
  ez=$(first "$eopf/search?collections=sentinel-2-l2a-zarr3&bbox=$box&limit=1" '[.features[0].assets[] | select((.type // "") | test("zip"))][0].href // empty')
  tok=$(first "$pc/api/sas/v1/token/sentinel-2-l2a" '.token // empty')
  b04=$(first "$pc/api/stac/v1/search?collections=sentinel-2-l2a&bbox=$box&datetime=$per&limit=1" '.features[0].assets.B04.href // empty')
  echo '-- Quellen (Q0-Q3)'
  probe 'ES-S2 (us-west-2)' "$s2"
  probe 'ES-S1 (eu-central-1)' "$s1"
  probe 'DEM (eu-central-1)' "$dem"
  probe 'S2-JP2 (eu-central-1)' "$jp"
  probe 'EOPF (Wien)' "$ez"
  probe 'PC (West Europe)' "${b04:+$b04?$tok}"
  unset tok
  echo '-- Suchen (Q0, Q4)'
  search 'Earth Search' "$es/search?collections=sentinel-2-c1-l2a&bbox=$box&limit=1"
  search 'EOPF (Wien)' "$eopf/search?collections=sentinel-2-l2a-zarr3&bbox=$box&limit=1"
  search 'PC (West Europe)' "$pc/api/stac/v1/search?collections=sentinel-2-l2a&bbox=$box&limit=1"
  search 'CDSE (Warschau)' "$cdse/search?collections=sentinel-2-l2a&bbox=$box&limit=1"
}

plattform() {
  local query ids n k s a t b url runs
  echo '-- Plattform auf der VM (P1-P3 ohne U)'
  curl -sf -o /dev/null --max-time 10 "$tiler/health" || { echo 'tiler antwortet nicht: docker compose ps pruefen'; return 1; }
  query=$(jq -cn --arg ds "$ds" --arg per "$per" --argjson box "[$box]" \
    '{collections: [$ds], bbox: $box, datetime: $per, limit: 100, query: {"eo:cloud_cover": {lte: 20}}}')
  ids=$(curl -s --max-time 300 -X POST -H 'Content-Type: application/json' --data-binary "$query" "$api/stac/search" \
    | jq -c '[(.features // [])[] | {id, k: ((.properties.datetime | tostring | .[0:10]) + "|" + (.properties["s2:datatake_id"] | tostring))}]
             | group_by(.k) | map(select(length >= 2)) | sort_by(-length, .[0].k) | (.[0] // []) | [.[0:4][].id] | sort' 2>/dev/null)
  n=$(jq length <<<"${ids:-[]}" 2>/dev/null || echo 0)
  echo "Szenen im Ueberflug: $n"
  [ "${n:-0}" -ge 2 ] || { echo 'weniger als 2 Szenen: P1-P3 entfallen'; return 1; }
  jq -cn --argjson ids "$ids" '{items: $ids, assets: ["nir", "red"]}' >"$dir/auswahl.json"
  jq -cn --argjson ids "$ids" '{groups: [[$ids[0]]], assets: ["red", "nir"], resolution: 1,
    aoi: {type: "Polygon", coordinates: [[[6.975, 45.975], [7.025, 45.975], [7.025, 46.025], [6.975, 46.025], [6.975, 45.975]]]}}' >"$dir/zuschnitt.json"
  for k in 1 2 3; do
    bash "$dir/kalt.sh" || return 1
    read -r s a < <(curl -s -o "$dir/sel.json" -w '%{http_code} %{time_total}\n' --max-time 600 -X POST \
      -H 'Content-Type: application/json' --data-binary @"$dir/auswahl.json" "$tiler/collections/$ds/mosaic")
    url="$tiler$(jq -r '.tiles // empty' "$dir/sel.json" 2>/dev/null | sed "s#{z}/{x}/{y}#$tile#").png?$look"
    read -r t b < <(curl -s -o /dev/null -w '%{http_code} %{time_total}\n' --max-time 600 "$url")
    echo "P1 kalt, Lauf $k: Auswahl $s $(ms "$a") ms + Kachel $t $(ms "$b") ms = $(awk -v a="$a" -v b="$b" 'BEGIN { printf "%.0f", (a + b) * 1000 }') ms"
  done
  runs=$(for k in 1 2 3 4 5; do curl -s -o /dev/null --max-time 600 -w '%{http_code} %{time_total}\n' "$url"; done)
  echo "P2 warm: Status $(awk '{ print $1 }' <<<"$runs" | sort -u | paste -sd,), $(ms "$(awk '{ print $2 }' <<<"$runs" | median)") ms (Median aus 5)"
  bash "$dir/kalt.sh" || return 1
  read -r s a < <(curl -s -o /dev/null -w '%{http_code} %{time_total}\n' --max-time 900 -X POST \
    -H 'Content-Type: application/json' --data-binary @"$dir/zuschnitt.json" "$tiler/collections/$ds/download")
  echo "P3 Zuschnitt kalt: Status $s, $(ms "$a") ms"
}

echo "== M6-01 $ort, $(date -u +%F' '%H:%M) UTC, $(nproc) vCPU, $(free -g | awk '/^Mem/ { print $2 }') GB, main $(git -C "$HOME/earthX" rev-parse --short HEAD 2>/dev/null)"
case $teil in
  quellen) quellen ;;
  plattform) plattform ;;
  alles) quellen; plattform ;;
  *) echo "Teil unbekannt: $teil (quellen, plattform oder leer)"; exit 2 ;;
esac
```
<!-- /vm-datei -->

### 4.3 Auf der VM messen (Bash)

Nach V2, auf jeder VM mit ihrem Kürzel (`R1`, `R2` oder `R-H`). Dauer grob 10–15 min [A]. Am besten auf allen drei VMs etwa gleichzeitig, damit die Tageszeit gleich ist.

```bash
bash ~/m6-01/messung.sh R1
```

Erwartet [A, aus Stufe 1 und `adr/0022` §3]: `Status=206` überall, bei S2-JP2 `206` oder `403`; bei R1 Q1 zu den Frankfurter Quellen um 10–30 ms, zu ES-S2 um 300–500 ms; „Szenen im Ueberflug“ 2 bis 4; P1 Auswahl `201` und Kachel `200`. Liefert eine Zeile einen Fehler, bleiben die anderen gültig. `messung.sh R1 quellen` oder `… plattform` wiederholt nur einen Teil.

### 4.4 Nutzersicht von Ottos Rechner (`local-check`)

Der Block misst P1–P3 aus Ottos Sicht (U + Q + R) über je einen SSH-Tunnel, kopiert die Ergebnisse der VMs nach `$out` und schreibt `nutzersicht.csv`. Er braucht die Einträge `m6-r1`, `m6-r2`, `m6-rh` in `~\.ssh\config` (§5, Schritt 3), und `messung.sh` muss auf jeder VM gelaufen sein. Ausgaben liegen danach in `..\earthx-ausgaben\477-m6-01-nutzersicht\`.

**Tunnel startet Otto selbst** (Befund Otto, 30.11.2026: Ein mit `Start-Process -WindowStyle Hidden` gestarteter `ssh` lief als Prozess, lauschte aber nicht; von Hand im eigenen Fenster lauschte er). Je VM ein eigenes PowerShell-Fenster mit einem eigenen lokalen Port, beide Enden auf `127.0.0.1`; die Fenster bleiben offen, bis der Block fertig ist:

```powershell
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 127.0.0.1:18001:127.0.0.1:8001 m6-r1
```

```powershell
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 127.0.0.1:18002:127.0.0.1:8001 m6-r2
```

```powershell
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -L 127.0.0.1:18003:127.0.0.1:8001 m6-rh
```

Der Block prüft je VM nur, ob `http://127.0.0.1:<Port>/health` antwortet (je Versuch höchstens 5 s, drei Versuche). Antwortet ein Tunnel nicht, meldet er das und geht zur nächsten VM. Jeder Schritt schreibt eine Zeile (`Write-Host`), damit der Block nie still steht; die längste Wartezeit ohne Zeile ist ein kalter Lauf (Auswahl, Kachel oder Zuschnitt, höchstens 900 s).

Aufruf in einem vierten Fenster (im Wurzelverzeichnis des Repos, sauberer Arbeitsstand):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 477 -Name m6-01-nutzersicht
```

<!-- local-check:m6-01-nutzersicht -->
```powershell
# M6-01 Nutzersicht (adr/0022, 8.3 Schritt 4): P1-P3 von Ottos Rechner ueber je einen SSH-Tunnel, den Otto selbst startet.
# Die VMs heissen hier nur m6-r1, m6-r2, m6-rh (Eintraege in ~\.ssh\config); ihre Adressen stehen nur dort.
# Vorher auf jeder VM: messung.sh (legt auswahl.json und zuschnitt.json an). Ausgabe nur Kuerzel, Status und ms.
$ProgressPreference = 'SilentlyContinue'
# Direkt zu 127.0.0.1, nie ueber einen Proxy des Systems.
[Net.WebRequest]::DefaultWebProxy = New-Object Net.WebProxy
$Vms = @(
  [pscustomobject]@{ Host = 'm6-r1'; Ort = 'R1'; Port = 18001 }
  [pscustomobject]@{ Host = 'm6-r2'; Ort = 'R2'; Port = 18002 }
  [pscustomobject]@{ Host = 'm6-rh'; Ort = 'R-H'; Port = 18003 }
)
$Ds = 'sentinel-2-c1-l2a'
$Tile = '10/531/364'
$Look = 'op=band_math&op_version=1&params=%7B%22expression%22%3A%22(nir-red)%2F(nir%2Bred)%22%7D&rescale=-1,1&colormap_name=rdylgn&tilesize=512'
$SshOpts = @('-n', '-q', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3')
$Utf8 = New-Object System.Text.UTF8Encoding $false

function Get-Median($v) { $s = @($v | Where-Object { $null -ne $_ } | Sort-Object); if ($s.Count) { $s[[int][math]::Floor($s.Count / 2)] } }
# -n: ssh liest keine Konsoleneingabe; OpenSSH fuer Windows wartet sonst nach dem Ende des Befehls auf der VM.
# Argumente an ssh ohne Leerzeichen und ohne Anfuehrungszeichen: PowerShell 5.1 gibt sie sonst verfaelscht weiter.
function Invoke-Vm([string]$Vm, [string[]]$Command) {
  $o = & ssh @SshOpts $Vm @Command
  if ($LASTEXITCODE -ne 0) { throw "Befehl auf der VM fehlgeschlagen (Exit $LASTEXITCODE)" }
  ($o -join "`n")
}
function Time-Request([string]$Method, [string]$Url, [string]$Body, [switch]$Fresh, [int]$Timeout = 900) {
  $a = @{ Uri = $Url; Method = $Method; UseBasicParsing = $true; TimeoutSec = $Timeout }
  if ($Body) { $a.Body = $Body; $a.ContentType = 'application/json' }
  if ($Fresh) { $a.DisableKeepAlive = $true }
  $text = $null
  $sw = [Diagnostics.Stopwatch]::StartNew()
  try {
    $r = Invoke-WebRequest @a
    $s = [int]$r.StatusCode
    if ($r.Content -is [string]) {
      $text = $r.Content
    } elseif ([string]$r.Headers['Content-Type'] -like '*json*') {
      $text = [Text.Encoding]::UTF8.GetString($r.Content)
    }
  } catch {
    $s = 'Fehler'
    if ($_.Exception.Response) { $s = "Fehler $([int]$_.Exception.Response.StatusCode)" }
  }
  [pscustomobject]@{ Status = $s; Ms = [math]::Round($sw.Elapsed.TotalMilliseconds); Text = $text }
}

$rows = New-Object System.Collections.ArrayList
$failed = @()
foreach ($vm in $Vms) {
  $ort = $vm.Ort
  $tiler = "http://127.0.0.1:$($vm.Port)"
  Write-Host "${ort}: SSH pruefen"
  & ssh @SshOpts $vm.Host true
  if ($LASTEXITCODE -ne 0) { Write-Host "${ort}: per SSH nicht erreichbar, uebersprungen"; $failed += $ort; continue }
  try {
    $vmText = Invoke-Vm $vm.Host @('cat', '~/m6-01/ergebnis.txt')
    [IO.File]::WriteAllText((Join-Path $out "vm-$ort.txt"), $vmText, $Utf8)
    $sel = Invoke-Vm $vm.Host @('cat', '~/m6-01/auswahl.json')
    $crop = Invoke-Vm $vm.Host @('cat', '~/m6-01/zuschnitt.json')
    Write-Host "${ort}: Ergebnis der VM kopiert, Tunnel auf Port $($vm.Port) pruefen"
    $up = $false
    foreach ($k in 1..3) {
      if ((Time-Request Get "$tiler/health" -Fresh -Timeout 5).Status -eq 200) { $up = $true; break }
      Start-Sleep -Seconds 1
    }
    if (-not $up) { throw "Tunnel auf Port $($vm.Port) antwortet nicht; Fenster mit ssh -N fuer $($vm.Host) starten (Plan 4.4)" }
    $u = @(1..10 | ForEach-Object { (Time-Request Get "$tiler/health" -Timeout 5).Ms })
    Write-Host "${ort}: Tunnel antwortet, U $(Get-Median ($u | Select-Object -Skip 1)) ms"
    $p1 = @()
    $url = $null
    foreach ($k in 1..3) {
      Write-Host "${ort}: P1 Lauf ${k}: kalt machen"
      Invoke-Vm $vm.Host @('bash', '~/m6-01/kalt.sh') | Out-Null
      $a = Time-Request Post "$tiler/collections/$Ds/mosaic" $sel -Fresh
      if (-not $a.Text) { throw "Auswahl nicht angelegt ($($a.Status))" }
      $url = $tiler + (($a.Text | ConvertFrom-Json).tiles -replace '\{z\}/\{x\}/\{y\}', $Tile) + ".png?$Look"
      $b = Time-Request Get $url -Fresh
      Write-Host "${ort}: P1 Lauf ${k}: Auswahl $($a.Status) $($a.Ms) ms, Kachel $($b.Status) $($b.Ms) ms"
      $p1 += [pscustomobject]@{ Auswahl = $a; Kachel = $b }
    }
    $p2 = @(1..5 | ForEach-Object { Time-Request Get $url })
    Write-Host "${ort}: P2 warm $(Get-Median ($p2 | ForEach-Object Ms)) ms; P3 kalt machen"
    Invoke-Vm $vm.Host @('bash', '~/m6-01/kalt.sh') | Out-Null
    $p3 = Time-Request Post "$tiler/collections/$Ds/download" $crop -Fresh
    Write-Host "${ort}: P3 Zuschnitt $($p3.Status) $($p3.Ms) ms"
    [void]$rows.Add([pscustomobject]@{
      Ort = $ort
      U_ms = Get-Median ($u | Select-Object -Skip 1)
      P1_kalt_ms = ($p1 | ForEach-Object { '{0}+{1}={2}' -f $_.Auswahl.Ms, $_.Kachel.Ms, ($_.Auswahl.Ms + $_.Kachel.Ms) }) -join ' / '
      P1_Status = ($p1 | ForEach-Object { '{0}/{1}' -f $_.Auswahl.Status, $_.Kachel.Status } | Select-Object -Unique) -join ' '
      P2_warm_ms = Get-Median ($p2 | ForEach-Object Ms)
      P2_Status = ($p2 | ForEach-Object Status | Select-Object -Unique) -join ' '
      P3_ms = $p3.Ms
      P3_Status = $p3.Status
    })
  } catch {
    Write-Host "${ort}: $($_.Exception.Message)"
    $failed += $ort
  }
}
if ($rows.Count) {
  $rows | Format-Table -AutoSize | Out-String -Width 250 | Write-Host
  $rows | Export-Csv -Path (Join-Path $out 'nutzersicht.csv') -NoTypeInformation -Encoding UTF8
}
if (-not $rows.Count) { throw 'Keine VM gemessen.' }
if ($failed.Count) { throw "Nicht vollstaendig: $($failed -join ', ')" }
```
<!-- /local-check -->

Erwartet [A]: `P1_Status` `201/200`, `P2_Status` `200`, `P3_Status` `200`. `U_ms` ist die Rundlaufzeit Ottos zur VM samt Tunnel (`/health`, offene Verbindung).

**Warum die Ports 18001–18003:** Ottos lokaler Stack belegt 8000 und 8001 und muss dafür nicht gestoppt werden (`adr/0022` §8.3 verlangte das noch); der Block fasst keinen lokalen Dienst an. Ein Port je VM, damit alle drei Tunnel gleichzeitig offen sein können und der Block ohne Rückfrage durchläuft. `-Fresh` öffnet für P1 und P3 je eine neue Verbindung, weil der Neustart des `tiler` die alte schließt; das kostet einen Rundlauf zur VM mehr, wie die erste Verbindung eines Browsers [A].

### 4.5 Wo `docs/lokale-pruefung.md` nicht ganz passt

Die Regeln schützen Ottos lokale Datenbank vor Migrationen eines Branches. Der Block startet lokal nichts, liest keine lokale Datenbank und enthält kein `compose`; die Vorprüfung lässt ihn durch (in der Sitzung mit dem Test der Vorprüfung geprüft, §10). Drei Punkte liegen außerhalb dessen, was die Regeln vorsehen:

1. **Netz und SSH:** Der Block öffnet SSH-Verbindungen zu Ottos eigenen VMs und nutzt die Tunnel, die Otto vorher selbst startet (§4.4). Eine Quelle fragt er nicht selbst; das tun die VMs.
2. **Neustart und Löschen auf der VM:** `kalt.sh` startet dort den `tiler` neu und leert drei Tabellen. Die Vorprüfung sieht das nicht, weil es in `kalt.sh` steht. Es betrifft nur die Wegwerf-VM.
3. **Voraussetzungen außerhalb des Repos:** `~\.ssh\config` mit den drei Einträgen und ein eigener Schlüssel ohne Passphrase nur für diese Messung (wegen `BatchMode`, §5).

**Entschieden (Otto, 30.11.2026, F3 = 1 mit Bedingungen):** Der Block bleibt so. Der Schlüssel ist ein eigener, nur für diese Messung, liegt außerhalb des Repos (`~/.ssh/earthx-messung`) und wird nach der Messung gelöscht und bei AWS und Hetzner entfernt (§5, Schritt 8). Eine Änderung an `local-check.ps1` oder den Regeln ist nicht nötig.

**Argumente an native Programme (Otto, 30.11.2026, Ergänzung c):** Windows PowerShell 5.1 gibt ein Argument mit `"` an ein natives Programm verfälscht weiter. Im Block bekommt kein natives Programm ein `"`: Die JSON-Rümpfe gehen nur an `Invoke-WebRequest`; die Befehle an `ssh` stehen Wort für Wort als eigene Argumente ohne Leerzeichen (`@('bash', '~/m6-01/kalt.sh')`), und `ssh` setzt sie auf der VM mit Leerzeichen zusammen. `docker` und `sh -c` laufen nur auf der VM in Bash (`kalt.sh`), nicht in PowerShell. In der Sitzung geprüft (§10).

---

## 5. Schritte für Otto

Windows, PowerShell 5.1, kein Python. Konten, VMs, Schlüssel und Zahlungen macht nur Otto. Keine Adresse, keine Konto-ID und kein Schlüssel geht in den PR oder den Chat.

1. **Schlüssel** (einmal, PowerShell): `Get-Command ssh` muss den OpenSSH-Client finden (Teil von Windows 10/11). Dann

   ```powershell
   ssh-keygen -t ed25519 -f $HOME\.ssh\earthx-messung -C earthx-messung
   ```

   Ein eigener Schlüssel nur für diese Messung, außerhalb des Repos (F3). Passphrase leer lassen: Der Block läuft ohne Eingabe (`BatchMode`). Schritt 8 löscht ihn wieder, auch bei AWS und Hetzner.

2. **VMs anlegen** (Konsole des Anbieters; eingehend nur SSH von Ottos IPv4, sonst nichts offen):
   - **AWS R1** (Region Frankfurt) und **R2** (Region Oregon), je: *EC2 → Key pairs → Import key pair*, Name `earthx-messung`, Datei `earthx-messung.pub` (Schlüsselpaare gelten je Region, also in beiden importieren). *Launch instance:* Name `m6-r1` bzw. `m6-r2`; *Ubuntu Server 24.04 LTS (64-bit x86)*; Typ `m7i.xlarge`; Schlüsselpaar `earthx-messung`; *Network settings:* neue Security Group, nur „SSH“ mit Quelle „My IP“, keine weitere Regel; *Storage:* 30 GiB gp3, „Delete on termination“ an (Vorgabe). Optional vorher *Billing → Budgets* mit 10 $ und E-Mail-Alarm.
   - **Hetzner R-H:** im Projekt *Security → SSH Keys* `earthx-messung.pub` unter dem Namen `earthx-messung` hinzufügen; *Firewalls → Create*: eingehend nur TCP 22 von Ottos IPv4 mit `/32` (dieselbe Adresse, die AWS als „My IP“ zeigt), ausgehend nichts einschränken. *Add server:* Standort Falkenstein (bzw. der des AX-Servers), *Ubuntu 24.04*, Typ *Dedicated vCPU → CCX23* (sonst Ausweichregel §2.1: erst Standort, dann Typ), Netz IPv4 und IPv6, SSH-Key `earthx-messung`, Firewall von eben, Name `m6-rh`.
   - Startzeit je VM notieren.

3. **SSH-Einträge** (PowerShell; `<IPv4-…>` durch die Adresse aus der Konsole ersetzen; die Datei bleibt auf Ottos Rechner):

   ```powershell
   $c = "Host m6-r1`n  HostName <IPv4-R1>`n  User ubuntu`nHost m6-r2`n  HostName <IPv4-R2>`n  User ubuntu`nHost m6-rh`n  HostName <IPv4-RH>`n  User root`nHost m6-*`n  IdentityFile ~/.ssh/earthx-messung`n  IdentitiesOnly yes`n"
   Add-Content -Path $HOME\.ssh\config -Value $c -Encoding ascii
   ```

   Danach je VM einmal `ssh m6-r1` (bzw. `m6-r2`, `m6-rh`) und den Fingerabdruck mit `yes` bestätigen.

4. **Auf jeder VM einrichten:** in der SSH-Sitzung V1 (§4.1), neu anmelden, dann V2. V2 dauert grob 15–25 min [A].
5. **Auf jeder VM messen:** `bash ~/m6-01/messung.sh R1` (bzw. `R2`, `R-H`), §4.3.
6. **Nutzersicht:** auf Ottos Rechner drei Fenster mit je einem Tunnel (§4.4), dann im Repo in einem vierten Fenster der Aufruf aus §4.4; danach die Tunnel mit Strg+C beenden. Danach liegen `vm-R1.txt`, `vm-R2.txt`, `vm-R-H.txt`, `nutzersicht.csv` und `lauf.txt` in `..\earthx-ausgaben\477-m6-01-nutzersicht\`.
7. **VMs und Platten löschen**, sobald Schritt 6 durch ist:
   - AWS, je Region: *Instances → Terminate*; danach unter *Volumes* prüfen, dass kein Volume übrig ist; unter *Elastic IPs* nichts (der Plan legt keine an). Die Security Group darf bleiben (kostenlos) oder weg.
   - Hetzner: *Server → Delete*; danach unter *Primary IPs* und *Volumes* prüfen, dass nichts übrig ist (eine übrig gebliebene Primäre IP kostet weiter [S]). Die Firewall darf bleiben.
   - Endzeit je VM notieren.
8. **Schlüssel entfernen** (F3, Pflicht):
   - AWS, in **beiden** Regionen (Frankfurt und Oregon): *EC2 → Key pairs* → `earthx-messung` → *Delete*.
   - Hetzner: im Projekt *Security → SSH Keys* → `earthx-messung` → *Delete*.
   - Ottos Rechner: `Remove-Item $HOME\.ssh\earthx-messung, $HOME\.ssh\earthx-messung.pub`; die drei `Host`-Blöcke und den Block `Host m6-*` aus `~\.ssh\config` entfernen; die Zeilen der drei VMs aus `~\.ssh\known_hosts` entfernen.
9. **Kosten ablesen:** AWS *Billing → Bills* (aktueller Monat, je Region; Einträge erscheinen mit bis zu einem Tag Verzug); Hetzner Cloud Console *Usage* bzw. die nächste Monatsrechnung. Je VM: Typ, Stunden laut Abrechnung, Betrag.
10. **Ergebnisse zurück** an die Session dieses PR, nur als Tabelle (Vorlage §8): die Zeilen aus `vm-*.txt` und `nutzersicht.csv`, Kosten je VM, Abweichungen (anderer Typ oder Standort, Fehler). Vorher prüfen: keine IP, kein Hostname, keine Konto-ID, keine URL, keine Item-ID, kein Token, keine Koordinate. Die Skripte geben nichts davon aus; `lauf.txt` kann bei einem Fehler Meldungen von `ssh` enthalten und bleibt deshalb bei Otto.

---

## 6. Auswertung und Schwellen

**Messgrößen** wie `adr/0022` §8.1, mit zwei Änderungen [A]:

- **P1** = Auswahl anlegen + erste Kachel (§3). **S1 und S3 gelten für die Summe aus Auswahl und Kachel** (Otto, 30.11.2026, Ergänzung b): Die alte Route holte die Items der Szenen in der Kachel-Anfrage selbst; heute tut das die Auswahl, und die Kachel liest sie aus dem Cache. Nur die Summe entspricht der Kachel, für die `adr/0022` §3 und §8.4 die Schwellen gesetzt haben. Die Teile zeigen, ob die Zeit in den Item-Abrufen (Auswahl) oder in den Blöcken der COGs (Kachel) liegt. **P1 ist deshalb nicht eins zu eins mit Stufe 1 vergleichbar** (30.10. und 01.11.: eine Anfrage auf dem Stand vor M5-30b); verglichen wird nur zwischen R1, R2 und R-H, die alle denselben Stand messen.
- **Q0** (neu) = TCP-Aufbau, Median aus 3 bzw. 5: die reine Rundlaufzeit ohne TLS und ohne Antwortzeit der Quelle. Q1 enthält dazu DNS, TLS und das erste Byte. Q0 beantwortet O5 (§7) auch für CDSE, wo es ohne Konto nur die Suche gibt.

**Schwellen für R1** (`adr/0022` §8.4, unverändert). Option 1 gilt, wenn alle drei zutreffen:

- **S1** R1: P1 serverseitig für Sentinel-2 (Oregon), Summe aus Auswahl und Kachel, ≤ 4 s (Modell 3,6 s).
- **S2** R1: Q1 zu ES-S1, DEM und EOPF ≤ 60 ms (Modell „EU-Nachbar“).
- **S3** R2: P1 aus Nutzersicht bei Otto (Summe) **nicht** schneller als R1 aus Nutzersicht.

Sie kippt, wenn R1 bei P1 über 6 s liegt (dann Worker-Pool in Oregon für Sentinel-2 oder S2 aus JP2 in Frankfurt prüfen) oder eine EU-Quelle bei Q2 über 100 ms liegt.

**Regel für R-H** (Otto, 30.11.2026, F2 = 1, ergänzt). Der AX-Server steht nicht in Frankfurt, sondern rund 200 km davon. Die Frage ist, ob „Rechnen im Raum Frankfurt“ (Option 1) mit diesem Standort trägt:

- **S1-H** R-H: P1 serverseitig ≤ 4 s, wie S1.
- **S2-H** R-H: Q1 zu ES-S1, DEM und EOPF ≤ 60 ms, wie S2.
- **S4** R-H gegen R1: P1 serverseitig von R-H höchstens **0,5 s** über R1 (Mittel der drei kalten Läufe). Grund: Das Modell in `adr/0022` §3 trennt „gleiche Region“ (0,7 s) und „EU-Nachbar“ (1,1 s) um 0,4 s; liegt R-H darüber, ist der Standort für die EU-Quellen messbar schlechter als Frankfurt.

Halten S1-H, S2-H und S4, gilt Option 1 mit dem AX-Server. **Verfehlt R-H S4 (oder S1-H, S2-H), entscheidet nichts automatisch** (Otto, F2 ergänzt): Der Bericht nennt die Folgen als nummerierte Optionen mit den gemessenen Zahlen, Otto wählt. Mögliche Optionen, je nach Ergebnis:

1. AX-Server trotzdem am gemessenen Standort; der Abstand zu Frankfurt kommt als gemessener Nachteil in M6-02 (betrifft nur kalte Kacheln, warme kommen aus dem Cache).
2. Anbieter mit Rechenzentrum in Frankfurt (M6-Plan §4.1 Option 4; 1,5- bis 2,5-facher Preis [S]).
3. Ein anderer Standort des AX-Servers: eine neue Entscheidung Ottos, nicht gemessen.

**Stufe 1 und Stufe 2 zusammen** (`adr/0022` §8.4 letzter Absatz): Q1/Q3 von R1 gegen Stufe 1 zeigen, wie viel von Ottos 6,7–7,3 s seine Leitung war; U aus §4.4 zeigt, wie viel der Weg Nutzer ↔ Server ausmacht.

---

## 7. O5: Latenz vom AX-Standort

O5 (M6-Plan §11) fragt nach der Latenz vom Standort des AX-Servers zu AWS `eu-central-1`, Wien und Warschau. Antwort aus den Zeilen von R-H:

| Ziel | Messung | Wert für O5 |
|---|---|---|
| AWS `eu-central-1` | ES-S1, DEM, S2-JP2 | Q0 (Rundlauf) und Q1 (erstes Byte, neue Verbindung) |
| Wien | EOPF (Daten auf dem Datenhost von EODC) | Q0, Q1 |
| Warschau | CDSE, nur Suche (ohne Konto kein Download, `adr/0022` F4 = 2) | Q0; Q4 nur zum Vergleich |

Vorbehalt [A]: Q0 misst bis zum ersten Server des Anbieters. Steht vor CDSE oder EODC ein Verteilnetz oder ein Lastverteiler an einem anderen Ort, ist die Zahl kürzer als der Weg zu den Daten. Q1 und Q2 zu EOPF zeigen das: Sie enthalten die Antwortzeit des Datenhosts.

Zum Vergleich steht dieselbe Zeile von R1 daneben; so ist der Abstand Falkenstein ↔ Frankfurt direkt ablesbar.

---

## 8. Teil 2: Auswertung und Nachtrag (nach Ottos Ergebnissen)

In dieser Session, im selben PR, sobald Otto die Tabellen schickt:

1. **Ergebnistabellen hier** (ein Abschnitt „Ergebnis“): je Ort Q0–Q4 je Quelle, P1 (Teile und Summe) serverseitig und aus Nutzersicht, P2, P3, U; dazu Kosten je VM und Summe, Abweichungen.
2. **Auswertung** nach §6 (S1–S3 für R1, die von Otto gewählte Regel für R-H) und O5 nach §7.
3. **„Nachtrag M6-01“ in `adr/0022`:** Stufe 1 gelaufen am 30.10. und 01.11.2026 (Zahlen Backlog Nr. 48); Ergebnis Stufe 2; ob Option 1 hält; Folge für `adr/0022` §7.6 (Shortlist) und für M6-02.
4. **Entscheidungslog:** eine Zeile nur für das, was Otto entscheidet (Freigabe und Regel für R-H; ggf. Folge für den Standort).
5. Danach „fertig“.

**Vorlage für Ottos Rückmeldung** (nur Kürzel und Zahlen):

```text
Ort | Typ/Standort wie Plan? | Stunden | Kosten
R1  | ja                     | <h>     | <Betrag>
...
(Zeilen aus vm-R1.txt, vm-R2.txt, vm-R-H.txt unverändert)
(nutzersicht.csv)
```

---

## 9. Fragen an Otto

Beantwortet am 30.11.2026 (§9a); die Fragen bleiben im Wortlaut stehen.

**F1 — Freigabe der Messung?**
1. R1, R2, R-H wie §2.1, je geplant 3 h, Obergrenze 6 h, **höchstens 6 € brutto** zusammen **(Empfehlung)**
2. Nur R1 und R-H (ohne Oregon; S3 entfällt), höchstens 4 €
3. Andere Typen oder Dauer (bitte nennen)

**F2 — Regel für R-H?**
1. S1-H und S2-H wie R1, dazu S4 (R-H höchstens 0,5 s über R1) **(Empfehlung)**
2. Nur S1-H und S2-H
3. R-H nur zur Information, ohne Schwelle

**F3 — Der `local-check`-Block mit SSH, Tunnel und `kalt.sh` auf der VM (§4.5)?**
1. So zulassen; Schlüssel ohne Passphrase nur für diese Messung **(Empfehlung)**
2. Zulassen, aber mit Passphrase über `ssh-agent` (Otto startet den Dienst `ssh-agent` und lädt den Schlüssel vorher)
3. Kein Block; Otto führt die Nutzersicht von Hand aus

---

## 9a. Antworten Otto (30.11.2026)

- **F1 = 1:** R1, R2 und R-H, je 3 h, höchstens 6 h, zusammen höchstens 6 € brutto.
- **F2 = 1, ergänzt:** S1-H, S2-H und S4. Verfehlt R-H S4, nennt der Bericht die Folgen als Optionen (z. B. AX trotzdem, Anbieter in Frankfurt); keine automatische Entscheidung (§6).
- **F3 = 1 mit Bedingungen:** eigener Schlüssel nur für diese Messung, außerhalb des Repos (`~/.ssh/earthx-messung`); nach der Messung löschen und bei AWS und Hetzner entfernen (§5, Schritt 8).
- **Ergänzungen:** (a) Ausweichen bei R-H erst Standort, dann Typ (§2.1); (b) S1 und S3 auf die Summe aus Auswahl und Kachel, P1 nicht eins zu eins mit Stufe 1 vergleichbar (§6); (c) keine `"` in Argumenten an native Programme im Block (§4.5); (d) die Länge des Plans ist in Ordnung, weil die ausführbaren Blöcke den Großteil ausmachen.

- **F4 = 1 (nach der Messung, §9b.5):** Option 1 bleibt ohne Änderung; Sentinel-2 bleibt bei Earth Search, kalte Kacheln brauchen serverseitig rund 4,7 s (Frankfurt) bzw. 5,4 s (FSN1), bis EOPF-Zarr operativ ist (Wiedervorlage `adr/0017`, `adr/0022` F5 = 1). Kein JP2-Lesepfad, kein Worker-Pool in Oregon.
- **F5 = 1 (nach der Messung, §9b.5):** AX42-1 in FSN1 bleibt; der Abstand zu Frankfurt (+0,8 s bei kalten Kacheln aus Oregon, für EU-Quellen abgeleitet rund +0,1 s) kommt als gemessener Nachteil in M6-02.

Die Antworten stehen in der Log-Zeile zu M6-01 vom 30.11.2026.

---

## 9b. Ergebnis und Auswertung (Teil 2, 30.11.2026)

**Durchführung (Otto, 30.11.2026):** Typ und Standort wie geplant: R1 `m7i.xlarge` in `eu-central-1`, R2 `m7i.xlarge` in `us-west-2`, R-H `CCX23` in `fsn1`. Alle VMs liefen von 15:26 bis 16:40 MEZ, rund 1,25 h; Hetzner rechnet 2 angefangene Stunden ab. Gemessen wurde auf den VMs um 14:38 UTC, die Nutzersicht um 16:37 MEZ. Stand auf allen drei VMs `main` `dfd9ac8`.

**Abweichungen:** Die Nutzersicht lief erst im dritten Anlauf. Beim ersten lauschte der versteckt gestartete Tunnel nicht; behoben in `66a535e`, seitdem startet Otto die Tunnel von Hand. Beim zweiten wartete `ssh` ohne `-n` auf die Konsole; behoben in `5bfb7ba`. Die Zahlen stammen aus dem dritten Lauf.

**Standort R-H:** Die Serverwahl ist entschieden (Otto, 30.11.2026): AX42-1 in FSN1, festgehalten mit M6-02. Für R-H ist `fsn1` damit bestätigt.

### 9b.1 Quellen von der VM (Q0–Q4)

Je Feld: Q0 / Q1 / Q2 in ms, Q3 in MB/s. Status überall `206` (Quellen) bzw. `200` (Suchen).

| Quelle | R1 Frankfurt | R2 Oregon | R-H Falkenstein |
|---|---|---|---|
| ES-S2 (`us-west-2`) | 141 / 453 / 167 / 7,3 | 1 / 67 / 26 / 55,7 | 176 / 563 / 200 / 6,3 |
| ES-S1 (`eu-central-1`) | 1 / 44 / 21 / 85,6 | 142 / 480 / 166 / 7,4 | 5 / 44 / 27 / 81,7 |
| DEM (`eu-central-1`) | 1 / 44 / 19 / 85,3 | 142 / 460 / 167 / 7,3 | 5 / 53 / 27 / 81,3 |
| S2-JP2 (`eu-central-1`) | 1 / 41 / 22 / 85,6 | 142 / 470 / 163 / 7,3 | 5 / 45 / 25 / 81,4 |
| EOPF (Wien) | 12 / 56 / 15 / 74,8 | 158 / 638 / 161 / 6,6 | 10 / **205** / 13 / 49,5 |
| PC (West Europe) | 8 / 58 / 15 / 31,0 | 150 / 618 / 157 / 1,9 | 14 / 82 / 21 / 40,5 |

Suchen, Q0 / Q4 in ms:

| Suche | R1 | R2 | R-H |
|---|---|---|---|
| Earth Search | 1 / 347 | 5 / 85 | 5 / 230 |
| EOPF (Wien) | 13 / 57 | 160 / 644 | 11 / 188 |
| PC (West Europe) | 2 / 99 | 12 / 386 | 13 / 168 |
| CDSE (Warschau) | 32 / 408 | 178 / 1138 | 22 / 359 |

### 9b.2 Plattform (P1–P3)

P1 ist die Summe aus Auswahl und Kachel (§6), drei kalte Läufe. Mittel und Teile sind in der Sitzung gerechnet [A].

| | R1 | R2 | R-H |
|---|---|---|---|
| **P1 serverseitig** (ms) | 5088 / 4547 / 4365, **Mittel 4667** | 932 / 865 / 868, **Mittel 888** | 5532 / 5611 / 5195, **Mittel 5446** |
| davon Auswahl / Kachel (Mittel) | 397 / 4270 | 183 / 706 | 382 / 5064 |
| P2 warm serverseitig | 262 | 292 | 237 |
| P3 Zuschnitt serverseitig | 2980 | 628 | 2961 |
| U (Ottos Rundlauf mit Tunnel) | 50 | 383 | 87 |
| **P1 Nutzersicht** (ms) | 4815 / 4910 / 4635, **Mittel 4787** | 3319 / 2947 / 2843, **Mittel 3036** | 5903 / 5901 / 5384, **Mittel 5729** |
| P2 warm Nutzersicht | 312 | 879 | 310 |
| P3 Zuschnitt Nutzersicht | 2964 | 1476 | 3870 |

Status überall wie erwartet: Auswahl `201`, Kachel, P2 und P3 `200`; „Szenen im Ueberflug: 4“ auf allen drei VMs.

**Kosten (Otto, 30.11.2026):** R-H 0,33 € laut Hetzner-Konsole (Tab Kosten). AWS zeigte am 30.11. um 16:49 0,00 $, weil die Abrechnung verzögert läuft bzw. das Startguthaben greift; erwartet werden für R1 und R2 zusammen unter 1 $ (Schätzung [A, Preise §2.2]: R1 ≈ 0,31 $, R2 ≈ 0,26 $). Summe damit deutlich unter der Freigabe von 6 €. Ein abweichender AWS-Betrag wird nur nachgetragen, wenn er über 2 $ liegt.

### 9b.3 Schwellen

| Schwelle | Bedingung | Messwert | Ergebnis |
|---|---|---|---|
| S1 | R1: P1 serverseitig ≤ 4 s | 4,37–5,09 s, Mittel 4,67 s | **verfehlt** (um 0,7 s; Modell 3,6 s) |
| S2 | R1: Q1 zu ES-S1, DEM, EOPF ≤ 60 ms | 44 / 44 / 56 ms | **erfüllt** |
| S3 | R2: P1 Nutzersicht nicht schneller als R1 | R2 3,04 s gegen R1 4,79 s | **verfehlt** |
| Kippt bei | R1: P1 > 6 s oder eine EU-Quelle Q2 > 100 ms | höchstens 5,09 s; Q2 EU 15–22 ms | **nicht erreicht** |
| S1-H | R-H: P1 serverseitig ≤ 4 s | Mittel 5,45 s | **verfehlt** |
| S2-H | R-H: Q1 zu ES-S1, DEM, EOPF ≤ 60 ms | 44 / 53 / **205** ms | **formal verfehlt** wegen EOPF (Einordnung unten) |
| S4 | R-H: P1 serverseitig höchstens 0,5 s über R1 | +0,78 s (5,45 gegen 4,67 s) | **verfehlt** |

**Option 1 hält eingeschränkt [A].** Für die EU-Quellen trägt Frankfurt, wie das Modell es sagt: S2 ist erfüllt, Q2 liegt bei 15–22 ms, Q3 bei 75–86 MB/s. Für Sentinel-2 aus Oregon verfehlt Frankfurt S1 und S3, die Kipp-Schwellen erreicht es aber nicht. Nach `adr/0022` §8.4 gilt Option 1 damit nicht ohne Einschränkung, kippt aber auch nicht. Was daraus für Sentinel-2 folgt, entscheidet Otto (F4 unten).

**Zu Ottos Punkt 1 — wofür P1–P3 gelten:** P1–P3 messen nur **Sentinel-2**, dessen Quelle in `us-west-2` liegt. S3 sagt deshalb nur etwas über Datensätze aus Oregon. Für Datensätze in `eu-central-1` (S1 GRD, DEM, später S3, S5P, WorldCover) ist P1 nicht gemessen; für sie stehen nur Q0–Q3. Dass R2 aus Ottos Sicht schneller ist, liegt an der Quelle neben R2: 0,89 s serverseitig plus rund 2,1 s für Ottos 383 ms Rundlauf. Für eine EU-Quelle wäre es nach Q0 umgekehrt [A, nicht gemessen]. Warme Kacheln (P2) sind von R1 und R-H aus mit 0,31 s deutlich schneller als von R2 (0,88 s). Offener Punkt O-M1 unten.

**Zu Ottos Punkt 2 — Abstand R-H gegen R1 (S4):** Der Abstand von 0,78 s liegt fast ganz in der Kachel (+0,79 s), die Auswahl ist gleich (−15 ms). Die Zahlen tragen die Erklärung mit dem längeren Weg nach Oregon [A]:

- Die kalte Kachel ist eine Kette von Rundläufen (`adr/0022` §3, D1). R2 zeigt den Rest ohne Weg: 0,71 s bei Q0 1 ms.
- Rechnet man diesen Rest ab, braucht die Kachel von R1 aus (4,27 − 0,71) s / 140 ms ≈ **25,5** Rundläufe nach Oregon, von R-H aus (5,06 − 0,71) s / 175 ms ≈ **24,9**. Beide Orte zeigen also dieselbe Kette; nur der Rundlauf ist länger (Q0 176 gegen 141 ms, Q2 200 gegen 167 ms).
- Mit 25,5 Rundläufen und 35 ms mehr je Rundlauf ergeben sich für R-H 5,16 s; gemessen sind 5,06 s.
- Rechnen kann R-H mindestens so schnell wie R1: P2 warm 237 gegen 262 ms, P3 2961 gegen 2980 ms.
- Für die EU-Quellen beträgt der Unterschied nur Q0 5 gegen 1 ms. Bei gleicher Kette wären das rund 25 × 4 ms ≈ **0,1 s** mehr je kalter Kachel [A, abgeleitet, nicht gemessen; O-M1].

S4 misst damit, wie das Modell es vorgesehen hat, nur den längeren Weg nach Oregon, nicht einen schlechteren Standort für die EU-Quellen.

**Zu Ottos Punkt 3 — EOPF Q1 205 ms von R-H bei Q0 10 ms:** Q1 ist die Zeit bis zum ersten Byte auf einer neuen Verbindung, also DNS + TCP + TLS + Antwort. Q0 ist nur der TCP-Aufbau, ohne DNS. Die Antwortzeit des Servers scheidet als Ursache aus: Q2 auf offener Verbindung liegt bei 13 ms, gleich wie von R1 (15 ms). Damit stecken rund 190 ms in **DNS-Auflösung oder TLS-Handshake**. Welches von beiden, lässt sich mit diesen Zahlen nicht trennen, weil `messung.sh` die Zeiten von DNS und TLS nicht einzeln ausgibt. Bei der Suche bei EODC zeigt R-H dasselbe Bild: Q4 188 gegen 57 ms von R1, bei gleichem Q0. Bei einem IPv6-Fehlversuch mit Rückfall auf IPv4 läge Q0 nicht bei 10 ms; das ist also unwahrscheinlich [A]. Für Kacheln zählt das nur bei neuen Verbindungen; GDAL hält sie offen. S2-H ist deshalb nur formal verfehlt: Der Weg nach Wien ist von R-H aus so kurz wie von R1 (Q0 10 gegen 12 ms). Offener Punkt O-M2.

### 9b.4 O5: Latenz vom AX-Standort (FSN1)

| Ziel | von R-H (FSN1) | zum Vergleich R1 (Frankfurt) |
|---|---|---|
| AWS `eu-central-1` (ES-S1, DEM, S2-JP2) | Q0 **5 ms**, Q1 44–53 ms, Q2 25–27 ms, Q3 81 MB/s | Q0 1 ms, Q1 41–44 ms, Q2 19–22 ms, Q3 85 MB/s |
| Wien (EODC, EOPF) | Q0 **10 ms**, Q2 13 ms, Q3 50 MB/s; Q1 205 ms (DNS/TLS, s. o.) | Q0 12 ms, Q2 15 ms, Q3 75 MB/s; Q1 56 ms |
| Warschau (CDSE, nur Suche) | Q0 **22 ms**, Q4 359 ms | Q0 32 ms, Q4 408 ms |

**Antwort auf O5:** Von FSN1 aus ist AWS Frankfurt 5 ms entfernt, Wien 10 ms und der Einstieg von CDSE 22 ms. Der Vorbehalt aus §7 bleibt: Q0 reicht nur bis zum ersten Server des Anbieters. Alle drei Ziele liegen damit weit unter dem Profil „EU-Nachbar“ des Modells (25 ms).

### 9b.5 Optionen für Otto (keine automatische Entscheidung, F2)

**Beantwortet (Otto, 30.11.2026): F4 = 1, F5 = 1** (§9a). Die Optionen bleiben im Wortlaut stehen.

**F4 — Sentinel-2 aus Oregon (S1 und S3 verfehlt)?**
1. Option 1 bleibt ohne Änderung. Sentinel-2 kalt dauert serverseitig rund 4,7 s in Frankfurt bzw. 5,4 s in FSN1, bis EOPF-Zarr operativ ist (Wiedervorlage `adr/0017`, `adr/0022` F5 = 1). Warme Kacheln brauchen 0,24–0,31 s **(Empfehlung)**.
2. Zusätzlich Sentinel-2 aus JP2 in Frankfurt prüfen. Anonym lesbar (`206`), Q1 41–45 ms von R1 und R-H. Das braucht einen eigenen Lesepfad; JP2 ist nicht cloud-optimiert (`adr/0022` F5, Option 2).
3. Worker-Pool in Oregon nur für Sentinel-2: serverseitig 0,9 s, aus Ottos Sicht 3,0 s. Das wäre Drittland, also nur ohne Personendaten; es braucht einen zweiten Server und ist eine Rechtsfrage (`adr/0022` Option 3).

**F5 — R-H verfehlt S4 (und S1-H, S2-H formal)?**
1. AX42-1 in FSN1 bleibt, wie am 30.11. gewählt. Der Abstand zu Frankfurt kommt als gemessener Nachteil in M6-02: +0,8 s nur bei kalten Kacheln aus Oregon, für EU-Quellen abgeleitet rund +0,1 s **(Empfehlung)**.
2. Ein Anbieter mit Rechenzentrum in Frankfurt (M6-Plan §4.1, Option 4; 1,5- bis 2,5-facher Preis [S]). Spart rund 0,8 s bei kalten Sentinel-2-Kacheln; S1 bleibt auch in Frankfurt verfehlt.
3. Ein anderer Standort des AX-Servers wäre eine neue Entscheidung Ottos; er ist nicht gemessen.

### 9b.6 Offene Punkte aus der Messung

| # | Punkt | Wann |
|---|---|---|
| O-M1 | P1/P2 mit einem EU-Datensatz (z. B. Copernicus DEM) auf dem AX-Server nachmessen; prüft die abgeleiteten +0,1 s gegen Frankfurt und S3 für EU-Quellen | M6-05 oder M6-13 |
| O-M2 | Auf dem AX-Server die Zeiten von DNS und TLS zu EODC einzeln messen (`curl -w` mit `time_namelookup`, `time_connect`, `time_appconnect`); bei langsamem DNS einen anderen Resolver prüfen | M6-05 |
| O-M3 | AWS-Betrag nur nachtragen, wenn er über 2 $ liegt (erwartet unter 1 $; R-H 0,33 € steht fest) | Otto |
| O-M4 | ~~Antworten auf F4 und F5~~ **erledigt:** F4 = 1, F5 = 1 (Otto, 30.11.2026, §9a) | — |

---

## 10. Was in der Sitzung geprüft ist

Ohne Quelle, ohne Konto (`adr/0002`):

- `docker compose config` mit der Überlagerung aus §4.1: Ports von `api`, `tiler`, `postgres`, `objectstore` auf `127.0.0.1`; `up api tiler` startet genau die acht Dienste aus §3 [M].
- Herausziehen der drei VM-Dateien aus diesem Plan mit der Schleife aus V2; `bash -n` und `shellcheck` auf `kalt.sh` und `messung.sh` [M].
- `messung.sh … plattform` und `kalt.sh` gegen einen Stub für `api`, `tiler` und `docker` auf dem Rechner der Sitzung: Auswahl der Szenen, Rumpf von Auswahl und Zuschnitt, Kachel-URL, Ausgabe nur mit Kürzeln und Zahlen [M]. Der Teil `quellen` ist nicht ausgeführt (er fragt echte Quellen).
- Der `local-check`-Block mit der Vorprüfung aus `backend/tests/test_local_check_script.py` (lässt ihn durch) und dem dortigen Scanner auf Syntax erst ab PowerShell 7 (kein Fund); ASCII; kein Argument an `ssh` enthält `"` oder ein Leerzeichen (Ergänzung c) [M]. In PowerShell 5.1 ausgeführt ist er nicht; in der Sitzung gibt es kein PowerShell.

---

## 11. Quellen

**Im Repo (P):** `adr/0022` §3, §8; `docs/plans/m6/m6-server-und-konten.md` §4.1, §10–§12a; `docs/plans/nach-m4-backlog.md` Nr. 48; `docs/lokale-pruefung.md`; `scripts/local-check.ps1`; `docker-compose.yml`; `.env.example`; `README.md` (Start); `backend/Dockerfile`; `compose/postgres/Dockerfile`; Code-Stellen in §3.

**P\* (AWS Price List, über einen Hilfsagenten gelesen am 30.11.2026):**
- https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonVPC/20261129204758/eu-central-1/index.json und …/us-west-2/index.json
- https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSDataTransfer/20261119105841/eu-central-1/index.json und …/us-west-2/index.json

**S (Suchtreffer, 30.11.2026; Seite selbst nicht gelesen):**
- EC2: https://www.doit.com/compute/spot/eu-central-1/m7i.xlarge, https://www.doit.com/compute/spot/us-west-2/m7i.xlarge, https://www.doit.com/compute/spot/eu-central-1/m6a.xlarge, https://aws.amazon.com/ebs/pricing, https://aws.amazon.com/about-aws/whats-new/2025/07/aws-free-tier-credits-month-free-plan
- Hetzner: https://docs.hetzner.com/general/infrastructure-and-availability/price-adjustment/, https://docs.hetzner.com/general/infrastructure-and-availability/ipv4-pricing, https://docs.hetzner.com/cloud/billing/faq/, https://docs.hetzner.com/general/security-and-identify/fraud-prevention-faq/, https://docs.hetzner.com/general/others/order-processing/, https://www.hetzner.com/pressroom/new-ax42, https://northflank.com/blog/hetzner-cloud-server-price-increases, https://trackvps.com/hetzner-price-increase, https://webhosting.today/2026/06/18/hetzners-price-increases-reached-209-the-30-headline-applied-to-a-different-tier/, https://sparecores.com/server/hcloud/ccx23, https://sparecores.com/server/hcloud/cx43, https://sparecores.com/server/hcloud/cpx42, https://spendark.com/instances/ccx23/, https://betterstack.com/community/guides/web-servers/hetzner-cloud-review/, https://pulsetic.com/status/hetzner/incidents/3687/
