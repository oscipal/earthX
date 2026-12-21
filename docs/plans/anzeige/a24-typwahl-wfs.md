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
- **Stand 19.12.2026, nach dem Lauf `a24-typen`:** Otto hat den Block am 19.12.2026 um 22:28 laufen lassen (20 Dienste,
  67 Einträge, 132 s; Kurzfassung in §7) und F1–F5 beantwortet: alle 1, F4 mit Obergrenze 25 Typen statt 10 (§5.1).
  Neu offen waren F6 Basel (erst nach PR 2) und F7, wie die Typen eines Blocks in der Karte erscheinen.
- **Stand 19.12.2026, F7 und Schnitt:** Otto hat F7 = 1 beantwortet (§5.2) und den Schnitt festgelegt: höchstens zwei
  PRs je Aufgabe. A24 hat PR 1 (dieser Plan) und PR 2 (§6). Der Block aus allen Typen eines Dienstes ist die eigene
  Aufgabe **A24b** mit eigenem Kürzel, im eigenen Abschnitt dieser Datei (§10). F6 bleibt vorgemerkt.
- **Stand 20.12.2026, PR 2 gebaut:** Auftrag von Otto vom 20.12.2026 (Stufe B). Die Probe wählt den Typ über Kennung im
  `MetadataURL`, Titel der Ressource, Titel des Eintrags und Schlagwort; der Probelauf gibt Titel, Schlagworte und
  Kennung mit; der Bericht zählt je Regel. Was gebaut ist, wo es vom Schnitt abweicht, Prüfblock `a24-regeln` und die
  neue Frage F8 stehen in §6.3. Keine Migration. Draft-PR [#596](https://github.com/oscipal/earthX/pull/596).
- **Stand 20.12.2026, nach `a24-regeln` und F8:** Otto hat `a24-regeln` um 14:12 laufen lassen (§6.4) und F8 = 2
  beantwortet: `uuid` nimmt auch die UUIDs von Landing Page und Quellseite. Gebaut im selben PR (§6.4), dazu eine
  Aufteilung von `uuid` nach Weg in `a24-typen`. Keine Migration; die nächste freie Nummer auf `main` ist 060.
- **Stand 20.12.2026, nach dem zweiten Lauf `a24-regeln`:** F8 nicht erfüllt. Ursache: Der Probelauf sah je Dienst nur
  einen Eintrag und je Host eine zufällige Adresse. Er nimmt jetzt den Dienst der Zählung und beurteilt alle ihre
  Einträge (§6.5). Neue Frage F9 nach dem nächsten Lauf.
- **Stand 20.12.2026, nach dem dritten Lauf `a24-regeln` (15:30):** reproduziert, `wfs.geo.sh.ch` `uuid:8`; F9 entfällt
  (§6.5).
- **Stand 20.12.2026, A24b vor dem Bau:** Auftrag von Otto (A24b, Stufe B). Drei Lücken in §10 ändern den Bau; Fragen
  F10–F12 in §10.7, bis zu den Antworten nichts gebaut. Nächste freie Migration 062 (060 auf `main`, 061 für A21c).
- **Stand 20.12.2026, A24b PR 1 gebaut:** Otto hat F10–F12 mit 1 beantwortet, F10 mit zwei Bedingungen (§10.8). Gebaut
  sind Typwahl `whole`, Probe, Nachprüfung mit Zahl der Einträge, Migration 062 und der Import je Typ mit `earthx_type`
  (§10.9); Prüfblock `a24b-block` in §10.10. PR 2 (Darstellung) folgt nach dem Merge auf einem zweiten Branch.
- **Stand 20.12.2026, A24b PR 2 gebaut:** #600 ist gemergt; Otto hat F13–F16 mit 1 beantwortet, F16 mit Zusatz zur
  stabilen Zuordnung (§10.12). Gebaut sind gemischte Geometrien in Import, Stil und Karte (Migration 063), leere Typen
  als `types_empty`, die Art einer JSON-Antwort bei `format_error` und die Farben eines Blocks mit „Other types (n)“;
  Prüfblock `a24b-mixed` und Liste für die Browser-Prüfung in §10.12.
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
   **Entschieden (Otto, 19.12.2026, §5.1):**
   - O1 und O2 kommen in A24 PR 2.
   - O4 ist die eigene Aufgabe A24b, bis 25 Typen und nur bei einem Eintrag je Dienst oder einem gemeinsamen
     Metadaten-Link.
   - O3 bleibt vorerst Notiz.
   - Für den Rest gilt O5.
5. **Fragen F1–F5 (§5)**, beantwortet mit 1 (F4 mit 25 Typen); **F7 = 1**: eine Kachelebene mit der Spalte
   `earthx_type`, Farbe je Typ, der Inspector zeigt den Typ (§5.2). **Vorgemerkt:** F6, eine eigene Zuordnung für
   Basel, erst nach A24 PR 2.
   **Schnitt (höchstens zwei PRs je Aufgabe):**
   - A24 PR 2 (§6): Die Probe findet den Typ über die Kennung im `MetadataURL`, den Titel der Ressource, den Titel des
     Eintrags und ein Schlagwort; dazu der Probelauf mit Titeln.
   - A24b (§10): alle Typen eines Dienstes als ein Block (O4, F7), in höchstens zwei PRs. Die Grenzen für 25 Typen
     stehen in §10.3.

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

### 5.1 Antworten Otto (19.12.2026, nach `a24-typen`)

| Frage | Antwort | Begründung aus der Zählung | Folge |
|---|---|---|---|
| F1 | 1 | — | PR 2: Titel der Ressource, dann Titel und Schlagworte des Eintrags; nur „genau gleich, genau ein Typ“ |
| F2 | 1 | — | PR 2: Kennung per Join aus `earthx_record_state`, Abgleich über UUID bzw. Kennung im `MetadataURL`, vor den Titeln |
| F3 | 1, XPlan bleibt vorerst Notiz | nur 2 von 20 Diensten `xplan`, je 1 Eintrag | kein PR 2b; Wiedervorlage, wenn mehr XPlan-Dienste auftauchen |
| F4 | 1 mit **höchstens 25 Typen** statt 10 | mit 10 nur 5 Dienste; mit 25 zusätzlich 4 Dienste mit genau einem Eintrag (11–24 Typen) | A24b (§10): alle Typen als Ebenen eines Blocks, nur wenn der Dienst genau einen Eintrag hat oder alle Typen denselben Metadaten-Link teilen; Grenzen in §10.3 |
| F5 | 1 | — | Notiz `type_ambiguous` bleibt für den Rest, gezählt, keine Arbeit |

### 5.2 Nach dem Lauf neu: F6 (vorgemerkt) und F7 (beantwortet)

| Frage | Optionen | Empfehlung |
|---|---|---|
| **F6** Basel: `wfs.geo.bs.ch` hat an allen 490 Typen einen `MetadataURL`. Weder UUID noch Kennung passen zu den 37 Einträgen. Braucht Basel eine eigene Zuordnung, z. B. über die Kennungen von opendata.swiss bzw. geocat.ch? | 1 nach PR 2 eine Zählung je Typ, die die Kennung im `MetadataURL` mit den Kennungen der Einträge aus opendata.swiss/geocat.ch vergleicht, dann entscheiden · 2 Basel bleibt Notiz (F5) · 3 eine Zuordnung von Hand in einer Datei | **1**: 490 Typen mit Link sind der beste Fall für O2, nur die Form der Kennung passt nicht; erst messen, welche Form sie hat. Wiedervorlage erst nach A24 PR 2 (Otto, 19.12.2026). **Vorgemerkt, nicht gebaut** |
| **F7** „Ebenen eines Blocks“ bei F4: Wie werden die bis zu 25 Typen eines Blocks in der Karte gezeigt? | 1 eine Ebene der Kacheln mit allen Typen; die Spalte `earthx_type` nennt den Typ, Farbe je Typ über die Klassen des Stils, Inspector zeigt den Typ · 2 eine Ebene der Kacheln je Typ, einzeln schaltbar in der Ebenenliste | **1**: MVT-Route, Ebene „Vector“ und Inspector bleiben, wie sie sind, und der Bau bleibt klein. 2 braucht eine Liste je Block im Frontend und einen Stil je Typ. **Otto, 19.12.2026: 1.** Die Legende zeigt die Typen mit Farbe nach `docs/ui/leitfaden.md`; wie viele Farben unterscheidbar bleiben und was ab dann gilt (z. B. eine gemeinsame Farbe für den Rest), legt der Bau fest (A24b, §10.4) |

## 6. Schnitt für den Bau: A24 PR 2

Höchstens zwei PRs je Aufgabe (Otto, 19.12.2026): A24 hat PR 1 (dieser Plan) und PR 2. Der Block aus allen Typen ist
die eigene Aufgabe A24b (§10).

### 6.1 A24 PR 2: Typ über Schlüssel des Eintrags (F1, F2)

Eigene Session nach dem Merge von PR 1, Stufe B.

1. **Probelauf:** `vector_service_trial_probe` gibt Titel, Schlagworte und Kennung mit wie der Schritt. Damit fällt der
   Fehler aus §1 weg.
2. **Warteschlange:**
   - `read_rows` liest zusätzlich Titel und Schlagworte aus `content`.
   - Die Kennung kommt per Join aus `earthx_record_state` (F2 = 1).
   - Alle drei hängen an der Ressource, die die Probe bekommt, unter Schlüsseln, die nie geloggt werden.
3. **Typwahl `_chosen`** in dieser Reihenfolge:
   1. Typ in der Adresse;
   2. einziger Typ;
   3. UUID bzw. Kennung im `MetadataURL`;
   4. Titel der Ressource;
   5. Titel des Eintrags;
   6. Schlagwort.

   Je Schritt zählt nur „genau ein Typ“; trifft ein Schritt mehrere, geht es zum nächsten. Am Ende steht wie heute
   `type_ambiguous`, mit neuen Einzelheiten: welche Schlüssel es gab (`keys:title+id` …) und ob einer mehrere traf
   (`many`); nie ein Name. Dieselbe Regel gilt für OAPIF; WMS bleibt unverändert.
4. **Bericht:** `anzeige.md` zählt die gewählten Typen je Regel (`type_by:uuid` …).
5. **Tests:** synthetische Capabilities mit `MetadataURL`, gleiche Titel, zwei Treffer, kein Treffer, Kennung ohne UUID,
   lange und leere Werte.
6. **Prüflauf:** Neuauflage von `a4b-seiten` mit Titeln. Erwartet sind mehr Entwürfe und erstmals Dienste mit mehr als 2
   Seiten; das prüft nebenbei das Paging aus A4b PR 2.

- **Richtwert:** unter 400 Zeilen.
- **Keine Migration.** Bräuchte ein späterer PR eine, wäre die nächste freie Nummer auf `main` **060**:
  `059_user_keys.sql` ist seit dem 19.12.2026 vergeben.

### 6.2 Nicht in A24

- Alle Typen eines Dienstes als ein Block (F4, F7): eigene Aufgabe A24b (§10).
- XPlan mit Filter (F3 = 1): bleibt Notiz.
- Basel (F6): vorgemerkt, erst nach A24 PR 2.
- Dienste mit mehr als 25 Typen ohne Treffer: bleiben Notiz (F5).

### 6.3 Gebaut in PR 2 (20.12.2026)

**Typwahl [M] (`feature_capabilities._chosen`):**

| Schritt | Regel (`type_by`) | trifft, wenn genau ein Typ … |
|---|---|---|
| 1 | `address` | wie bisher: der Typ in der Adresse (mit oder ohne Präfix) |
| 2 | `only` | wie bisher: der einzige Typ |
| 3 | `uuid` bzw. `identifier` | eine UUID aus Kennung, Landing Page oder Quellseite des Eintrags (F8 = 2, §6.4) in seinem `MetadataURL` hat (mit allen oder ohne Bindestriche, Groß-/Kleinschreibung egal, nie ein Stück einer längeren Folge von Hex-Ziffern); hat die Kennung keine UUID, die Kennung selbst als Ganzes: ihre Buchstaben und Ziffern in Folge, beliebige Trenner dazwischen, davor und danach kein Buchstabe und keine Ziffer; mindestens 8 Buchstaben und Ziffern |
| 4 | `resource_title` | Titel oder lokalen Namen gleich dem Titel der Ressource hat (`_key`, wie bisher) |
| 5 | `entry_title` | Titel oder lokalen Namen gleich dem Titel des Eintrags hat |
| 6 | `keyword` | Titel oder lokalen Namen gleich einem Schlagwort des Eintrags hat |

- **`MetadataURL`:** bei WFS 2.0 `xlink:href`, bei WFS 1.1 der Text des Elements; bei OAPIF die Links einer Collection
  mit `rel` `describedby` oder `metadata` (wie `type_survey`).
- **Nur „genau ein Typ“:** Trifft ein Schritt mehrere Typen, geht es zum nächsten. Mehrere Schlagworte, die je einen
  anderen Typ treffen, zählen als mehrere.
- **Rest:** `type_ambiguous` mit drei Einzelheiten statt bisher `no_title_match`:
  - `many` (ein Schritt traf mehrere Typen) oder `no_match`;
  - `keys:<…>`: welche Schlüssel der Eintrag hatte, in der Reihenfolge `id`, `links` (nur wenn ein Link eine UUID
    hat; seit F8), `resource`, `title`, `keywords`, oder `keys:none`;
  - die Größe wie bisher (`types_le_10` …).

  Nie ein Wert, ein Name oder eine Kennung. `address_many` und `type_missing` bleiben, wie sie waren.
- **Werte des Eintrags:** nur Text, höchstens 500 Zeichen, druckbar; höchstens 100 Schlagworte. Längere oder leere
  Werte zählen als keine.
- **Nur Vektor-Dienste:** Die Warteschlange hängt Titel, Schlagworte und Kennung nur an die Ressource eines Eintrags
  mit Profil `vector-service` (`earthx:entry_title`, `earthx:entry_keywords`, `earthx:entry_identifier`). Die Probe
  eines WMS wählt weiter nur über den Titel der Ressource; die Nachprobe eines Blocks hat den Typ in der Adresse.
- **Kennung (F2 = 1):** `display_queue.read_rows` liest `content ->> 'title'` und `content -> 'keywords'` und holt
  `extracted ->> 'identifier'` per `LEFT JOIN` aus `earthx_record_state` (Schlüssel `source_id`, `source_key`, der
  Primärschlüssel der Tabelle). Keine Migration, keine neue Ableitung.

**Bericht [M]:** Der Lauf zählt die Entwürfe der Probe je Profil und Regel (`type_by`, in `run_numbers` und der Zusammenfassung).
`anzeige.md` hat den Abschnitt „Typ der Vektor-Dienste je Regel (Entwürfe der Probe) und, ohne Treffer,
type_ambiguous je Einzelheit“:
`type_by:<regel>` je Zahl, darunter die Einzelheiten von `type_ambiguous`. Ein Entwurf, der danach an
`extent_mismatch` scheitert, zählt bei seiner Regel mit: Die Regel hat getroffen.

**Probelauf [M]:** `vector_service_trial_probe` liest je Adresse die Schlüssel eines Eintrags mit (Titel der
Ressource, Titel, Schlagworte, Kennung per Join) und gibt sie der Probe wie der Schritt. Neu:

- `--ambiguous-first`: zuerst die Hosts von Einträgen, deren letzte Prüfung `type_ambiguous` war, je Host einer
  davon; der Rest wie bisher nach Seed. Ohne die Option bleibt die Auswahl, wie sie war.
- Ausgabe: je Probe die Regel bei einem Entwurf und „(vorher type_ambiguous)“; am Ende „Typ je Regel“ und
  `type_ambiguous` je Verbindung seiner Einzelheiten (z. B. `no_match keys:id+title types_gt_50`), einmal über alle
  Proben, einmal über die vorher mehrdeutigen. Im Bericht des Harvests zählt `note_details` dagegen jede Einzelheit
  für sich, wie bei allen Notizen.

**Kind des Probelaufs [M]:** `jobs/display_trial` nennt bei `--profile vector-service` je Dienst `paging`:

| Wert | heißt |
|---|---|
| `complete` | bestanden oder nur an der Prüfung gescheitert (`check_…`), gelesen = Zahl des Dienstes |
| `complete_no_count` | wie oben, der Dienst nannte keine Zahl (Lücke nicht prüfbar) |
| `gap` | gelesen ungleich Zahl, oder `paging_unstable` ohne Doppelte |
| `duplicates` | `dup:` größer 0 |
| `truncated` | volle letzte Seite ohne Zahl |
| `time_limit` | Frist des Imports abgelaufen |
| `too_many` | mehr als 100 Seiten (Grenze des Probelaufs) oder 500 000 Objekte |
| `other` | jeder andere Grund (`http_503`, `too_many` …) |

Dazu eine Zeile „Paging je Dienst“ mit der Summe und den verworfenen Objekten ohne Geometrie (`dropped`).

**Abweichungen vom Schnitt in §6.1 [A]:**

- **Kennung nur aus `identifier`:** Die Regel `uuid` der Zählung (§3.3) nahm dazu Quellseite und Landing Page des
  Eintrags und suchte auch in Name, Titel und Schlagworten des Typs. PR 2 nimmt, wie F2 und der Auftrag sagen, nur die
  Kennung des Datensatzes und nur den `MetadataURL`. Trafen die 8 Einträge der Zählung nur über die Landing Page, trifft
  PR 2 sie nicht. Das zeigt der Prüfblock; F8 unten. **Überholt durch F8 = 2 (§6.4):** Landing Page und Quellseite
  zählen mit, gesucht wird weiter nur im `MetadataURL`.
- **Kennung ohne UUID nur als Ganzes:** Die Zählung (`identifier`) verglich nur Buchstaben und Ziffern als Teilstring;
  eine kürzere Kennung traf so auch den Anfang einer längeren (`…-0815` in `…-08150`). PR 2 verlangt die Kennung als
  Ganzes (Review). Getrennte und zusammengeschriebene Kennung (`DE-EX-0815` gegen `DEEX0815`) treffen sich deshalb
  nicht mehr. Die UUID ist ebenso begrenzt; das gilt auch für die Zählung, die das Muster teilt.
- **`--ambiguous-first` und die Zeile „Paging je Dienst“** sind neu; ohne sie zeigte der Prüfblock die Regeln kaum.

**Prüfblock `a24-regeln` (Otto, nach dem Merge; schreibt nichts):**

- Probe mit den neuen Regeln gegen echte Dienste: höchstens 40 Proben (die Grenze des Probelaufs), je Host eine,
  zuerst die Hosts mit `type_ambiguous`.
- Über `gateway` mit der Policy der Probe des Schritts: `robots.txt`, eine Verbindung je Host, mindestens 1 s und die
  Zeile in `hosts.yaml`, Takt je Adresse, `429` ohne Wiederholung. Je Probe 2 bis 3 Anfragen, also höchstens 120 plus
  `robots.txt`.
- Dann die Entwürfe mit **3 bis 100 Seiten**, höchstens 10, durch das Kind des Imports (ohne Upload, ohne Postgres):
  je Seite eine Anfrage im Takt des Hosts, höchstens 10 × 100 Seiten.
- Im Image `worker` des Branches (`docker compose run --rm --no-deps --build`), wie `a4b-seiten`. Danach baut
  `local-check.ps1` das Image von `main` zurück. Die Datenbank wird nur gelesen. Ausgaben nur nach `$out`.

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 596 -Name a24-regeln`

<!-- local-check:a24-regeln -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('regeln.txt', 'regeln-probe.json', 'regeln-seiten.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Typwahl mit den neuen Regeln: hoechstens 40 Proben, je Host eine, zuerst Hosts mit type_ambiguous; Dienste mit 3 bis 100 Seiten durch das Kind ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'regeln.txt'
$steps = 'python -m earthx.discovery.vector_service_trial_probe --max-services 10 --max-probes 40 --min-pages 3 --max-pages 100 --ambiguous-first --seed a24-regeln --drafts /tmp/service-drafts-a24.json --json /run/regeln-probe.json && python -m earthx.jobs.display_trial --profile vector-service --drafts /tmp/service-drafts-a24.json --json /run/regeln-seiten.json'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Typwahl-Probelauf endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'regeln.txt fehlt oder ist leer' }
foreach ($name in @('regeln-probe.json', 'regeln-seiten.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartung [A]:**

- **Kopfzeile:** bis 40 Dienste, je Host einer, davon rund 20 „vorher type_ambiguous“ (die Hosts der Zählung vom
  19.12.).
- **Je Probe eine Zeile:** Entwurf mit Seiten und Regel, oder Code mit Einzelheiten. Bei den vorher mehrdeutigen
  erwartet: wenige Entwürfe über `uuid`, `entry_title`/`resource_title` und `keyword`. Die Zählung vom 19.12. fand
  über alle Einträge `uuid` 8 (alle an einem Dienst), Titel 1, Schlagwort 2; je Host probt der Block nur **einen**
  Eintrag, also höchstens je eine Probe an diesen Diensten. Basel (`wfs.geo.bs.ch`) bleibt `type_ambiguous no_match
  keys:…` mit `types_gt_50` (F6).
- **„Typ je Regel“:** über alle Proben vor allem `address` und `only`; über die vorher mehrdeutigen die neuen Regeln.
  Der Rest `type_ambiguous` mit `no_match` oder `many` und `keys:…`.
- **Kind:** je Entwurf mit 3 bis 100 Seiten eine Zeile mit `paging`. **Bestanden** heißt `complete` (oder
  `complete_no_count`), `dup` fehlt, `dropped` nur bei Objekten ohne Geometrie. Jede andere Art (`gap`, `duplicates`,
  `truncated`, `time_limit`) ist ein Befund für F14 aus A4b (`sortBy`); bitte die Zeile melden.
- **Gibt es keinen Entwurf mit 3 oder mehr Seiten,** nennt die Ausgabe, wie viele nur geprobt wurden, und das Kind
  hat 0 Dienste; dann ist das Paging weiter ungeprüft, kein Fehler. Ein zweiter Lauf mit anderem Seed
  (`--seed a24-regeln-2`) nimmt andere Hosts ohne `type_ambiguous`.
- **Dauer:** Proben wenige Minuten, das Kind höchstens 10 × 100 Seiten zu mindestens 1 s plus Werkzeuge, unter 30 min.
- Bitte `regeln.txt`, `regeln-probe.json` und `regeln-seiten.json` anhängen.

**Im nächsten Harvest nach dem Merge** (kein Prüfblock): `anzeige.md` zeigt den neuen Abschnitt. Erwartet nach der
Zählung: `type_by:uuid` bis 8 (F8, §6.4), Titel 1, Schlagwort 2; der Rest bleibt `type_ambiguous`, davon 37 bei
Basel.

**F8 (neu, nicht blockierend):**

| Frage | Optionen | Empfehlung |
|---|---|---|
| **F8** Soll die Regel `uuid` auch die UUID der Landing Page des Eintrags nehmen, wenn Prüfblock oder Harvest bei `uuid` deutlich weniger zeigen als die 8 der Zählung? | 1 erst Prüfblock und nächsten Harvest abwarten, dann entscheiden · 2 jetzt dazunehmen (Landing Page aus `earthx_record_state`, wie die Zählung) · 3 nein, nur die Kennung (F2 wörtlich) | **1**: F2 nennt die Kennung; ob die Landing Page nötig ist, zeigen die Zahlen. Option 2 wäre ein kleiner Folge-PR ohne Migration (Bezug A24, höchstens zwei PRs: dann unter A24b oder eigenem Kürzel, Otto entscheidet) |

**Antwort Otto (20.12.2026, nach `a24-regeln`): F8 = 2**, im selben PR (§6.4).

### 6.4 F8 = 2: Landing Page und Quellseite in der Regel `uuid` (20.12.2026)

**Lauf `a24-regeln` (Otto, 20.12.2026, 14:12, Stand d66815d6, 548 s):**

- 40 Proben, davon 21 an Hosts, die vorher `type_ambiguous` waren.
- Typ je Regel: `only` 3, `entry_title` 2, `keyword` 1, `uuid` 0. Auch `wfs.geo.sh.ch` endete `no_match`; in der Zählung
  vom 19.12. hatte dieser Dienst 8 eindeutige `uuid`-Treffer.
- **Paging, erstmals über mehrere Seiten an echten Diensten:** `gdi.berlin.de` 3 Seiten, 14 899 Objekte, `complete`;
  `vector.sitg.ge.ch` 23 Seiten, 22 218 Objekte, `complete`; 0 verworfen. Keine Lücke, keine Doppelten. Das Paging aus
  A4b PR 2 hat damit an zwei Diensten bestanden.

**Über welchen Weg die 8 Treffer entstanden, aus dem Code [P]:**

- `type_survey.RULES["uuid"]` (Stand des Laufs vom 19.12.):
  - nahm die UUIDs aus Kennung (`extracted.identifier`), Quellseite (`content.earthx:listing.source_url`) und Landing
    Page (`extracted.landing_url`) **zusammen**;
  - suchte sie in `MetadataURL`, Name, Titel **und** Schlagworten des Typs;
  - mit dem damaligen Muster ohne Grenzen: Bindestriche an jeder Stelle oder keine, und jedes Stück aus 32
    Hex-Ziffern, auch aus einer längeren Folge.
- Gespeichert hat die Zählung je Eintrag nur `one`, `many` oder `none` der ganzen Regel. **Welches Paar aus Quelle und
  Ziel die 8 Treffer erzeugt hat, steht weder im Code noch in der Ausgabe**; es hängt an den Daten der Einträge und an
  den Capabilities von `wfs.geo.sh.ch`, die dieser Session nicht vorliegen (`adr/0002`).
- **Warum `a24-regeln` es nicht zeigen kann [P]:** Der Probelauf nimmt je Adresse genau einen Eintrag (`DISTINCT ON
  (href)`) und je Host eine Adresse. Teilen sich viele Einträge den Dienst von `wfs.geo.sh.ch`, sah er einen davon. Ob
  das einer der 8 war, ist offen. Das `no_match` dort widerlegt den Weg über die Kennung also nicht, es bestätigt ihn
  aber auch nicht.

**Gebaut [M]:**

- **Quelle (F8 = 2):** Die Regel `uuid` nimmt die UUIDs aus Kennung, Landing Page und Quellseite zusammen, wie die
  Zählung. Ziel ist nur der `MetadataURL`. Weiter gilt: genau ein Typ, keine Teilstrings, die UUID nie als Stück einer
  längeren Hex-Folge.
- **Warteschlange und Probelauf:** Sie lesen dazu `extracted ->> 'landing_url'` aus `earthx_record_state` (derselbe
  Join) und `content -> 'earthx:listing' ->> 'source_url'`. Die Links gehen unter `earthx:entry_links` zur Probe,
  höchstens 2, je höchstens 2 000 Zeichen, nie geloggt.
- **Kennung ohne UUID:** Sie wird weiter als Ganzes im `MetadataURL` gesucht (`identifier`). Links ohne UUID zählen
  nicht.
- **Notiz:** `keys:` nennt `links`, wenn ein Link eine UUID hat.
- **Name, Titel und Schlagworte des Typs bleiben draußen.** Otto: nur einbeziehen, wenn die 8 Treffer sonst nicht
  entstehen. Ob das so ist, lässt sich aus dem Code nicht entscheiden (oben). Ich nehme sie deshalb nicht dazu und
  lasse es die Zählung messen.

**Aufteilung in der Zählung `a24-typen` [M]:** Die Zählung prüft je Dienst **alle** Einträge mit `type_ambiguous` und
fragt nur GetCapabilities. Neue Vergleichsregeln, die nichts wählen:

| Regel | Quelle | Ziel | UUID |
|---|---|---|---|
| `uuid_1912` | Kennung, Quellseite, Landing Page | `MetadataURL`, Name, Titel, Schlagworte | Muster vom 19.12. (ohne Grenzen) |
| `uuid` | wie oben | wie oben | begrenzt (seit dem Review) |
| `uuid_metadata` | wie oben | nur `MetadataURL` | begrenzt: **der Weg der Probe nach F8** |
| `uuid_identifier` | nur Kennung | nur `MetadataURL` | begrenzt: der Weg von PR 2 vor F8 |

- Dazu je Eintrag `chosen`: was die gebaute Probe (`_chosen`) wählt, also die Regel oder `type_ambiguous`.
- Die Zeile je Dienst nennt „Probe waehlt …“ und „eindeutig uuid:… uuid_1912:… uuid_metadata:… uuid_identifier:…“.
- `first_one` bleibt bei den Regeln, die eine Probe versucht.

**So liest Otto die Antwort ab** (Zeile von `wfs.geo.sh.ch`):

| Befund | Folge |
|---|---|
| `uuid_metadata:8` und `Probe waehlt uuid:8` | der Weg ist gebaut, nichts weiter |
| `uuid_1912:8`, `uuid:8`, `uuid_metadata` kleiner | die Treffer brauchen Name, Titel oder Schlagworte des Typs; dann sind sie nach Ottos Regel einzubeziehen (Folge-PR, nur genau gleich) |
| `uuid_1912:8`, `uuid` kleiner | die Treffer hingen am Muster ohne Grenzen (Stück einer Hex-Folge oder halbe Bindestriche) und bleiben nach Ottos Vorgabe aus |
| `uuid_identifier` gleich `uuid_metadata` | die Kennung allein genügt; Landing Page und Quellseite schaden nicht |

**Prüfläufe nach diesem Stand:**

- **`a24-typen`** (Block in §3.4, läuft mit dem Code dieses Branches, weil der PR diese Plan-Datei ändert; nur
  GetCapabilities, 40 Dienste, 15 min, letzter Lauf 132 s):
  `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 596 -Name a24-typen`
  Er beantwortet die Frage oben. Bitte `typen.txt` und `typen.json` anhängen.
- **`a24-regeln`** (§6.3) wie angekündigt. Erwartet: an Hosts, deren **einer** geprobter Eintrag über Landing Page
  oder Quellseite trifft, `Typ ueber uuid`. Ob das `wfs.geo.sh.ch` ist, hängt am gewählten Eintrag (oben).

**Im nächsten Harvest nach dem Merge:** `type_by:uuid` bis 8, wenn `a24-typen` `uuid_metadata:8` zeigt.

### 6.5 Nach dem zweiten Lauf `a24-regeln`: Probe und Zählung angeglichen (20.12.2026)

**Lauf `a24-regeln` (Otto, 20.12.2026, 15:02, Stand efd3f9d):**

- Typ je Regel: `entry_title` 2, `keyword` 1, `only` 2, `uuid` 0, also dieselben Treffer wie um 14:12. Von 21 vorher
  mehrdeutigen Diensten sind 2 gelöst. **F8 ist damit nicht erfüllt; #596 wird noch nicht gemergt.**
- `wfs.geo.sh.ch`: wieder `type_ambiguous no_match keys:id+resource+title+keywords types_gt_50`, ohne `links`.
- `vector.sitg.ge.ch`: Code `gateway`; um 14:12 war es ein Entwurf mit 23 Seiten, `complete`.
- `regeln-probe.json` ist als Anhang in dieser Sitzung **nicht angekommen**. Die Aussagen unten stützen sich auf den
  Code und auf Ottos Text.

**Vergleich, was Zählung und Probelauf lesen [P]:**

| | Zählung `a24-typen` (`type_survey`) | Probelauf `a24-regeln` (`vector_service_trial_probe`), Stand efd3f9d |
|---|---|---|
| Felder des Eintrags | `extracted.identifier`, `extracted.landing_url` (`LEFT JOIN earthx_record_state`), `content.earthx:listing.source_url`, Titel, Schlagworte, Titel der Ressource | **dieselben**, mit demselben Join |
| Capabilities | `MetadataURL` als `xlink:href` oder Text | **gleich** (`_metadata`) |
| Welcher Dienst je Host | die Capabilities-Adresse mit den **meisten** Einträgen mit `type_ambiguous` | eine Adresse des Hosts **nach Zufall** (`md5` mit dem Seed) |
| Welche Einträge | **alle** Einträge mit `type_ambiguous` an diesem Dienst | **einer** je Adresse; mit festem Seed `a24-regeln` in jedem Lauf derselbe |
| Ziel der UUID | 19.12.: `MetadataURL`, Name, Titel, Schlagworte, Muster ohne Grenzen | nur `MetadataURL`, begrenzt (F2, F8) |

**Warum `links` fehlt [P]:**

- `links` steht in `keys:` nur, wenn ein Link **eine UUID enthält** (§6.4, so gebaut und getestet).
- Für den einen Eintrag, den der Probelauf bei sh.ch nimmt, enthalten Landing Page und Quellseite also keine UUID, oder
  sie fehlen.
- Dass die Links an der Probe ankommen, zeigen die Tests mit echtem Postgres (`read_rows` und Auswahl des Probelaufs).
  Die Ursache liegt in der Auswahl: zwei Läufe mit demselben Seed sahen denselben einen Eintrag, und vielleicht einen
  anderen Dienst des Hosts als die Zählung.

**Behoben [M]:** Die Probe benutzt jetzt dieselben Einträge mit denselben Kennungen wie die Zählung.

- Mit `--ambiguous-first` nimmt der Probelauf je Host die Adresse, die die meisten Einträge mit `type_ambiguous` teilen
  (`shared`).
- Er liest die Einträge mit `type_ambiguous` dieser Hosts mit der Abfrage und der Gruppierung der Zählung
  (`type_survey.ambiguous_entries`).
- Die Capabilities, die die Probe ohnehin holt, beurteilen danach **jeden** dieser Einträge: was `_chosen` wählt, und
  die Wege von `uuid` wie in `a24-typen`. Das kostet **keine weitere Anfrage**. Keine neue Regel; jeder Eintrag
  bekommt genau die Wahl, die der Schritt für ihn träfe.
- Neue Zeile je Dienst: `N Eintraege mit type_ambiguous am Dienst, Probe waehlt uuid:… …, eindeutig uuid:…
  uuid_1912:… uuid_metadata:… uuid_identifier:…`.
- Neue Summe: `Eintraege mit type_ambiguous an den geprobten Diensten: …`. Im JSON stehen `entries` je Dienst und
  `entries_on_services`, nur Zahlen.
- Der Block `a24-regeln` bleibt unverändert, er gibt `--ambiguous-first` schon mit.

**`vector.sitg.ge.ch` mit `gateway` [P]:**

- `gateway` ist der Rest von `_reason` (`display_run`). Es ist **kein** Timeout und keine fehlende Verbindung (beides
  `unreachable`), kein robots, kein ruhender Host und kein HTTP-Status (der kommt als Antwort zurück).
- Übrig bleiben:
  - eine Antwort über der Grenze des Profils (`ResponseTooLarge`, nur bei den Capabilities möglich: Zahl und erste
    Seite lesen mit Grenze, ohne Fehler);
  - zu viele Umleitungen (`TooManyRedirects`);
  - eine Adresse, die auf ein nicht öffentliches Netz zeigt (`AddressRejected`);
  - eine zu lange oder abgelehnte URL.
- **Ob der neue Code die Ursache ist:** Mit demselben Seed nahm der Lauf denselben Eintrag und dieselbe Adresse wie um
  14:12, sofern sich die Datenbank dazwischen nicht geändert hat (die Auswahl im Code hat sich erst nach diesem Lauf
  geändert). Die Capabilities fragt die Probe vor der Typwahl. Zahl (`RESULTTYPE=hits`) und erste Seite hängen am
  gewählten Typ.
  - Steht in `regeln-probe.json` von 14:12 für sitg `type_by` = `only` oder `address`, hat F8 dort nichts geändert.
    Die Anfragen waren dann gleich, und `gateway` kam von der Quelle oder vom Netz: **vorübergehend**.
  - Stand dort eine andere Regel, ist ein Typwechsel durch F8 möglich. Dann hätte `uuid` gewählt, und der Fehler lag
    bei Zahl oder erster Seite eines anderen Typs.
- **Neu [M]:** Eine Notiz `gateway` nennt im Probelauf die Klasse des Fehlers als Einzelheit, etwa
  `gateway TooManyRedirects`, nie die Meldung. Der nächste Lauf sagt es also selbst.

**Werden die 8 Treffer der Zählung reproduziert?** Das zeigt der nächste Lauf an der Zeile von `wfs.geo.sh.ch`:

| Befund | Bedeutung |
|---|---|
| `Probe waehlt uuid:8` (bzw. `uuid_metadata:8`) | reproduziert; im nächsten Harvest `type_by:uuid` bis 8 |
| `uuid_1912:8`, `uuid:8`, `uuid_metadata` kleiner | die Treffer lagen an Name, Titel oder Schlagworten des Typs; unter F2 (nur `MetadataURL`) **nicht reproduzierbar** |
| `uuid_1912:8`, `uuid` kleiner | die Treffer hingen am Muster ohne Grenzen (Stück einer Hex-Folge oder halbe Bindestriche); nach Ottos Vorgabe **nicht reproduzierbar** |
| weniger als 8 Einträge am Dienst | der Dienst oder die Einträge haben sich seit dem 19.12. geändert; die Zahl der Zählung ist dann nicht mehr die Messlatte |

**F9 (nach dem Lauf, Otto): entfällt (reproduziert),** siehe Lauf 15:30 unten. Die Frage war: Zeigt der Lauf, dass
die 8 unter F2 nicht reproduzierbar sind, dann:

| Option | Folge |
|---|---|
| 1 | #596 so mergen; sh.ch bleibt `type_ambiguous` und gezählt |
| 2 | F2 erweitern: die UUID auch genau gleich im Namen des Typs (neue Regel, also neue Entscheidung) |

**Empfehlung 1.** Option 2 wäre eine neue Regel. Der Rest gehört zu A24b und F6.

**Lauf `a24-regeln` (Otto, 20.12.2026, 15:30, Stand 2be8682): reproduziert.**

- `wfs.geo.sh.ch`: 11 Einträge mit `type_ambiguous` am Dienst; die Probe wählt `uuid` 8, `type_ambiguous` 3. Die 8
  eindeutigen Treffer der Zählung vom 19.12. entstehen also unter F2 über den `MetadataURL`, mit begrenzter UUID.
  **F9 entfällt.**
- Gesamt: 67 Einträge beurteilt (wie in der Zählung vom 19.12.). Die Probe wählt `uuid` 8, `entry_title` 2, `keyword`
  1, `type_ambiguous` 56. Das entspricht der Erwartung aus §6.1: `uuid` 8, Titel 1, Schlagwort 2. Titel und
  Schlagwort sind vertauscht, die Summe von 11 stimmt.
- Paging: `gdi.berlin.de` wieder `complete` (3 Seiten, 14 899 Objekte).
- `vector.sitg.ge.ch` diesmal `address_busy`, also der Takt je Adresse. Nach Ottos Auswertung kein Codefehler; das
  `gateway` von 15:02 war damit nicht reproduzierbar.

**Prüflauf:** derselbe Block `a24-regeln` (§6.3):
`powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 596 -Name a24-regeln`
Bitte `regeln.txt` und `regeln-probe.json` anhängen.

## 7. Ergebnis der Zählung

**Lauf `a24-typen` (Otto, 19.12.2026, 22:28):** 20 Dienste, je Host einer, mit 67 Einträgen, die als `type_ambiguous`
notiert sind; Dauer 132 s. Kurzfassung nach Ottos Auswertung (keine Adressen):

- **XPlan:** 2 von 20 Diensten haben das Muster `xplan`, je mit 1 Eintrag. Die Vermutung aus A4b §10b (die kleinen
  Brandenburger Geoportale seien XPlan) trägt nicht. Daraus folgt F3 = 1, XPlan bleibt Notiz.
- **Alle Typen als ein Block (O4):**
  - Mit der Grenze 10 kämen 5 Dienste in Frage.
  - Mit der Grenze 25 kommen 4 Dienste dazu, die genau einen Eintrag haben (11–24 Typen).
  - Daraus folgt F4 = 1 mit 25.
- **Basel (`wfs.geo.bs.ch`):** 490 Typen, alle mit `MetadataURL`. Weder UUID noch Kennung passen zu einem der 37
  Einträge am Dienst. Das ist F6 (§5.2).
- Die übrigen Zahlen (Regeln, Teilen eines Dienstes) stehen in Ottos `typen.txt`/`typen.json`; sie liegen dieser
  Session nicht vor und sind hier nicht abgeschrieben.

## 8. Grenzen und Risiken

- **Ein Dienst je Host:** Hamburg und Schleswig-Holstein haben viele Dienste; gezählt wird je Host nur der mit den
  meisten Einträgen. Die Summen der Regeln gelten für diese Dienste, nicht für alle.
- **Was nur Capabilities nicht zeigen:**
  - Ob ein XPlan-Dienst eine Eigenschaft hat, die den Plan des Eintrags trifft (Name, Nummer), sieht nur
    `DescribeFeatureType` oder eine Seite. Das bleibt für O3, falls F3 wieder aufkommt.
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

**PR 2 (20.12.2026):**

- **[M] Typwahl** (`test_type_choice.py`, Fixture `features/wfs-2.0.0-keys.xml`): jede Regel; UUID mit und ohne
  Bindestriche, groß geschrieben, in einer Adresse; Kennung ohne UUID, zu kurz, fremd; Reihenfolge der Regeln; zwei
  Treffer gehen zur nächsten Regel, zwei Schlagworte mit je einem Typ sind zwei; Teilstring trifft nicht; Adresse und
  einziger Typ zuerst; WFS 1.1 mit `MetadataURL` als Text; OAPIF mit `describedby`; leere, lange, nicht druckbare und
  fremde Werte, Liste der Schlagworte gekappt; die Notiz nennt die Schlüssel, nie einen Wert; Probe mit den Schlüsseln
  der Ressource.
- **[M] Warteschlange und Lauf:** nur die Ressource eines Vektor-Dienstes bekommt die Schlüssel
  (`test_display_queue.py`); `read_rows` mit und ohne Fund in `earthx_record_state`, ein ganzer Lauf wählt über den
  Titel des Eintrags und zählt `type_by` und die Einzelheiten, Zusammenfassung und Zahlen ohne Titel oder Schlagwort
  (`integration/test_display_run_vector_service.py`, echtes Postgres der Sitzung); Abschnitt in `anzeige.md`
  (`test_cycle.py`).
- **[M] Probelauf:** Schlüssel an die Probe, Zählung je Regel, ganzer Lauf ohne Adresse, Titel, Schlagwort oder
  Kennung in Ausgabe und JSON (`test_vector_service_trial_probe.py`); Auswahl mit `--ambiguous-first` gegen das
  echte Postgres der Sitzung; `paging` je Art und die Summe (`jobs/test_display_trial.py`).
- **Nicht geprüft:** der Block `a24-regeln` unter PowerShell 5.1 (Vorprüfung: `test_local_check_script.py`) und jede
  echte Antwort eines Dienstes (`adr/0002`).
- **Review:** Subagent `reviewer` (Opus), kein Blocker. Eingearbeitet: Kennung ohne UUID nur als Ganzes, UUID nie als
  Stück einer Hex-Folge (je mit Test), „Entwürfe der Probe“ im Bericht, `too_many` beim Paging, Einzelheiten von
  `type_ambiguous` im Probelauf als Verbindung, `profile` in der Auswahl des Probelaufs, ein Test mit zu langem Titel.
  Nicht eingearbeitet: ein Test, dass `display_trial.main` die Zeile „Paging je Dienst“ druckt (braucht `ogr2ogr` und
  `tippecanoe`; getestet sind `paging_of` und `paging_line`).

**F8 = 2 (20.12.2026, §6.4):**

- **[M] Typwahl** (`test_type_choice.py`): UUID aus Landing Page oder Quellseite trifft im `MetadataURL`; dieselbe
  UUID in Name, Titel oder Schlagwort des Typs trifft nicht; Link ohne UUID zählt nicht; UUID als Stück einer längeren
  Hex-Folge im Link trifft nicht; Kennung und Link nennen verschiedene Typen → nächste Regel; `links` in `keys:` nur
  mit UUID; zu viele und zu lange Links gekappt.
- **[M] Warteschlange und Probelauf:** Landing Page aus `earthx_record_state` und Quellseite aus dem Eintrag gehen als
  Links zur Probe (`test_display_queue.py`, `integration/test_display_run_vector_service.py`,
  `test_vector_service_trial_probe.py`), ohne einen Link in Ausgabe oder JSON.
- **[M] Zählung** (`test_type_survey.py`): `uuid_1912` trifft eine UUID als Stück eines Hashes, `uuid` nicht;
  `uuid_metadata` nur im `MetadataURL`; `uuid_identifier` nur die Kennung; `chosen` je Eintrag aus `_chosen`.
- **Nicht geprüft:** welcher Weg die 8 Treffer bei `wfs.geo.sh.ch` erzeugt hat (§6.4, zeigt `a24-typen`).

**Nach dem zweiten Lauf `a24-regeln` (20.12.2026, §6.5):**

- **[M] Probelauf** (`test_vector_service_trial_probe.py`): Die Capabilities einer Probe beurteilen alle Einträge des
  Dienstes ohne weitere Anfrage (`uuid` über Kennung und über Landing Page, `entry_title`, Rest `type_ambiguous`);
  Capabilities nicht gelesen → `not_read`; ein Dokument, das die Zählung nicht liest → Code, ein Fehler →
  `count_error`. Einträge gehen nur an die Quelle mit derselben Capabilities-Adresse. Der ganze Lauf druckt die Zeile je
  Dienst und die Summe, ohne Wert. Eine Umleitungsschleife ergibt `gateway TooManyRedirects`.
- **[M] Auswahl** (`integration/test_display_run_vector_service.py`, echtes Postgres): Bei vier Seeds nimmt der
  Probelauf die Adresse, die die meisten mehrdeutigen Einträge teilen. `ambiguous_entries` liest sie je
  Capabilities-Adresse, mit Kennung und Landing Page.
- **Nicht geprüft:** jede echte Antwort (`adr/0002`). Ob die 8 Treffer reproduzierbar sind, zeigt erst der Lauf.

## 10. A24b — alle Typen eines Dienstes als ein Block (F4, F7)

Eigene Aufgabe mit eigenem Kürzel **A24b** (Otto, 19.12.2026), bisher „PR 3“ dieses Plans. Dieser Abschnitt ist ihr
Plan; A24b braucht keinen eigenen Plan-PR. Höchstens zwei PRs (§10.2), jeder in einer eigenen Session, Stufe B.
A24b PR 1 beginnt erst nach dem Merge von A24 PR 2, weil die Regel auf dessen Typwahl folgt. Kürzel in PR-Titel und
Log-Zeile: A24b.

### 10.1 Regel

Erst wenn kein Schritt aus A24 PR 2 genau einen Typ trifft, wird ein Dienst ein Block mit allen Typen, und nur, wenn
alles hier gilt:

- höchstens **25** Typen (`MAX_WHOLE_TYPES`; Typen anderer `itemType` zählen bei OAPIF nicht mit);
- der Dienst hat genau einen Eintrag **oder** alle Typen haben denselben `MetadataURL`.
  - „Ein Eintrag“ zählt die Warteschlange aus den Zeilen, die sie ohnehin liest: veröffentlichte Einträge, deren erste
    Dienst-Ressource dieselbe Adresse der Capabilities hat, wie in `type_survey.service_of`.
  - Die Probe bekommt die Zahl an der Ressource mit.

Sonst bleibt es bei `type_ambiguous`. Neue Einzelheit `whole:shared` bzw. `whole:types_gt_25`, damit der Bericht zeigt,
woran es lag.

### 10.2 Schnitt in zwei PRs

1. **A24b PR 1, Backend:** Regel in Warteschlange und Probe (§10.1), Import über alle Typen mit den Grenzen aus
   §10.3, Spalte `earthx_type`, eine Ebene der Kacheln (§10.4). Nur Blöcke, deren Typen **eine** Geometrieart haben;
   ein Block mit gemischten Arten endet im Import mit einem eigenen Grund (Name im Bau), der Eintrag bleibt ohne
   Block. Die Karte zeigt den Block mit dem Stil wie heute (`auto_style`); der Inspector zeigt `earthx_type` schon
   als Attribut. Frontend unverändert.
2. **A24b PR 2, Farbe je Typ und gemischte Geometrien:** Stil mit Klassen nach `earthx_type`, Legende der Typen
   (§10.4), Art `mixed` im Stil und `-nlt GEOMETRY` beim Zusammenführen; damit fällt die Grenze „eine Geometrieart“
   aus PR 1 weg.

Je PR unter 400 Zeilen, keine Migration (nächste freie Nummer auf `main` wäre **060**). Wird ein PR größer, kommt
weniger hinein, kein dritter PR.

### 10.3 Grenzen bei 25 Typen (F4: Seitenbudget, Frist, Speicher, Anfragen)

**Probe (höchstens 3 Anfragen, wie heute):**

- Capabilities, dann die erste Seite des ersten Typs. Die Zahl je Typ fragt die Probe **nicht**: Bei 25 Typen wären das
  25 Anfragen, und `REQUESTS_PER_ENTRY` (8) im Budget der Warteschlange stimmte nicht mehr.
- Fassung (F6 aus A4b): die Beschreibungen aller Typen und die erste Seite des ersten Typs. Eine Änderung mitten in
  einem anderen Typ sieht sie nicht; dafür gibt es die Erneuerung nach 180 Tagen (A4b §10c).
- Ein Typ ohne Paging führt nicht zur Notiz `paging_missing` in der Probe. Er wird im Import geprüft (unten).

**Import (Kind, `processing/vector_import.py`):**

- Je Typ eine Zahl (`RESULTTYPE=hits`), dann seine Seiten. Alle Grenzen gelten für den **ganzen Block**, nicht je Typ.
  `_service_pages` zählt über alle Typen weiter:

| Grenze | Wert | wirkt bei 25 Typen |
|---|---|---|
| Seiten je Import (`ImportLimits.max_pages`) | 500 | Summe über alle Typen; jeder Typ braucht mindestens eine Seite, also mindestens 25 |
| Objekte (`max_service_features`) | 500 000 | Summe der Zahlen bzw. der gelesenen Objekte; darüber `too_many` |
| Bytes der Seiten (`max_source_bytes`) | 1 GB | Summe; eine Seite höchstens 64 MB |
| Zeit (`ImportLimits.seconds`) | 1 800 s | **eine** Frist für Zahlen, Seiten und Werkzeuge des ganzen Imports (`_Runner`, `deadline` in `_service_pages`) |
| Speicher (`memory_bytes`) | 4 GB je Werkzeug, Worker 6 GB | unverändert, weil die Zahl der Objekte über alle Typen gedeckelt ist |
| Spalten (`max_columns`) | 100 | über die Vereinigung der Spalten aller Typen |

- **Obergrenze an Anfragen je Block:**

  | Schritt | Anfragen | Bemerkung |
  |---|---|---|
  | Probe | höchstens 3 | Capabilities, erste Seite; bei OAPIF 2 |
  | erster Import | höchstens **525** | 25 Zahlen und 500 Seiten |
  | Nachprüfung (alle 20 Tage) | höchstens 3 | wie die Probe |
  | Erneuerung (nach 180 Tagen) | höchstens 525 | wie ein neuer Import |

  - Dazu kommt je Host einmal `robots.txt`.
  - Wiederholungen eines `5xx` durch `gateway` sind keine eigene Anfrage des Plans, zählen aber beim Anbieter.
- **Zeit:**
  - Bei 1 s Abstand brauchen 525 Anfragen mindestens 525 s; das passt in die Frist von 1 800 s.
  - Ein Host mit `interval_s` 16 schafft in 1 800 s rund 110 Anfragen. Ein Block mit 25 Typen hat dort höchstens rund
    85 Seiten; größere enden als `time_limit`, wie heute bei einem einzelnen Typ (A4b §10c).
- **Seitenbudget je Host** (`service_pages_per_host` 1 800, F4 aus A4b): Die Schätzung eines Blocks ist
  `min(Summe je Typ, 500)`. Ein Typ ohne Zahl zählt wie heute mit 50 Seiten, also 25 × 50 = 1 250, gedeckelt auf 500.
  - Ein Block belegt so höchstens 500 der 1 800 Seiten eines Hosts und Laufs.
  - Der erste Auftrag eines Hosts passt immer (A4b §10a).
  - `address_shared` gilt unverändert.
- **Paging je Typ:**
  - Ein Typ ohne Paging und mit mehr Objekten, als auf eine Seite passen, beendet den Import mit `paging_missing`. Ein
    Block ohne diesen Typ wäre unvollständig.
  - `paging_unstable` und `truncated` gelten je Typ und beenden den ganzen Import.

### 10.4 Darstellung (F7 = 1)

- **Eine Ebene der Kacheln** mit allen Typen (`-l` wie heute) und einer Spalte `earthx_type` mit dem Titel des Typs
  (sonst seinem lokalen Namen). MVT-Route, Ebene „Vector“ und Inspector bleiben, wie sie sind; der Inspector zeigt
  den Typ als Attribut (A24b PR 1).
- **Farbe je Typ** über die Klassen des Stils, Spalte `earthx_type` (A24b PR 2). Heute gilt:
  - Die Palette hat 12 Farben (`PALETTE_SIZE`, Tokens `--data-class-0` … `--data-class-11` in `tokens.css`, nach
    Okabe-Ito); `vector_style.MAX_CLASSES` ist 12.
  - Mehr Klassen als Farben ergeben heute **eine** Farbe für die ganze Ebene (`vectorStyle.ts::parseClasses`).
  - Ein Block hat bis zu 25 Typen. Ohne neue Regel bekäme jeder Block mit mehr als 12 Typen eine Farbe.
- **Legende** nach `docs/ui/leitfaden.md` §7 (`MapLegend`, `LegendBody`): Typen als Liste Farbfeld · Name, ab sieben
  Zeilen zwei Spalten, unter 900 px eine; Farben von Daten nur als Ausnahme von „keine feste Farbe außerhalb
  `tokens.css`“ (`.class-swatch`), hell und dunkel.
- **Im Bau festzulegen (Otto, 19.12.2026):** wie viele Farben unterscheidbar bleiben und was ab dann gilt, z. B. eine
  gemeinsame Farbe für den Rest mit einer Zeile in der Legende. A24b PR 2 legt das fest, begründet es mit dem
  Leitfaden und trägt die Regel dort und im Entscheidungslog ein.
- **Gemischte Geometrien** (Punkte, Linien, Flächen; A24b PR 2): `-nlt GEOMETRY` statt `PROMOTE_TO_MULTI` beim
  Anhängen ans GeoPackage (`vector_import.py:981`). Der Stil aus A4 kennt nur **eine** Geometrieart je Ebene:
  `auto_style` schreibt `geometry`, und `vectorParts` in `frontend/src/vectorStyle.ts` zeichnet entweder Fläche mit
  Umriss, Linie oder Kreis. Dazu kommt eine Art `mixed`: Fläche, Linie und Kreis, je mit Filter auf die Geometrieart.
- Eigene Ebenen je Typ in der Ebenenliste (F7 Option 2) sind nicht Teil von A24b.

### 10.5 Tests und Prüfläufe

- **A24b PR 1:** 25 und 26 Typen, zwei Einträge am Dienst, gemeinsamer und verschiedene Metadaten-Links; die Grenzen
  über die Summe (500 Seiten, 500 000 Objekte, 1 GB, Frist); ein Typ ohne Paging; gemischte Geometrien enden mit dem
  eigenen Grund. **Prüflauf:** die 9 Dienste aus §7 (5 mit höchstens 10 Typen, 4 mit 11–24 Typen und einem Eintrag)
  durch Probe und Kind, ohne Upload, wie `a4b-seiten`.
- **A24b PR 2:** Stil und Legende mit wenigen Typen, mit so vielen, wie Farben unterscheidbar bleiben, und mit 25;
  gemischte Geometrien; Browserprüfung hell und dunkel in den Größen des Leitfadens.

### 10.6 Nicht in A24b

- XPlan mit Filter (F3 = 1), Basel (F6) und Dienste mit mehr als 25 Typen (F5), wie §6.2.

### 10.7 Lücken vor dem Bau von A24b PR 1 (20.12.2026)

Auftrag von Otto vom 20.12.2026 (Kürzel A24b, Stufe B). Vor dem Bau den Code auf `main` (298cb6e) gelesen: Typwahl
(`feature_capabilities._chosen`), Probe (`display_probe.probe_vector_service`), Nachprüfung
(`display_vector.head_vectors`), Warteschlange, Auftrag an den Worker (`display_imports.request_import`,
`jobs/display_import.py` `job.json`) und Import (`vector_import._service_pages`, `_merge`). Drei Lücken ändern den
Bau; sie sind unten als F10–F12 gefragt. Bis zu den Antworten ist nichts gebaut.

**Was der Code vorgibt [P]:**

- Der Block eines Dienstes hat **eine** Adresse (`BlockAddress.endpoint`): heute `GetFeature` mit genau einem Typ in
  `TYPENAMES`. Der Worker bekommt nur sie (`earthx_display_import.source` → `job.json` mit `source`, `profile`,
  `dataset_id`) und pagt durch sie.
- Die Nachprüfung probt den Block mit `{"href": endpoint}` allein (`display_vector.py:228`), ohne Schlüssel des
  Eintrags und ohne die Zahl der Einträge. Eine Adresse mit mehreren Namen in `TYPENAMES` gibt heute
  `type_ambiguous address_many` (`_chosen`).
- OGC API Features hat keine Adresse für mehrere Collections; `items` gehört zu genau einer.
- Der Worker kennt von einem Typ nur, was in der Adresse steht, also den Namen, nicht den Titel. `earthx_type` soll nach
  §10.4 den Titel tragen, sonst den lokalen Namen.

**Im Bau festgelegt, ohne Frage (folgt aus §10.3 und dem Code) [A]:**

- **Geometrieart:** Die Probe kennt sie nicht (Capabilities nennen sie nicht, `DescribeFeatureType` je Typ sprengte die
  3 Anfragen). Der Import liest sie je Seite mit (GeoJSON: `geometry.type`; GML: das GML-Element unter der Eigenschaft
  eines Objekts) und endet beim ersten Typ einer anderen Art als `types_mixed`, bevor er dessen weitere Seiten holt. Kein
  Eintrag bekommt dann einen Block; der Bericht zählt den Grund wie jeden anderen.
- **Erkennung im Import:** Ein Auftrag mit mehreren Namen in `TYPENAMES` ist ein Block aus allen Typen. Je Typ eine
  Zahl, dann seine Seiten, alle über **eine** Sitzung der Seiten, also auf dem Takt des Hosts für alle Typen zusammen.
- **Doppelte Objekte** zählt der Import je Typ: Zwei Typen dürfen dieselbe Kennung `1` haben.
- **Typ ohne Paging** (WFS 1.1 oder ohne `ImplementsResultPaging`; das gilt für den ganzen Dienst): Die Probe fragt keine
  Zahl (§10.3), also prüft der Import je Typ. Ohne Zahl oder mit mehr als 5 000 Objekten (`PAGE_MAX`) endet er als
  `paging_missing` ohne Download; sonst eine Antwort, und liefert sie weniger Objekte als die Zahl, ebenfalls
  `paging_missing`.
- **`earthx_type`** setzt der Import nach dem Anhängen der Seiten eines Typs über die Kennungen der neuen Zeilen im
  GeoPackage (`fid`); eine gleichnamige Spalte der Quelle wird dabei überschrieben.
- **Neue Regel `whole`** in `TYPE_RULES`; der Bericht zählt sie wie die anderen.

**Fragen:**

| Frage | Optionen | Empfehlung |
|---|---|---|
| **F10** Welche Adresse hat ein Block aus allen Typen, und wie findet die Nachprüfung ihn wieder? | 1 `GetFeature` mit allen Typnamen in `TYPENAMES`, durch Komma getrennt. Eine Adresse, die mehrere Typen nennt, wird zum Block dieser Typen, wenn es sie alle gibt und es höchstens 25 sind. Das gilt dann auch für eine Adresse aus dem Katalog (heute `address_many`), ohne die Regel „ein Eintrag oder gemeinsamer Link“ · 2 Adresse wie 1, aber nur die Nachprüfung liest sie als Block (ein Merkmal an der Ressource); eine Adresse aus dem Katalog mit mehreren Typen bleibt `address_many` | **1**: eine Regel für Probe und Nachprüfung, kein verstecktes Merkmal. Nennt der Anbieter die Typen selbst in der Adresse, sagt das mehr als ein einzelner Eintrag. Ein neuer oder entfernter Typ ändert den Block erst bei der Erneuerung bzw. gibt `type_missing`, wie heute bei einem Typ |
| **F11** OGC API Features mit mehreren Collections in A24b? | 1 nein: A24b nur WFS; OAPIF bleibt `type_ambiguous` mit neuer Einzelheit `whole:oapif`, gezählt · 2 ja, mit einer eigenen Adressform (Liste der Collections und ihre Kennungen) und einem Import je Collection | **1**: Der Auftrag nennt WFS, es gibt keine Standardadresse für mehrere Collections, und PR 1 bleibt näher an 400 Zeilen. Die Zählung zeigt, ob OAPIF später lohnt |
| **F12** Woher kennt der Worker den Titel eines Typs für `earthx_type`? | 1 Migration **062**: Spalte `types` (JSON, Name → Titel) in `earthx_display_import`. Die Probe gibt die Titel am Entwurf mit, der Schritt schreibt sie mit dem Auftrag, `job.json` trägt sie · 2 ohne Migration: Das Kind holt die Capabilities noch einmal (eine Anfrage mehr je Import, höchstens 526) und liest die Titel mit einem eigenen kleinen Leser in `processing` · 3 nur der lokale Name in A24b PR 1; Titel später | **1**: Der Schritt hat die Titel schon, die Obergrenze von 525 Anfragen bleibt, und es gibt keinen zweiten Leser für Capabilities. Die Legende von PR 2 zeigt dann Titel wie „Bebauungspläne“ statt `BP_Plan`. 2 lädt die Capabilities ein zweites Mal beim Anbieter, 3 verschiebt das Problem nur auf PR 2 |

Nach den Antworten: Bau von A24b PR 1 auf diesem Branch, mit Prüfblock (höchstens 40 Proben, je Host eine, zuerst
Dienste mit `type_ambiguous`; je Dienst Zeit, Spitzenspeicher, Typen, Objekte je Typ, Paging) statt der 9 Dienste aus
§10.5.

### 10.8 Antworten Otto (20.12.2026)

- **F10 = 1, mit zwei Bedingungen.** (a) Die Adresse mit allen Namen in `TYPENAMES` ist nur die **Kennung** des Blocks.
  In WFS 2.0 heißt eine Kommaliste in `TYPENAMES` innerhalb einer Abfrage Join. Der Import fragt deshalb jeden Typ
  einzeln ab, mit eigenem Paging, und schickt die Liste nie so an den Dienst; ein Test sichert das ab. (b) Die
  Bedingung aus §10.1 gilt weiter, auch für Adressen aus dem Katalog: ein Block nur bei genau einem Eintrag am Dienst
  oder gemeinsamem Metadaten-Link, höchstens 25 Typen.
- **F11 = 1:** OAPIF mit mehreren Collections nicht in A24b, gezählt als `whole:oapif`.
- **F12 = 1:** Migration 062 mit der Spalte `types` am Import-Auftrag; landet vor dem Merge eine andere 062 auf `main`,
  wird umnummeriert.
- Die ohne Frage festgelegten Punkte aus §10.7 bleiben so.

### 10.9 Gebaut in A24b PR 1 (20.12.2026)

Draft-PR [#600](https://github.com/oscipal/earthX/pull/600), derselbe Branch wie §10.7.

- **Typwahl** (`feature_capabilities._chosen`): Finden die Regeln aus A24 keinen Typ, wird der Dienst zum Block aus
  allen Typen (Regel `whole`), wenn er höchstens 25 Typen hat (`MAX_WHOLE_TYPES`) und entweder genau ein Eintrag an ihm
  hängt oder alle Typen denselben Metadaten-Link haben. Sonst bleibt er `type_ambiguous`. Die neue Einzelheit steht
  **zuletzt**: `whole:types_gt_25`, `whole:shared` (mehrere Einträge, kein gemeinsamer Link), `whole:oapif` (F11),
  `whole:crs` (die Typen haben nicht alle dasselbe `DefaultCRS`; jeder Typ antwortet in seinem eigenen, und alle Seiten
  kommen in eine Ebene) oder `whole:labels` (Namen und Titel passen als JSON nicht in die 32 KB der Spalte `types`).
  Eine Adresse, die mehrere Typen nennt (aus dem Katalog oder die Kennung eines Blocks), fällt unter dieselbe
  Bedingung (F10 b). Erfüllt sie die Bedingung nicht, bleibt sie `address_many`; ein Name, den es nicht gibt, gibt
  `type_missing`.
- **Probe** (`display_probe.probe_vector_service`): zwei Anfragen, Capabilities und die erste Seite des **ersten**
  Typs; keine Zahl. Die Schätzung der Seiten ist 50 je Typ mit Paging, sonst 1 je Typ, höchstens 500. Der Entwurf
  trägt die Titel der Typen (`Draft.types`, höchstens 200 druckbare Zeichen, sonst der lokale Name). Der Schritt zählt
  den Block unter `whole_service`.
- **Nachprüfung:** Die Warteschlange zählt je Datensatz die Einträge an seinem Dienst (`service_entries`). Den Dienst
  erkennt sie am Host in Kleinbuchstaben ohne Schema und Benutzer, am Pfad ohne `/` am Ende und an den übrigen
  Parametern ohne die einer WFS-Anfrage (`service_key`). Es zählt jeder Eintrag mit einem Vektordienst, auch einer, den
  die Warteschlange nicht nimmt (Lizenz, gesperrter Host, `http`): Auch zu ihm können die Typen gehören. Die Nachprüfung
  gibt diese Zahl mit (`earthx:entries`). Hängt inzwischen ein
  zweiter Eintrag ohne gemeinsamen Link am Dienst, endet der Block bei der Nachprüfung als `type_ambiguous`
  `whole:shared`.
- **Auftrag:** Migration **062** `display_import_types`, Spalte `types` (JSON-Objekt Name → Titel, höchstens 32 KB).
  `request_import` schreibt sie, ein neuer Auftrag derselben Quelle ohne Titel behält sie, eine andere Quelle verwirft
  sie. Der Worker liest sie beim Claim, `job.json` trägt sie.
- **Import** (`vector_import.run_import`): Eine Quelle mit mehreren Namen in `TYPENAMES` wird in eine Adresse je Typ
  zerlegt (`TYPENAMES=<ein Name>`, F10 a). Je Typ: eigene Zahl, eigenes Paging und eigene Prüfung auf Vollständigkeit
  und Doppelte. Ein leerer Typ ist erlaubt.
  - **Grenzen über die Summe:** 500 Seiten, 500 000 Objekte, 1 GB und eine Frist.
  - **Takt:** alle Typen über eine Sitzung der Seiten, also gemeinsam auf dem Takt des Hosts.
  - **Ohne Paging:** ohne Zahl oder über 5 000 Objekte `paging_missing` ohne Download. Liefert eine Antwort weniger
    Objekte als die Zahl, ebenfalls `paging_missing`.
  - **Geometrieart:** wird je Seite gelesen. Ein Typ einer anderen Art endet als `types_mixed`, bevor seine weiteren
    Seiten geholt werden.
  - **`earthx_type`:** Nach dem Anhängen eines Typs setzt der Import die Spalte über die FID der neuen Zeilen auf den
    Titel. Eine gleichnamige Spalte der Quelle wird überschrieben. Die FID-Spalte des GeoPackage heißt beim Block
    `earthx_fid`, denn ein GeoPackage nimmt ein ganzzahliges Feld `fid` der Quelle als FID, und zwei Typen, die beide ab 1
    zählen, stießen zusammen. `earthx_type` fällt nie der Grenze von 100 Spalten zum Opfer.
  - **Leerer Typ:** Er ist erlaubt, wenn der Dienst keine Zahl oder `0` nennt. Nennt er mehr, endet der Import als
    `paging_unstable`.
  - **Ergebnis:** `types` mit Seiten, Objekten und Zahl je Typ, nach Platz, ohne Namen.
- **Probelauf** (`vector_service_trial_probe`, `display_trial`): Der Probelauf zählt die Einträge je Dienst wie die
  Warteschlange. Ein Block geht unabhängig von seiner Schätzung ans Kind, und Blöcke kommen zuerst; das Kind hält ihn
  bei 100 Seiten für alle Typen zusammen an (`too_many`). Je Dienst nennt die Zeile `types`, `type_features` und
  `type_pages` nach Platz, ohne Typnamen.

**Abweichungen von §10.3 und §10.7:**

- Die Nachprüfung bekommt die Zahl der Einträge mit; §10.7 nannte sie nur als Lücke. Ohne sie könnte sie F10 b nicht
  prüfen.
- Die Probe fragt für einen Block keine Zahl, auch nicht für den ersten Typ; `too_many` und `paging_missing` prüft
  erst der Import je Typ.
- Die Einzelheiten von `type_ambiguous` haben ein Element mehr (`whole:*` zuletzt); `keys:…` und die Größe stehen
  davor, Auswertungen, die das letzte Element lasen, lesen jetzt das vorletzte.
- Eine Katalogadresse mit mehreren Namen, von denen einer fehlt, gibt jetzt `type_missing` statt `address_many`.
- Neu nach dem Review: `whole:crs`, `whole:labels`, der Schlüssel des Dienstes in der Zählung und die FID-Spalte
  `earthx_fid`. Ein Typ ohne bekanntes KBS ergibt in einem Block `whole:crs`, nicht `crs_unknown`.

**Bekannte Grenzen:**

- Die Titel am Auftrag schreibt der Schritt nur, wenn er einen Auftrag neu stellt oder zurücksetzt. Ändert ein Anbieter
  nur einen Titel, bleibt die alte Beschriftung bis zur nächsten Fassung des Dienstes.
- Zwei Adressen eines Dienstes mit verschiedenen Pfaden (etwa `/wfs` und `/ows`) zählen als zwei Dienste.

**Nicht in PR 1:** Farbe je Typ, Legende und gemischte Geometriearten (PR 2, §10.2). Dienste mit gemischten
Geometriearten enden bis dahin als `types_mixed` und werden gezählt.

### 10.10 Prüfblock `a24b-block`

Probe und Kind wie `a24-regeln`, ohne Upload: höchstens 40 Proben, je Host eine, zuerst Hosts mit `type_ambiguous`;
höchstens 10 Dienste gehen ans Kind, Blöcke zuerst. Die Entwürfe mit Adressen bleiben im Container unter `/tmp`; nach
`$out` gehen nur Zählungen ohne Adresse, Typname, Titel oder Kennung.

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 600 -Name a24b-block`

<!-- local-check:a24b-block -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('block.txt', 'block-probe.json', 'block-seiten.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Block aus allen Typen: hoechstens 40 Proben, je Host eine, zuerst Hosts mit type_ambiguous; bis 10 Dienste durch das Kind, Bloecke zuerst ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'block.txt'
$steps = 'python -m earthx.discovery.vector_service_trial_probe --max-services 10 --max-probes 40 --min-pages 1 --max-pages 100 --ambiguous-first --seed a24b-block --drafts /tmp/service-drafts-a24b.json --json /run/block-probe.json && python -m earthx.jobs.display_trial --profile vector-service --drafts /tmp/service-drafts-a24b.json --json /run/block-seiten.json'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Block-Probelauf endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'block.txt fehlt oder ist leer' }
foreach ($name in @('block-probe.json', 'block-seiten.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartung [A]:**

- **Proben:** bis 40, je Host eine, die Hosts mit `type_ambiguous` zuerst. In „Typ je Regel“ erscheint `whole` bei den
  Diensten mit einem Eintrag oder gemeinsamem Link und höchstens 25 Typen (die Zählung in §7 nennt 9 solche Dienste).
  Je Probe zeigt die Zeile `N Typen`. Der Rest bleibt `type_ambiguous` mit `whole:types_gt_25`, `whole:shared` oder
  `whole:oapif` als letzter Einzelheit; Basel (`wfs.geo.bs.ch`) gehört zu `whole:types_gt_25` (F6).
- **Kind:** je Block eine Zeile mit `seconds`, `peak_mb`, `types`, `type_features`, `type_pages` und `paging`.
  - **Bestanden:** `passed` mit `paging` `complete` oder `complete_no_count`, `peak_mb` unter rund 500.
  - **Kein Fehler des Baus**, aber bitte melden: `types_mixed` (Fall für PR 2), `paging_missing` (ein Typ ohne Paging
    mit mehr als 5 000 Objekten) und `too_many` (der Block hat mehr als die 100 Seiten des Probelaufs).
  - **Befund:** `gap`, `duplicates` oder `truncated` je Typ.
- **Gibt es keinen Block,** zeigt die Ausgabe, wie viele Dienste nur geprobt wurden; dann ist der Import des Blocks
  ungeprüft, kein Fehler. Ein zweiter Lauf mit `--seed a24b-block-2` nimmt andere Hosts.
- **Dauer:** Proben wenige Minuten; das Kind höchstens 10 × 100 Seiten mit mindestens 1 s je Anfrage plus Werkzeuge,
  unter 30 min.
- Bitte `block.txt`, `block-probe.json` und `block-seiten.json` anhängen.

**Ergebnis (Otto, 20.12.2026 18:11, 402 s): PR 1 reicht so.**

- **Proben:** Regel `whole` 9-mal, davon 6 Dienste, die vorher `type_ambiguous` waren.
- **Kind, 10 Dienste:**
  - **3 Blöcke `passed`:** govconnect mit 2 Typen, nuthetal mit 2, beeskow mit 11 Typen und 55 Objekten (davon 6 Typen
    ohne Objekt); Paging jeweils `complete`.
  - **Richtige Abbrüche:** `paging_missing` (brandenburg, 91 454 Objekte ohne Paging) und `paging_unstable` (sg.ch,
    Lücke bei 5 000).
  - **Gemischte Geometrien:** `types_mixed` 2-mal, `geometry_mixed` 1-mal. Das hebt PR 2 auf (F13).
  - **`format_error` `head:json`:** einmal, bei www.geodatenportal.sachsen-anhalt.de (F15).
- Für PR 1 keine Änderung mehr.

### 10.11 Fragen für A24b PR 2 (20.12.2026, nach `a24b-block`)

Otto hat PR 2 am 20.12.2026 umrissen: Farbe je Typ, Legende, gemischte Geometrien auch im Backend. PR 2 kommt auf einem
zweiten Branch nach dem Merge von #600, nächste freie Migration **063**. Die Fragen stehen hier, bevor der Bau beginnt.

**Ohne Frage festgelegt [A]:**

- **Spalte der Klassen:** Bei einem Block nimmt der Stil immer `earthx_type`. Heute wählt `choose_class_column` die
  Spalte selbst und könnte bei einem Block eine andere nehmen oder gar keine.
- **Farben je Typ:** Die Werte von `earthx_type` kommen aus den Objekten. Ein Typ ohne Objekt hat deshalb keine Klasse
  im Stil, und die Farben verteilen sich nach der Zahl der Objekte, die häufigsten zuerst (wie heute in `auto_style`).
- **Gemischt heißt Punkt, Linie und Fläche:** Eine `GeometryCollection` in einem Objekt bleibt `geometry_mixed`, denn
  sie lässt sich keiner Art zuordnen.

| Frage | Optionen | Empfehlung |
|---|---|---|
| **F13** Gemischte Geometrien (3 von 10 Diensten im Lauf): Wie weit hebt PR 2 sie auf? | 1 Backend und Anzeige, für Blöcke (`types_mixed`) **und** einzelne Dienste und Dateien (`geometry_mixed` bei Punkt, Linie, Fläche in einer Quelle): eine Kachelebene, Geometrieart `mixed` (Migration 063 erweitert den CHECK von `earthx_display_import.geometry`, `auto_style` schreibt `mixed`, der Stil zeichnet Kreis, Linie und Fläche je über einen Filter auf die Geometrieart), dieselben Grenzen wie bisher · 2 wie 1, aber nur für Blöcke; `geometry_mixed` bleibt ein Abbruch · 3 eine Kachelebene je Geometrieart (bis zu drei Ebenen je Block) | **1**: Otto nennt beide Codes; MapLibre und tippecanoe kennen gemischte Ebenen schon, also bleibt es bei einer Ebene, einer Route und einer Legende. 3 brächte drei Ebenen in Ebenenliste und Inspector |
| **F14** Typen ohne Objekte (bei beeskow 6 von 11): Wie erscheinen sie? | 1 nicht in Legende und Palette, sie verbrauchen keine Farbe. Das Ergebnis des Imports zählt sie getrennt (`types_empty`), der Bericht auch, ohne Namen · 2 in der Legende ausgegraut mit „no features“ · 3 ein leerer Typ beendet den Block | **1**: So hat Otto es beschrieben. Eine Legende soll zeigen, was die Karte zeigt, und 3 nähme Blöcke wie beeskow ganz weg |
| **F15** `format_error` `head:json` bei www.geodatenportal.sachsen-anhalt.de: Was liefert der Dienst? | 1 Der Prüfblock von PR 2 gibt die **Art** der Antwort aus, nie ihren Inhalt: Medientyp, Größe und eine von `json_invalid`, `json_no_object`, `json_feature`, `json_geometry`, `json_exception` (Schlüssel wie `exception`, `exceptions`, `error`), `json_other_type`. Danach entscheidet Otto, ob der Import diese Form als GeoJSON liest · 2 gleich auf GML zurückfallen, wenn JSON scheitert (eine Anfrage mehr je Seite und Dienst) · 3 nichts tun, der Dienst bleibt `format_error` | **1**: Ohne die Art bleibt offen, ob es eine Fehlermeldung oder GeoJSON in anderer Form ist; 2 umginge die Frage und verdoppelte im schlimmsten Fall die Anfragen beim Anbieter |
| **F16** Palette bei mehr als 12 Typen mit Objekten: Was gilt? | 1 bis 12 Typen je eine Farbe. Ab 13 behalten die 11 häufigsten Typen ihre Farbe, der Rest teilt eine zwölfte, neutrale Farbe mit einer Legendenzeile „Other types (n)“. Der Inspector nennt den Typ weiter. Regel in `docs/ui/leitfaden.md` §7 und im Entscheidungslog · 2 die Palette auf 25 Farben erweitern · 3 ab 13 eine Farbe für die ganze Ebene (heute so in `vectorStyle.ts::parseClasses`), die Legende listet die Typen ohne Farbe | **1**: Die 12 Farben nach Okabe-Ito sind hell und dunkel unterscheidbar, 25 Farben wären es nicht. 3 verlöre die Farbe gerade dort, wo viele Typen sie brauchen. Da leere Typen keine Farbe verbrauchen (F14), betrifft es nur Blöcke mit mehr als 12 Typen mit Objekten |

### 10.12 A24b PR 2 (20.12.2026)

**Antworten Otto (20.12.2026), alle wie empfohlen:**

- **F13 = 1:** gemischte Geometrien in Backend und Anzeige, für Blöcke (`types_mixed`) und einzelne Dienste und Dateien
  (`geometry_mixed`). Eine Kachelebene mit `geometry` = `mixed` (Migration 063), der Stil zeichnet Kreis, Linie und
  Fläche je mit einem Filter. Die Grenzen bleiben.
- **F14 = 1:** leere Typen nicht in Legende und Palette, gezählt als `types_empty`, ohne Namen.
- **F15 = 1:** Der Prüfblock gibt nur die Art der Antwort aus (Medientyp, Größe, Art des JSON), nie den Inhalt. Danach
  entscheidet Otto, ob der Import diese Form als GeoJSON liest.
- **F16 = 1, mit Zusatz:** Ab 13 Typen mit Objekten behalten die 11 häufigsten ihre Farbe, der Rest teilt die zwölfte
  als „Other types (n)“. Die Zuordnung ist stabil: Gleichstand entscheidet der Typname, und eine Nachprüfung ändert die
  Farben nur, wenn sich die Reihenfolge der elf wirklich ändert. Regel in `docs/ui/leitfaden.md` §7 und im Log.
- Festgelegt: Ein Block nimmt die Farbe immer aus `earthx_type`.

**Gebaut:**

- **Migration 063** `display_import_mixed`: Der CHECK von `earthx_display_import.geometry` kennt `mixed`. Der Rückweg
  löscht die Importe der Art `mixed`, weil die alte Prüfung sie nicht kennt; der Schritt stellt sie neu.
- **Import, gemischte Geometrien (F13):**
  - Die Prüfung auf `types_mixed` ist weg, ebenso das Mitlesen der Geometrieart je Seite.
  - Die Seiten eines Dienstes kommen in eine GeoPackage-Ebene beliebiger Geometrie (`-nlt GEOMETRY`), denn eine Seite
    mit Punkten und eine mit Flächen dürfen aufeinander folgen.
  - Nennt eine Ebene keine Geometrieart, liest der Import die Arten ihrer Objekte (`SELECT DISTINCT OGR_GEOMETRY`).
    Hat sie genau eine, schreibt er `data.fgb` in dieser Art. Hat sie mehrere, schreibt er `data.fgb` ohne festen Typ
    und gibt tippecanoe eine FlatGeobuf-Datei je Art in dieselbe Ebene, denn tippecanoe liest eine FlatGeobuf-Datei nur
    mit einer Art. Ergebnis und Stil sagen dann `mixed`.
  - Eine `GeometryCollection` in einem Objekt bleibt `geometry_mixed`.
- **Leere Typen (F14):** Das Ergebnis eines Blocks zählt `types_empty:<n>` in seinen Einzelheiten; der Worker lässt die
  Einzelheit zu. Ein Typ ohne Objekte hat keinen Wert in `earthx_type`, also weder Klasse noch Farbe.
- **Art einer JSON-Antwort (F15):** Eine Seite, die keine Sammlung von Objekten ist, endet weiter als `format_error`
  mit `head:json`. Dazu kommen:
  - `json:<art>`, eine von `invalid`, `no-object`, `feature`, `geometry`, `exception`, `no-features` oder `other-type`
    (Bindestriche, weil die Einzelheiten des Workers keinen Unterstrich zulassen);
  - `ctype:<Medientyp>`, mit `other` für einen Medientyp aus anderen Zeichen und `none` ohne Angabe;
  - `size:<Bytes>`.
  Das gilt für jede Seite, die keine Seite ist, auch bei GML.
- **Stil (F16):** Ein Block färbt nach `earthx_type`, alle bis zu 25 Typen gezählt. Ab 13 Typen stehen die 11 häufigsten
  in `classes.values` und der Rest in `classes.other` (Farbe und Zahl der Typen). Reihenfolge nach Zahl der Objekte,
  Gleichstand nach dem Wert von `earthx_type`. Den Wert vergibt der Import nach festen Regeln, also bleibt die
  Reihenfolge bei gleichen Zahlen gleich. Hat ein Block nur einen Typ mit Objekten, bekommt die Ebene eine Farbe.
- **Frontend:**
  - `vectorStyle.ts` liest `mixed` und `classes.other`. Eine Ebene der Art `mixed` hat vier Teile: Fläche, Umriss,
    Linie und Punkt, je mit dem Filter `['in', ['geometry-type'], …]` auf ihre Art. Werte außerhalb der elf bekommen
    die geteilte Farbe.
  - Die Legende endet mit „Other types (n)“; das Farbfeld einer Ebene der Art `mixed` ist ein Quadrat.
  - Ein Klick sucht Punkte und Linien mit dem weiten Radius, Flächen und Umrisse mit dem engen, wie bisher je
    Geometrieart.

**Abweichungen und Grenzen:**

- „Typname“ für den Gleichstand ist der Wert von `earthx_type`, also der Titel des Typs oder sein lokaler Name, denn
  nur er steht in den Daten. Haben zwei Typen denselben Titel, teilen sie Klasse und Farbe.
- Die Art einer Antwort steht bei jedem `format_error` einer Seite, nicht nur bei `head:json`.
- Eine Datei, die keine Geometrieart nennt, wird einmal mehr gelesen (`SELECT DISTINCT OGR_GEOMETRY`). Das trifft
  Dienste immer und Dateien nur, wenn GDAL die Art nicht kennt (gemischtes GeoJSON, GeoPackage mit `GEOMETRY`).

#### Prüfblock `a24b-mixed`

Wie `a24b-block`, mit demselben Seed, damit dieselben Hosts wieder drankommen: höchstens 40 Proben, je Host eine, zuerst
Hosts mit `type_ambiguous`; höchstens 10 Dienste gehen ans Kind, Blöcke zuerst. Ohne Upload. Nach `$out` gehen nur
Zählungen ohne Adresse, Typname, Titel oder Kennung.

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 602 -Name a24b-mixed`

<!-- local-check:a24b-mixed -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('mixed.txt', 'mixed-probe.json', 'mixed-seiten.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Gemischte Geometrien und leere Typen: hoechstens 40 Proben, je Host eine, zuerst Hosts mit type_ambiguous; bis 10 Dienste durch das Kind, Bloecke zuerst ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'mixed.txt'
$steps = 'python -m earthx.discovery.vector_service_trial_probe --max-services 10 --max-probes 40 --min-pages 1 --max-pages 100 --ambiguous-first --seed a24b-block --drafts /tmp/service-drafts-a24b.json --json /run/mixed-probe.json && python -m earthx.jobs.display_trial --profile vector-service --drafts /tmp/service-drafts-a24b.json --json /run/mixed-seiten.json'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Probelauf endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'mixed.txt fehlt oder ist leer' }
foreach ($name in @('mixed-probe.json', 'mixed-seiten.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartung [A]:**

- **Proben:** wie im Lauf von 18:11, sofern der Harvest dieselben Einträge nennt: `whole` rund 9-mal.
- **Kind, je Dienst eine Zeile mit `geometry`:**
  - **Die drei Dienste mit `types_mixed` bzw. `geometry_mixed`:** jetzt `passed` mit `geometry mixed`. Endet einer mit
    `geometry_mixed`, hat ein Objekt eine `GeometryCollection`; bitte melden.
  - **beeskow:** `passed`, in `detail` `types_empty:6`.
  - **sachsen-anhalt:** weiter `format_error`, in `detail` `head:json`, `json:<art>`, `ctype:<Medientyp>` und
    `size:<Bytes>`. Danach entscheidest du F15 (GeoJSON lesen oder nicht).
  - brandenburg `paging_missing` und sg.ch `paging_unstable` wie vorher.
- **Dauer:** wie `a24b-block`, rund 7 min.
- Bitte `mixed.txt`, `mixed-probe.json` und `mixed-seiten.json` anhängen.

#### Ergebnis `a24b-mixed` (Otto, 21.12.2026, 430 s)

- `passed` 6: plis-bb und rietz-neuendorf mit `geometry mixed`, beeskow mit `types_empty:5`. Die Abbrüche sind richtig.
- **F15 entschieden:** sachsen-anhalt liefert `json:invalid` (`application/json`, rund 1,4 MB). Der Import liest kein
  GeoJSON dieser Form, es bleibt `format_error`.
- **Geprüft: `json:invalid` kommt nicht aus einem gekürzten Lesen.** `_read_page` liest nur die ersten 1 024 Bytes, um
  JSON von GML zu unterscheiden; `_read_json` parst danach die ganze Datei (`json.loads` über alle Bytes). Die Datei ist
  die ganze Antwort:
  - Das Gateway kürzt nie. Eine Antwort über der Grenze (64 MB je Seite) endet als `too_large`, eine abgebrochene
    Verbindung als `unreachable`; beides vor dem Lesen.
  - 1,4 MB liegen weit unter der Grenze.
  Die ganze Antwort ist also kein gültiges JSON. `json:invalid` umfasst drei Fälle, die der Import nicht trennt:
  - ein Syntaxfehler;
  - eine Kodierung außer UTF-8/16/32;
  - eine zu tiefe Verschachtelung.
  Ein `json:truncated` gibt es deshalb nicht.

**Ausrollen:** Migration 063 läuft vor dem neuen Worker, lokal und auf dem Server.
- **Lokal:** Mit `docker compose up -d --build` wartet `worker` auf `catalog-load` (`depends_on`,
  `service_completed_successfully`, `docker-compose.yml`), und `catalog-load` wendet die Migrationen an. Scheitert
  `catalog-load`, startet der neue Worker nicht.
- **Server:** In `compose.prod.yaml` gilt dieselbe Abhängigkeit. `deploy/release.sh` führt zudem `catalog-load` vor dem
  Start der Dienste aus.
- Ein eigener Befehl ist nicht nötig.

#### Browser-Prüfung (nach dem Merge und einem Harvest mit Importen)

Für jeden Punkt hell und dunkel, in 1440 × 900 und unter 900 px Breite (Leitfaden §9):

1. **Block mit mehreren Typen, eine Geometrieart** (etwa govconnect oder nuthetal): „Show on map“. Jeder Typ hat eine
   eigene Farbe, die Legende über der Karte und im Layer-Manager nennt die Titel der Typen. Ein Klick auf ein Objekt zeigt
   unter „Attributes“ die Zeile `earthx_type`.
2. **beeskow** (11 Typen, davon 6 leer): Die Legende hat 5 Zeilen, keine für einen leeren Typ.
3. **Dienst mit gemischter Geometrie:** Punkte als Kreise mit hellem Rand, Linien in 1.5 px, Flächen gefüllt mit
   Umriss, alle in den Farben ihres Typs. Das Farbfeld der Legende ist ein Quadrat. Klick: Ein Punkt oder eine Linie
   wird knapp daneben noch getroffen, eine Fläche nur auf ihr.
4. **Block mit mehr als 12 Typen mit Objekten,** falls einer dabei ist: 11 Farben und am Ende „Other types (n)“ in der
   zwölften. Eine lange Liste nimmt über der Karte zwei Spalten, im Layer-Manager eine, nichts scrollt.
5. **Deckkraft und Auge:** Der Schieber ändert alle vier Teile einer Ebene der Art `mixed`, das Auge blendet alle aus.
6. **Themawechsel:** Die Farben einer Ebene der Art `mixed` folgen dem Thema.
