# A24 — Typwahl bei WFS/OAPIF mit mehreren Objekttypen

- **Aufgabe:** Auftrag von Otto vom 19.12.2026, A24 PR 1: Plan und Zählblock, noch kein Bau. Bezug: Plan A4b
  (`a4b-a12c-vektoren.md` §4.2, §10b, F15), Probe aus #564/#578, Harvest-Lauf vom 19.12.2026. Otto am 19.12.2026:
  Anzeige hat Vorrang, Processing tritt zurück.
- **Nummer:** A24 ist für diesen Inhalt vergeben (A4b F15, Otto 17.12.2026: „erst zählen, nichts bauen“). Steht in
  PR-Titel und Log-Zeile.
- **Stand 19.12.2026, PR 1:** Geändert sind dieser Plan, eine Zeile im Entscheidungslog und ein **nur lesendes
  Zählwerkzeug** `discovery/type_survey.py` mit Tests und einer synthetischen Fixture. Es greift nicht in Probe, Schritt
  oder Harvest ein; die Typwahl selbst ist unverändert (Bau = PR 2, §6). Keine Migration. Draft-PR
  [#592](https://github.com/oscipal/earthX/pull/592).
- **Grundlage:** `adr/0002`; `adr/0039` §8.5; `KLAERUNGEN.md` B8 (nur über `gateway`); `docs/lokale-pruefung.md`;
  Plan A4b §4.2 (F3), §10b, §13c; Takt je Adresse (`plans/querschnitt/takt-je-adresse.md`); Code auf `main` (baaacab).
- **Keine Quelle abgerufen** (`adr/0002`). Die Tests laufen gegen erfundene Capabilities unter `example.org`.

Belegstufen wie in `adr/0039`: **M** in dieser Sitzung gemessen (nur Tests mit erfundenen Antworten und Zeilen),
**P** im Repo gelesen (mit Pfad), **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Heute (§1):** Die Probe nimmt den Typ aus der Adresse, sonst den einzigen, sonst den Typ, dessen Titel oder Name
   **genau gleich** dem Titel der **Ressource** ist. Die Ressource ist die Distribution des Eintrags, nicht der
   Eintrag: verglichen wird mit ihrem Titel (bei CKAN der Name der Ressource), nie mit dem Titel des Eintrags, seinen
   Schlagworten oder seiner Kennung. Der Probelauf `vector_service_trial_probe` gibt gar keinen Titel mit; dort endet
   jeder Dienst mit mehreren Typen ohne Typ in der Adresse als `type_ambiguous no_title_match`.
2. **Warum alle 35 scheitern [A, zu prüfen in §3]:** Der Titel einer Distribution benennt meist den Zugang („WFS“,
   „Download-Dienst“), nicht einen Typ; ein Typtitel wie „Bebauungspläne“ oder ein Typname wie `BP_Plan` ist ihm nie
   gleich. Der Zählblock misst das (`resource_title`: `none`, `generic`, `specific`).
3. **Zählblock `a24-typen` (§3):** nimmt die Einträge mit `type_ambiguous` aus der Datenbank, höchstens einen Dienst je
   Host, und holt je Dienst nur GetCapabilities über `gateway` (Takt je Adresse, `robots.txt`, Budget 40 Dienste und
   15 Minuten). Er zählt Typen, Muster der Typnamen (XPlan, INSPIRE, ein Namensraum), Metadaten-Links, Filter und je
   Eintrag, welcher Schlüssel (Kennung, Titel, Schlagwort) genau einen Typ träfe, dazu wie viele Einträge sich einen
   Dienst teilen. Ausgabe nur Hosts, Codes und Zahlen.
4. **Optionen (§4):** O1 Titel und Schlagworte des Eintrags mitgeben; O2 Abgleich über Kennung/UUID im
   `MetadataURL`; O3 XPlan-Regel mit Filter je Plan; O4 alle Typen eines kleinen Dienstes als Ebenen eines Blocks;
   O5 Dienste mit sehr vielen Typen auslassen.
   **Vorläufige Empfehlung:** O1 und O2 zusammen in PR 2 (keine zusätzliche Anfrage, keine Migration), O5 für den Rest;
   O3 und O4 nur, wenn die Zählung sie trägt (Schwellen in §4.2).
5. **Fragen F1–F5 (§5)**, je mit Empfehlung. **Schnitt (§6):** PR 2 nach Merge und Zählung, eigene Session.

---

## 1. Wie die Probe heute einen Typ wählt (aus dem Code)

**Ablauf [P]:**

- Der Schritt gibt der Probe die Ressource, die die Warteschlange gewählt hat: das erste erkannte Element aus
  `earthx:distributions`, das ihre Filter übersteht (`https`, ohne Nutzer, Passwort oder Schlüssel, Host nicht in
  `blocked.yaml`; `display_queue.py` `_decide`), an `display_run.py:437` `probe(candidate.resource, …)`.
- Ein solches Element hat nur `href`, `format`, `media_type` und `title` (`report.py:219`). Bei CKAN-Quellen ist
  `title` der Name der Ressource (`ckan.py:369`, `name` oder `title` der Ressource), nicht der Titel des Datensatzes.
- `probe_vector_service` liest daraus `title` (`display_probe.py:350`). `read_wfs` bzw. `read_oapif` rufen
  `_chosen(names, wanted, title)` (definiert in `feature_capabilities.py:156`, gerufen in `:238` und `:357`).
- Die Kennung des Datensatzes (DCAT `identifier`) steht nur in der Zwischenform des Funds
  (`earthx_record_state.extracted`, `ckan.py` `_identifier`), nicht in `content` des Eintrags. Die Probe sieht sie nicht.

**Regel `_chosen` (F3 aus A4b) [P]:**

1. **`typeName`/`typeNames` in der Adresse:** genau dieser Typ, mit oder ohne Präfix. Mehrere Namen geben
   `type_ambiguous address_many`, ein unbekannter gibt `type_missing`.
2. **Sonst genau ein Typ:** dieser.
3. **Sonst** der Typ, bei dem `_key(Titel der Ressource)` gleich `_key(lokaler Name)` oder `_key(Typtitel)` ist.
   - `_key` faltet nur Groß-/Kleinschreibung und Leerraum (`map_capabilities.py:377`).
   - Es ist ein Vergleich auf Gleichheit, kein Teilstring.
   - Passt genau ein Typ, wird er genommen.
4. **Sonst** die Notiz `type_ambiguous` mit `no_title_match` und der Größe (`types_le_10`, `types_le_50`, `types_gt_50`).
   `no_title_match` steht auch dann, wenn zwei Typen passen.

Für OAPIF gilt dieselbe Regel auf die Collections.

**Warum alle 35 scheitern:**

- **Probelauf `a4b-seiten` (26 von 40) [P]:** `vector_service_trial_probe.py:150` gibt der Probe nur
  `{"href", "format"}`. Der Titel ist leer, Schritt 3 trifft nie. Jeder Dienst mit mehreren Typen ohne Typ in der
  Adresse endet als `no_title_match`. Das ist ein Fehler des Probelaufs, nicht der Dienste; PR 2 behebt ihn (§6).
- **Harvest (35 von 35) [A]:** Der Schritt gibt den Titel der Ressource mit. Nach Schritt 3 hieße das: Bei keinem der
  35 Dienste ist der Ressourcentitel gleich dem Titel oder Namen eines Typs. Vermutete Ursache: Der Titel der Ressource
  nennt den Zugang („WFS“, „WFS-Dienst …“, „Download-Dienst“), oder er fehlt. Typtitel tragen Fachbegriffe
  („Bebauungspläne“, „Flurstücke“), Typnamen Klassennamen (`BP_Plan`, `cp:CadastralParcel`).
- **Größen:**
  - 20 der 35 haben mehr als 50 Typen. Dort hilft kein Titel, der nur zu einem Typ des Dienstes passen soll, wenn der
    Eintrag den ganzen Dienst meint.
  - 15 haben höchstens 10 Typen; nach der Probe meist Brandenburger Geoportale (Vermutung XPlan, A4b §10b).

Wie das WMS-Gegenstück es löst: `_choose_wms` nimmt bei bis zu 10 obersten benannten Layern alle zusammen
(`MAX_WHOLE_LAYERS`, `map_capabilities.py:51`, `:408`). Für WFS gibt es das nicht; ein Vektor-Import liest genau einen
Typ (`FeatureService.pages`).

## 2. Was die Zahlen schon sagen

| Quelle | Befund |
|---|---|
| Harvest 19.12.2026 (`docs/harvest/laeufe/2026-12-19/anzeige.md`) | 35 `type_ambiguous`, alle `no_title_match`; 20 `types_gt_50`, 15 `types_le_10`, keine dazwischen; 34 davon K1 |
| Harvest 17.12.2026 | 95 `type_ambiguous`, alle `no_title_match` (33 `types_gt_50`) |
| Probe `a4b-seiten` 19.12.2026 (Otto, 40 Proben, je Host eine) | 26 `type_ambiguous no_title_match`; weitere Codes: `wfs_version` 2, `capabilities_invalid` 2, `paging_missing` 1, `capabilities_http` 1; 4 Entwürfe, alle 1 Seite |
| Folge | Paging über mehrere Seiten (A4b PR 2) ist an echten Diensten ungeprüft: Die Dienste mit vielen Objekten hängen fast alle an der Typwahl |

- **Größe nach Host (Probe):**
  - `types_gt_50`: z. B. `geodienste.hamburg.de`, `wfs.geo.sh.ch`.
  - `types_le_50`: `gdi.berlin.de`, `geoportal.saarland.de`, `www.geoportal-schwedt.eu`.
  - `types_le_10`: vor allem Brandenburger `www.geoportal-<ort>.de`, dazu `inspire.govconnect.de`, `luis.sachsen.de`,
    `geodienste.sachsen.de`, `inspire.brandenburg.de`, `ows.geo.tg.ch`, `map.stadtluzern.ch`.
- **Offen ist,**
  - ob die Typen einem Muster folgen,
  - ob ein Schlüssel des Eintrags einen Typ trifft,
  - ob ein Dienst für viele Einträge derselbe ist.

  Das misst §3.

## 3. Zählblock `a24-typen`

### 3.1 Was er tut

- **Auswahl (nur lesend, `SET default_transaction_read_only = on`):**
  - Er liest die Einträge mit einer Prüfung `vector-service` und Grund `type_ambiguous` (`earthx_display_check`, Art
    `vector`), veröffentlicht. Das sind alle aus den letzten Läufen, nicht nur aus dem vom 19.12.: Eine Notiz bleibt
    stehen, bis `retry_days` um ist.
  - Dazu je Eintrag die Kennung (`identifier`) und die Landing Page aus `earthx_record_state.extracted`.
  - Die Ressource ist die erste, die das Profil `vector-service` erkennt und die die Warteschlange nehmen könnte: auf
    dem Host der Prüfung (`earthx_display_check.host`), `https`, ohne Nutzer, Passwort oder Schlüssel in der Adresse
    (`_open`, Abbruchregel 2), Host nicht in `blocked.yaml` (Stand des Images, also des Branches).
  - Einträge werden je **Dienst** gruppiert. Dienst heißt: gleiche Adresse der Capabilities, d. h. die Adresse ohne
    die Parameter einer Anfrage und ohne `TYPENAME(S)` (`wfs_capabilities_url`), bzw. die Liste der Collections.
- **Höchstens ein Dienst je Host:** der mit den meisten solchen Einträgen. Die Hosts kommen nach Zahl der Einträge,
  höchstens `--max-services` (40, Grenze 60).
- **Anfragen:**
  - Je Dienst eine Anfrage, GetCapabilities bzw. `/collections`. Sonst nichts: kein `DescribeFeatureType`, keine Zahl,
    keine Seite.
  - Über `gateway` mit der Policy der Probe des Schritts (`display_policy`, `probe=True`):
    - eine Verbindung je Host, mindestens 1 s und die Zeile in `hosts.yaml`;
    - Takt je Adresse (`group_by_address`);
    - `robots.txt` mit Crawl-delay, Schutz je Host (`guard`), höchstens 2 MB;
    - `429` wird nicht wiederholt.
  - 5 Dienste zugleich, jeder auf einem anderen Host.
  - Nach `--max-minutes` (15) fragt er nichts mehr; der Rest heißt `not_asked`.
  - Die Pfade stehen nicht im Log (`log_paths=False`), wie im Probelauf.
- **Keine Schreibvorgänge:** weder Postgres noch Objektspeicher; die Adressen bleiben im Prozess.
- **Kosten:** je Dienst eine Anfrage, also bis zu 40, plus je Host einmal `robots.txt`. Wie in der Probe des Schritts
  wiederholt `gateway` einen `5xx` und folgt bis zu 3 Weiterleitungen; die Zahl ist daher keine harte Obergrenze, bleibt
  aber unter einem Probelauf `a4b-seiten`.

### 3.2 Was er zählt (je Dienst, ohne Adresse, Typname, Titel, Schlagwort, Kennung)

| Feld | Bedeutung |
|---|---|
| `host`, `service` | Host, `wfs` oder `oapif` |
| `entries_ambiguous`, `entries_on_service` | Einträge mit `type_ambiguous` an diesem Dienst; alle veröffentlichten Einträge mit diesem Dienst |
| `code` | `ok` oder warum nicht: `capabilities_http`, `capabilities_invalid`, `type_missing`, `robots`, `gateway`, `host_resting`, `address_busy`, `not_asked`, … |
| `types`, `size` | Zahl der Typen; `types_le_10`/`_le_50`/`_gt_50` wie die Notiz |
| `pattern` | `xplan` (mindestens die Hälfte der Typen heißt `BP_`, `FP_`, `SO_`, `RP_`, `LP_` oder liegt in einem XPlan-Namensraum), `inspire` (mindestens die Hälfte in einem Anwendungsschema unter `inspire.ec.europa.eu/schemas/`), `no_prefix` (kein Typ mit Präfix; jeder OAPIF), `one_namespace` (alle Typen unter einem Präfix; bei MapServer `ms:` und einem GeoServer-Workspace der Normalfall, sagt allein nichts über „ein Typ je Ebene eines Portals“), sonst `mixed` |
| `xplan_types`, `xplan_plans` | Typen nach XPlan; davon Plan-Klassen (`…_Plan`) |
| `inspire_types`, `inspire_themes` | Typen in INSPIRE-Schemata (Namensraum beginnt mit `http(s)://inspire.ec.europa.eu/schemas/`); die Kürzel der Themen aus einer festen Liste (`cp`, `au`, …), alles andere als `other`, nie ein fremder Text |
| `prefixes` | Zahl der Präfixe |
| `types_with_title`, `_keywords`, `_metadata` | Typen mit Titel, Schlagworten, `MetadataURL` |
| `metadata_links` | verschiedene Metadaten-Links über alle Typen: `0`, `1` (der ganze Dienst ist ein Datensatz), `many` |
| `datasets`, `entries_in_datasets` | Kennungen in INSPIRE `SpatialDataSetIdentifier`; Einträge, deren Kennung dort steht |
| `filter_equal`, `resource_id` | Filter auf eine Eigenschaft (`PropertyIsEqualTo`, `ImplementsMinStandardFilter`/`StandardFilter`) bzw. nach Kennung (`ImplementsResourceId`, `Id_Capabilities`); `null` bei OAPIF (die Collections sagen es nicht; in den Summen `filter_unknown`) |
| `resource_title` | je Eintrag der Titel der Ressource: `none`, `generic` (nur Wörter des Zugangs wie „WFS“, „Download-Dienst“), `specific` |
| `rules` | je Regel (§3.3) die Einträge mit `one`, `many` oder `none` passenden Typen |
| `first_one` | je Eintrag die erste Regel in der Reihenfolge von §3.3, die genau einen Typ trifft, sonst `none` |

**Summen** (`totals`): Codes, Größe × Muster, Regeln, `first_one`, Filter, Metadaten-Links und wie viele der Einträge
mit `type_ambiguous` an den gefragten Diensten hängen.

**Ein Dienst, viele Einträge (`shared`):** Über **alle** veröffentlichten Einträge mit einem WFS/OAPIF zählt der Block
nur aus der Datenbank, ohne Anfrage, wie viele Dienste wie viele Einträge haben: 1, 2–5, 6–20, 21–100, über 100,
gesamt und je Quelle.

### 3.3 Regeln, die einen Typ nennen könnten

Je Eintrag und Regel zählt der Block die Typen, die passen. Die Reihenfolge ist die, in der eine Regel sie versuchen
würde.

| Regel | passt, wenn |
|---|---|
| `uuid` | eine UUID aus Kennung, Quellseite oder Landing Page des Eintrags steht in `MetadataURL`, Name, Titel oder Schlagwort des Typs (mit oder ohne Bindestriche) |
| `identifier` | die Kennung (nur Buchstaben und Ziffern, mindestens 8) steht in `MetadataURL`, Name oder Titel |
| `resource_title` | **die Regel von heute:** Titel der Ressource gleich Titel oder lokalem Namen |
| `entry_title` | Titel des Eintrags gleich Titel oder lokalem Namen (`_key` wie heute) |
| `keyword` | ein Schlagwort des Eintrags gleich Titel oder lokalem Namen |
| `title_part` | Titel des Eintrags enthält Titel oder Namen des Typs oder umgekehrt (nur Buchstaben und Ziffern, mindestens 5) |

### 3.4 Prüflauf

Er läuft im Image `worker` des Branches (`docker compose run --rm --no-deps --build`), wie `a4b-seiten`. Danach baut
`local-check.ps1` das Image von `main` zurück. Die Datenbank wird nur gelesen. Ausgaben nur nach `$out`.

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 592 -Name a24-typen`

<!-- local-check:a24-typen -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('typen.txt', 'typen.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Typen-Zaehlung: je Dienst mit type_ambiguous nur GetCapabilities, hoechstens 40 Dienste, je Host einer, 15 min ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'typen.txt'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker python -m earthx.discovery.type_survey --max-services 40 --max-minutes 15 --json /run/typen.json 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Typen-Zaehlung endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'typen.txt fehlt oder ist leer' }
if (-not (Test-Path -LiteralPath (Join-Path $out 'typen.json'))) { throw 'typen.json fehlt' }
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartung [A]:**

- **Kopfzeile:** Einträge mit `type_ambiguous` und Dienst (aus 17.12. und 19.12. zusammen, also mehr als 35) und die
  Zahl der Dienste.
- **Je Dienst eine Zeile:** Host, Einträge (am Dienst), Typen und Muster, Typen mit Metadaten, Filter, erste Regel.
- **Summen:** Codes, Größe × Muster, `first_one`, je Regel `one`/`many`/`none`, die Verteilung „Einträge je Dienst“
  gesamt und je Quelle.
- **Vermutung, die der Lauf bestätigt oder widerlegt:**
  - Bei den kleinen Brandenburger Diensten ist `pattern` `xplan`, mit Filter, und viele Einträge teilen einen Dienst.
  - Bei Hamburg und Schleswig-Holstein sind es viele Typen unter einem Präfix (`one_namespace`) und ein Dienst für
    viele Einträge.
  - `resource_title` ist fast nur `generic` oder `none`.
- **Dauer:** wenige Minuten, höchstens 15 plus Bau des Images.
- Bitte `typen.txt` und `typen.json` anhängen.

## 4. Optionen

### 4.1 Übersicht

| | Option | Anfragen | Wirkung | Aufwand, Risiko |
|---|---|---|---|---|
| O1 | Titel und Schlagworte des **Eintrags** an die Probe geben, neben dem Titel der Ressource; Regel bleibt „genau gleich, genau ein Typ“ | keine zusätzliche | trifft, wo ein Eintrag einen Typ meint und ihn so nennt (`entry_title`, `keyword`) | klein: `display_queue.read_rows` liest dazu Titel und Schlagworte aus `content` (zwei Felder mehr in `_ROWS`); der Probelauf gibt sie auch mit |
| O2 | Abgleich über **Kennung**: UUID der Kennung (oder Landing Page) in `MetadataURL` eines Typs | keine zusätzliche | genau, wo Dienste je Typ auf die Metadaten des Datensatzes zeigen (INSPIRE-Leitfaden für Download-Dienste) | klein bis mittel: Kennung aus `earthx_record_state` per Join in `read_rows`, keine Migration; Fehltreffer nur bei gleicher UUID |
| O3 | **XPlan-Regel:** Plan-Typ (`BP_Plan`, `FP_Plan` …) plus Filter auf den Plan des Eintrags | +1 (`DescribeFeatureType`) in der Probe; `FILTER` in jeder Seite | ein Eintrag je Plan sieht nur seinen Plan; ohne Filter zeigte jeder Eintrag alle Pläne des Dienstes | groß: Eigenschaft des Plans je Dienst finden, Filter in Block-Adresse und Import, Fassung je Filter; nur wo `filter_equal` |
| O4 | **Alle Typen** eines kleinen Dienstes als Ebenen eines Blocks (Obergrenze 10 wie `MAX_WHOLE_LAYERS`) | Seiten je Typ | wie WMS; sinnvoll nur, wenn der Dienst **einen** Eintrag bedient (`entries_on_service` 1) oder alle Typen einen Metadaten-Link teilen (`metadata_links` 1) | mittel: Import liest mehrere Typen in ein GeoPackage, Stil je Ebene; Seitenbudget je Typ |
| O5 | Dienste mit sehr vielen Typen **auslassen** | keine | Notiz bleibt, gezählt; keine Arbeit | keiner; verliert nur, was O1/O2 nicht treffen |

### 4.2 Empfehlung und wie die Zahlen sie bestätigen

**Vorläufig, aus den Zahlen von §2: O1 + O2 in PR 2, für den Rest O5.**

- **Warum O1 + O2:**
  - Beide kosten keine Anfrage und keine Migration und lösen genau den Fehler aus §1: Die Regel sieht heute nur den
    Ressourcentitel.
  - Bei den 20 Diensten mit mehr als 50 Typen ist ein Schlüssel des Eintrags der einzige Weg zu einem Typ; ein Block
    aller Typen (O4) wäre dort sinnlos.
- **Warum O3 und O4 noch nicht:**
  - O3 verlangt Filter und eine zweite Anfrage. Wie viele Einträge es tragen würde, wissen wir erst aus `pattern` und
    `entries_on_service`.
  - O4 ist nur für Dienste mit einem Eintrag richtig.
- **Schwellen für die Auswertung [A]:**

  | Befund aus `a24-typen` | Folge |
  |---|---|
  | `first_one` mit `uuid`/`identifier` bei mindestens 25 % der Einträge | O2 bestätigt |
  | `entry_title`/`keyword` bei mindestens 10 % | O1 bestätigt; sonst O1 nur wegen des Probelaufs |
  | `pattern xplan` bei mindestens 5 Diensten mit `filter_equal` und im Mittel mehr als 5 Einträgen je Dienst | O3 als eigener PR (2b) |
  | `types_le_10` mit `entries_on_service` 1 oder `metadata_links` 1 bei mindestens 5 Diensten | O4 als eigener PR |
  | `title_part` trifft häufig, aber nur mit `many` | kein Teilstring-Abgleich (Fehltreffer) |

- **Nach dem Lauf:** Ich trage die Zahlen in §7 ein und passe die Empfehlung an. Otto entscheidet F1–F5 danach.

## 5. Fragen an Otto

| Frage | Optionen | Empfehlung |
|---|---|---|
| **F1** Soll die Probe neben dem Titel der Ressource auch Titel und Schlagworte des Eintrags vergleichen (O1)? | 1 ja, Reihenfolge Ressource, Eintrag, Schlagwort; nur „genau gleich, genau ein Typ“ · 2 nur der Titel des Eintrags · 3 nein | **1**: keine Anfrage mehr, behebt auch den Probelauf ohne Titel; die Regel bleibt eng (kein Teilstring) |
| **F2** Abgleich über die Kennung des Datensatzes im `MetadataURL` eines Typs (O2), und woher die Kennung kommt? | 1 ja, Kennung per Join aus `earthx_record_state` beim Lesen der Warteschlange · 2 ja, Kennung in `content` des Eintrags aufnehmen (neue Ableitung aller Einträge) · 3 nein | **1**: keine Migration, keine neue Ableitung; vor `entry_title` geprüft, weil eine UUID eindeutiger ist als ein Titel |
| **F3** XPlan-Dienste: Plan-Typ plus Filter auf den Plan des Eintrags (O3)? | 1 nach der Zählung entscheiden, eigener PR 2b · 2 jetzt mit planen · 3 nie, XPlan bleibt Notiz | **1**: Aufwand groß, Nutzen hängt an `pattern xplan` und Einträgen je Dienst |
| **F4** Kleine Dienste: alle Typen als Ebenen eines Blocks (O4)? | 1 nur, wenn der Dienst genau einen Eintrag hat oder alle Typen einen Metadaten-Link teilen, höchstens 10 Typen · 2 für jeden Dienst bis 10 Typen · 3 nein | **1**: sonst zeigte jeder von vielen Einträgen dieselben Daten; Entscheidung nach der Zählung |
| **F5** Dienste mit mehr als 50 Typen, die O1/O2 nicht lösen | 1 Notiz `type_ambiguous` bleibt, gezählt, keine Arbeit (O5) · 2 einen Block je Typ planen | **1**: 2 bräuchte mehrere Vektor-Blöcke je Eintrag (mehr als F12) |

## 6. Schnitt für den Bau

**PR 2 (eigene Session nach Merge von PR 1 und nach dem Lauf `a24-typen`, Stufe B):**

1. **Probelauf:** `vector_service_trial_probe` gibt Titel, Schlagworte und Kennung mit wie der Schritt.
   Der Fehler aus §1 fällt damit weg, unabhängig von F1.
2. **Warteschlange:** `read_rows` liest zusätzlich Titel und Schlagworte aus `content`; bei F2 = 1 per Join die Kennung aus
   `earthx_record_state`. Sie hängen an der Ressource, die die Probe bekommt, unter Schlüsseln, die nie geloggt werden.
3. **Typwahl `_chosen`:** nach F1/F2 in fester Reihenfolge. Je Schritt zählt nur „genau ein Typ“; zwei oder mehr gehen
   zum nächsten Schritt.
   - Neue Einzelheiten der Notiz: welche Schlüssel es gab (`keys:title+id` …) und ob einer mehrere traf (`many`).
   - Nie ein Name.
   - Dieselbe Regel für OAPIF; WMS bleibt unverändert.
4. **Bericht:** `anzeige.md` zählt die gewählten Typen je Regel (`type_by:uuid` …).
5. **Tests:** synthetische Capabilities mit `MetadataURL`, gleiche Titel, zwei Treffer, kein Treffer, Kennung ohne UUID,
   lange und leere Werte.
6. **Prüflauf:** Neuauflage von `a4b-seiten` mit Titeln. Erwartet sind mehr Entwürfe und erstmals Dienste mit mehr als 2
   Seiten; das prüft nebenbei das Paging aus A4b PR 2.

- **Richtwert:** unter 400 Zeilen. **Keine Migration**, wenn F2 = 1. Mit F2 = 2 oder einer Spalte wäre die nächste
  freie Nummer auf `main` **060**: `059_user_keys.sql` ist seit dem 19.12.2026 vergeben, anders als im Auftrag
  angenommen.
- **Danach, je nach F3/F4:** PR 2b XPlan mit Filter, PR 2c alle Typen eines kleinen Dienstes. Jeder bekommt einen
  eigenen Plan-Abschnitt, bevor gebaut wird.

## 7. Ergebnis der Zählung

Leer bis zum Lauf `a24-typen`.

## 8. Grenzen und Risiken

- **Ein Dienst je Host:** Hamburg und Schleswig-Holstein haben viele Dienste; gezählt wird je Host nur der mit den
  meisten Einträgen. Die Summen der Regeln gelten für diese Dienste, nicht für alle.
- **Was nur Capabilities nicht zeigen:**
  - Ob ein XPlan-Dienst eine Eigenschaft hat, die den Plan des Eintrags trifft (Name, Nummer), sieht nur
    `DescribeFeatureType` oder eine Seite. Das bleibt für O3/PR 2b.
  - `filter_equal` sagt nur, dass gefiltert werden kann.
- **Die Regeln in §3.3 sind Näherungen:**
  - `title_part` ist bewusst weit und dient nur zum Vergleich.
  - `uuid` nimmt auch die Quellseite des Eintrags. Bei GovData steht dort die Kennung von GovData, die in einem
    `MetadataURL` nicht vorkommen sollte.
- **`resource_title` `generic`** hängt an einer festen Wortliste (`_GENERIC` in `type_survey.py`). Ein Titel mit
  Ortsnamen zählt als `specific`, auch wenn er keinen Typ meint.
- **Capabilities in UTF-16:** Die Namensräume liest der Block aus den Bytes; in UTF-16 findet er keine, ein
  INSPIRE-Dienst zählt dann nicht als `inspire`. Ist ein Präfix mehrfach gebunden, gilt die letzte Bindung.
- **Notizen, die noch stehen:** Einträge, deren Notiz älter ist und die der nächste Lauf neu probt, zählen mit. Die
  Zahl ist eine Momentaufnahme der Datenbank.

## 9. Geprüft

- **[M] Werkzeug, mit erfundenen Antworten und Zeilen:**
  - Lesen der Capabilities (WFS 2.0 mit XPlan-Typen, `MetadataURL`, INSPIRE-Kennung und Filtern; WFS 2.0 ohne Filter;
    WFS 1.1; OAPIF);
  - Fehlerfälle: HTML, kein XML, Entität, keine Typen, Collections ohne Features, kaputtes JSON;
  - Muster und jede Regel, fremder INSPIRE-artiger Namensraum, OAPIF mit mehreren Collections; Auswahl je Host wie
    die Warteschlange (Schlüssel in der Adresse, `blocked.yaml`, Host der Prüfung); Teilen eines Dienstes;
  - eine Antwort, an der das Lesen scheitert, wird `survey_error` und beendet den Lauf nicht;
  - ein ganzer Lauf von `main` mit erfundenen Zeilen: Ausgabe und JSON ohne Adresse, Typname, Titel, Kennung;
  - je Dienst genau eine Anfrage über `gateway`, `robots.txt`, `503`, zu groß, Budget der Zeit;
  - keine Adresse, kein Typname, kein Titel, keine Kennung in der Ausgabe;
  - Exit-Code 3 ohne Datenbank, ohne Adresse in der Meldung; Exit-Code 1 bei ungültigem User-Agent vor jeder
    Verbindung.
- **[M] SQL gegen das echte Postgres der Sitzung:** `tests/integration/test_type_survey_rows.py`, auch dass Einträge
  außer `published` und Prüfungen einer anderen Art nicht zählen.
- **Review:** Subagent `reviewer` (Opus); Befunde zu Ressourcenwahl, fremdem Text in `inspire_themes`, `one_namespace`,
  Fehlerpfad, Reihenfolge der Regeln und Lücken der Tests sind eingearbeitet.
- **Nicht geprüft:** der Block unter PowerShell 5.1 (gibt es in der Sitzung nicht; die Vorprüfung deckt
  `test_local_check_script.py` ab) und jede echte Antwort eines Dienstes (`adr/0002`).
