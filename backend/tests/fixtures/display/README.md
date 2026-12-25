# Capabilities für die Probe der Kartendienste (A3)

Synthetisch, von Hand geschrieben für `docs/plans/anzeige/a3-kartendienste.md`; kein Dienst wurde abgerufen. Alle
Adressen liegen unter `example.org`. Die Tests ändern einzelne Stellen per Textersatz, um Fehlerfälle zu bauen.

- `wms-1.3.0.xml`: ein oberster benannter Layer mit zwei Kindern, CRS, Ausdehnung, Stil mit Legende und Attribution
  geerbt; ein Kind mit Maßstabsgrenzen.
- `wms-1.1.1.xml`: ein benannter Layer unter einem unbenannten, `SRS` mit mehreren Codes in einem Element,
  `LatLonBoundingBox`.
- `wmts.xml`: zwei Tile-Matrix-Sets (Web Mercator mit Kennungen `00`…`03` und eines in EPSG:25832), ein Layer mit
  REST-Vorlage samt Dimension und `GetTile` als KVP.
- `info/`: Antworten auf `GetFeatureInfo` für `docs/plans/anzeige/a13-wms-klick.md`: GeoJSON, die QGIS-Form von
  `text/xml`, eine leere Sammlung und eine Ausnahme des Dienstes. Auch sie sind von Hand geschrieben.
- `features/`: Antworten von Vektordiensten für A4b (`docs/plans/anzeige/a4b-a12c-vektoren.md` §4): Capabilities eines
  WFS 2.0.0 mit Seiten, `CountDefault`, GeoJSON und zwei Typen sowie eines WFS 1.1.0 ohne GeoJSON, die Antwort auf
  `RESULTTYPE=hits` mit Zahl und mit `unknown`, eine GML-Seite, eine GML-Seite in EPSG:2056 mit einem Bogen
  (`gml:Arc`) und einer Linie, eine Seite mit Dokumenttyp und externer Entität hinter
  den ersten 1024 Bytes, eine Ausnahme des Dienstes, die Liste der Sammlungen von OGC API Features (eine Sammlung von
  Features, eine Coverage) und zwei Seiten ihrer `items`, die erste mit `numberMatched` und `next`. Von Hand
  geschrieben; die Entität zeigt auf eine Datei, die der Leser nie öffnen darf.
- `features/wfs-2.0.0-xplan.xml`: Capabilities eines WFS 2.0.0 im Aufbau eines XPlan-Dienstes für die Zählung
  `a24-typen` (`docs/plans/anzeige/a24-typwahl-wfs.md` §3): vier Typen `BP_`/`FP_` im Namensraum von XPlanGML, zwei mit
  `MetadataURL` auf eine erfundene Kennung, INSPIRE-`ExtendedCapabilities` mit `SpatialDataSetIdentifier` und
  `Filter_Capabilities` mit `PropertyIsEqualTo` und `ImplementsResourceId`. Von Hand geschrieben; die Kennungen gibt es
  nicht.
- `features/wfs-2.0.0-keys.xml`: Capabilities eines WFS 2.0.0 mit vier Typen für die Typwahl über Schlüssel des
  Eintrags (`docs/plans/anzeige/a24-typwahl-wfs.md` §6.1): `MetadataURL` mit einer UUID, mit einer Kennung ohne UUID und
  zweimal mit derselben UUID (ohne und mit Bindestrichen), dazu Titel und ein Schlagwort. Von Hand geschrieben; die
  Kennungen gibt es nicht.

# Grenzen für die Statistik-Karte (A21a)

Synthetisch, von Hand geschrieben für `docs/plans/anzeige/a21-statistik-auf-der-karte.md` §4; keine Grenzdatei wurde
abgerufen. Die Schlüssel beginnen mit `099`, einem Land, das es nicht gibt; Formen und Namen sind erfunden. Die
Koordinaten liegen nur deshalb im Bereich von EPSG:25832, damit die Umrechnung nach EPSG:4326 und 3035 echt läuft.

- `boundaries/municipalities.geojson`: fünf Flächen in EPSG:25832 im Aufbau von VG250 (`ARS`, `GEN`, `GF`): drei
  Gemeinden, von denen zwei eine gemeinsame Kante haben; „Alpha“ mit einem Loch, das „Gamma“ füllt; „Beta“ mit einer
  Exklave, also ein Schlüssel zweimal; zu „Gamma“ ein Wasserteil mit `GF` 2, den der Filter weglässt. Die Fläche an
  Land ist 201 km². Die Tests schreiben daraus ein GeoPackage, auch im ZIP, und ändern einzelne Werte für die Fehlerfälle.
