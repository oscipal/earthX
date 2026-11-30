# A3 — Kartendienste (WMS, WMTS) über den Weg „Anzeige“ auf die Karte

- **Aufgabe:** A3 aus `docs/adr/0039-alles-anzeigbare-auf-die-karte.md` §4, §8.2 und §10.2; Auftrag von Otto vom 30.11.2026.
- **Autonomiestufe:** B. Plan mit Fragen, danach Bau nach den Empfehlungen; Otto antwortet im PR. Was eine Antwort
  braucht, bevor es gebaut werden darf, ist gekennzeichnet (F1).
- **Entscheidungen von Otto (30.11.2026), umgesetzt:**
  1. Es bleibt bei `adr/0039` §4.1: A3 rechnet nichts um. Ohne EPSG:3857 kein Bild, sondern die Notiz `no_3857`; der
     Lauf zählt sie je Profil und Lizenzklasse (Grundlage für A11).
  2. Die Ausdehnung aus den Capabilities gilt nur, wenn der Fußabdruck aus CKAN fehlt. Abbruchregel 14 bleibt
     unverändert. `check_bounds` bleibt, wie A2 sie gebaut hat.
  3. §7a im A2-Plan ist berichtigt; eine Zeile im Entscheidungslog.
- **Antworten (Otto, 30.11.2026, im PR):** F1 = 1, F3 = 1, F5–F8 = 1. **F2 abweichend:** `EPSG:900913`, `EPSG:3785`,
  `ESRI:102100` und `ESRI:102113` sind dieselbe Projektion wie EPSG:3857, also keine Umrechnung; die Kachel wird mit dem
  Code angefragt, den der Dienst anbietet, und wie 3857 gewertet (die Prüfung prüft das Bild ohnehin); gezählt getrennt
  als `3857_alias`. **F4:** `no-cache` meint nur die Kopfzeile an den Browser; einen eigenen Kachel-Cache hat die Route
  nicht (`adr/0039` §4.2), also Option 1. Der Probelauf bei Otto ist ein Block für `scripts/local-check.ps1` (§8).
- **Grundlage:** `adr/0039` (§4, §7.2, §8.2–§8.6, §10.2), `docs/plans/anzeige/a2-pruefschritt.md` (§2, §6, §7a),
  `docs/plans/anzeige/a1-stufe-anzeige.md` §5, `adr/0033` §8.5, `adr/0002`, `docs/ui/leitfaden.md`, Entscheidungslog bis
  30.11.2026. Keine Quelle abgerufen; alle Tests mit synthetischen Capabilities und Kacheln unter `example.org`.

---

## 1. Was A3 einhängt und was es sonst ändert

| Teil | Ort | Art |
|---|---|---|
| Probe `map-wms`, `map-wmts` | `discovery/map_capabilities.py` (Lesen der Capabilities, rein), Eintrag in `PROBES` (`discovery/display_probe.py`) | eingehängt (A2 §2) |
| Kachel- und Legendenanfrage WMS, WMTS | Eintrag in `TILE_REQUESTS` (`catalog/display_tiles.py`) | eingehängt (A2 §2) |
| Zählung je Profil, Lizenzklasse und Ergebnis der Probe | `discovery/display_run.py` (`probed`), `discovery/cycle.py` (`anzeige.md`, Befund A11) | **Vorgabe Otto 1** |
| Obergrenze je Profil für einen kleinen Lauf | `display_run --max-per-profile N` | **Vorgabe Otto** (Probelauf bei Otto) |
| Kachelroute und Legende | `readers/mapimage.py`, `access/map_images.py`, `api/map_image_route.py`; `servable_block` in `catalog/display_checks.py` (A2 §6.6) | neu (PR 2) |
| Ebene „Map image“ | Frontend (§6) | neu (PR 2) |

Am Prüfschritt selbst ändert sich nichts: Warteschlange, Kachelwahl, `check_bounds`, Annahme, Bildprüfung, Schutz,
Stichprobe, Freigabe und Nachprüfung bleiben, wie A2 sie gebaut hat. Die beiden Ergänzungen am Lauf (Zählung,
Obergrenze) betreffen nur seine Zahlen und seinen Umfang; beide hat Otto verlangt. Neue `catalog`-Module bringt A3 nicht;
käme eines dazu, gehört es in die Verbotsliste des Vertrags `runner` in `.importlinter`.

## 2. Probe `map-wms` (WMS 1.1.1 und 1.3.0)

Eine Anfrage `GetCapabilities` über `gateway` (eine Verbindung je Host, 1 s Abstand, `robots.txt`; A2 §6.2). Die Adresse
der Anfrage ist die Adresse der Ressource ohne die OGC-Parameter (`SERVICE`, `REQUEST`, `VERSION`, `LAYERS`, `BBOX` …), mit
`SERVICE=WMS&REQUEST=GetCapabilities`; Parameter des Herstellers (z. B. `map=`) bleiben. XML nur über `defusedxml`.

| Schritt | Regel | Notiz |
|---|---|---|
| Antwort | `200`, höchstens `probe.max_bytes` (2 MB), gültiges XML mit Wurzel `WMS_Capabilities` bzw. `WMT_MS_Capabilities` | `capabilities_http`, `capabilities_invalid` (Regel 3) |
| Layer | `LAYERS` der Adresse (alle müssen benannt vorkommen); sonst genau ein benannter Layer; sonst ein benannter oberster Layer | `layer_missing`, `layer_ambiguous` (Regel 5) |
| Koordinatensystem | `EPSG:3857` unter den geerbten `CRS`/`SRS` jedes gewählten Layers, sonst ein Code derselben Projektion (`EPSG:900913`, `EPSG:3785`, `ESRI:102100`, `ESRI:102113`; dazu `EPSG:102100`/`EPSG:102113`, wie ArcGIS-Server die Esri-Codes schreiben); die Anfrage nennt diesen Code, der Block zählt als `3857_alias` (F2) | `no_3857` (Regel 4) |
| Bildformat | `image/png`, sonst `image/webp`, sonst `image/jpeg` unter den Formaten von `GetMap` | `format` (Regel 6) |
| Adresse von `GetMap` | `https`, ohne Nutzer oder Passwort, ohne Schlüssel in der Abfrage; ein Host, den `gateway` annimmt (keine IP-Adresse), kein Steuerzeichen, auch nicht in `LAYERS`/`STYLES` der Ressource | `http_only`, `credentials` (Regel 2), `address` |
| `MaxWidth`/`MaxHeight` | mindestens 256 | `max_size` |
| Ausdehnung | `EX_GeographicBoundingBox` bzw. `LatLonBoundingBox` (geerbt), sonst keine; eine über die Datumsgrenze nicht (Postgres speichert die Box sortiert), dann gilt der Fußabdruck des Eintrags | — |
| Zoomstufen | aus `Min`/`MaxScaleDenominator` (1.3.0, jede einzeln geerbt), umgerechnet auf die Stufen von Web Mercator (256 px, 0,28 mm); ohne Angabe keine Grenze im Block (die Prüfung nimmt 0–18 nach A2, die Karte bis 22) | `scale_range` |
| Stil, Legende | `STYLES` der Adresse, sonst der Vorgabestil; `LegendURL` dieses Stils, nur `https` | — |
| Attribution | `Attribution/Title` des Layers (geerbt) | — |

