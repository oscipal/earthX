# A12 — Anzeige-Einträge in der Suche

- **Aufgabe:** Auftrag von Otto vom 02.12.2026: Einträge der Stufe „Anzeige“ sollen über die normale Suche genauso
  auffindbar sein wie die anderen Datensätze. Das heißt: mit AOI und, wo es einen gibt, mit Zeitraum, als Treffer in
  der Ergebnisliste und mit einer Ansicht, die auf die AOI zugeschnitten ist. Zuerst die Kartendienste (`map-wms`,
  `map-wmts`), später die Vektoren aus A4 und A4b. Processing gibt es dafür nicht.
- **Nummer:** A12. `adr/0039` §10.2 vergibt A0 bis A11, A2a und A3b, der Projektplan (§4, Block nach M5) dazu A4b. Die
  nächste freie Nummer ist A12. Kein offener PR nutzt sie (offen sind #482 und #487 zu A4 sowie die M6-PRs).
- **Status:** **Angenommen** von Otto am 02.12.2026 (#497): F1–F5 und F8 jeweils Option 1 (Empfehlung). **F6 = 2:** bei
  K5 kein Zuschnitt; das Bild bleibt ganz, der Umriss der AOI liegt darüber. **F7 = 1:** „Map images“ blättert in
  Seiten statt zu scrollen; die scrollende Liste der Szenen bleibt unberührt und kommt als eigener Punkt ins Backlog.
  Ottos Prüflauf `a12-verteilung` vom 02.12.2026 ist in §2.5a ausgewertet. Nach den echten Zahlen hat sich die
  Ablage der Suchfläche geändert (§2.5a, §2.6): A12a bekommt eine Spalte `search_extent` statt eines Index auf
  `bounds`. Antworten in §10, Folgen in §12. **A12e** (Ottos Test vom 02.12.2026, §10d) ersetzt A12d; Ottos Antworten vom 03.12.2026 und das Ergebnis des Prüflaufs `a12e-links` in §10d.4 und §10d.5.
- **Autonomiestufe dieses Plans:** C, nur Dokumente. Geändert werden nur dieser Plan und eine Zeile im
  Entscheidungslog. Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Migrationen, Registry, Fixtures,
  Backlog, `adr/0039`, der Leitfaden, `.github/`, `.claude/` und `CLAUDE.md`. Die Aufgaben in §8 sind Stufe B.
- **Grundlage:** `ENTSCHEIDUNGEN_2026-09-18.md` §2 (AOI-Zuschnitt, „anklicken, auswählen, bestätigen“), §4;
  `KLAERUNGEN.md` B8, B9, B11 (Nachtrag 29.11.2026), B13 (Nachtrag 29.11.2026); `adr/0005` Regeln I, III und V;
  `adr/0021` §2, §7; `adr/0026` §4.4, §4.5, §7, §14, §15; `adr/0033` §5; `adr/0039` §3, §4.2, §4.3, §7.2, §8.4, §10.2;
  `docs/ui/leitfaden.md` §1, §2, §4, §7, §9; `projektplan.md` §1.2, §3.2, §4 (Block nach M5); die Pläne A1, A3 und A4
  (`docs/plans/anzeige/a1-stufe-anzeige.md`, `a3-kartendienste.md`, `a4-vektor.md` auf dem Branch von #487).
- **Keine Quelle abgerufen** (`adr/0002`). Gemessen wurde nur gegen synthetische Zeilen in einer Wegwerf-Datenbank.

---

## Methode und Belegstufen

Die Belegstufen sind dieselben wie in `adr/0039`:

- **M:** in dieser Sitzung gemessen; das Verfahren steht im Text.
- **P:** am Primärdokument gelesen. Code und Dokumente im Repo werden mit Pfad und Zeile genannt.
- **P\*:** Primärseite über einen Hilfsagenten gelesen, sinngemäß wiedergegeben.
- **S:** nur ein Suchtreffer oder eine Zusammenfassung; der Wortlaut ist nicht geprüft.
- **A:** eigene Ableitung. Das ist ein Argument, kein Beleg.

**Messung [M], 02.12.2026:**

- **Umgebung:** Postgres 16 mit PostGIS 3.4.2 in der Cloud-Sitzung, 4 Kerne, 15 GB RAM. Die Wegwerf-Datenbank
  `a12_bench` hat nur die Migrationen 021 und 042. Gemessen wurde mit `max_parallel_workers_per_gather = 0`. Es
  liefen sechs Durchgänge je Abfrage; der erste wurde verworfen, angegeben ist der Median der übrigen fünf.
- **Daten:** 10⁶ synthetische Einträge, alle `published`, im Raum 5,9–17,2° O und 45,8–55,1° N:
  - 50 % mit einer Ausdehnung von 0,02–0,2° (Gemeinde), 35 % mit 0,5–3° (Region), 15 % mit 5–10° (Staat);
  - 20 % als Polygon mit 48 Ecken, der Rest als Rechteck;
  - 30 % ohne Zeitraum und 20 % mit offenem Ende.
  - Je Eintrag gibt es einen Block `map_wms`, `bounds` ist die Hülle des Fußabdrucks. Sichtbar sind 10⁵ Blöcke, im
    zweiten Szenario 10⁶.
- **Die Verteilung ist mit Absicht ungünstig [A]:** Jeder Ausschnitt trifft alle Einträge der Klasse „Staat“, die ihn
  überdecken. Wie die Ausdehnungen in Ottos Bestand verteilt sind, misst der Prüflauf in §9.
- **AOIs:** klein (0,12° × 0,08°, eine Stadt), mittel (2° × 1,5°, ein Bundesland), groß (9° × 8°, Deutschland).
- **Was nicht gemessen ist:** der Weg durch `api` und das Frontend, also Netz, JSON und Darstellung. Gemessen ist nur
  die Datenbank.
- Die Wegwerf-Datenbank wird nach der Sitzung gelöscht. Das Erzeugungsskript steht in Anhang A.

---

## 0. Kurzfassung

1. **Stand heute [P]:**
   - `POST /stac/search` kennt keine gelisteten Einträge. Nennt eine Anfrage einen in `collections`, antwortet sie mit
     `400` (`backend/earthx/api/federating_client.py:1021-1024`).
   - Ein Kartenbild kommt heute nur über „Show on map“ im Data catalogue auf die Karte, ohne AOI und ohne Zuschnitt
     (`frontend/src/mapImage.ts:46-81`: `restore.aoi: null`, `cropToAoi: false`).
   - Die Collection Search des Data catalogue filtert gelistete Einträge schon nach Fläche und Zeitraum
     (`backend/earthx/catalog/listed_search.py:85-106`).
   - Der Browser kann Rasterkacheln schon auf die AOI zuschneiden (`frontend/src/aoiClip.ts`). Die Ebene „Map image“
     nutzt das nur nicht.
2. **Wie die Einträge in die Suche kommen (§2, F1, F2):**
   - **Beides:** ein Eintrag „Map images“ in „Search and area“, der alle sichtbaren Kartenbilder in der AOI sucht
     (gemischte Treffer), und einzelne Anzeige-Einträge, die man mit „Add“ aufnimmt.
   - **Schnittstelle:** die vorhandene Collection Search mit einem neuen Filter `display`. Es gibt keine virtuelle
     Collection in `/stac/search`: Ein STAC-Item ohne Zeit ist nicht zulässig, und die Trefferliste gruppiert nach
     Zeitschritten.
3. **Rangfolge und Leistung (§2.4–§2.6, F3) [M]:**
   - **Rangfolge:** nach Passgenauigkeit (Überlappung von Ausdehnung und AOI im Verhältnis zur größeren der beiden
     Flächen), bei Gleichstand nach Titel und Kennung. Ohne AOI nach Titel.
   - **Index:** Ein Teil-Index GiST für die sichtbaren Blöcke senkt die Zeit bei 10⁵ sichtbaren Blöcken von 0,5–1,5 s
     auf 34–136 ms für Stadt und Land (Rang eingeschlossen; synthetisch). Für Deutschland (76 643 Treffer) sind es
     0,5–0,8 s.
   - **Auf Ottos Bestand** (02.12.2026, 1 050 sichtbare Blöcke) braucht die Abfrage ohne neuen Index 4–19 ms und hat
     höchstens 763 Treffer (§2.5a). Index und Grenze sind für das Wachstum da, nicht für heute. Der Index liegt auf
     einer neuen Spalte `search_extent` (Fußabdruck, sonst Ausdehnung der Quelle), weil `bounds` immer die
     Ausdehnung aus den Capabilities ist (§2.6).
   - **Bei 10⁶ sichtbaren Blöcken** kostet der Rang über alle Treffer 0,4–4 s. Deshalb wird ab 10 000 Treffern nach
     Titel geordnet (F3).
4. **Zeitraum (§3, F4):**
   - Es gilt der Zeitraum des Eintrags aus dem Katalog (`time_span`), wie im Data catalogue. Ein Eintrag ohne Zeitraum
     bleibt in den Treffern; die Antwort nennt ihn als einen, für den der Filter nicht galt.
   - Die TIME-Dimension eines WMS wird erst gezählt und kommt bei Bedarf in eine eigene Aufgabe.
5. **Zuschnitt (§4, F5, F6):**
   - **Im Browser** mit dem vorhandenen Protokoll `earthx-clip`. Die Kachelroute bleibt unverändert, die AOI geht nie
     über das Netz, und für den Server entstehen weder Kosten je Kachel noch ein Cache je AOI.
   - **Bei K5 (F6 = 2) kein Zuschnitt:** Das Bild bleibt ganz, der Umriss der AOI liegt darüber.
   - Eine Maske auf dem Server würde jede Kachel neu kodieren, einen Cache je AOI verlangen und das Bild verändern. Bei
     K5 ist das keine Option (`display_unmodified`).
6. **Zeile und Ansicht (§5, F7):**
   - **Die Zeile zeigt:** Titel, Herausgeber, die Marke „Map image“, einen Zeitraum, sofern es einen gibt, ein Auge und
     ein Kästchen zur Auswahl.
   - **Nach „Add to layers“** entsteht eine Ebene „Map image“, die auf die AOI zugeschnitten ist. Sie hat Legende und
     Attribution der Quelle.
   - **Es fehlt mit Absicht:** Process, Download, Werte per Klick, Darstellung, Vorschaubild und Zeitleiste.
7. **Vektoren (§6, F8):** Sie kommen später als eigene Aufgabe A12c, wenn A4 PR 2 (#487) und A4b gemergt sind. Die
   Schnittstelle aus A12a nimmt sie dann ohne Umbau auf.
8. **Schnitt (§8):**
   - **A12a**, Backend: Filter, Rang, Index, eine Migration, ein PR.
   - **A12b**, Frontend: „Map images“ in „Search and area“, Trefferabschnitt und Ebene mit Zuschnitt, zwei PRs.
   - **A12c**, Vektoren: später, ein PR.
   - **TIME** nur nach der Zählung.

---

## 1. Befund im Code [P]

| Stelle | Heute | Folge für A12 |
|---|---|---|
| `POST /stac/search` | verzweigt je Collection (`adr/0005` Regel I) und liest nur pgstac und die Registry. Ein gelisteter Eintrag in `collections` gibt `400` „a catalogue entry without items“ (`api/federating_client.py:1021-1024`). Die Seitengröße ist höchstens 100 (`adapters/federated_search.py:54-55`). Eine gemischte Suche fächert sich auf die Quellen auf und verteilt das `limit` (`federating_client.py:1438-1590`, `api/mixed_search.py:62-69`) | Ein Anzeige-Eintrag hat keine Items. Ihn hier einzuhängen hieße, Items zu erfinden (§2.2) |
| Collection Search (`api/collection_search.py`) | `POST /stac/collections` mit `intersects`, `datetime`, `region`, `entry` (`full`/`listed`, Zeile 72), `limit` und Keyset-`token`. Die AOI steht nur im Body (`adr/0026` §4.5). Ohne Text gilt die Ordnung des Katalogs, eine Seite hat 100 Einträge, höchstens 1 000 (Zeilen 66-68). `numberMatched` ist genau bis 10 000 (Zeile 70) | Hier fehlt nur ein Filter „hat einen sichtbaren Anzeige-Block“, dazu Rang und Index (§2.3) |
| Filter gelisteter Einträge (`catalog/listed_search.py:85-106`) | Fläche: `footprint && … AND ST_Intersects(…)`. Zeitraum: `time_span IS NULL OR time_span && …`. Ein Eintrag ohne Zeitraum bleibt drin und wird als einer genannt, für den der Filter nicht galt (Zeile 100). Die Seite steht in der Ordnung `sort_title, dataset_id` | Diese Regel gilt auch für die Anzeige (§3) |
| Index der Einträge (`catalog/migrations/021_listed_entry.sql:97-100`) | GiST auf `footprint` und `time_span`, jeweils partiell `WHERE state = 'published'` | trifft alle veröffentlichten Einträge, nicht nur die mit Bild (§2.5) |
| Anzeige-Block (`042_listed_display.sql`) | `kind`, `bounds` (Polygon), `min_zoom`, `max_zoom`, `tier`, `state`, `approved_on`, `attribution`, `legend`. **Keine Zeitspalte, kein Index außer dem Primärschlüssel** | Neuer Teil-Index (§2.5). Eine TIME-Dimension gibt es nicht (§3) |
| Ausdehnung des Blocks (A3, Entscheidung 2 vom 30.11.2026) | Die Ausdehnung aus den Capabilities gilt nur, wenn der Fußabdruck aus CKAN fehlt | Ein Eintrag ohne eigenen Fußabdruck (`extent_basis` `publisher`, `catalog` oder `none`, `032_listing_approval.sql:48`) hat trotzdem `bounds` im Block (F2) |
| `earthx:display` im Dokument (`catalog/display_store.py:23-35`) | `kind`, `tier`, `attribution`, `legend`, `bounds`, `min_zoom`, `max_zoom`, nur bei `display_visible`. Nie `endpoint` oder `layer` | Reicht für Zeile und Ebene. Die Adresse bleibt beim Server (B8) |
| Kachelroute (`api/map_image_route.py:171`, `:182`) | `GET /listed/{id}/map/{z}/{x}/{y}` und `…/legend`, ohne AOI-Parameter. Außerhalb der Ausdehnung oder der Zoomstufen antwortet sie `204` ohne Anfrage an die Quelle (`access/map_images.py:75-84`). `Cache-Control` ist höchstens so lang wie bei der Quelle, höchstens 24 h (`access/map_images.py:21-22`) | bleibt unverändert (§4) |
| Search panel | `DatasetPicker` zeigt nur Datensätze in „Search and area“ (`components/ControlPanel.tsx:341-400`). „Search“ verlangt Datensatz, Auswahl und AOI (`ControlPanel.tsx:628`). `runSearch` sendet `collections`, `intersects`/`bbox`, `datetime` und `query_by_collection` an `/stac/search` (`store.ts:3754-3831`). Es werden höchstens 300 Treffer geladen (`store.ts:123`) | Der Anzeige-Weg braucht dort einen zweiten Aufruf (§2.3) |
| Trefferliste (`components/ResultsPanel.tsx`) | Ein Abschnitt je Datensatz (`DatasetDropdown`, Zeilen 199-213). Gruppen nach Zeitschritt („Scenes by time step“, Zeile 370). Eine Zeile hat Kästchen, Vorschaubild, Uhrzeit und Kennung der Szene (Zeilen 23-74). Die Liste scrollt (`index.css:1593-1602`, `overflow-y: auto`) | Für ein Kartenbild passen weder Uhrzeit noch Vorschaubild noch Zeitschritt (§5). Zum Scrollen siehe F7 |
| Kartenbild als Ebene (`mapImage.ts:46-81`, `store.ts:2548-2558`) | Rasterquelle `…/listed/{id}/map/{z}/{x}/{y}`, Attribution, Legende als Bild, Marke „Map image“ (`components/LayerManager.tsx:209`). Process und Download sind leere Plätze (`LayerManager.tsx:235`) | Dieselbe Ebene, aber mit AOI und Zuschnitt (§4) |
| Zuschnitt im Browser (`aoiClip.ts:1-14`, `:178-219`) | Ein eigenes Kachelprotokoll `earthx-clip://`: Kacheln außerhalb der Hülle der AOI werden ohne Abruf zu einem durchsichtigen Pixel, die übrigen werden mit Canvas und `clip` (even-odd) maskiert. Das Bild wird nicht neu kodiert. Die AOI liegt nur im Speicher des Browsers (WeakMap) und geht nie in eine URL. Angewandt wird es über `cropToAoi` (`mapLayers.ts:1245-1246`, `:673`, `:953`, `:962`) | Wiederverwendbar für das Kartenbild (§4) |

## 2. Wie Anzeige-Einträge in die Suche kommen (Frage 1)

### 2.1 Was „genauso wie die anderen Datensätze“ heißt [A]

Ein voller Datensatz läuft heute so durch die Suche:

1. Er kommt mit „Add“ aus dem Data catalogue in „Search and area“.
2. Dort wird er gewählt.
3. Mit AOI und Datum liefert „Search“ seine Szenen als Treffer in einem eigenen Abschnitt.
4. Die Auswahl kommt mit „Add to layers“ auf die Karte, zugeschnitten mit `cropToAoi`.

Für ein Kartenbild ist der Eintrag selbst der Treffer: Es hat keine Szenen, sondern genau ein Bild. Daraus folgen zwei
Lesarten von Ottos Wunsch:

| | Weg | Was der Nutzer tut | Was er bekommt |
|---|---|---|---|
| E-a | **eigene Datensätze in der Auswahl** | einen bekannten Anzeige-Eintrag mit „Add“ aufnehmen, wählen, suchen | einen Abschnitt mit einem Treffer, wenn die AOI den Eintrag schneidet und der Zeitraum passt |
| E-b | **gemischte Treffer** | den festen Eintrag „Map images“ in „Search and area“ wählen, suchen | einen Abschnitt „Map images“ mit allen sichtbaren Kartenbildern in der AOI, gerankt und seitenweise |
| E-c | **beides** | wie E-a und E-b, dieselbe Schnittstelle | einen Abschnitt „Map images“ mit den gemischten Treffern, dazu je einzeln aufgenommenem Eintrag eine Zeile in diesem Abschnitt |

**Bewertung [A]:**

- **E-a allein** findet nichts, was der Nutzer nicht schon kennt. Zum Entdecken gibt es heute den Data catalogue mit
  „Filter by search panel“ (Leitfaden §2). Für über 15 000 Kartendienste trägt das nicht als „Suche“.
- **E-b allein** findet alles in der AOI. Wer einen bestimmten Dienst immer wieder braucht, muss ihn darin aber jedes
  Mal neu finden.
- **E-c** kostet kaum mehr als E-b: Die Schnittstelle ist dieselbe, nur mit einer Liste von Kennungen. Im Frontend
  kommt die „Add“-Aktion für Anzeige-Einträge dazu.

**Empfehlung: E-c (F1), gebaut in der Reihenfolge E-b, dann E-a**, beide in A12b.

### 2.2 Schnittstelle

| | Option | Bewertung |
|---|---|---|
| S-a | **Collection Search mit Filter `display`** (`POST /stac/collections`, z. B. `"display": ["map"]`) | Die AOI-, Zeit- und Regionsfilter (`listed_search.py`), die Keyset-Seiten, `numberMatched` bis 10 000 und die Regel „AOI nur im Body“ gibt es schon (`adr/0026` §4.5). Ein Treffer ist eine Collection mit `earthx:display` (A1 §3), also genau das, was „Show on map“ heute liest. Fremde Clients (QGIS, Python) bekommen den Filter mit (Prinzip 6) |
| S-b | **virtuelle Collection in `/stac/search`** (z. B. `earthx-map-images`), jeder Eintrag ein STAC-Item | STAC verlangt bei einem Item `datetime` oder `start_datetime`/`end_datetime` [A, Item-Spezifikation; nicht neu gelesen]. 30 % der synthetischen und sehr viele echte Einträge haben keinen Zeitraum. Dazu: Die Seitenmarke der gemischten Suche verteilt das `limit` auf die Quellen (`adr/0005` Nachtrag M3-13), die Trefferliste gruppiert nach Zeitschritt (`grouping.ts:69-85`), und Regel I verzweigt an echten Collections. Das wären drei Sonderfälle in einem Pfad, der für Szenen gebaut ist |
| S-c | eigene Route `POST /listed/display/search` | Freie Form, aber eine zweite Fassung derselben Filter, ohne STAC und ohne Nutzen für fremde Clients |

**Empfehlung S-a (F1).**

- Der Filter heißt `display` und nimmt eine Liste von Arten: `map` für `map_wms`, `map_wmts` und `map_ogcapi`, später
  `vector` und `raster`. Mit `display` gibt es nur gelistete Einträge mit sichtbarem Block, deren Art in der Liste
  steht. Ein Block zählt als sichtbar mit derselben Regel wie die Kachelroute (`servable_block`,
  `catalog/display_checks.py:477-535`), also auch mit `paid_offer` und Sperren. Sonst fände die Suche Bilder, deren
  Kachel `404` gibt.
- **Nachtrag 2026-12-05 (A14a):** Blöcke der Art `raster` entstehen mit A14a (Probe, Kopie, Prüfung); sichtbar werden
  sie erst mit der Route von A14b. Den Wert `raster` im Filter `display` bringt A14d
  (`plans/anzeige/a14-raster-dateien.md` §8, §10).
- `display` mit `entry=full` gibt `400`. `ids` (E-a) gibt es in der Collection Search schon nicht. Für E-a reicht
  `ids` als Liste der Kennungen im Body, mit denselben Filtern.
- Ein neuer Treffer im Index der Textsuche entsteht nicht. Mit `q` gilt die Hybrid-Suche wie heute, mit `display` als
  weiterem harten Filter (`adr/0026` §15 Punkt 1).

### 2.3 Ablauf einer Suche (E-c, S-a)

```mermaid
sequenceDiagram
  participant U as Search panel
  participant A as api
  participant P as Postgres
  U->>A: POST /stac/search (volle Datensätze, wie heute)
  U->>A: POST /stac/collections {intersects, datetime, display: [map], limit}
  A->>P: sichtbare Blöcke in der AOI (Teil-Index), Rang, Seite
  P-->>A: Kennungen und Dokumente der Seite
  A-->>U: Collections mit earthx:display, numberMatched, next
  U->>U: Abschnitt „Map images“, Zeilen, Auswahl
  U->>A: GET /listed/{id}/map/{z}/{x}/{y} (nur für gewählte, über earthx-clip)
```

- Die beiden Aufrufe laufen nebeneinander. Scheitert der zweite, bekommt der Abschnitt „Map images“ den Fehler mit
  „Retry“ (Leitfaden §2), die Szenen bleiben.
- Ist im Search panel nur „Map images“ gewählt, entfällt der erste Aufruf.
- „Search“ verlangt weiter eine AOI (`ControlPanel.tsx:628`). Ohne AOI wäre „Map images“ der ganze Katalog; den
  gibt es schon im Data catalogue.

### 2.4 Rangfolge

Ohne Text gibt es keinen Rang aus der Textsuche. Ausgewählt wird die Ordnung aus den Feldern von Eintrag und Block:

| | Ordnung | Bewertung |
|---|---|---|
| R-a | **Passgenauigkeit:** `Fläche(Hülle ∩ AOI) / max(Fläche(Hülle), Fläche(AOI))`, dann Titel, dann Kennung | Bei einer Stadt-AOI kommt der Stadtplan vor der Bundeskarte, bei einer Landes-AOI die Landeskarte vor dem Stadtplan. Der Wert ist 1, wenn Hülle und AOI gleich sind, und klein, wenn eines viel größer ist [A]. Er kostet einen Rang über alle Treffer (§2.5) |
| R-b | Titel, dann Kennung (Ordnung des Katalogs) | Billig über den vorhandenen Index (`021_listed_entry.sql:92`), aber für eine Suche ohne Bedeutung: „Abwasser…“ steht vor „Bebauungsplan…“ |
| R-c | Größe der Ausdehnung, die kleinste zuerst | Der Stadtplan kommt vor der Landeskarte, auch bei einer Landes-AOI. Das ist nicht besser als R-a |

- **Empfehlung R-a mit einer Grenze (F3):** Liegen mehr als 10 000 Treffer vor (die Zählgrenze von `numberMatched`),
  wird nach R-b geordnet. Messung und Begründung stehen in §2.5.
- Rechnet wird nur mit Rechtecken (`search_extent` nach §2.6 und Hülle der AOI), nicht mit den Polygonen. Ob ein Eintrag
  trifft, entscheidet dagegen die genaue Geometrie (§2.6).
- **AOI ohne Fläche** (ein Punkt): Die Passgenauigkeit ist für jeden Treffer 0; die kleinste Ausdehnung kommt zuerst, dann Titel (Otto, 02.12.2026, A12a-F3 = 2).
- **Kein Rangfaktor** aus Lizenz, Herausgeber, Datum oder Beliebtheit, wie in `adr/0026` §4.4.
- **Seitenmarke:** Keyset auf `(rang, sort_title, dataset_id)`, wie `token` heute auf `(sort_title, dataset_id)`
  (`collection_search.py:256-271`). Ein Wechsel der Ordnung bei 10 000 steht in der Marke, damit Seite 2 dieselbe
  Ordnung hat wie Seite 1.

### 2.5 Mengen und Leistung [M]

**Mengen:**

- Heute gibt es 16 985 sichtbare Kartendienste mit erlaubter Lizenz (`adr/0039` §10.1, Nachtrag 29.11.). Nach dem
  ersten Lauf sind davon 926 Blöcke bestanden; der Stapel umfasst 842 (§10.1, Nachtrag 01.12.).
- Dazu kommen bis zu rund 21 600 Vektor-Einträge (Dateien 8 851, Dienste 12 755) und 5 073 ZIP-Einträge.
- Ziel des Katalogs sind 10⁶ gelistete Einträge (`adr/0026` §14).
- Sichtbare Blöcke sind damit mittelfristig 10⁴ bis 10⁵. 10⁶ wäre erst erreicht, wenn fast jeder gelistete Eintrag ein
  Bild hätte [A].

**Gemessen** (Medianwerte in ms, 10⁶ Einträge, Verfahren unter „Methode“; „Treffer“ heißt sichtbare Blöcke in der AOI):

| Abfrage | Index | sichtbar | Stadt (5 312 Treffer) | Land (11 412) | Deutschland (76 643) |
|---|---|---|---|---|---|
| Zählen bis 10 001 | nur `footprint` (heute) | 10⁵ | 509 | 1 014 | 119 |
| Seite nach Titel (R-b) | nur `footprint` | 10⁵ | 585 | 1 145 | 1,8 |
| Seite nach Passgenauigkeit, genau | nur `footprint` | 10⁵ | 626 | 1 118 | 1 501 |
| Zählen bis 10 001 | **Teil-Index `bounds`** | 10⁵ | 36 | 111 | 109 |
| Seite nach Titel (R-b) | Teil-Index | 10⁵ | 35 | 126 | 1,7 |
| Seite nach Passgenauigkeit, Rechtecke (R-a) | Teil-Index | 10⁵ | **40** | **136** | **786** |
| dasselbe mit Zeitraum 2020 | Teil-Index | 10⁵ | 45 | 149 | 923 |
| Zählen bis 10 001 | Teil-Index | 10⁶ | 162 | 374 | 52 |
| Seite nach Passgenauigkeit, Rechtecke | Teil-Index | 10⁶ | 437 | 1 038 | 4 025 |
| nur Blocktabelle, ohne Verbindung zum Eintrag | Teil-Index | 10⁶ | 202 | 291 | 1 018 |

Bei 10⁶ sichtbaren Blöcken liegen in Stadt, Land und Deutschland 53 342, 114 407 und 764 524 Treffer.

**Befunde [M, A]:**

- **Ohne neuen Index ist es zu langsam.** Der GiST-Index auf `footprint` liefert alle veröffentlichten Einträge der
  AOI. Erst die Verbindung zur Blocktabelle wirft die ohne Bild weg; bei 10⁵ von 10⁶ sind das neun von zehn.
- **Ein Teil-Index** GiST auf der Blocktabelle mit `WHERE state = 'display_visible'` macht die Abfrage für Stadt und
  Land 9- bis 16-mal schneller. Gemessen ist er auf `bounds`; gebaut wird er auf `search_extent` (§2.5a, §2.6). Er ist
  additiv, eine Migration 046 (044 gehört A4, 045 dem PR #498) mit Rückweg wie bei A1.
- **Der Rang über alle Treffer** ist der teure Teil, sobald es viele Treffer gibt. Die Zeit wächst mit der Zahl der
  Treffer, nicht mit der Größe der Tabelle. Über 10 000 Treffer (Deutschland bei 10⁵, schon eine Stadt bei 10⁶) fällt
  die Ordnung deshalb nach §2.4 auf den Titel zurück. Das Zählen bis 10 001 (36–374 ms) sagt vorher, welcher Fall
  vorliegt.
- **Rechtecke statt Polygonen für den Rang** sparen bei Deutschland ein Drittel (1 299 → 786 ms bei 10⁵).
- **Vergleich mit dem Bestand:** Die Collection Search mit Filter lag bei 10⁵ Einträgen bei 0,07–0,25 s
  (`adr/0026` §15 Punkt 7). A12 bleibt für Stadt und Land darunter.
- **Stand der Technik:**
  - `ST_Intersects` nutzt den Index über die Hüllen und prüft danach genau [S, postgis.net ST_Intersects].
  - SP-GiST war in einem Vergleich schneller als GiST bei Daten mit wenig Überlappung, BRIN nur bei räumlich
    sortierten Daten brauchbar [S, Crunchy Data, „The many spatial indexes of PostGIS“].
  - Veröffentlichte Messwerte für Abfragen nach Rechtecken bei 10⁵–10⁶ Zeilen fand der Hilfsagent nicht. Die eigene
    Messung oben ist deshalb der Beleg.
- **Ottos Bestand:** Wie viele Treffer eine echte Stadt hat, hängt an der Verteilung der Ausdehnungen. Der Prüflauf in
  §9 zählt sie; das Ergebnis steht in §2.5a.

### 2.5a Ottos Bestand (Prüflauf `a12-verteilung`, 02.12.2026) [M, Ottos Lauf]

Lauf auf `main` mit dem Block aus §9, Stand `e1da7c75`, gegen Ottos lokale Datenbank. Die Ausgaben nennen nur Zahlen.

| Art, Stufe | sichtbare Blöcke | ohne Zeitraum | ohne eigenen Fußabdruck |
|---|---|---|---|
| `map_wms`, `display` | 1 046 | 774 | 270 |
| `map_wms`, `display_unmodified` (K5) | 4 | 4 | 4 |
| **zusammen** | **1 050** | **778 (74 %)** | **274 (26 %)** |

WMTS hat noch keinen sichtbaren Block.

| Breite der Ausdehnung des Blocks (`bounds`) | Blöcke | Anteil | synthetisch (§2.5) |
|---|---|---|---|
| unter 0,25° | 441 | 42 % | 50 % (0,02–0,2°) |
| 0,25–1° | 296 | 28 % | — |
| 1–3° | 188 | 18 % | 35 % (0,5–3°) |
| 3–8° | 117 | 11 % | 15 % (5–10°) |
| ab 8° | 8 | 1 % | — |

| Box (ganze Grad, nur Einträge mit Fußabdruck, ohne neuen Index) | Treffer | Zeit |
|---|---|---|
| 1° × 1°, Bayern Süd | 30 | 9,8 ms |
| 3° × 2°, Mitte | 78 | 19,2 ms |
| Deutschland | 763 | 4,1 ms |

**Was daraus folgt [A aus M]:**

1. **Heute ist alles schnell.** Mit 1 050 sichtbaren Blöcken liegt jede Abfrage unter 20 ms, auch ohne neuen Index. Bei
   so wenigen Blöcken beginnt der Planer offenbar bei den Blöcken; die Zeit für Deutschland (4 ms für 763 Treffer)
   spricht dafür.
2. **Die synthetische Verteilung war ungünstiger als die echte,** wie angenommen: Ausdehnungen ab 3° sind 12 % statt
   15 %, ab 5° noch weniger. Die Zahlen in §2.5 sind damit eine obere Schranke.
3. **Grenze 10 000 (F3):**
   - Heute erreicht keine AOI die Grenze: Auch Deutschland hat 763 Treffer, mit den 274 Einträgen ohne Fußabdruck
     (F2) höchstens 1 037.
   - Hochgerechnet auf rund 1,7·10⁴ Kartendienste und 2,2·10⁴ Vektoren, also etwa das 38-Fache, wären es [A]:
     Deutschland rund 29 000–39 000 Treffer, über der Grenze und damit nach Titel; die Box „Mitte“ rund 3 000 und die
     Box „Bayern Süd“ rund 1 100, beide unter der Grenze und damit nach Passgenauigkeit.
   - Synthetisch kosteten 11 412 Treffer mit Rang 136 ms. Die Grenze trifft also nur AOIs von der Größe ganzer Staaten.
   - **Sie bleibt bei 10 000:** Das ist dieselbe Grenze wie bei `numberMatched` (`collection_search.py:70`), darüber
     gibt es ohnehin keine genaue Zahl. Sie wird als Wert in der Konfiguration gebaut, wie T in `adr/0026` §14 Punkt 2,
     und mit echten Zahlen neu gemessen, sobald es über 10⁴ sichtbare Blöcke gibt.
4. **Index:**
   - Heute ist er nicht nötig.
   - Gebraucht wird er, wenn viele Einträge veröffentlicht sind, aber nur ein Teil davon ein Bild hat. Synthetisch mit
     10⁵ von 10⁶ dauerte die Abfrage ohne ihn 0,5–1 s. Heute haben 1 050 von 88 061 Einträgen ein Bild (rund 1 %,
     `adr/0039` §10.1), der Zielbestand liegt bei 10⁶ Einträgen. Das spricht für den Index.
   - Ein Teil-Index auf wenigen Tausend Zeilen kostet wenig Platz und fast keine Schreibzeit [A].
   - **Aber nicht auf `bounds`:** `bounds` ist im Block immer die Ausdehnung aus den Capabilities (`write_block`,
     `catalog/display_checks.py:286-303`), nicht der Fußabdruck. Bei einem Eintrag mit Fußabdruck muss sie diesen nicht
     enthalten. Der Lauf verwirft nur Dienste, deren Ausdehnung mehr als zehnmal so groß ist (`extent_mismatch`,
     `display_tiles.py:405-409`). Ein Index auf `bounds` fände deshalb Einträge nicht, deren Fußabdruck die AOI
     schneidet, deren Capabilities aber nicht. §2.6 legt die Suchfläche deshalb in eine eigene Spalte.
5. **F2 bestätigt:** 274 von 1 050 sichtbaren Blöcken (26 %) gehören zu Einträgen ohne eigenen Fußabdruck. Ohne
   F2 = 1 fände sie keine AOI, darunter alle 4 Blöcke der Stufe K5.
6. **Zeitraum (F4):** 74 % der sichtbaren Kartenbilder haben keinen Zeitraum. Ein Zeitraum im Search panel nimmt fast
   keines heraus; umso wichtiger ist, dass ein Eintrag ohne Zeitraum bleibt und den Grund im Tooltip nennt (§3).

### 2.6 Welche Fläche trifft

- **Eintrag mit eigenem Fußabdruck** (`extent_basis` `source` oder `place`): Es gilt der Fußabdruck, genau mit
  `ST_Intersects`, wie im Data catalogue.
- **Eintrag ohne eigenen Fußabdruck** (`publisher`, `catalog`, `none`): Der Data catalogue findet ihn mit einer AOI nie
  (`adr/0033` §5, Nachtrag 23.11.2026: „der AOI-Filter wirkt nur auf Einträge mit Fußabdruck“). Der Block hat
  trotzdem eine Ausdehnung aus den Capabilities, die die Lageprüfung bestanden hat (`adr/0039` §8.4, F11 = 1).
  **Entschieden (F2 = 1, Otto 02.12.2026):** Für die Suche gilt diese Ausdehnung.
- **Suchfläche als Spalte (nach §2.5a Punkt 4):**
  - Die Blocktabelle bekommt `search_extent geometry(Polygon, 4326)`. Sie ist die Hülle des Fußabdrucks, wo der Eintrag
    einen eigenen hat, sonst `bounds`. Das ist dieselbe Regel, nach der die Lage geprüft wird (`check_bounds`,
    `display_tiles.py:391-402`): Gesucht wird mit der Fläche, die die Prüfung bestätigt hat.
  - **Wer sie schreibt:** `catalog-load` im Schritt `display blocks`, wo es heute schon die Stufe je Block setzt (A1 §3).
    Er schreibt nur Zeilen, deren Wert sich ändert.
  - **Index:** ein Teil-Index GiST auf `search_extent` `WHERE state = 'display_visible'`, in Migration 046 (nächste freie Nummer beim Bau, Otto 02.12.2026) zusammen mit
    der Spalte, additiv, mit Rückweg in `down/`.
  - **Treffer:** Vorfilter `d.search_extent && AOI` über den Index. Danach entscheidet bei einem Eintrag mit Fußabdruck
    `ST_Intersects(e.footprint, AOI)` genau, bei einem ohne Fußabdruck reicht die Hülle (sie ist dort die ganze Angabe).
  - **Rang:** Die Passgenauigkeit (§2.4) rechnet mit `search_extent`.
  - **Zwischen Harvest und `catalog-load`** kann sich ein Fußabdruck ändern, bevor `search_extent` folgt. Der genaue Test
    liest den aktuellen Fußabdruck, der Vorfilter die alte Hülle. Ein Eintrag, der sich in dieser Zeit in die AOI
    hinein bewegt, fehlt bis zum nächsten `catalog-load` [A]. Das ist dieselbe Frist wie bei Lizenz und Stufe
    (A1 §3).

## 3. Zeitraum (Frage 2)

**Befund:**

- Ein gelisteter Eintrag hat einen Zeitraum aus den Metadaten des Katalogs (`time_span`, `021_listed_entry.sql:50`).
  Er kann fehlen oder ein offenes Ende haben.
- Der Anzeige-Block hat keine Zeit [P, `042_listed_display.sql`]. Die Probe liest keine `Dimension` aus den
  Capabilities, und die Kachelanfrage sendet kein `TIME` (`catalog/display_tiles.py:147-174`) [P].
- **WMS:** Eine Zeitachse steht in 1.1.1 als `Dimension` mit `Extent`, in 1.3.0 als `Dimension` mit den Attributen
  `default`, `nearestValue`, `multipleValues` und `current`. Werte sind eine Liste oder Intervalle `start/end/period`
  nach ISO 8601 [P\*, MapServer-Dokumentation `wms_time`; die Attribute nach OGC 06-042 nur S].
- **WMTS** kennt eine `Dimension` mit dem Platzhalter `{Time}` in der REST-Vorlage. NASA GIBS nutzt sie, der Standard
  regelt nur „current“ [S, earthdata.nasa.gov].
- Wie viele Dienste in Ottos Bestand eine Zeitachse haben, ist unbekannt. Eine Statistik zu deutschen oder Schweizer
  Diensten fand die Recherche nicht [S].

**Optionen:**

| | Option | Bewertung |
|---|---|---|
| T-a | **Zeitraum des Eintrags** wie im Data catalogue: Ein Eintrag mit `time_span` fällt heraus, wenn er den Zeitraum nicht schneidet. Ein Eintrag ohne Zeitraum bleibt und wird als einer genannt, für den der Filter nicht galt (`listed_search.py:100`, `adr/0026` §4.4). Das Bild zeigt, was der Dienst ohne `TIME` liefert | keine Änderung an Probe, Block, Prüfung und Route. Ehrlich, solange die Zeile den Zeitraum des Eintrags zeigt |
| T-b | wie T-a, dazu **zählt die Probe** `Dimension name="time"` je Profil, und der Lauf-Bericht nennt die Zahl (wie `no_3857` für A11) | eine Zahl im Bericht, sonst nichts Neues. Grundlage für T-c |
| T-c | **TIME im Block:** Die Probe liest die Werte, eine neue Spalte speichert sie, die Kachel fragt `TIME` an, und die Ebene bekommt eine Zeitleiste mit den Werten des Dienstes | ein neues Feld, eine Migration, eine Prüfung je Zeitwert oder Vorgabe (§8.4 prüft heute ein Bild je Block), eine neue Art von Zeitleiste. Lohnt erst, wenn die Zählung es zeigt |

**Entschieden: T-b (F4 = 1, Otto 02.12.2026).** T-c wird eine eigene Aufgabe, wenn die Zahl es rechtfertigt.
Auf Ottos Bestand haben 74 % der sichtbaren Kartenbilder keinen Zeitraum (§2.5a). Eine Schwelle wie in
`adr/0039` §4.1 steht in F4.

- **In der Oberfläche:** Ein Eintrag ohne Zeitraum steht unter den Treffern ohne Datum. Den Grund nennt der Tooltip der
  Zeile, nicht ein Text darunter (Leitfaden §1 Punkt 4). Vorschlag: „No time extent: shown for any period“.
- **Ohne Datum im Search panel** gilt kein Zeitfilter. Heute sperrt das Panel das Datum nur bei Datensätzen ohne
  Zeitachse (`ControlPanel.tsx:40-65`). „Map images“ sperrt es nicht, weil viele Einträge einen Zeitraum haben.

## 4. Zuschnitt auf die AOI (Frage 3)

### 4.1 Optionen

| | Option | Was es kostet | Cache | Netz und Lizenz |
|---|---|---|---|---|
| Z-a | **Im Browser über `earthx-clip`** (`aoiClip.ts`), wie heute bei `cropToAoi` | Je Kachel ein Canvas mit `clip` und `drawImage`, ohne neues Kodieren (`aoiClip.ts:178-194`). Kacheln außerhalb der Hülle der AOI werden gar nicht geholt (`:211-213`). Weniger Anfragen an die Quelle als ohne Zuschnitt [A] | Die URL der Kachel bleibt `…/listed/{id}/map/{z}/{x}/{y}`. Browser-Cache und `Cache-Control` der Quelle gelten weiter, es gibt keinen Schlüssel je AOI | Die AOI verlässt den Browser nie (`aoiClip.ts:1-6`, `CLAUDE.md` „keine exakten AOIs in Logs“). `gateway`, Allowlist und Grenzen je Host bleiben unverändert. Der Server reicht die Bytes unverändert durch |
| Z-b | **In der Kachelroute:** Die AOI geht an den Server, `api` dekodiert, maskiert und kodiert neu | Je Kachel dekodieren, maskieren und neu kodieren. Ein Datenpunkt: 15 ms für PNG und 30 ms für WebP je 256²-Kachel bei GeoServer (Java) [S, docs.geoserver.org]. Für Pillow fand die Recherche keine Zahl; geschätzt wenige bis 20 ms je 256² und das Vierfache je 512² [A] | Der Schlüssel hängt an der AOI. Die URL kann sie nicht tragen (keine AOI in URLs, `adr/0026` §4.5, K10), also nur über eine Kennung mit Zustand am Server. Das widerspricht „zustandslos“ (B9, `adr/0001`) und „kein eigener Kachel-Cache“ (`adr/0039` §4.2) | Das Bild ist nicht mehr das der Quelle. Für K5 (`display_unmodified`) scheidet Z-b aus (B11, Nachtrag 29.11.). `X-EarthX-Source: service` stimmte nicht mehr |
| Z-c | **Welt-Polygon mit Loch** über der Ebene | eine Füllebene | unverändert | Deckt auch die Basiskarte außerhalb der AOI zu [P\*, maplibre-gl-js Discussion 3237; mapbox-gl-js Issue 7018]. Taugt nur zum Abdunkeln, ist kein Zuschnitt |
| Z-d | natives Clip in MapLibre | — | — | Gibt es nicht: maplibre-gl-js Issue 7328 (geschlossen 05.09.2026), style-spec Issue 1842 (`mask`, geschlossen 27.08.2026), Issue 1661 (Blend, ohne Maske) [P\*]. Mapbox GL JS v3 hat einen experimentellen Layer `clip`, beschrieben für 3D und Symbole [S] |

**Stand der Technik [P\*]:** Das Muster von Z-a, also ein eigenes Kachelprotokoll mit Maske im Canvas, nutzt auch
`maplibre-cog-protocol` (`setMask()` mit GeoJSON, OffscreenCanvas). Ein Custom Layer mit Stencil geht ebenfalls, ist
aber anfällig: Der Stencil-Zustand stört darüber liegende Ebenen (maplibre-gl-js Discussion 5353).

**Entschieden: Z-a (F5 = 1, Otto 02.12.2026).** Die Ebene „Map image“ bekommt den Zuschnitt, den Raster-Ebenen heute
über `cropToAoi` haben. Am Server ändert sich nichts. Ausnahme ist K5 (§4.3).

### 4.2 Einzelheiten [A]

- **Kachelgröße:** Die Route liefert 256² (A3 §6, `tileSize` 256). `ringsToTilePixels` rechnet mit der Breite der
  Kachel (`aoiClip.ts:125-165`), es passt also ohne Änderung.
- **Ohne OffscreenCanvas** (alte Browser) wäre die Ebene ungeschnitten. Heute verlangt der Zuschnitt der Raster-Ebenen
  dasselbe. Das ist keine neue Grenze.
- **AOI ändern:** Die Ebene behält die AOI, mit der sie angelegt wurde, wie eine Raster-Ebene (`LayerRestore.aoi`,
  `layers.ts:50-91`). Der Permalink nimmt die AOI wie heute.
- **Zoom:** Über `max_zoom` antwortet die Route mit `204`; der Zuschnitt ändert daran nichts.
- **„Show on map“ im Data catalogue** bleibt ohne Zuschnitt. Dort gibt es keine Suche und vielleicht keine AOI. Die
  zwei Wege unterscheiden sich nur in `cropToAoi`.

### 4.3 Lizenz [A, kein Rechtsrat]

- Der Server gibt bei Z-a die Bytes der Quelle unverändert weiter. Die Maske entsteht im Browser des Nutzers, wie der
  Ausschnitt eines Kartenfensters.
- Ob das bei K5 (keine Bearbeitung, `display_unmodified`) noch „das unveränderte Kartenbild“ ist, war F6.
  CC 4.0 §2(a)(4) nimmt technische Änderungen zur Ausübung der Rechte von „Adapted Material“ aus [S,
  creativecommons.org]. Ob eine Maske dazu gehört, klärte die Recherche nicht.
- **Entschieden (F6 = 2, Otto 02.12.2026):** Bei K5 gibt es keinen Zuschnitt. Das Bild bleibt ganz, der Umriss der AOI
  liegt darüber.
  - Die Ebene eines Blocks mit `tier: display_unmodified` hat `cropToAoi: false`, merkt sich aber ihre AOI
    (`restore.aoi`).
  - Solange sie sichtbar ist, zeichnet sie den Umriss dieser AOI als Linie über das Bild. Strich und Farbe sind die der
    AOI auf der Karte (`aoi-line`, `mapLayers.ts:348-361`, Farbe aus den Tokens). Das Auge der Ebene blendet den Umriss
    mit aus.
  - Dasselbe gilt für die vorläufige Ansicht (§5.3).
  - In der Trefferzeile steht dazu nichts (kein Hinweistext, Leitfaden §1 Punkt 4). Die Stufe steht schon heute in
    `earthx:display.tier`.
- Auf Ottos Bestand sind 4 sichtbare Blöcke K5 (§2.5a).

## 5. Trefferzeile und Ansicht (Frage 4)

### 5.1 Search panel

- **„Map images“** ist ein fester Eintrag in „Search and area“, an der Stelle eines Datensatzes und mit dem Bauteil
  der Datensätze. Wählbar ist er wie diese. Er zählt beim Seitenumbruch (`Pager`) wie ein Datensatz.
- **Kein Tooltip am Namen** (Leitfaden §4, „Keine Tooltips an Namen“).
- **„Remove“** nimmt „Map images“ aus „Search and area“ wie einen Datensatz. „Add“ im Data catalogue bringt es zurück.
  Es steht von Anfang an in „Search and area“ (F7 = 1).
- **Einzelne Einträge (E-a):** Bei einem Eintrag mit `earthx:display` zeigt der Data catalogue „Add“ neben
  „Show on map“ und „Source“. Heute haben gelistete Einträge kein „Add“, und „Addable only“ heißt `entry=full`
  (Leitfaden §2). Ein aufgenommener Eintrag steht in „Search and area“ als Datensatz mit der Marke „Map image“.
  „Addable only“ zeigt dann auch Einträge mit Bild.
- **Advanced search** hat für „Map images“ keine Filter: `earthx:search_filters` gibt es nur bei föderierten
  Datensätzen (`adr/0021` §2). Der Eintrag erscheint im Umschalter von „Advanced search“ nicht.

### 5.2 Abschnitt „Map images“ in „Search results“

| Teil | Inhalt | Nach Leitfaden |
|---|---|---|
| Kopf | Name „Map images“ im Umschalter der Abschnitte (`DatasetDropdown`), die Zahl der Treffer wie bei den anderen Abschnitten; über 10 000 ohne genaue Zahl, wie `numberMatched` | Zahl mit Nomen in Einzahl oder Mehrzahl (`counted`), kein „&“ |
| Kopf der Liste | „Map images by fit“ an der Stelle von „Scenes by time step“; über 10 000 Treffern „Map images by title“. Was „fit“ heißt, steht im (i) | Erklärung nur im (i) (Leitfaden §1 Punkt 4) |
| Zeile | Kästchen; Titel (bei Überlänge gekürzt, der volle Text per `data-tip-cut`); Herausgeber in `--muted`; Zeitraum als „2019-01-01 – 2023-12-31“ bzw. leer; Marke „Map image“ | Datum mit `formatDay`; Farben nur aus Tokens; kein Vorschaubild (§5.4) |
| Klick auf die Zeile | wählt sie aus wie eine Szene (`toggleSelected`, `ResultsPanel.tsx:30`) und zeigt ihre Hülle als Umriss auf der Karte, wie die Footprints der Szenen | „anklicken, auswählen“ (ENTSCHEIDUNGEN §2) |
| Bestätigen | „Add to layers“ (eine Ebene je gewähltem Eintrag) bzw. „Add all to layers“ | vorhandene Begriffe (Leitfaden §2) |
| Seiten | Seitenweise mit `Pager` statt „Load more“ und Scrollen: so viele Zeilen je Seite, wie der Abschnitt ohne Scrollen hält. Die Liste der Szenen bleibt, wie sie ist (F7 = 1) | „Panels scrollen nie“ |
| Leer | Leerzustand, der sagt, was zu tun ist, etwa „No map images in the AOI — draw a larger AOI or change the dates“ | Leerzustand nach Leitfaden §4 |
| Fehler | Fehler des Abschnitts mit „Retry“ | Leitfaden §2 |

### 5.3 Ansicht und Ebene

- **Sofort:** Die gewählten Zeilen zeigen ihr Bild als vorläufige Ansicht der Suche, zugeschnitten auf die AOI, mit
  der Marke „Temporary“, solange kein Layer es hält (Leitfaden §2, „view“). Höchstens eine Ansicht zugleich.
- **„Add to layers“** legt die Ebene „Map image“ aus A3 an (`mapImageLayer`), mit `restore.aoi` und
  `cropToAoi: true`; bei K5 mit `cropToAoi: false` und dem Umriss der AOI darüber (§4.3). Im Layer-Manager hat sie dieselben Plätze wie heute: Auge, Name mit Stift, Deckkraft, ▲ ▼,
  „Zoom to layer“, Entfernen; Process und Download bleiben leer (`LayerManager.tsx:235`).
- **Legende:** das Bild der Quelle in „Legend“ (A3 F6). Ohne Legende nichts und kein Ersatztext.
- **Quellenangabe:** Attribution der Capabilities, sonst der Vermerk der Lizenz, in der Attribution der Karte
  (`mapImage.ts:36-43`). Sie ist Pflichtangabe und kein Hinweistext (Leitfaden §1 Punkt 4).
- **Unter `min_zoom`:** Die Ebene zeigt nichts. Den Grund nennt der Tooltip ihrer Zeile (Leitfaden §9,
  `zoomHint.ts`).

### 5.4 Was fehlt, mit Absicht

| Fehlt | Warum |
|---|---|
| Process | Processing nur auf dem vollen Weg (`adr/0039` §3); die Folgeaufgabe „einfaches Processing für Raster aus dem Weg Anzeige“ (`adr/0039` §14) schließt Kartendienste aus |
| Download, Download crop | kein Export für Kartenbilder (`adr/0039` §3, §7.1); bei K5 schon gar nicht. Der ganze Datensatz bleibt über „Source“ bei der Quelle (Prinzip 10) |
| Werte per Klick | in der Zeile keine; ein Klick auf das Bild auf der Karte zeigt seit A13 die Attribute (`adr/0039` §4.3, `a13-wms-klick.md`, A13b) |
| Darstellung, „Apply“, Looks | am Bild ist nur die Deckkraft einstellbar (`adr/0039` §4.3) |
| Vorschaubild in der Zeile | eine Kachel je Zeile wäre je Treffer eine Anfrage an die Quelle; bei 20 Zeilen je Seite und Tausenden Hosts ist das eine vermeidbare Last, und Vorab-Laden ist bei manchen Anbietern verboten (`adr/0039` §4.4) [A] |
| Zeitleiste, Zeitschritte | ohne TIME im Block gibt es keine Zeitschritte (§3) |
| AOI coverage, Cloud cover | gibt es nur für Szenen |

## 6. Vektoren aus A4 und A4b (Frage 5)

**Befund:**

- A4 PR 2 (#487) bringt die Ebene „Vector“ mit „Show on map“, einer MVT-Route `…/listed/{id}/vector/{z}/{x}/{y}.mvt`,
  Stil, Klick und Legende. Der PR ist noch nicht gemergt; A4b (WFS, OAPIF) ist geplant
  (`a4-vektor.md` §7, §16 auf dem Branch).
- `earthx-clip` maskiert Bilder. Für eine Vektorquelle in MapLibre geht das nicht so.
- Zuschneiden ließe sich eine Vektorebene mit dem Ausdruck `within` in einem Filter. Ob er für Flächen gilt oder nur
  für Punkte und Linien, ist nicht geprüft [S]. Die andere Möglichkeit ist ein Schnitt im Kern, wie beim Export
  (`adr/0039` §5.6, A8).

**Optionen:**

1. **Später als A12c (Empfehlung, F8):** nach dem Merge von A4 PR 2 und A4b. Der Filter `display` nimmt dann `vector`
   auf, der Abschnitt heißt dann „Map images“ und „Vectors“ bzw. wird gemeinsam benannt (F8 Punkt 2). Der Zuschnitt
   von Vektoren wird dort geklärt (`within` oder nur der Umriss der AOI).
2. **Jetzt mit:** A12 hinge an zwei offenen PRs und an einer ungeklärten Frage zum Zuschnitt von Vektoren.

Der Filter `display` und die Rangfolge aus A12a gelten unverändert für Vektoren, weil sie nur `bounds` und `kind`
lesen. Die Teilung kostet also keinen Umbau [A].

## 7. Was sich an Regeln und Dokumenten ändert

| Dokument | Änderung | wann |
|---|---|---|
| `docs/ui/leitfaden.md` §2 | neue Begriffe „Map images“ (Eintrag in „Search and area“, Abschnitt in „Search results“), „Map images by fit“; „Addable only“ schließt Einträge mit Bild ein | A12b PR 1, vor dem Bau (Leitfaden: „Neue Begriffe … kommen zuerst hierher“) |
| `adr/0026` §4.5 | Nachtrag: Filter `display` der Collection Search, Ordnung nach Passgenauigkeit mit Grenze | A12a |
| `adr/0039` §3, §10.2 | Nachtrag: Anzeige-Einträge in der Suche (A12), Zeile in der Tabelle der Aufgaben | A12a |
| `projektplan.md` §4 (Block nach M5) | A12 in „Inhalt“ und „Stand“ | durch Otto oder die nächste Doku-Runde, nicht hier |
| `docs/ENTSCHEIDUNGSLOG.md` | eine Zeile je Antwort und je PR | laufend |

Keine Importregel ändert sich. Die Filter liegen in `catalog` (`listed_search.py`), die Route in `api`, das Frontend
nutzt nur vorhandene Routen [P, `.importlinter`].

## 8. Schnitt in Aufgaben

| | Aufgabe | Inhalt | PRs | Stufe | Modell, Effort | hängt ab von |
|---|---|---|---|---|---|---|
| **A12a** | Backend: Filter, Rang, Index | `display` in `POST`/`GET /stac/collections` (Arten, `servable_block`-Regel, `400` mit `entry=full`); Liste `ids` für E-a; Ordnung R-a mit Grenze 10 000 als Wert der Konfiguration und Keyset-Marke; Fläche nach F2 = 1; Migration 046 (Spalte `search_extent` und Teil-Index GiST darauf, Rückweg in `down/`; im Plan stand 044, die Nummer war beim Bau vergeben), `search_extent` geschrieben von `catalog-load` im Schritt `display blocks` (§2.6); `numberMatched` wie heute; Zählung `Dimension name="time"` je Profil (T-b, F4 = 1); Tests mit Fehlerfällen (falsche Art, `display` mit `entry=full`, Marke einer anderen Ordnung, Eintrag ohne Zeitraum, Eintrag ohne Fußabdruck nur über die Ausdehnung der Quelle, Fußabdruck außerhalb von `bounds`, K4 bei `paid_offer: true`, gesperrter Host, AOI in keiner URL und keinem Log); Messung wie §2.5 als Test unter `backend/tests/` nur für die Wahl des Index (`EXPLAIN`), nicht für Zeiten | 1 | B | Sonnet, high (Umsetzung nach Plan; Projektplan 3.2) | Antworten F1–F3; A3 (gemergt) |
| **A12b** | Frontend: Suche und Ebene | **PR 1:** Leitfaden §2 (Begriffe); „Map images“ in „Search and area“; zweiter Aufruf in `runSearch`; Abschnitt „Map images“ mit Zeilen, Seiten, Leerzustand, Fehler; Umriss der gewählten Zeile. **PR 2:** Ansicht und „Add to layers“ mit `cropToAoi` über `earthx-clip`, bei K5 ohne Zuschnitt mit Umriss der AOI (F6 = 2); Browser-Check `frontend/e2e/` mit synthetischer Route | 2 (gestapelt) | B | Sonnet, high (Frontend-Komponenten; Projektplan 3.2) | A12a; Antworten F5–F7 |
| **A12c** | Vektoren in der Suche | `display: [vector]`; Abschnitt bzw. Marke „Vector“; Zuschnitt einer Vektorebene (`within` oder Umriss) mit kurzer Recherche | 1 | B | Opus plant, Sonnet setzt um (`opusplan`, ein neuer Weg für Vektoren) | A4 PR 2 (#487), A4b, A12b; F8 |
| ~~A12d~~ | „Add“ einzelner Anzeige-Einträge (**ersetzt durch A12e**) | „Add“ neben „Show on map“ im Data catalogue, der aufgenommene Eintrag als Kachel mit der Marke „Map image“ in „Search and area“, Suche mit `ids` (A12a-F4), seine Zeile im Abschnitt „Map images“; „Addable only“ nimmt die Einträge mit Bild auf, dafür ein Wert `entry=addable` der Collection Search im Backend (`display` mit `entry=full` gibt `400`, „voll oder gelistet mit Bild“ gibt es als Anfrage nicht); eigener Schlüssel für die aufgenommenen Einträge (nicht `earthx.datasets`, nicht `earthx.mapimages`); Mischung der Zeilen mit denen von „Map images“ im Plan der Aufgabe klären | 2 (Backend, dann Frontend) | B | Sonnet, high | A12b (Otto, 02.12.2026, A12b-F8) |
| **A12e** | WMS sauber | Suchfläche mit der Region beschneiden (Migration 047), Name „WMS“, Gruppe „WMS“ im Data catalogue mit „Add“ je Eintrag, Marke „No legend“, „Source“ je Zeile, Regel „kein Maschinen-Endpunkt als Source“ (§10d) | 2 (Backend, dann Frontend) | B | Opus, high (Otto, 02.12.2026) | A12b |
| — | TIME-Dimension zählen (T-b) | Zählung `Dimension name="time"` je Profil in der Probe, Zahl im Lauf-Bericht `anzeige.md`; keine Spalte, kein Verhalten | in A12a (F4 = 1) | — | wie A12a | A3 (gemergt) |
| — | TIME im Block (T-c) | nur bei Bedarf nach der Zählung, eigener Plan | offen | B | Opus, high (Plan) | Zählung aus T-b |

- **Reihenfolge:** A12a → A12b PR 1 → A12b PR 2. A12e (ersetzt A12d, §10d) folgt nach A12b, A12c nach dem Merge von #487 und A4b. Die Zählung T-b kommt
  mit A12a und liefert ihre Zahl im ersten Harvest-Lauf danach.
- **Größe [A]:** A12a rund 300–400 Zeilen mit Tests. A12b PR 1 rund 400 Zeilen, PR 2 rund 300 Zeilen. Liegt ein PR
  über dem Richtwert, steht die Abweichung im PR.
- **Parallel möglich:** A12a und die M6-Aufgaben berühren keine gemeinsamen Dateien. A12b berührt `store.ts` und
  `ResultsPanel.tsx`; die offenen PRs #482 und #487 berühren `mapLegend.ts`, `LegendBody.tsx` und den Layer-Manager.
  Konflikte sind dort möglich, wenn #487 vorher merged [A].

## 9. Prüflauf bei Otto: Verteilung der Ausdehnungen (`a12-verteilung`)

**Zweck:** §2.5 misst mit einer erfundenen Verteilung. Dieser Block zählt auf Ottos Bestand drei Dinge:

- die sichtbaren Blöcke je Art;
- die Klassen der Ausdehnung und den Anteil ohne Zeitraum;
- die Treffer und die Zeit der Abfrage ohne neuen Index für drei grobe Boxen in ganzen Grad.

Er liest nur, ändert nichts und gibt keine Kennung, keine Adresse und keine AOI eines Nutzers aus. Die Boxen sind feste
Regionen wie im Bewertungs-Set (`adr/0026` §8.1).

**Aufruf** aus dem Wurzelverzeichnis, (PR #497):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 497 -Name a12-verteilung
```

<!-- local-check:a12-verteilung -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('arten.csv', 'klassen.csv', 'boxen.csv')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$visible = "d.state = 'display_visible' AND e.state = 'published'"
$queries = [ordered]@{
    'arten.csv'   = "SELECT d.kind, d.tier, count(*) AS blocks, count(*) FILTER (WHERE e.time_span IS NULL) AS without_time, count(*) FILTER (WHERE e.footprint IS NULL) AS without_footprint FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e USING (dataset_id) WHERE $visible GROUP BY 1, 2 ORDER BY 1, 2"
    'klassen.csv' = "SELECT CASE WHEN w < 0.25 THEN 'a_below_0.25' WHEN w < 1 THEN 'b_0.25_1' WHEN w < 3 THEN 'c_1_3' WHEN w < 8 THEN 'd_3_8' ELSE 'e_8_up' END AS width_deg, count(*) AS blocks FROM (SELECT greatest(ST_XMax(d.bounds) - ST_XMin(d.bounds), ST_YMax(d.bounds) - ST_YMin(d.bounds)) AS w FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e USING (dataset_id) WHERE $visible AND d.bounds IS NOT NULL) s GROUP BY 1 ORDER BY 1"
}
foreach ($name in $queries.Keys) {
    $sql = 'COPY (' + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $lines | Out-File -Encoding utf8 (Join-Path $out $name)
    Write-Host ('{0,-12} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
}
$boxes = [ordered]@{ 'box_1x1_bayern_sued' = '11, 47.5, 12, 48.5'; 'box_3x2_mitte' = '8, 49, 11, 51'; 'box_de' = '5.9, 47.3, 15, 55' }
$rows = @('box;hits_up_to_10001;ms')
foreach ($box in $boxes.Keys) {
    $area = 'ST_MakeEnvelope(' + $boxes[$box] + ', 4326)'
    $q = "SELECT 1 FROM public.earthx_listed_entry e JOIN public.earthx_listed_display d USING (dataset_id) WHERE $visible AND e.footprint && $area AND ST_Intersects(e.footprint, $area) LIMIT 10001"
    $sql = "SELECT count(*) FROM ($q) s;`nEXPLAIN (ANALYZE, TIMING OFF) SELECT count(*) FROM ($q) s;"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -t -A -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $box (Exit $LASTEXITCODE)" }
    $hits = @($lines)[0]
    $ms = ((@($lines) | Select-String 'Execution Time: ([0-9.]+)').Matches | Select-Object -First 1).Groups[1].Value
    $rows += "$box;$hits;$ms"
    Write-Host ('{0,-22} {1,6} Treffer {2,10} ms' -f $box, $hits, $ms)
}
$rows | Out-File -Encoding utf8 (Join-Path $out 'boxen.csv')
Get-Content (Join-Path $out 'arten.csv')
Get-Content (Join-Path $out 'klassen.csv')
```
<!-- /local-check -->

Erwartet:

- In `arten.csv` stehen `map_wms` und `map_wmts` mit den Zahlen der sichtbaren Blöcke, getrennt nach `display` und
  `display_unmodified`, dazu die Anteile ohne Zeitraum und ohne eigenen Fußabdruck (Grundlage für F2 und F4).
- `klassen.csv` zeigt die Breite der Ausdehnungen in Grad.
- `boxen.csv` zeigt Treffer und Zeit ohne neuen Index.

Ist die Zahl der sichtbaren Blöcke noch klein (unter 10⁴), sagt die Zeit wenig; dann zählt die Verteilung.

**Gelaufen bei Otto am 02.12.2026** (Stand `e1da7c75`, 1 050 sichtbare Blöcke). Die Zahlen und die Folgen stehen in
§2.5a.

## 9a. Prüflauf bei Otto nach dem Merge: Suchfläche und Index (`a12a-index`)

**Zweck (A12a-F5 = 2, Otto 02.12.2026):** Nach dem Merge von A12a und deinem lokalen Update auf `main` (der nächste Lauf des Katalogs
schreibt `search_extent`) prüft dieser Block auf deinem Bestand drei Dinge:

- die Zahl der sichtbaren Blöcke je Art und davon die ohne `search_extent` (soll 0 sein);
- für eine Stadt-, eine Bundesland- und die Deutschland-Box die Treffer bis 10 001 und die Zeit der Zählung und des Rangs
  (Seite zu 21 nach Passgenauigkeit);
- den Plan beider Abfragen (`EXPLAIN (ANALYZE, TIMING OFF)`): Er soll den Index `earthx_listed_display_search_extent_idx` nennen.

Der Block liest nur und ändert nichts. Er gibt Zahlen und Planzeilen aus, keine Kennung, keine Adresse und keine AOI eines Nutzers; die
Boxen sind feste Regionen. Er zählt die sichtbaren Blöcke nach Zustand, nicht nach der Lizenzregel der Kachelroute (die rechnet `api` in
Python); die Treffer sind deshalb eine obere Schranke. Fehlt die Spalte, hat `main` noch nicht geladen: erst den Katalog laden, dann
den Block wiederholen. Mit unter 10⁴ sichtbaren Blöcken sagt die Zeit wenig (§2.5a); dann zählen die Zahl ohne `search_extent` und der Plan.

**Aufruf** aus dem Wurzelverzeichnis (PR #499):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 499 -Name a12a-index
```

<!-- local-check:a12a-index -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('sichtbar.csv', 'boxen.csv', 'plan_stadt.txt', 'plan_land.txt', 'plan_de.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$psql = 'PGPASSWORD=$POSTGRES_PASSWORD psql -h postgres -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
$visible = "d.state = 'display_visible' AND e.state = 'published'"
$join = 'FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id'

Write-Host 'Zaehle sichtbare Bloecke (psql) ...'
$sql = "SELECT d.kind, count(*) AS visible, count(*) FILTER (WHERE d.search_extent IS NULL) AS without_extent $join WHERE $visible GROUP BY 1 ORDER BY 1"
$lines = $sql | docker compose run --rm --no-deps -T --entrypoint sh postgres -c ($psql + ' -A -F , -P footer=off')
if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE (fehlt die Spalte search_extent, hat der lokale Stand noch nicht geladen)" }
$lines | Out-File -Encoding utf8 (Join-Path $out 'sichtbar.csv')
$total = 0
$missing = 0
foreach ($row in @($lines | Select-Object -Skip 1)) {
    $cells = "$row".Split(',')
    $total += [int]$cells[1]
    $missing += [int]$cells[2]
}
$lines | ForEach-Object { Write-Host $_ }
Write-Host ('Sichtbar zusammen: {0}, davon ohne search_extent: {1} (soll 0 sein)' -f $total, $missing)
if ($missing -gt 0) { Write-Host 'WARNUNG: Bloecke ohne search_extent, die Suche mit Flaeche findet sie nicht.' }

$boxes = [ordered]@{ 'stadt' = '11.5, 48.1, 11.62, 48.18'; 'land' = '10, 47.3, 13.9, 50.6'; 'de' = '5.9, 47.3, 15, 55' }
$rows = @('box,hits_up_to_10001,count_ms,rank_ms')
foreach ($box in $boxes.Keys) {
    Write-Host "Messe Box $box (psql) ..."
    $a = 'ST_MakeEnvelope(' + $boxes[$box] + ', 4326)'
    $from = "$join WHERE $visible AND d.search_extent && $a AND ST_Intersects(coalesce(e.footprint, d.search_extent), $a)"
    $count = "SELECT count(*) FROM (SELECT 1 $from LIMIT 10001) h"
    $dx = '(ST_XMax(d.search_extent) - ST_XMin(d.search_extent)) * (ST_YMax(d.search_extent) - ST_YMin(d.search_extent))'
    $ax = "(ST_XMax($a) - ST_XMin($a)) * (ST_YMax($a) - ST_YMin($a))"
    $fit = "greatest(0, least(ST_XMax(d.search_extent), ST_XMax($a)) - greatest(ST_XMin(d.search_extent), ST_XMin($a))) * greatest(0, least(ST_YMax(d.search_extent), ST_YMax($a)) - greatest(ST_YMin(d.search_extent), ST_YMin($a))) / greatest($dx, $ax)"
    $rank = "SELECT e.dataset_id $from ORDER BY $fit DESC, e.sort_title, e.dataset_id LIMIT 21"
    $sql = "$count;`nEXPLAIN (ANALYZE, TIMING OFF) $count;`nEXPLAIN (ANALYZE, TIMING OFF) $rank;"
    $lines = $sql | docker compose run --rm --no-deps -T --entrypoint sh postgres -c ($psql + ' -t -A')
    if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE bei Box $box" }
    $lines = @($lines)
    $times = @($lines | Select-String 'Execution Time: ([0-9.]+)' | ForEach-Object { $_.Matches[0].Groups[1].Value })
    if ($times.Count -ne 2) { throw "Box ${box}: zwei Ausfuehrungszeiten erwartet, gefunden $($times.Count)" }
    $rows += "$box,$($lines[0]),$($times[0]),$($times[1])"
    @($lines | Select-Object -Skip 1) | Out-File -Encoding utf8 (Join-Path $out ('plan_' + $box + '.txt'))
    Write-Host ('{0,-6} {1,6} Treffer, Zaehlung {2} ms, Rang {3} ms' -f $box, $lines[0], $times[0], $times[1])
}
$rows | Out-File -Encoding utf8 (Join-Path $out 'boxen.csv')
foreach ($box in $boxes.Keys) {
    Write-Host "--- Plan $box ---"
    Get-Content (Join-Path $out ('plan_' + $box + '.txt')) | ForEach-Object { Write-Host $_ }
}
Get-Content (Join-Path $out 'boxen.csv')
```
<!-- /local-check -->

Erwartet:

- `sichtbar.csv`: eine Zeile je Art (heute `map_wms`, 1 050 sichtbare Blöcke nach §2.5a), `without_extent` überall 0.
- `boxen.csv`: Treffer und Zeiten für drei Boxen; die Pläne nennen `earthx_listed_display_search_extent_idx` (bei so wenigen Blöcken kann der
  Planer auch von den Blöcken aus beginnen; dann zählt die Zahl ohne `search_extent`).

## 10. Fragen an Otto — beantwortet am 2026-12-02

**Antworten (Otto, 02.12.2026, #497):**

- F1–F5 und F8: jeweils **1**.
- **F6: 2,** bei K5 kein Zuschnitt; das Bild bleibt ganz, der Umriss der AOI liegt darüber (§4.3).
- **F7: 1,** „Map images“ mit Seiten statt Scrollen. Die scrollende Trefferliste der Szenen bleibt unberührt und kommt
  als eigener Punkt ins Backlog (§12).
- **Auslegung, gilt bis Otto widerspricht:**
  - F4 = 1 schließt die Zählung in A12a ein (F4 Punkt 2, Empfehlung).
  - F7 = 1 schließt die Empfehlungen zu Punkt 1 („Map images“ von Anfang an in „Search and area“) und Punkt 3
    (vorläufige Ansicht mit „Temporary“) ein.
  - F8 = 1 schließt Punkt 2 (ein gemeinsamer Abschnitt mit Marke je Zeile) ein.
- Grenze, Index und F2 sind gegen Ottos Prüflauf geprüft (§2.5a):
  - Die Grenze 10 000 bleibt, als Wert der Konfiguration.
  - Der Index liegt auf der neuen Spalte `search_extent` statt auf `bounds`.
  - F2 = 1 betrifft 26 % der sichtbaren Blöcke.

Die Fragen im Wortlaut der Vorlage:

**F1 — Wie kommen Anzeige-Einträge in die Suche (§2.1, §2.2)?**
1. Beides: der feste Eintrag „Map images“ in „Search and area“ findet alle Kartenbilder in der AOI, dazu einzelne
   Einträge über „Add“. Schnittstelle ist die Collection Search mit dem Filter `display` **(Empfehlung)**
2. Nur „Map images“ (gemischte Treffer), kein „Add“ für einzelne Einträge
3. Nur einzelne Einträge über „Add“; Entdecken bleibt beim Data catalogue
4. Wie 1, aber als virtuelle Collection in `/stac/search` mit erfundenen Items

**Antwort F1 (Otto, 2026-12-02): 1.**

**F2 — Ein Eintrag ohne eigenen Fußabdruck (§2.6)?**
1. Für die Suche gilt die Ausdehnung des Blocks aus den Capabilities, die die Lageprüfung bestanden hat. Der Data
   catalogue bleibt, wie er ist **(Empfehlung)**
2. Wie im Data catalogue: Ohne Fußabdruck findet ihn keine AOI
3. Wie 1, und der Data catalogue übernimmt dieselbe Regel für Einträge mit Bild

**Antwort F2 (Otto, 2026-12-02): 1.**

**F3 — Rangfolge der gemischten Treffer (§2.4, §2.5)?**
1. Passgenauigkeit (Rechtecke), dann Titel. Ab 10 000 Treffern nach Titel, mit eigenem Kopf „Map images by title“;
   neuer Teil-Index auf `bounds` **(Empfehlung)**
2. Immer nach Titel, wie der Data catalogue
3. Immer Passgenauigkeit, ohne Grenze. Gemessen bei 10⁵ sichtbaren Blöcken bis 0,8 s für eine Deutschland-AOI, bei 10⁶
   bis 4 s

**Antwort F3 (Otto, 2026-12-02): 1.**

**F4 — Zeitraum (§3)?**
1. Zeitraum des Eintrags wie im Data catalogue; ein Eintrag ohne Zeitraum bleibt und trägt den Grund im Tooltip; die
   Probe zählt WMS und WMTS mit Zeitachse. Eine eigene Aufgabe für TIME im Block entsteht, wenn bei K1–K5 mehr als 5 %
   oder mehr als 500 der geprüften Kartendienste eine Zeitachse haben (Schwelle wie `adr/0039` §4.1) **(Empfehlung)**
2. Wie 1, ohne Zählung
3. TIME gleich mitbauen (Probe, Spalte, Kachel, Zeitleiste)

Punkt 2 zu F4: die Zählung in A12a **(Empfehlung)** oder als eigener kleiner PR vor dem nächsten Harvest-Lauf.

**Antwort F4 (Otto, 2026-12-02): 1.**

**F5 — Zuschnitt auf die AOI (§4)?**
1. Im Browser über `earthx-clip` wie bei Raster-Ebenen; Route und `gateway` unverändert **(Empfehlung)**
2. In der Kachelroute auf dem Server
3. Kein Zuschnitt, nur der Umriss der AOI über dem Bild

**Antwort F5 (Otto, 2026-12-02): 1.**

**F6 — Zuschnitt bei K5 (`display_unmodified`, §4.3)?**
1. Ja: Der Server gibt das Bild unverändert weiter; die Maske im Browser ist ein Ausschnitt der Ansicht, keine
   Bearbeitung [A, kein Rechtsrat] **(Empfehlung)**
2. Nein: K5-Einträge erscheinen in der Suche, aber ihre Ebene bleibt ungeschnitten
3. K5-Einträge erscheinen nicht in der Suche

**Antwort F6 (Otto, 2026-12-02): 2.** Bei K5 kein Zuschnitt; das Bild bleibt ganz, der Umriss der AOI liegt darüber.

**F7 — Oberfläche (§5)?**
1. „Map images“ steht von Anfang an in „Search and area“ (wie ein aufgenommener Datensatz, mit „Remove“) **(Empfehlung)**;
   Alternative: erst nach „Add“ im Data catalogue
2. Der Abschnitt „Map images“ blättert mit `Pager` und scrollt nicht **(Empfehlung)**. Die Liste der Szenen scrollt heute
   (`index.css:1593-1602`), obwohl der Leitfaden §9 sagt: „Das Panel scrollt nie wegen seines Inhalts“, mit der
   Seitenleiste als einziger Ausnahme. Soll die Liste der Szenen bei Gelegenheit auch blättern, oder ist eine Liste in
   einem Panel eine zweite Ausnahme?
3. Die gewählte Zeile zeigt sofort eine vorläufige Ansicht mit „Temporary“, „Add to layers“ heftet sie an
   **(Empfehlung)**; Alternative: Bild erst nach „Add to layers“

**Antwort F7 (Otto, 2026-12-02): 1.** Seiten statt Scrollen; die Liste der Szenen bleibt unberührt und kommt als eigener Punkt ins Backlog.

**F8 — Vektoren (§6)?**
1. Später als A12c, nach dem Merge von #487 und A4b; der Filter nimmt `vector` dann auf **(Empfehlung)**
2. Gleich mit in A12

Punkt 2 zu F8: Mit Vektoren ein gemeinsamer Abschnitt mit Marke je Zeile („Map image“, „Vector“) **(Empfehlung)**, oder
je Art ein Abschnitt.

**Antwort F8 (Otto, 2026-12-02): 1.**

## 10a. A12a: Umsetzung und Antworten (Stand 02.12.2026)

Gebaut nach §8, ein PR (#499). Was dabei festgelegt wurde, ohne dass der Plan es nennt:

- **Migration 046** `046_display_search_extent.sql` mit Rückweg in `down/` (044 gehört A4, 045 dem PR #498).
- **`search_extent`:** `catalog-load` schreibt die Spalte im Schritt `display blocks` nach dem Rest, nur bei Änderung. Der erste Lauf nach der
  Migration füllt jeden vorhandenen Block, in jedem Zustand: eine leere Spalte ist von jedem Wert verschieden (Test). Ein Block ohne
  Ausdehnung (Vektor vor dem Import) hat keine und wird mit AOI nicht gefunden.
- **Sichtbar** heißt in der Suche wie in der Kachelroute: `servable_sql` (`catalog/display_checks.py`) legt dieselbe Regel als SQL
  neben `_SERVABLE`; die Lizenzen rechnet Python (Stufe je Teil einer `license_ref`, `paid_offer` eingeschlossen), gesperrte Hosts
  gehen in beiden Schreibweisen (IDNA und Unicode) ein. Ein Test vergleicht beide für alle Kombinationen. Grenze: SQL kennt die
  IDNA-2003-Abbildung (`straße` zu `strasse`) nicht (Otto, 02.12.2026: in Ordnung).
- **Ordnung:** Die erste Seite zählt bis zum Größeren von `MAX_COUNTED` und `search_rank_up_to` (neuer Schlüssel in
  `display_rules.yaml`, 10 000) und wählt danach die Ordnung. Die Marke nennt sie (`["f", Passgenauigkeit, Titel, Kennung]` oder
  `["t", Titel, Kennung]`); die Passgenauigkeit steht darin als ganze Zahl in Milliardsteln. Spätere Seiten zählen nichts und
  haben kein `numberMatched`, wie die Seiten des Katalogs.
- **AOI ohne Fläche** (Punkt, Linie): Es gibt keine Überlappung zu messen; die kleinste Ausdehnung kommt zuerst (`1 / (1 + Fläche)`), dann Titel
  und Kennung (A12a-F3 = 2).
- **Antwort:** `earthx:order` (`fit` oder `title`), damit das Frontend den Kopf „by fit“ bzw. „by title“ ohne Schätzung wählt.
- **Zeitachse (T-b):** `Dimension name="time"` am gewählten WMS-Layer oder an einem umschließenden, bzw. WMTS-`Dimension`
  mit Kennung `time`, groß oder klein; gezählt je Profil und Lizenzklasse in `anzeige.md` gegen die Kartendienste mit Block.
  Die Kachel fragt weiter ohne `TIME`.
- **Index (EXPLAIN-Test):** Mit 10 % sichtbaren Blöcken unter 30 000 Einträgen wählt der Planer den Index auf `search_extent`
  und nicht den auf `footprint`.
- **Volle Einträge:** Eine gelistete Zeile mit der Kennung eines vollen Eintrags ist kein Treffer (bis zum nächsten Lauf gewinnt der volle).

**Antworten (Otto, 02.12.2026):**

- **A12a-F1 = 1:** `display` zusammen mit `q` kommt später als eigener kleiner PR; bis dahin antwortet die Route mit `400`.
- **A12a-F2 = 1:** Das Feld `earthx:order` bleibt.
- **A12a-F3 = 2:** Bei einer AOI ohne Fläche kommt die kleinste Ausdehnung zuerst, dann Titel (oben).
- **A12a-F4 = 1:** `ids` höchstens 1 000, nur mit `display`.
- **A12a-F5 = 2:** Prüflauf `a12a-index` nach dem Merge (§9a).
- **A12a-F6 = 1:** #498 wurde zuerst gemergt; `main` ist in den Branch gemergt (kein Rebase, weil nie force-gepusht wird), 045 steht vor 046.

## 10b. A12b: Umsetzung und Fragen (Stand 02.12.2026)

Gebaut nach §8, zwei gestapelte PRs. **PR 1** (`claude/compassionate-goodall-5j508v`): Begriffe im Leitfaden, „Map images“ in „Search and area“, der zweite
Aufruf in `runSearch`, der Abschnitt in „Search results“, Umriss der gewählten Zeile. **PR 2** (Ansicht, „Add to layers“, Zuschnitt, K5, „Add“ im Data
catalogue) folgt auf Basis von PR 1. Was dabei festgelegt wurde, ohne dass der Plan es nennt:

- **Kachel:** „Map images“ ist die erste Kachel von „Search and area“ (`MapImagesTile`, Klasse `map-images`), mit dem Bauteil der Datensätze, ohne Marke und
  ohne Tooltip. Sie zählt auf den Seiten wie ein Datensatz; ein Datensatz steht damit eine Stelle weiter hinten. Gewählt wird sie wie ein Datensatz: genau ein
  Eintrag, mit „Select multiple datasets“ neben Datensätzen. Jede neue Wahl nimmt die Ergebnisse der letzten Suche mit, auch die der Kartenbilder.
- **Suche:** `runSearch` fragt `POST /stac/collections` mit `display: ["map"]`, der AOI als `intersects` (Rechteck als `bbox`) und dem Zeitraum des Panels im
  Body, nie in der Adresse, neben der Suche der Datensätze oder allein; `searching` endet mit beiden. Die erste Gruppe hat 100 Einträge, die nächste wird mit
  dem Token der Antwort geholt, wenn eine Seite hinter den geladenen liegt. Eine Antwort, die nach „Clear“ oder einer neuen Suche eintrifft, wird verworfen.
  Scheitert eine der beiden Suchen, bleibt die andere stehen. „Retry“ fragt dasselbe noch einmal, nicht, was das Panel jetzt hält. Ein Szenenname sucht nur
  Datensätze: mit ihm und nur „Map images“ gewählt ist „Search“ gesperrt („Choose a dataset to search“).
- **Abschnitt:** „Map images“ ist ein Eintrag im Umschalter „Showing dataset“, hinter den Datensätzen, mit der Zahl der Treffer (über 10 000 ohne genaue Zahl:
  „10,000+“). Geöffnet ist er, wo der Nutzer ihn wählte oder kein Datensatz Szenen zeigt; wo er allein ist, ist der Umschalter keine Liste. Das Auge und „to
  top“ der Szenen fehlen in seinem Kopf. Kopf der Liste „Map images by fit“ bzw. „by title“ aus `earthx:order`, mit (i) für das, was „fit“ heißt.
- **Zeile:** Titel (bei Überlänge gekürzt, voller Text per `data-tip-cut`) mit der Marke „Map image“ in einer Zeile, darunter Herausgeber und Zeitraum
  („2019-01-01 – 2023-12-31“, offenes Ende „today“ wie im Data catalogue, leer ohne Zeitraum). Ohne Zeitraum steht der Grund „No time extent: shown for any
  period“ im Tooltip der zweiten Zeile.
- **Seiten:** `Pager` im Kopf der Liste; eine Seite hat so viele Zeilen, wie der Platz unter dem Kopf ohne Scrollen hält (`rowsThatFit`, gemessen an einer
  Zeile, nie an einer Seite ohne Zeile). Gemerkt wird die Stelle der ersten Zeile der Seite, nicht die Seitennummer: Sie bleibt bei einer Änderung der Größe
  und beim erneuten Einhängen des Abschnitts auf der Seite. Wo keine weitere Gruppe kommt, gelten die Seiten der geladenen Treffer, auch wenn die Zahl der
  Antwort größer war. Scheitert eine spätere Gruppe, steht an der Stelle der Seite der Grund mit „Retry“ (gleiche Marke); die Seiten davor bleiben. Die Liste
  der Szenen ist unberührt.
- **Retry der ersten Gruppe:** Der Abschnitt bleibt stehen, der Knopf heißt „Loading…“ und ist gesperrt, bis die Antwort da ist.
- **Datumsfelder:** Mit „Map images“ gewählt sperrt kein Datensatz ohne Zeitachse die Felder (Plan §3: „Map images“ sperrt sie nicht). Die Felder tragen dann
  weiter die Tage, die eine Wahl von Datensätzen einträgt (A12b-F5).
- **Scheitert die Suche der Datensätze,** bleibt der Abschnitt der Kartenbilder mit seinem Panel stehen, in welcher Reihenfolge die Antworten auch kommen.
- **Umriss:** Die Ausdehnung des Blocks der gewählten Zeilen steht auf der Karte in der Linie der gewählten Szenen (ein Quelle, `syncMapImageOutlines`); eine
  Ausdehnung über den Antimeridian wird in zwei Teile geschnitten.
- **Browser-Check:** `frontend/e2e/map-images-search.cjs` (neu); `frontend/e2e/dataset-pages.cjs` rechnet die Kachel mit.

**Fragen an Otto (A12b, PR 1), beantwortet am 02.12.2026:** F1 bis F5 jeweils 1, F2 mit der Stufe „Simple“. Die Fragen im Wortlaut:

**A12b-F1 — Wo wird „Map images“ aus „Search and area“ genommen und wieder aufgenommen?** Der Plan (§5.1) sagt: „Remove“ wie bei einem Datensatz, „Add“ im
Data catalogue bringt es zurück. „Remove“ und „Add“ stehen heute aber an den Zeilen des Data catalogue, und „Map images“ ist kein Datensatz mit Zeile. Dieser
Teil war angehalten.
1. Eine feste Zeile „Map images“ am Kopf des Data catalogue mit „Add“ bzw. „Remove“, sonst wie die Zeilen der Datensätze **(Empfehlung)**
2. Ein „Remove“ an der Kachel selbst; „Add dataset“ bringt es zurück
3. Die Kachel bleibt immer da, nie zu entfernen

**Antwort A12b-F1 (Otto, 2026-12-02): 1.** Gebaut: Der Data catalogue hat über den Gruppen eine feste Zeile „Map images“ (ohne Details) mit „Remove“ bzw. „Add“. „Remove“ nimmt die
Kachel aus „Search and area“, nimmt die Wahl zurück und lässt die Ergebnisse stehen (wie bei einem Datensatz); gesperrt mit „Wait until the search is finished“, solange
eine Suche mit ihr läuft. Der Zustand liegt je Browser unter `earthx.mapimages` (`0` = entfernt); ohne Speicher ist sie da.

**A12b-F2 — Stufe des Tooltips „No time extent: shown for any period“?**
1. „Advanced“, wie jeder Tooltip an einer Zeile, die kein gesperrter Grund ist (Leitfaden §8a); in der Vorgabe „Simple“ erscheint er nicht **(Empfehlung)**
2. „Simple“: Er erscheint immer. 74 % der Kartenbilder haben keinen Zeitraum (§2.5a); die Ausnahme käme in den Leitfaden §8a

**Antwort A12b-F2 (Otto, 2026-12-02): Stufe „Simple“, der Tooltip erscheint immer,** sonst wirkt das Verhalten wie ein Fehler. Gebaut; Ausnahme in Leitfaden §8a.

**A12b-F3 — Platz der Kachel?**
1. Erste Kachel, damit sie auf der ersten Seite steht, auch bei vielen Datensätzen **(Empfehlung)**
2. Nach den Datensätzen, vor „Add dataset“

**Antwort A12b-F3 (Otto, 2026-12-02): 1.**

**A12b-F5 — Zeitraum der Kartenbilder, wenn die Felder von einem Datensatz gefüllt sind?** Eine Wahl von Datensätzen füllt die Felder mit deren Tagen
(UI-05); mit „Map images“ daneben gilt dieser Zeitraum auch für die Kartenbilder. Nur ein Eintrag mit Zeitraum, der ihn nicht schneidet, fällt dann heraus (74 %
haben keinen, §2.5a).
1. Es bleibt so; wer es anders will, leert die Felder **(Empfehlung)**
2. „Map images“ ignoriert die vorbelegten Tage und nimmt nur, was der Nutzer selbst tippt (braucht eine Merkgröße „vom Nutzer gesetzt“)

**Antwort A12b-F5 (Otto, 2026-12-02): 1.**

**A12b-F4 — „Select multiple datasets“ endet, mit einem Datensatz und „Map images“ gewählt?**
1. Der Datensatz bleibt, „Map images“ geht (wie heute, wo der zuletzt gewählte Datensatz bleibt) **(Empfehlung)**
2. Der zuletzt gewählte Eintrag bleibt, auch wenn es „Map images“ ist (braucht eine Merkgröße)

**Antwort A12b-F4 (Otto, 2026-12-02): 1.**

## 10c. A12b PR 2: Ansicht, Ebene, Zuschnitt (Stand 02.12.2026)

Gebaut auf dem Branch von PR 1. Was dabei festgelegt wurde, ohne dass der Plan es nennt:

- **Ansicht:** Jede gewählte Zeile zeigt sofort ihr Bild (`mapImageView.ts`): eine eigene Schicht je Zeile, über den Ebenen und über „Search results“, die zuletzt
  gewählte oben. „Höchstens eine Ansicht zugleich“ (§5.3) heißt hier: **eine** Ansicht für alle gewählten Zeilen, in der Seitenleiste (`MapImagesView`); sie geht
  mit dem roten x oder mit dem Abwählen der letzten Zeile. Ein Bild, das eine Ebene mit derselben AOI hält, zeichnet die Ebene, nicht die Ansicht.
- **AOI der Ansicht:** die AOI der Suche (`mapImages.aoi`), nicht die des Panels danach.
- **Seitenleiste:** Die Ansicht der Kartenbilder geht vor der Ansicht der Szenen und den Einstellungen eines Ergebnisses, hinter den Attributen eines angeklickten
  Objekts (A12b-F6). „Temporary“ steht, solange eine gewählte Zeile keine Ebene hat.
- **„Add to layers“:** eine Ebene je gewählter Zeile ohne Ebene (gleicher Eintrag, gleiche AOI), die zuletzt gewählte oben; mit mehreren heißt der Knopf „Add all to
  layers“. Ebenen derselben Zeile mit anderer AOI sind eine neue Ebene.
- **Zuschnitt:** im Browser mit `earthx-clip` (`clipTileUrl`), die Route bleibt, die AOI steht in keiner Adresse. Die Ebene hat `restore.aoi` und
  `cropToAoi: true`; „Zoom to layer“ passt auf die AOI.
- **K5 (F6 = 2):** `display_unmodified` wird nicht zugeschnitten (`cropToAoi: false`); die Rasterquelle trägt `outline` (die AOI), die Karte zeichnet eine Linie über das
  Bild mit dem Paint der AOI-Linie (`AOI_LINE_PAINT`, keine neue Farbe), die mit dem Auge der Ebene geht und nichts von ihrer Deckkraft nimmt. Das gilt in der Ansicht wie in
  der Ebene.
- **Punkt als AOI:** Ein Bild hat kein Raster, auf das ein Punkt zuschneiden könnte: Es steht ganz, ohne Zuschnitt und ohne Umriss; die Ebene merkt sich den Punkt
  (A12b-F7).
- **Permalink:** Ein Permalink hält die Rezeptur eines Jobs und die Karte (`permalink.ts`), keine Ebenen; es gibt nichts zu ändern.
- **Nicht Teil von A12b:** „Add“ einzelner Einträge im Data catalogue (E-a) und „Addable only“ mit Bild sind die Folgeaufgabe A12d (A12b-F8).
- **Browser-Check:** `frontend/e2e/map-images-view.cjs` (neu).

**A12b-F6 — Welche Ansicht hat die Seitenleiste, wenn eine Zeile gewählt ist und eine Ansicht von Szenen offen ist?**
1. Die zuletzt gewählte Sache: die Kartenbilder, solange eine Zeile gewählt ist **(Empfehlung, gebaut)**
2. Die Ansicht der Szenen bleibt, die Kartenbilder sind nur auf der Karte (ohne „Add to layers“)

**A12b-F7 — AOI ist ein Punkt?**
1. Das Bild bleibt ganz, ohne Zuschnitt und Umriss **(Empfehlung, gebaut)**
2. Das Bild wird auf den Punkt zugeschnitten und verschwindet damit
3. Eine Suche mit einem Punkt findet keine Kartenbilder

**A12b-F6 und F7: beantwortet am 02.12.2026, jeweils 1** (gebaut, wie oben beschrieben).

**A12b-F8 — „Add“ einzelner Einträge im Data catalogue (E-a) und „Addable only“ mit Bild:** beantwortet am 02.12.2026. Es gibt keinen PR 3, eine Aufgabe hat höchstens zwei
PRs. Der Teil wird die Folgeaufgabe **A12d** (§8, §12) mit `entry=addable` im Backend. A12b baut davon nichts; was der Plan dort offen lässt (Ablage der aufgenommenen
Einträge, Mischung ihrer Zeilen mit denen von „Map images“) klärt der Plan von A12d.

## 10d. A12e: WMS sauber (ersetzt A12d; Otto, 02.12.2026)

**Auftrag:** Ottos Test vom 02.12.2026 mit seinen Entscheidungen 1–5 (unten E1–E5). A12e ersetzt die Folgeaufgabe A12d (§8): „Add“ einzelner
Einträge kommt hier mit, als Teil der Kategorie „WMS“ im Data catalogue. Stufe B, Backend und Frontend, zwei gestapelte PRs (PR 2 auf PR 1).
Kein Download von WMS (Stufe „Anzeige“, NM4-33). Keine Quelle abgerufen (`adr/0002`).

### 10d.1 Befund (Ottos Test, `zuerich.txt`) [M, Ottos Lauf; P]

Eine AOI in Zürich fand acht deutsche Dienste:

| Fall | Beispiel | Breite × Höhe der Fläche | eigener Fußabdruck | Ursache im Code |
|---|---|---|---|---|
| (a) Capabilities viel zu groß | „Radverkehrskonzept Kreis Viersen“ | 145,6° × 74,2° ab −60,7°/−1,2° | nein | `search_extent` ist ohne Fußabdruck `bounds` aus den Capabilities (`display_store.py`, `_SEARCH_EXTENT`); die Lageprüfung verlangt nur, dass `bounds` die Box der Regionen schneidet (`check_bounds`, `display_tiles.py:391-402`) |
| (b) Rechteck eines Staats | geologische Karten, Bodenkarten, GRSN | rund 10° × 8° ab 5–5,6° O / 47–47,2° N | ja (das Rechteck) | Fußabdruck und `search_extent` sind das Rechteck 5–15° O / 47–55° N; es deckt die Nordschweiz. Der genaue Test (`ST_Intersects(coalesce(e.footprint, d.search_extent), AOI)`, `display_search.py`) bestätigt den Treffer |

**Zu (b) [P, A]:** `earthx:regions` eines geernteten Eintrags mit eigener Geometrie wird aus dem Fußabdruck abgeleitet (`REGIONS_OF`,
`listed_store.py`; `regions=None` bei `basis == "source"`, `report.py:301`). Das Rechteck schneidet die Umrisse von DE und seinen Nachbarn; seine
Regionen nennen also auch CH. Ein Beschnitt mit allen Regionen des Eintrags ließe Zürich darum drin. Das Portal, aus dem geerntet wurde, hat einen
Staat (`country` der Quelle, z. B. `govdata.yaml`: `DE`); den nutzt schon die Stufe `catalog` der Ausdehnung (`enrich.py`). Daraus F1.

### 10d.2 Was gebaut wird

**E1 — Suchfläche mit der Region beschneiden (PR 1).**

- Neue Spalten im Anzeige-Block (Migration 047, additiv, Rückweg in `down/`): `search_area geometry(MultiPolygon, 4326)` (die Fläche, die eine AOI
  genau trifft) und `search_note text` (`region_only`, wo nur die Region gilt). `search_extent` bleibt die Box, jetzt die Hülle von `search_area`;
  der Teil-Index aus 046 und die Passgenauigkeit (§2.4) rechnen weiter mit ihr.
- **Region des Eintrags:** die Codes in `regions`; ein Staat fällt weg, wo eine seiner Untereinheiten daneben steht (wie `named_codes`, `enrich.py`).
  Hat die Quelle einen Staat (`country`), zählen nur die Codes dieses Staats (F1). Umrisse aus `earthx_region` (aus `regions.json`, Natural Earth,
  schon vereinfacht: 0,02° bei Staaten, 0,002° bei Untereinheiten), um diese Toleranz gepuffert, damit ein Eintrag an der Grenze durch die
  Vereinfachung nicht wegfällt (F2).
- **Fläche:**
  - Fußabdruck, sonst `bounds`, geschnitten mit der Region.
  - **Passt die Capabilities-Fläche nicht zur Region** (ohne eigenen Fußabdruck: `bounds` mehr als zehnmal so groß wie die Hülle der Region,
    derselbe Faktor wie `extent_mismatch`, `display_tiles.py:406`, oder ohne Schnitt mit ihr): Es gilt nur die Region, `search_note = region_only`.
  - **Ohne Region** (keine Codes, oder keiner im Staat der Quelle): wie heute, der Fußabdruck bzw. `bounds`, ohne Notiz.
- **Treffer:** Vorfilter `search_extent && AOI` (Index wie bisher), genau `ST_Intersects(search_area, AOI)`. Der genaue Test liest damit nicht mehr
  den aktuellen Fußabdruck, sondern die Fläche des letzten `catalog-load` (dieselbe Frist wie §2.6).
- **`catalog-load`** schreibt beide Spalten im Schritt `display blocks`, nur bei Änderung. Weil die Spalten nach der Migration leer sind, rechnet der
  erste Lauf alle vorhandenen Blöcke einmal neu (E1: „alle vorhandenen Blöcke einmal neu“). Die Ausgabe nennt die Zahl der geschriebenen Blöcke und
  die Zahl mit `region_only` („im Ergebnis des Laufs gezählt“). Keine Kennung, keine Fläche im Log.
- **Rangfolge:** unverändert, mit der neuen Box.

**E2 — Name „WMS“ (PR 2).** Der feste Eintrag in „Search and area“, der Abschnitt in „Search results“ (Kopf „WMS by fit“ / „WMS by title“) und die
Marke je Zeile heißen „WMS“. Die Suche fragt nur noch Blöcke der Art `map_wms`: dafür nimmt `display` den Wert `wms` (PR 1); `map` bleibt für fremde
Clients. WMTS und Vektoren bekommen später eigene Namen und Kategorien; der gemeinsame Abschnitt für Vektoren aus F8 Punkt 2 entfällt (§6).
Die Ebene trägt die Marke ihrer Art: „WMS“ bei `map_wms`; eine andere Art behält „Map image“, bis ihr Name entschieden ist.

**E3 — Kategorie „WMS“ im Data catalogue (PR 2).**

- Die feste Zeile „Map images“ (A12b-F1) wird die Gruppe „WMS“ über den anderen Gruppen. Ihre erste Zeile ist „WMS“ mit „Add“ bzw. „Remove“ für die
  Kachel; ein Klick auf den Namen zeigt rechts die Beschreibung (F3). Darunter die Einträge mit sichtbarem WMS-Block, seitenweise wie jede Gruppe,
  geladen über `display: ["wms"]`.
- **Beschreibung** (Englisch, kein Hinweistext unter der Gruppe, sondern der Text der Angaben wie bei einem Eintrag): „A WMS (Web Map Service) is a
  service that draws map images on request. These are the providers’ own maps, shown as the provider draws them: for viewing only, without
  processing and without download.“
- **Je Eintrag** „Add“ (bzw. „Remove“) und „Show on map“, dazu „Source“. „Add“ nimmt den Eintrag als Kachel mit der Marke „WMS“ in „Search and area“
  auf, ohne ihn zu wählen; je Browser unter einem eigenen Schlüssel `earthx.wms` (nicht `earthx.datasets`, nicht `earthx.mapimages`), mit Kennung und
  Titel, damit die Kachel ohne Anfrage ihren Namen hat.
- **Ein Eintrag mit WMS-Block** steht weiter auch in der Gruppe seines Themas, dort mit denselben Knöpfen (F4).
- **„Addable only“** zeigt die Gruppe „WMS“ weiter, denn jeder ihrer Einträge ist aufzunehmen; die übrigen gelisteten Einträge fehlen wie heute
  (`entry=full`). Ein Wert `entry=addable` im Backend entfällt damit (F5).
- **Suche:** Gewählte einzelne Einträge suchen mit `ids` (A12a-F4); mit der Kachel „WMS“ gewählt sucht die Suche alle (die einzelnen sind darin).
  Alle Treffer stehen im einen Abschnitt „WMS“, ohne Unterschied der Zeilen (F6).

**E4 — Marke „No legend“ (PR 2).** Eine Zeile von „WMS“ ohne Legende (`earthx:display.legend` falsch) trägt die Marke „No legend“ neben „WMS“.

**E5 — Link „Source“.**

- **PR 2:** Jede Zeile von „WMS“ hat den Link „Source“ (`earthx:listing.source_url`, nur `https`), als kleiner Knopf am Ende der Zeile; ein Klick
  darauf wählt die Zeile nicht.
- **PR 1, Regel (Otto 17.11.2026, Nachtrag 02.12.2026):** so direkt wie möglich, Viewer oder Download, sonst die Seite des Datensatzes. **Ein
  Maschinen-Endpunkt ist nie „Source“:** CSW (Pfad `csw`, `service=csw`, `request=GetRecords`, `GetRecordById`, `outputSchema`), Capabilities
  (`request=GetCapabilities`, `service=wms|wmts|wfs|wcs`, OGC-Pfade), reine XML-Antworten (ISO 19139, Endung `.xml`/`.rdf`, Format-Parameter
  `xml`/`rdf`), dazu seit dem 03.12.2026 Kennungen, die erst auf Metadaten weiterleiten (`registry.gdi-de.org/id/…`, `geoportal.sachsen.de/md/…`, §10d.4).
  Eine Stelle, `machine_endpoint` in `discovery/links.py`, gilt für jeden Rang und jede Quelle; die Liste aus dem Nachtrag vom
  23.11.2026 (`api_pattern`) geht darin auf. **Rückfall** ist die Seite des Datensatzes im Portal, aus dem geerntet wurde (Rang 3, `catalog_page`).
  Die Seite im Portal prüft die Regel nicht: Ihre Form steht je Quelle in `catalog_page`, eine Entscheidung in Git;
  `bev-atom.yaml` nennt dort einen GeoNetwork-Datensatz (`/srv/api/records/{id}`), der im Browser eine Seite zeigt (F7).
- **Alle gelisteten Einträge:** Die Regel ändert `links.py` und damit die Version der Extraktoren jeder Quelle (`extract.py`, `_code_fingerprint`): Der
  nächste Harvest leitet jeden Fund mit gespeicherter Rohantwort neu ab, ohne Anfrage. Die Handeinträge unter `listed/` prüft ein Test.
- **Zählung vorher:** Prüflauf `a12e-links` (§10d.4) auf Ottos Bestand.

### 10d.3 Schnitt

| | PR | Inhalt | Stufe |
|---|---|---|---|
| 1 | Backend (`claude/keen-galileo-7lrb9f`) | dieser Abschnitt, Entscheidungslog; Migration 047; `catalog-load` (Fläche, Notiz, Zahl); Suche über `search_area`; `display: ["wms"]`; Regel „Source“ (`machine_endpoint`); Tests mit Fehlerfällen; Nachtrag `adr/0026` §17; Prüflauf `a12e-links` | B |
| 2 | Frontend, auf PR 1 | Leitfaden (Begriffe „WMS“, „No legend“, Gruppe „WMS“); Umbenennung; Gruppe „WMS“ mit Beschreibung, „Add“, „Show on map“, „Source“; Kacheln einzelner Einträge, Suche mit `ids`; Marke „No legend“; „Source“ je Zeile; Browser-Checks | B |

### 10d.4 Prüflauf bei Otto: Links „Source“, die Maschinen-Endpunkte sind (`a12e-links`)

**Zweck (E5):** Zählt auf deinem Bestand, wie viele gelistete Einträge heute einen Link „Source“ haben, der ein Maschinen-Endpunkt oder eine Kennung
mit Weiterleitung auf Metadaten ist, je Quelle, Rang des Links und Art, und wie viele davon einen sichtbaren WMS-Block haben. Seit dem Nachtrag vom
03.12.2026 nennt er dazu die 20 häufigsten Hosts der Links „Source“ mit ihrem ersten Pfadstück und (F15) die 20 häufigsten Paare aus Host des Links
und Host nach den Weiterleitungen der Linkprüfung (`earthx_link_check.final_host`), damit weitere Auflöser wie `registry.gdi-de.org/id/` auffallen. Er läuft auf dem Stand vor dem nächsten Harvest und liest nur. Die Ausgabe nennt Zahlen, Namen der Quellen (`govdata` usw.), Arten, Hosts
und erste Pfadstücke; ein Pfadstück, das eine Kennung sein kann (Ziffern und länger als drei Zeichen, länger als 40 Zeichen oder mit `%`, `.`, `=`,
`;`), steht als `/{id}`. Keine Kennung, keine volle Adresse.

**Aufruf** aus dem Wurzelverzeichnis (PR #507):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 507 -Name a12e-links
```

<!-- local-check:a12e-links -->
```powershell
$ErrorActionPreference = 'Continue'
Remove-Item -LiteralPath (Join-Path $out 'links.csv') -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $out 'hosts.csv') -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path $out 'redirects.csv') -ErrorAction SilentlyContinue
$psql = 'PGPASSWORD=$POSTGRES_PASSWORD psql -h postgres -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB -A -F , -P footer=off'
$base = @'
WITH l AS (
  SELECT e.dataset_id, e.source_id, e.state,
         coalesce(e.content #>> '{earthx:listing,source_rank}', '-') AS link_rank,
         coalesce(e.content #>> '{earthx:listing,source_url}',
                  (SELECT x ->> 'href' FROM jsonb_array_elements(e.content -> 'links') x WHERE x ->> 'rel' = 'via' LIMIT 1)) AS url,
         EXISTS (SELECT 1 FROM public.earthx_listed_display d
                 WHERE d.dataset_id = e.dataset_id AND d.kind = 'map_wms' AND d.state = 'display_visible') AS wms
  FROM public.earthx_listed_entry e
  WHERE e.state NOT IN ('tombstone', 'superseded')
)
'@
$links = $base + @'
, k AS (
  SELECT source_id, state, link_rank, wms,
         CASE WHEN url IS NULL THEN 'none'
              WHEN url ~* '^https?://(registry[.]gdi-de[.]org/id/|geoportal[.]sachsen[.]de/md/)' THEN 'resolver'
              WHEN url ~* '/csw([/?]|$)|[?&]service=csw(&|$)|request=getrecords|getrecordbyid|outputschema=' THEN 'csw'
              WHEN url ~* 'request=getcapabilities|[?&]service=(wms|wmts|wfs|wcs)(&|$)|/(wms|wfs|wcs|wmts|ows)([/?]|$)' THEN 'capabilities'
              WHEN url ~* 'xml_iso19139|[.](xml|rdf)([?#]|$)|[?&](f|format|outputformat)=(xml|rdf|application/xml|text/xml)(&|$)' THEN 'xml'
              WHEN url ~* '/api/hub/|/api/(3/)?action/|/arcgis/rest/|/rest/services([/?]|$)|/srv/api([/?]|$)|/sparql([/?]|$)|/oai([/?]|$)|[?&]verb=|/api([/?]|$)|/api/v[0-9]' THEN 'api'
              ELSE 'page' END AS kind
  FROM l
)
SELECT source_id, state, link_rank, kind, count(*) AS entries, count(*) FILTER (WHERE wms) AS with_wms
FROM k WHERE kind <> 'page' GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4;
'@
$hosts = $base + @'
, h AS (
  SELECT lower(substring(url FROM '^https?://([^/?#:@]+)')) AS host,
         substring(url FROM '^https?://[^/?#]+/([^/?#]*)') AS part, wms
  FROM l WHERE url IS NOT NULL
)
SELECT host,
       CASE WHEN part IS NULL OR part = '' THEN '/'
            WHEN (part ~ '[0-9]' AND length(part) > 3) OR length(part) > 40 OR part ~ '[%.=;]' THEN '/{id}'
            ELSE '/' || lower(part) END AS path,
       count(*) AS entries, count(*) FILTER (WHERE wms) AS with_wms
FROM h GROUP BY 1, 2 ORDER BY 3 DESC, 1, 2 LIMIT 20;
'@
$redirects = $base + @'
, r AS (
  SELECT lower(substring(l.url FROM '^https?://([^/?#:@]+)')) AS link_host, lower(c.final_host) AS final_host, l.wms
  FROM l JOIN public.earthx_link_check c ON c.dataset_id = l.dataset_id AND c.url = l.url
  WHERE c.final_host IS NOT NULL
)
SELECT link_host, final_host, count(*) AS entries, count(*) FILTER (WHERE wms) AS with_wms
FROM r WHERE link_host IS DISTINCT FROM final_host
GROUP BY 1, 2 ORDER BY 3 DESC, 1, 2 LIMIT 20;
'@
Write-Host 'Zaehle Links Source, die Maschinen-Endpunkte oder Kennungen mit Weiterleitung sind (psql) ...'
$lines = $links | docker compose run --rm --no-deps -T --entrypoint sh postgres -c $psql
if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE" }
$lines | Out-File -Encoding utf8 (Join-Path $out 'links.csv')
$published = 0
$wms = 0
$resolver = 0
$resolverPublished = 0
foreach ($row in @($lines | Select-Object -Skip 1)) {
    $cells = "$row".Split(',')
    if ($cells[3] -eq 'resolver') {
        $resolver += [int]$cells[4]
        if ($cells[1] -eq 'published') { $resolverPublished += [int]$cells[4] }
    }
    if ($cells[1] -eq 'published' -and $cells[3] -ne 'none') {
        $published += [int]$cells[4]
        $wms += [int]$cells[5]
    }
}
$lines | ForEach-Object { Write-Host $_ }
Write-Host ('Veroeffentlicht mit Endpunkt oder Kennung als Source: {0}, davon mit sichtbarem WMS: {1}' -f $published, $wms)
Write-Host ('Kennungen mit Weiterleitung (registry.gdi-de.org/id, geoportal.sachsen.de/md): {0}, davon veroeffentlicht: {1}' -f $resolver, $resolverPublished)
Write-Host 'Die 20 haeufigsten Hosts der Links Source mit erstem Pfadstueck (psql) ...'
$top = $hosts | docker compose run --rm --no-deps -T --entrypoint sh postgres -c $psql
if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE" }
$top | Out-File -Encoding utf8 (Join-Path $out 'hosts.csv')
$top | ForEach-Object { Write-Host $_ }
Write-Host 'Die 20 haeufigsten Paare aus Host des Links und Host nach den Weiterleitungen der Linkpruefung (psql) ...'
$moved = $redirects | docker compose run --rm --no-deps -T --entrypoint sh postgres -c $psql
if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE" }
$moved | Out-File -Encoding utf8 (Join-Path $out 'redirects.csv')
$moved | ForEach-Object { Write-Host $_ }
```
<!-- /local-check -->

Erwartet:

- `links.csv` mit den Spalten `source_id,state,link_rank,kind,entries,with_wms`. `kind` ist `resolver` (Kennung mit Weiterleitung, heute
  `registry.gdi-de.org/id/` und `geoportal.sachsen.de/md/`), `csw`, `capabilities`, `xml`, `api` oder `none` (kein Link).
- `hosts.csv` mit den Spalten `host,path,entries,with_wms`: die 20 häufigsten Paare aus Host und erstem Pfadstück über alle Einträge außer
  `tombstone`/`superseded`, die einen Link haben.
- `redirects.csv` mit den Spalten `link_host,final_host,entries,with_wms`: die 20 häufigsten Paare, bei denen die Linkprüfung der heutigen Adresse
  auf einem anderen Host endete. Nur Hosts und Zahlen; ein Eintrag ohne Prüfung seiner heutigen Adresse zählt nicht.
- Zwei Schlusszeilen: die veröffentlichten Einträge mit Endpunkt oder Kennung, und die Kennungen mit Weiterleitung (gesamt und veröffentlicht).
  Nach dem nächsten Harvest mit PR 1 sollen beide 0 sein; ein Rest wären Funde ohne gespeicherte Rohantwort oder Handeinträge.

**Ergebnis (Ottos Lauf vom 03.12.2026, Stand `2c9539a4`, Bestand vor dem nächsten Harvest) [M]:** `links.csv` hat nur den Kopf, keine Zeile.

| Art | Einträge (alle Zustände außer `tombstone`/`superseded`) | davon mit sichtbarem WMS |
|---|---|---|
| `csw` | 0 | 0 |
| `capabilities` | 0 | 0 |
| `xml` | 0 | 0 |
| `api` | 0 | 0 |
| `none` (kein Link) | 0 | 0 |
| veröffentlicht mit Endpunkt (Schlusszeile) | 0 | 0 |

Auswertung:

- **Kein Eintrag hat eine Adresse, die selbst wie ein Maschinen-Endpunkt aussieht.** Die Regel vom 23.11.2026 fing einen Pfad
  `…/csw?REQUEST=GetRecords…` auf Rang 1 und 2 schon ab (Muster „OGC-Pfad“ mit `csw`), und keine Form `catalog_page` (Rang 3) ist eine CSW-Adresse.
- **Kreis Viersen (Otto, 03.12.2026) [M]:** Gespeichert ist eine Kennung der GDI-DE-Registry (`https://registry.gdi-de.org/id/<Kennung>`). Sie
  leitet beim Aufruf auf den CSW-XML-Eintrag weiter; die Adresse selbst trifft kein Muster, deshalb zählte der Lauf sie nicht. Meine Vermutung, die
  Portalseite führe erst zum CSW, war falsch.
- **Folge (Nachtrag 03.12.2026, Otto):** Eine Kennungs-Adresse, die erst auf Metadaten weiterleitet, ist nie „Source“, mindestens
  `registry.gdi-de.org/id/…`. `discovery/links.py` führt solche Auflöser als Host und Pfadanfang in `_METADATA_RESOLVERS`; das Muster steht als
  erstes in `machine_endpoint` und gilt wie die übrigen auf Rang 1 und 2. Rückfall wie bisher: die Seite des Datensatzes im Portal (Rang 3). Andere
  Seiten desselben Hosts und dieselben Wörter an anderer Stelle einer Adresse trifft die Regel nicht. Der Lauf zählt die Kennungen jetzt als
  `resolver` und listet die häufigsten Hosts, damit weitere Auflöser auffallen; ein neuer Auflöser ist eine Zeile in `_METADATA_RESOLVERS` und eine
  Entscheidung Ottos.
- **Nach dem nächsten Harvest:** Die Regel ändert `links.py` und damit die Version der Extraktoren; jeder Fund mit gespeicherter Rohantwort wird ohne
  Anfrage neu abgeleitet. Die Kennungen fallen dann auf die Portalseite zurück; der zweite Lauf soll `resolver` 0 zeigen.
- **`bev-atom` (F7):** `api` ist 0, also führt heute kein Eintrag auf die Form `/srv/api/records/{id}` (sie fiele unter `/srv/api`). Entweder hat
  `bev-atom` keinen gelisteten Eintrag, oder seine Funde haben eine eigene Seite; die Form der Portalseite greift heute nirgends.
- **Grenze des Laufs:** Er sieht nur die gespeicherte Adresse, nicht, wohin sie weiterleitet (kein Abruf, `adr/0002`). Deshalb die Liste der
  Hosts: Was dort nach einem Auflöser aussieht, entscheidet Otto.
- **Zweiter Lauf:** vor dem nächsten Harvest mit der erweiterten Fassung (Zahl der Kennungen und Hosts heute), dann nach dem Harvest (Kennungen 0).

**Ergebnis des zweiten Laufs (Otto, 03.12.2026, Stand `32e6820e`, vor dem nächsten Harvest) [M]:** Alle Kennungen kommen von `govdata`, alle auf
Rang 2 (Seite des Datensatzes aus `url` oder den `page_extras`).

| Zustand | Kennungen `registry.gdi-de.org/id/` | davon mit sichtbarem WMS |
|---|---|---|
| `published` | 684 | 29 |
| `link_hidden` | 2 313 | 0 |
| `needs_rule` | 510 | 0 |
| `not_geodata` | 146 | 0 |
| `in_review` | 3 | 0 |
| **gesamt** | **3 656** | **29** |

Andere Arten (`csw`, `capabilities`, `xml`, `api`, `none`): keine.

Die 20 häufigsten Hosts der Links „Source“ (`hosts.csv`, Host und erstes Pfadstück, alle Zustände außer `tombstone`/`superseded`):

| Host | Pfad | Einträge | mit WMS | Einordnung [A] |
|---|---|---|---|---|
| www.govdata.de | /suche | 72 261 | 451 | Portalseite (Rang 3) |
| opendata.schleswig-holstein.de | /dataset | 22 946 | 1 | Datensatzseite |
| open.bydata.de | /datasets | 17 697 | 26 | Datensatzseite |
| www.geoportal.rlp.de | /map | 12 080 | 41 | Viewer |
| region.statistik-nord.de | /detail_timeline | 9 644 | 0 | Seite |
| www.gkd.bayern.de | /de | 7 810 | 0 | Seite |
| opendata.swiss | /de | 6 902 | 27 | Portalseite |
| **registry.gdi-de.org** | **/id** | **3 656** | **29** | **Auflöser, ab PR 1 nie „Source“** |
| open.rlp.de | /dataset | 3 254 | 0 | Datensatzseite |
| www.bfs.admin.ch | /asset | 2 674 | 0 | Download |
| mobilithek.info | / | 2 221 | 0 | Seite, Pfad nach `#` oder `?` (offen, s. u.) |
| doi.org | /{id} | 2 015 | 0 | Auflöser von DOIs (F13) |
| www.statistik.sachsen.de | /genonline | 1 927 | 0 | Seite |
| ckan.open.nrw.de | /dataset | 1 385 | 1 | Datensatzseite |
| www.geoportal.rlp.de | /dataset | 1 110 | 0 | Datensatzseite |
| geoportal.sachsen.de | /md | 1 054 | 144 | unklar, vielleicht Auflöser (F14) |
| opendata.ruhr | /dataset | 1 036 | 0 | Datensatzseite |
| data.geo.admin.ch | /browser | 926 | 0 | Viewer |
| datenregister.berlin.de | /dataset | 887 | 0 | Datensatzseite |
| open-data.dortmund.de | /explore | 813 | 0 | Seite |

Auswertung:

- **Kreis Viersen ist kein Einzelfall:** 3 656 Einträge von `govdata` nennen eine Kennung der GDI-DE-Registry, 684 davon sind veröffentlicht,
  29 mit sichtbarem WMS. Nach dem nächsten Harvest mit PR 1 fallen alle auf die Seite bei GovData (Rang 3) zurück.
- **Folge für die Freigabe (F12):** Der Host des Links gehört zu dem, was eine Freigabe trägt (`_DECISION` in `catalog/listing_store.py`:
  Lizenzregel, Herausgeber, Konto, Lieferung, `link_host`). Wechselt der Host von `registry.gdi-de.org` zu `www.govdata.de`, geht ein Eintrag in
  `published` oder `link_hidden` zurück nach `in_review`; die Freigabe wird geleert. Er kommt erst mit einem neuen Stapel von `govdata` und bestandener
  Linkprüfung der neuen Adresse wieder zurück. Betroffen sind 684 veröffentlichte Einträge (29 mit WMS) und 2 313 in `link_hidden`. Bleibt der Host
  gleich, bleibt der Eintrag veröffentlicht. Das gilt erst, wenn PR 1 in `main` ist und danach geerntet wird.
- **Weitere Auflöser:** In den 20 häufigsten Paaren stehen nur zwei weitere Kandidaten: `doi.org` (F13) und `geoportal.sachsen.de/md` (F14).
  `mobilithek.info` steht mit leerem ersten Pfadstück da, weil ihre Adressen hinter `#` oder `?` weitergehen; nach der Form ist das eine Seite der
  Plattform, kein Auflöser [A].
- **Grenze:** Die Liste zeigt nur die 20 häufigsten Paare; ein seltener Auflöser fällt darin nicht auf. Die Linkprüfung kennt für jeden geprüften
  Link den Host am Ende der Weiterleitungen (`earthx_link_check.final_host`). So lassen sich Auflöser ohne Abruf finden (F15).

**A12e-F12 — Freigaben bei Wechsel des Hosts:** 684 veröffentlichte Einträge (29 mit WMS) und 2 313 in `link_hidden` wechseln beim nächsten Harvest
den Host ihres Links und gehen zurück nach `in_review`.
1. So lassen: Ein neuer Host ist eine neue Entscheidung; sie kommen mit dem nächsten Stapel von `govdata` zurück **(Empfehlung)**
2. Ein Wechsel von einem Maschinen-Endpunkt auf die Portalseite der eigenen Quelle behält die Freigabe (Lockerung der Regel in `_STAYS`)
3. PR 1 erst nach einem Stapel mergen, der ohnehin ansteht, damit beides zusammen geprüft wird

**A12e-F13 — `doi.org` (2 015 Einträge, keiner mit WMS):** Eine DOI leitet im Browser in der Regel auf die Landing Page des Datensatzes weiter.
1. Bleibt „Source“, kein Auflöser im Sinn der Regel **(Empfehlung)**
2. Auch `doi.org` wird nie „Source“; die DOI steht weiter als eigener Link (`cite-as`)

**A12e-F14 — `geoportal.sachsen.de/md` (1 054 Einträge, 144 mit WMS):** Ich kann nicht sehen, ob die Adresse auf eine Seite oder auf XML führt
(`adr/0002`). Bitte einen Eintrag öffnen.
1. Er zeigt eine Seite: bleibt „Source“ **(Empfehlung, falls Seite)**
2. Er zeigt XML: `geoportal.sachsen.de/md/` kommt in `_METADATA_RESOLVERS`

**A12e-F15 — Auflöser über die Linkprüfung finden:** Der Block `a12e-links` zählt zusätzlich je Paar aus Host des Links und `final_host` der
Linkprüfung, wo beide verschieden sind, die 20 häufigsten.
1. Ja, als dritte Ausgabe `redirects.csv`, nur Hosts und Zahlen **(Empfehlung)**
2. Nein, die Host-Liste reicht

**Antworten Ottos vom 03.12.2026 (F12 bis F15):**

- **F12 = 1:** Ein neuer Host ist eine neue Entscheidung. Die Einträge, deren Link auf die Portalseite zurückfällt, gehen nach dem nächsten Harvest
  mit PR 1 nach `in_review` und kommen mit dem nächsten Stapel von `govdata` zurück. `_STAYS` bleibt unverändert.
- **F13 = 1:** `doi.org` bleibt „Source“; eine DOI ist kein Auflöser im Sinn der Regel.
- **F14:** Otto hat einen Eintrag geöffnet: `geoportal.sachsen.de/md/…` zeigt XML. `geoportal.sachsen.de/md/` steht damit in `_METADATA_RESOLVERS`,
  nur dieser Pfad. Andere Seiten des Geoportals Sachsen bleiben Seiten, ebenso die Links des Geoportals Brandenburg (zeigen eine Webseite). Die
  1 054 Einträge (144 mit WMS) fallen beim nächsten Harvest auf die Seite im Portal zurück; wo dabei der Host wechselt, gilt F12.
- **F15 = 1:** Der Block schreibt zusätzlich `redirects.csv` (oben). Was dort nach einem weiteren Auflöser aussieht, entscheidet Otto; ein neuer
  Auflöser ist eine Zeile in `_METADATA_RESOLVERS`.
- **Nächster Lauf:** vor dem Merge von PR 1 einmal mit der Fassung samt `redirects.csv`, nach dem ersten Harvest danach noch einmal; dann soll
  `resolver` 0 sein.

### 10d.5 Fragen an Otto (A12e)

**Antworten Ottos vom 03.12.2026:** F1 bis F6 je Option 1, wie gebaut. F7 hängt an Ottos Prüfung eines BEV-Eintrags: zeigt „Source“ eine Webseite,
gilt Option 1; zeigt es XML, bekommt die Portalseite von `bev-atom` die Form der lesbaren GeoNetwork-Oberfläche statt `/srv/api/records/{id}` und wird
nicht ausgenommen. Nachtrag vom selben Tag: Der BEV-Eintrag zeigt eine Webseite, also **F7 = 1**, wie gebaut. Nach §10d.4 nutzt heute kein
Eintrag die Form von `bev-atom`.

**A12e-F1 — Welche Region beschneidet die Fläche eines geernteten Eintrags mit eigenem Rechteck (Fall b)?** Seine Regionen kommen aus dem Rechteck
und nennen die Nachbarn mit (§10d.1).
1. Nur die Regionen im Staat der Quelle (`country`); eine Quelle ohne Staat (STAC Index, Earth Search) nimmt alle Regionen des Eintrags
   **(Empfehlung, gebaut; Otto: 1)**
2. Alle Regionen des Eintrags; Fall (b) bleibt dann ungelöst
3. Die Regionen neu ableiten, nur die, die mehr als einen Anteil x des Rechtecks decken

**A12e-F2 — Rand der Region:** Die Umrisse sind auf 0,02° (Staat) bzw. 0,002° (Untereinheit) vereinfacht.
1. Um diese Toleranz puffern, damit ein Eintrag an der Grenze nicht wegfällt; dafür trifft ein Streifen von höchstens rund 2 km jenseits der
   Grenze **(Empfehlung, gebaut; Otto: 1)**
2. Ohne Puffer

**A12e-F3 — Wo steht die Beschreibung der Kategorie „WMS“?**
1. In den Angaben rechts, wenn man die Zeile „WMS“ anklickt, wie die Beschreibung eines Eintrags **(Empfehlung, gebaut; Otto: 1)**
2. Hinter einem (i) am Kopf der Gruppe

**A12e-F4 — Ein Eintrag mit WMS-Block im Data catalogue?**
1. In der Gruppe „WMS“ und weiter in der Gruppe seines Themas, an beiden Stellen mit „Add“, „Show on map“, „Source“ **(Empfehlung, gebaut; Otto: 1)**
2. Nur in der Gruppe „WMS“ (braucht im Backend einen Filter „ohne WMS“ für die übrigen Gruppen)

**A12e-F5 — „Addable only“:**
1. Zeigt die Gruppe „WMS“ weiter, die übrigen gelisteten Einträge nicht; kein `entry=addable` im Backend **(Empfehlung, gebaut; Otto: 1)**
2. Zeigt auch die WMS-Einträge in den Gruppen ihrer Themen (braucht `entry=addable`, wie A12d plante)

**A12e-F6 — Einzelne Einträge und die Kachel „WMS“ zusammen gewählt:**
1. Ein Abschnitt „WMS“ mit allen Treffern; die einzelnen sind darin, ohne eigene Kennzeichnung **(Empfehlung, gebaut; Otto: 1)**
2. Die einzelnen zuerst, mit eigener Marke

**A12e-F7 — Die Seite im Portal (Rang 3, `catalog_page` je Quelle) und die Regel:**
1. Sie bleibt ungeprüft, denn ihre Form hat Otto je Quelle festgelegt; `bev-atom` behält `/srv/api/records/{id}` **(Empfehlung, gebaut; Otto: 1, der BEV-Eintrag zeigt eine Webseite)**
2. Auch sie wird geprüft; `bev-atom` braucht dann eine andere Form, sonst verlieren seine Funde ohne eigene Seite den Link (`no_link`)

### 10d.6 Umsetzung PR 1 (Stand 02.12.2026)

- **Migration 047** `047_display_search_area.sql` (`search_area geometry(Geometry, 4326)`, weil ein Fußabdruck auch ein Punkt sein kann;
  `search_note` mit `CHECK (search_note IN ('region_only'))`), Rückweg in `down/`. Keine offene PR nutzt 047.
- **`catalog-load`:** `apply_search_extents` (`catalog/display_store.py`) bekommt den Staat jeder Quelle aus `sources/*.yaml` und die Toleranzen aus
  `regions.json` (`load_region_tolerances`). Eine Quelle, die die Dateien nicht kennen (die Handeinträge, `listed`), zählt als eine ohne Staat; ihre
  Regionen hält schon `coverage_states` auf ihre Staaten. Ausgabe: `display block search areas written: n` und `display blocks searched by their region
  only (extent of the source beyond it): m` (über alle Blöcke, nicht nur sichtbare).
- **Schnitt mit einem Fußabdruck, der die Region verfehlt:** Der Fußabdruck bleibt, ohne Notiz; die Regel (a) betrifft nur die Ausdehnung der
  Capabilities.
- **Suche:** `ST_Intersects(d.search_area, AOI)` nach dem Vorfilter über den Index auf `search_extent`; `display: ["wms"]` neben `map`.
- **Regel „Source“:** `api_pattern` heißt jetzt `machine_endpoint` und kennt drei Muster mehr (CSW mit `GetRecords`/`GetRecordById`/`service=csw`/
  `outputSchema`, Capabilities mit `request=GetCapabilities` oder `service=wms|wmts|wfs|wcs`, XML-Antworten mit `xml_iso19139` oder Endung `.xml`/`.rdf`),
  am 03.12.2026 ein viertes vor allen: Kennungen der Auflöser in `_METADATA_RESOLVERS` (`registry.gdi-de.org/id/`,
  `geoportal.sachsen.de/md/`). Sie gilt in jedem Extraktor auf
  Rang 1 und 2. Der Bericht `--classify` zählt die neuen Muster mit.
- **Tests:** `tests/integration/test_display_search_area.py` (Ottos Fälle (a) und (b) mit erfundenen Umrissen und mit den Umrissen aus `regions.json`,
  Untereinheit vor Staat, Quelle ohne Staat, Puffer, Fußabdruck neben der Region, kein Ausmaß, Notiz nur bei Änderung, Rückweg der Migration, falsche
  Notiz), `test_links.py` (neue Muster, Rückfall auf die Seite im Portal), `test_listed_files.py` (kein Handeintrag mit Endpunkt), `wms` in der Route.
- **Kosten:** `catalog-load` rechnet die Fläche jedes Blocks in jedem Lauf (Schnitt mit dem Umriss), schreibt aber nur Änderungen. Bei 1 050 Blöcken
  unerheblich; bei 10⁵ Blöcken zu messen [A].

### 10d.6a Nachtrag A12f: Die Regel „Source“ erreicht alle Funde (Stand 06.12.2026)

**Befund (Ottos Prüflauf `a12e-links` nach dem Harvest vom 06.12.2026) [M]:** Weiter 1 320 veröffentlichte GovData-Einträge (220 mit sichtbarem WMS)
mit Kennungs-Link als „Source“ (Rang 2, Art `resolver`); gesamt 4 172 Kennungen in allen Zuständen. Erwartet war 0 (§10d.4, „nach dem nächsten Harvest“).

**Ursache [P, mit Test belegt]:** Die Regel (`machine_endpoint`) ist richtig; ein Kennungs-Link fällt auf Rang 3 zurück, wo ein Fund neu abgeleitet wird.
Die Neuableitung erreichte aber nicht jeden Fund: `_reextract(outdated_only=True)` lief nur am Ende eines inkrementellen Laufs oder einer unveränderten
Liste. Ein voller CKAN-Durchgang, der am Seitenbudget (`max_pages_per_run`) stoppt, erreichte sie nie; er leitet nur die Funde seiner Seiten neu ab. GovData liest
400 Seiten zu 50 Zeilen, also rund 20 000 von 170 507 Funden (12 %) je Lauf, und der Durchgang läuft über mehr als `full_every_days` (7) hinaus, der
nächste volle ist also sofort wieder fällig; der inkrementelle Lauf, der alles nachzieht, kommt nicht dran. Ottos Zahlen passen: Kennungen
`registry.gdi-de.org/id` 3 656 → 3 225 und `geoportal.sachsen.de/md` 1 054 → 947, zusammen rund 540 (11 %) in einem Lauf mit neuem Code. Die
Freigabe veröffentlichte währenddessen weiter Einträge mit Kennung (772 neue Einträge laut Bericht vom 06.12.2026), die beim Wechsel des Hosts (F12) wieder
nach `in_review` gehen.

**Antworten Ottos (06.12.2026):** A12f-F1 = 1 (am Ende jedes Laufs nachziehen), A12f-F2 = 1 (ein Lauf, nicht in Stapeln), A12f-F3 = 1 (Folge für
die Freigaben wie in F12, PR erst mit dem nächsten Harvest wirksam).

**Gebaut (Stufe B, nur Backend, ein PR):**

- `_settle` (`discovery/harvest.py`) leitet am Ende **jedes** Laufs, auch bei Seitenbudget, 429 oder Fehler der Quelle, zuerst jeden Fund mit anderer Version der
  Extraktion aus der gespeicherten Rohantwort neu ab (ohne Anfrage), dann folgt der Abgleich der Sammelseiten wie bisher. Nach einer Versionsänderung heilt der erste
  Lauf alle; später findet die Abfrage keinen Fund. Ein Fund ohne gespeicherte Rohantwort (über 1 MB, `too_large`) bleibt unverändert. Der Bericht nennt die
  Zahl („Fund neu abgeleitet wegen einer neuen Version der Extraktion (ohne Anfrage)“).
- Freigabe-Regel, `_STAYS`, `_DECISION` und F12 bleiben unverändert.
- **Tests** (`test_harvest_ckan.py`): voller Lauf am Seitenbudget leitet alle veralteten Funde neu ab (Rang 2 → 3), der zweite Lauf nichts mehr; ein von der Quelle
  gestoppter Lauf (429) ebenso; ein Fund ohne Rohantwort bleibt und der Lauf geht weiter; ohne veraltete Funde leitet ein Lauf nichts neu ab.
  `test_harvest_command.py` zählt jetzt die gelieferten Rohantworten statt den Aufruf der Abfrage zu verbieten.

**Zeitpunkt:** Der nächste Harvest kommt erst nach der Aufgabe „Takt je Adresse“ in `gateway` (`docs/plans/nach-m4-backlog.md`); er ist der erste Lauf
mit dieser Änderung. Der erste GovData-Lauf leitet rund 150 000 Funde ohne Anfrage neu ab (einige Minuten, Lease je 500er-Stapel erneuert). Wechselt dabei der
Host, gehen rund 1 320 veröffentlichte Einträge (220 mit WMS) und 2 222 in `link_hidden` nach `in_review` zurück und kommen mit dem nächsten Stapel von
`govdata` wieder (F12, Otto: 1). Bis dahin fehlen die 220 WMS-Einträge in der Suche.

**Prüflauf nach dem ersten Harvest mit PR #531:** derselbe Block `a12e-links` (§10d.4; er liegt in dieser Datei, die PR #531 ändert). Aufruf aus dem
Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 531 -Name a12e-links
```

Erwartet: `links.csv` ohne Zeile mit `resolver` (alle Zustände) und beide Schlusszeilen 0. Ein Rest wären Funde ohne gespeicherte Rohantwort. Zeigt der Block
danach weitere Auflöser in `redirects.csv`, entscheidet Otto (F15).

### 10d.7 Umsetzung PR 2 (Stand 03.12.2026)

Gebaut auf dem Branch von PR 1. Was dabei festgelegt wurde, ohne dass der Plan es nennt:

- **Name:** sichtbare Texte, `aria-label` und Tooltips heißen „WMS“ („WMS by fit“, „No WMS in the AOI — …“, „2 WMS“, „Added n WMS to layers.“); interne
  Bezeichner (`mapImages…`) und der Schlüssel `earthx.mapimages` bleiben. Die Ebene merkt sich die Art (`mapImage.kind`) und trägt danach „WMS“ oder „Map image“.
- **Gruppe „WMS“:** Ihre Zahl zählt die Einträge, nicht die Zeile „WMS“; sie klappt ein wie jede Gruppe und filtert mit „Filter by search panel“ und
  „Category“ (F9). Die Knöpfe stehen „Show on map“, „Source“, „Add“/„Remove“, damit „Add“ wie bei Datensätzen rechts außen steht; wird der Name daneben
  schmaler als 12em, rücken sie in eine Zeile darunter. Der Tooltip von „Show on map“ bleibt „Add the map image to the layers“ (auch für Vektoren).
- **Einzelne WMS:** Kacheln nach den Datensätzen, vor „Add dataset“, in der Reihenfolge des Hinzufügens (F8); „Add“ blättert zu ihrer Seite; Titel und
  Marke „WMS“ nebeneinander. Endet „Select multiple datasets“, bleibt ein Datensatz, sonst die Kachel „WMS“, sonst das zuletzt gewählte einzelne WMS.
  Höchstens 1 000 gemerkt (`MAX_IDS` des Backends); beim 1 000. ist „Add“ jedes weiteren gesperrt, mit dem Grund im Tooltip, „Remove“ bleibt
  offen (F10).
- **Zeile:** „No legend“, wo `earthx:display.legend` nicht `true` ist; „Source“ am Ende, ein Klick wählt die Zeile nicht. Jede Zeile ist so hoch wie
  eine mit „Source“, damit eine Seite Zeilen gleicher Höhe zählt.
- **Browser-Checks:** `map-images-search.cjs` (Lauf `single` neu), `map-images-view.cjs`, `dataset-pages.cjs`, `map-image.cjs`,
  `data-catalogue.cjs` (um die Gruppe „WMS“ mit „Add“ erweitert).

**Antworten Ottos vom 03.12.2026:** F8 bis F11 je Option 1. F10 ist damit nachgebaut.

**A12e-F8 — Platz der Kacheln einzelner WMS in „Search and area“?**
1. Nach den Datensätzen, vor „Add dataset“ **(Empfehlung, gebaut; Otto: 1)**
2. Direkt hinter der Kachel „WMS“

**A12e-F9 — Filter „Category“ und die Gruppe „WMS“?**
1. Die Gruppe filtert mit und zeigt nur die WMS der Kategorie **(Empfehlung, gebaut; Otto: 1)**
2. Die Gruppe ignoriert die Kategorie
3. Die Gruppe verschwindet, sobald eine Kategorie gewählt ist

**A12e-F10 — „Add“ beim 1 001. WMS?**
1. Gesperrt mit dem Grund „At most 1,000 WMS in Search and area“ (Leitfaden §4) **(Empfehlung, gebaut; Otto: 1)**
2. Still übergehen

**A12e-F11 — Schmale Fenster (360 px):** Neben „WMS“, „No legend“ und „Source“ bleiben dem Titel wenige Zeichen; der volle Titel steht im Tooltip.
1. So lassen, wie §10d.2 es sagt („neben WMS“) **(Empfehlung, gebaut; Otto: 1)**
2. „No legend“ in die zweite Zeile (Herausgeber, Zeitraum)

## 11. Risiken und Grenzen

- **Synthetische Messung:** Verteilung und Menge in §2.5 sind erfunden. Ottos Prüflauf (§2.5a) zeigt eine günstigere
  Verteilung, aber erst 1 050 sichtbare Blöcke. Die Grenze 10 000 und der Index werden neu gemessen, sobald es über 10⁴
  sind.
- **Suchfläche veraltet bis `catalog-load`:** §2.6.
- **Last an den Quellen:** Ein Nutzer, der „Add all to layers“ bei 20 Treffern drückt, erzeugt 20 Ebenen mit Kacheln
  von bis zu 20 Hosts. Die Grenzen je Host greifen (`readers/mapimage.py:57-78`). Der Zuschnitt spart Kacheln außerhalb
  der AOI. Eine Obergrenze für Ebenen auf einmal gibt es heute nicht [A].
- **Rang:** Passgenauigkeit ist eine Heuristik. Sie bevorzugt Einträge, deren Ausdehnung der AOI gleicht, nicht
  inhaltlich passende. Ohne Text gibt es keinen besseren Maßstab [A].
- **Ausdehnung aus Capabilities** (F2 = 1) ist oft größer als der Inhalt, zum Beispiel ein ganzer Staat für einen
  Gemeindedienst. Ein solcher Eintrag trifft mehr AOIs, steht aber im Rang weit hinten, weil seine Fläche groß ist.
- **Kein Vorschaubild:** Die Zeile zeigt nur Text. Ob das reicht, zeigt erst der Browser-Check.

## 12. Folgen

- **Entscheidungslog:** Die Zeile zu A12 ist mit den Antworten vom 02.12.2026 angenommen.
- **Bau:** A12a nach §8, danach A12b und die Nachträge nach §7.
- **A12e (Otto, 02.12.2026, §10d)** ersetzt A12d.
- **A12d (Otto, 02.12.2026, A12b-F8):** „Add“ einzelner Einträge im Data catalogue (E-a, §2.1, §5.1) und „Addable only“ mit Bild gehören nicht zu A12b. Sie sind die Folgeaufgabe
  A12d (§8) mit `entry=addable` im Backend; A12b baut davon nichts. Eine Aufgabe hat höchstens zwei PRs.
- **Backlog:** zwei Punkte für Otto bzw. den Planungs-Chat. Sessions ändern das Backlog nicht
  (`docs/plans/README.md`, Otto 26.10.2026), deshalb stehen sie hier und in der Zeile des Entscheidungslogs:
  1. A12 mit A12a–A12c;
  2. **die Liste der Szenen in „Search results“ scrollt** (`index.css:1593-1602`, `overflow-y: auto`), obwohl nach dem
     Leitfaden §9 kein Panel scrollt (Ausnahme nur die Seitenleiste). Sie soll ein eigener Punkt werden (Otto,
     02.12.2026, F7); A12 fasst sie nicht an.
- **Projektplan:** A12 kommt durch Otto oder die nächste Doku-Runde hinein, nicht in diesem PR.

---

## Anhang A — Erzeugung der synthetischen Daten (§2.5)

Gegen eine leere Datenbank mit den Migrationen 021 und 042, aufgerufen mit `psql -v n=1000000`. Danach wurde der
Teil-Index angelegt und für das zweite Szenario jeder Block auf `display_visible` gesetzt.

```sql
SELECT setseed(0.42);
CREATE TEMP TABLE g AS
SELECT i, random() AS r_kind, 5.9 + random() * 11.3 AS cx, 45.8 + random() * 9.3 AS cy,
       random() AS r_size, random() AS r_poly, random() AS r_time
FROM generate_series(1, :n) AS i;

INSERT INTO public.earthx_listed_entry
  (dataset_id, source_id, source_key, state, content, content_sha256, sort_title, footprint, time_span, regions,
   keywords, data_kind, category, account, delivery, publisher, link_host, license_ref)
SELECT format('e%s', lpad(i::text, 7, '0')), 'src', i::text, 'published',
       jsonb_build_object('title', 'Synthetic entry ' || i, 'description', repeat('lorem ipsum ', 120)),
       md5(i::text), format('synthetic entry %s', lpad((i::bigint * 7919 % :n)::text, 7, '0')),
       CASE WHEN r_poly < 0.2 THEN ST_Buffer(ST_SetSRID(ST_MakePoint(cx, cy), 4326), w / 2, 12)
            ELSE ST_MakeEnvelope(cx - w / 2, cy - w / 4, cx + w / 2, cy + w / 4, 4326) END,
       CASE WHEN r_time < 0.3 THEN NULL
            WHEN r_time < 0.8 THEN tstzrange(make_date(1990 + (r_time * 1000)::int % 35, 1, 1),
                                             make_date(1991 + (r_time * 1000)::int % 35, 1, 1))
            ELSE tstzrange(make_date(2000 + (r_time * 1000)::int % 25, 1, 1), NULL) END,
       ARRAY['DE'], ARRAY['synthetic'], 'service', 'other', 'none', 'service', 'pub', 'example.org', 'cc-by-4.0'
FROM (SELECT g.*, CASE WHEN r_size < 0.5 THEN 0.02 + r_size * 0.36
                       WHEN r_size < 0.85 THEN 0.5 + (r_size - 0.5) * 7.1
                       ELSE 5 + (r_size - 0.85) * 33 END AS w FROM g) s;

INSERT INTO public.earthx_listed_display
  (dataset_id, kind, endpoint, layer, format, version, bounds, min_zoom, max_zoom, checked_at, tier, state, approved_on)
SELECT e.dataset_id, 'map_wms', 'https://example.org/wms', 'l', 'image/png', 'v1', ST_Envelope(e.footprint), 0, 18,
       now(), 'display', CASE WHEN right(e.dataset_id, 1) = '0' THEN 'display_visible' ELSE 'display_review' END,
       current_date
FROM public.earthx_listed_entry e;
ANALYZE;

CREATE INDEX bench_display_visible_bounds ON public.earthx_listed_display USING gist (bounds)
    WHERE state = 'display_visible';
```

Die Abfrage für „Seite nach Passgenauigkeit, Rechtecke“ (AOI als `ST_MakeEnvelope(…, 4326)`, hier `:aoi`):

```sql
SELECT e.dataset_id
FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e ON e.dataset_id = d.dataset_id
WHERE d.state = 'display_visible' AND d.bounds && :aoi AND e.state = 'published' AND ST_Intersects(e.footprint, :aoi)
ORDER BY greatest(0, least(ST_XMax(d.bounds), ST_XMax(:aoi)) - greatest(ST_XMin(d.bounds), ST_XMin(:aoi)))
       * greatest(0, least(ST_YMax(d.bounds), ST_YMax(:aoi)) - greatest(ST_YMin(d.bounds), ST_YMin(:aoi)))
       / greatest((ST_XMax(d.bounds) - ST_XMin(d.bounds)) * (ST_YMax(d.bounds) - ST_YMin(d.bounds)),
                  (ST_XMax(:aoi) - ST_XMin(:aoi)) * (ST_YMax(:aoi) - ST_YMin(:aoi))) DESC,
         e.dataset_id
LIMIT 21;
```

## Anhang B — Quellen

**Im Repo [P]:** `CLAUDE.md`; `docs/ENTSCHEIDUNGEN_2026-09-18.md` §2, §4; `docs/KLAERUNGEN.md` B8, B9, B11, B13;
`docs/adr/0005`, `0021`, `0026`, `0033`, `0039`; `docs/ui/leitfaden.md`; `docs/projektplan.md` §1.2, §3.2, §4;
`docs/lokale-pruefung.md`; `docs/plans/anzeige/a1-stufe-anzeige.md`, `a3-kartendienste.md`, `a4-vektor.md` (Branch von
#487). Code: `backend/earthx/api/federating_client.py`, `api/collection_search.py`, `api/map_image_route.py`,
`api/mixed_search.py`, `adapters/federated_search.py`, `catalog/listed_search.py`, `catalog/display_store.py`,
`catalog/display_checks.py`, `catalog/display_tiles.py`, `access/map_images.py`, `readers/mapimage.py`,
`catalog/migrations/021_listed_entry.sql`, `032_listing_approval.sql`, `042_listed_display.sql`, `.importlinter`;
`frontend/src/aoiClip.ts`, `mapImage.ts`, `mapLayers.ts`, `layers.ts`, `store.ts`, `grouping.ts`, `index.css`,
`components/ControlPanel.tsx`, `ResultsPanel.tsx`, `DataCatalogue.tsx`, `LayerManager.tsx`.

**Primärseiten über Hilfsagent [P\*]:**

- https://github.com/maplibre/maplibre-gl-js/issues/7328
- https://github.com/maplibre/maplibre-style-spec/issues/1842
- https://github.com/maplibre/maplibre-style-spec/issues/1661
- https://github.com/maplibre/maplibre-gl-js/discussions/3237
- https://github.com/maplibre/maplibre-gl-js/discussions/5353
- https://github.com/mapbox/mapbox-gl-js/issues/7018
- https://github.com/geomatico/maplibre-cog-protocol
- https://raw.githubusercontent.com/MapServer/MapServer-documentation/main/en/ogc/wms_time.txt

**Nur Suchtreffer [S]:**

- https://docs.mapbox.com/mapbox-gl-js/example/clip-layer/
- https://postgis.net/docs/manual-3.2/ST_Intersects.html
- https://blog.crunchydata.com/blog/the-many-spatial-indexes-of-postgis
- https://docs.geoserver.org/main/en/user/community/webp/webp_processing.html
- https://www.earthdata.nasa.gov/learn/bog/wmts-time-dimensions-and-restful-access
- https://docs.ogc.org/bp/16-086r3/16-086r3.html
- https://creativecommons.org/licenses/by-nd/4.0/legalcode
