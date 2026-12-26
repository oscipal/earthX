# A21f — Statistik auf der Karte für Österreich und Europa

- **Aufgabe:** Plan A21f (Kürzel A21f-Plan, Auftrag von Otto vom 25.12.2026): Tabellen von Statistik Austria auf
  Gemeinden, Bezirken und Bundesländern (A21f-AT) und Tabellen von Eurostat auf NUTS-Regionen (A21f-EU) nach dem Weg
  von A21 (`docs/plans/anzeige/a21-statistik-auf-der-karte.md`, §0–§17).
- **Autonomiestufe dieses Plans:** C für den Plan. Geändert sind nur dieser Plan, zwei Zeilen im Entscheidungslog
  und das Werkzeug des Prüfblocks (`backend/earthx/discovery/statistics_probe.py` mit Tests). Kein
  Produktivcode, keine Migration, keine Registry, kein `hosts.yaml`, kein `boundaries.yaml`, keine Quelle eingeschaltet.
  Die Bauaufgaben in §8 sind Stufe B.
- **Status:** angenommen (Otto, 25.12.2026). Draft-PR [#619](https://github.com/oscipal/earthX/pull/619). Zwei Läufe
  von `a21f-probe` (25.12.2026, 14:04 und 14:54) mit Befunden B1–B7 in §10.1. Alle Fragen F1–F16 beantwortet (§11);
  offen bleibt nur die Längengrenze des Vermerks von EuroGeographics (F16 = 1 bis dahin). Gebaut wird in den Aufgaben
  von §8 (Stufe B).
- **Entschieden (Otto, 19.12.2026; Lizenz von Otto eingestuft, hier nicht neu bewertet):**
  1. **A21f-AT zuerst:** Grenzen (Gemeinden, Bezirke, Bundesländer) und Tabellen aus dem Open-Data-Portal von
     Statistik Austria (`data.statistik.gv.at`), CC BY 4.0, Stufe Anzeige. Kein Eurostat für Österreich.
  2. **A21f-EU danach:** NUTS-Grenzen von GISCO nur als generalisierter Satz 1:1 Mio. oder gröber, nicht kommerziell.
     Vermerk: „Verwaltungsgrenzen: © EuroGeographics, © FAO (UN), © TurkStat Quelle: Europäische Kommission -
     Eurostat/GISCO“. Kommerzielle Nutzung bräuchte eine Lizenz von EuroGeographics. Keine LAU-Grenzen.
  3. **Tabellen von Eurostat als JSON-stat.** Die Regeln zur Weiterverwendung belegt dieser Plan mit Quelle (§6.3); die
     Einstufung macht Otto.
- **Grundlage:** `CLAUDE.md`; `ENTSCHEIDUNGEN_2026-09-18.md` §1 (nichts mit Token oder Konto); `KLAERUNGEN.md` B8, B9,
  B11 (K1–K7 mit Nachträgen 27.11. und 29.11.2026), B13 (Nachtrag 17.12.2026: `boundaries.yaml`);
  `architekturplan.md` 3.1; `adr/0002`, `adr/0027`, `adr/0033`; Plan A21 (§3, §4, §7, §8, §11, §15 A21a, §16 A21b,
  §17 A21c mit F29–F44 und B1–B4); Plan A28 (`a28-leserezepte.md`); `docs/ui/leitfaden.md`; Code auf `main` (46399ad).
- **Keine Quelle aus der Sitzung abgerufen** (`adr/0002`). Die Websuche erreichte die Seiten der Anbieter nicht:
  `ec.europa.eu`, `data.statistik.gv.at` und `www.statistik.at` stehen nicht in der Netzliste dieser Sitzung. Alles über
  die Anbieter ist daher **[S]**, außer den Texten, die Otto und sein Planungs-Chat an den offiziellen Seiten gelesen
  haben (**[O]**, §6.3), und den Zahlen der Läufe (**[L]**).

Belegstufen wie in A21: **M** in dieser Sitzung gemessen; **P** im Repo gelesen, mit Pfad; **S** Suchtreffer oder
Dokumentation, Wortlaut der Primärquelle nicht geprüft; **O** von Otto bzw. seinem Planungs-Chat an der offiziellen
Seite gelesen (25.12.2026); **L** im Lauf von `a21f-probe` bei Otto gezählt; **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Tabellen AT (§2.1, F1 = piveau):** Der CKAN-Pfad der Quelle `data-gv-at` antwortet mit HTML (B1); die
   piveau-Suche von data.gv.at kennt 505 von 510 Tabellen des Portals (99 %). Ein Adapter `piveau` repariert die ganze
   Quelle `data-gv-at` und ist deshalb eine **eigene Aufgabe vor A21f-AT PR 2**, nicht Teil von A21f. A21f-AT PR 1
   (Grenzen) hängt nicht daran. Warteschlange und Import von A21c bleiben.
2. **Tabellen EU (§2.2, F2 = 1):** eine feste Liste regionaler Datensätze in Git (`backend/catalog/eurostat_tables.yaml`),
   jede Zeile eine Freigabe. Den ganzen Katalog zu ernten, brächte Tausende Datensätze ohne Regionen.
3. **Grenzen (§3):** AT aus dem WFS von Statistik Austria (Gebietsstand 1.1., Schlüssel Gemeindekennziffer, normiert
   `AT-<GKZ>`), EU aus GISCO (NUTS 2021 und 2024, 1:1 Mio., Schlüssel `NUTS_ID`). Der Kern von A21a liest heute nur
   GeoPackage mit den Schlüsselformen `ars` und `bfs`, die Datenbank nimmt nur `DE` und `CH`: Beides wächst mit
   Migration 069 (AT) und der nächsten freien Nummer (EU). Kachelgrößen misst der Probelauf des Grenzbaus wie in A21a.
4. **Lizenz der Grenzen EU (§3.4, F3 = 1):** GISCO-NUTS wird ein Lizenzeintrag „nicht kommerziell“ (K4) mit
   `paid_offer` über die vorhandene Logik. Jede Choroplethenkarte auf NUTS gilt damit als NC (die restriktivste Lizenz
   zählt) und bleibt im Gratis-Tier; AT und DE sind nicht betroffen. Die Einschränkung greift an fünf Stellen:
   Lizenzeintrag, Lader, Prüfung des Blocks, Kachelroute und Vermerk in der Karte.
5. **Zuordnung (§4):** wie A21, nach dem Grenzsatz mit der besten Übereinstimmung, nie umgerechnet. Neu sind der
   Schlüssel mit Präfix der OGD-Codelisten, Wien in zwei Varianten je Ebene (ganz oder in 23 Bezirken; ein Grenzsatz
   enthält nie überlappende Flächen, B6), ältere Stände (Steiermark 2015) und die NUTS-Fassung je Zeitpunkt (F13 = 1).
6. **Leser (§5):** JSON-stat liest Eurostat schon (Schema `EU`). Die CSV von Statistik Austria endet heute mit
   `ValueError` (`table_keys.key_cell` kennt nur DE und CH). Nötig ist eine Leserregel „OGD-Form“ wie die GENESIS-Regel
   (F11 = 1; alle 12 Tabellen des Laufs haben diese Form); A28-Rezepte reichen nicht, weil ein Rezept nie Schlüssel
   liefert. Gebiete sind Codes mit 1, 3 oder 5 Ziffern. Keine neue Bibliothek.
7. **Schnitt (§8):** A21f-AT und A21f-EU als eigene Aufgaben mit je zwei PRs (Grenzen, dann Tabellen). Anzeigen kann
   die Karte erst mit A21d; ältere Stände kommen mit A21e. Beides wird genannt, nicht vorausgesetzt.

---

## 1. Befund im Repo [P]

| Stelle | Stand | Folge für A21f |
|---|---|---|
| `backend/catalog/sources/data-gv-at.yaml` | CKAN, `enabled: false` („Held until Otto's first local run confirms the endpoint (plan F7)“), Land AT, `dedupe_rank: 2` | Der Endpunkt antwortet nicht mehr mit JSON (B1, §10.1): F7 der Quelle ist damit beantwortet, die Quelle braucht einen anderen Adapter oder weicht dem Portal (§2.1) |
| `backend/catalog/hosts.yaml` | `www.data.gv.at` (2 Verbindungen, 1 s), `data.bev.gv.at`; keine Zeile für `data.statistik.gv.at`, `www.statistik.at`, `ec.europa.eu`, `gisco-services.ec.europa.eu` | Zeilen kommen mit den Bau-PRs (§6.4) |
| `backend/earthx/catalog/boundaries.py` | `LEVELS` nur DE, CH (Kommentar: „Austria … rest (A21f)“); `KEY_FORMS = {"DE": "ars", "CH": "bfs"}`; `DISPLAY_CLASSES = {"K1", "K2"}`; Mitglied eines ZIP nur `.gpkg` | AT: neue Ebenen und Schlüsselform; EU: Klasse K4 (§3.4) |
| `backend/earthx/processing/boundary_import.py` | nur GeoPackage; `_key_sql` und `normal_key` nur `ars`, `bfs`; `tippecanoe -Z0 -z11 --detect-shared-borders -y key -y name`; Flächenprüfung ±1 % gegen `area_km2` | Shapefile/GeoJSON lesen, zwei Schlüsselformen, Flächenprüfung für EU (§3.3) |
| `backend/earthx/catalog/migrations/055_boundary.sql` | `country IN ('DE','CH')`, `key_form IN ('ars','bfs')`, Schlüssel `^(\d{12}\|CH-[1-9]\d{0,3})$`, `set_id = lower(country) \|\| '-' \|\| level` | Migration 069 (AT), danach eine für EU (§7) |
| `backend/earthx/processing/table_keys.py` | `key_cell` wirft `ValueError("unknown country")` für jedes Land außer DE und CH | Eine Tabelle AT endet in der Probe als `crashed_ValueError` (§5) |
| `backend/earthx/processing/table_jsonstat.py` | `_FLAGS`: `u` → `limited`, `p` → `provisional`, `r` → `revised`, `e`/`s`/`f` → `estimated`; `c`, `z` ohne Wert; andere Zeichen (`d`, `b`, `n`, die neuen Codes) bleiben ohne Kennzeichen | Neue Codes (F12 = 1) und Anzeige der Kennzeichen (F14) |
| `backend/earthx/processing/table_cube.py` | JSON-stat 2.0: NUTS-Code ist Schema `EU`, Aggregate `EU…`, `EA…`, `EZ…` fallen weg; Ziffern sind Schlüssel des Landes der Quelle | Eurostat liest; H6 offen: NUTS 0–3 nebeneinander (§4.3) |
| `backend/catalog/table_recipes.yaml`, `catalog/table_recipes.py` | `recipes: []`, `RECIPES_APPLIED = False` bis A28 PR 2; Druck `v1` nur CSV und XLSX; `country` braucht einen Grenzsatz | Rezepte frühestens nach A28 PR 2 und nach den Grenzen AT (§5.3) |
| `backend/earthx/catalog/table_scope.py` | Warteschlange nur mit Ebene im Titel (deutsche Wörter der Kreise und Gemeinden) und gebautem Satz im Land der Quelle | Wörter für Bezirk, Bundesland; bei Eurostat die Ebene aus der Liste statt aus dem Titel (§2) |
| `backend/catalog/licenses/terms.yaml` | `cc-by-4.0` ist K2, Stufe `processing`; `cc-by-nc-4.0` ist K4 | AT passt; für GISCO gibt es keinen Eintrag (F3 = 1: neuer K4-Eintrag) |
| `backend/catalog/display_rules.yaml` | `paid_offer: false` | Schalter, an dem die Grenzen EU hängen (§3.4) |
| Migrationen | bis `068_account_browser_tag.sql` (Stand `main` am 25.12.2026; 067 und 068 kamen nach dem ersten Entwurf dieses Plans) | 069 ist frei; vor dem Merge gegen `main` erneut prüfen (§7) |

---

## 2. Woher die Tabellen kommen (Punkt 1)

### 2.1 Österreich (F1 = piveau-Adapter, eigene Aufgabe)

Statistik Austria veröffentlicht jede OGD-Tabelle als Dateisatz auf `data.statistik.gv.at` [S]:
`/data/<ID>.csv` (Werte), `/data/<ID>_HEADER.csv` (Spalten mit Namen und Einheiten), `/data/<ID>_C-<Klassifikation>-0.csv`
(eine Codeliste je Klassifikation), Metadaten unter `/ogd/json?dataset=<ID>`. Die Katalogseite `/web/catalog.jsp`
listet die Datensätze mit ihrer Kennung; eine dokumentierte Schnittstelle wie CKAN fehlt auf dem Portal [S]. STATcube
(REST) braucht einen Schlüssel eines Kontos und scheidet aus (`adr/0027`, ENTSCHEIDUNGEN §1).

**Befund B1 (Lauf 25.12.2026, [L]):** Der CKAN-Pfad von `data-gv-at` (`/katalog/api/3/action/package_search`) gab eine
Antwort, die kein JSON war, und 0 Einträge. data.gv.at läuft heute auf piveau (Suche `…/api/hub/search/`, Datensätze
`…/api/hub/repo/datasets/`) [S: Entwicklerprojekte berichten, dass die CKAN-Pfade HTML liefern; keine Ankündigung
gefunden]. Der Filter auf die Organisation war nicht die Ursache: Ohne JSON gibt es nichts zu filtern. Der vorhandene
CKAN-Adapter erntet data.gv.at deshalb nicht mehr; das betrifft die Quelle `data-gv-at` insgesamt, nicht nur A21f.

| Option | Harvest | Freigabe (`adr/0033`) | Takt |
|---|---|---|---|
| 1 data.gv.at über die piveau-Suche | neuer Adapter `piveau` in `adapters` (Suche mit der Facette des Herausgebers Statistik Austria, Seiten zu 100), `sources/data-gv-at.yaml` auf diese Art umgestellt; Lizenz aus der Distribution (`cc-by-4.0`, K2) | `enabled: true` und der Filter in derselben Datei | `hosts.yaml` hat `www.data.gv.at`; Spiegelung mit Verzug [S] |
| 2 fester Adapter auf das Portal | neuer Adapter `statistik-austria-ogd`: Liste aus `/web/catalog.jsp`, je Tabelle `/ogd/json`; Ottos Vorgabe nennt genau dieses Portal | eigene Quelldatei; eine geänderte Katalogseite bricht den Adapter (ohne Schnittstelle) | zwei neue Zeilen in `hosts.yaml` (§6.4) |
| 3 beide, das Portal als Liste, data.gv.at zum Abgleich | wie 2, dazu ein Zähler im Lauf | wie 2 | doppelte Last |

**Entschieden (Otto, 25.12.2026, nach dem zweiten Lauf): Option 1.** Der alte CKAN-Pfad antwortet mit HTML; die
piveau-Suche kennt 505 von 510 Tabellen der Katalogseite (99 %, [L]). Weil derselbe Adapter die ganze Quelle
`data-gv-at` repariert, ist er eine **eigene Aufgabe** (Arbeitstitel „data-gv-at auf piveau“, §8), nicht Teil von A21f:

- Inhalt: Adapter `piveau` in `adapters` (Suche, Facette, Seiten zu 100, Lizenz aus der Distribution), Umstellung von
  `sources/data-gv-at.yaml` auf diese Art, Tests mit synthetischen Antworten; Einschalten der Quelle bleibt Ottos
  Freigabe nach `adr/0033`.
- Reihenfolge: vor A21f-AT PR 2 (Tabellen). A21f-AT PR 1 (Grenzen) hängt nicht daran.
- Die 5 Tabellen, die nur das Portal kennt, bleiben vorerst außen vor; A21f-AT PR 2 zählt sie im Bericht.

In A21f-AT PR 2 nimmt die Warteschlange von A21c die Tabellen, sobald `statistics_publishers` den Namen des Herausgebers
genau trägt (die Probe zählte die Schreibweise) und `table_scope.LEVELS` die Wörter „Gemeinde“, „Bezirk“, „politischer
Bezirk“, „Bundesland“ für AT kennt.

### 2.2 Europa (F2 = 1: feste Liste)

Eurostat bietet die Statistik-API `…/eurostat/api/dissemination/statistics/1.0/data/{code}?format=JSON&lang=EN` mit
Filtern auf Dimensionen, `geoLevel` (`nuts0` … `nuts3`), `sinceTimePeriod` und `lastTimePeriod` [S]. Der Katalog liegt
als Inhaltsverzeichnis (`…/catalogue/toc/txt`, `…/toc/xml`), als `metabase.txt.gz` und als DCAT vor [S].

| Option | Harvest | Freigabe | Takt |
|---|---|---|---|
| **1 feste Liste in Git (Otto: F2 = 1)** | `backend/catalog/eurostat_tables.yaml`: Code, Ebene (`nuts2`/`nuts3`), Filter, Titel; ein kleiner Adapter macht daraus Einträge mit einer Verteilung (JSON-stat) | jede Zeile ist eine Git-Entscheidung, wie Quelle und Lizenzregel nach `adr/0033` §4 | monatliche Nachprüfung über das Datum der letzten Änderung im Inhaltsverzeichnis; ein Abruf zur Zeit, wie Eurostat empfiehlt [S] |
| 2 Katalog als Quelle | neuer Adapter für das Inhaltsverzeichnis; die Ebene steht nicht im Titel, nur in den Dimensionen (`metabase`) | Freigabe der Quelle, Einträge nach festen Regeln | ein großer Lauf je Aktualisierung (Eurostat aktualisiert zweimal täglich [S]) |
| 3 Liste jetzt, Katalog später | wie 1 | wie 1 | wie 1 |

Die Liste nennt die Ebene selbst; die Warteschlange nimmt bei Eurostat die Ebene aus dem Eintrag statt aus dem Titel
(eine Zeile in `table_scope`). Die Probe liest sechs regionale Datensätze als Beispiel (§10).

---

## 3. Grenzsätze (Punkt 2)

### 3.1 Österreich

| | Gemeinden | Bezirke | Bundesländer |
|---|---|---|---|
| Quelle [S] | `OGDEXT_GEM_1` (Gemeindegrenzen, seit 2011 je 1.1.) | `OGDEXT_POLBEZ_1` (politische Bezirke, seit 2020) | abgeleitet aus den Gemeinden (F15 = 1) |
| Abruf [S] | WFS `www.statistik.at/gs-open/GEODATA/ows`, Typen wie `STATISTIK_AUSTRIA_GEM_<JJJJMMTT>`; `SHAPE-ZIP`, GeoJSON | ebenso | — |
| Lauf 25.12.2026 [L] | Stand 2026: 2 114 Flächen, Wien in 23 Gemeindebezirken | 117 Flächen, Wien ganz und in 23 Bezirken (überlappend) | — |
| Bezugssystem [S] | EPSG:31287 (MGI / Austria Lambert) | ebenso | — |
| Schlüssel | GKZ, 5 Ziffern: Stelle 1 Bundesland, 2–3 Bezirk, 4–5 Gemeinde | 3 Ziffern | 1 Ziffer |
| Normalform (A21 §3.1) | `AT-<GKZ>`, etwa `AT-61213` | `AT-612` | `AT-6` |
| Sätze | `at-municipality`, `at-municipality_wien_whole` | `at-district`, `at-district_wien_split` | `at-state` |

- **Wien in den gelieferten Sätzen (B3, B6, [L]):** Die Gemeinden 2026 (2 114 Flächen) führen Wien in den 23
  Gemeindebezirken `90101`–`92301`, ohne `90001`. Der Bezirkssatz 2026 (117 Flächen) enthält **Wien ganz (`900`) und
  die 23 Wiener Bezirke zugleich**; die Flächen überlappen (94 Bezirke einschließlich `900` plus 23 = 117).
- **Regel: Ein Grenzsatz enthält nie überlappende Flächen (B6, Otto 25.12.2026).** Der Grenzbau prüft das vor
  `tippecanoe`: Die Summe der Einzelflächen weicht von der Fläche ihrer Vereinigung um höchstens 0,1 % ab, sonst bricht
  der Bau mit `overlapping_areas` ab. Die vorhandene Prüfung der Gesamtfläche (±1 %) reicht dafür nicht: Wien hat
  415 km² [S], das sind 0,49 % von Österreich, und fiele durch. Die Prüfung gilt für alle Sätze, auch DE, CH und NUTS.
- **Zwei Varianten je Ebene für Wien (F6 = 1, B6) [A]:**

  | Satz | Variante | Wien | woher |
  |---|---|---|---|
  | `at-municipality` | in Bezirken | `90101`–`92301` | geliefert |
  | `at-municipality_wien_whole` | ganz | `90001` | abgeleitet: Vereinigung der 23 Gemeindebezirke |
  | `at-district` | ganz | `900` | geliefert, ohne `901`–`923` |
  | `at-district_wien_split` | in Bezirken | `901`–`923` | geliefert, ohne `900` |
  | `at-state` | — | `9` | abgeleitet: Vereinigung der Gemeinden nach der ersten Ziffer (F15 = 1) |

  Die Codes der Wiener Bezirke im Bezirkssatz (`901`–`923`) sind aus der Form der GKZ abgeleitet [A]; der Bau prüft
  sie und bricht ab, wenn eine Auswahl nicht genau 23 Flächen trifft. Je Tabelle wählt die Zuordnung die Variante mit
  den meisten Treffern (§4.1). Im Grenzbau, vor `tippecanoe`, mit der SQLite-Mundart von `ogr2ogr`: Auswahl nach
  Schlüssel (`where`) für die Bezirke, `ST_Union` gruppiert nach dem Präfix der GKZ für die abgeleiteten Sätze.
  Abgeleitet wird nur Geometrie; Werte werden nie umgerechnet (A21 F3). Jeder Satz trägt Stand, Lizenz und Vermerk des
  gelieferten. In `boundaries.yaml` stehen die Varianten als eigene Sätze mit `from: <satz>` und einer Regel
  (`select`, `merge` oder `dissolve_prefix`); der Lader prüft, dass die Quelle im selben Eintrag steht.
- **Stand:** der Gebietsstand am 1.1. im Namen des Typs; nur der neueste (F7 = 1). Ältere Stände (2014 vor der Reform
  der Steiermark, 2016 vor dem Ende des Bezirks Wien-Umgebung) folgen mit A21e.
- **Format für den Kern:** Der Kern liest heute GeoPackage. `ogr2ogr` liest ein `SHAPE-ZIP` über `/vsizip/` genauso;
  der Lader nimmt dann `.shp` als Mitglied. Alternativ GeoJSON des WFS. Die Probe zählt die Formate.
- **Generalisierung (festgelegt) [A]:** Keine eigene Vorgeneralisierung der Quelle. Der Grenzbau rechnet die Fläche je
  Gebiet vor jeder Vereinfachung in EPSG:3035 (A21 §4.3), bildet die abgeleiteten Sätze aus den ungekürzten Flächen
  (dann sind die gemeinsamen Kanten von Gemeinde und Land dieselben) und überlässt die Vereinfachung je Zoom
  `tippecanoe` mit `--detect-shared-borders`, z0 bis z11, wie bei VG250 in A21a. Schranke: größte Kachel unter 500 KB.
  Liegt sie darüber, folgt als erstes `ST_CoverageSimplify` vor `tippecanoe` (der Rückfall aus A21 §4.3), nicht ein
  gröberer Zoom. Die Stützpunkte aus dem Lauf (§10) sind der erste Hinweis; gemessen wird im Probelauf des Grenzbaus.
- **Fläche:** Österreich 83 879 km² [S]; die Prüfung ±1 % bleibt, für abgeleitete Sätze ebenso.
- **Vermerk (F4, F5 für AT, Otto 25.12.2026) [O]:** Pflichtwortlaut der Namensnennung „Datenquelle: Statistik Austria
  — data.statistik.gv.at“. In der Karte steht er englisch mit Kennzeichnung der Änderung, in der Doku deutsch und
  unverändert (§6.3, Vorlage in `terms.yaml`). Für die Grenzsätze `at-*` steht derselbe Wortlaut als `attribution` in
  `boundaries.yaml`, mit `(data modified)`, weil die Kacheln vereinfacht sind; `attribution_links:
  {"Statistik Austria": "https://www.statistik.at", "data.statistik.gv.at": "https://data.statistik.gv.at"}`.

### 3.2 Europa

| | NUTS 2021 | NUTS 2024 |
|---|---|---|
| Rechtsgrundlage [S] | Verordnung (EU) 2019/1755 (gilt für Bezugszeiträume 2021–2023) | Delegierte Verordnung (EU) 2023/674 (ab 1.1.2024) |
| Datei [S] | `gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_01M_2021_4326_LEVL_<0–3>.geojson`; auch GeoPackage, SHP, TopoJSON, ZIP unter `/download/`; Liste `nuts-2021-files.json` | `…/NUTS_RG_01M_2024_4326_LEVL_<0–3>.geojson`, Liste `nuts-2024-files.json` |
| Maßstab (F9 = 1) | `01M` (1:1 Mio.); `03M` nur, wenn die größte Kachel über 500 KB liegt; `10M`, `20M`, `60M` erlaubt, nicht vorgesehen | ebenso |
| Felder [S] | `NUTS_ID`, `LEVL_CODE`, `CNTR_CODE`, `NAME_LATN`, `NUTS_NAME`, `MOUNT_TYPE`, `COAST_TYPE` | ebenso |
| Schlüssel | `NUTS_ID` unverändert (`AT130`), Schlüsselform `nuts` | ebenso |
| Sätze (F8 = 1) | `eu-nuts0` … `eu-nuts3`, Stand `2021-01-01` | dieselben Sätze, Stand `2024-01-01` |

- **Ländergebiet (F10 = 1):** alle Länder der Datei: EU, EFTA, Beitritts- und Kandidatenländer, 2021 auch das
  Vereinigte Königreich [S]. **Ausnahme von Eurostat [O]:** Daten zu Ländern außerhalb von EU, EFTA, Beitritts- und
  Kandidatenländern und Daten aus anderen Quellen sind von der kommerziellen Weiterverwendung ausgenommen (§6.3). Für die
  Anzeige ändert das nichts, weil jede Karte auf NUTS ohnehin NC ist (§3.4). Es gilt aber für jeden späteren Export
  und für eine Lizenz von EuroGeographics: Ein Wert eines solchen Landes bliebe dann NC. `eurostat_tables.yaml` nimmt
  keinen Datensatz auf, dessen Werte laut Metadaten aus einer anderen Quelle stammen, bis Otto ihn einstuft.
- **Fläche:** Ein Satz über viele Länder hat keine feste Landesfläche. Vorschlag [A]: Die Prüfung vergleicht die Summe
  jeder Ebene mit der Summe von `eu-nuts0` desselben Stands (±1 %), statt mit `area_km2`; `area_km2` steht trotzdem in
  `boundaries.yaml` als Summe der Ebene 0 aus dem ersten Lauf.
- **Ausschluss:** Der Lader nimmt aus GISCO nur Dateien `NUTS_RG_(01M|03M|10M|20M|60M)_…`; LAU, `100K` und
  nicht generalisierte Dateien lehnt er ab (Test).
- **Vermerk:** siehe §3.4.

### 3.3 Kachelgröße: gemessen wie in A21a

Zahlen gibt dieser Plan keine an. Gemessen wird mit dem Probelauf des Grenzbaus,
`python -m earthx.jobs.boundaries --trial <stand> --source <id> --out <dir>` (A21a §15), im ersten PR jeder Aufgabe,
mit denselben Flags von `tippecanoe` (z0–z11, gemeinsame Grenzen, nur `key` und `name`) und denselben Schranken:
größte Kachel unter 500 KB, jede Kachel dekodierbar, Zahl der Gebiete wie in der Quelle. Vergleich A21a
(Deutschland, VG250): Gemeinden 10 949, größte Kachel 438 KB, Archiv 67,4 MB, 119 s, Spitze 349 MB. Der Prüfblock
`a21f-probe` gibt vorher Flächen, Bytes und Stützpunkte je Satz aus (§10); das ist ein Hinweis, keine Kachelgröße.

### 3.4 Wo „nicht kommerziell“ greift (GISCO; F3 = 1)

**Entschieden (Otto, 25.12.2026):** GISCO-NUTS bekommt einen Lizenzeintrag „nicht kommerziell“ (Klasse K4) mit
`paid_offer` über die vorhandene Logik (KLAERUNGEN B11, Nachtrag 29.11.2026). **Folge:** Eine Choroplethenkarte auf
NUTS gilt als NC, auch wenn die Tabelle CC BY 4.0 trägt; es zählt die restriktivste Lizenz (`adr/0039` §10.1). Sie
gehört zum Gratis-Tier. Ein kostenpflichtiges Angebot (`paid_offer: true`) nimmt sie ganz von der Karte, bis eine
Lizenz von EuroGeographics vorliegt. Österreich (Grenzen und Tabellen von Statistik Austria, CC BY 4.0) und Deutschland
(VG250, dl-de/by-2.0) sind nicht betroffen.

| Ort | heute [P] | mit A21f-EU |
|---|---|---|
| `backend/catalog/licenses/terms.yaml` | kein Eintrag für GISCO | Eintrag für die Bedingungen von GISCO/EuroGeographics, Klasse K4 (Otto) |
| `backend/earthx/catalog/boundaries.py` (Lader) | `DISPLAY_CLASSES = {"K1", "K2"}`; jeder andere Satz bricht `catalog-load` ab | K4 zulässig für Grenzen; bei `paid_offer: true` lädt der Satz, steht aber nicht zur Anzeige (Status, kein Abbruch) |
| `backend/earthx/catalog/display.py` und Prüfung des Blocks | „Ein Block ist nur zulässig, wenn auch die Lizenz des Grenzsatzes die Anzeige erlaubt“ (A21 §7) | Klasse des Blocks = die restriktivere von Tabelle und Grenzsatz: eine Tabelle CC BY über NUTS ist K4 und bekommt bei `paid_offer` den Grund `licence_switch` |
| Kachelroute der Grenzen (A21d) | noch nicht gebaut | liefert `reference/boundaries/eu-*` nur, solange `paid_offer` aus ist; kein Download der Grenzen, kein Export der Werte bei K4 (A21 §7) |
| Oberfläche (A21d) | — | Vermerk in der Zuordnung der Karte, solange eine NUTS-Ebene sichtbar ist; Wörter verlinkt über `attribution_links`; Englisch (F5 = 1), voller Wortlaut (F16 = 1) |

Eine Lizenz von EuroGeographics wäre ein eigener Eintrag in `terms.yaml` und Ottos Entscheidung.

---

## 4. Zuordnung Tabelle → Grenzsatz (Punkt 3)

Die Prüfung nach dem Grenzsatz bleibt unverändert: Anteil der Zeilen mit Schlüssel im Satz, Wahl des Stands mit der
besten Übereinstimmung, nie umgerechnet (A21 §3, F3; A21c F43).

### 4.1 Österreich

- **Schlüsselspalte:** Die Spalte der Gebiete ist eine Klassifikation `C-…-0`; ihre Codes tragen ein Präfix vor der
  GKZ, etwa `GRGEMAKT-61213` mit dem Namen „Gröbming <61213>“ in der Codeliste [S]. Alle 12 Tabellen des zweiten Laufs
  haben diese Form [L]. Die Leserregel (§5.2) erkennt die Spalte an ihren Werten, nicht am Namen: Eine Spalte
  `C-GEMOKZ-0` kann Bezirksnummern tragen [S].
- **Welche Codelisten Gebiete sind (F11 = 1) [A]:** Eine Klassifikation ist eine Gebietsspalte, wenn mindestens 90 %
  ihrer Codes nach dem Präfix genau 1, 3 oder 5 Ziffern tragen und die erste Ziffer 1–9 ist:

  | Ziffern | Ebene | Normalform | Satz |
  |---|---|---|---|
  | 1 | Bundesland | `AT-6` | `at-state` |
  | 3 | politischer Bezirk | `AT-612` | `at-district`, `at-district_wien_split` |
  | 5 | Gemeinde | `AT-61213` | `at-municipality`, `at-municipality_wien_whole` |

  - Mischt eine Spalte die Längen 1, 3 und 5 (Land, Bezirke und Gemeinden in einer Tabelle), trennt der Import die
    Zeilen nach der Länge, je Ebene ein Block, wie die Ebenen von NUTS (§4.2).
  - `0` (Österreich) und Codes mit Buchstaben statt Ziffern (Summen, „Unbekannt“) sind Aggregate und fallen weg wie bei
    A21b.
  - **4 und 6 Ziffern sind keine Gebiete.** Vier Ziffern sind in den OGD-Tabellen vermutlich Postleitzahlen oder Codes
    anderer Systematiken, sechs und mehr etwa Ortschaften oder Zählsprengel [S, A]; für keine gibt es einen Grenzsatz.
    Eine Spalte mit überwiegend solchen Codes ist keine Gebietsspalte; die Tabelle bekommt den Grund `no_area_column`
    (oder `no_boundary_set`, wenn die Spalte im Namen auf Gebiete deutet) und wird nicht gezeigt. Einzelne Codes mit 4
    oder 6 Ziffern in einer Gebietsspalte zählen als Nicht-Treffer, nie gekürzt oder aufgefüllt.
  - Eine Tabelle mit zwei Gebietsspalten (etwa Wohn- und Arbeitsgemeinde) ist ein Fall für ein A28-Rezept (§5.3).
- **Gebietsstand:** Der Name der Klassifikation nennt oft „aktuell“ oder ein Jahr; maßgeblich ist die Übereinstimmung
  mit den gebauten Ständen. Ohne gebauten älteren Stand bleibt eine Tabelle vor 2015 für die Steiermark mit
  Nicht-Treffern stehen und wird nicht gezeigt.
- **Steiermark 2015:** 542 Gemeinden wurden zum 1.1.2015 zu 287 [S]. Weitere Änderungen 2020 und 2025 [S]; Bezirk
  Wien-Umgebung aufgelöst zum 1.1.2017 [S]. Eine maschinenlesbare Umschlüsselung fand die Suche nicht; sie wäre auch
  nicht nötig, weil nie umgerechnet wird. Ältere Stände: A21e (F7).
- **Wien (F6 = 1, B6):** Gemeinde `90001` oder Gemeindebezirke `90101`–`92301`, Bezirk `900` oder `901`–`923`,
  Bundesland `9`. Je Ebene gibt es beide Varianten (§3.1); je Tabelle wählt die Zuordnung die mit den meisten Treffern,
  bei Gleichstand die geteilte. Die Prüfung nach dem Grenzsatz bleibt unverändert.

### 4.2 Europa

- **Schlüsselspalte:** die Dimension `geo` (Rolle `geo` in JSON-stat); Codes nach dem NUTS-Muster von A21b,
  Aggregate fallen weg.
- **NUTS-Fassung:** JSON-stat nennt keine Fassung [S]. **Befund B4 [L]:** Die Tabellen von Eurostat mischen Codes von
  2021 und 2024, auch in einer Tabelle. Eine Fassung je Tabelle ließe die Zeilen der anderen Fassung als Nicht-Treffer
  liegen. **Entschieden (F13 = 1):** je Zeitpunkt nach der Verordnung, NUTS 2021 für Bezugszeiträume 2021 bis 2023,
  NUTS 2024 ab 1.1.2024 [S]; mischt ein Zeitpunkt selbst, die Fassung mit den meisten Treffern für diesen Zeitpunkt.
  Ein Block trägt damit je Zeitpunkt seinen Satz; die Prüfung nach dem Grenzsatz läuft je Zeitpunkt, unverändert.
  Tabellen mit Codes von 2016 bleiben ohne Satz, bis A21e ältere Fassungen baut (F8 = 1: 2021 und 2024).
- **NUTS 0–3 in einer Tabelle (H6 aus A21b):** Die Zeilen werden nach der Länge des Codes getrennt; je Ebene ein Block
  mit seinem Satz. Ohne Trennung fände eine Tabelle mit allen Ebenen nie genug Treffer in einem Satz.
- **Warteschlange:** Ebene aus der Liste (§2.2), nicht aus dem Titel.

---

## 5. Leser (Punkt 4)

### 5.1 Was die Leser von A21b schon können [P]

| Leser | Österreich | Eurostat |
|---|---|---|
| CSV (`table_csv`) | Semikolon, Dezimalkomma, UTF-8 liest er; die Schlüssel scheitern: `key_cell` wirft für AT `ValueError` | — |
| XLSX, PX | nicht nötig | nicht nötig |
| JSON-stat (`table_jsonstat` über `table_cube`) | — | Version 2.0, Klasse `dataset`, `geo` als Gebiet, Werte als Liste oder dünn als Objekt, Zeichen aus `status` (A21b: `c` vertraulich, `z` nicht anwendbar, `u/p/r/e/s/f`) |

### 5.2 Was fehlt

1. **Leserregel „OGD-Form“ (A21f-AT PR 2, F11 = 1):** eine Regel für alle OGD-Tabellen; erkennt die Datei von
   Statistik Austria an den Spalten `C-…` und `F-…` (wie die GENESIS-Regel an ihrem Kopf), nimmt als Gebiet die
   Klassifikation mit GKZ-Codes nach §4.1 (1, 3 oder 5 Ziffern; 4 und 6 sind keine Gebiete), als Messgrößen die
   `F-…`-Spalten und als Zeit eine Klassifikation mit Jahreszahlen. Namen und Einheiten der Messgrößen stehen nur in
   `_HEADER.csv`: Der Import liest diese zweite kleine Datei mit (eine Anfrage mehr je Tabelle, gleicher Takt).
2. **Schema AT in `table_keys`:** GKZ mit 1, 3 oder 5 Ziffern, mit oder ohne Präfix `<BUCHSTABEN>-`, normiert zu
   `AT-<GKZ>`; ohne diese Zeile gibt es kein AT. Tests mit synthetischen Codes `ZZ…`.
3. **Zeichen von Eurostat (F12 = 1):** Seit dem 27.1.2025 nutzt Eurostat geänderte Kennzeichen (etwa `z` → `m`,
   `s` → `i`, `c` → `C`, getrennt in `OBS_FLAG` und `CONF_STATUS`) [S]. Der Leser liest alte und neue Codes; `d`
   (Definition weicht ab), `b` (Bruch der Reihe) und `n` (nicht signifikant) bekommen ein Kennzeichen, statt wie heute
   ohne zu bleiben [P, `table_jsonstat._FLAGS`]. Der Lauf zählte `p`, `e`, `u` und `d` in den Zellen (B5). Anzeige
   (F14 = 1, mit A21d): Fläche normal eingefärbt; im Inspector das Kennzeichen als Wort hinter dem Wert
   („provisional“, „estimated“, „low reliability“, „definition differs“), bei `p` mit dem Warndreieck (`Tip`, Ton
   `warn`) wie in `adr/0038`; in der Legende keine Klasse, nur die Zeile „Some values are flagged“, solange eine
   sichtbare Fläche ein Kennzeichen trägt.
4. **Mehrere Ebenen in einem Würfel** (§4.2): Trennung nach Ebene im Import, nicht im Leser.

### 5.3 Wo A28-Rezepte reichen

Ein Rezept beschreibt die Gestalt einer Datei (Kopfzeilen, Zeitspalten, Abschnitte), nie Schlüssel, Namen, Einheiten
oder das Dezimalzeichen (A28). Für die OGD-Form reicht das nicht, weil der Schlüssel im Präfix steckt und alle
OGD-Tabellen dieselbe Form haben: eine Regel statt Hunderter Rezepte (F11). Rezepte bleiben für Ausnahmen, etwa eine
Tabelle mit zwei Gebietsklassifikationen, und gehen erst nach A28 PR 2 (`RECIPES_APPLIED`) und nach dem Satz
`at-*` (Rezepte brauchen ein Land mit Grenzsatz). JSON-stat braucht keine Rezepte (Druck `v1` deckt es auch nicht ab).

**Neue Bibliotheken:** keine. CSV und JSON mit der Standardbibliothek, XML der WFS-Antwort mit `defusedxml` (schon im
Projekt), Geometrie mit `ogr2ogr` und `tippecanoe` im Worker.

---

## 6. Limits, robots.txt, Lizenztexte (Punkt 5)

### 6.1 Statistik Austria [S]

- **OGD-Portal:** keine dokumentierten Limits. STATcube: 100 Tabellenabfragen je Stunde, REST nur mit Schlüssel eines
  Kontos (scheidet aus).
- **Wartung:** Das Portal antwortet bei Wartung mit einer HTML-Seite und Status 200 [S]; der Leser lehnt sie als
  `not_a_table` ab, die Probe zählt sie als `unreadable`.
- **robots.txt:** nicht gelesen (Zugang fehlt). Die Probe meldet je Host, ob robots.txt etwas verbietet oder einen
  Crawl-delay verlangt.
- **Quellen:** https://data.statistik.gv.at/web/?page=terms (Nutzungsbedingungen, CC BY 4.0 mit kommerzieller Nutzung),
  https://data.statistik.gv.at/web/catalog.jsp, https://www.statistik.at/gs-open/GEODATA/ows (WFS),
  https://www.data.gv.at/katalog/api/3/action (CKAN).

### 6.2 Eurostat und GISCO [S]

- **Statistik-API:** synchrone Antwort bis 500 000 Zellen, darüber asynchron (Status 413 `ASYNCHRONOUS_RESPONSE`, später
  dieselbe Adresse erneut); Eurostat empfiehlt einen Abruf zur Zeit, keine parallelen Anfragen; kein Konto. Die Liste
  (§2.2) filtert mit `geoLevel` und `lastTimePeriod`, damit jede Tabelle synchron bleibt; der Import lehnt eine
  asynchrone Antwort als `too_large` ab und fragt nicht nach.
- **GISCO:** statische Dateien, keine Limits dokumentiert.
- **robots.txt:** nicht gelesen (Zugang fehlt); die Probe meldet es.
- **Quellen:** https://wikis.ec.europa.eu/display/EUROSTATHELP/API+Statistics+-+data+query,
  https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/territorial-units-statistics,
  https://gisco-services.ec.europa.eu/distribution/v2/nuts/nuts-2024-files.html, https://ec.europa.eu/eurostat/web/nuts/history.

### 6.3 Regeln zur Weiterverwendung (F4 = 1, eingeschränkt)

Ottos Planungs-Chat hat die Texte zu Eurostat und GISCO an den offiziellen Seiten gelesen (Suche, 25.12.2026), Otto die
Nutzungsbedingungen von Statistik Austria; diese Sitzung erreicht keine der Seiten.

| Text | Inhalt | Beleg |
|---|---|---|
| Eurostat, Copyright notice und Copyright/licence policy | Weiterverwendung kommerziell und nicht kommerziell mit Quellenangabe; Änderungen sind zu kennzeichnen. Ausgenommen von der kommerziellen Weiterverwendung sind unter anderem Daten zu Ländern außerhalb von EU, EFTA, Beitritts- und Kandidatenländern sowie Daten aus anderen Quellen. | [O] https://ec.europa.eu/eurostat/help/copyright-notice, https://ec.europa.eu/eurostat/statistics-explained/index.php/Copyright/licence_policy |
| GISCO, statistische Einheiten | Nicht ausschließliches, nicht übertragbares Recht zur Nutzung und Bearbeitung, nicht kommerziell; der Vermerk steht sichtbar auf jeder elektronischen Veröffentlichung. Es gelten die Lizenzbedingungen von EuroGeographics (eine Kopie liegt bei der EEA): Generalisierung 1:1 Mio. oder gröber; für den Vermerk auf Webkarten offenbar eine Längengrenze (nicht vollständig gelesen, F16). | [O] https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units |
| GISCO, Vermerk (Wortlaut) | „© EuroGeographics for the administrative boundaries“ in Legende und Einleitung; Deutsch „© EuroGeographics bezüglich der Verwaltungsgrenzen“; in der Sprache der Veröffentlichung | [S] https://ec.europa.eu/eurostat/web/gisco/geodata/administrative-units |
| Statistik Austria, Nutzungsbedingungen | CC BY 4.0 ohne Zusätze, die etwas verbieten. Pflichtwortlaut der Namensnennung: „Datenquelle: Statistik Austria — data.statistik.gv.at“. Netiquette: Statistik Austria bittet um Information über Anwendungen (Adresse auf der Seite), ohne Bedingung; dafür wird nichts gebaut. | [O] Otto, 25.12.2026, https://data.statistik.gv.at/web/?page=terms |

**Vorlage für Statistik Austria in `terms.yaml` (F5 für AT, Otto 25.12.2026):** ein Eintrag
`cc-by-4.0-statistik-austria`, Klasse und Flags wie `cc-by-4.0` (K2, keine neue Einstufung), mit

```yaml
    attribution_modified: "Data source: Statistik Austria — data.statistik.gv.at (data modified)"
    attribution_unmodified: "Data source: Statistik Austria — data.statistik.gv.at"
```

Die Karte zeigt immer `attribution_modified` (Klassen sind eine Bearbeitung). Der deutsche Pflichtwortlaut steht
unverändert in einem Kommentar des Eintrags und in der Doku. Weil `terms.yaml` Lizenzen nach ihrem Text erkennt und
Statistik Austria denselben Text wie alle anderen CC-BY-Quellen trägt, ordnet die Quelldatei von A21f-AT (`sources/…`,
nach F1 `data-gv-at`) ihren Einträgen diesen Eintrag fest zu, statt ihn über `matches` zu finden [A]; ein Test hält Klasse und Flags gleich
denen von `cc-by-4.0`.

**Folgen für den Bau:** Die Kennzeichnung von Änderungen gilt für jede Karte nach Eurostat: Die Karte zeigt Werte in
Klassen, also bearbeitet. Der Vermerk der Tabellen lautet daher wie bei VG250 mit „(modified)“ (`attribution_modified`
von `cc-by-4.0` in `terms.yaml`). Bis die Längengrenze für den Vermerk auf Webkarten in der Lizenz von EuroGeographics
gelesen ist, gilt der volle englische Wortlaut (F16 = 1). Diese Sitzung erreicht die Kopie bei der EEA nicht (`eea.europa.eu` steht nicht
in ihrer Netzliste).

### 6.4 Takt in `hosts.yaml` (mit den Bau-PRs, Werte nach der Probe) [A]

| Host | Verbindungen | Abstand | Grund |
|---|---|---|---|
| `data.statistik.gv.at` | 1 | 2 s | drei Dateien je Tabelle (Werte, Kopf, Codeliste beim Probelauf) |
| `www.statistik.at` | 1 | 2 s | WFS, wenige große Antworten |
| `ec.europa.eu` | 1 | 2 s | „ein Abruf zur Zeit“ [S] |
| `gisco-services.ec.europa.eu` | 1 | 1 s | statische Dateien |

Der Crawl-delay einer robots.txt gilt zusätzlich, für Tabellen bis 30 s (A21c F44), die Tabelle wartet höchstens 45 s
auf ihren Zug (B4). Kein Host wird umgangen; ein Verbot in robots.txt hält die Tabelle an.

---

## 7. Migrationen (Punkt 7)

- **069 (A21f-AT PR 1):** `earthx_boundary_set.country` nimmt `AT`, `key_form` nimmt `gkz`, `member` nimmt `.shp`
  (falls PR 1 `SHAPE-ZIP` liest), `earthx_boundary_key.key` nimmt `AT-([1-9]|[1-9]\d{2}|[1-9]\d{4})` (1, 3 oder 5
  Ziffern). Neu ist die Spalte `variant` (`NULL` oder `^[a-z_]{2,16}$`) für die Varianten von Wien (§3.1); die Regel
  `set_id = lower(country) || '-' || level` aus 055 wird zu `… || coalesce('_' || variant, '')`, das Muster von
  `set_id` passt schon (`^[a-z]{2}-[a-z_]{2,32}$`). Vor dem Merge gegen `main` prüfen, ob 069 noch frei ist; sonst die
  nächste freie Nummer.
- **Nächste freie Nummer (A21f-EU PR 1):** `country` nimmt `EU`, `key_form` nimmt `nuts`, `key` nimmt
  `[A-Z]{2}[0-9A-Z]{0,3}`; `set_id = lower(country) || '-' || level` passt schon (`eu-nuts3`).
- Tabellen brauchen keine Migration, solange `earthx_table_import` (061) und `table_print` (066) die Länder nicht
  einschränken; das prüft PR 2 jeder Aufgabe.

---

## 8. Schnitt in Aufgaben und PRs (Punkt 6)

A21f-AT und A21f-EU sind eigene Aufgaben mit je höchstens zwei PRs. Davor steht als eigene Aufgabe „data-gv-at auf
piveau“ (F1, §2.1) mit einem PR; sie ist Voraussetzung nur für A21f-AT PR 2.

| Aufgabe | PR | Inhalt | Prüfblock |
|---|---|---|---|
| data-gv-at auf piveau (eigene Aufgabe) | 1 | Adapter `piveau` in `adapters`, `sources/data-gv-at.yaml` umgestellt, Tests mit synthetischen Antworten; Einschalten nach `adr/0033` durch Otto | Harvest-Probe der Quelle (Zahl der Einträge, Formate, Lizenzen) |
| A21f-AT | 1 Grenzen | `boundaries.yaml` Eintrag von Statistik Austria (Stand 1.1. des neuesten Jahres) mit fünf Sätzen: gelieferte, ausgewählte und abgeleitete (Wien in zwei Varianten je Ebene, Länder; §3.1, F6, F15); Prüfung gegen überlappende Flächen für alle Sätze (B6); `LEVELS["AT"]`, Schlüsselform `gkz`; Einlesen `SHAPE-ZIP` oder GeoJSON; Vereinigung im Grenzbau; Migration 069; `hosts.yaml` `www.statistik.at`; Vermerk | `a21f-grenzen-at` (Probelauf des Grenzbaus, Kachelgröße gemessen) |
| A21f-AT | 2 Tabellen | nach „data-gv-at auf piveau“: Lizenzeintrag `cc-by-4.0-statistik-austria` (§6.3), `statistics_publishers`, Wörter der Ebenen AT, Leserregel OGD-Form mit Gebietscodes 1/3/5 (§4.1), Schema AT, Kopfdatei im Import; `hosts.yaml` `data.statistik.gv.at` | `a21f-probe` erneut, dann Import |
| A21f-EU | 1 Grenzen | Lizenzeintrag K4 (F3 = 1), Lader mit K4 und `paid_offer`, Schlüsselform `nuts`, Sätze `eu-nuts0`–`eu-nuts3` für 2021 und 2024, Prüfung der Flächen über Ebene 0, Maßstabsfilter, Migration; `hosts.yaml` GISCO | `a21f-grenzen-eu` |
| A21f-EU | 2 Tabellen | `eurostat_tables.yaml` und Adapter, Ebene aus der Liste, Trennung der Ebenen, Wahl der NUTS-Fassung (F13), alte und neue Zeichen (F12 = 1) mit ihrer Anzeige (F14, mit A21d); `hosts.yaml` `ec.europa.eu` | `a21f-probe` erneut, dann Import |

**Abhängigkeiten:**

- **A21d** (Karte, Route `/listed/{id}/table`, Legende, Vermerk in der Zuordnung): Ohne A21d sieht niemand die Blöcke;
  Bau, Import und Prüfung von A21f laufen ohne. Die Stellen von §3.4 in Kachelroute und Oberfläche baut A21d; A21f-EU
  schreibt nur die Daten (Klasse, Vermerk), die A21d liest.
- **A21e** (ältere Stände, Serien): Steiermark vor 2015, Wien-Umgebung vor 2017 und NUTS 2016 kommen mit A21e. A21f
  baut nur die Stände von §3.
- **A28 PR 2:** Rezepte nur für Ausnahmen, nicht für die OGD-Form.

---

## 9. Risiken

- data.gv.at spiegelt das Portal mit Verzug oder verliert Tabellen (heute 5 von 510 nur im Portal, [L]); der Bericht
  von A21f-AT PR 2 zählt die Lücke. Wächst sie, ist ein Adapter auf das Portal die Ausweichlösung (F1 Option 2), als
  neue Frage an Otto.
- Ein Grenzsatz eines anderen Landes enthält ebenfalls überlappende Flächen; die neue Prüfung (§3.1) bricht dann dessen
  Bau ab. Für VG250 und swissBOUNDARIES3D erwartet keine, der Probelauf des Grenzbaus zeigt es.
- Der WFS liefert die Gemeinden nicht generalisiert und zu groß für `MAX_BYTES` der Probe (128 MB); dann zeigt die Probe
  `too_large`, und PR 1 nimmt die Dateien der OGD-Datensätze statt des WFS.
- Die Gemeinden AT (rund 2 100 [S]) sind weit weniger als in Deutschland; bei NUTS 3 mit 1:1 Mio. und
  den Inseln Frankreichs ist sie offen. Der Probelauf misst; über 500 KB heißt `03M`.
- Die Bedingungen von GISCO ändern sich mit einer neuen NUTS-Fassung („specific download provisions“); der Lader hängt
  an der Datei, nicht an der Fassung.

---

## 10. Prüfblock `a21f-probe`

Zwei Stufen in einem Container des Workers (`docker compose run --rm --no-deps`, mit `--build`, damit das Werkzeug im
Bild ist). **Kein Import:** Stufe 2 liest Tabellen mit den Lesern und schreibt nichts in Datenbank oder Objektspeicher
(`--no-boundaries`, ohne Datenbank); deshalb beginnt der Block ohne den Hinweis zum Anhalten des Workers.

1. **Stufe 1** `python -m earthx.discovery.statistics_probe` zählt über `gateway` (Weg der Anzeige-Probe: eine
   Verbindung je Host, mindestens 1 s, Takt aus `hosts.yaml`, robots.txt gilt, höchstens 10 min):
   - **AT Tabellen, drei Kataloge nebeneinander (B1):** der CKAN-Pfad von `data-gv-at` (eine Seite, nur zur Form der
     Antwort), die piveau-Suche von data.gv.at (erst die Facetten, dann je Seite 100 Einträge mit der Facette des
     Herausgebers Statistik Austria, höchstens 20 Seiten; ohne Facette eine Textsuche, gefiltert auf den Herausgeber) und
     die Katalogseite des Portals. Je Katalog Einträge, Formate, Hosts, Herausgeber, Zahl der OGD-Tabellen, dazu die
     Überschneidung (`both`, `catalogue_only`, `portal_only`). Für 12 zufällige Tabellen aus allen dreien (fester Seed)
     die Felder der Metadaten, Klassifikations- und Wertespalten des Kopfs und je Codeliste die Zahl der Codes, Präfix
     und Stellen der Nummer (`digits_5` heißt Gemeinden).
   - **AT Grenzen:** Typen des WFS nach Familie mit Zahl, erstem und letztem Stand; Formate; für den neuesten Stand der
     Gemeinden, Bezirke und Bundesländer Flächen, Felder, Stellen und erste Ziffer der Zahlenfelder, Wien (Flächen mit
     erster Ziffer 9; ob `90001`, `900` oder `9` vorkommt), KB und Stützpunkte (B3).
   - **EU Grenzen:** Dateilisten 2021 und 2024 nach Art, Maßstab, Bezugssystem, Ebene und Format; je Fassung und Ebene
     (1:1 Mio.) Flächen, Länder, KB, Stützpunkte, Felder.
   - **EU Tabellen:** Inhaltsverzeichnis nach Typ; sechs Datensätze (`demo_r_pjanaggr3`, `demo_r_d3dens`,
     `nama_10r_3gdp`, `demo_r_gind3`, `lfst_r_lfu3rt`, `demo_r_mlifexp`, in der Ausgabe Nummer 1–6) mit Version,
     Dimensionen, Zellen, Werten, KB, Zeichen, Codes von `geo` nach Ebene und NUTS-Fassung.
   - Je Teil die Antworten nach Code (`ok`, `status_<n>`, `robots`, `host_resting`, `address_busy`, `too_large`,
     `unreadable`, `deadline`), die Form jeder Antwort mit Status 200 (`json`, `html`, `xml`, `text`, `empty`) und je
     Host Ruhe oder Verbot mit Grund.
   - **Bei `address_busy` (B2)** hat das `gateway` die Anfrage nicht gesendet, weil der Zug der Adresse mehr als eine
     Minute entfernt ist. Die Probe wartet dann 15, 30, 60 und 60 s und fragt erneut, solange die Frist reicht
     (`address_busy_wait`, Sekunden in „Gewartet bei address_busy“); erst danach zählt die Anfrage als `address_busy`.
     Der Takt bleibt der des `gateway`; gewartet wird, nicht umgangen.
2. **Stufe 2** `python -m earthx.jobs.table_harvest_trial --no-boundaries` (A21c, unverändert) liest die 12 Tabellen
   AT und die gelesenen Tabellen EU je in einem Kind: Format, Form, Schema, Schlüsselform, Gebiete, Zellen, Zeit,
   Speicher, oder den Grund der Ablehnung. Erwartet für AT heute `crashed_ValueError` (§5.1).

Ausgegeben werden nur Zahlen und Kategorien: keine Adresse, kein Datensatzcode, keine ID, kein Schlüssel, kein
Gebietsname, kein Hash, keine signierte URL, kein Rohlog von curl; die Zeilen des `gateway` filtert der Block. Die
Entwürfe mit Adressen bleiben in `/tmp` des Containers (nur für den Besitzer lesbar) und löscht Stufe 2 nach dem Lesen.
Die Ausgaben gehen an Otto, nie ins Repo. Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 619 -Name a21f-probe
```

<!-- local-check:a21f-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('a21f-probe.txt', 'a21f-probe-1.json', 'a21f-probe-2.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Statistik-Probe AT/EU: erst Kataloge, Koepfe, Codelisten und Grenzen zaehlen, dann die Tabellen der Stichprobe lesen; hoechstens 20 min ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'a21f-probe.txt'
$steps = 'python -m earthx.discovery.statistics_probe --minutes 10 --drafts /tmp/table-drafts.json --json /run/a21f-probe-1.json && python -m earthx.jobs.table_harvest_trial --drafts /tmp/table-drafts.json --json /run/a21f-probe-2.json --no-boundaries'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Statistik-Probe endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'a21f-probe.txt fehlt oder ist leer' }
foreach ($name in @('a21f-probe-1.json', 'a21f-probe-2.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartet:** Zeilen „AT CKAN“, „AT Hub (facet_publisher, …)“, „AT Portal“ mit Überschneidung, „AT Tabelle 1–12“,
„AT WFS“ und je Familie eine Zeile mit „erste Ziffer“ und „Wien“, „EU GISCO-Liste 2021/2024“, je Fassung vier Zeilen
„NUTS … Ebene 0–3“, „EU NUTS-Codes je Jahr“, „EU Tabelle 1–6“, „Anfragen je Teil“, „Form der Antworten je Teil“,
„Gewartet bei address_busy (s)“, „Ruhe und Verbote“, „Entwuerfe fuer Stufe 2“ (bis zu 12 AT und 6 EU); danach die
Zeilen von `table_harvest_trial` je Tabelle und seine Summen. Dauer unter 20 min.

**Verwendung:** Die Bau-PRs von §8 lassen den Block bei Bedarf erneut laufen, etwa vor `hosts.yaml` (robots.txt und
Ruhe je Host) und für das Format, das der Kern einliest. Ausgaben gehen an Otto, nie ins Repo.

### 10.1 Läufe bei Otto und was sich danach geändert hat

Erster Lauf 25.12.2026 14:04 (160 s), zweiter Lauf 14:54 (Stand `5e34161`). Befunde [L] und Änderung:

| | Befund | Änderung |
|---|---|---|
| B1 | AT-Katalog: 0 Einträge, 1 Antwort unlesbar; Stufe 2 bekam keine Tabelle AT | Ursache: Der CKAN-Pfad von data.gv.at liefert kein JSON, data.gv.at läuft auf piveau [S] (§2.1). Die Probe fragt jetzt die piveau-Suche und die Katalogseite des Portals dazu, zählt die Form jeder Antwort und zieht die Stichprobe aus allen Katalogen. Kopfdateien zählen nicht mehr als eigene Tabelle. |
| B2 | Zwei EU-Tabellen mit `address_busy` nicht gelesen | Die Probe wartet und fragt erneut, solange die Frist reicht (§10, Punkt 1); Frist 10 statt 8 min. Wartet Stufe 2 bei einem `host_busy` mit Grund `address`, gilt dort die Regel B4 von A21c (höchstens 45 s), unverändert. |
| B3 | Gemeinden 2026: 2 114 Flächen, Bezirke: 117 | Die Probe zählt Wien und die erste Ziffer je Satz; §3.1 legt geliefert, abgeleitet und Generalisierung fest; F6 neu, F15 neu. |
| B4 | Tabellen von Eurostat mischen Codes von 2021 und 2024 | §4.2; F13 neu. |
| B5 | Kennzeichen `p`, `e`, `u`, `d` in den Zellen | §5.2 Punkt 3; F14 = 1. |
| zweiter Lauf | piveau-Suche kennt 505 von 510 Tabellen des Portals, CKAN-Pfad antwortet mit HTML; alle 12 Tabellen AT in der OGD-Form | F1 = piveau als eigene Aufgabe (§2.1, §8); F11 = 1 mit den Gebietscodes von §4.1. |
| B6 | Der Bezirkssatz 2026 enthält Wien ganz (`900`) und die 23 Bezirke zugleich; die Flächen überlappen | Regel „nie überlappende Flächen“ mit Prüfung im Grenzbau, zwei Varianten je Ebene (§3.1); Spalte `variant` in 069 (§7). |
| B7 | Ein Formatwert, der wie ein Hash aussieht, 125 Mal in der Ausgabe | Die Probe nennt ein Format, das wie ein Hash oder eine Kennung aussieht oder länger als 16 Zeichen ist, `unknown`; eine Format-URI der EU ergibt weiter ihren letzten Teil (`CSV`). Ebenso Feldnamen und Herausgeber. Test dazu. |

---

## 11. Fragen an Otto

Alle beantwortet (Otto, 25.12.2026):

| Frage | Antwort | im Plan |
|---|---|---|
| F1 Quelle der Tabellen AT | piveau-Adapter für `data-gv-at`, als eigene Aufgabe vor A21f-AT PR 2 | §2.1, §8 |
| F2 Tabellen EU | 1: feste Liste in Git | §2.2 |
| F3 Lizenz der Grenzen EU | 1: NC-Eintrag (K4) mit `paid_offer`; Choroplethen auf NUTS sind NC, Gratis-Tier; AT und DE nicht betroffen | §3.4 |
| F4 Primärtexte | 1, eingeschränkt: Eurostat und GISCO vom Planungs-Chat, Statistik Austria von Otto gelesen | §6.3 |
| F5 Sprache des Vermerks | 1: Englisch in der Karte, deutscher Wortlaut in der Doku; Vorlage AT in `terms.yaml` | §3.1, §6.3 |
| F6 Wien | 1: geliefert und abgeleitet, je Tabelle die Variante mit den meisten Treffern; ergänzt um B6: zwei Varianten je Ebene, nie überlappende Flächen | §3.1, §4.1 |
| F7 Stände AT | 1: nur der neueste, ältere mit A21e | §3.1 |
| F8 NUTS-Fassungen | 1: 2021 und 2024 | §3.2 |
| F9 Maßstab | 1: 1:1 Mio., `03M` nur bei einer Kachel über 500 KB | §3.2 |
| F10 Länder | 1: alle Länder der Datei, mit der Ausnahme von Eurostat | §3.2 |
| F11 OGD-Form | 1: eine Leserregel; Gebiete 1/3/5 Ziffern, 4 und 6 keine Gebiete | §4.1, §5.2 |
| F12 Kennzeichen lesen | 1: alte und neue Codes | §5.2 |
| F13 NUTS-Fassung je Tabelle | 1: je Zeitpunkt nach der Verordnung, bei Mischung die meisten Treffer | §4.2 |
| F14 Kennzeichen anzeigen | 1: Wort im Inspector, Warndreieck bei `p`, eine Zeile in der Legende | §5.2 |
| F15 Bundesländer | 1: abgeleitet aus den Gemeinden | §3.1 |
| F16 Vermerk GISCO | 1: voller englischer Wortlaut „Administrative boundaries: © EuroGeographics, © FAO (UN), © TurkStat. Source: European Commission – Eurostat/GISCO“, solange die Lizenz von EuroGeographics nicht gelesen ist | §3.4, §6.3 |

**Bleibt offen, ohne den Plan anzuhalten:** die Längengrenze für den Vermerk auf Webkarten in der Lizenz von
EuroGeographics (§6.3). Liest jemand die Kopie bei der EEA, kann F16 auf eine Kurzform wechseln; bis dahin gilt der volle
Wortlaut.

---

## 12. Quellen

- Plan A21 §3.1, §4, §7, §11, §15–§17; Plan A28; `adr/0002`, `adr/0027`, `adr/0033`; KLAERUNGEN B8, B9, B11, B13 [P].
- Statistik Austria: https://data.statistik.gv.at/web/?page=terms, https://data.statistik.gv.at/web/catalog.jsp,
  https://www.statistik.at/gs-open/GEODATA/ows; STATcubeR (Dokumentation der OGD-Dateien),
  https://statistikat.github.io/STATcubeR/articles/od_table.html [S].
- data.gv.at CKAN: https://www.data.gv.at/katalog/api/3/action/package_search [S].
- Eurostat: https://wikis.ec.europa.eu/display/EUROSTATHELP/API+Statistics+-+data+query,
  https://ec.europa.eu/eurostat/help/copyright-notice, https://ec.europa.eu/eurostat/about/policies/copyright,
  https://eur-lex.europa.eu/eli/dec/2011/833/oj [S].
- GISCO: https://ec.europa.eu/eurostat/web/gisco/geodata/administrative-units,
  https://gisco-services.ec.europa.eu/distribution/v2/nuts/nuts-2024-files.html,
  https://ec.europa.eu/eurostat/web/nuts/history [S].

---

## 13. A21f-AT PR 1: Grenzen Österreichs (Umsetzung, 25.12.2026)

Kürzel A21f-AT-1, Auftrag von Otto vom 25.12.2026, Stufe B. Nur die Grenzen, keine Tabellen (die kommen mit PR 2 nach
„data-gv-at auf piveau“). Kein Abruf aus der Sitzung (`adr/0002`); Messungen am WFS macht der Block `a21f-grenzen`
(§13.3).

### 13.1 Umsetzung

| Teil | Ort |
|---|---|
| Land `AT` mit den Ebenen `state`, `district`, `municipality`, Schlüsselform `gkz`: GKZ mit 1, 3 oder 5 Ziffern, erste 1–9, auch als Zahl (`61213.0`), normiert `AT-<GKZ>`; 4 und 6 Ziffern und Präfixe der Codelisten sind kein Schlüssel | `catalog/boundaries.py` (`normal_key`, `is_normal_key`) |
| Varianten: Name eines Satzes `<ebene>[_<variante>]`, `set_id` `at-district_wien_split`. Regeln: `select` mit `omit` (Bereiche, die wegfallen) und `expect` (Bereiche, die da sein müssen), je Bereich `first`, `last` und `count`; ein Satz `from:` einem Satz derselben Quelle mit `merge` (ein Bereich wird eine Fläche mit eigenem Schlüssel und Namen) oder `dissolve_prefix` (Vereinigung nach den ersten Ziffern, Namen je Präfix). `merge` und `dissolve_prefix` nur für `gkz`; was SQL wird, prüft der Lader und der Kern noch einmal | `catalog/boundaries.py`, `processing/boundary_import.py` (`_checked_selection`) |
| Fünf Sätze aus zwei Dateien des WFS, Stand 2026-01-01, Hash des Inhalts aus dem Lauf vom 26.12.2026 (§13.5): `at-municipality` (geliefert, Wien in 23 Gemeindebezirken, `expect` 90101–92301), `at-municipality_wien_whole` (`merge` 90101–92301, 23 Flächen, zu 90001 „Wien“), `at-state` (`dissolve_prefix` 1 Ziffer, neun Länder mit Namen), `at-district` (`omit` 901–923, 23 Flächen, `expect` 900), `at-district_wien_split` (`omit` 900, `expect` 901–923, 23 Flächen); Fläche je Satz 83 879 km² ± 1 % | `backend/catalog/boundaries.yaml` |
| Kern: GeoJSON des WFS wird ein GeoPackage mit dem Layer des ersten Satzes; eine Ausnahme des Dienstes (`ExceptionReport`) ist `service_error`, ein JSON ohne Features `format_unknown`. Auswahl und Vereinigung vor `tippecanoe` aus den ungekürzten Flächen (`ST_Union` in der SQLite-Mundart von `ogr2ogr`); trifft ein Bereich nicht genau `count` Flächen oder fehlt ein Präfix oder sein Name, endet der Satz als `selection_mismatch`. Bereiche vergleichen nur Schlüssel gleicher Länge (`AT-901`–`AT-923` nimmt nie `AT-90101`) | `processing/boundary_import.py` |
| **Keine überlappenden Flächen (B6), für alle Sätze aller Länder:** Summe der Einzelflächen (EPSG:3035, bei abgeleiteten Sätzen vor der Vereinigung) gegen die Fläche ihrer Vereinigung; mehr als 0,1 % Abweichung beendet den Satz vor `tippecanoe` als `overlapping_areas`. Ergebnis und Ausgabe nennen Summe, Vereinigung und Abweichung in % | `processing/boundary_import.py` (`OVERLAP_TOLERANCE`, `_overlap`), `jobs/boundaries.py` (`_line`) |
| `field_missing` nennt die Felder des Layers (nur Bezeichner, höchstens 30): Typ- und Feldnamen des WFS (`g_id`, `g_name`) stammen aus der Doku der OGD-Dateien [S] und sind ungeprüft | `processing/boundary_import.py`, `jobs/boundaries.py` |
| Migration 069: `country` nimmt `AT`, `key_form` `gkz`; neue Spalten `variant` (`^[a-z_]{2,16}$`) und `selection` (jsonb, Objekt, leer für jeden Satz vor 069); `set_id = lower(country) \|\| '-' \|\| level \|\| coalesce('_' \|\| variant, '')`; `earthx_boundary_key.key` nimmt `AT-` mit 1, 3 oder 5 Ziffern. Rückweg `down/069_boundary_austria.sql` (löscht die Sätze AT und alle Varianten) | `catalog/migrations/069_boundary_austria.sql` |
| `catalog-load` schreibt `variant` und `selection`; eine geänderte Auswahl baut den Satz neu. Der Bau gibt `selection` als `select` an den Kern | `catalog/boundary_store.py`, `jobs/boundaries.py` (`pending_files`) |
| Lizenzeintrag `cc-by-4.0-statistik-austria`, K2, Flags wie `cc-by-4.0` (Test), `attribution_modified` „Data source: Statistik Austria — data.statistik.gv.at (data modified)“; die Sätze `at-*` nennen ihn in `boundaries.yaml` fest (F5), `spdx_id` `CC-BY-4.0` wie `cc-by-4.0`. `match: none` (R1): kein Wortlaut in `matches`, nie eine Schreibweise; „CC BY 4.0“ und `CC-BY-4.0` meinen weiter nur `cc-by-4.0` (Test). In `grant-to-all.yaml` nach der Regel vom 20.11.2026 (K1–K5 für alle) | `backend/catalog/licenses/terms.yaml`, `grant-to-all.yaml`, `catalog/licences.py` (`match`) |
| Host `www.statistik.at`: 1 Verbindung, 2 s Abstand (§6.4); robots.txt prüft `gateway` | `backend/catalog/hosts.yaml` |
| **Hash über den Inhalt (F17 = 1)** für jedes GeoJSON: Geometrie und Attribute (`properties`) je Fläche als kanonisches JSON (Schlüssel sortiert, Koordinaten als Gleitzahl, ohne `bbox`), die Hashes der Flächen sortiert, dazu `crs`. Ohne `timeStamp`, `numberMatched`, `totalFeatures`, Links, `id` der Fläche und Reihenfolge. Die Flächen werden einzeln gelesen (93 MB: 5 s, 340 MB Speicher). Ergebnis und Probelauf sagen `Hash des Inhalts`; GeoPackage und ZIP behalten den Hash der Datei | `processing/boundary_import.py` (`content_sha256`) |
| Synthetische Fixtures in der Form einer WFS-Antwort (EPSG:31287, `timeStamp`, Stadt ganz und geteilt im Bezirkssatz) | `backend/tests/fixtures/display/boundaries/at_*.geojson` |

**Vermerk:** In der Karte steht für jeden Satz `at-*` „Data source: Statistik Austria — data.statistik.gv.at (data
modified)“ mit den Links `Statistik Austria` → https://www.statistik.at und `data.statistik.gv.at` →
https://data.statistik.gv.at. Der Pflichtwortlaut der Nutzungsbedingungen lautet unverändert auf Deutsch:
**„Datenquelle: Statistik Austria — data.statistik.gv.at“**.

### 13.2 Abweichungen vom Schnitt in §3.1, §7 und §8

- **Zwei Quellen statt eines Eintrags** (`at-gemeinden`, `at-bezirke`): Gemeinden und Bezirke sind zwei Typen des WFS,
  also zwei Dateien; eine Quelle hat je Stand genau eine Datei (A21a). `from:` bleibt in derselben Quelle, wie §3.1 es
  verlangt.
- **`select` ohne `from`:** `at-district` und `at-district_wien_split` wählen beide aus dem gelieferten Layer, nicht der
  eine aus dem anderen; sonst fehlten der geteilten Variante die 23 Bezirke, die der Satz `at-district` weglässt. `from:`
  heißt „aus den Flächen dieses Satzes“, nur für `merge` und `dissolve_prefix`.
- **Spalte `selection` in 069:** §7 nennt nur `variant`. Der Bau liest seine Sätze aus der Tabelle, nicht aus der Datei;
  ohne die Regel in der Zeile könnte er die Varianten nicht bauen.
- **GeoJSON statt `SHAPE-ZIP`:** kein `.shp` als Mitglied, `member` bleibt `.gpkg`. Abgefragt im Bezugssystem des
  Dienstes (EPSG:31287, ohne `srsName`). Auch dort kann die Achsenfolge kippen: EPSG:31287 ist amtlich Nord/Ost, GDAL
  liest Koordinaten in GeoJSON als Ost/Nord. Vertauschte Achsen spiegeln die Flächen, ändern aber ihre Größe nicht, die
  Prüfung der Fläche fiele also nicht auf. Deshalb nennt jede Zeile `built` die Ausdehnung in Grad (W, S, O, N); für
  Österreich etwa W 9,5 S 46,4 O 17,2 N 49,0.
- **Wien in jedem Satz verlangt:** `at-municipality` und `at-municipality_wien_whole` verlangen 901 01–923 01
  (23 Flächen), `at-district` verlangt 900 (eine Fläche). Ohne Wien fehlten nur 415 km², 0,5 % der Fläche, und die
  Prüfung der Fläche (± 1 %) ließe es durch.
- **`ST_CoverageSimplify` nicht gebaut:** Der Rückfall kommt nur, wenn eine Kachel über 500 KB liegt; das zeigt erst der
  Block. Bis dahin `tippecanoe` wie A21a.
- **Lizenzeintrag schon in PR 1** (laut Auftrag), weil die Grenzsätze ihn brauchen; §8 hatte ihn in PR 2.
- **Migration 069**, nicht 067 (Auftrag): 067 ist `067_keyed_runs.sql`, 068 `068_account_browser_tag.sql`; 069 ist frei
  auf `main` (53d6ea6) und in keinem offenen PR. Vor dem Merge erneut prüfen.
- **Block `a21f-grenzen`** (Auftrag) statt `a21f-grenzen-at` (§8).
- **CH ohne Prüfung:** `ch-swissboundaries3d` hat keinen Stand (ruht bis A21e, A21 F17); die Überlappungsprüfung läuft für
  CH mit dem ersten Bau, im Block nur für DE (F18).
- **Wien als Name der vereinigten Fläche** und die Namen der neun Länder stehen in `boundaries.yaml`; die Gemeindedatei
  trägt keine Namen der Länder.

### 13.3 Prüfblock `a21f-grenzen`

Probelauf des Grenzbaus (`python -m earthx.jobs.boundaries --trial`, A21a §15.4) im Container des Workers; das Image
baut der Block einmal vorweg und verwirft die Ausgabe des Baus. **Schreibt nichts in Datenbank oder Objektspeicher** und braucht weder Postgres noch Migration 069; deshalb
ohne `docker compose stop worker`/`start worker`. Er holt jede Datei des WFS **zweimal** über `gateway` (Takt aus
`hosts.yaml`, robots.txt), um zu sehen, ob der Hash der Antwort stabil ist (F17), und die VG250-Datei einmal für die
Überlappungsprüfung der Sätze DE. Ausgabe nur Zahlen und Codes: Flächen je Satz und Variante, Fläche, Vereinigung und
Abweichung, Kacheln und größte Kachel, Dauer je Lauf, ob die Hashes gleich sind, und bei gleichen Hashes der Hash zum
Eintragen (der Hash ist eine Prüfsumme des öffentlichen Inhalts, keine Kennung; er gehört nach `boundaries.yaml`). Die
Zeilen von `gateway`, die Meldungen von `docker compose` zum Container und Logzeilen in JSON filtert der Block; keine
Adresse, keine Kennung, kein Rohlog.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 624 -Name a21f-grenzen
```

<!-- local-check:a21f-grenzen -->
```powershell
$ErrorActionPreference = 'Continue'
Remove-Item -Path (Join-Path $out '*') -Include 'grenzen.txt', 'dauer.txt', '*.json' -ErrorAction SilentlyContinue
Write-Host 'Grenzen AT: Gemeinden und Bezirke des WFS je zweimal ueber gateway, dazu VG250 fuer die Ueberlappung; schreibt nichts in Datenbank oder Objektspeicher ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'grenzen.txt'
function Note([string] $text) {
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    Write-Host $text
}
$runs = @(
    @('at-gemeinden', '2026-01-01', 'at-gemeinden-1'), @('at-gemeinden', '2026-01-01', 'at-gemeinden-2'),
    @('at-bezirke', '2026-01-01', 'at-bezirke-1'), @('at-bezirke', '2026-01-01', 'at-bezirke-2'),
    @('de-vg250', '2025-12-31', 'de-vg250')
)
$failed = @()
$all = Get-Date
docker compose build worker 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Bau des Images worker gescheitert; von Hand: docker compose build worker' }
Note ("Image worker gebaut: {0:N0} s" -f ((Get-Date) - $all).TotalSeconds)
foreach ($run in $runs) {
    $source = $run[0]; $stand = $run[1]; $name = $run[2]
    Note "== $name"
    $start = Get-Date
    docker compose run --rm --no-deps -T -v "${out}:/run" worker python -m earthx.jobs.boundaries --trial $stand --source $source --out /run 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway|^\s*Container |^\s*\{' } | ForEach-Object { Note "$_" }
    $code = $LASTEXITCODE
    Note ("Dauer {0}: {1:N0} s, Exit-Code {2}" -f $name, ((Get-Date) - $start).TotalSeconds, $code)
    foreach ($file in @('boundaries.json', 'boundary-pins.json')) {
        $path = Join-Path $out $file
        if (Test-Path -LiteralPath $path) { Move-Item -LiteralPath $path -Destination (Join-Path $out ($name + '-' + $file)) -Force }
    }
    if ($code -ne 0) { $failed += $name }
}
Note 'CH: kein Stand in boundaries.yaml (ruht bis A21e), Ueberlappung nicht geprueft'
foreach ($source in @('at-gemeinden', 'at-bezirke')) {
    $hashes = @()
    foreach ($round in @('1', '2')) {
        $path = Join-Path $out ("$source-$round-boundary-pins.json")
        $hash = ''
        if (Test-Path -LiteralPath $path) { $hash = [regex]::Match((Get-Content -Raw -LiteralPath $path), '"sha256":\s*"([0-9a-f]{64})"').Groups[1].Value }
        $hashes += $hash
    }
    if ($hashes[0] -eq '' -or $hashes[1] -eq '') { Note "Hash ${source}: fehlt in einem Lauf" }
    elseif ($hashes[0] -eq $hashes[1]) { Note "Hash ${source}: in beiden Laeufen gleich, zum Eintragen $($hashes[0])" }
    else { Note "Hash ${source}: in beiden Laeufen verschieden, nichts einzutragen (Hash des Inhalts, F17)" }
}
"Dauer gesamt: {0:N0} s" -f ((Get-Date) - $all).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
Note (Get-Content (Join-Path $out 'dauer.txt'))
if ($failed.Count -gt 0) { throw ('Probelauf nicht bestanden: ' + ($failed -join ', ') + '; Codes in grenzen.txt') }
```
<!-- /local-check -->

**Erwartung** [A, Zahlen aus §3.1 und B3; nicht gemessen]:

- Exit-Code 0, je Lauf eine Zeile `Datei` und je Satz eine Zeile `built`.
- `AT municipality`: 2 114 Gebiete; `AT municipality_wien_whole`: 2 092 (2 114 − 23 + 1); `AT state`: 9;
  `AT district`: 94; `AT district_wien_split`: 116 (117 − 1). `Teile` bei den abgeleiteten Sätzen gleich `Gebiete`.
- `Ausdehnung` jedes Satzes AT etwa W 9,5 S 46,4 O 17,2 N 49,0; Werte um W 46 S 9 heißen vertauschte Achsen
  (Ergebnis zurück an mich, nichts eintragen).
- Fläche je Satz zwischen 83 040 und 84 718 km² (83 879 ± 1 %), sonst `area_mismatch`. `Abweichung Summe/Vereinigung`
  bei jedem Satz AT und DE zwischen −0,1 % und +0,1 %; DE erwartet nahe 0 (A21 §9: keine Überlappung erwartet).
- Größte Kachel unter 500 KB; DE wie am 17.12.2026 (Gemeinden 438 KB).
- `Hash des Inhalts in boundary-pins.json geschrieben` je Lauf AT; gleich in beiden Läufen → zum Eintragen in
  `boundaries.yaml`. Verschieden heißt: der Dienst lieferte andere Flächen oder Attribute, oder der Hash des Inhalts
  übersieht etwas; nichts eintragen, Ergebnis an mich.
- Mögliche Codes: `service_error` (Typname des WFS falsch oder Abfrage abgelehnt), `format_unknown` (keine GeoJSON),
  `field_missing` mit `Felder der Quelle: …` (Feldnamen in `boundaries.yaml` anpassen), `selection_mismatch` (ein
  Bereich trifft nicht genau 23 Flächen, etwa weil Wien im Bezirkssatz andere Codes trägt als 901–923, oder ein
  Präfix ohne Land), `overlapping_areas` mit Summe und Vereinigung, `key_invalid` (GKZ nicht mit 1, 3 oder 5 Ziffern),
  `geometry_invalid`, `too_large`, `time_limit`, `robots`, `crawl_delay`, `disk_space` wie in A21a §15.5.

Was ich danach brauche: `grenzen.txt` und `dauer.txt`, ohne Änderung. Die JSON-Dateien in `$out` bleiben bei dir.

### 13.4 Antworten von Otto (25.12.2026)

- **F17 = 1:** Hash über den Inhalt (Geometrie und Attribute in fester Reihenfolge, normalisiert), nicht über die Datei;
  zwei Läufe ergeben denselben Hash, der Block prüft es. Umsetzung §13.1.
- **F18 = 1:** Die Überlappungsprüfung für CH läuft mit dem ersten Bau in A21e.
- **R1:** `cc-by-4.0-statistik-austria` mit `spdx_id` `CC-BY-4.0`; ein fest zugeordneter Eintrag nimmt am Erkennen
  über den Lizenztext nicht teil (`match: none`), mit Test, dass „CC BY 4.0“ weiter nur auf `cc-by-4.0` passt.
- Migration 069 direkt vor dem Merge gegen `main` prüfen.

### 13.5 Erster Lauf des Blocks (25.12.2026, Otto)

Exit-Code 0 in allen fünf Läufen, 714 s. Flächen 2 114 / 2 092 / 9 / 94 / 116, wie erwartet. Fläche jedes Satzes AT
83 926 km² (+0,06 % gegen 83 879), Abweichung Summe/Vereinigung 0,000 % in allen Sätzen AT und DE. Ausdehnung
W 9,5 S 46,4 O 17,2 N 49,0, also keine vertauschten Achsen. Größte Kachel 179 KB (Gemeinden), DE 438 KB wie am
17.12.2026. Der Hash der Datei unterschied sich in beiden Läufen bei beiden Dateien; daraus F17 = 1. Der nächste Lauf
mit dem Hash des Inhalts liefert den Hash zum Eintragen.

**Zweiter Lauf (26.12.2026, Otto, Stand 52b3018):** Exit-Code 0 in allen fünf Läufen, 368 s. Hash des Inhalts in beiden
Läufen gleich, eingetragen in `boundaries.yaml`: `at-gemeinden`
`3b9b16bea8198f54ed954c7358073f02057b88f6acc5e32fb60712099634d1cf`, `at-bezirke`
`b4e5fe26f830af67c5b99e9e7aa91d52ceaab4083db036e174c34be0a9c64c83`. Die übrigen Zahlen wie am 25.12.2026: Abweichung
Summe/Vereinigung 0,000 % in AT und DE, größte Kachel 179 KB, Ausdehnung W 9,5 S 46,4 O 17,2 N 49,0. Ein Bau ohne
`--pin` prüft nun jede Antwort des WFS gegen diese Hashes; eine geänderte Fläche oder ein geändertes Attribut endet als
`hash_mismatch`.
