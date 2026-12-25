# A21f — Statistik auf der Karte für Österreich und Europa

- **Aufgabe:** Plan A21f (Kürzel A21f-Plan, Auftrag von Otto vom 25.12.2026): Tabellen von Statistik Austria auf
  Gemeinden, Bezirken und Bundesländern (A21f-AT) und Tabellen von Eurostat auf NUTS-Regionen (A21f-EU) nach dem Weg
  von A21 (`docs/plans/anzeige/a21-statistik-auf-der-karte.md`, §0–§17).
- **Autonomiestufe dieses Plans:** C für den Plan. Geändert sind nur dieser Plan, eine Zeile im Entscheidungslog
  (Status „offen“) und das Werkzeug des Prüfblocks (`backend/earthx/discovery/statistics_probe.py` mit Tests). Kein
  Produktivcode, keine Migration, keine Registry, kein `hosts.yaml`, kein `boundaries.yaml`, keine Quelle eingeschaltet.
  Die Bauaufgaben in §8 sind Stufe B.
- **Status:** offen. Fragen F1–F12 in §11, Prüfblock `a21f-probe` in §10. Draft-PR [#619](https://github.com/oscipal/earthX/pull/619).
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
  die Anbieter ist daher **[S]**; der Wortlaut der Primärtexte fehlt (§6.3, F4).

Belegstufen wie in A21: **M** in dieser Sitzung gemessen; **P** im Repo gelesen, mit Pfad; **S** Suchtreffer oder
Dokumentation, Wortlaut der Primärquelle nicht geprüft; **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Tabellen AT (§2.1, F1):** über die vorhandene Quelle `data-gv-at` (CKAN, heute `enabled: false`), eingeschränkt
   auf die Organisation von Statistik Austria. Die Dateien liegen auf `data.statistik.gv.at`; Harvest, Freigabe nach
   `adr/0033`, Warteschlange und Import von A21c bleiben, wie sie sind. Ein fester Adapter auf das Portal ist die
   Alternative, falls die Probe zeigt, dass data.gv.at die Tabellen nicht vollständig spiegelt.
2. **Tabellen EU (§2.2, F2):** eine feste Liste regionaler Datensätze in Git (`backend/catalog/eurostat_tables.yaml`),
   jede Zeile eine Freigabe. Den ganzen Katalog zu ernten, brächte Tausende Datensätze ohne Regionen.
3. **Grenzen (§3):** AT aus dem WFS von Statistik Austria (Gebietsstand 1.1., Schlüssel Gemeindekennziffer, normiert
   `AT-<GKZ>`), EU aus GISCO (NUTS 2021 und 2024, 1:1 Mio., Schlüssel `NUTS_ID`). Der Kern von A21a liest heute nur
   GeoPackage mit den Schlüsselformen `ars` und `bfs`, die Datenbank nimmt nur `DE` und `CH`: Beides wächst mit
   Migration 067 (AT) und der nächsten freien Nummer (EU). Kachelgrößen misst der Probelauf des Grenzbaus wie in A21a.
4. **Lizenz der Grenzen EU (§3.4, F3):** Der Lader von `boundaries.yaml` nimmt heute nur K1/K2. Die Einschränkung
   „nicht kommerziell“ greift an fünf Stellen in Code und Oberfläche: Lizenzeintrag, Lader, Prüfung des Blocks,
   Kachelroute und Vermerk in der Karte.
5. **Zuordnung (§4):** wie A21, nach dem Grenzsatz mit der besten Übereinstimmung, nie umgerechnet. Neu sind der
   Schlüssel mit Präfix der OGD-Codelisten, Wien (eine Gemeinde, 23 Gemeindebezirke), ältere Stände (Steiermark 2015)
   und die NUTS-Fassung, die keine Tabelle nennt.
6. **Leser (§5):** JSON-stat liest Eurostat schon (Schema `EU`). Die CSV von Statistik Austria endet heute mit
   `ValueError` (`table_keys.key_cell` kennt nur DE und CH). Nötig ist eine Leserregel „OGD-Form“ wie die GENESIS-Regel;
   A28-Rezepte reichen nicht, weil ein Rezept nie Schlüssel liefert. Keine neue Bibliothek.
7. **Schnitt (§8):** A21f-AT und A21f-EU als eigene Aufgaben mit je zwei PRs (Grenzen, dann Tabellen). Anzeigen kann
   die Karte erst mit A21d; ältere Stände kommen mit A21e. Beides wird genannt, nicht vorausgesetzt.

---

## 1. Befund im Repo [P]

| Stelle | Stand | Folge für A21f |
|---|---|---|
| `backend/catalog/sources/data-gv-at.yaml` | CKAN, `enabled: false` („Held until Otto's first local run confirms the endpoint (plan F7)“), Land AT, `dedupe_rank: 2` | Quelle der Tabellen AT (§2.1); Einschalten ist Ottos Freigabe |
| `backend/catalog/hosts.yaml` | `www.data.gv.at` (2 Verbindungen, 1 s), `data.bev.gv.at`; keine Zeile für `data.statistik.gv.at`, `www.statistik.at`, `ec.europa.eu`, `gisco-services.ec.europa.eu` | Zeilen kommen mit den Bau-PRs (§6.4) |
| `backend/earthx/catalog/boundaries.py` | `LEVELS` nur DE, CH (Kommentar: „Austria … rest (A21f)“); `KEY_FORMS = {"DE": "ars", "CH": "bfs"}`; `DISPLAY_CLASSES = {"K1", "K2"}`; Mitglied eines ZIP nur `.gpkg` | AT: neue Ebenen und Schlüsselform; EU: Klasse K4 (§3.4) |
| `backend/earthx/processing/boundary_import.py` | nur GeoPackage; `_key_sql` und `normal_key` nur `ars`, `bfs`; `tippecanoe -Z0 -z11 --detect-shared-borders -y key -y name`; Flächenprüfung ±1 % gegen `area_km2` | Shapefile/GeoJSON lesen, zwei Schlüsselformen, Flächenprüfung für EU (§3.3) |
| `backend/earthx/catalog/migrations/055_boundary.sql` | `country IN ('DE','CH')`, `key_form IN ('ars','bfs')`, Schlüssel `^(\d{12}\|CH-[1-9]\d{0,3})$`, `set_id = lower(country) \|\| '-' \|\| level` | Migration 067 (AT), danach eine für EU (§7) |
| `backend/earthx/processing/table_keys.py` | `key_cell` wirft `ValueError("unknown country")` für jedes Land außer DE und CH | Eine Tabelle AT endet in der Probe als `crashed_ValueError` (§5) |
| `backend/earthx/processing/table_cube.py` | JSON-stat 2.0: NUTS-Code ist Schema `EU`, Aggregate `EU…`, `EA…`, `EZ…` fallen weg; Ziffern sind Schlüssel des Landes der Quelle | Eurostat liest; H6 offen: NUTS 0–3 nebeneinander (§4.3) |
| `backend/catalog/table_recipes.yaml`, `catalog/table_recipes.py` | `recipes: []`, `RECIPES_APPLIED = False` bis A28 PR 2; Druck `v1` nur CSV und XLSX; `country` braucht einen Grenzsatz | Rezepte frühestens nach A28 PR 2 und nach den Grenzen AT (§5.3) |
| `backend/earthx/catalog/table_scope.py` | Warteschlange nur mit Ebene im Titel (deutsche Wörter der Kreise und Gemeinden) und gebautem Satz im Land der Quelle | Wörter für Bezirk, Bundesland; bei Eurostat die Ebene aus der Liste statt aus dem Titel (§2) |
| `backend/catalog/licenses/terms.yaml` | `cc-by-4.0` ist K2, Stufe `processing`; `cc-by-nc-4.0` ist K4 | AT passt; für GISCO gibt es keinen Eintrag (F3) |
| `backend/catalog/display_rules.yaml` | `paid_offer: false` | Schalter, an dem die Grenzen EU hängen (§3.4) |
| Migrationen | bis `066_table_print.sql` | 067 ist frei; vor dem Merge gegen `main` prüfen (§7) |

---

## 2. Woher die Tabellen kommen (Punkt 1)

### 2.1 Österreich (F1)

Statistik Austria veröffentlicht jede OGD-Tabelle als Dateisatz auf `data.statistik.gv.at` [S]:
`/data/<ID>.csv` (Werte), `/data/<ID>_HEADER.csv` (Spalten mit Namen und Einheiten), `/data/<ID>_C-<Klassifikation>-0.csv`
(eine Codeliste je Klassifikation), Metadaten unter `/ogd/json?dataset=<ID>`. Ein Katalog mit Schnittstelle wie CKAN
fehlt auf dem Portal [S]; Werkzeuge wie STATcubeR lesen die Liste aus den Seiten. Das Portal data.gv.at spiegelt die
Einträge wöchentlich unter der Organisation `statistik-austria` [S]. STATcube (REST) braucht einen Schlüssel eines
Kontos und scheidet aus (`adr/0027`, ENTSCHEIDUNGEN §1).

| Option | Harvest | Freigabe (`adr/0033`) | Takt |
|---|---|---|---|
| **1 `data-gv-at` mit Filter auf Statistik Austria (Empfehlung)** | vorhandener CKAN-Adapter, `filter.fq: organization:statistik-austria`; Einträge in `earthx_listed_entry`, Lizenz aus CKAN (`cc-by-4.0`, K2) | `enabled: true` in `sources/data-gv-at.yaml` ist die Freigabe der Quelle; der Filter steht in derselben Datei | Lauf des Harvest wie jede Quelle; Abstand nach `hosts.yaml` (`www.data.gv.at` hat eine Zeile); bis zu einer Woche Verzug der Spiegelung [S] |
| 2 fester Adapter `statistik-austria-ogd` | neuer Adapter in `adapters`, liest Seiten des Portals ohne dokumentierte Schnittstelle | eigene Quelldatei; jede Änderung der Seiten bricht den Adapter | eigener Takt, zwei neue Hosts |
| 3 beides | Einträge doppelt; Dublettenregel nach `dedupe_rank` nötig | zwei Quellen | doppelte Last |

Folgen von Option 1: Die Warteschlange von A21c nimmt die Tabellen unverändert, sobald `statistics_publishers` den
Namen der Organisation genau trägt (die Probe zählt die Schreibweise, §10) und `table_scope.LEVELS` die Wörter
„Bezirk“, „politischer Bezirk“, „Bundesland“ für AT kennt. Die Zeile F7 im Plan der Quelle („first local run confirms
the endpoint“) beantwortet derselbe Probelauf. Der Filter hält alle anderen österreichischen Daten fern; ein späteres
Einschalten des ganzen Katalogs ist eine eigene Entscheidung.

### 2.2 Europa (F2)

Eurostat bietet die Statistik-API `…/eurostat/api/dissemination/statistics/1.0/data/{code}?format=JSON&lang=EN` mit
Filtern auf Dimensionen, `geoLevel` (`nuts0` … `nuts3`), `sinceTimePeriod` und `lastTimePeriod` [S]. Der Katalog liegt
als Inhaltsverzeichnis (`…/catalogue/toc/txt`, `…/toc/xml`), als `metabase.txt.gz` und als DCAT vor [S].

| Option | Harvest | Freigabe | Takt |
|---|---|---|---|
| **1 feste Liste in Git (Empfehlung)** | `backend/catalog/eurostat_tables.yaml`: Code, Ebene (`nuts2`/`nuts3`), Filter, Titel; ein kleiner Adapter macht daraus Einträge mit einer Verteilung (JSON-stat) | jede Zeile ist eine Git-Entscheidung, wie Quelle und Lizenzregel nach `adr/0033` §4 | monatliche Nachprüfung über das Datum der letzten Änderung im Inhaltsverzeichnis; ein Abruf zur Zeit, wie Eurostat empfiehlt [S] |
| 2 Katalog als Quelle | neuer Adapter für das Inhaltsverzeichnis; die Ebene steht nicht im Titel, nur in den Dimensionen (`metabase`) | Freigabe der Quelle, Einträge nach festen Regeln | ein großer Lauf je Aktualisierung (Eurostat aktualisiert zweimal täglich [S]) |
| 3 Liste jetzt, Katalog später | wie 1 | wie 1 | wie 1 |

Die Liste nennt die Ebene selbst; die Warteschlange nimmt bei Eurostat die Ebene aus dem Eintrag statt aus dem Titel
(eine Zeile in `table_scope`). Die Probe liest sechs regionale Datensätze als Beispiel (§10).

---

## 3. Grenzsätze (Punkt 2)

### 3.1 Österreich

| | Gemeinden | Bezirke | Bundesländer |
|---|---|---|---|
| Quelle [S] | `OGDEXT_GEM_1` (Gemeindegrenzen, seit 2011 je 1.1.) | `OGDEXT_POLBEZ_1` (politische Bezirke, seit 2020) | Datensatz der Bundesländer, Name unklar |
| Abruf [S] | WFS `www.statistik.at/gs-open/GEODATA/ows`, Typen wie `STATISTIK_AUSTRIA_GEM_<JJJJMMTT>`; `SHAPE-ZIP`, GeoJSON | ebenso | ebenso |
| Bezugssystem [S] | EPSG:31287 (MGI / Austria Lambert) | ebenso | ebenso |
| Schlüssel | GKZ, 5 Ziffern: Stelle 1 Bundesland, 2–3 Bezirk, 4–5 Gemeinde | 3 Ziffern | 1 Ziffer |
| Normalform (A21 §3.1) | `AT-<GKZ>`, etwa `AT-61213` | `AT-612` | `AT-6` |
| Satz | `at-municipality` | `at-district` | `at-state` |

- **Stand:** der Gebietsstand am 1.1. im Namen des Typs; zuerst der neueste. Ältere Stände (2014 vor der Reform der
  Steiermark, 2016 vor dem Ende des Bezirks Wien-Umgebung) folgen mit A21e (F7).
- **Format für den Kern:** Der Kern liest heute GeoPackage. Option: `ogr2ogr` liest ein `SHAPE-ZIP` über `/vsizip/`
  genauso; der Lader nimmt dann `.shp` als Mitglied. Die Probe zählt, welche Formate der WFS anbietet.
- **Fläche:** Österreich 83 879 km² [S]; die Prüfung ±1 % bleibt.
- **Vermerk:** Lizenz `cc-by-4.0` (K2) aus `terms.yaml`; Wortlaut von Statistik Austria [S]: „Data source: Statistics
  Austria — data.statistik.gv.at“, `attribution_links: {"Statistics Austria": "https://www.statistik.at"}`. Den genauen
  Wortlaut bestätigt der erste PR am Primärtext (F4).

### 3.2 Europa

| | NUTS 2021 | NUTS 2024 |
|---|---|---|
| Rechtsgrundlage [S] | Verordnung (EU) 2019/1755 (gilt für Bezugszeiträume 2021–2023) | Delegierte Verordnung (EU) 2023/674 (ab 1.1.2024) |
| Datei [S] | `gisco-services.ec.europa.eu/distribution/v2/nuts/geojson/NUTS_RG_01M_2021_4326_LEVL_<0–3>.geojson`; auch GeoPackage, SHP, TopoJSON, ZIP unter `/download/`; Liste `nuts-2021-files.json` | `…/NUTS_RG_01M_2024_4326_LEVL_<0–3>.geojson`, Liste `nuts-2024-files.json` |
| Maßstab | `01M` (1:1 Mio.); `03M`, `10M`, `20M`, `60M` gröber, erlaubt (F9) | ebenso |
| Felder [S] | `NUTS_ID`, `LEVL_CODE`, `CNTR_CODE`, `NAME_LATN`, `NUTS_NAME`, `MOUNT_TYPE`, `COAST_TYPE` | ebenso |
| Schlüssel | `NUTS_ID` unverändert (`AT130`), Schlüsselform `nuts` | ebenso |
| Sätze | `eu-nuts0` … `eu-nuts3`, Stand `2021-01-01` | dieselben Sätze, Stand `2024-01-01` |

- **Ländergebiet:** EU, EFTA, Beitrittskandidaten, 2021 auch das Vereinigte Königreich [S]. Die Probe zählt die Länder
  je Ebene (F10).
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

### 3.4 Wo „nicht kommerziell“ greift (GISCO)

| Ort | heute [P] | mit A21f-EU [A] |
|---|---|---|
| `backend/catalog/licenses/terms.yaml` | kein Eintrag für GISCO | ein Eintrag für die Bedingungen von GISCO/EuroGeographics; die Klasse setzt Otto (F3). Technisch passt K4: „Anzeige ja, solange `paid_offer` aus ist“ (KLAERUNGEN B11, Nachtrag 29.11.2026) |
| `backend/earthx/catalog/boundaries.py` (Lader) | `DISPLAY_CLASSES = {"K1", "K2"}`; jeder andere Satz bricht `catalog-load` ab | K4 zulässig für Grenzen; bei `paid_offer: true` lädt der Satz, steht aber nicht zur Anzeige (Status, kein Abbruch) |
| `backend/earthx/catalog/display.py` und Prüfung des Blocks | „Ein Block ist nur zulässig, wenn auch die Lizenz des Grenzsatzes die Anzeige erlaubt“ (A21 §7) | Lizenz von Tabelle und Grenzsatz zusammen (`adr/0039` §10.1): eine Tabelle CC BY über NUTS erbt K4 und bekommt bei `paid_offer` den Grund `licence_switch` |
| Kachelroute der Grenzen (A21d) | noch nicht gebaut | liefert `reference/boundaries/eu-*` nur, solange `paid_offer` aus ist; kein Download der Grenzen, kein Export der Werte bei K4 (A21 §7) |
| Oberfläche (A21d) | — | Vermerk in der Zuordnung der Karte, solange eine NUTS-Ebene sichtbar ist; Wörter verlinkt über `attribution_links`; Oberflächentexte Englisch (F5) |

Kommerzielle Nutzung schaltet `paid_offer` ein: Dann verschwinden die NUTS-Ebenen von der Karte und die Blöcke über
NUTS zeigen „Not available“; Österreich (CC BY 4.0) bleibt. Eine Lizenz von EuroGeographics wäre ein eigener Eintrag
in `terms.yaml` und Ottos Entscheidung.

---

## 4. Zuordnung Tabelle → Grenzsatz (Punkt 3)

Die Prüfung nach dem Grenzsatz bleibt unverändert: Anteil der Zeilen mit Schlüssel im Satz, Wahl des Stands mit der
besten Übereinstimmung, nie umgerechnet (A21 §3, F3; A21c F43).

### 4.1 Österreich

- **Schlüsselspalte:** Die Spalte der Gebiete ist eine Klassifikation `C-…-0`; ihre Codes tragen ein Präfix vor der
  GKZ, etwa `GRGEMAKT-61213` mit dem Namen „Gröbming <61213>“ in der Codeliste [S]. Die Leserregel (§5.2) erkennt die
  Spalte an ihren Werten (Präfix, 1/3/5 Ziffern), nicht am Namen: Eine Spalte `C-GEMOKZ-0` kann Bezirksnummern
  tragen [S].
- **Gebietsstand:** Der Name der Klassifikation nennt oft „aktuell“ oder ein Jahr; maßgeblich ist die Übereinstimmung
  mit den gebauten Ständen. Ohne gebauten älteren Stand bleibt eine Tabelle vor 2015 für die Steiermark mit
  Nicht-Treffern stehen und wird nicht gezeigt.
- **Steiermark 2015:** 542 Gemeinden wurden zum 1.1.2015 zu 287 [S]. Weitere Änderungen 2020 und 2025 [S]; Bezirk
  Wien-Umgebung aufgelöst zum 1.1.2017 [S]. Eine maschinenlesbare Umschlüsselung fand die Suche nicht; sie wäre auch
  nicht nötig, weil nie umgerechnet wird. Ältere Stände: A21e (F7).
- **Wien:** Gemeinde `90001`, Bezirk `900`, Bundesland `9`; viele Tabellen führen die 23 Gemeindebezirke
  `90101`–`92301` [S]. Diese treffen keine Gemeinde und keinen Bezirk (F6).

### 4.2 Europa

- **Schlüsselspalte:** die Dimension `geo` (Rolle `geo` in JSON-stat); Codes nach dem NUTS-Muster von A21b,
  Aggregate fallen weg.
- **NUTS-Fassung:** JSON-stat nennt keine Fassung [S]. Die Zuordnung nimmt den Stand mit der besten Übereinstimmung
  (2021 oder 2024); bei Gleichstand den neueren. Die Probe zählt je Tabelle, wie viele Codes nur 2021, nur 2024, beide
  oder keine Fassung kennt (§10). Tabellen mit Codes von 2016 bleiben ohne Satz, bis A21e ältere Fassungen baut (F8).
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

1. **Leserregel „OGD-Form“ (A21f-AT PR 2):** erkennt die Datei von Statistik Austria an den Spalten `C-…` und `F-…`
   (wie die GENESIS-Regel an ihrem Kopf), nimmt als Gebiet die Klassifikation mit GKZ-Codes, als Messgrößen die
   `F-…`-Spalten und als Zeit eine Klassifikation mit Jahreszahlen. Namen und Einheiten der Messgrößen stehen nur in
   `_HEADER.csv`: Der Import liest diese zweite kleine Datei mit (eine Anfrage mehr je Tabelle, gleicher Takt).
2. **Schema AT in `table_keys`:** GKZ mit 1, 3 oder 5 Ziffern, mit oder ohne Präfix `<BUCHSTABEN>-`, normiert zu
   `AT-<GKZ>`; ohne diese Zeile gibt es kein AT. Tests mit synthetischen Codes `ZZ…`.
3. **Neue Zeichen von Eurostat:** Seit dem 27.1.2025 nutzt Eurostat geänderte Kennzeichen (etwa `z` → `m`, `s` → `i`,
   `c` → `C`, getrennt in `OBS_FLAG` und `CONF_STATUS`) [S]. Der Leser liest alte und neue Codes (F12). Die Probe zählt
   die Zeichen im `status` je Tabelle.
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

### 6.3 Regeln zur Weiterverwendung (Primärtext fehlt)

| Text | Inhalt laut Suche [S] | Primärtext |
|---|---|---|
| Eurostat, Copyright notice | Weiterverwendung kommerziell und nicht kommerziell mit Quellenangabe; Grundlage Beschluss 2011/833/EU; in der Regel CC BY 4.0; Ausnahmen: Daten Dritter, Logos, einige Datensätze nur nicht kommerziell (Quellen außerhalb von Eurostat, Außenhandel der Schweiz und Österreichs, Länder außerhalb von EU, EFTA und Kandidaten) | https://ec.europa.eu/eurostat/help/copyright-notice, https://ec.europa.eu/eurostat/about/policies/copyright |
| Beschluss 2011/833/EU | Weiterverwendung von Dokumenten der Kommission | https://eur-lex.europa.eu/eli/dec/2011/833/oj |
| GISCO, Verwaltungseinheiten | „If you intend to use the data commercially, please contact EuroGeographics“; Vermerk „© EuroGeographics for the administrative boundaries“; Variante „© EuroGeographics © UN-FAO © Turkstat“; die Regel „1:1 Mio. oder gröber“ fand die Suche nur in älteren Metadaten; die Seite der NUTS-Dateien 2024 nennt „specific download provisions“ | https://ec.europa.eu/eurostat/web/gisco/geodata/administrative-units |
| Statistik Austria, Nutzungsbedingungen | CC BY 4.0, auch kommerziell; Vermerk „Datenquelle: Statistik Austria - data.statistik.gv.at“ | https://data.statistik.gv.at/web/?page=terms |

**Was fehlt:** der gelesene Wortlaut. Diese Sitzung erreicht `ec.europa.eu`, `eur-lex.europa.eu`,
`data.statistik.gv.at` und `www.statistik.at` nicht. Der Plan hält diesen Teil an (F4). Für eine einzelne Tabelle von
Eurostat mit Ausnahme (etwa Außenhandel) gilt die Ausnahme: Die Liste in Git nimmt solche Datensätze nicht auf, bis
Otto sie einstuft.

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

- **067 (A21f-AT PR 1):** `earthx_boundary_set.country` nimmt `AT`, `key_form` nimmt `gkz`, `member` nimmt `.shp`
  (falls PR 1 `SHAPE-ZIP` liest), `earthx_boundary_key.key` nimmt `AT-[1-9]\d{0,4}`. Vor dem Merge gegen `main` prüfen,
  ob 067 noch frei ist; sonst die nächste freie Nummer.
- **Nächste freie Nummer (A21f-EU PR 1):** `country` nimmt `EU`, `key_form` nimmt `nuts`, `key` nimmt
  `[A-Z]{2}[0-9A-Z]{0,3}`; `set_id = lower(country) || '-' || level` passt schon (`eu-nuts3`).
- Tabellen brauchen keine Migration, solange `earthx_table_import` (061) und `table_print` (066) die Länder nicht
  einschränken; das prüft PR 2 jeder Aufgabe.

---

## 8. Schnitt in Aufgaben und PRs (Punkt 6)

A21f-AT und A21f-EU sind eigene Aufgaben mit je höchstens zwei PRs.

| Aufgabe | PR | Inhalt | Prüfblock |
|---|---|---|---|
| A21f-AT | 1 Grenzen | `boundaries.yaml` Satz `at-statistik-austria` (Stand 1.1. des neuesten Jahres); `LEVELS["AT"]`, Schlüsselform `gkz`; Einlesen `SHAPE-ZIP` oder GeoJSON; Migration 067; `hosts.yaml` `www.statistik.at`; Vermerk | `a21f-grenzen-at` (Probelauf des Grenzbaus, Kachelgröße gemessen) |
| A21f-AT | 2 Tabellen | `data-gv-at` mit Filter (nach F1), `statistics_publishers`, Wörter der Ebenen AT, Leserregel OGD-Form, Schema AT, Kopfdatei im Import; `hosts.yaml` `data.statistik.gv.at` | `a21f-probe` erneut, dann Import |
| A21f-EU | 1 Grenzen | Lizenzeintrag (nach F3), Lader mit K4 und `paid_offer`, Schlüsselform `nuts`, Sätze `eu-nuts0`–`eu-nuts3` für 2021 und 2024, Prüfung der Flächen über Ebene 0, Maßstabsfilter, Migration; `hosts.yaml` GISCO | `a21f-grenzen-eu` |
| A21f-EU | 2 Tabellen | `eurostat_tables.yaml` und Adapter, Ebene aus der Liste, Trennung der Ebenen, Wahl der NUTS-Fassung, neue Zeichen; `hosts.yaml` `ec.europa.eu` | `a21f-probe` erneut, dann Import |

**Abhängigkeiten:**

- **A21d** (Karte, Route `/listed/{id}/table`, Legende, Vermerk in der Zuordnung): Ohne A21d sieht niemand die Blöcke;
  Bau, Import und Prüfung von A21f laufen ohne. Die Stellen von §3.4 in Kachelroute und Oberfläche baut A21d; A21f-EU
  schreibt nur die Daten (Klasse, Vermerk), die A21d liest.
- **A21e** (ältere Stände, Serien): Steiermark vor 2015, Wien-Umgebung vor 2017 und NUTS 2016 kommen mit A21e. A21f
  baut nur die Stände von §3.
- **A28 PR 2:** Rezepte nur für Ausnahmen, nicht für die OGD-Form.

---

## 9. Risiken

- data.gv.at spiegelt nicht alle OGD-Tabellen oder trägt eine andere Organisation; dann F1 Option 2. Die Probe zählt
  OGD-Tabellen und Herausgeber.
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
   Verbindung je Host, mindestens 1 s, Takt aus `hosts.yaml`, robots.txt gilt, höchstens 8 min):
   - **AT Tabellen:** Einträge der Organisation in data.gv.at, Formate, Hosts, Herausgeber, Zahl der OGD-Tabellen; für
     12 zufällige OGD-Tabellen (fester Seed) die Felder der Metadaten, Klassifikations- und Wertespalten des Kopfs und je
     Codeliste die Zahl der Codes, Präfix und Stellen der Nummer (`digits_5` heißt Gemeinden).
   - **AT Grenzen:** Typen des WFS nach Familie mit Zahl, erstem und letztem Stand; Formate; für den neuesten Stand der
     Gemeinden, Bezirke und Bundesländer Flächen, Felder, Stellen der Zahlenfelder, KB und Stützpunkte.
   - **EU Grenzen:** Dateilisten 2021 und 2024 nach Art, Maßstab, Bezugssystem, Ebene und Format; je Fassung und Ebene
     (1:1 Mio.) Flächen, Länder, KB, Stützpunkte, Felder.
   - **EU Tabellen:** Inhaltsverzeichnis nach Typ; sechs Datensätze (`demo_r_pjanaggr3`, `demo_r_d3dens`,
     `nama_10r_3gdp`, `demo_r_gind3`, `lfst_r_lfu3rt`, `demo_r_mlifexp`, in der Ausgabe Nummer 1–6) mit Version,
     Dimensionen, Zellen, Werten, KB, Zeichen, Codes von `geo` nach Ebene und NUTS-Fassung.
   - Je Teil die Antworten nach Code (`ok`, `status_<n>`, `robots`, `host_resting`, `too_large`, `unreadable`,
     `deadline`) und je Host Ruhe oder Verbot mit Grund.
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
$steps = 'python -m earthx.discovery.statistics_probe --drafts /tmp/table-drafts.json --json /run/a21f-probe-1.json && python -m earthx.jobs.table_harvest_trial --drafts /tmp/table-drafts.json --json /run/a21f-probe-2.json --no-boundaries'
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

**Erwartet:** Zeilen „AT CKAN: …“ mit Herausgebern, „AT Tabelle 1–12“, „AT WFS“ und je Familie eine Zeile, „EU
GISCO-Liste 2021/2024“, je Fassung vier Zeilen „NUTS … Ebene 0–3“, „EU NUTS-Codes je Jahr“, „EU Tabelle 1–6“,
„Anfragen je Teil“, „Ruhe und Verbote“, „Entwuerfe fuer Stufe 2“; danach die Zeilen von `table_harvest_trial` je
Tabelle und seine Summen. Dauer unter 20 min.

**Was ich danach brauche:** `a21f-probe.txt`, `a21f-probe-1.json`, `a21f-probe-2.json`. Daraus folgen F1 (spiegelt
data.gv.at die OGD-Tabellen, Name des Herausgebers), das Format für den Kern (SHAPE-ZIP oder GeoJSON), die Stände der
Grenzen AT, die Form der Codes (Präfix, Stellen) für die Leserregel, die Größen je Satz gegen F9, die NUTS-Fassung der
Tabellen (F8), die Zeichen von Eurostat (F12) und die Zeilen von `hosts.yaml` mit robots.txt.

---

## 11. Fragen an Otto

**F1 — Quelle der Tabellen AT**
1. `data-gv-at` einschalten, gefiltert auf die Organisation von Statistik Austria (**Empfehlung**: nutzt Harvest,
   Freigabe und Import von A21c unverändert).
2. Fester Adapter auf `data.statistik.gv.at`.
3. Erst die Probe abwarten, dann entscheiden.

**F2 — Tabellen EU**
1. Feste Liste in Git, Ebene je Zeile (**Empfehlung**).
2. Inhaltsverzeichnis von Eurostat als Quelle.
3. Liste jetzt, Katalog als eigene Aufgabe später.

**F3 — Abbildung von „nicht kommerziell“ für GISCO (Einstufung durch Otto)**
1. Eigener Eintrag in `terms.yaml`, Klasse K4: Anzeige bis `paid_offer`, kein Export (**Empfehlung, technisch**: die
   Logik gibt es schon).
2. Eigene Regel nur für Grenzsätze, unabhängig von K4.
3. Andere Einstufung (bitte nennen).

**F4 — Primärtexte (Zugang fehlt: `ec.europa.eu`, `eur-lex.europa.eu`, `data.statistik.gv.at`, `www.statistik.at`)**
1. Otto liest die vier Texte aus §6.3 und bestätigt Wortlaut und Vermerke im PR (**Empfehlung**).
2. Die Hosts für eine Cloud-Sitzung freigeben, die den Wortlaut zitiert.
3. Beides.

**F5 — Sprache des Vermerks GISCO in der Oberfläche (Oberflächentexte nur Englisch)**
1. Englischer Wortlaut nach GISCO in der Karte, Ottos deutscher Wortlaut in `boundaries.yaml`-Kommentar und Doku
   (**Empfehlung**).
2. Deutscher Wortlaut auch in der Karte, als Ausnahme.
3. Englisch in der Karte, Wortlaut gibt Otto vor.

**F6 — Wien**
1. Zwei Sätze der Gemeinden: mit Wien als `90001` und mit den 23 Gemeindebezirken; die Zuordnung wählt nach bester
   Übereinstimmung (**Empfehlung**, wenn die Probe Bezirke in den Grenzen zeigt).
2. Nur `90001`; Tabellen mit Gemeindebezirken treffen Wien nicht.
3. Nur Gemeindebezirke statt `90001`.

**F7 — Stände AT**
1. Jetzt nur der neueste Stand, ältere mit A21e (**Empfehlung**).
2. Zusätzlich 1.1.2014 (vor der Steiermark-Reform) schon in A21f-AT.
3. Alle Stände seit 2011.

**F8 — NUTS-Fassungen**
1. 2021 und 2024 (**Empfehlung**).
2. Nur 2024.
3. Zusätzlich 2016.

**F9 — Maßstab GISCO**
1. 1:1 Mio. (`01M`), gröber nur, wenn die größte Kachel über 500 KB liegt (**Empfehlung**).
2. Gleich 1:3 Mio. (`03M`).
3. Nach dem Probelauf entscheiden.

**F10 — Länder der NUTS-Sätze**
1. Alle Länder der Datei (EU, EFTA, Kandidaten) (**Empfehlung**).
2. Nur EU-27.

**F11 — OGD-Form**
1. Eine Leserregel für alle OGD-Tabellen, Rezepte nur für Ausnahmen (**Empfehlung**).
2. Rezepte je Tabelle (nach A28 PR 2).

**F12 — Kennzeichen von Eurostat**
1. Der Leser liest alte und neue Codes (**Empfehlung**).
2. Nur die neuen Codes ab 27.1.2025.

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
