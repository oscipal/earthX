# Harvest-Befunde

Offene und erledigte Befunde der Harvest-Läufe (`docs/plans/m5/m5-67-harvest-automatisch.md` §9). Der Lauf
`scripts/harvest-cycle.ps1` schreibt den Abschnitt „Offen, aus den Läufen“ bei jedem Lauf neu und hakt dort ab, was
nicht mehr auftritt. Die Abschnitte „Offen, von Hand“ und „Erledigt“ pflegen Otto und die Sessions.

**Für eine Session mit dem Auftrag „Arbeite die offenen Harvest-Befunde ab“:**

1. Diese Datei, den neuesten Ordner unter `docs/harvest/laeufe/` und die Freigabedateien in
   `backend/catalog/approvals/` lesen; Grundlagen `adr/0033` §8.5 und der Plan M5-67.
2. Je Befund die Ursache am Code und an den Laufdateien belegen. Regeldaten (`backend/catalog/geodata.yaml`,
   `flags.yaml`, `place_names.yaml`) und Code per Draft-PR ändern, mit Tests.
3. Nie eine Lizenz einstufen (`terms.yaml`), nie `blocked.yaml` oder `revoked_on` selbst setzen: als Vorschlag mit
   nummerierten Optionen an Otto.
4. Behobene Befunde von Hand nach „Erledigt“ verschieben und abhaken, mit Datum und PR.

Keine Personen, keine AOI, keine Hashes oder signierten Adressen in dieser Datei: das Repo ist öffentlich.

## Offen, von Hand

