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

## Schritt A — Offene Onboarding-PRs nur lesen

Zuerst, bevor etwas Neues angebunden wird. Offene PRs auflisten (GitHub-Werkzeuge, `state=open`), deren Titel mit `Onboarding <JJJJ-MM-TT>:` beginnt und deren Branch in diesem Repo liegt; so erkennt der Lauf seine PRs, der Branch-Name sagt nichts. Bei keinem: weiter mit Schritt B.

**Ein neuer Lauf fasst den Branch eines fremden PR nie an**: kein Commit, kein Push, keine Antwort an einem Kommentar, kein Ändern des PR-Textes, kein zweiter Branch als Umweg. Eine Sitzung pusht nur auf ihre eigenen `claude/`-Branches, nie auf den eines fremden PR (Projektregel), und Review-Punkte zu einem Onboarding-PR schickt Otto wie bei allen PRs an die Sitzung, die ihn geöffnet hat (Rückfragen und Review-Punkte gehen in die bestehende Sitzung). Der Lauf liest nur und meldet:

1. **Zahl der offenen Onboarding-PRs** (für Schritt B) und die **gelisteten IDs** aus ihren Tabellen (Spalte „Candidate“; sie gehen als `--exclude` an die Warteschlange, Schritt C).
2. **Offene Review-Punkte** je PR: Zahl der unaufgelösten Review-Threads und Kommentare, dazu die IDs der Datensätze, deren Kästchen `- [x] remove <id>` gesetzt ist. Nur Zahlen und IDs, nie der Wortlaut von Kommentaren.
3. **Stand des Prüflaufs** (`onboarding-check.yml`) je PR: grün, rot, läuft, nicht gestartet.

Alles kommt in die Abschlussnachricht (unter „Nichts zu tun“ bzw. Schritt E), nirgends sonst. Die Sitzung, die den PR geöffnet hat, arbeitet die Punkte ab, wenn Otto sie ihr schickt; die Anleitung dafür steht unten.

### Review-Punkte in der Sitzung, die den PR geöffnet hat

Das ist nicht Aufgabe eines neuen Laufs. Schickt Otto Review-Punkte in die Sitzung, die den PR geöffnet hat, gilt dort (auf ihrem eigenen Branch, nie Force-Push, nie Merge):

1. **Kästchen oder Auftrag „remove“.** Ein Commit „Remove <id> from this batch“, der löscht:
   - `backend/catalog/datasets/<id>.yaml`, `backend/tests/fixtures/synthetic/<id>.yaml`, `frontend/src/fixtures/processes/<id>.json`;
   - die Zeile des Hosts in `backend/catalog/hosts.yaml`, wenn kein anderer Eintrag den Host nennt (die Registry verlangt beide Richtungen, M5-36).

   Dazu im selben Commit eine Zeile `hold` in `backend/catalog/onboarding.yaml` (`id` = die gelistete ID des Kandidaten, `reason` aus Ottos Wort, sonst `removed by Otto`, `since` = heute). Schreibt Otto „ablehnen“, statt `hold` eine Zeile in `backend/catalog/blocked.yaml` (Bereich `entry`, `source_id`, `source_key` des Kandidaten, `reason: other`, `blocked_on` heute; kein Freitext, Format im Kopf der Datei).
2. **Kommentare an Zeilen.** Je Kommentar ein Commit, dann eine Antwort am Kommentar, die den Commit nennt und mit der Fußzeile der Umgebung für GitHub-Kommentare endet. Geht der Wunsch nicht (gemeinsame Datei, neue Abhängigkeit, gegen eine Regel), antwortet sie mit dem Grund und ändert nichts.
3. **Prüflauf.** Ist der Lauf von `onboarding-check.yml` fertig, trägt sie sein Ergebnis in den Abschnitt „Check run“ des PR-Textes ein (Tabelle ohne Item-IDs und `href`); ist er nicht lesbar, `check run: not available`.
4. Nach jedem Commit zielgerichtete Tests des Datensatzes (Schritt D, Punkt 5). Rot nach einem Versuch: Commit zurücknehmen (`git revert`, kein Reset) und sagen, was rot war.

## Schritt B — Rückstau

Sind **zwei oder mehr** Onboarding-PRs offen, bindet der Lauf nichts Neues an: weiter mit dem Abschluss unter „Nichts zu tun“ (Fall 2).

## Schritt C — Warteschlange

Aus `backend/` mit dem venv der Sitzung (Netz und Datenbank braucht der Befehl nicht):

```bash
python -m earthx.discovery.queue --json --exclude <gelistete IDs aus den Tabellen offener Onboarding-PRs>
```

Ohne offene PRs ohne `--exclude`. Exit `1` heißt: eine Steuerungs-, Profil-, Lizenz- oder Registry-Datei ist nicht lesbar. Dann Stopp, nichts anbinden, in der Meldung Datei und Stelle nennen (die Ausgabe nennt nie Werte).

Auswertung, in dieser Reihenfolge:

- `summary.go` = Zahl der Kandidaten, die der Lauf anbinden darf; die Liste `go` ist **schon in der Reihenfolge** von `adr/0031` §4.3 (`pin`, voll vor gelistet, Profil, Kategorien im Wechsel, älteste Freigabe). Der Lauf urteilt nicht über sie. Er nimmt daraus nur Einträge mit `way: full`; einen Eintrag mit `way: display` zeigt der Harvest-Lauf (`adr/0039` A2), der Onboarding-Lauf nennt ihn nur im Bericht.
- `summary.held`, `listed`, `removed`, `unreadable` und `stale_steering` gehen mit Zahlen und den Gründen (`reasons[].code`, `note`) in den Bericht. `summary.waiting_for_an_adapter` und `waiting_for_a_format` gehören **immer** hinein (Ergänzung 1 zu `adr/0031`: bis genug Adapter da sind, zählt die Zahl der Kandidaten mit Adapter).
- **Höchstens 5 Kandidaten je Lauf** (F3 = 1, `adr/0031` §5.5); auf 10 erhöht nur Otto, nach zwei Wochen mit Messung.

