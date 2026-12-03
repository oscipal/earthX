# ADR 0043 — Identität und Konten

- **Status:** **Entwurf**, wartet auf die Antworten zu I1–I12 (§12). Erst danach „vorgeschlagen“.
- **Datum:** 2026-12-03
- **Aufgabe:** M6-15 laut `docs/plans/m6/m6-server-und-konten.md` §6. **Vorgezogen** (Otto, 03.12.2026): wartet nicht auf M6-13b und M6-14; gebaut wird später. Die Nummer 0043 war beim Start frei: Auf `main` endet die Reihe mit 0042, der einzige offene PR ([#511](https://github.com/oscipal/earthX/pull/511), A13a) legt kein ADR an.
- **Autonomiestufe:** C. Kein Produktivcode.
  - Geändert sind nur dieses ADR und eine Zeile im Entscheidungslog.
  - Unverändert bleiben `backend/`, `frontend/`, `deploy/`, `compose.prod.yaml`, `.importlinter`, `.github/`, `.claude/`, `CODEOWNERS`, `CLAUDE.md`, Backlog und alle anderen ADRs und Pläne. Kein Konto, kein Dienst, keine Anmeldung bei einem Anbieter; keine Domain und kein Name im Text, nur Variablen (`EARTHX_DOMAIN`, `EARTHX_PUBLIC_NAME`).
- **Grundlage:**
  - M6-Plan §2, §6 (M6-14 bis M6-18, M5-44 bis M5-48), §8, §9.2; `docs/plans/m6/m6-12-oeffentlicher-betrieb.md` §1a (S1–S3, S9), §4.3 (T1–T8), §6.3, §6.4, §7.
  - `projektplan.md` §4 M6 („Deine Entscheidungen: Identity-Provider; Registrierungspflicht ja/nein; Kontingente Free“) und M7 (7h: Arbeitsbereiche, eigene Daten per URL); Tabelle der offenen Entscheidungen („anonym ansehen, Login ab Jobs/Downloads/API“).
  - `projektuebersicht.md` §6 (Auth und Konten), §11 (Freemium); `architekturplan.md` 3.1 (`identity`), 9, 10, 11, 15.3.
  - `adr/0034` (A3, §5.2, §5.4, §9 T1–T12, §10, F2), `adr/0027` (W3, §6.3, R-Z), `adr/0042` (§5.5 Wiedervorlage ECC, §6.3, §6.4 WAL in Teil 2, §7.1, §7.2 ein Ursprung, §11 Kosten, §12 Teil 3), `adr/0033` §14 (A3: Freigabe-Oberfläche mit Anmeldung), `adr/0013` (Queue, Läufe), `adr/0015` (signierte Ergebnis-Links).
  - Code [P]: `deploy/proxy/Caddyfile`, `compose.prod.yaml`, `backend/earthx/jobs/` (`config.py`, `submit.py`, `queue.py`, `permalinks.py`), `backend/earthx/api/processing_route.py`, `backend/earthx/access/crop_rules.py`, `.importlinter`.
  - Entscheidungslog ab 30.11.2026.
- **Betroffen (erst mit Ottos Antworten):** `architekturplan.md` 9, 10, 15.3; `projektuebersicht.md` §6, §16; `adr/0034` §5.2, §10; M6-Plan §6; M6-12 §6.4, T1–T6; `docs/betrieb.md`. Die Nachträge macht die erste Bau-Aufgabe (§10), nicht dieser PR.

---

## Methode und Belegstufen

Wie `adr/0042` und M6-12:

- **M:** in dieser Sitzung gemessen; hier nur die Erreichbarkeit der Quellen.
- **P:** am Primärdokument gelesen; im Repo mit Pfad.
- **P\*:** Primärdokument gelesen, aber nicht auf der Seite des Herausgebers: als Quelltext auf GitHub (`raw.githubusercontent.com`) oder über das Abrufwerkzeug eines Hilfsagenten. Zitate sinngemäß; vor einer Annahme an der Quelle prüfen.
- **S:** Suchtreffer, Drittseite oder Vorwissen; Wortlaut nicht geprüft.
- **nicht geprüft:** Seite aus der Sitzung nicht erreichbar; steht mit URL in §14.
- **A:** eigene Ableitung.

**Erreichbarkeit (03.12.2026) [M]:** Mit `curl` antwortete aus der Sitzung nur `raw.githubusercontent.com` (`200`); `api.github.com` mit `403`; keine Antwort von `www.keycloak.org`, `zitadel.com`, `goauthentik.io`, `www.authelia.com`, `kanidm.com`, `pocket-id.org`, `www.ory.sh`, `auth0.com`, `www.hanko.io`, `logto.io`, `docs.github.com`, `info.orcid.org`, `openid.net`. Drei Hilfsagenten haben recherchiert; was sie erreicht haben, steht in §14.

**Preise** sind netto, mit dem Stand der Quelle. Nichts ist bestellt, kein Konto angelegt.

---

## 0. Kurzfassung

1. **Kein eigener Identity-Provider (Option C, Empfehlung, §4):** `api` meldet als Backend for Frontend über **GitHub** (OAuth 2.0, GitHub liefert kein OIDC) und **ORCID** (OIDC) an; **Passkeys** kommen später als eigener Anmeldeweg ohne Passwort und ohne E-Mail. Kein weiterer Dienst auf dem Server, kein Passwort, keine Pflicht-E-Mail. Zweite Wahl: **Keycloak** unter `/auth/` desselben Ursprungs. Dienste (ZITADEL Cloud, Hanko, Auth0 u. a.) nicht empfohlen.
2. **Registrierungspflicht (§5):** Lesen, Suche, Karte und geteilte Links ohne Konto; Jobs, Permalinks anlegen, AOI-Upload, Keys und später Arbeitsbereiche nur mit Konto. Übergang von der Basic Auth in Stufen über `EARTHX_ACCESS`: `public` (Go-Live) → `accounts` nur für Otto → Registrierung offen erst nach T1–T7, WAL und ECC-Entscheid.
3. **Kontingente Free (§6):** gemessen in **Slot-Sekunden** (Wanduhr eines Laufs). Je Konto 1 laufender Lauf und 3 wartende, **60 Slot-Minuten je Tag, 10 Slot-Stunden je 30 Tage**, 10 GB Ergebnisse, 50 GB Ausgang je 30 Tage, 50 Permalinks. Grundlage: 1 440 Slot-Stunden je Monat, die Hälfte für Konten. Schlimmster Fall mit 100 vollen Konten rund +10 € je Monat. Durchsetzung schlicht in Teil 2, Ledger in Teil 3.
4. **Sitzung und Keys (§7):** `__Host-`-Cookie, nur Hash in Postgres, 14 Tage ohne Nutzung, höchstens 30; keine Tokens des Anbieters gespeichert. Keys an **Konto und Gerät** gebunden (V1): Die Eigenschaft aus `adr/0034` A3 bleibt, die Übernahme beim ersten Login entfällt. Instanzschlüssel als Datei. „Konto löschen“ entfernt in einem Schritt Konto, Sitzungen, Keys, Jobs, Ergebnisse und Permalinks; eine Löschliste wirkt auch nach einem Restore. Rückweg über `EARTHX_ACCESS=public`.
5. **Folgen (§10):** M6-17 in zwei PRs (`identity`, dann Jobs am Konto mit Kontingent), M6-18 Frontend, M5-45 baut die Keys direkt am Konto; M5-44 hängt nicht am Login; M6-16 bekommt die IDs im Pfad dazu.
6. **Zwölf Rückfragen I1–I12 (§12).** Vorbehalt: M6-14 und der Rechtsrat können Felder und Fristen noch verengen.

---

## 1. Kontext und Frage

Projektplan M6 lässt drei Entscheidungen bei Otto: **Identity-Provider**, **Registrierungspflicht**, **Kontingente Free**. `adr/0034` §10 fügt die **Bindung der Sitzung an ein Konto** hinzu, `adr/0042` §5.5 die **Wiedervorlage ECC vor dem ersten Konto**, M6-12 §4.3 die Pflichten T1–T8 für Konten. Dieses ADR legt dafür Optionen mit Kriterien und Empfehlungen vor; gebaut wird später (M6-17, M6-18, M5-44 bis M5-48).

**Fragen:**

1. Wer meldet Nutzer an: ein eigener Identity-Provider auf dem Server, ein Dienst, oder nur fremde Konten (GitHub, ORCID) und Passkeys?
2. Was geht ohne Konto, was braucht eines, und wie fällt die Basic Auth vor `/processing` (S9)?
3. Wie viel darf ein kostenloses Konto rechnen, speichern und laden, gemessen an den Kosten des einen Servers?
4. Wie sieht die Sitzung aus, wie hängen die Keys aus `adr/0034` am Konto, was löscht „Konto löschen“, und wie kommt man zurück?
5. Was folgt für M6-16 bis M6-18 und M5-44 bis M5-48?

**Fest vorgegeben:**

- ein Server, ein Ursprung ohne Subdomains (`adr/0042` §7.2, F7 = 1), Proxy Caddy, Secrets als Dateien (`adr/0042` §6.3);
- Modulgrenzen nach `architekturplan.md` 3.1; `identity` ist heute leer, `.importlinter` verbietet `identity` jeden Import und `jobs → identity` (die Lockerung `jobs → identity` ist mit `adr/0034` F3 = 1 schon entschieden);
- ausgehende Requests nur über `gateway` (B8), außer zum eigenen Objektspeicher;
- keine Secrets, keine Domain, keine Namen im Repo;
- Betreiber ist eine Privatperson in der Schweiz ohne Einnahmen (M6-12 S1 = 4, S2 = 1 als Annahme, S3 = 1); revDSG, DSGVO nur bei Ausrichtung auf Nutzer in der EU;
- Grenzen je Nutzer, Processing Units und Quota-Ledger gehören zu **Teil 3** (`adr/0042` §12, F16 = 1).

**Was die Vorziehung bedeutet [A]:** M6-14 (Datenschutzprüfung) liegt noch nicht vor. Alles, was hier personenbezogene Daten festlegt (Felder des Kontos, Fristen, Audit-Log, Auftragsverarbeiter), steht unter dem Vorbehalt von M6-14 und dem Rechtsrat aus M6-12 (R1, R2, R13). Das ADR wählt deshalb die Varianten mit den wenigsten Daten; M6-14 kann sie nur noch verengen.

---

## 2. Kriterien

| # | Kriterium | Woher |
|---|---|---|
| K1 | Eine Person betreibt alles; wenig zusätzliche Dienste, Upgrades und Sicherheitsmeldungen | `adr/0042` Z1 |
| K2 | Auf dem einen Server, unter einem Ursprung ohne Subdomain, oder als Dienst ohne Bindung an den Server | `adr/0042` §7.2 |
| K3 | Sitz und Datenschutz: Daten in der EU bzw. Schweiz, AV-Vertrag möglich, möglichst keine US-Mutter (CLOUD Act) | `adr/0042` Z7; M6-12 §3, R6 |
| K4 | Kosten: unter einem kleinen Bruchteil der rund 108 € je Monat aus `adr/0042` §11 | `adr/0042` §11 |
| K5 | Sicherheit: keine Passwörter bei uns, wenn es geht; Passkeys; kurze Sitzungen; kein Token im Browser | `architekturplan.md` 11; `adr/0034` §9 |
| K6 | Standard: OIDC (Authorization Code mit PKCE); Ausstieg zu einem anderen Anbieter ohne Datenverlust | `architekturplan.md` 9; Prinzip „kein Lock-in“ |
| K7 | Login über bestehende Konten der Zielgruppe (GitHub, ORCID) | Auftrag |
| K8 | Datenminimierung: so wenig Angaben je Konto wie möglich (keine Pflicht-E-Mail, kein Klarname) | `projektuebersicht.md` §6; revDSG Art. 6 [S] |
| K9 | Löschen in einem Schritt, samt Keys und Daten; Rückweg ohne Umbau | `adr/0034` §10; M6-12 T4 |
| K10 | Modulgrenzen, B8, B9 unverändert; Prozesse bleiben ohne Zustand (mehrere Instanzen) | `architekturplan.md` 3.1; Prinzip 16 |

---

## 3. Befund [P]

Stand `main` 419f6f0.

- **`identity`** ist ein leeres Modul (`backend/earthx/identity/__init__.py`); `.importlinter` hält es ohne Importe. Ziel laut `architekturplan.md` 3.1: „Konten, API-Keys, Quotas, Audit“; 10: Tabellen `user`, `api_key`, `quota_ledger`, `audit_log` in eigenem Schema mit eigener DB-Rolle.
- **Proxy** (`deploy/proxy/Caddyfile`): ein Ursprung `{$EARTHX_DOMAIN}`; Basic Auth für alles außer `/health` und `/about/crawler` (F6 = 1). Nach dem Go-Live bleibt Basic Auth nur für schreibende Anfragen unter `/processing/*` und für `/aoi/upload` (M6-12 §6.4, S9 = 1). CSP berichtend mit `form-action 'self'` und `frame-ancestors 'none'`; erzwungen erst mit M5-45 (`adr/0034` T3).
- **Jobs ohne Eigentümer:** `POST /processing/processes/{id}/execution`, `GET /processing/jobs/{id}`, `DELETE`, Ergebnisse, `POST /processing/bundles`, `POST`/`GET`/`DELETE /processing/permalinks` (`api/processing_route.py`). Die Job-ID ist das einzige Recht; das Frontend hält die Liste der Jobs in `localStorage` (`frontend/src/jobShelf.ts`), Permalinks mit Löschschlüssel (`jobs/permalinks.py`: `delete_key_hash`).
- **Läufe werden geteilt:** Mehrere Jobs mit gleichem Rezept teilen einen Lauf (`jobs/submit.py`: `run_key`, `cache_key`). Wer einen Lauf ausgelöst hat, steht nirgends.
- **Grenzen heute:** `worker` mit 2 Slots (`jobs/config.py`), auf dem Server 4 CPU und 8 GB (`compose.prod.yaml`); höchstens 4 laufende Läufe und 2 je Host für alle Worker (`earthx_job_limits`, Migration 006); Laufzeit eines Laufs = Schätzung × 2, mindestens 600 s (`jobs/submit.py`); Speicher je Lauf 1,5 GB (`processing/plan.py`); Export höchstens 5 GB je Job (`access/crop_rules.py`), Bündel höchstens 25 GB (`api/processing_route.py`); Ergebnisse 7 Tage (`objectstore/results.py`). Es gibt keine Grenze je Nutzer oder je IP außer den geplanten Grenzen am Proxy (M6-12 §6.3).
- **Keys der Nutzer** (`adr/0034`, noch nicht gebaut): Cookie `__Host-earthx-keys` mit Sitzungskennung und Schlüsselteil; Datenschlüssel = HKDF(Instanzschlüssel ‖ Schlüsselteil); Freigabe je Lauf für Jobs; §10: „Login bindet die Sitzung an ein Konto (beim ersten Login übernimmt das Konto die Zeilen der Sitzung, auf Bestätigung)“.

---

## 4. Punkt 1: Identity-Provider

### 4.1 Rolle des IdP: `api` als BFF

Unabhängig von der Wahl gilt [A, P\* für das Muster]: `api` ist der einzige Client, führt den Login über Authorization Code mit PKCE und hält danach eine eigene Sitzung (§7.1). Der IdP liefert nur beim Login die Identität. `architekturplan.md` 9 („Das Backend prüft nur signierte Tokens und bleibt zustandslos“) gilt damit so: Signierte Tokens prüft `api` **beim Login**; danach prüft es die Sitzung in Postgres. Die Prozesse bleiben ohne Zustand (K10). Programme (Python-Client, Teil 3) bekommen API-Keys am Konto, keine IdP-Tokens (`architekturplan.md` 9).

### 4.2 Optionen

| | Was läuft wo | Anmeldung |
|---|---|---|
| **A1 Keycloak selbst betrieben** | eigener Dienst im Compose unter `/auth/` desselben Ursprungs; Datenbank im vorhandenen Postgres | Passkeys ohne Passwort, GitHub eingebaut, ORCID über generisches OIDC, auf Wunsch E-Mail und Passwort |
| A2 authentik selbst betrieben | eigener Dienst (mindestens zwei Container) unter `/authentik/` | Passkeys, GitHub-Source; ORCID nicht in der Liste |
| A3 ZITADEL selbst betrieben | eigener Dienst (mindestens zwei Container), **eigene Subdomain** nötig | Passkeys, GitHub, generisches OIDC |
| B1 ZITADEL Cloud (Region CH oder EU) | Dienst des Anbieters | wie A3 |
| B2 Hanko Cloud (Frankfurt) | Dienst des Anbieters | Passkeys, OAuth/OIDC-Anbieter |
| B3 Auth0, Cognito, Entra, Clerk, Logto, Ory Network, Cloud-IAM | Dienst des Anbieters | je nach Plan |
| **C ohne eigenen IdP** | nichts Neues: `identity` ist OIDC-/OAuth-Client der fremden Anbieter (Authlib) | **GitHub** (OAuth 2.0) und **ORCID** (OIDC); **Passkeys** als eigener Anmeldeweg später (`py_webauthn`) |

Ausgeschieden [P\* über Hilfsagent]: **Kanidm** läuft nur allein auf einem Hostnamen ab `/` und kennt keinen Login über fremde Konten; **Authelia** unterstützt einen Unterpfad nur als Notlösung und hat keine Registrierung und keine fremden Konten; **Pocket ID** ist leicht und nur mit Passkeys, aber ohne belegten Login über GitHub oder ORCID; **Ory** (Kratos + Hydra) verlangt eigene Oberflächen für Login und Zustimmung, mindestens drei Dienste.

### 4.3 Befunde je Option

| Kriterium | A1 Keycloak | A2 authentik | A3/B1 ZITADEL | B2 Hanko Cloud | C ohne IdP |
|---|---|---|---|---|---|
| Lizenz | Apache-2.0 [P\*] | MIT, aber `authentik/enterprise/` unter Abo-Lizenz [P\*] | AGPL-3.0, Teile Apache-2.0/MIT [P\*]; Wechsel von Apache Anfang 2025 [S] | Dienst; Quelltext AGPL [S] | Authlib BSD-3-Clause, `py_webauthn` BSD-3-Clause [P\*] |
| Unter einem Ursprung (K2) | ja: Pfad über `http-relative-path` bzw. Pfad im `hostname` [P\*, Keycloak-Doku `hostname.adoc`] | ja: `AUTHENTIK_WEB__PATH` [P\*] | Pfad nicht belegt, eigene Subdomain wahrscheinlich [P\*/S] | Domain des Anbieters | entfällt |
| Zusätzlicher Betrieb (K1) | ein Java-Dienst; RAM nicht belegt; Patch-Releases etwa monatlich, 26.8.2 vom 05.11.2026 mit vielen Sicherheitskorrekturen; kritische Advisory am 19.11.2026 [P\*, Releases und Advisories auf GitHub] | zwei Dienste; zwei kritische Advisories am 25.11.2026 [P\*] | wöchentliche Patches; acht Advisories am 01.12.2026, davon zwei kritisch; Upgrades verlangen neue Rechte und Kopfzeilen [P\*] | keiner; Ausfall und Änderungen beim Anbieter | keiner; zwei Python-Bibliotheken; **eigener Code** für Login-Ablauf, Verknüpfung, später Passkeys |
| Sitz, Datenschutz (K3) | eigener Server in DE, Betreiber Otto | wie A1 | A3 wie A1; B1: CAOS AG, St. Gallen, **Mutter ZITADEL Inc. (USA)**, Regionen CH und EU auf Google Cloud [S] | Hanko GmbH, DE [S, Vorwissen]; AWS Frankfurt [S, Drittseite]; AV-Vertrag nicht gefunden | eigener Server; GitHub (USA) und ORCID (Sitz USA [S, Vorwissen]) erfahren nur, dass sich jemand bei uns anmeldet |
| Kosten (K4) | 0 € Lizenz; RAM und Zeit | 0 € | A3 0 €; B1 Gratis-Stufe widersprüchlich (100 DAU bis 25 000 Anfragen), Pro 100 $ [S] | 10 000 MAU frei, Pro 29 $ + 0,01 $ je MAU [S] | 0 € |
| Passkeys (K5) | ja, auch ohne Passwort und ohne Login-Namen [P\*, `webauthn.adoc`] | ja, über eine Stage im Flow; Passwort ganz aus nicht belegt [P\*] | ja; „nur Passkey“ nicht belegt [P\*/S] | ja, auch nur Passkey [S, README] | später, eigener Code mit `py_webauthn` (3.0.1 vom 25.09.2026) [P\*] |
| OIDC-Standard (K6) | zertifiziert [S]; Plattform bleibt OIDC-Client | nicht belegt | zertifiziert [P\*, README-Badge] | nicht belegt | Plattform ist OIDC-Client von ORCID; GitHub ist **kein** OIDC („does not issue ID tokens“) [P\*, github/docs] |
| GitHub, ORCID (K7) | GitHub eingebaut [P\*]; ORCID über generisches OIDC [P\* Datei, ORCID selbst nicht belegt] | GitHub ja, ORCID nicht in der Liste [P\*] | GitHub ja, generisches OIDC ja [P\*/S] | eigene OAuth/OIDC-Verbindungen [S] | beide direkt |
| Daten bei uns (K8) | je Nutzer ein Konto im IdP (Name oder E-Mail meist Pflicht, abschaltbar nicht belegt), Passkeys | wie A1 | wie A1 bzw. beim Anbieter | beim Anbieter | nur `(Anbieter, Subjekt)`; kein Passwort, keine E-Mail |
| Ausstieg (K6, K9) | Export über Admin-API [S]; Passkeys an unsere Domain gebunden, bleiben | wie A1 | A3 wie A1; B1: Passkeys an die Domain des Anbieters gebunden, beim Wechsel verloren [A, WebAuthn rpId] | wie B1; Export nicht belegt | Konten hängen an `(Anbieter, Subjekt)`; ein IdP lässt sich später als weiterer Anmeldeweg dazunehmen |

**Rechtsfolge je Option [A, kein Rechtsrat]:** A und C halten Kontodaten auf dem eigenen Server (Hetzner ist schon Auftragsbearbeiter, M6-12 Z7). B fügt einen Auftragsbearbeiter hinzu (T3), bei US-Mutter mit Bekanntgabe ins Ausland (revDSG Art. 16 [S]). Bei C geben GitHub und ORCID die Anmeldung als eigene Verantwortliche heraus; die Datenschutzerklärung nennt sie (T1).

### 4.4 Login über bestehende Konten

| Weg | Befund | Folge [A] |
|---|---|---|
| **GitHub** | Nur OAuth 2.0, kein `id_token` [P\*]. GitHub Apps sind gegenüber OAuth Apps „preferred“ und können Nutzer-Tokens ausstellen [P\*]. PKCE mit `S256`, Code 10 min gültig; Tokens einer OAuth App ohne Ablauf, ablaufende Tokens (8 h) wählbar [P\*]. Profil mit `read:user`, E-Mail nur mit `user:email` [P\*] | eigene **GitHub App nur für den Login** (getrennt von der Harvest-App aus M6-10), ohne Rechte am Repo, ohne E-Mail; Kennung = numerische Nutzer-ID aus `GET /user`; Token sofort verwerfen |
| **ORCID** | OIDC mit Scope `openid` (ersetzt `/authenticate`), `id_token` in der Antwort [S]. Public API gebührenfrei, **nur nicht-kommerziell**, Zugangsdaten an eine Person gebunden, ORCID kann den Zugang jederzeit beenden [S, Bedingungen nicht geprüft]. Keine E-Mail im Token [S] | passt zu S3 = 1 (keine Einnahmen); **T8:** bei Einnahmen oder Gewerbe neu prüfen (Member API, kostenpflichtig [S]). Client registriert Otto selbst |
| Google | OIDC; App startet im Testmodus mit höchstens 100 Testnutzern; Verifizierung je nach Scopes [S] | nicht zum Start; weiterer US-Anbieter, Testmodus und Verifizierung als Hürde [A] |
| SWITCH edu-ID, eduGAIN, EGI Check-in | Beitritt als Partner nur mit Unterstützung eines Mitglieds bzw. nach Sicherheitsanforderungen; für Privatpersonen keine Kategorie gefunden [S] | nicht zum Start; Wiedervorlage, falls eine Hochschule mitträgt |

**Verknüpfen:** Ein Konto kann mehrere Wege haben. Verknüpft wird nur im angemeldeten Zustand („Add GitHub“ auf der Konto-Seite), **nie automatisch über eine gleiche E-Mail** (Kontoübernahme, §8).

### 4.5 Passkeys

- WebAuthn Level 3 ist W3C Recommendation; der Quelltext der Spezifikation nennt Level 3, Status REC, Datum 25.08.2026 [P\*, `w3c/webauthn` `index.bs`]. Die RP-ID ist die Domain des Ursprungs oder ein registrierbarer Suffix davon [P\*, ebd.]: Ein Passkey gilt nur für die Domain, unter der er angelegt wurde.
- **Folge für die Wahl [A]:** Bei A1, A2 und C hängen Passkeys an `EARTHX_DOMAIN` und überleben einen Wechsel der Software. Bei B hängen sie an der Domain des Anbieters und sind beim Wechsel verloren. Ein Wechsel der Domain macht in jedem Fall alle Passkeys ungültig (Kanidm warnt ausdrücklich davor [P\*]).
- **Passkey als eigenes Konto ohne fremden Anbieter** (Option C, später): kein Passwort, keine E-Mail. Verlust aller Passkeys heißt Verlust des Kontos, wenn kein zweiter Weg verknüpft ist; synchronisierte Passkeys mildern das [S]. Darum empfiehlt die Konto-Seite einen zweiten Weg.

### 4.6 Empfehlung

**Option C** [A]:

1. **Kein zusätzlicher Dienst** auf dem einen Server, kein Patch-Takt eines IdP. Die Befunde in §4.3 zeigen bei allen drei selbst betriebenen Kandidaten im November und Dezember 2026 kritische Sicherheitsmeldungen; jede verlangt von Otto ein zeitnahes Update.
2. **Am wenigsten Daten:** keine Passwörter, keine E-Mail, kein SMTP-Dienst, kein Konto im IdP; im Konto nur `(Anbieter, Subjekt)`. Ein Verlust der Konto-Tabelle ist fast verschmerzbar (§7.4), was die Wiedervorlage ECC entlastet (§7.5).
3. **Passt zur Zielgruppe [A]:** Forschende haben oft eine ORCID iD, Entwickler ein GitHub-Konto. Wer keines hat, bekommt später den Passkey-Weg.
4. **Kein Weg ist verbaut:** Ein Keycloak (A1) lässt sich später als weiterer Anmeldeweg (`iss`, `sub`) dazunehmen, ohne Konten umzubauen.

**Was C kostet:** eigener Code für Login-Ablauf (`state`, `nonce`, PKCE, Prüfung des `id_token`), Verknüpfung und später WebAuthn. Das ist sicherheitskritisch: Planung und Review mit Opus (Projektplan M6), Tests gegen einen Fixture-Anbieter, und für Passkeys nur die geprüfte Bibliothek, nie eigene Kryptografie. Die ORCID-Bedingungen (nicht-kommerziell) binden an S3 = 1.

**Zweite Wahl A1 Keycloak**, wenn Otto Konten mit E-Mail und Passwort will, mehr Anbieter braucht oder den Login-Code nicht selbst pflegen will. Dann unter `/auth/` desselben Ursprungs, Datenbank im vorhandenen Postgres (eigene DB und Rolle), Passkeys ohne Passwort, Registrierung nur über GitHub, ORCID und Passkey. **Nicht empfohlen** sind B (zusätzlicher Auftragsbearbeiter, US-Mutter bei ZITADEL, Passkeys an fremder Domain, Preise nicht belegt) und A2/A3 (zwei Dienste, Subdomain bzw. Abo-Lizenzteile, Dichte der Advisories).

---

## 5. Punkt 2: Registrierungspflicht

### 5.1 Was ohne Konto geht und was ein Konto braucht

| Funktion | ohne Konto | mit Konto | heute bzw. nach S9 |
|---|---|---|---|
| Katalog, Data catalogue, Suche (`/stac`, `/catalogue`, `/listed`), Ortssuche, Coverage, Seiten unter `/datasets/` | **ja**, mit Grenzen je IP (M6-12 §6.3) | ja | offen nach dem Go-Live |
| Karte: Kacheln, Darstellung, Kartenbilder und Vektorkacheln gelisteter Einträge, Vorschau eines Operators als Kachel | **ja**, Grenzen je IP | ja | offen |
| Ergebnis-Link und Permalink **lesen** | **ja** | ja | offen |
| AOI zeichnen, Ortssuche, letzte AOI | **ja** (im Browser) | ja | offen |
| AOI hochladen (`/aoi/upload`) | **nein** (I5) | ja | Basic Auth |
| Jobs: Processing, Zuschnitt und Export, Bündel (`POST`/`DELETE` unter `/processing`) | nein | **ja**, im Kontingent (§6) | Basic Auth |
| Job-Status und Ergebnisse eines Jobs (`GET /processing/jobs/{id}`) | nur über einen geteilten Ergebnis-Link | **nur der Eigentümer** | Job-ID ist das Recht |
| Permalink **anlegen** und löschen | nein | **ja** | Basic Auth |
| Keys der Nutzer (`adr/0034`) | **nein** (I7) | ja, an Konto und Gerät gebunden (§7.2) | noch nicht gebaut |
| Arbeitsbereiche, eigene Daten per URL, Benachrichtigungen (M7, 7h) | nein | ja, später | — |
| API für Programme (Python-Client, Teil 3) | lesen ohne Konto wie oben | API-Key am Konto (`architekturplan.md` 9; Teil 3) | — |
| Freigabe-Oberfläche gelisteter Einträge (`adr/0033` A3) | nein | nur Rolle `operator`, später | — |

**Begründung [A]:**

- Das entspricht der offenen Empfehlung im Projektplan („anonym ansehen, Login ab Jobs/Downloads/API“) und `projektuebersicht.md` §6.
- **Lesen kostet fast nur Kacheln**, und die begrenzt der Proxy je IP. Ein Konto würde hier nichts schützen, aber die Einstiegshürde heben und Daten erzeugen (K8).
- **Jobs belegen die zwei Slots des Servers** und lesen bei fremden Quellen; nur hier lohnt eine Grenze je Person (§6).
- **Der Upload** ist das Parsen einer fremden Datei auf dem Server (Shapefile, KML, ZIP). Er ist zustandslos, aber die einzige schreibende Route außerhalb von `/processing`; mit Konto bleibt es bei S9. Er kann später ohne Konto öffnen oder ganz in den Browser wandern (I5).
- **Job-Status nur für den Eigentümer:** Status und Rezept nennen die AOI. Heute schützt nur die Zufälligkeit der Job-ID (128 Bit); mit Konten kommt der Eigentümer als zweite Prüfung dazu. Wer ein Ergebnis teilen will, teilt den Ergebnis-Link bzw. einen Permalink wie heute.

### 5.2 Übergang von der Basic Auth (S9)

Nach M6-12 §6.4 und §7 kennt die Sperre zwei Stufen über `EARTHX_ACCESS`: `locked` und `public` (Teil B von M6-12, noch nicht gebaut; heute sperrt der Proxy alles). Vorschlag: eine dritte Stufe `accounts` [A].

| Stufe | `EARTHX_ACCESS` | lesen | schreiben unter `/processing`, `/aoi/upload` | wer hat ein Konto |
|---|---|---|---|---|
| 0 heute | `locked` | Basic Auth | Basic Auth | — |
| 1 Go-Live (M6-12 G8) | `public` | offen | Basic Auth (nur Otto) | — |
| 2 Konten für Otto | `accounts` | offen | **Sitzung** statt Basic Auth; Registrierung geschlossen, Liste erlaubter Konten in Ottos Konfiguration | Otto (Rolle `operator`), auf Wunsch einzelne Testpersonen |
| 3 Konten für alle | `accounts` mit `EARTHX_SIGNUP=open` | offen | Sitzung, Kontingent Free | jeder, der sich anmeldet |

- **Stufe 2** kommt mit M6-17 PR 2 (§10). In demselben Release fällt die Basic Auth für die schreibenden Routen; `api` antwortet ohne Sitzung `401` mit `WWW-Authenticate` ohne Basic, damit der Browser keinen Dialog zeigt. Die Prüfung liegt dann in `api`, nicht mehr am Proxy (der Proxy kennt keine Konten).
- **Stufe 3** erst, wenn gilt: Datenschutzerklärung erweitert (T1), Nutzungsbedingungen mit Zustimmung (T4), Rechtsrat zu R1/R2 erneut (T5, T6), M6-16 gebaut (T7), Kontingente aktiv (§6.4), Sicherung mit WAL und die Wiedervorlage ECC entschieden (§7.5).
- **Rückweg:** `EARTHX_ACCESS=public` und Release; der Proxy legt die Basic Auth wieder vor die schreibenden Routen (Sekunden, wie M6-12 G10). Konten und Sitzungen bleiben in der Datenbank, werden aber nicht mehr angenommen.
- **Frontend:** Statt der Datei `/about/access.json` aus dem Vorschlag in M6-12 §6.4 fragt das Frontend `GET /account` (`200` mit Konto, `401` ohne, `404` wenn die Stufe keine Konten kennt). Gesperrte Knöpfe zeigen den Grund im Tooltip („Sign in to run jobs“, Wortlaut Vorschlag).
- **Jobs aus Stufe 0 und 1** (Otto über Basic Auth) haben keinen Eigentümer. Sie laufen nach 7 Tagen ab; eine Übernahme lohnt nicht [A].

---

## 6. Punkt 3: Kontingente für Free

### 6.1 Was der eine Server hergibt [P, A]

| Größe | Wert | Beleg |
|---|---|---|
| Server | 99,00 € je Monat (AX42-1 97,30 € + IPv4 1,70 €), 8 Kerne, 64 GB, Traffic unbegrenzt | `adr/0042` §11 [P] |
| `worker` | 4 CPU, 8 GB, **2 Slots**; je Lauf höchstens 1,5 GB, Laufzeit Schätzung × 2 (mindestens 600 s) | `compose.prod.yaml`, `jobs/config.py`, `processing/plan.py`, `jobs/submit.py` [P] |
| Läufe gleichzeitig | höchstens 4 über alle Worker, 2 je Host einer Quelle | Migration 006 [P] |
| Objektspeicher | 6,49 € inkl. 1 TB Speicher und 1 TB Ausgang; darüber 6,26 € je TB Speicher und 1,00 € je TB Ausgang | `adr/0042` §11, Nachtrag M6-03 [P] |
| Belegung durch die A-Reihe | bis ~1 TB Objekte (`display/`, Übersichten) | `adr/0042` §11 [P] |
| Ergebnisse | 7 Tage, Export höchstens 5 GB je Job, Bündel höchstens 25 GB | `objectstore/results.py`, `access/crop_rules.py`, `api/processing_route.py` [P] |

**Rechnung [A]:**

- **Rechenzeit ist fix bezahlt und knapp.** 2 Slots × 24 h × 30 Tage = **1 440 Slot-Stunden je Monat**. Auf den Worker entfallen 4 von 8 Kernen, also rund 49,50 € je Monat oder **rund 3,4 ct je Slot-Stunde**. Ein Job kostet nichts zusätzlich, aber jede Slot-Stunde eines Nutzers fehlt allen anderen und dem Betrieb (Anzeige-Import der A-Reihe, Pyramiden laufen auch im `worker`). Vorschlag: **die Hälfte für Konten**, also rund 720 Slot-Stunden je Monat; der Rest bleibt für Otto, Pyramiden und Importe.
- **Speicher kostet nach Verbrauch:** 1 TB Ergebnisse mehr kosten 6,26 € je Monat. Mit 7 Tagen Frist bleibt die Menge klein.
- **Ausgang kostet fast nichts:** Kacheln gehen vom Server (Traffic frei); Ergebnisse vom Objektspeicher, 1 € je TB über dem ersten TB.
- **Die Quellen sind die zweite Grenze:** 2 Läufe je Host (Migration 006) und die Grenzen je Host aus `hosts.yaml` gelten für alle zusammen. Ein Nutzer mit vielen Jobs bremst andere bei derselben Quelle aus; dagegen hilft nur die Grenze je Konto bei der Gleichzeitigkeit.

**Vergleich (nur zur Einordnung, staatlich finanziert bzw. Konzern):** CDSE gibt einem kostenlosen Konto 10 000 openEO-Credits je Monat (als „Temporary Boost“) und **2 gleichzeitige Verarbeitungen**, für S3 12 TB Ausgang in gleitenden 30 Tagen und danach Drosselung statt Sperre [P\*, CDSE-Doku als Quelltext]. openEO rechnet in Credits aus CPU-Sekunden, GB-Sekunden RAM, Speicher je Tag und Fläche [P\*]. Google Earth Engine nicht-kommerziell seit 27.04.2026: 150 EECU-Stunden je Monat und Projekt in der Stufe „Community“, danach weniger Parallelität statt Sperre [S]. Die Zahlen taugen nicht als Maßstab für einen Server zu 100 €, wohl aber die Form: **Monatsbudget plus feste Gleichzeitigkeit plus Speicherdeckel mit Frist; bei Überschreitung warten statt scheitern.**

### 6.2 Vorschlag Free

| Größe | Vorschlag | Begründung [A] |
|---|---|---|
| **Messgröße** | **Slot-Sekunden**: Wanduhr eines Laufs vom Start bis zum Ende, gemessen, nicht geschätzt | Knapp ist der belegte Slot, auch wenn ein Lauf auf eine Quelle wartet. Die Wanduhr steht schon in der Tabelle der Läufe; keine Formel, die jemand erklären muss |
| Wem ein Lauf zählt | dem Job, der ihn gestartet hat; **Treffer im Lauf-Cache zählen nicht** | Läufe werden geteilt (`run_key`); doppelt zählen wäre unehrlich, ein Treffer kostet nichts |
| Gleichzeitig | **1 laufender Lauf** je Konto, **bis 3 wartende** Jobs | 2 Slots für alle: Schon 2 gleichzeitige Läufe eines Kontos legten den Worker für alle anderen still |
| Je Tag | **60 Slot-Minuten** (Tag in UTC) | 2 880 Slot-Minuten je Tag; erst 48 Konten am Deckel füllen den Worker. Ein typischer Zuschnitt dauert Minuten |
| Je 30 Tage | **10 Slot-Stunden**, gleitend | 72 Konten am Deckel füllen die Hälfte für Konten (720 h). Gleitend wie CDSE, damit kein Ansturm am Monatsersten |
| Vor dem Start | Die Schätzung (`estimate_order`) muss in den Rest des Tages passen, sonst `429` mit Grund und Zeitpunkt („Daily compute used up, resets at 00:00 UTC“, Wortlaut Vorschlag) | Kein Lauf, der nach der Hälfte abbricht |
| Größe eines Jobs | wie heute: Laufzeit ≤ Schätzung × 2, Export ≤ 5 GB, Bündel ≤ 25 GB | Die Grenzen schützen schon heute den Worker; nichts Neues zu erklären |
| Ergebnisse | **≤ 10 GB** nicht abgelaufene Ergebnisse je Konto, Frist 7 Tage wie heute | 100 Konten am Deckel: 1 TB, +6,26 € je Monat |
| Ausgang | **50 GB in gleitenden 30 Tagen**, gezählt beim Ausstellen eines signierten Links mit der Größe des Objekts; darüber keine neuen Links, bis das Fenster nachrückt | 100 Konten am Deckel: 5 TB, rund +4 € je Monat. Zählen beim Ausstellen ist ungenau (ein Link kann öfter laden), aber ohne Zugriff auf Logs des Objektspeichers machbar |
| Permalinks | **≤ 50** aktive je Konto, 30 Tage wie heute | gegen Missbrauch als Ablage |
| Keys | ein Key je Anbieter (`adr/0034`) | wie entschieden |
| Rolle `operator` | ohne Kontingent, aber mit derselben Gleichzeitigkeit je Host | Otto braucht keine Grenze, die Quellen schon |

**Schlimmster Fall [A]:** 100 Konten, alle am Deckel: Rechenzeit fix, Speicher +6,26 €, Ausgang rund +4 €, zusammen **rund +10 € je Monat**, unter 10 % der rund 108 € aus `adr/0042` §11. Sind die Slots voll, wartet ein Job länger; er scheitert nicht.

### 6.3 Was die Zahlen nicht wissen

- Wie lange typische Jobs auf dem Server dauern. Die Werte sind Startwerte; M6-13 bzw. der erste Monat in Stufe 2 misst die Verteilung der Slot-Sekunden je Job, und Otto passt die Werte an. Sie stehen in einer Tabelle in Postgres wie `earthx_job_limits`, nicht im Code.
- Anonyme Last auf `tiler` und `api` begrenzen nur die Grenzen je IP am Proxy (M6-12 §6.3). Eine Grenze über alle IPs zusammen bleibt Teil 3.

### 6.4 Durchsetzung: Teil 2 oder Teil 3?

`adr/0042` §12 (F16 = 1) legt „Grenzen je Nutzer“, Processing Units und Quota-Ledger in **Teil 3**. Stufe 3 (Konten für alle, §5.2) braucht aber Grenzen je Konto, sonst kann ein Konto den Worker füllen.

- **Vorschlag [A]:** Die Grenzen aus §6.2 kommen **schlicht in Teil 2** (M6-17 PR 2): Eigentümer am Job, Slot-Sekunden am Lauf, Summen per Abfrage, eine Zeile mit den Werten. Kein Ledger, keine Processing Units, keine Preise. Teil 3 ersetzt die Abfrage später durch den Ledger mit derselben Schnittstelle. Das ändert F16 nur im Schnitt, nicht im Ziel (I9).
- **Fairness in der Queue:** Heute nimmt der Worker die ältesten Läufe zuerst. Mit „1 laufender Lauf je Konto“ kommt ein Konto nie zweimal dran, bevor ein anderes wartet; eine Rundenfolge je Konto ist damit für Teil 2 nicht nötig [A].

---

## 7. Punkt 4: Sitzung, Keys am Konto, Löschen, Rückweg

### 7.1 Sitzung

**Muster:** `api` ist **Backend for Frontend (BFF)**: Es führt den Login als vertraulicher Client (Authorization Code mit PKCE) und hält danach nur eine eigene Sitzung. Der Browser sieht nie ein Token des IdP. Das ist die Empfehlung der IETF-Arbeitsfassung „OAuth 2.0 for Browser-Based Applications“ für Anwendungen mit eigenem Backend [P\*]: Der BFF ist vertraulicher Client, Tokens bleiben im Backend, eine XSS-Lücke kann keine Tokens mitnehmen, nur Anfragen über die Seite stellen. Für das Cookie nennt sie `Secure` und `HttpOnly` (MUST), `SameSite=Strict`, `Path=/`, kein `Domain`, Präfix `__Host-` (SHOULD) [P\*]. Das passt zu `adr/0034` §5.2 und zum einen Ursprung: Das Cookie erreicht auch die Kacheln.

| Teil | Vorschlag [A] |
|---|---|
| Cookie | `__Host-earthx-session`: `Secure`, `HttpOnly`, `SameSite=Strict`, `Path=/`, ohne `Domain`; Inhalt 256 Bit Zufall; in Postgres nur als Hash |
| Login-Vorgang | eigenes kurzes Cookie `__Host-earthx-login` (`SameSite=Lax`, 10 min) mit `state`, `nonce` und PKCE-Verifier, weil die Rückkehr vom Anbieter eine Navigation von einer fremden Seite ist und ein `Strict`-Cookie dort fehlt |
| Fristen | 14 Tage ohne Nutzung, höchstens 30 Tage; neue Sitzungskennung bei jedem Login (gegen Session Fixation) |
| Tokens des IdP | **werden nicht gespeichert.** `api` prüft beim Login das `id_token` (OIDC) bzw. holt bei GitHub einmal `GET /user` und verwirft das Token danach. Kein Refresh-Token, nichts zu stehlen |
| Abmelden | löscht die Sitzungszeile; bei einem eigenen IdP zusätzlich dessen Abmeldung (RP-initiated Logout) |
| frische Anmeldung | „Konto löschen“ verlangt einen Login, der höchstens 10 Minuten alt ist (`max_age` bzw. neuer Durchlauf) |
| CSRF | `SameSite=Strict` und Pflicht-Kopfzeile `Content-Type: application/json` bei schreibenden Anfragen, wie `adr/0034` §5.2 |
| mehrere Instanzen | Sitzung in Postgres (Schema `identity`); Cache im Prozess höchstens 60 s wie `adr/0034` §5.3 |

**Konto:** interne Kennung (Zufall), Erstellungszeit, letzte Anmeldung, Rolle (`user`, `operator`), Zustimmung zu den Nutzungsbedingungen mit Fassung und Zeitpunkt (T4). Dazu je Anmeldeweg eine Zeile `(Anbieter, Subjekt)`: `iss` + `sub` bei OIDC, die numerische Nutzer-ID bei GitHub (nie Login-Name oder E-Mail, die sich ändern können). **Keine Pflicht-E-Mail, kein Name, keine IP** (K8). Eine E-Mail kommt erst, wenn eine Funktion sie braucht (Benachrichtigungen, M7), und dann freiwillig.

**Rolle `operator`:** Otto. Gesetzt über eine Liste von Konto-Kennungen in Ottos Konfiguration (`compose.env`, nicht im Repo), nicht über die Oberfläche. Der Operator hat kein Kontingent (§6.2) und später die Freigabe-Oberfläche (`adr/0033` A3); er sieht nie einen Key.

**Audit-Log** (`architekturplan.md` 10, `adr/0034` §10): Ereignis, Zeitpunkt, Konto-Kennung, Anbieter eines Keys, Lauf-ID; **nie** Inhalt eines Keys, keine AOI, keine IP. Ereignisse: Login, Abmelden, Konto angelegt, gelöscht, exportiert; Key gespeichert, entfernt, abgelehnt; Lauf mit Key; Aktion des Operators. Frist 90 Tage [A, M6-14 prüft].

### 7.2 Keys am Konto (`adr/0034` §10)

`adr/0034` A3 bindet einen Key an eine anonyme Sitzung: Datenschlüssel = HKDF(Instanzschlüssel ‖ Schlüsselteil aus dem Cookie `__Host-earthx-keys`). Mit Konten gibt es drei Wege:

| | Bindung | Key auf anderem Gerät | Abfluss der Datenbank (T1) | Aufwand |
|---|---|---|---|---|
| **V1 Konto und Gerät (Empfehlung)** | Zeile bekommt den Eigentümer; entschlüsseln nur mit **Sitzung des Eigentümers und** Gerätecookie (Schlüsselteil) | nein, dort neu eingeben | wie `adr/0034` A3: Datenbank und Instanzschlüssel reichen nicht | klein: eine Spalte, eine Prüfung mehr |
| V2 nur Konto | Schlüsselteil liegt unter dem Instanzschlüssel in der Datenbank | ja | schwächer, wie `adr/0034` A4: Datenbank und Instanzschlüssel öffnen alle Keys | klein |
| V3 Passkey | Schlüsselteil aus der PRF-Erweiterung des Passkeys | ja, mit synchronisiertem Passkey | stark | groß; nur bei Login mit Passkey, nicht mit GitHub oder ORCID |

**Empfehlung V1 [A]:** Sie hält die Eigenschaft, für die Otto `adr/0034` A3 gewählt hat (Datenbank allein nutzlos), und kostet fast nichts. Der Nachteil (neu eingeben am zweiten Gerät) ist bei einem Key je Anbieter klein. Abmelden lässt die Zeile liegen, sie ist aber ohne Sitzung des Eigentümers nicht nutzbar. Freigaben je Lauf (`adr/0034` §5.4) bleiben, wie sie sind, und tragen die Konto-Kennung.

**Keys nur mit Konto (I7):** Im öffentlichen Betrieb gibt es keine anonyme Key-Sitzung. Weil M5-45 nach dem Plan ohnehin nach M6-17 kommt (M6-Plan §6), gibt es nie anonyme Zeilen, und die Übernahme „beim ersten Login, auf Bestätigung“ aus `adr/0034` §10 entfällt [A]. Sie bleibt nur nötig, falls Otto M5-45 vor M6-17 baut.

**Instanzschlüssel (`adr/0034` F2: „in der Cloud aus einem KMS (M6)“):** Hetzner bietet für den dedizierten Server kein KMS an [S, Vorwissen]. Optionen:

1. **Datei** unter den Secrets des Servers (Compose `secrets:`, 0600) wie alle anderen (`adr/0042` §6.3), mit Fassungsnummer, im Notfallpaket, Rotation jährlich **(Empfehlung)**. Wer den Server übernimmt, hat ihn; das war mit T2 in `adr/0034` schon hingenommen.
2. KMS eines zweiten Anbieters (z. B. Scaleway Key Manager [S, nicht geprüft]): ein weiterer Dienst mit Netzweg bei jedem Entschlüsseln; schützt nicht gegen einen übernommenen Server, der das KMS ja aufrufen darf.
3. OpenBao oder Vault auf dem Server: ein weiterer Dienst, der denselben Server teilt; kein Gewinn gegen T2 [A].

### 7.3 Konto löschen

„Delete account“ auf der Konto-Seite, nach frischer Anmeldung (§7.1), in **einer** Transaktion plus Aufräumen danach:

| Was | wie |
|---|---|
| Konto, Anmeldewege, Sitzungen | gelöscht; alle Sitzungen des Kontos enden sofort |
| Keys und Freigaben je Lauf | gelöscht; das Gerätecookie ist danach wertlos und wird mit der Antwort gelöscht |
| laufende und wartende Jobs | abgebrochen (`DELETE` wie heute) |
| Jobs, Ergebnisse, Bündel | Zeilen gelöscht; die Objekte im Speicher löscht die Aufräumrunde (`jobs/cleanup.py`), höchstens 7 Tage ohnehin |
| Permalinks des Kontos | gelöscht |
| Zähler der Kontingente | gelöscht |
| Audit-Log | Zeilen des Kontos gelöscht bis auf eine Zeile „Konto gelöscht“ mit Hash der Kennung und Zeitpunkt [A, M6-14 prüft] |
| eigener IdP (falls Option A) | Konto dort über dessen Admin-API gelöscht |
| fremde Anbieter (GitHub, ORCID) | nur unsere Verknüpfung; die Seite sagt, wo man die Freigabe beim Anbieter widerruft |
| Sicherungen | Dumps liegen 30 Tage unter Object Lock (`adr/0042` §6.4) und lassen sich nicht löschen. Darum: **Löschliste** mit Hash der gelöschten Konto-Kennungen; jede Wiederherstellung spielt sie nach dem Restore ab. Die Datenschutzerklärung nennt die 30 Tage (T1) |

**Auskunft und Export:** `GET /account/export` liefert JSON mit Konto, Anmeldewegen (ohne Tokens), Jobs, Permalinks, Status der Keys (nie die Keys) und Zähler (revDSG Art. 25 [S]; DSGVO Art. 15, 20 [S], falls anwendbar).

**Ruhende Konten:** Löschen nach 24 Monaten ohne Login [A]. Ohne E-Mail gibt es keine Vorwarnung; die Nutzungsbedingungen nennen die Frist. M6-14 prüft die Frist.

### 7.4 Rückweg

| Fall | Weg |
|---|---|
| Konten abschalten (Fehler, Rechtsrat) | `EARTHX_ACCESS=public`, Release; Basic Auth wieder vor den schreibenden Routen (§5.2). Daten bleiben bis zur Entscheidung |
| Konten ganz zurücknehmen | Down-Migration löscht das Schema `identity`; Jobs verlieren den Eigentümer und laufen nach 7 Tagen ab; zurück zu S9 |
| Anmeldeweg fällt aus (GitHub gesperrt, ORCID ändert Bedingungen) | Konten hängen an der internen Kennung, nicht am Anbieter. Wer einen zweiten Weg verknüpft hat, meldet sich darüber an; Sitzungen laufen bis zu ihrer Frist weiter. Darum empfiehlt die Konto-Seite einen zweiten Weg (z. B. Passkey) |
| Wechsel des IdP (Option A oder B) | Konten tragen `(iss, sub)` je Weg; ein neuer IdP heißt neue Zeilen beim nächsten Login über einen verknüpften Weg. Bei einem eigenen IdP mit Passwörtern oder Passkeys dort: Export nötig (§4) |
| Daten verloren (Restore) | Konten verlieren höchstens den Stand seit der Sicherung (RPO); mit WAL (pgBackRest, F9 Teil 2) Minuten. Bei Option C trägt das Konto fast nichts, was ein Nutzer nicht neu anlegen kann: Login legt es wieder an, Keys gibt er neu ein [A] |

### 7.5 Wiedervorlage ECC und WAL (`adr/0042` §5.5, F9)

Ab dem ersten fremden Konto liegen Daten auf dem Server, die nur die Sicherung zurückbringt. `adr/0042` verlangt dafür zwei Entscheidungen **vor dem ersten Konto**:

- **WAL:** pgBackRest mit WAL-Archiv kommt mit Teil 2 (F9 = 1). Vorschlag: Pflicht vor Stufe 3, nicht vor Stufe 2 (in Stufe 2 hat nur Otto ein Konto) [A].
- **ECC:** die drei Optionen aus `adr/0042` §5.5. Vorschlag **Option 3 (AX42-1 behalten)**, wenn bis Stufe 3 kein Prüfsummenfehler auftrat und die Restore-Tests grün sind [A]. Grund: Mit V1 und Option C liegen im Konto nur Kennung, Anmeldewege, Jobs von höchstens 7 Tagen, Permalinks und verschlüsselte Keys; der Schaden eines unbemerkt gekippten Bits ist klein, und +90 € je Monat würden die Kosten fast verdoppeln. Mit einem eigenen IdP (Option A) läge dort mehr (Passkeys, ggf. E-Mail), dann neu abwägen (I11).

---

## 8. Bedrohungen (Ergänzung zu `adr/0034` §9)

Die Nummern setzen `adr/0034` §9 (T1–T12) fort; jene gelten weiter. Nicht zu verwechseln mit den Pflichten T1–T8 aus M6-12 §4.3, die dieses ADR sonst meint.

| # | Bedrohung | Maßnahme [A] |
|---|---|---|
| T13 | **Kontoübernahme beim Anbieter** (GitHub- oder ORCID-Konto gestohlen) | liegt beim Anbieter; für die Rolle `operator` nur ein Weg mit zweitem Faktor bzw. Passkey; Aktionen des Operators im Audit-Log |
| T14 | **Übernahme über Verknüpfung** (gleiche E-Mail bei zwei Anbietern) | nie automatisch verknüpfen; nur angemeldet und nach frischer Anmeldung beim neuen Weg |
| T15 | **Login-CSRF, offene Weiterleitung** | `state`, `nonce`, PKCE; Rücksprung nur auf relative Pfade der eigenen App; `iss` und `aud` des `id_token` prüfen |
| T16 | **Kontingent-Farming** (viele GitHub-Konten) | Grenzen je IP am Proxy für `/auth/*` (eigene Gruppe in M6-12 §6.3, Vorschlag 10 je Minute); Läufe des Betriebs vor Free in der Queue; Registrierung in Stufe 3 abschaltbar (`EARTHX_SIGNUP`) |
| T17 | **Sitzungsklau über XSS** | `HttpOnly`; CSP erzwingen **spätestens vor Stufe 3**, mit M5-45 oder M6-18, was zuerst kommt (bisher erst M5-45) |
| T18 | **Code oder Token im Log** | Rücksprung `/auth/callback?code=…`: der Proxy schneidet die Query schon heute ab (`Caddyfile`, Snippet `redacted`) [P]; `api` loggt den Pfad ohne Query; Fangwert-Test aus M6-16 deckt den Code ab |
| T19 | **Diebstahl der Client-Secrets** (GitHub, ORCID) | Secrets als Dateien wie `adr/0042` §6.3; Wirkung begrenzt: wer sie hat, kann sich als unsere App ausgeben, aber keine Konten bei uns übernehmen, weil der Rücksprung nur an unsere Adresse geht |

---

## 9. Optionen im Überblick

| Option | IdP | Betrieb | Daten bei uns | Ausstieg | Empfehlung |
|---|---|---|---|---|---|
| **C** | keiner; GitHub, ORCID, später Passkeys | nichts Neues; eigener Login-Code | `(Anbieter, Subjekt)` | jederzeit IdP dazunehmen | **ja** |
| A1 | Keycloak unter `/auth/` | ein Java-Dienst, monatliche Updates | Konto im IdP, Passkeys | Export, Passkeys bleiben | zweite Wahl |
| A2 | authentik | zwei Dienste, Abo-Lizenz für Teile | wie A1 | wie A1 | nein |
| A3 | ZITADEL selbst | zwei Dienste, eigene Subdomain (ändert F7) | wie A1 | wie A1 | nein |
| B | ZITADEL Cloud, Hanko, Auth0 u. a. | keiner | beim Anbieter; neuer Auftragsbearbeiter | Passkeys verloren | nein |

---

## 10. Punkt 5: Folgen für M6-16 bis M6-18 und M5-44 bis M5-48

Ohne zu bauen; Stufen, PRs und Modelle wie im M6-Plan §6, ergänzt um das, was aus §4–§7 folgt. „FE“ = Frontend-Anteil.

| Aufgabe | Inhalt nach diesem ADR | hängt ab von | FE |
|---|---|---|---|
| **M6-16** Logs ohne Kennungen | wie Plan; **dazu**: Job-, Lauf-, Permalink- und Bündel-IDs im Pfad sind Rechte und gehören wie `gateway_path` gekürzt oder gehasht; nie Sitzungskennung, Cookie, Konto-Kennung im Klartext; Fangwert-Test um ein Sitzungs-Cookie erweitert | — (unabhängig von der IdP-Wahl) | nein |
| **M6-17 PR 1** `identity` | Schema `identity` mit eigener Rolle; Konto, Anmeldewege, Sitzung, Audit-Log, Löschliste; Routen `/auth/login/{weg}`, `/auth/callback/{weg}`, `/auth/logout`, `GET`/`DELETE /account`, `GET /account/export`; Rolle `operator` aus der Konfiguration; Stufe `EARTHX_ACCESS=accounts` mit geschlossener Registrierung; Tests mit Fixture-Anbieter (OIDC und GitHub-artig) statt echter Konten; Importregel: `api → identity`, `identity` importiert nichts Fachliches | Antworten I1–I4 | nein |
| **M6-17 PR 2** Jobs am Konto | Eigentümer an Job, Permalink, Bündel; `GET /processing/jobs` für das eigene Konto; Status nur für den Eigentümer; Slot-Sekunden je Lauf; Grenzen aus §6.2 als Abfrage (falls I9 = 1); Basic Auth für die schreibenden Routen fällt (Proxy, `access-public.caddy`) | PR 1; I8, I9 | nein |
| **M6-18** Login im Frontend | Anmelden (Knöpfe je Weg), Abmelden, Konto-Seite (Anmeldewege, zweiter Weg empfohlen, Export, Löschen mit Bestätigung), Verbrauch im Kontingent („12 of 60 min today“, Wortlaut Vorschlag), Liste der Jobs vom Server statt `localStorage`, gesperrte Knöpfe mit Grund im Tooltip; Zustimmung zu den Nutzungsbedingungen beim ersten Login (T4) | M6-17 PR 2 | **ja** |
| Stufe 3 (kein PR, Schritt Ottos) | `EARTHX_SIGNUP=open` nach T1–T7, WAL (pgBackRest) und ECC-Entscheid (§7.5) | M6-16, M6-17, M6-18, M6-14, Rechtsrat | — |
| **M5-44** Registry, Schloss | unverändert nach `adr/0034` §10; hängt nicht am Login | Entscheidung zu `adr/0034` (gefallen) | **ja** |
| **M5-45** Ablage der Keys | nach **V1** (§7.2): Spalte Eigentümer, Prüfung „Sitzung des Eigentümers und Gerätecookie“; keine anonymen Zeilen (I7), damit **keine Übernahme beim ersten Login**; Instanzschlüssel als Datei (I6); Audit „Key gespeichert, entfernt, abgelehnt“; CSP erzwingen (T3); Formular nur angemeldet | M5-44, M6-17 PR 1 | **ja** |
| **M5-46** `gateway` | unverändert (`adr/0034` §10) | M5-45; Messpunkte M1–M3 | nein |
| **M5-47** Kacheln mit Key | dazu: `tiler`-Routen lesen die Sitzung (60-s-Cache), `403` mit `X-EarthX-Locked` ohne Sitzung des Eigentümers | M5-45, M5-46 | ja (Schloss, Status) |
| **M5-48** Jobs mit Key | dazu: Freigabe je Lauf mit Konto-Kennung; Audit „Lauf mit Key“; Lauf mit Key zählt ins Kontingent wie jeder andere | M5-47 | nein |
| **M6-20** Abnahme | §9.2 Punkt 2 präzisiert: Konto löschen entfernt Konto, Sitzungen, Keys, Jobs, Permalinks; Löschliste wirkt nach einem Restore | alle | nein |

**Reihenfolge [A]:**

```mermaid
flowchart LR
  ADR[ADR 0043 Antworten] --> P1[M6-17 PR 1 identity]
  P1 --> P2[M6-17 PR 2 Jobs am Konto]
  P2 --> FE[M6-18 Frontend]
  K44[M5-44 Registry] --> K45[M5-45 Keys am Konto]
  P1 --> K45
  K45 --> K46[M5-46] --> K47[M5-47] --> K48[M5-48]
  M16[M6-16 Logs] --> S3[Stufe 3 offen]
  FE --> S3
  M14[M6-14 Datenschutz] --> S3
```

- **M5-44 kann sofort** nach diesem ADR (oder schon jetzt) laufen; es braucht keinen Login.
- **M5-45 hängt nur an M6-17 PR 1** (Konto und Sitzung), nicht an PR 2 oder M6-18; das Formular für Keys braucht aber den Anmelde-Knopf aus M6-18, also in M5-45 PR 2 (Frontend) nach M6-18 [A].
- **Frontend-Anteil insgesamt:** M6-18 (ein PR), M5-44, M5-45 PR 2, M5-47; dazu der Schalter der Sperre aus M6-12 §6.4, der mit M6-18 durch `GET /account` ersetzt wird. Absprache mit der A-Reihe wegen App-Rahmen und Processing-Panel (M6-Plan §7).
- **Je nach IdP (I1) kommt Betrieb dazu:** Option A braucht einen Dienst in `compose.prod.yaml` (M6-03), einen Pfad im Proxy und in der CSP (M6-04, M6-12 Z13), eine Datenbank in der Sicherung (M6-08), einen Herzschlag (M6-09), Secrets (M6-06) und eine Zeile im Handbuch. Option C braucht nur die Client-Secrets von GitHub und ORCID in den Secrets (M6-06) und eine Zeile im Handbuch, wie Otto sie anlegt.

---

## 11. Widersprüche zu bestehenden Regeln

Dieses ADR schlägt nur Wortlaut vor; Nachträge macht M6-17 PR 1 nach Ottos Antworten.

| Regel | heute | Vorschlag |
|---|---|---|
| `architekturplan.md` 9 | „OIDC-basierter Login (selbst gehosteter Identity-Provider oder verwalteter Dienst). Das Backend prüft nur signierte Tokens und bleibt zustandslos.“ | Login über fremde Anbieter (OIDC bzw. OAuth 2.0) mit `api` als BFF; signierte Tokens beim Login, danach Sitzung in Postgres; Prozesse ohne Zustand (§4.1) |
| `architekturplan.md` 10 | Identität: `user`, `api_key`, `quota_ledger`, `audit_log` | Teil 2: Konto, Anmeldewege, Sitzung, Audit-Log, Löschliste, Grenzen; `api_key` und `quota_ledger` in Teil 3 |
| `architekturplan.md` 15.3, `projektuebersicht.md` §16 | Identity-Provider offen; Registrierungspflicht offen | entschieden nach I1, I4 |
| `projektuebersicht.md` §6 | Registrierungspflicht „Entscheidung offen“ | Tabelle §5.1 |
| `adr/0034` §10 | Übernahme der Sitzungszeilen beim ersten Login, auf Bestätigung | entfällt, wenn Keys nur mit Konto (I7); Bindung V1 |
| `adr/0034` F2 | Instanzschlüssel „in der Cloud aus einem KMS (M6)“ | Datei unter den Secrets des Servers (I6) |
| `adr/0042` §12 (F16 = 1) | Grenzen je Nutzer in Teil 3 | einfache Grenzen je Konto in Teil 2, Ledger und Processing Units in Teil 3 (I9) |
| M6-12 §6.4 | Vorschlag `/about/access.json` | `GET /account` meldet Stufe und Anmeldung (§5.2) |
| M6-Plan §6 | M6-15 hängt von M6-14 ab | vorgezogen (Otto, 03.12.2026); Vorbehalt M6-14 (§1) |

---

## 12. Rückfragen an Otto

Kurz beantwortbar: Nummer der Option je Frage; die Empfehlung steht jeweils zuerst.

**I1 — Identity-Provider?** (§4)
1. Kein eigener IdP: `api` meldet über GitHub und ORCID an, Passkeys später als eigener Weg **(Empfehlung)**
2. Keycloak selbst betrieben unter `/auth/` desselben Ursprungs
3. Verwalteter Dienst (ZITADEL Cloud Region CH, oder Hanko Cloud Frankfurt); Preise und AV-Vertrag prüft Otto vorher
4. ZITADEL oder authentik selbst betrieben (ZITADEL mit eigener Subdomain, ändert F7)

**I2 — Anmeldewege zum Start?** (§4.4)
1. GitHub (eigene GitHub App nur für den Login) und ORCID **(Empfehlung)**
2. Dazu Google
3. Nur GitHub
4. Nur ORCID

**I3 — Passkeys?** (§4.5)
1. Als eigener Anmeldeweg ohne Passwort und E-Mail, eigener PR nach M6-18, mit `py_webauthn`; die Konto-Seite empfiehlt einen zweiten Weg **(Empfehlung)**
2. Gleich mit M6-17
3. Vorerst keine

**I4 — Registrierungspflicht und Stufen?** (§5)
1. Wie §5.1 (lesen ohne Konto; Jobs, Permalinks, Upload, Keys mit Konto) und Stufen 1–3 über `EARTHX_ACCESS` und `EARTHX_SIGNUP` wie §5.2 **(Empfehlung)**
2. Wie 1, aber ohne Stufe 2 (gleich offen, sobald gebaut)
3. Alles nur mit Konto

**I5 — AOI-Upload?**
1. Mit Konto, wie S9 **(Empfehlung)**
2. Ohne Konto mit eigener Grenze je IP am Proxy
3. Später ins Frontend verlagern, dann ohne Konto (eigene Aufgabe)

**I6 — Instanzschlüssel für die Keys (`adr/0034` F2)?** (§7.2)
1. Datei unter den Secrets des Servers, mit Fassungsnummer, im Notfallpaket, Rotation jährlich **(Empfehlung)**
2. KMS eines zweiten Anbieters
3. OpenBao auf dem Server

**I7 — Keys am Konto (`adr/0034` §10)?** (§7.2)
1. Keys nur mit Konto; Bindung an Konto **und** Gerät (V1); Übernahme beim ersten Login entfällt **(Empfehlung)**
2. Nur an das Konto (V2, auf allen Geräten; Datenbank plus Instanzschlüssel öffnen alle Keys)
3. Anonyme Key-Sitzungen bleiben neben Konten, mit Übernahme beim ersten Login

**I8 — Kontingente Free?** (§6.2)
1. Wie §6.2: 1 laufender und 3 wartende Jobs, 60 Slot-Minuten je Tag, 10 Slot-Stunden je 30 Tage, 10 GB Ergebnisse, 50 GB Ausgang je 30 Tage, 50 Permalinks; Werte in Postgres, Anpassung nach Messung **(Empfehlung)**
2. Strenger: 30 Minuten je Tag, 5 Stunden je 30 Tage
3. Großzügiger: 2 laufende Jobs, 120 Minuten je Tag, 20 Stunden je 30 Tage

**I9 — Durchsetzung der Kontingente?** (§6.4)
1. Einfache Grenzen je Konto in Teil 2 (M6-17 PR 2); Ledger und Processing Units bleiben Teil 3 (ändert den Schnitt von F16) **(Empfehlung)**
2. Stufe 3 (Registrierung offen) wartet auf Teil 3

**I10 — Daten im Konto und Fristen?** (§7.1, §7.3; Vorbehalt M6-14)
1. Keine Pflicht-E-Mail, kein Name, keine IP; Sitzung 14 Tage ohne Nutzung, höchstens 30; Audit-Log 90 Tage; ruhende Konten nach 24 Monaten löschen; Löschliste für Restores **(Empfehlung)**
2. Wie 1, aber E-Mail Pflicht (Kontakt, Wiederherstellung; braucht SMTP und Bestätigung)
3. Andere Fristen (bitte nennen)

**I11 — WAL und ECC vor dem ersten fremden Konto (`adr/0042` §5.5)?** (§7.5)
1. pgBackRest mit WAL vor Stufe 3; AX42-1 bleibt, wenn bis dahin kein Prüfsummenfehler auftrat und die Restore-Tests grün sind **(Empfehlung)**
2. Umzug auf AX42-2 (ECC, +90 € je Monat) vor Stufe 3
3. Erst beim Schritt zu Stufe 3 entscheiden

**I12 — Weiter mit dem ADR?**
1. Mit den Antworten auf „vorgeschlagen“; die Nachträge aus §11 macht M6-17 PR 1 **(Empfehlung)**
2. Mit Änderungen (bitte nennen)

---

## 13. Was offen bleibt

- **Vor dem Bau (Otto):** ORCID-Bedingungen der Public API und Registrierung eines Clients durch eine Privatperson im Wortlaut lesen (`info.orcid.org` war aus der Sitzung nicht erreichbar); GitHub App für den Login anlegen erst mit M6-17.
- **M6-14:** Felder des Kontos, Frist des Audit-Logs (90 Tage), ruhende Konten (24 Monate), Löschliste, Auftragsbearbeiter (bei Option C keiner neu, GitHub und ORCID als eigene Verantwortliche), Datenhaltung in der Schweiz (`adr/0022` F7).
- **Rechtsrat (M6-12 R1, R2, R13):** Vertreter in der EU und DSA mit Konten (T5, T6); Nutzungsbedingungen mit Zustimmung (T4).
- **Messung nach Stufe 2:** Verteilung der Slot-Sekunden je Job; Werte aus §6.2 anpassen.
- **Nicht belegt** und für die Empfehlung nicht tragend: RAM im Leerlauf der IdPs, OIDC-Zertifizierungsprofile außer ZITADEL, Authelia und Hydra, Export und Selbstlöschung in den IdPs, AV-Verträge und Preise der Dienste (alle Preisseiten nicht erreichbar).
- **Passkeys:** Browser-Unterstützung 2026 nicht erhoben; prüft die Aufgabe, die sie baut.

---

## 14. Quellen

**Im Repo (P, 03.12.2026):** wie unter „Grundlage“.

**P\* — Quelltext auf GitHub, in dieser Sitzung selbst gelesen (03.12.2026):**
- IETF OAuth WG, „OAuth 2.0 for Browser-Based Applications“, Arbeitsfassung im Repo der Arbeitsgruppe (Abschnitte BFF, Cookie Security): https://raw.githubusercontent.com/oauth-wg/oauth-browser-based-apps/main/draft-ietf-oauth-browser-based-apps.md
- W3C Web Authentication Level 3, Quelltext (Status REC, 25.08.2026; RP-ID): https://raw.githubusercontent.com/w3c/webauthn/main/index.bs
- Keycloak: https://raw.githubusercontent.com/keycloak/keycloak/main/docs/guides/server/hostname.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/authentication/webauthn.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/identity-broker/social-login.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/LICENSE.txt
- Lizenzen: https://raw.githubusercontent.com/zitadel/zitadel/main/LICENSE · https://raw.githubusercontent.com/goauthentik/authentik/main/LICENSE · https://raw.githubusercontent.com/kanidm/kanidm/master/LICENSE.md · https://raw.githubusercontent.com/pocket-id/pocket-id/main/README.md

**P\* — über Hilfsagenten gelesen (03.12.2026), sinngemäß:**
- GitHub: https://raw.githubusercontent.com/github/docs/main/content/apps/github-authentication-discovery-endpoints.md · https://raw.githubusercontent.com/github/docs/main/content/apps/oauth-apps/building-oauth-apps/differences-between-github-apps-and-oauth-apps.md · https://raw.githubusercontent.com/github/docs/main/content/apps/oauth-apps/building-oauth-apps/best-practices-for-creating-an-oauth-app.md · https://raw.githubusercontent.com/github/docs/main/content/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps.md · https://raw.githubusercontent.com/github/docs/main/content/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps.md · https://raw.githubusercontent.com/github/docs/main/content/apps/oauth-apps/building-oauth-apps/rate-limits-for-oauth-apps.md
- Bibliotheken: https://pypi.org/pypi/webauthn/json · https://raw.githubusercontent.com/duo-labs/py_webauthn/master/CHANGELOG.md · https://github.com/authlib/authlib · https://pypi.org/pypi/Authlib/json
- IdPs: https://raw.githubusercontent.com/zitadel/zitadel/main/LICENSING.md · https://raw.githubusercontent.com/zitadel/zitadel/main/README.md · https://raw.githubusercontent.com/zitadel/zitadel/main/apps/docs/content/self-hosting/manage/custom-domain.mdx · https://github.com/zitadel/zitadel/releases · https://github.com/zitadel/zitadel/security/advisories · https://raw.githubusercontent.com/goauthentik/authentik/main/authentik/enterprise/LICENSE · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/install-config/configuration/configuration.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/add-secure-apps/flows-stages/stages/authenticator_webauthn/index.mdx · https://github.com/goauthentik/authentik/tree/main/website/docs/users-sources/sources/social-logins · https://github.com/goauthentik/authentik/security/advisories · https://github.com/keycloak/keycloak/releases · https://github.com/keycloak/keycloak/security/advisories · https://raw.githubusercontent.com/kanidm/kanidm/master/book/src/choosing_a_domain_name.md · https://raw.githubusercontent.com/kanidm/kanidm/master/book/src/supported_features.md · https://raw.githubusercontent.com/authelia/authelia/master/README.md · https://github.com/authelia/authelia/discussions/4882 · https://raw.githubusercontent.com/pocket-id/pocket-id/main/CHANGELOG.md · https://github.com/pocket-id/pocket-id/security/advisories · https://raw.githubusercontent.com/ory/kratos/master/README.md · https://raw.githubusercontent.com/ory/hydra/master/README.md
- CDSE-Kontingente: https://raw.githubusercontent.com/eu-cdse/documentation/publish/Quotas.qmd · https://raw.githubusercontent.com/eu-cdse/documentation/publish/APIs/openEO/openEO.qmd · https://raw.githubusercontent.com/eu-cdse/documentation/publish/APIs/openEO/credit_usage.qmd · https://dataspace.copernicus.eu/node/3068

**S — Suchtreffer, Wortlaut nicht geprüft (Seiten aus der Sitzung nicht erreichbar):**
- Dienste: https://help.zitadel.com/corporate-structure-contracting-entities · https://help.zitadel.com/where-is-zitadel-cloud-data-stored · https://zitadel.com/pricing · https://zitadel.com/blog/apache-to-agpl · https://hanko.io/pricing · https://github.com/teamhanko/hanko · https://auth0.com/pricing · https://logto.io/pricing · https://cloud-iam.com/pricing · https://aws.amazon.com/cognito/pricing · https://learn.microsoft.com/en-gb/entra/external-id/external-identities-pricing · https://clerk.com/changelog/2026-02-05-new-plans-more-value · https://www.ory.com/blog/why-ciam-and-b2b-platforms-fail-data-residency
- ORCID: https://info.orcid.org/ufaqs/what-is-an-oauth-scope-and-which-scopes-does-orcid-support · https://info.orcid.org/public-client-terms-of-service/ · https://info.orcid.org/documentation/integration-guide/registering-a-public-api-client/
- Weitere Wege: https://support.google.com/cloud/answer/10311615 · https://help.switch.ch/eduid/about/participants/partners/join/ · https://docs.egi.eu/providers/check-in/sp/
- Kontingente: https://developers.google.com/earth-engine/guides/noncommercial_tiers · https://docs.terrascope.be/QuotasAndLimitations.html
- OIDF: https://openid.net/certification/certified-openid-providers-profiles/
- Recht: revDSG Art. 6, 16, 25 und DSGVO Art. 15, 20 wie M6-12 §8 (nicht geprüft): https://www.fedlex.admin.ch/eli/cc/2022/491/de · https://eur-lex.europa.eu/eli/reg/2016/679/oj

**Nicht geprüft (Host aus der Sitzung nicht erreichbar):** https://www.keycloak.org · https://docs.goauthentik.io · https://kanidm.github.io · https://pocket-id.org · https://www.authelia.com · https://docs.github.com · https://orcid.org/.well-known/openid-configuration · https://docs.authlib.org · https://www.w3.org/TR/webauthn-3/ · Scaleway Key Manager: https://www.scaleway.com/en/key-manager/