Der Block (`map_wms`) hält als `endpoint` die Adresse von `GetMap` samt `SERVICE`, `VERSION`, `REQUEST` und `CRS` bzw.
`SRS`; die Kachel fügt `LAYERS`, `STYLES`, `FORMAT`, `TRANSPARENT`, `WIDTH`, `HEIGHT` und `BBOX` in EPSG:3857 an. Die
Fassung (`version`) ist der Hash über die Felder des Blocks: Sie ändert sich, wenn sich ändert, was gezeigt würde, nicht
bei jeder neuen `UpdateSequence`.

**Abbruchregel 14, zweiter Teil** (`extent_mismatch`, F1 = 1): Die Probe kennt den Fußabdruck des Eintrags nicht (sie
bekommt nur die Ressource). Deshalb prüft der Lauf direkt nach der Probe: Ist die Fläche der Ausdehnung aus den
Capabilities mehr als das Zehnfache des eigenen Fußabdrucks (`extent_basis` `source`, `place` oder leer), wird statt des
Blocks die Notiz `extent_mismatch` geschrieben (`catalog/display_tiles.py` `extent_mismatch`; die Warteschlange liest den
Fußabdruck mit). Fläche in Quadratgrad mal Kosinus der mittleren Breite; ein Fußabdruck zählt mindestens mit 0,01
Quadratgrad (rund 11 × 11 km), damit ein Punkt nicht jeden Dienst zum Zehnfachen macht. Den ersten Teil (allgemeine Hintergrundkarte) erkennt keine Regel der
Capabilities sicher; eine Hintergrundkarte malt außerhalb der Ausdehnung des Eintrags und fällt deshalb in der Lage
durch (`outside_not_empty`).

## 3. Probe `map-wmts` (WMTS 1.0.0)

Capabilities über die Adresse der Ressource (endet sie auf `.xml`, wie sie ist; sonst `SERVICE=WMTS&REQUEST=GetCapabilities`).

| Schritt | Regel | Notiz |
|---|---|---|
| Layer | `LAYER` der Adresse; sonst genau ein Layer | `layer_missing`, `layer_ambiguous` |
| Tile-Matrix-Set | ein verknüpftes Set in EPSG:3857 (`SupportedCRS`, auch ein Code derselben Projektion wie beim WMS, dann `3857_alias`) oder `GoogleMapsCompatible`/`WebMercatorQuad`, dessen Matrizen das Raster von Web Mercator sind: Maßstab 559 082 264,03 / 2^z, Ecke oben links ±20 037 508,34, Kacheln 256 × 256, lückenlose Stufen | `no_3857`, `tile_grid`, `tile_size` (512er-Kacheln, F8) |
| Kennung der Matrix | Präfix + Stufe, auch zweistellig (`00`, `01`); `TileMatrixSetLimits` grenzen die Stufen ein | `matrix_ids` (F8) |
| Bildformat, Stil | wie WMS; Stil der Adresse, sonst `isDefault`, sonst der erste | `format` |
| Adresse der Kachel | `ResourceURL` (`resourceType="tile"`, gewähltes Format), sonst `GetTile` als KVP; Platzhalter `{Style}`, `{TileMatrixSet}` und Dimensionen mit ihrem `Default` gefüllt; Zoom, Spalte und Zeile müssen in der Vorlage stehen | `tile_template`, `http_only`, `credentials`, `address` |
| Ausdehnung | `WGS84BoundingBox` | — |

Der Block (`map_wmts`) hält als `endpoint` die Vorlage der Kachel mit `{z}` (bzw. `{zz}` zweistellig), `{x}` und `{y}`;
`tile_matrix_set` ist die Kennung des Sets. WMTS hat kein Element `Attribution`; dann gilt der Vermerk der Lizenz (§6).

## 4. Zählung ohne EPSG:3857 (Vorgabe Otto 1, `adr/0039` §4.1)

- `display.json` bekommt `probed`: je Profil, Lizenzklasse (wie in `recognised`, z. B. `K2`, `K1+K2`) und Ergebnis der
  Probe (`block`, `3857_alias` oder die Notiz) eine Zahl. Keine Kennung, kein Host.
- `anzeige.md` zeigt die Tabelle, darunter „Ohne EPSG:3857“ je Profil und Klasse (`no_3857`) und getrennt davon die
  Blöcke unter einem Code derselben Projektion (`3857_alias`, gezeigt wie 3857, F2). Für A11 zählt nur `no_3857`.
- Befund in `befunde.md` nach `adr/0039` §4.1: Liegt der Anteil ohne EPSG:3857 bei K1/K2 über 10 % der geprobten
  Kartendienste dieses Laufs oder über 500 Einträgen, steht oben `A11 UMPROJEKTION` mit den Zahlen. Der Befund ist ein
  Hinweis für Otto, keine Aufgabe, die ein Lauf anlegt.

## 5. Kachel- und Legendenroute (PR 2)

`adr/0039` §4.2, A1 §5, A2 §6.6:

1. `api`: `GET /listed/{id}/map/{z}/{x}/{y}` und `GET /listed/{id}/legend`. Der Block kommt aus `servable_block`
   (dieselbe Regel wie Freigabe und Allowlist: Block sichtbar mit Stufe und Freigabe, Eintrag `published` mit Lizenz,
   deren Klasse die Art **jetzt** erlaubt, `paid_offer` eingeschlossen, Host nicht gesperrt). Grabstein `410`, sonst ohne
   Block `404`. Stufe außerhalb `min_zoom`–`max_zoom` oder Kachel außerhalb der Ausdehnung: `204`, ohne Anfrage an die
   Quelle.
2. `access`: Adresse aus `TILE_REQUESTS` (dieselbe wie im Prüfschritt) und Annahme der Antwort (`accept_image`); eine
   XML-Fehlermeldung geht nie an den Browser (`502`).
3. `readers/mapimage.py`: Abruf über `gateway` mit der Allowlist der bedienbaren Blöcke (`servable_hosts`, je Prozess
   60 s gecacht, bei einem unbekannten Host einmal neu gelesen), 2 Verbindungen je Host, kein Abstand, `robots.txt`,
   Unterbrecher und Plätze je Host geteilt in Postgres wie bei `materialize` und Harvest (M5-37, F3), höchstens 2 MB,
   kein zweiter Versuch bei `429`.
4. Antwort unverändert mit `X-EarthX-Source: service`; `Cache-Control` höchstens wie die Quelle und höchstens 24 h, ohne
   Angabe der Quelle `no-cache` (F4). Kein eigener Kachel-Cache.
5. Kein Log mit Kennung, Kachel oder Adresse: das Zugriffslog schreibt `/listed/{listedID}/map/{z}/{x}/{y}`;
   `gateway` schreibt für diese Anfragen keinen Pfad (die REST-Vorlage eines WMTS trägt die Kachel im Pfad).

## 6. Frontend: Ebene „Map image“ (PR 2)

- **Einstieg:** In der Zeile eines gelisteten Eintrags im Data catalogue, der `earthx:display` trägt, steht neben „Source“
  der Knopf „Show on map“; er legt die Ebene an bzw. zeigt sie (F5).