- `boundaries/at_municipalities.geojson`, `boundaries/at_districts.geojson` (A21f): GeoJSON in EPSG:31287 in der Form
  einer WFS-Antwort (`g_id`, `g_name`, `timeStamp`, benanntes CRS), fünf Quadrate zu 100 km² in einer Reihe. Gemeinden:
  zwei eines Landes `1`, drei Gemeindebezirke einer Stadt `9` (`90101`–`90301`). Bezirke: `101` über die ersten beiden,
  die Stadt ganz (`900`) und zugleich in drei Bezirken (`901`–`903`), also überlappend wie der Bezirkssatz von Statistik
  Austria (B6). Namen und Lage sind erfunden.

# Tabellen für die Statistik-Karte (A21b)

Synthetisch, von Hand geschrieben für `docs/plans/anzeige/a21-statistik-auf-der-karte.md` §5 und §16; keine Tabelle wurde
abgerufen. Die Schlüssel beginnen mit `99`, einem Land, das es nicht gibt (`excel_lost_zero.csv`: `0790…`, Kreisnummern, die es in Rheinland-Pfalz nicht gibt); Namen und Zahlen sind erfunden. Die Dateien
liegen mit LF im Repo; die Tests (`tests/earthx/processing/tables.py`) lesen sie mit CRLF wie die Statistikämter.

- `genesis_destatis_kreise.csv`: Tabellenausgabe im Aufbau von Destatis/Regionalstatistik: UTF-8 mit BOM, `;`, Vorspann mit
  Tabellencode und „Stichtag“, dreizeiliger Kopf (Messgröße, Untergruppe, Einheit), eine Summenzeile ohne Schlüssel,
  ein Land (`99`) und zwölf Kreise mit jedem Zeichen (`.`, `x`, `-`, `…`, `/`, `p`), Fuß mit Zeichenerklärung.
- `genesis_bayern_gemeinden.csv`: cp1252, Schlüssel und Name in einer Zelle, einzeiliger Kopf, „Gebietsstand: 01.01.2025“,
  kein Fuß.
- `genesis_sachsen_kreise_flat.csv`: Flat-File mit `_Code`/`_Label`-Paaren und einer Zeitspalte.
- `genesis_nrw_gemeinden.csv`: Schlüssel und Name getrennt, Jahre im Kopf, „Gebietsstand: 31.12.2024“.
- `genesis_destatis_laender_jahre.csv` (A21c §17.11): Tabellenausgabe von Destatis nach der Form, die `a21-probe` an
  echten Dateien gemessen hat: Vorspann aus fünf Einzelzellen, zweizeiliger Kopf mit leeren ersten Zellen, Ländernamen
  ohne Schlüssel, je Name vier Jahre in der zweiten Spalte, Zählwerte mit fünf Ziffern, Fuß aus Linie, Copyright und
  Zeichenerklärung.
- `bfs_gemeinden.csv`: `,` als Trenner, Punkt als Dezimalzeichen, Apostroph als Tausendertrenner, Strich und `…` als
  fehlend, BFS-Nummern.
- `excel_lost_zero.csv`: Schlüssel, deren führende Null Excel verloren hat (`7901…` statt `07901…`).
- `long_kreise.csv`: lange Form mit Spalten für Messgröße, Einheit und Zeit.

Dazu seit A21b PR 2 (§16.7) je eine Datei der übrigen Formate:

- `xlsx_kreise.xlsx`: Mappe mit einem Blatt nur Text, einem versteckten Blatt mit Schlüsseln und dem Blatt der zwölf
  Kreise (Schlüssel als Zahl, Kopf über zwei Spalten verbunden, ein Datum als Zeitpunkt, eine Formel, Zeichen als Text,
  `12,5` als Text) sowie einem Makro-Mitglied, das nie gelesen wird. Erzeugt von `xlsx_kreise()` in
  `tests/earthx/processing/tables.py`; ein Test hält Datei und Erzeuger gleich.
- `px_bfs_gemeinden.px`: PX im Aufbau des BFS, ISO-8859-1 nach `CODEPAGE`, zwölf Gemeinden mit Nummer in der Beschriftung
  (`......9901 Alphawil`), Summen „Schweiz“ und „- Testkanton“ ohne Schlüssel, `TIMEVAL`, Zeichen `".."`, `"..."`,
  `"-"`, `"x"`, ein Titel in zweiter Sprache, Bedeutungen der Zeichen im Kopf (`DATASYMBOL2`, `DATASYMBOLNIL`, eine davon
  auch in zweiter Sprache).
- `jsonstat_eurostat_nuts.json`: JSON-stat 2.0 im Aufbau von Eurostat mit NUTS-Codes eines Landes, das es nicht gibt
  (`ZZ`, `ZZ101` …), dem Aggregat `EU27_2020`, `role`, Einheit als Dimension und `status` (`c`, `:`, `p`, `e`).

Die Tests ändern einzelne Stellen per Textersatz, um Fehlerfälle zu bauen (abgeschnittener Kopf, doppelter Schlüssel,
Fußnote mit führender Zahl).
