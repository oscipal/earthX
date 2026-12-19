# Harvest-Lauf 2026-12-19

## Quellen

- **earth-search:** Funde 9, nicht ableitbar 0; Ergebnis needs_rule 4, ok 5; warten unknown_licence 4; Stapel 44 mit 3 Einträgen
- **fsdi-stac:** Funde 520, nicht ableitbar 0; Ergebnis needs_rule 104, ok 416; warten no_licence 59, not_granted 45; Stapel 45 mit 5 Einträgen
- **geosphere:** Funde 43, nicht ableitbar 0; Ergebnis ok 43; warten –; Stapel 46 mit 43 Einträgen
- **govdata:** Funde 181586, nicht ableitbar 0; Ergebnis needs_rule 12587, not_geodata 61813, ok 107186; warten no_access 3867, no_licence 127, not_granted 8407, unknown_licence 186; Stapel 48 mit 6692 Einträgen
- **opendata-swiss:** Funde 16168, nicht ableitbar 0; Ergebnis needs_rule 102, not_geodata 7646, ok 8420; warten no_access 102; Stapel 47 mit 33 Einträgen
- **bev-atom:** Harvest gescheitert: Der Harvest endete mit Fehler (Exit-Code 1). Grund: Stand der Quelle: gültig 0 (davon Ausdehnung unbekannt 0), ungültig 672 (ohne gültigen Link 672) Bericht übersprungen: ohne Ernte entfällt er in diesem Lauf.
- **govdata:** Hinweis, planmäßige Pause (kein Fehler): govdata: Lauf 124 (voll) interrupted (Seiten je Lauf erreicht (max_pages_per_run); der nächste Lauf setzt fort)

## Freigabe nach Regeln

- `2026-12-19-earth-search.yaml`: freigegeben (Regeln erfüllt); 3 Einträge, davon 0 mit Warnzeichen draußen; Stichprobe 0 von 3 Links bestanden. Rücknahme: `revoked_on: <Tag>` in dieser Datei.
- `2026-12-19-fsdi-stac.yaml`: freigegeben (Regeln erfüllt); 5 Einträge, davon 2 mit Warnzeichen draußen; Stichprobe 3 von 3 Links bestanden. Rücknahme: `revoked_on: <Tag>` in dieser Datei.
- `2026-12-19-geosphere.yaml`: freigegeben (Regeln erfüllt); 43 Einträge, davon 3 mit Warnzeichen draußen; Stichprobe 0 von 18 Links bestanden. Rücknahme: `revoked_on: <Tag>` in dieser Datei.
- `2026-12-19-govdata.yaml`: bleibt pending (6692 Einträge, mehr als 5000); 6692 Einträge, davon 1689 mit Warnzeichen draußen; Stichprobe 14 von 30 Links bestanden.
- `2026-12-19-opendata-swiss.yaml`: freigegeben (Regeln erfüllt); 33 Einträge, davon 8 mit Warnzeichen draußen; Stichprobe 3 von 25 Links bestanden. Rücknahme: `revoked_on: <Tag>` in dieser Datei.

## Seit dem letzten Lauf automatisch veröffentlicht

58 Einträge. Zum Nachsehen:

- Waldreservate — <https://opendata.swiss/de/dataset/waldreservate8> — `opendata-swiss/Luzern: Dienststelle Landwirtschaft und Wald/opendata-swiss-open` (`approvals/2026-12-17-opendata-swiss.yaml`)
- Agglo - Zones d'affectation simplifiée - 2010 — <https://opendata.swiss/de/dataset/agglo-zones-daffectation-simplifiee-2010> — `opendata-swiss/Kanton Genf/opendata-swiss-open` (`approvals/2026-12-17-opendata-swiss.yaml`)
- National Map 1:25'000 — <https://data.geo.admin.ch/browser/index.html#/collections/ch.swisstopo.swiss-map-raster25> — `fsdi-stac/Federal Office of Topography - swisstopo/swisstopo-ogd` (`approvals/2026-12-16-fsdi-stac.yaml`)
- Vereine der Stadt Zug — <https://opendata.swiss/de/dataset/vereine-der-stadt-zug> — `opendata-swiss/Stadt Zug/opendata-swiss-by` (`approvals/2026-12-17-opendata-swiss.yaml`)
- Toitures végétalisées — <https://opendata.swiss/de/dataset/toitures-vegetalisees> — `opendata-swiss/Stadt Genf/opendata-swiss-open` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Historische Karte Luzern (1861) — <https://opendata.swiss/de/dataset/historische-karte-luzern-1861> — `opendata-swiss/AGIS Service Center Kanton Aargau/opendata-swiss-open` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Agglo - Tâche urbaine 2026 — <https://opendata.swiss/de/dataset/agglo-tache-urbaine-2026> — `opendata-swiss/Kanton Genf/opendata-swiss-open` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Mobil- und Rundfunkantenne — <https://opendata.swiss/de/dataset/mobil-und-rundfunkantenne> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Risikostufen — <https://opendata.swiss/de/dataset/risikostufen> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)
- Motorfahrzeugfreie Kernzone Innenstadt — <https://opendata.swiss/de/dataset/motorfahrzeugfreie-kernzone-innenstadt> — `opendata-swiss/Kanton Basel-Stadt/opendata-swiss-by` (`approvals/2026-12-16-opendata-swiss.yaml`)

