# A22 — Nur Anzeigbares auf der Website

- **Aufgabe:** Auftrag von Otto vom 17.12.2026 (Text-Auftrag, Stufe A): „Ich will eigentlich nur Sachen haben, die wir auch
  anzeigen können. Ziel ist, die übrigen auch anzeigen zu können.“
- **Nummer:** A22, vorgegeben im Auftrag. Steht in PR-Titel und Log-Zeile.
- **Status:** fest (Otto, 17.12.2026). F1 = 1, F2 = 1 (§2); Raster zählt erst mit A14b (§1). Gebaut in einem PR (Backend mit Dokumenten); ein Frontend-PR
  ist nicht nötig (§5).
- **Grundlage:** `adr/0039` §16, §17 (A20, Schalter `show_wms`), `adr/0033`, `docs/ui/leitfaden.md`; Code auf `main`
  (`add5836`).
- **Keine Quelle abgerufen.** Die Tests laufen auf erfundenen Zeilen unter `example.org`.

---

## 1. Regel

Ein veröffentlichter gelisteter Eintrag ist **anzeigbar**, wenn er einen Block hat, den eine Route jetzt ausliefern darf
(`servable_sql`, `display_checks.py`): sichtbar mit Stufe und Freigabe, Lizenzklasse erlaubt die Art, Host nicht gesperrt,
`show_wms` eingehalten. Erst die bestandene Prüfung mit Freigabe macht ihn sichtbar, nicht „Import angefordert“. Volle
Einträge sind immer sichtbar. **Raster-Blöcke (A14a) zählen noch nicht** (Otto, 17.12.2026: „anzeigbar“ heißt, die Karte zeigt
es): `NOT_YET_SHOWN` in `catalog/listed_shown.py`. **A14b schaltet sie frei**, indem es diese Liste leert, sobald die
Kachelroute für Raster da ist. Eine neue Art (Tabellen A21, Vektordienste A4b) läuft über dieselbe Regel.

## 2. Antworten Ottos (17.12.2026)

- **F1 = 1:** Schalter `listed_visible` in `backend/catalog/display_rules.yaml`, Werte `displayable` (Stand) und `all`.
- **F2 = 1:** `GET /stac/collections/{id}` eines ausgeblendeten Eintrags ist `404`; ein Grabstein bleibt `410`.

## 3. Wo die Regel wirkt

| Ort | Datei |
|---|---|
| Seite und Zahl des Data catalogue | `catalog/listed_search.py` (`listed_page`, `count_listed` über `ListedFilter.shown`) |
| Suche mit Text, Gebiet, Hybrid (Volltext, Trigramme, Vektorarm) | `catalog/search.py` (`Kept.shown`), `api/collection_search.py` |
| Dokumente der Treffer | `catalog/listed_search.py` (`listed_documents`) |
| Eintragsroute, Items, Suche in einem Eintrag | `catalog/listed_search.py` (`listed_entry`), `api/federating_client.py` |
| die eine Bedingung | `catalog/listed_shown.py` (`listed_shown`, `shown_listed` je Prozess) |

Nicht berührt: Harvest, Prüfungen, Importe, Linkprüfung, Freigaben, Tabellen, Migrationen, die Suche mit `display`
(hat die Regel schon), `/datasets/{id}`, JSON-LD und Sitemap (kommen aus der Registry und nannten nie einen gelisteten
Eintrag; ein Test hält das fest).

## 4. Tests

- `tests/integration/test_listed_visible.py` (zurückgerollte Verbindungen; auch: ein Raster-Block zählt nicht, bis `NOT_YET_SHOWN` leer ist): Seite, Zahl, Folgeseite, Filter, Dokumente,
  Einzeleintrag, Grabstein, Text- und Gebietssuche, jeder Weg, der einen Eintrag ausblendet (nicht geprüft, in Prüfung,
  verborgen, Lizenz, Host, WMS bei `show_wms` aus, unbekannte Lizenz, nicht veröffentlicht), `paid_offer`, Erscheinen nach der
  Freigabe ohne Handarbeit.
- `tests/integration/test_api_listed_visible.py` (laufende API): Katalog, Zahl, Folgeseite, Textsuche, Filter, `display`
  unverändert, `200`/`404`/`410` der Eintragsroute, volle Einträge unverändert, `all`.
