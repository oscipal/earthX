# EarthX — Architekturplan

> **Rangfolge:** Bei Widerspruch gilt `ENTSCHEIDUNGEN_2026-09-18.md`, danach `KLAERUNGEN.md`, danach dieses Dokument. Angepasst am 18.09.2026: Die sieben Hard Constraints sind aufgehoben, BIOMASS ist nicht Teil der Zielplattform.

Stand: 2026-09-18 · Version 1.1 (Entwurf zur Iteration; ergänzt um lokale Ausführung, Abschnitt 7.7)

Grundlage: überarbeitete Projektübersicht (Prinzipien 2.1 bis 2.16), bestehender Prototyp `biomass-viewer`, Recherche zum Stand der Technik (Quellen in Abschnitt 17). Der bisherige Phasenplan ist nicht berücksichtigt.

Einschränkung vorab: Das Repository wurde für diesen Plan nicht erneut inspiziert. Alle Aussagen zum bestehenden Code stützen sich auf die dokumentierten Entscheidungen. Abschnitt 14 listet, was vor der Umsetzung am echten Code zu prüfen ist.

---

## 0. Kurzfassung

Die Plattform besteht aus fünf Ebenen mit klaren Nahtstellen: **Discovery** (Quellen finden und Metadaten einsammeln), **Katalog** (normalisieren, durchsuchen, nach außen anbieten), **Zugriff** (lesen, kacheln, Downloads vermitteln), **Processing** (on-the-fly und Jobs) und **Erlebnis** (Frontend, API, Chatbot). Die zehn tragenden Entscheidungen:

1. **STAC ist das interne Metadatenmodell.** Jede Quelle, egal welches Protokoll, wird beim Einlesen auf STAC abgebildet. Damit ist "Standards raus" fast gratis.
2. **Zweistufiger Katalog: Collections ernten, Items föderieren.** Datensatz-Beschreibungen (tausende) liegen im eigenen Index. Einzelszenen (Milliarden) werden live bei der Quelle abgefragt und nur dort materialisiert, wo die Quelle keine Such-API hat.
3. **Quelle ≠ Format.** Adapter kümmern sich um Protokolle (STAC, CKAN, OAI-PMH, Bucket), Reader um Formate (COG, Zarr, virtualisierte Altformate). Beide Achsen variieren unabhängig.
4. **Discovery als Trichter: deterministisch zuerst, LLM zuletzt.** Register und Standardprotokolle vor eingebetteten Metadaten vor LLM-Extraktion. Jeder Treffer endet in einer Review-Queue.
5. **Ein einziges Tor nach außen (Fetch-Gateway).** Alle ausgehenden Requests laufen durch ein Modul mit Host-Allowlist, SSRF-Schutz, Limits pro Host und Backoff. Das ist zugleich Sicherheit und Rücksicht auf die Quellen.
6. **Das Rezept ist die zentrale Abstraktion im Processing.** Ein deklaratives JSON ist gleichzeitig Cache-Schlüssel, Provenienz, Permalink, Snippet-Vorlage, Grundlage der Kostenschätzung und das Einzige, was der Chatbot auslösen darf.
7. **Operator-Registry mit JSON-Schema.** Eine neue Processing-Methode ist ein registrierter Operator. Das Processing-Panel wird aus den Schemas generiert.
8. **Sechs Ausführungsstufen** hinter derselben Schnittstelle: Browser, Tiler (synchron), Worker (Job), lokaler Runner auf dem Rechner des Nutzers, Container (Modelle), externe Engine (openEO, GAMMA). Möglich wird das, weil der Worker-Kern eine reine Funktion ist: Rezept rein, Dateien raus.
9. **Eine Datenbank: Postgres** mit PostGIS, pgstac und pgvector für Katalog, Hybrid-Suche, Jobs und Konten. Kein separater Vektor- oder Suchdienst, solange die Mengen das nicht erzwingen.
10. **Modularer Monolith, vier Prozesstypen.** Ein Repo, ein Image, strikte Modulgrenzen; ausgerollt als `api`, `tiler`, `worker`, `harvester`. Lokal per docker compose identisch zur Cloud, jeder Prozesstyp einzeln skalierbar.

---

## 1. Rahmen

### 1.1 Qualitätsziele (priorisiert)

| # | Ziel | Bedeutung für die Architektur |
|---|---|---|
| 1 | Erweiterbarkeit | Neue Quelle, neues Format, neuer Operator, neue Engine jeweils ohne Änderung bestehender Module |
| 2 | Skalierbarkeit und Portabilität | Zustandslos, horizontale Skalierung pro Prozesstyp, nur portable Bausteine |
| 3 | Sicherheit | Jede externe Quelle und jeder externe Inhalt ist nicht vertrauenswürdig |
| 4 | Nachvollziehbarkeit | Jedes Ergebnis ist aus seinem Rezept reproduzierbar, jede Abweichung vom Original ist sichtbar |
| 5 | Kosteneffizienz | Wenig Egress, Compute nahe an den Daten, aggressives Caching, LLM nur wo nötig |
| 6 | Machbarkeit für 1 bis 3 Personen | Wenige bewegliche Teile, vorhandene Open-Source-Bausteine statt Eigenbau |

### 1.2 Feste Randbedingungen

- Keine dauerhafte Rohdatenhaltung; abgeleitete Produkte nur mit Ablaufdatum.
- Vorerst nur token-freie Datenquellen.
- Die fertige Plattform enthält nichts, was einen Token braucht; BIOMASS kommt darin nicht vor. Token-Logik (`auth.py`, MAAP-OIDC) wird nicht übernommen und nicht generalisiert.
  - *Nachtrag M5-44 (08.12.2026, `adr/0034` §12):* Ausnahme wie `ENTSCHEIDUNGEN` §1/§3: Datensätze, die der Nutzer mit seinem eigenen Key freischaltet; Nachweis des Nutzers je Lesevorgang an GDAL, nie prozessweit. Die Plattform hat keinen eigenen Key.
- `decomp.py` wird als Operator mit Quad-Pol-Capability übernommen, nie als allgemeine Funktion.
- Zarr-Quellen bekommen `zarr_reader.py`, getrennt von `cog.py`; `DatasetConfig`-Registry in `datasets.py` mit `format`-Feld; Routen mit `dataset`-Argument.
- Das `DataSourceAdapter`-Interface wird nicht vorab designt. Dieser Plan legt deshalb nur **Nahtstellen und Zuständigkeiten** fest, keine Methodensignaturen.
- Stack bleibt: FastAPI/Python, React/Vite/TypeScript, MapLibre.

---

## 2. Erkenntnisse aus der Recherche

Was der Stand der Technik für die Architektur bedeutet:

| Thema | Befund | Konsequenz |
|---|---|---|
| Katalog-Backend | pgstac + stac-fastapi ist der etablierte Open-Source-Standard, in Produktion bis zu hunderten Millionen Items; Collection-Suche und Freitext-Suche sind als Extensions vorhanden. eoAPI bündelt pgstac, stac-fastapi, titiler-pgstac und tipg. | pgstac + stac-fastapi-pgstac als Katalogkern übernehmen, nicht selbst bauen. eoAPI als Referenz, nicht als Komplettübernahme (Begründung in 5.3). |
| Föderierte Suche | Zwei Muster existieren nebeneinander: zustandslose Weiterleitung an viele STAC-APIs (stac-fastapi-collection-discovery, im Einsatz bei MAAP) und periodisch geernteter Zentralindex (STAC Atlas von stacindex.org). | Hybrid: Collections ernten (Anreicherung nötig), Items föderieren (Frische, Menge). STAC Atlas und STAC Index sind Startpunkte für die Discovery. |
| Multi-Provider-Zugriff | EODAG abstrahiert Suche, Download und Auth über viele EO-Anbieter mit getrennten Plugin-Typen. stac-fastapi-eodag ist laut eigener Angabe nicht produktionsreif. | Die Dreiteilung Suche / Zugriff / Auth als Vorbild für die Adapter-Nahtstellen. EODAG als Bibliothek evaluieren, nicht als Dienst. |
| Zarr | ESA stellt Sentinel auf Zarr um (EOPF). Es gibt TiTiler-EOPF für serverseitiges Rendering und GeoZarr-Rendering im Browser (OpenLayers). Die GeoZarr-Spezifikation ist noch in Bewegung (seit März 2026 nur noch Zarr v3). | Zarr-Priorität ist richtig. Reader gegen Spezifikationsänderungen kapseln. |
| Virtuelles Zarr | VirtualiZarr + Icechunk machen Altformate (NetCDF, HDF5, GRIB, TIFF) als Zarr lesbar, indem nur Byte-Range-Verweise gespeichert werden, ohne Datenkopie. Icechunk speichert ETags und erkennt so Änderungen an der Quelle. | Passt exakt zu "keine Datenhaltung": gespeichert werden nur Verweise. Neue Stufe in der Format-Hierarchie (6.2) und Weg zum Datacube ohne Kopie. |
| Rendering im Browser | zarr-layer rendert Zarr direkt als MapLibre-Layer auf der GPU, ohne Tile-Server; Status: aktives Experiment, vor 1.0. | Als spätere Ausführungsstufe einplanen (null Serverkosten), Frontend-Layer-Abstraktion jetzt schon dafür offen halten. Voraussetzung: CORS an der Quelle. |
| Effizientes Lesen | async-geotiff/obstore (Rust-Kern) lesen COGs asynchron ohne GDAL; berichtet wird 25-fach schnelleres paralleles Metadaten-Parsing gegenüber rasterio. Kein Resampling, keine Reprojektion. | Für Massenoperationen (Zugriffs-Checks, Footprints, Header lesen) interessant. rasterio/rio-tiler bleibt für Pixelarbeit. |
| Processing-Standards | EOEPCA+ (ESA-Referenzarchitektur) kennt zwei Wege: OGC API Processes mit Application Packages (CWL) und openEO-Prozessgraphen. Es gibt openEO-Implementierungen auf FastAPI + Dask + Argo Workflows. | Rezept an openEO-Konzepte anlehnen, Job-API an OGC API Processes. Volle Implementierung erst bei Bedarf; externe Engines über diese Standards andocken. |
| Crawler mit LLM | Konsens der aktuellen Werkzeuge (Crawl4AI u. a.): deterministische Extraktion (CSS/XPath-Schema, einmal erstellt) ist schneller, gratis und halluziniert nicht; LLM nur für unregelmäßige Seiten, dann mit striktem Ausgabeschema. | Trichter in Abschnitt 4. LLM erzeugt bevorzugt einmalig das Extraktionsschema pro Portal statt jede Seite zu lesen. |
| Eingebettete Metadaten | Datenportale betten schema.org/Dataset bzw. Croissant als JSON-LD ein, bieten Signposting-Header und OAI-PMH; Google Dataset Search basiert darauf. | Eigene Discovery-Stufe vor jeder LLM-Nutzung. Umgekehrt: EarthX bettet selbst JSON-LD ein, um gefunden zu werden. |
| Job-Queues | Trend zu dauerhaften, Postgres-gestützten Queues mit Fairness und Rate Limits; Vergleiche stammen überwiegend von Anbietern und sind entsprechend gefärbt. | Nahtstelle `JobRunner` definieren, mit einfacher Postgres-Queue starten, Entscheidung per Spike (8.5). |
| Wo die Daten liegen | Copernicus-Daten liegen bei CloudFerro/Open Telekom Cloud; Zugriff von außerhalb verursacht Egress gegen ein Konto-Kontingent. Landsat und Sentinel-2-COGs liegen in AWS us-west-2. | Compute-Standort ist eine Eigenschaft des Datensatzes (`data_region`). Worker-Pools pro Region vorsehen, mit einer EU-Region starten. |
| Chatbot | STAC-MCP-Server und agentische Suche über EO-Kataloge sind 2026 verbreitet. | Chatbot als Client der öffentlichen API bauen; ein dünner MCP-Server darüber kostet fast nichts. |

**Einordnung gegenüber Bestehendem.** Teile der Vision existieren bereits einzeln: föderierte Collection-Suche (MAAP Discovery, STAC Atlas), Zarr-Visualisierung (EOPF Explorer), Cloud-Processing (CDSE openEO). Was es so nicht gibt, ist die Kombination aus anbieterübergreifendem Katalog inklusive Nicht-STAC-Quellen, kuratierter Lizenzprüfung, reproduzierbaren Rezepten und dialogischer Suche. Die Architektur nutzt die bestehenden Dienste als Zulieferer, statt sie nachzubauen.

---

## 3. Systemüberblick

```mermaid
flowchart TB
  subgraph EXP[Erlebnis]
    FE[Frontend React MapLibre]
    PUB[Oeffentliche API REST + STAC + Jobs]
    BOT[Chatbot und MCP]
  end

  subgraph CORE[Kern]
    CAT[Katalog pgstac + Hybrid-Suche]
    ACC[Zugriff Reader + Tiler]
    PROC[Processing Rezepte + Operatoren]
    JOBS[Job-Queue]
    IDN[Identitaet + Quotas]
  end

  subgraph DISC[Discovery]
    HARV[Harvester Trichter]
    REV[Review-Queue]
    HEALTH[Health-Checks]
  end

  GW[Fetch-Gateway Allowlist SSRF Limits]
  PG[(Postgres PostGIS pgstac pgvector)]
  OBJ[(Objektspeicher mit Ablaufdatum)]
  EXT[Externe Quellen STAC CKAN OAI-PMH Buckets]
  ENG[Externe Engines openEO GAMMA]

  FE --> PUB
  BOT --> PUB
  PUB --> CAT
  PUB --> ACC
  PUB --> PROC
  PUB --> IDN
  PROC --> JOBS
  PROC --> ACC
  PROC --> ENG
  HARV --> REV --> CAT
  HEALTH --> CAT
  CAT --> PG
  JOBS --> PG
  IDN --> PG
  PROC --> OBJ
  ACC --> GW
  HARV --> GW
  HEALTH --> GW
  CAT --> GW
  GW --> EXT
```

### 3.1 Modulgrenzen (ein Python-Paket, strikte Importregeln)

