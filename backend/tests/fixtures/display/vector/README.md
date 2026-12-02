# Vektorkachel-Fixture (adr/0039 A4)

`points.pmtiles` ist ein winziges PMTiles-v3-Archiv mit Mapbox-Vector-Tiles (gzip), Zoom 0 bis 8. Es ist vollständig
synthetisch: 50 Zufallspunkte (fester Seed) in einem Kasten von 1° × 1° nahe 8°E 49°N, Eigenschaft `class` mit den
drei Werten `a`, `b`, `c`. Es enthält keine Daten aus einer Quelle und keine Lizenzfragen; die Koordinaten sind
erfunden und bezeichnen keine echte Fläche.

Erzeugt mit `tippecanoe` v2.49.0 aus einer GeoJSON-Datei mit den Punkten (`FeatureCollection`, `Point`-Features):

```
tippecanoe -z8 -Z0 -l data --force -o points.pmtiles points.geojson
```

Die GeoJSON-Datei liegt nicht im Repository, nur das Ergebnis. Gelesen wird es von
`backend/tests/earthx/readers/test_pmtiles.py` mit `earthx.readers.pmtiles` und `earthx.readers.mvt`.