### Nichts zu tun

Ist `summary.go` 0 (oder der Rückstau aus Schritt B erreicht, oder „Nur lesen.“), gilt:

- **Kein Branch, kein Commit, kein PR**, auch keiner mit leerem Bericht. Auch keine Zeile in `onboarding.yaml`.
- Offene Review-Punkte und der Stand des Prüflaufs offener Onboarding-PRs aus Schritt A stehen in der Abschlussnachricht (je PR eine Zeile: Nummer, Zahl offener Threads, IDs mit gesetztem Kästchen, Prüflauf). Der Lauf ändert nichts an diesen PRs.
- Die **Abschlussnachricht** (deutsch, drei bis fünf Zeilen) nennt: Datum und Stand von `main`; offene Onboarding-PRs (Zahl); Kandidaten gesamt, davon voll / angehalten / gelistet / abgezogen; **wie viele wegen fehlendem Adapter, Format oder Profil warten** (je Quelle bzw. Format); die Zeile „Nichts angebunden, kein PR“. Beispiel:

  > Onboarding-Lauf 2026-11-29 (main 1217037): kein offener Onboarding-PR. 45 Kandidaten: 0 voll, 0 angehalten, 45 gelistet. Es warten: 39 auf einen Adapter (govdata 19, opendata-swiss 20), auf ein Format (hdf5 20, geotiff 1, unbekannt 1), alle 45 auf ein Profil. Nichts angebunden, kein PR.

Der Lauf endet hier.

## Schritt D — Je Kandidat anbinden

Der Lauf arbeitet auf dem **eigenen Branch der Sitzung** (`claude/…`, von `origin/main`); einen Branch mit eigenem Namen legt er nicht an und pusht auf keinen anderen. Datum und „Onboarding“ stehen im Titel des PR, nicht im Branch-Namen. Die Kandidaten der Liste `go` **nacheinander**, je einer, nie zwei Teilaufgaben zugleich im Arbeitsbaum.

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

Die `hold`-Vorschläge der angehaltenen oder roten Kandidaten kommen in `backend/catalog/onboarding.yaml` als **eigener Commit** `Hold <n> candidates in the onboarding queue` (F3 = Empfehlung):

- **Mindestens ein Datensatz angebunden:** der Commit gehört in denselben PR.
- **Kein Datensatz angebunden, mindestens ein `hold`-Vorschlag:** ein **kleiner Draft-PR nur mit diesem Commit** (Schritt E, Variante „nur `hold`“). Er hält fest, was angehalten ist, damit der nächste Lauf nicht jeden Tag denselben Kandidaten erneut versucht. Er ist nicht leer und zählt für den Rückstau wie jeder Onboarding-PR.
- **Kein Datensatz, kein Vorschlag** (nichts war zu tun): kein PR, wie unter „Nichts zu tun“.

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
5. `git push -u origin <eigener Branch der Sitzung>`; Netzfehler bis zu viermal mit Wartezeit wiederholen. Kein anderer Branch.
6. **Draft-PR gegen `main`**, Titel `Onboarding <JJJJ-MM-TT>: <n> datasets` (der Lauf erkennt seine PRs an diesem Titel, ändere ihn nicht), Text nach der Vorlage unten. Kein Merge, keine Beobachtung des PR.
7. Abschlussnachricht (deutsch): Link, Zahl neu / übersprungen, Fragen an Otto, dazu die offenen Review-Punkte anderer Onboarding-PRs aus Schritt A (nur melden).

**Variante „nur `hold`“** (kein Datensatz angebunden): `git merge --no-edit origin/main`, danach `python -m earthx.discovery.queue` (Exit 0, die Kandidaten stehen unter `held`) und `pytest backend/tests/earthx/discovery/test_queue.py`; die ganze Suite und der `reviewer` entfallen, weil nur `onboarding.yaml` ändert. Push wie oben, Draft-PR mit dem Titel `Onboarding <JJJJ-MM-TT>: 0 datasets, <n> holds`, im Text nur „Summary“, „Skipped“ (je Kandidat Regel und Grund), „Fragen an Otto“ und „Checks“ der Vorlage.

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

Take a dataset out of this batch: tick it and send the session that opened this PR a short message; that session removes the files and records a hold. A later run only reads the tick and reports it, it never changes this PR:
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

Der Trockenlauf vom 29.11.2026 (Plan §3) hatte keinen vollen Kandidaten und keinen offenen PR, Schritt A (nur Lesen) und D sind also noch nie mit echten Daten gelaufen. Der erste Lauf mit `summary.go > 0` beantwortet im Bericht, unter „Fragen an Otto“, diese Annahmen (`adr/0031` §13):

1. Löst ein PR dieser Sitzung (GitHub-App) den Workflow `onboarding-check.yml` aus (`adr/0031` §6.2)?
2. Sind die Kästchen „remove“ am Handy klickbar (Kästchen stehen in einer Liste unter der Tabelle, weil in Tabellenzellen keine entstehen), und liest Schritt A sie richtig?
3. Wie lange dauert ein Datensatz, und wie viel Kontingent kostet der Lauf (Schätzung `adr/0031` §5.5: 20–40 Minuten je Datensatz)?
