# A23 — Ein Anzeige-Block je Art

- **Aufgabe:** Text-Auftrag von Otto vom 17.12.2026 (Stufe B, ein PR). Entscheidung Otto, 17.12.2026, A4b F12 = 2: Ein
  Eintrag mit einem WMS-Block und einem WFS bekommt einen zweiten Block für den Vektor; der WMS-Block bleibt erhalten
  (WMS ist per A20 aus der Oberfläche genommen, die Daten bleiben). Dieses Dokument hält nur fest, was gebaut ist, die
  offenen Fragen und den Prüflauf; es ist kein Plan vor dem Bau.
- **Nummer:** A23, vorgegeben im Auftrag. Steht in PR-Titel und Log-Zeile.
- **Grundlage:** `adr/0039` §16 bis §19, Plan A4b/A12c (`a4b-a12c-vektoren.md`, #513; Stand A4b PR 1 in #564, dort §10a und
  §13b, noch Entwurf), A20 (`show_wms`), A22 (#563, `listed_visible`, noch Entwurf).
- **Keine Quelle abgerufen.** Die Tests laufen auf erfundenen Zeilen unter `example.org`.

## 1. Was gebaut ist

**Schema (Migration 054, Rückweg `down/054_display_block_per_art.sql`).** Die Art eines Blocks (`art`: `map`, `vector`,
`raster`, später `table`) folgt aus seiner `kind` (`map_wms`, `map_wmts`, `map_ogcapi` sind drei Wege zu einem Bild und
teilen die Art `map`). Schlüssel von `earthx_listed_display` und `earthx_display_check` ist `(dataset_id, art)`: Ein
Eintrag hat höchstens einen Bild-Block, einen Vektor-Block, einen Raster-Block, je mit eigener Prüfung. Die Tabelle des
Rasterlooks (`earthx_display_raster`) hängt am Raster-Block. Die Importtabellen (`earthx_display_import`,
`earthx_display_convert`) bleiben, wie sie sind: Jede gehört einer Art.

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

**Ein Lauf bearbeitet je Eintrag einen Block.** Die Warteschlange nimmt je Eintrag die Art, die am längsten nicht
geprüft wurde (nie geprüft zuerst, dann die billigere; der andere Block steht unter `later` und kommt im nächsten Lauf,
ohne Notiz); `due_blocks` gibt je Eintrag den am längsten ungeprüften Block aus und übergeht dabei einen Block, den
`robots.txt` hält, wenn der andere des Eintrags gefragt werden darf. Sonst verhungerte die zweite Art hinter einer
gehaltenen oder schweigenden ersten. So bleiben die Läufe, die Freigabedateien (`(dataset_id, version)`) und der Bericht je Eintrag
eindeutig, und die Prüfung der beiden Blöcke wechselt sich Lauf für Lauf ab (Frage F1).

## 2. Was A4b PR 2 daraus erwartet

- **Der Rückfall der Warteschlange (A4b F2 = 1) entfällt.** F12 = 2 ersetzt ihn: Ein Eintrag mit endgültig gescheitertem
  WMS bekommt seinen Vektor, weil die Warteschlange den Vektor nicht mehr an das Bild bindet. Der Vektor-Dienst
  (`vector-service`, PR 1) wird für jeden Eintrag ohne Vektor-Block geplant, auch mit WMS-Block.
- Die Prüfung eines Dienst-Blocks (`record_checks`, `due_blocks`) hat die Art `vector` über das Profil; PR 1 braucht dafür
  keine Änderung außer den Zusammenführungen in `display_queue.py`, `display_run.py` und `display_checks.py`, die beide PRs
  anfassen (Konflikte beim zweiten Merge).
- Die Zahlen im Bericht (`with_block`) zählen jetzt Blöcke je Eintrag und Art, nicht Einträge.
- Bleibt für PR 2 wie im Plan: Höchstdauer (`service_max_age_days`), ein Dienst-Auftrag je Adresse und Lauf (F13), Zahlen
  im Bericht (F14), Nachtrag `adr/0039` §8.5 und §10.2.

## 3. Fragen an Otto (F1 bis F4)

**F1 — Ein Block je Eintrag und Lauf?** Gebaut ist die kleinste Änderung am Lauf: Von zwei Blöcken eines Eintrags läuft
einer pro Lauf; der andere folgt im nächsten (rund ein Tag später).
1. **Wie gebaut: ein Block je Eintrag und Lauf (Empfehlung).** Keine Änderung an Freigabedatei, Stapel und Bericht.
2. Beide im selben Lauf: Die Läufe, der Stapel, die Freigabedatei (`sample`) und der Bericht werden je `(Eintrag, Art)`
   geführt; die Datei bekommt ein Feld `art`. Eigene Aufgabe, rund 400 Zeilen.

**F2 — Welcher Block steht in `earthx:display`, wenn zwei sichtbar sind?** Betrifft nur `show_wms: true`; bei `false` gibt
es nur den Vektor.
1. **Daten vor Bild (Empfehlung):** Vektor, dann Raster, dann Bild. Die Suche mit `display` nennt den Block der gefragten
   Art, damit „Add“ und „Show on map“ der Gruppe „WMS“ den WMS-Block meinen.
2. Bild vor Daten.
3. Beide Blöcke in der Antwort (Liste statt eines Objekts): Änderung der API und der Oberfläche.

**F3 — Rückweg der Migration.** Das Skript `down/054` stellt den Schlüssel `dataset_id` wieder her. Hat ein Eintrag zwei
Blöcke, kann es nur einen behalten.
1. **Es behält den sichtbaren Block, der kein WMS ist (sonst einen sichtbaren, sonst den ersten der Arten `map`, `raster`,
   `table`, `vector`), und löscht den zweiten samt seiner Prüfung (Empfehlung);** läuft nur von Hand, die nächste Ernte baut ihn neu. Dateien im Objektspeicher laufen nach
   30 Tagen aus.
2. Es bricht ab, solange es Einträge mit zwei Blöcken gibt.

**F4 — Ausnahme von „Rückwärts lauffähig“ (Otto, 29.11.2026, A1-Plan F3 = 1).** Zwei Blöcke je Eintrag gehen nur ohne den
Schlüssel `dataset_id`; ein Image von vor A23 schreibt aber mit `ON CONFLICT (dataset_id)` und läuft auf dem neuen Schema
nicht. Migration 054 bricht die Regel damit, und das war nicht entschieden. Gebaut ist der gerade Weg (Variante 1); das
PR bleibt Entwurf, bis Otto antwortet.
1. **Zwei Schritte (Empfehlung, regelkonform):** 054 legt nur `art` und einen eindeutigen Index `(dataset_id, art)` an,
   der Schlüssel `dataset_id` bleibt; der Code schreibt mit `ON CONFLICT (dataset_id, art)` und läuft damit auf altem und
   neuem Schema. Erst wenn das A23-Image überall läuft, nimmt eine Migration 055 (eigener PR) den alten Schlüssel weg; ab
   dann gibt es zwei Blöcke. Kosten: ein Umbau von 054 (rund 30 Zeilen) und ein zweiter kleiner PR.
2. Die Ausnahme erlauben, Image und Migration zusammen ausrollen (wie gebaut). Dann steht die Ausnahme mit Datum im
   Migrationskopf und im Log.

## 4. Prüflauf bei Otto: Blöcke je Art, vorher und nachher

Der Block liest nur. Er schreibt, je nachdem ob Migration 054 in der lokalen Datenbank steht, `…-vor-migration.csv` oder
`…-nach-migration.csv`, und vergleicht beide, sobald sie da sind: Die Blöcke je Art und Zustand müssen gleich bleiben.
Reihenfolge: einmal mit dem Stand der Datenbank vor der Migration (das Skript checkt den PR aus, gemeint ist der Stand
der Datenbank, nicht des Codes), dann nach dem `catalog-load` dieses Branches. **Achtung:** Nach dem `catalog-load`
läuft die lokale Datenbank mit Schlüssel `(dataset_id, art)`; `harvest-display` von `main` scheitert dann (F4). Zurück
geht es, solange noch kein Harvest mit dem Branch lief, mit
`psql -1 -f backend/earthx/catalog/migrations/down/054_display_block_per_art.sql` (löscht nichts, solange kein Eintrag zwei
Blöcke hat). Er gibt Zahlen aus, keine Kennung, keine Adresse und keine AOI.

**Aufruf** aus dem Wurzelverzeichnis (PR 568):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 568 -Name a23-bloecke
```

<!-- local-check:a23-bloecke -->
```powershell
$ErrorActionPreference = 'Continue'
$psql = 'psql -X -q -t -A -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
$probe = "SELECT count(*) FROM public.earthx_migrations WHERE version = '054';" | docker compose exec -T postgres sh -c $psql
if ($LASTEXITCODE -ne 0) { throw "psql scheiterte beim Lesen der Migrationen (Exit $LASTEXITCODE)" }
$tag = if ("$probe".Trim() -eq '1') { 'nach-migration' } else { 'vor-migration' }
Write-Host "Stand der Datenbank: $tag"
$queries = [ordered]@{
    'bloecke'     = "SELECT d.kind, d.state, count(*) AS blocks FROM public.earthx_listed_display d GROUP BY 1, 2 ORDER BY 1, 2"
    'je-eintrag'  = "SELECT n AS blocks_of_an_entry, count(*) AS entries FROM (SELECT dataset_id, count(*) AS n FROM public.earthx_listed_display GROUP BY 1) t GROUP BY 1 ORDER BY 1"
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

- Vor der Migration: `je-eintrag` kennt nur Einträge mit einem Block (`blocks_of_an_entry` = 1).
- Nach der Migration: `bloecke-nach-migration.csv` gleich `bloecke-vor-migration.csv` (nichts wurde angefasst);
  `pruefungen` ordnet jede Prüfung einer Art zu. Zwei Blöcke je Eintrag gibt es erst, nachdem ein Lauf einen Vektor
  zu einem Eintrag mit Bild-Block angelegt hat; dann zeigt `je-eintrag` die Zahl der Einträge mit 2.
- Diese Zahl wächst mit `per_run` des Profils `vector-file` je Lauf (200), also langsam.

## 5. Tests

`tests/integration/test_display_block_per_art.py` (zurückgerollte Verbindungen, keine geteilten Daten): Schlüssel und
Art, zwei Bilder eines Eintrags verweigert, `art` nicht schreibbar, Prüfung je Art, Raster-Look nur am Raster-Block,
Rückweg und erneute Anwendung mit Daten (welcher Block bleibt, Art alter Prüfungen aus Block oder Profil), jede der
drei Routen-Arten, `show_wms: false`, Tombstone, Suche (ein Treffer, Zahl, Block der gefragten Art), Eintrag (Daten vor
Bild), Lizenz je Block, Suchfläche je Block, Prüfung, Recheck, `changed`, Stapel und Freigabe je Art, tiefe Prüfung,
Legende, ein Block je Eintrag und Lauf. `test_display_run_vector.py`: ein Lauf legt den Vektor zu einem Eintrag mit
Bild-Block an und lässt den Bild-Block, wie er war. `test_display_queue.py`: die Warteschlange je Art.