- `tests/catalog/test_display_tier.py`: Datei, beide Werte, Ablehnung anderer Werte, fehlender Schlüssel, Vorgabe von Hand.
- `tests/earthx/api/test_discoverability_route.py`: kein gelisteter Eintrag in Seite, JSON-LD, Sitemap.
- `tests/conftest.py`: `listed_switch` setzt `all` für jeden Test; wer die Regel prüft, ruft `listed_switch("displayable")`.

## 5. Oberfläche

Die Oberfläche folgt der API und braucht keine Änderung: Eine Gruppe ohne Eintrag fällt weg
(`DataCatalogue.test.tsx`, „shows no group without entries“), die Zahlen kommen aus `numberMatched`, `?dataset=` mit einer
unbekannten Kennung öffnet nichts (`datasetLink.ts`). Es kommen kein Text und kein Schalter dazu. Der Leitfaden ist
nachgeführt (Kopfzeile „Stand“).

## 6. Prüflauf bei Otto: wie viele Einträge vorher und nachher

Der Block liest nur und ändert nichts. Er gibt Zahlen aus, keine Kennung, keine Adresse und keine AOI. „Nachher“ ist eine
obere Schranke (Zustand, Stufe und Freigabe; die Lizenzklasse rechnet `api` in Python). Die Zeit der Seite am echten Bestand
misst er nicht; sie zeigt sich im Betrieb.

**Aufruf** aus dem Wurzelverzeichnis (PR #563):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 563 -Name a22-bestand
```

<!-- local-check:a22-bestand -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('bilanz.csv', 'kategorien.csv', 'arten.csv')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$ok = "d.state = 'display_visible' AND d.tier IS NOT NULL AND d.approved_on IS NOT NULL"
$shown = "EXISTS (SELECT 1 FROM public.earthx_listed_display d WHERE d.dataset_id = e.dataset_id AND $ok AND d.kind NOT IN ('map_wms', 'raster'))"
$shownWms = "EXISTS (SELECT 1 FROM public.earthx_listed_display d WHERE d.dataset_id = e.dataset_id AND $ok AND d.kind <> 'raster')"
$queries = [ordered]@{
    'bilanz.csv'     = "SELECT what, n FROM (SELECT 1 AS o, 'full_entries' AS what, count(*) AS n FROM public.earthx_dataset_search WHERE entry = 'full' UNION ALL SELECT 2, 'listed_before', count(*) FROM public.earthx_listed_entry e WHERE e.state = 'published' UNION ALL SELECT 3, 'listed_after_upper_bound_wms_off', count(*) FROM public.earthx_listed_entry e WHERE e.state = 'published' AND $shown UNION ALL SELECT 4, 'listed_after_upper_bound_wms_on', count(*) FROM public.earthx_listed_entry e WHERE e.state = 'published' AND $shownWms) s ORDER BY o"
    'kategorien.csv' = "SELECT e.category, count(*) AS before, count(*) FILTER (WHERE $shown) AS after_upper_bound FROM public.earthx_listed_entry e WHERE e.state = 'published' GROUP BY 1 ORDER BY 1"
    'arten.csv'      = "SELECT d.kind, d.state, count(*) AS blocks FROM public.earthx_listed_display d JOIN public.earthx_listed_entry e USING (dataset_id) WHERE e.state = 'published' GROUP BY 1, 2 ORDER BY 1, 2"
}
foreach ($name in $queries.Keys) {
    $sql = 'COPY (' + $queries[$name] + ") TO STDOUT WITH (FORMAT csv, HEADER, DELIMITER ';');"
    $lines = $sql | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB'
    if ($LASTEXITCODE -ne 0) { throw "psql scheiterte bei $name (Exit $LASTEXITCODE)" }
    $lines | Out-File -Encoding utf8 (Join-Path $out $name)
    Write-Host ('{0,-16} {1} Zeilen' -f $name, [math]::Max(0, @($lines).Count - 1))
}
Get-Content (Join-Path $out 'bilanz.csv')
Get-Content (Join-Path $out 'kategorien.csv')
Get-Content (Join-Path $out 'arten.csv')
```
<!-- /local-check -->

Erwartet:

- `bilanz.csv`: die vollen Einträge (immer sichtbar), die veröffentlichten gelisteten Einträge **vorher**, und **nachher**
  (obere Schranke) bei `show_wms` aus und, zum Vergleich, bei `show_wms` an.
- `kategorien.csv`: je Kategorie vorher und nachher; eine Kategorie mit 0 nachher fällt im Data catalogue weg.
- `arten.csv`: die Blöcke je Art und Zustand der veröffentlichten Einträge (wie viele Prüfungen noch auf die Freigabe warten).
