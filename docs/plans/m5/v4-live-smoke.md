# V4 — Allgemeiner Live-Smoke: Plan-Schritt

**Status (28.11.2026):** Plan angenommen (Otto, 28.11.2026: F1–F4 = 1, §8a); umgesetzt nach den Empfehlungen (§9) im Draft-PR [#448](https://github.com/oscipal/earthX/pull/448).
**Aufgabe:** Vorarbeit V4 aus `adr/0031` §12, Auftrag von Otto vom 28.11.2026. **Stufe B.** Rahmen `docs/plans/m5/m5-discovery-und-suche.md` §6.2 (Zeile „V1–V9“). Voraussetzung V3 ist gemergt ([#444](https://github.com/oscipal/earthX/pull/444), [#447](https://github.com/oscipal/earthX/pull/447)).
**Erlaubnis (Otto, 28.11.2026):** `.github/workflows/` darf geändert werden; `CLAUDE.md`, `.claude/` und `CODEOWNERS` bleiben unberührt.
**Grundlagen:** `adr/0031` §6.4 (Rücksicht), §6.6 (allgemeiner Live-Smoke), §9 Fall 11, §10.1, §10.2 Punkt 10, F15 = 1; `adr/0002` §2 (T-D: echte Quellen nur aus GitHub Actions, nie aus der Session, nie im PR); `adr/0005` §3.6 (klein); `adr/0025` §6.2 (Abstand je Host, `Retry-After`); M5-36 (`hosts.yaml`); `docs/plans/m5/v3-allgemeine-pruefungen.md`.

Belegstufen wie in `adr/0031`: **P** am Quelltext gelesen (Stand `main` 0bbc104), **M** in dieser Sitzung gemessen (lokal, ohne Netz), **A** eigene Ableitung.

---

## 1. Ziel

1. Eine Datei `backend/tests_live/test_registry_smoke.py` prüft **jeden vollen Eintrag der Registry** mit drei Anfragen an die echte Quelle: Katalog, ein Item, ein `Range` (`adr/0031` §6.6).
2. Ab 100 Einträgen prüft ein Lauf nur ein Siebtel, im Wechsel nach ID; jeder Eintrag kommt einmal je Woche dran.
3. Der Workflow sammelt das ganze Verzeichnis `backend/tests_live`. Danach ändert **weder ein neuer Eintrag noch eine neue Smoke-Datei** `.github/` (Checklistenpunkt 10, `adr/0031` §9 Fall 11).
4. Die Smokes je Datensatz gehen darin auf und werden gelöscht.
5. Höflichkeit wie im `gateway` der Plattform: Grenzen je Host aus `hosts.yaml`, `Retry-After`, keine Umgehung. Keine Item-IDs, Kachelnamen, AOI oder `href` in Ausgaben.

**Nicht in V4:** der Prüflauf am Sammel-PR (`onboarding-check.yml`, V5), „Last checked“ in der Oberfläche und der Health-Check des `harvester` (M5-24), gelistete Einträge (`adr/0031` §6.6 Nachtrag: deren Links prüft M5-67/M5-24).

---

## 2. Ausgangslage [P]

### 2.1 Workflow

`.github/workflows/live-smoke.yml`: täglich 05:17 UTC und `workflow_dispatch`, `permissions: contents: read`, kein Secret. Zwei Jobs, jeder nennt seine Testdateien einzeln:

| Job | Dateien |
|---|---|
| `earth-search` | `test_earth_search_smoke`, `test_coverage_smoke`, `test_search_filters_live`, `test_aoi_cloud_filter_live`, `test_sentinel_1_grd_smoke` |
| `cop-dem` | `test_cop_dem_smoke`, `test_worldcover_smoke`, `test_swissalti3d_smoke`, `test_bev_als_dgm_smoke` |

**Befund 1:** `test_meteoswiss_grid_smoke.py` (seit M5-11/M5-58) steht in keinem Job und lief nie in Actions. Die Prüfung von Punkt 10 sah nur den Marker `live_dataset` in der Datei, nicht den Workflow; sie blieb grün. Genau diese Lücke schließt ein Job, der das Verzeichnis sammelt.

### 2.2 Dateien in `backend/tests_live`

| Art | Dateien | prüft |
|---|---|---|
| je Datensatz (7) | `test_earth_search_smoke`, `test_sentinel_1_grd_smoke`, `test_cop_dem_smoke`, `test_worldcover_smoke`, `test_swissalti3d_smoke`, `test_bev_als_dgm_smoke`, `test_meteoswiss_grid_smoke` | Erreichbarkeit, ein Item, ein `Range`; dazu Annahmen der Materialisierung (bekanntes ETag, neuester Stand im Zeitraum, Zahl der Kacheln, CRC64NVME, Zahlungspflicht des Buckets) |
| je Funktion (3) | `test_coverage_smoke`, `test_search_filters_live`, `test_aoi_cloud_filter_live` | Aggregation, Suchfilter, Wolkenanteil in der AOI; alle an Sentinel-2 |

**Befund 2:** Jede Datei baut ihr `gateway` mit `Policy(allowed_hosts=…)` allein, ohne Abstand und Verbindungen aus `hosts.yaml`. Der Abstand von 1 s bei `data.geo.admin.ch` und `data.bev.gv.at` (M5-36) gilt im Smoke heute nicht.

### 2.3 Prüfungen ohne Netz

- `tests/catalog/test_onboarding_checklist.py`: Punkt 10 = je Eintrag eine Datei in `tests_live` mit Marker `live_dataset(<id>)`.
- `tests/test_live_smoke_dry_run.py` (M4-27): spielt jede Datei in `tests_live` gegen Doubles ab; je Datei ein Double, Fehlerfälle für swissALTI3D und BEV.
- `tests/test_backend_lock.py`, `tests/test_python_version.py`: der Workflow installiert aus der Lock-Datei und liest `PYTHON_VERSION`.

---

## 3. Entwurf

### 3.1 Drei Anfragen je Eintrag

Je Adapter eine kleine Funktion; wo der Adapter Lese-Code hat (STAC-Suche, ATOM-Feeds, Item-Liste von MeteoSchweiz), geht sie darüber, wie die Plattform. Die Bucket-Liste liest der Smoke selbst (wenige Zeilen XML). Ein neuer Eintrag mit vorhandenem Adapter braucht nichts; ein neuer Adapter ist ohnehin Vorarbeit (`adr/0031` §9 Fall 2) und bekommt dort seine Zeile.

| Adapter | 1. Katalog | 2. Item | 3. `Range` |
|---|---|---|---|
| `earth-search-v1`, `fsdi-stac-v1` | `GET` Collection; `id` gleich `source_collection_id` | Suche, eine Seite mit einem Item, über `stac_api.search_items` (mit Umschreibung `s3://` → `https`) | erstes Asset der Standard-Visualisierung |
| `cop-dem-bucket`, `esa-worldcover-bucket` | eine Seite der Bucket-Liste (`max-keys` klein, Präfix des Stands) | `HEAD` der ersten `.tif` der Seite: `200` | dieselbe Datei |
| `bev-atom` | Service-Feed; neuester Stichtag mit Kacheln (`bev_atom.tiles_by_date`) | Dataset-Feed der ersten Kachel; genau eine Datei (`bev_atom.file_of`) | diese Datei |
| `meteoswiss-grid` | `GET` Collection | Item-Liste über `meteoswiss_grid.list_units` (ein bis wenige Seiten) | neueste Datei der Standard-Größe |

**Prüfung je Schritt:** Status `200` (Schritt 1, 2), das Item hat ein Asset auf einem `asset_host` des Eintrags (Schritt 2), `206` mit 16 Bytes, deren Anfang zum Format passt (Schritt 3): `cog` = TIFF (`II`/`MM`), `netcdf-refs` = HDF5 oder NetCDF classic. Ein Format ohne Signatur ist ein Fehler des Smoke (wie ein neuer Adapter: Vorarbeit).

Nicht mehr geprüft werden die Annahmen der Materialisierung aus §2.2 (bekanntes ETag, neuer Stichtag, Kachelzahl …). Sie meldet die Materialisierung selbst: Sie bricht bei einem neuen Stichtag (M5-09 A2) oder einem Stand nach dem Zeitraum (M5-08 R1) ab und vergleicht Version bzw. ETag bei jedem Lauf. Dazu F3.

### 3.2 Auswahl: ein Siebtel ab 100 Einträgen

- Unter 100 vollen Einträgen: alle, jeden Lauf. Heute 9.
- Ab 100: Ein Eintrag ist dran, wenn `sha256(id) mod 7` gleich `Tagesnummer (UTC) mod 7` ist. Die Gruppe hängt nur an der ID; ein neuer Eintrag verschiebt keine andere, jeder ist **einmal je Woche** dran [A]. Die Gruppen sind ungefähr gleich groß (bei 100 rund 14 ± 4).
- Die übrigen Einträge erscheinen in der Tabelle als `skipped` mit Grund („not today's share“), so dass der Lauf zeigt, was er ausließ.
- Von Hand (`workflow_dispatch`) wählt eine Eingabe `share`: `rotation` (Standard) oder `all`.

### 3.3 Rücksicht auf die Quellen

- **Ein `gateway` für den ganzen Lauf**, Einträge nacheinander (ein Prozess, wie heute, `tests_live/conftest.py`). So gilt der Abstand je Host auch zwischen Einträgen derselben Quelle (swissALTI3D und beide MeteoSchweiz-Einträge liegen auf `data.geo.admin.ch`).
- **Grenzen aus `hosts.yaml`** (M5-36): Verbindungen, `interval_s`, `timeout_s` je Host, wie `materialize` sie setzt. Allowlist genau die Hosts der vollen Einträge.
- **`Retry-After` und Wiederholung** macht das `gateway` selbst (höchstens wenige Versuche, `Retry-After` bis zur Obergrenze des `gateway`); der Smoke wiederholt nichts darüber hinaus.
- **Unterbrecher je Host:** Scheitert ein Host mit `429`, `5xx`, Zeitüberschreitung oder „Host ruht“, werden die übrigen Einträge mit diesem Host in diesem Lauf übersprungen (Zeile `skipped`, Grund nennt den Host). Ein `404` o. Ä. ist ein Fehler des Eintrags, nicht des Hosts; er sperrt nichts. Der Lauf ist durch den ersten Fehler schon rot; weitere Anfragen helfen niemandem.
- **`User-Agent`** wie überall aus `EARTHX_USER_AGENT` bzw. dem Standard des `gateway` (Projekt und Repo, keine Person).
- Je Eintrag 3 Anfragen (MeteoSchweiz: Item-Liste mit wenigen Seiten), 16 Bytes Nutzlast im `Range`. Bei 9 Einträgen rund 30 Anfragen je Lauf.

### 3.4 Was nirgends erscheint

- Meldungen und Zusammenfassung nennen nur: Eintrags-ID, Schritt, Status, Dauer, Host. **Nie** Item-ID, Kachelname, Pfad, `href`, Abfrage oder Ausschnitt einer Antwort.
- Fehler des `gateway` gehen nur mit Klasse und Status in die Meldung (sein Text enthält bei `UpstreamError` einen Ausschnitt der Antwort).
- Das Log des `gateway` (eine Zeile je Anfrage mit Pfad, `earthx.gateway`) wird für den Smoke auf `WARNING` gestellt, damit pytest es bei einem Fehler nicht als „Captured log“ ausgibt.
- Keine AOI: Die Suche läuft ohne `bbox` und ohne Zeitfenster (ein Item genügt).

### 3.5 Ergebnis

- **Ein Test, eine Zeile je Eintrag:** `test_every_full_entry_answers_three_requests` prüft alle fälligen Einträge nacheinander mit einem `gateway`; ein roter Eintrag beendet nur seine Zeile, am Ende schlägt der Test mit der Liste der roten Einträge fehl. (Ein Test je Eintrag bräuchte ein `gateway` über mehrere Tests und damit eine Fixture über das Modul hinweg; der Abstand je Host hinge dann an der Event-Schleife von anyio.)
- **Zusammenfassung des Jobs** (`$GITHUB_STEP_SUMMARY`): eine Tabelle, eine Zeile je Eintrag: ID · Katalog (Status, ms) · Item (Status, ms) · `Range` (Status, ms) · Ergebnis bzw. Grund. Geschrieben vom Smoke am Ende, nur wenn die Variable gesetzt ist.
- **Artefakt** `live-smoke-report` (JSON mit denselben Feldern und dem Zeitpunkt des Laufs), 30 Tage. Für F2, Option 2 vorbereitet; wird bis dahin von nichts gelesen.
- Rot heißt Diagnose, nicht Löschen: Ein roter Smoke ändert nie die Registry (`adr/0031` §10.3).

### 3.6 Workflow

```yaml
on:
  schedule:
    - cron: "17 5 * * *"      # wie heute; F1
  workflow_dispatch:
    inputs:
      share: {type: choice, options: [rotation, all], default: rotation}
permissions:
  contents: read
jobs:
  live-smoke:                  # ein Job, das ganze Verzeichnis
    steps: checkout, setup-python (PYTHON_VERSION), Install aus der Lock-Datei,
           pytest backend/tests_live, upload-artifact (if: always())
```

Ein Job statt zwei: Die Trennung je Quelle (M2-08 F3: „rot in einer färbt die andere nicht“) übernimmt jetzt die Zeile je Eintrag; ein roter Eintrag beendet nur sich selbst. Neue Smoke-Dateien (z. B. eine Funktion) laufen ohne Änderung an `.github/` mit.

### 3.7 Checklistenpunkt 10

Fassung v1.1 („vom T-D-Smoke abgedeckt“) heißt jetzt: Der allgemeine Smoke prüft den Eintrag. Neuer Test statt des Markers:

- Der Smoke parametrisiert über `registry()` (keine Liste von IDs).
- Jeder Adapter, den ein voller Eintrag nennt, hat eine Funktion in `ENTRY_CHECKS`; jedes Format eine Signatur.
- Der Workflow sammelt `backend/tests_live` als Verzeichnis und nennt keine einzelne Datei.

Der Marker `live_dataset` entfällt (in `pyproject.toml` und den drei Funktions-Smokes); `projektuebersicht.md` §5 Punkt 10 bekommt einen Nachtrag.

### 3.8 Prüfungen ohne Netz

`tests/test_registry_smoke_offline.py` spielt den Smoke gegen ein Double je Adapter ab, mit derselben Naht wie M4-27 (`Gateway` mit `MockTransport`, Auflösung und Warten ersetzt):

- jeder Eintrag der Registry besteht gegen sein Double; je Eintrag genau drei Anfragen (MeteoSchweiz: Item-Liste mit einer Seite = drei);
- Gegenfälle je Schritt: Katalog `404`, Item ohne Asset auf einem Asset-Host, `Range` mit `200` statt `206`, falsche Signatur → Befund mit Schritt und ohne `href`;
- Auswahl: unter 100 alle; ab 100 jeder genau einmal in sieben Tagen; `all` wählt alle; ein falscher Wert von `share` ist ein Fehler;
- Unterbrecher: nach `503` auf einem Host wird der nächste Eintrag desselben Hosts übersprungen, einer auf einem anderen Host nicht;
- keine Ausgabe enthält `href` oder Item-ID der Doubles;
- `ENTRY_CHECKS` deckt jeden Adapter der Registry; ein Eintrag mit unbekanntem Adapter ist ein Befund;
- Workflow: ein Job, `pytest backend/tests_live` ohne Dateinamen, `schedule` und `workflow_dispatch` mit `share`, `permissions: contents: read`, kein `secrets.`, kein `pull_request`.

`tests/test_live_smoke_dry_run.py` verliert die Doubles und Gegenfälle der gelöschten Dateien und schließt den Registry-Smoke aus seiner Schleife aus (eigene Datei oben).

---

## 4. Folgen für andere Dokumente

- `projektuebersicht.md` §5 Punkt 10: Nachtrag „allgemeiner Live-Smoke (V4)“.
- `adr/0031` §6.6: Nachtrag „umgesetzt in V4“ mit Verweis auf diesen Plan.
- M5-Plan §6.2, Zeile V1–V9: V4 mit Draft-PR (nächste Doku-Runde).
- `docs/ENTSCHEIDUNGSLOG.md`: eine Zeile für Plan und Umsetzung.

## 5. Risiken

- Der erste Lauf nach dem Merge ist der erste echte Beleg; die Session darf die Quellen nicht erreichen (`adr/0002`). Die Offline-Prüfungen belegen nur Aufrufe und Form, nicht die Quelle. **Otto startet nach dem Merge einmal von Hand mit `share: all`.**
- MeteoSchweiz lief nie in Actions (Befund 1); rot beim ersten Lauf wäre ein neuer Befund, kein Fehler von V4.
- Die Suche ohne `bbox` gibt bei Earth Search die neueste Szene; eine Szene ohne Asset der Standard-Visualisierung (Sentinel-1 nur HH/HV) deckt die Liste `[vv, hh]` ab [P].

## 6. Umfang und Schnitt

| PR | Inhalt | Schätzung [A] |
|---|---|---|
| **1** | Plan, Logzeile, `test_registry_smoke.py`, Offline-Tests, Workflow, Punkt 10 neu, Smokes je Datensatz und ihre Doubles gelöscht, Nachträge | +650 / −1 000 (davon ~200 Plan) |

Ohne Löschungen und Plan rund 450 Zeilen, knapp über dem Richtwert. Ein zweiter PR nur, wenn der erste deutlich größer wird. Gemessen: §9.

---

## 7. Was nicht entschieden ist

Wie oft der Smoke läuft und wie er mit „Last checked“ zusammenhängt, steht in keinem Dokument; `adr/0031` §10.1 nennt „täglich nach dem Merge“ für den Smoke und M5-24 für „Last checked“, ohne die Verbindung. Deshalb F1 und F2.

## 8. Fragen an Otto

**F1 — Wann läuft der Smoke?**
1. Täglich nach Zeitplan in GitHub Actions (05:17 UTC wie heute) und von Hand über `workflow_dispatch` **(Empfehlung:** `adr/0031` §10.1 rechnet mit „täglich“; das Repo ist öffentlich, Minuten kosten nichts; ohne Zeitplan prüft bis M5-24 niemand nach dem Merge)
2. Nur von Hand (`workflow_dispatch`)
3. Wöchentlich nach Zeitplan, dann immer alle Einträge (kein Siebtel)

**F2 — Wie hängt das Ergebnis mit „Last checked“ (M5-24) zusammen?**
1. Getrennt: Der Smoke ist Diagnose in Actions (rot → Triage nach Projektplan §6) und schreibt nichts in die Plattform. „Last checked“ kommt allein aus dem Health-Check von M5-24, der dieselben drei Anfragen je Eintrag nutzt: lokal über „EarthX Harvest“ (Takt-Schalter aus), auf dem Server automatisch (Schalter an). M5-24 hebt dazu `ENTRY_CHECKS` aus `tests_live` in Produktivcode, der Smoke ruft dann diesen **(Empfehlung:** kein Secret in Actions, „zuletzt geprüft“ stammt von der IP der Plattform, M2-08 §4.4 gilt weiter)
2. M5-24 liest das JSON-Artefakt des letzten Smoke-Laufs und setzt daraus „Last checked“ (braucht einen Token für die GitHub-API und eine Abhängigkeit der Plattform von Actions)
3. Wie 1; zusätzlich entfällt der Smoke, sobald M5-24 auf dem Server läuft (M6)

**F3 — Die Annahmen der Materialisierung in den alten Smokes (bekanntes ETag, neuer Stichtag, Kachelzahl, CRC64NVME, Zahlungspflicht)?**
1. Entfallen mit den Dateien; die Materialisierung meldet sie selbst beim nächsten Lauf **(Empfehlung)**
2. Bleiben als eigene Datei je Adapter in `tests_live` (läuft mit, ändert `.github/` nicht, ist aber wieder Code je Quelle)

**F4 — Wo liegen die Prüfungen je Adapter?**
1. In `backend/tests_live/test_registry_smoke.py`, wie `adr/0031` §6.6 vorschlägt; M5-24 verschiebt sie in Produktivcode (F2) **(Empfehlung)**
2. Schon jetzt als Produktivcode (z. B. `earthx.discovery.smoke`), damit M5-24 sie nur noch aufruft

---

## 8a. Antworten Otto (28.11.2026)

F1–F4 = 1, wie gebaut: täglich nach Zeitplan in Actions und von Hand; „Last checked“ getrennt vom Smoke, allein aus dem Health-Check von M5-24 mit denselben drei Anfragen (M5-24 hebt `ENTRY_CHECKS` dazu in Produktivcode); die Annahmen der Materialisierung entfallen mit den alten Dateien; die Prüfungen bleiben bis M5-24 in `tests_live`.

## 9. Umsetzung (28.11.2026)

Gebaut nach den Empfehlungen F1–F4 in einem Draft-PR (Branch `claude/great-keller-cb6mv8`).

- **`backend/tests_live/test_registry_smoke.py`:** `ENTRY_CHECKS` je Adapter (§3.1), `SIGNATURES` je Format, `todays_share` (§3.2), `check_entries` mit Unterbrecher je Host (§3.3), `summary` und `write_report` (§3.5), `policy_for` mit den Grenzen aus `hosts.yaml`. Ein Test über alle fälligen Einträge (§3.5); das Log von `earthx.gateway` steht für ihn auf `WARNING` (§3.4).
- **Workflow:** ein Job `live-smoke`, `pytest backend/tests_live`, Zeitplan 05:17 UTC wie bisher, `workflow_dispatch` mit `share` (`rotation`, `all`), Artefakt `live-smoke-report` (30 Tage), `timeout-minutes: 30`.
- **Gelöscht:** die sieben Smokes je Datensatz (§2.2) und in `tests/test_live_smoke_dry_run.py` ihre Doubles und Gegenfälle. Die Wiederholung dort spielt jetzt auch den Registry-Smoke ab und leert vorher `GITHUB_STEP_SUMMARY`, damit die CI keine synthetische Tabelle in ihre eigene Zusammenfassung schreibt.
- **Punkt 10:** `test_every_registry_entry_is_covered_by_the_live_smoke` fragt den Smoke (Prüfung für den Adapter, Signatur für das Format); Gegenfall ein Eintrag mit `zarr`. Marker `live_dataset` aus `pyproject.toml` und den drei Funktions-Smokes entfernt.
- **Offline (`tests/test_registry_smoke_offline.py`, 26 Tests):** alle neun Einträge grün mit genau drei Anfragen je Eintrag; Fehler je Schritt (Katalog `404`, `HEAD` `403`, Dataset-Feed `410`, `Range` mit `200`, fremde ID der Collection, kein Asset der Standard-Visualisierung, Asset auf fremdem Host ohne Abruf, Adresse, die das `gateway` ablehnt (nur die Zeile rot), falsche Signatur, leerer Service-Feed, Item-Liste ohne Größe, unbekannter Adapter, Format ohne Signatur); keine Ausgabe nennt Kachel, Szene, Pfad oder `https://`; Unterbrecher (`503` sperrt den Host, `404` nicht); Auswahl (unter 100 alle, ab 100 jeder genau einmal in sieben Tagen, ein neuer Eintrag verschiebt keinen anderen, `all`, falscher Wert); der Test selbst schreibt Tabelle und Bericht; Workflow (ein Job über das Verzeichnis, nur `schedule` und `workflow_dispatch`, `contents: read`, kein `secrets.`).
- **Gegenprobe [M]:** Mit `206`-Prüfung und Unterbrecher abgeschaltet werden genau die zugehörigen Tests rot.
- **Umfang [M]:** +900 / −1 100 Zeilen ohne Doku (Offline-Tests rund 450, Smoke rund 370 nach `ruff format`), netto weniger Code als vorher. Mit Löschungen und ohne sie über dem Richtwert; ein Schnitt in zwei PRs hätte einen Zwischenstand mit doppelten Smokes ergeben, daher ein PR.
- **Nicht gelaufen:** der Smoke gegen die echten Quellen (`adr/0002`: nie aus der Session). **Nach dem Merge einmal von Hand mit `share: all` starten** (§5).
