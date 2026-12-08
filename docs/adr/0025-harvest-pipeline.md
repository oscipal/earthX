# ADR 0025 — Harvest-Pipeline

- **Status:** **Angenommen** von Otto am 2026-11-06: F1–F9 jeweils Option 1 (Empfehlung), mit vier Ergänzungen (§11):
  - Betrieb in M5 nur lokal bei Otto, mit Anleitung bzw. Skript für Lauf und `discovery propose` (§8);
  - CKAN zusätzlich auf eine Liste von Herausgebern begrenzt (§5.2);
  - Lizenzregeln „Herausgeber + Lizenz-URI → Stufe“ als Datei in Git (§6.7);
  - Folgen zu `adr/0029` (`source_changed`), `adr/0026` (Embeddings) und zur Reihenfolge des YAML-Laders (§12).
- **Nachtrag 2026-11-15 (`adr/0033`, angenommen 2026-11-14):** Gelistete Einträge liegen in Postgres, nicht als YAML in Git; ihre Freigabe läuft über Lizenzkatalog, Freigaben je Herausgeber und Lauf-Freigaben mit Stichprobe statt über Kandidatendateien. Betroffen sind „Vorab fest“, K2, §5.1, §5.2, §5.4, §6.1a, §6.5–§6.7, §7.1 und §10; die Stellen tragen je einen Nachtrag. Wo ein Nachtrag und der Text davor sich widersprechen, gilt der Nachtrag.
- **Datum:** 2026-11-06 (Entwurf, Draft-PR [#300](https://github.com/oscipal/earthX/pull/300)); 2026-11-06 angenommen.
- **Aufgabe:** M5-03 laut `docs/plans/m5/m5-discovery-und-suche.md` §5a (Entscheidungsvorlage B, §4). Die Nummer 0025 ist dort fest vergeben.
- **Autonomiestufe:** C. Kein Produktivcode.
  - Geändert sind nur dieses ADR und eine Zeile im Entscheidungslog.
  - Nach den Antworten ein zweiter Messschritt mit derselben Methode (Zahl der Rasterfunde je Herausgeber, §5.2).
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Registry, Fixtures, Backlog, M5-Plan, `.importlinter`, `.github/`, `.claude/` und `CLAUDE.md`.
- **Vorab fest:**
  - Reihenfolge: zuerst Quellen von Hand, dann die Pipeline (Plan §5 Antwort 1).
  - Zunächst nur Raster (Antwort 2). **Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** gilt für volle Einträge; gelistete Einträge umfassen alle Datentypen (Tabellen, Vektor, Dokumente, Dienste) und auch Daten ohne direkten Download (Otto, 14.11.2026).
  - Discovery-Umfang: feste Liste bekannter Quellen plus STAC Index, dazu CKAN/DCAT-AP für GovData, data.gv.at und opendata.swiss; offene Suche erst in Paket 7b (Antwort 5).
  - Nur frei und ohne Schlüssel; anonymes Token zählt, kostenloses Konto nicht (Plan §2 Punkte 3 und 6).
  - Lizenz-Einstufung und Freigabe immer durch Otto (`CLAUDE.md`, B11).
  - Der YAML-Lader dieser Aufgabe trägt `legal_status`, das Präfix `proto-` und die Startprüfung aus `adr/0024` (§10, F10) sowie `access.account` aus `adr/0027` (§6.1, F8).
- **Grundlage:**
  - `ENTSCHEIDUNGEN_2026-09-18.md` §1, §3, §4, §5.
  - `KLAERUNGEN.md` B8, B9, B10, B11, B12, B13.
  - `projektuebersicht.md` §2 (Prinzipien 1, 2, 5, 11, 12, 15), §5 (Onboarding-Checkliste).
  - `projektplan.md` §4 M5 (Abnahme), §1.2.
  - `architekturplan.md` 3.1, 3.2, 4.1–4.5, 5.1, 5.2, 10, 11.
  - `adr/0009` (Einmal-Befehl `materialize`), `adr/0011` (Adapter-Interface), `adr/0022` (`data_region`), `adr/0023` (§7.4 Kataloge, §8.3, §11), `adr/0024` (Prototyp-Quellen), `adr/0027` (Quellen mit Konto).
- **Betroffen (mit der Annahme):** `catalog/datasets.py` und die sechs Importstellen von `REGISTRY`, `catalog/registry.py`, `discovery`, `gateway` (Kopfzeile `User-Agent`), `backend/Dockerfile`, Compose-Dienst `harvester`, neue Migrationen, `architekturplan.md` 4.3, 4.4, 5.1, Projektplan M5 (Abnahme).

---

## Methode und Belegstufen

Belegstufen wie in `adr/0022` und `adr/0023`:

- **M:** in dieser Sitzung gemessen; Verfahren unten.
- **P:** am Primärdokument selbst gelesen. Im Repo mit Pfad.
- **P\*:** Primärdokument über das Abrufwerkzeug eines Hilfsagenten gelesen, sinngemäß.
- **S:** Suchtreffer, Zusammenfassung oder Vorwissen, Wortlaut nicht geprüft.
- **A:** eigene Ableitung, ein Argument und kein Beleg.

**Messung vom 06.11.2026 [M]:**

- Nur Kataloge, nur Metadaten. Kein Asset, keine Datei, keine Fläche.
- Mit `curl` aus der Sitzung, wie Weg B in `adr/0023` §9.3. `gateway` verbindet sich ohne den HTTPS-Proxy der Sitzung mit der geprüften Adresse (`scripts/m5-01-sources/probe.py`, Kopf) und taugt hier deshalb nicht zum Messen. Ein Messskript liegt deshalb nicht bei.
- Je Endpunkt: ein `GET`; Status, Größe, ob `ETag` bzw. `Last-Modified` da ist, `Cache-Control`. Dann dasselbe mit `If-None-Match` bzw. `If-Modified-Since`. Dann ein zweites `GET`, um zu sehen, ob der Körper bytegleich ist.
- Bei CKAN zusätzlich `package_search` mit `rows=0` (nur die Zahl), mit `fq=metadata_modified:[NOW-7DAYS TO *]` und mit Facetten `res_format`, `groups`.
- Nach Ottos Antworten (Ergänzung 2): `package_search` mit Rasterfilter und Facetten `organization` bzw. `publisher_name`, dann mit Rasterfilter und Herausgeberliste; nur Zahlen und acht Titel als Stichprobe.
- Werte von `ETag`, Item-IDs und genaue Adressen von Dateien stehen nicht in diesem Dokument. Die Katalogadressen sind öffentlich und stehen in `adr/0023`.
- Nicht erreichbar aus der Sitzung: `www.data.gv.at` (Verbindung abgelehnt). Nicht gemessen: der ATOM-Feed des BEV (dessen `ETag` und `304` sind in `adr/0023` §4.2 schon gemessen).

---

## 0. Kurzfassung

1. **Der Dienst `harvester` ist heute eine leere Hülle** [P]: Er startet, meldet `/health` und tut nichts. Echte Discovery gibt es nur als Einmal-Befehl `materialize` für Items einer Bucket-Quelle, mit ETag, `304` und Lauf-Tabelle (§2).
2. **Bedingte Anfragen gibt es nicht überall** [M] (§3):
   - `304` auf `If-None-Match`: Collection-Seiten der FSDI, Collections von Earth Search, die Katalogliste des STAC Index, BEV und WorldCover (`adr/0023`).
   - Kein `ETag`, kein `Last-Modified`: die Collection-Liste der FSDI (514 Collections auf 6 Seiten, `no-store`), `package_search` bei GovData und opendata.swiss, `/v1/datasets` bei GeoSphere.
   - `metadata_modified` taugt bei CKAN nicht als Änderungszeichen: In den letzten 7 Tagen trugen bei GovData 82 811 von 161 380 Datensätzen ein neues Datum, bei opendata.swiss 7 352 von 16 211.
   - **Folge:** Die Abnahme „ein erneuter Lauf kostet nur bedingte Requests“ ist so nicht erreichbar. Entschieden mit F7 = 1: bedingt, wo die Quelle es kann; sonst eine Liste ohne Folgearbeit, entschieden über den Inhalts-Hash (Wortlaut §12).
3. **Entscheidung (Otto, 06.11.2026: F1–F9 je Option 1, §11)** (§8):
   - **Zustand in Postgres, Vorschläge in Git.** Die Pipeline läuft im Modul `discovery` als Befehle, die der Prozess `harvester` später nur zeitlich anstößt. Rohantworten, Inhalts-Hash und Zustand je Fund liegen in eigenen Tabellen.
   - **Ein Vorschlag ist ein Kandidat, kein Registry-Eintrag.** Aus einer geernteten Collection lassen sich Capabilities, Darstellung und die drei Eigenheiten nicht ableiten (B10, Plan §2 Punkt 7). Der Harvester schreibt deshalb Kandidatendateien. Was davon in den Katalog kommt, entscheidet Otto im PR.
   - **Neue Stufe „gelistet“** für Katalogeinträge mit Link (B11 Stufe 1, `adr/0027` W0): ein kleiner Eintrag mit Lizenz, Ausdehnung, Link und `access.account`, ohne Anzeige und ohne Processing.
   - **PR ohne Secret der Plattform:** Ein Befehl legt die Kandidaten auf einem Branch ab; den Draft-PR öffnet Otto mit eigenem Zugang (F1, §6.5).
   - **YAML-Lader:** Einträge unter `backend/catalog/`, ein Lader an einer Stelle, Prototyp-Verzeichnis nie im Image, Pflichtfelder `legal_status` und `access.account` ohne Vorgabe (§7).
4. **Mehrere Stände je Kachel** (swissALTI3D, BEV): Die Pipeline entscheidet die Regel nicht; die bleibt bei M5-08 (Plan F2). Sie betrifft sie an zwei Stellen: Dedupe darf Stände nicht zu Spiegeln zusammenlegen, und ein ATOM-Feed mit Stichtagen ergibt einen Kandidaten mit Ständen, nicht sechs (§9).
5. **Neu gemessen:** opendata.swiss lehnt den `User-Agent` von `curl` mit `403` ab und antwortet einem eigenen mit `200` [M]. `gateway` setzt heute keinen eigenen `User-Agent` [P]. Er wird Pflicht für den Harvester (§6.2).

---

## 1. Kontext und Frage

M5 soll den „Datacrawler“ bauen (Projektplan §4 M5). `adr/0023` hat die Quellen gesichtet und drei von Hand gewählt; dieses ADR legt fest, wie die Plattform Quellen danach selbst findet, prüft und zur Freigabe vorlegt.

**Fragen:**

1. Was kann der vorhandene `harvester`, und was davon trägt?
2. Wie sieht die Pipeline aus: Stufen, Zustand, Rohspeicherung, Inhalts-Hash, Kosten eines zweiten Laufs?
3. Wie kommen Vorschläge in den Git-Review, und was ist ein Vorschlag?
4. Wie sieht der YAML-Lader aus (B13 Stufe 2), mit `legal_status`, `proto-` und `access.account`?
5. Betreffen mehrere Stände je Kachel die Pipeline?

**Nicht Teil dieses ADR:** die Hybrid-Suche und das Bewertungs-Set (`adr/0026`), die Regel für mehrere Stände selbst (M5-08), Discovery-Stufen 2 und 3 (Paket 7, `architekturplan.md` 4.2), eine Review-Oberfläche (4.4: erst, wenn das Volumen es verlangt).

## 2. Befund am Code

| Stelle | Heute | Folge |
|---|---|---|
| `discovery/main.py:1–25` | Prozess `harvester`: FastAPI mit `/health`, sonst nichts („M1 stub“) [P] | Keine Logik zu erhalten; der Prozess ist frei |
| `docker-compose.yml:348–366` | Dienst `harvester` hängt an Postgres und am Objektspeicher (nur `depends_on`), ohne Schlüssel [P]; `tests/compose/test_compose_objectstore_wiring.py:41` prüft, dass er keinen bekommt | Objektspeicher wird nicht gebraucht (§4.3); die Abhängigkeit kann weg |
| `discovery/materialize.py` | Einmal-Befehl: Items einer Bucket-Quelle nach pgstac, eine Transaktion, `--force` [P] | Muster für jeden Pipeline-Schritt: Lauf gegen offene Verbindung und offenes `gateway`, CLI nur als Hülle |
| `catalog/migrations/004_materialize_runs.sql` | Lauf-Tabelle: je Lauf eine Zeile mit `source_version` (ETag), `loaded`/`unchanged` [P] | Vorbild für `earthx_harvest_run`; der Lauf liest seine letzte Version selbst |
| `adapters/cop_dem_bucket.py:244–311` | Bedingte Anfrage mit `if-none-match`; ohne ETag bricht der Lauf ab [P] | Bedingte Anfragen liegen heute im Adapter, nicht im `gateway` |
| `adapters/spec.py` | `AdapterSpec` je Protokoll mit `search`, `fetch`, `materialize`, Coverage [P] | Discovery von Collections ist eine **neue** Fähigkeit; sie gehört nach `adr/0011` in dieselbe Tabelle |
| `gateway/client.py:92–115`, `policy.py:61–75` | Allowlist je Aufrufer, 6 Verbindungen je Host, 3 Versuche bei `429/502/503/504`, `Retry-After` bis 10 s, Antwort bis 8 MB, keine Weiterleitung außerhalb der Liste [P] | Trägt den Harvester; es fehlen `User-Agent`, Abstand je Host, `robots.txt`, Unterbrecher je Host (§6.2) |
| `gateway` (Suche nach `User-Agent`) | kein eigener Kopf; nur `adapters/nominatim.py:384` setzt einen, aus `EARTHX_GEOCODER_USER_AGENT` mit Vorgabe aus der Repo-Adresse (`api/dependencies.py:45`) [P] | Vorbild für den Harvester |
| `catalog/datasets.py:789` | `REGISTRY` als Modulkonstante aus zwei Einträgen und `RETIRED` [P]; importiert in `catalog/load.py`, `api/main.py`, `api/tiler.py`, `discovery/materialize.py`, `runner/cli.py`, `runner/recipe_file.py` | Der Lader ersetzt sechs Importe durch eine Funktion (`adr/0024` §3) |
| `catalog/registry.py:306–312` | `AccessInfo` mit `token_free_checked_at: date` (Pflicht) [P] | Für `free_account` muss das Datum leer sein können (`adr/0027` §6.1) |
| `catalog/registry.py:726–737` | `HealthInfo` nur mit `status`; „ein echtes Prüfdatum kommt mit M5 auf einem eigenen Feld“ [P] | Prüfdatum gehört nicht in YAML (§6.6) |
| `catalog/pgstac.py:139–150` | `load_registry` schreibt alle Einträge und entfernt föderierte Collections, die fehlen [P] | Bleibt der Weg nach pgstac; neue Stufe „gelistet“ kommt dazu |
| `backend/Dockerfile:52` | `COPY earthx ./earthx`; Build-Kontext ist `./backend` [P] | YAML muss unter `backend/` liegen, um ins Image zu kommen |
| `backend/requirements.lock` | `pyyaml==6.0.3` und `pydantic==2.13.5` schon gesperrt [P] | Kein neues Paket nötig |

## 3. Messung an den Katalogen [M]

| Endpunkt | Größe | `ETag` | bedingt | `Cache-Control` | zweiter Abruf bytegleich |
|---|---|---|---|---|---|
| FSDI `/collections?limit=100` | 284 KB je Seite, 514 Collections auf 6 Seiten | nein | — | `no-store, private` | ja |
| FSDI `/collections/ch.swisstopo.swissalti3d` | 2 KB | ja, stark | `304` | `max-age=600, public` | ja |
| Earth Search `/v1/collections` | 82 KB | ja, schwach | `304` | — | ja |
| STAC Index `/api/catalogs` | 83 KB, 153 Einträge (65 APIs, 88 statisch) | ja, schwach | `304` | — | ja |
| GovData `package_search?rows=10` | 181 KB | nein | — | `max-age=3600` | ja |
| opendata.swiss `package_search?rows=10` | — | nein | — | `max-age=0, must-revalidate` | — |
| GeoSphere `/v1/datasets` | 14 KB | nein | — | — | ja |

**Weitere Befunde [M]:**

- **Lizenz an der FSDI:** 99 der ersten 100 Collections tragen `license: proprietary`, eine `CC-BY`. Die Lizenz steht also nicht maschinenlesbar im STAC-Feld; die Einstufung braucht den Link auf die Bedingungen (wie `adr/0023` §7.4).
- **Umfang CKAN:** GovData 161 380 Datensätze, opendata.swiss 16 211.
- **Änderungsdatum:** `metadata_modified` in den letzten 7 Tagen bei GovData 82 811 (51 %), bei opendata.swiss 7 352 (45 %). Ob sich der Inhalt geändert hat oder nur das Datum beim Weiterernten aus Länderportalen, ist nicht gemessen. Für die Pipeline zählt: Das Datum allein spart wenig [A].
- **Raster in CKAN:** `res_format` ist teils EU-Vokabular, teils Freitext. GovData: TIFF 731, GEOTIFF 274, NETCDF 864, JPEG2000 2, HDF 3 (EU-URIs), `GeoTIFF` als Freitext 1. opendata.swiss: TIFF 371, GeoTIFF 13, NetCDF 0. Ein Rasterfilter braucht je Katalog eine eigene Liste von Formatwerten.
- **`User-Agent`:** opendata.swiss antwortet `curl` mit `403`, einem eigenen `User-Agent` mit Projektadresse mit `200`, ebenso dem Standard von `httpx`.

## 3a. Stand der Technik

Recherche eines Hilfsagenten am 06.11.2026. Die Doku-Seiten von CKAN, GitHub, IETF und OAI waren aus der Sitzung gesperrt; gelesen wurde deshalb der Quelltext der Doku bzw. des Dienstes auf GitHub (Quellen in §12).

- **ckanext-harvest** ist das Vorbild für Sammeln, Holen und Einspielen [P\*]:
  - Stufen `gather`, `fetch` und `import`.
  - Je Fund ein Objekt mit `guid`, Rohinhalt und Zustand (`WAITING`, `FETCH`, `IMPORT`, `COMPLETE`, `ERROR`).
  - Ein Merker `current` zeigt den zuletzt eingespielten Stand.
  - Der CKAN-Harvester dort erkennt Änderungen nur am Datum `metadata_modified`, ohne Inhalts-Hash. Er fragt mit `fq=metadata_modified:[<seit> TO *]`, eine Stunde Überlappung und `rows=100`.
- **ckanext-dcat** [P\*]:
  - Der RDF-Harvester spielt jeden Datensatz bei jedem Lauf neu ein.
  - Gelöschte Datensätze erkennt er als Menge: bekannte IDs minus gefundene IDs.
  - Die DCAT-Endpunkte `/catalog.{ttl,xml,jsonld}` kennen `modified_since` und blättern mit Hydra-Links, 100 Datensätze je Seite.
  - Ob GovData, opendata.swiss und data.gv.at sie anbieten, ist nicht belegt.
- **CKAN-API** [P\*, Quelltext]:
  - `package_search` liefert höchstens 1 000 Zeilen je Seite (`ckan.search.rows_max`).
  - Die API setzt selbst kein `ETag` und kein `Last-Modified`. Das passt zu §3.
  - Ein Abruf ab einem Datum findet keine gelöschten Datensätze; dafür braucht es von Zeit zu Zeit die volle Liste der IDs.
- **Folgerung [A]:**
  - Datum als Vorfilter, Inhalts-Hash als Entscheidung.
  - Löschungen über einen vollen ID-Abgleich in größerem Abstand (Vorschlag: wöchentlich).
  - Das ist genau, was ckanext-harvest fehlt und was §3 nahelegt.
- **STAC Collection Search** ist eine Extension im Stand „Candidate“ [P\*]. Sie kennt `bbox`, `datetime`, `q` und `filter` und sagt nichts zu `ETag`. Die FSDI braucht sie nicht, weil 514 Collections in 6 Seiten passen [M].
- **STAC Index:** `/api/catalogs` ist nicht dokumentiert [S]. Die Antwort trägt ein `ETag` [M]. Das ist ein Register (Stufe 0), keine zugesagte Schnittstelle; bricht es, fällt nur die Stufe 0 aus.
- **STAC Atlas** ist ein Studienprojekt der Universität Münster mit eigenem Crawler über den STAC Index, ohne dokumentierten öffentlichen Dienst [P\*]. Es taugt als Vergleich, nicht als Quelle.
- **INSPIRE-ATOM:**
  - Aufbau: Ein Dienst-Feed verweist auf Datensatz-Feeds; deren Einträge tragen die Dateien. `<updated>` ist in Feed und Eintrag Pflicht [S].
  - Wie Stände eines Datensatzes darin stehen, ist nicht belegt (§9).
- **`robots.txt` (RFC 9309):** nach Sekundärquellen [S]:
  - `4xx` auf `robots.txt` heißt alles erlaubt; `5xx` oder nicht erreichbar heißt nichts erlaubt.
  - Die Datei höchstens 24 h cachen.
- **Vergleich [S]:** GeoNetwork (CSW, OAI-PMH, THREDDS, geplant, UUID-basiert) und pycsw (CSW-T Harvest, Neuernten per cron) ernten Metadaten nach demselben Muster. Keines prüft Zugang und Format der Assets wie Verify hier.

## 4. Kriterien

| # | Kriterium |
|---|---|
| K1 | **Rücksicht auf die Quellen:** bedingte Anfragen, wo möglich; Abstand je Host; eigener `User-Agent`; `robots.txt` (`architekturplan.md` 4.3) |
| K2 | **Eine Wahrheit** (B13 Punkt 3): kuratierte Einträge nur in Git, pgstac daraus befüllt; kein zweiter gepflegter Bestand in der Datenbank. **Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Jede Entscheidung (Quelle, Lizenz, Freigabe, Sperre) liegt nur in Git; der Inhalt gelisteter Einträge liegt nur in Postgres, die Datenbank hält von den Entscheidungen nur eine abgeleitete Kopie (`adr/0033` §4) |
| K3 | **Kein Eintrag ohne Otto:** Der Harvester setzt nie `legal_status`, Lizenzstufe oder Capabilities (`adr/0024` R1, B10, B11) |
| K4 | **Sicherheit:** Jede Adresse aus einem fremden Katalog ist nicht vertrauenswürdig (Prinzip 15, `architekturplan.md` 11); alles über `gateway`; keine Secrets der Plattform, wo es ohne geht |
| K5 | **Idempotent und inkrementell:** ein zweiter Lauf ohne Änderung erzeugt keine Arbeit und keinen PR |
| K6 | **Wenig Aufwand** für 1–3 Personen; PRs unter dem Richtwert; Schritte einzeln testbar mit Fixtures |
| K7 | **Prüfbar ohne Netz:** alle Stufen gegen `tests/fixtures`, CI erreicht keine Quelle |

## 5. Pipeline

### 5.1 Stufen (nach `architekturplan.md` 4.3)

| Stufe | Was der Harvester tut | Ergebnis |
|---|---|---|
| **Seed** | liest die Quellenliste aus Git (§5.2) | je Quelle Protokoll, Adresse, Hosts, Filter, Takt |
| **Fetch** | holt Listen und Einträge über `gateway`, bedingt wo möglich | Rohantwort mit `ETag`/`Last-Modified` und SHA-256 |
| **Extract** | Rohformat → Zwischenform, ein Extraktor je Protokoll (STAC, CKAN, GeoSphere, ATOM) | Datensätze mit Schlüssel je Quelle |
| **Normalize** | Zwischenform → STAC-Collection; Unbekanntes bleibt in der Rohantwort | normierte Collection, eigener Hash |
| **Validate** | STAC-Form, eigene Pflichtfelder: Beschreibung, Lizenzangabe oder Link, Zitierangabe | gültig / mit Mängeln |
| **Verify** | anonymer `HEAD` und `Range` auf höchstens 3 Assets je Datensatz (§6.3) | Zugang, Format, Hosts, Vorschlag `access.account` |
| **Enrich** | Footprint aus der Ausdehnung, `data_region` nur bei AWS-Hosts (`adr/0022`), Lizenz nach den Regeln aus §6.7. Kein Embedding: das rechnet `catalog-load` (§12 b) | Vorschlagsfelder |
| **Dedupe** | DOI, dann kanonische Adresse, dann Titel und Herausgeber (unscharf) | ein Kandidat, mehrere Distributionen (§6.4) |
| **Review** | Kandidatendatei, Draft-PR (§6.5) | `in_review` |
| **Publish** | Merge durch Otto; `catalog-load` beim Start | `published` |

**Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Für gelistete Einträge läuft Verify nur in der Stichprobe des Laufs (3 Assets je Eintrag wären bei 10⁶ rund 3·10⁶ Anfragen an fremde Hosts); die Zugangsart (`access.account`, `access.delivery`) kommt aus den Metadaten. Review und Publish sind für sie Stapel, Lauf-Bericht und Freigabedatei (`adr/0033` §8) statt Kandidatendatei und PR.

Jede Stufe ist über den Hash ihrer Eingabe geschlüsselt (`architekturplan.md` 4.3). Bleibt der Hash der Rohantwort gleich, endet der Fund nach Fetch. Ändert sich nur die Normalisierung (neuer Code), wird aus der gespeicherten Rohantwort neu abgeleitet, ohne neu zu holen.

### 5.2 Seed: Quellen sind Konfiguration

Eine YAML-Datei je Quelle unter `backend/catalog/sources/` (F8 = 1), im Review wie Einträge:

- `source_id`, `protocol` (`stac-api`, `ckan`, `stac-index`, `geosphere`, `inspire-atom`), `endpoint`, `hosts`;
- Filter je Protokoll, z. B. CKAN `fq` mit den Formatwerten aus §3, STAC eine Liste von Collection-Präfixen;
- `max_requests_per_run`, `min_interval_s` je Host, Takt (`daily`, `weekly`);
- `maturity` der Quelle (wie in der Registry);
- bei CKAN eine **Liste der Herausgeber** (Ergänzung 2, Otto 06.11.2026): nur Datensätze dieser Stellen kommen in die Pipeline.

**Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Der Rasterfilter wird zum Filter „räumliche Angabe vorhanden“ (GovData 68 017 von 165 427 Datensätzen, `adr/0033` §2.2), jeder Datentyp. Die Herausgeberliste entfällt als Filter; Lizenzkatalog, Freigaben je Herausgeber und Warteliste übernehmen ihre Rolle (`adr/0033` F9 = 1, §6).

**Erste Seed-Liste (F6 = 1, fest):** FSDI STAC, Earth Search v1, GeoSphere `/v1/datasets`, BEV ATOM, STAC Index (nur als Register, Stufe 0: liefert Kataloge, keine Datensätze), GovData, opendata.swiss, data.gv.at (aus der Sitzung nicht erreichbar, Messung bei Otto). AWS Open Data Registry, EODC und CEOS FedEO bleiben für später.

**Herausgeber für CKAN** (aus `adr/0023` §3–§5, Vorschlag für die erste Seed-Datei; Änderungen im Review):

| Katalog | Herausgeber |
|---|---|
| GovData | DWD, BKG, DLR, Thünen-Institut, die Vermessungs- und Geoinformationsämter der 16 Länder (z. B. LVermGeo SH, LGL BW, Geobasis NRW, LVermGeo ST, TLBG, HLBG, LGLN, LGV Hamburg, GeoInformation Bremen) |
| opendata.swiss | swisstopo, MeteoSchweiz, BAFU, Amt für Geoinformation Liechtenstein |
| data.gv.at | GeoSphere Austria, BEV, die Geodatenstellen der neun Länder |

- **Feld:** GovData führt den Herausgeber im Zusatzfeld `publisher_name` (DCAT-AP.de), nicht in `organization`; `organization` ist dort der Lieferweg (z. B. `gdi-de`, `mcloud`) [M]. opendata.swiss führt ihn in `organization` [M]. Die Seed-Datei nennt deshalb je Katalog Feld und Werte; die Werte sind Freitext und werden genau verglichen, nicht unscharf [A].
- **Volumen nach dem Filter [M, Zählabfragen 06.11.2026]:**
  - GovData: 2 150 Rasterfunde (Formatfilter aus §3), davon **645** von Stellen der Liste. Die größten Posten sind LVermGeo Schleswig-Holstein (541), LGL Baden-Württemberg (27), DLR (20), LVermGeo Sachsen-Anhalt (16) und Geobasis NRW (15). Weggefallen sind vor allem das BSH (856, Meer, nicht in `adr/0023`) und Städte.
  - opendata.swiss: 384 Rasterfunde, davon **14** von Stellen der Liste (BAFU 1, AGI Liechtenstein 13). swisstopo und MeteoSchweiz liefern ihre Raster über die FSDI-STAC-API, nicht als Raster in CKAN.
  - data.gv.at: nicht messbar aus der Sitzung.
  - Ohne Rasterfilter hätten die Stellen der Liste bei GovData 4 392 Datensätze [M]; der Formatfilter bleibt also nötig.
- **Stichprobe:** Viele der 645 sind Teile einer Reihe (z. B. „Digitales Geländemodell NW … Schummerung-NW“ und „… -NO“) [M]. Sie zu einem Kandidaten zu bündeln, ist Aufgabe von Dedupe nur bei gleichem Inhalt; Reihen bleiben getrennte Kandidaten, bis Otto eine Regel dafür will [A].
- **Folge für F4 [A]:** rund 660 Kandidaten aus CKAN ergeben bei 20 je PR etwa 33 Review-PRs beim ersten Lauf, danach nur Änderungen. Mit den Lizenzregeln aus §6.7 sind die meisten davon vorbewertet.

### 5.3 Zustand und Rohspeicherung

Neue Tabellen in `public`, wie 002–015 (`catalog/migrations/README.md`):

| Tabelle | Inhalt |
|---|---|
| `earthx_harvest_run` | je Lauf und Quelle: Beginn, Ende, Status, Anfragen gesamt, davon `304`, Bytes, Funde neu/geändert/unverändert/weg, Fehler |
| `earthx_raw_record` | je Fund (Quelle + Schlüssel): letzte Rohantwort (gzip, höchstens 1 MB), SHA-256, `ETag`, `Last-Modified`, geholt am |
| `earthx_record_state` | Zustand je Fund, Hash der Normalform, Ergebnis von Verify, Kandidat-ID, „zuletzt erfolgreich geprüft“ |
| `earthx_state_transition` | Protokoll der Übergänge (von, nach, wann, Lauf) |

- **Rohdaten im Sinne von Prinzip 1 sind das nicht:** Es sind kleine Metadaten-Antworten (`architekturplan.md` 4.3). Pixel holt der Harvester nie; Verify liest höchstens 16 KB je Asset und speichert davon nichts außer dem erkannten Format.
- **Kein Objektspeicher** für Rohantworten: Sie sind klein, und `harvester` bekommt so keinen Schlüssel (`test_compose_objectstore_wiring.py:41`) [A].
- **Nur der letzte Stand** der Rohantwort bleibt; die Geschichte steckt im Übergangsprotokoll und in Git.

### 5.4 Zustandsautomat

```mermaid
stateDiagram-v2
  [*] --> discovered
  discovered --> extracted
  extracted --> verified
  extracted --> broken: Verify scheitert
  verified --> in_review: Kandidat exportiert
  in_review --> published: Merge, Eintrag im Katalog
  in_review --> rejected: Otto lehnt ab
  published --> stale: Quelle nicht erreichbar
  stale --> published: wieder erreichbar
  stale --> broken: mehrere Läufe nicht erreichbar
  published --> in_review: Lizenz oder Struktur geändert
  rejected --> in_review: Lizenz geändert
```

- `published` erkennt der Harvester ohne GitHub: Die ID steht in der geladenen Registry bzw. in der Liste der gelisteten Einträge.
- `rejected` steht in Git, in `backend/catalog/rejected.yaml` mit Schlüssel, Hash der Lizenzangabe und Grund. Sonst schlüge der Harvester denselben Fund jede Nacht neu vor [A].
- Ein geänderter Fund in `published` öffnet nur dann einen neuen Vorschlag, wenn sich Lizenzangabe, Assets oder Hosts ändern (Review-Pflicht nach 4.3); Titel und Beschreibung allein nicht (F5).
- **Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Neue Zustände `needs_rule` (Warteliste ohne Lizenzregel), `blocked` (gesperrt) und `tombstone` (Grabstein: Inhalt gelöscht, ID, Schlüssel, Grund und Datum bleiben, `api` antwortet `410`). Übergang `published → in_review` bei einem Wechsel von Lizenzangabe, Herausgeber, `access.account`, `access.delivery` oder Host des Links (`adr/0033` §11, F7 = 1). `rejected.yaml` wird `backend/catalog/blocked.yaml` (`adr/0033` §9, F6 = 1).

## 6. Einzelfragen

### 6.1 Was ist ein Vorschlag?

Ein `DatasetConfig` hat über 25 Pflichtfelder ohne Vorgabe, darunter Capabilities, `viewer`, `default_render`, `band_units`, `search_filters`, `index_presets` (`registry.py:1025`) [P]. Aus einer geernteten Collection folgt davon fast nichts; Plan §2 Punkt 7 verlangt, dass das Onboarding die Eigenheiten ausdrücklich festlegt.

| | Option | Bewertung |
|---|---|---|
| V1 | **Kandidat:** eigene, kleine Datei mit dem Geernteten (Titel, Beschreibung, Anbieter, Lizenzangabe roh und SPDX-Vorschlag, Ausdehnung, Links, DOI, Distributionen, Verify-Ergebnis, Vorschlag `access.account`, `data_region`) und leeren Entscheidungsfeldern | trennt Fund und Entscheidung; lädt nie in eine Registry (K3) |
| V2 | Vollständiger Registry-Eintrag mit Platzhaltern | widerspricht B10; ein Eintrag ohne `legal_status` lädt nicht (`adr/0024` R1, `adr/0027` §6.1) |
| V3 | Nur ein Bericht (Markdown) je Lauf | lesbar, aber nicht maschinell weiterverwendbar |

**Empfehlung V1, entschieden (F3 = 1).** Aus einem freigegebenen Kandidaten wird entweder ein **gelisteter Eintrag** (§6.1a) oder, als eigene Onboarding-Aufgabe, ein voller Eintrag.

### 6.1a Neue Stufe „gelistet“ (B11 Stufe 1)

Tausende Collections ernten (`architekturplan.md` 5.2) geht nur, wenn ein Katalogeintrag ohne Anzeige und Processing nicht die ganze Handarbeit eines vollen Eintrags braucht. `adr/0027` F2 verlangt solche Einträge in M5 ohnehin für Konto-Quellen (W0).

- **Form:** gemeinsamer Kopf mit dem vollen Eintrag (ID, Titel, Beschreibung, Schlagworte, DOI/Zitat, Ausdehnung, `license` mit `tier = catalog`, `legal_status`, `access` mit `account`, `source` mit Link, `data_region`, `maturity`). Kein `format`, keine Capabilities, kein `viewer`.
- **Wirkung:** erscheint in `/stac/collections` und in der Suche; kein Kachel-, Such- oder Processing-Weg. `tiler`, `processing` und `runner` kennen nur volle Einträge [A].
- **Prüfung beim Laden:** `tier` ist `catalog`; Link auf die Quelle vorhanden; sonst wie bei vollen Einträgen.
- Das ist ein **zweiter Eintragstyp**. `adr/0024` K4 wollte keinen für Prototyp-Quellen; hier geht es um eine andere Stufe nach B11, nicht um einen Sonderweg. Derselbe Lader, dieselben Kopfprüfungen [A]. Entschieden mit F2 = 1.
- **Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Gelistete Einträge liegen in Postgres. Neue Felder: `earthx:data_kind`, `access.delivery`, `access.account` mit `paid`, `earthx:regions`, räumliche und zeitliche Ausdehnung, Herkunft `earthx:listing` (`adr/0033` §5, F10 = 1). Handeinträge unter `listed/` liest nur `catalog-load` und schreibt sie in dieselbe Tabelle (F11 = 1). Gelistete Einträge sind nie Prototyp (`adr/0033` F8 = 1).

### 6.2 Fetch: Rücksicht und `gateway`

- **`User-Agent`:** `Policy` bekommt einen Pflichtwert `user_agent`; `gateway` setzt ihn auf jede Anfrage, ein Aufrufer überschreibt ihn nicht. Vorgabe wie beim Geocoder: Projektname und Repo-Adresse, keine Mail-Adresse einer Person (`api/dependencies.py:45`). Begründung: §3, opendata.swiss.
- **Abstand je Host:** neben den 6 Verbindungen ein Mindestabstand je Host aus der Seed-Datei (Vorschlag 1 s; GeoSphere hat 240 Anfragen je Stunde laut `adr/0023` §8.1 [P]).
- **`robots.txt`:** einmal je Lauf und Host lesen, über `gateway`, und `Disallow` für den eigenen `User-Agent` beachten (`architekturplan.md` 4.3). `5xx` oder nicht erreichbar heißt: der Host ruht in diesem Lauf (RFC 9309, §3a). Gilt für Kataloge; Assets bei Verify fragt der Harvester nur mit `HEAD`/`Range` an.
  - **Nachtrag 2026-11-18 (Otto, M5-19 PR 2, [#379](https://github.com/oscipal/earthX/pull/379)):** Eine Ausnahme gibt es nur je Quelle in ihrer Seed-Datei: Feld `robots_exception` mit dem Pfad der Metadaten-API (genau der Pfad des `endpoint` mit `/` am Ende) und der Adresse der Doku des Anbieters, die diese API zur Nutzung beschreibt. Ohne das Feld bleibt `robots.txt` streng. Auch mit Ausnahme wird `robots.txt` gelesen; die Ausnahme hebt nur das `Disallow` für diesen Pfad auf dem Host der Quelle auf, kein anderer Pfad und kein anderer Host. `Crawl-delay` gilt immer: Abstand ist der größere Wert aus `hosts.yaml` und `Crawl-delay`. Der Lauf-Bericht nennt die Ausnahme und ob sie gebraucht wurde. Anlass: CKAN sperrt in seiner Standard-`robots.txt` `/api/` (opendata.swiss); GovData sperrt auf `www.govdata.de` alles außer großen Suchmaschinen und wird deshalb über den API-Host `ckan.govdata.de` gefragt, eine Ausnahme nur, wenn auch dieser sperrt.
- **Nachtrag 2026-11-18, zweiter Lauf (Otto, M5-19 PR 2, [#379](https://github.com/oscipal/earthX/pull/379)):** Bittet eine Quelle mit `429` um Pause, wartet der Harvest nach `Retry-After`, sonst Minuten und verdoppelnd (2 min bis 30 min je Pause, höchstens 60 min je Lauf), nicht mehrfach im Takt von `Crawl-delay`; `gateway` gibt dem Harvest den `429` dafür sofort zurück. Ein voller Lauf eines CKAN-Katalogs ist ein Durchgang über einen oder mehrere Läufe: Ein abgebrochener Lauf hält seinen Stand, der nächste setzt fort; `gone` erst nach einem ganz durchlaufenen Durchgang.
- **Bedingte Anfragen:** `If-None-Match` mit gespeichertem starkem oder schwachem `ETag`, sonst `If-Modified-Since`. Ein `304` ist im Harvester ein Ergebnis, kein Fehler; heute wirft `gateway` erst ab `400` (`client.py:204`), `304` kommt also schon durch [P].
- **Unterbrecher je Host:** nach 3 Fehlern in Folge ruht die Quelle für den Rest des Laufs; ihre Funde gehen nach `stale`, nicht nach `broken` (§5.4).
- **Seiten ohne `ETag`** (FSDI-Liste, CKAN, GeoSphere): ganz holen, Hash bilden, bei gleichem Hash keine Folgearbeit. Kosten eines Laufs ohne Änderung [M, Größen aus §3]: FSDI 6 Seiten, rund 1,4 MB; GeoSphere 14 KB; GovData mit Rasterfilter rund 2 000 Datensätze, je nach Seitengröße 2–20 Anfragen [A].
- **CKAN inkrementell:** `metadata_modified` als Vorfilter mit einer Stunde Überlappung wie ckanext-harvest (§3a); nach §3 spart es bei GovData und opendata.swiss rund die Hälfte. Entscheidend bleibt der Hash [A].
- **Gelöschte Funde:** Ein Abruf ab einem Datum sieht sie nicht (§3a). Wöchentlich ein voller Abgleich der IDs je Quelle; was fehlt, geht nach `stale`, beim zweiten Fehlen nach `broken` bzw. bei Kandidaten nach `rejected` mit Grund „bei der Quelle entfernt“.
- **Nachtrag 2026-11-16 (M5-37, `plans/m5/m5-37-zeiger-je-host.md`, J1–J4):** Abstand, Verbindungen und Unterbrecher je Host gelten für alle Läufe und Instanzen zusammen, über Postgres (`earthx_source_host`, `earthx_source_lease`). Der Harvester bekommt sein `Gateway` über `discovery.source_gateway.open_source_gateway`. Der Unterbrecher zählt jeden Versuch über alle Aufrufer: nach 3 Fehlern in Folge (`429`, `5xx`, keine Antwort) ruht der Host 5 min, jede weitere Pause direkt danach doppelt so lang bis 60 min; ein Erfolg setzt zurück. Ist der nächste Platz eines Hosts mehr als 60 s entfernt, ruht er für den Rest des Laufs (`HostResting`); die Funde gehen wie oben nach `stale`. Ein `Retry-After` schiebt den Zeiger des Hosts für alle vor (höchstens 10 min).
- **Nachtrag 2026-12-08 (Takt je Adresse, `plans/querschnitt/takt-je-adresse.md`, F1–F12 und F14–F18 = 1, PR 1 QS-1a):** Neben dem Abstand je Host gibt es eine zweite Stufe je **Adresse**, zu der eine Anfrage verbindet. Gilt nur, wo die `Policy` gruppiert (`group_by_address`), und nie für Hosts in `address_separate` und deren Subdomains; die Aufrufer setzen das in PR 2 (QS-1b) für die Wege gelisteter Einträge, Hosts mit eigener Zeile in `hosts.yaml` bleiben ausgenommen. Jede Anfrage nimmt Platz und Takt ihres Hosts wie bisher und dazu Platz und Takt der Adresse mit Verbindungszahl und Abstand **ihres Hosts**; `Crawl-delay` bleibt beim Host. Die Takte werden so genommen, dass gesendet wird, wenn beide zugleich frei sind (Plan §11, F17), also gelten `Crawl-delay` und Unterbrecher des Hosts unverändert. Mit Koordinator schiebt `Retry-After` beide, und der Unterbrecher der Adresse zählt nur keine Verbindung, Zeitüberschreitung, `429` und `502`–`504` (kein `500`, kein TLS-Fehler). Ein Takt der Adresse mehr als 60 s entfernt beendet die Anfrage als `AddressBusy` (Grund `address_busy`), ohne dass der Host ruht. Geteilt über Postgres mit dem Schlüssel `addr:<adresse>` in den Tabellen von Migration 022, sonst im Prozess. Keine Grenze eines Anbieters wird dadurch lockerer.

### 6.3 Verify

- **Was:** je Datensatz höchstens 3 Assets; `HEAD`, dann `GET` mit `Range: bytes=0-16383`. Ergebnis: `200`/`206` → `access.account = none`; `401`/`403` → Vorschlag `free_account` statt Verwerfen (`adr/0027` §6.1); `Accept-Ranges`, Format aus den ersten Bytes (TIFF mit `LAYOUT=COG`, NetCDF/HDF5-Signatur, `zarr.json`), CORS mit `Origin`-Kopf.
- **Allowlist:** Die Hosts der Assets kennt der Harvester vorher nicht. Vorschlag: Eine Policy je Datensatz aus Katalog-Host und den Asset-Hosts **dieses** Datensatzes, nur für `HEAD` und `Range`, höchstens 50 neue Hosts je Lauf. `gateway` prüft weiter Schema, private Adressen und jede Weiterleitung; eine Weiterleitung auf einen Host außerhalb ist Ergebnis „nicht geprüft“, nicht Anlass, die Liste zu erweitern [A].
- **Ohne GDAL:** nur Köpfe und Bytes, wie `architekturplan.md` 4.5 für Health-Checks vorschlägt; ein präpariertes Raster erreicht keinen Treiber (§11 dort).
- **Nie Prototyp:** Ein Fund mit unklarer Lizenz wird Kandidat mit dem Hinweis „Lizenz unklar“; `legal_status` bleibt leer (`adr/0024` R1).

### 6.4 Dedupe und Distributionen

- **Schlüssel:** DOI, dann kanonische Adresse (Schema, Host klein, ohne Abfrage und Fragment), dann Titel und Herausgeber unscharf. Treffer über die dritte Stufe werden nur vorgeschlagen, nie zusammengelegt. *(aufgehoben 2026-11-19 (M5-20 F4 = 1); Titelgleichheit nur noch als Vorschlag für `also_listed_as`)*
- **Ergebnis:** ein Kandidat mit mehreren Distributionen in `earthx:distributions` (`architekturplan.md` 5.1); Vorzug nach Format (Zarr > COG > Legacy) und Region (`adr/0022`).
- **Erwartete Fälle [A]:** Daten der FSDI erscheinen auch in opendata.swiss; Länderdaten auch in GovData; Copernicus-Daten in mehreren STAC-APIs.
- **Nachtrag 2026-11-23 (M5-20, Otto 19.–23.11.2026):** Dedupe legt nur über genaue Schlüssel zusammen: DOI und Kennung nur, wenn höchstens ein Fund je Quelle sie trägt; ein Duplikat teilt seinen Schlüssel selbst mit dem Haupteintrag (keine Ketten); nie über Dienste und nie über die Seite beim Anbieter; der Hauptfall opendata.swiss ↔ FSDI über die Collection-ID als ganzes Token. Der unscharfe dritte Schlüssel (Titel und Herausgeber) entfällt. Haupteintrag nach Rang, die übrigen als Distributionen am Haupteintrag; der Bericht nennt den Schlüssel je Paar.
- **Stände sind keine Distributionen** (§9): gleiche Kachel, anderer Inhalt.

### 6.5 Weg in den Git-Review

| | Option | Secret | Bewertung |
|---|---|---|---|
| P1 | **Export-Befehl:** `discovery propose` schreibt die Kandidaten nach `backend/catalog/candidates/<quelle>/` in einen lokalen Checkout und committet auf einen neuen Branch. Push und Draft-PR mit Ottos eigenem Zugang oder aus einer Cloud-Sitzung | keines der Plattform | Mensch im Schritt; in M5 genügt das bei wenigen Läufen je Woche |
| P2 | Der Prozess `harvester` öffnet den PR selbst über die GitHub-API | Token mit Schreibrecht auf das Repo im Betrieb | voll automatisch; ein Secret, das nur Otto anlegen darf (Projektplan 1.1) |
| P3 | Geplanter Workflow in GitHub Actions mit dem eingebauten Token | keines neu | Zustand nicht in Postgres; Lauf auf GitHub-Rechnern; Änderung an `.github/`. Ereignisse des eingebauten Tokens starten in der Regel keine weiteren Workflows, die CI liefe am PR also nicht von selbst; Ausnahmen sind `workflow_dispatch` und `repository_dispatch` [P\*]. Die Einstellung „Allow GitHub Actions to create and approve pull requests“ ist bei einem Repo eines persönlichen Kontos ab Werk aus [P\*] |

**Empfehlung P1, entschieden (F1 = 1)** für M5; P2 oder P3 als Frage mit M6. Ein Lauf ohne neue oder geänderte Kandidaten erzeugt keinen Branch (K5).

**Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** P1 gilt für Kandidaten des vollen Wegs und für die Freigabedateien der Läufe (`backend/catalog/approvals/`, `adr/0033` §8.3, §8.4). Gelistete Einträge kommen nicht als Kandidatendatei nach Git.

**Nachtrag 2026-11-24 (M5-67, Entscheidung Otto, `adr/0033` §8.5):** Für die Läufe gelisteter Einträge gilt P1 mit einer Abweichung: `scripts/harvest-cycle.ps1` läuft auf Ottos Rechner und auf seinen Doppelklick, pusht den Branch, öffnet mit Ottos `gh`-Zugang genau einen PR je Lauf und merged ihn nach grünen Pflicht-Checks mit Merge-Commit. „Das Skript pusht nie“ gilt für dieses Skript nicht; für `discovery propose` und `harvest-report.ps1` bleibt es. Kein neues Secret der Plattform, kein self-hosted runner.

**Nachtrag 2026-11-25 (M5-20 PR 2, Otto: F15 = 1, F17 = 1):** `discovery propose` läuft als Schritt von `scripts/harvest-cycle.ps1`; die Kandidaten kommen mit eigenem Commit in den PR des Laufs, den das Skript nach grünen Pflicht-Checks merged. „Das Skript pusht nie“ gilt damit auch für `propose` nur noch bei einem Aufruf von Hand (`docker compose run --rm harvest-propose`), der nichts committet. Verify (§6.3) läuft nur für Kandidaten: höchstens 3 Dateien je Kandidat, für höchstens 60 Funde je Quelle und Lauf, Dateien ohne `robots.txt` (M5-20 A6, A32–A34).

**Nachtrag 2026-11-27 (M5-67 Fix 1 bis 4; `plans/m5/m5-67-harvest-automatisch.md` §22, §22a, §22b, §23):** Für `scripts/harvest-cycle.ps1` gilt zusätzlich: (1) Eine planmäßige Pause von `harvest` (Seiten- oder Anfragegrenze, Ruhe auf Bitten der Quelle) ist Erfolg mit Exit-Code 75; das Skript wertet nur Exit-Codes aus (Auslegung A24, gilt, wenn Otto nicht widerspricht). (2) Der Branch heißt immer `harvest/<Tag>-<HHmm>` (Otto, 25.11.2026); der Lauf schließt Draft-PRs gescheiterter Läufe selbst (mit Kommentar) und löscht ihre Branches. (3) Was der Lauf aus dem Checkout liest (`flags.yaml`, `approval_rules.yaml`, `linkcheck.yaml` und weitere Regeldateien), kommt je Dienst über einen schreibgeschützten Mount nach `/app/catalog/`, nicht aus dem Image; fehlt eine Regeldatei, meldet der Schritt `file not found`. (4) Die Linkprüfung nutzt je Linkform die dokumentierte Schnittstelle des Portals (`adr/0033` §8.5); `404` und `410` lösen keinen Schutz aus. (5) Eine Freigabedatei heißt `<Tag>-<Quelle>[-<n>].yaml` mit n ≥ 2 ab der zweiten Datei einer Quelle an einem Tag (Vorschlag, gilt, bis Otto widerspricht); der Lader prüft den Namen am Inhalt. (6) Der nächste Lauf schließt einen eigenen PR eines früheren Laufs mit rotem Pflicht-Check selbst, mit Kommentar, und löscht den Branch (Otto, 27.11.2026).

**Nachtrag M6-02 (30.11.2026, `adr/0042` §8.1; Otto, M6-Plan F12 = 1):** Für den Harvest auf dem Server ist **P2 mit einer eigenen GitHub-App** entschieden: nur für dieses Repo, Rechte `contents` und `pull_requests`, Branches `harvest/*`, privater Schlüssel als Secret auf dem Server, kurzlebige Token. Dazu ein Pflicht-Check, dass PRs der App nur Datenpfade ändern (`backend/catalog/approvals/`, `candidates/`, `source_candidates/`, `licenses/`, `docs/harvest/`), weil jeder Merge in `main` deployt wird; Merge nur nach den vier Pflicht-Checks aus M5-67 und diesem Check. Der private Schlüssel der App ist ein neues Secret auf dem Server; für den Server-Weg ersetzt das „Kein neues Secret der Plattform“ aus dem Nachtrag vom 24.11. (F12 = 1). Der Check lässt in `licenses/` keine Lizenz-Einstufung durch; Einstufungen kommen weiter nur über Ottos eigenen PR (`adr/0042` G5 = 1). Abweichend vom Wortlaut von P2 oben öffnet den PR nicht der Prozess `harvester`, sondern der Harvest-Lauf auf dem Server (`deploy/harvest-cycle.sh`, Linux-Gegenstück von `scripts/harvest-cycle.ps1`, M6-Plan §5 M6-10) [A]; kein self-hosted Runner (Nachtrag 24.11.). Täglich nachts (F13 = 1); Ottos Doppelklick läuft danach nur noch als Probelauf ohne Push und PR. Den Workflow für den Pflicht-Check erlaubt Otto mit dem Auftrag von M6-10. Ob PRs der App die Pflicht-Checks auslösen, prüft M6-10 (M6-Plan §11, O13).

### 6.6 Health-Checks und „zuletzt erfolgreich geprüft“

Plan §3 legt die Health-Checks nach diesem ADR in Fassung 3. Hier nur, was die Pipeline dafür festlegt:

- Ein eigener, häufigerer Schritt je veröffentlichtem Datensatz (`architekturplan.md` 4.5): Katalog erreichbar, ein Asset per `Range`, Vergleich von `ETag`. Gleiche Tabellen und dasselbe `gateway` wie der Harvester.
- **Das Prüfdatum steht nicht in YAML.** Ein Feld, das sich täglich ändert, erzeugte täglich einen PR. Es liegt in `earthx_record_state` bzw. einer Tabelle `earthx_health_check`; `api` fügt es beim Ausliefern der Collection als eigenes Feld unter `earthx:health` an (`registry.py:726–737` sieht genau das vor) [A].
- Ein Lizenz- oder Strukturwechsel öffnet einen Vorschlag (§5.4), nie eine stille Änderung.
- **Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Gelistete Einträge prüft der Health-Check nur rotierend: den Link einer Teilmenge je Tag, jeden Eintrag einmal im Monat (`adr/0033` §13, M5-24).
- **Nachtrag 2026-11-28 (M5-24):** umgesetzt. Der Health-Check macht die drei Anfragen des Live-Smoke (Katalog, ein Item, ein `Range`; `earthx.discovery.health`) und schreibt je Eintrag den letzten Check in `earthx_health_check` (Migration 040); `api` liefert ihn unter `earthx:health` aus. Den Vergleich von `ETag` macht `materialize` bei jedem Lauf nach seinem Takt. Der Prozess `harvester` stößt Health-Check und `materialize` an, wenn `EARTHX_HARVESTER_SCHEDULE=on` (Server, M6); lokal macht der Doppelklick einen Durchgang. Plan `docs/plans/m5/m5-24-takt-und-health.md`.
- **`source_changed` aus `adr/0029`** stößt keinen eigenen Lauf an. `jobs` meldet nichts an `discovery`; der nächste geplante Lauf erneuert die Verweise (Ergänzung 4a, §12).

### 6.7 Lizenzregeln „Herausgeber + Lizenz-URI → Stufe“ (Ergänzung 3, Otto 06.11.2026)

Die meisten Funde aus CKAN kommen von wenigen Stellen mit wenigen Lizenzen (§5.2, `adr/0023` §7.2). Otto gibt dafür Regeln frei; Kandidaten mit passender Regel kommen **vorbewertet** in den PR. **B11 bleibt:** Keine Stufe gilt ohne Ottos Freigabe; die Regel bereitet die Freigabe vor, sie ersetzt sie nicht.

- **Ablage:** `backend/catalog/license_rules.yaml`, im Review wie Einträge (F8). Eine Regel ist ein Eintrag mit:
  - `rule_id`;
  - `source_id` (eine Quelle der Seed-Liste) und `publisher` (der Wert aus dem Herausgeber-Feld der Seed-Datei, genau);
  - `license_uri`, die Lizenz so, wie die Quelle sie nennt: CKAN `license_id` bzw. `license_url`, DCAT `dct:license`, STAC-Link `rel=license`;
  - das Ergebnis: `spdx_id`, die fünf Flags aus `LicenseInfo`, `tier`, Texte für die Attribution (`attribution_modified`, `attribution_unmodified`) und `terms`;
  - `approved_on`. Ein Datum, kein Name; freigegeben ist eine Regel durch den Merge.
- **Treffer nur genau:** Herausgeber und Lizenz-URI müssen beide wörtlich passen (nur Leerzeichen am Rand und ein abschließendes `/` werden ignoriert). Kein unscharfer Vergleich, keine Regel nur nach Lizenz [A].
- **Prüfung beim Laden der Regeln:**
  - Je Paar aus Herausgeber und Lizenz-URI höchstens eine Regel.
  - Die Stufe passt zu den Flags nach B11: ohne `derivatives` oder `distribution` höchstens `catalog`. Mit `commercial_use = false` gilt Processing nur im Gratis-Tier; das vermerkt die Regel.
  - Eine Regel nennt nie `legal_status: unclear` und nie eine `proto-`-ID (`adr/0024` R1, R2).
- **Wirkung im Kandidaten:**
  - Mit Treffer: Der Lizenzblock und `legal_status: cleared` sind ausgefüllt, mit `license_rule: <rule_id>`. Der PR listet je Kandidat „vorbewertet nach Regel …“. Ottos Bestätigung ist der Merge; vorher lädt nichts davon.
  - Ohne Treffer: Lizenzblock und `legal_status` bleiben leer; ein solcher Eintrag lädt nicht (B10), bis Otto ihn ausfüllt.
- **Grenzen:**
  - `access.account` kommt aus Verify, nicht aus der Regel. Bei `free_account` oder `requester_pays` begrenzt die Prüfung des Laders die Stufe weiter auf `catalog` (§7.3).
  - Ändert die Quelle Herausgeber oder Lizenz-URI eines veröffentlichten Eintrags, passt die Regel nicht mehr. Der Eintrag geht zurück in den Review (F5 = 1), nie still auf eine andere Stufe.
  - Eine geänderte oder gelöschte Regel ändert keinen veröffentlichten Eintrag. Sie legt beim nächsten Lauf die betroffenen Einträge erneut vor.
- **`license-checker`** schlägt neue Regeln vor (Herausgeber, URI, SPDX, Flags, Belegstelle). Die Regel selbst schreibt und freigibt Otto.

**Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Statt `license_rules.yaml` gilt die Form L2: der Lizenzkatalog `backend/catalog/licenses/terms.yaml` (jede Lizenz einmal eingestuft, mit den wörtlichen Schreibweisen in `matches`) und je Quelle `backend/catalog/licenses/grants/<source_id>.yaml` (Herausgeber → erlaubte Lizenzen, wörtlich). Die Regel bleibt „Herausgeber + Lizenz-URI → Stufe“ (`adr/0033` §6, F2 = 1). „Ottos Bestätigung ist der Merge“ heißt für gelistete Einträge der Merge der Freigabedatei des Laufs (`adr/0033` §8).

## 7. YAML-Lader (B13 Stufe 2)

### 7.1 Ablage

| Verzeichnis | Inhalt | im Image | geladen |
|---|---|---|---|
| `backend/catalog/datasets/` | volle Einträge, eine Datei je Datensatz | ja | immer |
| `backend/catalog/listed/` | gelistete Einträge (§6.1a) | ja | immer |
| `backend/catalog/retired.yaml` | `RETIRED` (`adr/0017`) | ja | immer |
| `backend/catalog/sources/` | Seed (§5.2) | ja | nur `discovery` |
| `backend/catalog/candidates/` | Vorschläge (§6.1) | **nein** | nie |
| `backend/catalog/rejected.yaml` | Abgelehntes (§5.4) | ja | nur `discovery` |
| `backend/catalog/prototype/` | Prototyp-Einträge (`adr/0024` R4) | **nie** | nur nach R5 |

**Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Diese Tabelle gilt nicht mehr; an ihre Stelle tritt die folgende (`adr/0033` §14). Die Sätze darunter gelten weiter.

| Verzeichnis | Inhalt | im Image | geladen |
|---|---|---|---|
| `backend/catalog/datasets/` | volle Einträge | ja | immer |
| `backend/catalog/listed/` | **nur Handeinträge** gelistet (wenige) | ja | **nur `catalog-load`**, nach Postgres |
| (Postgres) | **gelistete Einträge aus dem Harvest** | — | `api` liest je Anfrage, kein Prozess hält sie ganz |
| `backend/catalog/retired.yaml` | `RETIRED` (`adr/0017`) | ja | immer |
| `backend/catalog/sources/` | Seed und Freigabe der Quelle | ja | nur `discovery` |
| `backend/catalog/licenses/` | Lizenzkatalog und `grants/` (`adr/0033` §6.2) | ja | nur `discovery` und `catalog-load` |
| `backend/catalog/approvals/` | Freigabedateien der Läufe (`adr/0033` §8.3) | ja | nur `discovery` und `catalog-load` |
| `backend/catalog/blocked.yaml` | Sperrliste (`adr/0033` §9), ersetzt `rejected.yaml` | ja | nur `discovery` und `catalog-load` |
| `backend/catalog/candidates/` | Kandidaten **des vollen Wegs** | nein | nie |
| `backend/catalog/prototype/` | Prototyp-Einträge (`adr/0024` R4) | nie | nur nach R5 |

- `backend/catalog/` statt `catalog/` an der Wurzel, weil der Build-Kontext `./backend` ist (`Dockerfile:52`) [P]. Das Image kopiert die freigegebenen Verzeichnisse einzeln, nie `candidates/` und nie `prototype/`; ein Test prüft den Text des `Dockerfile` (`adr/0024` Test 4).
- Der Ort im Image kommt aus einer Konstante des Pakets, nicht aus einer Umgebungsvariable; nur das Prototyp-Verzeichnis kommt aus `EARTHX_PROTOTYPE_SOURCES`.

### 7.2 Lader

- **Eine Stelle:** `catalog.datasets.registry()` baut die `DatasetRegistry` einmal je Prozess und gibt sie zurück; die sechs Importe von `REGISTRY` rufen die Funktion. Tests reichen eine eigene Registry hinein, wie heute.
- **Dieselben Objekte:** YAML → `DatasetConfig` mit allen `__post_init__`-Prüfungen von heute. Felder heißen wie die Dataclass-Felder; ein unbekanntes Feld ist ein Ladefehler, ein fehlendes auch (B10).
- **Streng lesen:** `yaml.safe_load`; Text, wo die Dataclass Text erwartet. Ein YAML-1.1-Wert wie `no` oder ein unquotiertes Datum wird nicht still umgedeutet (Typprüfung, Vorschlag pydantic `TypeAdapter` im Strict-Modus über die vorhandenen Dataclasses, ohne zweites Schema) [A].
- **Umzug bitgleich:** Die beiden Einträge von heute werden YAML; ein Test vergleicht die Collection aus `collection.to_stac_collection` vor und nach dem Umzug. Die Begründungen aus den Kommentaren gehen als YAML-Kommentare mit.

### 7.3 Neue Pflichtfelder

| Feld | Werte | Prüfung beim Laden | Quelle |
|---|---|---|---|
| `legal_status` | `cleared` · `unclear` | ohne Vorgabe; `unclear` ⇔ ID mit `proto-`; bei `unclear` ein Satz `legal_note` | `adr/0024` R3 |
| `access.account` | `none` · `anonymous_token` · `free_account` · `requester_pays` | ohne Vorgabe; `free_account`/`requester_pays` ⇒ `tier = catalog`, solange `account_paths` leer; `requester_pays` ⇒ `account_paths` leer; `none`/`anonymous_token` ⇒ `account_paths` leer und kein `account_provider` | `adr/0027` §6.1 |
| `access.account_provider` | Name oder leer | siehe oben | `adr/0027` §6.1 |
| `access.account_paths` | Teilmenge von `W2a`, `W2b`, `W3`, `W4` | in M5 immer leer | `adr/0027` §6.1 |
| `access.token_free_checked_at` | Datum oder leer | leer genau bei `free_account` und `requester_pays` | `adr/0027` §6.1 |

Beide Felder auch bei gelisteten Einträgen. In der Collection als `earthx:legal_status`, `earthx:legal_note` und in `earthx:access` (`architekturplan.md` 5.1, Zeilen bei Annahme).

### 7.4 Startprüfung (`adr/0024` R5)

- Prototyp-Einträge nur, wenn `EARTHX_PROTOTYPE_SOURCES` auf ein Verzeichnis zeigt **und** `EARTHX_PROFILE=local` **und** `CI` nicht gesetzt ist.
- Pfad gesetzt, aber Profil nicht `local` oder `CI` gesetzt: Startfehler, kein stilles Weglassen.
- `runner` lädt Prototyp-Einträge nie, auch mit gesetztem Schalter.
- `EARTHX_PROFILE` ist neu (`adr/0024` §6a); erlaubt sind `local`, `ci`, `cloud`.
- Der Harvester legt nie eine Datei unter `prototype/` an.

## 8. Optionen und Empfehlung

| Option | Kern | K1 | K2 | K3 | K4 | K6 |
|---|---|---|---|---|---|---|
| **1** (empfohlen) | Befehle in `discovery`, Zustand in Postgres, Kandidaten in Git über P1; Prozess `harvester` stößt die Befehle nur zeitlich an | ✓ | ✓ | ✓ | ✓ kein Secret | ✓ |
| 2 | wie 1, aber der Prozess öffnet PRs selbst (P2) | ✓ | ✓ | ✓ | ~ Secret im Betrieb | ~ |
| 3 | alles in GitHub Actions (P3), Zustand als Datei im Repo oder Cache | ✓ | ~ Zustand in Git | ✓ | ✓ | ~ PR ohne CI |
| 4 | Zustand und Review nur in der Datenbank mit eigener Oberfläche | ✓ | ✗ zweite Wahrheit | ✓ | ✓ | ✗ |

**Empfehlung: Option 1. Entschieden (F1 = 1, Otto 06.11.2026).** Gründe [A]:

- Sie erfüllt `architekturplan.md` 4.4 (Git-Review) ohne neues Secret und ohne Änderung an `.github/`.
- Befehle zuerst: Jede Stufe ist ein Lauf gegen offene Verbindung und offenes `gateway`, wie `materialize` heute; Tests brauchen kein Netz. Der Prozess `harvester` ist danach nur ein Takt mit Postgres-Advisory-Lock, damit nie zwei Läufe dieselbe Quelle holen.
- Was automatisch weiter muss (P2/P3), lässt sich mit M6 entscheiden, wenn ein Betrieb existiert.

**Betrieb in M5 (Ergänzung 1, Otto 06.11.2026):** Der Harvest läuft nur lokal bei Otto.

- `gateway` verbindet sich ohne den HTTPS-Proxy einer Cloud-Sitzung mit der geprüften Adresse und erreicht die Quellen von dort nicht (`adr/0002`, `scripts/m5-01-sources/probe.py`).
- CI erreicht ohnehin keine Quelle.
- Cloud-Sitzungen schreiben Code und testen mit Fixtures. Sie ernten nicht.

**Schnitt der Umsetzung (Eingabe für Fassung 3, je unter dem Richtwert):**

1. **YAML-Lader** mit Umzug der zwei Einträge, `legal_status`, `access.account`, Startprüfung und Dockerfile (Stufe B; Voraussetzung für `adr/0024`).
   - Kommt **direkt nach dem Merge von M5-07 und vor M5-08** (Ergänzung 4c).
   - WorldCover zieht dabei mit um; swissALTI3D entsteht schon als YAML.
2. **Gelistete Einträge** (§6.1a, F2 = 1).
3. **`gateway`:** `user_agent` als Pflicht für alle Aufrufer (F9 = 1), Abstand je Host, `robots.txt`.
4. **Tabellen, Fetch und Extract** für STAC-API und CKAN (mit Herausgeberliste, §5.2), dazu der Lauf-Befehl.
5. **Verify, Enrich, Dedupe, Lizenzregeln** (§6.7), Kandidaten und `discovery propose`.
   - Dazu eine **Anleitung mit Skript für Ottos lokalen Lauf** (Ergänzung 1): Skript für bash und PowerShell unter `scripts/`, wie `scripts/try-job.ps1`, plus ein Abschnitt in der README.
   - Ablauf:
     1. Postgres per Compose starten.
     2. Lauf je Quelle, im Compose-Profil `harvest` wie `materialize` (nie bei einem einfachen `docker compose up`).
     3. Lauf-Bericht lesen (Anfragen, davon `304`, Funde neu, geändert und weg).
     4. `discovery propose` legt die Kandidaten auf einem neuen Branch im lokalen Checkout ab.
     5. `git push` und Draft-PR mit Ottos eigenem Zugang.
   - Das Skript prüft vorher, dass der Checkout sauber ist und auf `main` steht. Es pusht nie selbst.
6. **Extraktoren** für GeoSphere und INSPIRE-ATOM; STAC Index als Register.
7. **Prozess `harvester` als Takt**, lokal bei Otto; Health-Checks folgen in Fassung 3.

## 9. Mehrere Stände je Kachel (offen aus `adr/0023`)

**Frage:** Betrifft die offene Regel für swissALTI3D (an einem Ort Items von 2019 und 2025) und BEV (sechs Stichtage je 55 Kacheln) die Pipeline?

**Befund:** Die Pipeline erntet **Collections**, nicht Items (`architekturplan.md` 5.2). Die Stände leben auf Item-Ebene: föderiert gesucht oder mit `materialize` geladen. Die Regel selbst (z. B. „je Ort der neueste Stand, ältere wählbar“) bleibt eine Registry-Eigenschaft aus M5-08 (Plan F2 = 1) [P].

**Wo sie die Pipeline trotzdem berührt [A]:**

1. **Dedupe:** Ein Stand ist ein anderer Inhalt am selben Ort, kein Spiegel. Distributionen fasst Dedupe nur bei gleichem Inhalt zusammen (gleiche DOI oder gleiche kanonische Adresse); Stände bleiben getrennt. Die Schlüssel in §6.4 tun das schon; ein Test mit zwei Ständen derselben Kachel hält es fest.
2. **ATOM:** Liefert ein INSPIRE-Feed je Stichtag einen eigenen Eintrag, erzeugte ein naiver Extraktor sechs Kandidaten für einen Datensatz. Der ATOM-Extraktor fasst Einträge mit gleichem Datensatz-Bezeichner und verschiedenem Stichtag zu **einem** Kandidaten mit einer Liste von Ständen zusammen. Wie der BEV-Feed das genau ausdrückt, ist an der Quelle zu prüfen. Es ist hier nicht gemessen, und die INSPIRE-Leitfäden regeln Stände nach §3a nicht ausdrücklich. `adr/0023` §4.2 sagt nur: sechs Stichtage, je alle 55 Kacheln.
3. **Item-Ebene:** Wird `materialize` später vom Harvester angestoßen, lädt es weiter alle Stände; welcher angezeigt wird, entscheidet die Regel aus M5-08 beim Lesen, nicht der Harvester.

**Folge:** Keine eigene Frage in diesem ADR. Die Regel bleibt bei M5-08; dieses ADR verlangt nur, dass Dedupe und ATOM-Extraktor Stände nicht zusammenlegen bzw. nicht vervielfachen.

## 10. Risiken und Grenzen

- **Volumen:** Die Rasterfilter allein ergeben bei GovData rund 2 150 und bei opendata.swiss rund 400 Funde. Mit der Herausgeberliste (Ergänzung 2) bleiben 645 bzw. 14 [M] (§5.2). Ein PR mit hunderten Kandidaten ist nicht prüfbar. Deshalb höchstens 20 Kandidaten je PR, nach Quelle getrennt; der Rest wartet im Zustand `verified` (F4 = 1) [A]. **Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Die Grenze von 20 je PR gilt nur noch für Kandidaten des vollen Wegs; gelistete Einträge kommen über Lauf-Freigaben ohne Obergrenze je Stapel (`adr/0033` §8.1).
- **Lizenz als Freitext:** FSDI meldet fast überall `proprietary` [M], CKAN Lizenz-URIs oder Freitext. Was keine Regel aus §6.7 trifft, bleibt ohne Lizenzblock und lädt nicht, bis Otto ihn ausfüllt; `license-checker` hilft im PR, entscheidet nicht.
- **Verify fragt fremde Hosts an:** Auch `HEAD` auf eine Adresse aus einem fremden Katalog ist eine Anfrage an einen Host, den niemand geprüft hat. Grenzen: nur öffentliche Adressen (`gateway`), nur `HEAD`/`Range`, wenige Assets, Zahl der Hosts je Lauf begrenzt (§6.3).
- **`www.data.gv.at`** war aus der Sitzung nicht erreichbar; ob es CKAN v3 ohne Schlüssel anbietet, ist nur S (`adr/0023` §7.4).
- **Stufe C:** Die Größen in §6.2 und §10 sind Messungen eines Tages; die Grenzen (20 je PR, 50 Hosts, 1 s) sind Vorschläge.

## 11. Fragen an Otto — beantwortet am 2026-11-06

**Antworten (Otto, 06.11.2026):** F1–F9 jeweils **Option 1** (Empfehlung), mit diesen Ergänzungen:

1. **Betrieb in M5:** Der Harvest läuft nur lokal bei Otto; `gateway` erreicht die Quellen aus Cloud-Sitzungen nicht (`adr/0002`). Anleitung bzw. Skript für Lauf und `discovery propose` gehören in den Schnitt. Eingetragen in §8.
2. **CKAN (zu F6):** zusätzlich auf eine Liste von Herausgebern begrenzt (DACH-Behörden aus `adr/0023`), die Liste als Teil der Seed-Datei; Volumen nach diesem Filter geschätzt. Eingetragen in §5.2 und §10.
3. **Lizenzregeln:** Otto kann eine Regel „Herausgeber + Lizenz-URI → Stufe“ freigeben (Datei in Git, Review wie Einträge). Kandidaten mit passender Regel kommen vorbewertet in den PR; Otto bestätigt im PR. B11 bleibt: keine Stufe ohne Ottos Freigabe. Eingetragen als §6.7.
4. **Folgen:**
   - (a) `source_changed` aus `adr/0029` stößt keinen eigenen Lauf an; der nächste geplante Lauf erneuert die Verweise.
   - (b) Embeddings rechnet `catalog-load`, nicht der Harvester (`adr/0026` §4.6).
   - (c) Der YAML-Lader (Schnitt Schritt 1) kommt direkt nach M5-07, vor M5-08.

   Eingetragen in §12.

**F1 — Grundsatz der Pipeline?**
1. Option 1: Befehle in `discovery`, Zustand in Postgres, Kandidaten in Git, PR mit deinem Zugang oder aus einer Sitzung (P1) **(Empfehlung)**
2. Option 2: der Harvester öffnet PRs selbst (Token im Betrieb)
3. Option 3: alles in GitHub Actions

**Antwort F1: 1,** Betrieb in M5 nur lokal bei Otto (Ergänzung 1, §8).

**F2 — Neue Stufe „gelistet“ für Katalogeinträge mit Link (§6.1a)?**
1. Ja, kleiner Eintrag mit Kopf, Lizenz, Link und `access.account`, ohne Anzeige und Processing; nötig auch für Konto-Quellen (`adr/0027` W0) **(Empfehlung)**
2. Nein, nur volle Einträge; Kandidaten warten bis zum Onboarding
3. Gelistete Einträge nur in pgstac, nicht in Git

**Antwort F2: 1.**

**F3 — Vorschlag = Kandidatendatei (§6.1)?**
1. Ja, eigene kleine Datei unter `backend/catalog/candidates/`, nie geladen **(Empfehlung)**
2. Voller Registry-Eintrag mit Platzhaltern
3. Nur ein Bericht je Lauf

**Antwort F3: 1.**

**F4 — Größe eines Review-PR?**
1. Höchstens 20 Kandidaten je PR, je Quelle getrennt **(Empfehlung)**
2. Ein PR je Lauf, egal wie groß
3. Ein PR je Kandidat

**Antwort F4: 1.**

**F5 — Wann wird ein veröffentlichter Datensatz neu vorgelegt?**
1. Nur bei geänderter Lizenzangabe, Assets oder Hosts **(Empfehlung)**
2. Bei jeder Änderung der Rohantwort
3. Nie automatisch, nur Hinweis im Lauf-Bericht

**Antwort F5: 1.**

**F6 — Erste Seed-Liste (§5.2)?**
1. FSDI STAC, Earth Search, GeoSphere, BEV ATOM, STAC Index als Register, GovData, opendata.swiss, data.gv.at mit Rasterfilter **(Empfehlung)**
2. Erst nur die STAC-Quellen (FSDI, Earth Search, STAC Index), CKAN danach
3. Andere Liste (bitte nennen)

**Antwort F6: 1,** bei CKAN zusätzlich mit der Liste der Herausgeber (Ergänzung 2, §5.2).

**F7 — Abnahme „erneuter Lauf kostet nur bedingte Requests“ (Projektplan M5, §3)?**
1. Umformulieren: bedingte Anfragen, wo die Quelle `ETag` oder `Last-Modified` liefert; sonst ein Abruf der Liste ohne Folgearbeit, entschieden über den Inhalts-Hash; je Quelle im Lauf-Bericht ausgewiesen **(Empfehlung)**
2. So lassen; Quellen ohne `ETag` gelten als Ausnahme
3. Quellen ohne `ETag` nur wöchentlich ernten

**Antwort F7: 1.** Wortlaut der neuen Abnahme in §12.

**F8 — Ablage der YAML-Einträge (§7.1)?**
1. `backend/catalog/` mit `datasets/`, `listed/`, `sources/`, `candidates/`, `prototype/`; Image ohne `candidates/` und `prototype/` **(Empfehlung)**
2. `catalog/` an der Repo-Wurzel, Build-Kontext erweitern
3. Einträge im Paket `earthx/` lassen, nur das Format wechseln

**Antwort F8: 1.**

**F9 — `User-Agent` des Harvesters (§6.2)?**
1. Projektname und Repo-Adresse, Pflicht in `gateway` für alle Aufrufer, ohne Mail-Adresse **(Empfehlung)**
2. Nur für den Harvester, Rest wie heute
3. Mit einer eigenen Kontaktadresse (du nennst sie, nicht im Repo)

**Antwort F9: 1.**

## 12. Folgen

Eingabe für Fassung 3 des M5-Plans. Dieses ADR ändert weder Plan, Backlog noch die genannten Dokumente; das tun die Umsetzung bzw. Fassung 3.

**Ergänzung 4 (Otto, 06.11.2026):**

- **(a) `source_changed` (`adr/0029` F7, PR [#303](https://github.com/oscipal/earthX/pull/303)):**
  - Eine Fehlerart `source_changed` in `jobs` stößt keinen eigenen Harvest-Lauf an; der nächste geplante Lauf erneuert die Verweise.
  - Damit ist die offene Frage aus `adr/0029` §10 Punkt 5 beantwortet: Option „der geplante Lauf genügt“.
  - Es entsteht kein Weg von `jobs` zu `discovery`; die Importregeln bleiben unverändert.
- **(b) Embeddings (`adr/0026` §4.6, PR [#301](https://github.com/oscipal/earthX/pull/301)):**
  - `catalog-load` rechnet Suchtext und Embedding, nicht der Harvester.
  - Der Harvester liefert Titel und Beschreibung in der Sprache der Quelle. Englische Titel und Beschreibungen ergänzt das Review, wo sie fehlen (`adr/0026` §4.1); die Kandidatendatei hat dafür leere Felder.
  - Die Stufe „Enrich“ in `architekturplan.md` 4.3 nennt das Embedding nicht mehr (Nachtrag).
- **(c) Reihenfolge:**
  - Der YAML-Lader (§8, Schritt 1) kommt direkt nach dem Merge von M5-07 und vor M5-08.
  - M5-08 hängt damit zusätzlich vom Lader ab.
  - Die Umsetzung von `adr/0024` und die gelisteten Einträge für Konto-Quellen (`adr/0027` W0) folgen danach.

**Weitere Folgen der Annahme:**

- **`projektplan.md` §4 M5, Abnahme (F7 = 1):** „Ein erneuter Lauf ohne Quelländerung stellt bedingte Anfragen, wo die Quelle `ETag` oder `Last-Modified` liefert, sonst einen Abruf der Liste ohne Folgearbeit, entschieden über den Inhalts-Hash; der Lauf-Bericht weist das je Quelle aus.“
- **`architekturplan.md`:** Nachträge in 4.3 (Enrich ohne Embedding, Lizenzregeln), 4.4 (Kandidaten, P1, lokaler Betrieb in M5) und 5.1 (`earthx:legal_status`, `earthx:legal_note`, `earthx:access.account`, Prüfdatum unter `earthx:health` aus der Datenbank).
- **`KLAERUNGEN.md` B13:** Nachtrag zu Stufe 2: Ablage unter `backend/catalog/` (F8 = 1).
- **`adr/0024` R4:** Das Prototyp-Verzeichnis heißt `backend/catalog/prototype/`.
- **`docs/cloud-umgebung.md`:** Cloud-Sitzungen ernten nicht (Ergänzung 1).
- **`gateway`:** `user_agent` wird Pflichtfeld von `Policy`, für alle Aufrufer (F9 = 1). Der Geocoder übernimmt seinen Wert daraus.

## 13. Quellen

- Code des Repos, Stand `main` nach #297 (06.11.2026), Pfade im Text [P].
- `architekturplan.md` 4.3–4.5, 5.1, 5.2; `adr/0023` §4.2, §7.4, §8.1, §8.3; `adr/0024` §6, §6a, §10; `adr/0027` §6.1 [P].
- Messung an FSDI, Earth Search, STAC Index, GovData, opendata.swiss, GeoSphere am 06.11.2026, Verfahren unter „Methode“ [M].

Abgerufen am 06.11.2026 durch einen Hilfsagenten; Stand jeweils `main`/`master`:

- CKAN, `package_search` und weitere Aktionen: https://github.com/ckan/ckan/blob/master/ckan/logic/action/get.py; API-Antworten ohne `ETag`: https://github.com/ckan/ckan/blob/master/ckan/views/api.py [P\*]
- ckanext-harvest, Stufen und Modell: https://github.com/ckan/ckanext-harvest/blob/master/README.rst, https://github.com/ckan/ckanext-harvest/blob/master/ckanext/harvest/model/__init__.py, CKAN-Harvester: https://github.com/ckan/ckanext-harvest/blob/master/ckanext/harvest/harvesters/ckanharvester.py [P\*]
- ckanext-dcat, RDF-Harvester und Endpunkte: https://github.com/ckan/ckanext-dcat/blob/master/ckanext/dcat/harvesters/rdf.py, https://github.com/ckan/ckanext-dcat/blob/master/docs/endpoints.md [P\*]
- STAC API Collection Search: https://github.com/stac-api-extensions/collection-search/blob/main/README.md [P\*]
- STAC Atlas: https://github.com/SpatioCore/STAC-Atlas [P\*]; STAC Index `/api/catalogs`: https://github.com/opengeos/stac-index-catalogs [S]
- GitHub, Token und ausgelöste Workflows: https://github.com/github/docs/blob/main/content/actions/concepts/security/github_token.md; Einstellung für PRs aus Actions: https://github.com/github/docs/blob/main/content/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository.md [P\*]
- RFC 9309 nach Sekundärquelle: https://developers.google.com/search/blog/2019/07/rep-id [S]
- INSPIRE-ATOM, Aufbau: https://services.cuzk.gov.cz/doc/inspire-atom-download.pdf [S]
- GeoNetwork: https://docs.geonetwork-opensource.org/4.2/user-guide/harvesting/harvesting-oaipmh/ [S]; pycsw: https://docs.pycsw.org/en/latest/transactions.html [S]
