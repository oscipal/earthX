# M5-27 — Abnahme von M5: Belege je Punkt

**Ziel:** Otto kann M5 anhand dieses Berichts und des zugehörigen PR abnehmen,
ohne Code zu lesen.
**Ort im Repo:** `docs/plans/m5/m5-27-abnahme.md`
**Grundlage:** `docs/plans/m5/m5-discovery-und-suche.md` §7 („Abnahme M5“,
Punkte 1–10, Umfang begrenzt durch Otto am 27.11.2026), Stand `main` bei Commit
`d30c828` (Merge von PR #466, Harvest-Lauf 29.11.2026). Alle Aufgaben, die nach
dem Umfang vom 27.11.2026 zur Abnahme gehören (M5-21, M5-24, V3–V9, M5-25,
M5-16, zweiter Harvest-Lauf), sind gemergt (Abschnitt 13).
**Muster:** `docs/plans/m3/m3-15-abnahme.md`, `docs/plans/m4/m4-20-abnahme.md`.
**Abgenommen von Otto am 29.11.2026**, mit den drei Abweichungen (Punkte 2, 3,
10). Fragen 1–4 je Option 1 (Abschnitt 16). Die Ausgabe des Takts und Ottos
Blick auf „Last checked“ hat Otto am selben Tag nachgereicht (Abschnitt 6,
Abschnitt 11).
**Stufe C, keine Codeänderung.** Dieser PR ändert nur Dokumente (Bericht,
Projektplan §4, Entscheidungslog) und, mit Ottos Erlaubnis vom 29.11.2026, eine
Zeile in `.github/pull_request_template.md` (Frage 4).

**Material von Otto (29.11.2026), in diesem Bericht zitiert:**

- Harvest-Lauf mit Takt vom 29.11.2026 durchgelaufen: Health-Check 9/9 ok;
  `materialize` 7/7 ok, mit „unchanged“ über die Version der Quelle und `304`
  bei bedingten Anfragen. Laufdateien unter `docs/harvest/laeufe/2026-11-29/`
  (PR #466). Auszug aus der Ausgabe des Takts unten.
- Live-Smoke (V4) am 28.11.2026 von Hand grün, 9/9.
- Prüflauf aus V5 am 29.11.2026 an einem Test-PR grün.
- „Last checked“: Im Data catalogue steht bei allen vollen Datensätzen
  2026-11-29 (Otto, 29.11.2026).

**Ausgabe des Takts vom 29.11.2026** (`takt.txt`, Auszug, von Otto nachgereicht;
die Datei selbst liegt unter `..\earthx-ausgaben\`, nicht im Repo,
`m5-24-takt-und-health.md` §3.8):

```text
health: ok
  bev-als-dgm: ok (catalog 200 12944 ms, item 200 61 ms, range 206 1024 ms)
  cop-dem-glo-30: ok (catalog 200 182 ms, item 200 56 ms, range 206 132 ms)
  esa-worldcover-2020: ok (catalog 200 124 ms, item 200 45 ms, range 206 190 ms)
  esa-worldcover-2021: ok (catalog 200 68 ms, item 200 42 ms, range 206 120 ms)
  meteoswiss-daily-1km: ok (catalog 200 312 ms, item ok 1172 ms, range 206 654 ms)
  meteoswiss-daily-precip-1km: ok (catalog 200 905 ms, item ok 1338 ms, range 206 801 ms)
  sentinel-1-grd: ok (catalog 200 568 ms, item ok 571 ms, range 206 236 ms)
  sentinel-2-c1-l2a: ok (catalog 200 499 ms, item ok 672 ms, range 206 755 ms)
  swissalti3d: ok (catalog 200 155 ms, item ok 1517 ms, range 206 490 ms)
  health: 9 checked, 9 passed, 0 failed, 0 skipped
materialize: bev-als-dgm, cop-dem-glo-30, esa-worldcover-2020, esa-worldcover-2021, swissalti3d: unchanged (Version der Quelle), Pyramiden bei DEM und WorldCover bestätigt
materialize: meteoswiss-daily-1km 40 units new, 4 changed, 466 unchanged; meteoswiss-daily-precip-1km 10 new, 1 changed, 124 unchanged
schedule: 8 tasks run, 0 failed
bedingte Anfragen: copernicus-dem-30m tileList.txt 304, esa-worldcover grid.geojson 304 (zweimal)
```

Genau gelesen: `materialize` lief für sieben Einträge ohne Fehler; fünf waren
unverändert, die beiden MeteoSwiss-Einträge bekamen neue bzw. geänderte Einheiten
(laufende Daten nach `adr/0038`, so erwartet). Die Ausgabe nennt Datensätze und
Dateinamen, keine Adressen.

**Was dieser Bericht nicht ersetzt:** die Sichtprüfung durch Otto (Abschnitt
11) und die Prüfung gegen echte Quellen. Aus einer Cloud-Sitzung erreicht
`gateway` die Quellen nicht (`adr/0002`, M5-Plan §6.5); Messwerte gegen echte
Quellen stammen aus den Aufgaben-PRs und aus Ottos Läufen und sind hier
zitiert, nicht neu gemessen. Was diese Sitzung selbst hat laufen lassen, steht
in Abschnitt 12.

**Zusammenfassung des Ergebnisses**

| # | Punkt | Ergebnis |
|---|---|---|
| 1 | Quellen von Hand mit vollständiger Checkliste und Eigenheiten | **erfüllt** |
| 2 | Harvest-Lauf erzeugt Kandidaten und mit `discovery propose` einen Branch, höchstens 20 je Quelle | **mit Abweichung erfüllt:** kein Draft-PR, sondern ein PR mit Merge nach Regeln (Ottos Entscheidung in M5-67) |
| 3 | Zweiter Lauf ohne Quelländerung: bedingt bzw. Inhalts-Hash, je Quelle im Bericht | **mit Abweichung erfüllt:** Verhalten belegt, aber die `README.md` der Läufe weist es je Quelle nicht aus; von Otto hingenommen, Aufgabe nach M5 (Frage 2) |
| 4 | Bewertungs-Set nach `adr/0026` F5 in der CI ohne Netz | **erfüllt** (Deutsch 0,952 / 0,849, Englisch 1,0 / 0,906) |
| 5 | Data catalogue: Fenster, gruppiert, Suche, AOI-Schalter; gelistete mit Link und Marke für Konto-Quellen | **erfüllt**; die Marke ist das Abzeichen „Account“, das Schloss kommt mit M5-44 ff. |
| 6 | „Last checked“ je Datensatz, aus einem echten Lauf | **erfüllt**: Takt 29.11. mit 9 checked, 9 passed; im Data catalogue bei allen vollen Datensätzen 2026-11-29 |
| 7 | Startprüfung `adr/0024` durch Tests; Prototyp lädt nur lokal mit Schalter | **erfüllt** |
| 8 | JSON-LD je Datensatz und Sitemap | **erfüllt** (nur volle Einträge, F1 = 1) |
| 9 | Sentinel-1: DS-04 und DS-05a gemergt | **erfüllt** |
| 10 | Skalierbarkeit: M5-35 liegt vor, jeder Befund behoben oder zurückgestellt; mehrere Instanzen ohne Mehrlast auf Quellen | **mit Abweichung erfüllt:** vier kleine Befunde (W2, W3, W4, Teil von W6) hatten keine Entscheidung; Otto hat sie am 29.11. nach M6 zurückgestellt (Frage 3) |

---

## 1. Quellen von Hand

**Wortlaut:** WorldCover 2020/2021, swissALTI3D, BEV ALS-DGM 1 m und eine
Meteorologie-Quelle sind angebunden, jeweils mit vollständiger
Onboarding-Checkliste und den Eigenheiten aus `adr/0030`. Hängt an M5-16.

**Belege:**

- **Angebunden:** WorldCover 2020/2021 (M5-07, #298), swissALTI3D (M5-08 a–c,
  #314, #317, #320), BEV ALS-DGM 1 m (M5-09, #362), MeteoSchweiz mit zwei
  Einträgen `meteoswiss-daily-1km` und `meteoswiss-daily-precip-1km` (M5-11,
  #377, #380). Registry: `backend/catalog/datasets/<id>.yaml`.
- **Checkliste:** `backend/tests/catalog/test_onboarding_checklist.py::test_every_registry_entry_passes_the_checklist`
  läuft parametrisiert über alle neun vollen Einträge; `NOT_YET_CHECKED` ist leer,
  es gibt keine Ausnahme. Punkt 9 (Processing) prüft
  `tests/catalog/test_onboarding_processing.py`, Punkt 10 („zuletzt erfolgreich
  geprüft“) `test_every_registry_entry_is_covered_by_the_live_smoke`. Die
  späteren Punkte stehen in eigenen Tests: Bandbeschreibungen
  (`test_band_descriptions.py`), Klassen (`test_band_classes.py`), Zustand der
  Assets (`test_source_asset_keys_and_states.py`). Dazu je Eintrag die
  allgemeinen Prüfungen aus V3 (`test_entry_checks.py`,
  `test_fixture_descriptions.py`; Fixture-Beschreibungen unter
  `backend/tests/fixtures/synthetic/<id>.yaml` für alle sechs).
- **Profile (V2, V8):** WorldCover 2020 und 2021 `land-cover` ohne Abweichung;
  swissALTI3D `elevation` (Abweichungen `viewer.min_zoom`, `viewer.max_zoom`,
  `updates.cadence`); BEV `elevation` (`default_render.rescale`,
  `updates.cadence`); MeteoSwiss `meteo-grid` (der Niederschlag mit drei
  Abweichungen der Darstellung). Profiltreue:
  `tests/catalog/test_profiles.py::test_every_entry_follows_its_profile_and_every_profile_its_entries`.
- **Eigenheiten nach `adr/0030`:** WorldCover mit Klassen (`band_classes`),
  Maskieren nach Klassen, `resampling: nearest`, ohne Band-Math und ohne Quick
  processing (wie `adr/0030` §5.5); swissALTI3D und BEV mit Capability
  `terrain` und den Presets Hillshade, Slope, Aspect (M5-10, M5-14; Tests
  `test_quick_presets.py`, `test_focal_run.py`); MeteoSwiss mit Band-Math und
  Maskieren, ohne Presets (wie `adr/0030` §5.6; `test_meteoswiss_grid.py`).
- **M5-16** (#464, Klassenanteile in der AOI, F1–F3 = 1 am 29.11.):
  `tests/earthx/processing/test_class_shares.py`,
  `tests/earthx/api/test_result_class_shares.py`,
  `tests/earthx/processing/test_statistics.py::TestValueCounts`, Frontend
  `classShares.test.ts`, Browser-Check `frontend/e2e/class-shares.cjs`.
- **Gegen die echten Quellen:** Live-Smoke 28.11.2026 9/9 grün (V4, Angabe
  Otto); Prüflauf aus V5 am 29.11.2026 an einem Test-PR grün
  (`esa-worldcover-2021`, alle fünf Schritte `ok`, Log 29.11.).

**Hinweis:** Die Tests von M5-16 rechnen auf synthetischen Rastern im Gitter
von WorldCover; einen Test mit dem Registry-Eintrag selbst gibt es nicht. Für
die Abnahme reicht das, weil `band_classes` des Eintrags getrennt geprüft wird.

**Ergebnis:** Punkt 1 erfüllt.

---

## 2. Harvest-Lauf mit Kandidaten

**Wortlaut:** Ein Lauf (lokal bei Otto) über die Seed-Liste erzeugt Kandidaten
und mit `discovery propose` einen Branch für einen Draft-PR mit höchstens 20
Kandidaten je Quelle.

**Belege:**

- `discovery propose` (M5-20 PR 2, #411) ist ein Schritt von
  `scripts/harvest-cycle.ps1` (M5-67, #408, #409, Fix 1–4). Grenze 20 je Quelle
  und Lauf in `discovery/probe.py`.
- **Lauf 27.11.2026** (PR #439, `docs/harvest/laeufe/2026-11-27/README.md`):
  neue Kandidaten fsdi-stac 6, govdata 19, opendata-swiss 20, earth-search 0;
  zusammen 45 unter `backend/catalog/candidates/`.
- **Lauf 29.11.2026** (PR #466, `docs/harvest/laeufe/2026-11-29/README.md`):
  fsdi-stac 11 neu und 1 geändert, govdata 19 neu, opendata-swiss 20 neu,
  bev-atom, earth-search und geosphere 0. Kein Wert über 20. Branch
  `harvest/2026-11-29-1337`.

**Abweichung:** Der Lauf legt keinen Draft-PR an, sondern einen PR „Harvest
run <Tag>“, den er nach grünen Pflicht-Checks selbst mit Merge-Commit
zusammenführt; die Freigabe geschieht nach festen Regeln
(`m5-67-harvest-automatisch.md` §3 Schritte 11 und 13, `adr/0033` §8.5). Das
hat Otto mit M5-67 so entschieden. Kandidaten werden dadurch nicht sichtbar:
ob ein Kandidat voll angebunden wird, entscheidet die Warteschlange aus V6 und
später der Onboarding-Lauf (V7).

**Ergebnis:** Punkt 2 mit Abweichung erfüllt; keine Frage, weil die Abweichung
auf Ottos Entscheidung zurückgeht.

---

## 3. Zweiter Lauf ohne Quelländerung

**Wortlaut:** bedingte Anfragen, wo die Quelle `ETag` oder `Last-Modified`
liefert; sonst ein Abruf der Liste ohne Folgearbeit, entschieden über den
Inhalts-Hash; je Quelle im Lauf-Bericht ausgewiesen; kein neuer Branch
(`adr/0025` F7). **Beleg nach Otto (28.11.2026):** kein eigener Lauf, wenn die
Berichte vom 25. und 27.11. und M5-19 das je Quelle ausweisen; sonst ein Lauf
vor M5-27.

**Belege für das Verhalten:**

- **Code:** `discovery/harvest.py` zählt je Lauf Anfragen, davon `304`
  (`not_modified`), und Funde neu, geändert, unverändert; der Bericht des Laufs
  nennt sie („Anfragen n, davon 304: m“). STAC- und Register-Abrufe senden das
  gespeicherte `ETag` (`discovery/stac.py`, `discovery/stac_index.py`).
- **Tests:** `backend/tests/integration/test_harvest_command.py::test_a_second_run_without_change_does_no_work`,
  `::test_a_one_page_listing_is_asked_with_its_etag` (eine Anfrage, eine `304`,
  drei Funde unverändert, keiner neu oder weg),
  `::test_after_a_304_the_report_still_says_how_many_finds_are_invalid`,
  `::test_the_report_names_numbers_never_an_address`;
  `tests/earthx/discovery/test_stac_index.py::test_a_304_on_the_stored_etag_leaves_every_find`.
- **M5-19, Ottos zweite Läufe** (`m5-19-harvest-kern.md` §8): FSDI ohne `ETag`
  mit allen Funden unverändert und ohne neue Übergänge; Earth Search mit einer
  Anfrage und `not_modified` 1. Inkrementell bei CKAN: von rund 1 300
  angefassten Paketen 25 echte Änderungen (M5-Plan §6.1, Zeile M5-19).
- **Takt 29.11.2026** (Ausgabe oben): bedingte Anfragen mit `304` auf
  `tileList.txt` des Copernicus DEM und zweimal auf `grid.geojson` von WorldCover;
  `bev-als-dgm`, `cop-dem-glo-30`, beide WorldCover und `swissalti3d` „unchanged
  (Version der Quelle)“, Pyramiden bestätigt statt neu gebaut. Bei MeteoSwiss
  liest `materialize` nur die geänderten Einheiten (40 neu, 4 geändert,
  466 unverändert; 10 / 1 / 124). Das betrifft die vollen Einträge, nicht die
  Ernte der Kataloge.
- **Kandidaten:** Im Lauf 29.11. sind die Kandidaten des Laufs 27.11.
  „unverändert“ (govdata 19, opendata-swiss 20, fsdi-stac 5) und werden nicht neu
  geschrieben.

**Abweichung:** Die `README.md` der Läufe 25., 27. und 29.11. weist die
bedingten Anfragen bzw. den Hash-Vergleich **nicht je Quelle** aus; sie steht
nur in der Konsolen-Ausgabe von `harvest` je Quelle (`harvest-<quelle>.txt`
unter `..\earthx-ausgaben\`, nicht im Repo). Der Lauf vom 29.11. hat einen
Branch und einen PR erzeugt, aber nicht als Lauf ohne Quelländerung: die
Quellen hatten sich geändert (neue Kandidaten, 542 veröffentlichte Einträge,
govdata setzt einen vollen Durchgang fort). Ein Lauf, der „kein neuer Branch“
zeigt, liegt damit nicht vor.

**Ergebnis:** Punkt 3 mit Abweichung erfüllt. Das Verhalten ist durch Tests,
M5-19 und den Takt belegt, der Ausweis im Lauf-Bericht fehlt. Otto hat die
Abweichung am 29.11.2026 hingenommen; der Ausweis je Quelle ist eine Aufgabe
nach M5 (Frage 2, Abschnitt 15.2).

---

## 4. Suche: Bewertungs-Set besteht

**Wortlaut:** Das Bewertungs-Set besteht nach `adr/0026` F5 (Recall@5 ≥ 0,9 und
MRR@10 ≥ 0,8 je Sprache, alle Filterfragen, drei von vier Negativfragen) in der
CI ohne Netz.

**Belege:**

- **Test:** `backend/tests/integration/test_search_evaluation.py::test_the_hybrid_search_passes_adr_0026_f5`;
  Schwellen in `backend/tests/search_evaluation.py`
  (`PassMark(recall_at_5=0.9, mrr_at_10=0.8)`, `negatives_may_fail=1`, alle
  Filterfragen in `shortfalls()`). Daneben die Ratsche der lexikalischen Arme
  (`test_the_lexical_arm_holds_the_ratchet`) und
  `test_each_joining_passes_the_filter_questions`.
- **Zahlen** (M5-23 PR 2, `m5-23-vektorsuche.md` §9, mit den vier neuen
  Fragen): Deutsch Recall@5 0,952, MRR@10 0,849; Englisch 1,0 / 0,906;
  Filterfragen 5/5; Negativfragen 4/5.
- **CI ohne Netz:** Der Test läuft in `ci.yml` im Teil 1 des Backend-Jobs mit
  dem Postgres des Jobs (pgvector seit M5-43, #431). Das Modell rechnet in der
  CI nicht; die Vektoren kommen aus `backend/tests/fixtures/search/embeddings.json`
  (`tests/search_vectors.py::FixtureEmbedder`, `m5-23-vektorsuche.md` §4.6).
- PRs: M5-22 (#325, #334, #337), M5-42 (#402), M5-23 (#437, #438, #442).

**Lesart:** „Drei von vier Negativfragen“ ist seit M5-22 (A9) als „höchstens
eine Negativfrage mit Treffer“ umgesetzt; das Set hat heute fünf Negativfragen,
vier bestehen.

**Hinweis:** Dass die Fixture-Vektoren zum echten Modell passen, sichert der
SHA-256 der Texte und das Neurechnen mit `scripts/m5-23-embeddings.py`, nicht
die CI. Das Fenster der Mindestähnlichkeit ist schmal (2,5–2,8, von Otto am
27.11. als Risiko hingenommen, neu zu prüfen, sobald das Set wächst).

**Ergebnis:** Punkt 4 erfüllt.

---

## 5. Data catalogue

**Wortlaut:** Fenster mit allen Datensätzen, gruppiert, mit Suche und
AOI-Schalter; gelistete Einträge mit Link und Marke für Konto-Quellen.

**Belege:**

- **Frontend:** `frontend/src/components/DataCatalogue.tsx`; Vitest
  `DataCatalogue.test.tsx` mit den Gruppen „the window“, „the list“ (Gruppen je
  Kategorie, Link „Source“ an gelisteten Einträgen statt „Add“, „links a
  dataset that needs an account to its source instead of "Add", marked
  "Account"“), „the filters“ („Filter by search panel“ als AOI-Schalter,
  gesperrt ohne AOI), „the search field“, „paging“; dazu `catalogue.test.ts`,
  `cataloguePages.test.ts`, `store.catalogue.test.ts`; Browser-Check
  `frontend/e2e/data-catalogue.cjs`.
- **Backend:** `GET /catalogue/categories` und `/catalogue/regions`
  (`tests/earthx/api/test_catalogue_route.py`), Collection Search mit `q` und
  Seiten (`tests/earthx/api/test_collection_search.py`,
  `tests/integration/test_api_collection_search.py`), gelistete Einträge
  (`tests/integration/test_api_listed.py`).
- PRs: UI-05 (#299, #310), M5-40 (#356, #358), M5-42 (#402), UI-12 (#417).
- Bestand: über 100 000 veröffentlichte gelistete Einträge (FSDI, opendata.swiss,
  GovData; seit dem Lauf 29.11. auch GeoSphere) neben neun vollen.

**Hinweis:** Die Marke für Konto-Quellen ist heute das Abzeichen „Account“
(`DataCatalogue.tsx`). Das kleine Schloss aus `adr/0034` kommt mit den
Aufgaben M5-44 bis M5-48 (nach M5 verschoben); M5-40 F6 hat das so
festgehalten. Der Wortlaut „Marke“ ist damit erfüllt.

**Ergebnis:** Punkt 5 erfüllt.

---

## 6. Health: „Last checked“

**Wortlaut:** „Last checked“ ist je Datensatz sichtbar und stammt aus einem
echten Lauf.

**Belege:**

- **Code:** `backend/earthx/discovery/health.py`,
  `backend/earthx/catalog/health_checks.py`, Migration `040_health_check.sql`,
  Auslieferung unter `earthx:health`; Takt `discovery/schedule.py` mit Schalter
  `EARTHX_HARVESTER_SCHEDULE` (Vorgabe `off`); Plan
  `m5-24-takt-und-health.md`. PRs #456, #457 (F1–F8 = 1).
- **Tests:** `tests/integration/test_health_check.py`
  (`test_a_run_checks_every_full_entry_and_stores_its_result`,
  `test_a_failure_keeps_the_last_pass_and_a_later_pass_moves_it`,
  `test_a_collection_carries_its_last_check_under_earthx_health`,
  `test_a_red_check_is_served_with_its_reason_and_the_entry_stays_in_the_catalogue`
  u. a.), `tests/earthx/discovery/test_schedule.py`; Frontend
  `catalogue.test.ts` („show the day of a passed health check under "Last
  checked"“), `DataCatalogue.test.tsx` („Not checked yet“, roter Check mit
  Warnzeichen), Browser-Check `data-catalogue.cjs`.
- **Echter Lauf:** Takt vom 29.11.2026, Ausgabe oben: `health: 9 checked,
  9 passed, 0 failed, 0 skipped`, je Eintrag Katalog, Item und eine
  Bereichsanfrage (`206`) erfolgreich. Damit schreibt ein echter Lauf das Datum,
  das der Data catalogue zeigt.
- **Anzeige:** Im Data catalogue steht unter „Last checked“ bei allen vollen
  Datensätzen 2026-11-29 (Otto, 29.11.2026). Der Live-Smoke vom 28.11. (V4) ist davon getrennt und
  schreibt nichts in die Plattform.

**Ergebnis:** Punkt 6 erfüllt.

**Nebenbefund:** Der Katalog von `data.bev.gv.at` brauchte im Takt wieder
12,9 s (V4: 13,8 s); unter `timeout_s: 30`, bleibt beim offenen Punkt
„BEV-Katalog langsam“ (15.3 Punkt 5).

---

## 7. Prototyp-Quellen

**Wortlaut:** Die Startprüfung aus `adr/0024` ist durch Tests belegt; ein
Prototyp-Eintrag lädt nur lokal mit Schalter.

**Belege:**

- **Code:** `backend/earthx/catalog/datasets.py` (`EARTHX_PROTOTYPE_SOURCES`,
  `EARTHX_PROFILE`, `CI`); M5-13 (#311).
- **Tests:** `backend/tests/catalog/test_registry_loading.py`:
  `TestTheStartCheck` (ohne Pfad kein Prototyp; Pfad mit `local` und ohne `CI`
  liest das Verzeichnis; Pfad ohne `local` stoppt den Start; Pfad in `CI` stoppt
  den Start; unbekanntes Profil stoppt; die Meldung nennt die Variablen, nicht
  den Pfad), `TestTheProcessRegistry` (ohne Schalter kein Prototyp; mit Schalter
  in einer lokalen Instanz geladen; der Schalter in `CI` stoppt den Prozess;
  die Registry des Runners hat keinen Prototyp), `TestTheDirectories`
  (`unclear` unter den freigegebenen und `cleared` unter den Prototypen sind
  Fehler); dazu `tests/catalog/test_legal_status.py`.
- Ausschluss aus Sitemap und JSON-LD:
  `tests/earthx/api/test_discoverability_route.py::test_a_prototype_entry_has_no_page_and_is_not_in_the_sitemap`.

**Hinweis:** Alle Tests nutzen synthetische Prototyp-Einträge; im Repo liegt
keiner (`backend/catalog/prototype/` enthält nur die README), wie `adr/0024`
es verlangt.

**Ergebnis:** Punkt 7 erfüllt.

---

## 8. Auffindbarkeit: JSON-LD und Sitemap

**Wortlaut:** JSON-LD je Datensatz und eine Sitemap werden ausgeliefert.

**Belege:**

- **PRs:** M5-25 #459 (Backend) und #460 (Frontend, `?dataset=`), F1–F3 = 1
  (29.11.); Plan `docs/plans/m5/m5-25-json-ld-sitemap.md`.
- **Code:** `backend/earthx/catalog/schema_org.py`,
  `backend/earthx/api/discoverability_route.py`: Seite `/datasets/{id}` mit
  schema.org `Dataset` im ausgelieferten HTML, `/sitemap.xml` als Index mit
  Teildateien, `/robots.txt`; Basisadresse nur aus `EARTHX_PUBLIC_URL`.
- **Tests:** `tests/earthx/api/test_discoverability_route.py`
  (`test_every_public_entry_has_a_page_with_its_dataset`,
  `test_the_sitemap_is_an_index_of_one_part_with_every_public_page`,
  `test_more_entries_than_a_part_holds_are_split_into_parts`,
  `test_robots_names_the_sitemap_and_keeps_crawlers_off_the_source_routes`,
  `test_anything_but_a_public_entry_is_not_found`,
  `test_the_routes_write_no_log_line`), `tests/catalog/test_schema_org.py`,
  Frontend `DataCatalogue.test.tsx` („the address ?dataset= (M5-25)“).

**Lesart:** „je Datensatz“ heißt je vollem Eintrag (F1 = 1); gelistete
Einträge haben keine Seite. Ob gelistete Einträge mit eigenem Kartenbild
dazukommen, prüft der Weg „Anzeige“ aus `adr/0039` (Log 29.11.).

**Ergebnis:** Punkt 8 erfüllt.

---

## 9. Sentinel-1

**Wortlaut:** DS-04 und DS-05a sind gemergt; DS-05b bis DS-05f folgen nach M5.

**Belege:** DS-04 a #312, b #318 mit Nachtrag #327, c #319, d #343
(Radargeometrie), F11 #340, F12 #344; DS-05a #435, #436 (F1–F6 = 1). Tests u. a.
`tests/earthx/readers/test_gcp_tps.py`, `tests/earthx/api/test_tiler_gcp.py`,
`tests/earthx/processing/test_radar_job.py`, `tests/earthx/processing/test_sar_db.py`.

**Ergebnis:** Punkt 9 erfüllt.

---

## 10. Skalierbarkeit

**Wortlaut:** Die Prüfung M5-35 liegt vor; jeder ihrer Befunde ist behoben oder
mit Ottos Entscheidung zurückgestellt. Alle M5-Bausteine laufen mit mehreren
Instanzen je Prozesstyp, ohne die Last auf eine Quelle zu vervielfachen.

**Die Prüfung liegt vor:** `docs/plans/m5/m5-35-skalierbarkeit.md` (#351),
Antworten Otto 14.11.2026 (F1–F7 = 1, F4 mit Bedingung), Folgeaufgaben in §10
dort.

| Befund | Inhalt | Stand | Beleg |
|---|---|---|---|
| B1 | Grenzen je Host nur je Objekt; GDAL im `tiler` ohne Grenze | behoben für M5: Grenzen je Host in `hosts.yaml`, Teilbudget je Instanz, Zeiger, Plätze und Unterbrecher je Host in Postgres; Egress-Proxy zurückgestellt (F1 = 1) | M5-36 #360, #365; M5-37 #368, #373 |
| B2 | Verlängerung und Aufräumen der Pyramiden auf jedem Worker | behoben | M5-38 #353, Host-Sperre in #355 |
| B3 | Semaphoren und Pools je Prozess | Mosaik-Platz vor dem Thread-Pool behoben; CDN und Autoskalierung zurückgestellt (§10 dort, F7 = 1) | #355 |
| B4 | Vektorsuche ohne pgvector | behoben | M5-41 #354, M5-43 #431, M5-23 #437, #438 |
| B5 | Registry im Image, Gesamtliste ans Frontend | behoben für gelistete Einträge (Postgres, Blättern); volle bleiben YAML (F4 = 1) | M5-39 #352, M5-40 #356, #358 |
| B6 | `global_cap`/`host_cap` für den ganzen Cluster | zurückgestellt (F6 = 1) | M6 |
| B7 | lexikalische Suche und Fläche ohne Index | behoben | M5-42 #402, M5-65 #412 (Migration 038), M5-66 #432, #433 |
| W1 | Verbindungen zu Postgres, Pooler | zurückgestellt (§10 dort, F7 = 1) | M6 |
| W2 | `WORKER_WORKDIR` darf nie geteilt sein | zurückgestellt nach M6 (Otto, 29.11.2026) | Frage 3 |
| W3 | Platzmangel ohne Wiederholung auf einem anderen Worker | zurückgestellt nach M6 (Otto, 29.11.2026) | Frage 3 |
| W4 | Wolkenfilter läuft nach der Antwort weiter | zurückgestellt nach M6 (Otto, 29.11.2026); bis dahin „so lassen“ | Frage 3 |
| W5 | Stündliche Runden je Worker N-mal | behoben | M5-38 #353 |
| W6 | Unterbrecher und Bündelung über Instanzen | Unterbrecher behoben (M5-37, Kacheln ausgenommen); Bündelung gleicher Anfragen über Instanzen zurückgestellt nach M6 (Otto, 29.11.2026) | Frage 3 |
| W7 | Harvester ohne Sperre je Quelle | behoben: Lauf-Zeile mit Frist je Quelle (M5-19), Takt mit Sperre in Postgres (M5-24) | #375, #379, #456, #457 |

**Mehrere Instanzen bei den späteren Bausteinen:**

- **Harvest (M5-19, M5-21):** Lauf-Sperre je Quelle in Postgres; alle Abrufe über
  `gateway` mit Zeigern und Plätzen je Host, die für alle Instanzen gelten
  (GeoSphere: 16 s Abstand für alle Instanzen zusammen).
- **Takt und Health (M5-24):** zustandslos; ein Durchgang hält eine
  Postgres-Sperre auf eigener Verbindung, ein zweiter endet sofort. Vermerk für
  M6: Diese Sitzungssperre verträgt sich nicht mit Transaktions-Pooling (W1).
- **Vektorsuche (M5-23):** jede Instanz `api` lädt das Modell selbst (rund
  0,7 GB); kein Zugriff auf Quellen. Vermerk für M6 (Otto, 27.11.).
- **JSON-LD und Sitemap (M5-25):** lesen nur aus Postgres und der Registry,
  keine Anfrage an Quellen; Instanzen unabhängig.
- **Harvest ohne Handarbeit (M5-67):** läuft in M5 nur lokal bei Otto
  (`adr/0025`), die Sperre ist eine lokale Datei; die Linkprüfung geht über
  `gateway` mit Schutz je Host. Automatischer Harvest auf dem Server ist M6.

**Ergebnis:** Punkt 10 mit Abweichung erfüllt. Die Bausteine vervielfachen die
Last auf Quellen nicht; vier kleine Befunde aus M5-35 §7 (W2, W3, W4 und die
Bündelung aus W6) hatten keine ausdrückliche Entscheidung. Otto hat sie am
29.11.2026 nach M6 zurückgestellt (Frage 3); damit ist jeder Befund behoben oder
mit seiner Entscheidung zurückgestellt.

---

## 11. Für Otto zum Ansehen

Nur was du selbst ansehen sollst. Die übrigen Punkte tragen Tests und CI.

**A. „Last checked“ (Punkt 6).** Plattform wie gewohnt starten, Viewer öffnen,
Data catalogue über das Symbol links. Bei jedem der neun vollen Einträge steht
unter „Last checked“ der 29.11.2026; keiner zeigt „Not checked yet“ oder ein
Warnzeichen. **Erledigt:** Otto am 29.11.2026, bei allen vollen Datensätzen
2026-11-29.

**B. Zeilen des Laufs vom 29.11. (Punkte 3 und 6).** Aus dem Ausgabeordner des
Laufs (`..\earthx-ausgaben\<Tag>_<Zeit>\`) bitte als Kommentar im PR:

```powershell
$lauf = Get-ChildItem ..\earthx-ausgaben -Directory -Filter '2026-11-29_*' | Sort-Object Name | Select-Object -Last 1
Get-Content (Join-Path $lauf.FullName 'takt.txt')
Select-String -Path (Join-Path $lauf.FullName 'harvest-*.txt') -Pattern 'davon 304', 'Dieser Lauf'
```

Die Zeilen nennen nur Zahlen, keine Adressen (`test_the_report_names_numbers_never_an_address`).
Sie belegen Punkt 6 und, nach Frage 2, ergänzend Punkt 3. **Erledigt:** Otto hat
am 29.11.2026 den Auszug aus `takt.txt` nachgereicht (oben unter „Material von
Otto“); die Zeilen „davon 304“ der Ernte gehören zur Aufgabe aus Frage 2.

**C. Auffindbarkeit (Punkt 8), optional.** Im Browser `http://localhost:8000/sitemap.xml`
(Port der `api` wie in deiner `.env`): ein Index mit einer Teildatei; eine der
Seiten `/datasets/<id>` zeigt Titel und den Link „Open in EarthX“.

---

## 12. Testlauf dieser Sitzung (29.11.2026, Stand `main` `d30c828` + Doku dieses PR)

| Prüfung | Befehl | Ergebnis |
|---|---|---|
| Doku-Tests (Entscheidungslog, Plan-Ablage, Zeilenenden) | `pytest backend/tests/test_decision_log_format.py backend/tests/test_plans_layout.py backend/tests/test_line_endings.py` | **16 passed**, viermal nacheinander: vor den Änderungen, nach dem Bericht, nach Ottos Antworten, nach der Nachreichung |

Nicht gelaufen, weil dieser PR keinen Code ändert (M5-Plan §6.5): die volle
Suite, `ruff`, `lint-imports`, Frontend-Lint und Typprüfung, Browser-Checks; sie
belegen den Stand von `main` über die CI der gemergten PRs. Ein Hilfsagent hat
zum Nachsehen `test_onboarding_checklist.py` (31 passed) und
`test_onboarding_processing.py` (75 passed) laufen lassen, nie gleichzeitig mit
einem anderen Lauf.

---

## 13. Stand aller M5-Aufgaben

Die Tabelle im M5-Plan §6.1 (Fassung 3.7) ist auf dem Stand nach #455. Seither
gemergt und damit erledigt: V5 (#458), M5-25 (#459, #460), V7 (#463), M5-16
(#464), dazu Tests ohne Uhrzeit beim Kachel-Tor (#465) und der Harvest-Lauf
29.11. (#466). Der Test-PR des V5-Prüflaufs (#462) ist geschlossen. Offen ist
nur M5-27 (dieser PR). Die nächste Doku-Runde trägt das in §6.1 und §6.2 nach;
dieser PR ändert den M5-Plan nicht.

---

## 14. Auswertung nach Projektplan §3

**Frage:** Welche Aufgaben seit dem 06.11.2026 brauchten Nacharbeit, und lag es
am Modell, am Effort oder am Auftrag (§3.1 Punkt 1)? Grundlage: die PRs #298
bis #466 und das Entscheidungslog vom 06.11. bis 29.11.2026.

**Grenze der Datenlage:** PRs und Log nennen Modell und Effort einer Sitzung
fast nie; nur der M5-Plan §6.2 nennt sie für geplante Aufgaben. Ein Fall
„Modell“ (alles Nötige gewusst, sichtbar bemüht, trotzdem falsch) lässt sich
deshalb nirgends belegen. Was unten „Effort“ heißt, ist eine Einschätzung aus
der beschriebenen Ursache.

| Aufgabe | PR | Nacharbeit | Ursache | Beleg |
|---|---|---|---|---|
| M5-30b | #329–#349, #355 | zehn Teile, gestapelte PRs, Konflikte; Bild verschwand beim Herauszoomen | **Auftrag** (Zuschnitt zu groß) | Regel „eine Aufgabe, ein PR, höchstens zwei“, §2 Punkt 11 (13.11.) |
| Marke „Overview“, Statusbox | #345, #363 | Vorgabe 11.11. verneint, 14.11. entfernt, 16.11. „einheitlich“ | **Auftrag** (Vorgabe geändert) | §2 Punkt 9 (16.11.) |
| M5-14, M5-59, M5-60, M5-62 | #370, #376, #382, #396, #410, #390, #391 | Erweiterungen und Korrekturen nach Browserprüfung (Presets mit Parametern, „–“ statt „1“, A7 abgelehnt, Klassen je Band) | **Auftrag**; Einzelfehler (Schieber am Rand, „Mask by classes“) **Effort** | Log 17., 18., 24.11. |
| M5-11 | #377, #380 | Lizenzangabe korrigiert; Band-Menü und Download fehlten | Lizenz **Effort** (Recherche); Lücken **Auftrag** | Log 18.11. |
| M5-19, M5-20, M5-67 Fix 3 | #379, #388–#406, #420, #421 | `robots`, `429`, Paging, Sammelseiten, Schnittstellen-Links, Dedupe | **Umgebung**: die Sitzung erreicht die Quellen nicht, Befunde kommen erst aus Ottos Läufen | Log 18.–25.11. |
| M5-67 Fix 1, 2, 4 | #414, #416, #426 | YAML-Anker, Exit-Code, Regeldateien fehlten im Container, Dateiname beim zweiten Lauf am Tag | **Effort** (Gesamtlauf nicht durchgespielt) und **Umgebung** (kein PowerShell und Docker in der Sitzung) | `m5-67-harvest-automatisch.md` §22b |
| UI-08 → UI-10 | #363, #369 | weißer Bildschirm seit UI-08 (Hotfix) | **Effort** (kein Browser-Check für den Fall) | Log 16.11. |
| Browser-Checks | #453, #454 | sieben veraltete Skripte unter `frontend/e2e` | **Effort**: Frontend-PRs zogen ihre Checks nicht nach | Log 28.11. |
| Wackelnde Tests | #434, #440, #465 | Kachel-Tor und Pyramidenbau, dreimal nachgezogen | **Effort** (geschätzte Wartezeiten im Test) | M5-Plan §6.1; #465 |
| M5-42 | #402 | `catalog-load` brach bei Eintrag ohne Fußabdruck ab | **Effort** (Fehlerfall nicht getestet) | Log 23.11. |
| M5-64 | #428 (geschlossen), #429, #430 | zwei parallele Fassungen | **Auftrag** (zwei Sitzungen mit demselben Auftrag) | Log 27.11. |
| CI-Draft | #374 | nach einem Tag zurückgenommen | **Auftrag** (Wunsch Otto) | Log 17.11. |
| CI rot | #322 | Pin auf `ubuntu-24.04` | **Umgebung** (Runner-Image) | Log 10.11. |
| Subagent am `gateway` vorbei | — (M5-30b) | Bau gegen die echte Quelle, Dateien gelöscht | **Regeltreue** eines Subagenten (Verstoß gegen B8) | Log 15.11. |

**Ohne Nacharbeit** (nach Log und PR-Titeln, nicht jede Zeile geprüft): M5-07,
M5-13, M5-15, M5-18, M5-22, M5-35 bis M5-39, M5-41, M5-26, M5-31, M5-32, M5-09,
M5-55, M5-58, UI-06, UI-09, UI-12, M5-21, M5-23, M5-24, M5-43, M5-65, M5-66,
M5-68, M5-69, DS-05a, V2–V8, `adr/0039`, `adr/0040`, M5-16.

**Folgerungen:**

1. **Auftrag ist die häufigste Ursache.** Die meisten Nacharbeiten sind
   Vorgaben, die nach der Browserprüfung kamen oder sich änderten. Das ist bei
   Oberfläche erwartbar und kein Signal für ein größeres Modell. Geholfen hat
   die Regel „eine Aufgabe, ein PR, höchstens zwei“: seit dem 13.11. gibt es
   keinen Fall mehr wie M5-30b.
2. **Umgebung:** Was an echten Quellen hängt (Harvest, Linkprüfung, Lauf-Skript),
   kommt erst nach Ottos Lauf zur Reife. Das bleibt so, solange Sessions keine
   Quellen abfragen; V5 (Prüflauf in Actions) verkürzt diesen Weg für volle
   Einträge.
3. **Effort, wiederkehrend:** Browser-Checks nicht mitgezogen, Gesamtlauf und
   Fehlerfälle nicht durchgespielt, Wartezeiten im Test geschätzt. Das sind
   Lücken der Sorgfalt, keine des Modells; die Regeln dafür stehen schon in
   §6.5 und `CLAUDE.md` („Tests decken Fehlerfälle ab“, „betroffene
   Browser-Checks“).
4. **Kein Fall für ein größeres Modell.** Die Zuordnung in §3.2 muss nach M5
   nicht geändert werden.
5. **Datenlage:** Für eine echte Diagnose nach §3.1 sollte jeder PR Modell und
   Effort der Sitzung nennen (Frage 4).

---

## 15. Nach M5

### 15.1 Block nach M5 (Projektplan §4)

Direkt nach der Abnahme, vor M6 (Otto, 28.11.2026):

- **`adr/0039`** „Alles Anzeigbare auf die Karte“: A1 Stufe `display` und
  Anzeige-Block in Postgres, A2 Prüfschritt `harvest-display`, A2a
  Lizenzregeln für die Kartenwege (Otto stuft ein, rund 14 500 Einträge),
  A3 Kartendienste als Bild, A4 Vektor-Import mit Spike zu GDAL, A5 Stil der
  Quelle, A6 weitere Raster, A7 Vektor-Dienste über der Grenze, A8 Zuschnitt
  und Export für Vektoren; A9 ruht, A10 ADR „Vektoren im Rezept“, A11 nur bei
  Bedarf. Reihenfolge F13 = 1: A1 und A2 zuerst, dann nach Zahl der Einträge.
  Prüfen: gelistete Einträge mit eigenem Kartenbild in JSON-LD und Sitemap
  (M5-25 F1).
- **`adr/0040`** „Allgemeiner STAC-Dialekt“: S1 Steckbrief und Ableitung,
  S2 Messreihe im Harvest-Lauf, S3 Dialekt `stac-api-v1` mit Wechsel der FSDI,
  S4 Probe und Warteschlange; S1 → S2 → S3, S4 nach S1.
- Eine Gesamtabnahme des Blocks legt der Plan der ersten Aufgabe fest (offen).

### 15.2 Verschobene Aufgaben

Nach dem Anzeige-Block und vor M6, jeweils nur auf Ottos Auftrag (28.11.2026);
beschrieben im M5-Plan §6.2:

- **Keys der Nutzer:** M5-44 bis M5-48 (`adr/0034`; CDSE, CLMS, Landsat;
  Content Security Policy, Weiterleitungen in `gateway`, Kacheln und Jobs mit
  Key; das Schloss im Data catalogue).
- **Vergleich zweier Eingaben:** M5-49 bis M5-54 (`adr/0037`).
- **Sentinel-1:** DS-05b bis DS-05f (`adr/0036`; DS-05d mit der Anpassung der
  Presets „VV dB“/„VH dB“ nach der Kalibrierung).
- **Weitere:** UI-07 (Reiter im Processing-Panel), M5-57 (Gesamtzahl über
  mehrere Datensätze), M5-63 (data.gv.at), M5-33 (swissALTI3D genau verorten),
  M5-34 (Normalize mit Bereich aus den Daten).
- **Neu aus der Abnahme (Otto, 29.11.2026, Frage 2), Stufe A:** Ausweis des
  zweiten Laufs je Quelle. `scripts/harvest-cycle.ps1` schreibt je Quelle
  „Anfragen, davon 304, unverändert“ aus der Ausgabe von `harvest` in die
  `README.md` des Laufs unter `docs/harvest/laeufe/<Tag>/`, damit §7 Punkt 3 im
  Lauf-Bericht steht. Wie die übrigen nur auf Ottos Auftrag.

### 15.3 Offene Punkte

Aus dem M5-Plan §6.2 (Stand 29.11.2026) und diesem Bericht:

1. Zeile „Spatial extent“ ohne Fußabdruck zeigt „—“ statt des Rechtecks der
   Region (Stufe A, Frontend).
2. Suche mit Region DE seit M5-23 langsamer (0,65–0,69 s); Ursache und Ziel
   offen.
3. Suchpanel bei 1280×360: obere Kante wirkt abgeschnitten (nächster
   UI-Sammellauf).
4. Sieben Browser-Checks nur in der Cloud-Umgebung rot (GPU, Basiskarte,
   Fixtures); kein Fehler im Frontend belegt.
5. BEV-Katalog langsam (Smoke 13,8 s, Takt 29.11. 12,9 s); beobachten.
6. Hosts `ge.ch`, `gdi.bsh.de` und 21 Kandidaten ohne CRS: erst mit einem
   CKAN-Adapter relevant.
7. M5-64 F5: die ganze Szene „per band“ aus dem Browser hat noch keine `.qml`.
8. V5: offen, ob PRs der GitHub-App den Prüflauf auslösen (`adr/0031` §6.2).
9. V7: die geplante Aufgabe wird erst eingerichtet, wenn `queue` volle
   Kandidaten zeigt (F1 = 1); heute 0 voll, 45 gelistet.
10. **Neu aus diesem Bericht:** kein Test von M5-16 mit dem Registry-Eintrag
    von WorldCover; kein Browser-Check mit `?dataset=` (M5-25). Der Ausweis je
    Quelle steht als Aufgabe in 15.2, W2, W3, W4 und die Bündelung in 15.4.
11. Vorgemerkt ohne Termin (M5-Plan §6.2): Zeitreihen-Werkzeug mit ADR vorher;
    Vorschlag „Umriss eines gelisteten Eintrags auf der Karte“ (23.11., nicht
    entschieden); Tabellen-Vorschau, Punkte aus Tabellen und Vektoren (jetzt im
    Anzeige-Block).

### 15.4 Vermerke für M6

- **Aus M5-35:** `host_cap` je Host und `global_cap` je Pool (B6);
  Egress-Proxy mit Grenzen je Ziel (B1); Pooler für Postgres (W1); CDN und
  Autoskalierung (B3); Lasttest mit N Instanzen je Prozesstyp
  (`architekturplan.md` 12.4). Bekannte Grenzen von M5-36 bis M6: COG und Zarr
  vom selben Host in einer Anfrage, Datensätze mit zwei Asset-Hosts.
- **Aus M5-35 §7, zurückgestellt (Otto, 29.11.2026):** W2 `WORKER_WORKDIR` nie
  zwischen Workern teilen (in `cloud-umgebung.md` festhalten); W3 Platzbedarf
  beim `claim` prüfen statt danach mit `disk_space` zu scheitern; W4 Wolkenfilter
  nach der Antwort (bis dahin „so lassen“); Bündelung gleicher Anfragen über
  Instanzen (W6, zusammen mit dem Egress-Proxy).
- **Sperre des Takts (M5-24)** auf eigener Verbindung: mit dem Pooler
  transaktionsgebunden machen oder am Pooler vorbei.
- **Modell der Vektorsuche je Instanz `api`** (rund 0,7 GB), Entscheidung mit
  der Planung von M6 (Otto, 27.11.).
- **Takt auf dem Server an** (`EARTHX_HARVESTER_SCHEDULE=on`); automatischer
  Harvest und Linkprüfung auf dem Server (`m5-24-takt-und-health.md` §1,
  `adr/0025` §6.5).
- **Tabellengröße des Harvest** (rund 1 GB; 576 / 363 / 46 MB, Log 19.11.).
- **API-Folge des Kachel-Standard-Looks:** Bänder mit gemessenem Look ohne
  Darstellungsangaben bleiben ohne Bild (`adr/0041`, Otto 29.11.).
- **`paid_offer`** in `display_rules.yaml` setzt die Aufgabe, die ein
  kostenpflichtiges Angebot einführt (`adr/0039`).
- **Vor dem ersten öffentlichen Deployment:** Prototyp-Quellen verschwinden
  (`adr/0024`); Rechtsrat vor öffentlichem Betrieb mit Keys der Nutzer
  (`adr/0034`); AGPL §13, Nominatim/ODbL, Copernicus-Attribution, Nutzungsbedingungen
  (Stand `m4-20-abnahme.md` §14, in M5 nicht neu entschieden).

---

## 16. Fragen an Otto

Nummeriert, Empfehlung zuerst. **Antworten von Otto am 29.11.2026: Fragen 1–4
je Option 1**, mit dem Zusatz zu Frage 2, die Aufgabe in „Nach M5“ aufzunehmen,
und der Erlaubnis zu Frage 4 nur für `.github/pull_request_template.md`.

1. **M5 abnehmen?** → **Antwort: (1), M5 abgenommen mit den drei Abweichungen.**
   - (1) **Empfehlung:** Ja, mit den Belegen in Abschnitt 1–10 und den
     Abweichungen in Punkt 2, 3 und 10, nach deiner Bestätigung von
     „Last checked“ (Abschnitt 11 A). Danach trage ich „— **abgenommen**“ in
     die Überschrift von M5 im Projektplan §4 ein, im selben PR.
   - (2) Erst nach Frage 2 und 3 und den Zeilen aus Abschnitt 11 B.
   - (3) Anders.
2. **Punkt 3: Ausweis je Quelle im Lauf-Bericht.** → **Antwort: (1), hingenommen; Aufgabe in 15.2.**
   - (1) **Empfehlung:** Abweichung hinnehmen. Belege sind die Tests, die
     zweiten Läufe aus M5-19 und deine Zeilen aus Abschnitt 11 B. Nach M5 eine
     kleine Aufgabe der Stufe A: `harvest-cycle.ps1` schreibt je Quelle
     „Anfragen, davon 304, unverändert“ in die `README.md` des Laufs.
   - (2) Hinnehmen ohne Folgeaufgabe.
   - (3) Nicht abnehmen, bis ein Lauf es in der `README.md` zeigt.
3. **Punkt 10: W2, W3, W4 und die Bündelung aus W6 (M5-35 §7).** → **Antwort: (1), nach M6 zurückgestellt (15.4).**
   - (1) **Empfehlung:** Mit deiner Entscheidung nach M6 zurückstellen: W2
     („`WORKER_WORKDIR` nie geteilt“) und W3 kommen zu den Vermerken für M6,
     W4 bleibt wie empfohlen „so lassen“, die Bündelung gehört zum
     Egress-Proxy (B1, M6).
   - (2) W2 sofort in `cloud-umgebung.md` festhalten, den Rest wie (1).
   - (3) Anders.
4. **Auswertung §3: Modell und Effort je PR.** → **Antwort: (1), §3.2 bleibt; Zeile „Modell, Effort“ in der PR-Vorlage, in diesem PR.**
   - (1) **Empfehlung:** §3.2 bleibt unverändert. Die PR-Vorlage
     (`.github/pull_request_template.md`) bekommt eine Zeile „Modell, Effort“,
     als kleine Aufgabe mit deiner Erlaubnis für `.github/`.
   - (2) §3.2 unverändert, keine neue Zeile.
   - (3) Anders.

---

## Zusammenfassung

Sieben der zehn Punkte aus dem M5-Plan §7 sind erfüllt, drei mit Abweichung:
Punkt 2 (PR mit Merge nach Regeln statt Draft-PR, entschieden mit M5-67),
Punkt 3 (Verhalten belegt, der Lauf-Bericht weist es je Quelle nicht aus) und
Punkt 10 (vier kleine Befunde aus M5-35, von Otto am 29.11. nach M6
zurückgestellt). Kein Punkt ist unerfüllt. Punkt 6 trägt Ottos Lauf vom
29.11.2026 (Health-Check 9 von 9) und die Anzeige „Last checked“ mit
2026-11-29 bei allen vollen Datensätzen. **Otto hat M5 am 29.11.2026 abgenommen** (Abschnitt
16); die Log-Zeile „M5 abgenommen“ steht im Log. Nach der Abnahme folgt der Block nach M5
(`adr/0039`, `adr/0040`), danach die verschobenen Aufgaben auf Ottos Auftrag
und M6.
