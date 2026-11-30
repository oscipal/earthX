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
$hosts = $sql | docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB -A -F , -P footer=off'
if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE" }
$hosts | Out-File -Encoding utf8 (Join-Path $out 'hosts.csv')
$start = Get-Date
$lines = docker compose --profile harvest run --rm --no-deps --build -v "${out}:/run" harvest-display --dry-run --max-per-profile 40 --minutes 20 --json /run/display.json 2>&1
$code = $LASTEXITCODE
$lines | ForEach-Object { "$_" } | Out-File -Encoding utf8 (Join-Path $out 'display.txt')
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
Get-Content (Join-Path $out 'display.txt') -Tail 60
if ($code -ne 0) { throw "harvest-display endete mit Exit-Code $code" }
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
