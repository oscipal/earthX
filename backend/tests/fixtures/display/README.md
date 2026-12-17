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
