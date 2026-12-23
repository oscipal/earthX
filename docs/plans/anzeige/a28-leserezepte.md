# A28 — Leserezepte aus dem Katalog: Tabellen, die am Layout scheitern

- **Aufgabe:** Auftrag von Otto vom 22.12.2026. Tabellen, deren Layout der Leser aus A21b/A21c nicht versteht, werden
  nicht nur mit weiteren Regeln im Leser gelöst, sondern auch mit **Leserezepten im Katalog**. Ein Rezept ist eine
  Folge fester Bausteine. Es gilt nur für Dateien mit passendem Layout-Fingerabdruck.
- **Nummer:** A28, so im Auftrag vorgegeben. Steht im PR-Titel und in der Log-Zeile.
- **Autonomiestufe:** der Plan C; der Bau nach den Antworten auf F1–F10 Stufe B, in höchstens zwei PRs (§9).
  - Unverändert bleiben `frontend/`, `scripts/`, die anderen Pläne außer dem Verweis in A21 §17, `.github/`,
    `.claude/`, `CLAUDE.md` und `CODEOWNERS`.
- **Status:** fest (Otto, 23.12.2026): F1–F10 = 1, Bedingungen zu F4, F5 und F6 in §11.1. PR 1 gebaut (§15), im selben
  Draft-PR wie der Plan: [#610](https://github.com/oscipal/earthX/pull/610). PR 2 folgt nach dem ersten Export.
- **Grundlage:**
  - Entscheidung Otto 22.12.2026 (Auftrag, Punkte 1–4, siehe §0).
  - `docs/plans/anzeige/a21-statistik-auf-der-karte.md`: §5 (Tabelle lesen), §8.3/§8.4 (Import und Prüfung), §17
    (A21c mit den Läufen `a21-probe` und `a21-import`, B3 mit `layout_unknown` und `cause`).
  - Code auf `main` e4adb34 (A21c PR 2, [#601](https://github.com/oscipal/earthX/pull/601), gemergt), dazu PR 1
    [#597](https://github.com/oscipal/earthX/pull/597).
  - `KLAERUNGEN.md` B8, B9, B13 (Nachträge 2026-11-07 und 2026-12-17); `architekturplan.md` 3.1;
    `docs/lokale-pruefung.md`; `adr/0002` (keine realen Quellen aus der Sitzung); `adr/0033` (Freigabe).
- **Keine Quelle abgerufen** (`adr/0002`). Eine Websuche hat nur die Eckdaten von Auto-Tables geprüft (§14).

---

## Methode und Belegstufen

Wie in A21:

- **M:** in dieser Sitzung gemessen. Für diesen Plan gibt es keine Messung.
- **P:** im Repo gelesen, mit Pfad.
- **S:** Suchtreffer oder Dokumentation. Der Wortlaut der Primärquelle ist nicht ganz geprüft.
- **A:** eigene Ableitung, ein Argument und kein Beleg.

---

## 0. Kurzfassung

**Entschieden (Otto, 22.12.2026):**

1. Ein Prüfblock bei Otto (`local-check`) gruppiert gescheiterte Dateien nach einem Layout-Fingerabdruck. Je Gruppe gibt
   er die Anzahl und einen Auszug einer Beispieldatei aus.
2. Claude schreibt je Gruppe ein Rezept aus festen Bausteinen in eine Katalogdatei, per PR und ohne Daten.
3. Der Leser nimmt ein Rezept nur bei passendem Fingerabdruck. Die bestehende Prüfung (Grenzsatz, §8.4) entscheidet
   weiter. Ein falsches Rezept ergibt eine Ablehnung, nie eine falsche Karte.
4. Ändert sich das Layout, passt der Fingerabdruck nicht mehr, und die Datei kommt im nächsten Export wieder.

Dazu gilt: keine Modellaufrufe zur Laufzeit, und erzeugter Code wird nie ausgeführt. Zuerst kommen Tabellen,
Vektordateien (`layers_many`, `zip_many`) als späterer Teil. Vorbild für die festen Bausteine ist Auto-Tables
(VLDB 2023, 8 Operatoren).

**Vorschlag dieses Plans, mit Empfehlungen:**

- **Fingerabdruck (§2):** ein lesbarer, kanonischer Text, kein Hash. Er enthält Format, Trennzeichen, GENESIS-Rahmen,
  Blattname, die Kopfzeilen (normalisiert: Jahre zu `<p>`, Ziffern zu `#`, Wiederholungen zu `+`) und die Folge der
  Zellarten im Rumpf (`k t n+`). Neue Zeilen ändern ihn nie, neue Jahre als Spalten oder im Kopf auch nicht. Neue oder
  umbenannte Messgrößen ändern ihn, und das ist gewollt. Derselbe Text steht im Katalog, in der Datenbank und in der
  Ausgabe des Exports.
- **Bausteine (§3):** neun Bausteine: `areas`, `head`, `periods`, `measures`, `fill_down`, `sections`, `breakdown`,
  `keep`, `transpose`. Sie legen nur fest, wo etwas steht. Namen, Einheiten, Werte, Schlüssel, Ebene, Stand,
  Dezimalzeichen und Schwellen kommen nie aus dem Rezept.
- **Ein Rezept nur als Rückfall (§4):** Es greift erst, wenn der Leser mit einem Layout-Code abgelehnt hat. Eine Tabelle,
  die heute besteht, ändert sich also nie.
- **Katalog (§5):** `backend/catalog/table_recipes.yaml`, streng geladen von `earthx/catalog/table_recipes.py`.
  `catalog-load` prüft die Datei vor jedem Schreiben in die Datenbank.
- **Migration `066` (§6):** zwei Spalten in `earthx_table_import`, `layout_print` und `recipe`. Damit gruppiert der
  Export aus der Datenbank und holt je Gruppe nur eine Beispieldatei.
- **Export (§7):** Block `a28-export`, eine Datei von höchstens 200 KB, sortiert nach Gruppengröße. Die Auszüge zeigen
  Kopf und Rumpf, keinen Vorspann. Adressen, Kennungen, Codes von Tabellen und Hashes sind ersetzt.
- **Messung (§8):** Block `a28-rezepte` vor dem Merge von PR 2. Ein Trockenlauf auf denselben Dateien zählt je Gruppe
  vorher und nachher, ohne zu schreiben.
- **Schnitt (§9):** PR 1 bringt Fingerabdruck, Migration und Export. PR 2 bringt Bausteine, Rezepte und Messung.

---

## 1. Befund [P, `main` e4adb34]

### 1.1 Wo der Leser heute aufgibt

Der Weg einer Tabelle steht in `processing/table_import.py` (`run_table_import`):

- `read_table` (Format nach Bytes) liefert ein Raster. `read_grid` (`table_layout.py`) sucht darin die Schlüsselspalte,
  den Kopf und die Rollen der Spalten.
- `match_regions` (`table_keys.py`) gleicht die Gebiete mit den Grenzsätzen ab.
- `check_matched` ist die Prüfung §8.4.

Die Codes, die das Layout betreffen, und wo sie entstehen:

| Code | Stelle | Bedeutung |
|---|---|---|
| `no_region_key` | `read_grid` → `_read_named` | keine Schlüsselspalte und keine Spalte mit Namen gefunden |
| `too_few_areas` | `_few_keys`, `_match_names`, `_match_keys` | 3 bis 9 Schlüssel oder Namen, oder keine Ebene mit 10 |
| `layout_unknown` | `_build` | Schlüssel gefunden, Spalten nicht einteilbar: `cause:no-values` oder `cause:label-values-<n>` (Kreuztabelle), dazu `cols:<n>` und bei XLSX `sheet:<i>`, `sheets:<n>` |
| `key_breakdown` | `_repeats` | Untergliederung ohne erkennbares „insgesamt“ (F37) |
| `extra_dimension` | `match_regions` | Langform mit mehr als einer weiteren Dimension (A6) |
| `key_duplicate` | `match_regions` | Wiederholungen ohne Ursache |
| `keys_unmatched` | `_match_keys`, `_match_names` | kein Satz hält 90 % der Schlüssel oder Namen; so endet auch eine Tabelle mit **Gebieten in Spalten** (GENESIS 24/26, §17.12), deren Zeilen Messgrößen oder Jahre sind [A] |

- Die Codes aus `read_grid` landen als `status = 'failed'` mit `reason` in `earthx_table_import` (Migration 061).
- Die Codes aus `match_regions` landen als `status = 'done'`, `outcome = 'failed'` mit `check_reason`.
- Die Details (`detail text[]`, höchstens 16) tragen `cause`, `cols`, `sheet`, `form`, `keylen`, `share`.
- Eine neue Anfrage für dieselbe Fassung gibt es nur bei einem vorübergehenden Fehler (`catalog/table_imports.py`,
  `_NEW_VERSION`). Ein Layout-Fehler bleibt stehen, bis sich die Fassung der Datei ändert.

### 1.2 Was es schon gibt und was A28 nutzt

- `processing/table_trial.py`: `grid_form` gibt die Zellarten je Spalte aus (`key`, `key_name`, `number`, `sign`,
  `text`, `blank`). Der Fingerabdruck baut darauf auf.
- `jobs/table_harvest_trial.py`: holt Tabellen je in einem Kind über `gateway`, mit `LocalTurns`, Takt, `robots.txt`,
  Crawl-delay bis 30 s und Zeitbudget. Der Export nutzt denselben Weg.
- `genesis_frame` schneidet den Fuß einer GENESIS-Ausgabe ab; das gilt auch vor dem Fingerabdruck.
- Die Importgrenzen erlauben `processing → catalog` (`architekturplan.md` 3.1). Rein lesende Module von `catalog`
  importiert `processing` schon heute (`catalog.registry`). Der Vertrag `no-database-in-worker-core` zählt Ketten: Ein
  Lader in `catalog` für die Rezepte darf also kein `psycopg` ziehen.
- Migrationen: `064` ist die letzte auf `main`. Laut Auftrag ist `066` die nächste freie Nummer; direkt vor dem Merge
  wird sie gegen `main` geprüft.

### 1.3 Warum Rezepte und nicht nur Regeln [A]

- Jede Regel im Leser gilt für alle Dateien. Sie kann eine Tabelle, die heute besteht, anders lesen. Seit A21b kam fast
  jede Regel mit einer Ausnahme für eine andere Form (F36, F38, A4, A6).
- Ein Rezept gilt nur für einen Fingerabdruck. Es kann nichts verschieben, was es nicht trifft.
- Die Bausteine sind fest und werden geprüft. Das Rezept ist Daten, kein Code (Auftrag: kein erzeugter Code, keine
  Modellaufrufe zur Laufzeit).

---

## 2. Fingerabdruck

### 2.1 Woraus (Vorschlag, F1)

Der Fingerabdruck beschreibt ein **Raster**: eine CSV-Datei oder ein Blatt einer Mappe. Er muss das Layout nicht
verstehen. Er muss nur **deterministisch** sein und **stabil** bleiben, solange sich das Layout nicht ändert. Bestandteile,
in dieser Reihenfolge:

1. **Kopfzeile des Abdrucks:** `v1`, das Land der Quelle (`DE`, `CH`), das Format (`csv-semicolon`, `csv-comma`,
   `csv-tab`, `csv-pipe`, `xlsx`; gebaut mit Namen statt `csv;`, §15.2) und `genesis`, falls `genesis_frame` einen
   Rahmen findet.
2. **Blatt** (nur XLSX): der Name des Blatts, normalisiert wie eine Kopfzelle (Punkt 4). Jahreszahlen im Namen
   (`2023`) werden `<p>`; ein neues Blatt je Jahr ändert den Abdruck der übrigen Blätter also nicht.
3. **Rumpf:** die erste Zeile mit mindestens zwei gefüllten Zellen und einer Zahl, die keine bloße Jahreszahl ist. Für
   die ersten 200 Zeilen des Rumpfs wird je Spalte die häufigste Zellart bestimmt: `n` Zahl (auch ein Schlüssel ohne
   Namen, §15.2), `kn` Schlüssel und Name, `s` Zeichen (`.`, `x`, `-` …), `p` Zeitpunkt als Text, `t` Text, `b` leer.
   Gleiche Arten in Folge stehen einmal da. Gezählt werden höchstens 40 Spalten, dahinter steht `…`.
4. **Kopf:** bis zu 8 Zeilen direkt über dem Rumpf, bis zur ersten leeren Zeile. Ausgenommen ist eine Zeile mit nur
   einer Zelle in Spalte 0 und mehr als 40 Zeichen, also ein Titel. Jede Kopfzelle wird normalisiert:
   - klein und ohne Umlaute (`plain`), Leerraum zusammengefasst;
   - ein Zeitpunkt (`extract_period`: `2023`, `31.12.2023`, `2019/20`, `Mai 2024`) wird `<p>`;
   - jede andere Ziffernfolge wird `#`;
   - eine Adresse wird `<link>`;
   - nach 40 Zeichen abgeschnitten, eine leere Zelle wird `_`;
   - gleiche Zellen in Folge stehen einmal da (verbundene Zellen, Jahre als Spalten).
5. **Nicht im Abdruck:** der Vorspann (Titel, Tabellencode, Gebietsstand), der Fuß, die Zahl der Zeilen, alle Werte des
   Rumpfs, Gebietsnamen, Schlüssel, die Adresse, der Host und der Eintrag.

Ein Beispiel, synthetisch:

```text
v1 DE csv-semicolon genesis
head _ | bevolkerung | flache
head _ | <p>
head _ | anzahl | km#
body n t n
```

### 2.2 Wie stabil [A]

| Änderung der Quelle | Abdruck | Folge |
|---|---|---|
| neue Zeilen, neue Gebiete | gleich | Rezept greift weiter |
| neues Jahr als Spalte | gleich (`<p>`, `n` einmal) | Rezept greift weiter |
| neues Jahr im Kopftext (`Stand 31.12.2024`) | gleich (`<p>`) | Rezept greift weiter |
| neues Jahr als Zeile (Langform) | gleich | Rezept greift weiter |
| neues Blatt je Jahr | gleich für die anderen Blätter | das neue Blatt hat seinen eigenen Abdruck |
| neue oder umbenannte Messgröße, andere Spaltenfolge | anders | Datei fällt zurück und erscheint im nächsten Export (Auftrag, Punkt 4) |
| neues Gebiet als Spalte (Gebiete in Spalten) | anders | wie oben; selten, weil sich Länder und Kantone kaum ändern |
| neuer Vorspann oder Fuß | gleich | — |

- **Grenze:** Kippt eine Spalte im Rumpf mit neuen Zeilen von Zahl zu Zeichen, weil mehr als die Hälfte geheim wird,
  ändert sich der Abdruck. Das ist selten und führt nur zu einer Ablehnung, nie zu einer falschen Karte.
- **Fassung des Verfahrens:** `v1` steht im Abdruck. Ändert sich das Verfahren, ist das `v2`, und alle Rezepte müssen neu
  geschrieben werden. Tests halten `v1` fest; eine Änderung ist eine bewusste Entscheidung mit neuem Export.

### 2.3 Wie er im Katalog steht (F1)

**Vorschlag: als lesbarer Text, kein Hash.**

- Der Abdruck enthält keine Kennung eines Eintrags und keine Adresse. Er enthält öffentliche Kopfwörter
  (`bevolkerung`, `insgesamt`, Ländernamen bei Gebieten in Spalten).
- Im Review sieht Otto, worauf ein Rezept passt. Eine Änderung steht im Diff.
- Derselbe Text steht in der Ausgabe des Exports. Claude kopiert ihn wörtlich ins Rezept; einen Hash müsste es erst
  ausrechnen, und die Ausgabe darf keinen enthalten (Auftrag).
- Ein Hash eines exakten Layouts wäre ein Wert, der eine einzelne Datei wiederfinden lässt. Ein Text mit `<p>` und `#`
  verrät nichts Neues über die Datei.
- Verglichen wird der ganze Text, nach Entfernen von Leerraum am Zeilenende. Höchstens 4 096 Zeichen; von einem
  längeren steht nur die erste Zeile und `too_long` da (§15.2), und die Datei bekommt kein Rezept.
- Zur Laufzeit legt der Lader eine Tabelle `Abdruck → Rezept` im Speicher an. Ein Hash, falls überhaupt, existiert nur dort.

---

## 3. Bausteine des Rezepts

### 3.1 Vorbild [S, §14]

Auto-Tables (Li, He, Yan, Wang, Chaudhuri, VLDB 2023) beschreibt acht Operatoren, mit denen sich nicht relationale
Tabellen in relationale bringen lassen. Bestätigt sind `stack`, `wide-to-long`, `transpose` und `pivot` [S]. Die übrigen vier
Namen sind nicht belegt; PR 2 belegt sie am Text des Papiers oder des Benchmarks (Otto, 23.12.2026), bis dahin gelten
die Zuordnungen in der Spalte „Auto-Tables“ von §3.2 als offen. Anders als dort
sucht hier kein Programm die Folge: Claude schreibt sie, der Leser führt sie aus, und die Prüfung §8.4 entscheidet.

### 3.2 Die Bausteine (F3)

Ein Rezept beschreibt, **wo** etwas steht. Was es ist, liest der Leser weiter aus der Datei. Spalten werden ab 0
gezählt, Kopfzeilen ab 1 von oben. `"2-"` heißt „ab Spalte 2 bis zum Ende“, damit neue Jahre dazukommen dürfen.

| Baustein | Parameter | was er tut | Auto-Tables |
|---|---|---|---|
| `transpose` | — | vertauscht Zeilen und Spalten vor allem anderen (Gebiete in Spalten, GENESIS 24/26) | transpose |
| `head` | `rows: <n>` | die letzten n Zeilen über dem Rumpf sind der Kopf; verbundene Zellen nach rechts gefüllt wie heute | ffill (Kopf) |
| `areas` | `column: <i>`, `form: key \| key_name \| name` | die Spalte der Gebiete und wie sie stehen; ersetzt `_region_column` und `_read_named` | — |
| `periods` | `head_row: <r>` oder `column: <i>` oder `none` | woher die Zeitpunkte kommen; ohne Angabe wie heute (Kopf, Spalte, Vorspann) | wide-to-long |
| `measures` | `columns: "<a>-<b>"`; oder `label_column: <i>`, `value_columns: "<a>-"`, `values_are: periods \| categories` | welche Spalten Werte tragen; mit `label_column` die Kreuztabelle (Messgröße in den Zeilen, Jahre in den Spalten, `cause:label-values-<n>`) | stack, wide-to-long |
| `fill_down` | `columns: [<i>, …]` | leere Zellen übernehmen den Wert darüber (Gebiet nur in der ersten Zeile einer Gruppe) | ffill |
| `sections` | `column: <i>` | eine Zeile mit nur einer Textzelle beginnt einen Abschnitt; ihr Text wird eine Untergliederung der folgenden Zeilen | subtitles |
| `breakdown` | `column: <i>`, `total: "<text>"` | die Spalte einer Untergliederung und die Ausprägung, die das Ganze ist (für `key_breakdown`, wenn das Wort nicht in `_TOTAL` steht) | — |
| `keep` | `[{column: <i>, equals: "<text>"}]`, höchstens 3 | behält nur Zeilen mit diesem Text in dieser Spalte; für `extra_dimension` | — |

Reihenfolge der Ausführung, fest: `transpose`, `fill_down`, `sections`, `keep`, dann die Rollen `head`, `areas`,
`periods`, `measures`, `breakdown`. Danach läuft der Leser wie heute über `_build`: Zeichen, Einheiten, Art des Werts,
Ursache von Wiederholungen, Grenzen, Abgleich, Prüfung §8.4.

**Was die Bausteine selbst prüfen** (sonst `recipe_mismatch` mit `step:<baustein>`):

- Jede genannte Spalte und Zeile gibt es.
- Die Kopfzeilen tragen über den Wertspalten keine Zahl, die kein Zeitpunkt ist.
- Eine Zeile oder Spalte für `periods` enthält nur Zeitpunkte.
- `keep` behält mindestens eine Zeile, und der Text kommt in der Spalte vor.
- `breakdown.total` kommt in der Spalte vor.
- `areas` mit `form: key` findet in mindestens 90 % der Rumpfzeilen einen Schlüssel.

### 3.3 Warum das keine falsche Karte ergibt [A]

| Fehler im Rezept | was passiert |
|---|---|
| falsche Spalte der Gebiete, falsches `transpose` | Schlüssel oder Namen treffen nicht: `keys_unmatched`, `too_few_areas` |
| falsche Wertspalte | die Messgröße heißt wie ihre eigene Kopfzelle; Name und Werte passen zueinander |
| falsche Kopfzeile | eine Kopfzeile mit Zahlen: `recipe_mismatch` |
| falsche Zeile der Zeitpunkte | nicht nur Zeitpunkte: `recipe_mismatch` |
| falscher Wert in `keep` oder `breakdown.total` | der Text kommt aus der Datei und steht im Namen der Messgröße (`Bevölkerung / männlich`); die Karte sagt also, was sie zeigt |
| `fill_down` über eine Summenzeile | doppelte Schlüssel ohne Ursache: `key_duplicate` |

**Was offen bleibt:** Ein Rezept kann eine echte Messgröße wählen, die Otto nicht gewählt hätte, etwa `männlich` statt
`insgesamt`. Die Karte ist dann richtig beschriftet, aber nicht die erwartete. Deshalb zeigt `a28-rezepte` je Rezept
die Namen der Messgrößen einer bestandenen Datei (§8), und Otto liest sie im Review.

### 3.4 Was bewusst nicht geht (F3)

- **Kein Code:** keine Ausdrücke, keine regulären Ausdrücke, keine Formeln, keine Bedingungen außer `equals`.
- **Keine Rechnung:** nicht summieren, teilen, umrechnen oder runden. Gibt es kein „insgesamt“, gibt es keine Karte
  (F37 bleibt).
- **Keine Werte aus dem Rezept:** keine Namen, Einheiten, Zeitpunkte, Schlüssel, keine Zuordnung Name → Schlüssel, kein
  Grenzsatz, keine Ebene, kein Gebietsstand.
- **Keine Schwellen:** 90 % Treffer, `MIN_AREAS` und die Grenzen aus §5.5 bleiben fest.
- **Kein Dezimalzeichen und keine Zeichenerklärung:** ein falsches Komma oder ein `-` als 0 ergäbe falsche Werte, und die
  Stichprobe aus §8.4 sähe das nicht, weil sie gegen dieselbe Lesart prüft.
- **Keine Bedingung auf Eintrag, Adresse oder Host:** ein Rezept gilt für jede Datei mit seinem Abdruck. Die fünf Hosts
  mit GENESIS teilen damit ihre Rezepte.
- **Keine Verbindung von Dateien oder Blättern.**
- **Nur CSV und XLSX:** PX und JSON-stat haben ihre Struktur schon im Format; XLS und ODS ruhen weiter (F7 aus A21).
- **Keine Vektordateien** in A28; `layers_many` und `zip_many` sind ein späterer Teil (Auftrag).

### 3.5 Form eines Rezepts (Beispiel, synthetisch)

```yaml
- name: genesis-areas-in-columns
  revision: 1
  country: DE
  print: |
    v1 DE csv; genesis
    head _ | baden-wurttemberg | bayern | berlin | …
    body p n+
  steps:
    transpose: true
    head: {rows: 1}
    areas: {column: 0, form: name}
    periods: {column: 0}
  note: Länder als Spalten, Jahre als Zeilen (Export 2026-12-xx, Gruppe 3, 41 Dateien)
```

`note` ist Freitext für Menschen, höchstens 200 Zeichen. Er nennt keine Datei, keine Adresse und keinen Eintrag.

---

## 4. Wann der Leser ein Rezept nimmt (F3)

**Vorschlag: nur als Rückfall.**

1. Der Leser liest wie heute.
2. Endet `read_grid` oder `match_regions` mit einem **Layout-Code** (§10, F10), rechnet der Kern den Abdruck jedes
   Rasters (bei XLSX jedes sichtbaren Blatts, höchstens 20).
3. Gibt es für Land und Abdruck ein Rezept, liest der Leser das Raster damit neu, gleicht ab und prüft nach §8.4.
4. Besteht das, ist es das Ergebnis, mit Detail `recipe:<name>@<revision>`.
5. Scheitert es, bleibt der ursprüngliche Code. Dazu kommen die Details `recipe:<name>@<revision>` und
   `recipe_failed:<code>` (etwa `recipe_failed:recipe_mismatch`, `step:keep`, oder `recipe_failed:keys_unmatched`).
6. Der Abdruck geht mit dem Ergebnis nach `result.json` und in die Datenbank (§6), auch ohne Rezept.

Damit gilt: Eine Tabelle, die heute besteht, wird nie mit einem Rezept gelesen. Bei einer Mappe zählt das erste Blatt,
dessen Rezept besteht; sonst gilt die Regel F38 wie heute.

**Gegenvorschlag:** Das Rezept gilt vor dem Leser, wenn der Abdruck passt. Das ist schneller, aber ein Rezept könnte
dann eine Datei ändern, die ohne es schon besteht. Ich empfehle es nicht.

**Zur Laufzeit:** keine Modellaufrufe und kein erzeugter Code. Das Rezept ist YAML aus dem Image und wird vor dem
ersten Import streng gelesen. Der Kern bleibt ohne Datenbank und ohne Objektspeicher (B9): Er liest die Rezeptdatei des
Images wie `boundaries.yaml`, die Hülle reicht nichts durch.

---

## 5. Katalogdatei und Prüfung

- **Ort:** `backend/catalog/table_recipes.yaml`, neben `boundaries.yaml` und `display_rules.yaml`. Der Build-Kontext ist
  `./backend` (KLAERUNGEN B13, Nachtrag 2026-11-07).
- **Form:** eine Liste `recipes:`, jedes Rezept wie in §3.5. PR 1 legt die Datei leer an (`recipes: []`).
- **Lader:** `earthx/catalog/table_recipes.py`, rein: nur `entry_files.read_yaml` und die Standardbibliothek, kein
  `psycopg`. Damit darf `processing` ihn importieren, ohne den Vertrag `no-database-in-worker-core` zu brechen. Ein Test
  hält das fest.
- **Streng wie die anderen Dateien der Registry** (`EntryFileError` mit der Stelle):
  - unbekannte Felder und Bausteine, falsche Typen;
  - `name` aus `[a-z0-9-]{3,48}`, einmalig; `revision` eine ganze Zahl ab 1;
  - `country` aus den Ländern mit Grenzsatz in `boundaries.yaml`;
  - `print` nach der Grammatik `v1`, höchstens 4 096 Zeichen, sein Land gleich `country`;
  - ein Abdruck nur einmal je Land;
  - Spalten bis 499, Bereiche wohlgeformt, `areas` nicht zugleich Wertspalte, `keep` höchstens 3;
  - Texte höchstens 80 Zeichen, ohne Adresse (`://`, `www.`);
  - `note` höchstens 200 Zeichen.
- **`catalog-load`** liest die Datei im Schritt „read files“ wie `boundaries.yaml`. Ein Fehler hält den Lauf an, bevor
  etwas in die Datenbank geht. Danach fordert er Importe neu an (§6, F5).
- **Tests mit synthetischen Dateien** (`backend/tests/fixtures/tables/recipes/`):
  - je Baustein eine Fixture, die ohne Rezept mit ihrem Layout-Code scheitert und mit Rezept besteht;
  - je Rezept aus PR 2 eine Fixture mit genau seinem Abdruck, die Werte erfunden;
  - Abdruck: neue Zeilen, ein neues Jahr als Spalte, im Kopf und als Zeile, ein neues Blatt ändern ihn nicht; eine neue
    Messgröße ändert ihn;
  - Fehler: ein Rezept für einen anderen Abdruck greift nicht; ein falsches Rezept (Spalte, Zeile, `keep`, `transpose`)
    endet mit Ablehnung und nie mit `passed`; eine Tabelle, die ohne Rezept besteht, bleibt unverändert, auch wenn ein
    Rezept auf ihren Abdruck passt;
  - zweckfremd: Formel im Kopf, Adresse im Text, 10 000 Spalten, Abdruck über 4 096 Zeichen, ein Rezept mit unbekanntem
    Baustein oder mit `python:` oder `!!python` im YAML (der Lader liest sicher und lehnt ab);
  - Lader: jede Regel oben mit einem Fehlerfall.

---

## 6. Speicher des Abdrucks und neue Anfrage (F4, F5)

### 6.1 Migration `066` (F4)

**Vorschlag:** zwei Spalten in `earthx_table_import`, additiv:

- `layout_print text CHECK (length(layout_print) BETWEEN 1 AND 4096)`: der Abdruck des Rasters, das den Code gemeldet
  hat (bei XLSX das Blatt aus `sheet:<i>`), nur bei einem Layout-Code;
- `recipe text CHECK (recipe ~ '^[a-z0-9-]{3,48}@[0-9]{1,4}$')`: das Rezept, das versucht wurde oder bestand.

`_RESET` in `catalog/table_imports.py` setzt beide zurück; `down/066_table_print.sql` ist der Weg zurück.

**Warum eine Migration:**

- Der Export gruppiert alle gescheiterten Dateien aus der Datenbank und holt je Gruppe **eine** Beispieldatei. Ohne
  Spalte müsste er jede gescheiterte Datei bei jedem Export neu holen.
- Die neue Anfrage nach einem Rezept (§6.2) trifft nur die Dateien seines Abdrucks.
- Punkt 4 des Auftrags folgt von selbst: Ein neuer Import nach einer Layoutänderung schreibt einen neuen Abdruck, und die
  Datei steht im nächsten Export in einer neuen Gruppe.

**Gegenvorschlag ohne Migration:** Der Abdruck steht nur in `result.json`. Der Export holt jede gescheiterte Datei neu,
höchstens 300 je Lauf. Nach jeder Änderung der Rezepte fordert `catalog-load` alle Layout-Fehler neu an. Das sind
viele Anfragen an die Quellen bei jedem Lauf, und die Zahlen gelten nur für die Stichprobe.

### 6.2 Neue Anfrage (F5)

**Vorschlag:** `catalog-load` fordert in derselben Transaktion neu an (`status = 'queued'`, `attempts = 0`), wenn:

- ein Layout-Fehler noch keinen Abdruck hat (`layout_print IS NULL`); das gilt einmal für die Fehler von vor PR 1;
- oder sein Abdruck im Katalog steht und `recipe` nicht dessen `name@revision` ist.

Die Ausgabe nennt die Zahl („table imports requested again for recipes: n“).

**F5 mit Bedingung (Otto, 23.12.2026):** `catalog-load` legt nur Aufträge an und ruft selbst nichts ab, höchstens 500 je
Lauf. Der Rest kommt beim nächsten Lauf und steht gezählt in der Ausgabe („… left for the next run: n“). Der Worker holt die Dateien mit Takt,
Plätzen, `robots.txt` und Crawl-delay wie jeden Import. Fassung und Adresse bleiben; eine nicht mehr erreichbare Datei
endet mit ihrem Abruf-Code.

**Gegenvorschlag:** Der Schritt `harvest-display` fordert neu an, nur für Einträge seines Laufs. Das ist näher an der
heutigen Stelle (`request_table_import`), wirkt aber erst mit dem nächsten Harvest und nur für die Einträge, die er
anfasst.

---

## 7. Export: Block `a28-export` (PR 1, F6)

### 7.1 Ablauf

1. **Vorher, von Hand:** `docker compose stop worker`.
   - Der Block darf den Worker selbst nicht anhalten (`docs/lokale-pruefung.md`: kein `stop` im Block).
   - Er prüft mit `docker compose ps --status running --services`, dass `worker` nicht läuft, und bricht sonst ab.
   - Grund: Der Export holt Dateien über `LocalTurns`. Ein laufender Worker hielte zugleich die Plätze derselben Hosts,
     und ein Host bekäme zwei Anfragen auf einmal (§17.14 in A21).
   - Danach, von Hand: `docker compose start worker`.
2. `docker compose run --rm --no-deps worker python -m earthx.jobs.table_recipe_export --out /run/out` liest
   `earthx_table_import` über eine Verbindung nur zum Lesen:
   - alle Zeilen mit einem Layout-Code (F10), ihren Abdruck, Code, Details, Format, Host und Rezept;
   - Gruppen nach Land und Abdruck, sortiert nach Anzahl der Dateien, dann Code, dann Abdruck.
3. Für die 25 größten Gruppen holt er **eine** Beispieldatei über `gateway`, wie `a21-probe` Stufe 2:
   - je in einem Kind (B9) mit Zeitlimit;
   - Takt aus `hosts.yaml`, `robots.txt`, Crawl-delay bis 30 s, ein Host nach dem anderen;
   - scheitert der Abruf, nimmt er die nächste Datei der Gruppe, höchstens drei;
   - ganzer Lauf höchstens 20 min; was danach käme, steht ohne Auszug da.
4. Er schreibt nichts in Postgres oder den Objektspeicher. Die Dateien liegen in einem temporären Ordner, der nach jeder
   Datei gelöscht wird.

### 7.2 Ausgabe

Eine Datei: `$out\a28-export.txt`, **höchstens 200 KB**. Wird es mehr, endet die Datei an einer Gruppengrenze, und die
letzte Zeile sagt es. Inhalt:

1. **Summen:** Layout-Fehler je Code, mit und ohne Abdruck, mit Rezept versucht, Zahl der Gruppen und Anteil der 25
   größten an allen Layout-Fehlern.
2. **Gruppen mit Rezept, die trotzdem scheitern:** Rezept (`name@revision`), Anzahl, `recipe_failed`-Codes.
3. **Die 25 größten Gruppen**, je:
   - Nummer im Lauf (1, 2, 3 …; keine stabile Kennung), Anzahl der Dateien, Codes mit Details (`cause:label-values-4`
     ×30), Formate, die drei häufigsten Hosts mit Anzahl;
   - der Abdruck, wörtlich (§2);
   - der **Auszug** der Beispieldatei:
     - Vorspann nur als Zahl der Zeilen, kein Text;
     - Kopf ganz, dann die ersten 6 und die letzten 3 Zeilen des Rumpfs, mit der Zeilennummer;
     - die ersten 12 und die letzten 2 Spalten, dazwischen `…`;
     - jede Zelle höchstens 32 Zeichen;
     - Fuß nur als Zahl der Zeilen;
     - bei XLSX nur das Blatt der Gruppe, mit seiner Nummer und der Zahl der Blätter.
4. **Die nächsten 150 Gruppen**, je eine Zeile: Nummer, Anzahl, Codes, Format, Abdruck auf 160 Zeichen gekürzt.
5. **Rest:** nur Zahl der Gruppen und Dateien.

### 7.3 Was nie in der Ausgabe steht

- Öffentliche Zellwerte ja (Auftrag); das schließt Gebietsnamen und Zahlen im Rumpf ein.
- **Nie:** Adressen, IDs von Einträgen, Titel, Hashes, Cookies, Kopfzeilen von HTTP.
- **Ersetzt in jeder Zelle:**
  - Adressen (`http…`, `www.…`) durch `[Link]`;
  - E-Mail-Adressen durch `[Mail]`;
  - Folgen aus 16 oder mehr Hexzeichen und UUIDs durch `[Code]`;
  - Tabellencodes der Ämter (`12411-0015`, `#####-####`) durch `[Code]`.
- Tests prüfen jede dieser Ersetzungen und dass die Ausgabe nie den Wert von `source` oder `dataset_id` enthält.

### 7.4 Block

Der Block kommt mit PR 1 in diesen Plan. Er folgt `docs/lokale-pruefung.md`:

- nur `docker compose run --rm --no-deps`;
- kein `catalog-load`, keine Migration;
- `$LASTEXITCODE` nach jedem Befehl;
- PowerShell 5.1.

Er läuft gegen `main`, nachdem PR 1 gemergt ist und `catalog-load` Migration `066` angewandt hat: Ein Block darf keine
Migration des Branches anwenden. Der Aufruf mit der Nummer von PR 1 steht dann hier.

**Reihenfolge für Otto nach dem Merge von PR 1:**

1. Instanz wie gewohnt aktualisieren. `catalog-load` wendet `066` an und fordert die Layout-Fehler ohne Abdruck neu an
   (§6.2).
2. Den Worker laufen lassen, bis die Warteschlange der Tabellen leer ist.
3. `docker compose stop worker`.
4. `a28-export` starten und `a28-export.txt` hochladen.
5. `docker compose start worker`.

Der Export zeigt nur, was schon importiert wurde. Je mehr Tabellen der Harvest angefordert hat, desto aussagekräftiger
sind die Gruppen. Wie viele das sind, entscheidet dieser Plan nicht.

---

## 8. Zuwachs messen: Block `a28-rezepte` (PR 2, F7)

**Vorschlag: ein Trockenlauf auf denselben Dateien, vor dem Merge von PR 2.**

- **Vorher, von Hand:** `docker compose stop worker` wie in §7.1; danach `docker compose start worker`.
- Für jede Gruppe, deren Abdruck im Katalog des Branches ein Rezept hat, nimmt der Block bis zu 20 Dateien der Gruppe aus
  `earthx_table_import`, höchstens 200 Dateien und 30 min.
- Jede Datei wird einmal geholt, Takt und `robots.txt` wie in §7.1.
- Im Kind liest er jede Datei zweimal, in einem temporären Ordner: ohne Rezept (Kontrolle: derselbe Code wie in der
  Datenbank?) und mit Rezept. Danach Abgleich und Prüfung §8.4.
- Er schreibt nichts in Postgres oder den Objektspeicher.

**Ausgabe** `$out\a28-rezepte.txt`, höchstens 100 KB, ohne Adresse, ID oder Hash:

- je Rezept: Dateien versucht, bestanden mit Rezept, weiter abgelehnt je Code und `step`, Kontrolle ohne Rezept abweichend;
- je Rezept eine bestandene Datei zur Sichtprüfung: Ebene, Treffer von Zeilen, bis zu 5 Namen der Messgrößen (öffentlich),
  erster und letzter Zeitpunkt;
- Summe vorher und nachher:
  - Layout-Fehler in der Datenbank (vorher);
  - davon in Gruppen mit Rezept;
  - davon in der Stichprobe bestanden (nachher);
  - hochgerechnet auf die Gruppen, als Anteil der Stichprobe, ausdrücklich als Schätzung.

**Nach dem Merge:** `catalog-load` fordert die Dateien der Rezepte neu an (§6.2). Der nächste `a28-export` zeigt die
echten Zahlen: Gelöste Gruppen verschwinden, gescheiterte Rezepte stehen in Abschnitt 2.

**Gegenvorschlag:** Nur echte Importe nach dem Merge zählen (wie `a21-import`). Das misst den echten Weg, aber erst,
nachdem die Rezepte auf `main` sind.

---

## 9. Schnitt in PRs (F8)

**PR 1: Fingerabdruck, Speicher, Export** (Branch von `main`):

- `processing/table_print.py`: Abdruck `v1` (§2), rein, mit Tests;
- Kern: Abdruck bei Layout-Codes in `result.json`; Hülle: Spalten aus Migration `066`;
- `catalog/table_recipes.py` mit dem strengen Lader und `backend/catalog/table_recipes.yaml` leer; `catalog-load` prüft
  die Datei und fordert Layout-Fehler ohne Abdruck neu an;
- `jobs/table_recipe_export.py` und Block `a28-export`;
- Nachtrag in A21 §17 (Verweis auf A28), Log-Zeile.
- Größe [A]: rund 700 bis 900 Zeilen ohne Tests und Doku.

**PR 2: Bausteine, Rezepte, Messung** (zweiter Branch von `main`, nach dem Export):

- `processing/table_recipes.py`: die neun Bausteine (§3) als Schritte vor `_build`, mit ihren Prüfungen;
- Rückfall im Kern (§4), Details `recipe` und `recipe_failed`;
- `catalog-load` fordert nach neuem oder geändertem Rezept neu an (§6.2);
- Rezepte aus dem Export, je mit synthetischer Fixture;
- Block `a28-rezepte`;
- Größe [A]: rund 900 bis 1 200 Zeilen ohne Rezepte, Tests und Doku.

**Beide PRs liegen über dem Richtwert von 400 Zeilen.** Weil es höchstens zwei PRs gibt, steht die Abweichung im PR. Die
Commits bleiben thematisch getrennt: Abdruck, Migration und Hülle, Lader, Export, Block; dann Bausteine, Rückfall, neue
Anfrage, Rezepte, Block.

**Migration:** nur in PR 1, `066`. Direkt vor dem Merge wird die Nummer gegen `main` geprüft; ist sie vergeben, kommt die
nächste freie. PR 2 braucht keine.

**Gegenvorschlag:** alles in PR 1 und PR 2 nur für die Rezepte. Dann würden die Bausteine gebaut, bevor ein Export
zeigt, welche Gruppen es gibt.

---

## 10. Welche Codes als Layout gelten (F10)

**Vorschlag:** `no_region_key`, `layout_unknown`, `key_breakdown`, `extra_dimension`, `key_duplicate`, `too_few_areas`,
`keys_unmatched`.

- `keys_unmatched` ist dabei, weil Gebiete in Spalten so enden.
  - Gruppen, die keine Layoutfrage sind (eigene Kennungen einer Region, §17.12 A2), erscheinen im Export.
  - Claude schreibt für sie kein Rezept und nennt sie im Bericht.
- Nicht dabei, weil ein anderes Lesen nichts ändert:
  - `level_resting`, `stand_missing`, `stand_unclear`, `no_boundaries`, `names_ambiguous`;
  - `values_sparse`, `values_constant`, `sample_differs`, `no_extent`, `outside_extent`;
  - alle Codes des Abrufs, der Kodierung und der Grenzen.
- Die Liste steht an einer Stelle (`processing/table_print.py`, `LAYOUT_CODES`) und wird in Kern, Hülle, `catalog-load`
  und Export gleich verwendet; ein Test hält das fest.

---

## 11. Fragen an Otto

**F1, Fingerabdruck und seine Form im Katalog (§2):**
1. Lesbarer Text nach §2.1 (Format, Trennzeichen, GENESIS-Rahmen, Blattname, normalisierter Kopf, Zellarten im Rumpf),
   wörtlich im Katalog, kein Hash. **(Empfehlung)**
2. SHA-256 dieses Texts im Katalog, der Text als Kommentar daneben. Claude rechnet den Hash mit einem Werkzeug im Repo
   aus der Ausgabe aus.
3. Nur Struktur ohne Kopfwörter (Zellarten, Zahl der Kopfzeilen). Das ist kürzer, aber verschiedene Layouts teilen sich
   dann eher einen Abdruck.

**F2, Kopfwörter echter Dateien in Katalog und Fixtures:** Ein Abdruck enthält öffentliche Kopfwörter (`insgesamt`,
`bevolkerung`, Ländernamen); eine Fixture mit demselben Abdruck braucht sie auch.
1. Erlaubt, nur Kopfwörter, kein Vorspann, kein Titel. Werte und Gebiete der Fixtures sind erfunden, außer den Namen
   von Ländern und Kantonen, die für den Abgleich nötig sind (wie in den Fixtures von A21b). **(Empfehlung)**
2. Nur für Gruppen, deren Herausgeber eine Lizenz der Klassen K1/K2 in `terms.yaml` hat.
3. Nicht erlaubt; dann bleibt nur F1 = 3.

**F3, Bausteine und wann sie greifen (§3, §4):**
1. Die neun Bausteine aus §3.2 mit den Grenzen aus §3.4. Ein Rezept nur als Rückfall nach einem Layout-Code.
   **(Empfehlung)**
2. Dieselben Bausteine, aber das Rezept gilt vor dem Leser, wenn der Abdruck passt.
3. Weniger Bausteine: ohne `sections` und `fill_down` (die riskantesten, §3.3). Sie kämen erst, wenn der Export sie
   verlangt.

**F4, Speicher des Abdrucks (§6.1):**
1. Migration `066` mit `layout_print` und `recipe` in `earthx_table_import`. **(Empfehlung)**
2. Keine Migration. Der Export holt jede gescheiterte Datei neu (höchstens 300 je Lauf).

**F5, neue Anfrage nach neuen Rezepten (§6.2):**
1. `catalog-load` fordert neu an: einmal die Layout-Fehler ohne Abdruck, danach die Dateien eines neuen oder geänderten
   Rezepts. **(Empfehlung)**
2. Der Schritt `harvest-display` fordert neu an, nur für die Einträge seines Laufs.

**F6, Export-Block (§7):**
1. Wie §7: eine Datei von höchstens 200 KB; 25 Gruppen mit Auszug, 150 als Zeile, sortiert nach Gruppengröße. Eine
   Beispieldatei je Gruppe, Vorspann und Fuß nur als Zahl, Adressen, Kennungen und Codes ersetzt. Den Worker hält Otto
   vorher von Hand an; der Block prüft das und bricht sonst ab. **(Empfehlung)**
2. Wie 1, aber größer: 50 Gruppen mit Auszug, höchstens 400 KB.
3. Wie 1, aber der Vorspann als Text, mit denselben Ersetzungen. Das wäre hilfreich, wenn Zeitpunkte nur im Vorspann
   stehen.

**F7, Zuwachs messen (§8):**
1. Trockenlauf `a28-rezepte` vor dem Merge von PR 2, je Rezept bis zu 20 Dateien und höchstens 200 insgesamt, ohne zu
   schreiben. Nach dem Merge zeigt der nächste `a28-export` die echten Zahlen. **(Empfehlung)**
2. Nur echte Importe nach dem Merge.
3. Beides, dazu ein Block mit echten Importen auf Ottos Instanz wie `a21-import`, vor dem Merge.

**F8, Schnitt (§9):**
1. PR 1: Abdruck, Migration, Lader, Export. PR 2: Bausteine, Rezepte, Messung. Beide über 400 Zeilen. **(Empfehlung)**
2. PR 1 mit allem außer den Rezepten, PR 2 nur Rezepte und Messung.

**F9, spätere Rezepte und Ablage der Entscheidung:**
1. Spätere Rezept-PRs sind Stufe B, immer mit einem Lauf von `a28-rezepte`, gemergt von Otto. Die Regel „Rezepte sind
   eine Entscheidung in Git“ kommt als Nachtrag zu `KLAERUNGEN.md` B13 (wie `boundaries.yaml`). Ein eigenes ADR gibt es
   nicht, weil sich keine Modulgrenze und kein Weg nach außen ändert. **(Empfehlung)**
2. Wie 1, aber mit einem ADR-Entwurf `0044-leserezepte.md`.
3. Spätere Rezept-PRs sind Stufe A mit Bericht, sobald ein Lauf von `a28-rezepte` keine abweichende Kontrolle zeigt.

**F10, Layout-Codes (§10):**
1. Die sieben Codes aus §10, mit `keys_unmatched`. **(Empfehlung)**
2. Ohne `keys_unmatched`. Gebiete in Spalten kämen dann erst mit einer Regel im Leser in den Export.

### 11.1 Antworten (Otto, 23.12.2026)

| | Antwort | Festlegung |
|---|---|---|
| F1 | 1 | Fingerabdruck als lesbarer Text nach §2.1 im Katalog, kein Hash |
| F2 | 1 | Kopfwörter erlaubt, kein Vorspann, kein Titel; Werte und Gebiete der Fixtures erfunden, außer Namen von Ländern und Kantonen |
| F3 | 1 | neun Bausteine nach §3.2 mit den Grenzen aus §3.4; Rezept nur als Rückfall nach einem Layout-Code |
| F4 | 1, mit Bedingung | Migration `066`; die Nummer wird direkt vor dem Merge gegen `main` geprüft (`065` ist für [#608](https://github.com/oscipal/earthX/pull/608) belegt) |
| F5 | 1, mit Bedingung | `catalog-load` legt nur Aufträge an und ruft selbst nichts ab, höchstens 500 je Lauf; der Rest kommt beim nächsten Lauf und wird gezählt. Die Abstände hält wie immer der Worker über `gateway`. Ein Test sichert das ab |
| F6 | 1, mit Bedingung | Den Worker hält Otto von Hand an, der Block prüft das und bricht sonst ab. Der Aufruf `docker compose stop worker` steht im Text des Blocks, und die Ausgabe endet mit „worker wieder starten: docker compose start worker“ |
| F7 | 1 | Trockenlauf `a28-rezepte` vor dem Merge von PR 2 |
| F8 | 1 | PR 1: Abdruck, Migration, Lader, Export; PR 2: Bausteine, Rezepte, Messung |
| F9 | 1 | spätere Rezept-PRs Stufe B mit einem Lauf von `a28-rezepte`; Nachtrag zu `KLAERUNGEN.md` B13, kein ADR |
| F10 | 1 | die sieben Codes aus §10, mit `keys_unmatched` |

**Dazu (Otto, 23.12.2026):** Die Operatoren von Auto-Tables belegt PR 2 am Text des Papiers oder des Benchmarks, nicht
aus der Erinnerung (§3.1, §14).

---

## 12. Fest für den Bau

- Modulgrenzen laut `architekturplan.md` 3.1; der Lader in `catalog` zieht kein `psycopg`.
- Ausgehende Anfragen nur über `gateway`, mit Takt, Plätzen, `robots.txt` und Crawl-delay bis 30 s.
- Worker-Kern zustandslos, ohne Datenbank und Objektspeicher (B9).
- `decomp.py` bleibt unberührt.
- Keine Secrets; keine realen Quellen aus der Sitzung (`adr/0002`); Fixtures synthetisch.
- Lizenzen stuft Otto ein. Ein Rezept ändert an der Freigabe nichts: Eine bestandene Tabelle geht wie bisher durch R-G
  und die Freigabe nach `adr/0033` (A21 F41).
- `CLAUDE.md`, `.github/`, `.claude/`, `CODEOWNERS` bleiben unberührt; nur `claude/`-Branches, kein Force-Push.

---

## 13. Risiken und Grenzen [A]

- **Wenig Daten am Anfang:** Auf Ottos Instanz sind bisher nur die Tabellen der Prüfläufe importiert. Der erste Export
  ist nur so gut wie die Zahl der Importe davor (§7.4).
- **Viele kleine Gruppen:** Ist der Abdruck zu genau, hat jede Datei ihre eigene Gruppe, und Rezepte lohnen sich nicht.
  Der erste Export zeigt das mit dem Anteil der 25 größten Gruppen. Liegt er unter etwa 30 %, kommt eine Frage zur
  Vergröberung von `v1` vor PR 2.
- **Falsche, aber beschriftete Wahl** einer Messgröße (§3.3). Dagegen hilft die Sichtprüfung in `a28-rezepte`.
- **Pflege:** Ein Rezept, dessen Abdruck nicht mehr vorkommt, schadet nicht. Der Export könnte solche Rezepte später
  melden; das ist nicht Teil von A28.

---

## 14. Quellen

- P. Li, Y. He, C. Yan, Y. Wang, S. Chaudhuri: *Auto-Tables: Synthesizing Multi-Step Transformations to Relationalize
  Tables without Using Examples.* PVLDB 16 (2023) [S]: [arXiv 2307.14565](https://arxiv.org/abs/2307.14565v2),
  [Microsoft Research](https://www.microsoft.com/en-us/research/publication/auto-tables-synthesizing-multi-step-transformations-to-relationalize-tables-without-using-examples/),
  [Benchmark](https://github.com/LiPengCS/Auto-Tables-benchmark). Bestätigt: 8 Operatoren, darunter stack,
  wide-to-long, transpose, pivot; Benchmark mit 244 Tabellen. Die übrigen Namen prüft PR 2 am Text.

---

## 15. Umsetzung PR 1 (23.12.2026)

PR 1 liegt im selben Draft-PR wie der Plan ([#610](https://github.com/oscipal/earthX/pull/610)), auf dem Branch der
Sitzung; ein eigener Branch für PR 1 hätte den Plan ein zweites Mal geführt.

### 15.1 Was gebaut ist

| Teil | Datei | Plan |
|---|---|---|
| Abdruck `v1`, Raster und Teile einer Datei | `backend/earthx/processing/table_print.py` | §2 |
| Abdruck im Kern: `result.json` bei einer Ablehnung der Zuordnung, `layout-print.txt` neben dem Code bei einer des Lesers; XLSX nennt das gelesene Blatt | `processing/table_import.py`, `table_xlsx.py`, `table_layout.py` | §2, §6.1 |
| Migration `066_table_print` (`layout_print`, `recipe`), Hülle speichert und übernimmt beim Zwilling | `catalog/migrations/066_table_print.sql`, `jobs/table_import.py`, `jobs/table_imports.py` | §6.1, F4 |
| strenger Lader der Rezepte, Datei leer | `catalog/table_recipes.py`, `backend/catalog/table_recipes.yaml` | §3.2, §5 |
| neue Anfrage durch `catalog-load`, höchstens 500 je Lauf | `catalog/table_imports.py` (`request_for_recipes`), `catalog/load.py` | §6.2, F5 |
| Export mit Auszug, Kind über `gateway` | `jobs/table_recipe_export.py`, `jobs/table_excerpt_child.py`, `processing/table_excerpt.py` | §7, F6 |
| Rezeptdatei im Image; `runner` darf `catalog.table_recipes` nicht importieren (Vertrag verschärft, nicht gelockert) | `backend/Dockerfile`, `.importlinter` | §5, §12 |

Tests, alle synthetisch:

- `tests/earthx/processing/test_table_print.py`: Stabilität gegen neue Zeilen, Gebiete und Jahre, neue Messgröße,
  Zellform, GENESIS, Blatt, PX und JSON-stat, `too_long`, Kern;
- `tests/earthx/processing/test_table_excerpt.py`: alle Masken, Vorspann und Fuß nur gezählt, Zeilen und Spalten;
- `tests/catalog/test_table_recipes.py`: jeder Fehlerfall des Laders mit Ort, YAML-Tags und Anker;
- `tests/integration/test_table_recipe_requests.py`: Grenze 500 mit Zähler, älteste zuerst, Menge der
  Tabellen-Warteschlange (D2), ein Rezept vor PR 2 abgelehnt (D1), `catalog-load` ohne eigene Verbindung ins Netz (Sockets gesperrt);
- `tests/earthx/jobs/test_table_recipe_export.py`: Gruppen, Größengrenze mit Schnitt an der Gruppe, nie `source` oder
  `dataset_id` in der Ausgabe, drei Versuche je Gruppe, Takt aus `hosts.yaml`, Kind mit Crawl-delay bis 30 s;
- `tests/earthx/jobs/test_table_import.py`: Abdruck in der Hülle, Zwilling, falsche Größe.

### 15.2 Abweichungen vom Plan

1. **Formatnamen** statt `csv;`, `csv,` …: `csv-semicolon`, `csv-comma`, `csv-tab`, `csv-pipe`. Ein Tab oder `;` im
   YAML eines Rezepts wäre fehleranfällig.
2. **Folgen einmal** statt `+`: Gleiche Zellen oder Arten in Folge stehen einmal da. Ein Jahr mehr als Spalte ändert so
   nichts, auch nicht von einer Spalte zu zwei.
3. **Kein `k` im Rumpf:** Ein Schlüssel ohne Namen ist `n`. Ob `123` ein Schlüssel oder eine Anzahl ist, hängt an seiner
   Länge, und neue Zeilen hätten den Abdruck gekippt. Eine bloße Jahreszahl ist ebenfalls `n`, beginnt aber keinen
   Rumpf: Eine Zeile mit Jahren ist Kopf.
4. **Zu lang und PX/JSON-stat:** Statt ohne Abdruck stehen sie mit der ersten Zeile da (`v1 DE csv-comma` und
   `too_long`, `v1 DE px`). So bleibt `layout_print IS NULL` ein Zeichen für „vor Migration 066“, und `catalog-load`
   fordert keine Datei bei jedem Lauf neu an. Der Lader nimmt solche Abdrücke in kein Rezept.
5. **Neue Anfrage für die Menge der Tabellen-Warteschlange** (D2, Otto 23.12.2026), die älteste zuerst. Eingeschlossen
   sind veröffentlichte Einträge und `not_geodata` der Statistikämter aus `statistics_publishers`, deren Titel eine Ebene
   mit gebautem Grenzsatz im Land der Quelle nennt. Die Regel ist dieselbe wie in der Warteschlange
   (`TableScope.stop`). Die Grenze von 500 zählt nur diese Einträge. Die erste Fassung nahm nur veröffentlichte
   Einträge. Einen Grund dafür gab es nicht: Für A21c liegen die meisten Tabellen in `not_geodata` (2 274 gegen 96).
6. **Kein Zwilling ohne Abdruck:** Ein Layout-Fehler von vor 066 wird nicht übernommen, sonst fehlte der Abdruck auch der
   zweiten Datei. PR 2 muss dazu beim Zwilling auch die Revision des Rezepts vergleichen.
7. **Die Layout-Codes** stehen in `catalog/table_recipes.py`; `jobs` darf `catalog` nicht importieren und hält eine
   Kopie, die ein Test gleich hält.
8. **Der Lader prüft schon alle Bausteine** aus §3.2 und §5, nicht nur Name und Abdruck. Ausgeführt werden sie erst mit
   PR 2.
9. **Der Hinweis zum Anhalten** steht im Block als Kommentar. Die Vorprüfung von `scripts/local-check.ps1` lehnt jede
   Zeile außerhalb eines Kommentars ab, in der `compose` und `stop` stehen, auch in einem Text.

10. **Nach dem Review des Diffs:** Steuerzeichen in einer Kopfzelle werden Leerzeichen (Postgres speichert kein NUL),
    eine gekürzte Zelle endet ohne Leerzeichen (sonst passte der Abgleich in `catalog-load` nicht), der Rumpf endet
    auch ohne GENESIS-Rahmen an seiner letzten Zeile mit einem Wert (Fußnoten ändern den Abdruck nicht), und der Export
    wählt das Blatt nach dem Namen im Abdruck, weil eine Ablehnung der Zuordnung kein `sheet:<i>` in den Details hat.
    Von einer Mappe bleibt nur das gesuchte Blatt im Speicher. Bricht ein Kind nach erteiltem Turn ab, ohne den Abruf
    abzurechnen (Zeitlimit), wartet der nächste Abruf beim selben Host trotzdem den Abstand ab (`LocalTurns.close`,
    gilt auch für `a21-probe`).

**Grenzen von PR 1:**

- **Vor PR 2 lehnt der Lader jedes Rezept ab** (D1, Otto 23.12.2026). Dafür steht `RECIPES_APPLIED = False` in
  `catalog/table_recipes.py`. `catalog-load` endet dann mit „table_recipes.yaml: holds n recipe(s), but recipes apply
  from A28 PR 2 on; until then the file is 'recipes: []'“, nachdem jedes Rezept geprüft ist. Grund: Der Kern schreibt
  das versuchte Rezept erst ab PR 2, und `catalog-load` forderte sonst bei jedem Lauf dieselben Importe an.
- **Für PR 2 (D1):** `RECIPES_APPLIED` wird `True`. Der Kern schreibt `recipe` bei jedem Versuch, auch bei einer
  Ablehnung, denn `finish_failed` setzt es heute auf NULL. Ein versuchtes, unverändertes Rezept fordert dann nichts
  mehr an, weil `recipe` gleich `name@revision` ist (`_LAYOUT_DUE`, Test „t-tried“). Erst eine neue Revision fordert
  wieder an. Der Zwilling vergleicht ebenfalls die Revision (Nr. 6).
- Eine neu angeforderte Ablehnung bekommt ein neues `requested_at`. Eine neue Fassung derselben Tabelle wartet danach
  wie bei jeder Anfrage `MIN_DAYS_BETWEEN_VERSIONS`.

### 15.3 Block `a28-export`

Läuft gegen `main`, nachdem PR 1 gemergt ist und `catalog-load` die Migration `066` angewandt hat (§7.4). Davor:

1. Instanz wie gewohnt aktualisieren; `catalog-load` meldet „table imports requested again for recipes: n, left for
   the next run: m“. Ist `m` größer als 0, kommt der Rest beim nächsten `catalog-load`.
2. Den Worker laufen lassen, bis die Warteschlange der Tabellen leer ist.
3. Von Hand: `docker compose stop worker`.
4. `git switch main`, dann den Block starten:
   `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 610 -Name a28-export`
5. `a28-export.txt` aus dem Ausgabeordner hochladen (höchstens 200 KB).
6. Von Hand: `docker compose start worker`. Die letzte Zeile der Ausgabe sagt es auch.

<!-- local-check:a28-export -->
```powershell
# Vorher von Hand: docker compose stop worker   (danach: docker compose start worker)
$ErrorActionPreference = 'Continue'
foreach ($name in @('a28-export.txt', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$running = docker compose ps --status running --services
if ($LASTEXITCODE -ne 0) { throw 'docker compose ps endete mit einem Fehler' }
if (@($running) -contains 'worker') { throw 'Der worker laeuft noch: erst von Hand anhalten (Befehl in der ersten Zeile des Blocks), dann neu starten.' }
Write-Host 'a28-export: Layout-Fehler nach Abdruck gruppieren, fuer die 25 groessten je eine Beispieldatei; hoechstens 20 min ...'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run/out" worker python -m earthx.jobs.table_recipe_export --out /run/out 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object { "$_" }
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "a28-export endete mit Exit-Code $code" }
$file = Join-Path $out 'a28-export.txt'
if (-not (Test-Path -LiteralPath $file) -or (Get-Item -LiteralPath $file).Length -eq 0) { throw 'a28-export.txt fehlt oder ist leer' }
if ((Get-Item -LiteralPath $file).Length -gt 204800) { throw 'a28-export.txt ist groesser als 200 KB' }
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

### 15.4 Prüfung vor dem Merge

- Die Nummer `066` gegen `main` prüfen; ist sie vergeben, kommt die nächste freie, mit Datei, `down/`, README und
  `test_migrations.py`. Stand 23.12.2026 nach dem Merge von `main`: `065` kam mit
  [#608](https://github.com/oscipal/earthX/pull/608) auf `main`, `066` ist frei.
- Größe: über dem Richtwert von 400 Zeilen, wie in §9 angekündigt; die Commits sind nach Teilen getrennt.
