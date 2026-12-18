# Harvest-Lauf 2026-12-17

## Quellen

- **bev-atom:** Funde 0, nicht ableitbar 0; Ergebnis ; warten –; kein Stapel
- **earth-search:** Funde 9, nicht ableitbar 0; Ergebnis needs_rule 4, ok 5; warten unknown_licence 4; Stapel 39 mit 3 Einträgen
- **fsdi-stac:** Funde 520, nicht ableitbar 0; Ergebnis needs_rule 104, ok 416; warten no_licence 59, not_granted 45; Stapel 40 mit 2 Einträgen
- **geosphere:** Funde 43, nicht ableitbar 0; Ergebnis ok 43; warten –; Stapel 41 mit 43 Einträgen
- **govdata:** Funde 177979, nicht ableitbar 0; Ergebnis needs_rule 12530, not_geodata 61685, ok 103764; warten no_access 3837, no_licence 125, not_granted 8385, unknown_licence 183; Stapel 43 mit 13371 Einträgen
- **opendata-swiss:** Funde 16166, nicht ableitbar 0; Ergebnis needs_rule 102, not_geodata 7644, ok 8420; warten no_access 102; Stapel 42 mit 42 Einträgen
- **govdata:** Hinweis, planmäßige Pause (kein Fehler): govdata: Lauf 117 (voll) interrupted (Seiten je Lauf erreicht (max_pages_per_run); der nächste Lauf setzt fort)

## Freigabe nach Regeln

- `2026-12-17-earth-search.yaml`: freigegeben (Regeln erfüllt); 3 Einträge, davon 0 mit Warnzeichen draußen; Stichprobe 0 von 3 Links bestanden. Rücknahme: `revoked_on: <Tag>` in dieser Datei.
- `2026-12-17-fsdi-stac.yaml`: bleibt pending (nach den Warnzeichen bleibt kein Eintrag); 2 Einträge, davon 2 mit Warnzeichen draußen; Stichprobe 0 von 0 Links bestanden.
- `2026-12-17-geosphere.yaml`: freigegeben (Regeln erfüllt); 43 Einträge, davon 3 mit Warnzeichen draußen; Stichprobe 0 von 18 Links bestanden. Rücknahme: `revoked_on: <Tag>` in dieser Datei.
- `2026-12-17-govdata.yaml`: bleibt pending (13371 Einträge, mehr als 5000); 13371 Einträge, davon 1160 mit Warnzeichen draußen; Stichprobe 15 von 30 Links bestanden.
- `2026-12-17-opendata-swiss.yaml`: freigegeben (Regeln erfüllt); 42 Einträge, davon 8 mit Warnzeichen draußen; Stichprobe 6 von 24 Links bestanden. Rücknahme: `revoked_on: <Tag>` in dieser Datei.

## Seit dem letzten Lauf automatisch veröffentlicht

50 Einträge. Zum Nachsehen:

- LIDAR Laserscanning-Punktwolke - 2024 — <https://opendata.swiss/de/dataset/lidar-laserscanning-punktwolke-2024> — `opendata-swiss/Geoinformation Kanton Zürich/opendata-swiss-open` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Agglo - Atlas historique - Zones occupées pendant la guerre de 1939-1945 — <https://opendata.swiss/de/dataset/agglo-atlas-historique-zones-occupees-pendant-la-guerre-de-1939-1945> — `opendata-swiss/Kanton Genf/opendata-swiss-open` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Höhenfixpunkt — <https://opendata.swiss/de/dataset/hohenfixpunkt> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Bodentypen — <https://opendata.swiss/de/dataset/bodentypen> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Lynx compartments — <https://data.geo.admin.ch/browser/index.html#/collections/ch.bafu.kompartimente-luchs> — `fsdi-stac/Federal Office for the Environment FOEN/opendata-swiss-by` (`approvals/2026-12-16-fsdi-stac.yaml`)
- Gebäudeadressen & PLZ Text/Symbol — <https://opendata.swiss/de/dataset/gebaudeadressen-plz-text-symbol> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Zivilschutzkataster Sektor — <https://opendata.swiss/de/dataset/zivilschutzkataster-sektor1> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Agglo - Évolution des zones d'affectation entre 2020 et 2024 — <https://opendata.swiss/de/dataset/agglo-evolution-des-zones-daffectation-entre-2020-et-2024> — `opendata-swiss/Kanton Genf/opendata-swiss-open` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Versickerungskarte — <https://opendata.swiss/de/dataset/versickerungskarte2> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Bodenkarten — <https://opendata.swiss/de/dataset/bodenkarten1> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)

## Linkprüfung

Fällig 20428, geprüft 16019: failed 3406, passed 4510, unchecked 8103; verborgen 3, zurück 508. Einzelheiten in `linkpruefung.md`.

## Kandidaten des vollen Wegs

- **bev-atom:** neu 0, geändert 0, unverändert 0, Zustand fortgeschrieben 0; übersprungen: –
- **earth-search:** neu 0, geändert 0, unverändert 0, Zustand fortgeschrieben 0; übersprungen: –
- **fsdi-stac:** neu 7, geändert 0, unverändert 45, Zustand fortgeschrieben 0; übersprungen: über dem Verify-Budget 275, kein lesbares Format 51, Lizenzstufe catalog 13, Verify gescheitert 2
- **geosphere:** neu 0, geändert 0, unverändert 0, Zustand fortgeschrieben 0; übersprungen: –
- **govdata:** neu 10, geändert 0, unverändert 88, Zustand fortgeschrieben 0; übersprungen: über dem Verify-Budget 1899, kein lesbares Format 124, nicht ablösbar 369, Lizenzstufe catalog 3, Verify gescheitert 50
- **opendata-swiss:** neu 18, geändert 0, unverändert 114, Zustand fortgeschrieben 0; übersprungen: Konto 1, über dem Verify-Budget 90, kein lesbares Format 2, nicht ablösbar 1, Lizenzstufe catalog 1, Verify gescheitert 41

