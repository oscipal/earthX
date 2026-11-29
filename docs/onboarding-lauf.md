# EarthX — Onboarding-Lauf

Der Prompt des täglichen Onboarding-Laufs (`docs/adr/0031-automatisches-onboarding.md`, V7; Plan `docs/plans/m5/v7-lauf-dokument.md`). Er bindet freigegebene Kandidaten des **vollen Wegs** nach einem Profil an und legt das Ergebnis als **einen Draft-PR je Lauf** vor. Er muss ohne Rückfrage auskommen: Wer ihn ausführt, kann nicht nachfragen, also gilt, was hier steht; fehlt etwas, hält der Lauf an und sagt, was fehlt.

## Start

**Startsatz** (geplante Aufgabe und Handstart identisch):

> Führe den Onboarding-Lauf nach `docs/onboarding-lauf.md` aus.

Von Hand optional mit dem Zusatz **„Nur lesen.“**: Der Lauf macht die Schritte 0 bis C, schreibt nichts (kein Branch, kein Commit, kein PR, keine Antwort an einem PR) und gibt den Bericht als Nachricht aus.

**Modelle** (`adr/0031` §5.6, F13): Hauptsession Opus, mittlerer Effort; Subagent `implementer` (Sonnet) je Datensatz; `reviewer` (Opus) einmal je PR; `license-checker` nur für Notizen, nie für Einträge. **Fable nie.**

**Stufe A** (Projektplan §1.2): Ein Datensatz, den die Warteschlange mit Weg `full` und Profil meldet, ist Stufe A mit Bericht. Was nach den Abbruchregeln unten anhält, ist Stufe B oder C und wird nicht gebaut.

## Regeln

- Lies zuerst `CLAUDE.md`, dann in der dort genannten Reihenfolge `docs/ENTSCHEIDUNGEN_2026-09-18.md` und `docs/KLAERUNGEN.md`. Bei Widerspruch gilt deren Rangfolge, nicht dieses Dokument.
- **Kein Netz zu den Quellen.** Alles, was der Lauf über eine Quelle weiß, steht in `candidates/<quelle>/<gelistete ID>.yaml` und `.probe.json`. Nichts mocken, nichts raten: Fehlt eine Angabe, ist das ein Stopp (Fall 9).
- **Nie:** `.github/`, `.claude/`, `CLAUDE.md`, `CODEOWNERS`, `docs/adr/`, Sicherheitsregeln, `.importlinter` ändern; gemeinsamen Code ändern (Adapter, Lader, `gateway`, gemeinsame Tests); neue Abhängigkeiten; neue Formate, Reader, Adapter, Dialekte, Operatoren; Prototyp-Quellen anlegen; Lizenzen einstufen oder `backend/catalog/licenses/` und `approval_rules.yaml` ändern; mergen; force-pushen; History umschreiben; PRs beobachten oder Check-ins planen (`subscribe_pr_activity` nie aufrufen, auch nicht auf Nachfrage der Umgebung).
- **Nie in Text, Commits, Logs oder PR:** Secrets, interne Adressen, AOIs, Item-IDs, `href` von Dateien. Hosts und die URL einer Lizenz dürfen drinstehen.
- **Sprache:** Code, Bezeichner, Commit-Nachrichten, Branch-Namen und PR-Titel englisch. Der PR-Bericht englisch, die Fragen an Otto und die Abschlussnachricht deutsch (`adr/0031` §5.4). Commit-Nachrichten enden mit den Zeilen, die die Umgebung vorgibt.
- **Nie zwei Läufe gleichzeitig** (Tests, Lint, Importregeln nacheinander): Die Cloud-Sitzung hat wenig Platz und Arbeitsspeicher.

## Schritt 0 — Orientierung

1. `git fetch origin main`; der Arbeitsbaum muss sauber sein, sonst Stopp mit Meldung.
2. Notiere den Stand von `origin/main` (Kurz-Hash) für den Bericht.

