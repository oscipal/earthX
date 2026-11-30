# V5 — Prüflauf mit echten Daten am Sammel-PR: Plan-Schritt

**Status (29.11.2026):** Plan angenommen (Otto, 29.11.2026: F1–F5 = 1, §9a); umgesetzt im Draft-PR [#458](https://github.com/oscipal/earthX/pull/458) (§10); Probelauf an einem Test-PR grün (§9a, §11).
**Aufgabe:** Vorarbeit V5 aus `adr/0031` §12, Auftrag von Otto vom 29.11.2026. **Stufe B.** Rahmen `docs/plans/m5/m5-discovery-und-suche.md` §6.2 (Zeile „V1–V9“).
**Erlaubnis (Otto, 29.11.2026):** `.github/workflows/` darf geändert werden; `CLAUDE.md`, `.claude/` und `CODEOWNERS` bleiben unberührt.
**Grundlagen:** `adr/0031` §6 (Prüfung mit echten Daten, F9 = 1), §6.4 (Rücksicht), §9, §10.1, §11 (Wegwerf-Datenbank); `adr/0002` §2 (T-D: echte Quellen nur aus GitHub Actions, nie aus der Session); `docs/plans/m5/v3-allgemeine-pruefungen.md` (Kachel, Statistik, Prüfschritt je Profil); `docs/plans/m5/v4-live-smoke.md` (Workflow-Form, Unterbrecher je Host); `docs/plans/m5/m5-24-takt-und-health.md` (`earthx.discovery.health`); `docs/plans/m5/v6-warteschlange.md` (Sammel-PR, Lauf `onboarding/<datum>`).

Belegstufen wie in `adr/0031`: **P** am Quelltext gelesen (Stand `main` da60119), **M** in dieser Sitzung gemessen (lokal, ohne Netz), **A** eigene Ableitung.

---

## 1. Ziel

1. Ein Workflow `.github/workflows/onboarding-check.yml` läuft an jedem PR dieses Repos, der Dateien unter `backend/catalog/datasets/` hinzufügt oder ändert, und prüft **jeden neuen oder geänderten Eintrag mit echten Daten** (`adr/0031` §6.3):
   1. erreichbar,
   2. Items in eine Wegwerf-Datenbank,
   3. eine Kachel,
   4. ein kleiner Job,
   5. eine Statistik.
2. `materialize` bekommt eine Begrenzung auf **wenige Items je Eintrag**, die nur der Prüflauf nutzt (Produktivcode, `adr/0031` §6.3 Schritt 2).
3. Kein neuer Prüfcode, wo es schon einen gibt: Schritt 1 ist der Health-Check aus `earthx.discovery.health` (M5-24), Kachel, Statistik und Prüfschritt kommen aus den allgemeinen Prüfungen von V3.
4. Nicht Pflicht für den Merge, nur Leserecht, kein Secret; Ergebnis als Zusammenfassung des Jobs und als JSON-Artefakt (F9 = 1).
5. Ein Probelauf, den Otto an einem kleinen Test-PR von Hand auslöst (§8).

**Nicht in V5:** gelistete Einträge (sie kommen über Lauf-Freigaben nach Postgres, nicht als Datei unter `datasets/`; ihre Links prüft M5-67), der Kommentar am PR (F9 Option 2, verworfen), das Übertragen der Tabelle in den PR-Text (macht der Lauf, V7), Änderungen an `CLAUDE.md`.

---

## 2. Ausgangslage [P]

| Stelle | Stand |
|---|---|
| `earthx.discovery.health` | `check_entries(entries, gateway=…, day=…, share=…)`: drei Anfragen je Eintrag (Katalog, Item, `Range`), Unterbrecher je Host, `policy_for(entries)` mit den Grenzen aus `hosts.yaml`; Zeilen ohne Adresse |
| `earthx.discovery.materialize` | `run_materialize` liest die **ganze** Quelle: FSDI rund 1 000 Seiten (17 min), DEM-Bucket rund 27 Listenseiten, WorldCover 3, BEV eine Anfrage je Kachel des Stichtags, MeteoSchweiz alle Einheiten; schreibt den Lauf in `earthx_materialize_runs`, löscht Items, die nicht mehr da sind, und bestellt Pyramiden |
| `earthx.api.tiler.build_app(registry)` | mit dem eigenen `lifespan`: Items aus pgstac (materialisiert) bzw. über den Adapter (föderiert), `gateway` mit den Hosts der Registry |
| V3, `tests/catalog/test_entry_checks.py` | `render_params` (Kachel wie der Viewer), `visible_pixels` (nicht nur Nodata), Statistik mit `count > 0` |
| V3, `tests/catalog/test_onboarding_processing.py` | `operator_of` (Prüfschritt aus dem Profil, sonst `OPERATOR_FOR`), `check_params` (Parameter aus dem Eintrag), Job über `accept_order` und `processing.run` |
| `.github/workflows/` | `ci.yml` (Postgres-Image aus `compose/postgres`, `pypgstac migrate`), `live-smoke.yml` (V4) |
| Tests zu Workflows | `test_backend_lock.py` (jeder Workflow installiert aus der Lock-Datei), `test_python_version.py` (`PYTHON_VERSION` je Workflow), `test_registry_smoke_offline.py` (Form von `live-smoke.yml`) |

**Befund 1:** `discovery` darf weder `api` noch `processing` importieren (`architekturplan.md` 3.1). Kachel und Job lassen sich also nicht in `earthx.discovery` zusammensetzen. Darauf zielt F1.

**Befund 2:** Die Helfer von V3 liegen in Testmodulen mit Fixtures für synthetische Raster. Damit der Prüflauf sie ohne Kopie nutzt, ziehen sie in ein gemeinsames Modul ohne Fixtures (§4.4).

---

## 3. Begrenzung von `materialize` (PR 1)

### 3.1 Form

- Neuer Parameter **`limit`** an `adapters.materialize_items` und an jedem Materialisierer (`MaterializeItems`-Protokoll). Ohne `limit` ändert sich nichts.
- Mit `limit` liest der Adapter nur den Anfang der Quelle und gibt höchstens `limit` Items; `known_version` gilt dann nicht (immer „loaded“), und die 1-%-Schwelle gegen fehlende Dateien entfällt, weil sie eine ganze Liste voraussetzt. Die Prüfung jedes einzelnen Items (Geometrie, Host, Asset-Schlüssel) bleibt.
- Neuer Befehl in `discovery.materialize`: **`sample_items(conn, config, *, gateway, limit)`**. Er schreibt die Items mit `upsert_items` und sonst nichts: **keine Zeile in `earthx_materialize_runs`, kein Löschen, keine Pyramide**. So kann eine Stichprobe nie eine echte Datenbank verkleinern oder eine Fassung bestätigen. Die Befehlszeile von `materialize` bekommt keinen Schalter dafür.

### 3.2 Je Adapter [P/A]

| Adapter | mit `limit` | Anfragen |
|---|---|---|
| `fsdi-stac-v1` | Collection, dann **eine** Suchseite mit `limit` Items | 2 |
| `cop-dem-bucket` | `tileList.txt`, Sperrliste, **eine** Seite der Bucket-Liste; Items = Kacheln der Liste, die auf der Seite stehen und nicht gesperrt sind, die ersten `limit` | 3 |
| `esa-worldcover-bucket` | Gitter, **eine** Seite der Bucket-Liste; Items = Kacheln des Gitters mit Datei auf der Seite, die ersten `limit` | 2 |
| `bev-atom` | Service-Feed, Dataset-Feeds der ersten `limit` Kacheln des neuesten Stichtags | 1 + `limit` |
| `meteoswiss-grid` (`detect: units`) | Item-Liste, die neuesten `limit` Einheiten, daraus die Items wie beim ersten Lauf | Liste + Köpfe je Einheit |
| föderiert (`earth-search-v1`) | kein `materialize`; Schritt 2 ist eine Suchseite über den Adapter mit `limit` Items | 1 |

**Wert:** `CHECK_ITEMS = 5` (F2). Bei BEV sind das 6 Anfragen, unter den „höchstens 10“ aus `adr/0031` §6.3.

---

## 4. Der Prüflauf (PR 2)

### 4.1 Welche Einträge

- Die Dateien unter `backend/catalog/datasets/`, die der PR **hinzufügt oder ändert** (`git diff --diff-filter=AM` gegen die Basis des PR). Gelöschte Einträge und andere Dateien zählen nicht.
- **Mehr als 10:** der Lauf bricht mit „too many entries“ ab, ohne eine Quelle zu fragen (`adr/0031` §6.4).
- **Zwischenspeicher nach Hash** (`adr/0031` §6.2, K5): Schlüssel ist SHA-256 der YAML. Ein grünes Ergebnis desselben Hashes aus einem früheren Lauf am selben PR wird übernommen (Zeile „cached“), ein rotes nicht (F5). Über `actions/cache` je PR; ein Lauf von Hand (`workflow_dispatch`) prüft alles neu.

### 4.2 Ablauf

Ein Job, Einträge nacheinander (`adr/0031` §6.3):

1. Postgres wie in `ci.yml` (Image aus `compose/postgres`, Schicht-Cache nur lesen), `pypgstac migrate`, `python -m earthx.catalog.load` mit der Registry des PR. Das ist die **Wegwerf-Datenbank**: Sie lebt nur im Job (`adr/0031` §11, M5-Plan §6.5).
2. Je Eintrag:

| Schritt | Wie | Prüfung | Grenze |
|---|---|---|---|
| 1. erreichbar | `health.check_entries([eintrag], share="all")` (M5-24) | Zeile `ok` | 3 Anfragen |
| 2. Items | materialisiert: `materialize.sample_items(limit=5)` in die Wegwerf-Datenbank; föderiert: eine Suchseite mit 5 Items über den Adapter | mindestens ein Item | §3.2 |
| 3. Kachel | `tiler` im Prozess (`build_app(registry)` mit eigenem `lifespan`, also pgstac bzw. Adapter wie in Betrieb), Kachel des ersten Items mit `render_params` (V3) | `200`, nicht leer, sichtbare Pixel (`visible_pixels`, V3) | Range-Reads über `gateway` |
| 4. Job | Auftrag mit dem Prüfschritt des Profils (`operator_of`, `check_params`, V3) über rund 1 km² um die Mitte des ersten Items, `accept_order`, dann `processing.run` in einem Kindprozess | COG geschrieben (`cog_validate`), gültige Pixel > 0 | 5 min |
| 5. Statistik | `/statistics` des `tiler` auf dem Standard-Asset des ersten Items; dazu die Band-Statistik des Job-Ergebnisses (V3 F5 = 1) | `count > 0`, `min <= max` | 1 Lauf |

- **Kachel:** die kleinste Zoomstufe ab `viewer.min_zoom` (sonst 10), bei der die Kachel um die Mitte des Items ganz in seiner Ausdehnung liegt, höchstens 18.
- **AOI:** entsteht zur Laufzeit aus dem Footprint und steht nirgends (§5).
- **Ein roter Schritt** beendet nur den Eintrag (`adr/0031` §6.3); die übrigen Schritte des Eintrags erscheinen als „not reached“.
- **Gelesene Megabyte:** GDAL liest die Bytes selbst, an `gateway` vorbei nur geprüft (B8); einen Zähler gibt es nicht [P]. Die Grenze von 64 MB aus `adr/0031` §6.3 hält der Lauf über die AOI von 1 km² und die Zeitgrenze; die Tabelle nennt Dauer und Größe des Ergebnisses statt „MB gelesen“ (F4).

### 4.3 Rücksicht auf die Quellen (`adr/0031` §6.4)

- Ein `gateway` je Schritt-Art mit den Grenzen aus `hosts.yaml`: Schritte 1–2 über `health.policy_for` (Abstand und Verbindungen je Host, wie `materialize`), Kachel und Job über den `tiler` (Verbindungen je Host; Kacheln halten keinen Abstand, M5-36 G3).
- **Unterbrecher je Host** wie im Smoke: Scheitert ein Host mit `429`, `5xx`, Zeitüberschreitung oder „Host ruht“, werden die übrigen Einträge mit diesem Host übersprungen (`skipped`, Grund nennt den Host).
- `User-Agent` aus `EARTHX_USER_AGENT` bzw. dem Standard des `gateway`; `Retry-After` macht das `gateway`.
- Je Eintrag rund 10–15 Metadaten-Anfragen; je Lauf höchstens 10 Einträge.
- `concurrency` je PR mit Abbruch des älteren Laufs.

### 4.4 Wo der Code liegt (F1)

| Datei | Inhalt |
|---|---|
| `backend/tests/catalog/entry_checks.py` (neu, ohne Fixtures) | `operator_of`, `check_params`, `OPERATOR_FOR`, `render_params`, `visible_pixels`; aus den beiden V3-Testmodulen dorthin verschoben, diese importieren sie von dort |
| `backend/tests_onboarding/` (neu) | `conftest.py` (ein Prozess, wie `tests_live`), `onboarding_check.py` (Auswahl, Zwischenspeicher, die fünf Schritte, Tabelle, Bericht), `test_onboarding_check.py` (ein Test über alle gewählten Einträge, wie der Smoke) |
| `.github/workflows/onboarding-check.yml` (neu) | §4.5 |

Eigenes Verzeichnis statt `tests_live`, damit der tägliche Smoke (`pytest backend/tests_live`) den Prüflauf nicht einsammelt; `pytest` allein sammelt nur `backend/tests` (`pyproject.toml`). Testcode darf alle Module importieren, wie der Smoke vor M5-24; an den Importverträgen ändert sich nichts.

### 4.5 Workflow

```yaml
on:
  pull_request:
    types: [opened, synchronize, reopened]
    paths: ["backend/catalog/datasets/**"]
  workflow_dispatch:
    inputs:
      pr: {description: "Number of the pull request to check again", required: true, type: number}
permissions:
  contents: read
  pull-requests: read          # nur für workflow_dispatch: Kopf und Basis des PR lesen
concurrency:
  group: onboarding-check-${{ github.event.pull_request.number || inputs.pr }}
  cancel-in-progress: true
jobs:
  check:
    if: github.event_name == 'workflow_dispatch' || github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ubuntu-24.04
    timeout-minutes: 60
    steps: PR auflösen (bei workflow_dispatch: gh api, Fork abgelehnt), checkout, Postgres, Python aus der Lock-Datei,
           pypgstac migrate, catalog.load, Zwischenspeicher, pytest backend/tests_onboarding, Artefakt
```

- **Nie `pull_request_target`**, kein `secrets.`, nur Branches dieses Repos (`adr/0031` §6.2). Bei `workflow_dispatch` liest der Job Kopf und Basis des PR über die API und bricht ab, wenn der Kopf in einem Fork liegt.
- **Kein Pflicht-Check:** Der Workflow steht in keinem Branch-Schutz; Branch-Schutz ändere ich nicht. Ein roter Eintrag macht den Job rot (F3), den Merge hält das nicht auf.
- **Ergebnis:** `$GITHUB_STEP_SUMMARY` mit einer Zeile je Eintrag und Artefakt `onboarding-check-report` (JSON, 30 Tage). Spalten nach `adr/0031` §6.3: ID · erreichbar (Ergebnis, ms) · Items (Zahl, s) · Kachel (Status, ms, sichtbare Pixel in %) · Job (Ergebnis, s, KB des Ergebnisses) · Statistik · Anfragen je Host · Hinweis.
- **Kosten:** Einrichtung rund 3–4 min, je Eintrag 1–3 min [A]; öffentliches Repo, Standard-Runner kostenlos (`adr/0031` §6.5).

---

## 5. Was nirgends erscheint

- Keine Item-ID, kein Kachelname, kein Pfad, keine `href`, keine signierte URL, keine AOI und kein Ausschnitt einer Antwort in Tabelle, Bericht, Meldung oder Log (`CLAUDE.md`, M5-Plan §10).
- Gründe nur als Schritt, Klasse und Status (`health._describe`, für den Prüflauf öffentlich als `describe_error`).
- Das Log von `earthx.gateway` steht auf `WARNING`, wie im Smoke (V4 §3.4).
- Die Kachel ist im Bericht nur Zoomstufe und Anteil sichtbarer Pixel, nie `x`/`y`.

## 6. Prüfungen ohne Netz

**PR 1 (`materialize` mit `limit`):**

- je Adapter gegen Doubles: höchstens `limit` Items, genau die Anfragen aus §3.2 (keine zweite Listenseite, keine zweite Suchseite), Items einzeln geprüft wie ohne `limit`; `limit` < 1 ist ein Fehler; ohne `limit` unverändert (bestehende Tests);
- `sample_items` schreibt Items, aber keine Zeile in `earthx_materialize_runs`, löscht nichts und bestellt keine Pyramide (Postgres der Tests, T-C); ein föderierter Eintrag wird abgelehnt.

**PR 2 (Prüflauf):**

- Auswahl: hinzugefügt und geändert ja, gelöscht und andere Dateien nein; mehr als 10 → Abbruch ohne Anfrage;
- Zwischenspeicher: gleicher Hash und grün → übernommen; rot oder anderer Hash → neu;
- die fünf Schritte gegen die synthetische Kette von V3 für jeden Eintrag mit Fixture-Beschreibung (Kachel, Job, Statistik grün); Gegenfälle: Raster nur Nodata → Kachel rot; Quelle `503` → Unterbrecher sperrt den Host, `404` nicht;
- keine Ausgabe enthält `://`, Item-ID oder Kachelnamen der Doubles;
- Workflow: Auslöser `pull_request` mit Pfadfilter und `workflow_dispatch` mit `pr`, kein `pull_request_target`, kein `secrets.`, `permissions` nur `contents: read` und `pull-requests: read`, Bedingung „gleiches Repo“, `concurrency` je PR, Installation aus der Lock-Datei, `PYTHON_VERSION`, `pytest backend/tests_onboarding` (aufgenommen in `test_backend_lock.py`, `test_python_version.py`).

## 7. Umfang und Schnitt

Ein Draft-PR (die Sitzung ging davon aus, nur auf ihren einen Branch pushen zu dürfen; sie kann für einen zweiten PR einen weiteren `claude/`-Branch anlegen, A2, #471), in zwei Teilen als getrennte Commits:

| Teil | Inhalt | Schätzung [A] |
|---|---|---|
| **1** | Plan, Logzeile, `limit` in fünf Adaptern und im Dispatch, `sample_items`, `sample_units`, Tests | +350 / −20 ohne Plan |
| **2** | `entry_checks.py` (Umzug), `tests_onboarding/`, Workflow, Tests zum Workflow, Nachträge | +450 / −80 |

Zusammen über dem Richtwert von 400 Zeilen; ein Schnitt in zwei PRs bräuchte einen zweiten Branch.

## 8. Probelauf (Otto, von Hand)

Ein Test-PR, der einen bestehenden Eintrag mit einer Kommentarzeile berührt, startet den Prüflauf über `pull_request`, auch bevor V5 gemergt ist: GitHub nimmt den Workflow aus dem PR selbst. `workflow_dispatch` geht erst, wenn der Workflow auf `main` liegt [S]. Die Schritte: §11.

---

## 9. Fragen an Otto

**F1 — Wo liegt der Prüfcode (§4.4, Befund 1)?**
1. Testcode in `backend/tests_onboarding/`, die V3-Helfer in einem gemeinsamen Testmodul; die Begrenzung von `materialize` ist Produktivcode **(Empfehlung:** keine Änderung an Importgrenzen; der Prüflauf ist eine Prüfung, kein Teil der Plattform, wie der Smoke vor M5-24)
2. Produktivmodul unter `earthx.api` (darf alles importieren), aufgerufen als `python -m earthx.api.onboarding_check`
3. Neues Modul mit eigenem Importvertrag (Lockerung der Grenzen, braucht ein ADR)

**F2 — Wie viele Items je Eintrag (§3.2)?**
1. 5 **(Empfehlung:** reicht für Kachel und Job, BEV bleibt bei 6 Anfragen)
2. Eine Seite bzw. 50, wie `adr/0031` §6.3
3. 1

**F3 — Rot oder grün bei einem roten Eintrag (§4.5)?**
1. Der Job wird rot, ist aber kein Pflicht-Check **(Empfehlung:** sichtbar am PR, ohne die Zusammenfassung zu öffnen; Merge bleibt möglich)
2. Der Job bleibt immer grün; rot steht nur in der Zusammenfassung

**F4 — „MB gelesen“ (§4.2)?**
1. Nicht messen; Grenze über AOI (1 km²) und Zeit (5 min), die Tabelle nennt Dauer und Größe des Ergebnisses **(Empfehlung:** GDAL liest an `gateway` vorbei, ein Zähler wäre eine Änderung im Leseweg)
2. Einen Byte-Zähler im Leseweg bauen (eigene Aufgabe vor V5)

**F5 — Zwischenspeicher (§4.1)?**
1. Nur grüne Ergebnisse übernehmen; rote laufen beim nächsten Push neu **(Empfehlung:** ein Husten der Quelle bleibt nicht kleben)
2. Alle Ergebnisse übernehmen; neu nur über `workflow_dispatch`

## 9a. Antworten Otto und Probelauf (29.11.2026)

**F1–F5 = 1**, wie gebaut:

- Der Prüfcode ist Testcode in `backend/tests_onboarding/`.
- Die Stichprobe umfasst 5 Items je Eintrag.
- Ein roter Eintrag macht den Job rot, ohne Pflicht-Check zu sein.
- „MB gelesen“ wird nicht gemessen; die Grenze halten 1 km² und 5 min.
- Der Zwischenspeicher übernimmt nur grüne Ergebnisse.

**Probelauf (Otto, Test-PR gegen den Branch von #458):** `esa-worldcover-2021` hat alle fünf Schritte bestanden:

| Schritt | Ergebnis |
|---|---|
| erreichbar | `ok` |
| Items | `ok` |
| Kachel | `ok`, Zoom 8, 19 % sichtbar |
| Job | `ok`, `mask`, 3 KB |
| Statistik | `ok` |

Es gingen 6 Metadaten-Anfragen an `esa-worldcover.s3.eu-central-1.amazonaws.com`. Damit ist der erste echte Lauf belegt: Auslösung über `pull_request` mit Pfadfilter, Wegwerf-Datenbank, Stichprobe, `tiler`, Job im Kindprozess und Zusammenfassung. Offen bleibt, ob ein PR der GitHub-App den Workflow auslöst (`adr/0031` §6.2). Das zeigt der erste Onboarding-PR.

---

## 10. Umsetzung (29.11.2026)

Gebaut nach den Empfehlungen F1–F5 im Draft-PR [#458](https://github.com/oscipal/earthX/pull/458), Branch `claude/gifted-tesla-paitsd`.

**Teil 1 — Begrenzung von `materialize` (Produktivcode):**

- `limit` an `adapters.materialize_items`, am Protokoll `MaterializeItems` und an den vier Materialisierern (§3.2); `limit < 1` ist ein Fehler vor jeder Anfrage. Ohne `limit` unverändert.
- `discovery.materialize.sample_items`: schreibt die Stichprobe mit `upsert_items` und gibt die Items zurück; keine Laufzeile, kein Löschen, keine Pyramide; ein föderierter Eintrag wird abgelehnt.
- `discovery.materialize_units.sample_units` und `first_items`: die jüngsten Einheiten, zusammengesetzt wie beim ersten Lauf. `first_items` war bisher Testcode (`mini_archive.units_items`); der Test ruft jetzt den Produktivcode.
- `discovery.health`: `describe_error` öffentlich (vorher `_describe`), und jede Zeile nennt den Host, der nach ihrem Fehler ruht (`resting_host`), damit der Prüflauf den Unterbrecher über den Health-Check hinaus fortführt.

**Teil 2 — Prüflauf:**

- `backend/tests/catalog/entry_checks.py`: `OPERATOR_FOR`, `operator_of`, `check_params`, `render_params`, `visible_pixels` aus den V3-Testmodulen verschoben, dazu `order_json` (vorher `Scenario.order`) und `statistics_hold` (vorher Teil von Link 5). Die V3-Tests importieren sie von dort.
- `backend/tests_onboarding/`: `onboarding_check.py` (Auswahl, Zwischenspeicher, fünf Schritte mit austauschbaren Nähten, Unterbrecher, Tabelle, Bericht), `job_child.py` (Job im eigenen Prozess mit Zeitgrenze), `test_onboarding_check.py` (der eine Test), `conftest.py` (ein Prozess).
- `.github/workflows/onboarding-check.yml` nach §4.5. Basis des Vergleichs ist `git merge-base` von Basis und Kopf des PR.
- **Offline (`tests/test_onboarding_check_offline.py`, 27 Tests):** die fünf Schritte gegen die synthetische Kette von V3 für alle sieben Einträge mit Fixture-Beschreibung (echter `tiler`, echte Annahme und echter Kern); Gegenfälle Kachel nur Nodata, Job ohne gültige Pixel, Ergebnis ohne Statistik, Statistik ohne gültige Pixel, unerwarteter Fehler in einem Schritt; Unterbrecher (`503` sperrt den Host, `404` nicht, ein vom Health-Check gesperrter Host gilt weiter); mehr als 10 Einträge ohne Anfrage; unbekannte ID; Zwischenspeicher (grün übernommen, rot und anderer Hash neu); Auswahl über `git diff` (hinzugefügt und geändert ja, gelöscht und andere Dateien nein); Kachel und Fläche liegen im Item, Fläche rund 1 km breit; Zeitgrenze und abgelehntes Rezept des Kindprozesses; Zähler je Host hält das Log des `gateway` aus dem Log; Form des Workflows. Dazu `test_backend_lock.py` und `test_python_version.py` um den Workflow ergänzt, `limit` je Adapter in den Adaptertests, `sample_items` in `test_materialize_command.py` (T-C), `sample_units` in `test_meteoswiss_grid.py`.

**Nach dem Review (Subagent `reviewer`):**

- **Log:** Der `tiler` loggt jede Anfrage mit Pfad (Item, Kachel), GDAL nennt Adressen. Während des Laufs erreicht deshalb kein Logeintrag einen Handler (`silenced_logs`), der Kindprozess des Jobs loggt nichts, und der Workflow ruft pytest mit `-p no:logging --show-capture=no -W ignore` auf. Ausgabe sind allein Tabelle und Bericht.
- Umbenannte Eintragsdateien zählen als neu (`--no-renames`).
- Der Unterbrecher sperrt nur den gescheiterten Host (den das `gateway` nennt, sonst den Endpunkt des Eintrags), nicht alle Hosts des Eintrags.
- Nach einer abgelehnten Stichprobe rollt die Wegwerf-Datenbank zurück, damit der nächste Eintrag nicht an einer abgebrochenen Transaktion scheitert.
- Die Antwort des Kindprozesses wird vor dem `join` gelesen; Cache-Schlüssel mit `run_attempt`; `persist-credentials: false`; kaputte Cache-Zeilen gelten als leer.
- Bewusst so gelassen: Bei `fsdi-stac-v1` gilt die 1-%-Schwelle auch für die Stichprobe; ein Item, das nicht zum Eintrag passt, ist ein Befund. Die Stichprobe der Einheiten nimmt die letzten Dateien nach Name, nicht nach Alter.

**Abweichungen vom Plan:** keine in der Sache. `job_area` und `tile_for` arbeiten auf der `bbox` des Items, nicht auf seiner Geometrie; bei schrägen Footprints (Sentinel-1) kann die Fläche daher teils außerhalb der Szene liegen; das zeigt der Job dann als roten Schritt mit Grund.

**Nicht gelaufen:** der Prüflauf gegen die echten Quellen (`adr/0002`: nie aus der Session), und damit auch nicht die Frage aus `adr/0031` §6.2, ob ein PR der GitHub-App den Workflow auslöst. Beides zeigt der Probelauf (§11) bzw. der erste Onboarding-PR.

## 11. Probelauf (Otto, von Hand, am Handy oder im Browser)

Vor dem Merge, an einem Test-PR gegen den Branch dieses PR (GitHub nimmt den Workflow aus dem PR):

1. Datei öffnen: `https://github.com/oscipal/earthX/blob/claude/gifted-tesla-paitsd/backend/catalog/datasets/esa-worldcover-2021.yaml`, Stift „Edit this file“.
2. Am Ende eine Zeile anfügen: `# onboarding check trial`.
3. „Commit changes…“ → „Create a new branch for this commit and start a pull request“, Name z. B. `trial/onboarding-check` → „Propose changes“.
4. Auf der nächsten Seite muss als Basis `claude/gifted-tesla-paitsd` stehen (nicht `main`); „Create pull request“ (Entwurf genügt).
5. Im PR unter „Checks“ bzw. im Reiter „Actions“ den Lauf „Onboarding check“ öffnen; die Tabelle steht in der Zusammenfassung des Laufs, der JSON-Bericht unter „Artifacts“. Erwartet: eine Zeile `esa-worldcover-2021`, fünf Schritte `ok`, Dauer geschätzt 5–8 min [A].
6. Wer zwei Zeilen sehen will: im selben Branch dieselbe Kommentarzeile in `swissalti3d.yaml`. Ein weiterer Push ohne Änderung an der WorldCover-Datei zeigt deren Zeile als `cached`.
7. Danach den Test-PR schließen und den Branch `trial/onboarding-check` löschen; nichts davon wird gemergt.

Nach dem Merge von V5 geht zusätzlich „Actions“ → „Onboarding check“ → „Run workflow“ mit der Nummer eines PR (prüft alles neu, ohne Zwischenspeicher).
