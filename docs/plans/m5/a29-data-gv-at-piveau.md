# A29 — Harvest-Quelle `data-gv-at` auf die piveau-Suche von data.gv.at

- **Aufgabe:** Plan A29 (Auftrag von Otto vom 25.12.2026). Anlass ist der Lauf `a21f-probe` vom 25.12.2026
  (Plan A21f §2.1, B1): Der CKAN-Pfad der Quelle antwortet mit HTML statt JSON. Die piveau-Suche liefert JSON und kennt
  505 von 510 Portaltabellen von Statistik Austria (581 Einträge über die Facette `publisher`). A29 ist die eigene
  Aufgabe „data-gv-at auf piveau“ aus A21f §2.1 und §8 (F1) und löst M5-63 ab
  (`docs/plans/m5/m5-discovery-und-suche.md` §6.2, `m5-20-freigabe-geernteter-eintraege.md` §3.2).
- **Autonomiestufe dieses Plans:** C. Geändert sind nur dieser Plan, eine Zeile im Entscheidungslog und das Werkzeug des
  Prüfblocks (`backend/earthx/discovery/piveau_probe.py` mit Tests). Kein Produktivcode, keine Migration, kein
  `hosts.yaml`, keine Quelldatei umgestellt, keine Quelle eingeschaltet. Der Bau-PR (§8) ist Stufe B.