- **Ebene:** Rasterquelle `…/listed/{id}/map/{z}/{x}/{y}`, `tileSize` 256, `bounds`, `minzoom`/`maxzoom` aus dem Block,
  Attribution aus `earthx:display.attribution`, sonst der Vermerk der Lizenz. Im Layer-Manager: Auge, Name mit Stift
  (Umbenennen ändert nur den Namen der Ebene), Deckkraft, ▲ ▼, Zoom to layer, Entfernen; Process und Download als leere
  Plätze. Die Marke „Map image“ steht als `Badge`
  in der Zeile, ohne Tooltip-Erklärung (`adr/0039` §4.3). Kein Klick auf Attribute.
- **Legende:** das Bild der Quelle (`…/legend`) in „Legend“ (F6); ohne Legende nichts, kein Ersatztext.
- **Zustand:** Nur ein Eintrag mit `earthx:display` bekommt den Knopf; das Feld liefert die API nur für bedienbare Blöcke.
  Gesperrt, `link_hidden`, ohne Lizenz oder K4 bei `paid_offer: true` heißt kein Feld, kein Knopf, und die Route
  antwortet `404`. K5 (`display_unmodified`) zeigt dasselbe Bild; Bearbeitung gibt es für keine Ebene „Map image“.
- Texte nur Englisch, keine Hinweistexte, keine Farben von Hand, kein Panel scrollt.

## 7. Erster Lauf

### 7.1 Anfragen [A]

Je Kartendienst beim ersten Mal: 1 Capabilities, 4 Kacheln (Mitte, zwei Ecken, außerhalb), höchstens 1 Legende, also
höchstens **6 Anfragen**; dazu `robots.txt` je Host und Gateway (Probe und Prüfung je einmal je Lauf). Die Stichprobe
prüft je Lauf 30 Blöcke tiefer: je 2 × 9 Kacheln und 1 außerhalb, rund **570** Anfragen.

| | Einträge | Anfragen ohne Stichprobe |
|---|---|---|
| `map-wms` | 16 922 | ≈ 101 500 |
| `map-wmts` | 52 | ≈ 310 |
| zusammen | 16 974 | **≈ 102 000** (+ 570 je Lauf) |

Notizen kosten nur die Capabilities: Jeder Dienst ohne EPSG:3857 spart 5 Anfragen.

### 7.2 Zeit je Host [A]

Probe: eine Verbindung, Start alle 1 s; Prüfung: 2 Verbindungen, kein Abstand (`adr/0039` §8.6). Annahmen: Capabilities
1–3 s, Kachel eines WMS 0,3–1,5 s (der Dienst rendert je Anfrage).

- Probe je Host: n × max(1 s, Antwortzeit) ≈ **n × 2 s**.
- Prüfung je Host: n × 5 × Antwortzeit / 2 ≈ **n × 2 s** (bei 0,8 s je Kachel).
- Zusammen etwa **4 s je Dienst und Host**. Ein Host mit 900 Diensten füllt damit allein das Budget eines Laufs
  (`budget_minutes` 60, gemeinsam für Probe und Prüfung); was übrig bleibt, prüft der nächste Lauf.
- Höchstens 32 Blöcke gleichzeitig über alle Hosts (A2). Verteilen sich die 2 000 eines Laufs auf viele Hosts, dauert
  ein Lauf rund 10–20 min; liegen sie auf wenigen, bestimmt der größte Host die Zeit.

Wie sich die Dienste auf Hosts verteilen, weiß nur Ottos Bestand. Der Befehl in §8 zählt es (`hosts.csv`) und misst im
kleinen Lauf die Antwortzeiten (Dauer des Laufs je Zahl).

### 7.3 Läufe und Regel 3

- `per_run` 2 000 je Profil begrenzt: `map-wms` braucht mindestens **9 Läufe**, `map-wmts` einen.
- Regel 3 (5 000 neue Blöcke je Quelle und Lauf) greift damit nie: Ein Lauf bringt höchstens 2 000 + 2 000 Blöcke. Sie
  bleibt Sicherung (A2 F7).
- Notizen warten `retry_days` (7) und höchstens `max_attempts` (3) Versuche; sie zählen in `per_run` mit.

**Vorschlag (F7):** Lauf 0 bei Otto klein und trocken (§8); Lauf 1 im Harvest-Lauf mit `per_run` 2 000 als Probelauf
(die erste Datei bleibt `pending`, A2 F4, nichts wird sichtbar); ab Lauf 2 nach Regeln, je Lauf 2 000, also bis etwa
Lauf 10. Nach Lauf 1 entscheidet `hosts.csv` mit den gemessenen Zeiten, ob `budget_minutes` oder `per_run` anders
gehören.

## 8. Kleiner Probelauf bei Otto (`scripts/local-check.ps1`)

