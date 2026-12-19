# M5-21 — Neue Quellen: STAC Index als Register, GeoSphere Austria, INSPIRE-ATOM

**Stand:** 28.11.2026, Fassung 1 (Plan mit Fragen, angenommen von Otto am 28.11.2026: F1–F11 = 1, wie gebaut): STAC Index in Draft-PR [#451](https://github.com/oscipal/earthX/pull/451), GeoSphere und ATOM in Draft-PR [#452](https://github.com/oscipal/earthX/pull/452) (baut auf #451 auf).
**Aufgabe:** M5-21 aus `docs/plans/m5/m5-discovery-und-suche.md` §6.2, **Stufe B**, Auftrag von Otto vom 28.11.2026.
**Grundlagen:** `adr/0025` §5.1, §5.2, §6.2, §9, §8 Schnitt 6; `adr/0031` §5.5, §8, §12 (V9); `adr/0033` §5, §6, §8.5; `docs/plans/m5/v6-warteschlange.md` (Draft-PR [#446](https://github.com/oscipal/earthX/pull/446), noch nicht auf `main`); die Extraktoren `discovery/stac.py`, `discovery/ckan.py`; `scripts/harvest-cycle.ps1`.

Belegstufen wie in `adr/0025`:
- **P:** am Quelltext des Repos gelesen (Stand `main` 0bbc104);
- **S:** aus Doku oder Sekundärquelle, an der Quelle nicht geprüft;
- **A:** eigene Ableitung.

Echte Quellen sind aus der Sitzung nicht erreichbar (`adr/0002`). Alle Feldnamen der drei Quellen sind deshalb [S] und werden mit den Fixtures aus §8 geprüft, bevor eine Quelle eingeschaltet wird (F8).

---

## 1. Ziel

1. **STAC Index als Register (Vorrang):** Der Harvest liest die Liste der STAC-Kataloge und -APIs des STAC Index und macht daraus **Quellen-Kandidaten**, nicht gelistete Einträge (`adr/0025` §5.2: „Stufe 0: liefert Kataloge, keine Datensätze“). Jeder Kandidat trägt, was der allgemeine STAC-Dialekt (V9) zum Anbinden braucht: Typ (`api` oder `static`), STAC-Version, Konformitätsklassen und die daraus abgeleiteten Fähigkeiten (Collections, Item Search, Filter/CQL2, Query, Sort, Fields, Collection Search, Free Text), Methoden der Suche (`GET`/`POST`).
2. **GeoSphere Austria:** Extraktor für die Dataset API (`/v1/datasets`, Seed `adr/0025` F6), ein Fund je Ressource, Metadaten je Ressource.
3. **INSPIRE-ATOM:** allgemeiner Extraktor für einen Dienst-Feed; Einträge mit gleichem Datensatz-Bezeichner und anderem Stichtag ergeben **einen** Fund (`adr/0025` §9).
4. Alle drei laufen im Doppelklick „EarthX Harvest“ mit, sobald ihre Quell-Datei `enabled: true` hat. GeoSphere und ATOM durchlaufen danach denselben Weg wie die bestehenden Quellen: Report, Linkprüfung, Freigabe nach `approval_rules.yaml`, Lizenzkatalog ohne automatische Neueinstufung. Der STAC Index schreibt Quellen-Kandidaten (§3).
5. Befehle für Otto (PowerShell 5.1, `docker compose`), mit denen er die Fixtures lokal über `gateway` aufnimmt (§8).

**Nicht in M5-21:** der allgemeine STAC-Dialekt selbst (V9); das Anlegen neuer Quell-Dateien aus den Kandidaten (Ottos Freigabe je Quelle, `adr/0033` §4); Adapter für GeoSphere oder ATOM (voller Weg, `adr/0031` §8); Verify der Dateien von GeoSphere und ATOM über `propose` (bleibt bei den STAC-Quellen, `propose.py`).

---

## 2. Ausgangslage [P]

- **Protokolle:** `catalog/sources.py` kennt `stac-api` und `ckan`. `adr/0025` §5.2 sieht `stac-index`, `geosphere` und `inspire-atom` vor.
- **Lauf:** `harvest.py` liest je Lauf genau eine Quelle über genau einen Host (`source_policy`), mit Zeigern je Host in Postgres (M5-37), `robots.txt` streng (Ausnahme nur mit Beleg), `429` mit Pause, Budget je Lauf. Ein Extraktor macht aus einem Rohdokument ein `Extracted`; der Hash der Rohantwort entscheidet über Folgearbeit.
- **Weg danach:** `report.py` leitet aus jedem `Extracted` eine gelistete Zeile ab (Lizenz über `licences.match`, Wartegrund `needs_rule` bei unbekannter Lizenz). `linkcheck.py` prüft den Link „Source“ jeder Zeile; `cycle.py decide` gibt Stapel nach `approval_rules.yaml` frei. Nichts davon hängt am Protokoll außer den Stellen für STAC-Hosts (Dedupe, Linkprüfung über die API).
- **Skript:** `scripts/harvest-cycle.ps1` erntet jede eingeschaltete Quelle (`cycle sources`), dann Schreibweisen, Freigaben je Herausgeber, Report je Quelle, Linkprüfung, `propose`, `decide`, Commits, PR, Merge.
- **Dialekte:** `adapters/stac_api.py` hält je STAC-API einen `StacDialect` (`marker_field`, `FilterSupport` mit `intersects`, `ids`, `cql2`, `query`, `write_conditions`, `normalize_item`). Die Fähigkeiten sind dort gemessen, nicht gelesen. V9 soll sie aus den Konformitätsklassen ableiten (`adr/0011` F6, `adr/0031` §12).
- **V6 (#446):** Die Warteschlange nimmt einen Kandidaten nur auf den vollen Weg, wenn seine Quelle `stac-api` ist und einen Dialekt hat. GeoSphere- und ATOM-Funde bleiben dort „gelistet, Grund Adapter“. Das passt; M5-21 ändert an V6 nichts.

## 3. STAC Index als Register

### 3.1 Abruf und Extraktion

- **Liste:** `GET https://stacindex.org/api/catalogs`, eine Seite, schwaches `ETag`, `304` gemessen (`adr/0025` §3, 153 Einträge, 65 APIs, 88 statisch). Bedingte Anfrage wie bei Earth Search: `304` heißt „ganze Liste unverändert“.
- **Felder je Eintrag [S]:** `id`, `slug`, `url`, `title`, `summary`, `access` (`public`, `protected`, `private`), `isApi`, `created`, `updated`. Schlüssel des Fundes ist `slug` (sonst `id`).
- **Zwischenform `RegisteredCatalog`** (statt `Extracted`, denn daraus wird kein gelisteter Eintrag): Schlüssel, Titel, Kurzbeschreibung, `url` (nur `https`, über `checked_link`), `kind` (`api`/`static` laut Index), `access`, `updated`.
- **Ungültig:** ohne Titel (`no_title`), ohne gültige Adresse (`no_link`), fremde Form (`shape`).
- `report`, `linkcheck`, `grants` und `propose` lassen Register-Quellen aus: Sie haben keine gelisteten Zeilen (`cycle sources --listing`).

### 3.2 Wurzel lesen: Konformitätsklassen (F2, F3)

Die Konformitätsklassen stehen nicht im Index, sondern in der Landing Page jeder API (`conformsTo`). Ein neuer Schritt `python -m earthx.discovery.registers` liest sie:

- je Lauf höchstens **25** Wurzeln (`--limit`), zuerst nie geprüfte, dann die älteste Prüfung; erneut nach **30** Tagen; nur `access: public`;
- eine Anfrage `GET <url>` je Katalog über `gateway`: genau dieser Host; `robots.txt` streng, ohne Ausnahme; Grenzen aus `hosts.yaml`, sonst eine Verbindung und 1 s Abstand (wie die Linkprüfung); keine Weiterleitung auf einen anderen Host (`gateway` prüft jede); höchstens 1 MB;
- die Zeiger je Host über `open_source_gateway` (M5-37), also mit allen Läufen gemeinsam;
- **API:** `conformsTo`, `stac_version`, die Links `rel=search` (Methoden), `rel=data` (Collections); **statisch:** `stac_version`, `type` (`Catalog`/`Collection`); **beide:** Zahl der Links `rel=child`;
- **Ergebnis je Katalog:** `passed`, `robots`, `unreachable`, `http_<code>`, `not_json`, `not_stac`, `kind_differs` (Index sagt API, die Wurzel hat kein `conformsTo`, oder umgekehrt).

### 3.3 Fähigkeiten aus den Klassen

Klassen werden ohne Version verglichen (`https://api.stacspec.org/v<x>/<pfad>`, OGC über den Pfad nach `/spec/`):

| Fähigkeit | Klasse |
|---|---|
| `core` | `…/core` |
| `collections` | `…/collections` oder `ogcapi-features…/conf/core` |
| `item_search` | `…/item-search` |
| `filter` | `…/item-search#filter` und eine CQL2-Klasse (`cql2/…/conf/cql2-json` oder `cql2-text`) |
| `cql2_json`, `cql2_text` | `cql2/…/conf/cql2-json` bzw. `cql2-text` (welche Schreibweise der Filter annimmt) |
| `query` | `…/item-search#query` |
| `sort` | `…/item-search#sort` |
| `fields` | `…/item-search#fields` |
| `collection_search` | `…/collection-search` |
| `free_text` | `…/collection-search#free-text` oder `…/item-search#free-text` |

`intersects` und `ids` gehören zu `item_search` (STAC API, Kern der Item Search). Die Seitenmarke (`marker_field`) folgt aus keiner Klasse; sie misst V9 an einem `next`-Link.

### 3.4 Quellen-Kandidat (F1)

Eine Datei je Katalog unter `backend/catalog/source_candidates/stac-index/<slug>.yaml`, geschrieben vom Schritt `registers`, committet im PR des Laufs:

```yaml
# A STAC catalogue the STAC Index lists (M5-21). A proposal, never a source: a file under sources/ is Otto's release.
registered_as: stac-index.<slug>
title: <Titel laut Index>
summary: <Kurzbeschreibung laut Index, gekürzt>
url: https://<host>/<pfad>
host: <host>
kind: api                  # laut Index; die Wurzel bestätigt es oder check sagt kind_differs
access: public
index_updated: 2026-05-01
known_as: null             # Quell-ID, wenn endpoint einer Quelle oder eines vollen Eintrags diese Adresse ist
check:
  result: passed           # §3.2
  checked_on: 2026-11-28
  stac_version: 1.0.0
  conformance:             # sortiert, wörtlich; leer bei statischen Katalogen
  - https://api.stacspec.org/v1.0.0/core
  capabilities:            # §3.3, nur bei API
    core: true
    collections: true
    item_search: true
    filter: false
    cql2_json: false
    cql2_text: false
    query: true
    sort: true
    fields: false
    collection_search: false
    free_text: false
  search_methods: [GET, POST]
  root_type: null          # statisch: Catalog oder Collection
  children: 0              # Zahl der Links rel=child (auch bei APIs: manche haben nur core und Kinder)
decision: pending          # Otto: pending | accepted | rejected (mit reason)
```

- Eine Datei, die Otto auf `accepted` oder `rejected` gesetzt hat, bleibt so; der Schritt erneuert nur `check` und die Angaben des Index.
- Ein Katalog, den der Index nicht mehr nennt, bekommt `gone_on: <Tag>`; die Datei wird nie gelöscht (wie `propose`, A37 aus M5-20).
- Titel und Kurzbeschreibung sind öffentliche Metadaten des Index; Adressen von Katalogen stehen in der Datei, nie im Log.
- Aus einer `accepted`-Datei macht eine spätere Aufgabe (V9) eine Quell-Datei `stac-api` mit dem allgemeinen Dialekt.

## 4. GeoSphere Austria

- **Liste [S]:** `GET https://dataset.api.hub.geosphere.at/v1/datasets` — ein Objekt, Schlüssel ist der Pfad der Ressource (`/grid/historical/spartacus-v2-1d-1km`), Wert mit `type`, `mode`, `response_formats`, `url`. Kein `ETag` (`adr/0025` §3): Entscheidung über den Hash.
- **Metadaten je Ressource (F5) [S]:** `GET <url>/metadata` mit `title`, `frequency`, `start_time`, `end_time`, `parameters` (Name, Langname, Einheit). Höchstens 240 Anfragen je Stunde (`adr/0023` §4.1): `hosts.yaml` mit einer Verbindung und **16 s** Abstand; ein Lauf mit ~70 Ressourcen dauert ~20 min.
- **Filter:** `modes` in der Quell-Datei, Vorgabe `[historical, current]`; `forecast` ist laut Doku „prerelease“.
- **Zwischenform:** `Extracted` wie bei STAC: Titel aus `title` (sonst ungültig), Beschreibung aus Typ, Takt und Parametern, Schlagworte aus Parametern, Zeitraum, Herausgeber „GeoSphere Austria“, `data_kind` `raster` bei `grid`, `table` bei `timeseries` und `station`, `delivery: service` (Abfrage-API, keine Datei), `account: none`, Ausdehnung über `country: AT` (die Lage der `bbox` ist nicht belegt und wird erst mit dem Fixture gelesen).
- **Lizenz (F11):** Die API nennt die Lizenz nur in der Doku („CC BY 4.0“, `adr/0023` §4.1 [P]). Die Quell-Datei bekommt im Filter `licence_statement` mit dem Wortlaut bzw. der Adresse der Doku; dieser Wortlaut ist eine Lizenzangabe wie jede andere. Ob er `CC-BY-4.0` ist, stuft Otto in `terms.yaml` ein; bis dahin warten die Funde (`needs_rule`).
- **Link „Source“ (F4):** `catalog_page` der Quell-Datei mit `{id}` = letzter Teil des Pfads, Vorschlag `https://data.hub.geosphere.at/dataset/{id}` [S]. Die Linkprüfung entscheidet je Eintrag, ob die Seite den Datensatz zeigt; ohne Bestehen wird nichts sichtbar.

## 5. INSPIRE-ATOM

- **Dienst-Feed [S, INSPIRE TG Download Services]:** je Eintrag `title`, `summary`, `updated`, `rights`, `inspire_dls:spatial_dataset_identifier_code` und `…_namespace`, `georss:polygon` oder `georss:box`, Links `rel=alternate` (Datensatz-Feed, `application/atom+xml`) und `rel=describedby` (Metadaten). Eine Anfrage je Lauf; kein `ETag` beim BEV (M5-09 §2.4): Entscheidung über den Hash.
- **Fund:** Schlüssel ist `namespace:code`, sonst der Titel ohne Datum. Einträge mit gleichem Schlüssel ergeben **einen** Fund mit der Liste der Stände (`updated`, Datum im Titel) (`adr/0025` §9, F6).
- **Zwischenform:** Titel ohne Datum, Beschreibung aus `summary`, Lizenzangabe aus `rights` des Eintrags, sonst des Feeds, Ausdehnung aus `georss`, Bezeichner `namespace:code` (Dedupe mit vollen Einträgen), `data_kind` aus den Medientypen der Links, sonst `other`, `delivery: download`, `account: none`.
- **Link „Source“:** Rang 2 ist ein Link `rel=describedby` mit `text/html`; Rang 3 `catalog_page` mit `{id}` = Code des Bezeichners. Ein Metadaten-Endpunkt (CSW, XML) ist nie Link „Source“ (`adr/0033` §5).
- **Erste Quelle:** `bev-atom` mit dem Dienst-Feed aus `bev-als-dgm.yaml` (Seed `adr/0025` F6). Der volle Eintrag `bev-als-dgm` löst die gelisteten Funde über Bezeichner bzw. DOI ab, wo sie gleich sind (M5-20 A38).

## 6. Einbau

| Teil | Änderung |
|---|---|
| `catalog/sources.py` | Protokolle `stac-index`, `geosphere`, `inspire-atom`; Filter je Protokoll (`StacIndexFilter` leer, `GeosphereFilter` mit `modes`, `licence_statement`, `AtomFilter` leer); `register` als Eigenschaft (`stac-index`) |
| `discovery/stac_index.py` | Liste, Extraktion, `RegisteredCatalog` |
| `discovery/registers.py` | Wurzeln lesen, Fähigkeiten ableiten, Kandidaten schreiben (§3.2–§3.4) |
| `discovery/geosphere.py`, `discovery/atom.py` | Liste und Extraktion (§4, §5) |
| `discovery/harvest.py` | Tabellen `_STABLE`, `_EXTRACTORS`, `_listing` je Protokoll; sonst unverändert |
| `discovery/extract.py` | Fingerabdruck der Extraktor-Version je Protokoll |
| `discovery/cycle.py` | `sources --listing` ohne Register |
| `scripts/harvest-cycle.ps1` | Report, Freigaben und Klassifizierung nur für `--listing`; Schritt `registers` nach dem Harvest; Commit der Quellen-Kandidaten |
| `docker-compose.yml` | Dienst `harvest-registers` (Profil `harvest`, Mount `backend/catalog/source_candidates`), Dienst `m5-21-capture` (Profil `measure`, §8) |
| `catalog/sources/` | `stac-index.yaml`, `geosphere.yaml`, `bev-atom.yaml`, je `enabled: false` (F8) |
| `catalog/hosts.yaml` | `stacindex.org` (2 Verbindungen, 1 s), `dataset.api.hub.geosphere.at` (1 Verbindung, 16 s); `data.bev.gv.at` steht schon da |

## 7. Tests

Synthetische Fixtures unter `backend/tests/fixtures/` in der Form aus §3–§5; echte Antworten kommen nicht ins Repo, bis Otto die Lizenz der Antwort einstuft. Je Extraktor: gültige Funde, Pflichtfelder fehlen, fremde Form (Liste statt Objekt, Zahl statt Text, `http`-Adresse, Steuerzeichen, riesige Werte), `304`, Weiterleitung auf fremden Host, `robots.txt`, `429`. Für `registers`: Ableitung der Fähigkeiten je Klasse und Version, `kind_differs`, Budget und Reihenfolge, keine Adresse im Log, Ottos `decision` bleibt.

## 8. Fixtures aufnehmen (Otto, lokal)

Ein Skript `scripts/m5-21-capture/capture.py` (nicht im Image, nur lesend gemountet) liest über `gateway`, je Host 1 s bzw. 16 s Abstand, `robots.txt` streng:

- `stac-index`: die Liste; dazu die Wurzeln der ersten `--roots N` öffentlichen APIs und statischen Kataloge;
- `geosphere`: die Liste und die Metadaten der ersten `--resources N` Ressourcen;
- `bev-atom`: den Dienst-Feed.

Es schreibt die Antworten unverändert nach `/out` (`..\earthx-ausgaben\m5-21\<quelle>\`) und gibt auf der Konsole nur die **Form** aus: Feldnamen, Typen, Zahlen, Formen mit `#` für Ziffern; nie eine Adresse, einen Bezeichner, Titel oder Kopfwert. Die Konsole schreibt `Tee-Object` in eine Datei daneben, die Otto in den PR kopieren kann.

```powershell
New-Item -ItemType Directory -Force ..\earthx-ausgaben\m5-21 | Out-Null
```

```powershell
docker compose --profile measure build m5-21-capture
```

```powershell
cmd /c "docker compose run --rm m5-21-capture stac-index --roots 10 2>&1" | Tee-Object -FilePath ..\earthx-ausgaben\m5-21\stac-index.txt
```

```powershell
cmd /c "docker compose run --rm m5-21-capture geosphere --resources 5 2>&1" | Tee-Object -FilePath ..\earthx-ausgaben\m5-21\geosphere.txt
```

```powershell
cmd /c "docker compose run --rm m5-21-capture bev-atom 2>&1" | Tee-Object -FilePath ..\earthx-ausgaben\m5-21\bev-atom.txt
```

Danach die drei `.txt` in den PR kopieren. Die Rohantworten bleiben in `..\earthx-ausgaben\m5-21\`; eine Session prüft daran die Feldnamen aus §3–§5 und schaltet die Quelle ein (F8).

## 9. Risiken

- **Undokumentierte Liste:** `/api/catalogs` ist keine zugesagte Schnittstelle (`adr/0025` §3a). Bricht sie, endet nur der Lauf dieser Quelle `failed` mit `shape`; die Kandidaten-Dateien bleiben.
- **Fremde Hosts:** Die Wurzeln liegen auf bis zu 153 Hosts. Höchstens 25 Anfragen je Lauf, eine je Host, `robots.txt` streng; ein Host, der nicht antwortet, wird beim nächsten fälligen Lauf erneut gefragt, nicht öfter.
- **GeoSphere-Limit:** 240/h gilt je IP. Der Abstand von 16 s gilt für alle Instanzen zusammen (M5-37); andere Nutzung von Ottos IP zählt mit.
- **ATOM-Kacheln:** Der BEV-Feed hat einen Eintrag je Kachel, Modell und Stichtag. Haben die Kacheln eigene Bezeichner, werden es ~110 Funde (Kachel × Modell, Stichtage zusammengefasst). Ob das als gelistete Einträge sinnvoll ist, zeigt das Fixture (F7).

## 10. Fragen an Otto

**F1 — Was wird aus einem Katalog des STAC Index?**
1. Quellen-Kandidat als Datei unter `backend/catalog/source_candidates/stac-index/`, nie gelistet; Ottos `accepted` ist der Auftrag für V9 **(Empfehlung)**
2. Zusätzlich als gelisteter Eintrag im Data catalogue (Link auf den STAC Browser)
3. Nur ein Bericht je Lauf, keine Dateien

**F2 — Konformitätsklassen holen?**
1. Ja, Schritt `registers`: höchstens 25 Wurzeln je Lauf, eine Anfrage je Katalog, `robots.txt` streng, erneut nach 30 Tagen **(Empfehlung)**
2. Alle Wurzeln in jedem Lauf
3. Nein, erst V9 fragt die APIs

**F3 — Statische Kataloge?**
1. Wurzel ebenfalls lesen (STAC-Version, Typ, Zahl der Kinder), im selben Budget **(Empfehlung)**
2. Nur die Angaben des Index

**F4 — Link „Source“ bei GeoSphere?**
1. Seite im Data Hub `https://data.hub.geosphere.at/dataset/{id}`; die Linkprüfung entscheidet je Eintrag **(Empfehlung)**
2. GeoSphere statt über die Dataset API über den CKAN des Data Hub ernten (falls es ihn gibt, [S])
3. Ohne Link: die Funde bleiben ungültig, bis eine Seite belegt ist

**F5 — GeoSphere-Metadaten je Ressource?**
1. Eine Anfrage je Ressource und Lauf, 16 s Abstand (~20 min je Lauf) **(Empfehlung)**
2. Nur die Liste (kein Titel, keine Zeit: fast alle Funde ungültig)

**F6 — ATOM-Stände?**
1. Ein Fund je Datensatz-Bezeichner, Stichtage als Liste; ohne Bezeichner der Titel ohne Datum **(Empfehlung)**
2. Ein Fund je Eintrag (vervielfacht Stände, widerspricht `adr/0025` §9)

**F7 — BEV-Feed mit Kacheln?**
1. Erst das Fixture ansehen; sind es Kacheln mit eigenem Bezeichner, bleibt `bev-atom` aus, bis eine Regel für Reihen da ist **(Empfehlung)**
2. Einschalten, auch wenn es ~110 gelistete Kachel-Einträge werden

**F8 — Wann einschalten?**
1. Die drei Quell-Dateien kommen mit `enabled: false`; nach Ottos Fixture-Aufnahme prüft eine Session die Feldnamen und setzt `enabled: true` im selben PR **(Empfehlung)**
2. Sofort `enabled: true`; ein Fehler endet als `failed` der einen Quelle im Lauf

**F9 — Grenzen je Host?**
1. `stacindex.org` 2 Verbindungen, 1 s; `dataset.api.hub.geosphere.at` 1 Verbindung, 16 s; Wurzeln fremder Kataloge 1 Verbindung, 1 s **(Empfehlung)**
2. Andere Werte (bitte nennen)

**F10 — Schnitt der PRs?**
1. PR 1: Plan, STAC Index mit `registers`, Capture-Skript, Skript-Einbau; PR 2 (baut auf PR 1): GeoSphere und ATOM **(Empfehlung)**
2. Alles in einem PR (über 400 Zeilen)

**F11 — Lizenz bei GeoSphere?**
1. Wortlaut der Doku als `licence_statement` in der Quell-Datei; Otto stuft ihn in `terms.yaml` ein, bis dahin warten die Funde **(Empfehlung)**
2. Ohne Lizenzangabe: alle Funde warten dauerhaft

**Antworten Otto (28.11.2026):** F1–F11 = 1, wie gebaut. Offen bleibt F8: Die Quellen werden erst eingeschaltet, wenn die Fixtures aus §8 vorliegen und die Feldnamen daran geprüft sind.

## 11. Prüfung an Ottos Fixtures (28.11.2026)

Ottos Aufnahme mit `m5-21-capture` (Form der Antworten, ohne Werte). Daraus folgt:

| Quelle | Befund | Änderung |
|---|---|---|
| STAC Index | Felder genau wie angenommen: `id`, `slug`, `url`, `title`, `summary`, `access`, `isApi`, `created`, `updated`; dazu `accessInfo` (Freitext) und `isPrivate`. 152 Kataloge (65 API, 87 statisch; 128 `public`, 19 `protected`, 5 `private`), `ETag` mit `304` | Feldnamen unverändert; `accessInfo` und `isPrivate` werden nie übernommen |
| STAC-Wurzeln | 10 gelesen: eine `robots.txt`-Sperre, eine statische Wurzel mit `binary/octet-stream`, eine API mit nur `core` und 78 Kindern ohne Suche, zwei volle APIs mit 26/28 Klassen in den Versionen `1.0.0`, `1.0.0-rc.1`, `-rc.2`, `1.1.0` | `children` wird jetzt auch bei APIs gezählt; die Ableitung der Fähigkeiten trifft die aufgenommenen Klassen ohne Änderung |
| GeoSphere, Liste | wie angenommen: Objekt nach Pfad mit `type`, `mode`, `response_formats`, `url`; 69 Ressourcen (grid 28, timeseries 28, station 13; historical 46, current 1, forecast 22) | keine |
| GeoSphere, Metadaten | grid/timeseries: `title`, `frequency`, `start_time`, `end_time`, `parameters` (`name`, `long_name`, `desc`, `unit`), `bbox` (4 Zahlen), `bbox_outer`, `grid_bounds`, `crs`, `spatial_resolution(_m, _unit)`; station: `stations` mit `lat`, `lon`, `id`, `name`, `altitude`, `is_active`, `valid_from`, `valid_to`, kein `bbox`. **Keine Lizenz je Ressource.** | Ausdehnung neu: `bbox` in der Achsenfolge, deren Box Österreich trifft (die Folge zeigt die Aufnahme nicht; trifft keine oder beide, keine Box); Stationen über ihre benannten `lat`/`lon`. Auflösung in der Beschreibung. Das nie gelieferte Feld `license` wird nicht mehr gelesen |
| BEV-ATOM | 672 Einträge, alle mit `spatial_dataset_identifier_code` und `…_namespace`, `georss:polygon`, `rights`, `summary`, Links `alternate` (`application/atom+xml`) und `describedby` (`application/xml`); **ein einziger Bezeichner für alle 672**. Kein `ETag` | Ein Fund für den ganzen Dienst statt Kacheln (F7 erledigt). Der Fund speichert eine Zusammenfassung (neuester Eintrag, alle Stichtage, Hülle aller Kacheln, Zahl der Einträge) statt 672 Einträgen (Grenze der Rohantwort 1 MB). Titel: der Feed-Titel, wo die Titel der Einträge ohne Datum auseinandergehen (Kachel, Modell). Ein Bezeichner, der kein einfaches Token ist (z. B. eine URI), gruppiert über seinen Hash |

**Berichtigung (QS-5, 19.12.2026):** Der Satz „ein einziger Bezeichner für alle 672“ trifft nicht zu. Ottos Prüflauf `bev-atom-roh` zeigt 672 verschiedene Kennungen, je Eintrag einen DOI (`https://doi.org/…`), wie M5-09 §2.5. Darum gab es 672 Funde ohne gültigen Link. Seit QS-5 (F23, F24) werden nur die Serien-Einträge Funde, einer je Modell, mit dem DOI des neuesten Serien-Eintrags als Link; die Kacheln werden übersprungen (`docs/plans/m5/m5-67-harvest-automatisch.md` §25).

Eingeschaltet (F8): `stac-index`, `geosphere`, `bev-atom`. Ob der Link „Source“ von GeoSphere (Data-Hub-Seite) und BEV (Datensatz im GeoNetwork, nur wenn der Bezeichner ein einfaches Token ist) besteht, entscheidet die Linkprüfung im ersten Lauf; ohne Bestehen wird nichts sichtbar. Die Lizenzangabe von GeoSphere hat Otto am 28.11.2026 als CC BY 4.0 eingestuft (`cc-by-4.0`, K2); die Freigabe für den Herausgeber „GeoSphere Austria“ schreibt der nächste Lauf mit `discovery grants`.