| Modul | Zuständig für | Darf importieren |
|---|---|---|
| `gateway` | Alle ausgehenden Zugriffe auf Datenquellen; der eigene Objektspeicher über `objectstore` | nichts Fachliches |
| `catalog` | STAC-Modell, pgstac, Suche, Lizenz- und Capability-Felder | `gateway` |
| `adapters` | Protokolle der Quellen: Discovery, Suche, Einzelabruf, Materialisierung, Aggregation; liefern Items mit lesbaren hrefs (6.1) | `gateway`, `catalog` (nur Modelle) |
| `readers` | Formate: `cog.py`, `zarr_reader.py`, später virtuelle Stores | `gateway` |
| `access` | Zugriffsauflösung (Asset → Reader und geprüfte Adresse, 6.1), Tiles, Quicklooks, Statistik, Download-Vermittlung | `readers`, `catalog` |
| `processing` | Rezepte, Operator-Registry, Kostenmodell, Provenienz | `access`, `readers`, `catalog` |
| `jobs` | Queue, Aufseher und Kindprozesse der Worker, Fortschritt, Abbruch, Ablauf, Ergebnisse | `processing`, `objectstore`; psycopg (Q4, `adr/0013`); kein `identity`: den Key eines Laufs öffnet `api` über einen Socket (Nachtrag Otto 23.12.2026) |
| `discovery` | Harvester, Normalisierung, Verifikation, Review | `adapters`, `catalog`, `gateway` |
| `identity` | Konten, API-Keys, Quotas, Audit; Keys der Nutzer für Quellen, an Konto und Gerät gebunden (`adr/0034`, `adr/0043` §7.2) | — |
| `objectstore` | Zugang zum eigenen Objektspeicher: Upload, signierte URLs, Löschen, Prüfen der Ablaufregel; ein Endpunkt aus der Konfiguration (`adr/0015`) | nichts Fachliches |
| `runner` | Lokaler Runner offline: Rezeptdatei lesen und prüfen, Hosts nennen, Kern ausführen, Ergebnis und Provenienz in einen lokalen Ordner schreiben (`adr/0016`) | `processing`; aus `catalog` nur `datasets` und `registry` (Hosts der Registry, F4); kein psycopg, kein `objectstore` |
| `api` | HTTP-Routen, setzt alles zusammen | alle |
| `datasets/<id>` | Datensatzspezifika, die kein generischer Operator abdeckt | bleibt isoliert, wird von nichts Generischem importiert |

Die Importregeln werden automatisch geprüft (z. B. import-linter in der CI). So bleibt der Monolith teilbar: Jedes Modul kann später ein eigener Dienst werden, ohne dass Code entflochten werden muss.

**Nachtrag 2026-10-02 (M4 Q4, Q5):** `jobs` darf die Datenbank (psycopg) und ist
die Hülle mit Queue und Datenbank; `processing` bleibt der Worker-Kern ohne
Datenbank, Queue, Objektspeicher und interne API (`no-database-in-worker-core`
bleibt für `processing`). Die Vertragsform schlägt `adr/0013` vor. Ein eigenes
Modul für Plattformdienste (Objektspeicher) kommt mit `adr/0015`; nur `jobs` und
`api` dürfen es importieren, `gateway` bleibt unverändert.

**Nachtrag 2026-10-05 (`adr/0015`, angenommen):** Neue Zeile `objectstore` —
zuständig für den Zugang zum eigenen Objektspeicher (Upload, signierte URLs,
Löschen, Prüfen der Ablaufregel) über einen Endpunkt ausschließlich aus der
Konfiguration; darf nichts Fachliches importieren. `jobs` darf zusätzlich
`objectstore` importieren, `api` ohnehin alles. Die Zeile `gateway` heißt damit:
alle ausgehenden Zugriffe auf **Datenquellen**; der eigene Objektspeicher läuft
über `objectstore` (KLAERUNGEN B8, Nachtrag 2026-10-05). Die einzige Ausnahme vom
Client-Verbot ist der Import `earthx.objectstore.client -> botocore`.
Mit M4-06 (06.10.2026) in die Tabelle oben übernommen.

**Nachtrag 2026-10-07 (M4-07b):** `api` nimmt Aufträge an (`api/intake.py`): aus
einem Auftrag ohne Adressen wird ein Rezept mit Fassung je Eingabe, Bandangaben
und Skalierungsquelle; jeder Host liegt in `asset_hosts` des eigenen
Datensatzes. `gateway` bekommt dafür `head()` (nur Köpfe, dieselben Prüfungen
wie `get`). Keine Importregel ändert sich.

**Nachtrag 2026-10-07 (M4-08a, `adr/0013` §6.1):** Zeile `jobs` jetzt mit Aufseher
und Kindprozessen, Abbruch und Ablauf, und mit psycopg in der dritten Spalte
(Q4). Der Vertrag `no-database-in-worker-core` gilt nur noch für `processing` und
verbietet dort `psycopg`, `psycopg_pool` und `asyncpg`; er zählt weiter Ketten.
Originaltext der Zeile: „Queue, Worker, Fortschritt, Ergebnisse | `processing`,
`objectstore`“.

**Nachtrag 2026-10-07 (M4-08b, `adr/0014` §15d):** `api` trägt die Job-Schnittstelle
unter `/processing` (`api/processing_route.py`, `processing_docs.py`,
`job_events.py`): ein Prozess `recipe`, nur asynchron, Status, Ergebnis-Links
mit `303` auf eine frisch signierte URL, `recipe.json` je Job, Fortschritt per
SSE aus genau einer `LISTEN`-Verbindung je Prozess. Sie folgt der Form von OGC
API – Processes und erklärt **keine Konformität** (`/conformance` leer; Eingaben
per Referenz sind mit B8 unvereinbar und werden mit `400` abgewiesen). `api`
öffnet dafür den Objektspeicher (Leseschlüssel, nur Signieren) und startet nicht
ohne dessen Konfiguration. Keine Importregel ändert sich.

**Nachtrag 2026-10-20 (M4-16a, `adr/0016` F2):** Neue Zeile `runner`, die dritte
Hülle um den Kern neben `jobs` und dem `tiler`. Sie darf `processing` und aus
`catalog` nur `datasets` und `registry` importieren; der Kettenvertrag
`no-platform-services-in-runner` schließt psycopg, `psycopg_pool`, `asyncpg`,
`objectstore` und `botocore` aus, auch über Ketten. Die Verträge der übrigen
Module verbieten den Import von `runner`. Keine bestehende Regel wird gelockert.

**Nachtrag 2026-10-20 (M4-13c-5, `adr/0015` §14c):** Der `tiler` (Modul `api`)
liest die Dateien fertiger Jobs über `objectstore`, ohne Datenbank: Routen unter
`/results/{result_id}`, ein eigener Dienstschlüssel `earthx-tiler` nur zum Lesen
(wie `api`, nicht der Schlüssel des Workers), GDAL öffnet eine von `objectstore`
für den internen Endpunkt signierte URL. Der Fall liegt in der Ausnahme vom
Nachtrag 2026-10-05: die Adresse stammt aus `objectstore`, nicht aus einer
Datenquelle, und passiert `gateway` nicht. Keine Importregel ändert sich
(`api` darf `objectstore` schon).

**Nachtrag Otto 23.12.2026 (M5-48, Plan `docs/plans/m5/m5-48-jobs-mit-key.md` §2.1, §2.2, §9a, J1 = 1, J2 = 1):**
`jobs` importiert `identity` nicht; der Vertrag `jobs` in `.importlinter` verbietet es weiter, und der Worker hält das
Instanzgeheimnis der Keys (S29) nicht. Den Key eines Laufs öffnet `api`: Die Hülle `jobs` fragt über einen Unix-Socket
(`jobs/key_socket.py` → `api/key_socket.py`) mit einem Einmal-Ticket, das an Lauf, Versuch und Eigentümer gebunden ist
und 30 s gilt; `api` öffnet nur für einen Lauf, den der Worker abgeholt hat und der läuft, und gibt die Werte zurück,
die die Hülle über die Pipe an das Kind reicht. Es gibt **keine weitere Kante und keinen weiteren Socket**; der Socket
liegt in einem eigenen Volume nur für `api` und `worker`, ohne Port im Netz. `processing` bleibt der Kern ohne
Datenbank, Queue, Objektspeicher und interne API: Den Socket berührt nur die Hülle, der Kern bekommt den Nachweis als
Argument. Originaltext der Zeile `jobs`, dritte Spalte: „`processing`, `objectstore`; psycopg (Q4, `adr/0013`);
`identity` nur für die Freigaben je Lauf (`adr/0034` F3, umgesetzt mit M5-48)“. Siehe KLAERUNGEN B8, Nachtrag Otto
23.12.2026.

### 3.2 Prozesstypen (ein Image, vier Startbefehle)

| Prozess | Last | Skalierung | Zustand |
|---|---|---|---|
| `api` | I/O-lastig, async | horizontal, klein | keiner |
| `tiler` | CPU-lastig, kurze Requests | horizontal, stark elastisch; serverless-fähig | keiner, Tiles per HTTP-Cache/CDN |
| `worker` | CPU/RAM-lastig, lang | nach Queue-Länge; Pools pro Region und Ressourcentyp | keiner, Ergebnisse im Objektspeicher |
| `harvester` | I/O-lastig, geplant | wenige Instanzen | keiner, Fortschritt in Postgres |

---

## 4. Discovery-Ebene: der eigentliche "Datacrawler"

### 4.1 Grundsatz

Ein Crawler für Datensätze ist kein Web-Crawler. Fast alle relevanten Quellen bieten maschinenlesbare Metadaten an; HTML zu parsen ist die Ausnahme. Effizienz entsteht durch drei Dinge: die billigste ausreichende Methode pro Quelle, inkrementelles Arbeiten (nur Geändertes anfassen) und strikte Trennung von Holen, Extrahieren und Bewerten.

### 4.2 Der Trichter

```mermaid
flowchart LR
  T0[Stufe 0 Register] --> T1[Stufe 1 Standardprotokolle]
  T1 --> T2[Stufe 2 Eingebettete Metadaten]
  T2 --> T3[Stufe 3 LLM-gestuetzt]
  T0 -. liefert Quellen .-> T1
  T3 --> RQ[Review-Queue]
  T2 --> RQ
  T1 --> RQ
```

| Stufe | Methode | Beispiele | Kosten | Verlässlichkeit |
|---|---|---|---|---|
| 0 | Register von Katalogen abfragen | STAC Index / STAC Atlas, re3data, data.europa.eu, AWS Open Data Registry (YAML auf GitHub), DataCite-API | minimal | hoch |
| 1 | Standardprotokoll ernten | STAC (Collection-Suche), CKAN-API, DCAT-AP (RDF), OAI-PMH, OGC API Records | gering | hoch |
| 2 | Eingebettete strukturierte Metadaten lesen | schema.org/Dataset und Croissant als JSON-LD, Signposting-Header, DOI-Content-Negotiation, Sitemaps | gering | mittel bis hoch |
| 3a | LLM erzeugt **einmalig** ein Extraktionsschema (CSS/XPath) pro Portal; danach deterministisch | Portale ohne Markup, aber mit einheitlichem Seitenaufbau | einmalig | mittel, per Stichprobe geprüft |
| 3b | LLM extrahiert pro Seite in ein striktes Schema | unregelmäßige Einzelseiten | hoch | niedrig, immer Review |

Regel: Eine Quelle wird auf der niedrigsten Stufe angebunden, die ausreicht. Stufe 3 wird erst gebaut, wenn Stufen 0 bis 2 ausgeschöpft sind.

### 4.3 Pipeline-Stufen

```mermaid
flowchart LR
  S[Seed] --> F[Fetch] --> X[Extract] --> N[Normalize zu STAC] --> V[Validate]
  V --> C[Verify Zugriff Format Lizenz] --> E[Enrich] --> D[Dedupe] --> R[Review] --> P[Publish]
```

| Stufe | Aufgabe | Wichtige Details |
|---|---|---|
| Seed | Start-URLs und Quellen-Konfiguration | Quellen sind Konfiguration, nicht Code |
| Fetch | Holen über das Fetch-Gateway | robots.txt beachten, Limit pro Host, bedingte Requests (ETag, If-Modified-Since), Backoff, eigener User-Agent mit Kontaktadresse |
| Extract | Rohformat in Zwischenstruktur | pro Protokoll ein Extraktor; Rohantwort wird gespeichert |
| Normalize | Abbildung auf STAC Collection (+ Extensions) | verlustarm: unbekannte Felder bleiben unter `earthx:source_raw_ref` referenziert |
| Validate | Schema-Prüfung | STAC-Validator + eigene Pflichtfelder (Beschreibung, Lizenz, Zitierangabe) |
| Verify | Ist es wirklich offen und nutzbar? | anonymer HEAD/Range-GET auf Stichprobe der Assets (200 vs. 401/403), Format-Erkennung per Header, Lizenz-Klassifikation auf SPDX + Flags |
| Enrich | Anreichern | Footprint/Coverage, Capability-Flags, `data_region`, Embedding, Synonyme für Suche |
| Dedupe | Gleicher Datensatz, mehrere Fundorte | Schlüssel: DOI, dann kanonische URL, dann Titel + Herausgeber (unscharf). Ergebnis: **ein Datensatz, mehrere Distributionen** (Spiegel), mit Präferenz nach Format und Region |
| Review | Menschliche Freigabe | Pflicht bei neuer Quelle, neuer Lizenz, Stufe 3, Lizenzänderung; sonst Stichprobe |
| Publish | In den Katalog schreiben | versioniert; alte Version bleibt für Rezepte referenzierbar |

Eigenschaften, die die Pipeline effizient und robust machen:

- **Idempotent und inkrementell.** Jede Stufe ist über den Inhalts-Hash ihres Inputs geschlüsselt. Unveränderte Datensätze kosten bei einem erneuten Lauf nur den bedingten Request.
- **Roh speichern, normalisiert ableiten.** Die Rohantwort (kleines JSON/XML) bleibt erhalten. Ändert sich die Normalisierung, wird neu abgeleitet statt neu gecrawlt. Das sind Metadaten, keine Rohdaten im Sinne von Prinzip 2.1.
- **Zustandsautomat pro Datensatz.** `discovered → extracted → verified → in_review → published`, daneben `rejected`, `stale`, `broken`. Übergänge werden protokolliert; "zuletzt erfolgreich geprüft" ist ein sichtbares Feld im Katalog.
- **Fehlertoleranz pro Quelle.** Ein Circuit Breaker pro Host verhindert, dass eine ausgefallene Quelle die Pipeline blockiert oder weiter belastet wird.
- **LLM ohne Werkzeuge.** Das LLM in Stufe 3 bekommt Seiteninhalt als Daten, hat keine Tools und keinen Netzwerkzugriff, und seine Ausgabe wird gegen ein Schema validiert. Prompt Injection aus gecrawlten Seiten kann dadurch höchstens einen falschen Katalogeintrag vorschlagen, der im Review landet.

### 4.4 Review-Queue mit minimalem Aufwand

Für den Anfang ist die Review-Queue ein **Git-Workflow**: Kuratierte Datensätze liegen als YAML im Repo (Weiterentwicklung der `DatasetConfig`-Registry), der Harvester erzeugt Vorschläge als Dateien bzw. Pull Requests, Freigabe ist ein Merge. Beim Deploy werden die Definitionen nach pgstac geladen. Das liefert Versionierung, Diff-Ansicht und Vier-Augen-Prinzip ohne eigene Oberfläche. Eine Datenbank-gestützte Queue mit UI kommt erst, wenn das Volumen es verlangt; das Datenmodell (Abschnitt 10) sieht sie bereits vor.

**Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** Für gelistete Einträge (Ziel 10⁶) verlangt das Volumen es jetzt für die Warteliste, nicht für die Entscheidung: Inhalte, Warteliste und Stapel eines Laufs liegen in der Datenbank, die Entscheidungen (Quelle, Lizenzkatalog, Freigaben je Herausgeber, Lauf-Freigabe mit Stichprobe, Sperrliste) weiter als Dateien in Git mit Merge durch Otto (`adr/0033` §4, §8). Eine Freigabe-Oberfläche mit Anmeldung kommt frühestens mit M6.

### 4.5 Health-Checks

Getrennt vom Harvesting läuft ein leichter, häufiger Check pro veröffentlichtem Datensatz: Erreichbarkeit der API, Stichprobe eines Assets per Range-Request, Vergleich von ETag/Last-Modified. Ergebnis: Health-Status in der UI, `stale`/`broken`-Markierung, Alarm bei Lizenz- oder Strukturänderung. Für viele parallele Header-Abfragen eignet sich ein asynchroner Leser ohne GDAL (obstore/async-geotiff).

**Nachtrag 2026-11-28 (M5-24):** Umgesetzt mit den drei Anfragen des Live-Smoke je vollem Eintrag (Katalog, ein Item, ein `Range` von 16 Bytes) über `gateway`, einmal je Tag im Takt des `harvester`; Ergebnis unter `earthx:health` und als „Last checked“ im Data catalogue, ein roter Check mit Warnzeichen ohne Verstecken. `stale`/`broken` und ein Alarm sind nicht gebaut; `ETag` vergleicht `materialize` (`docs/plans/m5/m5-24-takt-und-health.md`).

---

## 5. Katalog-Ebene

### 5.1 STAC als internes Modell

Jeder Datensatz ist eine STAC Collection, jede Szene ein STAC Item. Genutzte Extensions: `scientific` (DOI, Zitat), `version`, `datacube`, `raster`, `eo`, `sar`, `projection`, `processing`. Plattform-spezifische Felder liegen unter einem eigenen Präfix:

| Feld | Inhalt |
|---|---|
| `keywords` (STAC-Kernfeld, ohne Präfix) | Schlagworte des Datensatzes, mindestens eines, ohne Vorgabewert (B10). Der Datensatz-Filter der Suchkachel (M3-10) sucht im Client über Titel, Beschreibung und diese Liste |
| `providers` (STAC-Kernfeld, ohne Präfix) | Wer die Daten herstellt, lizenziert, verarbeitet und bereitstellt (`name`, `roles` nach STAC, `url` nur mit `https://`), mindestens einer, aus der Collection der Quelle übernommen, ohne Vorgabewert (B10; UI-05 §5, F2) |
| `summaries.gsd` (STAC-Kernfeld) | Auflösung in Metern, aufsteigend, mindestens ein Wert, ohne Vorgabewert (B10; UI-05 §5, F2) |
| `earthx:data_class` | Datentyp-Klasse (Raster-Zeitreihe, statisches Raster, ...) |
| `earthx:category` | Gruppe im Data catalogue: `optical`, `radar`, `elevation`, `land_cover`, `weather_climate`, in dieser Reihenfolge, ohne Vorgabewert (B10; UI-05 §5, F1) |
| `earthx:capabilities` | Flags: ROI, Zeitraum, Band-Math, Interpolation erlaubt, Reprojektion (M4 R3, `adr/0014` F6; Methoden außer `nearest` brauchen zusätzlich Interpolation), ML geeignet, ... `time_range=False` (bisher nur der DEM) heißt: kein Datensatz mit Aufnahmeachse, ein gewählter Zeitraum ändert die Antwort nicht. Sowohl `/coverage` (M3-11c) als auch `/stac/search` (M3-12) verwerfen `datetime` dann vor jeder Anfrage und nennen das in `ignored_filters` der Antwort, statt den Filter still anzuwenden oder eine Suche wegen eines Zeitraums leer zu melden, der ohnehin nichts bedeutet |
| `earthx:license_flags` | `commercial_use`, `derivatives`, `share_alike`, `attribution_required` + SPDX-Kennung |
| `earthx:legal_status`, `earthx:legal_note` | Ob die Rechtslage geklärt ist (`cleared`/`unclear`, nur Otto setzt es); `unclear` ⇔ ID mit Präfix `proto-` (Prototyp-Quelle), dann ein Satz, was unklar ist, sonst `null`. Ohne Vorgabewert (B10; `adr/0024` R3, M5-13) |
| `earthx:access` | token-frei geprüft am (`null` bei Konto-Quellen), Methode, CORS vorhanden; seit M5-13 `account` (`none`, `anonymous_token`, `free_account`, `requester_pays`), `account_provider` und `account_paths` (in M5 immer leer; *Nachtrag M5-44:* `W3` freigegeben nach `adr/0034` §8.1, dazu `provider` mit `id`, `title`, `fields`, `create_key_url` bei `W3`). Alles außer `none` ist höchstens Stufe „Katalogeintrag“ (`adr/0027` §6.1; `anonymous_token` bis zur Übernahme des Satzes aus `adr/0018` §12 in ENTSCHEIDUNGEN) |
| `earthx:distributions` | Fundorte/Spiegel mit Format, Region, Präferenz |
| `earthx:health` | Status. Kein Prüfdatum (M2-08-3, 2026-09-23): das frühere Feld trug das Datum des Onboarding-Checks, nicht das einer Prüfung — ein echtes Prüfdatum kommt mit den Health-Checks in M5, auf einem eigenen Feld |
| `earthx:default_render` | Standard-Visualisierung in den Feldnamen der STAC-`render`-Extension (`title`, `assets`, `rescale`, `colormap_name`, `expression`, `resampling`), dazu `asset_selection` (DS-04b, F2): `all` (jedes Asset der Liste) oder `first_present` (das erste Asset der Liste, das das Item trägt, allein gezeichnet, mit dem `rescale`-Paar an derselben Stelle) |
| `earthx:viewer` | Was der Viewer aus dem Katalog nimmt statt aus eigenem Code. `group_by`, der Gruppierungsschlüssel der Zeitleiste — Item-Eigenschaften in Schlüsselreihenfolge, `properties.` ist impliziert; eine Eigenschaft mit einem STAC-Zeitpunkt geht als ihr **UTC-Datum** in den Schlüssel ein. Für Sentinel-2: `["datetime", "grid:code"]`. Dazu `min_zoom` und `max_zoom`, die für diesen Datensatz freigegebenen Kachelstufen (M2-10): unterhalb zeigt eine Kachel mehrere Szenen — Sache der Coverage-Karte, nicht des Kachelpfads —, oberhalb hat die Quelle nichts Feineres und der Client überzoomt die letzte Stufe. Für einen Datensatz mit per-Item-Kacheln, die schon auf ihre Szene begrenzt sind (M3-09), ist `min_zoom` stattdessen eine Kostengrenze, keine Auflösungsgrenze: der DEM setzt ihn auf `0`, weil eine Kachel auf jeder Stufe bis z8 denselben Overview-Block liest (M3-12 Plan-Schritt §3). M3-12 ergänzt drei Felder: `browse` (`quicklook`, `preview_tiles` oder `full_resolution`) sagt, was die Ansicht direkt nach einer Suche zeigt; `quicklook_nodata_max` ist die Freistellungsschwelle eines Quicklooks (nur bei `browse=quicklook`, sonst `null`); `results_group_by` ist der Gruppierungsschlüssel der Trefferliste und des Downloads (P19) — eigenständig, weil ein Datensatz seine Anzeige nach einer Eigenschaft gruppieren kann, die `group_by` bewusst nicht nutzt (Sentinel-2 COG: Tag+MGRS-Kachel für `group_by`, Tag+Überflug für `results_group_by`). Alle sechs ohne Vorgabewert (B10); die Kachelroute weist eine Stufe außerhalb der Spanne mit `400` ab, das Feld ist also die Grenze des Kachelpfads und keine Empfehlung an einen gutwilligen Client |
| `earthx:source` | Adapter-Typ, **Item-Haltung** (`federated` oder `materialized` — entscheidet, ob `/stac/search` föderiert oder aus dem eigenen pgstac antwortet, M3-11a K-05), Quell-ID, Lage der Daten (`data_region`, M5-07), Harvest-Lauf. Seit M5-08b `asset_keys` (feste Asset-Schlüssel je Medientyp und `gsd`, leer = Schlüssel der Quelle) und `item_states` (`null` oder `rule` und `tile_pattern`: welcher Stand einer Kachel geladen wird, nur bei materialisierten Items); ohne Vorgabewert (B10). Ein so materialisiertes Item trägt `earthx:tile` und `earthx:state` (der Wert der Regel, gleich für alle Items, damit `viewer.group_by` ein Mosaik bildet; erster Eintrag damit: `swissalti3d`, M5-08c). Seit DS-04b `asset_href_rewrites` (DS-04b: Präfix-Paare, mit denen der Adapter Asset-Adressen wie `s3://…` auf `https` auf einem Host aus `asset_hosts` abbildet, bevor jemand sie sieht) und `asset_checksum` (`crc64nvme` oder leer: die Prüfsumme des Hosts, die die Fassung einer Eingabe bestimmt) |
| `earthx:notices` | Hinweise je Datensatz (DS-04b, `adr/0018` F2): je Hinweis `code`, `label` (englisch, kurz) und `tooltip` (ein Satz). Ohne Vorgabewert (B10), leere Liste, wo es keine gibt; sie stehen in `recipe.json` (Provenienz) und `ATTRIBUTION.txt` und ändern keinen Cache-Schlüssel. Der Viewer zeigt keine Marke dafür (Nachtrag DS-04c, Otto 10.11.2026) |
| `earthx:limitations` | Einschränkungen des Datensatzes als ganze Sätze (englisch, je einer bis 200 Zeichen), die Zeile „Limitations“ der Angaben im Data catalogue (Nachtrag DS-04c zu `adr/0018` F2, Otto 10.11.2026). Ohne Vorgabewert (B10), leere Liste, wo es keine gibt; dann hat der Katalog keine solche Zeile. Kein Text für Nutzer nennt ein internes Dokument (Startprüfung) |
| `earthx:maturity` | Wie vorläufig die Quelle selbst ist (`stable`, `staging`, `experimental`), ohne Vorgabewert — Teil der Wahrheit über den Datensatz wie Lizenz und Attribution, keine Messung wie `earthx:health` |
| `earthx:search_filters` | Die Filter, die die Suche für diesen Datensatz anbietet (DS-02a, `adr/0021`): je Filter `property` (STAC-Eigenschaft der Quelle), `kind` (`range` oder `values`), `title`, `description`, `unit`, dazu in den Wörtern von STAC-Queryables `type` mit `minimum`/`maximum` bzw. `oneOf` aus `const`/`title`. Ohne Vorgabewert (B10), leere Liste, wo der Datensatz keine anbietet. Die Registry ist die Wahrheit, weil die Queryables der Quelle unvollständig sind (gemessen); `earthx:` als Präfix einer Eigenschaft ist für Filter reserviert, die die Plattform selbst rechnet (DS-03). Seit DS-03a1 trägt jeder Filter `within_aoi`; seit dem 31.10.2026 nennt es, was der Filter in der AOI misst: der **Name der Eigenschaft** (`earthx:aoi_cloud_cover`, `earthx:aoi_nodata` und seit DS-03c je ein Anteil für Thin cirrus, Cloud shadow, Snow and ice, Water, Vegetation, Not vegetated), unter dem das Frontend den Bereich sendet, sonst `null` (kein Flächenbezug, z. B. Satellit). Je Messung höchstens ein Filter je Datensatz (Sentinel-2: „Cloud cover“ und „No data“; `adr/0021` §6) |
| `earthx:search_capabilities` | Was die Suche eines Datensatzes außer Filtern kann (DS-03c, `adr/0021` §10): `evaluate` (die Filter lassen sich je Überflug und je Szene beurteilen; verlangt Filter, föderierte Items und einen Überflugsschlüssel mit `datetime`) und `aoi_coverage` (der Filter „AOI coverage“, `earthx:aoi_coverage`, ist angeboten). Ohne Vorgabewert. Ein eigenes Feld neben `earthx:search_filters`, damit dessen Form (eine Liste) für alle Leser gleich bleibt |
| `earthx:index_presets` | Die Indizes, die das Panel mit einem Klick anbietet (NM4-14, `plans/querschnitt/nm4-14-index-knoepfe.md` §8.1): je Preset `name` (Name des Ergebnisbandes und Text des Knopfes), `title`, `expression` in den Bandnamen des Datensatzes, `rescale` und `colormap_name` (Feldnamen der STAC-Render-Extension wie bei `earthx:default_render`), `formula` (Wortlaut von Awesome Spectral Indices) und `reference` (Quelle der Formel). Ein Klick füllt einen gewöhnlichen `band_math`-Schritt; im Rezept steht nichts davon. Ohne Vorgabewert (B10), leere Liste, wo der Datensatz keine anbietet; `api`, das die Collection ausliefert, startet nicht mit einem Preset, das `band_math` oder der Tiler abweisen würde |
| `earthx:true_color` | Die drei Bänder des Echtfarbenbildes in der Reihenfolge Rot, Grün, Blau (NM4-64, `plans/querschnitt/nm4-64-rgb.md`), Namen von Bändern des Datensatzes (Sentinel-2: `red`, `green`, `blue`), keine Namen von Bildern daraus wie `visual`. Das Panel bietet damit den Eintrag „RGB“ an; die Kachel-Routen nehmen dafür dreimal `band=`. Ohne Vorgabewert (B10), leere Liste, wo der Datensatz kein solches Bild hat (DEM); `catalog` prüft beim Start, dass es drei verschiedene Bänder sind |
| `earthx:mask` | Die Klassifizierungsschicht, die der Operator `mask` liest (M4-18, `adr/0014` §15m): `asset`, `band`, `classes` (Wert und Name), `suggested`, `reference`, `note`; `null`, wo der Datensatz keine hat. Seit DS-03a1 dazu `cloud_classes` (Klassen, die als Wolke zählen; Sentinel-2: 8, 9, 10 wie `eo:cloud_cover`; leer heißt kein Wolkenanteil in der AOI) und `cloud_note` (Satz zu den Grenzen der Klassifizierung für den Tooltip; `adr/0021` §6) |
| `earthx:aoi_cloud_cover` | Nicht an der Collection, sondern an der Suche und am Item (DS-03a2, `adr/0021` §6): als Filter in `query_by_collection` bzw. `query` von `POST /stac/search` (`gte`/`lte`, 0–100) für Datensätze, deren `within_aoi` diesen Namen trägt; als Eigenschaft jedes Treffers der Anteil der Wolken in der AOI in Prozent mit einer Nachkommastelle (`null` bei einer Szene ohne gültiges Pixel in der AOI, die nur `earthx:aoi_nodata` behält). Der Filter braucht einen Zeitraum mit beiden Enden und eine Fläche (`intersects` oder `bbox`, bei langer AOI dazu `earthx:aoi` im Body). Die Quelle bekommt ihn nie |
| `earthx:aoi_nodata` | Wie `earthx:aoi_cloud_cover` ein Filter der Suche (31.10.2026, Filter „No data“ mit „Within AOI“): `gte`/`lte`, 0–100, nur für Datensätze, deren `within_aoi` diesen Namen trägt (Sentinel-2: `s2:nodata_pixel_percentage`). Wert = Anteil der AOI ohne gültiges Pixel in Prozent mit einer Nachkommastelle, `100 − data_percent` aus **derselben Lesung** der Klassifizierung (Klasse 0 = `nodata`; Teile der AOI außerhalb der Kachel zählen als ohne Daten); eine Szene ohne gültiges Pixel hat 100. Beide Bereiche dürfen in einer Anfrage stehen, eine Szene passt, wenn alle erfüllt sind. Als Eigenschaft am Treffer gibt es keine eigene Zahl: sie folgt aus `earthx:aoi_measure.data_percent`. Die Quelle bekommt ihn nie; `/coverage` weist ihn mit `400` ab |
| `earthx:aoi_measure` | Am Item einer Suche mit diesem Filter: `data_percent` (Anteil der AOI mit Daten), `cloud_pixels`, `data_pixels`, `resolution` (Pixelgröße der gelesenen Stufe in m). Aus den Pixelzahlen folgt der Wert einer Gruppe (Plan §6.8) |
| `earthx:aoi_filter` | In der Antwort einer Suche mit diesem Filter: `checked`, `found`, `unreadable` (über die ganze Suche bis hierher) und `limit_reached` (500 geprüfte Szenen). Bei gemischter Suche `earthx:aoi_filter_by_collection` je Datensatz |
| `earthx:georeferencing` | Wie `readers` die Pixel einer Datei verorten (DS-04a, `adr/0018` F1): `geotransform` (CRS und Geotransformation der Datei) oder `gcp_tps` (nur GCPs, Thin-Plate-Spline durch sie, in Kachel, Zuschnitt, Export, Mosaik, Job und Runner gleich), ohne Vorgabewert (B10); `gcp_tps` nur bei `format: cog`. Eine Datei, die dem widerspricht, wird nicht gelesen (Fehlerart `source_georeference`, 502) |
| `earthx:format` | Speicherformat, wie `readers` es zum Dispatch nutzt (`DatasetConfig.format`, `DataFormat`-Enum, 6.2): `zarr`, `cog` oder `legacy`, ohne Vorgabewert (B10) und keine Interpretation hier — nur die Abbildung des ohnehin vorhandenen Registry-Felds, dieselbe Art Zeile wie `earthx:maturity`. Zweck: Das Frontend unterscheidet eine ganze Szene, die es direkt von der Quelle verlinken darf (`cog`, eine Datei), von einem Speicher, der es nicht ist (`zarr`, `legacy`), ohne eine datensatzspezifische Stelle (M3-17, `download.ts::isCogFormat`) |

