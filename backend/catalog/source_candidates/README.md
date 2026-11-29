# Quellen-Kandidaten

Kataloge, die ein Register nennt (heute der STAC Index), je Register ein Ordner und je Katalog eine Datei
`<slug>.yaml` (M5-21, `docs/plans/m5/m5-21-neue-quellen.md` §3.4). Geschrieben von `discovery registers` im Lauf
„EarthX Harvest“; nie im Image, nie von der Registry gelesen.

Eine Datei ist ein Vorschlag, keine Quelle: Eine Quelle entsteht nur als Datei unter `../sources/` (Ottos Freigabe,
`adr/0033` §4). Otto setzt `decision` auf `accepted` oder `rejected` (mit `reason`); der Schritt behält das und
erneuert nur die Angaben des Registers und `check` (Typ, STAC-Version, Konformitätsklassen, Fähigkeiten für den
allgemeinen STAC-Dialekt V9). Nennt das Register einen Katalog nicht mehr, bekommt die Datei `gone_on`; gelöscht wird
keine.
