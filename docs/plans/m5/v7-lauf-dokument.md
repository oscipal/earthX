# V7 — Lauf-Dokument des Onboardings und Nachträge in `CLAUDE.md`: Plan-Schritt

**Status (29.11.2026):** Plan mit Fragen F1–F5; umgesetzt im Draft-PR [#463](https://github.com/oscipal/earthX/pull/463). Antworten Otto (§9a): F1, F2, F4, F5 = 1; F3 = Empfehlung; eigener Branch der Sitzung. F6 beantwortet: weder 1 noch 2 (§9a).
**Aufgabe:** Vorarbeit V7 aus `adr/0031` §12 (Ergänzungen 2–4), Auftrag von Otto vom 29.11.2026. **Stufe A** (Doku und Vorlagen, kein Produktivcode); die Fragen in §9 sind Stufe-B-Entscheidungen und halten nur den jeweiligen Teil an.
**Erlaubnis (Otto, 29.11.2026):** `CLAUDE.md` und `.github/pull_request_template.md` dürfen geändert werden. Sonst nichts unter `.github/`, `.claude/` und `CODEOWNERS`.
**Grundlagen:** `adr/0031` §4.2, §5 (Ablauf, Commits, Review-Punkte, Bericht), §8, §9, §10.3, §11, §12, §14 (Ergänzungen 1–4); `adr/0033` §8.4 mit dem Nachtrag zum Weg des Lauf-PR; `adr/0040` §8; die Pläne `v2-profile.md`, `v3-allgemeine-pruefungen.md`, `v4-live-smoke.md`, `v5-pruef-lauf.md`, `v6-warteschlange.md`, `v8-meteo-grid.md`; Entscheidungslog 2026-11-28 „Onboarding, Umfang in M5 (Otto)“.

Belegstufen wie in `adr/0031`: **P** am Text oder Quelltext gelesen (Stand `main` 1217037), **M** in dieser Sitzung gemessen (lokal, ohne Netz), **A** eigene Ableitung, **S** Vorwissen, nicht geprüft.

---

## 1. Ziel

1. **`docs/onboarding-lauf.md`:** der Prompt des Onboarding-Laufs. Ein Dokument, das die geplante Aufgabe wie auch eine Handsitzung vollständig führt; eine Routine kann nicht nachfragen (Projektplan §6). Es enthält die Vorlage des PR-Textes.
2. **Nachträge in `CLAUDE.md`** (`adr/0031` §11, §15): Merge-Commit statt Squash, Ausnahme vom Richtwert, Review-Schleife, Stufe A nach Profil.
3. **`.github/pull_request_template.md`:** die PR-Vorlage mit dem Vermerk „Merge-Commit, nie Squash“ (`adr/0031` §12, V7; Ergänzung 2).
4. **Der Lauf meldet „nichts zu tun“ sauber und öffnet dann keinen PR** (Vorgabe Otto 28.11.2026: der volle Weg wird nicht mit Einzel-Onboardings gefüttert).
5. **Ein Trockenlauf** gegen die heutige Warteschlange (§3), Ergebnis im Bericht.
6. **Die Frage an Otto, ob die geplante Aufgabe jetzt eingerichtet wird** (F1). Eingerichtet wird sie nie von dieser Aufgabe (`adr/0031` Ergänzung 4).

**Nicht in V7:** Code (Warteschlange V6, Prüflauf V5 und allgemeine Prüfungen V3 sind gebaut), neue Profile (V8), der allgemeine STAC-Dialekt (`adr/0040`, S1–S4 nach der Abnahme von M5), Änderungen an `.claude/` und `CODEOWNERS`, das Einrichten der geplanten Aufgabe, Nachführung des M5-Plans (macht die nächste Doku-Runde).

---

## 2. Ausgangslage [P]

| Stelle | Stand |
|---|---|
| Warteschlange | `python -m earthx.discovery.queue [--json] [--exclude <id> …]` liest nur Dateien, braucht kein Netz und keine Datenbank; JSON mit `summary`, `go`, `held`, `listed`, `removed`, `unreadable`, `stale_steering` (`v6-warteschlange.md` §7) |
| Steuerung | `backend/catalog/onboarding.yaml` mit `pin`, `hold`, `way`, `hosts_confirmed`; heute alle leer |
| Profile | `elevation`, `land-cover`, `meteo-grid`; je `check_step`, `derived_from`, `fields` (V2, V3, V8) |
| Eintrag nach Profil | eigene Dateien: `datasets/<id>.yaml`, `tests/fixtures/synthetic/<id>.yaml`, `frontend/src/fixtures/processes/<id>.json` (erzeugt mit `scripts/write-process-fixtures.py`); allgemeine Prüfungen über die Registry, keine gemeinsame Testdatei (V3) |
| Prüfung mit echten Daten | `onboarding-check.yml` am PR (V5), Smoke nach dem Merge (V4), Health (M5-24) |
| `.github/pull_request_template.md` | gibt es nicht; `.github/` enthält `ISSUE_TEMPLATE/` und `workflows/` |
| `harvest/`-Branches | entfallen: `scripts/harvest-cycle.ps1` öffnet den Lauf-PR selbst und merged ihn (`adr/0033` §8.3, Nachtrag; `v6-warteschlange.md` §2.2, F5 = 1). Der Lauf-PR ist ein eigener PR, nicht Teil des Sammel-PR |
| Cloud-Sitzung | kein Netz zu den Quellen (`adr/0002` T-D, `docs/cloud-umgebung.md` §6); die Probe im Kandidaten ersetzt es |
| Geplante Aufgabe | gibt es nicht; richtet der Planungs-Chat ein (`adr/0031` Ergänzung 4) |

---

## 3. Trockenlauf gegen die heutige Warteschlange [M]

Stand: `main` 1217037, 29.11.2026, sauberer Checkout, kein Netz. Ich habe die Schritte des Laufs (§4) in dieser Reihenfolge ausgeführt, soweit sie Lesen sind.

| Schritt | Ergebnis |
|---|---|
| Offene PRs (GitHub, `state=open`) | **0**; kein Branch `onboarding/…` oder `harvest/…` auf `origin` (den Namen `onboarding/…` gibt es seit §9a nicht mehr; die Prüfung galt dem Stand vor der Änderung) |
| Rückstau-Regel | 0 offene Onboarding-PRs, also kein Rückstau |
| `python -m earthx.discovery.queue --json` | Exit 0; **45 Kandidaten: voll 0, angehalten 0, gelistet 45, abgezogen 0, unlesbar 0, veraltete Steuerung 0** |
| Gründe (je Kandidat, mehrere möglich) | `profile` 45, `adapter` 39, `series` 33, `format` 21 (22 Nennungen: ein Kandidat hat `hdf5` und „unbekannt“) |
| Nach Quelle | `fsdi-stac` 6: 4 nur `profile` (Kategorie `other`), 2 `format` + `profile` (GeoTIFF ohne COG-Aufbau, HDF5); `govdata` 19: alle vier Gründe; `opendata-swiss` 20: `adapter` + `profile`, 14 davon auch `series` |
| Wartet auf Adapter | 39 (`govdata` 19, `opendata-swiss` 20) |
| Wartet auf Format | `hdf5` 20, `geotiff` 1, unbekannt 1 |
| Nebenhinweise (`also pending`) | neuer Host 39 (`gdi.bsh.de`, `ge.ch`), Verify 21 („no CRS“ u. a.) — gelten erst, wenn der Weg „voll“ möglich wäre |

**Ergebnis:** `go = 0`. Der Lauf endet nach Schritt C mit „nichts zu tun“: kein Branch, kein Commit, kein PR. Das deckt sich mit dem Entscheidungslog (V6, Antworten Otto: „0 voll, 0 angehalten, 45 gelistet, 39 warten auf einen Adapter“); seitdem ist kein Kandidat hinzugekommen.

**Nicht erprobt (A):** Schritt D (Anbinden) und das Lesen offener PRs in Schritt A; es gab weder einen vollen Kandidaten noch einen offenen PR. Beides erprobt erst der erste echte Lauf. Das ist die Annahme, die der Abschnitt „Erster Lauf“ des Lauf-Dokuments offen benennt (§5.3).

**Was die Lage ändern würde (A):** (1) ein Profil für die Kategorie `other`, das 4 FSDI-Kandidaten sofort auf `full` brächte (heute ohne Vorbild; V8 verlangt zwei Einträge je Profil, `adr/0031` §7.2); (2) ein CKAN-Adapter plus ein Format für HDF5 (39 Kandidaten); (3) `adr/0040` S1–S4 für neue STAC-Quellen. Alles nach der Abnahme von M5 und nicht Teil dieser Aufgabe.

---

## 4. Das Lauf-Dokument

### 4.1 Aufbau (`docs/onboarding-lauf.md`)

| Abschnitt | Inhalt |
|---|---|
| Start | der **Startsatz** (§4.2), Handstart und geplante Aufgabe identisch; Modelle und Grenzen der Aufgabe (`adr/0031` §5.6, F13) |
| Regeln | was nie geschieht (`adr/0031` §9 letzter Absatz, `CLAUDE.md`); Sprache; keine AOI, keine Item-IDs, keine `href` im Text |
| Schritt 0 | Orientierung: `main` holen, Pflichtdokumente in der Reihenfolge von `CLAUDE.md` |
| Schritt A | offene Onboarding-PRs **nur lesen** und in der Abschlussnachricht melden (F6, §9a); Anleitung für die Sitzung, die den PR geöffnet hat |
| Schritt B | Rückstau-Regel: ab zwei offenen Onboarding-PRs nichts Neues |
| Schritt C | Warteschlange: Befehl, Auswertung, **Entscheidung „nichts zu tun“** (§4.3) |
| Schritt D | je Kandidat: `implementer`, Dateien, zwei Commits, gezielte Tests, Abbruchregeln (`adr/0031` §5.2, §9) |
| Schritt E | Abschluss: `main` holen, ganze Suite, Lint, Importregeln, `reviewer`, Draft-PR |
| Bericht | Vorlage des PR-Textes (§5), Vorlage der Abschlussnachricht ohne PR (§4.3) |
| Erster Lauf | was noch nicht belegt ist (§5.3) |

### 4.2 Startsatz

Ein Satz; die geplante Aufgabe nimmt ihn als Prompt, Otto tippt ihn von Hand:

> Führe den Onboarding-Lauf nach `docs/onboarding-lauf.md` aus.

Zusatz von Hand, optional: **„Nur lesen.“** Der Lauf liest PRs und Warteschlange, schreibt nichts (kein Branch, kein Commit, kein PR) und gibt den Bericht als Nachricht aus. So entstand der Trockenlauf in §3; Otto kann ihn jederzeit wiederholen. Es gibt keinen Zusatz für einzelne IDs: Reihenfolge und Weg steuert Otto in `onboarding.yaml` (`pin`, `way`), eine zweite Steuerung gäbe zwei Wahrheiten (`adr/0031` §4.2).

### 4.3 „Nichts zu tun“

Der Lauf endet ohne neuen PR, sobald einer dieser Fälle zutrifft; Schritt A hat dann nur gelesen:

1. **Schritt A** hat offene Review-Punkte gefunden: nur melden, nichts ändern.
2. **Schritt B:** zwei offene Onboarding-PRs → nichts Neues.
3. **Schritt C:** `summary.go == 0` → **nichts Neues anzubinden**: kein Branch, kein Commit, **kein PR**. Auch kein Eintrag in `onboarding.yaml`: ohne Anlass gibt es nichts festzuhalten (hält Schritt D etwas an, gilt F3, siehe unten).

Die Abschlussnachricht (Deutsch, drei bis fünf Zeilen, F2) nennt: Datum, `main`-Stand, offene Onboarding-PRs (Zahl), Kandidaten gesamt, voll / angehalten / gelistet, **wie viele wegen fehlendem Adapter, Format oder Profil warten** (Ergänzung 1, §5.4 des ADR) und die Zeile „nichts angebunden, kein PR“. Kein „leerer“ Bericht-PR, kein Dauer-Issue.

Ein Lauf mit `go > 0`, bei dem **alle** Kandidaten anhalten oder nach zwei Versuchen rot sind, bindet nichts an. Dann öffnet er einen **kleinen Draft-PR nur mit den `hold`-Zeilen** (F3 = Empfehlung, §9a); gibt es nichts anzuhalten, öffnet er keinen.

---

## 5. Bericht, Vorlage des PR-Textes

### 5.1 Gliederung

Wie `adr/0031` §5.4; ein PR-Text mit diesen Abschnitten, Zahlen und Tabellen von der Session befüllt:

1. **Kopf:** Titel `Onboarding <datum>: <n> datasets`; Zahl neu, übersprungen, offen; Zahl der Kandidaten, die wegen fehlendem Adapter, Format oder Profil warten; Verweis auf den Prüflauf (`onboarding-check.yml`); der Satz „Merge-Commit, nicht Squash“ (Ergänzung 2).
2. **Tabelle neu:** ID, Kandidat (die gelistete ID; die Warteschlange braucht sie für `--exclude`), Titel, Profil, Weg, Lizenz mit `license_rule`, Attribution im Wortlaut (Otto bestätigt sie vor dem Merge, M5-Plan §6.5), Hosts, Ergebnis des Prüflaufs. Darunter die **Aufgabenliste zum Herausnehmen**: je Datensatz ein Kästchen `- [ ] remove <id>` (§5.2).
3. **Abweichungen vom Profil** je Datensatz mit Grund und Beleg (Feld der Probe). Nur das liest Otto im Detail.
4. **Neue Hosts und Zeilen in `hosts.yaml`** (F5): je Zeile Host, Werte, Quelle der Werte.
5. **Übersprungen** mit Grund (Regel aus §9, rote Tests mit Kurzfassung), `hold`-Vorschläge.
6. **Fragen F1 … Fn** auf Deutsch, nummeriert, mit Empfehlung, am Handy beantwortbar (`CLAUDE.md`).
7. **Prüfungen:** was lief und mit welchem Ergebnis (Suite, Lint, Importregeln, `reviewer`).

**Sprache:** wie `adr/0031` §5.4: der Bericht englisch, die Fragen und die Abschlussnachricht deutsch.

Kein Abschnitt „Lauf-Freigaben gelisteter Einträge“: Die Übernahme der `harvest/`-Branches entfällt (§2), gelistete Einträge laufen über den eigenen Lauf-PR von `harvest-cycle.ps1` (Abweichung vom Wortlaut von `adr/0031` §12, V7 und §5.4-Nachtrag; Beleg `adr/0033` §8.3 und `v6-warteschlange.md` §2.2, F5 = 1).

### 5.2 Abweichung: Kästchen als Liste, nicht in der Tabelle

`adr/0031` §5.3 setzt das Häkchen „in die Tabelle“ (`☐ remove`) und vermerkt „am Handy setzbar, ohne Kommentar [A]“. GitHub macht aus `- [ ]` nur in Listen klickbare Kästchen, in Tabellenzellen meines Wissens nicht [S, nicht geprüft]. Darum steht die Tabelle ohne Spalte „remove“, und direkt darunter eine Aufgabenliste, ein Kästchen je Datensatz. Wirkung wie gedacht; der Lauf liest `- [x] remove <id>` im PR-Text. Ob die Kästchen am Handy klickbar sind, zeigt der erste echte PR (§5.3).

### 5.3 Erster Lauf: offen benannte Annahmen

Im Lauf-Dokument unter „Erster Lauf“, damit der erste echte Bericht sie beantwortet: (1) lösen PRs der GitHub-App den Prüflauf aus (`adr/0031` §6.2; V5 offen); (2) sind die Kästchen klickbar; (3) Zeit je Datensatz und Kontingent (§5.5 des ADR, Schätzung [A]). Dazu gilt für Schritt D: Er war nie mit echtem Kandidaten erprobt.

---

## 6. Nachträge in `CLAUDE.md`

Ein neuer Abschnitt **„Onboarding-Läufe“** nach „Arbeitsweise“; die Sätze der Arbeitsweise bleiben unverändert, der neue Abschnitt sagt, wo er von ihnen abweicht. Vier Punkte, Wortlaut im PR (kurz gehalten, Einzelheiten stehen im Lauf-Dokument):

1. **Merge-Commit, nie Squash** für Onboarding-PRs, damit die Commits je Datensatz einzeln bleiben und einzeln zurückgenommen werden können (`adr/0031` §5.2, F14). Gemergt wird nur von Otto.
2. **Ausnahme vom Richtwert:** Der Richtwert von etwa 400 Zeilen gilt für alles außerhalb der Dateien der Datensätze (Eintrag, Fixture-Beschreibung, erzeugtes Prozess-Fixture); Otto liest die Abweichungsliste (F6).
3. **Review-Schleife:** Review-Punkte zu einem Onboarding-PR gehen an die Sitzung, die ihn geöffnet hat; ein neuer Lauf fasst fremde PR-Branches nie an, liest beim Start nur seine offenen Onboarding-PRs und meldet offene Kommentare und „remove“-Kästchen in der Abschlussnachricht (F6, §9a). Es bleibt bei „PRs nicht selbst beobachten und keine Check-ins planen“.
4. **Stufe A nach Profil:** Ein Datensatz, den die Warteschlange mit Weg „voll“ und Profil meldet, ist Stufe A mit Bericht; was nach `adr/0031` §9 anhält, bleibt B oder C (F12).

Dazu in „Ohne Rückfrage nicht ändern“ **nichts**: Die Liste bleibt, die Erlaubnis gilt nur für diese Aufgabe.

---

## 7. `.github/pull_request_template.md`

Kurz, deutsch (wie die PR-Texte bisher, z. B. #458), für **alle** PRs, mit einem Abschnitt nur für Onboarding-PRs (F4):

- Aufgabe und Stufe; Plan oder ADR; Erlaubnis, falls `.github/`, `CLAUDE.md` oder `.claude/` berührt sind;
- Was der PR tut; Prüfungen (was lief, mit Ergebnis); Offenes und Fragen;
- Merge-Art: „Merge-Commit empfohlen; **Onboarding-PRs: Merge-Commit, nie Squash**“.

Die Vorlage enthält nichts, was nach Zugangsdaten, internen Adressen oder AOIs fragt. Die vollständige Gliederung des Onboarding-Berichts bleibt im Lauf-Dokument (eine Wahrheit).

---

## 8. Die geplante Aufgabe (nicht Teil dieser Aufgabe)

Heute läuft ein täglicher Lauf leer (§3): `go = 0` und keine offenen PRs. Er kostet ein Sitzungskontingent, das mit Ottos anderen Sitzungen geteilt wird (Projektplan §3.5), und meldet nur, was `docker compose run --build --rm onboarding-queue` Otto ohne Sitzung zeigt. Er prüft allerdings täglich die Review-Schleife, die es ohne PR nicht braucht. Frage F1.

---

## 9. Fragen an Otto

**F1 — Geplante Aufgabe jetzt einrichten?**
1. **Erst einrichten, wenn `queue` mindestens einen vollen Kandidaten zeigt (Empfehlung).** Bis dahin startest du den Lauf bei Bedarf von Hand mit dem Startsatz (mit „Nur lesen.“ als Probe). Auslöser: der nächste Harvest, `adr/0040` S1–S4 oder ein neues Profil macht einen Kandidaten voll; dann richtet der Planungs-Chat die Aufgabe ein.
2. Jetzt täglich einrichten; sie meldet „nichts zu tun“, bis der erste Kandidat voll ist.
3. Jetzt einrichten, aber nur wöchentlich.

**F2 — Wie meldet der Lauf „nichts zu tun“?**
1. Nur als Abschlussnachricht der Sitzung (drei bis fünf Zeilen), ohne Push, Commit, Issue oder PR **(Empfehlung)**
2. Wie 1, dazu eine Push-Nachricht
3. Als Kommentar in einem Sammel-Issue

**F3 — Läuft nur `hold` an (alle Kandidaten angehalten oder rot, nichts angebunden)?** *Antwort Otto: 2.*
1. Kein PR; die `hold`-Vorschläge stehen nur in der Abschlussnachricht, du trägst sie ein oder sagst es
2. Ein kleiner Draft-PR nur mit den `hold`-Zeilen in `onboarding.yaml` (kein leerer PR; hält fest, was angehalten ist, damit der nächste Lauf nicht jeden Tag denselben Kandidaten erneut versucht) **(Empfehlung, gebaut)**
3. Die Zeilen in den nächsten Tages-PR legen; ohne PR bleiben sie liegen

**F4 — Reichweite der PR-Vorlage?**
1. Eine kurze Vorlage für alle PRs, mit einem Abschnitt für Onboarding-PRs **(Empfehlung)**
2. Eine Vorlage nur mit Onboarding-Inhalt (jeder PR sieht sie)
3. Keine Vorlage; der Merge-Vermerk steht nur in `CLAUDE.md` und im Lauf-Dokument

**F5 — Wie entsteht die Zeile in `hosts.yaml` für einen neuen Host (`adr/0031` §9 Fall 7, `v6-warteschlange.md` §5.1)?** Ohne die Zeile lädt die Registry nicht (M5-36); `hosts_confirmed` bestätigt nur den Host, nie die Werte.
1. Der Lauf schreibt die Zeile mit vorsichtigen Werten (`connections: 2`, `interval_s: 1.0`, `reason` mit Quelle) in den Commit des ersten Datensatzes des Hosts und führt sie im Bericht (Abschnitt 4); du liest sie beim Merge. Was die Quelle in `robots.txt` oder AGB sagt, kennt die Sitzung ohne Netz nicht **(Empfehlung)**
2. Du lieferst die Werte mit der Bestätigung (neues Feld in `onboarding.yaml`)
3. Fall 7 gilt, bis du die Zeile selbst eintragen lässt

**F6 — Review-Schleife und eigener Branch (neu aus Ottos Antwort zum Branch)?** *Antwort Otto: weder 1 noch 2, siehe §9a.* Eine Sitzung pusht nur auf ihre eigenen `claude/`-Branches (Projektregel; für einen zweiten PR kann sie einen weiteren anlegen, A2, #471); eine spätere Sitzung kann nicht auf den Branch eines offenen Onboarding-PR pushen.
1. Du erlaubst den Push auf Branches offener Onboarding-PRs für die geplante Aufgabe
2. Review-Punkte als gestapelter PR auf dem eigenen Branch
3. Du startest für Review-Punkte von Hand eine Sitzung auf dem Branch des PR

## 9a. Antworten Otto (29.11.2026)

F1 = 1, F2 = 1, F4 = 1, F5 = 1. **F3: Empfehlung (Option 2):** Liefert der Lauf nur `hold`-Vorschläge, öffnet er einen kleinen Draft-PR nur mit den `hold`-Zeilen. **Branch:** Eine Cloud-Sitzung pusht nur auf ihre eigenen `claude/`-Branches, nie auf den eines fremden PR; der Lauf nutzt den Branch seiner Sitzung, Datum und „Onboarding“ stehen im PR-Titel (`Onboarding <datum>: <n> datasets`), nicht im Branch-Namen. Der Lauf erkennt seine PRs am Titel.

**F6 = weder 1 noch 2 (Otto):** Review-Punkte zu einem Onboarding-PR schickt Otto wie bei allen PRs an die Sitzung, die ihn geöffnet hat (Projektregel: Rückfragen und Review-Punkte gehen in die bestehende Sitzung). Ein neuer Lauf fasst fremde PR-Branches nie an und meldet offene Kommentare nur in der Abschlussnachricht. Folgen: Schritt A liest nur; die Anleitung zum Abarbeiten steht im Lauf-Dokument für die Eröffnungssitzung; die Übernahme des Prüflauf-Ergebnisses in den PR-Text macht ebenfalls die Eröffnungssitzung (Abweichung von `adr/0031` §6.2, Punkt zu `permissions`: „Die Session überträgt die Tabelle beim nächsten Lauf in den PR-Text“).

---

## 10. Umfang und Tests

| Datei | Zeilen [A] |
|---|---|
| `docs/plans/m5/v7-lauf-dokument.md` (dieser Plan) | rund 190 |
| `docs/onboarding-lauf.md` | 230–280 |
| `CLAUDE.md` | +20 |
| `.github/pull_request_template.md` | rund 25 |
| `docs/ENTSCHEIDUNGSLOG.md`, `docs/adr/0031-…md` (Nachträge) | +4 / +4 |

Nur Dokumente; der Richtwert von 400 Zeilen wird nicht überschritten, wenn das Lauf-Dokument knapp bleibt.

**Seit §9a:** zusätzlich die Variante „nur `hold`“ im Lauf-Dokument; Umfang bleibt klein.

**Tests (ohne Netz, nie zwei Läufe gleichzeitig):** die Doku-Tests (`test_plans_layout.py`, `test_decision_log_format.py`, `test_ci_scope.py`), `test_module_boundaries.py`, dazu `ruff check backend` und `lint-imports`. Ein neuer Test ist nicht geplant: Das Lauf-Dokument ruft nur Befehle auf, die es gibt; ich prüfe sie von Hand (Trockenlauf §3). Ein Test, der Dateinamen aus dem Lauf-Dokument gegen den Baum prüft, wäre denkbar, würde aber Prosa an Code binden; ich schlage ihn nicht vor.

**Hinweis:** `backend/tests/test_plans_layout.py` nimmt `CLAUDE.md` und `.github/` aus der Suche nach flachen Plan-Links aus (`PROTECTED`). Nach dieser Aufgabe wäre das Entfernen von `CLAUDE.md` daraus möglich; nicht Teil dieser Aufgabe (eigene kleine Änderung, wenn Otto sie will).