Echte Quellen nur bei Otto. Der Block folgt `docs/lokale-pruefung.md`: Er schreibt nur nach `$out`, startet keinen Dienst
und wendet keine Migration an. **A3 bringt keine Migration** (weder #473 noch #476); die Probe braucht nur den Stand der
Datenbank von `main` nach A2 (Migration 043), den Ottos `catalog-load` aus `main` schon hat. Das Image `harvest-display`
baut der Block aus dem Branch (`run --build`); `local-check.ps1` baut es danach aus dem Branch zurück, auf den es
zurückgeht.

- `hosts.csv`: Einträge je Host und Profil aller veröffentlichten Kartendienste (über alle Lizenzen, Näherung für §7.2),
  gelesen mit `psql` im laufenden Postgres, Trenner Komma. Im Befehl für `sh -c` steht kein `"`: Windows PowerShell 5.1
  reicht es innerhalb eines Arguments nicht maskiert an `docker` weiter (Ottos erster Lauf, 30.11.2026).
- `display.txt`, `display.json`: ein Trockenlauf des Prüfschritts mit höchstens 40 Diensten je Profil und 20 min Budget;
  alles wird zurückgerollt, keine Freigabedatei. Die erste Freigabedatei bleibt damit dem Probelauf im Harvest-Lauf
  vorbehalten (A2 F4).
- `dauer.txt`: Dauer des Trockenlaufs, für die Zeiten in §7.2.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 473 -Name a3-probe
```

<!-- local-check:a3-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('hosts.csv', 'display.txt', 'display.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$sql = @"
SELECT lower(substring(r->>'href' from '^https?://([^/:?#]+)')) AS host,
       CASE WHEN upper(coalesce(r->>'format', '')) LIKE '%WMTS%' OR r->>'href' ~* '[?&]service=wmts' THEN 'map-wmts'
            ELSE 'map-wms' END AS profile,
       count(DISTINCT e.dataset_id) AS entries
FROM public.earthx_listed_entry e, jsonb_array_elements(e.content -> 'earthx:distributions') r
WHERE e.state = 'published'
  AND (upper(coalesce(r->>'format', '')) ~ '^(OGC)?WM(T)?S(SRVC)?$' OR r->>'href' ~* '[?&]service=wmt?s(&|$)')
GROUP BY 1, 2 ORDER BY 3 DESC;
"@
Write-Host 'Hosts zählen (psql) ...'
$hosts = $sql | docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB -A -F , -P footer=off'
if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE" }
$hosts | Out-File -Encoding utf8 (Join-Path $out 'hosts.csv')
Write-Host 'Trockenlauf harvest-display, höchstens 40 Dienste je Profil und 20 min; die Ausgabe folgt Zeile für Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'display.txt'
$start = Get-Date
docker compose --profile harvest run --rm --no-deps -T --build -v "${out}:/run" harvest-display --dry-run --max-per-profile 40 --minutes 20 --json /run/display.json 2>&1 | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "harvest-display endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'display.txt fehlt oder ist leer' }
if (-not (Test-Path -LiteralPath (Join-Path $out 'display.json'))) { throw 'display.json fehlt' }
Get-Content (Join-Path $out 'hosts.csv') -TotalCount 25
```
<!-- /local-check -->

Erwartet: je Profil höchstens 40 Proben; unter „Probe je Profil, Lizenzklasse und Ergebnis“ Blöcke (`block`,
`3857_alias`) und Notizen (`no_3857`, `extent_mismatch` …); geprüfte Blöcke mit `passed`/`failed`/`unchecked`; ein
Stapel `pending` (Trockenlauf, keine Datei). Die Ausgaben nennen Hosts und Zahlen, keine Kennung und keine Adresse.

## 9. Tests

- Capabilities (synthetisch, `tests/fixtures/display/`): WMS 1.3.0 und 1.1.1, Layerwahl (Adresse, einer, oberster,
  mehrdeutig, fehlend), geerbte CRS/Ausdehnung/Stile/Attribution, nur Alias, ohne 3857, Formate, `http`, Nutzer in der
  Adresse, Schlüssel in der Abfrage, `MaxWidth`, Maßstäbe, kein XML, Entität (`defusedxml`), zu groß, Status ≠ 200.
- WMTS: Set 3857 und `GoogleMapsCompatible`, Set ohne 3857, Alias, falsche Maßstäbe, 512er-Kacheln, Kennungen
  `0…`, `00…`, Präfix, unpassend, Limits, REST-Vorlage mit Dimension, nur KVP, keines.
- `TILE_REQUESTS`: BBOX der Kachel in 3857, `CRS` vs. `SRS`, Parameter der Adresse bleiben, Vorlage WMTS.
- Lauf: Probe über einen falschen Gateway eingehängt, `probed` je Klasse, `--max-per-profile`, Befund A11 an der Schwelle.
- PR 2: Route mit jedem Zustand des Eintrags (A1 §5), K4 bei beiden Stellungen von `paid_offer`, gesperrter Host, Zoom
  und Lage außerhalb, Annahme (XML als PNG, zu groß), Cache-Zeit, Log ohne Kennung; Frontend Einheitstests und ein
  Browser-Check mit nachgestellten Antworten.
- Laufen lassen: Tests der geänderten Module, `test_module_boundaries.py`, ruff, lint-imports; PR 2 dazu Typprüfung,
  Lint und die betroffenen Browser-Checks.

## 10. Schnitt in zwei Draft-PRs

1. **PR 1 — Probe und Lauf:** Plan, §7a im A2-Plan, Log; Capabilities und `PROBES`; `TILE_REQUESTS`; Zählung, Obergrenze,
   Befund A11. Damit kann Otto den Probelauf (§8) und den ersten Harvest-Lauf mit A3 fahren; sichtbar wird nichts.
2. **PR 2 — Route und Karte** (zweiter `claude/`-Branch, gestapelt auf PR 1): `servable_block`, Reader, `access`, Route,
   Log-Pfad, Frontend.

Beide liegen über dem Richtwert von 400 Zeilen (Tests und Fixtures eingerechnet); die Abweichung steht im PR.

## 11. Fragen an Otto

**F1 — Abbruchregel 14, zweiter Teil (`extent_mismatch`)?** Die Probe sieht nur die Ressource, nicht den Fußabdruck des
Eintrags; A2 §6.3 hatte die Notiz der Probe zugedacht.
1. Ein Haken im Lauf direkt nach der Probe: Ist die Fläche der Ausdehnung aus den Capabilities mehr als das Zehnfache des
   eigenen Fußabdrucks (`extent_basis` `source`/`place`), Notiz `extent_mismatch`; dazu liest die Warteschlange den
   Fußabdruck mit. Ändert den Lauf, darum **erst nach deiner Antwort gebaut** **(Empfehlung)**
2. Kein eigener Haken: Die Lageprüfung (`outside_not_empty`) fängt einen Dienst, der außerhalb malt; Nachtrag in
   `adr/0039` §8.5, dass Regel 14 Teil 2 so geprüft wird
3. Die Probe bekommt die Zeile des Eintrags (Änderung der Schnittstelle `Probe`)

**F2 — Codes, die EPSG:3857 gleichwertig sind (`EPSG:900913`, `EPSG:102100`, `EPSG:102113`, `EPSG:3785`)?**
1. Wie gebaut: kein Bild, eigene Notiz `no_3857_alias`, in der Zählung ohne EPSG:3857 getrennt ausgewiesen; nach dem ersten
   Lauf entscheidest du mit der Zahl **(Empfehlung)**
2. Annehmen: dieselben Koordinaten, keine Umrechnung; die Anfrage nennt den Code des Dienstes
3. Wie 1, aber ohne eigene Notiz (`no_3857`)

**F3 — Unterbrecher und Plätze je Host für die Kacheln der Route?**
1. Geteilt in Postgres wie `materialize` und Harvest (M5-37): ein Host, den der Harvest pausiert, bekommt auch keine
   Kacheln, und umgekehrt **(Empfehlung)**
2. Je Prozess im Speicher, ohne Postgres je Kachel

**F4 — Cache-Zeit, wenn die Quelle keine nennt?**
1. `no-cache`: nie länger als die Quelle **(Empfehlung)**
2. Feste kurze Zeit (5 min)

**F5 — Wie kommt ein Kartenbild auf die Karte?**
1. Knopf „Show on map“ in der Zeile des Data catalogue, nur bei Einträgen mit `earthx:display`; die Ebene hat Auge, Name,
   Deckkraft, ▲ ▼, Zoom to layer, Entfernen und die Marke „Map image“ **(Empfehlung)**
2. „Add“ wie bei vollen Einträgen ins Search panel (dort gibt es für ein Bild nichts zu suchen)

**F6 — Legende eines Kartenbilds?**
1. Das Bild der Quelle in „Legend“ (eine neue Art neben Klassen und Farbbalken), nicht skaliert über die Breite der
   Legende hinaus **(Empfehlung)**
2. Keine Legende in A3

**F7 — Verteilung auf Läufe (§7.3)?**
1. Lauf 0 klein und trocken bei dir; Lauf 1 Probelauf mit 2 000 je Profil; danach je Lauf 2 000, rund 10 Läufe; nach Lauf
   1 Budget und Menge nach `hosts.csv` und Zeiten prüfen **(Empfehlung)**
2. Ab Lauf 2 je Lauf 4 000 (`per_run`), Regel 3 bleibt Sicherung; halb so viele Läufe, doppelte Last je Host
3. Die ersten drei Läufe mit 500 je Profil

**F8 — WMTS mit 512er-Kacheln oder Matrix-Kennungen ohne Muster?**
1. Notiz `tile_size` bzw. `matrix_ids`, gezählt; bei 52 Diensten erst bauen, wenn die Zahl es lohnt **(Empfehlung)**
2. Jetzt mitbauen

## 12. Umsetzung

- **PR 1** ([#473](https://github.com/oscipal/earthX/pull/473)): Plan, §7a im A2-Plan und Logzeile; `TILE_REQUESTS` für WMS und
  WMTS; `PROBES` mit `discovery/map_capabilities.py`; `probed` je Profil, Lizenzklasse und Ergebnis, „Ohne EPSG:3857“ in
  `anzeige.md`, Befund `A11 UMPROJEKTION`; `--max-per-profile`.
- **PR 2** ([#476](https://github.com/oscipal/earthX/pull/476), gestapelt auf #473): `servable_block`/`servable_hosts`
  async, `readers/mapimage.py`, `access/map_images.py`, `api/map_image_route.py` mit Lifespan, Zugriffslog ohne Kennung,
  `log_paths` in `gateway`; Frontend mit „Show on map“, Ebene „Map image“, Legende als Bild; Browser-Check
  `frontend/e2e/map-image.cjs`.
- **Bekannt:** `earthx:display` im Lesepfad (A1) folgt `paid_offer` erst mit dem nächsten `catalog-load`; bis dahin kann
  „Show on map“ erscheinen, die Route antwortet aber `404` (kein Bild).
- **Nach den Antworten:** F1 als Haken im Lauf (`extent_mismatch`), F2 Codes derselben Projektion als 3857 mit
  `3857_alias`; §8 als Prüfblock `a3-probe` für `scripts/local-check.ps1`.

## 13. Ottos Probelauf vom 30.11.2026 (`a3-probe`, Stand e2f57b74) [M]

95 s, je Profil 40 Proben. 13 Blöcke, davon 7 bestanden, 1 `empty`, 5 `unchecked robots`. Stapel 7 (Trockenlauf);
die Stichprobe (alle 7) hätte ihn mit 2 Fehlschlägen abgelehnt. Die Gateway-Zeilen im Log nennen nur Host und Pfad.

**1. WMTS: 38 von 40 `no_3857`.**
- **Wer:** Laut den Gateway-Zeilen gingen die 40 WMTS-Proben an `isk.geobasis-bb.de` (28) und `services.geo.sg.ch`
  (12); `www.ogd.stadt-zuerich.ch` war in diesem Lauf nicht dabei.
- **Erkennung:** `urn:ogc:def:crs:EPSG::3857`, `urn:ogc:def:crs:EPSG:6.18.3:3857`, `EPSG:3857`, die `http`-Form und
  `WellKnownScaleSet` `…GoogleMapsCompatible` erkannte die Probe schon. **Nicht** erkannt wurde die ältere Form
  `urn:x-ogc:def:crs:EPSG:3857`; das ist behoben (#473, Test für alle Formen).
- **Warum nicht mehr:** Die gezählten `SupportedCRS`-Werte kann ich nicht nennen: Der Lauf hat sie nicht festgehalten,
  und Quellen rufe ich nicht ab. Ab jetzt zählt der Lauf sie je Profil (`note_details`, Abschnitt „Einzelheiten der
  Notizen“ in `display.txt` und `anzeige.md`), ohne Host und Kennung.
- **Erwartung [A]:** Brandenburg und St. Gallen bieten ihre WMTS meist nur in EPSG:25833 bzw. EPSG:2056 an; dann sind die
  Notizen echt.
- **Sonderfall [A]:** `wmts.geo.admin.ch` liefert die Capabilities ohne Zusatz in einem Schweizer System; das Set in
  EPSG:3857 gibt es dort unter einer anderen Adresse der Capabilities. Das wäre eine eigene Regel je Host, nicht Teil von A3.

**2. Stichprobe: 2 von 7 nicht bestanden.**
- **Grund unbekannt:** Er stand bisher nur in der Freigabedatei, die ein Trockenlauf nicht schreibt. Ab jetzt zählt der
  Lauf die tiefere Prüfung je Profil, Ergebnis und Grund (`deep`, Abschnitt „Stichprobe tiefer“).
- **Lücke bei den Maßstabsgrenzen (behoben):** Die Grenzen von WMS 1.3.0 (`Min`/`MaxScaleDenominator`) waren schon
  `min_zoom`/`max_zoom` des Blocks, und Prüfung wie Stichprobe bleiben in diesen Stufen (`check_tiles`). `ScaleHint` von
  WMS 1.1.1 wurde aber nicht gelesen; jetzt wird es (Diagonale eines Pixels → Maßstab bei 0,28 mm). Ein WMS 1.1.1 mit
  `ScaleHint` wurde bisher bei z+1/z+2 außerhalb seiner Stufen geprüft und fiel dort als `empty` durch.
- **Andere mögliche Ursache [A]:** Die Gateway-Zeilen zeigen, dass bei einem Host eine tiefere Stufe abbrach. Ebenen mit
  großen Flächen (Bebauungspläne) können bei z+2 in allen 3 × 3 Kacheln nur eine Farbe zeigen (`monochrome`). Ob das so
  ist, zeigt der nächste Probelauf; die Regel änderte ich erst nach deiner Antwort.

**3. `layer_ambiguous` bei 10 von 40 WMS (25 %).**
- **Hochgerechnet [A]:** rund 4 200 der 16 922 Kartendienste. Bei 40 Proben liegt der Anteil mit 95 % Sicherheit
  zwischen etwa 13 % und 41 %, also 2 200 bis 6 900.
- **Was der nächste Lauf dazu zählt:** je mehrdeutigem Dienst, ob der Titel der Ressource aus CKAN genau einen Layer
  nennt (Titel oder Name, ohne Groß-/Kleinschreibung), und wie viele benannte Layer er hat (≤ 10, ≤ 50, > 50).
- **„Einziger benannter Layer“ und „Wurzel-Layer mit Name“** nimmt die Probe schon (Abbruchregel 5). Mehrdeutig ist
  also nur, was eine unbenannte Wurzel und mehrere benannte Layer hat.
- **Vorschlag:** F9.

**4. `www.geoportal.rlp.de`: 6 723 WMS, 11 Proben `host_resting`.** Die Ursache unten ist falsch; berichtigt in §14.
- **Ursache [A, aus dem Log]:** 10 Antworten, danach 11 Mal „nächster Platz mehr als eine Minute entfernt“. Bei 1 s
  Abstand wäre das nicht passiert. `gateway` hält ein `Crawl-delay` aus `robots.txt` bis 30 s ein, für jede Anfrage an
  den Host. Das Muster passt zu einem Crawl-delay von etwa 6–7 s. Bitte einmal in `https://www.geoportal.rlp.de/robots.txt`
  nachsehen; ich rufe es nicht ab.
- **Anfragen für rlp, erster Durchgang:** 6 723 × (1 Capabilities + 4 Kacheln + 1 Legende) ≈ **40 300**. Danach die
  Nachprüfung alle 30 Tage: 6 723 × 5 / 30 ≈ **1 100 je Tag**.
- **Zeit mit unserer Höflichkeit (1 s Probe, 2 Verbindungen ohne Abstand für Kacheln, 0,25 s je Kachel laut Log):**
  Proben 6 723 s ≈ 1,9 h, Kacheln 33 600 × 0,25 s / 2 ≈ 1,2 h, zusammen **rund 3 h**.
- **Mit Crawl-delay 7 s:** höchstens 86 400 / 7 ≈ **12 300 Anfragen am Tag**. Der erste Durchgang braucht 40 300 × 7 s ≈
  **78 h**. In einem Lauf von 60 min schafft rlp nur rund **85 Einträge**; das wären etwa 80 Läufe nur für rlp.
- **Folge heute:**
  - Jeder Lauf nimmt bis zu 2 000 Einträge, und rund 40 % davon sind von rlp. Die meisten davon enden als
    `host_resting`. Das zählt als Notiz mit Versuch, und nach 3 Versuchen bliebe der Eintrag draußen (Regel 17), obwohl
    nur unser eigener Takt ihn aufgehalten hat.
  - Ein Crawl-delay gilt auch für die Kacheln der Route. Eine Karte von rlp lüde dann eine Kachel alle 7 s, für alle
    Nutzer zusammen.
- **Vorschlag:** F10 und F11.

**5. `unchecked robots` (5).**
- **Was es ist:** Die 5 Blöcke liegen auf einem Host, dessen `robots.txt` den Pfad von `GetMap` verbietet. Probe und
  Prüfung beachten `robots.txt` (`obey_robots`), die Kachelroute ebenso.
- **Was daraus folgt:** `unchecked` kommt nie in einen Stapel. Freigabe, Allowlist und Route verlangen ein bestandenes
  Ergebnis bzw. einen sichtbaren Block. Die Blöcke bleiben `display_review` und werden in jedem Lauf neu gefragt;
  `robots.txt` wird je Host und Lauf einmal gelesen. Ein Test belegt das über drei Läufe (`test_display_run_maps.py`).

**F9 — Mehrdeutige Layer (`layer_ambiguous`, rund 4 200 [A])?**
1. Erst messen: Der nächste Probelauf zählt Titeltreffer und Zahl der Layer; danach entscheidest du. Bei einem
   eindeutigen Titeltreffer würde ich diesen Layer nehmen **(Empfehlung)**
2. Titel aus CKAN gegen Layer-Titel jetzt einbauen. Meine Schätzung [A]: 20–40 % der mehrdeutigen, rund 800–1 700
3. Dazu alle benannten Layer einer unbenannten Wurzel zusammen anfragen (`LAYERS=a,b,…`), höchstens 10. Damit würde der
   ganze Dienst ein Bild; Schätzung [A]: rund die Hälfte der mehrdeutigen

**F10 — Menge je Host?**
1. Je Host und Lauf höchstens so viele Einträge, wie sein Takt im Budget erlaubt. Das ist Budget ÷ (6 Anfragen × Abstand,
   mit Crawl-delay), höchstens 500. Der Rest bleibt „im nächsten Lauf“, ohne Notiz und ohne Versuch. `host_resting`, das
   nur unser eigener Takt auslöst, zählt nicht als Versuch. Für rlp bei 1 s: 500 je Lauf, rund 14 Läufe; bei 7 s: 85 je
   Lauf **(Empfehlung)**
2. Nur eine feste Grenze von 500 je Host und Tag
3. Wie heute (2 000 je Profil, ohne Grenze je Host)

**F11 — Crawl-delay und Kacheln im Browser?**
1. Ein Host mit Crawl-delay über 1 s bekommt kein Kartenbild (Notiz `crawl_delay`), weil die Karte dort unbenutzbar wäre;
   die Route hält Crawl-delay weiter ein. So werden keine Limits eines Anbieters umgangen **(Empfehlung)**
2. Bild trotzdem zeigen; Kacheln kommen so langsam, wie der Host es erlaubt
3. Für Kacheln, die ein Mensch anfragt, Crawl-delay nicht beachten (nur `Disallow`). Das widerspricht „nie Limits eines
   Anbieters umgehen“ und braucht deine ausdrückliche Entscheidung

## 14. Ursache von `host_resting`, Antworten F9–F11 (Otto, 30.11.2026)

**Antworten:** F9 = 1 (erst messen), F10 = 1, F11 = 1 als allgemeine Regel. `robots.txt` von `www.geoportal.rlp.de` hat
weder `Crawl-delay` noch eine Regel für `*` (Otto hat sie gelesen). Die Vermutung in §13 Punkt 4 war falsch.

**Ursache [aus dem Log und dem Code]:**
- **rlp lief sauber.** Die 10 Anfragen an `www.geoportal.rlp.de` gingen im Abstand von 1 s (13:07:13 bis 13:07:22), alle
  mit `200` in 150–250 ms, ohne Wiederholung und ohne `429`.
- **Was `host_resting` auslösen kann:** `gateway` meldet es nur an zwei Stellen.
  - Wenn der gemeinsame Takt in Postgres den nächsten Platz mehr als 60 s entfernt sieht. Dazu führen `Retry-After` oder
    der Unterbrecher nach Fehlschlägen (Timeout, 5xx, 429) oder eine Zeile in `hosts.yaml`.
  - Wenn `robots.txt` des Hosts nicht lesbar ist: Status 5xx, keine Verbindung, Weiterleitung an einen Host außerhalb der
    Allowlist oder an `http`.
- **Was ausscheidet:** `hosts.yaml` hat keine Zeile für rlp. Fehlschläge für den Unterbrecher gab es nicht. Und mit einer
  Verbindung je Host in einem Prozess holt sich jede Anfrage ihren Platz erst kurz vor dem Senden; mehr als 1 s Wartezeit
  entsteht so nicht.
- **Was bleibt:** Der einzige Host im Log mit einer auffälligen `robots.txt` ist `inspire.brandenburg.de`. Er bekam genau
  eine Anfrage, `robots.txt` mit `302`, danach keine mehr. `gateway` folgt der Weiterleitung. Liegt das Ziel außerhalb
  der Allowlist der Probe oder ist es `http`, gilt `robots.txt` als nicht lesbar, und der Host ruht für den ganzen Lauf.
  Jede Probe dort endet sofort mit `host_resting`.
- **Schluss:** `inspire.brandenburg.de` hat 423 Kartendienste (`hosts.csv`, Platz 4). Dass 11 der 40 Proben dort lagen,
  passt; die Zuordnung je Eintrag steht nicht im Log [A].

**Was A3 daran ändert (F10, gebaut):**
- Eine Probe, deren Host ruht oder nicht antwortet, ist jetzt `unchecked` statt `noted`. Sie zählt keinen Versuch und
  kommt im nächsten Lauf wieder. Ein Verbot durch `robots.txt` bleibt eine Notiz (Regel 7).
- Wie mit einer weitergeleiteten `robots.txt` umzugehen ist, ist eine Sicherheitsfrage: F12.

**rlp mit unserer Höflichkeit (keine Zeile in `hosts.yaml`):**
- Je Eintrag 6 Anfragen. Die Probe geht mit einer Verbindung und 1 s Abstand, die Kacheln mit 2 Verbindungen ohne
  Abstand, gemessen 0,15–0,25 s je Antwort.
- **6 723 Dienste:** Proben 6 723 s ≈ 1,9 h, Kacheln und Legende 33 600 × 0,2 s / 2 ≈ 0,9 h, zusammen rund **2,8 h**
  Anfragezeit, **40 300 Anfragen**.
- **Mit F10** (höchstens 500 je Host und Lauf; bei 1 s Abstand passten 600 in 60 min): **14 Läufe**. Je Lauf kommen bei
  rlp rund **3 000 Anfragen** an, verteilt auf etwa 12 min. Bei einem Lauf am Tag sind das 3 000 Anfragen am Tag.
  Danach kommt die Nachprüfung dazu: 6 723 × 5 / 30 ≈ **1 100 am Tag**.
- **Vorschlag: keine Zeile für rlp in `hosts.yaml`.** Die Probe geht schon mit 1 Anfrage je Sekunde, und F10 begrenzt die
  Menge je Lauf.
  - Eine Zeile mit 1 s Abstand für alle Anfragen hätte zwei Folgen:
    - Die 3 000 Anfragen eines Laufs bräuchten 50 min statt 12 min.
    - Die Zeile gälte auch für die Kachelroute (`hosts.yaml` wirkt dort ebenso): Eine Karte von rlp lüde für alle Nutzer
      zusammen nur eine Kachel je Sekunde.

**F11, gebaut:** Ein Host, dessen `robots.txt` ein `Crawl-delay` über `max_crawl_delay` (1 s, `display_rules.yaml`)
verlangt, bekommt kein Kartenbild.
- Die Probe schreibt die Notiz `crawl_delay`.
- Ein Block, dessen Kachel-Host es verlangt, fällt in der Prüfung mit `crawl_delay` durch. Er kommt in keinen Stapel; ein
  sichtbarer wird bei der Nachprüfung verborgen.
- Die Route hält ein Crawl-delay weiter ein. rlp fällt nicht darunter.

**F10, gebaut:**
- `max_per_host: 500` in `display_rules.yaml`.
- Je Host und Lauf höchstens so viele Einträge, wie 6 Anfragen je Eintrag bei seinem Abstand (1 s oder die Zeile in
  `hosts.yaml`) in `budget_minutes` passen, höchstens 500.
- Der Rest bleibt „im nächsten Lauf“, ohne Notiz.

**F9, gebaut (Messung):** Der nächste Probelauf zählt bei `layer_ambiguous` Titeltreffer und Zahl der Layer (§13 Punkt 3).

**F12 — Weiterleitung von `robots.txt` an einen anderen Host?** Betrifft mindestens `inspire.brandenburg.de` (423 Dienste).
Das Ziel der Weiterleitung kannst du im Browser sehen; ich rufe es nicht ab. RFC 9309 §2.3.1.2 verlangt, mindestens fünf
Weiterleitungen einer `robots.txt` zu folgen.
1. `gateway` folgt bei `robots.txt` bis zu fünf Weiterleitungen auch an einen Host außerhalb der Allowlist, nur über
   `https` und an öffentliche Adressen. Gelesen wird nur `robots.txt`, nichts geht weiter. Das lockert die Allowlist für
   diesen einen Pfad und braucht deine Entscheidung **(Empfehlung)**
2. Nur innerhalb derselben Domain folgen (z. B. `inspire.brandenburg.de` → `www.brandenburg.de`), sonst wie 3
3. Wie heute: Der Host ruht, seine Dienste bleiben ohne Bild und werden jeden Lauf neu gefragt (`unchecked`)

## 15. Zweiter Probelauf ohne Ausgabe, `421` (Otto, 30.11.2026)

**Lauf um 14:58 ohne Ausgabe [A, aus `lauf.txt` und `scripts/local-check.ps1`]:**
- **Was `lauf.txt` zeigt:** Weder „Block fertig.“ noch eine Zeile „FEHLER“ steht darin. `local-check.ps1` schreibt die
  eine nach einem Block mit Exit-Code 0 und die andere nach jedem Fehler. Beide fehlen, aber der `finally`-Teil lief
  (Rückwechsel, Images neu gebaut).
- **Schluss:** Das passt nur zu einem Abbruch von außen, etwa Strg+C oder einem geschlossenen Fenster: Dann laufen
  `finally`-Blöcke, `catch` nicht.
- **Warum es nach einem Hänger aussah:** Der alte Block hielt die ganze Ausgabe von `docker compose run` in einer Variablen
  und zeigte sie erst am Ende. Bis zu 20 min war deshalb nichts zu sehen.
- **Der Block jetzt:**
  - löscht am Anfang die alten Ausgaben in `$out`;
  - schreibt die Ausgabe des Laufs Zeile für Zeile in `display.txt` und ins Fenster;
  - ruft `run` mit `-T` auf (kein TTY);
  - endet mit Fehler, wenn `display.txt` fehlt oder leer ist oder `display.json` fehlt.

**`421 Misdirected Request` [P, `gateway/client.py`]:**
- **Wie es dazu kam:** `gateway` verbindet zur vorab geprüften IP-Adresse und schickt den Namen als SNI und im `Host`-Kopf
  mit. Der Verbindungspool von `httpx` hielt seine Verbindungen aber nach dieser Adresse.
- **Folge:** Liegen mehrere Hosts auf derselben Adresse, wie die Brandenburger `geoportal-*.de`, ging die Anfrage an
  Host B über die offene TLS-Verbindung von Host A. Der Server sah SNI A und `Host` B und antwortete `421`. Wer zuerst
  kam, bekam eine Antwort, wie `www.geoportal-schoenwalde-glien.de`. HTTP/2 ist nicht im Spiel, `gateway` spricht
  HTTP/1.1.
- **Behoben (#473):**
  - Jeder Host hat einen eigenen Pool.
  - Kommt trotzdem ein `421`, bekommt der Host einen neuen Pool, und die Anfrage geht einmal neu. Das zählt nicht für den
    Unterbrecher.
  - Ein `421` auf `robots.txt` erlaubt nicht mehr alles, der Host ruht dann für den Lauf.
  - Im Prüfschritt ist ein bleibendes `421` `unchecked` (`misdirected`), ohne Versuch und nicht als Fehler des Dienstes.
- **Betroffen:** rund 2 450 WMS an den Brandenburger `geoportal-*.de`-Hosts (`hosts.csv`).

**F12 = 1 (Otto, 30.11.2026), gebaut:**
- `gateway` folgt einer `robots.txt`, die weiterleitet, bis zu fünf Mal, auch an einen Host außerhalb der Allowlist
  (RFC 9309 §2.3.1.2).
- Jeder Schritt geht nur über `https` an eine öffentliche Adresse, wie jede andere Anfrage.
- Gelesen werden nur die Regeln; der fremde Host bleibt für jede andere Anfrage gesperrt.
- Eine Weiterleitung an `http`, an eine private Adresse oder über fünf Schritte hinaus lässt den Host weiter ruhen.

## 16. Dritter Probelauf (16:45, Stand 2ad78cbe): Schutz und mehrdeutige Layer

Kein `421` und kein `host_resting` mehr; `inspire.brandenburg.de` wurde geprüft; 23 Blöcke aus 40 WMS. Es entstand kein
Stapel, weil der Schutz das ganze Profil traf: „profile map-wms: bestanden 16, durchgefallen 1, ohne Antwort 6“.

**Schutz, berichtigt (Otto, 30.11.2026):**
- **Die Regel:** Der Schutz je Profil ist beabsichtigt. `adr/0039` §8.4 Regel 2 lautet „fallen bei einem Host oder Profil
  in einem Lauf mindestens 25 % von mindestens 20 Blöcken durch“, und A2 hat für beide dieselbe Schwelle genommen.
- **Das war zu streng, in drei Punkten:**
  1. Ein Verbot durch `robots.txt` (`unchecked robots`) zählte als Fehlschlag. Es ist die Entscheidung des Anbieters und
     zählt jetzt nie.
  2. Andere Ergebnisse ohne Antwort (keine Verbindung, `429`, `5xx`, ruhender Host) zählen erst ab `guard_min_unanswered`
     (5) je Host bzw. Profil.
  3. Ein ganzes Profil wird nur bei breitem Versagen geschützt: mindestens `guard_profile_min_checked` (200) Ergebnisse im
     Lauf, davon mindestens `guard_profile_failed_share` (50 %) durchgefallen oder ohne Antwort. Der Schutz je Host bleibt
     bei 20 und 25 %.
- **Folge:** Ottos dritter Lauf wäre damit nicht geschützt gewesen; ein Test bildet ihn nach.
- **Bei 2 000 Diensten je Lauf:** Die Profilschwelle greift erst, wenn rund 1 000 durchfallen. Das sind viele Hosts
  zugleich, also eher ein Fehler unserer Prüfung als vieler Anbieter.

**F14 — Schwelle für den Schutz eines ganzen Profils?**
1. Wie gebaut: mindestens 200 Ergebnisse und mindestens 50 % durchgefallen oder ohne Antwort **(Empfehlung)**
2. Zusätzlich: mindestens 10 verschiedene Hosts mit Fehlschlägen, damit ein großer Host allein nie das Profil sperrt
3. Den Schutz je Profil streichen, nur je Host (braucht einen Nachtrag zu `adr/0039` §8.4 Regel 2)

**Mehrdeutige Layer im Lauf:**
- 13 WMS waren mehrdeutig. Bei keinem trifft der Titel aus CKAN einen Layer (`no_title_match` 13), und 12 davon haben
  höchstens 10 benannte Layer.

**F13 — WMS mit unbenannter Wurzel und höchstens 10 benannten Layern als Ganzes zeigen?**

*Folgen, wenn ja:*
- **Anfrage:** `LAYERS` mit den obersten benannten Layern in der Reihenfolge der Capabilities. Ein benannter Layer, der
  in einem benannten Layer liegt, kommt nicht dazu, sonst malte der Dienst ihn doppelt. Laut WMS liegt der erste Layer
  der Liste zuunterst.
- **Koordinatensystem:** Jeder dieser Layer muss EPSG:3857 (oder einen Alias) haben, sonst `no_3857` für den Dienst.
- **Ausdehnung:** die Vereinigung der Ausdehnungen. Fehlt eine, gilt der Fußabdruck des Eintrags.
- **Zoomstufen:** von der kleinsten Untergrenze bis zur größten Obergrenze der Layer. Bei einer Stufe, in der nur ein
  Teil der Layer malt, zeigt das Bild eben diesen Teil.
- **Legende:**
  - Eine `LegendURL` gibt es nur je Layer und Stil; für das Bild als Ganzes gibt es keine. Der Block bekommt also keine
    Legende und auch keinen Ersatztext.
  - Mehrere Legenden untereinander zu zeigen, wäre eine eigene Erweiterung der Legende, nicht Teil von F13.
- **Attribution:** die des ersten Layers, sonst der Vermerk der Lizenz.
- **Probe und Prüfung:** unverändert. Das Bild wird geprüft wie jedes andere (nicht leer, nicht einfarbig, Lage,
  Stichprobe). Ein Dienst, dessen Layer zusammen außerhalb der Ausdehnung malen, etwa mit einer Hintergrundkarte als
  Layer, fällt in der Lage durch.
- **Zählung:** Der Lauf zählt diese Blöcke getrennt als `whole_service`, damit du siehst, wie viele es sind und wie sie
  durch die Prüfung kommen.
- **Hochgerechnet [A]:** 12 von 13 mehrdeutigen, rund 90 %. Bei rund 4 200 mehrdeutigen im Bestand wären das bis zu
  3 800 Dienste mehr; wie viele davon die Prüfung bestehen, zeigt erst ein Lauf.
- **Regel:** Abbruchregel 5 (`adr/0039` §8.5) bekommt einen Nachtrag: „… sonst höchstens 10 oberste benannte Layer
  zusammen“.

*Optionen:*
1. Ja, wie oben, höchstens 10 Layer, ohne Legende, gezählt als `whole_service` **(Empfehlung)**
2. Ja, aber höchstens 5 Layer (weniger Last je Kachel beim Dienst, weniger Dienste)
3. Nein, sie bleiben gelistet

## 17. Vierter Probelauf (17:05, Stand 69d499a0) und Antworten F13, F14 (Otto, 30.11.2026)

Kein Schutz mehr, Stapel 16 (govdata), 232 s für 80 Dienste. Die tiefere Stichprobe hätte den Stapel abgelehnt:
`failed empty` 2, `passed` 14, erlaubt ist 1.

**F13 = 1, gebaut:**
- **Wann:** Ein WMS mit unbenannter Wurzel und 2 bis 10 obersten benannten Layern ist ein Block für den ganzen Dienst.
- **Anfrage:** `LAYERS` in der Reihenfolge der Capabilities; ein benannter Layer innerhalb eines benannten kommt nicht dazu.
- **Ohne Legende.** Ausdehnung und Zoomstufen aus der Vereinigung, die Attribution des ersten Layers.
- **Zählung:** Der Lauf zählt sie als `whole_service` (unter einem Alias als `whole_service_3857_alias`).
- **Über 10 Layer** bleibt es `layer_ambiguous`.
- **Vermerk:** `adr/0039` §8.5 Abbruchregel 5 braucht einen Nachtrag: „… sonst höchstens 10 oberste benannte Layer
  zusammen (A3 F13)“.

**F14 = Alternative 2, gebaut:**
- **Regel:** Ein ganzes Profil wird nur geschützt, wenn alle drei Bedingungen zutreffen:
  - mindestens 200 Ergebnisse;
  - mindestens 50 % durchgefallen oder ohne Antwort;
  - Fehlschläge bei mindestens 10 Hosts (`guard_profile_min_hosts`).
- **Folge:** Ein einzelner großer Host wie rlp sperrt nie das ganze Profil; dafür gibt es den Schutz je Host.
- **Vermerk:** `adr/0039` §8.4 Regel 2 braucht einen Nachtrag. Der Schutz je Host bleibt bei 20 Ergebnissen und 25 %;
  je Profil gilt die Regel oben. Ein Verbot durch `robots.txt` zählt nie, andere Ergebnisse ohne Antwort erst ab 5.

**Stichprobe nur unter Kacheln mit Inhalt (gebaut):**
- **Wie es jetzt geht:** Die tiefere Prüfung nimmt je weiterer Zoomstufe nur Kacheln, die unter einer Kachel der Stufe
  darüber liegen, die etwas zeigt. Es sind deren Kinder, am nächsten zur Mitte zuerst, höchstens 9 wie bisher.
- **Wann eine Stufe als leer durchfällt:** erst, wenn keine dieser Kacheln etwas zeigt.
- **Warum:** Eine Ebene aus Punkten (Kitas, Ruinen, Parks) ist bei hohem Zoom in den meisten Kacheln zu Recht leer. Das
  alte 3 × 3-Raster um die Mitte traf sie dort oft nicht.
- **Was der Lauf zählt:**
  - wie oft die Stichprobe Kacheln unter leeren Eltern ausließ (`deep_narrowed` je Profil);
  - was in der Stichprobe nicht bestand, je Host, Profil und Grund (`deep_missed`).
- **Welche zwei es im Lauf um 17:05 waren**, kann ich nicht sagen. Die Ausgabe dieses Laufs liegt mir nicht vor, und die
  Gründe je Host zählte der Lauf bis jetzt nicht. Die Layer-Art steht in keiner Ausgabe; der Host steht ab jetzt in
  `deep_missed`.
