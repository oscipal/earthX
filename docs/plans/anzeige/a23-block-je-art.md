# A23 — Ein Anzeige-Block je Art

- **Aufgabe:** Text-Auftrag von Otto vom 17.12.2026 (Stufe B, ein PR). Entscheidung Otto, 17.12.2026, A4b F12 = 2: Ein
  Eintrag mit einem WMS-Block und einem WFS bekommt einen zweiten Block für den Vektor; der WMS-Block bleibt erhalten
  (WMS ist per A20 aus der Oberfläche genommen, die Daten bleiben). Dieses Dokument hält nur fest, was gebaut ist, die
  offenen Fragen und den Prüflauf; es ist kein Plan vor dem Bau.
- **Antworten Otto, 17.12.2026:** F4 = 1 (057 nur additiv, alter Schlüssel bleibt, alte Images laufen weiter; Migration A23b
  als eigener PR, siehe §6); F1 bis F3 nach Empfehlung. Prüflauf `a23-bloecke`: Otto startet ihn nach dem Harvest am
  Abend des 17.12.2026. Merge-Reihenfolge: #563, #564, A21a, dann dieser PR; die Migrationsnummer wird direkt vor dem
  Merge an den Stand von `main` angepasst (§7).
- **Nummer:** A23, vorgegeben im Auftrag. Steht in PR-Titel und Log-Zeile. Die Folgemigration **A23b** (Migration 058, §6)
  ist gebaut; §1 bis §5 beschreiben den Stand danach, die Abschnitte zu 057 allein sind Geschichte und so gekennzeichnet.
