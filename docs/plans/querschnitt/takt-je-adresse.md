# Takt je Adresse in `gateway` (V7, A13 F13)

**Stand:** 07.12.2026, **Fassung 4:** F1–F12 = 1 (Otto, 05.12.2026, §7a); Ausgangswert der Zählung in §6a; F13 = 1 (Otto, 07.12.2026, §7a, §7b). **08.12.2026:** PR 1 (QS-1a) gebaut, Stand und Übergabe an PR 2 in §11; F14–F18 = 1 (Otto, 08.12.2026, §7a), §3.1 nach F17 nachgeführt. **19.12.2026:** Nachtrag QS-4 Teil A (§13): Befund aus dem Harvest-Lauf, jeder Weg mit `gateway_kind` und Takt je Adresse, Frage F21, Block `takt-adresse-zaehlung` je Schritt. F21 = 3 (Otto, 19.12.2026, §13.6): Abstand des Harvest mindestens 1 s, `data.geo.admin.ch` 3 s. **Aufgabe:** `docs/go-live.md` V7; `docs/plans/anzeige/a13-wms-klick.md` §15.3 und §8.2a (F13 bestätigt, Otto 03.12.2026: eigene Aufgabe für alle Schritte, vor dem täglichen Harvest auf dem Server). **Stufe B**; dieser PR ist nur der Plan (kein Code). Draft-PR [#529](https://github.com/oscipal/earthX/pull/529).

**Grundlage:** `architekturplan.md` 3.1 (Modulgrenzen; `gateway` darf nichts Fachliches importieren); `adr/0002` (Sitzungen rufen keine Quelle ab; Tests mit Attrappen); `adr/0039` §8.4, §8.7 Punkt 7; `KLAERUNGEN.md` B8, B9, B13 (Nachtrag M5-36 zu `hosts.yaml`); `docs/plans/m6/m6-11-ausgehende-ip.md` §2, §7c (Q9, Tabelle der Dienste), §7a (Q7: IPv4 bevorzugt), §9 (Folgeaufgabe `worker`); `docs/plans/anzeige/a13-wms-klick.md` §15, §8.2a; M6-Plan §6 (M6-16); `docs/lokale-pruefung.md`. Code gelesen [P]: `backend/earthx/gateway/` (`client.py`, `checks.py`, `resolver.py`, `slots.py`, `pacer.py`, `coordinator.py`, `policy.py`), `backend/catalog/hosts.yaml`, `backend/earthx/catalog/source_hosts.py`, Migration `022_source_host.sql`, `backend/earthx/jobs/source_hosts.py`, `backend/earthx/discovery/{display_run,display_queue,display_load,source_gateway,cycle}.py`, `backend/earthx/readers/{mapimage,access}.py`, `backend/earthx/api/map_image_route.py`, `backend/earthx/logging.py`, `scripts/harvest-cycle.ps1`, `scripts/local-check.ps1`.

Belegstufen wie in `adr/0042`: **M** gemessen (hier nur Ottos Lauf aus A13 §8.2a), **P** im Repo gelesen, **S** Quelle außerhalb, in der Sitzung geprüft oder ausdrücklich nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Die Adresse kommt als zweite Stufe dazu und ersetzt nichts.** Jede Anfrage braucht wie heute Platz und Takt ihres **Hosts** (mit `Crawl-delay`, `Retry-After`, Unterbrecher) und zusätzlich Platz und Takt ihrer **Adresse**. Damit kann keine Grenze eines Anbieters lockerer werden als heute; es kann nur langsamer werden.
2. **Schlüssel der Adresse ist die Adresse, zu der `gateway` ohnehin verbindet** (`CheckedUrl.address`, aus der Prüfung vor jeder Anfrage). Keine zusätzliche Auflösung, kein neuer Cache (F1).
3. **Gruppiert werden nur Hosts ohne eigene Zeile in `hosts.yaml`**, also gelistete Einträge auf den Vorgaben (Probe, Prüfung, Kachelroute, Abfrage, Linkprüfung, Dateiprüfung). Hosts mit eigener Zeile (S3, STAC-APIs, CKAN-Kataloge) bleiben je Host. Für gelistete Hosts hinter einem CDN gibt es eine Ausnahmeliste in `hosts.yaml`, anfangs leer (F2).
4. **Grenze der Adresse:** Jede Anfrage bringt die Grenze ihres Hosts auf die Adresse mit; die Adresse verhält sich wie ein Host (F3). Bei 23 Brandenburger Hosts auf den Vorgaben heißt das: zusammen höchstens 1 Verbindung und 1 s Abstand in der Probe statt 23 und rund 150 Anfragen in der Minute (A13 §8.2a).
5. **Geteilt wird, wie der Host heute geteilt wird:** über Postgres, wo der Aufrufer einen Koordinator hat (alle Schritte von `discovery`, Kachelroute und Abfrage), sonst im Prozess. Neu in Postgres ist ein Schlüssel `addr:<adresse>` in den bestehenden Tabellen, ohne Migration (F5).
6. **Zwei PRs:** PR 1 `gateway`, `ReadSlots` und Koordinator; PR 2 die Aufrufer (Politiken, Budget je Adresse, `hosts.yaml`, Infoseite). M6-16, das ebenfalls `gateway` ändert, ist inzwischen in `main` (#526, #527); PR 1 baut darauf auf (§4). Die Aufträge des `worker` werden hier **nicht** an `hosts.yaml` gebunden (F7).
7. **Zählung:** `local-check`-Block `takt-adresse-zaehlung` (§6) liest nur `protokoll.txt` des letzten Harvest-Laufs und löst die Hostnamen daraus im Container über `gateway.resolve_host` auf (F9). Ausgabe nur Zahlen; Hostnamen je Gruppe in einer eigenen Datei nur für Otto (F10).

## 1. Ausgangslage [P]

### 1.1 Wo heute Grenzen gelten

| Weg | Grenze aus | Takt, Plätze, Unterbrecher | geteilt über | Hosts |
|---|---|---|---|---|
| Harvest der Kataloge, Register, Health-Check, `materialize` | `hosts.yaml` | je Host | Postgres (`source_gateway`, `PostgresHostCoordinator`) | alle mit eigener Zeile |
| Anzeige-Lauf: Probe, Prüfung der Kacheln, Probeanfrage, Nachprobe `info` (`display_run.display_policy`) | Vorgaben (Probe 1 Verbindung und 1 s Abstand, Prüfung der Kacheln 2 Verbindungen ohne Abstand) und `hosts.yaml` | je Host | Postgres | gelistete, fast alle ohne Zeile |
| Linkprüfung, Dateiprüfung (`linkcheck.link_policy`, `propose.file_policy`) | Vorgaben | je Host | Postgres | gelistete |
| Kachelroute und Abfrage (`map_image_route`, `readers.mapimage.map_image_policy`) | 2 Verbindungen, kein Abstand; Abfrage eigener Schlüssel `<host>.info.invalid` mit 1 s | je Host | Postgres | gelistete |
| Kacheln und Suche voller Einträge (`api`, `tiler`, `policy_from_registry`) | `hosts.yaml`, geteilt durch `EARTHX_SOURCE_INSTANCES` | Platz je Prozess (`ReadSlots`), kein Abstand | im Prozess | volle Einträge |
| Direkte Rasterblöcke (A14) im `tiler` über GDAL | Vorgaben | Platz je Prozess (`ReadSlots`) | im Prozess | gelistete |
| Pyramidenbau, Download- und Wandel-Aufträge (`jobs`) | `hosts.yaml` bzw. 1 Verbindung, 1 s | je Host | Postgres über den Aufseher (`jobs.source_hosts`) | volle bzw. gelistete |
| Aufträge des `worker` (Ausschnitte, Berechnungen; `read_access_for`) | Vorgabe der `Policy`: 6 je Host und Auftrag | keiner | keiner | volle (M6-11 §9) |

### 1.2 Was schon da ist

- `check_url` löst vor **jeder** Anfrage auf und gibt alle Adressen zurück; der Client verbindet zu `addresses[0]` und löst nicht ein zweites Mal auf (`checks.py`, `client.py`). Die Adresse jeder Anfrage ist also bekannt, ohne zusätzliche Auflösung.
- `CachingResolver` (5 s, `resolver.py`) in `api`, `tiler` und `readers.access`; `discovery` löst je Anfrage über das System auf.
- `Gateway.address_load()` zählt seit A13a je (Adresse, Host, Minute), nur im Speicher; der Anzeige-Lauf gibt daraus drei Zahlen aus (`display_load.py`, `anzeige.md`).
- Ein Pool je Host (wegen `421`, A3) bleibt unverändert.
- Die Zeilen in `earthx_source_host` nennen heute nur Hosts; der Kommentar der Migration 022 sagt ausdrücklich „never … an address“.

### 1.3 Befund aus A13 [M]

23 Hosts `www.geoportal-*` auf einer Adresse, 256 Anfragen im Trockenlauf der Nachprobe, **147 in den dichtesten 60 s** (150 in einer Uhrzeitminute), bei 1 s Abstand je Host. Unterbrecher: bis alle Hosts einer ausgefallenen Adresse ruhen, gehen bis zu dreimal so viele Anfragen an sie wie Hosts darauf liegen (A13 §15.2).

## 2. Stand der Technik

| Aussage | Stand | Quelle |
|---|---|---|
| Apache Nutch: `fetcher.queue.mode` = `byHost` (Vorgabe), `byDomain` oder `byIP`; `fetcher.server.delay` 5 s und `fetcher.threads.per.queue` 1 gelten je Warteschlange. Bei `byIP` löst `FetchItem` jede URL einzeln auf (`InetAddress.getByName`), ohne eigenen Cache; was nicht auflöst, wird übersprungen | **geprüft** [S], Quelltext und `nutch-default.xml` auf GitHub, 05.12.2026 | `apache/nutch` `conf/nutch-default.xml`, `src/java/org/apache/nutch/fetcher/FetchItem.java` |
| NUTCH-1713: Umstellung auf `byIP`, weil viele Sites bis zu einigen tausend Subdomains auf einem Server mit einer IP betreiben | **geprüft** [S] von Otto im Planungs-Chat am 05.12.2026 (aus der Sitzung war die Seite nicht erreichbar). Die Vorgabe von Nutch blieb `byHost` (`nutch-default.xml`) | `issues.apache.org/jira/browse/NUTCH-1713` |
| Scrapy: mit `CONCURRENT_REQUESTS_PER_IP` > 0 gelten Grenze und `DOWNLOAD_DELAY` je IP statt je Domain | **geprüft** [S] für Fassung 2.13.0 (`docs/topics/settings.rst`) | `scrapy/scrapy` Tag 2.13.0 |
| Scrapy bestimmt die IP aus seinem DNS-Cache (`dnscache`, ohne TTL, Größe `DNSCACHE_SIZE`); ohne Eintrag bleibt der Hostname der Schlüssel | **geprüft** [S], Quelltext `core/downloader/__init__.py`, `resolver.py` | `scrapy/scrapy` master |
| Scrapy 2.14.0 (05.01.2026) erklärt `CONCURRENT_REQUESTS_PER_IP` für veraltet („use `CONCURRENT_REQUESTS_PER_DOMAIN` instead“); ob es später entfernt wurde, ist offen | **geprüft** [S] (Release Notes) | `scrapy/scrapy` `docs/news.rst` |
| Heritrix: `IPQueueAssignmentPolicy` ordnet nach Ziel-IP, ohne IP wie nach Hostname | **geprüft** [S] | `internetarchive/heritrix3` |
| Eine Crawler-Doku, die ausdrücklich vor Drosselung je IP hinter CDNs warnt | **nicht geprüft**; nur indirekte Hinweise aus Suchauszügen | — |

**Folgerung [A]:** Die Werkzeuge kennen den Takt je IP als **Ersatz** für den Takt je Host (eine Warteschlange je IP). Hier kommt er **dazu**, weil `Crawl-delay` und `robots.txt` je Host gelten (RFC 9309) und der Host als Einheit für Unterbrecher und Schutz je Host bleibt. Dass Scrapy die Einstellung zurückzieht, spricht dafür, sie nicht pauschal für alle Hosts zu setzen (§3.3).

## 3. Entwurf

### 3.1 Zwei Stufen: Host und Adresse

- Eine Anfrage an einen gruppierten Host (§3.3) nimmt nacheinander: Platz des Hosts, Platz der Adresse, dann je Versuch Takt der Adresse und Takt des Hosts. Sie gibt beide Plätze am Ende zurück, auch nach Fehler oder Abbruch.
- **Takte (F17 = 1, Otto 08.12.2026; geändert gegenüber Fassung 4, die „Takt des Hosts, Takt der Adresse“ nannte):** Ein abgewarteter Takt gilt nur für den Moment, in dem er kommt. Musste die Anfrage auf den Takt der Adresse warten, nimmt sie den des Hosts danach; musste sie auf den des Hosts warten, nimmt sie den der Adresse neu, und so fort, bis einer nach dem Warten auf den anderen sofort frei ist. Höchstens 4 Runden und zusammen höchstens 120 s Warten; ein Takt, der das überschritte, wird nicht genommen, die Anfrage endet als `AddressBusy`. Ein aufgegebener Takt verfällt (nur langsamer). So gelten `Crawl-delay` und Pause des Hosts genau wie ohne Gruppe, und `AddressBusy` am Anfang kostet keinen Takt des Hosts. Ein Host ruht nur, wenn er selbst pausiert ist. Grund: Mit der Reihenfolge Host vor Adresse gingen zwei Anfragen, die zusammen auf eine belegte Adresse warteten, enger als `Crawl-delay` hinaus, und eine Pause des Hosts während des Wartens blieb ungesehen (Review von PR 1, §11).
- Reihenfolge der Plätze fest (erst Host, dann Adresse), damit sich zwei Anfragen nie gegenseitig blockieren.
- Alles, was eine Anfrage ist, zählt: `robots.txt`, jeder Schritt einer Weiterleitung, jede Wiederholung.
- Der Takt der Adresse wird wie der des Hosts reserviert und außerhalb der Sperre abgewartet (`_space`). Liegt der Takt der Adresse mehr als `MAX_SHARED_WAIT_S` (60 s) entfernt, ruht nicht der Host, sondern die Anfrage endet mit **`AddressBusy`** (Unterart von `HostResting`, eigener Grund `address_busy`); siehe §3.6.
- Ohne Gruppe (Host mit eigener Zeile, Ausnahme, keine Gruppierung in der Politik) bleibt alles wie heute, Zeile für Zeile.

### 3.2 Auflösung: wann, wie oft, welche Adresse (F1)

- **Wann:** nur dort, wo `gateway` heute auflöst, vor jeder Anfrage in `check_url`. Keine neue Auflösung, kein eigener Gruppen-Cache.
- **Wie oft:** wie heute: in `api`, `tiler` und `readers` über `CachingResolver` (5 s, kürzer als übliche TTL), in `discovery` je Anfrage über das System. Der Schlüssel folgt damit jeder Änderung im DNS nach höchstens 5 s.
- **Welche Adresse:** die, zu der verbunden wird (`CheckedUrl.address` = `addresses[0]`). Die Last landet dort; ein Schlüssel aus einer anderen Adresse der Menge würde sie verfehlen.
- **Mehrere Adressen je Name:** Ein Name mit Round Robin verteilt seine Anfragen über mehrere Schlüssel und bekommt so effektiv mehr; das sind meist größere Anlagen [A]. Ein Name mit einer Adresse (das Muster der Brandenburger Hosts nach A13) hat genau einen Schlüssel.
- **IPv4 zuerst:** Auf dem Server haben alle Dienste außer `proxy` nur IPv4 (M6-11 §2, „Netze“), `getaddrinfo` sortiert unbrauchbare Ziele nach hinten [S, glibc nach RFC 3484/6724, nicht in der Sitzung geprüft]; der Schlüssel ist dort also eine IPv4. Kommt doch eine IPv6, ist der Schlüssel die volle Adresse (kein /64; Alternative in F1).

### 3.3 Wer gruppiert wird: CDN und Shared Hosting (F2)

Problem: Hinter einer CDN-Adresse liegen fremde Sites ohne gemeinsamen Server; sie sollen sich nicht gegenseitig ausbremsen. Hinter Shared Hosting liegt ein Server; dort ist das Bremsen gewollt. Am Namen lässt sich beides nicht unterscheiden (die 23 Brandenburger Hosts haben 23 verschiedene registrierbare Domains) [A].

**Regel (Empfehlung):**

1. Gruppiert wird nur, wo die `Policy` es verlangt (`group_by_address=True`). Das setzen die Politiken der Wege mit gelisteten Hosts (§4, PR 2); `policy_from_registry`, `source_gateway` für die Kataloge und alle anderen bleiben aus.
2. Hosts mit eigener Zeile in `hosts.yaml` werden nie gruppiert: ihre Grenzen sind einzeln mit dem Anbieter abgestimmt, und dort liegen S3 und große APIs.
3. Hosts (und ihre Subdomains) in der neuen Liste `address_separate` in `hosts.yaml` werden nie gruppiert. Sie ist anfangs leer; Otto trägt Hosts ein, wenn die Zählung (§6, `gruppen-hosts.txt`) eine CDN-Gruppe zeigt.

**Nachtrag QS-4 (19.12.2026, §13.3):** Regel 1 gilt jetzt für jeden Weg, auch Katalog, Register, Health-Check und `materialize`; Regel 2 und 3 bleiben.

**Fehlerrichtung:** Eine fälschlich gruppierte CDN-Adresse macht nur langsamer; eine fälschlich nicht gruppierte Adresse eines kleinen Servers belastet ihn wie heute. Die Regel irrt in die sichere Richtung.

### 3.4 Grenze der Adresse, `Crawl-delay`, `Retry-After`, Unterbrecher (F3, F4)

- **Grenze:** Jede Anfrage nimmt den Platz der Adresse mit der Verbindungszahl **ihres Hosts** und schiebt den Takt der Adresse um den Abstand **ihres Hosts** weiter. Bei Mitgliedern auf denselben Vorgaben ist das genau „die strengste der Mitglieder“; bei gemischten Mitgliedern hält jede Anfrage ihre eigene Grenze (eine Anfrage mit 1 Verbindung wartet, bis Platz 1 frei ist). So braucht kein Prozess eine Liste der Mitglieder.
- **`Crawl-delay`:** gilt wie heute nur für den Takt seines Hosts (`max(Abstand, Crawl-delay)`); die Adresse übernimmt ihn nicht. `robots.txt` regelt den Host (RFC 9309), nicht den Server.
- **`Retry-After`** (`429`, `503`): schiebt den Takt des Hosts **und** der Adresse; ein `429` eines Shared Hostings meint meist den ganzen Server bzw. unsere IP [A].
- **Unterbrecher der Adresse:** zählt nur Fehler des Servers: keine Verbindung, Zeitüberschreitung, `429`, `502`, `503`, `504`. Ein `500` zählt nur für den Host (eine kaputte Site soll ihre 22 Nachbarn nicht pausieren). Schwelle, Pause und Verdopplung wie beim Host (3, 300 s, bis 3 600 s). Damit gehen an eine ausgefallene Adresse 3 Anfragen statt bis zu 3 × Zahl der Hosts.
- **`421`:** wie heute nur ein neuer Pool des Hosts, kein Fehler, weder für Host noch Adresse.

### 3.5 Teilen über Prozess und Postgres (F5)

| Aufrufer | Host heute | Adresse neu |
|---|---|---|
| mit Koordinator (`discovery`, `map_image_route`) | `earthx_source_reserve`/`acquire`/`report` mit dem Host | dieselben Funktionen mit dem Schlüssel `addr:<adresse>`; gilt über alle Prozesse |
| ohne Koordinator (`Gateway` ohne `coordinator`) | Abstand und Plätze im Objekt | ebenso im Objekt, eigener Zähler je Adresse |
| `ReadSlots` im `tiler` (direkte Rasterblöcke, A14) | Platz je Host und Prozess | Platz je Adresse und Prozess; Anteil je Prozess wie beim Host (`instance_share`) (F11) |

- `addr:` kann keinem Hostnamen gleichen (kein `:` in Namen), braucht keine Migration (`host text`), und die Abfrage (`<host>.info.invalid`) bleibt getrennt. Der Koordinator gibt den Schlüssel unverändert an die Funktionen; `normalize_host` gilt nur für Hosts.
- Der Kommentar von Migration 022 und die Docstrings in `catalog/source_hosts.py` werden im PR nachgetragen („a row names a host or, as `addr:…`, an address; never a dataset or an AOI“). Eine Migration nur für den Kommentar entfällt; der Nachtrag steht in der README der Migrationen.
- `jobs.source_hosts` (Aufseher) bleibt unverändert, solange F7 = 1 gilt.

### 3.6 Planung der Läufe: Budget und Schutz je Host (F6)

Heute nimmt der Anzeige-Lauf je Host so viele Einträge, wie bei dessen Abstand ins Budget passen (`display_queue.host_cap`, im 1-s-Takt 450 je Host). Mit einer Adresse für 23 Hosts passt das nicht mehr: Die Anfragen warten auf den Takt der Adresse, 32 parallele Blöcke stehen an einer Adresse an, und die Zeit läuft für alle anderen Hosts ab.

**Empfehlung:**

- `Gateway.address_of(host)` gibt der Planung die Adresse eines Hosts, über denselben Resolver und dieselbe Prüfung wie eine Anfrage, nur im Speicher. Der Anzeige-Lauf ruft sie einmal je Host vor der Auswahl auf und rechnet `host_cap` **je Adresse**: Die Einträge aller Hosts einer Adresse teilen sich, was bei einem Host ins Budget passt, reihum verteilt.
- Ebenso begrenzt er die Blöcke in Arbeit je Adresse auf deren Plätze, damit `PARALLEL` (32) nicht an einer Adresse hängt.
- `address_busy` ist wie `unchecked robots` ein Ergebnis ohne Antwort, das **nie** für den Schutz je Host oder Profil zählt (`adr/0039` §8.4 Regel 2; `adr/0033` §8.5 für die Linkprüfung) und keinen Versuch nach Regel 17 verbraucht. Der Eintrag kommt im nächsten Lauf wieder.
- Linkprüfung und Dateiprüfung bekommen nur diese Regel, keine Planung je Adresse (ihre Mengen je Host sind klein) [A].

### 3.7 Aufträge des `worker` (F7)

Die Folgeaufgabe aus M6-11 §9 (Aufträge lesen ohne Grenze je Host, 6 Verbindungen je Host und Auftrag) betrifft **volle Einträge**, also Hosts mit eigener Zeile in `hosts.yaml`. Die werden nach §3.3 nicht gruppiert; die beiden Themen hängen nicht zusammen. Sie zu verbinden hieße, den Weg der Takte vom Kind über den Aufseher (`jobs.source_hosts`, B9) umzubauen, und das sprengt zwei PRs. **Entschieden (F7 = 1):** eigene Aufgabe „Aufträge des `worker` an `hosts.yaml`“ nach PR 2, **vor dem öffentlichen Betrieb (M6-11)**, mit den Download- und Wandel-Aufträgen der Anzeige (A4, A14), die dann auch den Schlüssel der Adresse über die Leitung zum Aufseher geben. Für V7 ist sie keine Bedingung.

### 3.8 Log und Ausgaben (F8)

- **Nie** im Log, in einer Ausgabe, einer Fehlermeldung oder einem Bericht: Adresse, Schlüssel `addr:…`, ein Hash davon, AOI, Kennungen, `href`, signierte URLs.
- Neu in der Zeile `gateway request` zwei Zahlen: `gateway_wait_ms` (Wartezeit auf Takt und Plätze von Host und Adresse, auf ganze ms) und `gateway_address_hosts` (wie viele Hosts dieser Prozess bisher auf derselben Adresse gesehen hat; `null` ohne Gruppe).
- Öffnet der Unterbrecher einer Adresse, schreibt der Koordinator eine Zeile mit dem Host der auslösenden Anfrage, der Zahl der Hosts und der Pause, wie heute beim Host; nie die Adresse.
- `AddressBusy` und der Grund `address_busy` nennen keinen Wert. Der Fangwert-Test von M6-16 (`test_log_canaries.py`) bekommt die Adresse der Attrappe und den `addr:`-Schlüssel dazu und verlangt, dass keiner davon in Log, Fehlertext, `display.json`, `anzeige.md` oder `linkcheck.json` steht.
- Die Infoseite `/about/crawler` sagt in einem Satz, dass Hosts ohne eigene Zeile, die sich eine Adresse teilen, deren Grenze gemeinsam einhalten (Zahl per Test aus dem Code wie in M6-11 §3.1).

### 3.9 Was sich nicht ändert

- Keine Grenze eines Anbieters wird umgangen: Host-Grenzen, `robots.txt`, `Crawl-delay`, `Retry-After`, Unterbrecher je Host gelten unverändert; die Adresse kommt nur dazu.
- `gateway` bleibt ohne Datenbank und ohne Fachliches (B8, B9): Ob gruppiert wird und welche Hosts ausgenommen sind, kommt mit der `Policy` herein.
- Allowlist, Prüfung der Adressen (`check_addresses`), Pool je Host, `421`, User-Agent: unverändert.
- Keine neue Auflösung außer `address_of` (eine je Host und Lauf in der Planung).

## 4. Schnitt, Reihenfolge, Modell

| PR | Inhalt | Größe [A] | Modell, Effort |
|---|---|---|---|
| **PR 1** `gateway` und Koordinator | `Policy`: `group_by_address`, `address_separate` (wie die Allowlist mit Subdomains), Prüfung der Werte; `Gateway`: Platz und Takt je Adresse mit und ohne Koordinator, `AddressBusy`, Unterbrecher-Regel §3.4, `Retry-After` auf beide, `address_of`, zwei Log-Felder; `ReadSlots`: Zähler je Adresse (F11); `catalog/source_hosts.py`: Schlüssel `addr:` durchreichen, Docstring; README der Migrationen. Tests §5.1 | ~150 Code, ~250 Tests | **Opus, high** (Eingriff in ein Sicherheitsmodul, Nebenläufigkeit über Postgres). Review mit `reviewer` (Opus, high) |
| **PR 2** Aufrufer | `hosts.yaml`: Liste `address_separate` (leer) und Lader `catalog/hosts.py`; Politiken `display_policy`, `map_image_policy`, `link_policy`, `file_policy` setzen die Gruppierung, Ausnahmen = Hosts mit Zeile ∪ `address_separate`; Anzeige-Lauf plant je Adresse (§3.6); nach F13 = 1 hält die Prüfung der Kacheln 1 s Abstand (`display_policy`, ein Wert); `address_busy` in den Ergebnissen und im Schutz; Infoseite und ihr Test; Nachträge §9. Tests §5.2 | ~150 Code, ~200 Tests, Doku | **Sonnet, high** (Umsetzung nach Plan); Review mit `reviewer` (Opus, high) |

- **Reihenfolge:** PR 1 → PR 2 → Ottos Harvest → Block `takt-adresse-zaehlung` (§6) → V7 erfüllt. PR 2 ist auf PR 1 gestapelt.
- **M6-16** (Logs ohne Kennungen) ist **schon in `main`** ([#526](https://github.com/oscipal/earthX/pull/526) Logs, [#527](https://github.com/oscipal/earthX/pull/527) Fristen; Stand beim Merge von `main` am 07.12.2026). Die ursprünglich geplante Reihenfolge „PR 1 vor M6-16“ entfällt. PR 1 setzt auf den Stand von M6-16 auf: `_log` schreibt den Pfad nur mit `log_paths` (sonst `gateway_path_hmac` mit Tagesschlüssel aus `gateway/day_key.py`), `gateway_query_sha` ebenfalls mit Tagesschlüssel. Die zwei neuen Felder aus §3.8 sind Zahlen und kommen dazu; der Fangwert-Test `backend/tests/test_log_canaries.py` bekommt die Adresse der Attrappe und den Schlüssel `addr:…` als Fangwerte. Die Zählung (§6) liest weiter nur `gateway_host`, `timestamp`, `gateway_duration_ms` und `gateway_kind`; M6-16 hat keines davon geändert.
- **Danach:** Folgeaufgabe §3.7 „Aufträge des `worker` an `hosts.yaml`“, vor dem öffentlichen Betrieb (M6-11).

## 5. Tests

Keine Sitzung ruft eine Quelle ab (`adr/0002`). Alle Tests mit **Attrappe des Resolvers** (Funktion `host → Adressen`, über den bestehenden Parameter `resolve`) und Attrappe des Transports (`httpx.MockTransport`), Uhr und `sleep` injiziert; Koordinator-Tests gegen das Postgres der Sitzung (T-C).

### 5.1 PR 1

- Zwei Hosts auf einer Adresse, Abstand 1 s: die Starts liegen je Adresse 1 s auseinander; zwei Hosts auf zwei Adressen: nicht. Ebenso Plätze (1 bzw. 2).
- Host mit Zeile, Host in `address_separate` (auch Subdomain), Politik ohne Gruppierung: kein Takt je Adresse (Gegenprobe: mit Gruppierung derselbe Fall rot).
- `Crawl-delay` 5 s eines Hosts: sein Takt 5 s, die Adresse und der Nachbar 1 s.
- `Retry-After` schiebt Host und Adresse; `500` dreimal: Host pausiert, Adresse nicht; Zeitüberschreitung dreimal über drei Hosts: Adresse pausiert, alle drei ruhen.
- Adresse wechselt zwischen zwei Anfragen (Attrappe): die zweite nimmt den neuen Schlüssel.
- Takt der Adresse > 60 s: `AddressBusy`, Host ruht nicht, nichts gesendet.
- `robots.txt`, Weiterleitung und Wiederholung zählen auf die Adresse.
- Abbruch während des Wartens auf den Platz der Adresse: der Platz des Hosts kommt zurück (kein Leck); Reihenfolge Host vor Adresse (kein Deadlock bei zwei Hosts, zwei Plätzen).
- Fehlerhafte Eingaben: `address_separate` mit IP, leerem Namen, Muster mit `*`; `group_by_address` kein bool.
- Zweckfremd: ein Aufrufer gibt einen Host `addr:1.2.3.4` an: `UrlRejected` vor jeder Auflösung.
- Koordinator: zwei Gateways auf einer Verbindung des Sitzungs-Postgres teilen Takt und Plätze der Adresse; Schlüssel `addr:` landet unverändert in `earthx_source_host`.
- Fangwerte: Adresse und `addr:`-Schlüssel stehen in keiner Logzeile und keinem Fehlertext.

### 5.2 PR 2

- Planung: 23 Hosts auf einer Adresse mit je 100 Blöcken bekommen zusammen `host_cap` eines Hosts, reihum; ein Host auf eigener Adresse daneben seinen vollen Anteil.
- `address_busy` zählt nicht für den Schutz je Host und Profil und verbraucht keinen Versuch.
- `hosts.yaml`: Lader lehnt `address_separate` mit IP, Duplikat, Host mit eigener Zeile ab; die Infoseite liest die neue Liste nicht aus (nur die Tabelle der Hosts).
- Jede Politik der gelisteten Wege setzt die Gruppierung; `policy_from_registry` und die Kataloge nicht (Test über die Funktionen, die eine `Policy` bauen, wie M6-11 §3.1).

### 5.3 In jeder Sitzung

`ruff check backend`, `lint-imports --config .importlinter`, die geänderten Testdateien, `backend/tests/test_module_boundaries.py`; die volle Suite prüft die CI.

## 6. Zählung für Otto: `takt-adresse-zaehlung`

**Wozu:** die höchste Last je Adresse und Minute aus dem Protokoll eines echten Harvest-Laufs, für alle Schritte des Laufs (nicht nur die Nachprobe wie A13). Einmal **jetzt** nach dem nächsten Harvest (Ausgangswert), einmal nach PR 2 (Abnahme von V7).

**Was er tut:**

- Er liest nur `protokoll.txt` des jüngsten Laufs in `earthx-ausgaben` (Ordnername `JJJJ-MM-TT_HHMM`), schreibgeschützt eingehängt. Er schreibt nur nach `$out`, nichts in die Datenbank, nichts ins Repo, startet keinen Dienst.
- Er wertet die Zeilen `gateway request` aus: Host, Zeitpunkt, Dauer, Art (`gateway_kind`). Weil `harvest-cycle.ps1` jede Ausgabe auch in eine Datei je Schritt schreibt, liest er nur `protokoll.txt` (sonst zählte er doppelt).
- **Auflösung (F9):** im Container mit dem Image des Harvest, über `earthx.gateway.resolve_host`, den Resolver von `gateway`; nur die Hostnamen aus dem Protokoll, je Host einmal, 16 zugleich. Es geht keine HTTP-Anfrage an eine Quelle. Die Adressen bleiben im Speicher des Containers. Einschränkung [A]: Er löst nach dem Lauf auf, nicht währenddessen; ein Host, dessen Adresse sich seitdem geändert hat, zählt zur neuen.
- **Nicht im Protokoll:** Kacheln und Abfragen aus dem Browser (`api`) und Aufträge des `worker`; sie laufen nicht im Harvest-Lauf.

**Ausgabe:**

- `zaehlung.txt` (zum Weitergeben; Zahlen und die Namen der Schritte, die eine Quelle nennen können, keine Hosts): Zeilen, Hosts, nicht auflösbare Hosts, Adressen, Adressen mit mindestens zwei Hosts; höchste Last je Host und je Adresse als Anfragen im Lauf, in einer Uhrzeitminute, in 60 s gleitend und gleichzeitig; Minuten mit mehr als 60 Anfragen an eine Adresse; die zehn Adressen mit der höchsten Last (Rang, Hosts, die vier Zahlen, Anfragen je Art).
- `gruppen-hosts.txt` (**nur für Otto, nicht weitergeben**, F10): je Adresse mit mindestens zwei Hosts deren Rang aus `zaehlung.txt` und die Hostnamen, ohne Adresse. Daraus erkennt Otto CDN-Gruppen für `address_separate`.

**Erwartet:** vor PR 1 etwa die Zahlen aus A13 (§1.3) oder höher, weil jetzt alle Schritte zählen (Ergebnis §6a). Nach PR 2: je Adresse gleichzeitig höchstens die Verbindungen eines Hosts (1 in der Probe, 2 in der Prüfung); mit F13 = 1 zusätzlich höchstens 60 Anfragen je Adresse in 60 s.

Aufruf (Nummer dieses PR):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 529 -Name takt-adresse-zaehlung
```

<!-- local-check:takt-adresse-zaehlung -->
```powershell
# Takt je Adresse: hoechste Last je aufgeloester Adresse im letzten Harvest-Lauf, nur aus seinem protokoll.txt. Liest nur.
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$root = Split-Path -Parent $out
$runs = @(Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}_\d{4}$' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'protokoll.txt')) } | Sort-Object Name)
if ($runs.Count -eq 0) { throw 'Kein Harvest-Lauf mit protokoll.txt in earthx-ausgaben gefunden' }
$run = $runs[$runs.Count - 1]
Write-Host ('Lauf: ' + $run.Name + '; Hostnamen werden im Container ueber gateway.resolve_host aufgeloest ...')
foreach ($name in @('zaehlung.txt', 'zaehlung.json', 'gruppen-hosts.txt', 'zaehlung.py')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$py = @'
import collections, json, re, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from earthx.gateway import AddressRejected, resolve_host

STEP = re.compile(r'[a-z][a-z ]{0,20}( [a-z0-9][a-z0-9.-]{0,40})?')
rows = []
step = '-'
with open('/lauf/protokoll.txt', encoding='utf-8', errors='replace') as f:
    for line in f:
        line = line.strip()
        if line.startswith('== '):
            # Only the short labels of the run (harvest <quelle>, linkcheck ...); a command line is no step name.
            label = line[3:].strip()
            step = label if STEP.fullmatch(label) else '(andere)'
            continue
        if not line.startswith('{') or 'gateway request' not in line:
            continue
        try:
            d = json.loads(line)
            end = datetime.fromisoformat(d['timestamp']).timestamp()
        except (ValueError, KeyError, TypeError):
            continue
        if d.get('message') != 'gateway request' or not d.get('gateway_host'):
            continue
        took = float(d.get('gateway_duration_ms') or 0) / 1000.0
        rows.append((d['gateway_host'], end - took, end, d.get('gateway_kind') or '-', step))
if not rows:
    print('FEHLER keine Zeile gateway request im Protokoll')
    sys.exit(2)

def first(host):
    try:
        return resolve_host(host)[0]
    except (AddressRejected, UnicodeError, ValueError):
        return None

hosts = sorted({r[0] for r in rows})
with ThreadPoolExecutor(16) as pool:
    address = dict(zip(hosts, pool.map(first, hosts)))

def load(items):
    ends = sorted(e for _, e, _ in items)
    minutes = collections.Counter(int(e // 60) for e in ends)
    j = slide = 0
    for i, e in enumerate(ends):
        while ends[j] <= e - 60:
            j += 1
        slide = max(slide, i - j + 1)
    now = most = 0
    for _, delta in sorted([(s, 1) for s, _, _ in items] + [(e, -1) for _, e, _ in items]):
        now += delta
        most = max(most, now)
    return {'requests': len(ends), 'minute': max(minutes.values()), 'sliding': slide, 'concurrent': most,
            'minutes_over_60': sum(1 for n in minutes.values() if n > 60)}

by_host = collections.defaultdict(list)
by_address = collections.defaultdict(list)
by_step = collections.defaultdict(lambda: collections.defaultdict(list))
for host, start, end, kind, step in rows:
    by_host[host].append((start, end, kind))
    by_address[address[host] or 'host:' + host].append((start, end, kind))
    by_step[step][address[host] or 'host:' + host].append((start, end, kind))
members = collections.defaultdict(set)
for host in hosts:
    members[address[host] or 'host:' + host].add(host)
per_host = [load(v) for v in by_host.values()]
groups = []
for key, items in by_address.items():
    entry = load(items)
    entry['hosts'] = len(members[key])
    entry['kinds'] = dict(collections.Counter(k for _, _, k in items).most_common())
    groups.append((key, entry))
groups.sort(key=lambda g: (g[1]['sliding'], g[1]['requests']), reverse=True)
top = lambda values, field: max(v[field] for v in values)
shared = [g for g in groups if g[1]['hosts'] >= 2]
result = {
    'lines': len(rows), 'hosts': len(hosts), 'unresolved': sum(1 for h in hosts if address[h] is None),
    'addresses': len(groups), 'shared_addresses': len(shared), 'hosts_on_shared': sum(g[1]['hosts'] for g in shared),
    'per_host': {f: top(per_host, f) for f in ('requests', 'minute', 'sliding', 'concurrent')},
    'per_address': {f: top([g[1] for g in groups], f) for f in ('hosts', 'requests', 'minute', 'sliding', 'concurrent')},
    'minutes_over_60': sum(g[1]['minutes_over_60'] for g in groups),
    'top': [dict(rank=i + 1, **g[1]) for i, g in enumerate(groups[:10])],
    'without_kind': sum(1 for r in rows if r[3] == '-'),
    'steps': [],
}
for name, per_address in by_step.items():
    loads = [load(v) for v in per_address.values()]
    items = [i for v in per_address.values() for i in v]
    result['steps'].append({'step': name, 'requests': len(items), 'without_kind': sum(1 for i in items if i[2] == '-'),
                            'minute': max(x['minute'] for x in loads), 'sliding': max(x['sliding'] for x in loads),
                            'concurrent': max(x['concurrent'] for x in loads),
                            'kinds': dict(collections.Counter(i[2] for i in items).most_common())})
text = [
    'Zeilen gateway request: %d' % result['lines'],
    'Hosts: %d, davon jetzt nicht aufloesbar: %d' % (result['hosts'], result['unresolved']),
    'Adressen: %d, davon mit mindestens 2 Hosts: %d (zusammen %d Hosts)' % (
        result['addresses'], result['shared_addresses'], result['hosts_on_shared']),
    'Hoechste Last je Host: im Lauf {requests}, Uhrzeitminute {minute}, 60 s gleitend {sliding}, gleichzeitig {concurrent}'.format(**result['per_host']),
    'Hoechste Last je Adresse: Hosts {hosts}, im Lauf {requests}, Uhrzeitminute {minute}, 60 s gleitend {sliding}, gleichzeitig {concurrent}'.format(**result['per_address']),
    'Minuten mit mehr als 60 Anfragen an eine Adresse: %d' % result['minutes_over_60'],
    'Die zehn Adressen mit der hoechsten Last (60 s gleitend), ohne Adresse:',
]
for t in result['top']:
    kinds = ', '.join('%s %d' % kv for kv in t['kinds'].items())
    text.append('  {rank}. Hosts {hosts}, im Lauf {requests}, Uhrzeitminute {minute}, 60 s {sliding}, gleichzeitig {concurrent}; '.format(**t) + kinds)
text.append('Anfragen ohne gateway_kind: %d von %d' % (result['without_kind'], result['lines']))
text.append('Je Schritt des Laufs: Anfragen, ohne gateway_kind, hoechste Last je Adresse (Uhrzeitminute, 60 s gleitend, gleichzeitig), Arten:')
for t in result['steps']:
    kinds = ', '.join('%s %d' % kv for kv in t['kinds'].items())
    text.append('  {step}: {requests}, ohne {without_kind}, {minute} / {sliding} / {concurrent}; '.format(**t) + kinds)
with open('/aus/zaehlung.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(text) + '\n')
with open('/aus/zaehlung.json', 'w', encoding='utf-8') as f:
    json.dump(result, f, indent=1)
with open('/aus/gruppen-hosts.txt', 'w', encoding='utf-8') as f:
    f.write('Nur fuer Otto, nicht weitergeben: Hostnamen je Adresse mit mindestens 2 Hosts, Rang wie in zaehlung.txt.\n')
    for i, (key, entry) in enumerate(groups):
        if entry['hosts'] >= 2:
            f.write('%d. %s\n' % (i + 1, ', '.join(sorted(members[key]))))
print('\n'.join(text))
'@
[System.IO.File]::WriteAllText((Join-Path $out 'zaehlung.py'), $py, $utf8)
$lauf = $run.FullName + ':/lauf:ro'
$aus = $out + ':/aus'
docker compose --profile harvest run --rm --no-deps -T --entrypoint python -e PYTHONPATH=/app -v $lauf -v $aus harvest /aus/zaehlung.py 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
if ($code -ne 0) { throw "Zaehlung endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath (Join-Path $out 'zaehlung.txt'))) { throw 'zaehlung.txt fehlt' }
```
<!-- /local-check -->

Erwartet: `zaehlung.txt` mit Zahlen, ohne Adresse und ohne Host; `gruppen-hosts.txt` mit Hostnamen, ohne Adresse, bleibt bei Otto. Exit-Code 0. Läuft nicht während eines Harvest (das Skript prüft `lauf.lock`). Die Python-Zeilen liegen nur als `zaehlung.py` in `$out`, nicht im Repo. Weil Python dann `/aus` statt des Arbeitsverzeichnisses `/app` in den Suchpfad legt und `earthx` im Image nicht installiert ist, setzt der Block `PYTHONPATH=/app` (erster Lauf am 06.12.2026: `ModuleNotFoundError`). Ein Name, der sich nicht mehr auflösen lässt (auch ein IDNA-Fehler, der kein `OSError` ist), zählt als nicht auflösbar und bricht die Zählung nicht ab; ein Test der Auswertung kommt erst, wenn sie als Modul in den Code wandert (nicht Teil dieser Aufgabe).

## 6a. Ergebnis der Zählung

Ausgangswert vor PR 1 [M, Ottos Lauf]: Harvest-Lauf vom 06.12.2026 (Ordner `2026-12-06_1246`), Block `takt-adresse-zaehlung` nach der Korrektur `PYTHONPATH=/app` (erster Versuch am 06.12.2026: `ModuleNotFoundError`, §6). Die Zahlen stammen aus Ottos Rückmeldung; `zaehlung.txt` selbst lag der Sitzung nicht vor, die übrigen Zeilen (Zahl der Adressen, höchste Last je Host) stehen deshalb nicht hier.

| Rang (60 s gleitend) | Hosts | Anfragen im Lauf | in 60 s gleitend | gleichzeitig |
|---|---|---|---|---|
| 1 | **38** | **2 772** | **464** | **13** |
| 2 | 1 | **823**, vor allem Kacheln | **314** | 2 |
| 4 | nicht übermittelt | **2 346** | nicht übermittelt | nicht übermittelt |

**Was daraus folgt [A aus M]:**

- **Höchste Last je Adresse:** 464 Anfragen in 60 s an eine Adresse mit 38 Hosts, rund dreimal so viel wie in A13 (147 bei 23 Hosts, nur Nachprobe). Jetzt zählen alle Schritte des Laufs, und mehr Hosts liegen auf der Adresse.
- **Rang 2 ist ein einzelner Host** mit 314 Anfragen in 60 s bei nur 2 gleichzeitig. 2 gleichzeitig ohne Abstand passt zur Prüfung der Kacheln (`display_policy` mit `probe=False`: 2 Verbindungen, `min_interval_s` 0); laut Otto sind die 823 Anfragen des Hosts im Lauf vor allem Kacheln. Die Gruppierung nach F1–F12 ändert hier nichts: Der Host hat schon heute 2 Plätze.
- **Grenze der Adresse allein reicht nicht:** Für Rang 1 senkt sie die 13 gleichzeitigen auf 2, aber nicht das Tempo; mit kurzen Antworten schaffen 2 Verbindungen ohne Abstand weiter Hunderte Anfragen in der Minute. Daraus folgt F13 (§7b).
- **CDN und Shared Hosting (Otto, 07.12.2026):** Unter den geteilten Adressen liegen auch S3-Buckets und GitHub Pages. S3-Buckets haben eine eigene Zeile in `hosts.yaml` und werden nach §3.3 nicht gruppiert; GitHub Pages ist ein CDN und wird nur langsamer. **Keine Ausnahme nötig;** `address_separate` bleibt leer.

## 7. Fragen

**F1 — Schlüssel und Auflösung?**
1. Die Adresse, zu der verbunden wird, aus der Auflösung, die `gateway` vor jeder Anfrage ohnehin macht; Caches wie heute (5 s in `api`, `tiler`, `readers`; System in `discovery`); IPv6 mit voller Adresse **(Empfehlung)**
2. Ein eigener Cache der Gruppen (z. B. 300 s, wie Scrapys `dnscache`) mit der kleinsten IPv4 der Menge als Schlüssel: stabiler bei Round Robin, aber der Schlüssel kann von der Adresse der Verbindung abweichen
3. wie 1, IPv6 nach /64 gruppiert

**F2 — Welche Hosts werden gruppiert (CDN, Shared Hosting)?**
1. Nur auf Wegen mit gelisteten Hosts und nur Hosts ohne eigene Zeile in `hosts.yaml`; dazu Ausnahmeliste `address_separate` in `hosts.yaml`, anfangs leer, Otto pflegt sie nach der Zählung **(Empfehlung)**
2. Alle Hosts aller Wege, Ausnahmen nur über die Liste (auch S3 und Kataloge)
3. Nur ausdrückliche Gruppen mit Namensmustern in `hosts.yaml` (z. B. `www.geoportal-*.de`), keine Auflösung; neue Fälle bleiben unerkannt
4. CDN-Netze aus veröffentlichten Listen der Anbieter ausnehmen (müssten regelmäßig abgerufen und gepflegt werden)

**F3 — Welche Grenze gilt für eine Adresse?**
1. Jede Anfrage bringt die Grenze ihres Hosts mit; bei Mitgliedern auf denselben Vorgaben ist das die strengste. Keine Liste der Mitglieder nötig **(Empfehlung)**
2. Die strengste aller bekannten Mitglieder (braucht eine Tabelle Host → Adresse in Postgres)
3. Ein fester Wert für alle Adressen in `display_rules.yaml` (z. B. 2 Verbindungen, 1 s)

**F4 — Unterbrecher und `Retry-After` der Adresse?**
1. Unterbrecher der Adresse nur für Fehler des Servers (keine Verbindung, Zeitüberschreitung, `429`, `502`–`504`), `500` nur für den Host; `Retry-After` schiebt Host und Adresse **(Empfehlung)**
2. Unterbrecher der Adresse für dieselben Fehler wie beim Host
3. Kein Unterbrecher der Adresse, nur Takt und Plätze

**F5 — Steht die Adresse als Schlüssel in Postgres?**
1. Ja, als `addr:<adresse>` in `earthx_source_host` und `earthx_source_lease`, ohne Migration; nie in Log, Ausgabe oder Bericht; Kommentar der Migration 022 im README nachgetragen. Die Adressen öffentlicher Server sind kein Personenbezug [A] **(Empfehlung)**
2. Ein HMAC der Adresse mit einem gemeinsamen Schlüssel aller Dienste (neues Secret in `compose.env`, M6-06)
3. Ein HMAC mit Tagesschlüssel wie M6-16 E2 (wartet auf M6-16; Takte beginnen täglich neu)

**F6 — Wie plant der Lauf mit Adressen?**
1. Anzeige-Lauf plant Budget und Blöcke in Arbeit je Adresse (`Gateway.address_of`, eine Auflösung je Host und Lauf); `address_busy` zählt nie für den Schutz und verbraucht keinen Versuch; Linkprüfung und Dateiprüfung nur diese Regel **(Empfehlung)**
2. Nur die Regel für `address_busy`, Planung weiter je Host (Lauf hängt bei großen Gruppen bis zum Budget)
3. Wie 1, auch für Linkprüfung und Dateiprüfung

**F7 — Werden die Aufträge des `worker` in dieser Aufgabe an `hosts.yaml` gebunden?**
1. Nein: eigene Aufgabe nach PR 2, zusammen mit dem Schlüssel der Adresse für die Download- und Wandel-Aufträge der Anzeige (Umbau des Wegs Kind → Aufseher); keine Bedingung für V7 **(Empfehlung)**
2. Ja, in PR 2 (über 400 Zeilen, drei Module mehr)
3. Ja, als dritter PR dieser Aufgabe

**F8 — Was kommt ins Log?**
1. Zwei Zahlen je Anfrage (`gateway_wait_ms`, `gateway_address_hosts`); bei der Pause einer Adresse eine Zeile mit dem auslösenden Host und der Zahl der Hosts. Nie Adresse, Schlüssel oder Hash **(Empfehlung)**
2. Nichts Neues
3. Eine pseudonyme Kennung der Adresse (HMAC) je Zeile, um Gruppen im Log zu verfolgen (gegen „keine Hashes“)

**F9 — Löst der Zählblock Namen auf, und ist das mit „nur über `gateway`“ vereinbar?**
Nach meiner Lesart ja: Die Auflösung läuft durch `earthx.gateway.resolve_host`, also durch `gateway` selbst, und es geht keine HTTP-Anfrage an eine Quelle. Sie ist aber eine DNS-Anfrage je Host von deinem Rechner aus, außerhalb eines Laufs. Deshalb frage ich:
1. Auflösen im Container über `gateway.resolve_host`, nur Hostnamen aus dem Protokoll, je Host einmal (Block in §6) **(Empfehlung)**
2. Nicht auflösen: der Block zählt nur je Host und übernimmt die drei Zahlen aus `anzeige.md` (nur der Anzeige-Lauf)
3. Auflösen mit `Resolve-DnsName` auf dem Rechner (nicht über `gateway`)

**F10 — Hostnamen der Gruppen in der Zählung?**
1. Eigene Datei `gruppen-hosts.txt`, nur Hostnamen, keine Adresse, nur für Otto (wie `info.txt` in A13) **(Empfehlung)**
2. Nur Zahlen; CDN-Gruppen erst, wenn sie auffallen

**F11 — Direkte Rasterblöcke im `tiler` (A14, GDAL, Platz je Prozess)?**
1. `ReadSlots` bekommt einen Zähler je Adresse für gruppierte Hosts, Anteil je Prozess wie beim Host; in PR 1 **(Empfehlung)**
2. Nicht in dieser Aufgabe; nur die Wege über den Client von `gateway`

**F12 — Wo steht die Entscheidung als ADR?**
1. Nachträge in `adr/0025` §6.2 (Abstand je Host) und `adr/0039` §8.4, mit PR 1 bzw. PR 2 **(Empfehlung)**
2. Eigenes ADR 0044 „Takt je Adresse“ vor PR 1

**F13 — Mindestabstand für gelistete Hosts ohne eigene Zeile in `hosts.yaml`?** (neu nach §6a, Rechnung und Quellen in §7b)
1. 1 s je Host und damit je Adresse (F3) in **allen Schritten des Harvest-Laufs**: Probe, Prüfung der Kacheln, Probeanfrage und Nachprobe, Linkprüfung, Dateiprüfung. Neu ist das nur für die Prüfung (heute 0 s); die anderen haben schon 1 s. Die Kachelroute der Nutzer bleibt ohne Abstand und hält nur die Plätze (2 je Adresse); die Abfrage hat schon 1 s. Budget unverändert. In PR 2 **(Empfehlung)**
2. Wie 1, auch für die Kachelroute (eine Kartenansicht mit 12–20 Kacheln bräuchte 12–20 s)
3. Kein Mindestabstand, nur die Plätze (Stand nach F1–F12)
4. Ein größerer Abstand wie die Vorgaben von Nutch (5 s) oder Heritrix (mindestens 3 s): Rang 1 bräuchte 2,3 bzw. 3,9 h, also 3 bzw. 4 Läufe

## 7a. Antworten Otto (05.12.2026 und 07.12.2026)

- **F1–F12 = 1** (jeweils die Empfehlung). Damit gilt §3 wie geschrieben; die Schnitte und Modelle aus §4 bleiben.
- **F7:** Die Folgeaufgabe heißt „Aufträge des `worker` an `hosts.yaml`“ und kommt **vor dem öffentlichen Betrieb (M6-11)**; für V7 ist sie keine Bedingung (§3.7).
- **F9:** Die Auflösung im Zählblock über `gateway.resolve_host` ist freigegeben.
- **NUTCH-1713:** von Otto geprüft, in §2 eingetragen.
- **Zählung:** Otto ließ den Block nach dem Harvest vom 06.12.2026 laufen; Zahlen in §6a.
- **F13 = 1 (07.12.2026):** 1 s je Host und Adresse in allen Schritten des Harvest-Laufs für Hosts ohne eigene Zeile in `hosts.yaml` (neu nur für die Prüfung der Kacheln); die Kachelroute der Nutzer bleibt ohne Abstand, mit 2 Plätzen je Adresse. Umsetzung in PR 2; Budget unverändert (§7b.2).
- **F14–F18 (08.12.2026, zu PR 1, §11):** F14 = 1 (TLS-Fehler nur für den Host), F15 = 1 (`500` weder zählen noch zurücksetzen), F16 = 1 (Adresse im GDAL-Weg des `tiler`, in PR 2 / QS-1b), F17 = 1 (erst Takt der Adresse, dann des Hosts, im Wechsel; §3.1 nachgeführt), F18 = 1 (Plätze bei gemischten Grenzen in PR 2 beobachten, keine Änderung).

## 7b. F13: Rechnung und Stand der Technik

### 7b.1 Dauer des Anzeige-Laufs mit 1 s [A aus M]

`gateway` hält den Abstand von Start zu Start (`_space`). Mit 1 s je Adresse gehen höchstens 60 Anfragen in der Minute an eine Adresse; antwortet sie langsamer als 1 s, bestimmt in der Probe (1 Verbindung) die Antwortzeit das Tempo.

| Gruppe | Anfragen im Lauf | heute in 60 s | mit 1 s in 60 s | Dauer mit 1 s (Untergrenze) | Anteil am Budget (60 min) |
|---|---|---|---|---|---|
| Rang 1 (38 Hosts) | 2 772 | 464 | ≤ 60 | 2 772 s ≈ **46 min** | 77 % |
| Rang 4 | 2 346 | — | ≤ 60 | 2 346 s ≈ **39 min** | 65 % |
| Rang 2 (1 Host) | 823 | 314 | ≤ 60 | 823 s ≈ **14 min** | 23 % |

- **Ein Lauf reicht für beide Gruppen,** solange die Antworten im Mittel unter 1 s bleiben. Bei 1,3 s im Mittel bräuchte Rang 1 rund 60 min und erreicht das Ende des Budgets.
- **Was nicht fertig wird, wartet:** Nach dem Ende des Budgets startet der Lauf keinen Block mehr (`display_run.py`, Prüfung von `deadline` vor jedem Block) [P]; die übrigen bleiben fällig und kommen im nächsten Lauf. Ob sie dabei als „ohne Antwort“ für den Schutz je Host zählen, prüft PR 2 im Code und im Test; sie dürfen es nicht.
- **Der Anzeige-Lauf wird länger:** Er läuft parallel über alle Adressen, seine Dauer bestimmt die größte Gruppe, also künftig rund 46–60 min statt der heutigen Dauer [A]. Der Harvest-Lauf auf dem Server (Timer 20:15 UTC, M6-10) verträgt das; `budget_minutes` deckelt ihn.

### 7b.2 Muss das Budget angepasst werden?

**Nein [A, P].** `display_queue.host_cap` rechnet schon heute mit mindestens 1 s je Anfrage (`PROBE_INTERVAL_S`) und 8 Anfragen je Eintrag: 3 600 s ÷ 8 s = 450 Einträge je Host und Lauf. Nach F6 = 1 gilt dieselbe Formel je Adresse. Mit 1 s Abstand stimmt die Annahme der Formel dann auch für die Prüfung; bisher war sie dort zu vorsichtig. `budget_minutes` 60 und `max_per_host` 500 bleiben. Es gibt keinen Puffer: Eine Adresse mit vollen 450 Einträgen füllt das Budget genau. Endet der Lauf regelmäßig am Budget, ist `budget_minutes` der Hebel (Otto); heute ist das nicht nötig.

### 7b.3 Stand der Technik

| Werkzeug | Vorgabe für den Abstand | Stand | Quelle |
|---|---|---|---|
| Apache Nutch | `fetcher.server.delay` **5,0 s** zwischen zwei Anfragen an denselben Server („might get overridden by a Crawl-Delay“, gilt bei `fetcher.threads.per.queue` = 1); `fetcher.server.min.delay` 0 s bei mehr Threads je Warteschlange | geprüft [S], 07.12.2026 | `apache/nutch` master, `conf/nutch-default.xml` |
| Scrapy | `DOWNLOAD_DELAY` Vorgabe **0** („Minimum seconds to wait between 2 consecutive requests to the same domain“, zufällig gestreut durch `RANDOMIZE_DOWNLOAD_DELAY`); `CONCURRENT_REQUESTS_PER_DOMAIN` 8; AutoThrottle startet mit 5 s und zielt auf 1 Anfrage zugleich je Website (`AUTOTHROTTLE_TARGET_CONCURRENCY` 1,0); die Doku rät, erst die Verbindungen auf 1 zu senken und dann den Abstand zu erhöhen | geprüft [S], Fassung 2.13.0, 07.12.2026 | `scrapy/scrapy` 2.13.0, `docs/topics/settings.rst`, `docs/topics/autothrottle.rst` |
| Heritrix 3 | im Standardprofil `delayFactor` 5,0 (fünfmal die Dauer der letzten Anfrage), `minDelayMs` **3 000**, `maxDelayMs` 30 000, `Crawl-delay` bis 300 s | geprüft [S], 07.12.2026 (Werte als Kommentar der Vorgaben im Profil) | `internetarchive/heritrix3` master, `engine/src/main/resources/org/archive/crawler/restlet/profile-crawler-beans.cxml` |
| RFC 9309 | regelt `Crawl-delay` nicht; `gateway` liest ihn trotzdem (bis 30 s) | Vorwissen, nicht abgerufen | RFC 9309 |
| Plattform heute | 1 s je Host für Probe, Linkprüfung, Dateiprüfung, Abfrage, Vektor-Download (`adr/0025` §6.2, A4, A13); 0,25 s für den Pyramidenbau (Fair Use der FSDI) | [P] | `display_run.py`, `linkcheck.py`, `propose.py`, `gateway/pacer.py` |

**Einordnung [A]:** 1 s liegt unter den Vorgaben von Nutch (5 s) und Heritrix (≥ 3 s), die für breites Crawling ganzer Websites gedacht sind, und über Scrapys 0. Für die Plattform ist 1 s der Wert, den alle anderen Schritte schon halten; die Prüfung ist die Ausnahme. Mit 1 s je Adresse (F3) bekommt ein Server mit 38 Hosts zusammen dieselbe Last wie ein Host. Ein größerer Abstand (Option 4) verteilt Rang 1 auf mehrere Läufe, ohne dass ein Anbieter das verlangt hat; wer mehr will, sagt es per `Crawl-delay` oder `429`, und beides hält `gateway` schon ein.

## 8. Risiken [A]

- **CDN fälschlich gruppiert:** langsamer, nie mehr Last (§3.3). Gegenmittel `address_separate`; die Zählung zeigt Gruppen.
- **Kachelroute für eine Gemeinde langsamer:** 2 Verbindungen je Adresse statt je Host. Heute ein Nutzer; mit vielen Nutzern zählt `busy` aus A13 §15.1 auch für Adressen. Nachsehen, wenn M6 Nutzerzahlen hat.
- **Laufzeit:** Die rund 2 450 Brandenburger WMS aus A3 brauchen bei 1 s je Adresse und 8 Anfragen je Eintrag rund 5,4 h; mit Budget je Adresse sind das 6 Läufe statt einem. Das ist der Zweck.
- **Round Robin:** Ein Name mit mehreren Adressen wird schwächer gebremst als einer mit einer (§3.2). Zeigt die Zählung so eine Gruppe mit hoher Last, F1 Option 2.
- **DNS-Last der Planung:** eine Auflösung je Host und Lauf zusätzlich, bei Tausenden Hosts Tausende Anfragen an den Resolver von Docker; gleich viele wie die erste Anfrage je Host heute ohnehin [A].

## 9. Dokumente, die sich bei der Umsetzung ändern

| Dokument | Änderung | PR |
|---|---|---|
| `adr/0025` §6.2, `adr/0039` §8.4 | Nachtrag nach F12 | PR 1, PR 2 |
| `KLAERUNGEN.md` B13 | Nachtrag: `hosts.yaml` hat die Liste `address_separate` (Hosts gelisteter Einträge, eine Zeile je Host gilt nur für `hosts`) | PR 2 |
| `backend/earthx/catalog/migrations/README.md` | Schlüssel `addr:` in den Tabellen von 022 | PR 1 |
| `deploy/proxy/about/crawler.html` | ein Satz zur Adresse (§3.8) | PR 2 |
| `docs/go-live.md` V7 | „Takt je Adresse gebaut (PR 1 und PR 2 in `main`), Zählung nach dem nächsten Harvest“ | PR 2 |
| `docs/plans/m6/m6-11-ausgehende-ip.md` §9 | Verweis auf die Folgeaufgabe §3.7, vor dem öffentlichen Betrieb | PR 2 |
| `docs/ENTSCHEIDUNGSLOG.md` | Antworten F1–F12; je PR eine Zeile | dieser PR und beide |

## 10. Quellen

**Im Repo (P):** wie „Grundlage“.

**Extern (S):** `apache/nutch` (`conf/nutch-default.xml`, `src/java/org/apache/nutch/fetcher/FetchItem.java`, `CHANGES.md`) und `scrapy/scrapy` (`docs/topics/settings.rst` Tag 2.13.0, `docs/news.rst`, `scrapy/core/downloader/__init__.py`, `scrapy/resolver.py`), `internetarchive/heritrix3` (`IPQueueAssignmentPolicy.java`, Wiki „Processor Settings“), je über GitHub gelesen am 05.12.2026 (Subagent `researcher`). NUTCH-1713 von Otto im Planungs-Chat geprüft (05.12.2026). **Nicht erreicht aus der Sitzung:** `issues.apache.org`, `docs.scrapy.org`; RFC 9309, RFC 3484/6724 und `gai.conf(5)` aus Vorwissen, nicht abgerufen.

## 11. Umsetzung PR 1 (QS-1a, 08.12.2026)

**Gebaut** (Draft-PR [#543](https://github.com/oscipal/earthX/pull/543), Branch `claude/eloquent-feynman-rvv0w7`):

| Teil | Datei | Stand |
|---|---|---|
| `Policy.group_by_address` (bool, sonst `ValueError`), `Policy.address_separate` (Hostnamen wie die Allowlist, mit Subdomains; IP, leer, Muster, `addr:…` und eine einzelne Zeichenkette abgelehnt), `Policy.groups_by_address(host)` | `gateway/policy.py` | gebaut |
| Schlüssel `addr:<adresse>` in einer Schreibweise (`address_key`, `check_address_key`; Fehlertext ohne Wert); `HostCoordinator.report` mit `trigger` und `hosts` | `gateway/coordinator.py` | gebaut |
| `AddressBusy` (Unterart von `HostResting`, `reason = "address_busy"`, `paused`), Text nennt nur den Host | `gateway/errors.py` | gebaut |
| `ReadSlots.slot(host, address)` / `aslot(host, address)`: Platz je Adresse nach dem des Hosts, jede Anfrage mit der Grenze ihres Hosts; Warteschlange streng in Reihenfolge, eine Anfrage mit Grenze 1 wird nicht überholt (F11) | `gateway/slots.py` | gebaut |
| `Gateway`: Plätze Host → Adresse (Prozess, dann Koordinator), Takte je Versuch erst Adresse, dann Host, im Wechsel neu genommen, bis einer nach dem Warten auf den anderen sofort frei ist (F17), `AddressBusy` über 60 s mit und ohne Koordinator und nach 4 Runden, Bericht an die Adresse nach §3.4, `address_of(host)` (gibt einen Wert `AddressGroup` zurück, der vergleichbar ist und nichts von der Adresse ausgibt; `None` ohne Gruppe), Log-Felder `gateway_wait_ms` und `gateway_address_hosts` | `gateway/client.py` | gebaut |
| Koordinator: Schlüssel `addr:` unverändert an die Funktionen von 022, Logzeilen `source address paused` / `source address answers again` mit `host` (auslösender Host), `address_hosts`, `pause_s`; Zeilen zu Plätzen einer Adresse nur mit `scope: address` | `catalog/source_hosts.py` | gebaut |
| Hülle `_SharedTurns` reicht `trigger` und `hosts` weiter (sonst bräche die Kachelroute, sobald PR 2 dort gruppiert) | `api/map_image_route.py` | gebaut |
| Nachtrag Schlüssel `addr:` | `catalog/migrations/README.md` | geschrieben |
| Nachtrag nach F12 | `adr/0025` §6.2 | geschrieben |
| Tests §5.1 | `tests/earthx/gateway/test_address_turns.py` (Attrappen, virtuelle Zeit für zwei gleichzeitige Anfragen), `tests/integration/test_source_addresses.py` (Postgres der Sitzung, eigene Hosts und Adresse je Test), Fangwerte in `tests/test_log_canaries.py` | grün; Gegenprobe ohne Gruppierung im Client: 18 Tests rot; mit der Reihenfolge aus §3.1 in Fassung 4 (Host, dann Adresse, einmal): 4 Tests rot, darunter `Crawl-delay` und Pause des Hosts |

**Antworten Otto (08.12.2026):** F14–F18 jeweils 1 (§7a); F14, F15 und F17 waren schon so umgesetzt, F16 und F18 gehören zu PR 2. Ohne Gruppierung in der `Policy` ändert sich für keinen Aufrufer etwas; in `main` gruppiert nach PR 1 noch niemand.

**Befund aus dem Review (`reviewer`, 08.12.2026), Abweichung von §3.1 in Fassung 4 (mit F17 = 1 angenommen, §3.1 nachgeführt):** Mit der Reihenfolge „Takt des Hosts, dann Takt der Adresse“ gilt der Takt des Hosts für den Moment seiner Reservierung, gesendet wird aber erst nach dem Warten auf die Adresse. Zwei Anfragen an einen Host mit `Crawl-delay` 5 s, die beide auf eine belegte Adresse warten, gingen dann 1 s auseinander hinaus; eine Pause des Hosts, die während des Wartens auf die Adresse beginnt, würde nicht gesehen. Beides lockert eine Grenze des Anbieters und widerspricht §3.9. Umgesetzt ist deshalb F17 Option 1. Ohne Koordinator und ohne `Retry-After` gibt es weiterhin keinen Unterbrecher je Adresse (wie beim Host); „`Retry-After` schiebt beide“ gilt mit Koordinator. Antworten `4xx` (auch `421`) gelten der Adresse als Erfolg und setzen ihre Fehlerfolge zurück, wie beim Host.

**Übergabe an PR 2 (QS-1b):**

- Politiken `display_policy`, `map_image_policy`, `link_policy`, `file_policy` setzen `group_by_address=True` und `address_separate` = Hosts mit eigener Zeile in `hosts.yaml` ∪ Liste `address_separate` aus `hosts.yaml` (Lader in `catalog/hosts.py`).
- Planung je Adresse mit `Gateway.address_of(host)`: gleiche Werte heißen gleiche Adresse; `None` heißt eigene Gruppe. Der Wert darf in keine Ausgabe (`display.json`, `anzeige.md`, `linkcheck.json`); der Fangwert-Test bekommt diese Dateien in PR 2.
- `AddressBusy` fangen, bevor `HostResting` gefangen wird (sonst ruht der Host für den Lauf): Ergebnis `address_busy`, zählt nie für den Schutz je Host oder Profil und verbraucht keinen Versuch (§3.6). `paused=True` heißt nur, dass die Pause der Adresse während des Wartens begann; eine schon laufende Pause zeigt sich als Takt über 60 s (`paused=False`). Beides ist `address_busy`.
- Log-Felder: `gateway_wait_ms` (ganze ms, Wartezeit auf Plätze und Takte; die Plätze zählen beim ersten Versuch eines Schritts) und `gateway_address_hosts` (Hosts auf der Adresse, die **dieser Prozess** bisher gesehen hat, über alle Gateways; `null` ohne Gruppe). Die Zählung §6 bleibt unverändert.
- F16 = 1: Adresse im GDAL-Weg des `tiler` an `ReadSlots` geben, wie in F16 Option 1 beschrieben.
- F18 = 1: Warten der Probe auf einen Platz der Adresse neben der Kachelroute beobachten; Änderung nur nach neuer Frage.
- F13 = 1 (1 s für die Prüfung der Kacheln in `display_policy`), Infoseite, `KLAERUNGEN.md` B13, `go-live.md` V7, M6-11 §9, `adr/0039` §8.4 laut §9.
- Andere Implementierungen von `HostCoordinator`, die eine gruppierende `Policy` bekommen, müssen `report(..., trigger=, hosts=)` annehmen (heute nur `PostgresHostCoordinator` und `_SharedTurns`).
- `AddressGroup` verbirgt die Adresse in `repr` und `str`, nicht in `dataclasses.asdict`, `vars` oder `pickle`: nie in eine Ausgabe geben.
- Offen, nicht Teil dieser Aufgabe: `AddressRejected` (Host löst nicht oder auf eine nicht öffentliche Adresse auf) nennt die Adresse im Fehlertext, seit vor PR 1; `address_of` kann ihn werfen. Ein Aufrufer, der den Text in einen Bericht schreibt, muss das vermeiden; eine Änderung von `errors.py` dazu wäre eine eigene Aufgabe zu M6-16.

Die Fragen F14–F18 sind beantwortet (§7a, jeweils Option 1).

**F14 — Zählt ein TLS-Fehler für den Unterbrecher der Adresse?** (§3.4 nennt „keine Verbindung“; ein TLS-Fehler ist eine Verbindung, deren Zertifikat oder Protokoll für **einen** Namen nicht passt)
1. Nein, nur für den Host (so umgesetzt) **(Empfehlung)**: Ein Zertifikat gehört zu einem Namen; eine Site mit abgelaufenem Zertifikat soll ihre Nachbarn nicht pausieren.
2. Ja, wie jede Transportstörung.

**F15 — Was macht ein `500` mit dem Unterbrecher der Adresse?** (§3.4: „zählt nur für den Host“)
1. Weder zählen noch zurücksetzen: die Adresse wird für diesen Versuch nicht gefragt (so umgesetzt) **(Empfehlung)**: strenger, weil Zeitüberschreitungen anderer Hosts dazwischen weiterzählen.
2. Als Erfolg der Adresse, der ihre Fehlerfolge zurücksetzt (der Server hat geantwortet).

**F16 — Wer gibt im `tiler` die Adresse an `ReadSlots` (direkte Rasterblöcke über GDAL, A14)?** `ReadSlots` kann es seit PR 1 (F11); `readers.limits.read_slot` und `CogReader` kennen nur den Host, und GDAL löst selbst auf. §4 weist das Durchreichen keinem PR zu.
1. PR 2: `read_slot` nimmt die Adresse aus der Prüfung (`check_url` in `cog.asset_path`) mit, wo die `Policy` des Prozesses gruppiert; die Regel „kein zweiter Platz derselben Adresse im selben Kontext“ wie bei Hosts; wo mehrere Plätze in einem Block genommen werden (`read_slots`, `api/pass_filter.py`), erst alle Hosts, dann alle Adressen, sortiert, sonst warten zwei Anfragen aufeinander **(Empfehlung)**
2. Eigene Folgeaufgabe nach PR 2 (direkte Rasterblöcke bleiben bis dahin je Host)
3. Nicht nötig, weil die Politik dieses Wegs nicht gruppiert wird (dann bleibt F11 ohne Aufrufer)

**F17 — Reihenfolge der Takte (Abweichung von §3.1, aus dem Review)?**
1. Erst der Takt der Adresse, dann der des Hosts; musste die Anfrage auf den einen warten, wird der andere neu genommen, bis einer sofort frei ist. Höchstens 4 Runden und zusammen höchstens 120 s Warten (so lange wie vorher Takt und Restpause eines Hosts); ein Takt, der das überschritte, wird nicht genommen, die Anfrage endet als `AddressBusy`. Ein Host ruht nur, wenn er selbst pausiert ist; ein bloß voller Takt des Hosts hinter einer belegten Adresse ist `address_busy`. Ein so aufgegebener Takt verfällt (nur langsamer, auch für die Nachbarn auf der Adresse; ein Host mit `Crawl-delay` und mehreren Anfragen zugleich endet daher öfter als `address_busy`, PR 2 plant mit einer Anfrage je Host zugleich in der Probe). `Crawl-delay` und Pause des Hosts gelten genau wie heute, `AddressBusy` am Anfang kostet keinen Takt des Hosts (so umgesetzt) **(Empfehlung)**
2. Reihenfolge aus §3.1 und danach den Zeiger des Hosts auf „Start + max(Abstand, `Crawl-delay`)“ schieben und die Pause des Hosts erneut prüfen; mit Koordinator braucht das eine neue Funktion in einer Migration
3. Reihenfolge aus §3.1 ohne Ausgleich (lockert `Crawl-delay` und Unterbrecher je Host unter Last; nicht zulässig nach §3.9)

**F18 — Plätze einer Adresse in Postgres bei gemischten Grenzen (für PR 2)?** `earthx_source_acquire` vergibt den niedrigsten freien Platz. Eine Anfrage mit Grenze 1 (Probe) braucht Platz 1, eine mit Grenze 2 (Kachelroute) nimmt ihn zuerst, und das Fragen nach einem Platz hat keine Reihenfolge; die Probe kann an einer Adresse, an der auch Kacheln laufen, lange warten. Im Prozess (`ReadSlots`) wird sie dagegen nicht überholt. Wirkt erst, wenn PR 2 beide Wege gruppiert.
1. In PR 2 beobachten: Das Warten auf einen Platz bleibt ohne Frist wie beim Host; die Probe läuft im Harvest, die Kachelroute bei Nutzern, sie treffen sich selten **(Empfehlung)**
2. Neue Migration: Grenze n vergibt die Plätze von n abwärts, so dass Platz 1 zuletzt belegt wird
3. Frist für das Warten auf einen Platz der Adresse, danach `AddressBusy` (Änderung in `catalog/source_hosts.py`, ohne Migration)

## 12. Umsetzung PR 2 (QS-1b, 08.12.2026)

**Gebaut** (Branch `claude/qs-1b-takt-je-adresse-aufrufer`, Draft-PR [#545](https://github.com/oscipal/earthX/pull/545)):

| Teil | Datei | Stand |
|---|---|---|
| `address_separate` in `hosts.yaml` (leer) und Lader `HostLimits`, `load_address_separate`, `address_separate_of`; geprüft: Schreibweise, keine IP, kein Muster, keine Doppelten, kein Host mit eigener Zeile | `catalog/hosts.yaml`, `catalog/hosts.py`, `catalog/registry.py`, `catalog/datasets.py` | gebaut |
| `display_policy`, `link_policy`, `file_policy`, `map_image_policy` gruppieren; `address_separate` = Hosts mit Zeile ∪ Liste | `discovery/display_run.py`, `linkcheck.py`, `propose.py`, `readers/mapimage.py`, `api/map_image_route.py` | gebaut |
| F13: `display_policy` mit 1 s Mindestabstand; ein Host mit eigener Zeile (auch seine Subdomain, die 1 s bekommt, weil nur der genaue Name die Zeile findet) **ohne** Intervall bleibt in der Prüfung der Kacheln bei 0 (kein Abstand, den die Zeile nicht kennt); die Kachelroute der Nutzer bleibt ohne Abstand | `discovery/display_run.py` | gebaut |
| Planung je Adresse: lauf-weiter Cache `AddressPlans` (jeder Host einmal), Warteschlange mit Kappe je Adresse, in der Probe, `HEAD` und der Info höchstens ein Block je Adresse zugleich, in der Prüfung der Kacheln höchstens die Verbindungen des Hosts (2); Blöcke, die nach dem Budget nicht mehr starten, haben kein Ergebnis | `discovery/display_addresses.py`, `display_queue.py`, `display_*.py` | gebaut |
| `AddressBusy` vor `HostResting` gefangen: `address_busy`, in `UNANSWERED`, `TRANSIENT` und `NOT_UNANSWERED`, zählt nie für den Schutz, verbraucht keinen Versuch; Link-Prüfung, `check_file` und Kartenbild ebenso | `discovery/display_fetch.py`, `catalog/display_checks.py`, `linkcheck.py`, `propose.py`, `readers/mapimage.py` | gebaut |
| F16: Adresse im GDAL-Weg: `AssetPath.source_address()`, `read_slot(host, address)`, `read_slots(places)` (Hosts zuerst, dann Adressen, sortiert), `ReadSlots.slot(host, address)` | `readers/cog.py`, `readers/limits.py`, `gateway/slots.py`, `processing/tile.py` | gebaut; **wirkt erst**, wo die Politik des Prozesses gruppiert (`policy_from_registry` des `tiler` tut das noch nicht) |
| `Gateway.address_of` fragt Hosts mit eigener Zeile und ungültige URLs nicht erst auf | `gateway/client.py` | gebaut |
| Infoseite: geteilte Adressen und Prüfung der Kacheln (2 Verbindungen, 1 s) | `deploy/proxy/about/crawler.html` | gebaut |
| Tests | `tests/catalog/test_address_separate.py`, `tests/earthx/discovery/test_address_run.py`, `test_address_busy.py`, `tests/earthx/readers/test_limits_addresses.py`, Schutz in `tests/integration/test_display_run_maps.py`; angepasst `test_crawler_page`, `test_linkcheck`, `test_propose` | grün |

`address_separate` bleibt leer: Ob ein Host (CDN) eigene Takte bekommt, entscheidet Otto nach der Zählung (`gruppen-hosts.txt`), nicht dieser PR.

**F19 (Wirkung von F16), beantwortet: nicht in diesem PR, Folgeaufgabe QS-2 (unten):** Der GDAL-Weg gibt die Adresse jetzt an `ReadSlots`, aber `policy_from_registry` des `tiler` setzt `group_by_address` nicht; bis dahin ändert sich dort nichts (kein Schaden, kein Gewinn).
1. Eigene Folgeaufgabe „`tiler` gruppiert“ nach der ersten Zählung mit PR 2 **(Empfehlung)**: Erst sehen, wie viele Hosts sich eine Adresse teilen.
2. Im selben PR; der Richtwert von 400 Zeilen ist ohnehin überschritten.

**F18 (beobachten, nicht ändern):** Der Block `takt-adresse-wartezeit` liest nur `protokoll.txt` des jüngsten Harvest-Laufs und zählt je `gateway_kind` die Zeilen mit `gateway_address_hosts` ≠ `null` und die Wartezeit `gateway_wait_ms` (Median, 95 %, Höchstwert, Zahl über 10 s). Er löst nichts auf und schreibt keine Hostnamen. Die Kachelroute der Nutzer steht nicht im Protokoll des Laufs; gemischte Grenzen zeigen sich dort nur, wenn die Probe lange wartet.

**Erwartet nach dem nächsten Harvest:** (1) `takt-adresse-zaehlung`: je Adresse gleichzeitig höchstens 2 Verbindungen (1 in der Probe) und Minuten über 60 Anfragen an eine Adresse nahe 0 (F13 = 1 s). (2) `takt-adresse-wartezeit`: Wartezeit der Probe im Median unter 1 s; Zeilen über 10 s selten. Zeigt sich Gegenteiliges, ist das die Frage F18 Option 2 oder 3, nicht eine Änderung in diesem PR.

Aufruf (Nummer dieses PR):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 545 -Name takt-adresse-wartezeit
```

<!-- local-check:takt-adresse-wartezeit -->
```powershell
# Takt je Adresse: Wartezeit auf Plaetze und Takte im letzten Harvest-Lauf, nur aus seinem protokoll.txt. Liest nur.
$ErrorActionPreference = 'Continue'
$utf8 = New-Object System.Text.UTF8Encoding $false
$root = Split-Path -Parent $out
$runs = @(Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}_\d{4}$' -and (Test-Path -LiteralPath (Join-Path $_.FullName 'protokoll.txt')) } | Sort-Object Name)
if ($runs.Count -eq 0) { throw 'Kein Harvest-Lauf mit protokoll.txt in earthx-ausgaben gefunden' }
$run = $runs[$runs.Count - 1]
Write-Host ('Lauf: ' + $run.Name)
foreach ($name in @('wartezeit.txt', 'wartezeit.py')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$py = @'
import collections, json, sys

waits = collections.defaultdict(list)
shared = collections.Counter()
lines = collections.Counter()
with open('/lauf/protokoll.txt', encoding='utf-8', errors='replace') as f:
    for line in f:
        line = line.strip()
        if not line.startswith('{') or 'gateway request' not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get('message') != 'gateway request':
            continue
        kind = d.get('gateway_kind') or '-'
        lines[kind] += 1
        if d.get('gateway_address_hosts') is not None:
            shared[kind] += 1
        if isinstance(d.get('gateway_wait_ms'), (int, float)):
            waits[kind].append(d['gateway_wait_ms'])
if not lines:
    print('FEHLER keine Zeile gateway request im Protokoll')
    sys.exit(2)

def at(values, share):
    return values[min(len(values) - 1, int(len(values) * share))] if values else 0

text = ['Zeilen gateway request: %d, mit gateway_address_hosts: %d' % (sum(lines.values()), sum(shared.values()))]
for kind, count in sorted(lines.items()):
    w = sorted(waits[kind])
    text.append('  %s: Zeilen %d, mit Gruppe %d, Wartezeit ms: Median %d, 95%% %d, Hoechst %d, ueber 10 s: %d' % (
        kind, count, shared[kind], at(w, 0.5), at(w, 0.95), w[-1] if w else 0, sum(1 for v in w if v > 10000)))
with open('/aus/wartezeit.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(text) + '\n')
print('\n'.join(text))
'@
[System.IO.File]::WriteAllText((Join-Path $out 'wartezeit.py'), $py, $utf8)
$lauf = $run.FullName + ':/lauf:ro'
$aus = $out + ':/aus'
docker compose --profile harvest run --rm --no-deps -T --entrypoint python -e PYTHONPATH=/app -v $lauf -v $aus harvest /aus/wartezeit.py 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
if ($code -ne 0) { throw "Wartezeit endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath (Join-Path $out 'wartezeit.txt'))) { throw 'wartezeit.txt fehlt' }
```
<!-- /local-check -->

Erwartet: `wartezeit.txt` mit Zahlen je Art, ohne Host und ohne Adresse; Exit-Code 0.

**Befunde des Reviews (`reviewer`, 08.12.2026) und Antworten Otto (08.12.2026):**

- **F20 = 1, umgesetzt:** In der Linkprüfung wird `address_busy` nicht gespeichert; das alte Ergebnis bleibt, der Link bleibt fällig, der Bericht zählt ihn als „ohne Platz an einer geteilten Adresse“ (`LinkRun.busy`, `address_busy` in `linkcheck.json`). Grund: Ein gespeichertes `address_busy` hätte veröffentlichte Einträge verborgen, wenn eine geteilte Adresse pausiert und kein Host die Zahl des Schutzes erreicht. Test: `tests/integration/test_link_checks.py` (ohne die Änderung rot).
- **F19 = nicht in diesem PR:** siehe QS-2.
- **S1 gebaut:** `test_no_file_of_a_run_and_no_log_line_names_an_address` (`tests/earthx/discovery/test_address_run.py`): Probe und Linkprüfung über ein Gateway, das Hosts nach der Adresse einer Attrappe gruppiert; `display.json`, `anzeige.md`, `linkcheck.json`, die Zusammenfassung und die Logzeilen enthalten weder Adresse noch `addr:`.

### QS-2 (Folgeaufgabe, fällig vor dem öffentlichen Betrieb) — erledigt mit M6-26 (#571, #572)

**Nachtrag 2026-12-17:** gebaut mit M6-26 PR 2 ([#572](https://github.com/oscipal/earthX/pull/572), `plans/m6/m6-26-worker-und-kacheln-takt.md` §2.5a, §2.6a). `policy_from_registry` gruppiert (F19; heute ohne Wirkung, weil jeder Host eines vollen Eintrags eine Zeile hat); Mosaik ab der zweiten Szene nimmt alle Plätze mit `read_slots`; beide Filter nehmen `slot(host, address)`. Dazu halten die Anzeige-Aufträge des `worker` den Takt der Adresse über den Aufseher in Postgres (Schlüssel `addr:…`, ohne Migration). Der Verklemmungstest mit gegenläufigen Reihenfolgen besteht seit QS-1b (`test_limits_addresses.py`), für die Kacheln ergänzt (`test_tile_address_places.py`).

Zusammen mit „Aufträge des `worker` an `hosts.yaml`“ (M6-11 §9):

- Kachelroute der Nutzer nach Adresse gruppieren (`policy_from_registry` des `tiler` setzt heute `group_by_address` nicht; F16 aus QS-1b wirkt erst dann).
- Reihenfolge der Plätze, wo Dateien nacheinander geöffnet werden (`processing/tile.py`: `OperatorTileReader`, Mosaik ab der zweiten Szene): Adresse gehalten, Host gewünscht, Verklemmung möglich.
- `api/pass_filter.py` und `api/aoi_cloud_filter.py` nehmen nur `slot(host)` ohne Adresse.

### Backlog

- ~~Verklemmungstest für `read_slots` mit gegenläufigen Reihenfolgen von Host und Adresse~~ erledigt (`test_limits_addresses.py`; für die Kacheln `test_tile_address_places.py`, M6-26).
- Postgres-Simulation gemischter Grenzen (Probe mit Grenze 1 gegen Kachelroute mit Grenze 2, F18); bis dahin nur Beobachtung mit `takt-adresse-wartezeit`.

## 13. QS-4 Teil A: Befund aus dem Harvest-Lauf 19.12.2026 (Nachtrag 19.12.2026)

Text-Auftrag Otto vom 19.12.2026 (QS-4), Stufe B. Draft-PR [#587](https://github.com/oscipal/earthX/pull/587), Branch `claude/practical-lamport-w0xzpt`.

### 13.1 Befund [M, Ottos Zählung aus `protokoll.txt`]

- `data.geo.admin.ch`: 106 Anfragen in der Uhrzeitminute 2026-12-19T03:46, 114 in 60 s gleitend, gleichzeitig 1. Im ganzen Lauf 149 Anfragen an diese Adresse, davon 139 ohne `gateway_kind`, 7 `robots`, 3 `file`.
- Lauf vom 17.12.2026: dieselbe Form (96 in 60 s, ein Host).
- `ckan.govdata.de` bleibt bei 60 je Minute (Zeile mit 1 s); das ist richtig.

### 13.2 Ursache [P, wo nicht anders vermerkt]

1. **Der Abstand ist der Wert aus `hosts.yaml`, kein Weg ohne Takt.** `data.geo.admin.ch` hat dort `connections: 6`, `interval_s: 0.25`, seit Commit „Space FSDI at 0.25 s and BEV at 0.5 s, provisionally“ (M6-26 F9 = 1, Otto 17.12.2026, vorläufig, bis swisstopo antwortet; vorher 1.0). Gemergt mit [#571](https://github.com/oscipal/earthX/pull/571) am 17.12.2026 um 19:52. Der Lauf vom 17.12. begann um 21:56 (Branch `harvest/2026-12-17-2156`) und war damit der erste Lauf mit 0,25 s. Das erklärt, warum die Form erst dort auftritt [A aus P].
2. **Jeder Weg nimmt die Zeile:** Katalogseiten des Harvest, Items im Verify der Kandidaten und die Stichprobe der Linkprüfung über `harvest.source_policy`; Dateien im Verify über `propose.file_policy`; Links über `linkcheck.link_policy`; der Anzeige-Lauf über `display_run.display_policy`. Alle Wege laufen mit Koordinator über Postgres (`open_source_gateway`), also im Takt des Hosts. Ein Host mit eigener Zeile wird nach §3.3 Regel 2 nie nach Adresse gruppiert. Seine Adresse hat damit keinen eigenen Takt, es gilt der Takt des Hosts: 0,25 s, also bis zu 240 Anfragen je Minute.
3. **106 je Minute bei 1 gleichzeitig** passen zu einer Schleife, die eine Anfrage nach der anderen schickt (`propose._verify` ruft `fetch_items` und `check_file` nacheinander; die Seiten des Harvest und die Stichprobe der Linkprüfung ebenso): rund 0,57 s je Anfrage, also Antwortzeit plus Wartezeit bis zum nächsten 0,25-s-Takt [A]. Mit 1 s wären es höchstens 60 gewesen.
4. **Ohne `gateway_kind`:** Bis zu diesem PR nannte nur der Anzeige-Lauf seine Anfragen (`display_run.gateway_fetch`, dazu `robots`). Harvest, Verify (Items und Dateien), Linkprüfung, Register, Health-Check und `materialize` schickten ohne Art. Aus dem Code allein lässt sich nicht sagen, welcher dieser Wege wie viele der 139 schickte. Laut Lauf-README hat das Verify von `fsdi-stac` gut 60 Kandidaten geprüft (neu 8, geändert 2, kein lesbares Format 49, Verify gescheitert 1), je Kandidat eine Seite Items und je Datei `HEAD` und `Range`. Das passt zu einer Minute mit rund 100 Anfragen [A]. Die Zuordnung je Schritt zeigt der erweiterte Block (§13.5) schon für den Lauf vom 19.12.
5. **Die Erwartung in §6 und §12** („höchstens 60 Anfragen je Adresse in 60 s“) stammt aus der Zeit mit 1 s für `data.geo.admin.ch`. Sie gilt für Hosts ohne Zeile (Vorgabe 1 s, F13). Für einen Host mit Zeile gilt sie nur, wenn sein `interval_s` mindestens 1 s ist. QS-1 sagt einem Host mit eigener Zeile dessen Zeile zu, nicht 1 s (§3.3 Regel 2, §3.4).

### 13.3 Lösung (gebaut)

- **`Policy.kind`** (`gateway/policy.py`): ein kurzer Code des Wegs, geprüft wie das `kind` einer Anfrage (`KIND_CODE`). `gateway` loggt `gateway_kind` = Art der Anfrage, sonst Art der `Policy`. `robots` und ein ausdrücklich genanntes `kind` bleiben. Eine `Policy` ohne `kind` (Tests, `policy_from_env`) loggt wie bisher `null`.
- **Jeder Weg nennt seine Art:** `catalog` (`harvest.source_policy`), `items` (Items im Verify, an der Anfrage), `file` (`propose.file_policy`), `link` (`link_policy` und an den Anfragen der Stichprobe über `source_policy`), `register`, `health`, `materialize`, `display` (der Anzeige-Lauf nennt seine Anfragen weiter einzeln), `read` (`policy_from_registry`, `read_access_for`), `geocode`, `map_image`, `vector`.
- **Takt je Adresse auf jedem Weg:** neu gruppieren auch `harvest.source_policy`, `registers.root_policy`, `health.policy_for`, `materialize._policy_for` und die Politik der Ortssuche. §3.3 Regel 1 („nur die Wege mit gelisteten Hosts“) gilt damit für alle Wege; **Regel 2 bleibt**: Hosts mit eigener Zeile und `address_separate` behalten ihren eigenen Takt. Wirkung heute: Nur Wurzeln von Registern ohne Zeile, die sich eine Adresse teilen, warten jetzt aufeinander. Katalog, Health-Check und `materialize` lesen nur Hosts mit Zeile; dort ändert sich nichts.
- **Ausnahmen mit Grund**, im Guard-Test aufgezählt: `readers.access.read_access_for` (Aufträge lesen Hosts voller Einträge, jeder mit Zeile; die Takte hält der Aufseher, M6-26), `readers.vector_source._source_policy` (ein Host je Gateway; Host und Adresse hält der Aufseher, M6-26; ein zweiter Takt im Prozess ließ bei den Tests mit stehender Uhr jeden Abruf als `host_resting` enden) und die `Policy`-Objekte, die nichts senden (`api.intake`: Allowlist für `inspect_url` und `within`; `check_hrefs`, `process_gdal_options`).
- **Guard-Test** `backend/tests/earthx/test_every_way_paced.py`: (1) Er sucht im Syntaxbaum jede `Policy(...)` in `backend/earthx` außerhalb von `gateway`. Jede muss ein bekannter Weg mit `kind` und `group_by_address=True`, eine Ausnahme mit `kind` oder eine Prüfung ohne Senden sein; eine neue ist rot, bis sie eingeordnet ist. (2) Die Politik jedes Harvest-Schritts (Probe, Prüfung der Kacheln, Links, Dateien, Register) schickt über einen Gateway mit Attrappen zwei Anfragen an zwei Hosts ohne Zeile auf einer Adresse. Die zweite muss mindestens 1 s warten, und jede Zeile muss die Art des Schritts nennen. Der Katalog hält den Abstand seiner Zeile und nennt `catalog`. Gegenprobe: `file_policy` ohne Gruppierung und ohne `kind` → 2 Tests rot.
- **Nach dem Review (Subagent, 19.12.2026):**
  - Der laufende Teil zählt jetzt auch die Abrufe von `robots.txt` mit. Vorher blieb er für Probe, Kacheln, Links und Register grün, obwohl dort die Gruppierung fehlte: Hinter `robots.txt` von B hielt schon der eigene Abstand von B die Sekunde ein. Jetzt müssen alle Anfragen an die Adresse mindestens 1 s auseinanderliegen. Gegenprobe: `display_policy`, `link_policy` und `root_policy` ohne Gruppierung → 4 Tests rot.
  - Der Syntaxbaum wird ganz durchsucht. Erfasst werden auch `Policy(...)` auf Modulebene und `gateway.Policy(...)`. Jedes `replace(policy, …)`, das `group_by_address`, `address_separate`, `min_interval_s`, `host_intervals` oder `kind` setzt, ist ein eigener Eintrag mit Grund. Heute gibt es einen: `processing.raster_convert` gruppiert die Politik des Lesens.
  - Jeder Weg außer der Ortssuche muss `address_separate` setzen (§3.3 Regel 2). Ein Weg, der gruppiert, ohne die Hosts mit Zeile auszunehmen, wird rot.
  - `kind="robots"` ist für die Politik eines Wegs verboten: Mit diesem Wert trennt die Zählung `robots.txt` vom Weg.
  - **Register:** Seit `root_policy` gruppiert, kann eine Wurzel auf `AddressBusy` treffen, eine Unterart von `HostResting`. Bisher wurde das als Prüfung `resting` geschrieben und sperrte die Wurzel für 30 Tage (`RECHECK_DAYS`). Jetzt behält die Wurzel bei `AddressBusy` ihre alte Prüfung, bleibt fällig und wird in der Zusammenfassung als `address_busy` gezählt. `GuardClosed` und `NetResting` sind ebenfalls Unterarten von `AddressBusy`; sie buchen weiter `resting`, wie M6-30 es festlegt (`test_guard_closed.py`).
  - **Randfall, nicht geändert:** Leitet `robots.txt` einer Quelle auf einen fremden Host ohne Zeile um, nimmt auch dieser Abruf den Takt der Adresse. Ist sie in Postgres pausiert, endet der Lauf mit `host_resting`. Das ist so gewollt: Eine pausierte Adresse bekommt keine Anfrage. Mit QS-4 Teil B ([#588](https://github.com/oscipal/earthX/pull/588)) gilt dieser Fall als Pause, nicht als Fehler.
  - **Reichweite:** Für Katalog, Health-Check, `materialize`, Lesen und Ortssuche ändert die Gruppierung heute nichts. Alle ihre Hosts haben eine Zeile, und Regel 2 nimmt sie aus. Der Guard stellt sicher, dass jeder Weg den Takt der Adresse nimmt. Wie dicht eine Zeile in `hosts.yaml` taktet, prüft er nicht; das ist F21.
- **Angepasst:** `tests/catalog/test_address_separate.py`: Der Test „genau fünf Politiken gruppieren“ geht im Guard-Test auf. Das Register gruppiert jetzt und hält einen Host mit Zeile getrennt. `tests/compose/test_crawler_page.py`: Auch das Register gruppiert, der Text der Infoseite („Hosts not in this table that share one server address keep these limits together“) stimmt schon. Die Register-Tests (`test_registers.py`, `test_harvest_registers.py`) liefen mit einem `sleep`, bei dem keine Zeit vergeht. Mit dem Takt der Adresse warten ihre Wurzeln jetzt aufeinander, deshalb läuft ihre Uhr beim Warten weiter.
- **Nicht geändert:** `hosts.yaml`. `data.geo.admin.ch` bleibt bei 0,25 s (F9 = 1, „Änderung an `hosts.yaml` nur mit Ottos OK“). Nach dem nächsten Lauf sieht die Last auf dieser Adresse deshalb aus wie am 19.12., bis F21 beantwortet ist.

### 13.4 Frage

**F21 — Abstand für `data.geo.admin.ch` (und andere Hosts mit Zeile unter 1 s) im Harvest?** Hintergrund: api.geo.admin.ch nennt 20 Anfragen je Minute im 24/7-Schnitt als Fair Use, und die Nutzungsbedingungen der FSDI raten von hoher Bot-Last ab [S, Ottos Angabe im Auftrag, in der Sitzung nicht geprüft]. Ein Lauf schickt rund 150 Anfragen am Tag dorthin, im Tagesschnitt also weit unter 20 je Minute, aber in Spitzen über 100 je Minute. Betroffen ist auch `data.bev.gv.at` (0,5 s).

1. **Untergrenze 1 s auf den Wegen des Harvest** (Katalog, Items, Dateien, Links, Register, Anzeige-Lauf, Health-Check, `materialize`), auch für Hosts mit Zeile. Die Aufträge des `worker` und die Kacheln behalten die Zeile (F9: 0,25 s; G3). Der Lauf bleibt so bei höchstens 60 je Minute je Host, und die Aufträge bleiben so schnell wie nach F9. Umsetzung: `max(Zeile, 1 s)` in den Politiken der Harvest-Wege, im Guard-Test geprüft; etwa 30 Zeilen, in diesem PR **(Empfehlung)**
2. `hosts.yaml` für `data.geo.admin.ch` zurück auf 1,0 s, auf allen Wegen (nimmt F9 für die Aufträge zurück; Ausschnitte von swissALTI3D wieder rund viermal langsamer, M6-26 §0 Punkt 4)
3. Wie 1, aber 3 s für `data.geo.admin.ch` im Harvest (20 je Minute, die Fair-Use-Zahl als Spitze). Die rund 150 Anfragen dauern dann etwa 7,5 statt 2,5 min
4. Nichts ändern: 0,25 s gilt bis zur Antwort von swisstopo. Die Erwartung in §6 und §12 wird auf Hosts ohne Zeile beschränkt

### 13.5 Prüfblock für Otto

Der Block `takt-adresse-zaehlung` (§6) ist erweitert. Er ordnet jede Zeile `gateway request` dem Schritt des Laufs zu, nach der Zeile `== <Schritt>`, die `harvest-cycle.ps1` vor jede Ausgabe schreibt. Neu in `zaehlung.txt` und `zaehlung.json`:

- die Zahl der Anfragen ohne `gateway_kind`;
- je Schritt: Anfragen, davon ohne `gateway_kind`, höchste Last je Adresse (Uhrzeitminute, 60 s gleitend, gleichzeitig) und Anfragen je Art.

Wie bisher ohne Adresse und ohne Host. Schrittnamen nennen höchstens die Kennung einer Quelle (`harvest fsdi-stac`). Läuft er jetzt, zeigt er den Lauf vom 19.12. je Schritt, also welcher Weg die 139 Anfragen schickte.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 587 -Name takt-adresse-zaehlung
```

**Erwartet nach dem nächsten Harvest mit diesem PR:** „Anfragen ohne gateway_kind“ 0, in jedem Schritt; die Art je Schritt wie in §13.3. Nach F21 = 3 (§13.6) in den Schritten des Harvest: `data.geo.admin.ch` höchstens 20 in einer Uhrzeitminute und 60 s gleitend, jeder andere Host höchstens 60. „Je Adresse“ kann darüber liegen, wo mehrere Hosts mit eigener Zeile auf einer Adresse liegen (§3.3 Regel 2). Läuft zur selben Zeit ein Auftrag des `worker`, gelten für ihn weiter 0,25 s; im Protokoll des Harvest steht er nicht.

### 13.6 Antwort Otto (19.12.2026) und Umsetzung

**F21 = 3.** Auf allen Wegen des Harvest gilt für `data.geo.admin.ch` ein Abstand von mindestens 3 s (20 Anfragen je Minute, die Fair-Use-Zahl von api.geo.admin.ch). Für jeden anderen Host gilt mindestens 1 s, auch für Hosts mit eigener Zeile. Die Aufträge des `worker` und die Kacheln behalten `interval_s` aus `hosts.yaml` (0,25 s für `data.geo.admin.ch`, M6-26 F9 bleibt).

- **Wo die Werte stehen:**
  - Die **3 s stehen in `hosts.yaml`**, als neues, freiwilliges Feld `harvest_interval_s` der Zeile von `data.geo.admin.ch`. Der Lader nimmt nur Werte über 1 s bis 300 s an.
  - Die **Untergrenze 1 s steht im Code**, als `HARVEST_MIN_INTERVAL_S` in `catalog/hosts.py`.
  - Gründe: Ein Wert, der einen Betreiber betrifft, gehört in die Zeile dieses Hosts, neben `interval_s` und den Grund. Er ist dort öffentlich (Crawler-Seite) und ändert sich ohne Code. Die Untergrenze ist eine Regel für alle Hosts; ein Wert unter 1 s in `hosts.yaml` kann sie nicht unterlaufen.
- **Rechnung:** `harvest_interval(limit)` = das Größte aus 1 s, `interval_s` und `harvest_interval_s`. Ein Host ohne Zeile bekommt 1 s als `min_interval_s`.
- **Wege des Harvest** (alle mit `harvest_intervals` und `min_interval_s = HARVEST_MIN_INTERVAL_S`):
  - `harvest.source_policy` (Katalog; Items und Linkstichprobe laufen darüber);
  - `linkcheck.link_policy`;
  - `registers.root_policy`;
  - `propose.file_policy`;
  - `display_run.display_policy`, Probe und Prüfung der Kacheln, auch für die Planung der Warteschlange;
  - `health.policy_for`;
  - `materialize._policy_for`.
- **Keine Wege des Harvest**, sie behalten die Zeile:
  - `api.dependencies.policy_from_registry`, das Lesen der Aufträge;
  - `readers.mapimage.map_image_policy`, die Kacheln;
  - `build_geocoder`, die Ortssuche;
  - `readers.access`, `readers.vector_source` und die Aufträge in `jobs/source_hosts.py`.
- **Folgen:**
  - Die Prüfung der Kacheln hielt auf Hosts mit Zeile ohne `interval_s` (Buckets, earth-search) bisher keinen Abstand. Jetzt hält sie 1 s.
  - Die Linkprüfung schätzt die Dauer je Host jetzt mit demselben Abstand.
  - `materialize` von swissALTI3D braucht für bis zu rund 1 000 Suchen etwa 50 statt 17 Minuten [A, aus M5-08 §4.2].
  - Die rund 150 Anfragen des Harvest an `data.geo.admin.ch` dauern etwa 7,5 statt 2,5 Minuten.
  - Der Registry-Smoke nutzt die Politik des Health-Checks und hält damit denselben Abstand: 3 s für `data.geo.admin.ch`, sonst mindestens 1 s. Bei drei Anfragen je Eintrag kostet das nur Sekunden.
- **Koordination:** Harvest und `worker` buchen ihre Starts in derselben Zeile von `earthx_source_host`, jeder mit seinem eigenen Abstand. Zwei Anfragen des Harvest liegen trotzdem mindestens 3 s auseinander, denn jede Buchung schiebt den nächsten Start um ihren eigenen Abstand weiter. Ein Auftrag dazwischen fügt nur seine eigene Anfrage ein.
- **Guard-Test** (`test_every_way_paced.py`):
  - Jeder Weg des Harvest wird für Hosts mit Zeile 0,25 s, 0 s, ohne Abstand und mit `harvest_interval_s` 3 s gebaut, dazu für einen Host ohne Zeile. Unter 1 s ist rot, 3 s muss genau stimmen.
  - Ein neuer Weg muss sagen, ob er dem Harvest dient.
  - Der Katalog hält im Lauf mit Attrappen 1 s bzw. 3 s ein.
  - Gegenprobe: Katalog und Dateien mit dem alten Zeilenwert → 4 Tests rot.
  - Ein weiterer Test hält fest, dass die Kacheln 0,25 s behalten.
- **Crawler-Seite** (`deploy/proxy/about/crawler.html`): neue Spalte „Harvest spacing“ und ein Satz zur Untergrenze, die aus dem Code geprüft wird (`harvest.min_interval_s`).