Nicht-STAC-Quellen (CKAN, Zenodo/OAI-PMH, DCAT, Buckets) werden beim Einlesen übersetzt. Für reine Forschungsdaten-Records ohne Szenenstruktur gilt: eine Collection mit wenigen Items (die Dateien).

### 5.2 Zweistufiger Katalog

```mermaid
sequenceDiagram
  participant U as Nutzer
  participant A as api
  participant K as Katalog pgstac
  participant G as Fetch-Gateway
  participant Q as Quelle STAC-API

  U->>A: Suche Datensaetze (Text, AOI, Zeit, Lizenz)
  A->>K: Hybrid-Suche ueber Collections
  K-->>A: Treffer mit Flags und Health
  U->>A: Szenen fuer Datensatz X, AOI, Zeitraum
  alt Quelle hat Such-API
    A->>G: weitergeleitete Item-Suche
    G->>Q: STAC search
    Q-->>G: Items
    G-->>A: Items (kurz gecacht)
  else Quelle ohne Such-API
    A->>K: Item-Suche im eigenen Index
    K-->>A: materialisierte Items
  end
  A-->>U: einheitliche STAC-Antwort
```

| | Collections | Items |
|---|---|---|
| Menge | tausende | bis Milliarden |
| Haltung | geerntet, angereichert, im eigenen pgstac | föderiert: Live-Abfrage der Quelle, kurzer Cache |
| Warum | Lizenz-Flags, Capabilities, Embeddings, Health gibt es nur bei uns | Frische, keine Synchronisation, keine Speicherkosten |
| Ausnahme | — | Quellen ohne Such-API (statische Buckets, Zenodo-Dateien, Tile-adressierte Quellen): Items werden einmalig erzeugt und im eigenen pgstac materialisiert; für große statische Bestände alternativ stac-geoparquet |

Für den Nutzer und die API ist der Unterschied unsichtbar: Beide Wege liefern dieselbe STAC-Antwort. Die Verfügbarkeits-Zeitleiste ist eine Abfrage auf dieser Schicht (Aggregation über `datetime`), nicht Logik im Frontend.

**Datums-Fallback im Frontend (entschieden mit M2-07a am 20.09.2026, bestätigt am 23.09.2026, M3-15).** Das Fallback „nächstgelegenes Datum“ läuft nicht auf dieser Schicht, sondern im Frontend (`dateFallback.ts`): Bleibt eine Suche im gewählten Zeitraum leer, sucht der Viewer in drei Stufen (±7, ±30, ±90 Tage) mit einer Probe je Stufe das nächstgelegene Datum mit Treffern und fragt danach dieses Datum voll ab; er kennzeichnet ihn als Fallback in der Oberfläche. Datensätze ohne Zeitachse (`capabilities.time_range=False`) werden nie nach Datum gefiltert und haben deshalb keinen Fallback. **Neubewertung mit der Verfügbarkeits-Zeitleiste in M5.**

**Gemischte Suche (M3-13, `adr/0005` Regel I).** Eine Suche kann beide Zeilen der
Tabelle zugleich treffen — eigene Collections und mehr als eine föderierte. Jede
beteiligte Quelle wird dann parallel gefragt, mit einem Anteil an der
angeforderten Seitengröße, der sich auf jeder Seite neu verteilt (`api/mixed_search.py`).
Scheitert eine föderierte Quelle, kommen die übrigen trotzdem, mit einer
Kennzeichnung der fehlenden; ein Fehler des eigenen pgstac scheitert die ganze
Anfrage, weil es dafür keine Teilantwort gibt. Die Konformitätsklassen der
eigenen Landing Page (5.3) richten sich nach der schwächsten beteiligten Quelle.
Jede Antwort der Suche nennt neben `ignored_filters`, `ignored_filters_by_collection`
und `incomplete_collections` auch **`open_collections`**: die Collections, deren
Quelle noch weitere Seiten hat (Otto, 30.09.2026, M3-10b). Teilen sich mehrere
Collections eine Quelle, sind alle offen, solange die Quelle offen ist; eine
gescheiterte Quelle ist nicht offen; bei einer Suche über eine Quelle sind deren
Collections offen, solange die Antwort eine nächste Seite verlinkt. Die
Seitenmarke bleibt dabei undurchsichtig (`adr/0005` Regel III).

### 5.3 Bausteine

- **pgstac + stac-fastapi-pgstac** als Katalogkern und zugleich öffentliche STAC-API (Collection-Suche, Freitext, CQL2-Filter).
- **Nicht** eoAPI komplett übernehmen: titiler-pgstac baut Mosaike aus Items, die in pgstac liegen. Bei föderierten Items liegen sie dort meist nicht. Mosaike aus Suchergebnissen einer fremden STAC-API brauchen ein eigenes Mosaik-Backend im Tiler (6.3). eoAPI bleibt Referenz für Deployment und Konfiguration.
- **Hybrid-Suche in Postgres:** Volltext (tsvector) + Vektorähnlichkeit (pgvector) + strukturierte Filter (Raum, Zeit, Lizenz-Flags, Capabilities), zusammengeführt per Reciprocal Rank Fusion. Embedding-Text: Titel, Beschreibung, Schlagworte, Variablen/Bänder, Plattform/Instrument, kuratierte Synonyme (z. B. "Waldverlust" ↔ "forest loss" ↔ "deforestation").
- **Selbst auffindbar sein:** Jede Datensatzseite bettet schema.org/Dataset als JSON-LD ein und steht in einer Sitemap.

**Nachtrag 2026-11-10 (`adr/0026` F3, M5-22):** In M5 gibt es kein pgvector. Die Vektorähnlichkeit der Hybrid-Suche rechnet der Prozess `api` exakt über eine gewöhnliche Spalte in Postgres; harte Filter laufen vorher in SQL. pgvector kommt erst, wenn die Menge einen Index verlangt (eigene Entscheidung). Die Volltext-Suche über Collections ist eine eigene Tabelle neben pgstac in drei Textsuche-Konfigurationen (`simple`, `german`, `english`), nicht die Freitext-Suche von pgstac (fest englisch, ohne Index). Entsprechend gilt Punkt 9 in Abschnitt 0 ohne pgvector.

**Nachtrag 2026-11-27 (`adr/0026` §14, M5-41, M5-43):** Der Nachtrag vom 10.11.2026 ist überholt. Bei 10⁶ gelisteten Einträgen läuft die Vektorähnlichkeit in Postgres mit pgvector ≥ 0.8.4: Spalte `halfvec`, HNSW für ungefilterte Anfragen; gefilterte Anfragen bis 5·10⁴ passende Zeilen exakt über den Filterindex, gewählt im Code. Punkt 9 in Abschnitt 0 gilt wieder mit pgvector. Das Postgres-Image von Compose und CI baut `compose/postgres/Dockerfile` (`postgis/postgis:16-3.7` plus pgvector, übersetzt aus dem GitHub-Tag in einer eigenen Bau-Stufe); die Cloud-Sitzung baut dieselbe Fassung im Setup der Umgebung (`cloud-umgebung.md` §5). Den Vektorarm baut M5-23.

---

## 6. Zugriffs-Ebene

### 6.1 Adapter-Nahtstellen

Vorbild ist die Plugin-Trennung von EODAG. Ein Adapter deckt mehrere **getrennte** Fähigkeiten ab; nicht jede Quelle braucht alle. Die Fähigkeiten stammen aus den drei realen Quellen (Earth Search, EOPF, Copernicus-DEM-Bucket) und sind in `adr/0011` (angenommen am 30.09.2026) begründet. Jede Quelle meldet, was sie kann; was sie nicht kann, ist ausdrücklich abwesend und wird abgewiesen, nie still ersetzt.

| Fähigkeit | Frage, die sie beantwortet | Bietet | Genutzt von |
|---|---|---|---|
| Discovery (ab M5) | Welche Datensätze gibt es bei dieser Quelle, mit welchen Metadaten? | Adapter mit Collection-Protokoll | `discovery` |
| Suche | Welche Items gibt es für AOI, Zeitraum, `ids`? | Adapter einer föderierten Quelle; bei materialisierter Haltung pgstac | `api` |
| Einzelabruf | Welches Item hat diese Kennung? | wie Suche | `api` (Item-Quelle für Kachel, Download, Job-Annahme) |
| Materialisierung | Welche Items bietet die Quelle an, einmal gebaut und gegen die Quelle geprüft? | Adapter einer materialisierten Quelle | `discovery` |
| Aggregation (optional) | Wie viele Aufnahmen liegen je Rasterzelle und je Zeitschritt unter Filter F? | Adapter (Aggregation der Quelle oder Stichprobe) oder `catalog` (SQL über eigene Items) | `api` (Coverage Map) |
| Zugriffsauflösung | Welcher Reader und welche geprüfte Adresse gehören zu diesem Asset? | `access`, generisch; Adapter liefern dafür Items mit lesbaren hrefs | `api`, `processing` |

`catalog` ruft keinen Adapter auf (3.1). Im Code setzt `api` die Fähigkeiten zusammen; die Materialisierung ruft `discovery` auf.

**Form.** Je Quelle ein deklarierter Eintrag (`AdapterSpec`) mit einer Funktion je Fähigkeit oder `None`, dazu die Filter-Fähigkeiten der Quelle als Daten. Signaturen nehmen den Registry-Eintrag (`DatasetConfig`) statt einer Kennung mit Vorgabe-Registry; die Tabelle reicht der Aufrufer herein, und eine App startet nicht, wenn ihre Registry etwas verlangt, das die Tabelle nicht hat. Umgesetzt mit M4-01b in `adapters/spec.py` (`adr/0011` §5). STAC-APIs teilen ein Modul `adapters/stac_api.py` mit einem **Dialekt** je Quelle: Feld der Seitenmarke, Filter-Fähigkeiten, Übersetzung der Bedingungen, Normalisierung der Items. Der Dialekt wird an der Quelle gemessen und steht deshalb im Code, nicht in der Registry (M5-08, `adr/0011` F6).

**Item-Vertrag.** Jedes Item, das ein Adapter liefert, ist STAC 1.0 und trägt `https`-Adressen; Übersetzungen wie `s3://` → `https` und das Weglassen nicht anzubietender Assets geschehen im Adapter, nicht im Reader (`adr/0011` §5.3).

**Zugriffsauflösung** ist kein Adapterthema, sondern generisch: eine reine, serialisierbare Auflösung (`ResolvedAsset`) plus Öffnen mit geprüfter Adresse, beides in `access`; das Item besorgt `api`. Aus `access` fließt nichts aus `gateway`; Fehler übersetzt `readers`. Das ist der erste Schritt von M4 (M4-01a, `adr/0011` §6).

Aggregation ist die vierte der ursprünglich genannten Fähigkeiten, entschieden am 19.09.2026 mit `adr/0004`. Sie ist **optional**: Bringt eine Quelle sie nicht mit (Earth Search tut es über die STAC-Aggregation-Extension, andere nicht), ist die Rückfallebene eine **ausgewiesene Stichprobe** — die Antwort trägt dann sichtbar den Wert `stichprobe`, statt Vollständigkeit vorzutäuschen (`adr/0004` §5, Regel V). Das quellenspezifische Protokollwissen liegt in `adapters`, die Nahtstelle und das SQL für eigene Items in `catalog`.

Auth ist bewusst eine spätere Fähigkeit (Token pro Connector) und in der Zielarchitektur zunächst nicht vorhanden.

*Nachtrag M5-44 (08.12.2026, `adr/0034` §12):* vorgezogen: Token pro Connector nach `adr/0034`, für Datensätze mit `W3`; die Fähigkeiten der Adapter ändern sich nicht, der Nachweis reist als eigenes Objekt über `access` und `readers` an `gateway` (`adr/0034` §5.4).

