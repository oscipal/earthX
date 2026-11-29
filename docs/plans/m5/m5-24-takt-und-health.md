# M5-24 — Takt, Health-Checks und „Last checked“: Plan-Schritt

**Status (29.11.2026):** Plan angenommen (Otto, 29.11.2026: F1–F8 = 1, §8a); gebaut nach diesen Antworten in zwei Draft-PRs, [#456](https://github.com/oscipal/earthX/pull/456) (Health) und [#457](https://github.com/oscipal/earthX/pull/457) (Takt). Erster echter Lauf: Otto nach dem Merge (§9).
**Aufgabe:** M5-24 aus `docs/plans/m5/m5-discovery-und-suche.md` §6.2, Auftrag von Otto vom 28.11.2026. **Stufe B.** Rahmen `adr/0025` Schnitt 7 und §6.6.
**Vorgaben Otto (28.11.2026):**

1. **Takt-Schalter:** Der Prozess `harvester` bekommt einen Schalter. Lokal ist er aus; Health-Checks und `materialize` laufen dann mit dem Doppelklick „EarthX Harvest“ (`scripts/harvest-cycle.ps1`). Auf dem Server (M6) ist er an und läuft automatisch.
2. **Health-Check je vollem Eintrag:** dieselben drei Anfragen wie der Live-Smoke aus V4 (Katalog, Item, `Range`). Der Prüfcode zieht aus `backend/tests_live` in Produktivcode (V4 F4 = 1); Smoke und Health-Check nutzen ihn gemeinsam. Alles über `gateway`, mit Höflichkeit je Host.
3. **„Last checked“** je Datensatz im Data catalogue sichtbar, aus einem echten Check (Abnahme §7 Punkt 6). Englisch, kein Hinweistext, Tooltip erlaubt. Ein roter Check zeigt sich, ohne den Eintrag zu verstecken.
4. **`materialize` je Datensatz:** Takt nach dem Aktualisierungstakt der Quelle (Vorgabe 18.11.2026), für jeden vollen Eintrag festgelegt und in der Registry festgehalten.

**Grundlagen:** `docs/plans/m5/v4-live-smoke.md` (F1–F4 = 1; erster Lauf von Hand am 28.11.2026: alle neun Einträge ok, BEV-Katalog mit 13,8 s auffällig langsam), `adr/0025` §6.6 und F7, `adr/0031` §6.6 und §10.1, `adr/0038` §3.1 und §5, `adr/0032` §5.3 (Frist der Pyramide), M5-37 (Plätze je Host in Postgres), M5-67 (Doppelklick, Linkprüfung der gelisteten Einträge).

Belegstufen wie in `adr/0031`: **P** am Quelltext gelesen (Stand `main` 46b158a), **M** in dieser Sitzung gemessen (lokal, ohne Netz), **A** eigene Ableitung.

---

## 1. Ziel

1. Die Prüfungen je Adapter (`ENTRY_CHECKS`) liegen in `earthx.discovery.health`. Der Live-Smoke in `tests_live` ruft sie nur noch auf und schreibt wie bisher Tabelle und Bericht in Actions.
2. Ein Health-Check prüft jeden vollen Eintrag mit diesen drei Anfragen und schreibt das Ergebnis in Postgres.
3. `api` liefert das Ergebnis unter `earthx:health` jeder Collection aus. Der Data catalogue zeigt es in der Zeile „Last checked“.
4. Ein **Durchgang des Takts** führt aus, was fällig ist: den Health-Check (einmal je Tag) und `materialize` je Eintrag nach seinem Takt. Lokal startet ihn der Doppelklick, auf dem Server der `harvester` mit Schalter an.
5. Jeder materialisierte Eintrag hat einen begründeten Takt in der Registry (§3.7).

**Nicht in M5-24:** automatischer Harvest und Linkprüfung auf dem Server (`adr/0025` §6.5, M6), Alarm bei Lizenz- oder Strukturwechsel (`architekturplan.md` 4.5; bleibt beim Vorschlag über den Harvest, `adr/0025` §5.4), eine Marke `stale`/`broken` in der Kartenansicht.

---

## 2. Ausgangslage [P]

| Stelle | Stand |
|---|---|
| `discovery/main.py` | Prozess `harvester`: FastAPI mit `/health`, sonst nichts („M1 stub“) |
| `docker-compose.yml`, Dienst `harvester` | startet mit `docker compose up`; ohne Umgebung für Postgres, ohne `EARTHX_USER_AGENT` |
| `tests_live/test_registry_smoke.py` | `Probe`, `ENTRY_CHECKS` je Adapter, `SIGNATURES`, `todays_share`, `check_entries` mit Unterbrecher je Host, `policy_for` aus `hosts.yaml`; dazu Tabelle, Bericht und der eine Test |
| `discovery/materialize.py` | Befehl je Eintrag, von Hand; ein Lauf schreibt nur bei Erfolg eine Zeile in `earthx_materialize_runs` (Rollback sonst); „unchanged“ bestätigt die Fassung einer Pyramide (`adr/0032` §5.3) |
| `catalog/registry.py::HealthInfo` | nur `status`; „ein echtes Prüfdatum kommt mit M5 auf einem eigenen Feld“ |
| `catalog/collection.py` | `earthx:health: {status}` aus der Registry, beim Laden in pgstac geschrieben |
| Registry `updates.cadence` | `none` bei allen außer den zwei MeteoSchweiz-Einträgen (`daily`) |
| `frontend/src/catalogue.ts` | Zeile „Last checked“ immer „—“ mit (i) „Not checked yet“ |
| `scripts/harvest-cycle.ps1` | Harvest, Bericht, Linkprüfung, Freigabe, ein PR, Merge; kein Health-Check, kein `materialize` |

---

## 3. Entwurf

### 3.1 Prüfcode in Produktivcode

- Neues Modul **`earthx.discovery.health`** mit allem, was nicht zum Test gehört: `Probe`, `ENTRY_CHECKS`, `SIGNATURES`, `Row`, `Step`, `todays_share`, `check_entries`, `policy_for`. `discovery` darf `adapters`, `catalog` und `gateway` importieren (`architekturplan.md` 3.1); der Smoke importierte schon `discovery.meteoswiss_grid`.
- `tests_live/test_registry_smoke.py` behält Tabelle (`summary`), Bericht (`write_report`), `open_gateway` und den Test. Ein neuer Adapter bringt seine Prüfung jetzt in `discovery/health.py` mit.
- Checklistenpunkt 10 und die Offline-Tests fragen `earthx.discovery.health` statt der Datei in `tests_live`.

### 3.2 Ergebnis in Postgres (Migration `040`)

```sql
CREATE TABLE public.earthx_health_check (     -- eine Zeile je vollem Eintrag, der letzte Check
    dataset_id      text PRIMARY KEY,
    outcome         text NOT NULL CHECK (outcome IN ('passed', 'failed')),
    reason          text,                      -- Schritt und Grund, nie eine Adresse; NULL bei passed
    checked_at      timestamptz NOT NULL,
    last_passed_at  timestamptz                -- bleibt bei einem roten Check stehen
);
CREATE TABLE public.earthx_schedule_run (      -- der letzte Start je Aufgabe des Takts
    task        text PRIMARY KEY,              -- 'health' oder 'materialize:<dataset_id>'
    started_at  timestamptz NOT NULL,
    finished_at timestamptz,
    outcome     text CHECK (outcome IN ('ok', 'failed'))  -- NULL: abgebrochen
);
```

- Eine übersprungene Zeile (nicht der Anteil des Tages, Host ruht) schreibt nichts; der letzte Check bleibt.
- Das Prüfdatum steht nicht in YAML (`adr/0025` §6.6). Ein roter Check ändert nie die Registry (`adr/0031` X1).
- `earthx_schedule_run` hält den Takt zustandslos über Neustarts und mehrere Instanzen: Was fällig ist, folgt allein aus dieser Tabelle und der Uhr.

### 3.3 Auslieferung unter `earthx:health`

`api` ergänzt beim Ausliefern jeder vollen Collection (Liste, Suche, einzelne Collection) die Felder des letzten Checks:

```json
"earthx:health": {"status": "stable", "checked_at": "2026-11-28T10:02:03Z", "result": "failed",
                  "reason": "range: answered 200, not 206", "last_passed_at": "2026-11-27T10:01:40Z"}
```

Ohne Zeile fehlen die vier Felder. Gelistete Einträge tragen das Datum ihrer Linkprüfung aus M5-67 (`earthx_link_check`) mit `result: passed`; sichtbar sind sie ohnehin nur mit bestandener Prüfung (F6).

### 3.4 „Last checked“ im Data catalogue

| Lage | Wert | Tooltip |
|---|---|---|
| kein Check | `—` | (i) „Not checked yet“ (wie heute) |
| grün | `2026-11-28` | – |
| rot | `2026-11-28 · failed` mit Warnzeichen | Grund und „Last passed 2026-11-27“ bzw. „Never passed“ |

Der Eintrag bleibt in Gruppen, Suche und „Search and area“ wie bisher; nichts wird versteckt. Datum als UTC-Tag wie beim Zeitraum (`utcDay`).

### 3.5 Ein Durchgang des Takts

Befehl `python -m earthx.discovery.schedule` (Compose-Dienst `harvest-tick` im Profil `harvest`). Ein Durchgang:

1. nimmt einen Postgres-Advisory-Lock; hält ihn schon ein anderer Durchgang, endet er sofort („another run holds the schedule“). So läuft nie ein Doppelklick neben dem Server-Takt oder zwei Instanzen nebeneinander (`adr/0025` §8, Abnahme §7 Punkt 10);
2. **Health-Check**, wenn heute (UTC) noch keiner gestartet ist: alle fälligen vollen Einträge (bis 100 alle, darüber das Siebtel des Tages wie im Smoke), ein `gateway` mit den Grenzen aus `hosts.yaml` und den Plätzen je Host in Postgres (M5-37); Ergebnis nach §3.2;
3. **`materialize`** für jeden materialisierten Eintrag, der nach §3.7 fällig ist, nacheinander, je Eintrag eine eigene Transaktion wie heute von Hand;
4. schreibt je Aufgabe Start, Ende und Ergebnis in `earthx_schedule_run` und gibt eine Zeile je Aufgabe aus, zuletzt eine Zusammenfassung.

**Fällig** (eine Regel für alle Aufgaben):

- nie gelaufen → fällig;
- heute (UTC) schon gestartet → nicht fällig (höchstens ein Start je Tag und Aufgabe);
- letzter Start rot oder abgebrochen → fällig nach `min(Takt, 7 Tage)` (F4), bei einem Eintrag mit Pyramide am nächsten Tag (sonst liefe sie nach einem roten Lauf am Tag 28 ab);
- sonst fällig, wenn seit dem letzten Start mindestens der Takt vergangen ist: `daily` 1, `weekly` 7, `monthly` 28 Tage (28 statt 30, damit eine Pyramide ihre Frist von 30 Tagen nicht verpasst, `adr/0032` §5.3).

Ein roter Health-Check eines Eintrags ist ein Ergebnis, kein Fehler des Durchgangs; Exit-Code 1 nur, wenn eine Aufgabe nicht laufen konnte (Datenbank, `gateway`, Ausnahme).

### 3.6 Schalter

- **`EARTHX_HARVESTER_SCHEDULE`** in `.env`: `on` oder `off`, leer heißt `off`; jeder andere Wert hält den `harvester` beim Start an (F1).
- Mit `on` startet der `harvester` einen Faden mit eigener Event-Schleife: sofort ein Durchgang, danach stündlich einer. Wann ein Durchgang wirklich etwas tut, entscheidet §3.5; die Stunde ist nur der Puls. `/health` antwortet währenddessen weiter.
- Mit `off` tut der `harvester` wie bisher nichts; `/health` meldet `schedule: off`.
- Compose reicht `EARTHX_HARVESTER_SCHEDULE` (Vorgabe `off`), `EARTHX_USER_AGENT` und die Postgres-Umgebung an den `harvester`; einen Schlüssel für den Objektspeicher bekommt er weiter nicht.

### 3.7 `materialize` je Datensatz

`updates.cadence` (`adr/0038` §3.1) ist schon der Takt des `harvester`. Vorschlag je vollem Eintrag (F2, F3), mit einer Zeile Begründung als Kommentar in der YAML-Datei:

| Eintrag | Haltung | Quelle ändert sich [P\*/A] | `cadence` | `materialize` läuft |
|---|---|---|---|---|
| `cop-dem-glo-30` | materialisiert, Pyramide | feste Ausgabe | `none` (wie heute) | alle 28 Tage, bestätigt die Fassung der Pyramide (F3) |
| `esa-worldcover-2020`, `esa-worldcover-2021` | materialisiert, Pyramide | feste Ausgabe je Jahr | `none` (wie heute) | alle 28 Tage, wie oben |
| `swissalti3d` | materialisiert | jährlich ein Teil der Schweiz neu, Kacheln werden ersetzt | **`monthly`** (bisher `none`) | alle 28 Tage; ein Stand nach dem Zeitraum bricht ab (M5-08 R1) und zeigt die fällige Nachführung |
| `bev-als-dgm` | materialisiert | neue Stichtage mit neuen Befliegungen | **`monthly`** (bisher `none`) | alle 28 Tage; ein neuer Stichtag bricht ab (M5-09 A2) und zeigt die fällige Nachführung |
| `meteoswiss-daily-1km`, `meteoswiss-daily-precip-1km` | materialisiert, `detect: units` | täglich vorläufige Tagesdateien, monatlich konsolidiert | `daily` (wie heute) | täglich; ohne Änderung rund 60 bedingte Abrufe (M5-58 §3.8) |
| `sentinel-1-grd`, `sentinel-2-c1-l2a` | föderiert | laufend | `none` (wie heute) | nie: keine Items in pgstac; der Health-Check prüft sie trotzdem |

Ein Eintrag mit `cadence: none` ohne Pyramide liefe nie; heute gibt es keinen.

### 3.8 Doppelklick

`scripts/harvest-cycle.ps1` bekommt einen Schritt **„Takt“** gleich nach dem Start der Plattform (vor Aufräumen und Harvest):

- `docker compose run --rm harvest-tick --json /run/takt.json`; die Ausgabe geht nach `..\earthx-ausgaben\<Tag>_<Zeit>\takt.txt`, das JSON daneben.
- Das Fenster zeigt die letzte Zeile (Zusammenfassung).
- Scheitert der Durchgang, läuft der Harvest weiter (wie bei der Linkprüfung); `takt-fehler.txt` nennt den Grund, die Schlussmeldung erwähnt ihn.
- Ins Repo schreibt der Schritt nichts.

### 3.9 Prüfungen ohne Netz

- `discovery.health`: die Offline-Tests von V4 laufen unverändert gegen das neue Modul.
- Health-Check (`discovery.health.record`/Befehl): Ergebnis landet in der Tabelle; ein roter Check behält `last_passed_at`; übersprungene Zeilen schreiben nichts; kein `href` und keine Item-ID im Grund.
- Takt: Fälligkeit (nie, heute schon, Takt erreicht/nicht, rot → 7 Tage, abgebrochen); föderierte Einträge nie; `none` mit Pyramide alle 28 Tage; ein Durchgang ruft Health-Check und fällige `materialize` mit Doubles und schreibt `earthx_schedule_run`; ein Fehler in einem `materialize` hält die übrigen nicht auf; zweiter Durchgang am selben Tag tut nichts; gehaltener Lock → nichts.
- Schalter: `on`, `off`, leer, falscher Wert; mit `off` startet kein Faden.
- `api`: `earthx:health` mit und ohne Zeile, rot mit Grund, gelistete Einträge mit Datum der Linkprüfung.
- Frontend: drei Lagen aus §3.4.
- Compose: `harvester` mit Schalter und Postgres, ohne Objektspeicher-Schlüssel; `harvest-tick` nur im Profil `harvest`.
- Registry: jeder materialisierte Eintrag hat einen Takt, unter dem `materialize` läuft (§3.7), oder einen Grund, warum nicht.

---

## 4. Rücksicht auf die Quellen

- Ein Health-Check je Tag: rund 30 Anfragen bei neun Einträgen, 16 Bytes je `Range`. Der Smoke in Actions bleibt daneben (V4 F2 = 1); zusammen zweimal täglich drei Anfragen je Eintrag [A].
- Grenzen je Host aus `hosts.yaml` und Plätze in Postgres wie bei `materialize` (M5-37): Health-Check und `materialize` desselben Durchgangs halten den Abstand gemeinsam.
- Unterbrecher je Host wie im Smoke; `Retry-After` macht das `gateway`.
- BEV-Katalog 13,8 s im ersten Lauf [Otto]: `data.bev.gv.at` hat in `hosts.yaml` kein `timeout_s`, es gilt die Vorgabe des `gateway` von 15 s (`gateway/policy.py`) [P]. Ein etwas langsamerer Tag wäre ein roter Check ohne Fehler der Quelle. Vorschlag `timeout_s: 30` für diesen Host (F8). Ein Zeitlimit fällt als roter Check mit Grund auf, nicht als Abbruch des Durchgangs.

## 5. Risiken

- Der erste echte Lauf ist Ottos Doppelklick nach dem Merge (`adr/0002`: kein Abruf aus der Session). Die Offline-Tests belegen Aufrufe und Form, nicht die Quellen.
- Der erste Durchgang macht alles auf einmal fällig: Health-Check und sieben `materialize`. swissALTI3D braucht davon allein rund 17 min (M5-08 §4.2), MeteoSchweiz beim ersten Lauf nach langer Pause länger. Der Doppelklick dauert entsprechend; das Fenster sagt es.
- Wechselt `swissalti3d` oder `bev-als-dgm` auf `monthly`, ist `updates.running` wahr; das erlaubt ein offenes Ende des Zeitraums, verlangt es aber nicht [P]. Sonst ändert sich nichts.
- Der Takt hält Postgres-Verbindungen nur während eines Durchgangs.

## 6. Umfang und Schnitt

| PR | Inhalt | Schätzung [A] |
|---|---|---|
| **1 — Health** | Plan, Logzeile, `discovery/health.py` (Umzug), Migration `040`, Speichern und Lesen in `catalog`, `earthx:health` in `api` (voll und gelistet), „Last checked“ im Frontend, Tests | +700 / −300, davon ~250 Umzug |
| **2 — Takt** | `discovery/schedule.py`, Schalter im `harvester`, Compose, Registry-Takt, Schritt in `harvest-cycle.ps1`, README, Tests | +450 / −20 |

PR 2 baut auf PR 1 auf (Tabellen, Health-Check). Der Umzug zählt doppelt, ist aber kein neuer Code.

## 7. Was nicht entschieden ist

- Name und Ort des Schalters legt laut M5-Plan §6.2 die Session vor (F1).
- Takt je Eintrag (F2) und der Umgang mit Pyramiden statischer Quellen (F3) stehen in keinem Dokument; `adr/0038` §3.1 nennt nur die Werte.
- Wie oft ein roter Lauf wiederholt wird (F4), wie ein roter Check aussieht (F5) und ob gelistete Einträge „Last checked“ zeigen (F6), ebenso nicht.

## 8. Fragen an Otto

**F1 — Schalter: Name und Ort?**
1. Variable `EARTHX_HARVESTER_SCHEDULE` (`on`/`off`, leer = `off`) in `.env`, von Compose an den `harvester` gereicht; lokal aus, auf dem Server in dessen Umgebung `on` **(Empfehlung:** Konfiguration nur über Umgebungsvariablen, `architekturplan.md` 12; ein Image für beide Orte)
2. Eigenes Compose-Profil `schedule`, das einen zweiten Dienst startet
3. Eintrag in einer Datei unter `backend/catalog/`

**F2 — Takt von `materialize` je Eintrag (§3.7)?**
1. Wie in der Tabelle: MeteoSchweiz täglich, swissALTI3D und BEV monatlich (neu), DEM und WorldCover `none` **(Empfehlung:** fängt ersetzte Kacheln und neue Stände binnen eines Monats; ohne Änderung kostet ein Lauf wenig)
2. swissALTI3D und BEV bleiben `none`; neue Stände kommen nur mit einer Nachführung von Hand
3. Wie 1, dazu ein neuer Wert `yearly` für swissALTI3D und BEV

**F3 — Statische Quellen mit Pyramide (DEM, WorldCover)?**
1. `materialize` alle 28 Tage, damit die Fassung der Pyramide bestätigt wird und sie nicht nach 30 Tagen abläuft **(Empfehlung:** genau die Prüfung an der Quelle, die `adr/0032` §5.3 für die Verlängerung verlangt; eine bedingte Anfrage, wenn nichts geändert ist)
2. Nie; die Pyramide läuft ab und wird beim nächsten Lauf von Hand neu gebaut

**F4 — Wann wird ein roter Lauf wiederholt?**
1. Nach `min(Takt, 7 Tage)`, höchstens einmal je Tag **(Empfehlung:** MeteoSchweiz am nächsten Tag; swissALTI3D mit 17 min je Lauf nicht täglich)
2. Am nächsten Tag, für alle
3. Erst nach dem vollen Takt

**F5 — Wie zeigt sich ein roter Check?**
1. `2026-11-28 · failed` mit Warnzeichen, Grund und letzter Erfolg im Tooltip **(Empfehlung:** sichtbar ohne Hinweistext, der Eintrag bleibt)
2. Nur das Datum des letzten Erfolgs; der rote Check steht allein im Tooltip

**F6 — „Last checked“ bei gelisteten Einträgen?**
1. Das Datum ihrer Linkprüfung aus M5-67, in derselben Zeile **(Empfehlung:** ein echter Check über `gateway`; Abnahme §7 Punkt 6 sagt „je Datensatz“)
2. „—“ wie bisher; „Last checked“ nur für volle Einträge

**F7 — Wie oft der Health-Check?**
1. Einmal je Tag und Durchgang, alle vollen Einträge bis 100, darüber das Siebtel des Tages wie im Smoke **(Empfehlung:** gleiche Rücksicht wie V4)
2. Bei jedem Durchgang (auf dem Server stündlich)

**F8 — Zeitlimit für `data.bev.gv.at` (§4)?**
1. `timeout_s: 30` in `hosts.yaml`, Begründung der erste Lauf mit 13,8 s **(Empfehlung:** doppelter Abstand zum gemessenen Wert; gilt für alle Abrufe dieses Hosts, auch die Kacheln)
2. Bei 15 s bleiben und erst nach einem roten Check ändern

## 8a. Antworten Otto (29.11.2026)

F1–F8 = 1, wie gebaut: Schalter `EARTHX_HARVESTER_SCHEDULE` (`on`/`off`, leer = `off`); MeteoSchweiz täglich, swissALTI3D und BEV monatlich, DEM und WorldCover nur zur Bestätigung ihrer Pyramide alle 28 Tage; ein roter Lauf nach `min(Takt, 7 Tage)`; roter Check als „failed“ mit Warnzeichen und Grund im Tooltip; gelistete Einträge mit dem Datum ihrer Linkprüfung; Health-Check einmal je Tag, ab 100 Einträgen ein Siebtel; `timeout_s: 30` für `data.bev.gv.at`.

---

## 9. Erster echter Lauf (Otto, nach dem Merge)

PowerShell im Checkout, Ausgaben wie bei M5-67 nach `..\earthx-ausgaben\<Tag>_<Zeit>\`:

```powershell
git switch main
git pull --ff-only
.\scripts\harvest-cycle.ps1
```

oder Doppelklick auf „EarthX Harvest“. Danach:

```powershell
$lauf = Get-ChildItem ..\earthx-ausgaben -Directory | Sort-Object Name | Select-Object -Last 1
Get-Content (Join-Path $lauf.FullName 'takt.txt')
```

Nur der Takt, ohne Harvest (z. B. zum Nachprüfen), mit eigener Ausgabedatei:

```powershell
$aus = "..\earthx-ausgaben\takt_$(Get-Date -Format yyyy-MM-dd_HHmm).txt"
docker compose --profile harvest run --build --rm harvest-tick *> $aus
Get-Content $aus
```

Dann im Data catalogue einen Eintrag öffnen: „Last checked“ zeigt das Datum des Laufs.

## 10. Folgen für andere Dokumente

- `adr/0025` §6.6 und `adr/0031` §6.6, §10.1: Nachtrag „umgesetzt in M5-24“.
- `adr/0038` §5: Takt je Eintrag nach §3.7.
- `architekturplan.md` 4.5: Nachtrag (Health-Check über die drei Anfragen des Smoke, Ergebnis unter `earthx:health`).
- M5-Plan §6.2: M5-24 mit Draft-PRs (nächste Doku-Runde).
- `docs/ENTSCHEIDUNGSLOG.md`: eine Zeile für Plan und Umsetzung.

## 11. Umsetzung (28.11.2026)

Gebaut nach den Empfehlungen F1–F8, in zwei Draft-PRs; PR 2 baut auf PR 1 auf.

**PR 1 — Health** (Branch `claude/intelligent-hawking-s0hl7h`):

- `earthx/discovery/health.py`: `Probe`, `ENTRY_CHECKS`, `SIGNATURES`, `todays_share`, `check_entries`, `policy_for` aus dem Smoke (Umzug, Texte ohne „smoke“), dazu `run_check` (prüfen und speichern), `describe`/`tally` für die Ausgabe und der Befehl `python -m earthx.discovery.health [--share all] [--json …]` mit `gateway` und Plätzen je Host in Postgres (M5-37).
- `tests_live/test_registry_smoke.py` behält Tabelle, Bericht, `open_gateway` und den Test; Offline-Tests und Checklistenpunkt 10 fragen `earthx.discovery.health`.
- Migration `040_health_check.sql` und `catalog/health_checks.py`: eine Zeile je Eintrag; ein Grund mit `://` wird durch einen festen Text ersetzt, die Tabelle lehnt ihn zusätzlich ab.
- `api`: `earthx:health` jeder vollen Collection mit `checked_at`, `result`, `reason`, `last_passed_at` (Liste, Suche mit Text, einzelne Collection); gelistete Einträge mit dem Bestehen ihrer Linkprüfung (F6), nur für den aktuellen Link.
- Frontend: Zeile „Last checked“ nach §3.4 (`lastCheckedRow`), Warnzeichen über die vorhandene Komponente `Tip`.
- `hosts.yaml`: `timeout_s: 30` für `data.bev.gv.at` (F8).

**PR 2 — Takt** (Branch `claude/intelligent-hawking-s0hl7h-schedule`):

- Migration `041_schedule_run.sql`, `catalog/schedule_runs.py`, `earthx/discovery/schedule.py` (Fälligkeit nach §3.5, Advisory-Lock je Sitzung auf eigener Verbindung, Befehl `python -m earthx.discovery.schedule [--json …]`; Exit-Code 1 nur, wenn eine Aufgabe scheiterte).
- `discovery/materialize.py`: `materialize_dataset` (vorher `_main_async`) und `describe` für Befehl und Takt.
- `discovery/main.py`: Schalter `EARTHX_HARVESTER_SCHEDULE`, Faden mit eigener Schleife, stündlicher Puls; `/health` nennt den Schalter; das Log nennt nur Aufgabe und Ergebnis.
- Compose: `harvester` mit Schalter (Vorgabe `off`), Postgres und `EARTHX_USER_AGENT`; neuer Dienst `harvest-tick` im Profil `harvest`; `.env.example`.
- Registry: `swissalti3d` und `bev-als-dgm` `cadence: monthly` mit Abweichung vom Profil `elevation`; Kommentare zum Takt bei DEM, WorldCover und MeteoSchweiz.
- `scripts/harvest-cycle.ps1`: Schritt „Takt“ nach dem Start der Plattform; README-Abschnitt.

**Nach dem Review (Subagent `reviewer`):** eine unerwartete Ausnahme eines Eintrags macht nur seine Zeile rot, statt alle Ergebnisse zu verwerfen; ein „guarded“ Pass zählt bei gelisteten Einträgen nicht; Zeiten mit ganzen Sekunden; roter Lauf eines Eintrags mit Pyramide am nächsten Tag wiederholt; `harvester` wartet auf `catalog-load` und prüft mit Schalter an den `User-Agent` beim Start. Offen gelassen: Bricht die Verbindung des Locks mitten im Durchgang ab, endet der Durchgang; die laufende Aufgabe gilt dann als abgebrochen und kommt nach der Regel oben wieder.

**Abweichungen vom Plan:** keine in der Sache. `ETag` vergleicht weiter `materialize` bei jedem Lauf, nicht der Health-Check (`architekturplan.md` 4.5 nennt beides; der Health-Check bleibt bei den drei Anfragen des Smoke, Vorgabe Otto). Der Grund eines roten `materialize` nennt Klasse, Status und eine Meldung ohne Adresse.

**Umfang [M]:** PR 1 +955 / −354 Zeilen ohne `docs/` (davon rund 300 Umzug, rund 400 Tests); PR 2 +837 / −34 ohne `docs/` (rund 450 Tests). Beide über dem Richtwert von 400; ein dritter PR war nicht erlaubt, und ein Schnitt innerhalb von Health bzw. Takt hätte Zwischenstände ohne Nutzen ergeben.

**Nicht gelaufen:** Health-Check, `materialize` und Takt gegen die echten Quellen (`adr/0002`: nie aus der Session); PowerShell gibt es in der Session nicht, `harvest-cycle.ps1` ist nur als Text geprüft. Erster echter Lauf nach §9.