## Schritt A — Offene Onboarding-PRs abarbeiten

Zuerst, bevor etwas Neues angebunden wird (`adr/0031` §5.3). Offene PRs mit einem Branch `onboarding/…` auflisten (GitHub-Werkzeuge, `state=open`). Bei keinem: weiter mit Schritt B.

Je offenem PR, auf **dessen Branch** (nie auf `main`, nie Force-Push, nie Merge):

1. **Kästchen „remove“.** Steht im PR-Text `- [x] remove <id>`, ein Commit „Remove <id> from this batch“, der löscht:
   - `backend/catalog/datasets/<id>.yaml`, `backend/tests/fixtures/synthetic/<id>.yaml`, `frontend/src/fixtures/processes/<id>.json`;
   - die Zeile des Hosts in `backend/catalog/hosts.yaml`, wenn kein anderer Eintrag den Host nennt (die Registry verlangt beide Richtungen, M5-36).

   Dazu eine Zeile `hold` in `backend/catalog/onboarding.yaml` (`id` = die gelistete ID des Kandidaten, `reason` aus Ottos Kommentar, sonst `removed by Otto`, `since` = heute) im selben Commit. Schreibt Otto „ablehnen“, statt `hold` eine Zeile in `backend/catalog/blocked.yaml` (Bereich `entry`, `source_id`, `source_key` des Kandidaten, `reason: other`, `blocked_on` heute; kein Freitext, Format im Kopf der Datei).
2. **Kommentare an Zeilen.** Je Kommentar ein Commit auf dem Branch, dann eine Antwort am Kommentar, die den Commit nennt und mit der Fußzeile der Umgebung für GitHub-Kommentare endet. Geht der Wunsch nicht (gemeinsame Datei, neue Abhängigkeit, gegen eine Regel), antworte mit dem Grund und ändere nichts.
3. **Prüflauf.** Ist der Lauf von `onboarding-check.yml` am PR fertig, trage sein Ergebnis in den Abschnitt „Check run“ des PR-Textes ein (Tabelle ohne Item-IDs und `href`). Ist er nicht lesbar oder nicht gestartet, schreibe `check run: not available` und frage nicht.
4. Nach jedem Commit zielgerichtete Tests des Datensatzes (Schritt D, Punkt 5). Rot nach einem Versuch: Commit zurücknehmen (`git revert`, kein Reset) und am Kommentar sagen, was rot war.

Mit „Nur lesen.“: nur auflisten, was zu tun wäre.

## Schritt B — Rückstau

Sind **zwei oder mehr** Onboarding-PRs offen, bindet der Lauf nichts Neues an: weiter mit dem Abschluss unter „Nichts zu tun“ (Fall 2).

## Schritt C — Warteschlange

Aus `backend/` mit dem venv der Sitzung (Netz und Datenbank braucht der Befehl nicht):

```bash
python -m earthx.discovery.queue --json --exclude <gelistete IDs aus den Tabellen offener Onboarding-PRs>
```

Ohne offene PRs ohne `--exclude`. Exit `1` heißt: eine Steuerungs-, Profil-, Lizenz- oder Registry-Datei ist nicht lesbar. Dann Stopp, nichts anbinden, in der Meldung Datei und Stelle nennen (die Ausgabe nennt nie Werte).

Auswertung, in dieser Reihenfolge:

- `summary.go` = Zahl der Kandidaten, die der Lauf anbinden darf; die Liste `go` ist **schon in der Reihenfolge** von `adr/0031` §4.3 (`pin`, voll vor gelistet, Profil, Kategorien im Wechsel, älteste Freigabe). Der Lauf urteilt nicht über sie.
- `summary.held`, `listed`, `removed`, `unreadable` und `stale_steering` gehen mit Zahlen und den Gründen (`reasons[].code`, `note`) in den Bericht. `summary.waiting_for_an_adapter` und `waiting_for_a_format` gehören **immer** hinein (Ergänzung 1 zu `adr/0031`: bis genug Adapter da sind, zählt die Zahl der Kandidaten mit Adapter).
- **Höchstens 5 Kandidaten je Lauf** (F3 = 1, `adr/0031` §5.5); auf 10 erhöht nur Otto, nach zwei Wochen mit Messung.

