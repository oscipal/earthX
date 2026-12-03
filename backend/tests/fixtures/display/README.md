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