### 6.2 Reader und erweiterte Format-Hierarchie

Reader hängen am Format, nicht an der Quelle. Dispatch über das `format`-Feld, wie bereits entschieden.

| Rang | Format | Reader | Bemerkung |
|---|---|---|---|
| 1 | Zarr (GeoZarr, EOPF) | `zarr_reader.py` auf xarray/zarr; Bausteine aus titiler-xarray bzw. TiTiler-EOPF prüfen | Spezifikation in Bewegung, daher kapseln |
| 2 | COG | `cog.py` auf rio-tiler | besteht |
| 3 | Virtualisiertes Altformat | virtueller Zarr-Store (VirtualiZarr + Icechunk), gelesen über denselben Zarr-Reader | gespeichert werden nur Byte-Range-Verweise; ETags zeigen Quelländerungen |
| 4 | Altformat ohne Range-Zugriff | kein Reader; nur Katalogeintrag und vermittelter Download | ehrlich als "nur Download" kennzeichnen |

Rang 3 ist der architektonisch wichtigste Fund der Recherche: Er erlaubt Cloud-nativen Zugriff auf NetCDF-, HDF5-, GRIB- und einfache TIFF-Archive **und** virtuelle Datacubes über viele Einzeldateien, ohne dass die Plattform ein einziges Pixel kopiert. Die Verweis-Manifeste sind klein und gehören zur Metadaten-Schicht.

### 6.3 Tiler

- Der `tiler`-Prozess liefert Tiles, Quicklooks, Punktabfragen, Zeitreihen am Punkt und Statistik pro Polygon.
- Empfehlung: neue Endpunkte auf den **TiTiler-Fabriken** aufbauen (gleiche Basis wie das vorhandene rio-tiler, ebenfalls FastAPI). Das bringt Ausdrücke/Band-Math, Colormaps, Rescaling, Algorithmen und OGC-konforme Tile-Endpunkte mit, statt sie einzeln nachzubauen.
- Mosaike über mehrere Szenen: Die Kachel-URL trägt die Szenen eines Überflugs als Item-Liste (`item=` je Szene, höchstens 64); der `tiler` prüft, filtert je Kachel über den Footprint, sortiert wie der Mosaik-Job und mischt nach dem ersten gültigen Pixel. Keine Such-ID: Eine ID, deren Eintrag ablaufen kann, nähme der URL genau die Eigenschaft, das Bild vollständig zu bestimmen, um derentwillen sie CDN-fähig ist (`adr/0006` §5, Nachtrag M4-17; `plans/m4/m4-17-mosaik-kachel-pfad.md`).
- Tile-URLs enthalten alle Parameter (oder eine Rezept-ID) und sind damit vollständig per HTTP cachebar.
- GDAL-Konfiguration für Fernzugriff zentral setzen (kein Directory-Listing beim Öffnen, Zusammenfassen benachbarter Ranges, HTTP/2-Multiplexing, Header-Cache).

**Nachtrag 2026-10-20 (M4-17, `adr/0006` §6 Folge 1):** Der frühere Satz „Suchergebnis wird unter einer Such-ID kurz gecacht, damit Tile-URLs stabil und CDN-fähig sind“ ist durch die Item-Liste in der URL ersetzt; die Berichtigung war seit dem 20.09.2026 fällig.

**Nachtrag 2026-10-26 (NM4-26, `adr/0006` §8):** Im `tiler` liest GDAL die Blöcke einer Kachel nacheinander (`GDAL_HTTP_MULTIRANGE=SERIAL`) und hält sie in einem `/vsicurl/`-Cache von 256 MiB je Prozess; der parallele Weg ging am Cache vorbei. Zusammenfassen benachbarter Ranges und HTTP/2-Multiplexing wirken nur im parallelen Weg und bei HTTP/2-Quellen; S3 spricht HTTP/1.1. Worker und Runner bleiben beim bisherigen Profil.

**Nachtrag 14.11.2026 (M5-30b, `adr/0032`, `plans/m5/m5-30-bild-bei-jedem-zoom.md`):** Der Absatz „Mosaike über mehrere Szenen“ oben gilt so nicht mehr. Die Szenen eines Überflugs stehen nicht mehr als Item-Liste in der URL, sondern in einer **Auswahl**: `POST /collections/{dataset}/mosaic` legt sie an (bis 2 000 Items), ihre ID ist der Hash des Inhalts (Datensatz, Assets, sortierte Items), abgelegt 7 Tage; Kachel und TileJSON liegen unter `/collections/{dataset}/mosaic/{id}/…`, eine abgelaufene ID antwortet `410` und die Karte legt dieselbe Liste neu an (dieselbe ID). Der Grundsatz „die URL bestimmt das Bild vollständig“ bleibt: die ID kann nie ein anderes Bild bedeuten. Statt „höchstens 64 Items, 12 Szenen je Kachel, ab z8“ gilt ein **Budget je Kachel** (32 Dateien, 4 s, 4 Threads) und höchstens **2 Kacheln gleichzeitig** je Prozess; wer auf einen Platz wartet, wartet im Event-Loop und nicht in einem Thread des gemeinsamen Pools. Unter dem `min_zoom` eines Datensatzes liefert die Route `/collections/{dataset}/overview/tiles/…` ein Bild: die **Übersichtspyramide** (GLO-30, WorldCover; aus dem Objektspeicher, `X-EarthX-Source: overview`) oder das Bild eines **Ersatz-Datensatzes** (swissALTI3D zeigt GLO-30, `X-EarthX-Source: substitute`). Statistik, Zuschnitt, Download und Jobs lesen nie daraus.

### 6.4 Download-Vermittlung

- Rohdaten: Link oder Redirect direkt zur Quelle. Kein Byte läuft durch das eigene Backend.
- Verarbeitete Ergebnisse: Objektspeicher mit Ablaufdatum, Auslieferung über signierte URLs.
- Jeder Download bekommt Attribution, Lizenztext-Verweis, Zitierangabe (BibTeX) und das Rezept als Begleitdatei.

**Nachtrag 2026-09-20 (D3):** Der AOI-Zuschnitt in M2 nimmt diesen Weg noch
nicht. Er wird synchron aus den Quell-Assets gestreamt und nirgends
gespeichert — kein Objektspeicher, keine signierte URL, kein Rezept als
Begleitdatei. Ausgeliefert wird ein ZIP aus COG und Textdatei mit Attribution,
`terms_notice`, `terms_url` und Zitierangabe; ein Größendeckel greift vor dem
Lesen. Objektspeicher mit Ablauf, signierte URLs und das Rezept als
Begleitdatei für Downloads bleiben M4.

**Nachtrag 2026-10-02 (M4 Q13):** Das ZIP des synchronen Zuschnitts bekommt in M4
zusätzlich `recipe.json` und `citation.bib`; den Inhalt legt `adr/0014` fest, die
Umsetzung ist M4-14.

**Nachtrag NM4-33 (2026-10-30, `plans/querschnitt/nm4-33-originale-ein-klick.md`):**
„Download full scene(s)“ lädt die Originale ganzer Szenen mit einem Klick, und der
Browser holt jede Datei selbst von der Quelle. Kein Byte läuft durch das eigene
Backend; ein ZIP über die Plattform gibt es nicht (Otto, 29.10.2026).
- **Quelle mit CORS** (`earthx:access.cors = true`): je Szene ein ZIP
  `<Szenen-ID>.zip`, im Browser gebaut, ohne Kompression (STORE), von einem Service Worker
  mit client-zip in den Download gestreamt (kein Arbeitsspeicher, keine Grenze je Datei). Inhalt:
  alle Daten-Assets der Szene als `<Szenen-ID>_<Asset>.tif`, die Dateien der Szene mit der
  STAC-Rolle `metadata`, `ATTRIBUTION.txt` und `item.json`. Welche Assets das sind, folgt aus
  der Collection (`earthx:band_units` ohne `earthx:auxiliary_assets`, außer denen der
  Standarddarstellung), nicht aus einer Namensliste im Frontend.
- **Quelle ohne CORS:** jede Datei ein Download des Browsers unter dem Namen der Quelle,
  `<Datensatz>_ATTRIBUTION.txt` daneben; Metadaten-Dateien, die ein Browser anzeigen statt
  speichern würde, bleiben draußen.
- **Browser ohne Service Worker:** die Einzeldateien unter denselben Namen; bis 500 MB je
  Datei über den Speicher der Seite, darüber als Download des Browsers.
- Die Modulgrenzen ändern sich nicht (reines Frontend). Das Fenster setzt die Rückfrage
  „mehrere Dateien herunterladen?“ des Browsers voraus; Chromium fragt einmal je Website.

### 6.5 Fetch-Gateway

Einziger Weg nach außen für `adapters`, `readers`, `discovery` und Health-Checks:

- Host-Allowlist aus den registrierten Quellen; nur `https` (und `s3` für bekannte Buckets).
- SSRF-Schutz: DNS-Auflösung prüfen, private und Link-Local-Adressen sperren, Redirects nur innerhalb der Allowlist, Größen- und Zeitlimits.
- Pro Host: Obergrenze paralleler Verbindungen, Token-Bucket, exponentielles Backoff, Circuit Breaker.
- Request-Bündelung: Identische gleichzeitige Anfragen (z. B. derselbe COG-Header für hundert Tiles) werden zusammengelegt.
- Metriken pro Host: Latenz, Fehlerquote, Volumen. Das ist zugleich die Datengrundlage für den Health-Status.

Dieses eine Modul setzt drei Prinzipien gleichzeitig um: Security by Design, Rücksicht auf die Quellen, Kostenbewusstsein.

**Nachtrag 2026-10-02 (M4 Q5):** Maßgeblich ist „nur `https`“ (M1-03 F4); `s3`
für bekannte Buckets entfällt. Der eigene Objektspeicher läuft nicht über
`gateway`, sondern über das Modul für Plattformdienste (`adr/0015`) mit festem
Endpunkt aus der Konfiguration.

**Nachtrag 2026-11-06 (M5-18, `adr/0025` §6.2):** Jede Anfrage trägt den
`User-Agent` der Instanz (`EARTHX_USER_AGENT`, beim Start geprüft), auch über
GDAL; kein Aufrufer überschreibt ihn. `Policy` kennt einen Mindestabstand je
Host (Vorgabe 0) und den Schalter `obey_robots` für `robots.txt` nach RFC 9309
(Vorgabe aus; `429`, `5xx` oder nicht erreichbar lässt den Host im Lauf ruhen).
Beides setzt der Harvester.

**Nachtrag 2026-11-16 (M5-36, `plans/m5/m5-36-grenzen-je-host.md`):** Die Grenzen je Host
stehen in der Registry (`backend/catalog/hosts.yaml`, je Host Verbindungen und optional
Abstand, für alle Instanzen zusammen), nicht im Code; `materialize` nimmt beides von dort.
`Policy.host_connections` trägt die Verbindungen je Host. Ein Prozess hat einen Zähler je
Host (`ReadSlots`), den GDAL-Leser in Fäden und Anfragen des Gateways im Event-Loop
teilen; die Zarr-Stores eines Prozesses teilen ein Gateway. Kacheln und Suche halten
keinen Abstand (G3). Das Teilbudget je Instanz für `api` und `tiler` folgt mit PR 2;
cluster-weit exakt wird es erst mit dem Egress-Proxy in M6.

**Nachtrag 2026-11-16 (M5-37, `plans/m5/m5-37-zeiger-je-host.md`):** Für `materialize`,
den Harvester und den Pyramidenbau gelten Abstand und Verbindungen je Host über alle
Instanzen: ein Zeiger je Host und ein Platz je laufender Anfrage in Postgres
(`earthx_source_host`, `earthx_source_lease`, Migration 022; Plätze mit Frist 30 s und
Herzschlag). Der Circuit Breaker oben ist dort ein Unterbrecher je Host in derselben Zeile:
nach 3 Fehlern in Folge 5 min Pause, jede weitere direkt danach doppelt so lang bis 60 min;
er schiebt den Zeiger vor, alle Instanzen warten mit. `gateway` bekommt dafür nur ein
Protokoll (`HostCoordinator`), die Fassung in Postgres liegt bei den Hüllen. Kacheln und
Suche bleiben beim Teilbudget je Instanz; Token-Bucket und Bündelung über Instanzen
bleiben offen bis M6.

**Nachtrag M5-44 (08.12.2026, `adr/0034` §12, F4):** Für Key-Hosts aus der Registry (`credential` in `hosts.yaml`) liest GDAL über `/vsis3/`, weiter über `https`; der Nachweis des Nutzers geht nur an diese Hosts, je Lesevorgang und nie bei Weiterleitung. Gebaut in M5-46.

**Nachtrag M5-46 (19.12.2026, `plans/m5/m5-46-gateway-nachweis.md`, Otto G1 = 1, G2 = 1):** Statt `/vsis3/` liest GDAL Key-Hosts über einen Opener von rasterio; jede Bereichsanfrage geht über `gateway`, das sie mit Signatur V4 nur am ersten Hop und nur ohne Query signiert (`Policy.key_hosts` aus `credential` in `hosts.yaml`). Nach jeder Weiterleitung geht die Anfrage ohne Nachweis, auch auf demselben Host; Fehler zu Key-Hosts tragen keinen Auszug der Antwort, nur den S3-Code. GDAL öffnet keine Verbindung zu Key-Hosts. Grund: `/vsis3/` folgt S3-Weiterleitungen zu jedem Host und merkt sich den Endpunkt für den Prozess. Ein gemeinsamer Bereichscache für Key-Daten (Nachtrag M5-44 zu 12.3) entfällt in M5-46.

---

## 7. Processing-Ebene

### 7.1 Das Rezept

Ein Rezept ist ein deklaratives, kanonisch serialisierbares JSON-Dokument:

```json
{
  "recipe_version": 1,
  "inputs": [
    {"dataset": "sentinel-2-l2a-zarr", "dataset_version": "2026-08",
     "items": ["S2B_..."], "assets": ["b04", "b08"], "etag": "…"}
  ],
  "aoi": {"type": "Polygon", "coordinates": []},
  "time": {"mode": "exact"},
  "steps": [
    {"op": "band_math", "params": {"expr": "(b08-b04)/(b08+b04)"}},
    {"op": "reproject", "params": {"crs": "EPSG:2056", "resolution": 10, "resampling": "bilinear"}},
    {"op": "mask", "params": {"source": "scl", "classes": [3, 8, 9, 10]}}
  ],
  "output": {"format": "cog"}
}
```

Aus diesem einen Objekt folgt:

