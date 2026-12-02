# A3b — Stichprobe ohne Kippen durch `empty`, Probe-Kacheln aus einem Übersichtsbild

- **Aufgabe:** Folge des ersten echten Laufs der Anzeige (Harvest 30.11.2026, PR
  [#483](https://github.com/oscipal/earthX/pull/483), Freigabedatei `backend/catalog/approvals/display/2026-11-30-1.yaml`,
  Probelauf); Auftrag von Otto vom 01.12.2026 zu `adr/0039`.
- **Autonomiestufe:** B. Ottos Entscheidungen 1 und 2 sind gebaut; Punkt 3 ist geprüft und, wo es an uns lag, behoben;
  Punkt 4 ist ein Vorschlag (F17). **Antworten (Otto, 01.12.2026):** F15 = 2 in Ottos Fassung (§2), F16 = 1 (§4.1),
  beide gebaut; F17 = 1 als eigener PR nach dem Harvest vom 01.12. Probelauf und zwei Rückfragen: §10.
- **Grundlage:** `docs/plans/anzeige/a3-kartendienste.md` §11–§17, `docs/plans/anzeige/a2-pruefschritt.md` §6.3–§6.4,
  `docs/lokale-pruefung.md`, Protokollauszug zu zwei Hosts (Anhang Ottos). `display.json` des Laufs lag dem Auftrag nicht
  bei; die Zahlen unten stammen aus Ottos Auftrag und dem Auszug. Keine Quelle abgerufen; alle Tests synthetisch unter
  `example.org`.

---

## 1. Befund des Laufs vom 30.11.2026

1 459 Blöcke geprüft, 926 bestanden, Stapel 842. Die tiefere Stichprobe verwarf 3 von 30 als `empty` (erlaubt 1); damit
wäre der Stapel abgelehnt worden. Er blieb nur wegen des Probelaufs `pending` (A2 F4).

## 2. Entscheidung 1: `empty` in der tieferen Stichprobe kippt den Stapel nicht mehr (gebaut)

- **Was geschieht:** Ein Block der Stichprobe, dessen tiefere Prüfung `failed empty` ergibt, fällt aus dem Stapel dieses
  Laufs (`discovery/display_run.py`, `deferred_by_sample`).
  - Er bekommt keinen Stapel (`batch` bleibt leer) und steht nicht im Fingerabdruck der Datei.
  - Er bleibt `display_review`, sein Ergebnis bleibt `passed` ohne Versuch. Der nächste Lauf prüft und stapelt ihn neu.
  - In der Freigabedatei steht er weiter unter `sample`, mit `failed`/`empty`.
- **Gezählt:** `deferred` je Profil in `display.json` und in `display.txt` („Aus dem Stapel zurückgestellt“).
- **Was den Stapel ablehnt (F15 = 2, Otto 01.12.2026):** nur harte Fehler, mit der bisherigen Schwelle
  `sample_max_failed` (1): `not_image`, `outside_not_empty`, `monochrome`, `identical`, `undecodable` und HTTP-Fehler
  `http_4xx` (`HARD_FAILURES`). Alles andere außer `passed` stellt den Block nur zurück wie `empty`: `crawl_delay`,
  Ergebnisse ohne Antwort (`unchecked`, auch `http_5xx`, `429`, `robots`) und, weil Otto sie nicht nennt, auch
  `bad_signature`, `too_large`, `no_tiles`. So kommt kein Block ungeprüft in einen Stapel.
- **Bleibt der Stapel leer,** weil alle Blöcke zurückgestellt sind, entsteht keine Datei.

## 3. Entscheidung 2: Probe-Kacheln aus einem Übersichtsbild (gebaut)

- **Anfrage:** Vor der Wahl der drei Kacheln innerhalb holt die Prüfung bei einem WMS ein Bild der ganzen Ausdehnung in
  EPSG:3857 (`catalog/display_tiles.py` `overview`, `WmsRequest.image`).
  - **Ausschnitt:** die Kacheln, die die Ausdehnung auf der Zoomstufe der Prüfung berührt. Die Übersicht liegt damit im
    Raster der Kacheln, und jede Kachel hat ein festes Feld im Bild.
  - **Größe:** 512 px auf der längeren Seite. Nie gröber als `min_zoom` des Blocks, sonst malt ein Dienst mit
    Maßstabsgrenzen nichts; dafür darf das Bild bis 1 024 px wachsen.
  - **Keine Übersicht:** über die Datumsgrenze, bei weniger als 32 px je Kachel (lange Streifen) oder über 1 024 px.
- **Wahl:** Für Mitte, Südwest- und Nordost-Ecke nimmt die Prüfung der Reihe nach die nächste Kachel, deren Feld
  mindestens `min_cover_share` deckt und die die Ausdehnung schneidet. Außerhalb, Bildprüfung und Stichprobe bleiben; die
  tiefere Stichprobe sucht unter den gewählten Kacheln weiter (A3 §17).
- **Ist die Übersicht leer,** bleiben die drei Stellen; das Ergebnis ist dann wie bisher meist `empty`.
- **Ist sie kein Bild** (Fehlerseite, `4xx`, `5xx`, keine Antwort, etwa weil der Dienst nur 256 px erlaubt), bleiben die
  drei Stellen; die Kacheln selbst entscheiden wie bisher. Die Übersicht macht keinen Block `unchecked` oder `failed`.
- **WMTS** zeichnet kein Bild beliebiger Größe; dort bleibt es bei den drei Stellen (`none`).
- **Budget je Host:** Die Übersicht ist eine Anfrage mehr je Eintrag. `REQUESTS_PER_ENTRY` ist jetzt 7
  (`discovery/display_queue.py`): bei 1 s Abstand passen 514 in 60 min, die Grenze bleibt `max_per_host` 500; bei 2 s
  257 statt 300.
- **Gezählt** je Profil („Übersichtsbild je Profil“, `overview` in `display.json`):

| Code | Bedeutung |
|---|---|
| `none` | keine Übersicht (WMTS, Datumsgrenze, Streifen) |
| `unusable` | Übersicht ohne Bild |
| `empty` | Übersicht leer, Stellen unverändert |
| `same` | alle drei Stellen zeigen etwas, unverändert |
| `moved` | mindestens eine Stelle verschoben |
| `changed` | verschoben, und alle drei Stellen wären laut Übersicht leer gewesen, das Ergebnis ist aber nicht `empty` |

`changed` ist die Zahl, nach der Otto gefragt hat: wie oft die Übersicht das Ergebnis ändert. Sie ist aus der Übersicht
selbst geschätzt [A]; die alten Kacheln werden nicht zusätzlich geholt, das kostete drei Anfragen mehr je Block.

## 4. Punkt 3: Ursache bei zwei Hosts

### 4.1 `mdi.niedersachsen.de` (69 ohne Antwort, Host geschützt) — liegt nicht an uns [A]

- **Aus dem Auszug:**
  - `robots.txt` antwortet `404`, also ist alles erlaubt.
  - Danach dreimal dieselbe Anfrage an `/geoserver/LuftbildxTMAPx2003/wms`, jeweils `503` mit 299 Bytes nach rund 1,1 s.
    Derselbe Hash der Abfrage heißt dieselbe Adresse; Kacheln hätten verschiedene `BBOX`. Es ist also die Probe
    (`GetCapabilities`), nicht die Prüfung.
  - Der Unterbrecher ruht den Host 300 s. Alle weiteren Proben dort enden sofort mit `host_resting`.
  - Nach 5 min geht ein Versuch, wieder `503`, danach 600 s Pause.
- **Schluss [A]:** Eine Anfrage je Sekunde, keine parallele, und die Wiederholung folgt den Regeln. Ein `503` mit kurzer
  Seite nach gleichbleibend 1,1 s passt zu einem Proxy vor einem GeoServer, der nicht erreichbar war (nachts um 23:28 UTC).
  Otto kann die Capabilities im Browser öffnen; ich rufe sie nicht ab.
- **Folge:** Die 69 sind Proben ohne Antwort (`unchecked`, ohne Versuch) und kommen im nächsten Lauf wieder. Blöcke hat
  der Host noch keine; der Schutz hat dort nichts zurückgehalten.
- **Nebenbefund:** Seit A3 F10 sind Proben ohne Antwort `unchecked` und zählen damit in `guard_checks` mit, für den Host
  und für das ganze Profil. Daher kommt „Host geschützt“ bei einem Host ohne Block. Ob Proben dort zählen sollen, ist F16.

### 4.2 `geodaten.statistik.rlp.de` (53 × `host_resting`) — teils an uns, behoben

- **Aus dem Auszug:** genau eine Anfrage an den Host, `robots.txt`, nach 81 ms `transport`-Fehler ohne Status, Versuch 1.
  Danach ruht der Host für den ganzen Lauf, und jede der 53 Proben endet mit `host_resting`.
- **Was an uns lag:**
  - `gateway` las `robots.txt` ohne Wiederholung. Ein einzelner Verbindungsabbruch legte den Host für 60 min still.
  - Das Log nannte nur `transport`. Ob die Verbindung nicht zustande kam oder der TLS-Handschlag scheiterte, war nicht zu
    sehen.
- **Behoben (`gateway/client.py`):**
  - `robots.txt` wird wie jede Anfrage bis zu dreimal versucht (0,5 s und 1 s Abstand).
  - Ein gescheiterter TLS-Handschlag steht im Log als `gateway_error: "tls"`, ohne den Text des Fehlers.
- **Was offen bleibt [A]:** 81 ms passen zu einer abgewiesenen Verbindung oder einem TLS-Fehler.
  - Zeigt der nächste Lauf `tls`, liegt es am Zertifikat oder Protokoll des Hosts, etwa an einem fehlenden
    Zwischenzertifikat, das Browser selbst nachladen. Die Prüfung des Zertifikats lockere ich nicht.
  - `gateway` verbindet zur ersten Adresse, die der Resolver nennt, ohne auf eine zweite auszuweichen. Hat der Host
    mehrere Adressen und ist die erste tot, sähe das ebenso aus. Das ändere ich hier nicht.

## 5. Punkt 4: Hosts, deren `robots.txt` die Dienste verbietet (Vorschlag, F17)

**Heute [P, `discovery/display_queue.py` `_waits`]:**
- Eine Probe, die `robots.txt` verbietet, ist eine Notiz `robots` (Regel 7) mit Versuch.
- Sie wartet `retry_days` (7) und kommt höchstens `max_attempts` (3) Mal. Nach dem dritten Mal, also nach rund 14 Tagen,
  bleibt der Eintrag für immer draußen (Regel 17), auch wenn der Anbieter `robots.txt` später öffnet: eine neue Fassung
  brächte nur eine Probe.
- **Kosten je Wiederholung:**
  - Anfragen kaum: `gateway` liest `robots.txt` einmal je Host und Lauf und schickt die verbotenen Anfragen gar nicht ab.
  - Plätze aber schon: Jeder Eintrag belegt einen Platz in `max_per_host` (500) und in `per_run` seines Profils. Diesmal
    waren es 318 Plätze bei `komserv4gdi.service24.rlp.de`.
- **Blöcke**, deren Kachelpfad `robots.txt` verbietet (`unchecked robots`, A3 §13 Punkt 5), kommen dagegen jeden Lauf.

**F17 — Wie merken wir uns verbietende Hosts?**
1. **Gedächtnis je Host mit Fingerabdruck (Empfehlung).**
   - **Speicher:** eine Tabelle `earthx_display_robots` mit Host, SHA-256 der `robots.txt` und Tag des Verbots (eine
     Migration).
   - **Warten:** Einträge mit Notiz `robots` und Blöcke mit `unchecked robots` warten `robots_retry_days` (30) und zählen
     keinen Versuch nach Regel 17.
   - **Änderung erkennen:** Zu Beginn jedes Laufs liest `gateway` je gemerktem Host `robots.txt` (eine Anfrage je Host).
     Ist der Fingerabdruck ein anderer, sind die Einträge sofort wieder dran.
   - **Umfang:** `gateway` gibt den Fingerabdruck heraus, die Warteschlange liest die Tabelle. Rund 150 Zeilen plus Tests,
     als eigener PR nach dem heutigen Harvest.
2. **Nur Frist, ohne Tabelle.** Notizen `robots` warten 30 statt 7 Tage und zählen keinen Versuch. Öffnet ein Anbieter
   früher, merken wir es erst nach Ablauf der Frist. Klein, ohne Migration.
3. **Wie heute.** Rund 14 Tage, danach für immer draußen.

## 6. Nachträge zu `adr/0039` §8.4 (nur vermerkt; die ADR ändert die Doku-Runde)

- **Regel 4:** „mehr als `sample_max_failed` der Stichprobe durchgefallen“ zählt `empty` der tieferen Prüfung nicht.
  Ein solcher Block fällt aus dem Stapel, bleibt wartend und wird im nächsten Lauf neu geprüft (A3b, Otto 01.12.2026).
- **Prüfung eines Blocks, Kacheln:** „Kacheln an Mitte, Südwest- und Nordost-Ecke“ gilt jetzt so: bei einem WMS je Stelle
  die nächste Kachel mit Inhalt laut Übersichtsbild der ganzen Ausdehnung. Ohne Übersicht oder mit leerer bleibt es bei
  den drei Stellen.

## 7. Probelauf bei Otto (`scripts/local-check.ps1`)

Echte Quellen nur bei Otto. Der Block folgt `docs/lokale-pruefung.md`: Er schreibt nur nach `$out`, startet keinen Dienst
und wendet keine Migration an. A3b bringt keine Migration. Das Image `harvest-display` baut der Block aus dem Branch
(`run --build`); `local-check.ps1` baut es danach aus dem Branch zurück, auf den es zurückgeht.

- `display.txt`, `display.json`: Trockenlauf mit höchstens 200 Diensten je Profil und dem Budget aus
  `display_rules.yaml` (60 min). Alles wird zurückgerollt, keine Freigabedatei. Ausgabe Zeile für Zeile.
- `fehler.txt`: Gateway-Zeilen mit Fehler, gezählt je Host und Art (`tls`, `transport`, `timeout`). Nur Host und Zahl.
- `dauer.txt`: Dauer des Trockenlaufs.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 484 -Name a3b-probe
```

<!-- local-check:a3b-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('display.txt', 'display.json', 'fehler.txt', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Trockenlauf harvest-display, höchstens 200 Dienste je Profil; die Ausgabe folgt Zeile für Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'display.txt'
$mount = $out + ':/run'
$start = Get-Date
docker compose --profile harvest run --rm --no-deps -T --build -v $mount harvest-display --dry-run --max-per-profile 200 --json /run/display.json 2>&1 | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
'Dauer: {0:N0} s' -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "harvest-display endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'display.txt fehlt oder ist leer' }
if (-not (Test-Path -LiteralPath (Join-Path $out 'display.json'))) { throw 'display.json fehlt' }
$errors = @{}
foreach ($line in [System.IO.File]::ReadLines($log)) {
    if (-not $line.StartsWith('{')) { continue }
    try { $entry = $line | ConvertFrom-Json } catch { continue }
    if ($entry.gateway_error) {
        $key = $entry.gateway_host + ' ' + $entry.gateway_error
        $errors[$key] = 1 + [int]$errors[$key]
    }
}
$errors.GetEnumerator() | Sort-Object Value -Descending | ForEach-Object { '{0}: {1}' -f $_.Key, $_.Value } |
    Out-File -Encoding utf8 (Join-Path $out 'fehler.txt')
Get-Content (Join-Path $out 'fehler.txt') -TotalCount 20
```
<!-- /local-check -->

**Erwartet:**
- je Profil höchstens 200 Proben;
- unter „Übersichtsbild je Profil“ die Codes aus §3, darunter `changed`;
- unter „Stichprobe tiefer“ weniger `empty`; zurückgestellte Blöcke stehen unter „Aus dem Stapel zurückgestellt“;
- ist `geodaten.statistik.rlp.de` dabei, in `fehler.txt` entweder nichts oder `tls` bzw. `transport` mit bis zu drei
  Versuchen;
- ein Stapel `pending` (Trockenlauf, keine Datei).

Die Ausgaben nennen Hosts und Zahlen, keine Kennung und keine Adresse.

## 8. Fragen an Otto

**F15 — Was zählt in der Stichprobe gegen den Stapel?**
1. Alles außer `passed` und `empty`, wie gebaut: auch `identical`, `undecodable`, `crawl_delay` und `unchecked` (keine
   Antwort, `429`, `5xx`) **(Empfehlung;** bei einer Stichprobe ohne Antwort wissen wir nichts über den Block)
2. Nur die genannten harten Fehler (`not_image`, `outside_not_empty`, `monochrome`, `http_*`) und `identical`,
   `undecodable`, `bad_signature`; `unchecked` stellt den Block zurück wie `empty`
3. Nur die vier genannten; alles andere stellt zurück

**F16 — Zählen Proben ohne Antwort für den Schutz (`guard_checks`)?**
1. Nein: Der Schutz zählt nur geprüfte Blöcke (Ergebnisse mit Fassung). Eine Probe ohne Antwort hält keinen Block zurück;
   sie kommt ohnehin im nächsten Lauf wieder **(Empfehlung)**
2. Ja, wie heute: Ein Host, dessen Capabilities nicht antworten, gilt als geschützt, und viele solche Hosts können ein
   ganzes Profil schützen (über die Schwellen von F14)

**F17** steht in §5.

## 9. Tests

- `tests/catalog/test_display_tiles.py`: Ausschnitt und Größe der Übersicht, nie gröber als `min_zoom`, keine über die
  Datumsgrenze und bei langen Streifen; WMS zeichnet sie, WMTS nicht.
- `tests/earthx/discovery/test_display_check.py`: ein Layer nur in einem Teil der Ausdehnung besteht mit Übersicht
  (`changed`) und ist ohne sie `empty`; leere und unbrauchbare Übersicht lassen die Stellen; die nächste Kachel mit
  Inhalt ersetzt eine leere Stelle (`moved`); alle Stellen mit Inhalt (`same`).
- `tests/catalog/test_display_approvals.py`: drei `empty` von 30 lassen den Stapel durch, zwei harte Fehler nicht.
- `tests/integration/test_display_run.py`: zwei zurückgestellte Blöcke ohne Stapel und wieder fällig, der dritte
  freigegeben; eine Stichprobe ganz `empty` ergibt keine Datei; `not_image` lehnt weiter ab.
- `tests/earthx/gateway/test_robots.py`, `test_client.py`: ein Abbruch bei `robots.txt` lässt den Host nicht ruhen;
  `tls` getrennt von `transport`.
- `tests/earthx/discovery/test_display_queue.py`: Menge je Host mit sieben Anfragen je Eintrag.

## 10. Probelauf bei Otto (01.12.2026, `a3b-probe`) und zwei Rückfragen

**Ergebnis:** 200 Proben `map-wms`, 1 429 Blöcke fällig. Stapel 777 (govdata 753, opendata-swiss 24),
`decision: approved` (Trockenlauf, keine Datei). In der Prüfung 3 `empty` statt 112 am 30.11.; in der Stichprobe 5 `empty`
von 30, alle zurückgestellt. `geodaten.statistik.rlp.de` zeigt in `fehler.txt` zweimal `tls` (§11).

**Was bedeutet `overview: unusable` (608)? [aus `display.json`]**
- **Bedeutung im Code:** Die Übersicht brachte kein Bild. Dazu zählt auch, dass die Anfrage gar nicht beantwortet wurde
  (Host ruht, `robots.txt` verbietet, keine Verbindung). Die Prüfung nimmt dann die drei Stellen wie bisher.
- **Im Lauf:** 627 Blöcke blieben ohne Antwort (`robots` 374 bei `komserv4gdi.service24.rlp.de`, `host_resting` 249,
  `unreachable` 2, `gateway` 2). Die Übersicht ist die erste Anfrage eines Blocks; bei ihnen kam schon sie nicht durch.
  Die 608 sind also fast nur diese Blöcke. Dienste, die geantwortet, aber kein Bild von 512 px geliefert haben, gibt es
  höchstens wenige [A]; der Lauf trennt das bisher nicht.
- **Rechnung:** 39 `empty` + 532 `moved` + 218 `same` + 32 `none` + 608 `unusable` = 1 429. Geantwortet haben 802 Blöcke
  (799 bestanden, 3 `empty`).
- **Nachtrag zu `changed`:** Der Lauf zählt 0 `changed`, obwohl `empty` von 112 auf 3 fiel. Die Schätzung trifft also
  nicht: In der Übersicht hat eine Kachel nur 100–250 px. Symbole und Beschriftung zeichnet ein WMS in Pixeln, sie decken
  dort also mehr als in einer Kachel von 256 px. Eine Stelle sieht in der Übersicht belegt aus, ihre Kachel wäre aber leer.
  Solche Fälle landen bei `moved`. Die verlässliche Zahl ist der Vergleich 112 → 3 auf weitgehend denselben Blöcken.
  `changed` genau zu zählen hieße, die alten drei Kacheln zusätzlich zu holen; das ist nicht gebaut (Ottos Vorgabe: kein
  Umbau mehr).

**Ruht `inspire.brandenburg.de` nach 5 Zeitüberschreitungen gewollt den ganzen Lauf? [P, `catalog/source_hosts.py`,
`gateway/client.py`]**
- **Die Regel ist gewollt:** Der gemeinsame Unterbrecher (J3, `adr/0025` §6.2) pausiert einen Host nach 3 Fehlschlägen in
  Folge für 300 s, danach jeweils doppelt so lange (höchstens 1 h). Liegt der nächste Platz mehr als 60 s entfernt,
  wartet `gateway` nicht, sondern meldet `host_resting`. Ein ruhender Host ist `unchecked`, ohne Versuch, und kommt im
  nächsten Lauf wieder (A3 F10). Das schont den Anbieter und kostet uns keine Anfragen.
- **„Den ganzen Lauf“ ist eine Nebenwirkung:** Die Prüfung startet bis zu 32 Blöcke zugleich, alle Blöcke eines Hosts
  stehen also früh in der Reihe. Während der ersten Pause von 5 min holt sich jeder seinen Platz, bekommt sofort
  `host_resting` und ist fertig. Ist die Pause vorbei, ist kein Block des Hosts mehr übrig.
- **Folge:** 126 ungeprüft und der Host geschützt (3 bestanden, 127 ohne Antwort). Läuft der Host morgen, kommen alle
  wieder dran. Läuft er regelmäßig zur Zeit des Harvest in Zeitüberschreitungen, bleiben seine rund 420 Dienste ohne
  Bild, ohne dass Versuche ablaufen.
- **Nicht gebaut.** Denkbar wäre, Blöcke eines ruhenden Hosts ans Ende des Laufs zu stellen und nach der Pause einmal neu
  zu fragen. Das wäre eine Frage für einen späteren PR, falls es sich wiederholt.

## 11. `geodaten.statistik.rlp.de`: TLS

Zwei Versuche mit `tls` (`fehler.txt`): Der Handschlag scheitert am Zertifikat oder Protokoll des Hosts, nicht an der
Verbindung. Die Prüfung des Zertifikats lockern wir nicht. Häufigste Ursache [A] ist ein fehlendes Zwischenzertifikat,
das Browser selbst nachladen; ob das so ist, kann Otto im Browser oder mit einem SSL-Test sehen. Die 68 Blöcke bleiben
`unchecked`, ohne Versuch. Es sind Prüfungen von Blöcken (seit dem 30.11. vorhanden); der Host bleibt deshalb auch nach
F16 geschützt. Nach F16 nicht mehr geschützt wäre `mdi.niedersachsen.de` (46 Proben ohne Antwort, kein Block).

## 12. F17: `robots.txt` mit Fingerabdruck merken (gebaut, zweiter PR)

**Anlass:** Im Harvest vom 01.12. blieben 702 Blöcke von `komserv4gdi.service24.rlp.de` ungeprüft, weil dessen
`robots.txt` den Pfad von `GetMap` verbietet. Sie kamen in jedem Lauf wieder.

**Was gebaut ist:**
- **Speicher:** Migration `045_display_robots.sql`, Tabelle `earthx_display_robots` mit Host, SHA-256 der
  `robots.txt` und Zeitpunkt. Sie enthält nur Host und Hash, keine Adresse und keinen Regeltext; der Rückweg liegt unter
  `down/`.
- **`gateway`:** `robots_fingerprint(host)` gibt den SHA-256 der gelesenen `robots.txt` zurück; `read_robots(host)`
  liest nur `robots.txt` (Allowlist und Takt wie immer) und gibt den Fingerabdruck zurück. Ohne Regeln, also bei `4xx`
  oder wenn die Datei nicht lesbar ist, gibt es keinen Fingerabdruck.
- **Ablauf eines Laufs:**
  1. Zu Beginn liest der Lauf je gemerktem Host einmal `robots.txt`, eine Anfrage je Host.
  2. **Fingerabdruck gleich:** Einträge, deren Probe `robots.txt` verbot, stoppen in der Warteschlange als `robots_known`.
     Blöcke, deren Kacheln `robots.txt` verbot (`unchecked robots`), werden nicht gefragt. Ihr letztes Ergebnis bleibt
     stehen, es zählt kein Versuch und nichts für den Schutz.
  3. **Fingerabdruck anders:** Beide werden sofort neu geprüft, ohne Wartefrist. Verbietet die neue `robots.txt` nichts
     mehr, wird der Host vergessen.
  4. **Nicht lesbar:** Der Lauf fragt wie bisher, und der Host bleibt gemerkt.
  5. Jede Probe oder Prüfung, die `robots.txt` verbietet, merkt den Host mit dem Fingerabdruck dieser Datei.
- **Abweichung vom Vorschlag in §5:** keine Frist von 30 Tagen. Bei gleicher `robots.txt` fällt die Antwort für denselben
  Pfad gleich aus, eine Frist brächte nichts. Eine Notiz `robots` wartet deshalb nicht mehr `retry_days` und zählt nicht
  nach Regel 17. `pin` fragt trotzdem.
- **Gezählt:** `robots_read` (gemerkte Hosts mit `same`, `changed`, `unreadable`), `robots_held` (nicht gefragte Blöcke
  je Host); Einträge unter „Gestoppt“ als `robots_known`.
- **Logs:** nur die Gateway-Zeile von `robots.txt` mit Host und Pfad, keine Kennung, keine Adresse, keine AOI.
- **Nachtrag (Otto, 02.12.2026): Art der Anfrage im Log.** Jede Gateway-Zeile des Prüfschritts nennt in
  `gateway_kind`, wofür die Anfrage war: `capabilities`, `overview`, `tile`, `legend`, `file` (HEAD einer Vektordatei)
  oder `robots`. Erlaubt ist nur ein kurzer Code aus Kleinbuchstaben, also keine Kennung, Adresse oder AOI.
  - **Zweck:** Der nächste Lauf zeigt, ob die Zeitüberschreitungen bei langsamen Diensten (§13 Punkt 2) von den
    Übersichtsbildern mit 512 px kommen.
  - **Auswertung:** In `display.txt` die Zeilen mit `"gateway_error": "timeout"` nach `gateway_host` und `gateway_kind`
    zählen.

## 13. Harvest vom 01.12.2026: vier Fragen von Otto [P, aus `display.json` und dem Code]

1. **Stapel govdata genau 1 000:** Eine Obergrenze je Profil und Lauf gibt es für den Stapel nicht. `per_run` (2 000 für
   `map-wms`) begrenzt nur die Proben, `max_new_per_source` (5 000) würde den Stapel anhalten, nicht kürzen.
   - Die 1 000 sind Zufall: 1 264 bestanden, davon 207 bei geschützten Hosts und 7 zurückgestellt, bleiben 1 050 =
     1 000 + 50.
   - Die bestandenen Blöcke geschützter Hosts bleiben `display_review` und sind im nächsten Lauf wieder fällig.
2. **Geschützt, obwohl F16 nur geprüfte Blöcke zählt:** Bei diesen Hosts sind es geprüfte Blöcke, keine Proben.
   - Die 85 bei `gdiserv.bayern.de` und die 23 bei `wms.geo.sh.ch` stehen in `missed`, also in der Prüfung. Die 68 bei
     `geodaten.statistik.rlp.de` sind Blöcke vom 30.11.
   - Ohne Antwort zählt für den Schutz ab 5 (`guard_min_unanswered`), F16 ändert daran nichts.
   - Ruhe bei `gdiserv` und `wms.geo.sh.ch`: der Unterbrecher nach drei Zeitüberschreitungen in Folge (Probelauf:
     `timeout` 6 bzw. 4), wie in §10 beschrieben.
   - Ruhe bei `statistik.rlp.de`: `robots.txt` nicht lesbar (TLS, §11).
   - **[A]** Die Übersichten mit 512 px sind schwerere Anfragen als Kacheln und könnten langsame Dienste öfter in die
     Zeitüberschreitung bringen. Das Log zeigt nicht, welche Anfrage es war.
3. **52 WMTS „waiting“:** Alle 52 bekamen am 30.11. eine Notiz, meist `no_3857`, wie im Probelauf von A3 38 von 40.
   - Eine Notiz wartet `retry_days` (7) bis zum nächsten Versuch, höchstens dreimal (Regel 17). Ab dem 07.12. werden sie
     neu geprüft.
   - Ohne EPSG:3857 bleibt es bei der Notiz, bis A11 umprojiziert.
4. **`overview: unusable` 1 221:** Die Übersicht brachte kein Bild, meist weil der Block gar keine Antwort bekam: 702
   `robots`, 547 Host ruht, 8 ohne Verbindung, 4 `gateway`, 1 `http_500`.
   - Die Summe dieser 1 262 übersteigt 1 221; die übrigen 41 fallen vermutlich unter `none` (97 insgesamt) [A].
   - Dienste, die geantwortet, aber kein Bild der Übersicht geliefert haben, gibt es also kaum [A]. Kein Problem.
   - Mit F17 fallen die 702 Blöcke von `komserv4gdi` ab dem zweiten Lauf aus der Prüfung und damit aus der Zahl.