| Quelle | Vorschlag ID | Titel | Format | Lizenz | Stufe | Freigabe |
|---|---|---|---|---|---|---|
| fsdi-stac | `ch.bafu.geochemischer-bodenatlas_schweiz_eisen` | Geochemical soil atlas of Switzerland: Iron | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| fsdi-stac | `ch.swisstopo.pixelkarte-farbe-pk200.noscale` | National Map 1:200'000 | cog | swisstopo: Nutzungsbedingungen für kostenlose Geodaten und Geodienste (OGD) | processing | nach Regeln |
| fsdi-stac | `ch.swisstopo.strassenkarte-200` | Road Map 1:200'000 | cog | swisstopo: Nutzungsbedingungen für kostenlose Geodaten und Geodienste (OGD) | processing | nach Regeln |
| fsdi-stac | `ch.bafu.wald-wasserverfuegbarkeit_pflanzen` | Water availability for plants | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| fsdi-stac | `ch.bazl.luftfahrtkarten-icao` | Aeronautical Chart ICAO Switzerland 1:500'000 | cog | swisstopo: Nutzungsbedingungen für kostenlose Geodaten und Geodienste (OGD) | processing | nach Regeln |
| fsdi-stac | `ch.bafu.landesforstinventar-vegetationshoehenmodell_sentinel` | Vegetation height model Sentinel NFI | cog | opendata.swiss: Freie Nutzung, Quellenangabe ist Pflicht | processing | nach Regeln |
| fsdi-stac | `ch.bafu.geochemischer-bodenatlas_schweiz_schwefel` | Geochemical soil atlas of Switzerland: Sulfur | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-187` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-81` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `b-plan-855-nassacker` | B-Plan 855 NASSACKER | geotiff | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-der-offshore-windenergie-fuer-12` | Modelldaten Ertragspotenzial der Offshore-Windenergie für die gesamte Nordsee, A | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modellierte-wasserstandsauslenkung-des-operationellen-159` | Modellierte Wasserstandsauslenkung des operationellen Zirkulationsmodells des BS | hdf5 | Creative Commons Attribution (ohne Versionsangabe) | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-84` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `b-plan-665-eichholz` | B-Plan 665 EICHHOLZ | geotiff | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-130` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-der-offshore-windenergie-fuer-8` | Modelldaten Ertragspotenzial der Offshore-Windenergie für die gesamte Nordsee, R | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-5` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| opendata-swiss | `orthophotos-2009-proche-infrarouge-pixel-10-cm` | Orthophotos 2009 Proche Infrarouge (Pixel 10 Cm) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `orthophotos-1968-pixel-50-cm` | Orthophotos 1968 (Pixel 50 Cm) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `pollution-de-l-air-immissions-no2-2023` | Pollution de l'air - Immissions NO₂ 2023 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `orthophotos-2020-pixel-10-cm` | Orthophotos 2020 (pixel 10 cm) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-pente-2019-pixel-0-5-m` | Mna Pente 2019 (Pixel 0.5 M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-relief-ombre-terrain-2005-pixel-25-et-50-metres` | MNA Relief Ombre Terrain 2005 (pixel 25 et 50 mètres) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `orthophotos-d-hiver-2011-pixel-5-cm` | Orthophotos d'hiver 2011 (pixel 5 cm) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `carte-sanson-1663` | Carte Sanson 1663 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-relief-ombre-surface-2013-pixel-50-cm` | Mna Relief Ombre Surface 2013 (Pixel 50 Cm) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `pollution-de-l-air-immissions-no2-2014` | Pollution de l'air - Immissions NO₂ 2014 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mns-modele-numerique-de-surface-2023-pixel-0-2-m` | Mns - Modele Numerique De Surface 2023 (Pixel 0.2 M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `analyse-climatique-2020-temperature-physiologique` | Analyse climatique 2020 - Température physiologique équivalente diurne 2020-2049 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `infrastructure-ecologique-indice-compile-de-composition` | Infrastructure écologique - Indice compilé de composition | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-exposition-agglo-2017-pixel-0-5-m` | Mna Exposition Agglo 2017 (Pixel 0.5 M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `analyse-climatique-2020-carte-de-l-evaluation-climato` | Analyse climatique 2020 - Carte de l'évaluation climato-écologique des potentiel | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `histo-carte-traite-turin-paris-annexe-03-1754` | Histo_Carte_Traite_Turin_Paris_Annexe_03_1754 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `pollution-de-l-air-immissions-no2-2021` | Pollution de l'air - Immissions NO₂ 2021 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `orthophotos-agglo-2018-proche-infrarouge-pixel-20-cm` | Orthophotos Agglo 2018 Proche Infrarouge (Pixel 20 Cm) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |

Dateien unter `backend/catalog/candidates/<Quelle>/`; herausnehmen über `blocked.yaml`.

## Anzeige

Erkannt 26354, dran 837, mit Block 2019; neue Blöcke 58, geprüft 134; nachgeprüft verborgen 0, zurück 0.
Stapel 12 in `backend/catalog/approvals/display/2026-12-17-1.yaml`: freigegeben nach Regeln.
Einzelheiten in `anzeige.md`.

Offene Befunde: `docs/harvest/befunde.md`. Dateien dieses Laufs: `docs/harvest/laeufe/2026-12-17/`.