| Funktion | Wie |
|---|---|
| Cache / Idempotenz | Hash des kanonischen Rezepts ist der Schlüssel; identische Anfrage liefert das vorhandene Ergebnis |
| Provenienz | Rezept + Softwareversionen + ETags der Eingaben werden mit dem Ergebnis gespeichert und ausgeliefert |
| Permalink | Rezept-ID in der URL stellt Ansicht und Einstellungen wieder her |
| Python-Snippet | Generator übersetzt das Rezept in Client-Code |
| Kostenschätzung | Kostenmodelle der Operatoren × Pixelzahl aus AOI und Auflösung, vor dem Start |
| Parameter übernehmen | "Werte von Datensatz X übernehmen" kopiert Schritte oder einzelne Parameter zwischen Rezepten |
| Chatbot-Sicherheit | Der Bot erzeugt Rezepte, nie Code; ausgeführt wird nur, was die Operator-Registry kennt |
| Ehrlichkeit | Jeder Schritt, der vom Original abweicht, steht im Rezept und damit in UI und Metadaten |
| Lizenzprüfung | Kombination der `license_flags` aller Eingaben wird vor Ausführung geprüft |

Das Rezept lehnt sich konzeptionell an openEO-Prozessgraphen an (benannte Prozesse mit Parametern, gerichtete Abfolge). Eine Übersetzung Rezept → openEO-Prozessgraph ist damit später machbar, ohne jetzt die volle openEO-API zu implementieren.

**Nachtrag 2026-10-02 (M4 Q8, Q11):** Der Hash des kanonischen Rezepts ist nur
intern der Cache-Schlüssel. Nach außen (URLs, Job-IDs, Permalinks) gehen nur
zufällige Kennungen, weil der Hash aus der AOI zurückrechenbar wäre. Ein
Cache-Treffer gilt nur, wenn alle Eingaben eine Fassung tragen (ETag des Assets
oder `updated` am Item); sonst wird neu gerechnet. Rezepte mit AOI gelten als
personenbezogen.

### 7.2 Operator-Registry

Jeder Operator ist eine registrierte Einheit mit:

- Name, Kategorie (bestimmt den Reiter im Processing-Panel), Beschreibung, Zitierangabe.
- **Parameter als JSON-Schema.** Daraus generiert das Frontend das Formular; daraus validiert das Backend das Rezept.
- Anwendbarkeit: benötigte Capabilities und Datentyp-Klassen (z. B. Interpolation nur bei `interpolation_allowed`).
- Ausführungsstufen, auf denen er laufen kann (7.3).
- Kostenmodell (Processing Units pro Megapixel o. ä.).
- Metadaten-Transformation: wie der Operator STAC-Felder des Ergebnisses verändert (CRS, Auflösung, Bänder, `processing:`-Felder). So stimmen die Metadaten nach jedem Schritt automatisch.

Eine neue Methode hinzuzufügen heißt: einen Operator registrieren. Kein Frontend-Code, keine neue Route. Modelle aus der Modell-Registry sind Operatoren der Stufe T3 mit Pflichtfeld Paper-Referenz und deklarierter Trainingsdomäne (Grundlage der Domain-Shift-Warnung). Polarimetrische Dekompositionen bleiben Operatoren mit Quad-Pol-Capability im isolierten Datensatz-Modul.

### 7.3 Ausführungsstufen

| Stufe | Wo | Wofür | Grenze |
|---|---|---|---|
| T0 | Browser (WebGL/WebGPU, später WASM) | Darstellung, einfache Band-Math auf Zarr mit CORS | später; nur Anzeige, kein zitierfähiges Ergebnis |
| T1 | `tiler`, synchron | alles, was pro Kachel rechenbar ist: Band-Math, Stretch, Colormap, einfache Filter | Kachelgröße, Sekundenbruchteile |
| T2 | `worker`, asynchroner Job | AOI-weite Verarbeitung: Reprojektion, Resampling, Masking, Normalisierung, Datacube, zeitliche Angleichung, zonale Statistik | AOI-Limit und Quota |
| T2L | Lokaler Runner beim Nutzer (derselbe Worker-Kern als Container oder Paket) | alles, was T2 kann; Nutzer wählt pro Job zwischen Cloud und lokal | Rechner und Bandbreite des Nutzers; Ergebnis ist selbst bezeugt (7.7) |
| T3 | Container-Job | ML- und physikalische Modelle; isoliert, ohne Netzwerk, definierte Ein-/Ausgabeordner + Manifest, optional GPU | pro Modell einmal gebauter Wrapper |
| T4 | Externe Engine | openEO-Backends, GAMMA oder andere Partner | über `ProcessingBackend`-Nahtstelle, bevorzugt openEO / OGC API Processes |

Ein Planer zerlegt ein Rezept: zusammenhängende T1-fähige Schritte werden in Tile-Parameter übersetzt (Vorschau auf der Karte), der Rest wird ein Job. Dieselbe Operator-Implementierung bedient T1 und T2, damit Vorschau und Ergebnis übereinstimmen.

**Regel für den Worker-Kern.** Der Kern, der ein Rezept ausführt, ist eine reine Funktion: Eingabe sind Rezept und aufgelöste Asset-Adressen, Ausgabe sind Dateien, Metadaten und Provenienz. Er kennt weder Datenbank noch Queue noch Objektspeicher noch interne Dienste. Queue-Anbindung, Upload und Fortschrittsmeldung sind eine dünne Hülle darum. Diese Regel gilt ab dem ersten Operator, weil sie nachträglich teuer ist; sie macht T2, T2L und T3 zu drei Hüllen um denselben Kern.

T2 technisch: Laden über xarray (odc-stac bzw. rioxarray für COG, zarr für Zarr), lazy und chunk-weise, Dask lokal im Worker. Verteiltes Dask erst, wenn einzelne Jobs einen Worker sprengen.

### 7.4 Ablauf eines Jobs

```mermaid
sequenceDiagram
  participant U as Nutzer
  participant A as api
  participant P as processing
  participant J as Job-Queue
  participant W as worker
  participant O as Objektspeicher

  U->>A: Rezept einreichen
  A->>P: validieren, Lizenz pruefen, Kosten schaetzen
  P-->>U: Schaetzung (Groesse, Dauer, Units)
  U->>A: bestaetigen
  A->>P: Hash bilden
  alt Ergebnis vorhanden
    P-->>U: vorhandenes Ergebnis
  else neu
    P->>J: Job einreihen (Prioritaet, Region, Ressourcen)
    J->>W: zuteilen
    W->>W: Eingaben lesen, Schritte ausfuehren
    W->>O: Ergebnis + Rezept + Metadaten
    W-->>A: Fortschritt als Events
    A-->>U: Status live (SSE)
  end
  U->>O: Download ueber signierte URL
```

### 7.5 Job-Orchestrierung

Anforderungen, an denen jede Lösung gemessen wird: dauerhaft (übersteht Neustarts), transaktionales Einreihen zusammen mit der Job-Zeile, Fairness pro Nutzer, Prioritäten (Free/Pro), Abbruch, Wiederholungen, Fortschritts-Events, Worker-Pools nach Region und Ressourcentyp, globale Limits pro Upstream-Host.

Empfehlung: Nahtstelle `JobRunner` definieren und mit einer **Postgres-gestützten Queue** starten (kein zusätzlicher Dienst, transaktional mit den Job-Daten; z. B. Procrastinate oder eine schlanke `SKIP LOCKED`-Implementierung). Container-Jobs (T3) laufen nach der Cloud-Migration als Kubernetes-Jobs bzw. über Argo Workflows, wie es EOPF Explorer und openEO-Referenzimplementierungen tun. Celery/Redis, Hatchet oder Temporal sind Alternativen; ein kurzer Spike mit den obigen Anforderungen entscheidet (15.2).

### 7.6 Schnittstelle nach außen

Die Job-Endpunkte folgen in Form und Vokabular **OGC API Processes** (`/processes`, `/processes/{id}/execution`, `/jobs/{id}`, `/jobs/{id}/results`). Operatoren erscheinen als Prozesse. Das kostet beim Eigenbau in FastAPI kaum Mehraufwand und macht die Plattform für Standard-Clients und Partner-Engines ansprechbar.

### 7.7 Lokale Ausführung (Runner)

Der Nutzer kann pro Job zwischen Cloud und lokal wählen. Lokal heißt: Derselbe Worker-Kern läuft als Container auf seinem Rechner, lädt die Daten direkt von den Originalquellen und schreibt das Ergebnis in einen lokalen Ordner. Das funktioniert, weil Rezepte deklarativ und die Quellen token-frei sind.

```bash
docker run --rm -v "$PWD/ergebnis:/out" ghcr.io/earthx/runner:1.4 run r_abc123
```

| Modus | Ablauf | Verbindung zur Plattform |
|---|---|---|
| Einmalbefehl mit Rezept-ID | Runner holt das Rezept über die öffentliche API, rechnet, beendet sich | nur Rezept und Asset-Auflösung |
| Offline mit Rezeptdatei | Rezept (inkl. aufgelöster Adressen) vorher heruntergeladen: `run /in/rezept.json` | keine |
| Verbunden | Runner läuft dauerhaft (`runner connect --token …`), holt Jobs ab, die in der Oberfläche auf "Lokal" gestellt wurden; meldet nur Status und Metadaten zurück | ausgehend, Runner fragt selbst nach Arbeit; keine offenen Ports |

In der Oberfläche steht neben "In der Cloud ausführen" die Option "Lokal ausführen" mit dem fertigen Befehl zum Kopieren; die Kostenschätzung zeigt beide Wege nebeneinander (Units und Dauer gegen Downloadmenge und geschätzte Rechenzeit).

Festlegungen:

- **Version festnageln.** Der Befehl enthält immer ein festes Image-Tag, nie `latest`. Das Rezept vermerkt die Runner-Version. Gleiches Rezept + gleiche Version ergibt ein reproduzierbares, mit der Cloud vergleichbares Ergebnis.
- **Provenienz ehrlich kennzeichnen.** Lokal erzeugte Ergebnisse tragen `execution: local, runner_version, self_attested: true`. Die Plattform kann sie nicht überprüfen; sie haben deshalb nicht denselben Status wie Cloud-Ergebnisse (z. B. kein Eintrag im gemeinsamen Ergebnis-Cache).
- **Images schlank halten.** Basis-Image für Standard-Operatoren (GDAL + Python, grob ein Gigabyte); Modelle als eigene Images, die bei Bedarf nachgezogen werden. GPU über `--gpus all`.
- **Cache-Volume.** Ein zweites Volume für heruntergeladene Chunks, damit Wiederholungen nicht alles neu laden.
- **Verteilung.** Container als Standardweg; zusätzlich ein pip/conda-Paket für Standard-Operatoren (niedrigere Hürde unter Windows). Auf Rechenclustern ohne Docker läuft dasselbe Image über Apptainer. Ein kleines Wrapper-Skript verkürzt den Aufruf auf `earthx run r_abc123`.
- **Anzeige des Ergebnisses.** Entweder lädt der Browser die lokale Datei direkt, oder der Runner startet einen kleinen Tile-Server auf localhost, den die Layer-Abstraktion (8.2) als weitere Quelle einbindet. Browser-Regeln für Zugriffe von einer https-Seite auf localhost sind zu testen (15.2).
- **Modelle lokal.** Gewichte lokal auszuliefern berührt deren Lizenz; pro Modell in der Registry als Flag `local_execution_allowed` führen.
- **Lizenz und Geschäftsmodell.** Lokal ist gratis und verbraucht keine Units; bezahlt wird für Bequemlichkeit und Skalierung in der Cloud. Beim lokalen Pfad bezieht der Nutzer die Daten selbst von der Quelle; ob das die offene NC-Frage für diesen Pfad entschärft, ist rechtlich zu prüfen.
- **Nebeneffekte.** Zugriffe kommen von der IP des Nutzers und entlasten das Fetch-Gateway; AOI und Ergebnis verlassen den Rechner nicht.

Abgrenzung: T0 (Browser) bleibt auf Anzeige und leichte Operatoren beschränkt, weil dort eine zweite Implementierung der Operatoren nötig wäre. T2L nutzt denselben Code wie die Cloud und liefert deshalb gleichwertige Ergebnisse.

**Nachtrag 2026-10-02 (M4 Q12):** In M4 gibt es nur den Modus „Offline mit
Rezeptdatei“. Das Image wird lokal mit festem Tag gebaut und nicht in einer
Registry veröffentlicht (das Beispiel `ghcr.io/earthx/runner` oben ist Zielbild).
Ergebnisse sind `self_attested` und kommen nie in den gemeinsamen Cache; ein
Vergleichstest Cloud gegen lokal läuft in der CI. Einmalbefehl mit Rezept-ID und
verbundener Runner folgen später (7f).

---

## 8. Erlebnis-Ebene

### 8.1 Öffentliche API (API-first)

- Drei Flächen: STAC-API (Katalog), Tiles/Statistik (Zugriff), Processes/Jobs (Processing). Dazu Konto/Quota.
- Das Frontend nutzt ausschließlich diese API. Ein TypeScript-Client wird aus dem OpenAPI-Schema generiert; was das Frontend braucht, existiert damit zwangsläufig auch für Python, QGIS und den Chatbot.
- QGIS: STAC-Endpunkt und XYZ/COG-URLs genügen für den Anfang.

### 8.2 Frontend

- Trennung von Server-Zustand (Abfragen, Cache; z. B. TanStack Query) und UI-/Kartenzustand (bestehendes `store.ts`).
- **Layer-Abstraktion** mit Quelltypen: `tiles` (vom Tiler), `client-zarr` (später zarr-layer), `footprints` (Vektor). Layer Manager, Swipe-Vergleich und Export arbeiten gegen die Abstraktion, nicht gegen einen Quelltyp.
- Processing-Panel: generiert aus den Operator-Schemas, gruppiert nach Kategorie.
- Gesamter Arbeitszustand ist als Rezept + Ansicht serialisierbar (Permalink).
- Pixel-Inspektor, Zeitreihe und Zeitleiste sind reine API-Aufrufe.

### 8.3 Chatbot

- Tool-Calling gegen die öffentliche API mit wenigen, schmalen Werkzeugen: `search_collections`, `get_collection`, `check_availability(aoi, time)`, `propose_recipe`, `estimate_cost`. Kein Werkzeug startet Jobs ohne Bestätigung des Nutzers.
- Ablauf: Rückfragen → strukturierte Filter + semantische Suche → Re-Ranking → begründete Empfehlung mit Lizenz- und Verfügbarkeitshinweis.
- Bewertungs-Set aus echten Anfragen mit erwarteten Datensätzen; läuft als Regressionstest bei jeder Änderung an Suche, Embeddings oder Prompt.
- Ein dünner **MCP-Server** über der öffentlichen API macht EarthX in externen Assistenten nutzbar; fast kein Zusatzaufwand, weil die Werkzeuge identisch sind.
- "Datensätze außerhalb der Plattform finden": Der Bot stößt einen Discovery-Lauf (Abschnitt 4) für eine vorgeschlagene Quelle an; das Ergebnis geht in die Review-Queue, nicht direkt in den Katalog.