- [ ] **H-2026-11-24-02** · 2026-11-24 · govdata · Fehltreffer als Geodaten: „Gewerbesteuer: Steuerpflichtige …
  Kreise … (ab 2010)“ (Statistik Sachsen) und „Aktuelle Lage … Aachen zum Corona-Virus“. Beide veröffentlicht.
  Vorschlag: Plan M5-67 §12 (02). Stand 24.11. ([#408](https://github.com/oscipal/earthX/pull/408)): „Corona“ steht in
  `strong_not_geo_terms` (F14) und überstimmt die Ausdehnung von Aachen; „Betriebsstätten“ hält nicht mehr (01). Ob
  beide danach verborgen sind, zeigt der Classify-Auszug des ersten Laufs.
- [ ] **H-2026-11-24-05** · 2026-11-24 · govdata · Sächsisches Landesamt für Umwelt, Landwirtschaft und Geologie
  (LfULG): weiter 228 Funde `unknown_licence`; die Kurzform `dl-by-de/2.0` war nicht die Ursache. Braucht die
  wartenden Lizenzangaben aus dem ersten automatischen Lauf (`lizenzangaben.md`). Vorschlag: Plan M5-67 §12 (05).
- [ ] **H-2026-11-24-06** · 2026-11-24 · govdata · Kategorie falsch („Optical imagery“): Gemeindefinanzen
  („Auszahlungen …“, „Einzahlungen …“) und „[BfTMAP] KOPIE MItarbeiter als Dienst“. Braucht die Belege der
  Kategorie aus dem ersten automatischen Lauf (`warnzeichen.md`). Vorschlag: Plan M5-67 §12 (06).
- [ ] **H-2026-11-25-01** · 2026-11-25 · govdata · Links auf `datenregister.berlin.de/dataset/<id>` (402) führen auf das
  nicht-öffentliche Redaktionssystem des Berliner Portals (`403`), ihre Einträge bleiben ungeprüft und unsichtbar
  (M5-67 F17 = 1). Auf die öffentliche Seite `https://daten.berlin.de/datensaetze/<name>` umstellen; ob `<name>` dem
  CKAN-Namen entspricht, ist nicht belegt und braucht einen Browsertest von Otto. Eigene Aufgabe.

## Offen, aus den Läufen

Diesen Abschnitt schreibt jeder Lauf neu (zwischen den Markierungen); was nicht mehr auftritt, steht danach
abgehakt unter „Erledigt“.

<!-- auto:start -->
- [ ] **ANZEIGE SCHUTZ host inspire.brandenburg.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 7 durchgefallen, 128 ohne Antwort, 33 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host gdiserv.bayern.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 0 durchgefallen, 85 ohne Antwort, 33 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host geoportal.trier.de** · seit 2026-11-30 · zuletzt 2026-12-01 · 1 durchgefallen, 58 ohne Antwort, 39 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host geodaten.statistik.rlp.de** · seit 2026-11-30 · zuletzt 2026-12-01 · 0 durchgefallen, 68 ohne Antwort, 0 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host www.geoportal-schorfheide.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 0 durchgefallen, 23 ohne Antwort, 29 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host geoportal.muenchen.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 2 durchgefallen, 17 ohne Antwort, 26 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host www.geoportal-klosterlehnin.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 0 durchgefallen, 13 ohne Antwort, 18 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host www.wms.nrw.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 7 durchgefallen, 17 ohne Antwort, 3 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host www.lfu.bayern.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 1 durchgefallen, 13 ohne Antwort, 12 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host gis-suedeifel.de** · seit 2026-12-01 · zuletzt 2026-12-01 · 0 durchgefallen, 9 ohne Antwort, 14 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE SCHUTZ host wms.geo.sh.ch** · seit 2026-12-01 · zuletzt 2026-12-01 · 0 durchgefallen, 23 ohne Antwort, 0 bestanden; nichts freigegeben, nichts verborgen, liegt eher an der Prüfung.
- [ ] **ANZEIGE MUSTER alkisservices.krzn.de map-wms empty** · seit 2026-12-01 · zuletzt 2026-12-01 · 6 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER gdiserv.bayern.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 85 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geo4.service24.rlp.de map-wms empty** · seit 2026-12-01 · zuletzt 2026-12-01 · 6 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geodaten.statistik.rlp.de map-wms host_resting** · seit 2026-11-30 · zuletzt 2026-12-01 · 68 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geodienste-umwelt.hessen.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 7 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geoportal.muenchen.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 17 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geoportal.trier.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 58 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geoservice.norderstedt.de map-wms empty** · seit 2026-11-30 · zuletzt 2026-12-01 · 8 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geoservices.bayern.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 6 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER geoservices.krzn.de map-wms empty** · seit 2026-12-01 · zuletzt 2026-12-01 · 8 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER gis-suedeifel.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 8 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER gisportal-stmb.bayern.de map-wms empty** · seit 2026-12-01 · zuletzt 2026-12-01 · 6 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER inspire.brandenburg.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 128 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER inspire.brandenburg.de map-wms outside_not_empty** · seit 2026-11-30 · zuletzt 2026-12-01 · 6 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER kommisdd.dresden.de map-wms empty** · seit 2026-12-01 · zuletzt 2026-12-01 · 32 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER komserv4gdi.service24.rlp.de map-wms robots** · seit 2026-11-30 · zuletzt 2026-12-01 · 702 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER map.geo.gl.ch map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 5 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER umweltgeodienste.schleswig-holstein.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 9 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER wms.geo.sh.ch map-wms host_resting** · seit 2026-11-30 · zuletzt 2026-12-01 · 23 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.brandenburg-forst.de map-wms empty** · seit 2026-12-01 · zuletzt 2026-12-01 · 6 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-amt-beetzsee.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 10 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-amt-odervorland.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 7 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-beelitz.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 7 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-klosterlehnin.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 13 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-michendorf.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 7 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-niedergoersdorf.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 5 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-nuthetal.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 5 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.geoportal-schorfheide.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 22 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.lfu.bayern.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 12 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **ANZEIGE MUSTER www.wms.nrw.de map-wms host_resting** · seit 2026-12-01 · zuletzt 2026-12-01 · 17 Blöcke nicht bestanden; sie warten bzw. sind verborgen.
- [ ] **SCHUTZ www.gkd.bayern.de** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 1193 durchgefallen, 6501 ohne Antwort, 114 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `www.gkd.bayern.de/de/grundwasser/oberesstockwerk/kelheim/{x}`: 121 durchgefallen, 671 ohne Antwort, 0 bestanden
  - `www.gkd.bayern.de/de/grundwasser/chemie/kelheim/{x}`: 72 durchgefallen, 410 ohne Antwort, 0 bestanden
  - `www.gkd.bayern.de/de/grundwasser/oberesstockwerk/isar/{x}`: 68 durchgefallen, 348 ohne Antwort, 0 bestanden
  - `www.gkd.bayern.de/de/fluesse/biologie/kelheim/{x}`: 43 durchgefallen, 302 ohne Antwort, 18 bestanden
  - `www.gkd.bayern.de/de/grundwasser/oberesstockwerk/passau/{x}`: 47 durchgefallen, 285 ohne Antwort, 0 bestanden
  - und 63 weitere Muster, siehe `linkpruefung.md`
- [ ] **SCHUTZ opendata.schleswig-holstein.de** · seit 2026-12-01 · zuletzt 2026-12-01 · Host: 577 durchgefallen, 3658 ohne Antwort, 462 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `opendata.schleswig-holstein.de/dataset/{id}`: 331 durchgefallen, 2108 ohne Antwort, 273 bestanden
  - `opendata.schleswig-holstein.de/dataset/{x}`: 246 durchgefallen, 1550 ohne Antwort, 189 bestanden
- [ ] **SCHUTZ ckan.open.nrw.de** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 0 durchgefallen, 419 ohne Antwort, 205 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `ckan.open.nrw.de/dataset/{x}`: 0 durchgefallen, 419 ohne Antwort, 205 bestanden
- [ ] **SCHUTZ doi.org** · seit 2026-12-01 · zuletzt 2026-12-01 · Host: 546 durchgefallen, 0 ohne Antwort, 5 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `doi.org/{x}/{x}`: 546 durchgefallen, 0 ohne Antwort, 5 bestanden
- [ ] **SCHUTZ odlinfo.bfs.de** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 301 durchgefallen, 0 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `odlinfo.bfs.de/ODL/DE/themen/{x}/karte/_documents/{x}?id`: 301 durchgefallen, 0 ohne Antwort, 0 bestanden
- [ ] **SCHUTZ portal-chemnitz.opendata.arcgis.com** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 0 durchgefallen, 138 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `portal-chemnitz.opendata.arcgis.com/datasets/{x}`: 0 durchgefallen, 93 ohne Antwort, 0 bestanden
- [ ] **SCHUTZ geodienste.hamburg.de** · seit 2026-11-27 · zuletzt 2026-12-01 · Host: 99 durchgefallen, 0 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `geodienste.hamburg.de/{x}//{x}/{x}`: 73 durchgefallen, 0 ohne Antwort, 0 bestanden
  - `geodienste.hamburg.de/download?f&url`: 26 durchgefallen, 0 ohne Antwort, 0 bestanden
- [ ] **SCHUTZ opendata.soest.de** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 0 durchgefallen, 93 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `opendata.soest.de/dataset/{id}`: 0 durchgefallen, 93 ohne Antwort, 0 bestanden
- [ ] **SCHUTZ archiv.transparenz.hamburg.de** · seit 2026-11-27 · zuletzt 2026-12-01 · Host: 32 durchgefallen, 0 ohne Antwort, 49 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `archiv.transparenz.hamburg.de/hmbtgarchive/HMDK/{x}`: 32 durchgefallen, 0 ohne Antwort, 49 bestanden
- [ ] **SCHUTZ visualize.admin.ch** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 47 durchgefallen, 0 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `visualize.admin.ch/en/browse?dataSource&dataset&previous`: 33 durchgefallen, 0 ohne Antwort, 0 bestanden
- [ ] **SCHUTZ data.hub.geosphere.at** · seit 2026-11-30 · zuletzt 2026-12-01 · Host: 32 durchgefallen, 0 ohne Antwort, 11 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `data.hub.geosphere.at/dataset/{x}`: 32 durchgefallen, 0 ohne Antwort, 11 bestanden
- [ ] **SCHUTZ geoportal.aachen.de** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 41 durchgefallen, 0 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `geoportal.aachen.de/extern/?basemap&blop&hl&lang&layers&x&y&zl`: 27 durchgefallen, 0 ohne Antwort, 0 bestanden
- [ ] **SCHUTZ www.duva-server.de** · seit 2026-11-25 · zuletzt 2026-12-01 · Host: 0 durchgefallen, 38 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
  - `www.duva-server.de/{x}/dataset/{x}`: 0 durchgefallen, 38 ohne Antwort, 0 bestanden
- [ ] **SCHUTZ biel-bienne.mapplus.ch** · seit 2026-11-27 · zuletzt 2026-12-01 · Host: 29 durchgefallen, 0 ohne Antwort, 0 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
- [ ] **SCHUTZ www.bfs.admin.ch** · seit 2026-12-01 · zuletzt 2026-12-01 · Host: 11 durchgefallen, 0 ohne Antwort, 13 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
- [ ] **SCHUTZ www.stadt-muenster.de** · seit 2026-11-27 · zuletzt 2026-12-01 · Host: 17 durchgefallen, 0 ohne Antwort, 6 bestanden; nichts verborgen, nichts freigegeben, liegt eher an der Prüfung.
- [ ] **UNGEPRUEFT https://data.geo.so.ch?filter={id}** · seit 2026-11-27 · zuletzt 2026-12-01 · 154 Links ohne sichere Prüfung, ihre Einträge bleiben unsichtbar.
- [ ] **UNGEPRUEFT https://datenregister.berlin.de/dataset/{id}** · seit 2026-11-27 · zuletzt 2026-12-01 · 402 Links ohne sichere Prüfung, ihre Einträge bleiben unsichtbar.
- [ ] **UNGEPRUEFT https://map.bern.ch/geoportal/#/produkt/{id}** · seit 2026-11-27 · zuletzt 2026-12-01 · 208 Links ohne sichere Prüfung, ihre Einträge bleiben unsichtbar.
- [ ] **UNGEPRUEFT https://metadata.geo.sg.ch/produkte/{id}** · seit 2026-11-27 · zuletzt 2026-12-01 · 47 Links ohne sichere Prüfung, ihre Einträge bleiben unsichtbar.
- [ ] **UNGEPRUEFT https://mobilithek.info//offers/{id}** · seit 2026-11-27 · zuletzt 2026-12-01 · 1546 Links ohne sichere Prüfung, ihre Einträge bleiben unsichtbar.
- [ ] **UNGEPRUEFT https://www.agi.dij.be.ch/de/start/geoportal/geodaten/detail.html?type=geoproduct&code={c** · seit 2026-11-27 · zuletzt 2026-12-01 · 211 Links ohne sichere Prüfung, ihre Einträge bleiben unsichtbar.
- [ ] **UNGEPRUEFT https://www.kiel.de/opendata/index.php?id={id}** · seit 2026-11-27 · zuletzt 2026-12-01 · 70 Links ohne sichere Prüfung, ihre Einträge bleiben unsichtbar.
- [ ] **MUSTER registry.gdi-de.org/id/de.nw/{x}** · seit 2026-12-01 · zuletzt 2026-12-01 · 6 durchgefallen, 1093 nicht prüfbar, 594 bestanden. Beispiele: „govdata.0e425a62-7530-4d8e-8d51-b2831f174da8“ <https://registry.gdi-de.org/id/de.nw/ab33f464-9383-47e7-be90-f9e3eb7c53e8>; „govdata.12491916-878f-4ded-b1bf-6d2f4558b82d“ <https://registry.gdi-de.org/id/de.nw/WUP-GUID_564ca269-91cb-4f14-b084-99d0032819d4>; „govdata.1fd2de6e-3518-47d2-96ef-d985ad30bd79“ <https://registry.gdi-de.org/id/de.nw/cf69982f-a3cf-4541-9853-37e538d19da5>
- [ ] **WARNZEICHEN W1 fsdi-stac** · seit 2026-11-25 · zuletzt 2026-12-01 · 2 Einträge warten. Beispiele: „HQStat flood statistics“ <https://data.geo.admin.ch/browser/index.html#/collections/ch.bafu.hydrologie-hochwasserstatistik>; „NQStat low-flow statistics“ <https://data.geo.admin.ch/browser/index.html#/collections/ch.bafu.hydrologie-niedrigwasserstatistik>
- [ ] **WARNZEICHEN W7 geosphere** · seit 2026-11-29 · zuletzt 2026-12-01 · 3 Einträge warten. Beispiele: „TAG“ <https://data.hub.geosphere.at/dataset/klima-v1-1d>; „STD“ <https://data.hub.geosphere.at/dataset/klima-v1-1h>; „MON“ <https://data.hub.geosphere.at/dataset/klima-v1-1m>
- [ ] **WARNZEICHEN W1 govdata** · seit 2026-11-25 · zuletzt 2026-12-01 · 13 Einträge warten. Beispiele: „Statistisches Jahrbuch 2015 - Bottrop“ <https://www.govdata.de/suche/daten/statistisches-jahrbuch-2015-bottrop81f57>; „LRVTwin: Standardbahn - Statistiken zu Messfahrten“ <https://mobilithek.info//offers/859831730563682304>; „govdata.11a29574-214f-4b83-a569-8844eb75fd86“
- [ ] **WARNZEICHEN W2 govdata** · seit 2026-11-25 · zuletzt 2026-12-01 · 17 Einträge warten. Beispiele: „Bevölkerungsstand 2023 / Bevölkerung 65 Jahre und älter, Veränderung gegenüber 2“ <https://www.geoportal.rlp.de/map?LAYER%5Bzoom%5D=1&LAYER%5Bid%5D=86329>; „Unfallatlas“ <https://unfallatlas.statistikportal.de/?BL=HE>; „Entnahme“ <https://www.govdata.de/suche/daten/entnahme6f9b7>
- [ ] **WARNZEICHEN W3 govdata** · seit 2026-11-30 · zuletzt 2026-12-01 · 2 Einträge warten. Beispiele: „Geologische Karte 1: 50'' - Tektonik“ <https://www.umwelt.sachsen.de/umwelt/geologie/index.html>; „Haltestellen RMV“ <https://opendata.rmv.de/site/start.html>
- [ ] **WARNZEICHEN W4 govdata** · seit 2026-11-25 · zuletzt 2026-12-01 · 11 Einträge warten. Beispiele: „ATKIS-DGM 1“ <https://hvbg.hessen.de/landesvermessung/geotopographie/3d-daten/digitale-gelaendemodelle>; „Förderung nach dem Stipendiumprogramm-Gesetz (Deutschlandstipendium)“ <https://www.govdata.de/suche/daten/forderung-nach-dem-stipendiumprogramm-gesetz-deutschlandstipendium312ed>; „Wanderungsstatistik“ <https://www.govdata.de/suche/daten/wanderungsstatistikcf9b3>
- [ ] **WARNZEICHEN W5 govdata** · seit 2026-11-25 · zuletzt 2026-12-01 · 20 Einträge warten. Beispiele: „DELFI-Realtime SIRI ET (Test)“ <https://mobilithek.info//offers/754669461266382848>; „Flächenentwicklungsplan für deutsche Seegebiete 2024 Draft“ <https://mobilithek.info//offers/-3460808345040004682>; „Görlitz Rail Test Center CV Dataset 2024 (RailGoerl24)“ <https://mobilithek.info//offers/-2671679833264802437>
- [ ] **WARNZEICHEN W6 govdata** · seit 2026-11-25 · zuletzt 2026-12-01 · 14 Einträge warten. Beispiele: „govdata.11a29574-214f-4b83-a569-8844eb75fd86“; „govdata.20381ca5-8266-4057-a915-c89747286e2a“; „govdata.3f06a322-7f94-4af1-8cce-e9de6c4adcf3“
- [ ] **WARNZEICHEN W1 opendata-swiss** · seit 2026-11-25 · zuletzt 2026-12-01 · 1 Einträge warten. Beispiele: „Einsatzstatistik Rettungsdienst Zug (RDZ)“ <https://opendata.swiss/de/dataset/einsatzstatistik-rettungsdienst-zug-rdz>
- [ ] **WARNZEICHEN W2 opendata-swiss** · seit 2026-11-29 · zuletzt 2026-12-01 · 1 Einträge warten. Beispiele: „Installations de production d’électricité“ <https://opendata.fr.ch/explore/dataset/08_02_production_energie_par_type/>
- [ ] **WARNZEICHEN W4 opendata-swiss** · seit 2026-11-25 · zuletzt 2026-12-01 · 1 Einträge warten. Beispiele: „Baumkronenbedeckung in Siedlungsarealen der Gemeinden“ <https://opendata.swiss/de/dataset/baumkronenbedeckung-in-siedlungsarealen-der-gemeinden>
- [ ] **LIZENZ mdd-nrw-nutzungsbedingungen** · seit 2026-11-25 · zuletzt 2026-12-01 · 27 Funde warten auf eine Einstufung von Otto.
- [ ] **LIZENZ Nutzung der Daten nur nach Rücksprache mit dem Dateneigentüm** · seit 2026-11-27 · zuletzt 2026-12-01 · 7 Funde warten auf eine Einstufung von Otto.
- [ ] **LIZENZ Alle veröffentlichten Statistiken - jeweils mit Stand 31.12.** · seit 2026-11-30 · zuletzt 2026-12-01 · 3 Funde warten auf eine Einstufung von Otto.
- [ ] **LIZENZ AGB siehe WWW.Shell-Autohof.de** · seit 2026-11-30 · zuletzt 2026-12-01 · 2 Funde warten auf eine Einstufung von Otto.
- [ ] **LIZENZ Die Landemeldestelle für den Verkehrswarndienst Baden-Württe** · seit 2026-11-30 · zuletzt 2026-12-01 · 2 Funde warten auf eine Einstufung von Otto.
- [ ] **LIZENZ Nutzungsbedingungen: Es gelten die Lizenzbedingungen der Cre** · seit 2026-11-30 · zuletzt 2026-12-01 · 2 Funde warten auf eine Einstufung von Otto.
- [ ] **LIZENZ Veröffentlichung mit freundlicher Genehmigung der P+R Park &** · seit 2026-11-30 · zuletzt 2026-12-01 · 2 Funde warten auf eine Einstufung von Otto.
- [ ] **LIZENZ Weitergabe unter gleichen Bedingungen — Wenn Sie das Materia** · seit 2026-11-30 · zuletzt 2026-12-01 · 2 Funde warten auf eine Einstufung von Otto.
<!-- auto:end -->

## Lesehilfe: Notizen der Raster-Dateien in `anzeige.md` (A14)

Was die Probe `raster-file`, der Schritt und der Worker zählen (`docs/plans/anzeige/a14-raster-dateien.md` §5.2–§5.4,
A14a F3). Kein Befund für sich: Ein Befund ist ein Host oder Profil, bei dem eine Notiz auffällt.

- `landing_page`: Der Link führt auf eine Seite statt auf eine Datei (Inhaltstyp der `HEAD`-Antwort oder `<html` in den
  ersten Bytes). Gezählt je Host; viele bei einem Host sind ein Hinweis an die Quelle, kein Fehler der Plattform.
- `not_raster` mit Typ (`pdf`, `xml`, `csv`, `json`, `png`, `jpeg`, `gzip`, `signature`, `empty`, `unknown`): Datei, aber
  kein Raster dieses Profils. Gezählt je Host.
- `raster_zip`: ein ZIP hinter einer Raster-Ressource; gezählt, bis A14g es entpackt. `zip_many` (mehr als ein Raster
  im ZIP) gibt es erst mit A14g.
- `raster_cube`: NetCDF oder HDF5 hinter einer `raster-file`-Ressource; wartet auf A14c.
- `many_files`: Ein Eintrag hat mehrere Raster-Adressen; die Warteschlange hält ihn (Mosaik, A14f).
- `too_large`: Kopie über 2 GB, oder eine Datei über 2 GB, die nicht direkt mit internen Übersichten lesbar ist (F4).
- `no_georef`, `crs_unknown`: TIFF ohne GeoKeys bzw. ohne EPSG-Code (Abbruchregel 11).
- `convert_pending`: Der Block wartet auf seinen Auftrag im Worker; `store_full`: Der Auftrag passt nicht unter den
  Deckel `EARTHX_DISPLAY_STORE_CAP_GB` und wartet, kleinere laufen weiter.
- Codes des Workers mit Detail, z. B. `format_unknown` mit `head:html` oder `head:binary`: In der geladenen Datei
  fand der Worker kein lesbares Raster; das Detail sagt, wie ihre ersten Bytes aussahen.

## Erledigt

- [x] **H-2026-11-24-07** · 2026-11-24 · Lauf · Der erste Probelauf brach nach `spellings` ab: `spellings.yaml` war mit
  YAML-Ankern geschrieben (eine `date` in mehreren Zeilen), der Lader lehnte sie ab („an anchor is not allowed (line 8)“).
  Erledigt 24.11.2026 (Fix 1, [#414](https://github.com/oscipal/earthX/pull/414), Plan M5-67 §22): `dump_yaml` schreibt ohne Anker und liest sein Ergebnis zurück; alle
  Schreiber des Laufs geprüft; Integrationstest über alle Schritte.
- [x] **H-2026-11-24-08** · 2026-11-24 · Lauf · Eine planmäßige Pause von `harvest` (govdata: Seiten je Lauf erreicht)
  galt als „Harvest gescheitert“. Erledigt 24.11.2026 (Fix 1): Exit-Code 75 ist Erfolg, nur ein Hinweis im Bericht; das
  Skript wertet nur Exit-Codes aus (Auslegung A24 im Plan §22).
- [x] **H-2026-11-24-09** · 2026-11-24 · Lauf · Fenster, `fehler.log` und PR-Text nannten bei einem Abbruch nur den Schritt,
  nicht die Fehlerzeile. Erledigt 24.11.2026 (Fix 1): jeder Schritt hängt die Zeile an, die sagt warum.
- [x] **H-2026-11-24-10** · 2026-11-24 · Lauf · Ein zweiter Lauf am selben Tag stieß auf Branch und Draft-PR des ersten.
  Erledigt 24.11.2026 (Fix 1): Branch `harvest/<Tag>-<Uhrzeit>`; Draft-PRs gescheiterter Läufe schließt der nächste Lauf
  selbst und löscht ihre Branches.
- [x] **H-2026-11-24-01** · 2026-11-24 · govdata · Regel R-G: „Betriebsstätte(n)“ ist als Geo-Begriff zu breit; es
  soll nur zusammen mit PRTR halten. Beispiel: die Steuerstatistik von Destatis wurde dadurch gehalten;
  `PRTR_Betriebsstaetten_RLP` muss Geodaten bleiben. Vorschlag: Plan M5-67 §12 (01).
  Erledigt 24.11.2026 ([#408](https://github.com/oscipal/earthX/pull/408)): die vier Begriffe gestrichen, `prtr` hält weiter.
- [x] **H-2026-11-24-04** · 2026-11-24 · opendata-swiss · Identitas AG: „Katzen – Verteilung pro Gemeinde“ und
  „Ziegen – Verteilung pro Kanton“ sind nicht verborgen wie die übrigen Funde dieses Herausgebers (Stapel 6,
  `ok: false`, veröffentlicht). Vorschlag: Plan M5-67 §12 (04).
  Erledigt 24.11.2026 ([#408](https://github.com/oscipal/earthX/pull/408)): Ausdehnung hält keine Funde von Herausgebern ohne
  Geodaten mehr; ein starkes Signal hält weiter, dann greift W2. Der nächste Bericht verbirgt die beiden.
- [x] **H-2026-11-24-03** · 2026-11-24 · opendata-swiss · „Bibliothekenstatistik der Öffentlichen Bibliotheken im
  Kanton Thurgau (2005-2019)“ wird nicht als Nicht-Geodaten erkannt (in der Stichprobe von Stapel 6 mit `ok: false`,
  veröffentlicht). Vorschlag: Plan M5-67 §12 (03). Stand 24.11. ([#408](https://github.com/oscipal/earthX/pull/408)):
  `bibliothekenstatistik` ist Nicht-Geo-Begriff und Warnzeichen W1 hält solche Funde aus dem Stapel; die Ausdehnung
  „Kanton Thurgau“ hält den schon veröffentlichten Fund aber weiter. Offen bis F14 im Plan.
  Erledigt 24.11.2026 ([#408](https://github.com/oscipal/earthX/pull/408), F14 = 1): `bibliothekenstatistik` steht in
  `strong_not_geo_terms` und überstimmt die Ausdehnung; der nächste Bericht verbirgt den Fund.
- [x] **SCHUTZ www.govdata.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ www.geoportal.rlp.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ registry.gdi-de.org** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ open.bydata.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ open.rlp.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ mobilithek.info** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ datenregister.berlin.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ www.agi.dij.be.ch** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ map.bern.ch** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ data.geo.so.ch** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ opendata.herne.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ geodatenkatalog.frankfurt.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ metadata.geo.sg.ch** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ opendata.ruhr** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ www.geocat.ch** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ www.kiel.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ opendata-duisburg.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ www.geoportal.hessen.de** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ Weitere Informationen zu den Daten und Veröffentlichungen er** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ https://data-lra-cha.opendata.arcgis.com/api/feed/dcat-ap/3.** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ https://www.offenedaten-wuppertal.de/page/nutzungsbedingunge** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ Es gelten keine Zugriffsbeschränkungen** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ http://inspire.ec.europa.eu/metadata-codelist/LimitationsOnP** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ https://opendata.kreis-borken.de/pages/datenschutz** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ Der Zugang zu den Daten ist nach § 3 des Informationsfreihei** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **LIZENZ Es erfolgt ein kompletter Haftungsausschluss. Es wird keiner** · 2026-11-25 bis 2026-11-27 · im Lauf vom 2026-11-27 nicht mehr aufgetreten
- [x] **SCHUTZ www.offenedaten-wuppertal.de** · 2026-11-27 bis 2026-11-29 · im Lauf vom 2026-11-29 nicht mehr aufgetreten
- [x] **MUSTER www.govdata.de/suche/daten/{x}** · 2026-11-27 bis 2026-11-29 · im Lauf vom 2026-11-29 nicht mehr aufgetreten
- [x] **MUSTER www.geoportal.rlp.de/map?LAYER%5Bid%5D&LAYER%5Bzoom%5D** · 2026-11-27 bis 2026-11-29 · im Lauf vom 2026-11-29 nicht mehr aufgetreten
- [x] **MUSTER open.bydata.de/datasets/{id}** · 2026-11-27 bis 2026-11-29 · im Lauf vom 2026-11-29 nicht mehr aufgetreten
- [x] **SCHUTZ www.daten.bmfsfj.de** · 2026-11-25 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **STAPEL fsdi-stac 16** · 2026-11-29 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ http://dcat-ap.de/def/licenses/dl-by-nc-de/1.0** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ https://www.wuppertal.de/service/impressum.php** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ This dataset results from the joint project 'mDRONES4rivers'** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ Die Daten werden fortlaufend aktualisiert. Trotz sorgfältige** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ http://dcat-ap.de/def/licenses/bsd** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ https://sentinel.esa.int/documents/247904/690755/Sentinel_Da** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ Bei den Daten handelt es sich um Rohdaten der RFID-Sensoren.** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **LIZENZ -** · 2026-11-27 bis 2026-11-30 · im Lauf vom 2026-11-30 nicht mehr aufgetreten
- [x] **ANZEIGE SCHUTZ host mdi.niedersachsen.de** · 2026-11-30 bis 2026-12-01 · im Lauf vom 2026-12-01 nicht mehr aufgetreten
- [x] **ANZEIGE SCHUTZ host geoservice.norderstedt.de** · 2026-11-30 bis 2026-12-01 · im Lauf vom 2026-12-01 nicht mehr aufgetreten
- [x] **ANZEIGE MUSTER geoportal.trier.de map-wms empty** · 2026-11-30 bis 2026-12-01 · im Lauf vom 2026-12-01 nicht mehr aufgetreten
- [x] **ANZEIGE MUSTER geoserver.digitale-mrn.de map-wms empty** · 2026-11-30 bis 2026-12-01 · im Lauf vom 2026-12-01 nicht mehr aufgetreten
- [x] **ANZEIGE MUSTER inspire.brandenburg.de map-wms unreachable** · 2026-11-30 bis 2026-12-01 · im Lauf vom 2026-12-01 nicht mehr aufgetreten
- [x] **SCHUTZ www.govdata.de** · 2026-11-29 bis 2026-12-01 · im Lauf vom 2026-12-01 nicht mehr aufgetreten
