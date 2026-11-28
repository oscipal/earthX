# ADR 0040 — Allgemeiner STAC-Dialekt

- **Status:** **Angenommen** von Otto am 2026-11-28: F1–F6 und F8 jeweils Option 1 (Empfehlung); **F7 anders** (§12a):
  - V9 gilt für M5 mit diesem ADR als erledigt;
  - die Umsetzung S1–S4 (§11) kommt nach der Abnahme von M5, zusammen mit dem Block zu `adr/0039`;
  - zu F2 ergänzt: Platzbedarf in Postgres je 100 000 Items und für rund 20 neue Quellen (§10.1).
- **Datum:** 2026-11-28 (Entwurf, Draft-PR [#449](https://github.com/oscipal/earthX/pull/449)); 2026-11-28 angenommen.
- **Aufgabe:** Vorarbeit V9, Teil 1, aus `adr/0031` §5.5 und §12; Auftrag von Otto vom 28.11.2026. Die Nummer 0040 war beim Start frei: Auf `main` endet die Reihe mit 0039, und der einzige offene PR (#446, V6) legt kein ADR an.
- **Autonomiestufe:** C. Kein Produktivcode.
  - Geändert sind nur dieses ADR, zwei Zeilen im Entscheidungslog und die Zeilen „Noch offen in M5“ und „V3–V9“ des M5-Plans (§6.2, nach Ottos Antwort zu F7).
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Registry, Quellen, Kandidaten, Fixtures, `.importlinter`, `.github/`, `.claude/`, `CODEOWNERS` und `CLAUDE.md`.
- **Ziel (Auftrag):** Neue STAC-Quellen brauchen keinen eigenen Dialekt bzw. Adapter mehr. Der Dialekt wird aus den Konformitätsklassen der API (`/conformance`, `conformsTo`) und den Collection-Metadaten abgeleitet (`adr/0011` F6).
- **Fester Rahmen:**
  - Ausgehende Requests nur über `gateway` (KLAERUNGEN B8); `pystac_client` bleibt draußen (`adr/0005` Regel IV).
  - Jedes Feld eines Eintrags ausdrücklich, ohne Vorgabe (B10); Lizenz und Freigabe bei Otto bzw. nach seinen Regeln (B11, `adr/0031` F1, M5-20 F15).
  - Nichts, was ein Token braucht (ENTSCHEIDUNGEN §1, §3; `adr/0027`).
  - Eine Wahrheit je Angabe (B13, `adr/0025` K2).
- **Grundlage:**
  - `adr/0005` (föderierte Suche, Regeln I–VI), `adr/0011` (Adapter-Interface, F1, F6, §11b), `adr/0025` (Harvest, §3, §6.3), `adr/0031` (automatisches Onboarding, §4.4, §5.5, §8, §9, §12), `adr/0039` (dritter Weg „Anzeige“, angenommen 28.11.2026).
  - `docs/plans/m5/v6-warteschlange.md` (Plan und Antworten Otto vom 28.11.2026, PR [#446](https://github.com/oscipal/earthX/pull/446); beim Entwurf vom Branch des PR gelesen, seit 28.11.2026 auf `main`).
  - `docs/plans/m5/m5-08-stac-adapter-swissalti3d.md` §2 (Messungen FSDI), `adr/0023` §3.1, §9.1.
  - Code: `backend/earthx/adapters/stac_api.py`, `spec.py`, `federated_search.py`; `backend/earthx/discovery/stac.py`, `propose.py`, `probe.py`; `backend/catalog/sources/`.
- **Betroffen (erst mit einer Entscheidung):** `adapters` (allgemeiner Dialekt), `catalog` (Steckbrief je STAC-Quelle, Registry-Prüfung), `discovery` (Messung im Harvest-Lauf, Probe V1, Warteschlange V6), `AdapterKind`, Tests.

---

## Methode und Belegstufen

Belegstufen wie in `adr/0031`:

- **M:** in dieser Sitzung gemessen; Verfahren im Text.
- **P:** am Primärdokument gelesen. Im Repo mit Pfad.
- **P\*:** Primärdokument außerhalb des Repos über das Abrufwerkzeug eines Hilfsagenten gelesen, sinngemäß (wie `adr/0025`): Das Werkzeug liefert eine Extraktion, keinen Rohtext. Wortlaut und Zeilen sind nicht geprüft.
- **S:** Suchtreffer, Zusammenfassung oder Vorwissen, Wortlaut nicht geprüft.
- **A:** eigene Ableitung, ein Argument und kein Beleg.

**Gemessen am 28.11.2026 [M], ohne Netz:**

- **Proben der 6 FSDI-Kandidaten** (`backend/catalog/candidates/fsdi-stac/*.probe.json`, zusammen 12 Items) mit einem kurzen Python-Skript ausgewertet: STAC-Version, `stac_extensions`, Asset-Schlüssel, Medientypen, Rollen, Projektion, Prüfsumme. Ergebnisse in §2.3.
- **Zählabfragen aus Anhang A** in einer Wegwerf-Datenbank mit den Migrationen bis 039 gegen neun synthetische gelistete Zeilen und drei synthetische Rohantworten geprüft (darunter eine kaputte). Jede Zahl kam wie erwartet heraus. PowerShell gibt es in der Sitzung nicht; das Skript um die Abfragen ist deshalb **nicht gelaufen**.
- **Platzbedarf in pgstac (zu F2, nach der Annahme):** 100 000 synthetische Items in der Form eines materialisierten FSDI-Items (4 Assets mit Prüfsumme, Polygon mit 5 Punkten, `earthx:tile`/`earthx:state`) in eine Wegwerf-Datenbank mit pgstac 0.9.12 geladen, über `pgstac.upsert_items` in Stapeln zu 1 000 wie `catalog/pgstac.py`, danach `VACUUM ANALYZE`. Ergebnis in §10.1.
- **Keine Quelle abgerufen** (Auftrag: „Echte Quellen nicht abrufen“). Keine STAC-API, kein `/conformance`, keine Datenpixel.

**Gemessen bei Otto am 28.11.2026 [M]:** Zählskript aus Anhang A auf Ottos Bestand (`lauf.txt`: 18:18 Uhr, 36 Lizenzen aus `terms.yaml`, STAC-Quellen `earth-search` und `fsdi-stac`). Geliefert: `stac_verweise.csv`, `stac_hosts.csv`, `stac_je_eintrag.csv`, `stac_merkmale.csv`, `lauf.txt`; `stac_quellen.csv` fehlt. Ergebnisse in §2.4 und §9.1.
- **Stand der Technik:** Recherche eines Hilfsagenten (`researcher`) am 28.11.2026, rund 50 Abrufe von Spezifikationen und Quelltext über `raw.githubusercontent.com`, keine Datenquelle und kein STAC-Endpunkt. `cloudnativegeo.org` und `stac-utils.github.io` waren aus der Sitzung gesperrt. Belege in §3, Adressen in §15.

---

## 0. Kurzfassung

1. **Heute legt ein Dialekt fünf Dinge fest** (§2.1): Art, Feld der Seitenmarke, Filterfähigkeit, Schreibweise der Bedingungen, Normalisierung. **Neun weitere Annahmen** stecken im angeblich allgemeinen STAC-Code und gelten nur, weil beide Quellen sie zufällig erfüllen (§2.2): immer `POST /search`, immer `sortby`, Seitenmarke nur im Body eines POST-Links, Materialisierung nur mit `ETag` *und* `updated`, Asset-Schlüssel nur nach Medientyp und `gsd` u. a.
2. **Was ableitbar ist (§4):**
   - **aus der Konformität:** Item Search, Einzelabruf, Sort, Fields, Filter/CQL2, Query, Aggregation, Collection Search. Konformität ist eine **Behauptung**, kein Beleg: Earth Search behauptet `query` und übergeht unbekannte Operatoren still; die FSDI nimmt Felder übel, die sie nicht kennt (`adr/0021`, M5-08 §2).
   - **aus der Antwort, nicht aus der Konformität:** Form des Paging, ob `POST` geht, `numberMatched`, Validatoren (`ETag`, `updated`).
   - **aus den Metadaten:** STAC-Version und damit die Normalisierung, Formate, Projektion, Asset-Schlüssel, Prüfsumme, Auth und Requester Pays.
   - **nicht ableitbar:** ob ein Filter wirklich filtert, mehrere Stände je Kachel, Varianten, die nur ein Herstellerfeld trennt (§2.3: `geoadmin:variant`), und alles Rechtliche.
3. **Empfehlung (§5):** ein allgemeiner Dialekt `stac-api-v1` ohne eigene Werte im Code. Seine Fähigkeiten stehen in einem **Steckbrief je STAC-Quelle** (`backend/catalog/stac_profiles/<source>.yaml`), den der Harvest-Lauf aus Konformität und einer kleinen Messreihe (höchstens 8 Anfragen je Quelle und Lauf) schreibt. Die Laufzeit liest nur den Steckbrief, fragt nie selbst nach der Konformität. Einträge des allgemeinen Dialekts sind **materialisiert** (Coverage aus eigenen Items); föderiert bleibt, was einen handgeschriebenen Dialekt hat. Earth Search bleibt handgeschrieben (Aggregation, Query); die FSDI wechselt, sobald ein Vergleichstest den allgemeinen Dialekt mit ihrem Steckbrief bitgleich zeigt.
4. **Voller Eintrag (§7):** zehn Pflichtpunkte aus STAC-Sicht, zusätzlich zu `adr/0031` §8. **Gelistet trotz STAC** bleiben u. a. statische Kataloge, Suchen mit Login oder signierten Adressen, Requester Pays, Assets ohne `https`, Collections über der Grenze von 250 000 Items, kaputtes Paging, nicht trennbare Asset-Varianten und mehrere Stände je Kachel.
5. **Probe und Warteschlange (§8):** Die Probe (V1) bekommt die Rohfassung der Collection der Quelle und die Konformität; heute enthält sie den gelisteten Eintrag aus Postgres, nicht die Antwort der Quelle (`v6-warteschlange.md` §2.1). Die Regel „Adapter“ der Warteschlange (V6) liest den Steckbrief statt der Liste `DIALECTS`; aus einem Grund `adapter` werden genaue Gründe (`stac_static`, `stac_paging`, `stac_auth` …).
6. **Ehrliche Wirkung (§9) [M]:** Von den 45 Kandidaten vom 27.11. bringt V9 **keinen** in den vollen Weg. 39 kommen aus CKAN und sind einzelne Dateien, keine STAC-Quelle; die 6 der FSDI haben schon einen Dialekt und warten auf Profil, Format und Reihe. V9 zahlt sich erst mit neuen STAC-Quellen aus: den 65 APIs aus dem STAC Index (`adr/0025` §3, Register in M5-21) und weiteren aus `adr/0023` (EODC, CDSE, DLR, JAXA).
   - **Zählung bei Otto (§9.1):** Außer den bekannten Quellen zeigen gelistete Einträge auf genau eine fremde STAC-API: `geoservice.dlr.de` mit 30 Einträgen aus GovData, davon 25 sichtbar, alle K2. Die DLR ist damit der mögliche erste Kandidat für S3 nach M5.
   - **Statische Kataloge:** ein Host (Kanton Bern) mit 205 Einträgen, alle mit verborgenem Link.
   - **Merkmale:** Keine der 515 Collections der FSDI hat `item_assets` oder erklärt eine Erweiterung, 484 nennen die Projektion in `summaries`. Alle 9 von Earth Search haben `item_assets` mit Rollen.
7. **Schnitt (§11):** vier Aufgaben der Stufe B, je unter dem Richtwert: Steckbrief und Ableitung (rein, offline), Messreihe im Harvest, allgemeiner Dialekt, Probe und Warteschlange. **Entschieden (F7, Otto 28.11.2026):** V9 ist für M5 mit diesem ADR erledigt; S1–S4 kommen nach der Abnahme von M5, zusammen mit dem Block zu `adr/0039`.

---

## 1. Kontext und Frage

`adr/0011` F6 hat ein gemeinsames Modul für STAC-APIs „erst mit der nächsten STAC-API-Quelle“ verlangt. Mit M5-08 ist es da: `adapters/stac_api.py` mit einem `StacDialect` je Quelle (`adr/0011` §11b). Jede weitere STAC-Quelle braucht aber einen neuen Dialekt, also neuen Code, einen neuen `AdapterKind` und eine Aufgabe der Stufe B. Für das automatische Onboarding ist das eine Abbruchregel (`adr/0031` §9 Fall 2: „neuer Adapter oder Dialekt“). `adr/0031` §5.5 folgert: Ohne weitere Adapter oder einen allgemeinen STAC-Dialekt läuft der volle Weg nach einigen Wochen leer.

**Fragen (Auftrag):**

1. Was legen die beiden Dialekte heute fest, und was davon ist aus Konformitätsklassen und Metadaten ableitbar?
2. Wie unterscheiden sich gängige STAC-Server (Item Search, Filter/CQL2, Sort, Fields, Paging, Fehlerverhalten, Assets und Formate, Rollen, Projektion, Auth)?
3. Was ist für einen vollen Eintrag zwingend, und wann bleibt ein Kandidat trotz STAC gelistet?
4. Wie nutzen die Probe (V1) und die Warteschlange (V6) das?
5. Kosten, Risiken, Schnitt in Umsetzungsaufgaben.

**Nicht Teil dieses ADR:** der Bau (V9 Teil 2), neue Quellen in `backend/catalog/sources/` (je eine Entscheidung von Otto), Profile (V8), Lizenzregeln, statische Kataloge als Quelle (F5), Filter an der Quelle per CQL2 (F4), Coverage über die Aggregation fremder Server.

## 2. Befund im Code

### 2.1 Was ein Dialekt heute festlegt [P]

`backend/earthx/adapters/stac_api.py`, `StacDialect`, und `spec.py`, `ADAPTER_SPECS`:

| Feld | `earth-search-v1` | `fsdi-stac-v1` | woher der Wert kam |
|---|---|---|---|
| `kind` | `EARTH_SEARCH_V1` | `FSDI_STAC_V1` | Name; steht im Eintrag als `source.adapter` |
| `marker_field` | `next` (POST-Link, ganzer Body, `merge: false`) | `cursor` (POST-Link, `merge: true`) | gemessen (`adr/0005` §3.3, M5-08 §2) |
| `filters` | `intersects`, `ids`, `query`; kein `cql2` | `intersects`, `ids`; kein `query`, kein `cql2` | gemessen (M3-13 §2.3, DS-02 §6.2, M5-08 §2) |
| `write_conditions` | Query-Extension (`gte`, `lte`, `in`) | keine | gemessen: nur diese drei Operatoren filtern (DS-02 §6.2) |
| `normalize_item` | `eo:bands` an jedem Asset nach `bands` spiegeln | unverändert | STAC 1.0 mit `eo` gegen STAC 1.1 im Frontend (M4-23) |

Dazu je `AdapterKind` in `spec.py`:

| Fähigkeit | Earth Search | FSDI |
|---|---|---|
| Suche, Einzelabruf | ja | ja |
| Materialisierung | nein | ja (`stac_api.materialize_items`) |
| Coverage | `upstream-aggregation` (`earth_search_coverage.py`, Endpunkt `/aggregate`) | keine an der Quelle; Einträge sind materialisiert, `local-sql` |

### 2.2 Annahmen im allgemeinen Code [P]

Diese Stellen gelten für jeden Dialekt gleich. Sie stimmen für Earth Search und FSDI, aber nicht für jede STAC-API:

| # | Stelle | Annahme | Wo sie bricht (§3) |
|---|---|---|---|
| G1 | `search_items`, `_every_item` | Suche immer als `POST /search` | Item Search verlangt GET; POST ist nur empfohlen |
| G2 | `_search_body` | immer `sortby` (`datetime desc`, `id asc`) | Server ohne Sort-Extension; die FSDI antwortet auf unbekannte Felder mit `400` |
| G3 | `_next_marker` | der `next`-Link hat einen Body mit genau einem Feld der Marke | GET-Links mit Marke in der Adresse (stac-fastapi-pgstac: `token=next:…`), Links ohne Body |
| G4 | `_storable` | `matched` aus der Antwort, sonst `None` | `numberMatched` fehlt oft (FSDI) oder steht in `context` (veraltet) |
| G5 | `_collection_version` | Materialisierung nur mit `ETag` **und** `updated` an der Collection, sonst Fehler | Server ohne `ETag` (FSDI-Liste, `adr/0025` §3) oder ohne `updated` |
| G6 | `with_fixed_asset_keys` | Varianten eines Items unterscheiden sich in Medientyp und `gsd` | §2.3: drei Varianten mit gleichem Typ und `gsd` |
| G7 | `get_item` | `GET /collections/{id}/items/{item}` gibt es | nur mit OGC-Features-Konformität zugesagt |
| G8 | `materialize_items` | Sortierung nach `id` für einen vollständigen, doppelfreien Lauf | ohne Sort-Extension keine zugesagte Reihenfolge |
| G9 | `_checked_item` | `datetime` gesetzt, mit Zeitzone | STAC erlaubt `datetime: null` mit `start_datetime`/`end_datetime` |

**Folge [A]:** Ein allgemeiner Dialekt ist nicht nur ein neuer `StacDialect`-Wert. G1–G9 müssen aus den Fähigkeiten der Quelle folgen, nicht aus Konstanten.

### 2.3 Was die Proben der FSDI zeigen [M]

Ausgewertet: 6 Proben, 12 Items, alle `stac_version: 1.0.0`.

- **Erweiterungen benutzt, nicht erklärt:** Kein Item nennt `stac_extensions`, alle Assets tragen trotzdem `proj:epsg` (11 von 12 Items) und `file:checksum` (12 von 12). Eine Ableitung nur aus `stac_extensions` fände weder Projektion noch Prüfsumme. Sie muss die Felder selbst lesen.
- **Keine Rollen:** Kein Asset trägt `roles`. „Das Asset mit der Rolle `data`“ trägt als Regel nicht; die Wahl muss über den Medientyp gehen.
- **Schlüssel je Item verschieden:** In 3 von 6 Collections ändern sich die Asset-Schlüssel von Item zu Item (Dateinamen). Ohne `item_assets` an der Collection braucht es Regeln für die Schlüssel (`source.asset_keys`).
- **Varianten nur über ein Herstellerfeld:** Eine Collection hat je Item drei COG mit gleichem Medientyp und gleichem `gsd`; sie unterscheiden sich nur in `geoadmin:variant`. Eine Regel nach Medientyp und `gsd` (G6) kann sie nicht trennen.
- **Mischformate:** Neben COG stehen GeoPackage, ZIP und NetCDF im selben Item. Die Wahl des Assets ist je Collection zu treffen, nicht je Quelle.
- **Die Collection der Probe ist nicht die der Quelle:** Sie ist der gelistete Eintrag aus Postgres (`v6-warteschlange.md` §2.1). `item_assets`, `summaries` und die Konformität der API fehlen darin; die Probe kann den Dialekt so nicht ableiten (§8.1).

### 2.4 Was die geernteten Collections zeigen (Zählung bei Otto) [M]

Aus `stac_merkmale.csv`, je Collection der Rohantwort, die der Harvest behält:

| Merkmal | FSDI (515) | Earth Search (9) |
|---|---|---|
| `stac_version` | 1.0.0: 515 | 1.0.0: 9 |
| erklärte Erweiterungen (`stac_extensions`) | keine | `item-assets` 9, `raster` 6, `eo` 5, `scientific` 6, `view` 5, `storage` (v1) 1, `sar` 1, `sat` 1 |
| `item_assets` | 0 | 9, alle mit Rollen; Daten-Assets COG 8, JPEG 2000 2 |
| Assets an der Collection | 40 (CSV 20, ZIP 13, GeoPackage 6, GRIB 3, PDF 3); 37 davon ohne Rollen; kein COG | 0 |
| `summaries` | `proj` 484, `gsd` 33 | `gsd` 8, `platform` 8, `eo` 6, `instruments` 5, `storage` 3, `proj` 2 |
| `license` | `proprietary` 492, eine Kennung 23 | `proprietary` 9 |
| Link `rel=license` | 432 ja, 83 nein | 9 ja |
| Zeitraum ohne Ende | 0 | 6 |

**Folgen [A]:**

- **Die Ableitung aus `item_assets` trägt bei der FSDI nie**, bei Earth Search immer. Für die FSDI kommen Asset-Schlüssel und Medientypen nur aus den Items der Probe (§2.3, §8.1). Die Probe muss also Items mitbringen; das tut sie bei STAC-Quellen schon (`adr/0031` §4.4, Nachtrag M5-20).
- **Projektion an der Collection** steht bei der FSDI fast überall in `summaries` (484 von 515), obwohl keine Collection die Projection-Extension erklärt. Das bestätigt §2.3: Felder lesen, nicht `stac_extensions`.
- **83 FSDI-Collections mit `proprietary` ohne Lizenz-Link** halten nach V6 (F1 = 2) an, sobald sie Kandidaten werden. Das ist eine Frage der Lizenz, nicht des Dialekts; V9 ändert daran nichts.
- **Storage v1** kommt bei Earth Search vor (eine Collection, Requester Pays). Der Nebenbefund zu Storage v2 (§3.2) betrifft also heute keine geerntete Collection.

## 3. Stand der Technik

### 3.1 Spezifikation

- **Fassungen:** STAC API v1.0.0 vom 24.04.2023 (davor rc.1 bis rc.4) [P\*, stac-api-spec `CHANGELOG.md`]; STAC 1.1.0 vom 10.09.2024 [P\*, stac-spec `CHANGELOG.md`].
- **Konformitätsklassen** [P\*, `overview.md` und die README der Extensions]:
  - Grundklassen `https://api.stacspec.org/v1.0.0/core`, `…/collections`, `…/ogcapi-features`, `…/item-search`; dazu die OGC-Klassen `ogcapi-features-1/1.0/conf/core`, `oas30`, `geojson` (so in stac-fastapi, `conformance.py`).
  - Extensions je Pfad: `…/item-search#filter`, `#query`, `#fields`, `#sort` (Sort auf `main` schon als `v1.1.0`), `#context` (hängt auf `v1.0.0-rc.2`); Filter zusätzlich mit OGC-Klassen `ogcapi-features-3/1.0/conf/filter`, `features-filter` und den CQL2-Klassen (`cql2-text`, `cql2-json`, `basic-cql2`, `advanced-comparison-operators` …); Aggregation bei stac-server als `v0.3.0/aggregation`.
  - **Versionen streuen:** stac-server mischt v1.0.0, `rc.3` (Transaction) und `v0.3.0` (Aggregation) [P\*]. pystac-client prüft die Klassen deshalb per Muster auf den Pfadteil, nicht auf die Version (`conformance.py`) [P\*]. **Folge [A]:** Der Steckbrief vergleicht ebenso nach Pfadteil.
- **Wo `conformsTo` steht:** Die Landing Page muss es führen (seit v1.0.0-beta.1), OGC API zusätzlich unter `/conformance`; eine Gleichheitsregel nennt die Spezifikation nicht [P\*]. Der stac-api-validator führt abweichende Listen als typischen Fehler [P\*, README]. **Folge [A]:** beide lesen, vereinigen, Abweichung im Steckbrief vermerken (§6, Anfrage 2).
- **Item Search** [P\*, `item-search/README.md` auf `main`]:
  - „Implementing `GET /search` is required, `POST /search` is optional, but recommended.“ Das bestätigt G1.
  - Parameter `limit`, `bbox`, `datetime`, `intersects`, `ids`, `collections`; `bbox` und `intersects` schließen sich aus.
  - Über dem Maximum muss der Server so antworten, als wäre das Maximum angefragt, ohne Fehler. Das passt zur FSDI (`limit` 101 → 100 Items, M5-08 §2).
  - Zu unbekannten Parametern sagt der Abschnitt nichts. Die FSDI antwortet mit `400`, Earth Search übergeht sie (§2.2 G2).
- **Paging** [P\*, ebd.]: Ohne `next`-Link ist die Seite die letzte. Ein Link trägt `method` (Vorgabe `GET`), `headers`, `body` und `merge`; `merge: true` heißt, `headers` und `body` werden in die ursprüngliche Anfrage gemischt. Ein Format der Marke schreibt die Spezifikation nicht vor.
- **Zählung:** `numberMatched`/`numberReturned` sind seit rc.2 optional; die Context-Extension ist „Deprecated“, in stac-fastapi seit 3.0.0 entfernt und in stac-server seit 4.0.0 abgeschaltet [P\*]. Das bestätigt G4: Eine Zahl gibt es oft nicht.
- **Filter** [P\*, Filter-README]: `/queryables` je API und je Collection sind Pflicht, auch als statisches Dokument; nur die Queryables dürfen im Ausdruck stehen. `IN` gehört nach CQL2 zu `advanced-comparison-operators`, nicht zu `basic-cql2` [S]; stac-server kennt `in` seit 3.11.0, wirbt aber nur mit `basic-cql2` [P\*]. Die Query-Extension wird nicht abgekündigt und sagt nichts zu unbekannten Operatoren oder Eigenschaften [P\*]. Dass Earth Search sie still übergeht, ist unsere eigene Messung (`adr/0021`), kein Satz der Spezifikation.

### 3.2 Metadaten (STAC 1.0 gegen 1.1, Extensions)

| Thema | Stand | Folge hier |
|---|---|---|
| `license` | SPDX-Kennung oder -Ausdruck, sonst `other` mit Link `rel=license`; `proprietary` und `various` sind abgekündigt [P\*, Collection-Spec] | wie in V6 (F1 = 2): drei Wörter, die auf den Link zeigen |
| `bands` | Kernfeld in 1.1, Nachfolger von `eo:bands` und `raster:bands` [P\*, `common-metadata.md`] | Normalisierung nach Version (§5.3), wie heute bei Earth Search |
| `item_assets` | in 1.1 Teil des Kerns, nicht Pflicht; soll alle Assets der Items vereinigen [P\*] | wo vorhanden: feste Schlüssel ohne Regel; sonst Probe-Items vergleichen (§2.3) |
| Rollen | `data`, `metadata`, `thumbnail`, `overview`, `visual`; mindestens eine je Asset empfohlen [P\*, `best-practices.md`] | nur Empfehlung: die FSDI setzt keine (§2.3); Wahl über Medientyp |
| Projektion | `proj:epsg` seit v1.2.0 abgekündigt, in v2.0.0 entfernt; `proj:code` als `"EPSG:…"` [P\*] | `access/resolve.py` liest beide [P] |
| Auth | `auth:schemes` (Catalog, Collection, Item), `auth:refs` an Assets und Links; Typen u. a. `http`, `s3`, `signedUrl`, `oauth2`, `apiKey` [P\*] | jedes Vorkommen → `stac_auth` |
| Storage | v2.0.0 (30.08.2024) ersetzt `storage:requester_pays` am Asset durch ein Schema-Objekt unter `storage:schemes` mit `requester_pays` [P\*, CHANGELOG] | **Befund [P]:** `discovery/stac.py` `_requester_pays` sucht im Schema-Objekt nach `storage:requester_pays` und übersieht damit v2. Kleine Korrektur, gehört zu S4 |
| Datei | `file:checksum` als Multihash [P\*] | Fassung einer Eingabe wie heute |

### 3.3 Server

| Server | Suche | Filter | Paging | Zählung | Zugang |
|---|---|---|---|---|---|
| stac-fastapi-pgstac | GET und POST [P\*] | Extensions per `ENABLED_EXTENSIONS`, ohne Variable alle an [P\*]; CQL2-Text aus dem POST-Modell entfernt (3.0.3) [P\*] | Marke `token=next:…`/`prev:…`: bei GET in der Adresse, bei POST im Body mit den übrigen Parametern [P\*, `models/links.py`] | `numberMatched` im Kernmodell seit 3.0.4 [P\*] | — |
| stac-server (Element 84; Earth Search) | GET und POST [P\*] | Query, Filter (nur CQL2-JSON), Fields, Sort, Aggregation [P\*, `docs/reference/api.md`] | Marke `next`; GET in der Adresse, POST mit `merge: false` und ganzem Body [P\*, `src/lib/api.ts`] | `numberMatched` [P\*] | Asset-Adressen auf Wunsch als vorsignierte S3-Adressen [P\*] |
| geoadmin/service-stac (FSDI) | POST belegt [P\*], GET ? | ? (laut `adr/0023` §9.1 weder Query noch CQL2 [P]) | Marke `cursor`; POST-Link mit `merge: true` und Body `{limit, cursor}`; GET-Link nur `href` [P\*, `pagination.py`] | nein (M5-08 §2) | — |
| stac-fastapi-elasticsearch-opensearch | ? | ? | Parameter `token` [P\*] | kann bei Zeitablauf der Zählung fehlen [P\*] | Beispiele mit Basic und OAuth2 [P\*] |
| CMR-STAC (NASA) | ? | ? | Marke in `next`; gemeldete Fehler beim Weiterblättern [S] | ? | ? |
| Planetary Computer | ? | ? | ? | ? | Assets nur mit SAS-Token eines Signier-Dienstes [S] |
| Franklin, resto, pygeoapi | Stand und Verhalten nicht belegt; pygeoapi eher zum Durchsuchen von Dateien als Item Search [S] | | | | |
| Copernicus Data Space, EODC | nicht geprüft | | | | |

**Folgerungen [A]:**

- **Drei Paging-Formen, drei Feldnamen** (`token`, `next`, `cursor`), dazu GET- und POST-Links. Ein fester `marker_field` (heute je Dialekt) trägt nicht; dem Link zu folgen, wie es pystac-client tut (`stac_api_io.py`, `get_pages`: Methode aus dem Link, bei `merge: true` mischen, sonst nur der Body des Links) [P\*], trägt.
- **Behauptung ist Hinweis:** pystac-client wirft ohne `item-search` bei `search()` einen Fehler und hat keinen Ersatz; für Collections fällt es auf das Verhalten eines statischen Katalogs zurück [P\*, `client.py`]. Es vertraut also der Konformität, misst aber nicht. Wir messen zusätzlich, was wir benutzen (§6).
- **Vorsignierte und SAS-Adressen** sind eine eigene Hürde neben `auth:*`; sie zeigen sich in Verify als `403`/`404` oder an einer Signier-API in den Links. Beides → `stac_auth`.

### 3.4 Statische Kataloge

- Ein statischer Katalog „can not respond to queries“; Dateien `catalog.json` und `collection.json` mit Links `root`, `parent`, `child`, `item` [P\*, `best-practices.md`]. Eine Regel, wie ein Client API und statischen Katalog unterscheidet, nennt die Spezifikation nicht [P\*].
- **Regel hier [A]:** Wurzel mit `conformsTo`, das die Core-Klasse enthält, oder mit Link `rel=search` → API; sonst statisch (`stac_static`, F5).

## 4. Was ableitbar ist

### 4.1 Je Fähigkeit

| Fähigkeit | Quelle der Ableitung | Ableitbar? | Was gemessen werden muss |
|---|---|---|---|
| Item Search vorhanden | `conformsTo`: `item-search` | ja | eine Suche mit `limit=1` antwortet `200` mit `FeatureCollection` |
| `POST /search` | — (Spezifikation: nur GET Pflicht) | nein | `POST` mit `limit=1`: `200` oder `405` |
| Einzelabruf | `conformsTo`: `ogcapi-features` | ja | ein Item aus der Suche per `GET …/items/{id}` |
| Seitenmarke | — | nein | `next`-Link der Testsuche: Methode, Adresse, Body, `merge`; zweimal folgen, keine Wiederholung |
| `numberMatched` | — | nein | steht es in der Antwort? |
| Sort | `conformsTo`: `#sort` | ja (Behauptung) | `sortby=id` wirkt (zwei Items in Reihenfolge) |
| Fields | `conformsTo`: `#fields` | ja (Behauptung) | wird in V9 nicht benutzt (Regel V lebt ohne) |
| Query | `conformsTo`: `#query` | nur die Behauptung | ob es filtert, nur je Eigenschaft und Operator (Earth Search: still ignoriert) |
| Filter/CQL2 | `conformsTo`: `filter`, `cql2-json`, `basic-cql2`; `queryables` | Behauptung und Liste der Eigenschaften | ob es filtert; in V9 nicht benutzt (F4) |
| Aggregation | `conformsTo`: `aggregation` | Behauptung | Form ist je Server eigen; in V9 nicht benutzt |
| Validatoren | — | nein | `ETag`/`Last-Modified` an Collection und Liste, `updated` am Dokument |
| Grenze für `limit` | — | nein | `limit=101`: `200` mit wie vielen Items, oder `400` |
| Fehlerverhalten | — | nein, und nicht nötig | Regel I und `SearchParams` prüfen vor der Quelle; unbekannte Felder schickt der Dialekt nie (§5.3) |
| STAC-Version, Normalisierung | `stac_version` an Collection und Item | ja | — |
| Asset-Schlüssel | `item_assets` (in STAC 1.1 Teil des Kerns) oder Vergleich der Probe-Items | teils | gleich in allen Probe-Items? sonst Regel nach Typ und `gsd`, sonst Stopp |
| Format | Medientyp des Assets; Verify (`adr/0025` §6.3) | ja | Verify wie heute |
| Projektion | `proj:code` (v2), `proj:epsg` (v1), TIFF-Kopf aus Verify | ja | — |
| Prüfsumme | `file:checksum` | ja | — |
| Auth | `auth:schemes`/`auth:refs`, `401`/`403` in Verify | ja | Verify wie heute |
| Requester Pays | `storage:requester_pays`, `storage:schemes` | ja (`discovery/stac.py` liest es schon) | — |
| Mehrere Stände je Kachel | — | nein | §9 Fall 8 von `adr/0031`: Frage an Otto |
| Lizenz | `license`, Link `rel=license` | nein (Otto, Regeln) | — |

### 4.2 Folgerung

- **Konformität allein reicht nicht [A]:** Sie sagt, was eine API anbietet, nicht wie sie es tut (Paging, POST, Validatoren). Für G1, G3, G4, G5 braucht es eine Messung an der Quelle.
- **Behauptung gegen Verhalten:** Wo die Konformität etwas verspricht, was wir benutzen würden (Sort, Einzelabruf), prüft die Messung es an einem Beispiel. Wo eine stille Fehlfunktion Ergebnisse verfälschen würde (Query, CQL2), benutzt der allgemeine Dialekt die Fähigkeit nicht (F4).
- **Metadaten sind je Collection:** Format, Asset-Schlüssel, Projektion und Stände unterscheiden sich innerhalb einer Quelle (§2.3). Sie gehören in den Eintrag, wie heute `source.asset_keys` und `source.item_states`, und in die Probe des Kandidaten. Die Fähigkeiten der API gehören zur Quelle.

## 5. Entscheidung: allgemeiner Dialekt mit Steckbrief

### 5.1 Wo die abgeleiteten Fähigkeiten liegen

| | Option | Bewertung |
|---|---|---|
| D1 | **Steckbrief je Quelle als Datei** `backend/catalog/stac_profiles/<source>.yaml`, geschrieben vom Harvest-Lauf aus Konformität und Messreihe, im Image, im Lauf-PR sichtbar | ein Ort je Quelle (B13); Laufzeit ohne zusätzliche Anfrage; jede Änderung als Diff; offline testbar |
| D2 | Beim Start jedes Prozesses `/conformance` holen und ableiten | Netz beim Start, je Instanz andere Antworten möglich, nicht im Review; widerspricht dem Start ohne Quelle (Registry-Prüfung beim Bau) |
| D3 | Im Eintrag je Datensatz | dieselben Werte in jedem Eintrag einer Quelle; eine Änderung der API berührt viele Dateien |
| D4 | Handgeschriebener Dialekt je Quelle (heute) | jede Quelle eine Aufgabe der Stufe B; §9 Fall 2 hält jeden neuen STAC-Kandidaten an |

**Empfehlung D1 (F1).** Die Datei liegt nicht unter `sources/`, weil `read_sources` dort jede YAML als Quelle liest (`catalog/sources.py`). `sources/` bleibt Ottos Konfiguration, `stac_profiles/` das Gemessene.

### 5.2 Form des Steckbriefs (Vorschlag)

```yaml
# Measured by the harvest run (adr/0040 §6); never edited by hand. One file per source with protocol stac-api.
source_id: example-stac
measured_on: 2026-12-01
stac_api_version: 1.0.0            # from the conformance URIs
conforms_to:                       # the classes we read, normalised; the full list stays in the probe
  item_search: true
  ogcapi_features: true
  sort: true
  fields: false
  query: false
  filter: false
  aggregation: false
search:
  post: true                       # measured: POST /search limit=1 answered 200
  max_limit: 100                   # measured: limit=101 answered 100 items
  number_matched: false            # measured: no numberMatched in the answer
paging:
  form: post_body_merge            # get_query | post_body | post_body_merge
  marker_fields: [cursor]          # the fields of the link that change from page to page
  checked_pages: 3                 # followed twice, no item twice
item_fetch: true                   # measured: GET .../items/{id} of an item from the search answered 200
validators:
  collection_etag: true
  collection_updated: true
verdict: full_capable              # or the first reason it is not (§7.2)
reasons: []
```

- Streng gelesen wie die übrigen Dateien des Katalogs (pydantic, `extra="forbid"`, kein Feld ohne Wert).
- **`verdict`** ist die Zusammenfassung für Warteschlange und Registry-Prüfung; `reasons` nennt jeden Grund aus §7.2.
- Für Earth Search und die FSDI schreibt der Lauf den Steckbrief genauso. Er ist dort die Selbstprüfung der Ableitung: Er muss dieselben Werte ergeben wie die beiden handgeschriebenen Dialekte (§11, S1, S2).

### 5.3 Der allgemeine Dialekt

Neuer `AdapterKind` `stac-api-v1`. Der Dialekt wird aus dem Steckbrief gebaut, nicht von Hand:

| Stelle | allgemein |
|---|---|
| Suche | `POST /search`, wenn `search.post`; sonst `GET /search` mit Parametern (dann ohne `intersects` über einer Länge, die in eine Adresse passt; sonst `bbox` aus der Hülle und Nachfilter in `api` — Entscheidung im Plan von S3) |
| Body bzw. Parameter | nur `collections`, `limit`, `bbox`/`intersects`, `ids`, `datetime`; `sortby` nur mit `conforms_to.sort`. Nichts, was der Steckbrief nicht deckt (G2) |
| `limit` | höchstens `search.max_limit` |
| Seitenmarke | dem `next`-Link folgen, wie er ist: Methode, Adresse, Body, `merge`. Unsere Marke (Regel III) trägt nur die Felder aus `paging.marker_fields`, höchstens 1 KB; ein Link auf einen anderen Host oder Pfad als `<endpoint>/search` ist `UpstreamShapeError` |
| Filter | `FilterSupport(intersects=True, ids=True, cql2=False, query=False)`; Einträge mit `search_filters` weist `check_adapter_specs` ab (F4) |
| Normalisierung | nach `stac_version`: 1.0 mit `eo:bands` → `bands` spiegeln (wie Earth Search), 1.1 unverändert; `proj:epsg` bleibt, `access/resolve.py` liest beide |
| Einzelabruf | nur mit `item_fetch`; sonst ist der Eintrag materialisiert und das Item kommt aus pgstac |
| Item-Haltung | **materialisiert** (F2); `materialize_items` liest mit Sortierung nach `id`, wenn `sort`, sonst in der Reihenfolge der Quelle mit der heutigen Prüfung auf doppelte Items |
| Fassung eines Laufs | `ETag` und `updated`, wo es beide gibt; sonst das, was es gibt; ohne beides der Inhalts-Hash über die gelesenen Items (jeder Lauf liest dann alles) (G5) |
| Coverage | `local-sql` aus den eigenen Items |
| `datetime: null` | Item mit `start_datetime`/`end_datetime` wird angenommen; ohne beides nicht (G9) |

**Warum materialisiert (F2) [A]:**

- Die Coverage Map ist Pflicht (ENTSCHEIDUNGEN §5). Föderiert gibt es sie nur über eine Aggregation der Quelle, und deren Form ist je Server eigen (`earth_search_coverage.py`, 401 Zeilen).
- Eine materialisierte Collection hängt bei Suche und Kachel nicht an der Quelle; Fehlerverhalten der Quelle (§3) trifft nur den Harvest-Lauf, nicht den Nutzer.
- Das begrenzt die Größe: **höchstens 250 000 Items** je Collection, rund das Zweieinhalbfache von swissALTI3D (rund 100 000 Items, 1 000 Seiten, 280 MB Metadaten je vollem Lauf, M5-08 §2). Bei 1 s Abstand je Seite sind das rund 45 Minuten je Lauf. Größer heißt gelistet, Grund `stac_size`, bis ein handgeschriebener Dialekt mit Aggregation kommt.

### 5.4 Was mit den beiden Dialekten geschieht (F3)

| | Option | Bewertung |
|---|---|---|
| 1 | **Earth Search bleibt handgeschrieben** (föderiert, Aggregation, Query-Filter, Golden-Test). **Die FSDI wechselt** zu `stac-api-v1`, sobald ein Vergleichstest auf ihren Fixtures zeigt, dass der allgemeine Dialekt mit ihrem Steckbrief dieselben Anfragen schickt und dieselben Items liefert | eine handgeschriebene Ausnahme mit Grund, ein Beweis am lebenden Beispiel |
| 2 | beide bleiben | zwei Wege für dasselbe; der allgemeine bleibt ungeprüft an einem echten Eintrag |
| 3 | beide wechseln | Earth Search verlöre Aggregation und Filter (Sentinel-2 ist föderiert, zig Millionen Items, nicht materialisierbar) |

**Empfehlung 1.** `swissalti3d` bleibt dabei unverändert; nur `source.adapter` wechselt, und der Vergleichstest ist Teil desselben PR.

## 6. Messreihe im Harvest-Lauf

Je Quelle mit `protocol: stac-api` und je Lauf einmal, über `gateway` mit der Policy der Quelle (Host, Abstand, `robots.txt`, `User-Agent`; `adr/0025` §6.2):

| # | Anfrage | liest |
|---|---|---|
| 1 | `GET <endpoint>` (Landing Page) | `conformsTo`, Links `conformance`, `search`, `data` |
| 2 | `GET <endpoint>/conformance` | `conformsTo`; weicht es von 1 ab, gilt die Vereinigung und der Steckbrief nennt es |
| 3 | `POST <endpoint>/search` mit `limit=2` und einer Collection, die der Lauf schon kennt (ohne `sortby`) | Antwort, `numberMatched`, `next`-Link; `405` heißt `post: false`, dann dasselbe als `GET` |
| 4–5 | dem `next`-Link zweimal folgen | Form der Marke, keine Wiederholung |
| 6 | dieselbe Suche mit `sortby=id` (nur mit `sort`) | Reihenfolge wirkt |
| 7 | `GET …/items/{id}` eines Items aus 3 (nur mit `ogcapi-features`) | `200` |
| 8 | `limit=101` (nur wenn 3 ein `next` hatte) | Grenze |

- **Höchstens 8 Anfragen** je Quelle und Lauf, gezählt im Budget der Quelle (`max_requests_per_run`).
- **Nie absichtlich falsche Anfragen** (keine unbekannten Felder, keine kaputten Marken): Wie eine Quelle Fehler beantwortet, braucht der Dialekt nicht zu wissen, weil er nur schickt, was der Steckbrief deckt (§5.3).
- **Ergebnis:** der Steckbrief (§5.2). Eine Änderung gegenüber dem letzten Lauf steht im Bericht des Laufs. Ändert sie sich bei einer Quelle mit vollen Einträgen, hält der Lauf-PR den automatischen Merge an (F6).
- **Keine Pixel, keine Assets:** Assets prüft weiter Verify je Kandidat (`adr/0025` §6.3).

## 7. Voller Eintrag und gelistet trotz STAC

### 7.1 Zwingend für einen vollen Eintrag über `stac-api-v1`

Zusätzlich zu `adr/0031` §8 (Lizenzstufe, Konto, Format, Profil, Reihe, Host, Verify):

| # | Pflicht | Beleg |
|---|---|---|
| P1 | Quelle hat Steckbrief mit `verdict: full_capable` | Steckbrief |
| P2 | `item_search` und eine funktionierende Suche (POST oder GET) | Messreihe 1–3 |
| P3 | Paging folgt dem Link ohne Wiederholung, oder die Collection passt auf eine Seite | Messreihe 4–5 |
| P4 | Collection mit höchstens 250 000 Items (`numberMatched` oder Zählung im ersten Materialisieren) | Steckbrief bzw. Lauf |
| P5 | Assets unter `https` auf Hosts des Eintrags, `Range` → `206`, ohne Login und ohne signierte Adressen | Verify, `asset_hosts` |
| P6 | Genau ein Daten-Asset je Rolle im Eintrag, über Medientyp, `gsd` oder `item_assets` trennbar | Probe |
| P7 | CRS je Datei bekannt (`proj:code`, `proj:epsg` oder TIFF-Kopf) | Probe, Verify |
| P8 | Zeit je Item: `datetime` oder `start_datetime`/`end_datetime` | Probe |
| P9 | Ein Stand je Ort, oder Otto hat die Regel `item_states` gesetzt | Probe; sonst §9 Fall 8 |
| P10 | Keine Suchfilter an der Quelle nötig | Profil |

### 7.2 Gelistet trotz STAC

| Grund (`code`) | Fall |
|---|---|
| `stac_static` | statischer Katalog ohne API (`catalog.json`, `child`/`item`-Links, kein `conformsTo`) (F5) |
| `stac_search` | keine Item Search, oder sie antwortet nicht mit einer `FeatureCollection` |
| `stac_paging` | `next`-Link fehlt trotz voller Seite, zeigt woanders hin, wiederholt Items oder trägt eine Marke über 1 KB |
| `stac_auth` | Suche oder Assets nur mit Login, Token oder signierten Adressen (`auth:schemes`, `401`/`403`, Signier-Dienst); `adr/0027` |
| `stac_requester_pays` | `storage:requester_pays` (Landsat bei Earth Search) |
| `stac_href` | Assets nicht unter `https` (z. B. `s3://`), ohne bestätigte Umschreibung |
| `stac_size` | mehr als 250 000 Items |
| `asset_keys` | Varianten nur über ein Herstellerfeld trennbar (§2.3) |
| `item_states` | mehrere Stände je Ort ohne Regel (`adr/0031` §9 Fall 8) |
| `stac_claims` | Konformität behauptet Sort oder Einzelabruf, die Messung widerlegt es |

Auch ein gelisteter Eintrag bleibt Eingang des Anzeige-Wegs (`adr/0039` §3): Eine Collection mit COG-Assets, die nur an `stac_size` oder `stac_paging` scheitert, kann trotzdem als Bild auf die Karte, sobald A2 von `adr/0039` gebaut ist [A].

## 8. Probe (V1) und Warteschlange (V6)

### 8.1 Probe

Heute (`discovery/propose.py`, `probe_document`): gelisteter Eintrag aus Postgres, 1–3 Items der Quelle, Verify. Neu für STAC-Kandidaten:

- **Rohfassung der Collection der Quelle**, gekürzt auf `stac_version`, `stac_extensions`, `item_assets`, `summaries`, `assets` (Schlüssel, Medientyp, Rollen, `proj:*`, `gsd`), `extent`, `license` und Links `rel=license`. Sie liegt im Harvest schon vor (`earthx_raw_record`); kein zusätzlicher Abruf.
- **Verweis auf den Steckbrief** der Quelle mit `measured_on`, damit die Session sieht, nach welchem Stand sie anbindet.
- Grenze von 50 KB wie heute (`adr/0031` §4.4).

Damit füllt die Session des Laufs `source.asset_keys`, `source.asset_hosts`, Projektion und Zeit aus Dateien, ohne Netz (`adr/0031` §2).

### 8.2 Warteschlange

`discovery/queue.py` (V6, #446) prüft heute „Quelle ohne Adapter“ so: Die Quelle ist `stac-api`, und ihr Endpunkt ist der eines vollen Eintrags mit einem Dialekt aus `stac_api.DIALECTS` (`v6-warteschlange.md` §4.2). Neu:

1. Quelle `stac-api` mit Steckbrief `full_capable` → Adapter vorhanden (`stac-api-v1`), auch ohne vollen Eintrag dieser Quelle.
2. Quelle mit handgeschriebenem Dialekt → wie heute.
3. Steckbrief mit anderem `verdict` → gelistet mit dessen Grund aus §7.2 statt `adapter`.
4. P4–P9 je Kandidat aus Probe und Verify → gelistet bzw. angehalten mit Grund; P9 ist ein Stopp nach §9 Fall 8, kein Weg.
5. Die Zusammenfassung „waiting for an adapter“ (`adr/0031` Ergänzung 1) trennt: CKAN-Dateien, STAC-Quellen mit Grund, sonstige Protokolle.

Die Weg-Regeln von V6 bleiben ein Tupel; nur `FullWay.blockers()` liest zusätzlich den Steckbrief. `onboarding.yaml` bekommt keinen neuen Schlüssel.

### 8.3 Abbruchregel §9 Fall 2

`adr/0031` §9 Fall 2 („neuer Adapter oder Dialekt“) trifft einen STAC-Kandidaten nach V9 nur noch, wenn sein Steckbrief nicht `full_capable` ist. Das ist ein Nachtrag an `adr/0031` §8 und §9 mit der Annahme dieses ADR.

## 9. Wirkung auf den Bestand

**Heute [M] (45 Kandidaten vom 27.11., Ergebnis von V6 nach Ottos Antworten, `v6-warteschlange.md` §14.2):**

| Quelle | Kandidaten | Grund „gelistet“ | hilft V9? |
|---|---|---|---|
| `opendata-swiss` | 20 | Adapter (CKAN, einzelne Dateien auf einem Host des Kantons Genf), Profil, Reihe | nein: keine STAC-Quelle |
| `govdata` | 19 | Adapter (CKAN, HDF5 auf einem Bundeshost), Profil, Format, Reihe | nein |
| `fsdi-stac` | 6 | Profil (Kategorie `other`), bei zwei zudem Format | nein: Dialekt gibt es schon |

**Folge [A]:** V9 bringt heute keinen Kandidaten in den vollen Weg. Die Engpässe sind Profile (45 von 45, V8), ein Weg für einzelne Dateien aus CKAN (39) und Formate (21).

**Wo V9 wirkt:**

- **STAC Index als Register (M5-21):** 153 Kataloge, davon 65 APIs und 88 statisch (gemessen am 06.11.2026, `adr/0025` §3). Jede API, die Otto als Quelle aufnimmt, braucht ohne V9 einen Dialekt; mit V9 nur eine Datei unter `sources/`, den Steckbrief aus dem nächsten Lauf und die bestätigten Hosts.
- **Quellen aus `adr/0023`:** EODC (`eodc:vienna`, über 100 Collections), Copernicus Data Space, DLR, JAXA. Bei jeder sind Zugang und Lizenz noch offen.
- **Gelistete Einträge, die auf eine STAC-API zeigen:** Zahl unbekannt; Anhang A zählt sie je Host.
- **Rückwirkend die FSDI:** 209 Collections lagen am 27.11. über dem Verify-Budget, 53 ohne lesbares Format (`docs/harvest/laeufe/2026-11-27/README.md`). Für die FSDI ändert V9 nichts am Adapter, aber die Pflichtpunkte aus §7.1 werden für sie dieselben wie für jede STAC-Quelle.

### 9.1 Zählung bei Otto: gelistete Einträge mit STAC-Verweis [M]

Aus `stac_hosts.csv`, `stac_verweise.csv` und `stac_je_eintrag.csv` (28.11.2026). Bezugsgröße: GovData 169 973 Einträge, davon 81 250 sichtbar; opendata.swiss 16 328, davon 6 402 sichtbar.

| Host | Art | Einträge | davon sichtbar | Lizenz | Quelle der Einträge | bekannte STAC-Quelle? |
|---|---|---|---|---|---|---|
| `data.geo.admin.ch` | STAC Browser | 566 | 5 | K1, K2 | fast nur opendata.swiss, meist `duplicate` | ja (FSDI) |
| `geofiles.be.ch` | statischer Katalog (`catalog.json`, `collection.json`) | 205 | 0 (alle Link verborgen) | K1 | opendata.swiss; 15 Raster, 190 Vektor | nein |
| `data.geo.admin.ch` | Collection der API | 32 | 0 | K1, K2 | opendata.swiss, 30 `duplicate`, 2 in Prüfung | ja (FSDI) |
| `geoservice.dlr.de` | Collection der API | 30 | 25 | K2 | GovData | **nein** |

**Lesart [A]:**

- **Nur eine fremde STAC-API:** Unter rund 186 000 gelisteten Einträgen aus CKAN zeigen 30 auf eine STAC-API, die keine Quelle ist, alle auf die DLR. Die übrigen Verweise zeigen auf die FSDI, die schon direkt geerntet wird; die Dublettenerkennung hat sie fast alle als `duplicate` erkannt.
- **DLR als möglicher erster Kandidat für S3 nach M5:**
  - 30 Einträge, 25 sichtbar, alle K2 (Lizenzstufe `processing` möglich nach B11, Nachtrag 27.11.).
  - Die 25 sichtbaren sind nach Datenart 14 Raster, 8 Dienst und 3 sonstige.
  - Vor der Aufnahme als Quelle: Zugang und Login (`adr/0023` §5.4, Belegstufe S: „Der Download braucht dort möglicherweise ein Login.“), Hosts der Assets, Lizenz der Collections. Die Messreihe aus S2 zeigt Konformität und Paging, Verify zeigt den Zugang (`stac_auth`, §7.2). Die Aufnahme unter `backend/catalog/sources/` entscheidet Otto (neuer Host).
- **Statische Kataloge (F5):** ein Host mit 205 Einträgen, keiner sichtbar. Das stützt F5 = 1: eine eigene Aufgabe lohnt heute nicht.
- **Folge für die Reihenfolge nach M5:** Der Nutzen von S3 hängt an neuen Quellen: der DLR, den APIs aus dem STAC Index (M5-21) und denen aus `adr/0023`. Aus dem heutigen Bestand allein kommt kein weiterer STAC-Kandidat.

## 10. Kosten und Risiken

**Kosten [A]:**

- Bau: vier PRs der Stufe B (§11), zusammen rund 1 200–1 500 Zeilen Code und Tests.
- Quellen: höchstens 8 Anfragen je STAC-Quelle und Lauf zusätzlich; bei 10 Quellen 80 Anfragen je Lauf.
- Laufzeit: Materialisieren bis 250 000 Items rund 45 Minuten je Collection beim ersten Lauf; danach bedingt (`ETag`, `updated`) oder voll, wo die Quelle keine Validatoren hat.
- Speicher: rund 150 MB in Postgres je 100 000 Items in der Form der FSDI (§10.1); übertragen werden dafür rund 280 MB (M5-08 §2).

**Risiken:**

| Risiko | Gegenmittel |
|---|---|
| Server behauptet Konformität, die er nicht erfüllt | Messreihe prüft, was benutzt wird; Query und CQL2 benutzt V9 nicht (F4) |
| Server ändert Paging oder Konformität nach einem Update | Steckbrief je Lauf neu, Diff im Bericht; Änderung bei Quellen mit vollen Einträgen hält den Merge an (F6); allgemeiner Live-Smoke (V4) |
| `next`-Link führt auf fremden Host oder Pfad | `gateway`-Allowlist; zusätzlich Prüfung auf `<endpoint>/search` (§5.3) |
| Marke im Link wächst (ganzer Body wie bei Earth Search) | nur `marker_fields` in unsere Marke, Deckel 1 KB, sonst `stac_paging` |
| Signierte oder befristete Asset-Adressen | `stac_auth`; nichts mit Token (ENTSCHEIDUNGEN §1) |
| Große Collections belasten die Quelle | Grenze 250 000 Items, Abstand je Host aus `hosts.yaml`, Budget je Lauf |
| Ein Fehler im allgemeinen Dialekt trifft alle Quellen | Vergleichstest gegen die FSDI-Fixtures (§5.4), Golden-Test Earth Search bleibt; Fixtures synthetisch je Paging-Form |
| Ableitung aus `stac_extensions` übersieht Felder | Felder selbst lesen (§2.3) |

### 10.1 Platzbedarf in Postgres (zu F2)

**Gemessen [M]** (Methode oben): 100 000 synthetische Items in der Form eines materialisierten FSDI-Items.

| Größe | Wert |
|---|---|
| JSON der Items, wie sie in pgstac gehen | 222 MB, rund 2 200 Bytes je Item |
| Zuwachs der Datenbank nach `VACUUM ANALYZE` | **150 MB, rund 1 500 Bytes je Item** |
| davon Tabelle der Items (Partition) | 137 MB |
| davon Indizes | 13 MB |
| davon TOAST | 1 MB |
| Dauer des Ladens in der Sitzung | 7 min (417 s) |

pgstac legt das Item als `jsonb` ab; das ist kleiner als der JSON-Text. Die Items der Probe der FSDI (§2.3) haben 1–39 Assets; das Muster mit 4 Assets liegt im üblichen Bereich.

**Schätzung für rund 20 neue Quellen [A]:**

| Annahme | Items | Platz bei 1 500 B je Item | Platz bei 3fach größeren Items |
|---|---|---|---|
| klein: je Quelle 2 Collections mit 20 000 Items | 0,8 Mio. | rund 1,2 GB | rund 3,6 GB |
| mittel: je Quelle 5 Collections mit 50 000 Items | 5 Mio. | rund 7,5 GB | rund 22 GB |
| obere Grenze: je Quelle 10 Collections an der Grenze von 250 000 Items | 50 Mio. | rund 75 GB | rund 225 GB |

- **„3fach größere Items“** steht für Satellitenszenen mit vielen Bändern und Metadaten-Assets, etwa im Stil von Sentinel-2 bei Earth Search (viele Bänder als eigene Assets, `eo`, `raster`, `view`). Der Faktor ist geschätzt, nicht gemessen.
- **Wahrscheinlich ist der mittlere Fall oder darunter [A]:** Die FSDI hat 515 Collections, von denen 6 Kandidaten wurden (§9). Bei der DLR sind es nach §9.1 rund 25 Collections mit Verweis aus GovData; wie viele Items sie haben, zeigt erst S2.
- **Dazu kommen:** WAL und Sicherungen (je nach Betrieb noch einmal etwa die Größe der Daten), der Index der Suche über gelistete Einträge ist davon nicht berührt (gelistete Einträge liegen nicht in pgstac, B13).
- **Stellschrauben, falls es eng wird:** die Grenze aus F2 senken; `item_states: latest` lädt nur den jüngsten Stand je Kachel (M5-08); Metadaten-Assets (Rollen `metadata`, `thumbnail`) beim Materialisieren weglassen, eine Entscheidung im Plan von S3.

## 11. Schnitt in Umsetzungsaufgaben (V9 Teil 2)

| | Inhalt | Stufe | Größe [A] | hängt ab von |
|---|---|---|---|---|
| **S1** | `catalog/stac_profiles.py`: Modell und Lader des Steckbriefs; reine Funktion `derive(landing, conformance, answers) -> StacProfile` mit `verdict` und Gründen; Tests mit synthetischen Antworten je Server-Art aus §3; Selbstprüfung: die Steckbriefe aus den vorhandenen Fixtures von Earth Search und FSDI ergeben die Werte ihrer Dialekte | B | ~350 | — |
| **S2** | Messreihe im Harvest-Lauf (`discovery/stac.py` bzw. eigenes Modul), schreibt `stac_profiles/<source>.yaml`, Bericht mit Diff, Anhalten des automatischen Merge nach F6 | B | ~350 | S1 |
| **S3** | `stac-api-v1` in `adapters/stac_api.py`: Paging über Links, `sortby` nur mit Sort, GET-Suche, Fassung ohne `ETag`, `datetime: null`; `check_adapter_specs` liest den Steckbrief; Vergleichstest FSDI; Wechsel der FSDI nach F3 | B | ~400 | S1, eine Quelle mit Steckbrief |
| **S4** | Probe mit Rohfassung der Collection und Verweis auf den Steckbrief (V1); Regel „Adapter“ und neue Gründe in `queue` (V6); Nachträge an `adr/0031` §8, §9 und `adr/0011` §11b | B | ~300 | S1, V6 gemergt |

- Jede Aufgabe unter dem Richtwert von etwa 400 Zeilen ohne erzeugte Dateien.
- **Entschieden (F7, Otto 28.11.2026):** V9 gilt für M5 mit diesem ADR als erledigt. S1–S4 kommen nach der Abnahme von M5, zusammen mit dem Block zu `adr/0039` (Projektplan §4, Anzeige-Block). Die Reihenfolge innerhalb bleibt S1 → S2 → S3, S4 nach S1; S1 und S2 prüfen die Ableitung zuerst an Earth Search und der FSDI.
- Vorgeschlagen war: S1, S2 und S4 sofort, S3 mit der ersten neuen STAC-Quelle.
- **Möglicher erster Kandidat für S3 nach M5:** die STAC-API der DLR (`geoservice.dlr.de`; 30 gelistete Einträge aus GovData, 25 sichtbar, alle K2; §9.1). Vorher entscheidet Otto die Aufnahme als Quelle; Zugang und Login prüft S2 bzw. Verify.

## 12. Fragen an Otto — beantwortet am 2026-11-28 (§12a)

Die Fragen stehen mit ihrem ursprünglichen Wortlaut da.

**F1 — Wo stehen die abgeleiteten Fähigkeiten (§5.1)?**
1. Steckbrief je Quelle `backend/catalog/stac_profiles/<source>.yaml`, vom Harvest-Lauf gemessen, im Image, Diff im Lauf-PR **(Empfehlung)**
2. beim Start jedes Prozesses live abfragen
3. in jedem Eintrag des Datensatzes

**F2 — Item-Haltung des allgemeinen Dialekts (§5.3)?**
1. immer materialisiert, höchstens 250 000 Items je Collection, darüber gelistet (`stac_size`) **(Empfehlung)**
2. wie 1, Grenze 1 000 000 Items
3. föderiert, wo die Quelle `numberMatched` liefert; Coverage dann als Stichprobe

**F3 — Earth Search und FSDI (§5.4)?**
1. Earth Search bleibt handgeschrieben; die FSDI wechselt nach bitgleichem Vergleichstest **(Empfehlung)**
2. beide bleiben handgeschrieben
3. beide wechseln

**F4 — Filter an der Quelle?**
1. Der allgemeine Dialekt schickt keine Filter; Einträge mit `search_filters` brauchen weiter einen handgeschriebenen Dialekt **(Empfehlung)**
2. CQL2 aus `queryables`, wo die Konformität es zusagt, mit einer Messung je Filter im Onboarding

**F5 — Statische Kataloge ohne API (88 im STAC Index)?**
1. bleiben gelistet (`stac_static`); eine eigene Aufgabe später, wenn die Zählung es lohnt **(Empfehlung)**
2. in V9: den Katalog über `child`/`item`-Links ablaufen und materialisieren

**F6 — Änderungen am Steckbrief im Lauf-PR?**
1. neuer Steckbrief und Änderungen bei Quellen ohne volle Einträge gehen mit dem automatischen Merge; eine Änderung bei einer Quelle mit vollen Einträgen hält ihn an, du entscheidest **(Empfehlung)**
2. immer automatisch
3. immer du

**F7 — Reihenfolge (§9, §11)?**
1. S1, S2, S4 jetzt; S3 mit der ersten neuen STAC-Quelle oder dem Wechsel der FSDI **(Empfehlung)**: V9 bringt heute keinen der 45 Kandidaten weiter; so gibt es trotzdem gleich Messwerte und eine geprüfte Ableitung
2. S1–S4 jetzt nacheinander
3. V9 ruht, bis eine dritte STAC-Quelle in `sources/` steht (wie `adr/0011` F6); zuerst V8 (Profile) und ein Weg für einzelne Dateien aus CKAN

**F8 — Zählung aus deinem Bestand (Anhang A)?**
1. Du lässt das Skript laufen und schickst die CSV-Dateien; die Zahlen kommen als Nachtrag in §9 und entscheiden F5 und F7 mit **(Empfehlung)**
2. nicht nötig, entscheide ohne Zahlen

## 12a. Antworten Otto (28.11.2026)

- **F1–F6 = 1**, wie empfohlen: Steckbrief je Quelle als Datei (F1); immer materialisiert, höchstens 250 000 Items je Collection (F2); Earth Search bleibt handgeschrieben, die FSDI wechselt nach bitgleichem Vergleichstest (F3); keine Filter an der Quelle (F4); statische Kataloge bleiben gelistet (F5); eine Änderung am Steckbrief einer Quelle mit vollen Einträgen hält den automatischen Merge an (F6).
- **Zu F2 ergänzt:** Schätzung des Platzbedarfs in Postgres je 100 000 Items und für rund 20 neue Quellen. Eingetragen als §10.1.
- **F7 anders:** V9 gilt für M5 mit diesem ADR als erledigt. S1–S4 kommen nach der Abnahme von M5, zusammen mit dem Block zu `adr/0039`. Eingetragen in §0, §11, im M5-Plan §6.2 (Zeilen „Noch offen in M5“ und „V3–V9“) und im Entscheidungslog.
- **F8 = 1:** Die Zählung aus Anhang A lief am 28.11.2026 bei Otto; eingetragen in §0, §2.4 und §9.1.
- **Nachtrag (Otto, 28.11.2026):** Die DLR (`geoservice.dlr.de`, 30 Einträge, 25 sichtbar, K2) ist der mögliche erste Kandidat für S3 nach M5 (§9.1, §11).

## 13. Folgen

- Mit der Umsetzung (S4): Nachträge an `adr/0031` §8 und §9 (Fall 2 nach §8.3), an `adr/0011` §11b (allgemeiner Dialekt neben den handgeschriebenen) und an `KLAERUNGEN` B13 (Steckbriefe als gemessene Dateien im Image, keine Kuratierung).
- M5-Plan §6.2: V9 als für M5 erledigt vermerkt, S1–S4 nach der Abnahme mit dem Block zu `adr/0039` (in diesem PR). Ein Eintrag der Aufgaben in den Projektplan beim Anzeige-Block folgt mit der nächsten Doku-Runde.
- Neue STAC-Quellen bleiben je eine Entscheidung von Otto (neuer Host, Lizenz der Quelle); V9 nimmt keine Quelle auf.

## 14. Risiken und Grenzen dieses Entwurfs

- **Stufe C:** Größen, Zeiten und die Grenze von 250 000 Items sind Schätzungen [A].
- **Keine Messung an einer Quelle:** Alle Aussagen zu fremden Servern stammen aus Spezifikation und Quelltext (§3); ob sie sich so verhalten, zeigt erst S2.
- **Zählung:** am 28.11.2026 bei Otto gelaufen (§2.4, §9.1); `stac_quellen.csv` kam nicht mit, die Zahl der gelisteten Einträge der STAC-Quellen steht deshalb nicht im ADR. Die Erkennung von STAC-Verweisen geht über die Form der Adresse; Verweise ohne `stac` im Pfad zählt sie nicht.

## 15. Quellen

**Im Repo [P]:**

- `backend/earthx/adapters/stac_api.py`, `spec.py`, `federated_search.py`, `earth_search_coverage.py`
- `backend/earthx/discovery/stac.py`, `propose.py`, `probe.py`, `harvest.py`
- `backend/earthx/catalog/sources.py`, `registry.py` (`AdapterKind`, `SourceInfo`), `datasets.py`, `schema.py`
- `backend/earthx/access/resolve.py` (`proj:code`, `proj:epsg`)
- `backend/catalog/sources/*.yaml`, `backend/catalog/candidates/fsdi-stac/*.probe.json`, `backend/Dockerfile`
- `docs/harvest/laeufe/2026-11-27/README.md`
- `docs/plans/m5/v6-warteschlange.md`, `backend/earthx/discovery/queue.py` (PR #446, beim Entwurf vom Branch gelesen)

**Außen [P\*], abgerufen am 28.11.2026 über `raw.githubusercontent.com` (Stand `main` bzw. `master`):**

- STAC-API-Spezifikation (`radiantearth/stac-api-spec`): `overview.md`, `item-search/README.md`, `CHANGELOG.md`; Tag `v1.0.0`: `extensions.md`.
- STAC-API-Extensions (`stac-api-extensions/*`): `filter`, `query`, `fields`, `sort`, `context`, je `README.md`.
- STAC-Spezifikation (`radiantearth/stac-spec`): `CHANGELOG.md`, `collection-spec/collection-spec.md`, `commons/common-metadata.md`, `commons/assets.md`, `best-practices.md`.
- STAC-Extensions (`stac-extensions/*`): `projection`, `authentication`, `storage` (mit `CHANGELOG.md`), `file`, `raster`, `render`, je `README.md`.
- pystac-client (`stac-utils/pystac-client`): `pystac_client/client.py`, `conformance.py`, `stac_api_io.py`.
- stac-api-validator (`stac-utils/stac-api-validator`): `README.md`.
- stac-fastapi (`stac-utils/stac-fastapi`): `CHANGES.md`, `stac_fastapi/types/stac_fastapi/types/conformance.py`, `stac_fastapi/api/stac_fastapi/api/app.py`; stac-fastapi-pgstac: `stac_fastapi/pgstac/app.py`, `core.py`, `config.py`, `models/links.py`, `README.md`; stac-fastapi-elasticsearch-opensearch: `README.md` (zur Hälfte).
- stac-server (`stac-utils/stac-server`): `README.md`, `CHANGELOG.md`, `docs/reference/api.md`, `src/lib/api.ts`.
- geoadmin/service-stac: `README.md`, `app/stac_api/pagination.py`.

**Nur Suchtreffer [S]:** Planetary Computer (Seite zu SAS), Franklin, CMR-STAC (Repository, Wiki, Forum), resto, pygeoapi (Doku zu STAC), Aggregation-Extension.

---

## Anhang A — Zählung aus Ottos Bestand

**Gelaufen bei Otto am 28.11.2026;** Ergebnisse in §2.4 und §9.1.

**Wozu:** F5, F7 und §9 brauchen zwei Zahlen, die nur Ottos Datenbank hat:

1. Wie viele gelistete Einträge aus CKAN-Quellen zeigen auf eine STAC-API oder einen statischen STAC-Katalog, und auf welche Hosts?
2. Welche Merkmale tragen die geernteten Collections der STAC-Quellen (Version, Erweiterungen, `item_assets`, Rollen, Medientypen, Projektion, Lizenzangabe)?

**Was gezählt wird:**

- **Gelistete Einträge** (`earthx_listed_entry`, ohne Grabsteine) mit ihren Ressourcen (`content -> 'earthx:distributions'`). Eine Ressource gilt als STAC, wenn ihre Adresse so aussieht (`stac_kind`):
  - `api_search`, `api_item`, `api_items`, `api_collection`: Pfad mit `stac` und `/search`, `/collections/<x>/items/<y>`, `/collections/<x>/items` bzw. `/collections/<x>`;
  - `api_root`: Pfad endet auf `/stac` oder `/stac/v<n>`;
  - `browser`: STAC Browser (`stac-browser`, `/browser/` mit `#/collections/`);
  - `static_json`: `catalog.json`, `collection.json` oder eine JSON-Datei mit `stac` im Pfad;
  - `declared`: Format `STAC…` oder Medientyp mit `stac`, ohne eine der Formen oben.
- `known_host`: Der Host gehört zu einer der STAC-Quellen unter `backend/catalog/sources/` (heute Earth Search und FSDI).
- **Rohantworten** (`earthx_raw_record`) der STAC-Quellen: je Collection, welche Merkmale sie trägt. Python im Image entpackt sie, weil Postgres kein gzip liest.
- Nichts davon schreibt IDs, Titel, Adressen oder Ausdehnungen. Hosts stehen drin; sie nennen Betreiber, keine Einträge.

**Ausgaben** nach `..\earthx-ausgaben\adr-0040\` neben dem Repo, Trennzeichen `;`:

| Datei | Spalten | Inhalt |
|---|---|---|
| `stac_quellen.csv` | `source_id; state_group; licence_class; data_kind; entries` | gelistete Einträge der STAC-Quellen |
| `stac_verweise.csv` | `source_id; state_group; licence_class; data_kind; stac_kind; entries; entries_known_host` | Einträge anderer Quellen mit mindestens einer STAC-Ressource dieser Art |
| `stac_hosts.csv` | `stac_kind; host; known_host; https; entries_visible; entries_all` | dasselbe je Host |
| `stac_je_eintrag.csv` | `source_id; state_group; licence_class; data_kind; strongest; on_known_host; entries` | je Eintrag genau eine Zeile: stärkste STAC-Art (`api` vor `static` vor `browser` vor `declared`, sonst `none`); Grundlage für Anteile |
| `stac_merkmale.csv` | `source_id; feature; value; collections` | Merkmale der geernteten STAC-Collections; `all` ist die Gesamtzahl, `unreadable` die nicht lesbaren |
| `lauf.txt` | — | Zeitpunkt, Zahl der Lizenzen aus `terms.yaml`, STAC-Quellen |

**Aufruf** (Windows PowerShell 5.1, aus dem Wurzelverzeichnis des Repos auf `main`, `docker compose up -d postgres` läuft, das Image des Harvest ist gebaut). Der Block unten wird aus diesem ADR auf dem PR-Branch gelesen und neben das Repo geschrieben; ins Repo kommt nichts:

```text
git fetch origin claude/fervent-allen-413ka9
$adr = (git show FETCH_HEAD:docs/adr/0040-allgemeiner-stac-dialekt.md) -join "`n"
$block = [regex]::Match($adr, '(?s)<!-- zaehlung-start -->\s*```powershell\n(.*?)\n```').Groups[1].Value
New-Item -ItemType Directory -Force ..\earthx-ausgaben | Out-Null
Set-Content -Encoding UTF8 ..\earthx-ausgaben\adr-0040-zaehlung.ps1 $block
powershell -NoProfile -ExecutionPolicy Bypass -File ..\earthx-ausgaben\adr-0040-zaehlung.ps1
```

Das Skript enthält nur ASCII. Die SQL-Abfragen und das Python-Stück sind an einer Wegwerf-Datenbank geprüft (Methode, M); das PowerShell drumherum ist nicht gelaufen. Das Python-Stück läuft mit `docker compose run --no-deps` im Dienst `harvest-report` (Profil `harvest`), liest nur und schreibt nichts in die Datenbank.

<!-- zaehlung-start -->
```powershell
<#
.SYNOPSIS
    Counts how many harvested entries point at a STAC API or a static STAC catalogue, and which features the
    harvested STAC collections carry (adr/0040, Anhang A). No ids, titles, addresses or areas.

.DESCRIPTION
    Windows PowerShell 5.1, no extra modules. Run it from the repository root while the compose service `postgres`
    runs. Reads backend\catalog\licenses\terms.yaml and backend\catalog\sources\*.yaml of the checkout. Asks Postgres
    through `docker compose exec` (psql) and, for the kept raw answers of the STAC sources, through a one-off
    `docker compose run` of the image (Python reads the gzip). Writes to ..\earthx-ausgaben\adr-0040\ next to the
    repository, never into it. Host names of STAC services are written; they name operators, not entries.
#>
$ErrorActionPreference = 'Stop'
$repo = (Get-Location).Path
if (-not (Test-Path (Join-Path $repo 'docker-compose.yml'))) { throw 'Bitte aus dem Wurzelverzeichnis des Repos starten' }
$termsFile = Join-Path $repo 'backend\catalog\licenses\terms.yaml'
$sourcesDir = Join-Path $repo 'backend\catalog\sources'
foreach ($p in @($termsFile, $sourcesDir)) { if (-not (Test-Path $p)) { throw "Nicht gefunden: $p" } }
$out = Join-Path (Split-Path -Parent $repo) 'earthx-ausgaben\adr-0040'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$OutputEncoding = New-Object System.Text.UTF8Encoding $false

$pattern = '(?m)^- license_ref:\s*([a-z0-9][a-z0-9.-]{0,63})\s*\r?\n\s+licence_class:\s*(K[1-7])\s*$'
$pairs = [regex]::Matches((Get-Content -Raw -Encoding UTF8 $termsFile), $pattern)
if ($pairs.Count -eq 0) { throw "Keine Lizenzklassen in $termsFile gefunden" }
$terms = ($pairs | ForEach-Object { "('{0}', '{1}')" -f $_.Groups[1].Value, $_.Groups[2].Value }) -join ', '

$stacIds = @(); $stacHosts = @()
foreach ($f in Get-ChildItem -Path $sourcesDir -Filter '*.yaml') {
    $text = Get-Content -Raw -Encoding UTF8 $f.FullName
    if ($text -notmatch '(?m)^protocol:\s*stac-api\s*$') { continue }
    $id = [regex]::Match($text, '(?m)^source_id:\s*([a-z0-9][a-z0-9-]{0,63})\s*$').Groups[1].Value
    $hostName = [regex]::Match($text, '(?m)^endpoint:\s*https://([a-z0-9.-]+)').Groups[1].Value
    if (-not $id -or -not $hostName) { throw "Quelle ohne source_id oder endpoint: $($f.Name)" }
    $stacIds += $id; $stacHosts += $hostName
}
if ($stacIds.Count -eq 0) { throw 'Keine Quelle mit protocol: stac-api gefunden' }
$sources = ($stacIds | ForEach-Object { "('$_')" }) -join ', '
$hostValues = ($stacHosts | ForEach-Object { "('$_')" }) -join ', '

$view = @'
CREATE TEMP VIEW adr40_dist AS
WITH terms(license_ref, licence_class) AS (VALUES __TERMS__),
stac_sources(source_id) AS (VALUES __STAC_SOURCES__),
stac_hosts(host) AS (VALUES __STAC_HOSTS__),
e AS (
  SELECT l.dataset_id, l.source_id,
         CASE l.state WHEN 'published' THEN 'visible' ELSE l.state END AS state_group,
         CASE WHEN l.license_ref IS NULL THEN 'none' ELSE coalesce(t.licence_class, 'unknown') END AS licence_class,
         coalesce(l.data_kind, '') AS data_kind,
         l.source_id IN (SELECT source_id FROM stac_sources) AS from_stac_source,
         CASE WHEN jsonb_typeof(l.content -> 'earthx:distributions') = 'array'
              THEN l.content -> 'earthx:distributions' ELSE '[]'::jsonb END AS dists
  FROM public.earthx_listed_entry l
  LEFT JOIN terms t ON t.license_ref = l.license_ref
  WHERE l.state <> 'tombstone'
),
d AS (
  SELECT e.dataset_id, e.source_id, e.state_group, e.licence_class, e.data_kind, e.from_stac_source,
         upper(regexp_replace(coalesce(x ->> 'format', ''), '[^A-Za-z0-9]', '', 'g')) AS tok,
         lower(coalesce(x ->> 'media_type', '')) AS m,
         lower(coalesce(x ->> 'href', '')) AS h
  FROM e LEFT JOIN LATERAL jsonb_array_elements(e.dists) x ON true
),
k AS (
  SELECT d.*,
    substring(h from '^https?://([^/:?#]+)') AS host,
    CASE
      WHEN h ~ 'stac' AND h ~ '/search([?#]|$)' THEN 'api_search'
      WHEN h ~ 'stac' AND h ~ '/collections/[^/?#]+/items/[^/?#]+' THEN 'api_item'
      WHEN h ~ 'stac' AND h ~ '/collections/[^/?#]+/items/?([?#]|$)' THEN 'api_items'
      WHEN h ~ 'stac' AND h ~ '/collections/[^/?#]+/?([?#]|$)' THEN 'api_collection'
      WHEN h ~ '/stac(/v[0-9][^/?#]*)?/?([?#]|$)' THEN 'api_root'
      WHEN h ~ 'stac-browser|/browser/' AND (h ~ 'stac' OR h ~ '#/collections/') THEN 'browser'
      WHEN h ~ '/(catalog|collection)\.json([?#]|$)' THEN 'static_json'
      WHEN h ~ 'stac' AND h ~ '\.json([?#]|$)' THEN 'static_json'
      WHEN tok LIKE 'STAC%' OR m LIKE '%stac%' THEN 'declared'
      ELSE NULL
    END AS stac_kind
  FROM d
)
SELECT k.*, (k.host IN (SELECT host FROM stac_hosts)) AS known_host, h LIKE 'https://%' AS https
FROM k;
'@
$view = $view.Replace('__TERMS__', $terms).Replace('__STAC_SOURCES__', $sources).Replace('__STAC_HOSTS__', $hostValues)

$queries = [ordered]@{
    'stac_quellen'   = "SELECT source_id, state_group, licence_class, data_kind, count(DISTINCT dataset_id) AS entries FROM adr40_dist WHERE from_stac_source GROUP BY 1, 2, 3, 4 ORDER BY 1, 2, 3, 4"
    'stac_verweise'  = "SELECT source_id, state_group, licence_class, data_kind, stac_kind, count(DISTINCT dataset_id) AS entries, count(DISTINCT dataset_id) FILTER (WHERE known_host) AS entries_known_host FROM adr40_dist WHERE NOT from_stac_source AND stac_kind IS NOT NULL GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4, 5"
    'stac_hosts'     = "SELECT stac_kind, host, known_host, https, count(DISTINCT dataset_id) FILTER (WHERE state_group = 'visible') AS entries_visible, count(DISTINCT dataset_id) AS entries_all FROM adr40_dist WHERE NOT from_stac_source AND stac_kind IS NOT NULL GROUP BY 1, 2, 3, 4 ORDER BY entries_all DESC, 1, 2"
    'stac_je_eintrag' = "SELECT source_id, state_group, licence_class, data_kind, strongest, on_known_host, count(*) AS entries FROM (SELECT dataset_id, source_id, state_group, licence_class, data_kind, CASE WHEN bool_or(stac_kind LIKE 'api%') THEN 'api' WHEN bool_or(stac_kind = 'static_json') THEN 'static' WHEN bool_or(stac_kind = 'browser') THEN 'browser' WHEN bool_or(stac_kind = 'declared') THEN 'declared' ELSE 'none' END AS strongest, coalesce(bool_or(known_host) FILTER (WHERE stac_kind IS NOT NULL), false) AS on_known_host FROM adr40_dist WHERE NOT from_stac_source GROUP BY 1, 2, 3, 4, 5) x GROUP BY 1, 2, 3, 4, 5, 6 ORDER BY 1, 2, 3, 4, 5, 6"
}

foreach ($name in $queries.Keys) {
    $sql = $view + "`nCOPY (" + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');`n"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $lines | Set-Content -Encoding UTF8 (Join-Path $out "$name.csv")
    Write-Host ('{0,-16} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
}

$python = @'
# Counts features of the harvested STAC collections (adr/0040, Anhang A). Reads the kept raw answers of the given
# sources, prints CSV to stdout: source_id;feature;value;collections. No id, title, address or area is printed.
import csv, gzip, json, re, sys
import psycopg

SOURCES = [s for s in sys.argv[1:] if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", s)]
COG = "profile=cloud-optimized"


def ext_name(uri):
    m = re.search(r"stac-extensions\.github\.io/([a-z0-9-]+)/(v[0-9][^/]*)/", uri or "")
    return f"{m.group(1)}/{m.group(2)}" if m else "other"


def roles(asset):
    value = asset.get("roles")
    return [r for r in value if isinstance(r, str)] if isinstance(value, list) else []


def media(asset):
    t = asset.get("type")
    if not isinstance(t, str):
        return "none"
    t = t.lower()
    if COG in t:
        return "cog"
    if t.startswith("image/tiff"):
        return "geotiff"
    if "zarr" in t:
        return "zarr"
    if "netcdf" in t:
        return "netcdf"
    if "hdf" in t:
        return "hdf"
    if t.startswith("image/jp2"):
        return "jp2"
    return t.split(";")[0].strip()[:40] or "none"


def features(c):
    out = set()
    out.add(("stac_version", str(c.get("stac_version"))[:10]))
    for uri in c.get("stac_extensions") or []:
        out.add(("extension_declared", ext_name(uri)))
    lic = c.get("license")
    out.add(("license", lic if lic in ("proprietary", "other", "various") else ("missing" if not lic else "named")))
    links = [l for l in c.get("links") or [] if isinstance(l, dict)]
    out.add(("license_link", str(any(l.get("rel") == "license" for l in links)).lower()))
    for field in ("item_assets", "assets"):
        assets = c.get(field)
        has = isinstance(assets, dict) and bool(assets)
        out.add((f"has_{field}", str(has).lower()))
        if has:
            values = [a for a in assets.values() if isinstance(a, dict)]
            out.add((f"{field}_roles", "with_roles" if any(roles(a) for a in values) else "no_roles"))
            for a in values:
                out.add((f"{field}_media", media(a)))
                if "data" in roles(a):
                    out.add((f"{field}_data_media", media(a)))
            keys = {k for a in values for k in a}
            for prefix in ("proj:", "raster:", "eo:", "file:", "auth:", "storage:", "bands"):
                if any(k.startswith(prefix) for k in keys):
                    out.add((f"{field}_fields", prefix.rstrip(":")))
    summaries = c.get("summaries") if isinstance(c.get("summaries"), dict) else {}
    for key in summaries:
        p = key.split(":")[0] if ":" in key else key
        if p in ("proj", "raster", "eo", "gsd", "sar", "sat", "storage", "bands", "platform", "instruments"):
            out.add(("summaries", p))
    keys = set(c)
    for prefix in ("auth:", "storage:", "renders", "item_assets", "sci:"):
        if any(k.startswith(prefix) for k in keys):
            out.add(("collection_fields", prefix.rstrip(":")))
    out.add(("links_item_or_items", str(any(l.get("rel") in ("item", "items") for l in links)).lower()))
    out.add(("links_child", str(any(l.get("rel") == "child" for l in links)).lower()))
    temporal = (c.get("extent") or {}).get("temporal") if isinstance(c.get("extent"), dict) else None
    interval = temporal.get("interval") if isinstance(temporal, dict) else None
    first = interval[0] if isinstance(interval, list) and interval and isinstance(interval[0], list) else None
    open_end = "unknown" if first is None or len(first) != 2 else str(first[1] is None).lower()
    out.add(("temporal_open_end", open_end))
    return out


counts = {}
unreadable = {}
with psycopg.connect() as conn, conn.cursor() as cur:
    cur.execute(
        "SELECT r.source_id, r.raw_gzip FROM public.earthx_raw_record r JOIN public.earthx_record_state s"
        " USING (source_id, source_key) WHERE r.source_id = ANY(%s) AND s.state = 'extracted' AND r.raw_gzip IS NOT NULL",
        (SOURCES,),
    )
    for source_id, raw in cur:
        try:
            collection = json.loads(gzip.decompress(raw))
            if not isinstance(collection, dict):
                raise ValueError
            found = features(collection)
        except Exception:
            unreadable[source_id] = unreadable.get(source_id, 0) + 1
            continue
        found.add(("all", "all"))
        for feature, value in found:
            counts[(source_id, feature, value)] = counts.get((source_id, feature, value), 0) + 1

writer = csv.writer(sys.stdout, delimiter=";", lineterminator="\n")
writer.writerow(["source_id", "feature", "value", "collections"])
for (source_id, feature, value), n in sorted(counts.items()):
    writer.writerow([source_id, feature, value, n])
for source_id, n in sorted(unreadable.items()):
    writer.writerow([source_id, "unreadable", "unreadable", n])
'@
$lines = $python | docker compose --profile harvest run --rm -T --no-deps --entrypoint python harvest-report - @stacIds
if ($LASTEXITCODE -ne 0) { throw "Python im Container scheiterte (Exit $LASTEXITCODE)" }
$lines | Set-Content -Encoding UTF8 (Join-Path $out 'stac_merkmale.csv')
Write-Host ('{0,-16} {1} Zeilen' -f 'stac_merkmale', [math]::Max(0, @($lines).Count - 1))

@("ADR 0040 Zaehlung, $(Get-Date -Format s)", "Lizenzen aus terms.yaml: $($pairs.Count)", "STAC-Quellen: $($stacIds -join ', ')") |
    Set-Content -Encoding UTF8 (Join-Path $out 'lauf.txt')
```
<!-- zaehlung-ende -->
