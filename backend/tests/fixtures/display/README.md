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

# Grenzen für die Statistik-Karte (A21a)

Synthetisch, von Hand geschrieben für `docs/plans/anzeige/a21-statistik-auf-der-karte.md` §4; keine Grenzdatei wurde
abgerufen. Die Schlüssel beginnen mit `099`, einem Land, das es nicht gibt; Formen und Namen sind erfunden. Die
Koordinaten liegen nur deshalb im Bereich von EPSG:25832, damit die Umrechnung nach EPSG:4326 und 3035 echt läuft.

- `boundaries/municipalities.geojson`: fünf Flächen in EPSG:25832 im Aufbau von VG250 (`ARS`, `GEN`, `GF`): drei
  Gemeinden, von denen zwei eine gemeinsame Kante haben; „Alpha“ mit einem Loch, das „Gamma“ füllt; „Beta“ mit einer
  Exklave, also ein Schlüssel zweimal; zu „Gamma“ ein Wasserteil mit `GF` 2, den der Filter weglässt. Die Fläche an
  Land ist 201 km². Die Tests schreiben daraus ein GeoPackage, auch im ZIP, und ändern einzelne Werte für die Fehlerfälle.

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
- `bfs_gemeinden.csv`: `,` als Trenner, Punkt als Dezimalzeichen, Apostroph als Tausendertrenner, Strich und `…` als
  fehlend, BFS-Nummern.
- `excel_lost_zero.csv`: Schlüssel, deren führende Null Excel verloren hat (`7901…` statt `07901…`).
- `long_kreise.csv`: lange Form mit Spalten für Messgröße, Einheit und Zeit.

Die Tests ändern einzelne Stellen per Textersatz, um Fehlerfälle zu bauen (abgeschnittener Kopf, doppelter Schlüssel,
Fußnote mit führender Zahl).
