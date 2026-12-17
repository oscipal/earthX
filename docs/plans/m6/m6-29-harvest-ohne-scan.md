# M6-29 — Harvest ohne Scan-Verdacht und Ablauf bei Abuse-Meldungen

**Stand:** 16.12.2026, **Fassung 2: fertig.** Antworten Otto (16.12.2026) in §7a: F1, F3–F11 = 1; F2 anders (zwei Aufgaben M6-30 und M6-31); F12 nennt M6-26 (Abgleich §1.5). Fassung 1 war der Bericht mit den Fragen. **Aufgabe:** M6-29, Auftrag Otto vom 16.12.2026. **Stufe C:** nur Doku, kein Code, ein Draft-PR auf einem `claude/`-Branch ([#551](https://github.com/oscipal/earthX/pull/551)).

**Anlass (Angaben Otto im Auftrag, 16.12.2026):**

- **Hetzner, Antwort an Otto:** Crawling ist erlaubt, solange die Gepflogenheiten und `robots.txt` eingehalten werden. Das Scannen fremder IPs ist verboten, wird automatisch erkannt und kann zur Sperre führen. Ein falsch eingestellter Crawler kann als Scanner gelten. Es gibt keine Garantie; wiederholte Abuse-Meldungen können einen Anbieterwechsel nötig machen.
- **Berichte von Tor-Betreibern (Dez. 2025, nicht offiziell):** Die Erkennung schlägt an bei Verbindungsversuchen zu vielen, vor allem unerreichbaren Hosts eines /24 in kurzer Zeit.
- **Hetzner, DSA-Seite:** Eine gesperrte IP bleibt gesperrt bis zur Stellungnahme an das Abuse-Team.

**Grundlage:** M6-Plan §11 (O4), `docs/betrieb.md` §10.2 (N4), §11, §13, §14; `docs/plans/m6/m6-11-ausgehende-ip.md` (§2, §7c, §9); `docs/plans/querschnitt/takt-je-adresse.md` (#529, §3, §6, §6a, §7b) mit QS-1a (auf `main`) und QS-1b (Draft [#545](https://github.com/oscipal/earthX/pull/545)); `docs/plans/m6/m6-10-harvest-server.md`; `docs/lokale-pruefung.md`; öffentliche Laufberichte `docs/harvest/laeufe/2026-12-06/`. Code gelesen [P]: `backend/earthx/gateway/` (`client.py`, `policy.py`, `coordinator.py`, `checks.py`, `resolver.py`, `slots.py`, `pacer.py`, `gdal.py`), `backend/earthx/catalog/source_hosts.py` mit Migration `022_source_host.sql`, `backend/earthx/discovery/` (`harvest.py`, `health.py`, `linkcheck.py`, `display_run.py`, `display_queue.py`, `registers.py`, `propose.py`, `raster_trial_probe.py`, `source_gateway.py`), `backend/earthx/readers/mapimage.py`, `backend/earthx/api/dependencies.py`, `backend/earthx/access/mosaic_tiles.py`, `backend/earthx/jobs/`, `backend/catalog/{hosts,linkcheck,display_rules}.yaml`, `deploy/firewall/docker-user.sh`, `deploy/harvest-cycle.sh`, `scripts/harvest-cycle.ps1`, `scripts/local-check.ps1`.

**Grenzen:** kein Code, kein Konto, keine Bestellung, keine Anfrage an eine Quelle (`adr/0002`). Seiten von Hetzner, anderen Anbietern und Rechtstexte sind aus der Sitzung nicht erreichbar; was daraus stammt, ist **nicht geprüft** markiert. Keine Adresse, kein Hostname des Servers, keine Domain, keine Mail-Adresse. Geändert sind dieser Bericht, ein Entwurf in `docs/betrieb.md` (§16) und eine Zeile im Entscheidungslog.

**Belegstufen** wie in M6-11: **M** in der Sitzung gemessen, **P** im Repo gelesen, **O** Angabe Otto im Auftrag, **S** Doku oder Vorwissen, aus der Sitzung **nicht geprüft**, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Kein Portscan, aber ein Muster, das so aussehen kann [P, A].** Die Plattform verbindet sich nur über `https` auf Port 443 (`gateway.policy.inspect_url`), immer mit Hostnamen, nie mit einer IP aus Daten. Drei Schritte des Harvest-Laufs erreichen aber **beliebige Hosts aus fremden Metadaten**: Linkprüfung (16 Hosts zugleich), Anzeige-Prüfung samt Nachprobe von A13a (32 zugleich je Teilschritt), Register (8 zugleich). Eine Grenze für **neue Hosts je Minute**, für **fehlgeschlagene Verbindungen je Minute** oder je **/24** gibt es nirgends; die Linkprüfung arbeitet die Hosts **alphabetisch** ab.
2. **Unerreichbare Hosts kosten heute bis zu drei Verbindungsversuche je Anfrage** (`MAX_ATTEMPTS = 3`, 5 s Aufbau), dann ruht der Host 5 min, danach 10, 20, 40, 60 min (`BREAKER_THRESHOLD = 3`, über Postgres für alle Schritte). Im Lauf sind das je toter Host rund 3 bis 6 Versuche, in jedem Lauf von vorn [P, A]. Nach oben gerechnet schafft die Linkprüfung rund 60 tote Hosts mit 175 fehlgeschlagenen Verbindungen je Minute, die Anzeige das Doppelte (§1.3) — genau das Muster aus den Tor-Berichten, wenn viele davon in einem /24 liegen.
3. **„Takt je Adresse“ (#529) hilft nur teilweise:** Es bündelt Hosts auf **derselben** Adresse und lässt eine Adresse nach drei Fehlern ruhen. Viele Adressen eines /24 deckt es nicht. Seit QS-1b (#545, gemergt) gruppieren Linkprüfung, Anzeige, Kandidaten und Kartenbilder nach Adresse. **M6-26** (Aufträge des `worker` an `hosts.yaml`, F12) zählt wie M6-30 neue Verbindungen; eine gemeinsame Grenze ist zu prüfen (§1.5).
4. **Messung (§3):** Block `m6-29-verbindungen` über `protokoll.txt` des letzten lokalen Harvest: je Minute Hosts, neue Hosts, Fehlversuche nach Art, Spitzenminute, Anteil unerreichbarer Hosts, höchste Last je /24. Nur Zahlen. DNS-Fehler und „Connection refused“ lassen sich aus dem heutigen Log **nicht** sicher zählen (§1.4).
5. **Vorschläge (§4):** genauere Fehlerarten im Log (V1), Schutzschalter des Laufs bei mehr als 20 fehlgeschlagenen Verbindungen in 60 s (V2), nur ein Verbindungsversuch und Ruhen für den Lauf (V3), Grenze und Ruhen je /24 (V4), höchstens 30 neue Hosts je Minute (V5), Gedächtnis über Läufe (V6), Verteilung über /24 und Laufzeit (V7), Sofortstopp und Sperre (V8). **Die Dauer des Laufs wächst nicht** (die Schritte haben feste Budgets); weniger wird die Zahl der Hosts je Lauf, nach den Startwerten höchstens 5 400 in der Linkprüfung und 1 800 in der Anzeige.
6. **Abuse-Ablauf:** Entwurf in `docs/betrieb.md` §16 mit Sofortstopp, Stellungnahme auf Englisch, Rückkehr und Vorgehen nach Wiederholung.
7. **Rückfall (§6):** fünf Optionen mit Kosten und Aufwand; Empfehlung: Linkprüfung und Anzeige bei Wiederholung wieder lokal (R1), als zweiter Schritt ein eigener Ausgang für den Harvest (R3).

## 1. Ist-Zustand im Code [P]

### 1.1 Was für alle Wege gilt

| Regel | Wert | Stelle |
|---|---|---|
| Schema und Port | nur `https`, nur 443; IP-Literale, Zugangsdaten in der URL und andere Ports werden vor jeder Auflösung abgelehnt | `gateway/policy.py` (`inspect_url`, `normalize_host`) |
| Auflösung | eine Auflösung je Anfrage, verbunden wird nur mit der ersten Adresse; private Netze gesperrt | `gateway/checks.py`, `resolver.py` |
| DNS-Fehler | `AddressRejected` vor jedem Verbindungsaufbau: **kein Paket an den Host**, keine Log-Zeile `gateway request`, zählt nicht für den Schutz | `resolver.py`, `client.py` |
| Zeitgrenzen | Aufbau 5 s, Lesen 15 s (Linkprüfung und Anzeige 20 s, `hosts.yaml` bis 60 s) | `policy.py`, Aufrufer |
| Versuche | 3 je Anfrage bei Timeout, Transportfehler und 429/502/503/504, Pausen 0,5 / 1 / 2 s (±20 %); 429 im Harvest nicht wiederholt | `client.py` (`MAX_ATTEMPTS`, `BACKOFF_S`) |
| Schutz je Host | 3 Fehlversuche in Folge (Timeout, Transport, TLS, 429, 5xx) → Pause 300 s, jede weitere doppelt, höchstens 3 600 s; ein Erfolg setzt zurück; geteilt über Postgres für alle Schritte von `discovery` und den `harvester` | `catalog/source_hosts.py`, `022_source_host.sql` |
| `host_resting` | Pause, Takt mehr als 60 s entfernt, `robots.txt` nicht lesbar oder `Crawl-delay` über 30 s: **kein Versuch** | `client.py` |
| `robots.txt` | einmal je Host und Gateway-Objekt (24 h); unerreichbar → der Host ruht für dieses Objekt | `client.py` |
| Log | eine Zeile `gateway request` je Versuch mit `gateway_host`, `gateway_status`, `gateway_error` (`timeout`, `transport`, `tls`), `gateway_duration_ms`, `gateway_kind`; Zeit = Ende des Versuchs | `client.py` (`_log`) |
| Egress auf dem Server | `DOCKER-USER` sperrt nur private Zielnetze; **keine** Grenze für Ziele, Ports oder neue Verbindungen je Minute, kein Egress-Proxy | `deploy/firewall/docker-user.sh` |

**SYN je Versuch [A, Vorgaben von Linux, nicht gemessen]:** Mit 5 s Aufbau und der ersten Wiederholung des SYN nach 1 s gehen je Versuch an einen Host, der nicht antwortet, rund 3 SYN hinaus (0, 1, 3 s); drei Versuche sind rund 9.

### 1.2 Je Weg

| Weg | Ziel-Hosts | gleichzeitig gesamt | je Host | neue Hosts je Minute | bei Timeout, refused, DNS | Wiederholung, Ruhen | Budget |
|---|---|---|---|---|---|---|---|
| **Harvest je Quelle** (`harvest.py`) | nur der Host der eigenen Quelle (8 Quellen, alle in `hosts.yaml`) | 1, Quellen nacheinander | 1–2 nach `hosts.yaml` | 0 (bekannte Hosts) | 3 Versuche im `gateway`; dann eigene Pausen 60/120/240/480 s, höchstens 60 min je Quelle | Schutz je Host | Anfragen je Quelle (5–2 500), Seiten (400) |
| **Takt** (`health.py`, `materialize.py`; im Lauf und stündlich im `harvester` ab dem ersten Deploy) | Hosts der vollen Einträge (Registry) | 1, Einträge nacheinander | nach `hosts.yaml` | 0 | 3 Versuche; Ruhe überspringt Einträge desselben Hosts | Schutz je Host | Anteil je Tag |
| **Linkprüfung** (`linkcheck.py`) | **beliebige** Hosts aus Links gelisteter Einträge, bis 200 Weiterleitungsziele, API-Hosts der Formen | **16 Hosts** (`parallel_hosts`); Runde der Formen ohne Grenze über ihre wenigen API-Hosts | 1 Verbindung, 1 s | **keine Grenze**; Hosts **alphabetisch** | `robots.txt` zuerst: unerreichbar → `host_resting` für den Lauf; sonst `unreachable`; DNS → `bad_address` | Schutz je Host | 180 min |
| **Anzeige-Prüfung** samt Nachprobe von A13a (`display_run.py`, `display_*`) | **beliebige** Hosts aus Ressourcen (WMS, WMTS, OGC API, Dateien), Legenden, Kachel-Hosts aus Capabilities | **32** je Teilschritt (Probe, Prüfung, `HEAD`, Info), Teilschritte nacheinander | Probe 1 Verbindung, 1 s; Kacheln 2 ohne Abstand | **keine Grenze**; Reihenfolge reihum nach Kategorie, nicht nach Host | `robots.txt` je Teilschritt neu (eigenes Gateway-Objekt); `unreachable`, `host_resting` | Schutz je Host | 60 min; höchstens 500 je Host |
| **Register** (`registers.py`) | Wurzeln fremder Kataloge aus Registern (STAC Index) | 8 | 1, 1 s | ≤ 25 je Lauf | `refused`, `unreachable`, `resting` | Schutz je Host | 25 Wurzeln |
| **Kandidaten** (`propose.py`) | Hosts der Dateien in STAC-Items der Quellen | 1, nacheinander | 1, 1 s, ohne `robots.txt`, `HEAD` ohne Wiederholung | ≤ 50 neue je Lauf | `HEAD` 1 Versuch | Schutz je Host | 20 bestanden, 60 geprüft |
| `raster_trial_probe` (kein Schritt des Laufs, nur von Hand) | Dateien gelisteter Einträge, ≤ 3 je Host | 8 | 1, 1 s | ≤ 200 Proben | 3 Versuche | **ohne** Postgres, also ohne Schutz je Host | 200 |
| **Kacheln, Suche** (`tiler`, `api`) | Hosts der vollen Einträge (Allowlist aus der Registry) | 2 Mosaik-Kacheln je Prozess; GDAL je Host nach `hosts.yaml`, geteilt durch 2 Instanzen | `hosts.yaml` / 2 | 0 | GDAL 2 Wiederholungen, 1 s | **kein** Schutz je Host | — |
| **Kartenbilder, Klick** (`api`, `readers/mapimage.py`) | gelistete WMS-Hosts, nur auf Anfrage eines Nutzers | 2 je Host; Klick 8 je Prozess, 1 s je Host | 2 | nach Nutzern | 3 Versuche, `robots.txt` | Schutz je Host über Postgres | — |
| **Aufträge des `worker`** (Ausschnitte, Berechnungen) | Hosts der vollen Einträge | 2 Slots | **6 je Host und Auftrag**, ohne Abstand | 0 | 3 Versuche bzw. GDAL | kein gemeinsamer Schutz (Folge aus M6-11 §9, QS-2) | — |
| **Pyramiden, Import und Konvertierung im `worker`** | volle Einträge; Vektordateien gelisteter Einträge | 1 je Host | nach `hosts.yaml` bzw. 1 | 0 bzw. nach Warteschlange | — | Takt über Postgres | — |
| Ortssuche, Objektspeicher, Sicherung, Wächter, SMTP-Relay, ACME | feste Ziele aus der Konfiguration | je 1–3 | — | 0 | eigene Wiederholungen | — | — |

**Fremde Hosts erreichen also nur die Linkprüfung, die Anzeige-Prüfung, die Register und die Kandidaten**, alle im Harvest-Lauf (lokal heute, auf dem Server ab M6-10) und alle über den Schutz je Host in Postgres. `api`, `tiler` und `worker` lesen Hosts der Registry oder auf Anfrage eines Nutzers; ihr Risiko ist gering, ihr fehlender Schutz bleibt Sache von QS-2.

### 1.3 Obergrenzen nach dem Code [A]

Nur aus Gleichzeitigkeit, Zeitgrenzen und Versuchen gerechnet, ohne die Last der Quellen; die echten Werte liefert §3.

| Fall | Linkprüfung (16) | Anzeige (32 je Teilschritt) |
|---|---|---|
| Host antwortet nicht (Timeout beim Aufbau): `robots.txt` 3 × 5 s + 0,5 + 1 s ≈ 16,5 s, dann Ruhe | ≈ 58 Hosts und 175 Fehlversuche je Minute | ≈ 116 Hosts und 350 Fehlversuche je Minute |
| Host weist ab (refused, ≈ 2 s mit Pausen) | ≈ 480 Hosts je Minute | ≈ 960 Hosts je Minute |
| Host erreichbar, ein Link (`robots.txt` + 1 Abruf, 1 s Abstand) | ≈ 300–500 neue Hosts je Minute | ähnlich, je nach Antwortzeit |

Nach der Ruhe (5 min) bekommt ein toter Host im selben Lauf beim nächsten Teilschritt oder Link einen weiteren Versuch, dann 10 min Ruhe usw. Je toter Host und Lauf sind das 3 bis rund 6 Versuche, in jedem Lauf neu, weil der Zähler die Pause von gestern längst hinter sich hat.

**Was die Berichte sagen [P]:** Der Lauf vom 06.12.2026 hatte in der Linkprüfung 6 720 Links mit `host_resting` (davon 6 409 bei einem Host) und in der Anzeige 499 Prüfungen `host_resting` und 2 `unreachable`. `host_resting` heißt ohne Versuch: Der Schutz je Host wirkt. Wie viele **verschiedene** Hosts dabei ohne Antwort blieben und wie sie über /24 verteilt sind, steht in keinem Bericht.

### 1.4 Was das Log heute nicht unterscheidet

- **Refused** steckt in `transport` zusammen mit Reset, „No route to host“ und abgebrochenen Verbindungen. Der Block trennt grob nach Dauer (unter 1 s „schnell“, vermutlich abgewiesen).
- **Timeout beim Aufbau** und **beim Lesen** heißen beide `timeout`. Der Block trennt nach Dauer: Aufbau endet nach 5 s, Lesen frühestens nach 10 s; unter 9 s zählt als Aufbau.
- **DNS-Fehler** schreiben keine Zeile (sie kommen vor dem Versuch) und erzeugen keine Verbindung. Für Hetzner unsichtbar, für die Messung auch.
- **Pausen des Schutzes** und `host_resting` ohne Versuch schreiben keine Zeile in `gateway`.

### 1.5 Abgleich mit „Takt je Adresse“ (#529) und M6-26

| Punkt | Takt je Adresse (F1–F13 = 1) | Was für M6-29 fehlt |
|---|---|---|
| Schlüssel | genaue Adresse (`addr:<adresse>`), Gruppierung nur für Hosts ohne eigene Zeile in `hosts.yaml` | Nachbarschaft: ein /24 mit vielen Adressen |
| Schutz | Unterbrecher der Adresse zählt Timeout, Transport, 429, 502–504 | nichts, das mehrere Adressen eines Netzes zusammen zählt |
| Takt | 1 s je Host und Adresse im ganzen Harvest-Lauf (F13), Anzeige plant je Adresse | Takt für **neue** Hosts und für **Fehlversuche** über alle Adressen |
| Stand | QS-1a (Mechanik) und QS-1b (#545, Aufrufer) auf `main`: `link_policy`, `display_policy`, `file_policy` und `map_image_policy` gruppieren, die Anzeige plant je Adresse | — |
| Log | nie eine Adresse, nur `gateway_wait_ms`, `gateway_address_hosts` | dieselbe Regel gilt für /24 (V4) |

*Nachtrag nach dem Merge von `main` (16.12.2026):* Mit QS-1b teilen Hosts auf derselben Adresse Plätze, Takt und Unterbrecher; tote Hosts auf **einer** Adresse ruhen damit gemeinsam nach drei Fehlern. Gleichzeitigkeit der Schritte (16, 32, 8), die alphabetische Reihenfolge der Linkprüfung und die Rechnung in §1.3 für Hosts auf **verschiedenen** Adressen bleiben unverändert [P].

Die Mechanik von #529 ist die richtige Grundlage: `gateway` kennt die Adresse vor dem Aufbau, der Koordinator teilt Schlüssel über Postgres, kein Schlüssel geht ins Log. V4 bringt daneben einen Schlüssel je /24. **M6-26 (F12, Otto 16.12.2026):** „Aufträge des `worker` (Ausschnitte, Berechnungen) an `hosts.yaml` binden“, die Folgeaufgabe aus M6-11 §9 (heute bis 6 Verbindungen je Host und Auftrag, ohne Grenze je Host und ohne Abstand, §1.2). Sie wartet auf „Takt je Adresse“ PR 1 und PR 2 (#529, #545) und muss vor dem öffentlichen Betrieb fertig sein; bisher steht sie nur in Ottos Checkliste.

| Punkt | M6-30 (V1–V4, Harvest) | M6-26 (`worker`) | gemeinsam prüfen [A] |
|---|---|---|---|
| Wer verbindet | Schritte von `discovery` (fremde Hosts aus Metadaten) | Aufträge im `worker` (Hosts der vollen Einträge) | beide gehen über dieselbe Ausgangsadresse hinaus |
| Was gezählt wird | Fehlversuche (V2), Hosts ohne Antwort je /24 (V4) | Plätze und Abstand je Host (wie `hosts.yaml`) | ein Fehlversuch im `worker` zählt heute für keinen Schutz |
| Geteilt über | Koordinator in Postgres (`run:failures`, `net:<netz>`) | soll denselben Koordinator nutzen (wie Pyramidenbau, `HostTurns`) | gleiche Schlüssel, damit Harvest und Aufträge zusammen unter einer Grenze bleiben, wenn beide zugleich laufen |
| Grenze | je Lauf | je Auftrag bzw. je Host | ob V2 und V4 auch Aufträge bremsen oder nur zählen; ein Auftrag eines Nutzers soll nicht an einem Lauf scheitern |

Die Frage nach der gemeinsamen Grenze gehört in den Plan von M6-30 (Schnittstelle des Koordinators) und wird mit M6-26 umgesetzt; sie ändert hier nichts.

## 2. Was die Angaben des Hosters für uns heißen [A]

- **„Gepflogenheiten und `robots.txt`“** erfüllt die Plattform je Host weitgehend: User-Agent mit Infoseite, `robots.txt` nach RFC 9309, 1 Verbindung und 1 s je unbekanntem Host, Reverse-DNS auf den Namen des Servers (M6-11). Ausnahme: die Kandidaten lesen Dateien ohne `robots.txt` (`propose.file_policy`, so entschieden).
- **„Falsch eingestellter Crawler“** heißt für uns die Summe über Hosts: Ein Lauf, der in einer Minute Hunderte neue Hosts und Dutzende tote Hosts eines Netzes anfasst, sieht auf Netzebene aus wie ein Scan, auch wenn jeder einzelne Host höflich behandelt wird. Genau dafür gibt es heute keine Grenze.
- **„Bis zur Stellungnahme gesperrt“** heißt: Eine Sperre trifft die eine Ausgangsadresse und damit auch die Seite für Nutzer, bis Otto antwortet. Die Reaktionszeit ist Teil des Betriebs (§5).

## 3. Messung: `m6-29-verbindungen`

**Wozu:** Zahlen für die Grenzen in §4, aus dem Protokoll eines echten Laufs. Einmal **jetzt** nach dem nächsten lokalen Harvest (Ausgangswert), später nach dem Bau der Vorschläge.

**Was er tut:**

- Er liest nur `protokoll.txt` des jüngsten Laufs in `earthx-ausgaben` (Ordnername `JJJJ-MM-TT_HHMM`), schreibgeschützt eingehängt, mit dem Image des Dienstes `harvest` über `docker compose run --rm --no-deps`. Er startet keinen Dienst, schreibt nichts in die Datenbank und nichts ins Repo.
- Er wertet die Zeilen `gateway request` aus: Beginn (Ende minus Dauer), Host, Art des Ergebnisses (`antwort`; `timeout_aufbau` unter 9 s, `timeout_lesen`; `transport_schnell` unter 1 s, `transport_langsam`; `tls`), Art des Abrufs (`gateway_kind`). Ein Host „ohne Antwort“ hatte im Lauf keinen Versuch, bei dem eine Verbindung zustande kam (keine HTTP-Antwort, kein Timeout beim Lesen, kein TLS-Fehler).
- **/24 (F11 = 1):** Die Hostnamen löst er im Container über den System-Resolver auf (`socket.getaddrinfo`, kein Code der Plattform), je Host einmal, 16 zugleich, und nimmt die erste IPv4-Adresse. Keine HTTP-Anfrage. Adressen und Netze bleiben im Speicher des Containers. Einschränkung [A]: aufgelöst nach dem Lauf; ein toter Host löst oft nicht mehr auf und zählt dann zu „nicht auflösbar“.
- **Nicht im Protokoll:** DNS-Fehler (§1.4), Kacheln und Klicks aus dem Browser, Aufträge des `worker`.
- **Nachtrag M6-30 (V1, Otto 17.12.2026):** Ab M6-30 schreibt `gateway` die Fehlerarten getrennt (`connect_timeout`, `read_timeout`, `refused`, `unreachable`, `tls`, `transport` erst nach dem Aufbau) und DNS-Fehler als eigene Zeile (`dns`). Der Block liest beide Schreibweisen: Findet er eine der neuen Arten im Protokoll, nimmt er sie statt der Trennung nach Dauer (`abgewiesen`, `kein_weg`; `transport` heißt dann `abbruch` und zählt als Antwort) und zählt die DNS-Zeilen getrennt; sonst rechnet er wie bisher. Die Grenzen von M6-30 rechnet `m6-30-grenzen` (`docs/plans/m6/m6-30-harvest-ohne-scan-muster.md` §6) nach.

**Ausgabe** (zum Weitergeben, nur Zahlen, kein Host, keine Adresse, kein Netz):

- `verbindungen.txt`: Versuche, Dauer, Hosts, Hosts ohne Antwort und ihr Anteil; Versuche je Art; Fehlversuche je Art des Abrufs; höchste Gleichzeitigkeit (Versuche, Hosts); Spitzenminute für verschiedene Hosts, neue Hosts, neue Hosts ohne Antwort und Fehlversuche (auch 60 s gleitend); Minuten über 30 neuen Hosts und über 20 Fehlversuchen; Zahl der /24, höchstens neue Hosts eines /24 in 60 s und 10 min, dasselbe für Hosts ohne Antwort, Netze mit mindestens 3 Hosts ohne Antwort in 10 min.
- `verbindungen.json`: dieselben Zahlen.
- `minuten.csv`: je Minute (UTC) Hosts, neue Hosts, neue ohne Antwort, Versuche und Versuche je Art.

Aufruf (Nummer dieses PR):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 551 -Name m6-29-verbindungen
```

<!-- local-check:m6-29-verbindungen -->
```powershell
# M6-29: Verbindungen des letzten Harvest-Laufs je Minute, nur aus seinem protokoll.txt. Liest nur, gibt nur Zahlen aus.
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$root = Split-Path -Parent $out
$runs = @(Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}_\d{4}$' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'protokoll.txt')) } | Sort-Object Name)
if ($runs.Count -eq 0) { throw 'Kein Harvest-Lauf mit protokoll.txt in earthx-ausgaben gefunden' }
$run = $runs[$runs.Count - 1]
Write-Host ('Lauf: ' + $run.Name + '; Hostnamen werden im Container ueber den System-Resolver aufgeloest ...')
foreach ($name in @('verbindungen.txt', 'verbindungen.json', 'minuten.csv', 'verbindungen.py')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$py = @'
import collections, csv, ipaddress, json, socket, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

# Ein Versuch je Zeile gateway request; Logzeit = Ende des Versuchs. Ohne Antwort bis M6-30: gateway_error timeout,
# transport, tls (nach Dauer getrennt). Ab M6-30 (V1): connect_timeout, read_timeout, refused, unreachable, tls,
# transport (Abbruch nach dem Aufbau); dns als eigene Zeile ohne Verbindung.
CONNECT_S = 9.0  # Verbindungsaufbau endet nach 5 s; Lesen nach mindestens 10 s
FAST_S = 1.0
NEW = {'connect_timeout': 'timeout_aufbau', 'read_timeout': 'timeout_lesen', 'refused': 'abgewiesen',
       'unreachable': 'kein_weg'}
lines = []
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
        lines.append((d, end, took))
new_kinds = any(d.get('gateway_error') in NEW or d.get('gateway_error') == 'dns' for d, _, _ in lines)
dns_hosts = collections.Counter()
rows = []
for d, end, took in lines:
    error = d.get('gateway_error')
    if error == 'dns':
        dns_hosts[d['gateway_host']] += 1
        continue
    if error is None and d.get('gateway_status') is not None:
        cls = 'antwort'
    elif error in NEW:
        cls = NEW[error]
    elif error == 'timeout':
        cls = 'timeout_aufbau' if took < CONNECT_S else 'timeout_lesen'
    elif error == 'transport' and new_kinds:
        cls = 'abbruch'
    elif error == 'transport':
        cls = 'transport_schnell' if took < FAST_S else 'transport_langsam'
    elif error == 'tls':
        cls = 'tls'
    else:
        cls = 'sonst'
    rows.append((d['gateway_host'], end - took, end, cls, d.get('gateway_kind') or '-'))
if not rows:
    print('FEHLER keine Zeile gateway request im Protokoll')
    sys.exit(2)
rows.sort(key=lambda r: r[1])
FAILED = ('timeout_aufbau', 'abgewiesen', 'kein_weg', 'transport_schnell', 'transport_langsam')
CLASSES = ('antwort', 'timeout_aufbau', 'timeout_lesen', 'abgewiesen', 'kein_weg', 'abbruch', 'transport_schnell',
           'transport_langsam', 'tls', 'sonst')

first_seen = {}
answered = set()
for host, start, _, cls, _ in rows:
    first_seen.setdefault(host, start)
    if cls in ('antwort', 'timeout_lesen', 'tls', 'abbruch'):
        answered.add(host)
hosts = sorted(first_seen)
unreachable = {h for h in hosts if h not in answered}

def minute(t):
    return int(t // 60)

per_min = collections.defaultdict(lambda: {'hosts': set(), 'neu': 0, 'neu_unerreichbar': 0, 'versuche': 0,
                                           **{c: 0 for c in CLASSES}})
for host, start, _, cls, _ in rows:
    m = per_min[minute(start)]
    m['hosts'].add(host)
    m['versuche'] += 1
    m[cls] += 1
for host, t in first_seen.items():
    per_min[minute(t)]['neu'] += 1
    if host in unreachable:
        per_min[minute(t)]['neu_unerreichbar'] += 1

def sliding(times, width):
    times = sorted(times)
    j = best = 0
    for i, t in enumerate(times):
        while times[j] <= t - width:
            j += 1
        best = max(best, i - j + 1)
    return best

def distinct_sliding(events, width):
    """Hoechste Zahl verschiedener Schluessel in einem Fenster von width Sekunden; events = (zeit, schluessel)."""
    events = sorted(events)
    counts = collections.Counter()
    j = best = 0
    for i, (t, key) in enumerate(events):
        counts[key] += 1
        while events[j][0] <= t - width:
            counts[events[j][1]] -= 1
            if not counts[events[j][1]]:
                del counts[events[j][1]]
            j += 1
        best = max(best, len(counts))
    return best

now = most = 0
for _, step in sorted([(r[1], 1) for r in rows] + [(r[2], -1) for r in rows]):
    now += step
    most = max(most, now)
inflight = collections.Counter()
hosts_at_once = 0
for _, step, host in sorted([(r[1], 1, r[0]) for r in rows] + [(r[2], -1, r[0]) for r in rows]):
    inflight[host] += step
    if not inflight[host]:
        del inflight[host]
    hosts_at_once = max(hosts_at_once, len(inflight))

failed_times = [r[1] for r in rows if r[3] in FAILED]
mins = sorted(per_min)
def value(m, field):
    return len(m['hosts']) if field == 'hosts' else m[field]
def failed_of(m):
    return sum(m[c] for c in FAILED)

# /24: nur IPv4, aufgeloest nach dem Lauf ueber den System-Resolver des Containers (F11), kein Code der Plattform;
# keine Adresse verlaesst den Container.
def net24(host):
    try:
        for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
            address = info[4][0]
            ip = ipaddress.ip_address(address)
            if ip.version == 4:
                return str(ipaddress.ip_network(address + '/24', strict=False))
        return 'v6'
    except (UnicodeError, ValueError, OSError):
        return None
with ThreadPoolExecutor(16) as pool:
    net = dict(zip(hosts, pool.map(net24, hosts)))
nets = collections.defaultdict(set)
for h in hosts:
    if net[h] not in (None, 'v6'):
        nets[net[h]].add(h)
def per_net(selected, width):
    best = 0
    for key, members in nets.items():
        events = [(first_seen[h], h) for h in members if h in selected]
        if events:
            best = max(best, distinct_sliding(events, width))
    return best
nets_3_unreachable_10min = sum(
    1 for members in nets.values()
    if distinct_sliding([(first_seen[h], h) for h in members if h in unreachable], 600) >= 3
)

errors = collections.Counter(r[3] for r in rows)
kinds = collections.Counter(r[4] for r in rows if r[3] in FAILED)
p_hosts = max(per_min.values(), key=lambda m: len(m['hosts']))
p_new = max(per_min.values(), key=lambda m: m['neu'])
p_fail = max(per_min.values(), key=failed_of)
duration = (rows[-1][2] - rows[0][1]) / 60.0
result = {
    'versuche': len(rows), 'dauer_min': round(duration, 1), 'hosts': len(hosts),
    'unerreichbar': len(unreachable), 'anteil_unerreichbar': round(len(unreachable) / len(hosts), 4),
    'versuche_je_art': {c: errors.get(c, 0) for c in CLASSES},
    'fehlgeschlagen_je_schritt_art': dict(kinds.most_common()),
    'gleichzeitig_versuche': most, 'gleichzeitig_hosts': hosts_at_once,
    'spitze_hosts_minute': value(p_hosts, 'hosts'), 'spitze_neue_hosts_minute': value(p_new, 'neu'),
    'spitze_fehlgeschlagen_minute': failed_of(p_fail),
    'spitze_fehlgeschlagen_60s': sliding(failed_times, 60) if failed_times else 0,
    'spitze_neue_unerreichbar_minute': max(m['neu_unerreichbar'] for m in per_min.values()),
    'minuten_ueber_30_neue_hosts': sum(1 for m in per_min.values() if m['neu'] > 30),
    'minuten_ueber_20_fehlgeschlagen': sum(1 for m in per_min.values() if failed_of(m) > 20),
    'netze24': len(nets), 'hosts_ohne_aufloesung': sum(1 for h in hosts if net[h] is None),
    'hosts_nur_ipv6': sum(1 for h in hosts if net[h] == 'v6'),
    'spitze_hosts_je_netz24_60s': per_net(set(hosts), 60), 'spitze_hosts_je_netz24_10min': per_net(set(hosts), 600),
    'spitze_unerreichbar_je_netz24_60s': per_net(unreachable, 60),
    'spitze_unerreichbar_je_netz24_10min': per_net(unreachable, 600),
    'netze24_mit_3_unerreichbaren_in_10min': nets_3_unreachable_10min,
    'dns_zeilen': sum(dns_hosts.values()), 'dns_hosts': len(dns_hosts),
}
text = [
    'Versuche (Zeilen gateway request): %d ueber %.1f min; Hosts %d, davon ohne jede Antwort %d (Anteil %.1f %%)' % (
        result['versuche'], duration, result['hosts'], result['unerreichbar'], 100 * result['anteil_unerreichbar']),
    'Versuche je Art: ' + ', '.join('%s %d' % (c, result['versuche_je_art'][c]) for c in CLASSES),
    'Fehlgeschlagene Verbindungen je Art des Abrufs: ' + (', '.join('%s %d' % kv for kv in kinds.most_common()) or 'keine'),
    ('DNS-Fehler: %d Zeilen, %d Hosts (ohne Verbindung, nicht in den Versuchen)' % (
        sum(dns_hosts.values()), len(dns_hosts)) if new_kinds else
     'DNS-Fehler: nicht im Protokoll (gateway schreibt vor M6-30 vor dem Verbindungsaufbau keine Zeile)'),
    'Gleichzeitig hoechstens: %d Versuche, %d Hosts' % (most, hosts_at_once),
    'Spitzenminute verschiedene Hosts: %d' % value(p_hosts, 'hosts'),
    'Spitzenminute neue Hosts: %d; neue Hosts ohne Antwort: %d' % (
        value(p_new, 'neu'), result['spitze_neue_unerreichbar_minute']),
    'Spitzenminute fehlgeschlagene Verbindungen (timeout_aufbau, abgewiesen, kein_weg; vor M6-30 transport): %d; 60 s gleitend: %d' % (
        failed_of(p_fail), result['spitze_fehlgeschlagen_60s']),
    'Minuten mit mehr als 30 neuen Hosts: %d; mit mehr als 20 fehlgeschlagenen Verbindungen: %d' % (
        result['minuten_ueber_30_neue_hosts'], result['minuten_ueber_20_fehlgeschlagen']),
    'Netze /24 (IPv4, nach dem Lauf aufgeloest): %d; Hosts nicht aufloesbar %d, nur IPv6 %d' % (
        len(nets), result['hosts_ohne_aufloesung'], result['hosts_nur_ipv6']),
    'Hoechstens neue Hosts eines /24: in 60 s %d, in 10 min %d' % (
        result['spitze_hosts_je_netz24_60s'], result['spitze_hosts_je_netz24_10min']),
    'Hoechstens neue Hosts ohne Antwort eines /24: in 60 s %d, in 10 min %d; Netze mit mindestens 3 davon in 10 min: %d' % (
        result['spitze_unerreichbar_je_netz24_60s'], result['spitze_unerreichbar_je_netz24_10min'],
        nets_3_unreachable_10min),
]
with open('/aus/verbindungen.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(text) + '\n')
with open('/aus/verbindungen.json', 'w', encoding='utf-8') as f:
    json.dump(result, f, indent=1)
with open('/aus/minuten.csv', 'w', encoding='utf-8', newline='') as f:
    w = csv.writer(f, delimiter=';')
    w.writerow(['minute_utc', 'hosts', 'neue_hosts', 'neue_ohne_antwort', 'versuche', *CLASSES])
    for k in mins:
        m = per_min[k]
        stamp = datetime.fromtimestamp(k * 60, tz=timezone.utc).strftime('%Y-%m-%d %H:%M')
        w.writerow([stamp, len(m['hosts']), m['neu'], m['neu_unerreichbar'], m['versuche'], *(m[c] for c in CLASSES)])
print('\n'.join(text))
'@
[System.IO.File]::WriteAllText((Join-Path $out 'verbindungen.py'), $py, $utf8)
$lauf = $run.FullName + ':/lauf:ro'
$aus = $out + ':/aus'
docker compose --profile harvest run --rm --no-deps -T --entrypoint python -v $lauf -v $aus harvest /aus/verbindungen.py 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
if ($code -ne 0) { throw "Auswertung endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath (Join-Path $out 'verbindungen.txt'))) { throw 'verbindungen.txt fehlt' }
```
<!-- /local-check -->

**Erwartet:** Exit-Code 0, `verbindungen.txt` mit 12 Zeilen; Werte nur Zahlen. Läuft nicht während eines Harvest (das Skript prüft `lauf.lock`). Aufbau wie `takt-adresse-zaehlung` (#529 §6); weil die Auswertung nach F11 nichts aus `earthx` importiert, braucht sie kein `PYTHONPATH`. Die Auswertung lief in der Sitzung gegen ein synthetisches Protokoll mit 400 Zeilen und einem Ersatz für `socket.getaddrinfo` ohne Netz [M]: Exit 0, Zahlen wie erwartet, kein Host, keine Adresse in den drei Dateien. Echtes Image, Docker und PowerShell 5.1 waren in der Sitzung nicht da.

**Wie ich die Zahlen lese [A]:** Kritisch für die Erkennung nach den Tor-Berichten sind die letzten zwei Zeilen (Hosts ohne Antwort je /24) und die Spitzen der Fehlversuche. Liegen sie im Ausgangswert unter den Startwerten von V2 und V4, sind die Grenzen nur Schutz für den Ausreißer; liegen sie darüber, bremsen sie den Lauf heute schon spürbar, und die Startwerte sind mit F3 neu zu wählen.

## 4. Vorschläge mit Zahlen [A]

Alle Werte sind **Startwerte**, bis die Messung (§3) vorliegt. „Neu“ heißt: erster Versuch an einen Host in diesem Lauf. „Fehlversuch“ heißt: keine Verbindung zustande gekommen (Timeout beim Aufbau, refused, kein Weg). Geteilt wird über den Koordinator in Postgres wie bei #529, nie mit Adresse oder Netz im Log.

| # | Vorschlag | Zahl | Wirkung | Ort, Aufwand |
|---|---|---|---|---|
| **V1** | Fehlerarten im Log trennen: `connect_timeout`, `read_timeout`, `refused`, `unreachable`, `reset`, `tls`; DNS-Fehler als Zeile `gateway_error = dns` ohne Verbindung | — | Messung und Schutzschalter können zählen, was zählt | `gateway/client.py`, Tests; klein |
| **V2** | **Schutzschalter des Laufs:** zählt Fehlversuche aller Schritte von `discovery`; mehr als **20 in 60 s** → keine neue Verbindung zu einem neuen Host für **10 min** (laufende Abrufe bekannter Hosts gehen weiter); beim **dritten** Auslösen im Lauf beginnen Linkprüfung, Anzeige, Register und Kandidaten keinen fremden Host mehr; Zeile im Bericht des Laufs | 20 / 60 s; 10 min; 3 | höchstens rund 20 + 32 Fehlversuche in einer Minute statt bis 350 | Koordinator (neuer Schlüssel `run:failures`), `source_gateway`; mittel |
| **V3** | **Früher ruhen:** In den Politiken von `discovery` wird ein Fehlversuch beim Aufbau nicht wiederholt (1 statt 3 Versuche), und der Host ruht sofort **bis zum Ende des Laufs** (statt 5 min, doppelt) | 1 Versuch | je toter Host und Lauf 1 Versuch statt 3–6, rund 3 SYN statt 9–18 | `policy.py` (Schalter), `client.py`, `source_hosts`; klein bis mittel |
| **V4** | **/24:** `gateway` kennt die Adresse vor dem Aufbau; Schlüssel `net:<netz>` daneben wie `addr:`. Höchstens **6 neue Hosts je /24 in 60 s**; nach **3 Hosts ohne Antwort in 10 min** ruht das /24 für neue Hosts **60 min** | 6 / 60 s; 3 / 10 min; 60 min | trifft genau das Muster der Tor-Berichte | `gateway`, Koordinator, Tests; mittel |
| **V5** | **Neue Hosts je Minute** über alle Schritte des Laufs: höchstens **30** | 30 / min | höchstens 1 800 neue Hosts je Stunde | Koordinator (`run:new-hosts`), Aufrufer; mittel |
| **V6** | **Gedächtnis über Läufe:** ein Host, der im ganzen Lauf keine Verbindung bekam, wird **7 Tage** nicht versucht, dann ein Versuch (`robots.txt`); bleibt er tot, 14, dann 28 Tage | 7 / 14 / 28 Tage | tote Hosts treffen wir rund einmal je Woche statt täglich | `earthx_source_host` (Pause ohne neue Tabelle), Aufrufer werten `host_resting` wie heute; klein |
| **V7** | **Verteilung:** Linkprüfung und Anzeige ordnen die Hosts reihum über /24 statt alphabetisch bzw. nur nach Kategorie; neue Hosts gleichmäßig über das Budget (Takt = Hosts ÷ 0,8 × Budget, höchstens V5) | — | keine Häufung eines Netzes am Anfang des Schritts | `linkcheck.py`, `display_queue.py` (Auflösung je Lauf aus QS-1b); mittel |
| **V8** | **Sofortstopp und Sperre** (Folge aus M6-11 §9): (a) Schalter auf dem Server, den `harvest-cycle.sh` vor jedem Schritt und `source_gateway` vor jeder Verbindung prüft; (b) Sperrliste je Host im Repo und je Netz nur auf dem Server, umgesetzt in `DOCKER-USER` (`REJECT`, für alle Container) | — | Stopp in Sekunden statt per Hand; ein gemeldetes Netz bleibt sicher zu | `deploy/`, `source_gateway`, Firewall-Test; mittel |

**Reihenfolge [A]:** V1 → V2 → V3 → V4 → V8 **vor dem ersten Harvest vom Server**; V5, V6, V7 danach. *Nachtrag F2 (Otto, 16.12.2026):* M6-30 (PR 1 V1 + V2, PR 2 V3 + V4) und M6-31 (V8); V5–V7 nach der Messung neu bewerten (§7a). V3 allein macht tote Hosts billiger und damit **schneller** (5 s statt 16,5 s je Host); ohne V2 und V4 stiegen die Fehlversuche je Minute. Deshalb nie V3 ohne V2.

### 4.1 Wirkung auf die Dauer des täglichen Harvest [A]

Die Schritte mit fremden Hosts haben feste Zeitbudgets (Linkprüfung 180 min, Anzeige 60 min, Register und Kandidaten mit Mengen). **Die Dauer des Laufs wächst durch V2–V7 nicht über diese Budgets hinaus;** was sich ändert, ist, wie viel ein Lauf schafft. Was liegen bleibt, bleibt fällig und kommt am nächsten Tag.

| Hosts mit erstem Versuch im Schritt | Linkprüfung mit V5 (30 / min) | Anzeige mit V5 (30 / min) |
|---|---|---|
| 500 | ≥ 17 min für neue Hosts, im Budget | ≥ 17 min, im Budget |
| 1 000 | ≥ 33 min, im Budget | ≥ 33 min, im Budget |
| 2 000 | ≥ 67 min, im Budget | ≥ 67 min: **rund 200 Hosts** gehen auf den nächsten Lauf |
| 4 000 | ≥ 133 min, im Budget, wenn die großen Hosts parallel laufen | **rund 2 200** auf den nächsten Lauf |

- **Große Hosts** (heute bis 7 808 Links bei 1 s, rund 2,2 h) bremst keiner der Vorschläge: Sie sind nach dem ersten Versuch nicht mehr „neu“.
- **V2** kostet je Auslösen 10 min; bei 3 Auslösungen endet der Schritt für fremde Hosts. Wie oft das passiert, zeigt die Spalte „Minuten mit mehr als 20 Fehlversuchen“ der Messung.
- **V4** bremst nur Netze mit vielen Hosts (etwa kommunale Rechenzentren): 6 neue Hosts je Minute sind 360 je Stunde und Netz.
- **V3 und V6** sparen Zeit: Ein toter Host kostet heute bis 16,5 s eines der 16 bzw. 32 Plätze, mit V3 5 s, mit V6 meist gar nichts.

**Ergebnis:** Dauer des Laufs gleich (Budgets), weniger neue Hosts je Lauf, wenn die Messung mehr als rund 5 400 (Linkprüfung) bzw. 1 800 (Anzeige) zeigt. Die Messung entscheidet, ob V5 mit 30 passt (F3).

## 5. Abuse-Ablauf

Der Entwurf steht in `docs/betrieb.md` §16 (Englisch für die Stellungnahme, sonst Deutsch). Kernpunkte:

| Punkt | Entwurf | Beleg |
|---|---|---|
| Eingang | Mail des Hosters an die Kontakt-Adresse des Kontos (Otto); Ticket- oder Abuse-Nummer im Betreff | S, **nicht geprüft** |
| Frist | steht in der Mail; Ziel: Stellungnahme am selben Tag, spätestens 24 h | Frist **nicht geprüft** |
| Sperre | bleibt bis zur Stellungnahme (DSA-Seite) | O |
| Handy | Regel in Ottos Mail-App für Mails des Hosters mit eigenem Ton (F6) | A |
| Sofortstopp | Unit und Timer des Harvest stoppen, laufende Container stoppen, Takt des `harvester` anhalten; Netz des Ziels sperren (heute Notbehelf mit einer Regel in `DOCKER-USER`, F5) | P |
| Stellungnahme | Vorlage auf Englisch: was die Plattform ist, nur HTTPS auf 443 zu Hostnamen aus offenen Katalogen, User-Agent, `/about/crawler`, `robots.txt`, Grenzen, Ursache, Maßnahmen, Kontakt | A |
| Wieder an | erst nach Maßnahme gegen die Ursache, erster Lauf von Hand und beobachtet | A |
| Wiederholung | zweite Meldung in 90 Tagen: Harvest vom Server aus bleibt aus, Rückfall R1, bis V2–V4 gebaut sind; dritte: R3 oder R4 (F8) | A |

## 6. Rückfall: Optionen [S, A]

Preise und Bedingungen der Anbieter sind aus der Sitzung **nicht geprüft**; Werte mit [P] stehen schon im Repo. Keine Konten, keine Bestellungen.

| # | Option | Kosten im Monat | Aufwand | Was sie löst | Was nicht |
|---|---|---|---|---|---|
| **R1** | Linkprüfung, Anzeige, Register und Kandidaten wieder lokal bei Otto (heutiger Doppelklick); vom Server nur Harvest der eigenen Quellen und Takt (wenige bekannte Hosts) | 0 | klein: Schritte in `harvest-cycle.sh` per Einstellung aus, Ergebnisse kommen über Ottos PR | Server-IP sieht nur noch bekannte Hosts | täglicher Lauf hängt an Ottos Rechner; Risiko liegt beim Anschluss zu Hause (Regeln des Providers **nicht geprüft**) |
| **R2** | Zweite IPv4 am Server nur für den Harvest (SNAT des Netzes der Harvest-Container) | ≈ 1,70 € [P, Preis der IPv4 im Konfigurator]; Zusatz-IP beim dedizierten Server mit Begründung [S, **nicht geprüft**] | klein bis mittel: eigenes Docker-Netz, Regel in der Firewall, Test; widerspricht `docs/betrieb.md` §11 („keine zweite Adresse“, neue Entscheidung) | Sperre einer IP trifft nur den Harvest, nicht die Seite | gleiches Konto, gleiche Regeln; ob Hetzner nur die IP oder den Server sperrt, **nicht geprüft** |
| **R3** | Eigener Ausgang: kleine Cloud-VM als Egress-Proxy für alle Abrufe von `discovery` (KLAERUNGEN B8 Teil 2 sieht einen Egress-Proxy ohnehin vor), beim selben oder einem anderen Anbieter | kleine VM ≈ 4–6 € [S, **nicht geprüft**]; Traffic gering | mittel bis groß: Proxy-Unterstützung in `gateway` (Allowlist bleibt dort), VM mit Härtung, WireGuard, Überwachung; 2–3 PRs | Sperre trifft nur die VM; neue VM in Minuten | beim selben Anbieter gleiches Konto; Wiederholung kann das Konto treffen |
| **R4** | Wie R3, aber bei einem Anbieter, der Crawling ausdrücklich erlaubt (AUP nennt Crawler) | je nach Anbieter; große Cloud-Anbieter mit Abrechnung je GB [S, **nicht geprüft**] | wie R3, plus Konto, Zahlungsweg, AVV prüfen | trennt Konto und Risiko vom Server | welcher Anbieter das schriftlich zusagt, **nicht geprüft**; Recherche nötig (F9) |
| **R5** | Ganze Plattform zu einem anderen Anbieter | Server wie heute [P, `adr/0042`] plus Umzug | groß: M6-05 bis M6-10 neu, Go-Live wiederholen | nur nötig, wenn Hetzner kündigt | löst das Muster nicht; ohne V2–V4 gleiches Risiko beim nächsten |

**Empfehlung [A]:** V2–V4 vor dem ersten Harvest vom Server; R1 als dokumentierter Rückfall (kostet nichts, ist heute schon der Weg); R3 erst nach einer zweiten Meldung prüfen; R2 nur mit eigener Entscheidung, weil es die Regel aus M6-11 aufhebt.

## 7. Fragen an Otto

**F1 — Gilt die Antwort des Hosters als N4 (Go-Live, `docs/betrieb.md` §10.2) erfüllt?**
1. Ja, unter der Bedingung, dass V1–V4 und V8 vor dem ersten Deploy mit Takt und Harvest gebaut sind; N4 und O4 bekommen einen Nachtrag **(Empfehlung)**
2. Ja, sofort; die Vorschläge kommen nach dem Go-Live
3. Nein: vom Server nur Harvest der eigenen Quellen (R1 auf Dauer)

**F2 — Welche Vorschläge werden gebaut, als welche Aufgabe?**
1. Eine Aufgabe Stufe B mit drei PRs: PR 1 V1 + V2, PR 2 V3 + V4, PR 3 V8; danach V5–V7 als zweite Aufgabe **(Empfehlung)**
2. Alles in einer Aufgabe, vier PRs
3. Erst messen (§3), dann entscheiden

**F3 — Startwerte?**
1. Wie §4 (20 Fehlversuche / 60 s, 10 min Pause, 3 Auslösungen; 6 neue Hosts je /24 in 60 s, 3 ohne Antwort in 10 min, 60 min Ruhe; 30 neue Hosts / min), nach der Messung angepasst **(Empfehlung)**
2. Halbe Werte (strenger) bis zur zweiten Messung
3. Werte erst nach der Messung festlegen

**F4 — Gedächtnis über Läufe (V6)?**
1. 7 / 14 / 28 Tage, dann ein Versuch **(Empfehlung)**
2. Nur im Lauf (V3), kein Gedächtnis
3. 1 Tag

**F5 — Notbehelf für ein gemeldetes Netz, bis V8 gebaut ist?**
1. Eine Regel `REJECT` für das Netz am Anfang von `DOCKER-USER` von Hand, steht in §16; verschwindet beim Neustart der Firewall, Otto trägt sie dann neu ein **(Empfehlung)**
2. Nur Harvest aus, keine Regel
3. Regel dauerhaft über eine Datei auf dem Server (gehört zu V8)

**F6 — Benachrichtigung aufs Handy?**
1. Regel in Ottos Mail-App: Mails des Hosters (Absender oder Betreff „Abuse“) mit eigenem Ton, auch nachts **(Empfehlung)**
2. Weiterleitung der Mails an einen Dienst, der nach ntfy schickt (neuer Dienst, Daten der Meldung gehen dorthin; **nicht geprüft**)
3. Keine eigene Benachrichtigung

**F7 — Vorlage der Stellungnahme?**
1. Vorlage auf Englisch im Handbuch mit Platzhaltern (§16) **(Empfehlung)**
2. Nur Stichpunkte; Otto schreibt frei

**F8 — Vorgehen nach Wiederholung?**
1. Zweite Meldung in 90 Tagen: Harvest fremder Hosts vom Server aus, R1, bis V2–V4 gebaut und gemessen sind; dritte Meldung: R3 oder R4 **(Empfehlung)**
2. Schon nach der ersten Meldung R1 bis V2–V4
3. Nach der zweiten Meldung R5 prüfen

**F9 — Rückfall vorbereiten?**
1. R1 nur dokumentieren (Einstellung in `harvest-cycle.sh` mit PR 3); R3/R4 als Recherche (Stufe C) erst nach einer zweiten Meldung **(Empfehlung)**
2. R4 jetzt recherchieren (Anbieter mit ausdrücklicher Crawler-Erlaubnis)
3. R2 jetzt entscheiden

**F10 — Abuse-Vorgang im Repo?**
1. Nur eine Zeile im Entscheidungslog (Datum, Art der Ursache, Maßnahme), kein Ziel, keine IP, kein Hostname, kein Wortlaut; die Mail bleibt im Postfach mit der Frist aus §11 **(Empfehlung)**
2. Nichts im Repo
3. Eigene Datei je Vorgang (bereinigt)

**F11 — /24 im Messblock auflösen?**
1. Ja, wie F9 aus #529: nur DNS, nur im Container, nur Zahlen in der Ausgabe **(Empfehlung)**
2. Ohne Auflösung; die /24-Zeilen fallen weg

**F12 — Was ist M6-26?** Die Aufgabe steht in keinem Dokument und keinem PR.
1. Otto nennt Plan oder Chat-Stand; der Abgleich kommt als Nachtrag in diesen Plan **(Empfehlung)**
2. M6-26 ist noch nicht angelegt; Abgleich entfällt

## 7a. Antworten Otto (16.12.2026)

- **F1 = 1:** N4 gilt als erfüllt, wenn V1–V4 (M6-30) und V8 (M6-31) vor dem ersten Deploy mit Takt und Harvest gebaut sind. Nachträge zu N4 (`docs/betrieb.md` §10.2) und O4 (M6-Plan §11) kommen mit M6-30.
- **F2, anders:** zwei Aufgaben statt einer mit drei PRs (Regel: höchstens zwei PRs je Aufgabe).
  - **M6-30 „Harvest ohne Scan-Muster“**, Stufe B: PR 1 V1 + V2, PR 2 V3 + V4.
  - **M6-31 „Sofortstopp und Sperre eines Hosts/Netzes“**, Stufe B, 1 PR: V8.
  - V5–V7 werden nach der Messung neu bewertet.
- **F3 = 1:** Startwerte wie §4. Das Ergebnis von `m6-29-verbindungen` passt sie in M6-30 an, nicht in diesem PR.
- **F4 = 1:** 7 / 14 / 28 Tage (V6, gehört zu V5–V7 und wird mit ihnen neu bewertet).
- **F5 = 1:** Notbehelf `REJECT` von Hand in `DOCKER-USER` (`docs/betrieb.md` §16), bis M6-31 gebaut ist.
  *Nachtrag (M6-31, [#555](https://github.com/oscipal/earthX/pull/555)):* V8 ist gebaut; `docs/betrieb.md` §16 nimmt statt des Notbehelfs `earthx-harvest stop` und `earthx-block add`.
- **F6 = 1:** Regel in Ottos Mail-App.
- **F7 = 1:** Vorlage auf Englisch im Handbuch (§16).
- **F8 = 1:** Zweite Meldung in 90 Tagen: R1, bis V2–V4 gebaut und gemessen sind; dritte: R3 oder R4.
- **F9 = 1:** R1 nur dokumentieren; R3/R4 recherchieren erst nach einer zweiten Meldung.
- **F10 = 1:** Nur eine Zeile im Entscheidungslog, ohne Ziel, IP, Hostname und Wortlaut.
- **F11 = 1, mit Bedingung:** Aufgelöst wird nur im lokalen Messblock über den System-Resolver, nie im Code der Plattform; Ausgabe nur Zahlen. Umgesetzt: Der Block ruft `socket.getaddrinfo` direkt auf und importiert nichts aus `earthx` (§3, Test in §9). V4 löst nichts zusätzlich auf: `gateway` nimmt die Adresse, mit der es ohnehin verbindet; das hält M6-30 fest.
- **F12:** M6-26 = Aufträge des `worker` an `hosts.yaml`; Abgleich in §1.5.
- **Messung:** `m6-29-verbindungen` läuft nach Ottos nächstem lokalen Harvest; das Ergebnis geht in M6-30.

## 8. Im Chat prüfen (nicht aus der Sitzung erreichbar)

- Wortlaut der Abuse-Regeln von Hetzner (AGB, „System Policies“) und der DSA-Seite; ob eine Sperre die IP oder den ganzen Server trifft; welche Frist die Meldungen nennen; ob Meldungen auch in Robot erscheinen.
- Ob eine zweite IPv4 am dedizierten Server ohne weitere Begründung zu haben ist und was sie kostet (R2).
- Anbieter mit ausdrücklicher Erlaubnis für Crawler in ihren Regeln (R4); Preis einer kleinen VM (R3).
- Regeln von Ottos Anschluss zu Hause für Crawling (R1).

## 9. Tests und Prüfungen in der Sitzung

Nacheinander, nie zwei Läufe gleichzeitig:

| Lauf | Ergebnis |
|---|---|
| `pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py` vor der Änderung | 9 passed |
| Auswertung des Blocks gegen ein synthetisches Protokoll (400 Zeilen, Ersatz-Resolver, kein Netz) | Exit 0; keine Hostnamen, Adressen oder Netze in den Ausgaben |
| `ruff check` (Regeln F, E9) über die Auswertung | ohne Befund |
| `pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py` nach Fassung 1 | 9 passed |
| Tests, die `docs/betrieb.md` oder Plan-Blöcke lesen (`test_local_check_script`, `test_deploy_*`, `compose/test_compose_prod`), nach Fassung 1 | 763 passed, 2 skipped |
| Fassung 2: Block mit `socket.getaddrinfo` (F11) erneut gegen das synthetische Protokoll, Ersatz für `getaddrinfo` ohne Netz; Vorprüfung von `local-check.ps1`; `ruff` (F, E9) | Exit 0, dieselben Zahlen wie Fassung 1, keine Hosts oder Adressen in den Ausgaben; Vorprüfung greift nicht; ohne Befund |
| `pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py backend/tests/test_local_check_script.py` nach Fassung 2 | 105 passed |
| Tests, die `docs/betrieb.md` lesen (`test_deploy_*`, `compose/test_compose_prod`), nach Fassung 2 | 667 passed, 2 skipped |

Kein Code geändert: kein Lint und keine Typprüfung im Frontend, keine Importregeln.
