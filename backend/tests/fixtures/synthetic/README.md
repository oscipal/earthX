# Synthetische Raster je Eintrag

Je vollem Eintrag mit Profil eine Beschreibung `<dataset_id>.yaml` (`adr/0031` §5.2, §10.2; Plan
`docs/plans/m5/v3-allgemeine-pruefungen.md` §3). Die Tests schreiben das Raster daraus in ihr temporäres Verzeichnis
(`tests/catalog/synthetic_raster.py`); hier liegen keine Pixel. Kachelname, Lage und Werte sind erfunden: Eine Kachel
liegt außerhalb des echten Rasters der Quelle, ein Gitter ist ein kleines Stück davon, die Werte sind Zufall mit festem `seed`.

`tests/catalog/test_fixture_descriptions.py` verlangt eine Beschreibung je Eintrag mit Profil und hält sie gegen den
Eintrag (Assets, Klassen, Lage in der Ausdehnung).

Zwei Formen von `raster`: `size`, `blocksize` und `compress` beschreiben ein gekacheltes COG; `columns` und `rows`
beschreiben das Gitter eines Tages in einer NetCDF-Datei, wie sie die Einträge mit Format `netcdf-refs` lesen
(`docs/plans/m5/v8-meteo-grid.md` §4). Das Gitter ist immer LV95 mit Zellen gleicher Größe, `item.datetime` ist sein Tag.