## Linkprüfung

Fällig 19709, geprüft 16716: failed 870, passed 4089, unchecked 11757; verborgen 12, zurück 506. Einzelheiten in `linkpruefung.md`.

## Kandidaten des vollen Wegs

- **earth-search:** neu 0, geändert 0, unverändert 0, Zustand fortgeschrieben 0; übersprungen: –
- **fsdi-stac:** neu 8, geändert 2, unverändert 51, Zustand fortgeschrieben 1; übersprungen: über dem Verify-Budget 266, kein lesbares Format 49, Lizenzstufe catalog 13, Verify gescheitert 1
- **geosphere:** neu 0, geändert 0, unverändert 0, Zustand fortgeschrieben 0; übersprungen: –
- **govdata:** neu 15, geändert 0, unverändert 88, Zustand fortgeschrieben 0; übersprungen: Konto 1, über dem Verify-Budget 2040, kein lesbares Format 128, nicht ablösbar 914, Lizenzstufe catalog 3, Verify gescheitert 44
- **opendata-swiss:** neu 16, geändert 2, unverändert 132, Zustand fortgeschrieben 0; übersprungen: über dem Verify-Budget 72, kein lesbares Format 2, nicht ablösbar 1, Lizenzstufe catalog 1, Verify gescheitert 42