- **Grundlage:** `adr/0039` §16 bis §19, Plan A4b/A12c (`a4b-a12c-vektoren.md`, #513; Stand A4b PR 1 in #564, dort §10a und
  §13b, noch Entwurf), A20 (`show_wms`), A22 (#563, `listed_visible`, noch Entwurf).
- **Keine Quelle abgerufen.** Die Tests laufen auf erfundenen Zeilen unter `example.org`.

## 1. Was gebaut ist

**Schema (Migration 057, nur additiv, Rückweg `down/057_display_block_per_art.sql`; Migration 058, Schlüssel je Art, Rückweg
`down/058_display_keys_per_art.sql`).** Die Art eines Blocks (`art`: `map`, `vector`, `raster`, später `table`) folgt aus
seiner `kind` (`map_wms`, `map_wmts`, `map_ogcapi` sind drei Wege zu einem Bild und teilen die Art `map`). 057 legte in
`earthx_listed_display` die erzeugte Spalte `art` und in `earthx_display_check` die Spalte `art` an (für jede alte Prüfung
aus dem Block, sonst aus dem Profil), je mit einem eindeutigen Schlüssel `(dataset_id, art)` **neben** dem alten Schlüssel
`dataset_id`, dazu einen Trigger, der `art` einer Prüfung füllte, wo ein altes Image sie ohne `art` schrieb. So lief ein
Image von vor A23 auf dem neuen Schema weiter (Regel „Rückwärts lauffähig“), und die Läufe planten je Eintrag nur einen
Block (`keys_are_wide`).

058 (A23b, §6) ist der zweite Schritt: Der alte Schlüssel `dataset_id` und der Trigger sind weg, `(dataset_id, art)` ist
der Primärschlüssel beider Tabellen, und `earthx_display_raster` hat die Spalte `art` und hängt am Raster-Block. Ein
Eintrag hat höchstens einen Bild-Block, einen Vektor-Block und einen Raster-Block, je mit eigener Prüfung. Die
Warteschlange, `record_checks` und der Lauf arbeiten ohne Fallunterscheidung auf diesen Schlüsseln; `keys_are_wide` und
der Zweig für den schmalen Schlüssel sind entfernt. Die Importtabellen (`earthx_display_import`, `earthx_display_convert`)
bleiben, wie sie sind: Jede gehört einer Art.

**Leser** (jeder wählt den Block seiner Art):

| Leser | Stelle | Wahl |
|---|---|---|
| Kachel-, Legenden-, Info-Route | `map_image_route`, `servable_block(…, "map")` | der Bild-Block; ein Vektor-Block des Eintrags macht daraus keinen Treffer |
| Vektorkachel-Route | `vector_tile_route`, `servable_block(…, "vector")` | der Vektor-Block |
| Allowlist der Routen | `servable_hosts`, `display_hosts` | die Hosts aller dienbaren Blöcke |
| Bedingung der Suche | `servable_sql` | je Block-Zeile; bei `show_wms: false` zählt der WMS-Block nie |
| Collection Search mit `display` | `display_search` | ein Eintrag mit zwei gefragten Blöcken ist ein Treffer, `numberMatched` zählt Einträge; `earthx:display` nennt den Block der gefragten Art |
| Eintrag, Data catalogue | `display_store.listed_display` | ein Block: Daten vor Bild (Vektor, Raster, dann Bild), nur sichtbare, WMS nicht bei `show_wms: false`; in der Suche nur ein Block, den eine Kachel bedienen darf (Host nicht gesperrt) |
| Lizenz, Suchfläche je Block | `apply_display_licences`, `apply_search_extents` | je Block: eine Lizenz kann das Bild erlauben und den Vektor nicht (K5) |
| Planung | `discovery.display_queue` | je Eintrag und Art: Block, Prüfung und Wartezeit der Art; ein Bild-Block hält den Vektor nicht fern |
| Prüfung, Nachprüfung, Stapel, Freigabe | `display_checks` | Prüfung je `(Eintrag, Art)`; Rechecks, Freigabe, Widerruf und `changed` wirken nur auf den Block ihrer Art |
| Übernahme von Import und Konvertierung | `display_imports`, `display_converts`, `display_vector`, `display_raster` | nur die Prüfung der eigenen Art |

**Ein Lauf bearbeitet je Eintrag einen Block** (F1). Die Warteschlange nimmt je Eintrag die Art, die am längsten nicht
geprüft wurde (nie geprüft zuerst, dann die billigere; der andere Block steht unter `later` und kommt im nächsten Lauf,
ohne Notiz); `due_blocks` gibt je Eintrag den am längsten ungeprüften Block aus und übergeht dabei einen Block, den
`robots.txt` hält, wenn der andere des Eintrags gefragt werden darf. Sonst verhungerte die zweite Art hinter einer
gehaltenen oder schweigenden ersten. So bleiben die Läufe, die Freigabedateien (`(dataset_id, version)`) und der Bericht je Eintrag
eindeutig, und die Prüfung der beiden Blöcke wechselt sich Lauf für Lauf ab (Frage F1).

## 2. Was A4b PR 2 daraus erwartet

Der zweite Block entsteht seit A23b (Migration 058, §6): Die Läufe planen nach dem Merge und dem Neubau der Images den
Vektor auch zu Einträgen mit Bild-Block, A4b PR 2 kann sie füllen.

- **Der Rückfall der Warteschlange (A4b F2 = 1) entfällt.** F12 = 2 ersetzt ihn: Ein Eintrag mit endgültig gescheitertem
  WMS bekommt seinen Vektor, weil die Warteschlange den Vektor nicht mehr an das Bild bindet. Der Vektor-Dienst
  (`vector-service`, PR 1) wird für jeden Eintrag ohne Vektor-Block geplant, auch mit WMS-Block.
- Die Prüfung eines Dienst-Blocks (`record_checks`, `due_blocks`) hat die Art `vector` über das Profil; PR 1 braucht dafür
  keine Änderung außer den Zusammenführungen in `display_queue.py`, `display_run.py` und `display_checks.py`, die beide PRs
  anfassen (Konflikte beim zweiten Merge).
- Die Zahlen im Bericht (`with_block`) zählen jetzt Blöcke je Eintrag und Art, nicht Einträge.
- Bleibt für PR 2 wie im Plan: Höchstdauer (`service_max_age_days`), ein Dienst-Auftrag je Adresse und Lauf (F13), Zahlen
  im Bericht (F14), Nachtrag `adr/0039` §8.5 und §10.2.

## 3. Fragen an Otto: beantwortet am 17.12.2026

F1 bis F3 nach Empfehlung, F4 = 1.

**F1 — Ein Block je Eintrag und Lauf?** Von zwei Blöcken eines Eintrags läuft einer pro Lauf; der andere folgt im
nächsten (rund ein Tag später). **Entschieden: wie gebaut.** Die Alternative (beide im selben Lauf, Lauf, Stapel,
Freigabedatei und Bericht je `(Eintrag, Art)`, rund 400 Zeilen) bleibt eine eigene Aufgabe.

**F2 — Welcher Block steht in `earthx:display`, wenn zwei sichtbar sind?** Betrifft nur `show_wms: true`.
**Entschieden: Daten vor Bild** (Vektor, Raster, dann Bild). Die Suche mit `display` nennt den Block der gefragten Art,
damit „Add“ und „Show on map“ der Gruppe „WMS“ den WMS-Block meinen.

**F3 — Rückweg.** **Entschieden: von Hand, ein Block bleibt.** Das Skript `down/057` verliert nichts (Spalten, Schlüssel und
Trigger gehen, keine Zeile). Hat ein Eintrag nach A23b zwei Blöcke, behält der Rückweg von A23b den sichtbaren Block, der
kein WMS ist (sonst einen sichtbaren, sonst den ersten der Arten `map`, `raster`, `table`, `vector`) und löscht den
zweiten samt seiner Prüfung; die nächste Ernte baut ihn neu, die Dateien im Objektspeicher laufen nach 30 Tagen aus.

**F4 — Ausnahme von „Rückwärts lauffähig“ (Otto, 29.11.2026, A1-Plan F3 = 1).** **Entschieden: 1, 057 nur additiv**
(Spalte `art`, eindeutiger Schlüssel `(dataset_id, art)`, alter Schlüssel bleibt, alte Images laufen weiter); der alte
Schlüssel geht in A23b. **Erledigt** mit Migration 058 (§6).

## 4. Prüflauf bei Otto: Blöcke je Art, vorher und nachher

Der Block liest nur. Er schreibt, je nachdem ob Migration 057 in der lokalen Datenbank steht, `…-vor-migration.csv` oder
`…-nach-migration.csv`, und vergleicht beide, sobald sie da sind: Die Blöcke je Art und Zustand müssen gleich bleiben.
Reihenfolge: einmal mit dem Stand der Datenbank vor der Migration (das Skript checkt den PR aus, gemeint ist der Stand
der Datenbank, nicht des Codes), dann nach dem `catalog-load` dieses Branches, beides nach dem Harvest des Abends. Die
Migration ist additiv: Images von `main` laufen nach ihr weiter, ein Rückweg ist nicht nötig; will Otto ihn doch,
`psql -1 -f backend/earthx/catalog/migrations/down/057_display_block_per_art.sql` verliert nichts. Der Block gibt Zahlen
aus, keine Kennung, keine Adresse und keine AOI.

**Aufruf** aus dem Wurzelverzeichnis (PR 568):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 568 -Name a23-bloecke
```

<!-- local-check:a23-bloecke -->
```powershell
$ErrorActionPreference = 'Continue'
$psql = 'psql -X -q -t -A -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
$probe = "SELECT count(*) FROM public.earthx_migrations WHERE version = '057';" | docker compose exec -T postgres sh -c $psql
if ($LASTEXITCODE -ne 0) { throw "psql scheiterte beim Lesen der Migrationen (Exit $LASTEXITCODE)" }
$tag = if ("$probe".Trim() -eq '1') { 'nach-migration' } else { 'vor-migration' }
Write-Host "Stand der Datenbank: $tag"
$queries = [ordered]@{
    'bloecke'     = "SELECT d.kind, d.state, count(*) AS blocks FROM public.earthx_listed_display d GROUP BY 1, 2 ORDER BY 1, 2"
    'je-eintrag'  = "SELECT n AS blocks_of_an_entry, count(*) AS entries FROM (SELECT dataset_id, count(*) AS n FROM public.earthx_listed_display GROUP BY 1) t GROUP BY 1 ORDER BY 1"
    'fehlpaare'   = "SELECT d.kind, split_part(c.profile, '-', 1) AS profile_art, count(*) AS entries FROM public.earthx_listed_display d JOIN public.earthx_display_check c USING (dataset_id) GROUP BY 1, 2 ORDER BY 1, 2"
    'pruefungen'  = "SELECT split_part(c.profile, '-', 1) AS profile_art, c.outcome, count(*) AS checks FROM public.earthx_display_check c GROUP BY 1, 2 ORDER BY 1, 2"
}
foreach ($name in $queries.Keys) {
    $sql = 'COPY (' + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $file = Join-Path $out ("$name-$tag.csv")
    $lines | Out-File -Encoding utf8 $file
    Write-Host ('{0,-12} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
    Get-Content $file
}
$before = Join-Path $out 'bloecke-vor-migration.csv'
$after = Join-Path $out 'bloecke-nach-migration.csv'
if ((Test-Path -LiteralPath $before) -and (Test-Path -LiteralPath $after)) {
    $diff = Compare-Object (Get-Content $before) (Get-Content $after)
    if ($diff) { Write-Host 'Unterschied vor/nach (ein Harvest-Lauf dazwischen erklaert ihn):'; $diff | Out-String | Write-Host }
    else { Write-Host 'Die Bloecke je Art und Zustand sind vor und nach der Migration gleich.' }
}
```
<!-- /local-check -->

Erwartet:

- `fehlpaare` zählt je Art des Blocks die Art des Profils seiner Prüfung. Ein Block `vector` mit Profil `map` (oder
  umgekehrt) ist ein Altfall von `main`, den ein Image vor A23 schrieb: Der Code prüft den Block dann mit dem Profil seiner
  Art und schreibt die Prüfung bei der nächsten Prüfung um. Die Zahl sagt, wie viele das sind.
- Vor der Migration: `je-eintrag` kennt nur Einträge mit einem Block (`blocks_of_an_entry` = 1).
- Nach der Migration: `bloecke-nach-migration.csv` gleich `bloecke-vor-migration.csv` (nichts wurde angefasst);
  `pruefungen` ordnet jede Prüfung einer Art zu. Zwei Blöcke je Eintrag gibt es erst nach A23b (§6), `je-eintrag`
  zeigt dann die Zahl der Einträge mit 2; sie wächst mit `per_run` des Profils `vector-file` je Lauf (200), also langsam.

## 5. Tests

`tests/integration/test_display_art_columns.py` (Migrationen 057 und 058): erzeugte Spalte `art`; der Primärschlüssel
`(dataset_id, art)` beider Tabellen; ein Block und eine Prüfung je Art, aber nie zwei einer Art; eine Prüfung im Stil eines
Images von vor A23 (`ON CONFLICT (dataset_id)`, ohne `art`) findet keinen Schlüssel und scheitert, statt zu raten; der
Trigger ist weg; `record_checks` schreibt eine Prüfung je Eintrag und Art; der Look eines Rasters hängt am Raster-Block;
der Rückweg von 058 nach F3 (je Regel ein Eintrag: sichtbarer Nicht-WMS-Block, sichtbarer WMS-Block, nichts sichtbar,
zwei Datenblöcke, Look des gelöschten Blocks, Prüfung ohne Block, Eintrag ohne Block) und der Weg wieder vor, dazu der
Rückweg von 058 und 057 zusammen. `test_display_block_per_art.py` (zwei Bilder eines Eintrags verweigert, Raster-Look nur
am Raster-Block, jede der drei Routen-Arten, `show_wms: false`, Tombstone, Suche, Eintrag, Lizenz und Suchfläche je Block,
Prüfung, Recheck, `changed`, Stapel und Freigabe je Art, tiefe Prüfung, Legende, ein Block je Eintrag und Lauf, ein von
`robots.txt` gehaltener Block hält den anderen nicht auf) läuft ohne Testhilfe auf den Schlüsseln der Migration
(`wide_keys.py` entfällt). `test_display_run_vector.py`: ein Lauf legt den Vektor zu einem Eintrag mit Bild-Block an und
lässt den Bild-Block, wie er war. `test_display_check.py` und `test_listed_display.py`: Hin und Zurück der Migrationen
043 und 042 mit 057 und 058. `test_display_queue.py`: die Warteschlange je Art.

## 6. Migration A23b (Migration 058): erledigt

**Gebaut (Auftrag Otto, 17.12.2026; Bedingung erfüllt: Otto hat nach dem Merge von A23 alle Images neu gebaut, auch das
Profil `harvest`, kein Image von vor A23 läuft mehr).** `058_display_keys_per_art.sql` nimmt die Schlüssel `dataset_id` von
`earthx_listed_display` und `earthx_display_check` weg und macht `(dataset_id, art)` zum Primärschlüssel;
`earthx_display_raster` bekommt die Spalte `art` und den Fremdschlüssel auf `(dataset_id, art)` (`NOT VALID`, damit keine
Altzeile ihn aufhält). Die Anweisungen der Testhilfe `wide_keys.py` sind in die Migration übergegangen, die Hilfe ist
entfernt. Die Migration nimmt auch den Trigger `earthx_display_check_art` und seine Funktion weg (er füllte `art` nur, wo
ein altes Image sie nicht schrieb). Keine Zeile wird entfernt oder umgeschrieben.

**Code.** `keys_are_wide` und sein Zweig in `record_checks` (Schlüssel `(dataset_id)`, Überschreiben der Art) und in
`read_rows` (eine Prüfung je Eintrag, `_one_state`) sind entfernt: `record_checks` schreibt mit `ON CONFLICT (dataset_id,
art)`, `read_rows` liefert immer `arts`. Warteschlange, `record_checks` und Lauf arbeiten mit bis zu drei Blöcken je
Eintrag (heute `map` und `vector`) und nehmen je Eintrag und Lauf einen (F1). Bewusst geblieben:

- `ListedRow.arts = None` für Zeilen, die ein Test von Hand baut (ohne Zustand je Art); `read_rows` setzt es immer.
- Der Rückgriff von `due_blocks` auf das Profil der Art des Blocks, wo die Prüfung ein Profil einer anderen Art nennt: Solche
  Altzeilen aus der Zeit vor A23 können in den Daten stehen (Prüflauf `a23-bloecke`, `fehlpaare`); die nächste Prüfung
  schreibt sie um.

**Rückweg** (`down/058_display_keys_per_art.sql`, F3, von Hand, `psql -1 -f`): Hat ein Eintrag zwei Blöcke, bleibt der
sichtbare Block, der kein WMS ist (bei zwei davon die Daten vor dem Bild, F5), sonst ein sichtbarer, sonst der erste der
Arten `map`, `raster`, `table`, `vector`; der andere wird mit seiner Prüfung (und dem Look eines Raster-Blocks) gelöscht, von den Prüfungen eines Eintrags bleibt die des
Blocks, der bleibt, sonst die letzte. Danach stehen die Schlüssel, der Trigger und der Fremdschlüssel von 057 wieder. Die
nächste Ernte baut den zweiten Block neu, die Dateien im Objektspeicher laufen nach 30 Tagen aus. Zuerst gehen die Images auf den Stand von A23 zurück (der Code von A23b kennt den schmalen Schlüssel
nicht mehr und scheiterte an einem zweiten Block), dann läuft `down/058`; den Rückweg von 057 (`down/057`) erst danach.
Hat der bleibende Block keine Prüfung, bleibt die letzte Prüfung des gelöschten stehen (Art ungleich Block); das Image von
A23 schreibt sie bei der nächsten Prüfung um.

**Ausrollen (Otto).** Nach dem Merge `docker compose up -d --build` und `docker compose --profile harvest build`; **nicht
während eines Harvest mergen**. Ein Image von vor A23 schriebe mit `ON CONFLICT (dataset_id)` und fände keinen Schlüssel;
wer den Stand prüft: `docker compose --profile harvest images`. Danach kann A4b PR 2 auch Einträge mit Bild-Block füllen:
Die Läufe planen den Vektor-Dienst für jeden Eintrag ohne Vektor-Block, ein Eintrag bekommt aber je Lauf nur einen Block,
die Zahl der Einträge mit zwei Blöcken wächst also langsam (`per_run` je Profil).

**F5 — Gleichstand im Rückweg. Entschieden (Otto, 17.12.2026): 2, Daten vor Bild.** F3 nannte für den Rückweg die Reihenfolge
`map`, `raster`, `table`, `vector`; bei zwei sichtbaren Nicht-WMS-Blöcken (etwa `map_wmts` und `vector`) bliebe so das Bild.
`down/058` behält dort wie F2 die Daten (`vector`, `raster`, `table`, `map`); die Reihenfolge von F3 gilt weiter, wo kein
sichtbarer Nicht-WMS-Block da ist. Im Test `test_display_art_columns.py` mit den Einträgen `e-wmts` (Bild und Vektor) und
`e-data` (Vektor und Raster).

**Zu F1 im Lauf.** Ein Eintrag bekommt je Lauf einen neuen Block in der Planung (Schritt der Warteschlange) und einen
geprüften Block in der Prüfung (`due_blocks`); beide können im selben Lauf verschiedene Arten desselben Eintrags treffen.
Ein Schlüsselkonflikt entsteht nicht (Stapel und Freigabedatei nehmen nur bestandene Prüfungen der Prüfung).

**Prüflauf `a23b-bloecke`.** Der Block liest nur, wie `a23-bloecke`. Er schreibt, je nachdem ob Migration 058 in der
lokalen Datenbank steht, `…-vor-migration.csv` oder `…-nach-migration.csv`, und vergleicht `bloecke-*` beider Läufe.
Zusätzlich zählt er, wie viele Einträge zwei Blöcke haben (`zwei-bloecke`) und welche Arten sie tragen
(`arten-je-eintrag`), und ob jeder Look eines Rasters an einem Raster-Block hängt (`raster-looks`). Reihenfolge: einmal vor
dem Merge, mit dem Stand der Datenbank vor der Migration (das Skript checkt den PR aus, gemeint ist der Stand der Datenbank,
nicht des Codes), dann nach dem Merge, `docker compose up -d --build` und dem nächsten Harvest. Er gibt Zahlen aus, keine
Kennung, keine Adresse und keine AOI.

**Aufruf** aus dem Wurzelverzeichnis (PR 574):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 574 -Name a23b-bloecke
```

<!-- local-check:a23b-bloecke -->
```powershell
$ErrorActionPreference = 'Continue'
$psql = 'psql -X -q -t -A -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
$probe = "SELECT count(*) FROM public.earthx_migrations WHERE version = '058';" | docker compose exec -T postgres sh -c $psql
if ($LASTEXITCODE -ne 0) { throw "psql scheiterte beim Lesen der Migrationen (Exit $LASTEXITCODE)" }
$tag = if ("$probe".Trim() -eq '1') { 'nach-migration' } else { 'vor-migration' }
Write-Host "Stand der Datenbank: $tag"
$queries = [ordered]@{
    'bloecke'          = "SELECT d.kind, d.state, count(*) AS blocks FROM public.earthx_listed_display d GROUP BY 1, 2 ORDER BY 1, 2"
    'zwei-bloecke'     = "SELECT count(*) FILTER (WHERE n >= 2) AS entries_with_two_blocks, count(*) FILTER (WHERE n = 1) AS entries_with_one_block, count(*) AS entries_with_blocks FROM (SELECT dataset_id, count(*) AS n FROM public.earthx_listed_display GROUP BY 1) t"
    'arten-je-eintrag' = "SELECT arts, count(*) AS entries FROM (SELECT string_agg(art, '+' ORDER BY art) AS arts FROM public.earthx_listed_display GROUP BY dataset_id) t GROUP BY 1 ORDER BY 1"
    'fehlpaare'        = "SELECT d.kind, split_part(c.profile, '-', 1) AS profile_art, count(*) AS blocks FROM public.earthx_listed_display d JOIN public.earthx_display_check c ON c.dataset_id = d.dataset_id AND c.art = d.art GROUP BY 1, 2 ORDER BY 1, 2"
    'pruefungen'       = "SELECT c.art, c.outcome, count(*) AS checks FROM public.earthx_display_check c GROUP BY 1, 2 ORDER BY 1, 2"
    'zwei-pruefungen'  = "SELECT count(*) FILTER (WHERE n >= 2) AS entries_with_two_checks, count(*) AS entries_with_checks FROM (SELECT dataset_id, count(*) AS n FROM public.earthx_display_check GROUP BY 1) t"
    'raster-looks'     = "SELECT count(*) AS looks, count(*) FILTER (WHERE d.dataset_id IS NULL) AS without_raster_block FROM public.earthx_display_raster r LEFT JOIN public.earthx_listed_display d ON d.dataset_id = r.dataset_id AND d.art = 'raster'"
}
foreach ($name in $queries.Keys) {
    $sql = 'COPY (' + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $file = Join-Path $out ("$name-$tag.csv")
    $lines | Out-File -Encoding utf8 $file
    Write-Host ('{0,-17} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
    Get-Content $file
}
$before = Join-Path $out 'bloecke-vor-migration.csv'
$after = Join-Path $out 'bloecke-nach-migration.csv'
if ((Test-Path -LiteralPath $before) -and (Test-Path -LiteralPath $after)) {
    $diff = Compare-Object (Get-Content $before) (Get-Content $after)
    if ($diff) { Write-Host 'Unterschied vor/nach (ein Harvest-Lauf dazwischen erklaert ihn):'; $diff | Out-String | Write-Host }
    else { Write-Host 'Die Bloecke je Art und Zustand sind vor und nach der Migration gleich.' }
}
```
<!-- /local-check -->

Erwartet:

- Vor der Migration: `zwei-bloecke` zeigt 0 Einträge mit zwei Blöcken, `arten-je-eintrag` nur einzelne Arten; `zwei-pruefungen`
  zeigt 0 Einträge mit zwei Prüfungen. `raster-looks`: `without_raster_block` ist 0.
- Nach der Migration, vor dem nächsten Harvest: `bloecke-nach-migration.csv` gleich `bloecke-vor-migration.csv` (nichts
  wurde angefasst), `zwei-bloecke` weiter 0.
- Nach dem nächsten Harvest: `entries_with_two_blocks` wächst; `arten-je-eintrag` nennt `map+vector`. Je Lauf entsteht
  höchstens ein neuer Block je Eintrag, die Zahl ist durch `per_run` der Profile `vector-file` und `vector-service` je Lauf
  begrenzt, wächst also über mehrere Läufe. Ein Block `vector` mit Profil `map` in `fehlpaare` ist ein Altfall, den die
  nächste Prüfung umschreibt. `without_raster_block` bleibt 0.

## 7. Merge-Reihenfolge und Migrationsnummer

#563 (A22), #564 (A4b PR 1) und A21a (#561, #565) sind gemergt (17.12.2026); dieser PR zog `main` nach. `main` belegt 053 bis
056 (`source_guard`, `source_guard_run`, `boundary`, `account_terms`); diese Migration heißt deshalb **057**
(`057_display_block_per_art.sql`, Prüfsumme, Listen der Tests, README, ADR §19 und dieser Plan sind umgestellt). Der
Folgeschritt „alte Schlüssel entfernen“ hat das Kürzel **A23b** und die Nummer **058** (`main` belegt bis 057, Stand
17.12.2026; vor dem Merge gegen `main` prüfen und, wo ein anderer PR 058 nahm, Datei, Prüfsumme, Listen der Tests, README,
ADR §19 und diesen Plan auf die nächste freie Nummer umstellen).
