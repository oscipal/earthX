# M6-16 — Logs ohne Kennungen, Fristen

**Stand:** 06.12.2026, **Fassung 3** (Antworten Otto L1–L9 in §8a; PR 1 „Logs“ gemergt mit [#526](https://github.com/oscipal/earthX/pull/526); PR 2 „Fristen“ gebaut in Draft-PR [#527](https://github.com/oscipal/earthX/pull/527), Antworten dazu in §8b). Fassung 1 (Rückfragen) ist der erste Commit von #526.
**Aufgabe:** M6-16 laut `docs/plans/m6/m6-server-und-konten.md` §6, erweitert um die Befunde E1–E4, E6, E9 aus `docs/plans/m6/m6-14-datenschutz.md` §6 und die Zeile M6-16 in `docs/adr/0043-identitaet-und-konten.md` §10. **Stufe B**, höchstens zwei Draft-PRs auf `claude/`-Branches.
**Grundlage:**
- `m6-14-datenschutz.md`: §1a (D1, D2, D4, Zusatz), §2 (P1–P7, P15, P16, P20, P21), §6 (E1–E4, E6, E9).
- `adr/0043` §10 (Job-, Lauf-, Permalink- und Bündel-IDs im Pfad sind Rechte; nie Sitzungskennung, Cookie, Konto-Kennung oder E-Mail im Klartext; Logs des IdP).
- `adr/0034` §5.5 (Fangwert-Test), `adr/0042` §6.5 (Fristen 7 und 14 Tage).
- Code: `backend/earthx/logging.py` (`loggable_path`, `RequestIdMiddleware`), `backend/earthx/gateway/client.py` (`_log`, `_query_digest`), `gateway/policy.py` (`log_paths`), `jobs/cleanup.py`, `adapters/nominatim.py` (`_cache_key`), `adapters/federated_search.py`, `catalog/migrations/002`, `005`, `deploy/proxy/Caddyfile`, `deploy/proxy/check.sh`, `deploy/release.sh` (`dump`), `deploy/monitoring/watch.sh`, `heartbeat.sh`, `deploy/harvest-cycle.sh` (`redact`), `compose.prod.yaml`, `docs/betrieb.md`.
- Offene Draft-PRs am 05.12.2026: #522 (A14a Teil 1, `gateway/client.py`), #523 (A14a Teil 2, `compose.prod.yaml`), #524 (M6-22, `harvest-cycle.sh`, `betrieb.md`, M6-Plan §6, `m6-14` E10), #525 (M6-17a, Plan).

**In diesem PR:** der Plan (Fassung 1 mit den Rückfragen, Fassung 2 mit den Antworten und dem Stand des Baus) und PR 1 „Logs“ laut §4; PR 2 „Fristen“ folgt auf einem eigenen Branch.
**Grenzen:** Modulgrenzen bleiben; `gateway` bleibt der einzige Weg nach außen; keine reale Quelle (`adr/0002`), Fangwerte nur im Testcode und erkennbar unecht; keine Secrets, IPs, Hostnamen, Domain oder Konto-IDs im Repo oder PR, nur Variablen; nichts unter `frontend/` und `.github/`.

Belegstufen: **P** im Repo gelesen (mit Pfad), **M** in dieser Sitzung gemessen, **S** Vorwissen, nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **E1 (D1 = 1):** `loggable_path` und der Filter im Caddyfile bekommen dieselben Regeln. Neu sind Szene (`/items/<id>` → `/items/{itemID}`, auch in `/stac/…`), Kachel-`x`/`y` (→ `{x}/{y}`, Datensatz, Matrix-Set und Zoom bleiben), Auswahl eines Mosaiks oder einer Übersicht (→ `{selectionID}`) und der Punkt (`/point/<lon>,<lat>` → `/point/{lon},{lat}`). Der Proxy schreibt heute **alle** Kennungen im Pfad, auch Job-, Permalink-, Bündel- und Ergebnis-IDs (§2 B2); er bekommt deshalb den ganzen Regelsatz, nicht nur die Kacheln. Ein Gleichlauf-Test prüft beide gegen dieselbe Liste von Beispielpfaden.
2. **E2 (D2 = 1 mit Änderung):** `log_paths` ist ohne Einstellung **aus**; nur `harvester` und die Schritte des Harvest-Laufs schalten es über `EARTHX_GATEWAY_LOG_PATHS=on` ein. Statt des Pfads schreibt `gateway` `gateway_path_hmac`: HMAC-SHA256 mit einem **täglich wechselnden Schlüssel**, gekürzt auf 12 Hex-Zeichen wie `gateway_query_sha`. Bezeichnung überall **„pseudonym, nicht anonym“**. Vorschlag: ein Schlüssel je Prozess und UTC-Tag, nur im Speicher (L2, L3), derselbe auch für `gateway_query_sha` (L4).
3. **adr/0043 §10:** Job-, Permalink-, Bündel- und Ergebnis-IDs sind in `api` und `tiler` schon maskiert (`{jobID}` usw.). Vorschlag: maskiert lassen (L6). `run_id` ist ein interner Zähler (`bigint`), kein Recht, und steht nur im Log des `worker` (§2 B6). Sitzung, Cookie, Konto und E-Mail gibt es noch nicht; der Fangwert-Test sieht für sie und für Keycloak einen Platzhalter vor, den M6-17b füllt.
4. **E3:** Das Format der Request-ID wird nach L5 verengt (Vorschlag: genau 32 Hex-Zeichen in Kleinschreibung, wie `uuid4().hex`); der Fangwert-Test hält die Regel fest.
5. **E4 (D4 = 1):** Die stündliche Runde in `jobs/cleanup.py` löscht abgelaufene Zeilen von `earthx_search_cache` und `earthx_geocode_cache` in Batches. Der Schlüssel der Ortssuche wird ein HMAC mit einem Secret (L7).
6. **E6:** Frist für den lokalen Dump vor Migrationen nach L8 (Vorschlag: 14 Tage, eigener täglicher Timer wie M6-22).
7. **E9:** Tests, dass die Bodies der Herzschläge von `watch.sh` und `harvest-cycle.sh` keine Fangwerte enthalten (Pfad mit Kennung, IPv4, IPv6, Domain); `redact` in `harvest-cycle.sh` bekommt IPv6 und den Wert von `EARTHX_DOMAIN`, wenn der Test es verlangt.
8. **Fangwert-Test (`adr/0034` §5.5):** Fangwert-Szene, -Job-ID, -Request-ID und -Suchtext laufen durch `api`, `tiler`, `worker` (Kind), `gateway` und den Filter des Proxys; keine Logzeile enthält sie.
9. **Schnitt (L1):** PR 1 „Logs ohne Kennungen“ (dieser Branch: Plan, E1, E2, E3, Fangwert-Test), PR 2 „Fristen“ (neuer Branch: E4, E6, E9, Nachträge zu Fristen).

---

## 1. Umfang

| # | Befund | Was gebaut wird | PR |
|---|---|---|---|
| E1 | Kachelpfade mit Szene und `x`/`y` in den Logs von Proxy und `tiler` (P1, P2, P5) | Regeln in `loggable_path`; Filter im Caddyfile; Beispielpfade als eine Datei; Gleichlauf-Test; Prüfung in `check.sh` | 1 |
| E2 | `gateway_path` mit Kennungen (P6) | `log_paths` aus der Umgebung, Vorgabe aus; `gateway_path_hmac` mit Tagesschlüssel; `compose.prod.yaml` und `docker-compose.yml` für die Harvest-Dienste | 1 |
| E3 | Request-ID vom Client (P7) | Muster nach L5; Regel im Fangwert-Test | 1 |
| — | `adr/0043` §10 | nach L6; Platzhalter im Fangwert-Test für Sitzung, Cookie, Konto, E-Mail und Keycloak (M6-17b) | 1 |
| E4 | Caches ohne Aufräumen; Schlüssel der Ortssuche ohne Geheimnis (P15, P16) | zwei `DELETE` in `cleanup_batch`; HMAC mit Secret nach L7 | 2 |
| E6 | lokaler Dump ohne Frist in Tagen (P20) | nach L8 | 2 |
| E9 | „kein Nutzerdatum im Body“ nur als Kommentar (P21) | Tests mit Fangwerten; `redact` nachziehen, wo der Test es zeigt | 2 |

Nicht im Umfang: Logs von Keycloak (M6-17a/M6-17b; hier nur der Platzhalter), Fristen 7 und 14 Tage (bleiben nach D1 = 1), Sicherung mit Object Lock (E5, M6-12 Teil B und M6-08), Jobliste im Browser (E7, geht mit M6-18 auf, Otto 05.12.2026), Harvest-Ausgaben (E10, M6-22).

---

## 2. Befund [P]

- **B1 `loggable_path`** (`backend/earthx/logging.py`) ersetzt Kennungen in `/processing/jobs/`, `/processing/permalinks/`, `/processing/bundles/`, `/results/` (Ergebnis des `tiler`) und `/listed/…` (Karte, Klick, Legende, Vektor, Stil). **Nicht** ersetzt werden die Routen des `tiler` [M, OpenAPI des `tiler` in dieser Sitzung]:
  - `/collections/{dataset}/items/{item}/…` (Kacheln, `tilejson.json`, `info`, `statistics`) und `/stac/collections/{c}/items/{item}` in `api` (Szene);
  - `/…/tiles/{tileMatrixSetId}/{z}/{x}/{y}[.{format}]` unter `items`, `mosaic`, `overview` und `results` (Ort);
  - `/collections/{dataset}/mosaic/{selection}/…` und `/overview/{selection}/…`: die Kennung ist der SHA-256 über Datensatz und Szenenliste (`catalog/mosaic_selection.py`, `selection_id`), aus aufzählbaren Szenen also zurückzurechnen [A];
  - `/collections/{dataset}/items/{item}/point/{lon},{lat}`: **Koordinaten im Pfad**.
- **B2 Proxy** (`deploy/proxy/Caddyfile`, Snippet `redacted`): kürzt die IP, schneidet die Query ab, löscht Kopfzeilen. Der Pfad bleibt ganz: Das Access-Log (7 Tage) enthält heute auch Job-, Permalink-, Bündel- und Ergebnis-IDs, nicht nur Kacheln. Das sind Rechte (wer die ID hat, hat das Ergebnis, `adr/0043` §10) [A].
- **B3 `gateway`** (`gateway/client.py`, `_log`): `gateway_path` steht im Log, wenn `Policy.log_paths` an ist; die Vorgabe ist an (`policy.py`), aus nur bei Kartenbildern und Vektorquellen (`readers/mapimage.py`, `readers/vector_source.py`). `gateway_query_sha` ist ein HMAC mit `_QUERY_DIGEST_KEY`, einmal je Prozessstart erzeugt, ohne Wechsel. Rund 20 Stellen bauen eine `Policy` selbst (`api/intake.py`, `api/dependencies.py`, `readers/`, `discovery/`); eine Vorgabe aus der Umgebung trifft sie alle, ohne jede Stelle anzufassen [A].
- **B4 Request-ID:** übernommen bei `^[A-Za-z0-9-]{1,64}$`, sonst neu (`uuid4().hex`). Weder Frontend noch Proxy noch `api` (zum `tiler`) schicken eine mit [P, Suche nach `x-request-id` in `frontend/src`, `deploy/`, `backend/earthx`]; die Übernahme dient nur fremden Clients. Ein Client kann so einen eigenen Text (etwa einen Namen mit Bindestrichen) in jede Logzeile bringen [A].
- **B5 Caches:** kein `DELETE` außerhalb der Tests (`002_search_cache.sql`, `005_geocode.sql`, Index auf `expires_at` vorhanden). Der Schlüssel der Ortssuche ist SHA-256 über den normalisierten Text (`nominatim._cache_key`), der der Suche SHA-256 über Datensatz, `bbox`, Zeit und Geometrie (`federated_search.search_fingerprint`). Bei der Suche verrät der **Inhalt** der Zeile die Fläche ohnehin (Treffer mit Koordinaten); ein HMAC als Schlüssel brächte dort nichts, das Aufräumen schon [A]. Bei der Ortssuche ist der Inhalt ein Ergebnis der Quelle, der Schlüssel aber der einzige Weg zum Suchtext.
- **B6 Lauf-ID:** `run_id` ist `bigint GENERATED ALWAYS AS IDENTITY` und verlässt die Datenbank nie (`006_jobs.sql`, Kommentar oben). Der `worker` schreibt sie in fünf Zeilen (`"run": run_id`). Mit ihr kommt niemand an ein Ergebnis; nach außen trägt der Lauf die `result_id` (maskiert). „Lauf-IDs“ in `adr/0043` §10 trifft deshalb erst die Freigabe je Lauf (M5-48), nicht den Bestand [A].
- **B7 Dump vor Migrationen** (`deploy/release.sh`, `dump`): `pg_dump -Fc` nach `/var/lib/earthx/release/dumps/`, `umask 077`, `KEEP_DUMPS=2`; gelöscht wird nur beim nächsten Release mit Migration, eine Frist in Tagen gibt es nicht. Die age-Identität der Sicherung liegt auf demselben Server (`earthx-backup.sh`, `backup/age_identity`); eine Verschlüsselung mit age schützt den Dump also nicht gegen jemanden mit Zugang zum Server, nur gegen eine Kopie der Platte ohne das Secret-Verzeichnis [A].
- **B8 Herzschläge:** `watch.sh` schreibt Befundzeilen mit Diensten, Mounts, Geräten und Zahlen; `harvest-cycle.sh` schreibt `FEHLER in <Schritt> (Exit n), Lauf <Zeit>` bzw. `BELEGT …` und filtert seine Zeilen mit `redact` (URLs, IPv4, Hex ab 16 Zeichen, Hostnamen mit einer festen Liste von Endungen). IPv6 und Hostnamen mit anderen Endungen fängt `redact` nicht [A]. Tests: `backend/tests/test_deploy_watch.py`, `test_harvest_cycle_script.py`.
- **B10 Annahme eines Auftrags** (beim Bau gefunden [M], Suche nach `extra=` mit Kennungen in `backend/earthx`): Die Warnung „no version for an input“ (`api/intake.py`, `_warn_no_version`) schrieb die Szene als `order_item` im Klartext. Seit PR 1 steht dort `order_item_hmac` mit dem Tagesschlüssel (§3.2). `order_recipe_id` in „order accepted“ und „job placed“ bleibt (bestätigt Otto 05.12.2026: zufällig, 128 Bit, keine Route liest über sie, Ablauf 7 Tage): Die Rezept-ID gibt keinen Zugriff auf ein Ergebnis und ist die Kennung, die ein Bug-Report nennt (`adr/0014` F15); `test_processing_route.py` hält fest, dass die Job-ID dabei nicht im Log steht. Die anderen Zeilen nennen Anzahlen, keine Kennungen (`processing/core.py` `scenes` ist eine Zahl).
- **B9 Prüfung des Proxys:** `deploy/proxy/check.sh` läuft im gepinnten Caddy-Image (`compose.check.yaml`, `network_mode: none`), nicht in der CI. In dieser Sitzung läuft kein Docker-Daemon [M]; die Prüfung mit dem echten Caddy macht Otto mit dem Block in §7.

---

## 3. Entwurf

### 3.1 E1: eine Regel, zwei Orte

**Regeln** (Reihenfolge wie geschrieben; jede Zeile wird auf den Pfad ohne Query angewandt):

| Pfad (Beispiel) | Zeile im Log |
|---|---|
| `/collections/<d>/items/<szene>/tiles/WebMercatorQuad/12/1/2.png` | `/collections/<d>/items/{itemID}/tiles/WebMercatorQuad/12/{x}/{y}.png` |
| `/collections/<d>/items/<szene>/WebMercatorQuad/tilejson.json` | `/collections/<d>/items/{itemID}/WebMercatorQuad/tilejson.json` |
| `/collections/<d>/items/<szene>/point/1.5,2.5` | `/collections/<d>/items/{itemID}/point/{lon},{lat}` |
| `/collections/<d>/mosaic/<auswahl>/tiles/WebMercatorQuad/9/3/4` | `/collections/<d>/mosaic/{selectionID}/tiles/WebMercatorQuad/9/{x}/{y}` |
| `/collections/<d>/overview/<auswahl>/tiles/…` bzw. `/overview/tiles/…` | `{selectionID}` bzw. ohne Auswahl; `x`/`y` wie oben |
| `/results/<id>/tiles/WebMercatorQuad/14/5/6.png` | `/results/{resultID}/tiles/WebMercatorQuad/14/{x}/{y}.png` |
| `/stac/collections/<d>/items/<szene>` | `/stac/collections/<d>/items/{itemID}` |
| Jobs, Permalinks, Bündel, `/listed/…` | wie heute in `loggable_path` |

`<d>` (Datensatz), Matrix-Set, Zoom und Endung bleiben. Die Beispiele im Test sind synthetisch (Fangwerte), die Werte oben nur zur Form.

**Eine Liste, zwei Prüfungen:**
- `deploy/proxy/log-paths.txt`: je Zeile `Pfad<TAB>erwartete Zeile`, alle Routen von `api` und `tiler` mit Kennung, dazu Pfade ohne Kennung, die gleich bleiben müssen (`/collections/<d>/overview/tiles/…`, `/processing/jobs/{jobID}/results/result.tif`, `/datasets/<d>`).
- **Python:** `backend/tests/test_log_paths_match.py` prüft `loggable_path` gegen die Liste und liest die Muster aus dem Filter im Caddyfile, übersetzt die Ersetzung (`${1}` → `\g<1>`) und prüft auch sie gegen die Liste. Die Muster bleiben dafür in der gemeinsamen Teilmenge von RE2 (Go) und `re` (Python): kein Lookbehind, keine Rückverweise im Muster. `_hide_result_id` (heute mit Blick zurück auf `{jobID}`) wird dafür eine Regel, die nur `/results/` am Anfang des Pfads oder nach einem `root_path` trifft [A, beim Bau prüfen].
- **Caddy:** `check.sh` ruft jeden Pfad der Liste über den Proxy auf und vergleicht `request>uri` im Access-Log mit der erwarteten Zeile. Damit gilt die Liste auch für den echten Filter. Mehrere Ersetzungen auf einem Feld gehen nach Vorwissen über den Filter `multi_regexp` (seit Caddy 2.7) [S, nicht geprüft]; `check.sh` beweist es im gepinnten Image 2.11.9 (§7).
- Ein Test prüft außerdem, dass jede Route aus der OpenAPI von `api` und `tiler` mit `{…}` im Pfad in der Liste vorkommt; eine neue Route mit Kennung fällt so auf.

**Gebaut (PR 1):** 14 Regeln als `PATH_RULES` in `backend/earthx/logging.py`, Ersetzung in der Schreibweise von Go (`${1}`), für Python umgeschrieben. Das Snippet `redacted` im Caddyfile trägt dieselben Paare Wort für Wort nach dem Abschneiden der Query (`test_log_paths_match.py` vergleicht beide). `_hide_result_id` ist die Regel `(^|[^}])(/results/)…`: Sie trifft `/results/<id>` überall außer direkt hinter `{jobID}`. Die Liste hat 54 Pfade; die OpenAPI-Prüfung umfasst auch `worker` und `harvester` (dort nur `/health`). Ein Pfad von 64 kB läuft durch alle Regeln in unter 2 s.

### 3.2 E2: `gateway_path_hmac`

- `Policy.log_paths` bekommt die Vorgabe aus `EARTHX_GATEWAY_LOG_PATHS` (`on` = an, sonst aus), gelesen wie `user_agent_from_env`; ausdrücklich gesetzte Werte (Kartenbilder, Vektorquellen: `False`) bleiben.
- `compose.prod.yaml`: `EARTHX_GATEWAY_LOG_PATHS: "on"` im Anker `x-harvest-step` und im Dienst `harvester`; `docker-compose.yml` ebenso für den Harvest-Lauf auf Ottos Rechner. `api`, `tiler`, `worker` setzen nichts. `backend/tests/compose/test_compose_prod.py` prüft genau diese Verteilung.
- Neues Modul `backend/earthx/gateway/day_key.py` (nach L2/L3): `digest(data: bytes) -> str`, HMAC-SHA256 mit dem Schlüssel des aktuellen UTC-Tags, 12 Hex-Zeichen. Bei L2 = 1 hält der Prozess `(tag, schlüssel)`; ist der Tag ein anderer, erzeugt er `secrets.token_bytes(32)` neu und lässt den alten fallen. Python überschreibt den alten Speicher nicht; er ist nur ohne Verweis [A]. Kein Log, keine Datei, kein Rückgabewert enthält den Schlüssel.
- `_log`: bei `log_paths` an `gateway_path` wie heute; sonst `gateway_path_hmac = digest(path)` und kein `gateway_path`. Nach L4 auch `gateway_query_sha = digest(query)`.
- **Konflikt mit #522** (A14a, `client.py`: `get`, `_send`, `_attempt`, neue Klasse `_Head`): andere Stellen als `_log` und `_query_digest`. Erwartet wird höchstens ein Konflikt in den Importen; wer zuerst gemergt wird, gewinnt, der andere zieht nach.

### 3.3 E3: Request-ID

Nach L5 = 1: `_VALID_REQUEST_ID = ^[0-9a-f]{32}$`. Eine ID in anderem Format wird ersetzt, nicht abgelehnt (wie heute). Tests: eine eigene ID wird übernommen, Großbuchstaben, 31 oder 33 Zeichen, Bindestriche und Nicht-ASCII werden ersetzt.

### 3.4 Fangwert-Test

`backend/tests/test_log_canaries.py` (gebaut in PR 1). Fangwerte sind erkennbar unecht, enthalten `fangwert` und stehen nur im Testcode und in `deploy/proxy/log-paths.txt` (`adr/0034` §5.5). Gesucht wird ohne Rücksicht auf Groß- und Kleinschreibung in jeder JSON-Zeile, wie der Prozess sie schreibt (`JsonFormatter`, alle Stufen).

| Fall | Weg | Fangwerte |
|---|---|---|
| Pfade | jeder Pfad der Liste per `GET` an `api`, `tiler`, `worker` und `harvester`, dazu `DELETE` und `POST` auf einen Job; Antwort beantwortet oder abgelehnt | Szene, Auswahl, Ergebnis, Job, Permalink, Bündel, `listed`; Zahl der Zeilen `request handled` = Zahl der Requests |
| Request-ID | Kopfzeile `X-Request-ID: fangwert-request-id-0000` bei jedem Request | kommt nicht ins Log; die Antwort trägt eine neue ID aus 32 Hex-Zeichen (außer bei 500, die Starlettes äußerste Schicht ohne Kopfzeile schickt) |
| Proxy | die Regeln des Caddyfile (Python-Übersetzung, §3.1) auf jeden Pfad der Liste | wie Pfade |
| `gateway` | Abruf einer Szene mit Suchtext in der Query, `EARTHX_GATEWAY_LOG_PATHS` nicht gesetzt | Szene, Suchtext; die Zeile trägt `gateway_path_hmac` |
| Ortssuche | `geocode` mit Fixture-Antwort über `gateway` (`MockTransport`) | Suchtext; die Zeile trägt `gateway_query_sha` |
| `worker` | das echte Kind (`spawn`, Log auf stdout wie im Betrieb) auf einer synthetischen Szene und auf einer fehlenden Datei | Szene (Kennung und Adresse) in stdout und stderr |
| Annahme | `test_intake.py`: Warnung ohne Version | Szene nur als `order_item_hmac` (B10) |

Tageswechsel, zwei Prozesse, Kind nach `fork` und „Schlüssel in keiner Ausgabe“ (Hex, Base64, `repr`) prüft `backend/tests/earthx/gateway/test_day_key.py`; `log_paths` nur bei genau `on` `test_client.py`.
**Platzhalter (`adr/0043` §10, M6-17b):** `LATER = {"session cookie", "account id", "email", "keycloak log"}`, jeweils mit „M6-17b“; ein Test prüft nur, dass jeder Eintrag eine Aufgabe nennt. Kein übersprungener Test; M6-17b ersetzt die Einträge durch Fälle. *Nachtrag M6-17b (08.12.2026):* `LATER` ist durch `ELSEWHERE` ersetzt: Sitzung, Konto und E-Mail prüft `backend/tests/integration/test_account_log_canaries.py`, die Logs von Keycloak die Probe in `docs/plans/m6/m6-17b-konten-backend.md` §5.1.

### 3.5 E4: Caches

- `cleanup_batch`: zwei `DELETE … WHERE cache_key IN (SELECT … WHERE expires_at < clock_timestamp() ORDER BY expires_at LIMIT %s)` wie bei `earthx_stats_cache`; `CleanupResult` bekommt `searches` und `places`, `total` zählt sie mit.
- Ortssuche nach L7 = 1: `_cache_key` = HMAC-SHA256 mit dem Secret aus `EARTHX_GEOCODE_KEY_FILE` (Datei `geocode/cache_key`, 32 zufällige Bytes, M6-06). Neu: Eintrag in `compose.prod.yaml` (`secrets:`, nur `api`), `deploy/check-secrets.sh`, `docs/betrieb.md` §9.1. Ohne Datei (Laptop, CI) ein zufälliger Schlüssel je Prozessstart: Der Cache trifft dann nur bis zum Neustart. Alte Zeilen mit SHA-256-Schlüssel trifft niemand mehr; sie laufen nach höchstens 30 Tagen ab und gehen mit der Runde.
- **Gebaut (PR 2):** wie oben. Das Secret heißt **S23** (S18–S22 vergibt M6-17a). Die Datei muss 64 Zeichen `0-9a-f` haben (`openssl rand -hex 32`); eine unlesbare Datei oder eine Datei in anderer Form schaltet die Ortssuche ab, die Warnung nennt nur die Variable. `check-secrets.sh` prüft die Form. Die Logzeile der Runde nennt nur Zahlen (`searches`, `places`).

### 3.6 E6: Dump vor Migrationen

Nach L8 = 1 mit Ergänzung: höchstens **14 Tage** und höchstens **zwei** Dumps. `deploy/release.sh` behält wie heute die letzten zwei; zusätzlich wird jeder Dump gelöscht, dessen Zeit im Namen älter als 14 Tage ist. #524 (M6-22) ist gemergt, also hängt das tägliche Löschen am Timer `earthx-harvest-prune.timer` statt an einer eigenen Unit. `docs/betrieb.md` §4.1 und §14. Test mit gestellter Zeit.

**Gebaut (PR 2):** eigenes Skript `deploy/dump-prune.sh`, als erstes `ExecStart` in `earthx-harvest-prune.service` (vor `harvest-prune.sh`; scheitert es, gilt die Unit als gescheitert). Das Alter zählt nach der Zeit im Namen; ein `.partial` geht nur nach der Frist; Links werden nie verfolgt oder gelöscht, andere Namen bleiben. Ausgabe nur Zahl und Größe, je Ordner eine Zeile (`Dumps (release): …`). **Dumps von Keycloak** (M6-17a F12): Sie liegen in `dumps/keycloak/`; ein zweites `ExecStart` ruft dasselbe Skript mit `EARTHX_DUMPS=/var/lib/earthx/release/dumps/keycloak` auf (`Dumps (keycloak): …`, ein fehlender Ordner ist kein Fehler). Täglich löscht nur `dump-prune.sh`, kein `release.sh --expire-dumps`.

### 3.7 E9: Herzschläge

- `test_deploy_watch.py`: ein Lauf mit Befunden, bei dem Dienstname, Mount und Meldung Fangwerte tragen (Pfad mit Szene, IPv4, IPv6, Domain aus `EARTHX_DOMAIN`), und die Bodies an beide Herzschläge und an ntfy.sh ohne sie.
- `test_harvest_cycle_script.py`: ein Schritt endet mit einer Fehlermeldung voller Fangwerte; `herzschlag.txt` und der Body enthalten keinen, das Journal keine Adresse und keine Domain. Fehlen IPv6 oder die Domain in `redact`, kommen sie dazu (Domain als Wert aus `EARTHX_DOMAIN`, nicht als Text im Repo). Szenen und Datensätze öffentlicher Kataloge darf das Journal nennen (Antwort 1 = 1 zu #527, §8b): Der Harvest-Lauf berührt keine Nutzerdaten, und eine Regel für Kennungen träfe dort auch Datensatz-IDs.
- **Konflikt mit #524** (M6-22, `finish()` in `harvest-cycle.sh`): andere Stelle als `redact`; kein Konflikt erwartet.
- **Gebaut (PR 2):** Die Tests zeigten beide Lücken. `watch.sh`: Mount-Punkte, `--extra-disk` und Meldungen von mdadm trugen alle vier Fangwerte in die Bodies und an ntfy.sh; jede Zeile geht jetzt durch `scrub` (IPv4 und IPv6 → `<ip>`, Domain → `<domain>`, Hex ab 16 Zeichen → `<hex>`, Wörter ab 20 Zeichen mit einer Ziffer → `<id>`; Wörter von smartd ohne Ziffer bleiben). Die Tests liegen in `test_deploy_watch.py` und, für den Harvest-Lauf, in `test_deploy_harvest.py`, wo der Lauf echt mit gestellten Werkzeugen läuft. `harvest-cycle.sh`: Body und `herzschlag.txt` waren frei; ins Journal kamen IPv6 und eine Domain mit einer Endung außerhalb der Liste, `redact` ersetzt beide jetzt.

---

## 4. Schnitt und Dateien

**PR 1 „Logs ohne Kennungen“** (Branch `claude/sweet-curie-2m74wg`, dieser Draft-PR):

| Datei | Änderung |
|---|---|
| `backend/earthx/logging.py` | Regeln §3.1, Muster der Request-ID |
| `backend/earthx/api/intake.py` | B10: `order_item_hmac` |
| `deploy/proxy/Caddyfile`, `check.sh`, neu `log-paths.txt`; `compose.check.yaml` (Datei einbinden) | Filter, Prüfung |
| `backend/earthx/gateway/policy.py`, `client.py`, neu `day_key.py` | E2 |
| `compose.prod.yaml`, `docker-compose.yml` | `EARTHX_GATEWAY_LOG_PATHS` für Harvest |
| Tests: `test_logging.py`, neu `test_log_paths_match.py`, neu `test_log_canaries.py`, `earthx/gateway/test_client.py`, neu `earthx/gateway/test_day_key.py`, `earthx/api/test_intake.py`, `earthx/api/test_download_route.py` (Request-ID im neuen Format), `compose/test_compose_prod.py` | |
| `docs/betrieb.md` (§13, neu §15), M6-Plan §6, `m6-14` (E1–E3), Entscheidungslog | Nachträge |

Schätzung [A]: rund 200 Zeilen Code und Konfiguration, 350 Zeilen Tests, dazu dieser Plan. **Über 400 Zeilen**; die Tests machen den größten Teil aus. Lässt sich PR 1 nicht unter 600 halten, wandert der Fangwert-Test für den `worker` in PR 2.

**Gebaut [M, `git diff --stat` gegen `main`]:** rund 360 Zeilen Code und Konfiguration (davon 59 die Liste `log-paths.txt`), rund 620 Zeilen Tests, dazu Plan und Nachträge. Damit deutlich über dem Richtwert und über 600. Der `worker`-Fall im Fangwert-Test ist rund 45 Zeilen; ihn nach PR 2 zu schieben, brächte PR 1 nicht unter 600, deshalb bleibt er hier. Teilen ließe sich PR 1 entlang E1/E3 (Pfade, Proxy) und E2 (`gateway`); das entscheidet Otto im Review.

**PR 2 „Fristen“** (Branch `claude/m6-16-retention`, Draft-PR [#527](https://github.com/oscipal/earthX/pull/527); die Tabelle ist die Planung, gebaut ist der Stand darunter):

| Datei | Änderung |
|---|---|
| `backend/earthx/jobs/cleanup.py`, `adapters/nominatim.py`, `api/geocode_route.py` | E4 |
| `compose.prod.yaml` (Secret), `deploy/check-secrets.sh` | E4 |
| `deploy/release.sh`, neu `deploy/systemd/earthx-dump-expiry.{service,timer}`, `deploy/setup.sh` | E6 |
| `deploy/harvest-cycle.sh` (`redact`), ggf. `deploy/monitoring/watch.sh` | E9, nur wenn ein Test es verlangt |
| Tests: `earthx/jobs/test_cleanup*.py`, `earthx/adapters/test_nominatim*.py`, `test_deploy_release.py`, `test_deploy_setup.py`, `test_deploy_check_secrets.py`, `test_deploy_watch.py`, `test_harvest_cycle_script.py` | |
| `docs/betrieb.md` (§1, §4.1, §9.1, §13), `m6-14` (E4, E6, E9), Entscheidungslog | Nachträge |

Schätzung: rund 150 Zeilen Code, 250 Zeilen Tests.

**Gebaut [M]:** statt `release.sh` und einer eigenen Unit `deploy/dump-prune.sh` an `earthx-harvest-prune.service` (§3.6); `test_deploy_dump_prune.py` statt `test_deploy_release.py`; der Harvest-Fall in `test_deploy_harvest.py`. Rund 310 Zeilen Code, Konfiguration und Handbuch, rund 510 Zeilen Tests.

**Nachträge** (verteilt wie oben): M6-Plan §6 Zeile M6-16 mit E1–E4, E6, E9; Hinweis „M6-21 geht in M6-18 auf (Otto 05.12.2026)“. Die Zeilen M6-17a/M6-17b bringt #525 (nicht gemergt); dieser PR trägt sie nicht ein, sondern verweist darauf, damit nichts doppelt steht. Die Zeile M6-22 hat #524 schon gebracht. `m6-14` §6: Status je Befund. `docs/betrieb.md`: Fristen je Log und Ablage, Tagesschlüssel, „pseudonym, nicht anonym“.

---

## 5. Tests und Prüfläufe

- Je PR: Tests der geänderten Module (`backend/tests/test_logging.py`, `earthx/gateway/`, `earthx/api/` mit den Kachel- und Prozessrouten, `earthx/jobs/`, `earthx/adapters/`, `compose/`, `test_deploy_*.py`, `test_harvest_cycle_script.py`), dazu `test_module_boundaries.py`, `ruff check backend`, `PYTHONPATH=backend lint-imports --config .importlinter` und `shellcheck` 0.9.0 auf den geänderten Skripten, nacheinander, nie zwei Läufe gleichzeitig. Die volle Suite prüft die CI.
- Fehlerfälle: leerer Pfad, Pfad nur aus `/`, doppelte Schrägstriche vor einer Kennung, `root_path` davor, Kennung mit `%2F`, sehr lange Pfade (Laufzeit der Muster wie bei `_ADDRESS`), Request-ID leer, zu lang, mit Steuerzeichen; Tageswechsel genau um 00:00 UTC; `EARTHX_GATEWAY_LOG_PATHS` mit `ON`, `1`, `yes`, leer (nur `on` schaltet ein, alles andere aus); fehlende oder leere Schlüsseldatei der Ortssuche; Cache-Zeilen genau auf der Frist.
- Caddy mit dem echten Image: Block in §7 nach dem Bau von PR 1.

---

## 6. Folgen für andere Dokumente

- `docs/betrieb.md`: neue Liste „Logs und Fristen“ (Proxy 7 Tage, Journal 14 Tage, Dumps nach L8, Caches nach Ablauf, Tagesschlüssel nur im Speicher); Secret der Ortssuche in §9.1.
- `m6-14-datenschutz.md` §2 (P1, P2, P5, P6, P7, P15, P16, P20, P21) und §6: Status.
- M6-17b: füllt den Platzhalter im Fangwert-Test (Sitzung, Cookie, Konto, E-Mail, Keycloak).
- M6-12 Teil B (Datenschutzerklärung): HMAC-Werte „pseudonym, nicht anonym“, Frist des Tagesschlüssels.

---

## 7. Prüflauf für Otto (nach dem Bau von PR 1)

Startet die Prüfung des Proxys aus `check.sh` im gepinnten Caddy-Image ohne Netz; seit PR 1 vergleicht sie die Zeilen des Access-Logs mit `deploy/proxy/log-paths.txt`. Die Ausgabe enthält nur `ok`/`FEHLER` je Prüfung, keine Adresse. Regeln: `docs/lokale-pruefung.md`. Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 526 -Name m6-16-proxy-log
```

<!-- local-check:m6-16-proxy-log -->
```powershell
$ErrorActionPreference = 'Continue'
$lines = docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check 2>&1
$code = $LASTEXITCODE
$lines | Out-File -Encoding utf8 (Join-Path $out 'proxy-check.txt')
$lines | Select-String -Pattern '^(ok|FEHLER)' | ForEach-Object { Write-Host $_.Line }
if ($code -ne 0) { throw "check.sh meldet Fehler (Exit $code), siehe proxy-check.txt" }
```
<!-- /local-check -->

**Ergebnis 05.12.2026 (Otto, Stand `a3eaa219`):** grün, alle 65 Prüfungen `ok`, darunter „Log: alle 54 Pfade aus log-paths.txt maskiert“, „Log: keine Kennung aus log-paths.txt“ und „Log: Kennung und Abfrage zusammen weg“. Caddy 2.11.9 wendet die 14 Regeln also nacheinander an.

---

## 8. Fragen an Otto

**L1 — Schnitt?**
1. Zwei PRs wie §4: PR 1 Logs (E1, E2, E3, Fangwert-Test), PR 2 Fristen (E4, E6, E9) **(Empfehlung)**
2. Ein PR für alles (rund 1 000 Zeilen mit Tests)
3. Zwei PRs, aber `gateway` (E2) in PR 2, damit PR 1 nicht mit #522 zusammenfällt

**L2 — Tagesschlüssel: geteilt oder je Prozess?**
1. **Je Prozess** (`api`, `tiler`, `worker` und jedes Kind haben ihren eigenen): Verknüpfung nur innerhalb eines Prozesses und Tages; nichts zu verteilen, nichts zu sichern **(Empfehlung)**
2. Ein Schlüssel für alle Prozesse eines Tages: dieselbe Szene ergibt in `api`, `tiler` und `worker` denselben Wert (Fehlersuche über Dienste hinweg), braucht aber einen gemeinsamen Ort (L3, 2 oder 3)
3. Je Prozess und zusätzlich Wechsel bei jedem Neustart (wie heute bei der Query)

**L3 — Wie entsteht der Tagesschlüssel, und wie wird er verworfen?**
1. **Nur im Speicher:** `secrets.token_bytes(32)` beim ersten Log eines neuen UTC-Tags, der alte ohne Verweis; nie in Datei, Log, Datenbank oder Sicherung **(Empfehlung, passt zu L2 = 1)**
2. Kurzlebiges Secret als Datei auf `tmpfs`: ein Timer des Servers schreibt täglich um 00:00 UTC eine neue Datei und löscht die alte; die Dienste lesen sie schreibgeschützt; nie in der Sicherung (liegt nicht unter Postgres oder `/etc/earthx`). Für L2 = 2; ein Dienst mehr in `setup.sh`, Laptop und CI brauchen einen Ersatz
3. Zeile in einer `UNLOGGED`-Tabelle, die Dump und Sicherung auslassen (`--exclude-table-data`), Löschen am Folgetag. Für L2 = 2; der Kern des `worker` (ohne Datenbank, KLAERUNGEN B9) bekäme den Schlüssel vom Supervisor

**L4 — Bekommt `gateway_query_sha` denselben Tagesschlüssel?**
1. Ja: eine Regel für Pfad und Query, Verknüpfung höchstens einen Tag **(Empfehlung)**
2. Nein: Query bleibt beim Schlüssel je Prozessstart (heute), der Pfad bekommt den Tagesschlüssel

**L5 — Format der Request-ID (E3)?**
1. Nur genau 32 Hex-Zeichen in Kleinschreibung (das eigene Format, `uuid4().hex`), sonst neu **(Empfehlung)**
2. Wie heute (`[A-Za-z0-9-]`, 1–64 Zeichen)
3. Nie übernehmen, immer neu erzeugen (kein fremder Client kann sie setzen)

**L6 — Job-, Permalink-, Bündel- und Ergebnis-IDs in Pfaden von `api` und `tiler` (`adr/0043` §10: „pseudonymisiert oder maskiert“)?**
1. Maskiert lassen (`{jobID}` usw., schon gebaut); auch im Proxy (E1) **(Empfehlung)**
2. HMAC mit dem Tagesschlüssel: Abfragen desselben Jobs lassen sich an einem Tag zusammenfinden
3. Wie 1, aber der Abruf des Status (`GET /processing/jobs/<id>`) mit HMAC

**L7 — Schlüssel der Ortssuche (E4)?**
1. HMAC mit einem eigenen Secret (`geocode/cache_key`, 32 Bytes, M6-06, nur für `api`); ohne Datei ein Schlüssel je Prozessstart **(Empfehlung)**
2. HMAC mit dem Tagesschlüssel: der Cache hält dann höchstens bis Mitternacht statt 30 Tage (mehr Anfragen an Nominatim)
3. SHA-256 bleibt, nur Aufräumen

**L8 — Frist für den Dump vor Migrationen (E6)?**
1. Höchstens **14 Tage** (wie das Journal), daneben weiter höchstens zwei; Löschen über einen täglichen Timer wie bei M6-22 **(Empfehlung)**
2. Höchstens 30 Tage (wie die Sicherung), sonst wie 1
3. Mit age an den Empfänger der Sicherung verschlüsseln, „die letzten zwei“ bleiben; schützt nur gegen eine Kopie der Platte ohne das Secret-Verzeichnis (B7)

**L9 — Wo gilt `EARTHX_GATEWAY_LOG_PATHS=on`?**
1. Nur `harvester` und die Schritte des Harvest-Laufs (Anker `x-harvest-step`) **(Empfehlung, D2)**
2. Dazu `materialize`, `measure-tiles` und die Proben (`bev-probe`, `meteoswiss-probe`): Werkzeuge Ottos ohne Nutzeranfragen
3. Nirgends; auch der Harvest schreibt nur den HMAC

---

## 8a. Antworten Otto (05.12.2026)

| Frage | Antwort | Folge |
|---|---|---|
| L1 | **1:** #526 ist PR 1 „Logs“ (E1, E2, E3, Fangwert-Test); PR 2 „Fristen“ (E4, E6, E9) auf neuem Branch | §4 |
| L2 | **1:** Tagesschlüssel je Prozess | §3.2 |
| L3 | **1:** nur im Speicher, neu beim ersten Gebrauch eines UTC-Tags, nie in Datei, Log, Datenbank oder Sicherung | §3.2 |
| L4 | **1:** `gateway_query_sha` mit demselben Tagesschlüssel | §3.2 |
| L5 | **1:** nur genau 32 Hex-Zeichen (Kleinschreibung); das Frontend schickt keine `X-Request-ID`, das Backend erzeugt `uuid4().hex` | §3.3 |
| L6 | **1:** maskiert lassen, dazu die neuen Befunde: im Proxy **alle** Regeln aus `loggable_path`, nicht nur Kachelpfade; Auswahl-ID von Mosaik und Übersicht maskieren; `/point/{lon},{lat}` maskieren; Szene in `/stac/collections/…/items/<szene>` maskieren. Alle als Fangwerte in den Test | §3.1, §3.4 |
| L7 | **1:** neues Secret `geocode/cache_key` in `check-secrets.sh` und der Secret-Liste; ein Wechsel leert den Cache faktisch, im Handbuch vermerken | §3.5 (PR 2) |
| L8 | **1 mit Ergänzung:** höchstens 14 Tage **und** höchstens zwei Dumps. Ist #524 (M6-22) beim Bau gemergt, hängt das Löschen an dessen Timer statt an einer dritten Unit; sonst eigene Unit wie M6-22 | §3.6 (PR 2); #524 ist gemergt, also Timer von M6-22 |
| L9 | **1:** `EARTHX_GATEWAY_LOG_PATHS=on` nur im `harvester` und in den Schritten des Harvest-Laufs | §3.2 |
| Reihenfolge | #524 vor #526 gemergt; vor dem Push `main` holen; mit #525 nur die Zeilen M6-17a/M6-17b abgleichen; #522 nur an `_log` berühren | §4 |

## 8b. Antworten Otto zu PR 2 (05.12.2026)

| Frage | Antwort | Folge |
|---|---|---|
| 1 Szenen im Journal des Harvest-Laufs | **1:** erlaubt, keine Nutzerdaten; Body und `herzschlag.txt` bleiben frei | §3.7 |
| 2 §15 und Plan | **ja:** nach dem Merge von #526 `main` übernehmen, nachtragen | dieser Stand |
| Nummer des Secrets | **S23** (S18–S22 vergibt M6-17a, #525); wer später gemergt wird, gleicht die Liste ab | §3.5 |
| Dumps von Keycloak (F12 aus #525) | in `dumps/keycloak/`, zweiter Aufruf von `dump-prune.sh` in derselben Unit, Skript unverändert; jede Zeile nennt den Ordner, ein fehlender Ordner heißt „Ordner fehlt, nichts zu tun“ | §3.6 |
| Tägliches Löschen der Dumps | nur `dump-prune.sh`, kein `release.sh --expire-dumps`; Handbuch und Kommentar in `release.sh` gleicht #525 an | §3.6 |

## 9. Reihenfolge

1. Antworten L1–L9 in §8a.
2. PR 1 bauen, Tests, Prüfungen, Nachträge; Otto startet den Block aus §7.
3. PR 2 auf neuem Branch, unabhängig von PR 1.