| Quelle | Vorschlag ID | Titel | Format | Lizenz | Stufe | Freigabe |
|---|---|---|---|---|---|---|
| fsdi-stac | `ch.meteoschweiz.ogd-radar-precip` | Radar products precipitation - PRECIP, PRECIP-SV (Side View) and CombiPrecip (CP | hdf5 | Creative Commons Attribution (ohne Versionsangabe) | processing | nach Regeln |
| fsdi-stac | `ch.bafu.landesforstinventar-vegetationshoehenmodell` | Vegetation height model NFI | cog | opendata.swiss: Freie Nutzung, Quellenangabe ist Pflicht | processing | nach Regeln |
| fsdi-stac | `ch.bafu.wald-foehnhaeufigkeit_jahr` | Frequency of Föhn in the year, period variable (maximum 1969-2013) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| fsdi-stac | `ch.bafu.erosion-gruenland_bodenabtrag` | Monthly soil erosion risk maps for Swiss permanent grassland, with average soil  | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| fsdi-stac | `ch.swisstopo.swiss-map-raster25` | National Map 1:25'000 | cog | swisstopo: Nutzungsbedingungen für kostenlose Geodaten und Geodienste (OGD) | processing | nach Regeln |
| fsdi-stac | `ch.bafu.wald-niederschlag_sommer_2085_maessig` | Precipitation sum June-August, period 2070-2099, Scenario RCP 4.5 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| fsdi-stac | `ch.blw.gewaesseranschlusskarte` | Water connection map, probability of connection | cog | opendata.swiss: Freie Nutzung, Quellenangabe ist Pflicht | processing | nach Regeln |
| fsdi-stac | `ch.swisstopo.swisseo_ndvi_diff_v100` | swissEO NDVIdiff: Changes in the NDVI | cog | swisstopo: Nutzungsbedingungen für kostenlose Geodaten und Geodienste (OGD) | processing | nach Regeln |
| fsdi-stac | `ch.are.solaranlagen-pruefenswerte_gebiete` | Solaranlangen: Anteil prüfenswerter Gebiete | cog | opendata.swiss: Freie Nutzung, Quellenangabe ist Pflicht | processing | nach Regeln |
| fsdi-stac | `ch.bafu.geochemischer-bodenatlas_schweiz_calcium` | Geochemical soil atlas of Switzerland: Calcium | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| govdata | `govdata-modellierte-temperatur-und-salzgehalt-des-operationellen-146` | Modellierte Temperatur und Salzgehalt des operationellen Zirkulationsmodells des | hdf5 | Creative Commons Attribution (ohne Versionsangabe) | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-105` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-in-verschiedenen-ausbaujahren-13` | Modelldaten Ertragspotenzial in verschiedenen Ausbaujahren Offshore-Windenergie  | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modellierte-stroemungen-des-operationellen-98` | Modellierte Strömungen des operationellen Zirkulationsmodells des BSH in der deu | hdf5 | Creative Commons Attribution (ohne Versionsangabe) | processing | nach Regeln |
| govdata | `govdata-modelldaten-mehrjaehriges-ertragspotenzial-offshore-57` | Modelldaten mehrjähriges Ertragspotenzial Offshore-Windenergie Nordsee -2014-10 | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `b-plan-790-seepark-1-aenderung` | B-Plan 790 SEEPARK, 1. Änderung | geotiff | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modellierte-wasserstandsauslenkung-des-operationellen-127` | Modellierte Wasserstandsauslenkung des operationellen Zirkulationsmodells des BS | hdf5 | Creative Commons Attribution (ohne Versionsangabe) | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-86` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-der-offshore-windenergie-fuer-31` | Modelldaten Ertragspotenzial der Offshore-Windenergie für die gesamte Nordsee, A | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-in-verschiedenen-ausbaujahren-64` | Modelldaten Ertragspotenzial in verschiedenen Ausbaujahren Offshore-Windenergie  | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-langfristiges-ertragspotenzial-offshore-154` | Modelldaten langfristiges Ertragspotenzial Offshore-Windenergie Nordsee - Szenar | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-in-verschiedenen-ausbaujahren-52` | Modelldaten Ertragspotenzial in verschiedenen Ausbaujahren Offshore-Windenergie  | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-in-verschiedenen-ausbaujahren-77` | Modelldaten Ertragspotenzial in verschiedenen Ausbaujahren Offshore-Windenergie  | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modelldaten-ertragspotenzial-in-verschiedenen-ausbaujahren-82` | Modelldaten Ertragspotenzial in verschiedenen Ausbaujahren Offshore-Windenergie  | hdf5 | DL-DE-BY-2.0 | processing | nach Regeln |
| govdata | `govdata-modellierte-temperatur-und-salzgehalt-des-operationellen-126` | Modellierte Temperatur und Salzgehalt des operationellen Zirkulationsmodells des | hdf5 | Creative Commons Attribution (ohne Versionsangabe) | processing | nach Regeln |
| opendata-swiss | `orthophotos-nocturnes-2013-pixels-40-cm` | Orthophotos nocturnes 2013 (pixels 40 cm) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-pente-2025-pixel-0-2-m` | Mna Pente 2025 (Pixel 0.2 M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-relief-ombre-surface-2000` | MNA Relief Ombre Surface 2000 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `orthophotos-1954-pixel-1-6-m` | Orthophotos 1954 (Pixel 1.6 M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mns-modele-numerique-de-surface-2005-pixel-1-0-m` | MNS - Modèle numérique de surface 2005 (pixel 1.0 m) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `analyse-climatique-2020-ilot-de-chaleur-nocturne-2070-2099` | Analyse climatique 2020 - Ilot de chaleur nocturne 2070-2099 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `image-satellite-spot-agglo-2004-pixel-5-m` | Image Satellite SPOT Agglo 2004 (Pixel 5 M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mnt-modele-numerique-de-terrain-2023-pixel-0-2-m` | Mnt - Modele Numerique De Terrain 2023 (Pixel 0.2 M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `pollution-de-l-air-immissions-no2-2022` | Pollution de l'air - Immissions NO₂ 2022 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `irradiation-solaire-annuelle` | Irradiation solaire annuelle | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `ville-plan-micheli-du-crest-1718` | Ville - Plan Micheli-du-Crest 1718 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `sa4-strategie-urbanisation` | SA4 - Stratégie urbanisation | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `analyse-climatique-2020-carte-indicative-de-planification` | Analyse climatique 2020 - Carte indicative de planification nocturne 2020-2049 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `pollution-de-l-air-immissions-no2-2017` | Pollution de l'air - Immissions NO₂ 2017 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-hauteur-2019-pixel-0-5m` | Mna Hauteur 2019 (Pixel 0.5M) | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `opendata-swiss-analyse-climatique-2020-temperature-physiologique-3` | Analyse climatique 2020 - Température physiologique équivalente diurne 1981-2010 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `mna-relief-ombre-surface-2009` | Mna Relief Ombre Surface 2009 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |
| opendata-swiss | `pollution-de-l-air-immissions-no2-2024` | Pollution de l'air - Immissions NO₂ 2024 | cog | opendata.swiss: Freie Nutzung | processing | nach Regeln |

Dateien unter `backend/catalog/candidates/<Quelle>/`; herausnehmen über `blocked.yaml`.

## Anzeige

Erkannt 34481, dran 494, mit Block 179; neue Blöcke 44, geprüft 155; nachgeprüft verborgen 0, zurück 0.
Stapel 19 in `backend/catalog/approvals/display/2026-12-19-1.yaml`: freigegeben nach Regeln.
Einzelheiten in `anzeige.md`.

Offene Befunde: `docs/harvest/befunde.md`. Dateien dieses Laufs: `docs/harvest/laeufe/2026-12-19/`.