---

## 9. Identität, Quotas, Abrechnung

- OIDC-basierter Login (selbst gehosteter Identity-Provider oder verwalteter Dienst). Das Backend prüft nur signierte Tokens und bleibt zustandslos.
- Anonyme Nutzung mit IP-basierten Limits, falls die offene Entscheidung zur Registrierungspflicht so ausfällt; die Architektur trägt beides.
- API-Keys pro Nutzer, gehasht gespeichert.
- **Processing Units** als einheitliche Verbrauchswährung (Vorbild: Kontingentmodell der Copernicus-Dienste): Kostenmodelle der Operatoren → Schätzung vor dem Job → Abbuchung nach Abschluss in einem Quota-Ledger. Freemium und spätere Bezahl-Tiers sind dann nur andere Kontingente.
- Lizenz-Flags wirken hier mit: Eingaben mit `commercial_use = false` sind für kostenpflichtige Operatoren gesperrt, bis die Rechtsfrage geklärt ist.
- *Nachtrag M6-17a (05.12.2026), `adr/0043`):* Identity-Provider ist **Keycloak** auf dem Server unter `/auth/` desselben Ursprungs, mit eigener Datenbank im vorhandenen Postgres (gebaut in M6-17a). Eigene Konten mit E-Mail und Passwort; Social-Login, SWITCH edu-ID und eduGAIN später als Anbieter in Keycloak. `api` ist **Backend for Frontend**: prüft signierte Tokens beim Login, hält danach eine eigene Sitzung in Postgres und fasst nie ein Passwort an; die Prozesse bleiben ohne Zustand (M6-17b). Registrierungspflicht nach `adr/0043` §5.1: Ansehen ohne Konto, Jobs, Permalinks und Keys mit Konto.
- *Nachtrag M6-17b (08.12.2026, `docs/plans/m6/m6-17b-konten-backend.md`):* Das Modul `identity` setzt das um: Code-Flow mit PKCE gegen Keycloak, `id_token` beim Login geprüft und verworfen, danach nur die eigene Sitzung im Cookie `__Host-earthx-session` (in der Datenbank nur ihr Hash; 14 Tage ohne Nutzung, höchstens 30). Routen unter `/account` (Login, Rücksprung, Abmelden, Konto, Export, Löschen). Rolle `operator` nur mit Eintrag in `EARTHX_OPERATORS` **und** Realm-Rolle. Freischaltung über `EARTHX_ACCESS` (`locked`, `accounts`; `public` mit M6-12 Teil B) und die Liste `EARTHX_ACCOUNTS`. Ausgehend nur `identity.idp_client` zur internen Adresse von Keycloak (I14) und `identity.mailer` zum SMTP-Relay mit zwei festen Vorlagen (I15). Eine tägliche Aufräumrunde löscht abgelaufene Sitzungen, unbestätigte und ruhende Konten (mit Vorwarnung) und holt Löschungen nach; die Löschliste wirkt auch nach einer Wiederherstellung.

---

## 10. Datenmodell (Postgres)

| Bereich | Tabellen (Auszug) | Anmerkung |
|---|---|---|
| Katalog | pgstac-Schema (Collections, Items), `dataset_embedding`, `license_catalog` | `earthx:`-Felder liegen im Collection-JSON |
| Quellen | `source`, `distribution`, `health_check` | Quelle = Konfiguration + Adapter-Typ + erlaubte Hosts |
| Discovery | `harvest_run`, `raw_record`, `record_state`, `review_item` | Rohantworten mit Inhalts-Hash |
| Virtuelle Stores | `virtual_store` | Verweis auf Icechunk-Repo im Objektspeicher, Quell-ETags |
| Processing | `operator` (gespiegelt aus Code), `recipe`, `job`, `job_event`, `result`, `runner` | `result.expires_at` steuert das Aufräumen; `job.execution_target` (cloud/local), `result.self_attested`; `runner` nur für den verbundenen Modus |
| Identität | `user`, `api_key`, `quota_ledger`, `audit_log` | getrenntes Schema, eigene DB-Rolle. *Nachtrag M6-17a (05.12.2026), `adr/0043` §11:* Teil 2 legt Konto, Sitzung, Audit-Log, Löschliste und einfache Grenzen an (M6-17b); E-Mail und Passwort liegen im IdP (Datenbank `keycloak`, eigene Rolle); `api_key` und `quota_ledger` erst in Teil 3. *Nachtrag M6-17b (08.12.2026):* Schema `identity` (Migration 051) mit `account`, `session`, `login`, `audit`, `deletion` und `notice`; nur die Rolle `earthx_identity` liest und schreibt dort, ohne Rechte außerhalb; Schlüssel der Löschliste und der Audit-Zeilen sind Hashes. *Nachtrag M5-45 (19.12.2026):* Migration 059 mit `user_key` (eine Zeile je Konto und Anbieter, Art, Chiffrat mit Nonce, Salz und Fassung des Instanzschlüssels, Status, Zeiten; kein Key, kein Hash eines Keys) und `key_attempt` (Zeitpunkte der Eingaben je Konto, eine Stunde); `audit` mit der Spalte `provider` |

Regeln: Migrationen versioniert (Alembic); jede Komponente hat eine eigene DB-Rolle mit minimalen Rechten; personenbezogene Daten (Konto, AOIs in Rezepten, Suchanfragen) sind markiert und haben Aufbewahrungsfristen; Logs enthalten keine exakten AOIs.

**Nachtrag 2026-11-10 (`adr/0026` F3, M5-22):** `dataset_embedding` trägt das Embedding als gewöhnliche Spalte, nicht als `vector` (kein pgvector in M5); dieselbe Tabelle hält Suchtext, `tsvector` und Prüfwert je Datensatz für den Volltext. Name und Spalten legt der Plan von M5-22 fest (`plans/m5/m5-22-suche-lexikalisch.md` §3.4).

**Nachtrag 2026-11-27 (`adr/0026` §14, M5-43):** Der Nachtrag vom 10.11.2026 ist überholt: Das Embedding wird mit M5-23 eine Spalte `halfvec(D)` mit HNSW-Index (pgvector ≥ 0.8.4, `adr/0026` §14 Punkt 1). Name und Spalten legt der Plan von M5-23 fest.

**Nachtrag 2026-11-27 (`adr/0026` §16, M5-23, Vorschlag):** Es gibt keine eigene Tabelle `dataset_embedding`. Das Embedding steht als `embedding halfvec(384)` mit `embedding_model` in der Suchtabelle `earthx_dataset_search` neben Suchtext und `tsvector` (Migration 039), für volle und gelistete Einträge. Eingebettet werden nur Kennung, Titel, Schlagworte, Ortsnamen und Kategorie (Teile A und B des Suchtexts), nicht die Beschreibung (`plans/m5/m5-23-vektorsuche.md` §3, F3).

**Nachtrag 2026-11-15 (`adr/0033` §14, M5-40):** `license_catalog` ist eine Datei in Git (`backend/catalog/licenses/`), in Postgres nur abgeleitet. Gelistete Einträge liegen in eigenen Tabellen neben pgstac mit Zustand, Herkunft (Regel, Lauf, Freigabedatei) und Grabstein; Name und Spalten legt der Plan von M5-40 fest (`plans/m5/m5-40-gelistete-in-postgres.md`). `review_item` wird zu Warteliste und Lauf-Stapel (M5-20).

---

## 11. Sicherheitsarchitektur

| Angriffsfläche | Maßnahme |
|---|---|
| URLs aus fremden Katalogen (SSRF) | Fetch-Gateway (6.5) als einziger Ausgang; Netzwerk-Policy verbietet anderen Prozessen direkten Internetzugang |
| Präparierte Rasterdateien | Treiber-Allowlist für GDAL, Größen- und Zeitlimits, Reader in Prozessen ohne Schreibrechte und ohne Secrets |
| Modell-Container | kein Netzwerk, nur Ein-/Ausgabeordner, Ressourcenlimits, Images signiert und gescannt |
| Lokaler Runner (umgekehrtes Vertrauen: Nutzer führt unseren Code aus) | signierte, gescannte Images mit festen Tags; läuft als Nicht-Root; nur Ausgabe- und Cache-Ordner gemountet; nur ausgehende Verbindungen; führt ausschließlich Rezepte mit bekannten Operatoren aus, nie Code von der Plattform; Token im verbundenen Modus eng begrenzt und widerrufbar |
| Chatbot | erzeugt nur Rezepte und API-Aufrufe; externe Inhalte sind als Daten markiert; Jobstart nur mit Nutzerbestätigung |
| Crawler-LLM | keine Werkzeuge, Schema-validierte Ausgabe, Review |
| Tile- und Job-Endpunkte | Rate Limits, AOI-Limits, Kostenschätzung als Schranke |
| Konten | OIDC, kurze Token-Laufzeiten, gehashte API-Keys, Audit-Log |
| Ergebnisse | signierte URLs mit kurzer Laufzeit, Ablaufdatum |
| Lieferkette | gepinnte Abhängigkeiten, automatischer Scan in der CI |

**Nachtrag M5-44 (08.12.2026, `adr/0034` §9 T2, §12):** „Reader in Prozessen ohne Secrets“ gilt für Daten mit dem Key eines Nutzers nicht: Ein Prozess hält nur die Keys der Anfragen, die er gerade bedient (Cache höchstens 60 s), Jobs mit Key laufen im eigenen Kind je Lauf; getrennte Pools und Egress-Proxy kommen mit M6.

---

## 12. Deployment, Skalierung, Beobachtbarkeit

### 12.1 Topologie

Lokal (docker compose) und Cloud sind identisch aufgebaut: `api`, `tiler`, `worker`, `harvester`, Postgres, S3-kompatibler Objektspeicher (lokal Garage, Dienst `objectstore`, `adr/0012`), optional Redis als Cache. Konfiguration nur über Umgebungsvariablen. Für die Cloud: Container-Plattform oder Kubernetes, verwaltetes Postgres, CDN vor dem Tiler.

**Nachtrag 2026-09-26 (M3-21):** Die offiziellen MinIO-Images sind seit dem
24.09.2026 nicht mehr öffentlich ziehbar; Übergang mit `bitnamilegacy/minio`
per Digest, nur CI und lokal. Ein Ersatz für MinIO wird vor M4 per Spike
neu bewertet (P23, `plans/m3/m3-dritte-quelle-und-interface.md` M3-20,
`adr/0012`).

**Nachtrag 2026-09-26 (M3-23):** Garage ersetzt MinIO in `docker-compose.yml`
und CI (`adr/0012`, angenommen); Details unter `plans/m3/m3-23-garage.md`.

**Nachtrag M6-02 (30.11.2026, `adr/0042`, Entwurf):** In Produktion läuft dieselbe Topologie auf **einem dedizierten Server** mit `docker compose` und der Überlagerung `compose.prod.yaml`: Images per Digest, Postgres im Compose mit Daten-Prüfsummen (kein verwaltetes Postgres), verwalteter S3 statt Garage (Hetzner Object Storage, `adr/0012` K7), Proxy mit TLS davor, ohne CDN und ohne Kubernetes. Skalierung in die Breite mit zustandslosen `worker` und `tiler` auf weiteren Servern, Postgres vertikal per Umzug (`adr/0042` §10).

Dieselbe compose-Topologie (`docker compose up`) ist zugleich die Grundlage für eine mögliche selbst gehostete Ausgabe für Institute oder Behörden, die Flächen und Ergebnisse nicht aus dem Haus geben dürfen. Das ist kein Ziel, aber eine Option, die die Architektur ohne Mehraufwand offen hält. Für einzelne Nutzer ist der Runner (7.7) der richtige Weg, nicht die ganze Plattform.

### 12.2 Compute folgt den Daten

`data_region` am Datensatz + Worker-Pools pro Region. Start mit einem EU-Standort. Für Copernicus-lastige Nutzung sind die Clouds, in denen die Copernicus-Daten liegen, der naheliegende Kandidat (Datennähe, EU-Standort). Für Bestände in AWS us-west-2 kann später ein zweiter Worker-Pool dort laufen; Katalog, API und Konten bleiben in der EU. Der Tiler ist wegen kurzer, zustandsloser Requests der beste Kandidat für serverloses Skalieren.

**Nachtrag 2026-10-30 (NM4-48, `adr/0022`, angenommen):** Der Rechenort ist
eine EU-Region im Raum Frankfurt; welcher Anbieter, entscheidet M6 nach der
Messung (`adr/0022` §7.6, §8). Es gibt keine exklusive Hauptquelle: Die Quellen
bleiben föderiert, und `data_region` wird ein Datenfeld der Registry mit
Startcheck gegen `asset_hosts` (`adr/0022` §7.2, F3). Grund: Fast alle Bestände
liegen schon in der EU, und nach dem Modell in `adr/0022` §3 bringt EU-Nähe den
Großteil der Zeit einer kalten Kachel. Die „Clouds, in denen die
Copernicus-Daten liegen“, sind damit kein gesetzter Kandidat mehr; CDSE dient
nur als Katalogquelle (F4). Der zweite Worker-Pool in `us-west-2` bleibt
Ausweichstufe, nur wenn die Messung es verlangt (`adr/0022` §8.4).

**Nachtrag M6-02 (30.11.2026, `adr/0042` §4.3, Entwurf):** Der Rechenort ist ein dedizierter Hetzner-Server (AX42-1) in **Falkenstein (FSN1)**, nicht in Frankfurt selbst: 5 ms zu AWS `eu-central-1`, 10 ms nach Wien, 22 ms nach Warschau (M6-01). Gemessener Nachteil gegenüber Frankfurt: +0,8 s bei kalten Kacheln aus Oregon, für EU-Quellen abgeleitet rund +0,1 s. Kein zweiter Worker-Pool in `us-west-2` (Otto, M6-01 F4 = 1).

### 12.3 Caching-Ebenen

| Ebene | Inhalt | Ort |
|---|---|---|
| HTTP/CDN | Tiles, Quicklooks, Katalogantworten | CDN / Browser |
| Anwendung | föderierte Item-Suchen, Such-IDs für Mosaike, Header-Infos von COGs | Redis oder Postgres |
| Ergebnis | Job-Ergebnisse per Rezept-Hash | Objektspeicher mit Ablaufdatum |
| Pipeline | Rohantworten der Quellen per Inhalts-Hash | Postgres |

**Nachtrag 2026-10-02 (M4 Q10, Q11):** Die Zeile „Ergebnis“ gilt nur für
Eingaben mit Fassung (ETag oder `updated`); lokal erzeugte Ergebnisse kommen nie
hinein. Ablauffrist: 7 Tage als Startwert, auch für gespeicherte Rezepte,
belegt durch einen Test des Ablaufs (`adr/0012` §9 Punkt 5).