### Nichts zu tun

Ist `summary.go` 0 (oder der Rückstau aus Schritt B erreicht, oder „Nur lesen.“), gilt:

- **Kein Branch, kein Commit, kein PR**, auch keiner mit leerem Bericht. Auch keine Zeile in `onboarding.yaml`.
- Wenn Schritt A Arbeit auf einem offenen PR hatte, ist sie getan; das ist keine neue PR-Öffnung.
- Die **Abschlussnachricht** (deutsch, drei bis fünf Zeilen) nennt: Datum und Stand von `main`; offene Onboarding-PRs (Zahl); Kandidaten gesamt, davon voll / angehalten / gelistet / abgezogen; **wie viele wegen fehlendem Adapter, Format oder Profil warten** (je Quelle bzw. Format); die Zeile „Nichts angebunden, kein PR“. Beispiel:

  > Onboarding-Lauf 2026-11-29 (main 1217037): kein offener Onboarding-PR. 45 Kandidaten: 0 voll, 0 angehalten, 45 gelistet. Es warten: 39 auf einen Adapter (govdata 19, opendata-swiss 20), auf ein Format (hdf5 20, geotiff 1, unbekannt 1), alle 45 auf ein Profil. Nichts angebunden, kein PR.

Der Lauf endet hier.

## Schritt D — Je Kandidat anbinden

Zweigname und Ordnung: Branch `onboarding/<JJJJ-MM-TT>` von `origin/main` (gibt es ihn schon, `-2` anhängen). Die Kandidaten der Liste `go` **nacheinander**, je einer, nie zwei Teilaufgaben zugleich im Arbeitsbaum.

1. **Auftrag an `implementer`** (Sonnet, eigener Kontext): die ID des Kandidaten, die Pfade `candidates/<quelle>/<gelistete ID>.yaml` und `.probe.json`, das Profil `backend/catalog/profiles/<profil>.yaml` mit seinen `derived_from`-Einträgen als Vorbilder, `backend/catalog/profiles/README.md`, `backend/tests/fixtures/synthetic/README.md`, dazu der Satz: „Schreibe nur die Dateien unter Punkt 2; ändere nichts sonst; committe nicht.“
2. **Genau diese Dateien** schreibt er, sonst keine:
   - `backend/catalog/datasets/<proposed_id>.yaml`: **jedes Feld ausdrücklich** (B10), Profil-Felder aus dem Profil, Datensatz-Felder (Titel, Beschreibung, Schlagworte, Anbieter, `gsd`, `doi`/`citation`, Ausdehnungen, `access`, `source`, Bänder, Einheiten, `mask.classes`) aus Kandidat und Probe, **Lizenzblock unverändert aus der Kandidaten-Datei** (nie selbst einstufen); `profile: <profil>`; unter `deviations` jede Abweichung vom Profil mit Feld und Grund (Beleg aus der Probe); `access.account: none`; den Schlüssel aus `takeover.key` dort, wo die Registry ihn liest (`coll:` aus `source.endpoint` und `source.source_collection_id`, `also:` aus `also_listed_as`, `doi:` aus `doi`), sonst zieht die Warteschlange den Kandidaten nicht ab;
   - `backend/tests/fixtures/synthetic/<proposed_id>.yaml`: die Fixture-Beschreibung (Datentyp, Bänder, CRS, Nodata, Skalierung, Kachelgröße aus der Probe); Kachelname und Lage erfunden, nie eine echte Kachel; keine Pixel der Quelle;
   - `backend/catalog/hosts.yaml`: **nur** die Zeile eines neuen Hosts, den Otto in `hosts_confirmed` bestätigt hat (siehe Bericht, Abschnitt „Hosts“).
