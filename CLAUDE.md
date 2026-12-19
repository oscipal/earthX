# EarthX

Web-Plattform für Geo- und Satellitendaten. Die Planung liegt in `docs/`.

**Zuerst lesen:** `docs/ENTSCHEIDUNGEN_2026-09-18.md`, dann `docs/KLAERUNGEN.md`,
dann für die Aufgabe relevante Abschnitte von `docs/architekturplan.md`
(0, 3.1, 7.3) und `docs/projektuebersicht.md` (Prinzipien).

## Rangfolge bei Widerspruch

`docs/ENTSCHEIDUNGEN_2026-09-18.md` > `docs/KLAERUNGEN.md` > Plandokumente
(`architekturplan.md`, `projektplan.md`, `projektuebersicht.md`) > diese Datei.

Die sieben Hard Constraints in `docs/ADDING_ESA_DATASETS.md` sind **aufgehoben**.
Die Datei ist nur noch Beschreibung des Code-Stands vom 13.08.2026.

## Unverrückbar

- Modulgrenzen laut `docs/architekturplan.md` 3.1; Importregeln nie lockern.
- Ausgehende Requests nur über `gateway`; Ausnahmen: der eigene Objektspeicher über earthx.objectstore (KLAERUNGEN B8, Nachtrag, adr/0015) sowie I13 bis I16 (nächste Zeile; I16 `postgres` nur zum Endpunkt der Sicherung, KLAERUNGEN B8, Nachtrag 2026-12-18).
- Weitere eng begrenzte Ausnahmen von „nur über gateway“: Keycloak nur zum SMTP-Relay (I13), `identity` nur zur internen Adresse des IdP (I14) und `identity.mailer` nur zum SMTP-Relay auf Port 587 mit festen Vorlagen (I15); siehe KLAERUNGEN B8, Nachträge 2026-12-03 und 2026-12-08, und `docs/adr/0043-identitaet-und-konten.md`.
- Worker-Kern zustandslos und ohne Plattformdienste — keine Datenbank, Queue,
  Objektspeicher oder interne API (KLAERUNGEN B9). Lesen der Datenquellen über
  `gateway` ist erlaubt.
- `decomp.py` nie generalisieren: nur als Operator mit Quad-Pol-Capability.
- Keine Secrets, Tokens, `.env`-Werte, internen URLs oder exakten AOIs in Code,
  Commits, Logs, Issues oder PRs.
- BIOMASS und MAAP kommen in CI, Cloud-Sitzungen und Fixtures nicht vor.
  Fixtures nur synthetisch oder mit eindeutig offener Lizenz.

## Arbeitsweise

- Pro Aufgabe ein Branch von `main` und ein **Draft-PR**. Nie mergen, nie force-pushen.
- Autonomiestufen A/B/C laut `docs/projektplan.md` 1.2. Stufe C heißt: nur lesen
  und berichten, kein Produktivcode.
- Arbeitsstände oft committen und pushen.
- Vor "fertig": Tests und Lint ausführen, sofern vorhanden, und das Ergebnis
  zusammenfassen.
- Tests decken Fehlerfälle, fehlerhafte Eingaben und zweckfremde Nutzung ab.
  Externe Quellen nur über `tests/fixtures`.
- Kleine, thematisch getrennte Commits: ein Commit fasst eine Sache an, die
  Nachricht sagt, was sich ändert und warum. Vor dem PR die geänderten Dateien
  aufräumen — tote Reste, Debug-Ausgaben, auskommentierter Code und überflüssige
  Kommentare raus, Benennung und Format an die Umgebung angleichen.
- Richtwert für PRs: unter etwa 400 geänderten Zeilen ohne generierte Dateien.
- PRs nicht selbst beobachten und keine Check-ins planen; Otto meldet sich.
- Prüfläufe für Otto stehen als `local-check`-Block im Plan, nicht als Befehlsblock im Chat; Marker und Regeln in `docs/lokale-pruefung.md`.
- Otto startet sie mit `scripts/local-check.ps1 -Pr <n>`; der Plan nennt den Aufruf mit PR-Nummer und Blocknamen.

## Onboarding-Läufe

Der tägliche Onboarding-Lauf folgt `docs/onboarding-lauf.md` (`docs/adr/0031-automatisches-onboarding.md`). Für ihn und
seine PRs gilt, wo es von der Arbeitsweise oben abweicht:

- **Merge-Commit, nie Squash.** Ein Onboarding-PR besteht aus zwei Commits je Datensatz; nur so bleibt jeder einzeln
  zurücknehmbar. Gemergt wird weiter nur von Otto, der PR-Text sagt es.
