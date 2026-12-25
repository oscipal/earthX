# M6-14 — Datenschutzprüfung

**Stand:** 03.12.2026, **Fassung 2, fertig.** Die Antworten Otto auf D1–D7 stehen in §1a; Fassung 1 (Rückfragen) ist der erste Commit im Draft-PR [#515](https://github.com/oscipal/earthX/pull/515).
**Aufgabe:** M6-14 laut `docs/plans/m6/m6-server-und-konten.md` §6. **Entscheid Otto (03.12.2026):** vorgezogen, wartet nicht auf M6-13 bzw. M6-13b. **Stufe C:** nur Dokumente, kein Code, ein Draft-PR.
**Grundlage:**
- M6-Plan §2 (Zeile „Logs“), §4.4, §4.8, §6 (M6-14, M6-15, M6-16, M5-44 bis M5-48), §9.2 Punkt 1, §11 (O9, O11).
- `docs/plans/m6/m6-12-oeffentlicher-betrieb.md`: §1a Antworten S1–S12, §2 Befund B1–B13, §3 Rechtsrahmen, §4 Z1–Z26, T1–T8, §5 R1–R14.
- `docs/adr/0034-schluessel-der-nutzer.md` §5.2, §5.5, §9 (T1–T12, Absatz „Datenschutz“), §13 F9.
- `docs/adr/0042-betrieb-auf-einem-server.md` §2 (Z7), §5.3, §5.5 (Wiedervorlage ECC), §6.3, §6.4, §6.5.
- `docs/betrieb.md` §1, §9.1, §12, §13.
- `compose.prod.yaml`, `deploy/` (Proxy, Journal, Sicherung, Wächter, Harvest-Lauf).
- Code: `backend/earthx/logging.py`, `gateway/client.py`, `gateway/policy.py`, `jobs/` (`submit.py`, `worker.py`, `cleanup.py`, `permalinks.py`), `objectstore/results.py`, `adapters/nominatim.py`, `adapters/federated_search.py`, `catalog/migrations/` (002, 005, 006, 011, 012, 014, 017); Frontend `preferences.ts`, `jobShelf.ts`, `permalink.ts`, `basemaps.ts`, `relief.ts`, `terrain.ts`, `api.ts`.
- `projektuebersicht.md` §4 (Datenschutz: „AOIs und Suchanfragen sind personenbezogen“), `architekturplan.md` 10, Projektplan M6 (Abnahme „kein personenbezogenes Datum in Logs“).

**Im PR:** dieser Plan und eine Zeile im Entscheidungslog. **Unverändert:** `backend/`, `frontend/`, `deploy/`, `compose.prod.yaml`, `.github/`, `.claude/`, `CLAUDE.md`, ADRs, andere Pläne, Backlog. Keine IP, kein Hostname des Servers, keine Konto-ID, keine Domain, keine Daten aus Ottos Datenbank.

**Belegstufen** wie in M6-12: **M** in dieser Sitzung gemessen; **P** im Repo gelesen (mit Pfad); **P-Chat** im M6-Chat geprüft (Angabe Otto, M6-12 §1a); **S** Vorwissen oder Suchtreffer, Wortlaut nicht geprüft, in den Quellen als „nicht geprüft“ mit URL; **A** eigene Ableitung.

**Keine Zeile dieses Plans ist Rechtsberatung.** Rechtsgrundlagen sind Vorschläge für den Anwalt (M6-12, S5 = 1).

**Erreichbarkeit der Quellen (03.12.2026) [M]:** `curl` aus dieser Sitzung auf `www.fedlex.admin.ch` (DSG), `eur-lex.europa.eu` (DSGVO), `www.edoeb.admin.ch` und `gdpr-info.eu` (Art. 35): keine Antwort (Code 000). Wie in M6-12 (S12 = 2) bleibt jede Rechtsquelle „nicht geprüft“.

---

## 0. Kurzfassung

1. **Bestand (§2):** 36 Orte mit Personenbezug oder Beziehbarkeit in Teil 1 (27 auf dem Server, 9 im Browser), dazu 9 Orte, die Teil 2 hinzufügt. Keine Konten, kein Cookie, kein Tracking. Personenbezogen sind vor allem drei Dinge: **IP-Adressen** (gekürzt im Proxy-Log, voll bei den Kachelanbietern im Browser), **Flächen (AOIs)** in Rezepten, Queue, `recipe.json`, Permalinks, Caches und Sicherungen, und **Ort und Zeit aus Kennungen** (Szenen-ID, Kachelkoordinaten) in den Logs.
2. **Hauptbefund (neu gegenüber M6-12):** Nicht nur `gateway_path` trägt Kennungen. Das Access-Log des Proxys (7 Tage, gekürzte IP) und das des `tiler` (Journal, 14 Tage) schreiben den Pfad jeder Kachel: `/collections/<datensatz>/items/<szene>/tiles/WebMercatorQuad/<z>/<x>/<y>`. Zusammen mit Zeitstempel und /24-Präfix zeigt das, welchen Ort jemand wann angesehen hat [P, A]. `loggable_path` ersetzt diese Teile nur für Jobs, Ergebnisse, Permalinks, Bündel und gelistete Einträge.
3. **Weitere Befunde:** Such- und Ortssuche-Cache werden nie aufgeräumt (abgelaufene Zeilen bleiben); `recipe.json` liegt 7 Tage im Objektspeicher (nicht nur im Arbeitsverzeichnis); der Browser hält Aufträge samt Fläche ohne Frist; eine Sicherung hält gelöschte Permalinks und Rezepte bis 30 Tage (Object Lock). Eine `X-Request-ID` vom Browser übernimmt der Code nur bei passendem Format, sonst erzeugt er eine neue; das ist schon gebaut und getestet (E3).
4. **Verzeichnis (§3):** neun Tätigkeiten V1–V9 für Teil 1 und V10 für Teil 2 als Entwurf nach dem Aufbau von DSG Art. 12 [S], mit Spalte für DSGVO Art. 30 [S], falls sie greift.
5. **Empfänger (§4):** 14 Empfänger bzw. Auftragsbearbeiter; im Ausland außerhalb von EU/EWR liegen nach Vorwissen Esri und Amazon (USA, Kacheln im Browser), GitHub (USA, keine Nutzerdaten der Plattform außer freiwilligen Bug-Reports), ntfy.sh und Let's Encrypt (USA, keine Nutzerdaten) [S]. Jede Zeile ist ein Prüfpunkt für den Anwalt.
6. **Folgenabschätzung (§5):** für Teil 1 eine Vorprüfung mit dem Ergebnis „voraussichtlich kein hohes Risiko“ [A]; für Konten und Keys (Teil 2) ein Entwurf mit Risiken, Maßnahmen aus `adr/0034` und offenen Punkten. Von der Wiedervorlage ECC (`adr/0042` §5.5) steht hier nur der Datenschutzteil (Integrität). Entschieden wird ECC vor der Bestellung des Servers in Phase 0 der Go-Live-Anleitung (M6-13a), nicht in M6-15 (D6).
7. **Aufgaben (§6, D7 = 1):** elf Befunde E1–E11, zugeordnet zu M6-16 (Logs, Fristen, Caches), M6-12 Teil B (Datenschutzerklärung), M6-15/M6-17 (Konten, Sicherung mit WAL), M5-45 (Keys) und zwei neuen kleinen Aufgaben M6-21 und M6-22. Nichts davon ist gebaut. `gateway_path` wird in Prozessen mit Nutzeranfragen durch ein HMAC mit täglich wechselndem Schlüssel ersetzt: Das ist **pseudonym, nicht anonym** (D2).
8. **Fragen an den Anwalt (§7):** R15–R24, ergänzend zu R1–R14.

---

## 1. Rückfragen an Otto (Fassung 1)

Wortlaut der Fassung 1, beantwortet in §1a.

**D1 — Kachelpfade in den Access-Logs (Proxy 7 Tage, `tiler` 14 Tage)?**
1. Pfade maskieren wie `loggable_path`: Datensatz und Zoom bleiben, Szene sowie `x`/`y` werden Platzhalter; gleiche Regel im Proxy (Filter im Caddyfile) und in `loggable_path`; Fristen bleiben 7 bzw. 14 Tage **(Empfehlung)**
2. Wie 1, dazu Fristen kürzer (Proxy 3 Tage, Journal 7 Tage)
3. Pfade bleiben, nur Fristen kürzer

**D2 — `gateway_path` (M6-16)?**
1. `log_paths` (gibt es schon in `gateway/policy.py`) in `api`, `tiler` und `worker` aus, im `harvester` und Harvest-Lauf an (dort keine Anfrage eines Nutzers); dazu ein HMAC des Pfads wie `gateway_query_sha`, damit Wiederholungen zusammenfindbar bleiben **(Empfehlung)**
2. überall aus, nur Host und HMAC
3. Pfad mit Platzhaltern je Host-Muster

**D3 — Löschanfragen gegen Sicherungen mit Object Lock (30 Tage, Compliance)?**
1. Hinnehmen und offenlegen: Die Datenschutzerklärung nennt „Sicherungen laufen nach spätestens 30 Tagen ab“; nach einer Wiederherstellung spielt das Handbuch eine Löschliste nach (nur Kennungen, kein Inhalt). Für Keys in Teil 2 kein Problem, weil ohne Cookie-Hälfte nutzlos (`adr/0034` §5.2) **(Empfehlung)**
2. Object Lock auf 14 Tage kürzen
3. Für Teil 2 Daten je Konto getrennt verschlüsseln (Schlüssel löschen = Daten weg), Entscheidung in M6-15

**D4 — Caches ohne Aufräumen (`earthx_search_cache`, `earthx_geocode_cache`)?**
1. Abgelaufene Zeilen in der stündlichen Runde von `jobs/cleanup.py` löschen, als Teil von M6-16 **(Empfehlung)**
2. eigene Aufgabe
3. hinnehmen (Inhalt ist Ergebnis der Quelle, nicht die Frage)

**D5 — Umfang der Folgenabschätzung?**
1. Teil 1: Vorprüfung mit Begründung; Teil 2: Entwurf für Konten und Keys, den M6-15 fortschreibt und der Anwalt vor dem ersten fremden Key prüft **(Empfehlung)**
2. volle Folgenabschätzung auch für Teil 1
3. nur Teil 2

**D6 — Wiedervorlage ECC (`adr/0042` §5.5: „in M6-14 bzw. M6-15, vor dem ersten Konto“)?**
1. M6-14 liefert den Datenschutzteil (Integrität, DSG Art. 8 [S], als Maßnahme in §5.2), entschieden wird in M6-15 mit den Betriebsdaten bis dahin **(Empfehlung)**
2. hier entscheiden (Option 1, 2 oder 3 aus `adr/0042` §5.5)
3. auf M6-20 verschieben

**D7 — Befunde als Aufgaben: wohin?**
1. Wo eine Aufgabe passt, dort als Nachtrag (M6-16, M6-12 Teil B, M6-15, M6-17, M5-45); sonst neue Nummern ab **M6-21** **(Empfehlung)**
2. alles in M6-16, das dann 2 PRs hat
3. alles in den Backlog

## 1a. Antworten Otto (03.12.2026)

| Frage | Antwort | Folge im Plan |
|---|---|---|
| D1 | **1:** Kachelpfade maskieren wie `loggable_path`, Fristen 7 bzw. 14 Tage bleiben | E1 |
| D2 | **1 mit Änderung:** `log_paths` in `api`, `tiler`, `worker` aus, im Harvest an; statt eines einfachen Hashes ein **HMAC mit täglich wechselndem Schlüssel** (nur im Speicher bzw. als kurzlebiges Secret), weil Szenen-IDs aufzählbar sind und ein einfacher Hash sich zurückrechnen lässt; Verknüpfung nur innerhalb eines Tages. Im Plan als **pseudonym, nicht anonym** bezeichnet | E2; P6 |
| D3 | **1:** Löschung gegen Sicherungen offenlegen, Löschliste bei Wiederherstellung | E5 |
| D4 | **1:** Caches in der stündlichen Runde von `jobs/cleanup.py` aufräumen, Teil von M6-16 | E4 |
| D5 | **1:** Teil 1 Vorprüfung, Teil 2 Entwurf, den M6-15 fortschreibt | §5 |
| D6 | **Nur der Datenschutzteil hier.** Die Entscheidung über ECC betrifft die Hardware und gehört **vor die Bestellung** (Phase 0 der Go-Live-Anleitung, **M6-13a**), nicht in M6-15. Otto gibt es an M6-13a weiter | §5.2 F8; §8 |
| D7 | **1:** Nachträge in bestehenden Aufgaben, neue Nummern ab M6-21 | §6 |
| Zusatz | Die vom Browser mitgeschickte Request-ID nur übernehmen, wenn sie dem erwarteten Format entspricht (Länge, Zeichensatz), sonst neu erzeugen; als Teil der passenden Aufgabe | E3 |

**Zum Zusatz [P]:** Das tut der Code schon. `RequestIdMiddleware` übernimmt eine eingehende `X-Request-ID` nur, wenn sie `^[A-Za-z0-9-]{1,64}$` entspricht, sonst erzeugt sie eine neue (`backend/earthx/logging.py`, `_VALID_REQUEST_ID`); Tests dazu in `backend/tests/test_logging.py` (`test_an_incoming_request_id_that_does_not_match_the_allowed_shape_is_replaced`, `test_a_non_ascii_incoming_request_id_is_replaced`). E3 hält die Regel deshalb nur fest und schlägt vor, das Format enger auf das eigene zu setzen (32 Hex-Zeichen wie `uuid4().hex`).

---

## 2. Bestand: personenbezogene oder beziehbare Daten

**Spalten:** *Ort* und *Daten*; *Bezug*: P = Personendatum, B = beziehbar (über Zeit, Präfix oder Kombination), O = Daten Ottos als Betreiber; *Frist* heute; *Empfänger* außer Otto; *Grundlage* = Vorschlag für den Anwalt [A]: **CH** nach DSG (eine Privatperson braucht keine Rechtsgrundlage, solange sie die Grundsätze von Art. 6 einhält; sonst Rechtfertigung nach Art. 31 [S]), **EU** nach DSGVO Art. 6 Abs. 1, falls Art. 3 Abs. 2 greift (R2) [S]; *Befund* verweist auf §6.

### 2.1 Server, Teil 1 (Stand `main` nach #512)

| # | Ort | Daten | Bezug | Zweck | Speicherort | Frist (Ist) | Empfänger | Grundlage (Vorschlag) | Beleg | Befund |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | Access-Log Proxy | IP auf /24 bzw. /48 gekürzt, Zeit, Methode, **Pfad ohne Query**, Status, Größe, Dauer; Benutzer der Basic Auth (`user_id`); keine Kopfzeilen | B | Betrieb, Fehlersuche, Missbrauch erkennen, Grenzen prüfen (M6-12 §6.3) | Volume `proxy-logs`, Datei | täglich gerollt, 6 Tage behalten, ≤ 7 Tage | Hetzner (Hoster) | CH: Art. 6 Abs. 2–4 einhalten; EU: lit. f (Sicherheit) | `deploy/proxy/Caddyfile` (Snippet `redacted`, `roll_keep_for 144h`); `m6-04-proxy-tls.md` §2.9 | E1 (Kachelpfade) |
| P2 | Fehler-Log Proxy | wie P1, gleicher Filter | B | Fehlersuche | Journal | 14 Tage, ≤ 4 GiB | Hetzner | wie P1 | `Caddyfile` (`log default`), `deploy/monitoring/journald.conf` | E1 |
| P3 | Grenzen je IP (gebaut erst mit M6-12 Teil B) | volle IP bzw. IPv6 /64 als Zähler | P | Missbrauch, Schutz der Quellen (Nominatim) | Speicher des Proxys | Fenster 60 s, kein Log [A] | — | CH: Art. 6; EU: lit. f | M6-12 §6.3 | — |
| P4 | Access-Log `api`, `worker`, `discovery` (`RequestIdMiddleware`) | Methode, Pfad mit Platzhaltern für Job, Ergebnis, Permalink, Bündel, gelistete Einträge; Status, Dauer, Request-ID; keine Query, keine IP, kein User-Agent | B (schwach) | Betrieb | Journal | 14 Tage | Hetzner | wie P1 | `backend/earthx/logging.py` (`loggable_path`, `RequestIdMiddleware`) | E3 (Request-ID) |
| P5 | Access-Log `tiler` | wie P4, aber **Pfad der Kacheln mit Datensatz, Szene, `z/x/y`** (Platzhalter nur für Ergebnisse, gelistete Einträge, Mosaik ohne Szene) | B | Betrieb | Journal | 14 Tage | Hetzner | wie P1 | `api/tiler.py` (Middleware), `frontend/src/api.ts` (Kachelvorlagen) | **E1** |
| P6 | `gateway`-Zeile | Host, Methode, **`gateway_path`** (Pfad zur Szene, zum COG), HMAC der Query (prozesslokaler Schlüssel), Status, Bytes, Dauer, Art | B | Betrieb, Höflichkeit gegenüber Quellen | Journal | 14 Tage | Hetzner | wie P1 | `gateway/client.py` (`_log`), `gateway/policy.py` (`log_paths`, Vorgabe an) | **E2** |
| P7 | Request-ID | zufällig (`uuid4`) oder **vom Client übernommen**, wenn sie dem Muster `^[A-Za-z0-9-]{1,64}$` entspricht, sonst neu erzeugt; in Antwort und Log | B | Zuordnung von Fehlermeldungen | Journal; Antwort an den Browser | 14 Tage | — | wie P1 | `logging.py` (Muster, Übernahme) | **E3** |
| P8 | Rezept (`earthx_recipe.body`) | Auftrag mit **AOI** | P (Q8: „counts as personal data“) | Job ausführen, Ergebnis wiederverwenden | Postgres | solange Job oder Run darauf zeigt; Run 7 Tage nach Ende | Hetzner | CH: Art. 6; EU: lit. b (Leistung auf Anfrage) bzw. f | `catalog/migrations/006_jobs.sql`, `jobs/cleanup.py` | — |
| P9 | Queue (`earthx_run`, `earthx_job`, `attachments`, `aoi_provenance`) | Status, Zeiten, Herkunft einer Fläche aus der Ortssuche (Lizenz, Quelle der Geometrie); Exporte mit Anhängen | B | Queue, Attribution | Postgres | 7 Tage nach Ende; gelöschter Job 1 Tag | Hetzner | wie P8 | `006_jobs.sql`, `007`, `011`; `jobs/submit.py` (`DELETE_TERM`) | — |
| P10 | `recipe.json` im Arbeitsverzeichnis | Rezept mit AOI | P | Kind des Workers | Platte des Servers | bis Ende des Laufs (`rmtree`) | — | wie P8 | `jobs/worker.py` | — |
| P11 | Ergebnisse im Objektspeicher (`result.tif`, `recipe.json`, `export.zip` mit `aoi.geojson`, `attribution.txt`) | Bild der Fläche, **Rezept mit AOI** | P | Ergebnis liefern | Hetzner Object Storage (FSN1) | 7 Tage (Lebenszyklus bzw. Aufräumer) | Hetzner; wer den Link hat (Ergebnis-ID, signierte URL 15 min) | wie P8 | `objectstore/results.py` (`RESULT_NAMES`, `RESULT_TTL`), `api/processing_route.py` | E8 (Datenschutzerklärung nennt es) |
| P12 | Permalinks (`earthx_permalink`) | Auftrag und Ansicht samt AOI; Löschschlüssel nur als SHA-256 | P | Teilen | Postgres | 30 Tage | jeder mit dem Link (22 Zeichen, zufällig) | CH: Art. 6; EU: lit. b | `jobs/permalinks.py`, `012_permalink.sql`, `frontend/src/permalink.ts` | — |
| P13 | Bündel (`earthx_bundle`) | Liste von Job-IDs | B | mehrere Ergebnisse teilen | Postgres | Frist der Zeile, Aufräumer | wer den Link hat | wie P12 | `014_bundle.sql`, `jobs/cleanup.py` | — |
| P14 | Auswahl eines Mosaiks (`earthx_mosaic_selection`) | Szenenliste, Umriss, Ausdehnung | B | Kachel-URL kurz halten | Postgres | 7 Tage, durch Nutzung verlängert | — | wie P8 | `catalog/mosaic_selection.py` | — |
| P15 | Such-Cache (`earthx_search_cache`) | Schlüssel = Hash der Frage; Inhalt = Treffer der Quelle für die Fläche (Koordinaten im Inhalt) | B | Quellen schonen (adr/0005) | Postgres | 5 min bis 24 h lesbar; **abgelaufene Zeilen bleiben** | — | CH: Art. 6; EU: lit. f | `002_search_cache.sql`, `adapters/federated_search.py`; kein `DELETE` außerhalb der Tests [M, Suche] | **E4** |
| P16 | Ortssuche-Cache (`earthx_geocode_cache`) | Schlüssel = SHA-256 ohne Geheimnis über den Suchtext; Inhalt = gefundene Orte; `created_at` | B (ein Suchtext lässt sich durch Ausprobieren prüfen [A]) | Nominatim-Regel (1 Anfrage/s), Cache | Postgres | 30 Tage (Treffer), 24 h (leer) lesbar; **abgelaufene Zeilen bleiben** | — | wie P15 | `005_geocode.sql`, `adapters/nominatim.py` | **E4** |
| P17 | Suchtext an Nominatim | Text der Ortssuche, ohne IP des Nutzers | P (kann eine Anschrift sein) | Ortssuche | geht über `gateway` an die OSMF | bei der OSMF nach deren Regeln | OSMF (UK) [S] | CH: Art. 6; EU: lit. f; Bekanntgabe UK (§4) | `api/geocode_route.py`, `adapters/nominatim.py` | E8 |
| P18 | Anfragen an Quellen (Kacheln, Suche, Coverage) | Pfad zur Szene, Bereich der Datei; Absender ist der Server, nicht der Nutzer | B (nur über das Timing mit P1) [A] | Daten lesen | Quellen | nach deren Regeln | Betreiber der Quellen (viele Staaten) | — (keine Bekanntgabe eines Personendatums [A]) | `gateway`, KLAERUNGEN B8 | R16 |
| P19 | Sicherung | ganzer Dump: Rezepte, Queue, Permalinks, Caches; age-verschlüsselt | P | Wiederherstellen | Scaleway `fr-par`, Object Lock 30 Tage | 30 Tage, danach Lebenszyklus | Scaleway (nur Chiffrat) | CH: Art. 8; EU: lit. f, Art. 32 | `deploy/backup/earthx-backup.sh`, `adr/0042` §6.4 | **E5** (D3) |
| P20 | Lokaler Dump vor Migrationen | wie P19, unverschlüsselt | P | Rückweg bei Migration | `/var/lib/earthx/release/dumps/`, die letzten zwei | bis zum übernächsten Release mit Migration | — | wie P19 | `adr/0042` §6.2 (Nachtrag M6-07) | **E6** (Frist) |
| P21 | Wächter, Herzschläge | Namen der Checks, Zeitpunkte, Befundzeilen ohne Domain und ohne Pfad mit Kennungen; IP des Servers | O | Überwachung | healthchecks.io, Better Stack, ntfy.sh | nach deren Regeln (healthchecks.io: 100 Einträge je Check [S]) | diese drei | CH: Art. 6 (Daten Ottos) | `deploy/monitoring/watch.sh`, `heartbeat.sh`, `docs/betrieb.md` §13 | E9 (Regel „kein Nutzerdatum im Body“ als Test) |
| P22 | Harvest-Lauf | Protokoll mit `redact`, PR-Text mit Laufbericht; keine Daten von Nutzern | — (O) | Katalog pflegen | `/var/lib/earthx/ausgaben/`, GitHub | Ausgaben ohne Frist; GitHub dauerhaft | GitHub | — | `deploy/harvest-cycle.sh` | E10 (Frist der Ausgaben) |
| P23 | Funktionsadresse, Kontakt | Mails von Betreibern der Quellen und von Nutzern | P | Kontakt, Auskunft, Löschung | Registrar (Weiterleitung), Ottos Postfach | Postfach ohne Regel | Registrar, Mail-Anbieter | CH: Art. 6; EU: lit. b/f | `docs/betrieb.md` §10.2 (N2), M6-12 Z9 | E8 |
| P24 | Bug-Reports über GitHub | Text, den der Meldende schreibt; Vorlage verlangt „keine persönlichen Daten, keine exakten AOIs“ | P (Konto des Meldenden bei GitHub) | Fehler melden | GitHub, öffentlich | dauerhaft | GitHub, Öffentlichkeit | CH: Art. 6; eigene Handlung des Meldenden [A] | `.github/ISSUE_TEMPLATE/bug_report.yml` | E8 (Hinweis in `/privacy`) |
| P25 | Basic Auth der Sperre | Benutzername im Proxy-Log; Hash in `proxy/basic_auth` | O | Zugang bis Go-Live, danach für schreibende Pfade (S9 = 1) | Proxy, Secret | bis M6-12 bzw. Teil 2 | — | — | `docs/betrieb.md` §9.1 S5 | — |
| P26 | TLS-Zertifikat, ACME | Domain; optional E-Mail des ACME-Kontos | O | HTTPS | Let's Encrypt, Volume des Proxys | Laufzeit der Zertifikate | Let's Encrypt (USA) [S]; Certificate Transparency (öffentlich) | — | `m6-04-proxy-tls.md` | — |
| P27 | Infoseite `/about/crawler` | `EARTHX_CONTACT` | O | Kontakt für Anbieter | Proxy | — | Öffentlichkeit | — | `deploy/proxy/about/crawler.html` | — |

### 2.2 Browser, Teil 1

| # | Ort | Daten | Bezug | Zweck | Frist | Empfänger | Grundlage (Vorschlag) | Beleg | Befund |
|---|---|---|---|---|---|---|---|---|---|
| P28 | `localStorage` Einstellungen | `earthx.theme`, `.projection`, `.basemap`, `.overlays`, `.results`, `.tooltips`, `.jobfilter`, `.terrain`, `.stylefile`, `.jobgroups.collapsed`, `.jobsWindow`, `.mapimages`, `.wms` (ID und Titel), `.datasets` | B (Gerät) | Einstellungen merken | bis der Nutzer sie löscht | — (verlässt den Browser nicht) | CH: FMG Art. 45c (Information) [S]; EU: ePrivacy Art. 5 Abs. 3 „unbedingt erforderlich“ (R8) [S] | `frontend/src/preferences.ts` | — |
| P29 | `localStorage` Jobliste (`earthx.processing.manager`) | Jobs mit **Auftrag samt Fläche** (bis 64 KiB), Titel, Daten; gelöschte bleiben als gelöscht stehen | P | Jobs verfolgen, erneut starten | **keine Frist** | — | wie P28 | `frontend/src/jobShelf.ts` (`order`, `deletedUntil`) | **E7** |
| P30 | `localStorage` Permalinks (`earthx.permalinks`) | ID → Löschschlüssel, Ablauf | B | eigene Links löschen können | bis Ablauf bzw. Löschen [A, nicht gemessen] | — | wie P28 | `permalink.ts` | — |
| P31 | `sessionStorage` (alt) | Jobs aus der Zeit vor UI-01 | B | Übernahme | einmal gelesen, dann gelöscht | — | — | `jobShelf.ts` | — |
| P37 | `localStorage` Ebenen (`earthx.layers`, unter Konten `earthx.layers.account`; M6-39) | Ebenen des Layer-Managers: Name, Darstellung, Kachel-Adressen der eigenen Routen, Szenen-IDs, Kennung eines Jobs; **AOI nur bei Ebenen mit Zuschnitt**, gerundet auf 6 Nachkommastellen; ab PR 2 von M6-39 (Otto, 25.12.2026) dazu Suchgebiet und Parameter der letzten Suche (Datensatz, Zeitraum, Filter), die AOI dann **immer**, gerundet wie oben und unter Konten an die Kennung des Kontos gebunden (`owner`, K11; passt sie nicht, wird der Wert ohne Meldung gelöscht); nie die Treffer; nie Keys, Secrets, signierte Adressen, `data:`/`blob:` | P | Ebenen und (ab PR 2) die letzte Suche über ein Neuladen behalten | 30 Tage ohne Schreiben, dann ganz weg; „Sign out“ und „Delete account“ leeren den Konto-Schlüssel; höchstens 256 KiB | — (verlässt den Browser nicht) | wie P28 | `frontend/src/layerStore.ts` | — |
| P32 | Kacheln Esri World Imagery (Vorgabe „Satellite“) | **volle IP**, Kachelausschnitt (Ort), User-Agent, Referer nach Browser-Regel | P | Basiskarte | nach Esri | Esri (USA) [S] | CH: Art. 6, Art. 16/17; EU: lit. f oder Einwilligung (R4) | `frontend/src/basemaps.ts` | E8 |
| P33 | Kacheln, Stile, Glyphen OpenFreeMap | volle IP, Ausschnitt | P | Basiskarten, Beschriftung | nach OpenFreeMap | OpenFreeMap (Staat nicht geprüft) | wie P32 | `basemaps.ts`, `overlays.ts` | E8 |
| P34 | Relief und 3D-Gelände (`s3.amazonaws.com`) | volle IP, Ausschnitt | P | Relief | nach AWS | Amazon (USA) [S] | wie P32 | `relief.ts`, `terrain.ts` | E8 |
| P35 | Quicklooks und Originale direkt von der Quelle | volle IP, Szene | P | Vorschau, Download | nach Quelle | Betreiber der Quellen (viele Staaten) | wie P32; Originale: eigene Handlung des Nutzers [A] | M6-12 §6.1a (D14), `mapLayers.ts`, `originalsRun.ts` | E8, R17 |
| P36 | Signierte Ergebnis-Links | volle IP beim Abruf | P | Download | nach Hetzner | Hetzner | wie P11 | `S3_PUBLIC_ENDPOINT` | — |

Kein Cookie, kein Analytics, keine Schriften von fremden Servern [P, Suche in `frontend/`].

### 2.3 Teil 2 (Konten und Keys, geplant; nach `adr/0034` und M6-Plan §6)

| # | Ort | Daten | Frist laut Plan | Quelle | Befund |
|---|---|---|---|---|---|
| K1 | Konto (`identity`, eigenes Schema, eigene Rolle) | interne Kennung, `(iss, sub)` von Keycloak, Rolle, Zustimmung zu den Nutzungsbedingungen; **keine E-Mail, kein Name, keine IP** (Nachtrag M6-15: `adr/0043` §7.1) | bis „Konto löschen“; ruhend 24 Monate mit Vorwarnung per Mail | M6-Plan M6-17; `architekturplan.md` 10; `adr/0043` §7.3 | E11 |
| K2 | Sitzung | Cookie (`HttpOnly`), Kennung als Hash in der Tabelle | 14 Tage ohne Nutzung, höchstens 30 (Nachtrag M6-15) | `adr/0043` §7.1 | E11 |
| K11 | Kennung für den Browser-Speicher (`identity.account.browser_tag`; M6-39 PR 2, Otto 24.12.2026) | 32 zufällige Hex-Zeichen je Konto, nur damit ein Browser die gespeicherten Ebenen und die Suche dem richtigen Konto zuordnet (P37); weder E-Mail noch `sub`, nicht aus ihnen abgeleitet; über `GET /account` und im Export an den Inhaber | wie K1, mit dem Konto gelöscht | `docs/plans/m6/m6-39-ebenen-nach-reload.md` §9a, §11 | — |
| K3 | Keys der Nutzer | Chiffrat (AES-256-GCM), Anbieter, Art, Status, Ablauf, `stored_at`, `last_used_at`, je Konto; Zähler der Eingaben je Konto (nur Zeitpunkt); keine IP, kein User-Agent, keine AOI, kein Hash des Keys (Nachtrag M5-45); kein Cookie: der Key hängt am Konto, nicht am Browser (Nachtrag Otto 19.12.2026, `adr/0043` §13d) | bis zum angegebenen Ablauf, ohne Ablauf unbegrenzt; „Remove key“ und „Delete account“ sofort; ab M5-46 sofort gelöscht, wenn die Prüfung ihn als ungültig meldet; Zähler 1 Stunde (Nachtrag 19.12.2026: die 30 Tage ohne Nutzung und das Gerätecookie entfallen) | `adr/0034` §5.2; `docs/plans/m5/m5-45-keys-am-konto.md` §2 | E11 |
| K4 | Freigabe je Lauf | Chiffrat unter dem Instanzschlüssel | ≤ 24 h, am Ende des Laufs gelöscht | `adr/0034` §5.4 | — |
| K5 | Audit-Log | Zeitpunkt, Ereignis, Konto, Anbieter eines Keys, Lauf; nie Inhalt, keine IP, keine E-Mail | 90 Tage (Nachtrag M6-15) | `adr/0034` §10, `adr/0043` §7.1 | E11 |
| K6 | Grenzen und Kontingente je Nutzer | Zähler je Konto | offen | M6-Plan F16 | E11 |
| K7 | Jobs und Permalinks am Konto | wie P8–P12, mit Eigentümer | offen | M6-15 | E11 |
| K8 | Sicherung mit WAL (pgBackRest; Nachtrag M6-23) | alles aus K1–K7 und K9, laufend, im Cluster ganz; bei Scaleway mit AES-256 verschlüsselt (eigene Passphrase), lokal unverschlüsselt wie die Datenbank | lokal bis 14 Tage, bei Scaleway spätestens 32 Tage nach einer Löschung (4 Vollsicherungen, Sperre 30 Tage, Lebenszyklus) | `adr/0042` §6.4; `docs/plans/m6/m6-23-sicherung-wal.md` §4.3 | E5, E11 |
| K9 | Identity-Provider **Keycloak, selbst betrieben** (Datenbank `keycloak` im vorhandenen Postgres; Nachtrag M6-15, `adr/0043` I1 = 1) | E-Mail (Pflicht, bestätigt), Passwort-Hash (Argon2), Passkeys, Zeitpunkte, Zähler der Fehlversuche; kein Name; Ereignisse des IdP aus (tragen IPs) | bis „Konto löschen“; unbestätigt 7 Tage; Links 24 h bzw. 30 min | `adr/0043` §7.1, §7.3 | E11 |
| K10 | Versand der Mails (Scaleway Transactional Email; Nachtrag M6-15) | Empfängeradresse, Inhalt (Bestätigung, Zurücksetzen, Vorwarnung), Logs des Dienstes | Frist des Dienstes, im AV-Vertrag zu prüfen | `adr/0043` §7.6 | E11 |

---

## 3. Verzeichnis der Bearbeitungstätigkeiten (Entwurf)

Aufbau nach DSG Art. 12 Abs. 2 [S]: Verantwortlicher, Zweck, betroffene Personen und Daten, Empfänger, Aufbewahrung, Datensicherheit, Ausland. Ob eine Privatperson es führen muss, ist R5 (M6-12); die Ausnahme für Unternehmen unter 250 Beschäftigten mit geringem Risiko (DSV Art. 24 [S]) passt auf eine Privatperson nur sinngemäß [A]. Der Entwurf lohnt sich trotzdem: Er ist die Gliederung der Datenschutzerklärung (M6-12 Z2).

**Verantwortlicher:** Otto als Privatperson; Name, Anschrift und Kontakt nur in `compose.env` (M6-12 §6.2).
**Betroffene:** Besucher der Plattform (ohne Konto); Betreiber der Quellen, die schreiben; in Teil 2 Inhaber von Konten.

| # | Tätigkeit | Zweck | Daten (§2) | Empfänger | Aufbewahrung | Datensicherheit | Ausland |
|---|---|---|---|---|---|---|---|
| V1 | Webseite und Karte ausliefern | Plattform bereitstellen | P1, P2, P4, P5, P7, P25 | Hetzner | 7 bzw. 14 Tage | TLS, gekürzte IP, ohne Query und Kopfzeilen, Journal mit Höchstgröße | — (DE) |
| V2 | Grenzen je IP | Missbrauch, Schutz der Quellen | P3 | — | 60 s im Speicher | kein Log | — |
| V3 | Suche, Coverage, Kacheln (über `gateway`) | Daten finden und anzeigen | P6, P14, P15, P18 | Hetzner; Quellen (nur Server-IP) | Caches 5 min bis 7 Tage (E4) | Hash als Schlüssel, Query nie im Log | Quellen weltweit, ohne Personendatum [A] |
| V4 | Ortssuche | Ort finden | P16, P17 | OSMF | 30 Tage / 24 h (E4) | über `gateway`, ohne IP des Nutzers | UK [S] |
| V5 | Processing, Export, Teilen | Ergebnisse rechnen und teilen | P8–P13 | Hetzner; Empfänger eines Links | 7 bzw. 30 Tage | zufällige IDs, Löschschlüssel als Hash, signierte Links 15 min | — |
| V6 | Kartendienste im Browser | Basiskarte, Relief, Vorschau | P32–P35 | Esri, OpenFreeMap, Amazon, Quellen | nach Anbieter | keine; CSP berichtend | USA u. a. [S] |
| V7 | Speichern im Browser | Einstellungen, eigene Jobs | P28–P31 | — | bis Löschen (E7) | bleibt im Browser | — |
| V8 | Sicherung | Wiederherstellen | P19, P20 | Scaleway (Chiffrat) | 30 Tage | age, getrennte Schlüssel, Object Lock | — (FR) |
| V9 | Kontakt, Bug-Reports | Anfragen, Auskunft, Fehler | P23, P24 | Registrar, Mail-Anbieter, GitHub | Postfach: offen (E10); GitHub dauerhaft | — | USA (GitHub) [S] |
| V10 | *Teil 2:* Konten, Keys, Audit | Anmelden, Keys für Quellen, Kontingente | K1–K10 | Keycloak selbst betrieben; Versanddienst (A15) (Nachtrag M6-15) | §2.3 | `adr/0034` §5, §9; `adr/0043` | FR (A15, EU) |

---

## 4. Auftragsbearbeiter und Empfänger (Prüfpunkte für den Anwalt)

**AB** = Auftragsbearbeiter (DSG Art. 9 [S], DSGVO Art. 28 [S]); **E** = eigener Empfänger bzw. Dritter. **Grundlage der Bekanntgabe ins Ausland:** Staatenliste in Anhang 1 DSV (EU/EWR-Staaten und weitere [S]); für die USA nur zertifizierte Unternehmen über das Swiss-U.S. Data Privacy Framework, das der Bundesrat ab 15.09.2024 anerkannt hat [S]; sonst Garantien (Standardklauseln) oder Ausnahmen nach Art. 17 [S]. Staat und Status je Anbieter sind Vorwissen [S], nicht geprüft.

| # | Anbieter | Rolle | Was er sieht | Staat (Sitz / Daten) | Grundlage der Bekanntgabe (Vorschlag) | AV-Vertrag | Prüfpunkt |
|---|---|---|---|---|---|---|---|
| A1 | Hetzner (Server, Object Storage) | AB | alles auf dem Server und im Bucket (P1–P20) | DE / DE (FSN1) | Staatenliste | ja, Standardvertrag nach DSGVO [S] | R6 (M6-12) |
| A2 | Scaleway (Sicherung) | AB | nur Chiffrat | FR / FR (`fr-par`) | Staatenliste | nötig bei reinem Chiffrat? | R6 |
| A3 | Registrar bzw. Mail-Anbieter (Funktionsadresse) | AB | Mails an die Funktionsadresse | nicht im Repo | je nach Anbieter | ja | R6; Otto nennt den Anbieter |
| A4 | healthchecks.io | AB oder keiner | Checknamen, Zeiten, Befundzeilen, IP des Servers; keine Nutzerdaten (P21) | LV / DE bei Hetzner [S] | Staatenliste | voraussichtlich nicht nötig [A] (O11) | R6 |
| A5 | Better Stack | wie A4 | `/health`, Zertifikat | CZ bzw. USA [S] | offen | wie A4 | R6 |
| A6 | ntfy.sh | wie A4 | kritische Befundzeilen (Rückfallweg) | USA [S] | DPF-Zertifizierung nicht geprüft | wie A4 | R6, R18 |
| A7 | GitHub (Repo, Images, Harvest-App, Bug-Reports) | E (Bug-Reports: eigene Handlung des Meldenden) | keine Nutzerdaten der Plattform; Bug-Reports, die Nutzer selbst schreiben | USA [S] | DPF [S] | nein [A] | R6, R19 |
| A8 | Let's Encrypt | E | Domain, ggf. ACME-Mail | USA [S] | keine Nutzerdaten | nein | — |
| A9 | Esri | E (Browser) | volle IP, Ausschnitt (P32) | USA [S] | DPF oder Einwilligung (R4) | nein (eigene Verantwortung des Anbieters [A]) | R4, R7 |
| A10 | OpenFreeMap | E (Browser) | volle IP, Ausschnitt (P33) | nicht geprüft | je nach Staat | nein | R4 |
| A11 | Amazon (Terrain Tiles) | E (Browser) | volle IP, Ausschnitt (P34) | USA [S] | DPF [S] oder Einwilligung | nein | R4 |
| A12 | OSMF (Nominatim) | E (über den Server) | Suchtext ohne IP (P17) | UK [S] | Staatenliste [S] | nein | R20 |
| A13 | Betreiber der Quellen | E (Browser: Quicklooks, Originale; Server: nur Server-IP) | volle IP bei P35 | viele Staaten | je nach Staat; Download als eigene Handlung | nein | R17 |
| A14 | Identity-Provider (Teil 2) | **entfällt als Empfänger:** Keycloak läuft selbst auf dem Server (Nachtrag M6-15, `adr/0043` I1 = 1); die Daten liegen bei A1 | — | — | — | — | — |
| A15 | Scaleway (Transactional Email; Nachtrag M6-15) | AB | Empfängeradresse und Inhalt der Mails zu Konten, Logs des Dienstes (K10) | FR / EU, ohne Unterauftragsbearbeiter außerhalb der EU [O, Otto im M6-Chat 03.12.2026] | Staatenliste | ja (neu; Logfrist prüfen) | R6; T3 (M6-12) |

---

## 5. Folgenabschätzung (Entwurf)

Pflicht nach DSG Art. 22 bei voraussichtlich hohem Risiko, insbesondere bei umfangreicher Bearbeitung besonders schützenswerter Daten oder systematischer Überwachung öffentlicher Bereiche [S]; DSGVO Art. 35 entsprechend [S]. Für Konten und Keys verlangt `adr/0034` F9 sie vor dem öffentlichen Betrieb mit Keys.

### 5.1 Teil 1: Vorprüfung [A]

| Merkmal | Befund | Bewertung |
|---|---|---|
| Besonders schützenswerte Daten | keine Kategorie nach DSG Art. 5 lit. c [S] wird erhoben; eine AOI kann im Einzelfall auf Wohnort, Religion oder Gesundheit (Klinik) deuten | gering, aber nicht null; Minimierung (E1, E2, E4) |
| Umfang | öffentliche Plattform, Zahl der Besucher unbekannt; keine Profile | mittel |
| Verknüpfung | ohne Konto keine Kennung über Sitzungen; Verknüpfung nur über Zeit und /24-Präfix in P1 mit P5 | gering nach E1 |
| Überwachung, Profiling | keine | — |
| Ausland | Kacheln im Browser (USA) | Informationspflicht, R4 |
| Betroffenenrechte | ohne Konto kaum zuordenbar; Permalink über Link löschbar | Auskunft praktisch nur zu Permalinks und Mails |

**Ergebnis (Vorschlag):** Für Teil 1 voraussichtlich kein hohes Risiko; keine Folgenabschätzung nötig, die Vorprüfung wird dokumentiert und mit E1–E4 umgesetzt. Bestätigung durch den Anwalt: R21.

### 5.2 Teil 2: Konten und Keys

**Beschreibung:** Konten über einen Identity-Provider (M6-15); fremde Keys der Nutzer (zuerst CDSE) liegen verschlüsselt mit geteiltem Schlüssel (Cookie-Hälfte und Instanzschlüssel, `adr/0034` §5.2); Jobs mit Key über eine Freigabe je Lauf (§5.4); Audit der Key-Nutzung ohne Inhalt.

**Notwendigkeit und Verhältnismäßigkeit [A]:** Keys nur, weil Quellen sie verlangen (Vorgabe Otto 11.11.2026); Sitzung erst beim ersten Key (Minimierung); keine IP, kein User-Agent, keine AOI an der Key-Zeile; Frist 30 Tage ohne Nutzung.

| # | Risiko für Betroffene | Ursache | Maßnahme (Quelle) | Restrisiko [A] |
|---|---|---|---|---|
| F1 | Zugang zum Konto des Nutzers bei der Quelle fließt ab | Abfluss der Datenbank oder Sicherung | Chiffrat ohne Instanzschlüssel nutzlos (`adr/0034` T1); Sicherung mit age (E5). *Nachtrag 19.12.2026:* ohne Gerätecookie öffnen Datenbank **plus** S29 alle Keys (`adr/0034` T13); S29 nie in der Sicherung der Datenbank | gering (Otto, 19.12.2026) |
| F2 | dasselbe bei Übernahme des Servers | RCE im `tiler`, gestohlener Admin-Schlüssel | nur Keys laufender Anfragen im Speicher, Cache ≤ 60 s (T2); Härtung M6-05; Egress-Proxy erst F16. *Nachtrag 19.12.2026:* ein übernommener Server mit S29 und Datenbank öffnet alle Keys, nicht nur die laufender Anfragen (`adr/0034` T13) | mittel (Otto, 19.12.2026: der Server wird nicht leichter übernommen, nur der Schaden ist größer; die Keys sind begrenzt und widerrufbar, `adr/0034` T9) |
| F3 | Key wird im Browser gelesen | XSS | `HttpOnly`, CSP erzwungen vor dem ersten Key (T3, M5-45, Z13) | gering |
| F4 | Key in Logs, URLs, Fehlern, `recipe.json` | Fehler im Code | Fangwert-Test (`adr/0034` §5.5); M6-16 | gering |
| F5 | Kontingent oder Sperre beim Anbieter durch andere | falscher Key an der Anfrage | Key je Lesevorgang (T7), Grenzen je Key (T10) | gering |
| F6 | Bewegungs- bzw. Interessenprofil über Konto + AOIs | Jobs, Permalinks, Logs am Konto | Logs ohne Kennungen (E1, E2); Fristen wie Teil 1; Audit ohne AOI | gering bis mittel |
| F7 | Löschung unvollständig | Sicherung mit Object Lock und WAL | D3; Keys in einer Sicherung nur mit S29 lesbar (Nachtrag 19.12.2026: ohne Cookie; nach dem Löschen des Kontos bleibt das Chiffrat bis zum Ablauf der Sicherung); Konto: Löschliste bei Wiederherstellung | mittel bis D3 entschieden |
| F8 | Verlust oder unbemerkte Verfälschung von Konten | Speicherfehler ohne ECC (`adr/0042` §5.1), Plattenausfall | Daten-Prüfsummen, `checksum_failures`-Alarm, Restore-Test, WAL; ECC-Entscheidung vor der Bestellung (M6-13a, D6) | mittel ohne ECC |
| F9 | Nutzung im Namen des Nutzers ohne Grundlage | Plattform liest bei CDSE mit fremdem Key | Bedingungen des Anbieters (`adr/0027` F7), Rechtsrat | offen (R22) |
| F10 | Identity-Provider im Ausland | Wahl in M6-15 | **selbst betrieben** (Keycloak, `adr/0043` I1 = 1); Mail über einen Dienst in der EU (A15) (Nachtrag M6-15) | gering |

**Offene Punkte für M6-15:** Wahl des Identity-Providers, Fristen für Audit und Konten, Löschweg, Rollen; Bewertung von K3 (age-Identität auf dem Server, `adr/0042` §6.3) neu mit Konten.

**Nachtrag M6-17b (08.12.2026, Plan `docs/plans/m6/m6-17b-konten-backend.md` §3.10, A8 = 1):** Zu K9: Keycloak speichert genau ein Ereignis, `UPDATE_EMAIL`, 7 Tage lang, mit alter und neuer Adresse (für den Hinweis an die alte Adresse, I15); keine Listener, also nichts davon im Log. Die IP im Ereignis ist die des Proxys, der die Adresse des Besuchers nicht weitergibt (M6-14 K10). Zu K1: Konto, Sitzung (nur Hash), Audit (Hashes, 90 Tage) und Löschliste (Hash der `sub`) im Schema `identity`; die E-Mail liest `api` nur beim IdP und speichert sie nicht. Die App verschickt zwei feste Mails über einen eigenen Zugang am Relay (A15).

**Nachtrag M6-23 (18.12.2026, Plan `docs/plans/m6/m6-23-sicherung-wal.md` §4.3, Auflage a Ottos):** Zu D3, P19, K8 und E5: Der Satz für `/privacy` heißt **„Sicherungen laufen spätestens 32 Tage nach einer Löschung ab“** statt „nach spätestens 30 Tagen“. Keine Aufbewahrung kommt unter die Sperre von 30 Tagen (Object Lock COMPLIANCE); der Dump läuft nach 31 Tagen ab und wird vom nächsten Lauf des Lebenszyklus entfernt, die Sicherung mit WAL hält 4 Vollsicherungen (rund 28 Tage), dann Sperre und Lebenszyklus. M6-12 Teil B übernimmt den Satz; die Löschliste bei jeder Wiederherstellung bleibt.

**Nachtrag M6-15 (03.12.2026, `adr/0043`):** Wahl des Identity-Providers (Keycloak, selbst betrieben), Fristen für Audit und Konten (§7.3), Löschweg (in `api` und im IdP, Löschliste für beide) und Rollen (`user`, `operator` mit zweitem Faktor) sind entschieden; Bestand K1–K10 und Empfänger A14, A15 sind nachgetragen. Offen bleibt die Bewertung von K3 (age-Identität auf dem Server) mit Konten.
**Datenschutzteil der ECC-Frage (D6):** Ohne ECC kann ein gekipptes Bit eine Seite verfälschen, bevor Postgres ihre Prüfsumme rechnet; der Fehler bleibt dann unerkannt (`adr/0042` §5.1). Bis Teil 1 ist alles nachholbar; ab dem ersten Konto liegen Daten auf dem Server, die nur die Sicherung zurückbringt. Für die Integrität (DSG Art. 8 [S]) zählt deshalb: Mit Konten ist ECC eine Maßnahme gegen F8, die Prüfsummen, Restore-Test und WAL nicht ganz ersetzen [A]. Die Entscheidung gehört vor die Bestellung (M6-13a), weil ein späterer Umzug eine Wiederherstellung plus neue Einrichtungsgebühr ist (`adr/0042` §5.5).

**Konsultation des EDÖB** (DSG Art. 23 [S]) nur, wenn nach den Maßnahmen ein hohes Restrisiko bleibt; nach diesem Entwurf nicht [A], Bestätigung R21.

---

## 6. Befunde als Aufgaben (nicht gebaut)

| # | Befund | Ziel | Umfang (Vorschlag) | Stufe | Wohin (D7) |
|---|---|---|---|---|---|
| E1 | Kachelpfade mit Szene und `z/x/y` in den Access-Logs von Proxy und `tiler` (P1, P2, P5) | kein Ort, keine Szene im Log | nach D1: Regel in `loggable_path` für Kachelpfade des `tiler` (Szene → `{itemID}`, `x/y` → `{x}/{y}`, Zoom bleibt); gleiche Regel als `replace`-Filter im Caddyfile (`redacted`); Gleichlauf-Test: dieselben Beispielpfade ergeben in beiden dieselbe Zeile; Fangwert-Szene darf in keinem Log stehen | B | M6-16 (**gebaut** 05.12.2026 in M6-16 PR 1, `docs/plans/m6/m6-16-logs-ohne-kennungen.md` §3.1: alle Regeln von `loggable_path` auch im Proxy, dazu Auswahl von Mosaik und Übersicht, `/point/{lon},{lat}` und `/stac/…/items/<szene>`) |
| E2 | `gateway_path` mit Kennungen (P6) | kein Pfad einer Nutzeranfrage im Klartext im Log; Verknüpfung höchstens innerhalb eines Tages | nach D2: `log_paths` je Prozess aus der Konfiguration (`api`, `tiler`, `worker` aus; `harvester` und Harvest-Lauf an); statt des Pfads `gateway_path_hmac` = HMAC-SHA256 mit **täglich wechselndem Schlüssel**, gekürzt wie `gateway_query_sha`. Der Schlüssel liegt nur im Speicher oder als kurzlebiges Secret, nie im Log, nie in der Sicherung, und wird nach dem Wechsel verworfen; ob alle Prozesse denselben Tagesschlüssel teilen (Verknüpfung über Prozesse) oder jeder seinen eigenen hat, entscheidet M6-16. Vorschlag [A]: derselbe Tagesschlüssel auch für `gateway_query_sha` (heute je Prozess, ohne Wechsel). **Bezeichnung: pseudonym, nicht anonym** (innerhalb eines Tages verknüpfbar; wer den Schlüssel des Tages hat, kann aufzählbare Szenen-IDs zurückrechnen). Tests: Fangwert-Szene nie im Log; zwei Tage ergeben verschiedene Werte; Schlüssel in keiner Ausgabe | B | M6-16 (**gebaut** 05.12.2026 in M6-16 PR 1: ein Schlüssel je Prozess und UTC-Tag, auch für `gateway_query_sha`; an nur mit `EARTHX_GATEWAY_LOG_PATHS=on` im Harvest; `docs/plans/m6/m6-16-logs-ohne-kennungen.md` §3.2) |
| E3 | `X-Request-ID` vom Browser wird übernommen (P7) | eine übernommene ID hat das erwartete Format | Zusatz Otto: nur bei passendem Format (Länge, Zeichensatz) übernehmen, sonst neu erzeugen. **Gebaut und getestet** (§1a, Zusatz); bleibt als Regel im Fangwert-Test von M6-16. Vorschlag: Muster von `{1,64}` aus Buchstaben, Ziffern und `-` auf 32 Hex-Zeichen (eigenes Format) verengen | A | M6-16 (**gebaut** 05.12.2026 in M6-16 PR 1: genau 32 Hex-Zeichen, L5 = 1) |
| E4 | Such- und Ortssuche-Cache ohne Aufräumen (P15, P16) | Frist wirkt auch in der Tabelle | nach D4: `DELETE … WHERE expires_at < now()` in `jobs/cleanup.py` (Batches wie dort); Ortssuche: Schlüssel als HMAC mit Secret statt SHA-256, aus demselben Grund wie D2 (ein einfacher Hash über einen Suchtext lässt sich durch Ausprobieren prüfen) [A] | B | M6-16 (**gebaut** 05.12.2026, Draft-PR [#527](https://github.com/oscipal/earthX/pull/527): stündliches Löschen beider Caches, Ortssuche mit HMAC über Secret `geocode/cache_key`) |
| E5 | Sicherung hält Gelöschtes bis 30 Tage (P19) | Löschung nachvollziehbar und offengelegt | nach D3: Satz in `/privacy`; Löschliste im Handbuch (§12.4) für die Wiederherstellung; Teil 2 in M6-15 | C → B | M6-12 Teil B (Text), M6-08-Nachtrag (Handbuch) |
| E6 | lokaler Dump vor Migrationen unverschlüsselt, Frist „die letzten zwei“ (P20) | Frist in Tagen | höchstens 30 Tage, sonst löschen; oder mit age verschlüsseln wie P19 | B | M6-16 (**gebaut** 05.12.2026, Draft-PR [#527](https://github.com/oscipal/earthX/pull/527): höchstens 14 Tage und zwei Dumps, `deploy/dump-prune.sh` am Timer von M6-22) |
| E7 | Jobliste im Browser hält Aufträge mit Fläche ohne Frist (P29) | Fläche verschwindet mit dem Job | `order` eines abgelaufenen oder gelöschten Jobs nach z. B. 30 Tagen leeren, Zeile bleibt; Knopf „Clear list“ prüfen; Test in `jobShelf` | B | neu M6-21 (Frontend) |
| E8 | Datenschutzerklärung braucht den Bestand | `/privacy` nennt alle Orte aus §2 und Empfänger aus §4 | Gliederung = §3; zusätzlich zu M6-12: `recipe.json` im Ergebnis, Caches, Sicherung (E5), Bug-Reports auf GitHub, Quicklooks/Originale direkt von Quellen | C (Text mit Anwalt) | M6-12 Teil B |
| E9 | „kein Nutzerdatum im Body“ der Herzschläge ist nur Kommentar (P21) | Regel als Test | Test: Body von `watch.sh` und `harvest-cycle.sh` ohne Pfad mit Kennungen, ohne IP, ohne Domain (Fangwerte) | B | M6-16 (**gebaut** 05.12.2026, Draft-PR [#527](https://github.com/oscipal/earthX/pull/527): Fangwert-Tests; `scrub` in `watch.sh`, `redact` mit IPv6 und Domain) |
| E10 | Fristen ohne Regel: Ausgaben des Harvest-Laufs (P22), Postfach der Funktionsadresse (P23) | jede Ablage hat eine Frist | Harvest-Ausgaben z. B. 90 Tage per Timer; Postfach: Regel im Handbuch (Otto) | B / Otto | neu M6-22 bzw. Handbuch (**M6-22 gebaut** 05.12.2026: 90 Tage per Timer, `docs/plans/m6/m6-22-frist-harvest-ausgaben.md`; Postfach: Entwurf in `betrieb.md` §11, Frage R25 in M6-12 §5) |
| E11 | Teil 2: Fristen und Löschweg für Konten, Audit, Kontingente, WAL (K1–K9) | Bestand vor M6-17 vollständig | M6-15 schreibt §2.3 und §5.2 fort; Fangwert-Test für Keys wie `adr/0034` §5.5 | C | M6-15, M6-17, M5-45 |

**Bezeichnungen:** Platzhalter (E1) entfernen die Kennung, das Ergebnis ist ohne Bezug auf die Szene. HMAC-Werte (E2, `gateway_query_sha`, E4) sind **pseudonym, nicht anonym**; so stehen sie auch in der Datenschutzerklärung (E8).

**Nicht als Befund:** Fristen 7 Tage (Proxy) und 14 Tage (Journal) bleiben nach D1 = 1 wie entschieden (`adr/0042` §6.5); O9 (Frist nach Aufsichtsbehörden) bleibt beim Anwalt (R4).

---

## 7. Fragen an den Anwalt (ergänzend zu R1–R14 aus M6-12)

| Nr. | Frage | Bezug |
|---|---|---|
| R15 | Sind Kachelkoordinaten und Szenen-IDs mit Zeitstempel und /24-Präfix Personendaten? Genügt die Maskierung nach E1? | P1, P5, P6 |
| R16 | Liegt in den Anfragen des Servers an die Quellen (Szene, Bereich, ohne Nutzer-IP) eine Bekanntgabe von Personendaten? | P18 |
| R17 | Quicklooks und Originale lädt der Browser direkt von der Quelle (viele Staaten, oft unbekannt): Reicht ein allgemeiner Hinweis in `/privacy`, oder braucht jede Quelle eine Nennung? | P35, A13 |
| R18 | Überwachungsdienste mit Daten nur des Betreibers (healthchecks.io, Better Stack, ntfy.sh in den USA): Bekanntgabe ins Ausland überhaupt berührt? | P21, A4–A6 |
| R19 | Bug-Reports über GitHub: Muss `/privacy` darauf hinweisen, und wer ist Verantwortlicher für den Inhalt der Meldung? | P24, A7 |
| R20 | Ortssuche: Ist der Suchtext an die OSMF (UK) eine Bekanntgabe ins Ausland mit Informationspflicht? | P17, A12 |
| R21 | Bestätigt der Anwalt die Vorprüfung (§5.1: keine Folgenabschätzung für Teil 1) und den Entwurf für Teil 2 (§5.2), auch ohne Konsultation des EDÖB? | §5 |
| R22 | Darf die Plattform mit dem Key eines Nutzers bei CDSE in dessen Namen lesen (`adr/0027` F7, `adr/0034` §9)? | F9 |
| R23 | Löschanfragen gegen Sicherungen mit Object Lock (Compliance, 30 Tage): genügt Offenlegung plus Löschliste bei Wiederherstellung? | E5, D3 |
| R24 | Verzeichnis (§3): Pflicht für eine Privatperson, und genügt diese Form (CH und ggf. DSGVO Art. 30)? | §3, ergänzt R5 |

---

## 8. Folgen für andere Dokumente

Nicht in diesem PR; jeweils mit der genannten Aufgabe bzw. durch Otto.

- M6-Plan §6: M6-16 Umfang um E1–E4, E6, E9 erweitern; neue Zeilen M6-21 (E7, Jobliste im Browser, Stufe B, Frontend) und M6-22 (E10, Frist der Harvest-Ausgaben, Stufe B).
- M6-12: §2 um P5, P11, P15, P16, P19, P24 ergänzen bzw. auf diesen Plan verweisen; §5 Verweis auf R15–R24.
- `adr/0042` §5.5 („in M6-14 bzw. M6-15, vor dem ersten Konto“): Nachtrag nach D6, Entscheidung über ECC vor der Bestellung in Phase 0 der Go-Live-Anleitung (M6-13a); Otto gibt es an M6-13a weiter. Der Datenschutzteil steht in §5.2.
- `docs/betrieb.md` §12.4: Löschliste (E5), wenn D3 = 1.

---

## 9. Quellen

**Im Repo (P, 03.12.2026):** wie unter „Grundlage“.

**P-Chat:** wie M6-12 §8 (DSGVO Art. 27, DSA Art. 13, UWG Art. 3 lit. s).

**Nicht geprüft** (aus der Sitzung nicht erreichbar [M], Stand 03.12.2026):
- Schweiz: https://www.fedlex.admin.ch/eli/cc/2022/491/de (DSG: Art. 5, 6, 7, 8, 9, 12, 16, 17, 19, 22, 23, 25, 31) · https://www.fedlex.admin.ch/eli/cc/2022/568/de (DSV: Art. 24, Anhang 1) · https://www.fedlex.admin.ch/eli/cc/1997/2187_2187_2187/de (FMG Art. 45c) · https://www.edoeb.admin.ch/ (Leitfäden zu DSFA und Verzeichnis; Swiss-U.S. DPF)
- EU: https://eur-lex.europa.eu/eli/reg/2016/679/oj (DSGVO Art. 3, 6, 28, 30, 32, 35) · https://eur-lex.europa.eu/eli/dir/2002/58/oj (ePrivacy Art. 5 Abs. 3)
- Anbieter: https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner · https://www.scaleway.com/en/contracts/ · https://healthchecks.io/privacy/ · https://betterstack.com/dpa · https://docs.ntfy.sh/privacy/ · https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement · https://letsencrypt.org/privacy/ · https://www.esri.com/en-us/privacy/overview · https://openfreemap.org/ · https://aws.amazon.com/privacy/ · https://osmfoundation.org/wiki/Privacy_Policy · https://www.dataprivacyframework.gov/list
