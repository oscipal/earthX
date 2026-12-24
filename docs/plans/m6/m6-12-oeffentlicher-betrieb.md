# M6-12 — Öffentlicher Betrieb: Rechtstexte und Grenzen je IP

**Stand:** 03.12.2026, **Fassung 2, fertig.** Die Antworten Otto auf S1–S12 stehen in §1a, die Pflichtenliste in §4, der Plan für Teil B in §6. Draft-PR [#509](https://github.com/oscipal/earthX/pull/509); Fassung 1 (Rückfragen) ist der erste Commit dort.
**Aufgabe:** M6-12 laut `docs/plans/m6/m6-server-und-konten.md` §5, Teil C (Liste der Pflichten mit Quellen, Plan für Teil B). **Stufe C:** nur Dokumente, kein Code, ein Draft-PR.
**Grundlage:** M6-Plan §0 Punkt 7, §5 (M6-12), §9.1 Punkt 10, §11 (O9, O11, O14), §12 F6; `docs/adr/0042-betrieb-auf-einem-server.md` §6.5, §7.1–§7.3; `docs/plans/m5/m5-27-abnahme.md` §15.4; `docs/ENTSCHEIDUNGEN_2026-09-18.md` §4 (AGPL §13); Entscheidungslog (20.09.2026 „Ratenbegrenzung der Coverage … vertagt“, „Ortssuche … Nominatim-Bedingungen“; 01.12.2026 „Öffentliche Domain“, „M6-04, Antworten Otto“ (L1, L2); 02.12.2026 „Öffentlicher Name und Crawler-Token getrennt“); `docs/ui/leitfaden.md` (Grundsatz 4, Settings, Basemap); `docs/plans/vp3/ui-02-basemap-projektion.md`; `deploy/proxy/` (`Caddyfile`, `about/crawler.html`); `compose.prod.yaml` (Dienst `proxy`); `deploy/release.sh` (`EARTHX_RELEASE_COMMIT`); `docs/betrieb.md` §9.1, §10.2 (N2); `docs/plans/m6/m6-09-ueberwachung.md`; `docs/plans/m6/m6-11-ausgehende-ip.md`; `docs/plans/m3/m3-07a-ortssuche-backend.md` §2.1; `docs/adr/0033-freigabe-gelisteter-eintraege.md` (Nachtrag 23.11.2026, Lizenzklassen); `docs/KLAERUNGEN.md` B11 (Nachträge 27.11., 29.11.2026); `backend/catalog/licenses/terms.yaml`, `backend/catalog/display_rules.yaml`; `frontend/src/basemaps.ts`, `overlays.ts`, `relief.ts`, `preferences.ts`, `jobShelf.ts`, `permalink.ts`; `LICENSE` (AGPL-3.0-or-later).
**Im PR:** dieser Plan und eine Zeile im Entscheidungslog. **Unverändert:** `backend/`, `frontend/`, `deploy/`, `compose.prod.yaml`, `.github/`, `.claude/`, `CLAUDE.md`, Backlog, ADRs. Kein Konto, kein Vertrag, keine Quelle der Plattform abgefragt; kein Name, keine Anschrift, keine Domain, keine Adresse im Repo.

**Belegstufen** wie in `adr/0042`, mit einer Ergänzung:

- **M:** in dieser Sitzung gemessen.
- **P:** am Primärdokument gelesen; im Repo mit Pfad.
- **P-Chat:** im M6-Chat am 03.12.2026 geprüft (Angabe Otto). Der Wortlaut liegt nicht im Repo; der Plan übernimmt nur, was Otto dazu nennt.
- **S:** Vorwissen oder Suchtreffer, Wortlaut nicht geprüft. Jede S-Zeile steht in der Quellenspalte als **„nicht geprüft“** mit URL.
- **A:** eigene Ableitung.

**Keine Zeile dieses Plans ist Rechtsberatung.** Jede Zeile ist eine Vorlage für den Rechtsrat (S5 = 1: ein Anwalt in der Schweiz prüft Liste und Texte, bevor die Zugangssperre fällt).

**Erreichbarkeit der Quellen (03.12.2026) [M]:** Aus dieser Sitzung war keine Rechts- und Lizenzquelle abrufbar, weder mit `curl` (keine Antwort von `www.gnu.org`, `eur-lex.europa.eu`, `operations.osmfoundation.org`, `www.ris.bka.gv.at`, `www.gesetze-im-internet.de`, `www.hetzner.com`, `healthchecks.io`, `www.esri.com`; `github.com` mit `403`) noch über das Abrufwerkzeug eines Hilfsagenten (`www.gnu.org`, `eur-lex.europa.eu`: Host nicht auflösbar). Nach S12 = 2 bleibt das so: Geprüft sind nur die Texte im Repo (P) und die vier Seiten aus dem M6-Chat (P-Chat); alles andere steht als „nicht geprüft“ mit URL.

---

## 0. Kurzfassung

1. **Betreiber:** Privatperson mit Wohnsitz in der **Schweiz**, ohne Einnahmen (S1 = 4, S2 = 1 als Annahme, S3 = 1). Für den Betreiber gilt Schweizer Recht: UWG Art. 3 Abs. 1 lit. s (Impressum; ob es private, unentgeltliche Angebote erfasst, ist strittig [P-Chat]) und das revidierte DSG (Informationspflicht, Auftragsbearbeitung, Bekanntgabe ins Ausland). **EU-Recht** gilt nur, soweit sich die Plattform an Nutzer in der EU richtet: die DSGVO über Art. 3 Abs. 2, dazu der Vertreter nach Art. 27 mit der Ausnahme in Abs. 2 lit. a [P-Chat]. Der DSA greift nur, wenn Munin.earth ein Vermittlungsdienst ist; dann gelten Kontaktstellen und Rechtsvertreter nach Art. 11–13 [P-Chat für Art. 13]. **Ob ein Vertreter in der EU nötig ist (DSGVO Art. 27, DSA Art. 13), ist eine eigene Frage an den Anwalt (R1), weil daraus laufende Kosten entstehen können.**
2. **Vier Seiten, statisch über den Proxy** wie `/about/crawler`: `/legal` (Impressum und Kontakt), `/privacy` (Datenschutzerklärung), `/terms` (Nutzungsbedingungen) und `/source` (AGPL §13: Weiterleitung auf den Quellcode genau des laufenden Commits). Die Texte sind nur auf Englisch (S6 = 2); ob eine deutsche Fassung nötig ist, prüft der Rechtsrat. Name und Anschrift stehen nur in Ottos Konfiguration.
3. **Ein Link je Seite im App-Rahmen.** Empfohlen ist die Zeile der Kartenattribution, weil Pflichtangaben laut Leitfaden dorthin gehören. Das wird ein eigener Frontend-PR nach Absprache mit der A-Reihe.
4. **Grenzen je IP am Proxy** mit dem Caddy-Modul `caddy-ratelimit` (S10 = 1), getrennt in sieben Gruppen. Vorschläge: Kacheln 1200, Suche 120, Ortssuche 20, Coverage 30, Processing lesen 300 und Seiten 120 Anfragen je Minute (§6.3). Herkunft, Fassung und Pinning des Moduls prüft Teil B; die Erlaubnis für `.github/` gibt Otto erst im Starttext von Teil B.
5. **Nach dem Aufheben der Sperre (S9 = 1):** Lesen ist offen. Schreibende Anfragen unter `/processing` (Jobs, Permalinks, Bündel) und `/aoi/upload` bleiben hinter der Basic Auth. Die Sperre fällt in einem Go-Live-Schritt per Variable (`EARTHX_ACCESS=public`), erst nach der Freigabe durch den Anwalt (§7).
6. **Befunde für andere Aufgaben:**
   - Der Host des Reliefs (`s3.amazonaws.com`) fehlt in der CSP und muss vor M5-45 hinein (Zeile Z13).
   - Die Weiterleitung der Funktionsadresse beim Registrar macht Registrar und Postfach zu Auftragsbearbeitern (Z9).
   - Auskunft und Löschung gelten schon in Teil 1, etwa für Permalinks und Logs (Z6).

---

## 1. Rückfragen an Otto (Fassung 1)

Wortlaut der Fassung 1, beantwortet in §1a.

**S1 — Sitz bzw. Wohnsitz des Betreibers (Staat)?** 1 Österreich · 2 Deutschland · 3 anderer EU/EWR-Staat · 4 außerhalb des EWR. *(Tatsache, keine Empfehlung.)*
**S2 — Als wer?** 1 Privatperson, nicht gewerblich · 2 Einzelunternehmer · 3 Gesellschaft · 4 Verein. *(Tatsache.)*
**S3 — Einnahmen?** 1 keine **(Empfehlung)** · 2 Spenden · 3 Werbung/Sponsoring · 4 Bezahlangebot geplant.
**S4 — Kontakt im Impressum?** 1 eigene Funktionsadresse für Recht und Datenschutz plus Postanschrift, beides nur in Ottos Konfiguration **(Empfehlung)** · 2 dazu Formular · 3 dazu Telefon · 4 Zustelladresse eines Dienstleisters.
**S5 — Rechtsrat?** 1 Anwalt im Land aus S1 prüft vor dem Aufheben der Sperre **(Empfehlung)** · 2 Muster und eigene Prüfung · 3 nach dem Go-Live.
**S6 — Sprache der Rechtstexte?** 1 Deutsch maßgeblich, Englisch als Übersetzung **(Empfehlung)** · 2 nur Englisch · 3 nur Deutsch.
**S7 — Kacheln fremder Anbieter direkt im Browser?** 1 so lassen, in der Datenschutzerklärung nennen, Rechtsgrundlage durch den Rechtsrat **(Empfehlung)** · 2 Vorgabe auf OpenFreeMap · 3 erst nach Einwilligung · 4 über den eigenen Server (Konflikt mit B8).
**S8 — Esri World Imagery?** 1 bleibt, wenn S3 = 1 und die Esri-Bedingungen es tragen, sonst 2 **(Empfehlung)** · 2 vor dem Go-Live ersetzen · 3 ArcGIS-Konto mit Schlüssel.
**S9 — Was ist nach dem Aufheben offen?** 1 Lesen offen, schreibende Anfragen unter `/processing` und `/aoi/upload` hinter Basic Auth **(Empfehlung)** · 2 dazu Permalinks offen · 3 `/processing` ganz gesperrt.
**S10 — Technik der Grenzen je IP?** 1 Caddy mit `caddy-ratelimit` als eigenes Image **(Empfehlung)** · 2 Middleware in `api`/`tiler` · 3 nur nftables.
**S11 — Nutzungsbedingungen?** 1 kurze eigene **(Empfehlung)** · 2 keine.
**S12 — Quellen nicht erreichbar?** 1 Hosts freigeben, zweite Runde **(Empfehlung)** · 2 „nicht geprüft“, der Rechtsrat prüft · 3 Otto liefert Stellen.

## 1a. Antworten Otto (03.12.2026)

| Frage | Antwort | Folge im Plan |
|---|---|---|
| S1 | **4: Schweiz** (außerhalb des EWR) | Rechtsrahmen §3 neu: Schweizer Recht für den Betreiber, EU-Recht nur bei Ausrichtung auf Nutzer in der EU |
| S2 | **1: Privatperson, derzeit nicht gewerblich.** Kann sich später ändern; **als Annahme markiert** | Zeilen, die daran hängen, tragen „Annahme S2“; eine Änderung löst eine neue Prüfung aus (§4.3) |
| S3 | **1: keine Einnahmen** | `paid_offer` bleibt `false`; K4 bleibt anzeigbar; Esri nach S8 |
| S4 | **1** | `EARTHX_LEGAL_CONTACT` (Funktionsadresse) und Postanschrift nur in Ottos Konfiguration (§6.2) |
| S5 | **1: Anwalt in der Schweiz** prüft Liste und Texte vor dem Aufheben der Sperre; die Pflicht zu Vertretern in der EU (DSGVO Art. 27, DSA Art. 13) als **eigene Frage** an ihn, weil sie laufende Kosten auslösen kann | Spalte „offen für den Rechtsrat“; Fragenliste §5, R1 |
| S6 | **2: nur Englisch** (Projektregel: Oberflächentexte nur Englisch); ob Deutsch nötig ist, prüft der Rechtsrat | Seiten auf Englisch; R9 |
| S7 | **1**, dazu als eigene Zeile: Host des Reliefs in der CSP ergänzen, bevor die CSP erzwungen wird (M5-45) | Z12, Z13 |
| S8 | **1** | Z17; Esri-Bedingungen nicht geprüft, darum R7 vor dem Go-Live |
| S9 | **1** | §6.4 |
| S10 | **1**; Herkunft, Fassung und Pinning des Moduls prüft Teil B; Erlaubnis für `.github/` erst im Starttext von Teil B | §6.3 |
| S11 | **1** | Z22 |
| S12 | **2** | alle Quellen außer Repo und M6-Chat „nicht geprüft“ |

**Vorgabe Otto zum Rechtsrahmen (03.12.2026):** Schweizer Recht für den Betreiber (UWG Art. 3 Abs. 1 lit. s, strittig für private, unentgeltliche Angebote; revDSG: Informationspflicht, Auftragsbearbeitung, Bekanntgabe ins Ausland, z. B. USA); EU-Recht nur, soweit Nutzer in der EU angesprochen werden: DSGVO Art. 3 Abs. 2 und Art. 27 (Ausnahme Abs. 2 lit. a), DSA (ist Munin.earth ein Vermittlungsdienst? Art. 11–13). Im M6-Chat geprüfte Quellen: `gdpr-info.eu/art-27-gdpr/`, `eur-lex.europa.eu/eli/reg/2022/2065/oj` (DSA Art. 13), `seco.admin.ch/de/onlinehandel` (UWG Art. 3 lit. s), `law.ch` (Impressumspflicht).

---

## 2. Befund: was die Plattform heute verarbeitet [P]

Grundlage der Datenschutzerklärung und der Verträge zur Auftragsbearbeitung. Stand `main` nach #506.

| # | Was | Wo | Personenbezug | Beleg |
|---|---|---|---|---|
| B1 | Access- und Fehler-Log des Proxys | Datei bzw. Journal auf dem Server | IPv4 auf /24, IPv6 auf /48 gekürzt; ohne Query und Kopfzeilen; Access-Log 7 Tage, Journal 14 Tage | `deploy/proxy/Caddyfile` (Snippet `redacted`); `adr/0042` §6.5 |
| B2 | Grenzen je IP (Teil B) | Speicher des Proxys | volle IP im Speicher für die Dauer des Fensters, nicht im Log [A] | §6.3 |
| B3 | Logs der Dienste | Journal, 14 Tage | `gateway_path` mit Kennungen (Szenen-IDs verraten Ort und Zeit), Request-IDs; keine IP [P, M6-Plan §2] | M6-16 (Teil 2) |
| B4 | Permalinks | Postgres, 30 Tage | Auftrag und Ansicht samt AOI; nach S9 = 1 legt sie bis Teil 2 nur Otto an | `frontend/src/permalink.ts`, `backend/earthx/catalog/migrations/012_permalink.sql` |
| B5 | Basiskarte „Satellite“ (Vorgabe) | Browser lädt von `server.arcgisonline.com` | IP und Kachel-Ausschnitt an Esri | `frontend/src/basemaps.ts` |
| B6 | Basiskarten „Streets“, „Grey“, „Outlines“, Overlay „Labels“ | Browser lädt von `tiles.openfreemap.org` | IP an OpenFreeMap | `frontend/src/basemaps.ts`, `overlays.ts` |
| B7 | Overlay „Relief“ | Browser lädt von `s3.amazonaws.com` | IP an Amazon | `frontend/src/relief.ts` |
| B8 | Ortssuche | `api` → `gateway` → Nominatim | der Suchtext geht über den Server an die OSMF, die IP des Nutzers nicht; Cache nur mit Hash des Texts | `backend/earthx/catalog/migrations/005_geocode.sql` |
| B9 | CSP (berichtend) | Proxy | nennt `server.arcgisonline.com` und `tiles.openfreemap.org`, **nicht** `s3.amazonaws.com` | `deploy/proxy/Caddyfile` |
| B10 | Speicher im Browser | `localStorage`: Einstellungen (`earthx.basemap`, `.overlays`, `.projection`, `.theme`, `.tooltips` u. a.), Liste der Jobs, `earthx.permalinks`; `sessionStorage` nur einmal gelesen und gelöscht | kein Cookie, kein Tracking, keine Statistik; an den Server gehen nur Job-IDs in Anfragen | `frontend/src/preferences.ts`, `jobShelf.ts`, `permalink.ts` |
| B11 | Dienstleister (M6-06 bis M6-11) | Hetzner (Server, Object Storage), Scaleway (Sicherung, mit age verschlüsselt), healthchecks.io (Herzschläge), Better Stack (Prüfung von außen), ntfy.sh (Push), GitHub (Repo, Images, Harvest-App) | Hetzner sieht alles auf dem Server; Scaleway nur Chiffrat; die Überwachung sieht keine Daten von Nutzern (`adr/0042` §6.5 [A]); GitHub sieht keine Daten von Nutzern der Plattform [A] | `adr/0042` §6.5, `docs/betrieb.md` §9.1 |
| B12 | Funktionsadresse | Weiterleitung beim Registrar an Ottos Postfach | Mails von Betreibern der Quellen und Nutzern | `docs/betrieb.md` §10.2 N2 |
| B13 | Kontakt für Anbieter der Quellen | `/about/crawler`, offen auch während der Sperre | `EARTHX_CONTACT`; Link auf das Repo | `deploy/proxy/about/crawler.html` |

---

## 3. Rechtsrahmen

| Ebene | Wann sie greift | Was daraus folgt | Beleg |
|---|---|---|---|
| **Schweiz, UWG Art. 3 Abs. 1 lit. s** | Angebot von Waren, Werken oder Leistungen im elektronischen Geschäftsverkehr | klare Angaben zu Identität und Kontaktadresse inkl. elektronischer Post; ob ein privates, unentgeltliches Angebot erfasst ist, ist strittig | P-Chat: https://www.seco.admin.ch/de/onlinehandel, https://www.law.ch (Impressumspflicht); Gesetzestext nicht geprüft: https://www.fedlex.admin.ch/eli/cc/1988/223_223_223/de |
| **Schweiz, revDSG** | jede Bearbeitung von Personendaten durch eine private Person, außer zum ausschließlich persönlichen Gebrauch [S] | Informationspflicht beim Beschaffen (Art. 19, 20 [S]); Auftragsbearbeitung nur mit Vertrag oder Gesetz (Art. 9 [S]); Bekanntgabe ins Ausland nur in Staaten mit angemessenem Schutz laut Bundesrat oder mit Garantien (Art. 16, 17 [S]; Staatenliste in Anhang 1 DSV [S]); Auskunft (Art. 25 [S]) | nicht geprüft: https://www.fedlex.admin.ch/eli/cc/2022/491/de (DSG, SR 235.1), https://www.fedlex.admin.ch/eli/cc/2022/568/de (DSV, SR 235.11) |
| **Schweiz, Speichern im Endgerät** | Bearbeitung von Daten auf fremden Geräten | Information über Zweck und Möglichkeit der Ablehnung (FMG Art. 45c [S]) | nicht geprüft: https://www.fedlex.admin.ch/eli/cc/1997/2187_2187_2187/de |
| **EU, DSGVO** | Art. 3 Abs. 2: Verantwortlicher ohne Niederlassung in der EU, der Personen in der EU Waren oder Dienstleistungen anbietet (auch unentgeltlich [S]) oder ihr Verhalten beobachtet | dann gilt die DSGVO, darunter Art. 13 (Information), Art. 28 (Auftragsverarbeitung) und Art. 27 (Vertreter in der EU) mit der Ausnahme in Abs. 2 lit. a: gelegentliche Verarbeitung, keine umfangreiche Verarbeitung besonderer Kategorien, voraussichtlich kein Risiko [P-Chat für Art. 27] | P-Chat: https://gdpr-info.eu/art-27-gdpr/; Verordnung nicht geprüft: https://eur-lex.europa.eu/eli/reg/2016/679/oj |
| **EU, DSA** | nur für Vermittlungsdienste (reine Durchleitung, Caching, Hosting [S]) mit Angebot in der EU | Art. 11 und 12: Kontaktstellen für Behörden und Nutzer; Art. 13: Rechtsvertreter in der EU für Anbieter ohne Niederlassung dort [P-Chat]; Art. 14: Angaben zu Beschränkungen in den AGB [S]; Art. 16: Melde- und Abhilfeverfahren bei Hosting [S] | P-Chat (Art. 13): https://eur-lex.europa.eu/eli/reg/2022/2065/oj |
| **EU, Speichern im Endgerät** | nationales Recht der Mitgliedstaaten nach ePrivacy-RL Art. 5 Abs. 3 [S]; Anwendbarkeit auf einen Anbieter in der Schweiz offen | Ausnahme für „unbedingt erforderliche“ Speicherung [S] | nicht geprüft: https://eur-lex.europa.eu/eli/dir/2002/58/oj |
| **EU, Barrierefreiheit** | European Accessibility Act für bestimmte Dienstleistungen von Wirtschaftsakteuren an Verbraucher, Ausnahme für Kleinstunternehmen [S] | voraussichtlich nicht anwendbar auf eine Privatperson ohne Einnahmen [A, Annahme S2] | nicht geprüft: https://eur-lex.europa.eu/eli/dir/2019/882/oj |
| **Lizenzen** | AGPL des eigenen Codes; Bedingungen der Daten und Dienste | §4.2 | `LICENSE` [P]; je Zeile |

**Ist Munin.earth ein Vermittlungsdienst? [A, Vorlage für R2]**
- **Teil 1:** Die Plattform zeigt Kataloge, Kacheln und Seiten aus eigener Auswahl. Nutzer speichern nichts für Dritte; Permalinks legt bis Teil 2 nur Otto an (S9 = 1). Damit spricht wenig für Hosting.
- **Kacheln:** Die Kacheln aus fremden Quellen rechnet der `tiler` neu. Ob das „Caching“ oder „Durchleitung“ fremder Information im Sinne des DSA ist, ist offen.
- **Teil 2:** Mit Konten, gespeicherten Aufträgen und offenen Permalinks speichert die Plattform Information im Auftrag der Nutzer. Das spricht für Hosting.

---

## 4. Liste der Pflichten

Spalten:
- **gilt ab:** „Sperre“ heißt „bevor die Zugangssperre fällt“ (F6 = 1, Go-Live §7); „M5-45“ heißt „bevor die CSP erzwungen wird“.
- **Quelle:** URL mit Status. Repo-Pfade sind P (03.12.2026); P-Chat wie oben; sonst „nicht geprüft“.
- **Rechtsrat:** die offene Frage; R-Nummern verweisen auf §5.

### 4.1 Betreiber, Datenschutz, Verträge (Teil 1)

| # | Pflicht | Rechtsgrundlage | Quelle | gilt ab | Plattform liefert | offen für den Rechtsrat |
|---|---|---|---|---|---|---|
| Z1 | **Impressum**: Name, Postanschrift, E-Mail | UWG Art. 3 Abs. 1 lit. s (CH); falls die DSGVO greift, ohnehin Identität und Kontakt des Verantwortlichen in der Datenschutzerklärung (DSGVO Art. 13 Abs. 1 lit. a [S]; DSG Art. 19 Abs. 2 lit. a [S]) | P-Chat: seco.admin.ch/de/onlinehandel, law.ch; nicht geprüft: fedlex SR 241, SR 235.1 | Sperre | Seite `/legal` mit `EARTHX_LEGAL_NAME`, `EARTHX_LEGAL_ADDRESS`, `EARTHX_LEGAL_CONTACT` (Werte nur in Ottos Konfiguration); Link im App-Rahmen | R3: Gilt lit. s für ein privates, unentgeltliches Angebot (Annahme S2)? Reicht eine Zustelladresse statt der Wohnanschrift? |
| Z2 | **Datenschutzerklärung**: Verantwortlicher, Zwecke, Kategorien, Empfänger (B5–B7, B11, B12), Bekanntgabe ins Ausland mit Staat und Garantie, Fristen (B1, B3, B4), Rechte, Speichern im Browser (B10) | DSG Art. 19–21 [S]; DSGVO Art. 13 [S], falls Art. 3 Abs. 2 greift | nicht geprüft: fedlex SR 235.1, eur-lex 2016/679 | Sperre | Seite `/privacy` (Englisch, S6 = 2), Inhalt aus §2; Link im App-Rahmen | R2, R4, R9 |
| Z3 | **Anwendbarkeit der DSGVO** prüfen | DSGVO Art. 3 Abs. 2 | nicht geprüft: eur-lex 2016/679 | Sperre | — (Entscheidung, keine Funktion) | R2: Richtet sich die Plattform an Personen in der EU (Sprache Englisch, Daten aus der EU, keine Bezahlung)? |
| Z4 | **Vertreter in der EU** | DSGVO Art. 27, Ausnahme Abs. 2 lit. a | P-Chat: gdpr-info.eu/art-27-gdpr/ | Sperre, falls Z3 ja | Name und Anschrift des Vertreters in `/privacy` über `EARTHX_EU_REPRESENTATIVE` (leer = keine Zeile) | **R1 (eigene Frage, laufende Kosten):** Greift die Ausnahme (gelegentlich, keine besonderen Kategorien, kein Risiko: nur gekürzte IPs im Log, keine Konten)? |
| Z5 | **Verzeichnis der Bearbeitungstätigkeiten** | DSG Art. 12 mit Ausnahme für kleine Unternehmen [S]; DSGVO Art. 30 Abs. 5 [S] | nicht geprüft: fedlex SR 235.1, SR 235.11; eur-lex 2016/679 | Teil 2 (M6-14) | M6-14 legt es an; §2 ist der Anfang | R5: Pflicht für eine Privatperson ohne Konten? |
| Z6 | **Rechte der Betroffenen** (Auskunft, Löschung, Widerspruch), schon in Teil 1 | DSG Art. 25, 32 [S]; DSGVO Art. 15–21 [S] | nicht geprüft | Sperre | Weg über `EARTHX_LEGAL_CONTACT`; Handbuch: Permalink auf Anfrage löschen, Logs laufen nach 7 bzw. 14 Tagen ab; gekürzte IPs lassen sich keinem Nutzer zuordnen [A] | R4: Ist eine IP auf /24 bzw. /48 gekürzt noch ein Personendatum? |
| Z7 | **AV-Vertrag Hetzner** (Server, Object Storage) | DSG Art. 9 [S]; DSGVO Art. 28 [S] | nicht geprüft: https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner | Sperre | Otto schließt ihn in der Konsole von Hetzner ab, mit der Bestellung (M6-05); Bekanntgabe nach Deutschland in `/privacy` | R6: Genügt der Standardvertrag von Hetzner (DSGVO) dem DSG? |
| Z8 | **AV-Vertrag Scaleway** (Sicherung) | wie Z7 | nicht geprüft: https://www.scaleway.com/en/contracts/ | Sperre | Otto, vor M6-08 Go-Live; Inhalt nur Chiffrat (age), Schlüssel getrennt | R6: Ist bei reinem Chiffrat ein AV-Vertrag nötig? |
| Z9 | **AV-Vertrag Registrar bzw. Mail-Anbieter** (Weiterleitung der Funktionsadresse, Ottos Postfach) | wie Z7 | nicht geprüft (Anbieter nicht im Repo) | Sperre | Otto; Anbieter in `/privacy` als Empfänger | R6 |
| Z10 | **Überwachung**: healthchecks.io, Better Stack, ntfy.sh | wie Z7; Bekanntgabe ins Ausland | nicht geprüft: https://healthchecks.io/privacy/, https://betterstack.com/dpa, https://docs.ntfy.sh/privacy/ | Sperre | keine Daten von Nutzern bei den Diensten (`adr/0042` §6.5) [A]; Zeile in `/privacy` nur, wenn der Rechtsrat es verlangt | R6, O11: AV-Vertrag nötig, wenn nur Checknamen, Zeitpunkte und die Adresse des Servers übertragen werden? |
| Z11 | **GitHub** (Repo, Images, Harvest-App) | — | nicht geprüft: https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement | — | keine Daten von Nutzern der Plattform [A]; der Link `/source` führt Besucher zu GitHub (eigene Handlung des Besuchers) | R6: nur Bestätigung |
| Z12 | **Kacheln fremder Anbieter im Browser** (B5–B7): Esri, OpenFreeMap, Amazon; Übermittlung der IP, teils in die USA | DSG Art. 16, 17, 19 [S]; DSGVO Art. 6, 44 ff. [S] | nicht geprüft | Sperre | S7 = 1: je Anbieter in `/privacy` mit Zweck, Empfänger, Staat; Tooltip der Basemap nennt die Herkunft schon (`basemaps.ts`) | R4: Rechtsgrundlage (berechtigtes Interesse oder Einwilligung) und Übermittlung in die USA (Garantie, Staatenliste) |
| Z13 | **CSP: Host des Reliefs ergänzen** (`s3.amazonaws.com` in `img-src`/`connect-src`) | — (Technik; Folge von S7 = 1) | `deploy/proxy/Caddyfile` [P] | M5-45 | Zeile in der CSP des Proxys; Teil B oder M5-45, je nachdem, was zuerst kommt. **Umgesetzt** als eigener kleiner PR, siehe §6.1a | — |
| Z14 | **Speichern im Browser** (B10) | FMG Art. 45c [S]; ePrivacy-RL Art. 5 Abs. 3 über nationales Recht [S] | nicht geprüft: fedlex SR 784.10; eur-lex 2002/58 | Sperre | Abschnitt in `/privacy`: Schlüssel, Zweck, kein Versand, Löschen über den Browser; kein Banner, solange nur Einstellungen und eigene Jobs gespeichert sind [A] | R8: Fallen Einstellungen, Jobliste und Permalink-Schlüssel unter „unbedingt erforderlich“? |
| Z15 | **Log-Fristen** (B1: 7 Tage, Journal 14 Tage) | DSG Art. 6 Abs. 4 (Löschen, wenn nicht mehr nötig) [S]; O9 | nicht geprüft | Sperre | gebaut (M6-04, M6-09); in `/privacy` nennen | R4 (mit O9) |

### 4.2 Lizenzen, Attribution, Bedingungen (Teil 1)

| # | Pflicht | Lizenz oder Bedingung | Quelle | gilt ab | Plattform liefert | offen für den Rechtsrat |
|---|---|---|---|---|---|---|
| Z16 | **Quellcode-Link (AGPL §13):** jedem Nutzer über das Netz „prominently“ Zugang zum Corresponding Source „of your version“ anbieten | AGPL-3.0-or-later §13; Pflicht unabhängig davon auch aus `ENTSCHEIDUNGEN` §4 | `LICENSE` Zeile 540–551 [P]; nicht geprüft: https://www.gnu.org/licenses/agpl-3.0.html | Sperre | Route `/source` am Proxy: Weiterleitung auf das öffentliche Repo beim Commit des Release (`EARTHX_RELEASE_COMMIT`, ohne Release auf `main`); Link „Source“ im App-Rahmen; `/about/crawler` verlinkt das Repo schon | R10: Genügt der Link auf GitHub („standard or customary means“), oder braucht es eine Kopie auf dem eigenen Server? |
| Z17 | **Esri World Imagery**: Bedingungen der Nutzung ohne Konto, Attribution | Esri-Bedingungen | nicht geprüft: https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9, https://developers.arcgis.com/documentation/esri-and-data-attribution/, https://www.esri.com/en-us/legal/terms/full-master-agreement | Sperre | Attribution „Imagery © Esri, Maxar, Earthstar Geographics, and the GIS User Community“ ist gebaut (`basemaps.ts`) [P]; S8 = 1: bleibt nur, wenn die Bedingungen die Nutzung ohne Konto tragen, sonst Ersatz vor dem Go-Live (eigene Aufgabe) | R7: Trägt Esri eine öffentliche, unentgeltliche Nutzung ohne Konto? „Powered by Esri“ nötig? |
| Z18 | **OpenFreeMap, OpenMapTiles, OSM** (Basiskarten) | Attribution laut README und Stil-Lizenzen (CC BY 4.0; Positron nach CARTO CC BY 3.0); OSM ODbL | Repo: Vermerk Otto 27.10.2026 in `frontend/src/basemaps.ts` [P]; nicht geprüft: https://openfreemap.org/, https://github.com/hyperknot/openfreemap, https://www.openstreetmap.org/copyright | Sperre | gebaut: „© OpenMapTiles · OpenFreeMap · © OpenStreetMap contributors“ mit Links [P]; Speichern von IPs bei OpenFreeMap in `/privacy` (Z12) | R4 (nur Z12) |
| Z19 | **Nominatim** (Ortssuche): höchstens 1 Anfrage/s für die ganze Anwendung, eigener User-Agent, sichtbare Attribution, kein Autocomplete, Wechsel ohne Release, „moderate number of users“ | OSMF Nominatim Usage Policy; ODbL 1.0 | Repo: `docs/plans/m3/m3-07a-ortssuche-backend.md` §2.1 (dort aus der Quelldatei gelesen) [P]; heute nicht neu geprüft: https://operations.osmfoundation.org/policies/nominatim/, https://osmfoundation.org/wiki/Licence/Attribution_Guidelines, https://opendatacommons.org/licenses/odbl/1-0/ | Sperre | gebaut: Rate über alle Prozesse, Cache, User-Agent (M6-11), Attribution hinter (i) am Feld (Leitfaden); neu: Grenze je IP für `/geocode` (§6.3), damit ein Besucher nicht die ganze Rate nimmt | R11: Ist eine öffentliche Plattform noch „moderate“? Gelten zwischengespeicherte Treffer als Derivative Database? |
| Z20 | **Copernicus** (Sentinel, DEM): Attribution in Anzeige und Downloads | Copernicus Sentinel Data Terms; Copernicus-Datenpolitik (Del. VO 1159/2013 [S]) | Repo: `terms.yaml` (`copernicus-sentinel-data`, K2, „Contains modified Copernicus Sentinel data“ / „Contains Copernicus Sentinel data“, freigegeben 29.11.2026) [P]; nicht geprüft: https://sentinel.esa.int/documents/247904/690755/Sentinel_Data_Legal_Notice, https://eur-lex.europa.eu/eli/reg_del/2013/1159/oj | Sperre | gebaut je Datensatz; offen: Jahr der Szene statt des aktuellen Jahres (`m4-20-abnahme.md` §14 Punkt 1, Stufe A, eigene Aufgabe) | — (Wortlaut-Prüfung gehört in jene Aufgabe) |
| Z21 | **Lizenzklassen der Einträge** (K1–K7): Attribution je Lizenz; K1/K2 `processing`; K3 Anzeige ohne Export; K4 Anzeige nur ohne Bezahlangebot; K5 nur unverändertes Kartenbild; K6, K7 nie | Lizenz je Datensatz; Ottos Einstufung | `adr/0033` Nachtrag 23.11.2026, `KLAERUNGEN.md` B11 Nachträge 27.11./29.11.2026, `terms.yaml`, `display_rules.yaml` [P] | Sperre | gebaut (Stufen, `attribution_modified`/`_unmodified`); **neu durch S3 = 1:** `paid_offer` bleibt `false`, solange es keine Einnahmen gibt; eine Änderung von S3 setzt den Schalter und prüft K4 neu | R12: Stichprobe der Attribution je Klasse vor dem Go-Live; ist „unentgeltlich“ ohne Einnahmen im Sinne von NC-Lizenzen (K4) gesichert? |
| Z22 | **Nutzungsbedingungen** (S11 = 1): keine Gewähr für Daten und Verfügbarkeit; Lizenz je Datensatz gilt und steht an ihm; Fair Use mit Grenzen je IP; keine Umgehung der Grenzen; Haftung | Vertragsrecht (CH) [A]; DSA Art. 14 nur, falls Vermittlungsdienst | nicht geprüft | Sperre | Seite `/terms` (Englisch); Link im App-Rahmen | R13: Wirksamkeit ohne Zustimmung (kein Konto); Haftungsausschluss nach CH-Recht; Gerichtsstand |
| Z23 | **Terrarium-Höhenkacheln** (Relief): Attribution | Quellenliste von Mapzen/Tilezen | Repo: `frontend/src/relief.ts` verlinkt https://github.com/tilezen/joerd/blob/master/docs/attribution.md [P]; nicht geprüft: diese Seite, https://registry.opendata.aws/terrain-tiles/ | Sperre | gebaut: „Terrain: USGS, NOAA, EU-DEM (Copernicus) and others“ mit Link [P] | — |
| Z24 | **Kontakt für Anbieter der Quellen** | höfliche Praxis (RFC 9309 und Entwurf, M6-Plan §4.6) [S] | `deploy/proxy/about/crawler.html` [P] | gebaut, offen auch während der Sperre | `/about/crawler`, `EARTHX_CONTACT` | — |
| Z25 | **Barrierefreiheit** | EU-Richtlinie 2019/882 [S]; in der Schweiz BehiG für Private nur Diskriminierungsverbot [S] | nicht geprüft: https://eur-lex.europa.eu/eli/dir/2019/882/oj, https://www.fedlex.admin.ch/eli/cc/2003/667/de | — | keine Pflichtseite vorgesehen; die Oberfläche folgt weiter dem Leitfaden (`aria-*`, Tastatur) | R14: bestätigt „nicht anwendbar“ (Annahme S2, S3)? |
| Z26 | **DSA**, falls Munin.earth ein Vermittlungsdienst ist: Kontaktstellen für Behörden und Nutzer (Art. 11, 12), Rechtsvertreter in der EU (Art. 13), Angaben in den AGB (Art. 14) | Verordnung (EU) 2022/2065 | P-Chat (Art. 13): eur-lex 2022/2065; Art. 11, 12, 14 nicht geprüft | Sperre, falls R2 ja | Kontaktstelle = `EARTHX_LEGAL_CONTACT` auf `/legal`, Sprache Englisch; Vertreter über `EARTHX_EU_REPRESENTATIVE` | **R1 (eigene Frage, laufende Kosten)**, R2 |

### 4.3 Erst mit Konten (M6 Teil 2) — getrennt

| # | Pflicht | Grundlage | Quelle | gilt ab | Plattform liefert | offen für den Rechtsrat |
|---|---|---|---|---|---|---|
| T1 | Datenschutzerklärung erweitern: Konten, Sitzung, Schlüssel der Nutzer, Audit-Log, Identity-Provider | wie Z2 | nicht geprüft | M6-17 | `/privacy` neu; Hinweis bei der Registrierung | mit M6-14 |
| T2 | Datenschutz-Folgenabschätzung vor dem ersten fremden Key | DSG Art. 22 [S]; DSGVO Art. 35 [S]; `adr/0034` F9 | nicht geprüft; `adr/0034` [P] | M5-45 | M6-14 | mit M6-14 |
| T3 | AV-Vertrag mit dem Identity-Provider (falls verwaltet) | wie Z7 | nicht geprüft | M6-17 | Otto nach M6-15 | — |
| T4 | Nutzungsbedingungen als Vertrag (Zustimmung beim Konto), Löschen des Kontos | Vertragsrecht [A]; DSG Art. 32 [S] | nicht geprüft | M6-17 | Zustimmung im Login-Fluss (M6-18), Konto löschen (M6-17) | R13 erneut |
| T5 | DSA neu prüfen: Mit Konten und offenen Permalinks wird Hosting wahrscheinlicher (Art. 16 Melde- und Abhilfeverfahren; Ausnahmen für Kleinstunternehmen in Art. 19 [S]) | Verordnung (EU) 2022/2065 | nicht geprüft | M6-17 bzw. Öffnen der Permalinks | Meldeweg über `EARTHX_LEGAL_CONTACT` oder Formular | R1, R2 erneut |
| T6 | Vertreter in der EU (DSGVO Art. 27) neu prüfen: Konten und Keys sind keine „gelegentliche“ Verarbeitung mehr [A] | DSGVO Art. 27 | P-Chat: gdpr-info.eu/art-27-gdpr/ | M6-17 | Variable wie Z4 | R1 erneut |
| T7 | Logs ohne Kennungen (B3) | DSG Art. 6 [S] | nicht geprüft | Teil 2 | M6-16 | — |
| T8 | **Wechsel von S2 oder S3** (gewerblich, Einnahmen, Bezahlangebot): Impressum, K4/`paid_offer`, Esri, EAA, DSA-Ausnahmen neu prüfen | — | — | beim Wechsel | eigene Aufgabe | alle R-Fragen erneut |

---

## 5. Fragen an den Anwalt (Agenda, S5 = 1)

| Nr. | Frage | Zeilen |
|---|---|---|
| **R1** | **Vertreter in der EU (eigene Frage, laufende Kosten):** Braucht Munin.earth einen Vertreter nach DSGVO Art. 27 (oder greift Abs. 2 lit. a) und einen Rechtsvertreter nach DSA Art. 13? Welche Kosten sind üblich? Ändert sich das mit Konten (Teil 2)? | Z4, Z26, T5, T6 |
| R2 | Richtet sich die Plattform an Personen in der EU (DSGVO Art. 3 Abs. 2)? Ist sie ein Vermittlungsdienst nach dem DSA (Teil 1 ohne, Teil 2 mit Inhalten der Nutzer)? | Z3, Z26 |
| R3 | Impressum nach UWG Art. 3 Abs. 1 lit. s für ein privates, unentgeltliches Angebot; Wohnanschrift oder Zustelladresse | Z1 |
| R4 | Rechtsgrundlage und Bekanntgabe ins Ausland für die Kacheln von Esri, OpenFreeMap und Amazon im Browser; sind gekürzte IPs Personendaten; Log-Fristen (O9) | Z6, Z12, Z15, Z18 |
| R5 | Verzeichnis der Bearbeitungstätigkeiten für eine Privatperson | Z5 |
| R6 | AV-Verträge: Hetzner (genügt der DSGVO-Vertrag dem DSG?), Scaleway (nur Chiffrat), Registrar/Postfach, Überwachung (O11), GitHub | Z7–Z11 |
| R7 | Esri World Imagery ohne Konto: zulässig für eine öffentliche, unentgeltliche Plattform? | Z17 |
| R8 | Speichern im Browser ohne Banner (FMG Art. 45c, ePrivacy) | Z14 |
| R9 | Reicht eine Datenschutzerklärung nur auf Englisch (S6 = 2)? | Z2 |
| R10 | AGPL §13: genügt der Link auf GitHub beim Commit des Release? | Z16 |
| R11 | Nominatim: „moderate number of users“, Cache als Derivative Database | Z19 |
| R12 | K4 (nicht kommerziell) bei einer Plattform ohne Einnahmen | Z21 |
| R13 | Nutzungsbedingungen ohne Zustimmung; Haftungsausschluss; Gerichtsstand | Z22, T4 |
| R14 | Barrierefreiheit nicht anwendbar? | Z25 |
| R25 | **Frist des Postfachs der Funktionsadresse** (P23 in `m6-14-datenschutz.md` §2, Befund E10; Entwurf in `docs/betrieb.md` §11, M6-22): Mails von Betreibern und Nutzern 12 Monate nach der letzten Mail des Vorgangs; bei Auskunft, Berichtigung oder Löschung Mail nach Erledigung löschen und einen Nachweis ohne Inhalt (Datum, Art, Erledigung) 3 Jahre führen; ein offener Streit oder eine Frist einer Behörde hält die Frist an. Sind 12 Monate und 3 Jahre angemessen (CH: DSG Art. 6 Abs. 4, Art. 25; EU: DSGVO Art. 5 Abs. 1 lit. e, Art. 12, falls sie greift)? Genügt ein Nachweis ohne Namen für den Nachweis der Erledigung? | P23, E10 |
| R26 | **Kosten auf dem Konto des Nutzers** (M6-28 K9 = 1, `docs/plans/m6/m6-28-key-arten-clms-aws.md` §4): Bei Quellen mit „Requester Pays“ (z. B. Landsat in AWS) zahlt der Nutzer jeden Abruf, den die Plattform mit seinem Key macht, auch Wiederholungen nach Fehlern der Plattform. Haftet der Betreiber für Kosten, die sein Code auf dem fremden Konto auslöst? Was muss er vorher anzeigen, und genügen Schätzung, Bestätigung und ein Deckel je Key? Heute nicht gebaut (K1 = 1: vorerst nicht über die Plattform) | T2 |
| R27 | **Nachweise von AWS und CLMS über eine fremde Plattform** (M6-28 K9 = 1, §3.2, §3.3): AWS rät, Access Keys nicht an Dritte zu geben; die Doku des CLMS regelt Dienstschlüssel in fremden Anwendungen nicht. Darf die Plattform solche Nachweise annehmen und damit im Namen des Nutzers lesen (wie R22 in `m6-14-datenschutz.md` für CDSE)? Heute nicht gebaut (K1 = 1, K5 = 1) | T2 |
| R28 | **Weitergabe von Ergebnissen aus Daten mit Key** (M5-47 H5, Otto 20.12.2026; `adr/0034` F6, §7.2): Ein Ergebnis, das ein Nutzer mit seinem eigenen CDSE-Key gerechnet hat, wirkt über einen weitergegebenen Link auch für Empfänger ohne Key (`results_shareable: true`). Die Sentinel Data Legal Notice erlaubt Verbreitung und Bearbeitung mit Quellenangabe; der Key regelt nur den Zugang. Ist die Weitergabe mit den Bedingungen von CDSE vereinbar, oder umgeht sie deren Konten und Kontingente? Bis zur Antwort gilt `true` (`docs/go-live.md` V12); **Nachtrag Otto 23.12.2026 (M5-48 J7):** ab M5-48 PR 1 gilt bis zur Antwort `false`, nur das Konto des Eigentümers sieht solche Ergebnisse, danach wird neu entschieden | V12 |
| R29 | **Geteilter Cache für Daten mit Key** (M5-47 H30, Otto 22.12.2026; `docs/plans/m5/m5-47-kacheln-mit-key.md` §7): Ein Cache für Blöcke einer Szene, die die Plattform mit dem Key von Nutzer A bei CDSE abgerufen hat, könnte dieselben Blöcke auch an Nutzer B mit eigenem Key ausliefern, ohne dass B sie selbst abruft. Ist das mit den Bedingungen von CDSE vereinbar, oder umgeht es deren Konten und Kontingente (wie R28)? Bis zur Antwort ist der Cache je Key getrennt (H30) | T2, V12 |

---

## 6. Plan für Teil B (nicht gebaut)

Stufe B, zwei PRs, beide nach Ottos Auftrag. Name nach außen „Munin.earth“ (Entscheid 02.12.2026) nur über `EARTHX_PUBLIC_NAME`; kein Name, keine Domain, keine Anschrift in Code, Tests oder Commits.

### 6.1 PR 1 — Seiten und Grenzen am Proxy (~300 Zeilen [A])

| Teil | Datei | Inhalt |
|---|---|---|
| Seiten | `deploy/proxy/legal/legal.html`, `privacy.html`, `terms.html` (neu) | Templates wie `about/crawler.html`: Werte aus der Umgebung, jeder durch `html`; Text Englisch; `noindex` nur bei `legal`; Texte aus der Freigabe des Anwalts, im PR zuerst als Gerüst mit den Abschnitten aus §4 |
| Routen | `deploy/proxy/Caddyfile` | `/legal`, `/privacy`, `/terms` wie `/about/crawler`, offen auch während der Sperre; `/source` als `302` auf das Repo beim Commit `EARTHX_RELEASE_COMMIT` |
| Grenzen | `deploy/proxy/Caddyfile`, eigenes Proxy-Image | §6.3 |
| Sperre | `deploy/proxy/access-locked.caddy`, `access-public.caddy` (neu), `Caddyfile` | `import access-{$EARTHX_ACCESS}.caddy`; `locked` wie heute, `public` nach §6.4. Ob Caddy eine Variable im Pfad von `import` ersetzt, prüft `check.sh` [S] |
| Variablen | `compose.prod.yaml`, `.env.prod.example`, `deploy/check-secrets.sh` | `EARTHX_ACCESS` (`locked`/`public`, Vorgabe `locked`), `EARTHX_LEGAL_NAME`, `EARTHX_LEGAL_ADDRESS`, `EARTHX_LEGAL_CONTACT`, `EARTHX_EU_REPRESENTATIVE` (optional); `check-secrets.sh` lehnt `public` ab, solange einer der Pflichtwerte leer ist, und gibt keinen Wert aus |
| CSP | `deploy/proxy/Caddyfile` | `https://s3.amazonaws.com` in `img-src` und `connect-src` (Z13) |
| Tests | `backend/tests/compose/test_proxy.py`, neuer `test_legal_pages.py`, `check.sh` | Gleichlauf: jeder Pfad aus `vite.config.ts` liegt in genau einer Gruppe der Grenzen; Seiten maskieren Markup; `429` mit `Retry-After` nach N+1 Anfragen; schreibende Pfade unter `public` verlangen Basic Auth, lesende nicht; `/source` zeigt auf den Commit |
| Handbuch | `docs/betrieb.md` §10.6 (neu) | Go-Live §7 |

### 6.1a Z13 umgesetzt: Hosts des Frontends in der CSP (eigener PR, Stufe B)

Die CSP bleibt berichtend; erzwungen wird erst mit M5-45. Kein Quelltext des Frontends ändert sich.

- **Ermittelt** aus den String-Literalen in `frontend/src` (ohne Tests und Fixtures): Satellit (`server.arcgisonline.com`, Kachelvorlage), OpenFreeMap (`tiles.openfreemap.org`: Vektorkacheln, Styles, Glyphen, Sprites; alles auf einem Host) und das Relief samt 3D-Gelände (`s3.amazonaws.com`, Kachelvorlage). MapLibre lädt Kacheln, Styles, Glyphen und Sprites per `fetch`, deshalb steht jeder Host in `connect-src`; Hosts mit Kachelvorlage stehen zusätzlich in `img-src`, wie bei den beiden anderen. Schriften der Seite liegen im eigenen Bundle (`font-src 'self'`).
- **Ergänzt:** `https://s3.amazonaws.com` in `img-src` und `connect-src` des Caddyfile.
- **Nur Links, kein Laden:** `deploy/proxy/csp-no-load-hosts.txt` (doi.org, github.com, openfreemap.org, openmaptiles.org, www.openstreetmap.org, dazu die URL-Basen `local` und `localhost`). Ein neuer Host im Quelltext, der weder in der CSP noch dort steht, macht `backend/tests/compose/test_proxy_csp_hosts.py` rot; ebenso ein Host in der CSP, den das Frontend nicht mehr nutzt.
- **`deploy/proxy/check.sh`** leitet die Hosts im Container aus dem eingehängten Quelltext (`compose.check.yaml`, nur lesend) ab und prüft sie gegen die gelieferte Kopfzeile.
- **Quicklooks und Originale (Entscheidung Otto, 03.12.2026: nur berichten, nichts bauen).** Beide laden direkt vom Host der Quelle (D14); diese Hosts stehen im Katalog, nicht im Quelltext, und fehlen deshalb in der CSP. Bis M5-45 meldet die berichtende CSP sie nur.
  - **Quicklooks** laden als Bild (`new Image` mit `crossOrigin`, `mapLayers.ts`): `img-src`.
  - **Originale** laden **per `fetch`** (`HEAD` und `GET`, `mode: 'cors'`, ohne Cookies; `originalsRun.ts`, `originalsZip.ts`), aber nur, wo die Sammlung `earthx:access.cors = true` hat (`originals.ts::chooseWay`): als ZIP über den Service Worker (dort gilt die CSP der Worker-Datei, also ebenfalls `connect-src`) oder Datei für Datei über die Seite. Ohne CORS (`navigate`) und bei Dateien über 500 MB löst die Seite einen gewöhnlichen Download des Browsers aus (Navigation); das berührt `img-src` und `connect-src` nicht. Als bloßer Link laden Originale also nur ohne CORS; mit CORS sind es `fetch`-Ziele. Stand `main`: 6 Dateien in `backend/catalog` setzen `cors: true`.
  - **Vorschlag für M5-45 (nicht gebaut):** `img-src 'self' data: blob: https:` (Bilder führen keinen Code aus; die IP an die Quelle steht ohnehin in der Datenschutzerklärung, Z12). `connect-src` bleibt eng: nur die Hosts, die das Frontend per `fetch` abruft, also die der Sammlungen mit `cors: true`, beim Release aus dem Katalog erzeugt. Die volle Liste aller Hosts aus `hosts.yaml` geht nicht, weil Hunderte Hosts die Kopfzeile sprengen. `hosts.yaml` kennt das CORS-Merkmal nicht; die Erzeugung liest `earthx:access.cors` und `asset_hosts` der Einträge. Der Test `test_proxy_csp_hosts.py` müsste dann `img-src https:` als gewollt zulassen (heute verbietet `test_no_directive_opens_to_an_address_or_a_wildcard_host` nur `*`, Adressen und `http://`; das Wort `https:` allein verbietet `test_the_csp_reports_on_a_tight_policy`, das mit M5-45 angepasst wird).
  - **Gebaut mit M6-18 PR 2 (17.12.2026, vor M5-45):** `img-src 'self' data: blob: https:` wie vorgeschlagen; `connect-src` mit den Asset-Hosts der Datensätze mit `access.cors: true` und `data:` (MapLibre holt das Quicklook als Data-URL). Abweichung: Die Hosts stehen fest im `Caddyfile` statt beim Release erzeugt; `test_proxy_csp_hosts.py` und `check.sh` lesen sie aus `backend/catalog/datasets` und werden rot, wenn ein neuer Datensatz mit cors fehlt. Siehe Plan M6-18 §2.12.

Prüflauf für Otto:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 510 -Name m6-12-csp-hosts
```

<!-- local-check:m6-12-csp-hosts -->
```powershell
# M6-12 Z13: die Caddyfile des Branches mit Caddy gegen Stand-ins; die CSP-Zeilen gegen die Hosts des Frontends.
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$lines = & docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
$lines | Set-Content -Path (Join-Path $out 'proxy-check.txt') -Encoding UTF8
$lines | Where-Object { $_ -match 'CSP' -or $_ -match '^FEHLER ' -or $_ -match '^alles ok|Abweichung' } | ForEach-Object { Write-Host $_ }
if ($code -ne 0) { throw "Pruefung des Proxys mit Exit $code; Einzelheiten in proxy-check.txt" }
```
<!-- /local-check -->

Erwartet: die Zeile `ok      CSP: alle 3 Hosts des Frontends stehen in connect-src, Kachel-Hosts auch in img-src`, dazu die CSP-Zeilen je Pfad, zuletzt `alles ok`.

### 6.2 Werte im Impressum

Nur in Ottos Konfiguration (`/etc/earthx/secrets/compose.env`, M6-06), nicht im Repo, nicht in der Notfallkopie im Klartext außerhalb des Passwortmanagers. Sie sind nicht geheim, aber persönlich. Die Seiten zeigen sie; kein Log nennt sie.

### 6.3 Grenzen je IP (S10 = 1)

**Modul:** `caddy-ratelimit` [S, nicht geprüft: https://github.com/mholt/caddy-ratelimit, https://caddyserver.com/docs/build#xcaddy]. Teil B prüft vor dem ersten Commit Herkunft, Lizenz, Fassung, Pflege, Syntax und das Verhalten bei `429` (`Retry-After`). Das Image wird mit `xcaddy` aus der gepinnten Caddy-Fassung (heute 2.11.9 per Digest) und einem gepinnten Commit des Moduls gebaut und per Digest ausgerollt wie die anderen Images (M6-07). **Die Zeile im Workflow unter `.github/workflows/` braucht Ottos Erlaubnis im Starttext von Teil B.**

**Schlüssel:** IPv4 je Adresse, IPv6 je /64, weil ein Anschluss meist ein ganzes /64 hat [A]. Ob das Modul nach Präfix gruppiert, prüft Teil B; sonst je volle Adresse und Vermerk. Der Proxy sieht die echte Adresse (Netz `edge`, L2). Die volle Adresse liegt nur im Speicher; das Modul darf sie nicht loggen (Prüfung in `check.sh`).

**Vorschlagswerte** (je IP, gleitendes Fenster 60 s; Antwort `429` mit `Retry-After`) [A]:

| Gruppe | Pfade | Vorschlag | Begründung |
|---|---|---|---|
| Kacheln | `/collections/*` (Kacheln des `tiler`), `/results/*`, `/listed/*/map/*`, `/listed/*/vector/*` | **1200** | Eine Ansicht in Full HD braucht rund 40 Kacheln je Ebene [A]; schnelles Zoomen mit 2–3 Ebenen kommt auf einige hundert je Minute. Der `tiler` ist der CPU-lastige Teil (M6-Plan §3). Die Basiskarten zählen nicht, weil sie von fremden Servern kommen |
| Suche | `/stac/*`, `/catalogue/*`, `/listed` ohne Kacheln | **120** | Eine Suche löst Anfragen an fremde Kataloge aus (föderierte Suche); ein Mensch sucht wenige Male je Minute, das Frontend stellt je Suche mehrere Anfragen |
| Ortssuche | `/geocode` | **20** | Nominatim erlaubt 1 Anfrage/s für die ganze Anwendung (Z19); ein Besucher soll höchstens ein Drittel davon nehmen; Wiederholungen trägt der Cache |
| Coverage | `/coverage/*` | **30** | Log 20.09.2026: Grenze je IP mit dem ersten öffentlichen Deployment; jede Anfrage aggregiert bei der Quelle |
| Processing lesen | `GET /processing/*` | **300** | Abfragen des Job-Status (Polling), Prozessliste, Permalinks lesen; schreiben ist gesperrt (§6.4) |
| Seiten | `/datasets/*`, `/sitemap.xml`, `/sitemaps/*`, `/robots.txt`, `/legal`, `/privacy`, `/terms`, `/about/*` | **120** | Crawler der Suchmaschinen; ein höflicher Crawler bleibt weit darunter |
| Statisch | `/assets/*`, `/` | keine | gecacht (`immutable`), billig |

Die Werte prüft M6-13 bzw. der erste Monat im Betrieb anhand der `429` im Access-Log (gekürzte IP). Eine Grenze über alle IPs zusammen gehört zu F16 (Teil 3).

### 6.4 Was nach dem Aufheben offen ist (S9 = 1)

- **`access-public.caddy`:** Basic Auth nur noch für `POST`, `PUT`, `PATCH` und `DELETE` unter `/processing/*` sowie für `/aoi/upload`. `POST /stac/search`, `POST /coverage` und `POST /geocode` lesen nur und bleiben offen.
- **Frontend:** Die Knöpfe für Processing, Share und den Upload einer AOI sind für Besucher gesperrt; der Grund steht im Tooltip (Leitfaden). Wie das Frontend den Zustand erfährt, entscheidet Teil B. **Vorschlag [A]:** eine Datei `/about/access.json` vom Proxy, die `EARTHX_ACCESS` meldet. Otto arbeitet bis Teil 2 über die Basic Auth, die der Browser nach einem Login auf einer geschützten Route mitschickt. Das Mitsenden prüft Teil B im Browser.
- **Frontend-PR:** Er gehört mit den Links (§6.5) in einen eigenen PR.
- **Nachtrag M6-17a (05.12.2026) (Otto K2 = 1, `adr/0043` §5.2):** `/auth/` (Keycloak) bleibt hinter der Basic Auth, auch unter `public`, bis `EARTHX_ACCESS=accounts` (M6-17b); erst dann fällt die Basic Auth für `/auth/`. Den Zustand meldet `GET /account` der `api` statt `/about/access.json`. Die Konto-Konsole von Keycloak geht hinter der Basic Auth vermutlich nicht (eigener `Authorization`-Kopf; Plan M6-17a §7a F3).

### 6.5 PR 2 — Links im App-Rahmen (Frontend, ~60 Zeilen [A])

- **Links:** „Legal“, „Privacy“, „Terms“, „Source“, je ein relativer Link (`/legal`, `/privacy`, `/terms`, `/source`). Das Frontend braucht keine Variable und keinen Namen.
- **Ort, Vorschlag:** am Ende der Attributionszeile der Karte (MapLibre `customAttribution`). Dort stehen laut Leitfaden Grundsatz 4 die Pflichtangaben, und die Zeile ist in jeder Ansicht zu sehen (UI-12). „Source“ erfüllt so das „prominently“ aus AGPL §13.
- **Alternative:** eine Zeile am Ende des Panels „Settings“.
- **Absprache:** Ort und Zeitpunkt sprechen Otto und die A-Reihe beim Start ab (Überschneidung App-Rahmen, M6-Plan §7).
- **Tests:** `uiRules`-Test (Links da, relativ, öffnen im selben Tab) und e2e-Probe in `ui-12-layout.cjs`, dass die Attribution nichts überdeckt.

### 6.6 Entscheidungen beim Start von Teil B (an Otto)

1. Erlaubnis für `.github/workflows/` (Proxy-Image), S10.
2. Ort der Links (§6.5), mit der A-Reihe.
3. Weg, wie das Frontend die Sperre erfährt (§6.4).

---

### 6.7 Prüflauf: Name im Proxy (Umstellung der Oberfläche auf den öffentlichen Namen, [#512](https://github.com/oscipal/earthX/pull/512))

Der Proxy setzt den Anzeigenamen (`EARTHX_PUBLIC_NAME`) in `index.html` ein (Titel, `application-name`, Open Graph; `docs/ui/leitfaden.md` §1 Punkt 7). `deploy/proxy/check.sh` rendert dafür die echte `frontend/index.html` mit Caddy und prüft die Seite; es ist in der Sitzung nicht gelaufen (kein Docker). Der Block ist `check.sh` als Ganzes, wie `m6-04-proxy` und `m6-11-proxy`: ein Wegwerf-Container (`run --rm --no-deps`) im Compose-Projekt `earthx-proxy-check`, ohne Netz und Ports, ohne Stack und Datenbank, Ausgabe nur nach `$out`. Er gibt nur die Zeilen `ok` und `FEHLER` aus; die volle Ausgabe liegt in `proxy-check.txt`. Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 512 -Name m6-ui-name-proxy
```

<!-- local-check:m6-ui-name-proxy -->
```powershell
# Name im Proxy: Caddyfile, Infoseite und index.html des Branches mit Caddy gegen Stand-ins, ohne Domain, Server und Stack.
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$lines = & docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
$lines | Set-Content -Path (Join-Path $out 'proxy-check.txt') -Encoding UTF8
$lines | Where-Object { $_ -match '^(ok|FEHLER) ' } | ForEach-Object { Write-Host $_ }
if ($code -ne 0) { throw "Pruefung des Proxys mit Exit $code; Einzelheiten in proxy-check.txt" }
```
<!-- /local-check -->

Erwartet: nur Zeilen `ok`, keine `FEHLER`, Exit 0. Neu gegenüber `m6-11-proxy` sind sieben Zeilen: `index.html: Titel mit dem Namen`, `index.html: application-name`, `index.html: Open-Graph-Angaben mit dem Namen`, `index.html: ohne Template-Rest`, `index.html: Skript bleibt erhalten`, `index.html: Werte in Titel und Attribut maskiert` und `Assets: kein Template`. Die Gesamtzahl der `ok`-Zeilen ist nicht gemessen (54 bei `m6-11-proxy`, Stand §7f des Plans, plus die sieben neuen); maßgeblich ist, dass keine Zeile `FEHLER` lautet. Die Ausgabe in `..\earthx-ausgaben\512-m6-ui-name-proxy\proxy-check.txt` enthält keine Adressen. Zeigt der Lauf Abweichungen, melde die `FEHLER`-Zeilen an die Sitzung des PR.

## 7. Go-Live: Aufheben der Zugangssperre (F6, für M6-13 und `docs/betrieb.md`)

Reihenfolge; jeder Schritt durch Otto.

| # | Schritt | Voraussetzung |
|---|---|---|
| G1 | Anwalt gibt Pflichtenliste und Texte frei; Antworten auf R1–R14 im Plan bzw. Log | S5 = 1 |
| G2 | Vertreter in der EU bestellt oder vom Anwalt als nicht nötig bestätigt (R1) | G1 |
| G3 | AV-Verträge abgeschlossen (Z7–Z10 nach R6) | G1 |
| G4 | Esri geprüft (R7); sonst Ersatz gebaut und ausgerollt | G1 |
| G5 | Werte in `compose.env`: `EARTHX_LEGAL_NAME`, `EARTHX_LEGAL_ADDRESS`, `EARTHX_LEGAL_CONTACT`, ggf. `EARTHX_EU_REPRESENTATIVE`; Probe-Mail an die Funktionsadresse | Teil B PR 1 |
| G6 | Seiten mit freigegebenem Text ausgerollt; `/source` zeigt auf den laufenden Commit; Links im App-Rahmen live | Teil B PR 1, PR 2 |
| G7 | Grenzen je IP live; Probe: N+1 Anfragen je Gruppe ergeben `429` | Teil B PR 1 |
| G8 | `EARTHX_ACCESS=public`, Release; Probe: lesende Pfade ohne Login `200`, schreibende `401`; `robots.txt` und Sitemap öffentlich (L1) | G1–G7 |
| G9 | Abnahme M6-Plan §9.1 Punkt 10 belegt; Sitemap bei Suchmaschinen anmelden (optional) | G8 |
| G10 | Rückweg: `EARTHX_ACCESS=locked`, Release (Sekunden) | — |

Vor M5-45 (unabhängig vom Go-Live): Z13, Relief in der CSP.

---

## 8. Quellen

**Im Repo (P, 03.12.2026):** wie unter „Grundlage“; dazu `LICENSE` §13 (Zeile 540–551).

**P-Chat (im M6-Chat geprüft am 03.12.2026, Angabe Otto):** https://gdpr-info.eu/art-27-gdpr/ · https://eur-lex.europa.eu/eli/reg/2022/2065/oj (DSA Art. 13) · https://www.seco.admin.ch/de/onlinehandel (UWG Art. 3 lit. s) · https://www.law.ch (Impressumspflicht).

**Nicht geprüft** (aus der Sitzung nicht erreichbar oder nicht versucht, S12 = 2):
- Schweiz: https://www.fedlex.admin.ch/eli/cc/1988/223_223_223/de (UWG) · https://www.fedlex.admin.ch/eli/cc/2022/491/de (DSG) · https://www.fedlex.admin.ch/eli/cc/2022/568/de (DSV) · https://www.fedlex.admin.ch/eli/cc/1997/2187_2187_2187/de (FMG) · https://www.fedlex.admin.ch/eli/cc/2003/667/de (BehiG)
- EU: https://eur-lex.europa.eu/eli/reg/2016/679/oj (DSGVO) · https://eur-lex.europa.eu/eli/dir/2002/58/oj (ePrivacy) · https://eur-lex.europa.eu/eli/dir/2019/882/oj (EAA) · https://eur-lex.europa.eu/eli/reg/2022/2065/oj (DSA Art. 11, 12, 14, 16, 19) · https://eur-lex.europa.eu/eli/reg_del/2013/1159/oj (Copernicus)
- Lizenzen und Dienste: https://www.gnu.org/licenses/agpl-3.0.html · https://operations.osmfoundation.org/policies/nominatim/ · https://osmfoundation.org/wiki/Licence/Attribution_Guidelines · https://www.openstreetmap.org/copyright · https://opendatacommons.org/licenses/odbl/1-0/ · https://sentinel.esa.int/documents/247904/690755/Sentinel_Data_Legal_Notice · https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9 · https://developers.arcgis.com/documentation/esri-and-data-attribution/ · https://www.esri.com/en-us/legal/terms/full-master-agreement · https://openfreemap.org/ · https://github.com/hyperknot/openfreemap · https://github.com/tilezen/joerd/blob/master/docs/attribution.md · https://registry.opendata.aws/terrain-tiles/
- Dienstleister: https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner · https://www.scaleway.com/en/contracts/ · https://healthchecks.io/privacy/ · https://betterstack.com/dpa · https://docs.ntfy.sh/privacy/ · https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement
- Technik: https://github.com/mholt/caddy-ratelimit · https://caddyserver.com/docs/build#xcaddy
