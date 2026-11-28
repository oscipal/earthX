# Synthetische Raster je Eintrag

Je vollem Eintrag mit Profil eine Beschreibung `<dataset_id>.yaml` (`adr/0031` §5.2, §10.2; Plan
`docs/plans/m5/v3-allgemeine-pruefungen.md` §3). Die Tests schreiben das Raster daraus in ihr temporäres Verzeichnis
(`tests/catalog/synthetic_raster.py`); hier liegen keine Pixel. Kachelname, Lage und Werte sind erfunden: Die Kachel
liegt außerhalb des echten Rasters der Quelle, die Werte sind Zufall mit festem `seed`.

`tests/catalog/test_fixture_descriptions.py` verlangt eine Beschreibung je Eintrag mit Profil und hält sie gegen den
Eintrag (Assets, Klassen, Lage in der Ausdehnung).
