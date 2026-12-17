# M6-30 — Harvest ohne Scan-Muster

**Stand:** 17.12.2026, **Fassung 3: PR 1 (V1 + V2) gemergt, PR 2 (V3, V4, V5) gebaut (§9b).**
**Aufgabe:** M6-30, Auftrag Otto vom 17.12.2026 (Antwort F2 in `docs/plans/m6/m6-29-harvest-ohne-scan.md` §7a). **Stufe B**, zwei Draft-PRs auf `claude/`-Branches: PR 1 = V1 + V2 ([#560](https://github.com/oscipal/earthX/pull/560), gemergt), PR 2 = V3 + V4 + V5 ([#566](https://github.com/oscipal/earthX/pull/566), auf `main` nach #560, mit der Behebung der doppelten Fixture `jobs_database` als eigenem Commit). Nie V3 ohne V2.

**Grundlage:** `docs/plans/m6/m6-29-harvest-ohne-scan.md` §1 (Ist-Zustand), §1.5 (Abgleich mit Takt je Adresse und M6-26), §4 (V1–V7), §7a (Antworten); `docs/betrieb.md` §10.2 (N4), §11, §14, §16; M6-Plan `docs/plans/m6/m6-server-und-konten.md` §11 (O4); `docs/plans/m6/m6-31-sofortstopp-sperre.md` (#555, `SourcesStopped`, `blocked`, Netzsperre) als Nachbar in `gateway`; `docs/plans/querschnitt/takt-je-adresse.md` (QS-1a, QS-1b); `docs/plans/m6/m6-10-harvest-server.md` §8 (Erstbefüllung, F14); `docs/lokale-pruefung.md`. Code gelesen [P]: `backend/earthx/gateway/` (`client.py`, `coordinator.py`, `policy.py`, `errors.py`, `resolver.py`), `backend/earthx/catalog/source_hosts.py`, `backend/earthx/catalog/hosts.py`, Migration `022_source_host.sql`, `backend/earthx/jobs/source_hosts.py`, `backend/earthx/discovery/` (`source_gateway.py`, `linkcheck.py`, `display_run.py`, `propose.py`, `registers.py`, `harvest.py`), `compose.prod.yaml`, `deploy/harvest-cycle.sh`, `scripts/harvest-cycle.ps1`; öffentliche Laufberichte `docs/harvest/laeufe/2026-12-16/`.

**Messung Otto** (lokaler Harvest vom 16.12.2026, Block `m6-29-verbindungen`), nur Zahlen, siehe §1.3.

**Entscheidungen Otto (17.12.2026):** Startwerte aus M6-29 §4 bleiben: V2 mehr als 20 Fehlversuche in 60 s → 10 min Pause; V3 ein Verbindungsversuch, dann ruht der Host bis Laufende; V4 je /24 höchstens 6 neue Hosts in 60 s, nach 3 Hosts ohne Antwort in 10 min ruht das Netz. **Neu V5:** höchstens 30 neue Hosts je Minute über alle Schritte. V6 und V7 entfallen vorerst. Werte als Konfiguration, nicht im Code verstreut.

**Grenzen:** kein Hostname, keine IP, kein Netz aus der Messung im Repo, nur Zahlen. Keine Anfrage an eine Quelle (`adr/0002`). Keine Änderung an `.github/`, `CLAUDE.md`, `.claude/`. Fassung 1 änderte nur Doku (dieser Plan, Nachträge N4 und O4, zwei Zeilen im Entscheidungslog); Fassung 2 baut V1 und V2 (§4, §9).

**Belegstufen** wie in M6-29: **P** im Repo gelesen, **M** in der Sitzung gemessen, **O** Angabe Otto, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **V1, Fehlerarten (PR 1):** `gateway_error` unterscheidet `connect_timeout`, `read_timeout`, `refused`, `unreachable`, `tls`, `transport`; ein DNS-Fehler schreibt eine eigene Zeile `gateway_error = dns`. Die Fehlerarten, die Aufrufer fangen, bleiben gleich; nur das Log wird genauer.
2. **V2, Schutzschalter (PR 1):** jeder **Fehlversuch** (keine Verbindung: `connect_timeout`, `refused`, `unreachable`) aus `discovery` zählt in Postgres unter einem gemeinsamen Schlüssel. Mehr als 20 in 60 s → 10 min kein erster Kontakt zu einer neuen Adresse eines fremden Hosts (F3); beim dritten Auslösen im Lauf keiner mehr bis Laufende.
3. **V3, früher ruhen (PR 2):** Fehlversuch bei einem fremden Host → keine Wiederholung, die Adresse ruht bis Laufende. Hosts mit eigener Zeile in `hosts.yaml` behalten 3 Versuche und den Schutz je Host.
4. **V4, /24 (PR 2):** neue Adressen eines /24 im Abstand von 10 s (6 je Minute); 3 Adressen ohne Antwort in 10 min → das Netz ruht 60 min für neue Adressen. Schlüssel aus der Adresse, mit der `gateway` ohnehin verbindet; keine zusätzliche Auflösung (M6-29 F11).
5. **V5, neue Kontakte (PR 2):** über alle Schritte und Prozesse eine neue Adresse alle 2 s (30 je Minute), als gemeinsamer Takt in Postgres.
6. **„Neu“ zählt je Adresse, nicht je Hostname** (Empfehlung F2): Der Erkennung beim Hoster sind nur Adressen sichtbar; viele Hostnamen auf einer Adresse eines Hosters sind für sie ein Ziel. Das hält die Erstbefüllung kurz (§3.2).
7. **Lauf:** `harvest-cycle.sh` und `harvest-cycle.ps1` geben jedem Schritt `EARTHX_HARVEST_RUN` (Zeitstempel des Laufs) mit; „bis Laufende“ und „neu im Lauf“ hängen daran (F4).
8. **Gemeinsam mit Takt je Adresse und M6-26:** dieselbe Tabelle `earthx_source_host` und die Funktionen der Migration 022 für Takte und Pausen; neu nur ein Fenster-Zähler und eine Tabelle je Lauf (Migration 053). Schlüssel `out:failed`, `out:new`, `net:<netz>` daneben wie `addr:`; der `worker` ruft dieselben Funktionen (M6-26). Empfehlung F5: Aufträge **zählen mit**, werden aber nicht gebremst.
9. **Dauer (§3):** Tageslauf nach der Messung rund 368 → höchstens 375 min, keine Auslösung von V2 und V4. Erstbefüllung: Dauer wie in M6-10 §8 (1–2 Wochen, bestimmt von der Zahl der Links); V4/V5 fügen nur Nächte hinzu, wenn der Bestand mehr als rund 7 000 neue Adressen hat; der Prüflauf `m6-30-grenzen` zählt sie aus Ottos Datenbank.
10. **Werte** in einer Datei `backend/catalog/source_guard.yaml` (F6), geprüft beim Start; `gateway` bekommt sie als Objekt, kennt die Datei nicht.

## 1. Ist-Zustand [P]

### 1.1 Seit M6-29 geändert

- **M6-31 (#555, gemergt):** `SourcesStopped` (Sofortstopp, `BaseException`), `gateway_error = stopped`, Hostsperre `blocked` in `hosts.yaml` (`HostBlocked`, vor jeder Auflösung), `source_gateway.stop_switch`, Exit 76 der Schritte. Der Schutz dieser Aufgabe sitzt daneben im selben `Gateway._attempt` und wird nach dem Sofortstopp geprüft: ein gesetzter Stopp geht immer vor.
- Sonst gilt M6-29 §1.1–§1.4 unverändert: drei Versuche je Anfrage (`MAX_ATTEMPTS = 3`, 5 s Aufbau), Schutz je Host und je Adresse nach drei Fehlversuchen in Folge (5 min, doppelt bis 60 min), keine Grenze über Hosts hinweg.

### 1.2 Was der Code heute unterscheidet

| Ende eines Versuchs | `gateway_error` heute | Ausnahme an den Aufrufer | zählt für den Schutz je Host |
|---|---|---|---|
| `httpx.ConnectTimeout`, `ReadTimeout`, `WriteTimeout`, `PoolTimeout` | `timeout` (alle vier) | `UpstreamTimeout` | ja |
| TLS-Handschlag gescheitert (`ssl.SSLError` in der Kette) | `tls` | `UpstreamUnreachable` | Host ja, Adresse nein |
| `ConnectError` (refused, keine Route), `ReadError` (Reset), Protokollfehler | `transport` (alle) | `UpstreamUnreachable` | ja |
| Name löst nicht auf (`resolve_host`) | **keine Zeile** | `AddressRejected` | nein (kein Paket an den Host) |
| Sofortstopp | `stopped` | `SourcesStopped` | nein |

- Eine Lauf-Kennung gibt es nicht: Jeder Schritt ist ein eigener Prozess (`docker compose run`), `harvest-cycle.sh` kennt den Zeitstempel (`STAMP`), reicht ihn aber nicht weiter.
- Fremde Hosts erkennt der Code schon: Linkprüfung, Anzeige und Kandidaten gruppieren nach Adresse (`group_by_address`) jeden Host ohne eigene Zeile in `hosts.yaml` (`address_separate_of`). Die Register (`root_policy`) gruppieren nicht.
- Der `worker` (Pyramiden, Import der Anzeige) ruft die Funktionen der Migration 022 über `jobs/source_hosts.py` selbst; `jobs` darf `catalog` nicht importieren (M5-37 §5.2). Deshalb liegen Regeln, die beide teilen, als SQL-Funktionen in Migrationen.

### 1.3 Messung Otto, 16.12.2026 [O]

| Größe | Wert | Startwert | Abstand |
|---|---|---|---|
| Versuche, Dauer | 14 026 über 368 min | — | — |
| Hosts, davon ohne Antwort | 348, 8 (2,3 %) | — | — |
| Versuche je Art | Antwort 13 909, `timeout_aufbau` 24, `timeout_lesen` 80, `transport` 1, `tls` 12 | — | — |
| Fehlversuche je Art des Abrufs | `robots` 22, `tile` 2 | — | — |
| gleichzeitig höchstens | 23 Versuche, 23 Hosts | — | — |
| Fehlversuche in 60 s, Spitze | 10 | V2: über 20 | Faktor 2 |
| Minuten mit mehr als 20 Fehlversuchen | 0 | — | V2 löst nie aus |
| verschiedene Hosts je Minute, Spitze | 148 | — | — |
| neue Hosts je Minute, Spitze | 136 (Start eines Schritts) | V5: 30 | **Faktor 4,5** |
| Minuten mit mehr als 30 neuen Hosts | 2 | V5 | bremst 2 Minuten |
| Netze /24 | 202 | — | — |
| neue Hosts eines /24, Spitze | 20 in 60 s, 41 in 10 min | V4: 6 in 60 s | **Faktor 3,3** in 60 s; 41 in 10 min passen unter 60 |
| Hosts ohne Antwort je /24 | höchstens 1; 0 Netze mit ≥ 3 in 10 min | V4: 3 in 10 min | V4 lässt kein Netz ruhen |
| DNS-Fehler | nicht im Log | — | V1 |

**Was die Zahlen sagen [A]:** Der heutige Lauf ist ruhig; die Fehlversuche (22 von 24 beim Lesen von `robots.txt`, also beim ersten Kontakt) lösen keinen Schutz aus. Die Stöße kommen aus den neuen Hosts am Anfang eines Schritts (136 in einer Minute, 20 eines /24 in 60 s). Das glätten V4 und V5. Gezählt ist **je Hostname**; je Adresse liegen die Zahlen höchstens so hoch (der Prüflauf §6 zählt beides).

### 1.4 Abgleich mit M6-26 (aus M6-29 §1.5) [P, A]

| Punkt | Harvest (M6-30) | Aufträge des `worker` (M6-26) |
|---|---|---|
| Hosts | fremde Hosts aus Metadaten (Linkprüfung, Anzeige, Kandidaten, Register) und Quellen der Registry | nur Hosts der vollen Einträge, alle mit eigener Zeile in `hosts.yaml` |
| Ausgang | dieselbe IPv4 des Servers (`docs/betrieb.md` §11) | dieselbe |
| Weg zu Postgres | `catalog.source_hosts.PostgresHostCoordinator` | `jobs.source_hosts` (eigene Klasse, dieselben SQL-Funktionen) |
| Was der Hoster sieht | Fehlversuche und neue Ziele über die eine Adresse, gleich aus welchem Dienst | dasselbe |

Folgerung: Die Zähler gehören zur **Ausgangsadresse**, nicht zum Lauf. Darum liegen sie unter festen Schlüsseln in Postgres (§2.8), und M6-26 kann sie mit denselben SQL-Funktionen füllen. Was je Lauf gilt (neu im Lauf, Ruhen bis Laufende, dritte Auslösung), liegt in einer eigenen Tabelle je Lauf, die nur der Harvest nutzt.

## 2. Vorschlag

### 2.1 Begriffe

| Begriff | Bedeutung |
|---|---|
| **fremder Host** | ein Host, den eine Politik mit dem neuen Schalter `guard` schützt: alle Hosts ohne eigene Zeile in `hosts.yaml` und außerhalb von `address_separate`, also genau die, die heute nach Adresse gruppiert werden. `guard = True` setzen `link_policy`, `display_policy`, `file_policy` (Kandidaten) und `root_policy` (Register; bekommt dafür `address_separate`). Nicht: `source_policy` (Ernte), Takt, `map_image_policy` (`api`) |
| **Fehlversuch** | ein Versuch, bei dem keine Verbindung zustande kam: `connect_timeout`, `refused`, `unreachable`. Nicht: `dns` (kein Paket an den Host), `tls`, `read_timeout`, `transport` nach dem Aufbau, ein HTTP-Status |
| **neu** | erster Versuch dieses Laufs an eine Adresse (F2 = 1) eines fremden Hosts |
| **Lauf** | Wert von `EARTHX_HARVEST_RUN` (F4); ohne Variable ist jeder Prozess sein eigener Lauf |

### 2.2 V1: Fehlerarten im Log (PR 1)

| Ende | `gateway_error` neu |
|---|---|
| `httpx.ConnectTimeout` | `connect_timeout` |
| `httpx.ReadTimeout` | `read_timeout` |
| `httpx.WriteTimeout`, `httpx.PoolTimeout` | `timeout` (bleibt; selten, kein Fehlversuch) |
| `ssl.SSLError` in der Kette (vorrangig wie heute) | `tls` |
| `httpx.ConnectError` mit `ConnectionRefusedError` (`ECONNREFUSED`) in der Kette | `refused` |
| übrige `httpx.ConnectError` (keine Route, Netz nicht erreichbar, Reset beim Aufbau) | `unreachable` (F1) |
| übrige `httpx.TransportError` (Reset nach dem Aufbau, Protokoll) | `transport` |
| Name löst nicht auf (`resolve_host`: kein Eintrag oder leer) | `dns`: eine Zeile `gateway request` ohne Status, `gateway_attempt` 0, Dauer der Auflösung (F1) |

- **Nur das Log ändert sich.** Die Aufrufer bekommen dieselben Ausnahmen wie heute (`UpstreamTimeout`, `UpstreamUnreachable`, `AddressRejected`); ihre Gründe in den Berichten bleiben. Für die DNS-Zeile wirft `resolve_host` eine Unterart `NameNotResolved(AddressRejected)`; die Zeile schreibt `Gateway` an der einen Stelle, an der es auflöst (vor jedem Hop und in `address_of`). Eine private Adresse („not globally routable“) bleibt ohne Zeile wie heute. GDAL-Leser in `api` und `tiler` lösen selbst auf und schreiben keine Zeile (nicht Teil des Harvest).
- **Neues Feld `gateway_first`** (`true` beim ersten Versuch an eine neue Adresse eines fremden Hosts, sonst nicht gesetzt): Der Prüflauf zählt damit neue Kontakte direkt statt nach dem Lauf aufzulösen (PR 2, mit V5).
- **Folgen für alte Prüfblöcke:** `m6-29-verbindungen` trennte nach Dauer (`timeout`, `transport`); mit PR 1 liest er beide Schreibweisen (Antwort (a), Nachtrag in M6-29 §3): neue Arten statt der Dauer, `transport` nach dem Aufbau als Antwort, DNS-Zeilen getrennt gezählt, weiter 12 Zeilen. Der neue Block `m6-30-grenzen` (§6) liest ebenfalls beide. **Nur als Hinweis, nicht geändert:** Die Auswertungen in `docs/harvest/a3b-stichprobe-uebersicht.md` und der Backlog-Punkt `a12e-links` zählen `"gateway_error": "timeout"`; nach V1 heißt das `read_timeout` bzw. `connect_timeout`.

### 2.3 V2: Schutzschalter (PR 1)

| Teil | Vorschlag |
|---|---|
| Zählen | jeder Fehlversuch eines Gateways mit Postgres-Koordinator, also aller Schritte von `discovery` (Ernte, Takt, Linkprüfung, Anzeige, Kandidaten, Register) und des `harvester`: ein Eintrag unter `out:failed` (Fenster 60 s, §2.8) |
| Auslösen | mehr als **20** im Fenster → die Zeile `out:failed` ruht **600 s**; eine Zeile `source guard tripped` (Zahl, Fenster, Pause, Auslösungen im Lauf), kein Host, keine Adresse |
| Wirkung (F3) | solange `out:failed` ruht: kein **erster** Versuch an eine neue Adresse eines fremden Hosts. Die Anfrage wartet in Schritten von höchstens 5 s (mit Prüfung des Sofortstopps), statt den Host ruhen zu lassen; bekannte Adressen und Hosts mit eigener Zeile laufen weiter |
| dritte Auslösung | der Lauf merkt sich jede Pause, die er antrifft (§2.8). Bei der **dritten** im selben Lauf wartet er nicht mehr: erster Versuch an eine neue Adresse eines fremden Hosts → `GuardClosed` bis Laufende |
| `GuardClosed` | Unterart von `AddressBusy` wie die Fälle von Takt je Adresse: nicht gesendet, der Host ruht nicht, er kommt im nächsten Lauf. Linkprüfung, Anzeige und Kandidaten buchen `unchecked` mit Grund `guard_closed` (neben `address_busy`), die Register `resting` |
| Laufzeit eines Schritts | eine Pause kostet bis 10 min des Zeitbudgets des Schritts; ein Schritt kann sein Budget um höchstens eine Pause überziehen, weil wartende Anfragen erst danach enden [A] |

### 2.4 V3: früher ruhen (PR 2)

- Nur fremde Hosts: Ein Fehlversuch wird nicht wiederholt (auch nicht beim Lesen von `robots.txt`, dem ersten Kontakt), und die **Adresse ruht bis Laufende** (Zustand `resting` in der Tabelle des Laufs). Jeder weitere Versuch im Lauf an einen Host dieser Adresse endet vor dem Senden mit `HostResting` („rests for the run after a failed connection“).
- Die Adresse statt des Hostnamens, weil der Fehlversuch an der Adresse hängt: Andere Hostnamen dort würden genauso scheitern.
- Der Bericht an den Schutz je Host und je Adresse läuft wie heute weiter.
- Hosts mit eigener Zeile (Quellen, Takt) behalten drei Versuche und den Schutz je Host: Ihre Grenzen sind mit der Quelle abgestimmt, und ein kurzer Ausfall soll keine Ernte für den ganzen Lauf beenden.

### 2.5 V4: je /24 (PR 2)

- **Schlüssel** `net:<a.b.c.0>/24` aus der Adresse, mit der `gateway` verbindet (dieselbe wie `addr:`). IPv6 kommt bei Quellen nicht vor (Container ohne IPv6, Test aus M6-31); käme eine, zählte ihr /64.
- **(a) neue Adressen:** Takt je Netz mit Abstand **10 s** (= 6 je 60 s), über die Funktion `earthx_source_reserve` der Migration 022. Wartet bis 10 min auf den Takt (keine Grenze von 60 s wie bei Hosts), weil ein Zurückstellen in Linkprüfung und Anzeige den Host für den Lauf verlöre.
- **(b) Adressen ohne Antwort:** jede Adresse mit Fehlversuch zählt einmal je Netz im Fenster von **600 s**; ab **3 verschiedenen** ruht das Netz **3 600 s** für neue Adressen. Ein Versuch an eine neue Adresse eines ruhenden Netzes → `NetResting` (Unterart von `AddressBusy`, Grund `net_resting`). Bekannte Adressen im Netz laufen weiter.
- **Log:** `source net paused` mit dem Host des auslösenden Versuchs und der Zahl der Adressen, nie das Netz (Regel wie `addr:`, Takt je Adresse §3.8).

### 2.6 V5: neue Kontakte je Minute (PR 2)

- Takt `out:new` mit Abstand **2 s** (= 30 je Minute) für jede neue Adresse eines fremden Hosts, über alle Schritte und Prozesse; Wartezeit bis 10 min. Glättet die Stöße am Anfang eines Schritts (136 neue Hosts in einer Minute, §1.3).
- **Reihenfolge vor einem ersten Versuch:** Sofortstopp → Hostsperre (vor der Auflösung, M6-31) → Ruhen bis Laufende (V3) → Pause des Schalters (V2) → Ruhe des Netzes (V4b) → Takt des Netzes (V4a) → Takt `out:new` (V5) → Adresse als gesehen markieren → Takt je Host und je Adresse wie heute. Erst der längere Takt, dann der kürzere, damit ein Platz in `out:new` nicht beim Warten auf das Netz verfällt.
- **Gebaut (PR 2):** Die Prüfung steht in `_send` direkt nach der Prüfung der Adresse, also vor `robots.txt`: Der erste Kontakt zu einer neuen Adresse ist meist `robots.txt`, und dessen Zeile trägt `gateway_first`. Während einer Pause von V2 fragt die Anfrage alle höchstens 5 s neu (wie PR 1); auf einen Takt von V4 oder V5 wartet sie am Stück, in Schritten von 5 s mit Blick auf den Sofortstopp. Ein Takt weiter als 600 s entfernt wird nicht genommen: `AddressBusy`, die Anfrage kommt im nächsten Lauf, und die Adresse bleibt ungesehen.

### 2.7 Konfiguration (F6)

`backend/catalog/source_guard.yaml` (PR 1 mit dem Teil von V2, PR 2 mit dem Rest):

```yaml
# M6-30 (docs/plans/m6/m6-30-harvest-ohne-scan-muster.md §2.7): Schutz vor dem Muster eines Scans, für alle Instanzen.
failed_connects:        # V2
  max: 20
  window_s: 60
  pause_s: 600
  pauses_per_run: 3
new_addresses:          # V5
  per_minute: 30
  max_wait_s: 600
net24:                  # V4
  new_per_minute: 6
  max_wait_s: 600
  dead: 3
  dead_window_s: 600
  rest_s: 3600
```

- Gelesen streng von `earthx.catalog.source_guard` (wie `linkcheck.yaml`): unbekannter oder fehlender Schlüssel, Wert außerhalb fester Grenzen (etwa `max` 1–1 000, Zeiten 1–86 400 s) → Start scheitert mit dem Namen des Schlüssels. Im Image wie `hosts.yaml`; eine Änderung kommt mit dem nächsten Release.
- `gateway` bekommt die Werte als `GuardLimits` (Dataclass in `gateway/guard.py`, prüft selbst die Grenzen), übergeben von `source_gateway.open_source_gateway`; `gateway` importiert nichts aus `catalog` (Architekturplan 3.1).
- Ohne `GuardLimits` oder ohne Postgres-Koordinator kein Schutz (Tests, `api`, `tiler`, `raster_trial_probe` von Hand).

### 2.8 Koordinator und Postgres

**Schlüssel** (Zeilen in `earthx_source_host`, neben Hosts und `addr:`; keiner geht je ins Log):

| Schlüssel | Bedeutung | Funktion | geteilt mit M6-26 |
|---|---|---|---|
| `out:failed` | Fenster der Fehlversuche über die Ausgangsadresse, Pause des Schalters | `earthx_source_count`, `earthx_source_admit` (beide neu; ab 054 `earthx_source_ask`), `earthx_source_pause_left` (022) | ja (F5) |
| `out:new` (PR 2) | Takt neuer Kontakte | `earthx_source_reserve` (022) | nein (Aufträge haben keine neuen Ziele) |
| `net:<netz>` (PR 2) | Takt und Ruhe eines /24 | `earthx_source_reserve`, `earthx_source_count`, `earthx_source_pause_left` | nein |

**Migration 053 `053_source_guard.sql`** (additiv, mit `down/`; gebaut in PR 1, Ergänzungen für V3 bis V5 in PR 2):

- `earthx_source_event(key, member, at)`: Einträge eines Fensters. `earthx_source_count(p_key, p_member, p_window, p_max, p_pause)` sperrt die Zeile `p_key` in `earthx_source_host`, legt einen Eintrag an, löscht die älteren als das Fenster, zählt (mit `p_member` verschiedene Mitglieder, sonst Einträge) und setzt bei mehr als `p_max` und ohne laufende Pause `paused_at`/`paused_until` der Zeile (ohne Verdopplung); danach beginnt das Fenster neu. Gibt Zahl und „ausgelöst“ zurück. Eine Anweisung, die Uhr der Datenbank, wie die Funktionen der 022.
- `earthx_source_run(run, entry, state, at)`: je Lauf die erreichten Adressen (`seen`) und die Pausen des Schalters, die er angetroffen hat (`pause`, Eintrag `pause:<Schlüssel>@<Beginn in ms>`). `earthx_source_admit(p_run, p_key, p_guard, p_pauses)`: bekannte Adresse → zugelassen; sonst merkt sie sich eine laufende Pause von `p_guard`, schließt den Lauf bei `p_pauses` angetroffenen Pausen, nennt während einer Pause die Wartezeit, und lässt sonst zu (Zeile `seen`). Zeilen älter als 3 Tage räumt sie weg. V3 (PR 2) ergänzt den Zustand `resting`.
- Adressen stehen nur in Postgres, wie schon bei `addr:` (Takt je Adresse F5); nie im Log, im Bericht oder in einer Ausgabe.

**Migration 054 `054_source_guard_run.sql`** (PR 2; 053 lag schon auf `main` und bleibt, #183): Zustand `resting` in `earthx_source_run`; `earthx_source_ask` ersetzt `earthx_source_admit` der 053, antwortet nur noch (`known`, `resting`, `closed`, `wait` mit Sekunden, `new`) und markiert nichts. Sie hat einen eigenen Namen, weil ihre Antwort eine andere Form hat: Viele Integrationstests löschen die Tabellen und spielen alle Migrationen neu ein, Funktionen bleiben dabei stehen, und 053 muss ihre `earthx_source_admit` dann wieder anlegen können (054 entfernt sie mit `IF EXISTS`); neu `earthx_source_mark(p_run, p_key, p_resting)` setzt `seen` oder `resting` (ein `resting` bleibt im Lauf) und räumt Zeilen älter als 3 Tage weg. So gilt eine Adresse erst als erreicht, wenn ihre Takte von V4 und V5 kamen. Mit `down/`.

**Protokoll `GuardCoordinator`** (`gateway/guard.py`, erweitert `HostCoordinator`): `count(key, window_s, most, pause_s, member=None)`, `admit(key, guard, pauses)` mit der Antwort `Admission(state, wait_s)` und `mark(key, resting)`; die Takte und die Ruhe eines Netzes über `reserve` und `pause_left` der 022. `PostgresHostCoordinator(conn, run=…)` setzt sie mit den Funktionen der 053 um; den Lauf bekommt er von `source_gateway` (§2.9), ohne Lauf zieht er einen eigenen. Ohne `GuardLimits` kein Schutz (Tests, `api`, `tiler`); mit `GuardLimits`, aber einem Koordinator ohne `count` und `admit` startet `Gateway` nicht (`ValueError`), damit kein Schritt unbemerkt ohne Schutz läuft.

**M6-26 (F5 = 1):** `jobs/source_hosts.py` ruft für jeden Fehlversuch eines Auftrags `earthx_source_count('out:failed', NULL, …)` mit den Werten aus `source_guard.yaml`: Aufträge **zählen mit** und können damit den Schalter für den Harvest auslösen, werden aber von V2, V4 und V5 **nicht gebremst** (ihre Hosts sind Quellen mit eigener Zeile, keine neuen Ziele; ein Auftrag eines Nutzers soll nicht an einem Lauf scheitern). Das baut M6-26, nicht diese Aufgabe; hier steht nur die Schnittstelle. **M6-26 gebaut (PR 1):** Läufe und Exporte zählen `connect_timeout`, `refused` und `unreachable` unter `out:failed`; `earthx_source_ask` fragt kein Auftrag. Die Aufseher von Pyramidenbau und Anzeige-Aufträgen zählen dieselben Arten, sobald deren Kinder sie mitschicken (Folge).

### 2.9 Lauf-Kennung (F4)

- `deploy/harvest-cycle.sh` exportiert `EARTHX_HARVEST_RUN=$STAMP` (z. B. `2026-12-17_0300`, keine Kennung einer Person); `compose.prod.yaml` und `docker-compose.yml` reichen sie in `x-harvest-env` an jeden Schritt; `scripts/harvest-cycle.ps1` setzt sie ebenso. Form geprüft (`^\d{4}-\d{2}-\d{2}_\d{4}(-\d+)?$`), sonst Start scheitert.
- Ohne Variable (ein Schritt von Hand, Tests) nimmt `source_gateway` eine zufällige Kennung je Prozess: Der Schutz wirkt dann im Prozess, „bis Laufende“ heißt „bis Prozessende“. In Postgres heißt der Lauf `harvest-<Zeitstempel>` bzw. `process-<Zufall>`.
- Der `harvester` (stündlicher Takt) hat keine Kennung und keine fremden Hosts; er zählt nur Fehlversuche mit.

### 2.10 Bericht und Log

- Log (alle ohne Adresse und Netz): `source guard tripped`, `source guard closed for the run`, `source address rests for the run` (PR 2), `source net paused` (PR 2); Feld `gateway_first` (PR 2).
- Bericht: `linkpruefung.md` und `anzeige.md` führen die neuen Gründe `guard_closed` (PR 1) und `net_resting` (PR 2) in ihren Listen der Gründe (ohne neue Abschnitte); die Linkprüfung behält wie bei `address_busy` kein Ergebnis eines nicht gesendeten Links und nennt die Zahl in „übrig für den nächsten Lauf“ (JSON `guard_closed`, `net_resting`). Die Zeile „Schutz des Laufs: Pausen *n*, davon in diesem Schritt *m*“ kommt mit PR 2 in beide Berichte (JSON `guard_pauses`). Gebaut zählt sie die Pausen, die der Lauf angetroffen hat (Einträge `pause` in `earthx_source_run`, vor und nach dem Schritt gelesen): Eine Pause, in der kein Schritt des Laufs eine neue Adresse wollte, fehlt dort; alle Auslösungen stehen im Protokoll (`source guard tripped`).
- `docs/betrieb.md` §14 (Harvest-Lauf) bekommt eine Zeile zu den Gründen und zur Lauf-Kennung, §16 einen Satz: Wie oft der Schalter auslöste, steht im Protokoll (`source guard tripped`).

### 2.11 Nicht in dieser Aufgabe

- Aufträge des `worker` (M6-26; hier nur die Schnittstelle §2.8), `api` und `tiler` (QS-2).
- V6 (Gedächtnis über Läufe) und V7 (Verteilung über /24 und Budget): entfallen vorerst (Otto, 17.12.2026).
- Sofortstopp, Host- und Netzsperre: M6-31, gebaut.
- Abläufe beim Hoster, Rückfall R1–R5: M6-29 §5, §6.

## 3. Laufdauer mit den Grenzen [A]

### 3.1 Tageslauf, aus der Messung

| Grenze | Wirkung auf den Lauf vom 16.12. | Mehr Zeit |
|---|---|---|
| V2 (über 20 in 60 s) | Spitze 10: keine Auslösung | 0 |
| V3 (ein Versuch) | 8 Hosts ohne Antwort, 24 + 1 Fehlversuche → rund 9; spart rund 16 × 5 s Platzzeit | −1 min |
| V4a (6 je /24 und Minute) | der dichteste Stoß, 20 neue Hosts eines /24 in 60 s, braucht 200 s statt ≤ 60 s; 41 in 10 min passen | ≤ +3 min |
| V4b (3 ohne Antwort in 10 min) | höchstens 1 je /24: kein Netz ruht | 0 |
| V5 (30 je Minute) | 348 neue Hosts brauchen mindestens 11,6 min verteilt über 368 min; die zwei Minuten über 30 (Spitze 136) dehnen sich auf je bis 4,5 min | ≤ +7 min |

**Ergebnis:** rund 368 → höchstens 375 min (+2 %), eher weniger: V4a und V5 treffen denselben Stoß am Anfang eines Schritts, und je Adresse (F2 = 1) liegen die Zahlen nicht höher als je Host. Arbeit geht keine verloren, weil die Anfragen warten statt zurückgestellt zu werden. Der Prüflauf §6 rechnet die Grenzen am echten Protokoll nach (Zeilen „mit V2/V4/V5 nachgerechnet“).

### 3.2 Erstbefüllung auf dem Server (F14, M6-10 §8)

Bei der Erstbefüllung ist am ersten Abend jeder Host neu. Die Grenzen bremsen nur erste Kontakte, nicht die Links eines bekannten Hosts:

- **Untergrenze für erste Kontakte:** *T* = max(*A* × 2 s, *K* × 10 s) mit *A* = Adressen fremder Hosts im Bestand, *K* = Adressen im dichtesten /24.
- **Je Lauf** haben Linkprüfung und Anzeige zusammen 240 min Budget; V5 erlaubt darin höchstens 7 200 neue Adressen.

| neue Adressen *A* | *T* mit V5 | Läufe nur für erste Kontakte |
|---|---|---|
| 1 000 | 33 min | 1 |
| 3 000 | 100 min | 1 |
| 7 000 | 233 min | 1 |
| 15 000 | 500 min | 3 |
| 30 000 | 1 000 min | 5 |

| Adressen im dichtesten /24 *K* | *T* mit V4 |
|---|---|
| 60 | 10 min |
| 360 | 60 min |
| 2 000 (nur je Hostname denkbar, Sammelhoster) | 333 min, über eine Nacht |

- **Dauer insgesamt:** M6-10 §8 schätzt 1–2 Wochen, bestimmt von der Zahl der Links großer Hosts bei 1 s Abstand (Linkprüfung 2–4 Nächte) und von der Anzeige (viele Nächte). Daran ändern V2–V5 nichts, solange *A* unter rund 7 000 bleibt und kein /24 über rund 1 000 Adressen hat; darüber kommt je weiteren 7 200 Adressen eine Nacht hinzu.
- **Warum F2 hier zählt:** Je Hostname läge *K* bei Sammelhostern (viele Portale auf wenigen Adressen) leicht in den Tausenden, und V4 machte daraus Nächte; je Adresse sind es wenige.
- **V2 in der Erstbefüllung:** Bei 2,3 % Adressen ohne Antwort und 30 neuen je Minute sind es mit V3 rund 0,7 Fehlversuche je Minute, weit unter 20. V2 löst nur bei einem echten Ausreißer aus; V4b lässt einzelne Netze mit drei toten Adressen ruhen, was gewollt ist.
- **Die echten Zahlen für *A* und *K*** liefert `m6-30-grenzen` (§6) aus Ottos lokaler Datenbank, die den Bestand von heute hält (Zeilen „Bestand je Host/Adresse“).

## 4. Schnitt, Umfang, Dateien

| PR | Inhalt | Dateien | Umfang [A] |
|---|---|---|---|
| **1** (dieser) | Plan; V1; V2 mit Lauf-Kennung, Zähler und Konfiguration; Nachträge N4/O4; Block `m6-29-verbindungen` auf die neuen Fehlerarten (a) | `gateway/{client,errors,resolver,guard,policy,__init__}.py`; `catalog/source_hosts.py`, neu `catalog/source_guard.py`; `catalog/{display_checks,link_checks}.py` (Gründe); `catalog/migrations/053_source_guard.sql` + `down/`; `backend/catalog/source_guard.yaml`, `backend/Dockerfile`; `discovery/{source_gateway,linkcheck,display_run,display_fetch,display_vector,propose,registers}.py`; `.importlinter` (der `runner` darf das neue Modul nicht importieren); `deploy/harvest-cycle.sh`, `scripts/harvest-cycle.ps1`, `compose.prod.yaml`, `docker-compose.yml`; `docs/betrieb.md` §10.2, §14, §16; M6-Plan §11; M6-29 §3; Entscheidungslog; Tests | rund 400 Zeilen Code und Doku, 450 Tests |
| **2** | V3, V4, V5; `gateway_first`; Berichtszeile; eigener Commit: Fixture `jobs_database` nur noch einmal (Antwort Otto zu §9a) | `gateway/{client,guard,errors,__init__}.py`; `catalog/{source_hosts,source_guard,display_checks,link_checks}.py`; `054_source_guard_run.sql` + `down/`; `source_guard.yaml`; `discovery/{source_gateway,linkcheck,display_run,display_fetch,display_vector}.py`; `tests/earthx/{conftest,api/conftest,jobs/conftest}.py`; `docs/betrieb.md` §10.2, §14, §16; Tests | geplant rund 250 Zeilen, gebaut §9b |

- Liegt PR 1 schon auf `main`, wenn PR 2 kommt, wird aus der Ergänzung `054_source_guard_run.sql` (angewendete Migrationen ändern sich nie, #183). So gebaut.
- **Image-Build des Laufs (Frage Otto zu PR 2):** `scripts/harvest-cycle.ps1` baut die Images des Profils `harvest` schon seit #492 (02.12.2026) vor dem Lauf (`Compose 'build' (@('--profile', 'harvest', 'build') + $HarvestServices)`) und bei Bedarf erneut; der stündliche Takt nimmt `run --build`. Er war also schon vor PR 1 da und gehört nicht in PR 2.
- Nicht angefasst: `.github/`, `CLAUDE.md`, `.claude/`, `jobs/` (M6-26), `docs/go-live.md` (V2 dort führt O4; Stand setzt Otto).

## 5. Tests (beim Bau)

| Bereich | Fälle |
|---|---|
| V1 | jede Zeile der Tabelle §2.2 mit nachgebauten Ausnahmen (`httpx.MockTransport` wirft sie); `ssl.SSLError` unter `ConnectError` bleibt `tls`; `ConnectionRefusedError` tief in der Kette; DNS-Zeile ohne Status mit `gateway_attempt` 0, auch in `address_of` und auf einem Hop; private Adresse ohne Zeile; Ausnahmen an den Aufrufer unverändert |
| V2 | 20 Fehlversuche lösen nicht aus, der 21. schon; Einträge älter als 60 s zählen nicht; `tls`, `read_timeout`, `dns`, 5xx zählen nicht; während der Pause wartet eine neue Adresse, eine bekannte und ein Host mit eigener Zeile nicht; Sofortstopp während des Wartens beendet sofort (`SourcesStopped`); dritte Pause im Lauf → `GuardClosed`, in einem anderen Lauf nicht; Aufrufer buchen `guard_closed` als `unchecked`, nicht als Fehler des Hosts |
| Lauf-Kennung | Form falsch → Start scheitert ohne den Wert; ohne Variable eigene Kennung je Prozess; `harvest-cycle.sh` reicht sie an jeden Schritt (Attrappe von `docker`), `.ps1` setzt sie (Quelltext-Prüfung wie der Gleichlauf-Test) |
| Konfiguration | fehlender und unbekannter Schlüssel, Wert außerhalb der Grenzen, kein Mapping; Fehlermeldung nennt den Schlüssel |
| Postgres | `earthx_source_count`, `earthx_source_admit` gegen die Datenbank der Tests (Fenster, verschiedene Mitglieder, Pause ohne Verdopplung, Aufräumen); zwei Koordinatoren auf getrennten Verbindungen teilen den Zähler; `down` und erneutes `up` |
| V3 (PR 2) | ein `connect_timeout` beim Lesen von `robots.txt` → ein Versuch, Adresse ruht; zweiter Host derselben Adresse im selben Lauf ohne Versuch; Host mit eigener Zeile weiter mit 3 Versuchen; `read_timeout` und `tls` → kein Ruhen |
| V4, V5 (PR 2) | sieben neue Adressen eines /24 → die siebte wartet 10 s; Adressen verschiedener Netze nicht; drei Adressen ohne Antwort in 600 s → Netz ruht, neue Adresse `NetResting`, bekannte weiter; 31 neue Adressen → Abstand 2 s; Reihenfolge §2.6; `gateway_first` nur beim ersten Versuch; kein Log nennt Adresse oder Netz (Fangwert-Test wie M6-16) |
| Grenzen | Modulgrenzen (`gateway` importiert nichts aus `catalog`, `test_module_boundaries.py`, `lint-imports`) |

Laufen lasse ich die Tests der geänderten Module (`backend/tests/earthx/gateway`, `…/discovery`, die Tests von `catalog/source_hosts` und der Migrationen, `test_deploy_harvest.py`, `test_harvest_cycle_script.py`, `compose/test_compose_prod.py`), dazu `test_module_boundaries.py`, `ruff check backend`, `lint-imports --config .importlinter` (`PYTHONPATH=backend`) und `shellcheck` 0.9.0 über `harvest-cycle.sh`, nacheinander. Die volle Suite prüft die CI.

## 6. Prüflauf für Otto: `m6-30-grenzen`

**Wozu:** die Startwerte am echten Lauf und am Bestand nachrechnen, bevor gebaut wird: wie oft V2 und V4 ausgelöst hätten, wie lange V4 und V5 neue Kontakte verzögert hätten, und wie viele Adressen und dichte /24 die Erstbefüllung trifft. Einmal **jetzt** nach dem nächsten lokalen Harvest, einmal nach PR 2 (dann im Schema von V1).

**Was er tut:**

- Liest `protokoll.txt` des jüngsten Laufs in `earthx-ausgaben` schreibgeschützt (wie `m6-29-verbindungen`), Zeilen `gateway request`; versteht die alten Fehlerarten (`timeout`, `transport`, nach Dauer getrennt wie M6-29) und die neuen aus V1.
- Liest aus der lokalen Datenbank **nur** die Hostnamen des Bestands (`earthx_listed_entry.link_host`, `earthx_link_check.host`, `earthx_display_check.host`, Host aus `earthx_listed_display.endpoint`) mit `docker compose exec -T postgres psql`. Sie liegen nur während der Auswertung in `$out\bestand-hosts.tmp` und werden danach gelöscht.
- Löst die Hostnamen im Container über den System-Resolver auf (`socket.getaddrinfo`, wie M6-29 F11; nichts aus `earthx`), 32 zugleich, erste IPv4. Keine HTTP-Anfrage. Adressen und Netze bleiben im Speicher des Containers.
- Rechnet je Hostname und je Adresse (F2): neue Kontakte, Spitzen je Minute und je /24, die Grenzen V2, V4, V5 der Reihe nach über das Protokoll (wie oft ausgelöst, wie lange verzögert, um wie viel später der letzte neue Kontakt) und für den Bestand die Untergrenze *T* aus §3.2.
- Startet keinen Dienst außer dem Einmal-Container (`run --rm --no-deps`), schreibt nichts in die Datenbank und nichts ins Repo.

**Ausgabe** (zum Weitergeben, nur Zahlen): `grenzen.txt` (12 Zeilen) und `grenzen.json`.

Aufruf (Nummer von PR 2; der Block ist derselbe wie in PR 1):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 566 -Name m6-30-grenzen
```

**Nach dem nächsten lokalen Harvest mit PR 1** (gemergt; `-Pr 560` liest den Block von `main`) zusätzlich die Messung aus M6-29 im neuen Schema (Block `m6-29-verbindungen` in `docs/plans/m6/m6-29-harvest-ohne-scan.md` §3, mit PR 1 umgestellt, Antwort (a); er liest nur `protokoll.txt`, gibt nur Zahlen aus):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 560 -Name m6-29-verbindungen
```

<!-- local-check:m6-30-grenzen -->
```powershell
# M6-30: Grenzen V2, V4, V5 am letzten Harvest-Lauf und am lokalen Bestand nachrechnen. Liest nur, gibt nur Zahlen aus.
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$root = Split-Path -Parent $out
$runs = @(Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}_\d{4}$' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'protokoll.txt')) } | Sort-Object Name)
if ($runs.Count -eq 0) { throw 'Kein Harvest-Lauf mit protokoll.txt in earthx-ausgaben gefunden' }
$run = $runs[$runs.Count - 1]
foreach ($name in @('grenzen.txt', 'grenzen.json', 'grenzen.py', 'bestand-hosts.tmp')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host ('Lauf: ' + $run.Name + '; Hosts des Bestands aus der lokalen Datenbank (nur lesen) ...')
$sql = @'
SELECT 'L ' || lower(link_host) FROM public.earthx_listed_entry
 WHERE link_host IS NOT NULL AND state NOT IN ('tombstone', 'superseded', 'not_geodata', 'duplicate', 'blocked')
UNION SELECT 'L ' || lower(host) FROM public.earthx_link_check
UNION SELECT 'D ' || lower(host) FROM public.earthx_display_check
UNION SELECT 'D ' || lower(substring(endpoint from '^https://([^/?#:]+)')) FROM public.earthx_listed_display;
'@
$lines = @($sql | docker compose exec -T postgres sh -c 'psql -X -q -t -A -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB')
if ($LASTEXITCODE -ne 0) { throw "Abfrage des Bestands endete mit Exit-Code $LASTEXITCODE" }
$tmp = Join-Path $out 'bestand-hosts.tmp'
[System.IO.File]::WriteAllText($tmp, ((@($lines | Where-Object { $_ }) -join "`n") + "`n"), $utf8)
$py = @'
import collections, ipaddress, json, math, socket, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

# Startwerte aus M6-30 (Otto, 17.12.2026); nur hier nachgerechnet, nicht im Code der Plattform.
FAILED_MAX, FAILED_WINDOW_S, FAILED_PAUSE_S = 20, 60.0, 600.0     # V2: mehr als 20 in 60 s -> 10 min Pause
NET_NEW_PER_MIN, NET_DEAD, NET_DEAD_WINDOW_S = 6, 3, 600.0       # V4
NEW_PER_MIN = 30                                                  # V5
BUDGET_MIN = 180 + 60                                             # Linkpruefung und Anzeige je Lauf
CONNECT_S, FAST_S = 9.0, 1.0                                      # alte Fehlerarten (vor V1) nach Dauer
NEW_NAMES = {'connect_timeout', 'read_timeout', 'refused', 'unreachable', 'dns'}

rows, dns_hosts = [], set()
with open('/lauf/protokoll.txt', encoding='utf-8', errors='replace') as f:
    for line in f:
        line = line.strip()
        if not line.startswith('{') or 'gateway request' not in line:
            continue
        try:
            d = json.loads(line)
            end = datetime.fromisoformat(d['timestamp']).timestamp()
            took = float(d.get('gateway_duration_ms') or 0) / 1000.0
        except (ValueError, KeyError, TypeError):
            continue
        if d.get('message') != 'gateway request' or not d.get('gateway_host'):
            continue
        rows.append((d['gateway_host'], end - took, end, d.get('gateway_error'), d.get('gateway_status'), took))
if not rows:
    print('FEHLER keine Zeile gateway request im Protokoll')
    sys.exit(2)
new_scheme = any(r[3] in NEW_NAMES for r in rows)


def classify(error, status, took):
    if error is None:
        return 'antwort' if status is not None else 'sonst'
    if new_scheme:
        return {'connect_timeout': 'aufbau_timeout', 'read_timeout': 'lesen_timeout', 'refused': 'abgewiesen',
                'unreachable': 'kein_weg', 'transport': 'transport', 'tls': 'tls', 'dns': 'dns',
                'timeout': 'timeout_sonst', 'stopped': 'gestoppt'}.get(error, 'sonst')
    if error == 'timeout':
        return 'aufbau_timeout' if took < CONNECT_S else 'lesen_timeout'
    if error == 'transport':
        return 'abgewiesen' if took < FAST_S else 'kein_weg'
    return {'tls': 'tls', 'stopped': 'gestoppt'}.get(error, 'sonst')


CLASSES = ('antwort', 'aufbau_timeout', 'abgewiesen', 'kein_weg', 'lesen_timeout', 'tls', 'transport',
           'timeout_sonst', 'dns', 'gestoppt', 'sonst')
FAILED = ('aufbau_timeout', 'abgewiesen', 'kein_weg')
CONNECTED = ('antwort', 'lesen_timeout', 'tls', 'transport')
events = []
for host, start, end, error, status, took in rows:
    cls = classify(error, status, took)
    if cls == 'dns':
        dns_hosts.add(host)
        continue
    events.append((start, host, cls))
events.sort()
counts = collections.Counter(e[2] for e in events)
answered = {h for _, h, c in events if c in CONNECTED}
log_hosts = sorted({h for _, h, _ in events})
dead_hosts = {h for h in log_hosts if h not in answered}

bestand = collections.defaultdict(set)
try:
    with open('/aus/bestand-hosts.tmp', encoding='utf-8') as f:
        for line in f:
            part = line.strip().split(' ', 1)
            if len(part) == 2 and part[0] in ('L', 'D') and part[1]:
                bestand[part[0]].add(part[1].strip().lower().rstrip('.'))
except OSError:
    pass
all_bestand = bestand['L'] | bestand['D']

# Aufloesung nur hier im Container ueber den System-Resolver (wie M6-29 F11); keine Adresse verlaesst ihn.
def first_v4(host):
    try:
        found = [i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    except (UnicodeError, ValueError, OSError):
        return None
    for address in found:
        if ipaddress.ip_address(address).version == 4:
            return address
    return 'v6'


names = sorted(set(log_hosts) | all_bestand)
print('Loese %d Hostnamen auf ...' % len(names), flush=True)
address = {}
with ThreadPoolExecutor(32) as pool:
    for i, (h, a) in enumerate(zip(names, pool.map(first_v4, names)), 1):
        address[h] = a
        if i % 2000 == 0:
            print('  %d von %d' % (i, len(names)), flush=True)


def key_of(host, model):
    a = address.get(host)
    if model == 'host' or a in (None, 'v6'):
        return 'h:' + host
    return 'a:' + a


def net_of(host):
    a = address.get(host)
    if a in (None, 'v6'):
        return 'h:' + host
    return str(ipaddress.ip_network(a + '/24', strict=False))


def distinct_sliding(pairs, width):
    pairs = sorted(pairs)
    seen = collections.Counter()
    j = best = 0
    for i, (t, k) in enumerate(pairs):
        seen[k] += 1
        while pairs[j][0] <= t - width:
            seen[pairs[j][1]] -= 1
            if not seen[pairs[j][1]]:
                del seen[pairs[j][1]]
            j += 1
        best = max(best, len(seen))
    return best


def replay(model):
    first, dead_keys = {}, set()
    for t, h, c in events:
        k = key_of(h, model)
        if k not in first:
            first[k] = (t, h)
    keys_answered = {key_of(h, model) for h in answered}
    dead_keys = {k for k in first if k not in keys_answered}
    per_min = collections.Counter(int(t // 60) for t, _ in first.values())
    nets = collections.defaultdict(list)
    for k, (t, h) in first.items():
        nets[net_of(h)].append((t, k))
    # V4 und V5 nacheinander: ein neuer Kontakt beginnt fruehestens beim naechsten Takt gesamt und seines /24.
    out_next, net_next, delays = -math.inf, {}, []
    last_plain = last_paced = -math.inf
    for k, (t, h) in sorted(first.items(), key=lambda kv: kv[1][0]):
        n = net_of(h)
        start = max(t, out_next, net_next.get(n, -math.inf))
        out_next = start + 60.0 / NEW_PER_MIN
        net_next[n] = start + 60.0 / NET_NEW_PER_MIN
        delays.append(start - t)
        last_plain, last_paced = max(last_plain, t), max(last_paced, start)
    # V2: Fehlversuche in 60 s gleitend, nach einer Ausloesung 10 min Pause (Zaehlung ruht).
    trips, window, paused_until = 0, collections.deque(), -math.inf
    for t, h, c in events:
        if c not in FAILED or t < paused_until:
            continue
        window.append(t)
        while window[0] <= t - FAILED_WINDOW_S:
            window.popleft()
        if len(window) > FAILED_MAX:
            trips += 1
            paused_until = t + FAILED_PAUSE_S
            window.clear()
    dead_nets = sum(1 for members in nets.values()
                    if distinct_sliding([(t, k) for t, k in members if k in dead_keys], NET_DEAD_WINDOW_S) >= NET_DEAD)
    return {
        'neue_kontakte': len(first), 'ohne_antwort': len(dead_keys),
        'spitze_neue_minute': max(per_min.values()), 'minuten_ueber_30_neue': sum(1 for v in per_min.values() if v > 30),
        'netze24': sum(1 for n in nets if not n.startswith('h:')),
        'spitze_neue_je_netz_60s': max(distinct_sliding(m, 60) for m in nets.values()),
        'spitze_neue_je_netz_10min': max(distinct_sliding(m, 600) for m in nets.values()),
        'v2_ausloesungen': trips, 'v4_netze_ruhen': dead_nets,
        'verzoegert': sum(1 for d in delays if d > 0.5), 'verzoegert_ueber_60s': sum(1 for d in delays if d > 60),
        'groesste_verzoegerung_s': round(max(delays), 1),
        'summe_verzoegerung_min': round(sum(delays) / 60, 1),
        'spaeteres_ende_min': round(max(0.0, last_paced - last_plain) / 60, 1),
    }


def stock(model):
    hosts = all_bestand
    keys, net_keys = set(), collections.defaultdict(set)
    for h in hosts:
        if address.get(h) is None:
            continue  # loest nicht auf: kein Kontakt, nur eine Zeile dns
        k = key_of(h, model)
        keys.add(k)
        net_keys[net_of(h)].add(k)
    sizes = sorted((len(v) for n, v in net_keys.items() if not n.startswith('h:')), reverse=True)
    least_min = max(len(keys) * 60.0 / NEW_PER_MIN, (sizes[0] if sizes else 0) * 60.0 / NET_NEW_PER_MIN) / 60.0
    return {
        'kontakte': len(keys), 'netze24': sum(1 for n in net_keys if not n.startswith('h:')), 'groesste_netze': sizes[:5],
        'netze_ueber_60': sum(1 for s in sizes if s > 60),
        'mindestens_min': round(least_min, 1), 'laeufe_mindestens': math.ceil(least_min / BUDGET_MIN) if keys else 0,
    }


result = {
    'schema': 'neu (V1)' if new_scheme else 'alt (vor V1)',
    'versuche': len(events), 'dauer_min': round((max(r[2] for r in rows) - min(r[1] for r in rows)) / 60, 1),
    'hosts': len(log_hosts), 'hosts_ohne_antwort': len(dead_hosts), 'dns_fehler_hosts': len(dns_hosts),
    'versuche_je_art': {c: counts.get(c, 0) for c in CLASSES},
    'hosts_nicht_aufloesbar': sum(1 for h in log_hosts if address.get(h) is None),
    'lauf_je_host': replay('host'), 'lauf_je_adresse': replay('address'),
    'bestand_hosts': {'links': len(bestand['L']), 'anzeige': len(bestand['D']), 'zusammen': len(all_bestand),
                      'nicht_aufloesbar': sum(1 for h in all_bestand if address.get(h) is None),
                      'nur_ipv6': sum(1 for h in all_bestand if address.get(h) == 'v6')},
    'bestand_je_host': stock('host'), 'bestand_je_adresse': stock('address'),
}


def run_lines(name, r):
    return [
        '%s: neue Kontakte %d, davon ohne Antwort %d; Spitzenminute %d neue, Minuten ueber 30: %d' % (
            name, r['neue_kontakte'], r['ohne_antwort'], r['spitze_neue_minute'], r['minuten_ueber_30_neue']),
        '%s: Netze /24 %d; hoechstens neue eines /24 in 60 s %d, in 10 min %d' % (
            name, r['netze24'], r['spitze_neue_je_netz_60s'], r['spitze_neue_je_netz_10min']),
        '%s: mit V2/V4/V5 nachgerechnet: V2 loest %d-mal aus, %d Netze ruhen (V4); verzoegert %d (ueber 60 s: %d), '
        'groesste Verzoegerung %.1f s, Summe %.1f min, letzter neuer Kontakt %.1f min spaeter' % (
            name, r['v2_ausloesungen'], r['v4_netze_ruhen'], r['verzoegert'], r['verzoegert_ueber_60s'],
            r['groesste_verzoegerung_s'], r['summe_verzoegerung_min'], r['spaeteres_ende_min']),
    ]


def stock_lines(name, s):
    return ['%s: Kontakte %d in %d Netzen /24; groesste Netze %s; Netze ueber 60: %d; erste Kontakte mit V4/V5 '
            'mindestens %.1f min, also mindestens %d Laeufe zu %d min' % (
                name, s['kontakte'], s['netze24'], '/'.join(str(x) for x in s['groesste_netze']) or '-',
                s['netze_ueber_60'], s['mindestens_min'], s['laeufe_mindestens'], BUDGET_MIN)]


b = result['bestand_hosts']
text = [
    'Protokoll im Schema %s: %d Versuche ueber %.1f min; Hosts %d, ohne jede Antwort %d; Hosts mit DNS-Fehler %d' % (
        result['schema'], result['versuche'], result['dauer_min'], result['hosts'], result['hosts_ohne_antwort'],
        result['dns_fehler_hosts']),
    'Versuche je Art: ' + ', '.join('%s %d' % (c, result['versuche_je_art'][c]) for c in CLASSES),
    'Hosts nicht aufloesbar (nach dem Lauf): %d' % result['hosts_nicht_aufloesbar'],
    *run_lines('Lauf je Host', result['lauf_je_host']),
    *run_lines('Lauf je Adresse', result['lauf_je_adresse']),
    'Bestand: Hosts der Links %d, der Anzeige %d, zusammen %d; nicht aufloesbar %d, nur IPv6 %d' % (
        b['links'], b['anzeige'], b['zusammen'], b['nicht_aufloesbar'], b['nur_ipv6']),
    *stock_lines('Bestand je Host', result['bestand_je_host']),
    *stock_lines('Bestand je Adresse', result['bestand_je_adresse']),
]
with open('/aus/grenzen.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(text) + '\n')
with open('/aus/grenzen.json', 'w', encoding='utf-8') as f:
    json.dump(result, f, indent=1)
print('\n'.join(text))
'@
[System.IO.File]::WriteAllText((Join-Path $out 'grenzen.py'), $py, $utf8)
$lauf = $run.FullName + ':/lauf:ro'
$aus = $out + ':/aus'
Write-Host 'Auswertung im Container; Hostnamen werden ueber den System-Resolver aufgeloest ...'
try {
    docker compose --profile harvest run --rm --no-deps -T --entrypoint python -v $lauf -v $aus harvest /aus/grenzen.py 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
} finally {
    Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue
}
if ($code -ne 0) { throw "Auswertung endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath (Join-Path $out 'grenzen.txt'))) { throw 'grenzen.txt fehlt' }
```
<!-- /local-check -->

**Erwartet:** Exit-Code 0, `grenzen.txt` mit 12 Zeilen, nur Zahlen. Für den Lauf vom 16.12. etwa die Zahlen aus §1.3 und §3.1: V2 0-mal, kein Netz ruht, größte Verzögerung im Bereich von Minuten. Für den Bestand die Zahl der Adressen *A* und das dichteste /24 *K*, je Hostname und je Adresse; daraus folgt §3.2 mit echten Zahlen und die Antwort auf F2 und F7. Dauer: rund eine Minute je 2 000 Hostnamen für die Auflösung.

## 7. Fragen an Otto

**F1 — Fehlerarten: über deine fünf hinaus `unreachable` und `transport`, DNS als Zeile `gateway request`?**
1. `connect_timeout`, `read_timeout`, `refused`, `dns`, `tls`, dazu `unreachable` (übrige Fehler beim Aufbau, zählt als Fehlversuch) und `transport` (Fehler nach dem Aufbau, zählt nicht); DNS als Zeile `gateway request` mit `gateway_attempt` 0, damit ein Filter alle Zeilen findet **(Empfehlung)**
2. Nur deine fünf; alle übrigen Fehler heißen `transport` und zählen als Fehlversuch (auch ein Reset nach dem Aufbau)
3. Wie 1, DNS aber als eigene Meldung `gateway dns`

**F2 — Was ist „neu“ für V2, V4 und V5?**
1. Eine Adresse, die der Lauf noch nicht angefasst hat: Das sieht die Erkennung des Hosters; viele Portale auf einer Adresse eines Sammelhosters zählen einmal. Die Messung war je Hostname, je Adresse sind die Zahlen höchstens so hoch **(Empfehlung)**
2. Ein Hostname, den der Lauf noch nicht angefasst hat (wie die Messung): strenger, die Erstbefüllung kann bei Sammelhostern Nächte länger dauern (§3.2)

**F3 — Was hält die Pause von V2 (10 min) an?**
1. Nur erste Kontakte zu neuen Adressen fremder Hosts; bekannte Adressen und Quellen mit eigener Zeile laufen weiter (wie M6-29 §4); beim dritten Auslösen im Lauf keine neuen Adressen mehr bis Laufende **(Empfehlung)**
2. Alle Abrufe fremder Hosts (Linkprüfung, Anzeige, Kandidaten, Register) stehen 10 min, auch bei bekannten Adressen
3. Alle Abrufe von `discovery`, auch Ernte und Takt

**F4 — Woran hängen „bis Laufende“ und „im Lauf“?**
1. `harvest-cycle.sh` und `harvest-cycle.ps1` reichen den Zeitstempel des Laufs als `EARTHX_HARVEST_RUN` an jeden Schritt; ohne Variable ist der Prozess sein eigener Lauf **(Empfehlung)**
2. Feste Dauer statt Lauf: Ruhen und Zählen für 12 h, keine Änderung an den Lauf-Skripten
3. Je Schritt (Prozess), ohne Lauf: Linkprüfung und Anzeige versuchen eine tote Adresse je einmal

**F5 — Aufträge des `worker` (M6-26) und der gemeinsame Schalter?**
1. Aufträge zählen ihre Fehlversuche unter `out:failed` mit (der Hoster sieht eine Adresse) und können den Schalter für den Harvest auslösen; sie selbst bremst er nicht. Gebaut in M6-26 über dieselbe SQL-Funktion **(Empfehlung)**
2. Aufträge zählen mit und warten in einer Pause von V2 wie der Harvest (Nutzer warten bis 10 min)
3. Getrennt: Aufträge zählen nicht mit

**F6 — Wo stehen die Werte?**
1. Eigene Datei `backend/catalog/source_guard.yaml` im Image, streng geprüft, Änderung mit dem nächsten Release **(Empfehlung)**
2. Ein Block `guard:` in `backend/catalog/hosts.yaml`
3. Umgebungsvariablen in `compose.prod.yaml` (auf dem Server ohne Release änderbar)

**F7 — Grenzen für die Erstbefüllung?**
1. Dieselben wie im Tageslauf; die Dauer folgt aus §3.2 mit den Zahlen von `m6-30-grenzen`. Dauert sie zu lang, entscheidet Otto nach der Messung neu **(Empfehlung)**
2. In der ersten Woche halbe Werte für V4 und V5 (Schalter in `source_guard.yaml`), weil der Server dann am meisten Neues anfasst
3. Erst `m6-30-grenzen` laufen lassen, dann entscheiden; PR 2 wartet darauf

## 7a. Antworten Otto (17.12.2026)

- **F1–F7 = 1**, jeweils die Empfehlung.
- **(a)** `m6-29-verbindungen` zählte nach V1 mit den alten Arten `timeout`/`transport` falsch: in PR 1 auf die neuen Arten umgestellt (kleiner Eingriff, Nachtrag in M6-29 §3), nicht als abgelöst vermerkt. `a3b-stichprobe-uebersicht.md` und `a12e-links` bleiben unverändert, nur Hinweis in §2.2.
- **(b)** Info Otto: WMS fällt ganz aus der Plattform (Rückbau plant der A-Chat). Ändert nichts an M6-30: nichts WMS-Spezifisches, die Grenzen gelten für alle Abrufe der geschützten Schritte.

## 8. Log-Zeile

| Datum | Kurzfassung | Status | Dokumente |
|---|---|---|---|
| 2026-12-17 | M6-30 Plan: V1 Fehlerarten mit DNS-Zeile, V2 Schutzschalter über `out:failed` in Postgres, V3 Ruhen der Adresse bis Laufende, V4 Takt und Ruhe je /24, V5 Takt `out:new`; „neu“ je Adresse, Lauf-Kennung `EARTHX_HARVEST_RUN`, Werte in `source_guard.yaml`, Migration 053; Fragen F1–F7 | Vorschlag, Antworten offen | dieser Plan |
| 2026-12-17 | M6-30 Antworten Otto: F1–F7 = 1; (a) `m6-29-verbindungen` auf die neuen Fehlerarten umgestellt; (b) WMS fällt aus der Plattform, M6-30 baut nichts WMS-Spezifisches. PR 1 (V1 + V2) gebaut | fest | dieser Plan; M6-29 §3; `docs/betrieb.md` §14, §16 |
| 2026-12-17 | M6-30 PR 2 (#566) gebaut: V3 ein Versuch, Adresse ruht bis Laufende; V4 Takt 10 s und Ruhe 3 600 s je /24 (`net_resting`); V5 Takt 2 s `out:new`; Migration 054 (`resting`, `earthx_source_mark`); Berichtszeile „Schutz des Laufs“; Fixture `jobs_database` nur einmal | gebaut, Review offen | dieser Plan §2.6, §2.8, §2.10, §4, §9b; `docs/betrieb.md` §10.2, §14, §16 |

## 9. Prüfungen in der Sitzung (Fassung 1)

Nur Doku geändert; nacheinander:

| Lauf | Ergebnis |
|---|---|
| Auswertung des Blocks `m6-30-grenzen` (aus dem Plan gelesen) gegen ein synthetisches Protokoll mit 600 Zeilen in beiden Schreibweisen der Fehlerarten, 3 200 erfundene Hostnamen und einen Ersatz für `socket.getaddrinfo` ohne Netz | Exit 0, 12 Zeilen; kein Hostname, keine Adresse, kein Netz in `grenzen.txt` und `grenzen.json` |
| `ruff check --select F,E9` über die Auswertung | ohne Befund |
| `pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py backend/tests/test_local_check_script.py` | 111 passed |
| dazu die Tests, die `docs/betrieb.md` und den M6-Plan lesen (`test_deploy_backup`, `_release`, `_stop_and_block`, `_harvest`, `_auth`, `_dump_prune`, `_harvest_prune`, `compose/test_compose_prod`), ein Lauf | 835 passed, 2 skipped (`sshd` fehlt; läuft als root), beide nicht von dieser Aufgabe |

Kein Code geändert: kein `ruff check backend`, keine Importregeln, kein `shellcheck`. Docker und PowerShell 5.1 waren in der Sitzung nicht da; der Block läuft erst bei Otto.

## 9a. Prüfungen in der Sitzung (Fassung 2, PR 1 gebaut)

Nacheinander, nie zwei Läufe gleichzeitig; die volle Suite prüft die CI:

| Lauf | Ergebnis |
|---|---|
| `pytest` über `backend/tests/earthx/gateway`, `…/discovery`, `backend/tests/catalog`, `backend/tests/integration/test_source_hosts.py`, `test_source_guard.py` (neu, gegen das Postgres der Sitzung), `test_migrations.py`, `test_link_checks.py`, `backend/tests/test_module_boundaries.py` | 6 830 passed |
| `pytest` über `backend/tests/earthx/api`, `…/readers`, `…/jobs` (Aufrufer von `AddressBusy` und `PostgresHostCoordinator` außerhalb von `discovery`) | zusammen 4 656 passed und 173 Fehler beim Aufsetzen in `jobs/`; derselbe Lauf auf dem Stand vor dieser Aufgabe (Worktree, Merge-Basis mit `main`): 4 669 passed, 160 Fehler in `jobs/test_submit.py`, `test_worker.py`, `test_uvicorn.py`, also nicht von dieser Aufgabe. `backend/tests/earthx/jobs` allein: 766 passed. Nachgeprüft (Otto, 17.12.): Jeder Fehler aller drei Läufe ist `DuplicateDatabase` für die Datenbank `…_gw<n>_jobs`. `tests/earthx/api/conftest.py` importiert die Session-Fixture `jobs_database` aus `jobs/conftest.py` ein zweites Mal; ein Worker, der Tests beider Ordner bekommt, legt die Datenbank deshalb zweimal an. Wie viele Tests danach scheitern, hängt von der Verteilung durch xdist ab: Ein dritter Lauf desselben Stands ergab 4 640 passed und 189 Fehler, bei gleicher Gesamtzahl von 4 829. Keiner der Tests dieser Aufgabe liegt in `api`, `readers` oder `jobs`. |
| `pytest` über die Tests, die Skripte, Compose, Container-Dateien, `docs/betrieb.md`, Pläne und Log lesen (`test_deploy_*`, `test_harvest_cycle_script`, `compose/`, `test_harvest_container_files`, `test_plans_layout`, `test_decision_log_format`, `test_local_check_script`) | 1 096 passed, 2 skipped (`sshd` fehlt; läuft als root), nicht von dieser Aufgabe |
| `ruff check backend` | ohne Befund |
| `lint-imports --config .importlinter` (`PYTHONPATH=backend`) | 19 Verträge eingehalten |
| `shellcheck` 0.9.0 über `deploy/harvest-cycle.sh` | ohne Befund |
| Rückweg der Migration: 022, 053, ein Aufruf beider Funktionen, dann `down/053_source_guard.sql`, in einer Transaktion mit `ROLLBACK` | Tabellen, Funktionen und Zeilen `out:…` weg, Eintrag 053 weg |
| Block `m6-29-verbindungen` (aus dem Plan gelesen) gegen zwei erfundene Protokolle, altes und neues Schema der Fehlerarten, Ersatz für `socket.getaddrinfo` ohne Netz; `ruff check --select F,E9` | beide Exit 0 und 12 Zeilen; im neuen Schema `abgewiesen`, `kein_weg`, `abbruch` und die DNS-Zeilen getrennt; kein Hostname, keine Adresse in den Ausgaben; ohne Befund |

Docker und PowerShell 5.1 gibt es in der Sitzung nicht: Die Blöcke laufen erst bei Otto. Umfang PR 1 ohne Tests rund 650 Zeilen Code (davon 120 Migration) und 700 Zeilen Doku (vor allem dieser Plan), über dem Richtwert von §4; Tests rund 830 Zeilen.

## 9b. Prüfungen in der Sitzung (Fassung 3, PR 2 gebaut)

Nacheinander, nie zwei Läufe gleichzeitig; die volle Suite prüft die CI:

| Lauf | Ergebnis |
|---|---|
| `pytest` über `backend/tests/earthx/api`, `…/readers`, `…/jobs` zusammen, nach dem Commit zur Fixture `jobs_database` | 4 829 passed, **kein Fehler beim Aufsetzen** (vorher 160 bis 189, §9a) |
| `pytest backend/tests/earthx/gateway` (darin neu `test_guard_turns.py`: V3 bis V5, Reihenfolge, `gateway_first`, kein Log mit Adresse oder Netz) | 663 passed |
| `pytest` über `backend/tests/earthx/discovery`, `backend/tests/catalog` (Koordinator, Lauf des Zyklus), `integration/test_link_checks.py`, `test_display_run*.py`, `test_migrations_stay_unchanged.py` | 6 225 passed; danach zwei Tests in `test_sources_stopped.py` angepasst (die Berichtszeile fragt Postgres vor dem Lauf), 62 passed |
| `pytest backend/tests/integration/test_source_guard.py`, `test_migrations.py` (Postgres der Sitzung) | 41 passed |
| `pytest backend/tests/integration` ganz (nach Ottos Befund 17.12.: 114 Fehler beim Aufsetzen, weil zehn Testdateien Tabellen löschen und alle Migrationen neu einspielen und 053 die geänderte `earthx_source_admit` nicht ersetzen konnte; behoben mit dem eigenen Namen `earthx_source_ask` in 054) | siehe Nachtrag unten |
| `pytest backend/tests/test_module_boundaries.py` | 49 passed |
| `pytest` über die Tests, die Skripte, Compose, Container-Dateien, `docs/betrieb.md`, Pläne und Log lesen (`test_deploy_*`, `test_harvest_*`, `compose/`, `test_plans_layout`, `test_decision_log_format`, `test_local_check_script`) | 1 645 passed, 5 skipped (`sshd`, `shellcheck`, Docker fehlen; läuft als root), nicht von dieser Aufgabe |
| `ruff check backend` | ohne Befund |
| `lint-imports --config .importlinter` (`PYTHONPATH=backend`) | 19 Verträge eingehalten |
| Rückweg der Migration: eigene Datenbank, 022, 053, 054, Aufrufe von `mark` und `admit`, dann `down/054_source_guard_run.sql`, danach 054 erneut | `earthx_source_mark` und Zeilen `resting` weg, `admit` wieder in der Form der 053, Eintrag 054 weg; erneutes Anwenden ohne Fehler |

Kein Skript geändert: kein `shellcheck`. Docker und PowerShell 5.1 gibt es in der Sitzung nicht.

**Nachtrag nach Ottos Befund (17.12.2026):** Ottos Lauf über `backend/tests/integration` ergab 1 672 passed und 114 Fehler beim Aufsetzen. Ursache: Zehn Testdateien (etwa `test_jobs_schema.py`, `test_stats_cache.py`, `test_overview_schema.py`) löschen die Tabellen aus `SHIPPED_TABLES` und spielen dann alle Migrationen neu ein. Die Funktionen bleiben dabei stehen, und 053 konnte die von 054 umgebaute `earthx_source_admit` nicht ersetzen. Die erste Behebung nur in `test_migrations.py` griff zu kurz. Jetzt hat die Funktion in 054 einen eigenen Namen (`earthx_source_ask`), und 054 entfernt die alte mit `IF EXISTS`. Damit ist die Änderung an `test_migrations.py` wieder zurückgenommen.

| Lauf | Ergebnis |
|---|---|
| `pytest backend/tests/integration` ganz | 1 857 passed, 13 skipped, **0 Fehler** |
| `pytest` über `backend/tests/catalog`, `test_migrations_stay_unchanged.py`, `test_guard_closed.py`, `test_source_guard_setup.py`, Plan- und Log-Tests | 4 093 passed |
| eigene Datenbank: 022, 053, 054; Tabellen löschen, 022, 053, 054 erneut; `mark`; `down/054` | erneutes Einspielen ohne Fehler; danach nur `earthx_source_admit` der 053, keine Zeilen `resting`, kein Eintrag 054 |
| `ruff check backend` | ohne Befund |