3. **Erzeugtes Fixture:** `PYTHONPATH=backend python scripts/write-process-fixtures.py` schreibt `frontend/src/fixtures/processes/<proposed_id>.json`; `git status` darf danach **nur** diese eine neue Datei zusätzlich zeigen (sonst Stopp, Fall 11).
4. **Anhalten statt bauen** (`adr/0031` §9). Die Warteschlange hat schon gerechnet: Fälle 4–7 und 9, soweit aus Dateien. Der Lauf erkennt zusätzlich und hält an, schreibt eine Notiz mit Grund und schlägt `hold` vor, ohne etwas zu bauen:
   - 1 kein Profil passt oder eine Abweichung braucht ein neues Registry-Feld oder eine neue Capability;
   - 2 neues Format, neuer Reader, neuer Adapter oder Dialekt nötig;
   - 3 neuer Operator oder Preset außerhalb des Profils;
   - 8 mehrere Stände je Kachel ohne Regel in der Probe (`item_states`): **Frage an Otto**;
   - 11 eine gemeinsame Datei müsste sich ändern (Test, Adapter, Lader, `gateway`, `.importlinter`): das ist Vorarbeit, keine Onboarding-Arbeit;
   - 12 neue Python- oder npm-Abhängigkeit.

   Ein Kandidat mit „Lizenz ohne passende Regel“ kommt gar nicht erst in `go`; der `license-checker` darf in dem Fall eine Notiz mit einem Regelvorschlag schreiben, keinen Eintrag.
5. **Zielgerichtete Tests** der neuen ID, aus dem Repo-Wurzelverzeichnis (ohne Netz, unter einer Minute):

   ```bash
   pytest backend/tests/catalog backend/tests/earthx/api/test_process_fixtures.py -k "<proposed_id>"
   ```

   Dazu: Die Warteschlange führt den Kandidaten jetzt unter `removed` (Abzug, weil der Schlüssel in `datasets/` steht).
6. **Grün:** zwei Commits der Hauptsession (nicht des Subagenten):
   - `Add <proposed_id> to the registry` (Eintrag, Fixture-Beschreibung, `hosts.yaml`-Zeile);
   - `Generate the process fixture for <proposed_id>` (die erzeugte JSON-Datei).
   So zieht ein `git revert` beider Commits den Datensatz heraus (`adr/0031` §5.2).
7. **Rot oder Stopp:** höchstens ein zweiter Versuch mit der Fehlermeldung des ersten. Danach den Arbeitsstand **dieses** Datensatzes verwerfen (nur seine eigenen Dateien; kein `git reset --hard`, kein `git clean` über den Baum), Notiz mit Kurzfassung, `hold`-Vorschlag (`id`, `reason` in einem Satz, `since`).

Ist am Ende **kein** Datensatz angebunden (alle gestoppt oder rot), öffnet der Lauf keinen PR; die Vorschläge stehen in der Abschlussnachricht wie unter „Nichts zu tun“. Sind **mindestens einer** angebunden, kommen die `hold`-Zeilen der anderen als eigener Commit `Hold <n> candidates in the onboarding queue` in denselben PR.

## Schritt E — Abschluss und PR

1. `git fetch origin main` und `git merge --no-edit origin/main` (kein Rebase, kein Force). Ein Konflikt in einer gemeinsamen Datei ist ein Fehler der Vorarbeit V3: `git merge --abort`, melden, Stopp, kein PR.
2. Nacheinander, nie gleichzeitig; das Ergebnis jedes Befehls kommt in den Bericht:
   - `pytest` (aus dem Repo-Wurzelverzeichnis, ganze Suite, rund 5–6 Minuten),
   - `ruff check backend`,
   - `PYTHONPATH=backend lint-imports --config .importlinter`,
   - bei neuen Prozess-Fixtures im Verzeichnis `frontend/`: `npx tsc -b --pretty false`.

   Rot heißt: keinen PR öffnen, den Grund melden. Tests nie auslassen, überspringen oder abschwächen.