- **Status:** Entwurf, Draft-PR [#623](https://github.com/oscipal/earthX/pull/623). Fragen F1–F9 offen (§10). Erster Lauf von `a29-probe` am 26.12.2026 sofort abgebrochen; Ursache in der Probe, behoben (§9.1).
- **Grundlage:** `CLAUDE.md`; `KLAERUNGEN.md` B8 (nur über `gateway`), B11 (K1–K7); `architekturplan.md` 3.1;
  `adr/0023` §4.3, `adr/0025` §3, §3a, §5.2, §6.2, `adr/0033` §6.2, §7, §9; Pläne M5-19, M5-20 (§3.2, §8, §13f), M5-67 (§3, §7) und A21f
  (§2.1, §8, §10.1); Code auf `main` (53d6ea6).
- **Keine Quelle aus der Sitzung abgerufen.** `www.data.gv.at` ist aus der Sitzung nicht erreichbar, auch nicht über die
  Websuche. Die Schnittstelle von piveau ist an der Primärquelle gelesen: der OpenAPI-Datei und dem Code von
  `piveau-hub-search` auf gitlab.com, Zweig `develop`. Welche Fassung data.gv.at betreibt, ist offen **[S]**.

Belegstufen wie in A21f: **P** im Repo gelesen, mit Pfad; **S** Dokumentation oder Quellcode des Projekts piveau, Betrieb
bei data.gv.at nicht geprüft; **O** von Otto berichtet; **L** im Lauf bei Otto gezählt; **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Sofortbefund (§1):** Ein Harvest-Lauf fasst `data-gv-at` heute gar nicht an: Die Quelle steht auf
   `enabled: false` und kommt in `cycle sources` nicht vor. Wäre sie eingeschaltet, endete ihr Lauf bei der HTML-Antwort
   mit `failed`/`shape`, 0 Funden und Exit-Code 1. Er markierte nichts als `gone`, und ihr Bericht entfiele. Es gibt
   keine veröffentlichten Einträge von `data-gv-at`, also wird auch nichts verborgen oder zurückgestuft. **Harvest-6
   kann unverändert laufen.** Die Quelle bleibt dabei draußen, wie sie es seit M5-20 ist.
2. **Felder (§3):** Der Bau übersetzt jeden Datensatz von piveau (DCAT-AP) in die Paketform, die `extract_package` heute
   liest. Link „Source“, Rang, Zugang, Daten-Art, Themen und Dedupe bleiben damit dieselben Regeln. Neu sind nur das
   Lesen der Liste, die Übersetzung und der Hash ohne Buchhaltungsfelder.
3. **Identität (§4):** Die Quelle bleibt `data-gv-at`, der Schlüssel eines Fundes wird die `id` von piveau. Nach dem
   Code wurde `data-gv-at` nie geerntet, es gibt also nichts zuzuordnen. Die Probe zählt das in Ottos Datenbank. Findet
   sie Funde, ordnet ein einmaliger Schritt eindeutige Treffer zu (F2).
4. **Freigaben (§5):** Es gibt keine `grants/data-gv-at.yaml`. Die schreibt `harvest-grants` aus den Herausgebern wie bei
   jeder Quelle (Otto, 20.11.2026). Lizenzangaben von piveau sind vermutlich URIs des EU-Vokabulars, die `terms.yaml`
   nicht kennt. Die Probe zählt sie, einstufen tut Otto (F3, F4).
5. **Paging (§6):** Die Suche liefert höchstens 1000 je Seite und 10 000 je Abfrage. Vorschlag: `searchAfter` mit
   Point-in-Time, sortiert nach `id`, das Gegenstück zur Schlüsselseite von CKAN. Ob data.gv.at das kann, misst die
   Probe (F1). Takt aus `hosts.yaml`, `robots.txt` gilt, inkrementell über `minDate`/`dateType=modified`.
6. **Formate (§7):** Kurzname aus `format.id`, sonst dem letzten Teil der URI, sonst dem Label. Über 16 Zeichen oder
   hashähnlich wird zu `unknown`, nie ein Hash.
7. **Schnitt (§8):** ein Bau-PR (A21f F1), vor A21f-AT PR 2 (Tabellen). Der Bau-PR lässt `data-gv-at` auf
   `enabled: false`; das Einschalten entscheidest du (R1). Was der erste Lauf bringt und ob zuerst nur Statistik Austria
   kommt, ist F9.

---

## 1. Sofortbefund: was ein Lauf heute mit `data-gv-at` macht [P]

| Frage | Befund | Beleg |
|---|---|---|
| Läuft die Quelle im Harvest-Lauf mit? | **Nein.** `enabled: false`; `cycle sources` gibt nur eingeschaltete Quellen aus, `harvest-cycle.ps1` erntet nur diese. Ein Aufruf von Hand bricht vor jeder Anfrage ab („the source is held“). | `backend/catalog/sources/data-gv-at.yaml:17`; `backend/earthx/discovery/cycle.py:895-898`; `scripts/harvest-cycle.ps1:384-390`; `backend/earthx/discovery/harvest.py:1037-1039` |
| Wenn eingeschaltet: Fehler, 0 Funde, Abbruch? | **Fehler mit 0 Funden.** Status 200 mit HTML: `response.json()` scheitert, `ShapeError("a page of the listing is no JSON")`. Ein anderer Status: `ShapeError("the listing answered …")`. Der Lauf endet `failed`/`shape`, Exit-Code 1. Ein 4xx ohne Antwortseite endet `interrupted`/`upstream`. | `backend/earthx/discovery/ckan.py:198-206`; `harvest.py:697-698`, `harvest.py:330-331`, `harvest.py:699-701`, `harvest.py:1087-1091` |
| Werden Funde als verschwunden markiert? | **Nein.** `mark_gone` läuft nur nach einer ganz gelesenen Liste mit mindestens einem Paket (`listing.complete`). Der Fehler fällt vorher. Der Durchgang bleibt offen, der nächste Lauf setzt ihn fort. | `harvest.py:519-539`, `harvest.py:662`; `ckan.py:225-226` |
| Was läuft trotzdem? | `_settle` leitet nur Funde mit veraltetem Extraktor aus ihren Rohantworten neu ab, ohne Anfrage. Bei `data-gv-at` gibt es keine. | `harvest.py:588-606`, `harvest.py:710-717` |
| Verborgen, zurückgestuft? | **Nein.** Für eine gescheiterte Quelle entfallen Bericht und damit `settle_missing`, die einzige Stelle, die Einträge einer Quelle als fehlend markiert oder zum Grabstein macht. Ein Grabstein braucht zudem einen späteren vollen Lauf mit `done`. Es gibt weder `grants/data-gv-at.yaml` noch eine Freigabedatei von `data-gv-at`, also keine veröffentlichten Einträge, die `withdraw` oder die Linkprüfung verbergen könnten. | `scripts/harvest-cycle.ps1:405-410`, `428-431`; `backend/earthx/discovery/report.py:720`; `backend/earthx/catalog/listing_store.py:197-243`; `backend/catalog/licenses/grants/`; `backend/catalog/approvals/` |

**Folge für Harvest-6:** Er läuft wie geplant. `data-gv-at` bleibt bis zum Bau-PR und Ottos Freigabe aus. Würde jemand
die Quelle vorher einschalten, käme ein roter Lauf in `quellen-fehler.txt` und sonst nichts. Ob in Ottos lokaler
Datenbank trotzdem Läufe oder Funde von `data-gv-at` stehen, etwa von einem Versuch von Hand, zählt der Prüfblock
(§9, Zeile „Datenbank“).

---

## 2. Was die piveau-Suche bietet [S]

Aus `src/main/resources/webroot/openapi.yaml` und dem Code von `piveau-hub-search` (Zweig `develop`):

- **Suche:** `GET /api/hub/search/search` mit `q`, `filters` (`dataset`; `filter` ist veraltet), `facets` (JSON als Text,
  z. B. `{"catalog":["…"]}`), `page` (ab 0), `limit` (0 bis **1000**), `sort` (`feld+asc`/`feld+desc`), `minDate`,
  `maxDate`, `dateType` (`issued`, `modified`, `temporal`), `countOnly`, `scroll`, `searchAfter`, `searchAfterSort`,
  `pitId`, `includes`/`fields`. Antwort: `{"success": true, "result": {"count", "results", "facets", …}}`.
- **Tiefe:** `SearchRequestBuilder` setzt `maxResultWindow = 10000` (Standard von Elasticsearch). `page·limit` über
  10 000 liefert also nichts oder einen Fehler. Betreiber können das Fenster vergrößern
  (`setMaxResultWindow`). Was data.gv.at eingestellt hat, ist offen.
- **Tiefes Lesen:** `scroll=true` gibt eine `scrollId`; `GET /api/hub/search/scroll?scrollId=…` liefert die nächste
  Seite (Kontext 60 s). `searchAfter=true` mit `pitId` und `searchAfterSort` (die Sortwerte des letzten Treffers) ist
  das Lesen nach Schlüssel mit festem Stand (Point-in-Time).
- **CKAN-Ersatz:** piveau bietet `/api/hub/search/ckan/package_search`. Ob die Antwort die Paketform mit
  `resources` hat und Solr-Filter wie `id:{"…" TO *]` versteht, auf denen `ckan.py` beruht, ist offen. Die Probe fragt
  ihn einmal.
- **Datensatz (Schema `Dataset`):** `id`, `title`/`description` (je Sprache), `publisher` (`name`, `type`, `resource`),
  `catalog` (`id`, …), `catalog_record`, `distributions`, `keywords` (`label`), `categories` (`id`, `label`,
  `resource`), `identifier` (Liste), `adms_identifier` (`identifier`, `scheme`), `landing_page` (`resource`),
  `access_right`, `spatial` (Liste von GeoJSON), `spatial_resource` (`id`, `label`, `resource`), `temporal`
  (`gte`, `lte`), `issued`, `modified`, `country` und weitere.
- **Distribution:** `id`, `title`, `access_url` (Liste), `download_url` (Liste), `format` (`id`, `label`, `resource`),
  `media_type`, `license` (`id`, `label`, `resource`, `la_url`), `rights` (`label`), `modified`.

Von Otto am 19.11.2026 [O] (`m5-20-freigabe-geernteter-eintraege.md` §3.2; `m5-discovery-und-suche.md` §6.2,
M5-63): 76 729 Datensätze laut `count`. `/katalog/api/3/action/` und `robots.txt` gab es nicht. Die Netiquette nennt
keine technischen Grenzen und verlangt, den Rechteinhaber zu nennen und einen Kontakt im User-Agent anzugeben.

---

## 3. Felder: piveau (DCAT-AP) → Fund (Punkt 1)

**Weg [A]:** `discovery/piveau.py` übersetzt jeden Datensatz in die Paketform, die `ckan.extract_package` liest, und
ruft diese Funktion auf. Damit gelten unverändert die Regeln für den Link „Source“ (Rang 1–3, keine Metadaten-API als
Link, `adr/0033` §6), Zugang, Daten-Art, Themen, Kennung und DOI. Mit einem eigenen Extraktor müssten diese Regeln
dupliziert werden. Die Rohantwort bleibt der piveau-Datensatz; über ihn geht auch der Hash (§4.3). Wo die Übersetzung
hinkommt, ist F6.

| Fund (`Extracted`) | heute aus CKAN (`ckan.py`) | aus piveau | Übersetzung in die Paketform |
|---|---|---|---|
| `source_key` | `id` des Pakets | `id` des Datensatzes | `id` (§4) |
| `title` | `title` (je Sprache) | `title` (je Sprache) | `title` unverändert, `localized` nimmt `de` zuerst |
| `description` | `notes` | `description` | `notes` |
| `publisher` | `organization.title` oder `publisher_name` | `publisher.name` | `publisher_name`, Quelle mit `publisher_field: publisher_name` (F5) |
| `licence_statements` | `license_id`, `license_url`, je Ressource `license`, `rights` | je Distribution `license.resource`, sonst `license.label`; `rights.label` nach F3 | je Ressource `license` und `rights` (F3) |
| `distributions`, `delivery`, `data_kind` | `resources`: `format`, `mimetype`, `download_url`, `access_url`/`url`, `name` | `distributions`: `format`, `media_type`, `download_url[0]`, `access_url[0]`, `title` | `resources` mit `format` = Kurzname (§7) |
| Link Rang 2 (Seite beim Anbieter) | `url`, `page_extras` | `landing_page[0].resource` | `url` |
| Link Rang 3 (Katalogseite) | `catalog_page` mit `{name}` | — | `name` = `id`, wo sie die Form eines CKAN-Namens hat; Form der Seite F7 |
| `bbox`, `geometry`, `spatial_text` | `spatial` (GeoJSON oder Ortstext) | `spatial[0]` (GeoJSON), sonst `spatial_resource[0].label` | Extra `spatial` mit GeoJSON, sonst dem Label |
| `temporal` | `temporals[0]` oder `temporal_start`/`_end` | `temporal[0].gte`/`.lte` | `temporals: [{start_date, end_date}]` |
| Änderungsdatum | `metadata_modified` (nur Vorfilter, nicht im Fund) | `modified` | nur Vorfilter der Suche (§6.4), nicht im Fund |
| `identifier`, `doi` | `identifier`, `doi` | `identifier[0]`; DOI aus `identifier` oder `adms_identifier` | `identifier`, `doi` |
| `keywords`, `themes`, `category` | `tags`, `groups`, `theme` | `keywords[].label`, `categories[].id` (EU-Datenthemen), `.resource` | `tags`, `groups` (`name` = `id`), `theme` (URIs) |
| `account` | `access_rights` | `access_right.resource` | `access_rights` |
| `country`, `dedupe_rank` | Quelldatei | Quelldatei | unverändert `AT`, 2 |

**Fehlende oder fremde Werte:** Ein Datensatz ohne `id` hat keinen Schlüssel (`without_key`). Ohne Titel wird er
`invalid`/`no_title`, ohne Link `invalid`/`no_link`, wie heute. Ein Feld mit anderem Typ (Text statt Liste, Objekt
statt Text) zählt als fehlend, nie als Fehler des Laufs. Eine Seite, die nicht `{"success": true, "result": {…}}` ist,
ist ein `ShapeError` wie bei CKAN. Die Probe zählt je Feld, ob und in welcher Form es vorkommt. Daraus entstehen die
synthetischen Fixtures des Bau-PRs, denn die Quelle ist aus der Sitzung nicht erreichbar.

---

## 4. Identität (Punkt 2)

### 4.1 Was erhalten bleibt [P]

- Die Quelle heißt weiter `data-gv-at`: Freigaben (`grants/<source>.yaml`), Freigabedateien, `dedupe_rank`, `country`
  und alle Tabellen hängen an `source_id`.
- Der Schlüssel eines Fundes (`source_key`) ist die `id` von piveau. Er bleibt stabil, solange piveau die `id` nicht
  neu vergibt. Laut Probe ist sie eine UUID, ein Name in CKAN-Form oder etwas anderes (`id_form`).
- Dedupe über Quellen hinweg hängt nicht am Schlüssel, sondern an DOI, DCAT-Kennung und Collection-ID
  (`backend/earthx/discovery/dedupe.py`). Der Wechsel ändert dort nichts. GeoSphere und BEV bleiben mit
  `dedupe_rank` 1 Haupteintrag vor data.gv.at (2).

### 4.2 Alte Kennung → piveau-Kennung

**Erwartet: nichts zuzuordnen.** Die Quelle war seit ihrer Anlage auf `enabled: false` (M5-19 F7, M5-20 F7 = 3).
Die Ernte von Hand verweigert sie, es gibt keine Freigabe und keine Freigabedatei. Ottos Server ist nicht geprüft,
dort gilt derselbe Code [A]. Die Probe zählt in Ottos lokaler Datenbank, nur lesend: Läufe, Funde und Einträge von
`data-gv-at` nach Zustand und Einträge ohne Fund.

**Falls doch Funde da sind**, zählt die Probe, wie viele ein Datensatz der Liste eindeutig nennt: Ihr alter Schlüssel
(die `id` des CKAN-Pakets) oder ihre DCAT-Kennung muss gleich der `id`, einer `identifier` oder einer
`adms_identifier` von genau einem Datensatz sein. „Mehrdeutig“ und „keiner“ zählen getrennt. Was danach geschieht,
ist F2.

### 4.3 Kein neuer Stapel durch den Wechsel

- **Hash:** wie bei CKAN über die Antwort ohne Felder, die sich ohne Änderung des Inhalts ändern
  (`ckan.VOLATILE_FIELDS`). Für piveau sind das `catalog_record` (Buchhaltung des Katalogs), `quality_meas`,
  `has_quality_annotation`, `translation_meta`, `score`, `index` [A]. Die Probe listet die vorhandenen Felder.
  Danach wird die Liste im Bau-PR festgelegt.
- **Extraktor-Version:** Der Wechsel des Protokolls ändert die Version. Bei vorhandenen Funden würden sie aus der alten
  Rohantwort neu abgeleitet. Weil die alte Rohantwort aus CKAN kommt, darf die Neuableitung nur Rohantworten der
  eigenen Form lesen. Mit null Funden entfällt das.
- **Stapel:** Ein Stapel entsteht nur aus neuen oder geänderten Funden (`adr/0033` §8). Der erste Lauf auf piveau ist
  der erste Lauf der Quelle überhaupt. Sein Stapel ist der erste Stapel von `data-gv-at`, nicht ein zweiter durch den
  Wechsel.

---

## 5. Freigaben (`adr/0033`, Punkt 3)

**Was bleibt gültig [P]:**

- `grant-to-all.yaml`: K1–K5 an jeden Herausgeber jeder Quelle (Otto, 20.11.2026; erweitert 29.11.2026, A2a F4).
  `harvest-grants` schreibt daraus `grants/data-gv-at.yaml` aus den Herausgebern der Funde, sobald die Quelle in
  `cycle sources --listing` steht (`scripts/harvest-cycle.ps1:421`). Eine Datei von Hand ist nicht nötig.
- `terms.yaml`, `spellings.yaml`, `not_a_licence.yaml`: Sie gelten je Angabe wörtlich (nur Ränder und ein `/` am Ende
  zählen nicht). Eine Angabe, die heute bei GovData oder opendata.swiss bekannt ist, ist auch bei `data-gv-at` bekannt.
- Grants der anderen österreichischen Quellen (`geosphere.yaml`, `bev-atom.yaml`) gelten nur für ihre Quelle. Schreibt
  data.gv.at einen Herausgeber anders („GeoSphere Austria“ gegen den Namen dort), betrifft das nur
  `grants/data-gv-at.yaml`, die `harvest-grants` mit der Schreibweise aus piveau anlegt.

**Was Ottos Einstufung braucht (nur als Frage):**

- **Lizenz-URIs des EU-Vokabulars** (`http://publications.europa.eu/resource/authority/licence/CC_BY_4_0` u. ä.)
  stehen heute in keinem `matches` [P: `grep` ohne Treffer]. Sie fallen auch unter keine Regel von `spellings`
  (S1 vergleicht nur Adressen aus `matches`, S2 nur kurze Texte). Liefert piveau sie, wartet jeder Fund mit
  `unknown_licence`. Die Probe zählt je Feld (`license.resource`, `.id`, `.label`, `rights.label`) bekannt,
  unbekannt und „keine Lizenz“, je Datensatz nach der Regel von F3, und je `license_ref` die bekannten. Wie Otto die
  unbekannten aufnimmt, ist F4.
- **Statistik Austria:** A21f-AT PR 2 plant einen eigenen Eintrag `cc-by-4.0-statistik-austria` mit Pflichtvermerk
  (A21f §6.3). Eine Angabe meint in `terms.yaml` genau eine Lizenz (`by_statement`). Schreibt Statistik Austria
  dieselbe URI wie alle anderen, trägt ein zweiter Eintrag mit derselben Angabe nicht. Das ist F8.

---

## 6. Paging, Grenzen, robots.txt, Takt (Punkt 4)

### 6.1 Grenzen [S]

`limit` höchstens 1000, Fenster 10 000 (§2). Rund 77 000 Datensätze [O] passen also nicht in ein Fenster. Seiten mit
`page` reichen nicht für eine volle Liste.

### 6.2 Wege (F1)

| Weg | wie | Stand bei Abbruch (Budget) | Risiko |
|---|---|---|---|
| 1 `searchAfter` + Point-in-Time, `sort=id+asc` | wie die Schlüsselseite von CKAN (`ckan.py`, Plan M5-19 §12.7): fester Stand, kein wachsender Offset | `pass_last_key` = letzte `id`; der nächste Lauf öffnet einen neuen Point-in-Time und gibt `searchAfterSort` = diese `id` | ob data.gv.at `searchAfter` und `pitId` zurückgibt, ob `id` sortierbar ist [S] |
| 2 Facette `catalog`, je Unterkatalog Seiten bis 10 000 | ohne Zustand beim Server | Unterkatalog und Seite | trägt nur, solange jeder Unterkatalog unter 10 000 bleibt; Offset-Seiten verschieben sich bei Änderungen |
| 3 `scroll` | eine `scrollId`, je 60 s gültig | keiner: ein Abbruch beginnt den Durchgang neu | hält Kontext beim Server; kein Fortsetzen |

Die Probe misst alle drei: ob `searchAfter` eine `pitId` gibt und die Ordnung nach `id` hält (`Liste`, `way`,
`order`), was eine Seite hinter 10 000 antwortet (`deep_page`), ob `scroll` eine `scrollId` gibt und die nächste Seite
liest, und den größten Unterkatalog (Facette `catalog`, `largest`).

**Vollständig und `gone` (A3):** Eine volle Liste ist vollständig, wenn der letzte Weg leer endet, mindestens ein
Datensatz kam und die gelesene Zahl `count` der ersten Seite erreicht. Nur dann markiert sie Funde als `gone`, wie bei
CKAN. Eine Seite, die die Ordnung verletzt, ist ein `ShapeError`.

### 6.3 robots.txt und Takt [P], [O]

- Jede Anfrage über `gateway` mit `open_source_gateway`. Abstand und Verbindungen aus `hosts.yaml` gelten für alle
  Läufe zugleich (M5-37). `robots.txt` wird befolgt, die größere Crawl-delay gilt (`adr/0025` §6.2). Kein
  `robots_exception`.
- `hosts.yaml` hat `www.data.gv.at` mit 2 Verbindungen und 1 s Abstand. Der Bau-PR ändert nur den Grund-Text auf die
  piveau-Suche. Die Werte bleiben, bis die Probe etwas anderes zeigt (Ruhe, `429`, Crawl-delay). Am 19.11.2026 gab es
  kein `robots.txt` [O]. Die Probe liest es erneut (Status, Crawl-delay, `Disallow` für `/` oder `/api/`).
- **Seitengröße:** `rows_per_page` 100 wie in A21f §2.1, also rund 770 Seiten je vollem Durchgang bei 1 s mindestens.
  Das liegt unter `max_requests_per_run: 1000`. Die Probe liest mit 1000 je Seite und nennt KB je Teil. Daraus folgt,
  ob 100 zu vorsichtig ist. Die Grenze der Antwortgröße des Harvest bleibt.
- Nie umgehen: kein zweiter Host, kein Parallelisieren über die Verbindungen von `hosts.yaml` hinaus, keine Seite ohne
  Takt.

### 6.4 Inkrementelle Läufe

Wie bei CKAN (`adr/0025` §3a): `minDate` = Beginn des letzten vollen Durchgangs weniger einer Stunde,
`dateType=modified`, gleicher Weg wie die volle Liste. Ein inkrementeller Lauf markiert nie `gone`. Datensätze ohne
`modified` sieht nur der volle Lauf (`full_every_days: 7`). Die Probe zählt sie (`modified: none`) und die Änderungen
der letzten 7 Tage. Ob `dateType=modified` das `modified` des Datensatzes oder des Katalogeintrags meint, ist offen
[S]. Der Hash entscheidet ohnehin, ob ein Fund neu abgeleitet wird.

---

## 7. Formatwerte (Punkt 5)

Regel (wie `piveau_probe.format_name`, A21f B7):

1. `format.id`, sonst `format.resource`, sonst `format.label`; ein Text unverändert.
2. Von einer URI der letzte Teil (`…/file-type/CSV` → `CSV`), dann Großbuchstaben und Ziffern
   (`display_profiles.format_token`).
3. Leer → kein Format; über 16 Zeichen oder hashähnlich (12 Hexziffern oder mehr, oder über 10 Zeichen mit 3 Ziffern
   und mehr) → `unknown`. Kein Hash und keine Kennung landet im Fund oder in einem Bericht.
4. Die Daten-Art folgt aus dem Kurznamen über die vorhandene Tabelle (`extract.resource_kind`), sonst aus
   `media_type`. `unknown` hat keine Art.

---

## 8. Schnitt und Abhängigkeit (Punkt 6)

**Ein Bau-PR** (A21f §8, F1), Stufe B, nach den Antworten auf F1–F8 und dem ersten Lauf von `a29-probe`:

- `catalog/sources.py`: Protokoll `piveau` mit Filter (Facetten oder keine, `publisher_field`); `extract.py`: seine
  Extraktor-Version.
- `discovery/piveau.py`: Lesen der Liste nach F1 mit Stand des Durchgangs in den vorhandenen Spalten (`pass_last_key`,
  keine Migration), Übersetzung (§3), Formatregel (§7), Hash ohne Buchhaltungsfelder (§4.3); Anbindung in
  `harvest.py` (`_listing`, `_STABLE`).
- `sources/data-gv-at.yaml`: `protocol: piveau`, Endpunkt `https://www.data.gv.at/api/hub/search`, Katalogseite nach
  F7, **`enabled: false` bleibt**. `hosts.yaml`: nur der Grund-Text.
- Tests mit synthetischen Antworten in `backend/tests/fixtures/piveau/`, gebaut nach den Feldformen der Probe: HTML statt
  JSON, Seite ohne `result`, verletzte Ordnung, verlorener Point-in-Time, `400` am Fenster, Datensatz ohne `id`, mit
  fremden Typen, mit Format als Hash; Wiederaufnahme nach Budget; `gone` nur nach vollständiger voller Liste.
- Prüfblock des Bau-PRs: ein Lauf der Quelle mit `--measure` (Seiten zählen, nichts schreiben).
- **Einschalten (R1, Otto 26.12.2026):** Der Bau-PR lässt `data-gv-at` auf `enabled: false`, auch mit grünem Prüfblock.
  Das Einschalten entscheidest du in einem eigenen kleinen PR nach `adr/0033`. Was der erste Lauf dann bringt, steht in
  §8.1, die Wahl des Umfangs ist F9.
- Umfang [A]: rund 300 Zeilen Code und 250 Zeilen Tests. Das liegt über dem Richtwert von 400. Kleiner wird es durch die
  Übersetzung statt eines eigenen Extraktors. Den Rest zu teilen, widerspräche A21f F1.

**Abhängigkeit:** vor A21f-AT PR 2 (Tabellen). A21f-AT PR 1 (Grenzen) und Harvest-6 hängen nicht daran.

### 8.1 Was der erste Lauf nach dem Einschalten bringt [P], [A]

- **Einträge:** jeder Datensatz der Suche wird ein Fund, rund 77 000 [O]. Die genaue Zahl und den Anteil mit Titel, Link
  und Lizenzangabe zählt `a29-probe` (`Suche`, `Liste`, `dataset_licence`). Gelistet werden davon nur Funde, die
  ableitbar und keine Dubletten eines Haupteintrags mit kleinerem `dedupe_rank` sind (GeoSphere, BEV: 1); das zählt
  erst der Bericht des Laufs.
- **Herausgeber ohne Grants:** alle, denn `grants/data-gv-at.yaml` gibt es nicht. Der Schritt `harvest-grants` im selben
  Lauf schreibt sie mit den Lizenzen aus `grant-to-all.yaml` (Otto, 20.11.2026; `scripts/harvest-cycle.ps1:421`). Die
  Images werden neu gebaut, bevor der Bericht läuft (`scripts/harvest-cycle.ps1:422`). Die Datei kommt in den PR des
  Laufs, den du mergst. Was dann noch wartet, sind Funde mit Angaben, die `terms.yaml` nicht kennt (F3, F4). Wie viele
  Herausgeber es sind, zählt die Probe (`Herausgeber`, `distinct`).
- **Stapel und Stichprobe:** Die Regeln geben einen Stapel nur frei, wenn er höchstens
  `max(min_cap, 25 % der sichtbaren Einträge der Quelle)` und höchstens `max_entries` groß ist
  (`backend/catalog/approval_rules.yaml`, `backend/earthx/discovery/cycle.py:119-135`). Für eine neue Quelle ohne
  sichtbare Einträge liegt die Grenze also bei **200**, nicht erst bei 5 000. Schon der Stapel von Statistik Austria
  allein (581 Einträge laut `a21f-probe` [L]) wartet damit auf dich und deine Stichprobe. Bei der ganzen Quelle liegt der
  Stapel über 5 000 und wartet doppelt („mehr als 5000“). In beiden Fällen bleibt die Freigabedatei `pending`, bis du
  freigibst. Sichtbar wird danach nur, wessen eigener Link die Prüfung bestanden hat (M5-67 §4).
- **Linkprüfung:** Rund 77 000 neue Links verlängern die Prüfung über mehrere Läufe (M5-67 §4a, Budget je Lauf). 581
  Links von Statistik Austria passen in einen Lauf [A].
- **Nur Statistik Austria zuerst:** Das geht mit dem Filter der Quelldatei: `facets: {"publisher": ["<Eintrag der
  Facette>"]}`, wie `a21f-probe` sie fand (`facet_publisher`). Die Probe zählt den Eintrag (`Facetten`,
  `publisher.statistik_austria`) und die Datensätze mit diesem Herausgebernamen (`statistik_austria`). Später auf die
  ganze Quelle zu erweitern heißt, den Filter zu löschen: Der nächste volle Lauf bringt die übrigen als neue Funde,
  einen neuen Stapel, und die von Statistik Austria bleiben, wie sie sind (gleicher Schlüssel). Umgekehrt würde ein
  engerer Filter Funde nach A3 zu `gone` machen. Der Filter ändert die Extraktor-Version nicht, nur was gelesen wird [A].

---

## 9. Prüfblock `a29-probe`

Ein Container des Dienstes `harvest` (`docker compose --profile harvest run --rm --no-deps`, mit `--build`, damit das
Werkzeug im Bild ist; Einstieg `python`). `python -m earthx.discovery.piveau_probe` fragt über `gateway`, auf dem Weg der
Anzeige-Probe: nur `www.data.gv.at`, eine Verbindung, mindestens 1 s und der Abstand aus `hosts.yaml`, `robots.txt`
gilt, `429` wird nicht wiederholt, bei `address_busy` wartet es 15, 30, 60 und 60 s, höchstens 20 min. Die Datenbank
liest es in einer Sitzung mit `read_only`. **Kein Import**, nichts in Datenbank oder Objektspeicher; Postgres läuft
schon (aus `main`), `--no-deps` startet kein `catalog-load`.

Gezählt wird:

1. `robots.txt`: Status, Crawl-delay, `Disallow` für `/` oder `/api/`.
2. Suche: Datensätze in allen, Änderungen der letzten 7 Tage (`minDate`, `dateType=modified`), Namen der Felder der
   Antwort, je Facette Zahl der Einträge, größter Eintrag und Summe.
3. Wege: Seite hinter 10 000, `scroll` (gibt es eine `scrollId`, liest die nächste Seite), CKAN-Pfad des Hubs (Status,
   `success`, `count`, `resources`).
4. Liste: Weg (`search_after` oder `pages`), Ordnung, Point-in-Time ja/nein, Seiten, gelesene Datensätze und
   Distributionen, vollständig ja/nein. Je Datensatz: Felder, Form von `id` und `identifier`, Titel, Herausgeber
   (Form, Ränder), Katalog, Raum (Geometrie, Ort, keiner), Zeit, Jahr von `modified`, Landing Page, Zugang, Kategorien,
   Distributionen je Datensatz. Je Distribution: Kurzname des Formats, Daten-Art, Download- und Zugangsadresse ja/nein,
   je Feld der Lizenz bekannt/`not_a_licence`/unbekannt. Je Datensatz die Lizenz nach F3, die `license_ref`s der
   bekannten. Herausgeber: Zahl und die acht häufigsten Namen.
5. Katalogseite in der Form `/datasets/<id>` für zwei Datensätze: Status und Form. Statistik Austria für sich (F9): die
   Datensätze, die ein Eintrag einer Facette mit diesem Namen zählt, und die mit diesem Herausgebernamen.
6. Datenbank, nur lesend: Läufe von `data-gv-at` nach Status, Funde nach Zustand, Einträge nach Zustand, Einträge ohne
   Fund und die Zuordnung (eindeutig, mehrdeutig, keine) nach §4.2.
7. Je Teil die Antworten nach Code, die Form jeder Antwort mit Status 200 und KB.

Ausgegeben werden nur Zahlen und Kategorien: keine Adresse, keine `id`, kein Schlüssel, keine Kennung, keine
Lizenzangabe, kein href, kein Hash, kein Rohlog. Die Zeilen des `gateway` filtert der Block. Ausnahme sind die acht
häufigsten Namen von Herausgebern, Behördennamen wie in `a21f-probe`. Die Ausgaben gehen an Otto, nie ins Repo.
Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 623 -Name a29-probe
```

<!-- local-check:a29-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('a29-probe.txt', 'a29-probe.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'piveau-Probe data.gv.at: Suche, Wege des Pagings, Liste und Zuordnung zur lokalen Datenbank (nur lesend) zaehlen; hoechstens 25 min ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'a29-probe.txt'
$start = Get-Date
docker compose --profile harvest run --rm --no-deps -T --build --entrypoint python -v "${out}:/run" harvest -m earthx.discovery.piveau_probe --minutes 20 --json /run/a29-probe.json 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "piveau-Probe endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'a29-probe.txt fehlt oder ist leer' }
if (-not (Test-Path -LiteralPath (Join-Path $out 'a29-probe.json'))) { throw 'a29-probe.json fehlt' }
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartet:** Zeilen „robots.txt“, „Suche: … Datensaetze, geaendert in 7 Tagen …“, „Facetten“, „Wege“, „Liste: …
vollstaendig …“ mit den Zählungen darunter (`fields`, `id_form`, `format`, `kind`, `licence …`, `dataset_licence`,
`licence_ref`, `spatial`, `temporal`, `modified`, …), „Herausgeber“, „Katalogseite“, „Datenbank“ (erwartet: keine
Läufe, keine Funde, keine Einträge), „Anfragen je Teil“, „Form der Antworten je Teil“, „KB je Teil“. Mit 1000 je Seite
rund 80 Seiten der Liste; Dauer unter 25 min. Endet die Frist vorher, steht „vollstaendig False“. Der Block kann dann
erneut laufen.

**Verwendung:** F1 (Weg), F2 (Zuordnung), F3/F4 (Lizenzangaben), F5 (Herausgeber), F7 (Katalogseite), F9 (Umfang), die
Liste der Buchhaltungsfelder (§4.3), `rows_per_page` (§6.3) und die Fixtures des Bau-PRs.

**Abbruch:** Bricht die Probe ab, schreibt sie eine Zeile `piveau-Probe abgebrochen: <Fehlerklasse> in <Datei>:<Zeile>
(aus earthx/discovery/piveau_probe.py:<Zeile>), Teil <setup|search|paging|list|db>`, ohne die Meldung des Fehlers
(die Werte oder Adressen enthalten kann), und legt sie als `{"aborted": …}` in `a29-probe.json` ab. Exit-Code 1 bei
`setup`, sonst 4. Ein Fehler im Teil `db` bricht nicht ab: Die Zählung der Suche wird ausgegeben, die Zeile
„Datenbank“ nennt den Abbruch, Exit-Code 4.

### 9.1 Läufe bei Otto und was sich danach geändert hat

| Lauf | Befund | Ursache und Änderung |
|---|---|---|
| 26.12.2026 10:48 (Stand `0ddb3ef`) | Sofort „piveau-Probe abgebrochen (ValueError)“, Exit-Code 4, keine weitere Zeile, `a29-probe.json` fehlte | Fehler der Probe, nicht der Quelle: Sie gab dem `gateway` die Anfrageart `a29`. Das `gateway` lässt nur Kleinbuchstaben und `_` zu (`backend/earthx/gateway/policy.py:57`, `KIND_CODE`) und wies schon die erste Anfrage (`robots.txt`) mit `ValueError` ab (`backend/earthx/gateway/client.py:101`). Die Tests nutzten ein nachgebautes Gateway, das die Art nicht prüfte. Jetzt heißt die Art `piveau_probe`. Ein Test lässt das echte `gateway` mit `a29` laufen und erwartet die neue Abbruchzeile, einer mit `piveau_probe` und einem nicht auflösbaren Host läuft bis zum Ende. Abbruchzeile mit Klasse, Ort und Teil (oben). Lesen von `hosts.yaml` und der Quellen, Datenbank und Antwortform waren es nicht: Der Test mit dem echten `gateway` liest dieselbe Registry und denselben Lizenzkatalog. |

---

## 10. Fragen an Otto

**F1 — Weg durch die Liste (§6.2)?**
1. `searchAfter` mit Point-in-Time, sortiert nach `id`; Stand `pass_last_key` (Empfehlung, wenn die Probe
   `search_after`/`kept`/`pit True` zeigt).
2. Facette `catalog`, je Unterkatalog Seiten bis 10 000 (wenn 1 nicht geht und `largest` unter 10 000 bleibt).
3. `scroll`, ohne Fortsetzen.

**F2 — Bestehende Funde, falls die Probe welche zählt (§4.2)?**
1. Nur die eindeutigen Treffer einmal auf den neuen Schlüssel umschreiben, in einem Schritt des Bau-PRs, den Otto mit
   einem Prüfblock auslöst. Mehrdeutige und fehlende enden nach A3 als `gone` (Empfehlung).
2. Nichts umschreiben: Alte Schlüssel enden als `gone`, alle kommen als neue Funde.
3. Bei null Funden entfällt die Frage (erwartet).

**F3 — Welche Lizenzangabe je Distribution zählt (§5)?**
1. `license.resource`, sonst `license.label`: eine Angabe je Distribution, die eindeutige zuerst (Empfehlung; so
   zählt die Probe `dataset_licence`). `rights.label` zählt die Probe getrennt; es kommt nur dazu, wenn es dort
   Lizenzen nennt.
2. Alle von `resource`, `id` und `label`: strenger, weil jede bekannt sein muss.
3. Nur `label`.

**F4 — Lizenzangaben, die `terms.yaml` nicht kennt (z. B. URIs des EU-Vokabulars)?** Einstufen tust du; hier nur der Weg.
1. Nach der Probe schlägt `license-checker` je häufiger Angabe den vorhandenen Eintrag vor (etwa `cc-by-4.0`). Du nimmst
   sie in `matches` auf (Empfehlung).
2. Eine neue Regel in `spellings` für URIs des EU-Vokabulars (S4), als eigene Aufgabe; bis dahin warten die Funde.
3. Warten lassen, bis ein Lauf sie in den Befunden zählt.

**F5 — Herausgeber (§3)?**
1. `publisher.name` (DCAT-AP `dct:publisher`), wie `publisher_name` bei GovData. Ohne Namen wartet der Fund
   (Empfehlung).
2. Der Unterkatalog (`catalog`) als Herausgeber, wo `publisher.name` fehlt.

**F6 — Wo die Übersetzung liegt (A21f §8 nennt `adapters`)?**
1. `backend/earthx/discovery/piveau.py` neben `ckan.py`, `atom.py`, `geosphere.py` (Empfehlung: Ernte-Protokolle liegen in
   `discovery`; `adapters` sind die Such-Adapter voller Einträge, `v6-warteschlange.md`).
2. `backend/earthx/adapters/`, wie in A21f geschrieben.

**F7 — Katalogseite (Link Rang 3)?**
1. `https://www.data.gv.at/datasets/{name}`, wenn die Probe dort `200_html` zählt (Empfehlung).
2. Keine Katalogseite: Datensätze ohne Seite beim Anbieter und ohne Viewer werden `invalid`/`no_link`.

**F8 — Vermerk von Statistik Austria bei gleicher Lizenzangabe (§5)?**
1. In A21f-AT PR 2 lösen. A29 liefert nur die Zählung je `license_ref` und baut nichts dafür (Empfehlung).
2. Schon im Bau-PR von A29 einen Vermerk je Herausgeber vorsehen.

**F9 — Umfang beim Einschalten (R1; §8.1)?** Der Bau-PR lässt `enabled: false`; du schaltest ein.
1. Zuerst nur Statistik Austria (Filter `facets` auf den Eintrag der Facette `publisher`, rund 581 Einträge). Der Stapel
   liegt über 200 und wartet auf deine Stichprobe, ist aber in einem Durchgang prüfbar. Die ganze Quelle folgt in einem
   zweiten Schritt (Empfehlung: A21f-AT PR 2 braucht nur diese Tabellen, und die Wirkung der Lizenzregel ist an einem
   Herausgeber überschaubar).
2. Gleich die ganze Quelle (rund 77 000). Der Stapel liegt über 5 000, wartet auf deine Stichprobe, und die Linkprüfung
   braucht mehrere Läufe.
3. Erst nach einem zweiten Lauf von `a29-probe` entscheiden, wenn Zahlen zu Lizenzen und Herausgebern vorliegen.

---

## 11. Risiken

- data.gv.at betreibt eine ältere Fassung von piveau ohne `searchAfter` oder mit anderer Antwortform: F1 Weg 2. Die
  Probe zeigt es, bevor gebaut wird.
- piveau vergibt die `id` neu, etwa bei einer Neuernte eines Unterkatalogs: Dann sind es neue Funde, die alten enden
  nach A3 als `gone`. Der Hash schützt nicht davor. Die Probe kann das nur bei einem zweiten Lauf zeigen (gleiche Zahl
  `id_form`, aber Zuordnung zum ersten Lauf).
- Rund 77 000 Funde: Der erste Stapel ist groß. `adr/0033` §8 (Grenzen des Stapels, `approval_rules.yaml`) gilt
  unverändert.
- Lizenzangaben, die nur als Label kommen, sind uneinheitlich geschrieben: Sie warten, bis Otto sie einstuft (F4).

---

## 12. Quellen

- piveau-hub-search, OpenAPI: `https://gitlab.com/piveau/hub/piveau-hub-search/-/raw/develop/src/main/resources/webroot/openapi.yaml`
  (Pfade `/search`, `/scroll`, `/ckan/package_search`; Schemas `Query`, `Dataset`, `Distribution`) [S].
- piveau-hub-search, `SearchRequestBuilder.java` (`maxResultWindow = 10000`, `searchAfter` nur mit `pitId`, `scroll` 60 s)
  und `README.md` (`setMaxResultWindow`, `max_agg_size`), Zweig `develop`, gelesen am 25.12.2026 [S].
- data.gv.at: Zahl, fehlendes `robots.txt` und Netiquette laut Otto am 19.11.2026 [O]
  (`docs/plans/m5/m5-20-freigabe-geernteter-eintraege.md` §3.2, `docs/plans/m5/m5-discovery-und-suche.md` §6.2).
- Lauf `a21f-probe` vom 25.12.2026 [L] (`docs/plans/anzeige/a21f-statistik-at-eu.md` §2.1, §10.1).