- **Richtwert:** Die 400 Zeilen gelten für alles außerhalb der Dateien der Datensätze (Eintrag, Fixture-Beschreibung,
  erzeugtes Prozess-Fixture). Otto liest die Abweichungsliste im Bericht.
- **Review-Schleife:** Der Lauf arbeitet auf dem eigenen Branch seiner Sitzung; Datum und „Onboarding“ stehen im
  PR-Titel (`Onboarding <datum>: <n> datasets`), nicht im Branch-Namen. Review-Punkte zu einem Onboarding-PR schickt
  Otto wie bei allen PRs an die Sitzung, die ihn geöffnet hat. Ein neuer Lauf fasst fremde PR-Branches nie an: Er liest
  beim Start nur seine offenen Onboarding-PRs (am Titel erkannt) und meldet offene Kommentare und „remove“-Kästchen in
  der Abschlussnachricht. Er beobachtet nichts und plant nichts, es bleibt bei „PRs nicht selbst beobachten und keine
  Check-ins planen“. Gibt es nichts anzubinden und nichts anzuhalten, öffnet er keinen PR.
- **Stufe A nach Profil:** Ein Datensatz, den die Warteschlange (`python -m earthx.discovery.queue`) mit Weg „voll“ und
  Profil meldet, ist Stufe A mit Bericht. Was der Lauf nach `docs/adr/0031-automatisches-onboarding.md` §9 anhält, bleibt
  Stufe B oder C.

## Ohne Rückfrage nicht ändern

`.github/`, `.claude/`, `CLAUDE.md`, `CODEOWNERS`, Branch-Schutz.
Ausnahme: was die jeweilige Aufgabe ausdrücklich verlangt.

Ebenfalls nie ohne Otto: Merge in `main`, Löschen von Daten, History-Rewrites,
Deployment, Secrets, kostenpflichtige Dienste, Lockerung von Sicherheitsregeln
oder Importgrenzen, Lizenz-Einstufung eines Datensatzes.

## Fragen und offene Punkte

- Was nicht in `docs/` steht, ist **nicht entschieden**. Nicht raten: fragen und
  diesen Teil der Aufgabe anhalten.
- Fragen so stellen, dass sie am Handy kurz beantwortbar sind: nummerierte
  Optionen mit einer Empfehlung.
- Fehlt der Zugang zu etwas, genau benennen, was fehlt, und stoppen.
  Nichts mocken, nichts ersetzen.

## Entscheidungen festhalten

- Jede neue Entscheidung als eine Zeile in `docs/ENTSCHEIDUNGSLOG.md`
  (Datum, Kurzfassung, Status, betroffene Dokumente).
- Architekturentscheidungen zusätzlich als ADR-Entwurf unter `docs/adr/`.

## Sprache

Dokumente und Kommunikation auf **Deutsch**. Code, Bezeichner, Commit-Nachrichten,
Branch-Namen und PR-Titel auf **Englisch**.

## Befehle

Backend (aus dem Repo-Wurzelverzeichnis, laut `adr/0002` §6 und `.github/workflows/ci.yml`; aus `backend/` sammelt `pytest` auch `tests_live` ein und geht ins Netz):
- Lint: `ruff check backend`
- Tests: `pytest`
- Importregeln: `lint-imports --config .importlinter` (aus der Repo-Wurzel mit `PYTHONPATH=backend`, wie in der CI)

Frontend (aus `frontend/`, laut `frontend/package.json`):
- Lint: `npm run lint` (oxlint)
- Typprüfung: `npx tsc -b --pretty false`
- Entwicklungsserver: `npm run dev`

## Delegation

Subagenten liegen in `.claude/agents/` und sind in `docs/projektplan.md` 3.3
beschrieben. Standardmodell für nicht zugeordnete Subagenten ist Sonnet
(`.claude/settings.json`).

| Subagent | wofür |
|---|---|
| `explorer` | Fundstellen und Zusammenfassungen, hält den Hauptkontext klein |
| `implementer` | abgegrenzte Teilaufgabe umsetzen |
| `test-writer` | Tests und Fixtures |
| `reviewer` | Diff vor dem menschlichen Review prüfen |
| `architect` | ADR-Entwürfe mit Optionen, Kriterien, Empfehlung |
| `researcher` | Stand der Technik mit Quellen, keine Codeänderung |
| `docs-writer` | README, Docstrings, Changelog |
| `license-checker` | Lizenz → SPDX + Flags, immer nur Vorschlag |
| `bug-triager` | Bug-Report einordnen und reproduzieren |