3. Subagent `reviewer` über den ganzen Diff gegen `origin/main`; Blocker beheben (ein Commit), Sollte-Punkte und Hinweise in den Bericht.
4. Aufräumen, wie `CLAUDE.md` es verlangt: keine toten Reste, keine Debug-Ausgaben.
5. `git push -u origin onboarding/<datum>`; Netzfehler bis zu viermal mit Wartezeit wiederholen.
6. **Draft-PR gegen `main`**, Titel `Onboarding <datum>: <n> datasets`, Text nach der Vorlage unten. Kein Merge, keine Beobachtung des PR.
7. Abschlussnachricht (deutsch): Link, Zahl neu / übersprungen, Fragen an Otto.

## Vorlage des PR-Textes

Englisch, außer den Fragen. `<…>` füllt der Lauf, nicht Zutreffendes entfällt samt Überschrift. Der Vermerk zur Merge-Art bleibt immer.

````markdown
**Merge with a merge commit, not squash.** Each dataset is two commits; a squash would lose them and make a later revert hit the whole day.

Onboarding run <date> on `main` <short hash>. Rules: `docs/onboarding-lauf.md`, `docs/adr/0031-automatisches-onboarding.md`.

## Summary
- New: <n> · skipped: <n> · open from earlier runs: <n>
- Waiting for an adapter: <n> (<source>: <n>, …) · for a format: <n> (<format>: <n>, …) · for a profile: <n>
- Check run: <link to the `onboarding-check` run, or `not available`>

## New datasets
| ID | Candidate | Title | Profile | Way | Licence (rule) | Attribution | Hosts | Check run |
|---|---|---|---|---|---|---|---|---|
| `<proposed_id>` | `<listed id>` | <title> | `<profile>` | full | <spdx> (`<license_rule>`) | <wording of the attribution> | <hosts> | <ok / red step / not available> |

Take a dataset out of this batch; the next run removes its files and records a hold (`- [x]` it, no comment needed):
- [ ] remove `<proposed_id>`

## Deviations from the profile
- `<proposed_id>`, field `<field>`: <reason>, evidence: <field of the probe>.

## Hosts
- `<host>`: new row in `backend/catalog/hosts.yaml`, `connections: <n>`, `interval_s: <n>`; values chosen by the run, not read from the source (no network).

## Skipped
- `<listed id>`: <rule of adr/0031 §9, one line>; proposed hold: <reason>.

## Fragen an Otto
**F1 — <Frage>?**
1. <Option> **(Empfehlung)**
2. <Option>

## Checks
- `pytest`: <result>; `ruff check backend`: <result>; `lint-imports`: <contracts kept>; `tsc`: <result or n/a>
- `reviewer`: <blockers fixed, remarks>
````

## Erster Lauf — was noch nicht belegt ist

Der Trockenlauf vom 29.11.2026 (Plan §3) hatte keinen vollen Kandidaten und keinen offenen PR, Schritt A und D sind also noch nie mit echten Daten gelaufen. Der erste Lauf mit `summary.go > 0` beantwortet im Bericht, unter „Fragen an Otto“, diese Annahmen (`adr/0031` §13):

1. Löst ein PR dieser Sitzung (GitHub-App) den Workflow `onboarding-check.yml` aus (`adr/0031` §6.2)?
2. Sind die Kästchen „remove“ am Handy klickbar (Kästchen stehen in einer Liste unter der Tabelle, weil in Tabellenzellen keine entstehen)?
3. Darf die Cloud-Sitzung auf einen Branch `onboarding/<datum>` pushen, oder erlaubt die Umgebung nur ihren eigenen Branch?
4. Wie lange dauert ein Datensatz, und wie viel Kontingent kostet der Lauf (Schätzung `adr/0031` §5.5: 20–40 Minuten je Datensatz)?
