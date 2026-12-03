# M6-12 — Öffentlicher Betrieb: Rechtstexte und Grenzen je IP

**Stand:** 03.12.2026, **Fassung 1: Rückfragen**, Draft-PR [#509](https://github.com/oscipal/earthX/pull/509). Die Pflichtenliste (§3) und der Plan für Teil B (§4) folgen nach Ottos Antworten auf S1–S12 in Fassung 2.
**Aufgabe:** M6-12 laut `docs/plans/m6/m6-server-und-konten.md` §5, Teil C (Liste der Pflichten mit Quellen, Plan für Teil B). **Stufe C:** nur Dokumente, kein Code, ein Draft-PR.
**Grundlage:** M6-Plan §0 Punkt 7, §5 (M6-12), §9.1 Punkt 10, §11 (O9, O11, O14), §12 F6; `docs/adr/0042-betrieb-auf-einem-server.md` §6.5, §7.1–§7.3; `docs/plans/m5/m5-27-abnahme.md` §15.4; `docs/ENTSCHEIDUNGEN_2026-09-18.md` §4 (AGPL §13); Entscheidungslog (20.09.2026 „Ratenbegrenzung der Coverage … vertagt“, „Ortssuche … Nominatim-Bedingungen“; 01.12.2026 „Öffentliche Domain“; 02.12.2026 „Öffentlicher Name und Crawler-Token getrennt“); `docs/ui/leitfaden.md` (Settings, Basemap); `docs/plans/vp3/ui-02-basemap-projektion.md`; `deploy/proxy/` (`Caddyfile`, `about/crawler.html`); `compose.prod.yaml` (Dienst `proxy`); `docs/betrieb.md`; `docs/plans/m6/m6-09-ueberwachung.md`; `docs/plans/m6/m6-11-ausgehende-ip.md`; `docs/plans/m3/m3-07a-ortssuche-backend.md` §2.1; `docs/adr/0033-freigabe-gelisteter-eintraege.md` (Nachtrag 23.11.2026, Lizenzklassen); `docs/KLAERUNGEN.md` B11 (Nachträge 27.11., 29.11.2026); `backend/catalog/licenses/terms.yaml`; `LICENSE` (AGPL-3.0-or-later).
**Im PR:** dieser Plan; nach den Antworten eine Zeile im Entscheidungslog. **Unverändert:** `backend/`, `frontend/`, `deploy/`, `compose.prod.yaml`, `.github/`, `.claude/`, `CLAUDE.md`, Backlog, ADRs. Kein Konto, kein Vertrag, keine Quelle der Plattform abgefragt; kein Name, keine Anschrift, keine Domain, keine Adresse im Repo.

**Belegstufen** wie in `adr/0042`: **M** in dieser Sitzung gemessen; **P** am Primärdokument gelesen (im Repo mit Pfad); **P\*** Primärseite über einen Hilfsagenten gelesen; **S** Suchtreffer oder Vorwissen, Wortlaut nicht geprüft; **A** eigene Ableitung. **Keine Zeile dieses Plans ist Rechtsberatung;** jede ist eine Vorlage für Ottos Rechtsrat.

**Erreichbarkeit der Quellen (03.12.2026) [M]:** Aus der Sitzung war keine der Rechts- und Lizenzquellen abrufbar, weder mit `curl` (keine Antwort von `www.gnu.org`, `eur-lex.europa.eu`, `operations.osmfoundation.org`, `www.ris.bka.gv.at`, `www.gesetze-im-internet.de`, `www.hetzner.com`, `healthchecks.io`, `www.esri.com`; `github.com` mit `403`) noch über das Abrufwerkzeug eines Hilfsagenten (`www.gnu.org`, `eur-lex.europa.eu`: Host nicht auflösbar). Jede Quelle in §3 steht darum bis zu einer Freigabe der Hosts (S12) als **„nicht geprüft“** mit URL.

---

## 0. Kurzfassung (Fassung 1)

1. **Welches Recht gilt, hängt an Sitz und Rolle des Betreibers** (S1–S3). Die Liste nimmt nichts davon an; sie nennt für Österreich und Deutschland die Normen, die nach der Antwort zu prüfen sind.
2. **Befund aus dem Code [P]:** Der Browser lädt Kacheln direkt von drei fremden Anbietern (Esri, OpenFreeMap, Amazon S3 für das Relief); die Basiskarte „Satellite“ von Esri ist die Vorgabe und lädt beim ersten Aufruf. Das ist eine Übermittlung der IP an Dritte ohne Zutun der Plattform und gehört in die Datenschutzerklärung (S7). Der Host des Reliefs fehlt in der berichtenden CSP des Proxys (§2, B9).
3. **Speichern im Browser [P]:** nur `localStorage` (Einstellungen, Liste der Jobs, Schlüssel der Permalinks) und einmalig `sessionStorage` (Übernahme alter Jobs); keine Cookies, kein Tracking. Ob das unter die Ausnahme „unbedingt erforderlich“ fällt, ist eine Zeile für den Rechtsrat.
4. **Dienstleister mit Zugriff auf personenbezogene Daten** nach M6-06 bis M6-11: Hetzner (Server, Object Storage), Scaleway (Sicherung, verschlüsselt), healthchecks.io, Better Stack, ntfy.sh, GitHub. Je Dienst steht in §3, was er sieht und ob ein AV-Vertrag nötig scheint.
5. **Grenzen je IP** brauchen am Proxy ein Modul, das Caddy ab Werk nicht hat [S]; die Wahl ist S10.

---

## 1. Rückfragen an Otto (S1–S12)

Nummerierte Optionen, Empfehlung zuerst. S1 und S2 sind Tatsachen, dort gibt es keine Empfehlung.

**S1 — Sitz bzw. Wohnsitz des Betreibers (Staat)?** Bestimmt Impressum bzw. Offenlegung, Medienrecht, Regel für das Speichern im Browser, Barrierefreiheit und die zuständige Datenschutzbehörde.
1. Österreich (zu prüfen: ECG §5, MedienG §24/§25, DSG, TKG 2021 §165, BaFG)
2. Deutschland (zu prüfen: DDG §5, MStV §18, BDSG, TDDDG §25, BFSG)
3. ein anderer Staat der EU bzw. des EWR (welcher?)
4. außerhalb des EWR (dann zusätzlich DSGVO Art. 27, Vertreter in der EU)

**S2 — Als wer betreibst du die Plattform?**
1. als Privatperson, nicht gewerblich
2. als Einzelunternehmer (Gewerbe oder freier Beruf)
3. über eine Gesellschaft (z. B. GmbH): dann Firmenbuch bzw. Register und UID ins Impressum
4. über einen Verein

**S3 — Einnahmen mit der Plattform?** (mehrere möglich; Folge für „in der Regel gegen Entgelt“, die Stufe K4 über `paid_offer`, die Esri-Basiskarte und die Ausnahmen für Kleinstunternehmen)
1. keine: keine Werbung, keine Spenden, kein Bezahlangebot **(Empfehlung für den Go-Live)**; ein späteres Angebot wird eine eigene Aufgabe mit neuer Prüfung
2. Spenden (z. B. GitHub Sponsors)
3. Werbung oder Sponsoring
4. ein Bezahlangebot ist für Teil 2 oder 3 schon geplant

**S4 — Kontaktweg im Impressum?** Werte stehen nie im Repo, nur in deiner Konfiguration auf dem Server (Variable, §4).
1. eine eigene Funktionsadresse unter der Domain für Recht und Datenschutz (`EARTHX_LEGAL_CONTACT`, darf denselben Wert wie `EARTHX_CONTACT` haben) und die Postanschrift aus deiner Konfiguration **(Empfehlung)**
2. wie 1, dazu ein Kontaktformular (braucht Code im `api` und Schutz gegen Spam)
3. wie 1, dazu eine Telefonnummer
4. statt der Wohnanschrift eine Zustell- bzw. Geschäftsadresse eines Dienstleisters (ob das reicht, klärt der Rechtsrat)

**S5 — Rechtsrat?**
1. Du lässt Liste und Texte vor dem Aufheben der Sperre von einer Anwältin oder einem Anwalt im Land aus S1 prüfen; die Spalte „offen für den Rechtsrat“ ist die Agenda **(Empfehlung)**
2. Muster bzw. Generator (z. B. der Wirtschaftskammer oder eines Anbieters) und eigene Prüfung; Anwalt nur bei offenen Zeilen
3. erst nach dem Go-Live

**S6 — Sprache der Rechtstexte?** (Die Oberfläche ist Englisch.)
1. Deutsch maßgeblich, Englisch als Übersetzung mit Hinweis, dass die deutsche Fassung gilt **(Empfehlung)**
2. nur Englisch
3. nur Deutsch

**S7 — Kacheln fremder Anbieter direkt im Browser** (§2, B5–B7: Esri als Vorgabe beim ersten Aufruf, OpenFreeMap, Relief von Amazon S3)?
1. so lassen; jeder Anbieter mit Zweck und Empfänger in der Datenschutzerklärung; die Rechtsgrundlage (berechtigtes Interesse oder Einwilligung, Übermittlung in die USA) klärt der Rechtsrat **(Empfehlung)**
2. Vorgabe-Basiskarte auf „Streets“ oder „Grey“ (OpenFreeMap), Esri und Relief erst auf Wahl, mit Hinweis im Tooltip (Frontend-Änderung, eigene Aufgabe)
3. nichts Fremdes vor einer Einwilligung (Hinweisfenster beim ersten Besuch; Frontend-Änderung)
4. Kacheln über den eigenen Server ausliefern (ausgehender Request vorbei an `gateway`: Konflikt mit B8, eigene Entscheidung)

**S8 — Esri World Imagery** (Vermerk Otto 27.10.2026 in `frontend/src/basemaps.ts`: „vor kommerzieller Nutzung ersetzen oder lizenzieren“, M6)?
1. bleibt für den Go-Live, wenn S3 = 1 und die Prüfung der Esri-Bedingungen (§3) die Nutzung ohne Konto für ein nicht kommerzielles Angebot trägt; sonst gilt 2 **(Empfehlung)**
2. vor dem Go-Live ersetzen: „Satellite“ entfällt oder bekommt eine offene Quelle (eigene Aufgabe mit Lizenzprüfung)
3. ArcGIS-Konto mit Schlüssel (Kosten möglich; Schlüssel wäre im Browser sichtbar)

**S9 — Was ist nach dem Aufheben der Sperre offen** (F6 = 1 genauer: „Processing und Jobs nur für Otto“)?
1. Lesen offen (Katalog, Suche, Coverage, Ortssuche, Kacheln, Seiten der Datensätze, `GET` unter `/processing`); **schreibende Anfragen** unter `/processing` (Jobs, Permalinks, Bündel) und `/aoi/upload` bleiben hinter der Basic Auth; das Frontend sperrt die Knöpfe mit Grund im Tooltip **(Empfehlung)**
2. wie 1, aber Permalinks („Share“) offen, weil sie nur einen Auftrag und eine Ansicht 30 Tage halten
3. `/processing` ganz hinter der Sperre (auch die Liste der Prozesse und Permalinks lesen)

**S10 — Technik der Grenzen je IP?**
1. Caddy mit dem Modul `caddy-ratelimit` als eigenes Proxy-Image, gebaut und per Digest gepinnt wie die anderen Images (braucht eine Zeile im Workflow aus M6-07, also deine Erlaubnis für `.github/workflows/`) **(Empfehlung, Modul nicht geprüft)**
2. Grenzen als Middleware in `api` und `tiler` (Code in den Modulen; Überschneidung mit der A-Reihe an der Kachelroute)
3. nur nftables auf dem Rechner (Verbindungen je IP, ohne Unterschied nach Pfad)

**S11 — Nutzungsbedingungen?**
1. kurze eigene Bedingungen: keine Gewähr für Daten und Verfügbarkeit, Lizenz je Datensatz gilt und steht an ihm, Fair Use mit den Grenzen je IP, Verbot der Umgehung, Haftung nach Rechtsrat **(Empfehlung)**
2. keine eigenen, nur Hinweise im Impressum

**S12 — Quellen aus der Sitzung nicht erreichbar.** Wie weiter?
1. Du gibst für eine zweite Runde die Hosts der Quellen frei (Liste in §5); ich rufe sie ab und setze die Zeilen auf P\* **(Empfehlung)**
2. Die Liste bleibt mit „nicht geprüft“; dein Rechtsrat prüft jede URL selbst
3. Du liest einzelne Seiten und gibst mir die Stellen

---

## 2. Befund: was die Plattform heute verarbeitet [P]

Grundlage der Datenschutzerklärung und der AV-Verträge. Stand `main` nach #506.

| # | Was | Wo | Personenbezug | Beleg |
|---|---|---|---|---|
| B1 | Access- und Fehler-Log des Proxys | Datei bzw. Journal auf dem Server | IPv4 auf /24, IPv6 auf /48 gekürzt; ohne Query und Kopfzeilen; 7 Tage (Access-Log), Journal 14 Tage | `deploy/proxy/Caddyfile` (Snippet `redacted`); `adr/0042` §6.5 |
| B2 | Grenzen je IP (Teil B) | Speicher des Proxys | volle IP im Speicher für die Dauer des Fensters, nicht im Log [A] | folgt aus S10 |
| B3 | Logs der Dienste | Journal, 14 Tage | `gateway_path` mit Kennungen (Szenen-IDs verraten Ort und Zeit), Request-IDs; keine IP [P, M6-Plan §2] | M6-16 (Teil 2) |
| B4 | Permalinks | Postgres, 30 Tage | Auftrag und Ansicht samt AOI eines anonymen Nutzers; Schlüssel zum Löschen nur im Browser | `frontend/src/permalink.ts`, Migration `012_permalink.sql` |
| B5 | Basiskarte „Satellite“ (Vorgabe) | Browser lädt von `server.arcgisonline.com` | IP und Kachel-Ausschnitt an Esri | `frontend/src/basemaps.ts` |
| B6 | Basiskarten „Streets“, „Grey“, „Outlines“, Overlay „Labels“ | Browser lädt von `tiles.openfreemap.org` | IP an OpenFreeMap | `frontend/src/basemaps.ts`, `overlays.ts` |
| B7 | Overlay „Relief“ | Browser lädt von `s3.amazonaws.com` | IP an Amazon | `frontend/src/relief.ts` |
| B8 | Ortssuche | `api` → `gateway` → Nominatim | der Suchtext geht über den Server an die OSMF, nicht die IP des Nutzers; Cache nur mit Hash des Texts | `backend/earthx/catalog/migrations/005_geocode.sql`, `adapters/nominatim.py` |
| B9 | CSP (berichtend) | Proxy | nennt `arcgisonline.com` und `openfreemap.org`, **nicht** `s3.amazonaws.com`: das Relief würde mit der erzwungenen CSP (M5-45) brechen | `deploy/proxy/Caddyfile` |
| B10 | Speicher im Browser | `localStorage`: `earthx.basemap`, `.overlays`, `.projection`, `.theme`, `.tooltips`, weitere Einstellungen, Liste der Jobs, `earthx.permalinks`; `sessionStorage` nur einmal gelesen und gelöscht | kein Cookie, kein Tracking; nichts davon geht an den Server außer Job-IDs in Anfragen | `frontend/src/preferences.ts`, `jobShelf.ts`, `permalink.ts` |
| B11 | Dienstleister (M6-06 bis M6-11) | Hetzner (Server, Object Storage), Scaleway (Sicherung, mit age verschlüsselt), healthchecks.io (Herzschläge), Better Stack (Prüfung von außen), ntfy.sh (Push), GitHub (Repo, Images, Harvest-App) | Hetzner sieht alles auf dem Server; Scaleway nur Chiffrat; Überwachung ohne Daten von Nutzern laut `adr/0042` §6.5 [A]; GitHub keine Daten von Nutzern der Plattform [A] | `adr/0042` §6.5, `docs/betrieb.md` §9.1 |
| B12 | Kontakt für Anbieter der Quellen | `/about/crawler`, offen auch während der Sperre | Funktionsadresse `EARTHX_CONTACT`; Link auf das Repo | `deploy/proxy/about/crawler.html` |

---

## 3. Liste der Pflichten

Folgt in Fassung 2 nach den Antworten auf S1–S12. Geplante Spalten: Pflicht | Rechtsgrundlage oder Lizenzbedingung | Quelle (URL, Abrufdatum bzw. „nicht geprüft“) | gilt ab (Aufheben der Sperre; Konten in Teil 2) | was die Plattform liefert (Seite, Link, Text, Einstellung) | offen für den Rechtsrat. Mindestens: Impressum bzw. Offenlegung, Datenschutzerklärung (DSGVO, nationales Recht, Speichern im Browser), AV-Verträge je Dienstleister, AGPL §13, Attribution und Bedingungen (Nominatim/ODbL, Copernicus, Esri, OpenFreeMap/OpenMapTiles, Terrarium, Lizenzklassen K1–K7), Nutzungsbedingungen, Barrierefreiheit, DSA, Kontakt für Anbieter (`/about/crawler`); was erst mit Konten gilt, getrennt.

## 4. Plan für Teil B

Folgt in Fassung 2 (hängt an S4, S6, S9, S10).

## 5. Quellen

**Im Repo (P):** wie unter „Grundlage“.

**Für die zweite Runde freizugebende Hosts (S12):** `www.gnu.org`, `eur-lex.europa.eu`, `www.ris.bka.gv.at`, `www.wko.at`, `www.gesetze-im-internet.de`, `www.die-medienanstalten.de`, `operations.osmfoundation.org`, `osmfoundation.org`, `www.openstreetmap.org`, `opendatacommons.org`, `sentinels.copernicus.eu`, `developers.arcgis.com`, `www.arcgis.com`, `www.esri.com`, `openfreemap.org`, `registry.opendata.aws`, `www.hetzner.com`, `docs.hetzner.com`, `www.scaleway.com`, `healthchecks.io`, `betterstack.com`, `docs.ntfy.sh`, `docs.github.com`, `github.com` (heute `403`), `caddyserver.com`.