**Nachtrag 14.11.2026 (M5-30b, `adr/0032` §5.2, §5.3, §10.2):** Zwei Änderungen an der Tabelle. Die Zeile „Anwendung“ trägt statt „Such-IDs für Mosaike“ die **Auswahl-IDs** der Mosaike (Postgres, Inhalts-Hash, 7 Tage, `410` und neu anlegen). Neu die Zeile **Übersicht**: Kacheln der Übersichtspyramide von GLO-30 und WorldCover im Objektspeicher unter `overviews/{dataset}/{fassung}/{z}/{x}/{y}.tif`, die Fassung im Pfad, Ablauf 30 Tage ab `checked-at` und nur verlängert, wenn eine Prüfung die Fassung der Quelle bestätigt hat (Auslegung von Prinzip 1), Prototyp-Quellen 7 Tage ohne Verlängerung; als Sicherung eine Regel von 31 Tagen am Bucket. Anders als die Zeile „Ergebnis“ hat die Übersicht keinen Nutzer und kein Rezept: sie ist ein Zwischenprodukt für die Anzeige.

**Nachtrag M5-44 (08.12.2026, `adr/0034` §7.2, F6):** Für Daten mit dem Key eines Nutzers: nach außen jede Antwort `private, no-store`; Ergebnis-Cache je Nutzer, Lesepuffer im Prozess gemeinsam hinter der Prüfung des Keys; keine Pyramide aus Nutzer-Keys.

### 12.4 Beobachtbarkeit

OpenTelemetry-Traces über `api → tiler/worker → gateway → Quelle`; Metriken: Latenz und Fehlerquote pro Upstream-Host, Cache-Trefferquoten, Queue-Länge und Wartezeit, Units pro Nutzer, Harvest-Durchsatz, Anteil `stale`/`broken`. Lasttests mit simulierten gleichzeitigen Nutzern vor der Migration; das erwartbar erste Limit sind die Quellen, nicht die eigenen Server.

---

## 13. Abbildung auf den bestehenden Code

| Bestehend / entschieden | Rolle in der Zielarchitektur |
|---|---|
| Prototyp gesamt (historisch) | Entfernt (`adr/0008-prototyp-entfernen.md`, 2026-09-22): 17 von 21 Funktionen liefen bereits token-frei in `earthx`, die restlichen vier sind durch eigene Entscheidungen verschoben oder ersatzlos gelöst. Referenz bleibt der Tag `prototype-biomass`, nicht mehr der Arbeitsbaum |
| `cog.py` | erster Reader in `readers` |
| `zarr_reader.py` (neu) | zweiter Reader; später auch für virtuelle Stores |
| `datasets.py` / `DatasetConfig` mit `format` | Keim des Katalogs: wird zu kuratierten YAML-Definitionen, die nach pgstac geladen werden; `format` bleibt der Reader-Dispatch |
| `stac.py` | Vorlage für den ersten Adapter (Fähigkeiten Suche + Zugriffsauflösung), neu gegen eine token-freie STAC-Quelle |
| `auth.py` (Bearer aus `.env`) | wird **nicht** übernommen: kein Token in der Zielarchitektur, nicht generalisieren |
| `store.py` | auf Zustand im Prozessspeicher prüfen; Kandidat für Ersatz durch Cache/DB |
| `/api/coverage` | Vorlage für die Pflicht-Footprints aller Datensätze |
| `decomp.py` | Operator mit Quad-Pol-Capability im isolierten Datensatz-Modul; nie generalisiert. Ruht mit synthetischen Tests, bis eine token-freie Quelle für komplexe Quad-Pol-Daten gefunden ist |
| `ControlPanel.tsx`, `store.ts` | Generalisierung wie entschieden; Processing-Teil später aus Operator-Schemas generiert |
| Funktionen und Designentscheidungen des Prototyps | AOI-Auswahl, Quicklook-Overlays mit Zeitleiste, Auswahl-/Bestätigungsablauf, AOI-Zuschnitt über partielle COG-Reads, zweistufige Anzeige, Stitching, Coverage Map, LRU-Disk-Cache, dunkles Kartendesign mit Theme-Umschalter, polarimetrische Auswertung — werden auf token-freie Datensätze übertragen (ENTSCHEIDUNGEN §2) |

Vorgehen nach dem Strangler-Muster: Neues entsteht neben dem Bestehenden hinter denselben Routen-Präfixen. Bestehender Code darf dabei umgebaut, verschoben und umbenannt werden. Der Prototyp selbst ist entfernt, sobald seine Funktionen token-frei liefen (`adr/0008-prototyp-entfernen.md`); als Referenz bleibt der Tag `prototype-biomass`.

**Nachtrag M5-44 (08.12.2026, `adr/0034` §12):** `auth.py` bleibt ausgeschlossen; Keys der Nutzer kommen nach `adr/0034` neu, nicht aus dem Prototyp.

---

## 14. Vor der Umsetzung am Code zu prüfen

1. Wo hält der Prototyp Zustand im Speicher oder Dateisystem?
2. Funktions- und Design-Inventar: Welche Funktionen und Designentscheidungen gibt es, wie sind sie gelöst, was ist BIOMASS-spezifisch, was ist übertragbar? (M0 Schritt 3)
3. Wie stark sind die rio-tiler-Aufrufe mit datensatzspezifischer Logik verwoben; lässt sich TiTiler daneben einhängen?
4. Gehen ausgehende Requests heute durch eine gemeinsame Stelle (Ansatzpunkt für das Fetch-Gateway)?
5. Sendet der EOPF-Zarr-Dienst CORS-Header (Voraussetzung für T0 später)?

---

## 15. Umsetzungsreihenfolge und offene Entscheidungen

### 15.1 Architektur-Inkremente (jeweils ein durchgehender vertikaler Schnitt)

| # | Inkrement | Beweist |
|---|---|---|
| 1 | Gerüst: compose-Topologie, Modulgrenzen mit Importprüfung, Fetch-Gateway, pgstac mit dem ersten token-freien Datensatz, STAC-API nach außen | Fundament trägt |
| 2 | Zweites Format: Zarr-Reader mit EOPF-Beispieldaten, Tiler-Endpunkte auf TiTiler-Basis | Quelle ≠ Format |
| 3 | Erste Nicht-STAC-Quelle (statischer Bucket oder Zenodo) mit materialisierten Items | Adapter-Nahtstellen; danach Interface-Reflexion |
| 4 | Rezept + Operator-Registry + zwei bis drei Operatoren auf T1 und T2, Worker-Kern als reine Funktion, Job-Queue, Cache per Hash, Provenienz, Kostenschätzung; lokaler Runner als Einmalbefehl (fällt fast nebenbei ab) | Processing-Kern; Cloud und lokal liefern dasselbe Ergebnis |
| 5 | Discovery-Trichter Stufen 0 und 1 für Collections, Verify, Dedupe, Git-basierter Review, Health-Checks, Hybrid-Suche | der "Crawler" |
| 6 | Identität, Quotas, Cloud-Migration, CDN, Lasttest | Mehrnutzerbetrieb |
| 7 | Chatbot + MCP, Discovery-Stufen 2 und 3, virtuelle Zarr-Stores, Container-Modelle, externe Engines, verbundener Runner mit Auswahl in der Oberfläche, Rendering im Browser | Ausbau |

**Nachtrag 2026-10-02 (M4 Q6):** Die ersten Operatoren in Inkrement 4 sind
Band-Math (T1 und T2) und Reprojektion/Resampling (T2); Masking und
Normalisierung folgen je als eigene Aufgabe (`plans/m4/m4-processing-kern.md`).

### 15.2 Spikes (kurz, zeitlich begrenzt, mit klarer Frage)

| Spike | Frage |
|---|---|
| TiTiler-Basis | Lässt sich die TiTiler-Basis für die generischen Tile-Endpunkte einhängen? |
| Föderierte Item-Suche | Latenz und Limits realer Upstream-STAC-APIs; welcher Cache-TTL ist vertretbar? |
| Job-Queue | Erfüllt eine Postgres-Queue die Anforderungen aus 7.5, inklusive Fairness und Fortschritts-Events? |
| VirtualiZarr + Icechunk | Funktioniert ein virtueller Store über ein reales NetCDF- oder TIFF-Archiv einer Kandidatenquelle, anonym und performant? |
| EODAG | Spart EODAG als Bibliothek Adapter-Arbeit für token-freie Anbieter, oder dominiert der Konfigurationsaufwand? Beantwortet mit `adr/0011` §9: nicht als Bibliothek, weil es am `gateway` vorbei holt |
| Lokaler Runner | Liefert derselbe Kern lokal und in der Cloud bitgleiche (oder innerhalb definierter Toleranz gleiche) Ergebnisse? Erlauben gängige Browser den Zugriff von der https-Oberfläche auf einen Tile-Server auf localhost? |
| Hybrid-Suche | Reicht pgvector + Volltext mit RRF auf einem Testkatalog für die Bewertungs-Anfragen? |

### 15.3 Offene Architekturentscheidungen

| Thema | Empfehlung |
|---|---|
| Cloud-Anbieter | erst nach Inkrement 4 entscheiden; Kriterien: Datennähe, Egress, EU/CH, kein Lock-in |
| Cloud-Anbieter — *Nachtrag M6-02 (30.11.2026)* | **entschieden** (Otto, 30.11.2026; `adr/0042`): Hetzner Dedicated AX42-1 in FSN1 mit Hetzner Object Storage in FSN1, Sicherung bei Scaleway; Identity-Provider bleibt offen bis M6-15 |
| Identity-Provider | selbst gehostet vs. verwaltet; nach Datenschutz- und Betriebsaufwand. *Nachtrag M6-17a (05.12.2026):* **entschieden** (Otto, `adr/0043` I1 = 1): Keycloak selbst gehostet; im Betrieb seit M6-17a, Konten mit M6-17b |
| Volle openEO-API anbieten | erst, wenn ein Partner oder Nutzer sie verlangt; Rezept bleibt übersetzbar |
| Redis ja/nein | erst einführen, wenn Postgres als Cache messbar nicht reicht |
| Kartenbibliothek | MapLibre bleibt; GeoZarr-Rendering ist derzeit in OpenLayers weiter, zarr-layer deckt MapLibre ab |

---

## 16. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Junge Bausteine (zarr-layer vor 1.0, async-geotiff neu, GeoZarr-Spezifikation in Bewegung, stac-fastapi-eodag nicht produktionsreif) | Nur hinter eigenen Nahtstellen einsetzen; Kernpfad auf reifen Bausteinen (pgstac, stac-fastapi, rio-tiler/TiTiler, xarray/zarr) |
| Quellen drosseln oder sperren bei vielen Nutzern | Fetch-Gateway mit Limits pro Host, Caching, Bündelung; Kontakt zu Betreibern, eigener User-Agent |
| Föderierte Suche ist so langsam wie die langsamste Quelle | Timeouts pro Quelle, Teilergebnisse mit Kennzeichnung, Cache, für kritische Quellen Items doch materialisieren — für die gemischte Suche umgesetzt (M3-13, 10 s je Quelle, `incomplete_collections`) |
| Fehlende CORS-Header verhindern Rendering im Browser | T0 ist Option, nie Voraussetzung; Tiler bleibt der Standardweg |
| Überarchitektur für ein kleines Team | Modularer Monolith, eine Datenbank, Git als Review-Queue, Standards nur in der Form übernehmen, nicht in voller Breite implementieren |
| Interface wird STAC-förmig | Nicht-STAC-Quelle in Inkrement 3, vor der Interface-Reflexion |
| Lokale und Cloud-Ergebnisse weichen voneinander ab (Bibliotheksversionen, Hardware) | ein Image für beide Wege, feste Tags, Vergleichstest in der CI mit Toleranzgrenzen; lokale Ergebnisse als selbst bezeugt kennzeichnen |
| Supportaufwand durch lokale Installationen (Docker, Windows, Cluster) | Container als einziger voll unterstützter Weg; pip-Paket und Apptainer als dokumentierte, aber nachrangige Wege |
| Lizenzrechtliche Fehleinschätzung | Flags maschinenlesbar, Review-Pflicht bei Lizenzänderung, Rechtsrat für NC + Bezahlfunktionen |

---

## 17. Quellen der Recherche

- eoAPI, Dienste und Aufbau: https://eoapi.dev/services/ · https://developmentseed.org/blog/2024-05-02-eoapi-building-blocks/
- EOEPCA+ Data Access und Processing: https://eoepca.readthedocs.io/projects/data-access/en/latest/design/overview/ · https://eoepca.readthedocs.io/projects/processing/en/latest/ · https://eoepca.readthedocs.io/projects/architecture/en/devel/reference-architecture/processing-BB/
- Föderierte STAC-Collection-Suche (MAAP), STAC Atlas: https://developmentseed.org/blog/2026-07-30-stac-discovery/
- EODAG und stac-fastapi-eodag: https://github.com/CS-SI/eodag · https://github.com/CS-SI/stac-fastapi-eodag
- stac-geoparquet und rustac: https://developmentseed.org/blog/2025-05-07-stac-geoparquet · https://github.com/stac-utils/rustac
- EOPF Sentinel Zarr Explorer, TiTiler-EOPF, GeoZarr: https://developmentseed.org/blog/2026-02-13-eopf-explorer-launch/ · https://eox.at/2026/02/visualizing-geozarr/ · https://github.com/EOPF-Explorer
- VirtualiZarr, Icechunk, virtuelle TIFFs: https://virtualizarr.readthedocs.io/ · https://icechunk.io/en/latest/guides/virtual/ · https://pypi.org/project/virtual-tiff/ · https://cloudnativegeo.org/blog/2026/08/virtual-icechunk-multiscale/
- zarr-layer und Vergleich der Browser-Renderer: https://carbonplan.org/blog/zarr-layer-maps · https://developmentseed.org/datacube-guide/latest/visualization/client-side-comparison.html
- async-geotiff / obstore: https://developmentseed.org/async-geotiff/latest/blog/2026/02/03/introducing-async-geotiff/
- openEO auf FastAPI/Dask/Argo: https://github.com/eodcgmbh/openeo-argoworkflows
- Crawler-Extraktion, deterministisch vs. LLM: https://docs.crawl4ai.com/extraction/no-llm-strategies/ · https://docs.crawl4ai.com/extraction/llm-strategies/
- Eingebettete Datensatz-Metadaten (JSON-LD, Croissant, Signposting, OAI-PMH): https://guides.dataverse.org/en/latest/admin/discoverability.html
- Copernicus Data Space, Datenstandort und Kontingente: https://dataspace.copernicus.eu/ecosystem · https://www.esri.com/arcgis-blog/products/arcgis-pro/imagery/explore-the-copernicus-data-space-ecosystem-with-arcgis-pro
- Geospatial-MCP-Server: https://sparkgeo.com/blog/geospatial-mcp-servers-mapped-and-categorized/
