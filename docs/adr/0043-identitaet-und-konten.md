# ADR 0043 — Identität und Konten

- **Status:** **angenommen** (Otto, 05.12.2026, mit den Antworten zu M6-17a K1–K10; vorher vorgeschlagen, 03.12.2026, I12 = 1). Alle Rückfragen sind beantwortet (§12). Umsetzung und Abweichungen: §13a.
- **Datum:** 2026-12-03
- **Aufgabe:** M6-15 laut `docs/plans/m6/m6-server-und-konten.md` §6. **Vorgezogen** (Otto, 03.12.2026): wartet nicht auf M6-13b und M6-14; gebaut wird später. Die Nummer 0043 war beim Start frei: Auf `main` endet die Reihe mit 0042, der einzige offene PR ([#511](https://github.com/oscipal/earthX/pull/511), A13a) legt kein ADR an.
- **Runden:**
  - **Runde 1** (03.12.2026): Empfehlung ohne eigene Konten (nur GitHub und ORCID).
  - **Runde 2** (03.12.2026, Korrektur Otto): Zum Start gibt es **eigene Konten mit E-Mail und Passwort**, mit Bestätigung und Zurücksetzen. Kein eigenes Passwort-Handling in `api`. Social-Login (Google, GitHub, ORCID u. a.) und Anmeldung über die Institution (SWITCH edu-ID, eduGAIN) kommen **später**, als Stufen in diesem ADR, nicht jetzt gebaut. I1, I2, I3 und I10 sind neu aufgerollt. Die Antworten zu I4–I9 und I11 stehen in §12.1.
  - **Antworten Runde 2** (03.12.2026): I1 = 1 mit Pflichten für den Betrieb, I2 = 1, I3 = 1, I10 = 1, I13 = 1, I14 = 1, I12 = 1 (§12.2). Korrektur zu Port 25 (§7.6).
- **Autonomiestufe:** C. Kein Produktivcode.
  - Geändert sind dieses ADR, Zeilen im Entscheidungslog und, auf Ottos Auftrag vom 03.12.2026, drei Nachträge: `KLAERUNGEN.md` B8 (I13, I14), `docs/betrieb.md` §4.2 (Regeln für den IdP), `docs/plans/m6/m6-14-datenschutz.md` (Keycloak und Versanddienst im Bestand und bei den Auftragsbearbeitern).
  - Unverändert bleiben `backend/`, `frontend/`, `deploy/`, `compose.prod.yaml`, `.importlinter`, `.github/`, `.claude/`, `CODEOWNERS`, `CLAUDE.md`, Backlog und alle anderen ADRs und Pläne. Kein Konto, kein Dienst, keine Anmeldung bei einem Anbieter; keine Domain und kein Name im Text, nur Variablen (`EARTHX_DOMAIN`, `EARTHX_PUBLIC_NAME`).
- **Grundlage:**
  - M6-Plan §2, §6 (M6-14 bis M6-18, M5-44 bis M5-48), §8, §9.2; `docs/plans/m6/m6-12-oeffentlicher-betrieb.md` §1a (S1–S3, S9), §4.3 (T1–T8), §6.3, §6.4, §7.
  - `projektplan.md` §4 M6 („Deine Entscheidungen: Identity-Provider; Registrierungspflicht ja/nein; Kontingente Free“) und M7 (7h: Arbeitsbereiche, eigene Daten per URL); Tabelle der offenen Entscheidungen („anonym ansehen, Login ab Jobs/Downloads/API“).
  - `projektuebersicht.md` §6 (Auth und Konten), §11 (Freemium); `architekturplan.md` 3.1 (`identity`), 9, 10, 11, 15.3.
  - `adr/0034` (A3, §5.2, §5.4, §9 T1–T12, §10, F2), `adr/0027` (W3, §6.3, R-Z), `adr/0042` (§6.3, §6.4 WAL in Teil 2, §7.1, §7.2 ein Ursprung, §11 Kosten, §12 Teil 3), `adr/0033` §14 (A3: Freigabe-Oberfläche mit Anmeldung), `adr/0013` (Queue, Läufe), `adr/0015` (signierte Ergebnis-Links); `KLAERUNGEN.md` B8.
  - Code [P]: `deploy/proxy/Caddyfile`, `compose.prod.yaml`, `.importlinter` (Vertrag `http-only-in-gateway`), `backend/earthx/jobs/` (`config.py`, `submit.py`, `queue.py`, `permalinks.py`), `backend/earthx/api/processing_route.py`, `backend/earthx/access/crop_rules.py`; `docs/betrieb.md` N2.
  - `docs/plans/m6/m6-14-datenschutz.md` (M6-14, nach dem Merge von #515: §2.3, §4, §5.2, E11, D2, D6); `docs/go-live.md` (M6-13a, Phase 0); `deploy/firewall/docker-user.sh` (Ausgang der Container).
  - Entscheidungslog ab 30.11.2026; Vorgaben Ottos vom 03.12.2026 (Runde 2, mit Nachtrag zu SWITCH edu-ID und eduGAIN; Antworten zu Runde 2).
- **Betroffen:** `architekturplan.md` 9, 10, 15.3; `projektuebersicht.md` §6, §16; `adr/0034` §5.2, §10, F2; `adr/0042` §5.5, §6.3, §11; `.importlinter` (I14); `deploy/firewall/docker-user.sh` (I13); M6-Plan §6; M6-12 §6.4, T1–T6. Die Nachträge macht die erste Bau-Aufgabe (§10), nicht dieser PR; schon in diesem PR nachgetragen sind `KLAERUNGEN.md` B8, `docs/betrieb.md` §4.2 und M6-14.

---

## Methode und Belegstufen

Wie `adr/0042` und M6-12:

- **M:** in dieser Sitzung gemessen; hier nur die Erreichbarkeit der Quellen und das Vorhandensein von Dateien.
- **P:** am Primärdokument gelesen; im Repo mit Pfad.
- **P\*:** Primärdokument gelesen, aber nicht auf der Seite des Herausgebers: als Quelltext auf GitHub (`raw.githubusercontent.com`), als Paketdaten auf `pypi.org` oder über das Abrufwerkzeug eines Hilfsagenten. Zitate sinngemäß; vor einer Annahme an der Quelle prüfen. Wo ich die Datei selbst gelesen habe, steht „selbst“.
- **S:** Suchtreffer, Drittseite oder Vorwissen; Wortlaut nicht geprüft.
- **O:** von Otto im M6-Chat an der Quelle geprüft (03.12.2026); aus dieser Sitzung nicht erreichbar.
- **nicht geprüft:** Seite aus der Sitzung nicht erreichbar; steht mit URL in §14.
- **A:** eigene Ableitung.

**Erreichbarkeit (03.12.2026) [M]:** Mit `curl` antworteten aus der Sitzung nur `raw.githubusercontent.com` und `pypi.org` (`200`); `github.com` mit `400`, `api.github.com` mit `403`. Keine Antwort von `www.keycloak.org`, `zitadel.com`, `docs.goauthentik.io`, `help.switch.ch`, `wiki.geant.org`, `www.infomaniak.com`, `www.brevo.com`. Die Hilfsagenten fanden zusätzlich `docs.hetzner.com`, `lettermint.co`, `docs.aws.amazon.com` und die Preisseiten aller Dienste nicht erreichbar. In Runde 1 recherchierten drei Hilfsagenten, in Runde 2 vier; was sie erreicht haben, steht in §14.

**Preise** sind netto, mit dem Stand der Quelle. Nichts ist bestellt, kein Konto angelegt.

---

## 0. Kurzfassung

1. **Keycloak auf dem Server (Option A1, entschieden I1 = 1, §4):** eigene Konten mit E-Mail und Passwort, Bestätigung, Zurücksetzen und Sperre nach Fehlversuchen sind eingebaut. Gehasht wird mit Argon2. `api` spricht nur OIDC mit Keycloak und hält als Backend for Frontend eine eigene Sitzung; es fasst nie ein Passwort an. Keycloak läuft unter `/auth/` desselben Ursprungs, mit eigener Datenbank im vorhandenen Postgres. Bedarf laut Hersteller rund 1,25 GB RAM; die Last entsteht beim Hashen. Preis dafür: ein weiterer Dienst mit häufigen Sicherheitsupdates (2026 mindestens 19 Advisories, eine kritisch). **Pflicht (Otto):** Image per Digest, Updates über Renovate oder Dependabot, kritische Lücken binnen 7 Tagen gepatcht; Regel in `docs/betrieb.md` §4.2.
2. **Später ohne Umbau (§4.5, I2 = 1):** Social-Login (Stufe L1), SWITCH edu-ID über OIDC (L2) und eduGAIN über SAML (L3) kommen als Anbieter **in Keycloak** dazu; `api` und die Konten bleiben, wie sie sind. Für eduGAIN braucht es voraussichtlich einen SAML-Vermittler vor Keycloak. L2 und L3 setzen eine Aufnahme durch SWITCH voraus, die Otto klärt.
3. **Passkeys (§4.6, I3 = 1):** Keycloak bringt sie mit; zum Start als freiwilliger zweiter Weg neben dem Passwort, Pflicht für die Rolle `operator` (Passkey oder TOTP).
4. **E-Mail (§7.6, I10 = 1):** Versand über **Scaleway Transactional Email** per SMTP-Relay auf Port 587 (300 Mails je Monat frei, danach 0,25 € je 1 000, Betrieb nur in der EU [O]); neuer Auftragsbearbeiter, in M6-14 nachgetragen. Fristen neu: unbestätigte Konten 7 Tage, Bestätigungslink 24 h, Link zum Zurücksetzen 30 min, ruhende Konten 24 Monate mit Vorwarnung per Mail.
5. **Zwei eng begrenzte Ausnahmen von B8, von Otto freigegeben (§11):** Keycloak darf nur zum SMTP-Relay (später nur zu den eingetragenen Login-Anbietern), technisch durch eine Liste erlaubter Ziele in der Firewall gesichert (I13 = 1); `identity` darf nur zur internen Adresse von Keycloak, mit eigenem Vertrag in `.importlinter` wie beim Objektspeicher (I14 = 1). Nachtrag in `KLAERUNGEN.md` B8.
6. **Unverändert nach Ottos Antworten:** Registrierungspflicht und Stufen (§5), Kontingente und ihre Durchsetzung in Teil 2 (§6), Keys an Konto und Gerät mit Instanzschlüssel als Datei (§7.2), WAL vor der Öffnung (§7.5). Die ECC-Frage gehört nicht mehr hierher. Vorbehalt: M6-14 und der Rechtsrat können Felder und Fristen noch verengen.

---

## 1. Kontext und Frage

Projektplan M6 lässt drei Entscheidungen bei Otto: **Identity-Provider**, **Registrierungspflicht**, **Kontingente Free**. `adr/0034` §10 fügt die **Bindung der Sitzung an ein Konto** hinzu, M6-12 §4.3 die Pflichten T1–T8 für Konten. Dieses ADR legt dafür Optionen mit Kriterien und Empfehlungen vor; gebaut wird später (M6-17, M6-18, M5-44 bis M5-48).

**Fragen:**

1. Wie bekommen wir eigene Konten (E-Mail und Passwort, Bestätigung, Zurücksetzen) ohne eigenes Passwort-Handling, so dass Social-Login und Institutionen später ohne Umbau dazukommen?
2. Was geht ohne Konto, was braucht eines, und wie fällt die Basic Auth vor `/processing` (S9)?
3. Wie viel darf ein kostenloses Konto rechnen, speichern und laden, gemessen an den Kosten des einen Servers?
4. Wie sieht die Sitzung aus, wie hängen die Keys aus `adr/0034` am Konto, was löscht „Konto löschen“, wie kommt man zurück, und wer verschickt die Mails?
5. Was folgt für M6-16 bis M6-18 und M5-44 bis M5-48?

**Fest vorgegeben:**

- **Otto, 03.12.2026 (Runde 2):** eigene Konten mit E-Mail und Passwort zum Start, mit Bestätigung und Zurücksetzen; **kein eigenes Passwort-Handling in `api`**; Social-Login, SWITCH edu-ID und eduGAIN später und ohne Umbau; Passkeys, wenn die gewählte Lösung sie mitbringt;
- ein Server, ein Ursprung ohne Subdomains (`adr/0042` §7.2, F7 = 1), Proxy Caddy, Secrets als Dateien (`adr/0042` §6.3);
- Modulgrenzen nach `architekturplan.md` 3.1; `identity` ist heute leer, `.importlinter` verbietet `identity` jeden Import und `jobs → identity` (die Lockerung `jobs → identity` ist mit `adr/0034` F3 = 1 schon entschieden); HTTP-Clients nur in `gateway` (Vertrag `http-only-in-gateway`, Ausnahme `objectstore`);
- ausgehende Requests nur über `gateway` (B8), außer zum eigenen Objektspeicher;
- keine Secrets, keine Domain, keine Namen im Repo;
- Betreiber ist eine Privatperson in der Schweiz ohne Einnahmen (M6-12 S1 = 4, S2 = 1 als Annahme, S3 = 1); revDSG, DSGVO nur bei Ausrichtung auf Nutzer in der EU;
- Grenzen je Nutzer, Processing Units und Quota-Ledger gehören zu **Teil 3** (`adr/0042` §12, F16 = 1); die schlichten Grenzen je Konto kommen nach I9 = 1 schon in Teil 2.

**Was die Vorziehung bedeutet [A]:** M6-14 (Datenschutzprüfung) lag beim Start dieses ADR nicht vor; seit dem Merge von #515 liegt der Plan `docs/plans/m6/m6-14-datenschutz.md` vor, und dieses ADR schreibt dessen §2.3 und §5.2 fort (E11). Alles, was hier personenbezogene Daten festlegt (Felder des Kontos, Fristen, Audit-Log, Auftragsbearbeiter), steht unter dem Vorbehalt von M6-14 und dem Rechtsrat aus M6-12 (R1, R2, R13). Das ADR wählt deshalb die Varianten mit den wenigsten Daten; M6-14 kann sie nur noch verengen. Mit Runde 2 kommen **E-Mail-Adresse und Passwort-Hash** dazu und mit dem Versanddienst ein **neuer Auftragsbearbeiter**.

---

## 2. Kriterien

| # | Kriterium | Woher |
|---|---|---|
| K1 | Eine Person betreibt alles; wenig zusätzliche Dienste, Upgrades und Sicherheitsmeldungen | `adr/0042` Z1 |
| K2 | Auf dem einen Server, unter einem Ursprung ohne Subdomain, oder als Dienst ohne Bindung an den Server | `adr/0042` §7.2 |
| K3 | Sitz und Datenschutz: Daten in der Schweiz bzw. EU, AV-Vertrag möglich, möglichst keine US-Mutter (CLOUD Act) | `adr/0042` Z7; M6-12 §3, R6 |
| K4 | Kosten: unter einem kleinen Bruchteil der rund 108 € je Monat aus `adr/0042` §11 | `adr/0042` §11 |
| K5 | Konten ohne eigenes Passwort-Handling: bewährtes Hashing, Bestätigung der E-Mail, Zurücksetzen, Sperre nach Fehlversuchen, alles eingebaut | Otto, Runde 2 |
| K6 | Sicherheit: Passkeys, kurze Sitzungen, kein Token im Browser, Sicherheitsupdates in kurzer Frist verfügbar | `architekturplan.md` 11; `adr/0034` §9 |
| K7 | Standard: `api` spricht nur OIDC (Authorization Code mit PKCE); Ausstieg zu einem anderen Anbieter ohne Datenverlust | `architekturplan.md` 9; Prinzip „kein Lock-in“ |
| K8 | **Später ohne Umbau:** Social-Login (OIDC/OAuth), SWITCH edu-ID (OIDC), eduGAIN (SAML-Vermittlung, Metadaten der Föderation) | Otto, Runde 2 mit Nachtrag |
| K9 | Ressourcen auf dem einen Server: RAM und CPU neben `postgres`, `tiler`, `worker` | `compose.prod.yaml`; `adr/0042` §4 |
| K10 | Datenminimierung: E-Mail ja, sonst so wenig wie möglich (kein Klarname, keine IP) | `projektuebersicht.md` §6; revDSG Art. 6 [S] |
| K11 | Löschen in einem Schritt, samt Keys und Daten; Rückweg ohne Umbau | `adr/0034` §10; M6-12 T4 |
| K12 | Modulgrenzen, B8, B9 unverändert oder ausdrücklich von Otto gelockert; Prozesse bleiben ohne Zustand (mehrere Instanzen) | `architekturplan.md` 3.1; Prinzip 16 |

---

## 3. Befund [P]

Stand `main` 419f6f0.

- **`identity`** ist ein leeres Modul (`backend/earthx/identity/__init__.py`); `.importlinter` hält es ohne Importe. Ziel laut `architekturplan.md` 3.1: „Konten, API-Keys, Quotas, Audit“; 10: Tabellen `user`, `api_key`, `quota_ledger`, `audit_log` in eigenem Schema mit eigener DB-Rolle.
- **HTTP nur in `gateway`:** Der Vertrag `http-only-in-gateway` in `.importlinter` verbietet allen Modulen außer `gateway` den direkten Import eines HTTP-Clients; einzige Ausnahme ist `earthx.objectstore.client -> botocore`. Ein Login über OIDC braucht aber einen Aufruf vom Server zum IdP (Code gegen Token tauschen, Schlüssel laden). Das war schon in Runde 1 offen und ist jetzt I14.
- **Proxy** (`deploy/proxy/Caddyfile`): ein Ursprung `{$EARTHX_DOMAIN}`; Basic Auth für alles außer `/health` und `/about/crawler` (F6 = 1). Nach dem Go-Live bleibt Basic Auth nur für schreibende Anfragen unter `/processing/*` und für `/aoi/upload` (M6-12 §6.4, S9 = 1). CSP berichtend mit `form-action 'self'` und `frame-ancestors 'none'`; erzwungen erst mit M5-45 (`adr/0034` T3). Das Zugangs-Log schneidet die Query ab (Snippet `redacted`).
- **Ressourcen** (`compose.prod.yaml`): Grenzen `postgres` 28 GB, `worker` 8 GB, `tiler` 6 GB, `api` 4 GB, `harvester` 4 GB, `proxy` 512 MB; zusammen rund 50 GB der 64 GB. Läufe der Harvest-Schritte kommen zeitweise dazu.
- **E-Mail:** Die Plattform verschickt heute keine Mail. `EARTHX_CONTACT` ist eine Funktionsadresse mit Weiterleitung beim Registrar (`docs/betrieb.md` N2); einen SMTP-Zugang gibt es nicht.
- **Jobs ohne Eigentümer:** `POST /processing/processes/{id}/execution`, `GET /processing/jobs/{id}`, `DELETE`, Ergebnisse, `POST /processing/bundles`, `POST`/`GET`/`DELETE /processing/permalinks` (`api/processing_route.py`). Die Job-ID ist das einzige Recht; das Frontend hält die Liste der Jobs in `localStorage` (`frontend/src/jobShelf.ts`), Permalinks mit Löschschlüssel (`jobs/permalinks.py`: `delete_key_hash`).
- **Läufe werden geteilt:** Mehrere Jobs mit gleichem Rezept teilen einen Lauf (`jobs/submit.py`: `run_key`, `cache_key`). Wer einen Lauf ausgelöst hat, steht nirgends.
- **Grenzen heute:** `worker` mit 2 Slots (`jobs/config.py`), auf dem Server 4 CPU und 8 GB (`compose.prod.yaml`); höchstens 4 laufende Läufe und 2 je Host für alle Worker (`earthx_job_limits`, Migration 006); Laufzeit eines Laufs = Schätzung × 2, mindestens 600 s (`jobs/submit.py`); Speicher je Lauf 1,5 GB (`processing/plan.py`); Export höchstens 5 GB je Job (`access/crop_rules.py`), Bündel höchstens 25 GB (`api/processing_route.py`); Ergebnisse 7 Tage (`objectstore/results.py`). Es gibt keine Grenze je Nutzer oder je IP außer den geplanten Grenzen am Proxy (M6-12 §6.3).
- **Keys der Nutzer** (`adr/0034`, noch nicht gebaut): Cookie `__Host-earthx-keys` mit Sitzungskennung und Schlüsselteil; Datenschlüssel = HKDF(Instanzschlüssel ‖ Schlüsselteil); Freigabe je Lauf für Jobs; §10: „Login bindet die Sitzung an ein Konto (beim ersten Login übernimmt das Konto die Zeilen der Sitzung, auf Bestätigung)“.

---
## 4. Punkt 1: Eigene Konten und Identity-Provider

### 4.1 Rolle des IdP: `api` als BFF, Konten im IdP

Unabhängig von der Wahl gilt [A, P\* für das Muster]:

- Der **IdP hält die Konten**: E-Mail, Passwort-Hash, Passkeys, Bestätigung, Zurücksetzen, Sperre. Er zeigt die Seiten für Anmeldung, Registrierung und Zurücksetzen.
- **`api` ist der einzige Client** des IdP (vertraulicher Client, Authorization Code mit PKCE) und hält danach eine eigene Sitzung (§7.1). `api` sieht nie ein Passwort; es kennt vom Konto nur die Kennung `sub` des IdP.
- **Spätere Anbieter** (Social-Login, SWITCH edu-ID, eduGAIN) hängt der IdP als vorgelagerte Anbieter an („Identity Brokering“). Für `api` bleibt es ein OIDC-Anbieter mit denselben Kennungen; nichts in `api` oder im Schema `identity` ändert sich (K8).
- `architekturplan.md` 9 („OIDC-basierter Login, selbst gehosteter Identity-Provider oder verwalteter Dienst. Das Backend prüft nur signierte Tokens und bleibt zustandslos“) gilt damit so: Signierte Tokens prüft `api` **beim Login**; danach prüft es die Sitzung in Postgres. Die Prozesse bleiben ohne Zustand (K12). Programme (Python-Client, Teil 3) bekommen API-Keys am Konto, keine IdP-Tokens.

### 4.2 Optionen

| | Was läuft wo | Bemerkung |
|---|---|---|
| **A1 Keycloak selbst betrieben** | ein Dienst im Compose unter `/auth/` desselben Ursprungs; eigene Datenbank im vorhandenen Postgres | entschieden (I1 = 1) |
| A2 authentik selbst betrieben | ein Dienst (Server und Worker) unter einem Pfad; Postgres | Sperre nach Fehlversuchen nur in der Enterprise-Lizenz |
| A3 ZITADEL selbst betrieben | ein Dienst; eigener Hostname nötig | widerspricht F7 |
| A4 Ory Kratos mit Hydra | zwei Dienste und eigene Oberfläche für Login und Zustimmung | ohne Sperre, ohne Selbstlöschung; SAML nur mit Enterprise-Lizenz |
| L1 Bibliothek in `api` (fastapi-users) | Python-Paket in `identity` | Passwörter in `api`; Wartungsmodus |
| L2 SuperTokens | Java-Dienst (Core) und Python-SDK in `api` | Teile nur mit Lizenzschlüssel |
| D1 ZITADEL Cloud, Region Schweiz | Dienst des Anbieters | Vertragspartner laut DPA ZITADEL Inc. [S] |
| D2 Hanko Cloud | Dienst des Anbieters (Kiel) | AGB nur für Geschäftskunden [S] |
| D3 Cloud-IAM (Keycloak als Dienst) | Dienst des Anbieters (Frankreich) | Gratis-Stufe nur auf AWS, sonst ab rund 110 € je Monat [S] |
| D4 Auth0, Ory Network, Logto | Dienst des Anbieters | US-Firmen bzw. Sitz nicht belegt |

Ausgeschieden ohne weitere Prüfung [P\* aus Runde 1]: **Kanidm** (nur allein auf einem Hostnamen ab `/`), **Authelia** (keine Registrierung), **Pocket ID** (nur Passkeys, kein Passwort).

### 4.3 Befunde: selbst betrieben

| Kriterium | **A1 Keycloak** | A2 authentik | A3 ZITADEL | A4 Kratos (+ Hydra) |
|---|---|---|---|---|
| Lizenz | Apache-2.0 [P\*] | MIT; `authentik/enterprise/` proprietär, in Produktion nur mit Abo [P\*] | AGPL-3.0, Teile Apache-2.0/MIT [P\*] | Apache-2.0; SAML, SCIM, Organisationen, CAPTCHA nur mit Ory Enterprise License [P\*] |
| Passwort-Hashing (K5) | **Argon2** Standard seit 25.0.0 (5 Iterationen, rund 7 MB je Hash); Regeln für Länge, Zeichen, Blacklist, nicht Benutzername/E-Mail [P\* selbst] | PBKDF2 für neue Passwörter, Argon2 nur zum Prüfen importierter Hashes [P\* selbst, `settings.py`] | bcrypt, Kosten 14 [P\*] | bcrypt Standard, Argon2 wählbar; Prüfung gegen bekannte Lecks (HIBP) an [P\*] |
| Registrierung, Bestätigung, Zurücksetzen (K5) | eingebaut: Selbstregistrierung mit „Verify email“, „Forgot password“ mit 30 s Pause zwischen Mails, SMTP mit StartTLS [P\*] | über Flows und E-Mail-Stage [P\*] | Registrierung und Reset-Mail; Bestätigung bei Registrierung nicht belegt [P\*] | Bestätigung und Wiederherstellung (Link 1 h) [P\*] |
| Sperre nach Fehlversuchen (K5) | **eingebaut**, standardmäßig aus; temporär (Wartezeit wächst ab 1 min bis 15 min, Rücksetzen nach 12 h), dauerhaft oder beides; Vorgabe 30 Fehlversuche; dieselbe Meldung wie bei falschem Passwort; Zähler in der Datenbank (26.8.0) [P\* selbst] | **nur Enterprise** („Password lockout :ak-enterprise“) [P\* selbst]; frei nur eine Reputation Policy je IP oder Benutzername [P\*] | Lockout Policy, Standard aus, Entsperren nur durch den Admin [P\*] | keine; Grenzen muss der Betreiber selbst setzen [P\*] |
| Konto selbst löschen (K11) | eingebaut (Required Action „Delete Account“, Rolle `delete-account`) [P\*] | über eigenen Flow [S] | per API mit Recht `user.self.delete` [P\*] | nicht vorgesehen, nur durch den Admin [P\*] |
| Passkeys (K6, I3) | **unterstützt** seit 26.4 (Conditional UI und Modal UI), passwortloser Login; RP-ID ist die Domain des Ursprungs [P\*] | seit 2025.12 mit Autofill [P\*] | ja, an die Domain gebunden [P\*] | im Schema, standardmäßig aus [P\*] |
| Später: Social-Login (K8) | Google, Microsoft, GitHub, Facebook, LinkedIn u. a. eingebaut; ORCID über generisches OIDC [P\*] | OAuth-Sources [P\*] | Google, Microsoft, GitHub, generisches OIDC [P\*] | GitHub, Google, Microsoft, generisches OIDC [P\*] |
| Später: SAML, eduGAIN (K8) | SAML-Broker mit Import der Metadaten je IdP aus URL oder Datei; **kein Aggregat und kein Discovery-Dienst**, üblich ist ein SAML-Vermittler davor [P\* bzw. S, Foren]; Organisationen ordnen IdPs Domains zu (seit 26) [P\*] | SAML-Source je IdP, Metadaten von Hand; kein Aggregat [P\*] | generisches SAML, Metadaten als Datei oder URL [P\*] | nur Enterprise [P\*] |
| Unter einem Ursprung (K2) | ja: `http-relative-path=/auth`; nach außen nur `/realms/`, `/resources/` und `/.well-known/`, **nicht** `/admin/` und nicht der Realm `master` [P\* selbst, `reverseproxy.adoc`] | ja: `AUTHENTIK_WEB__PATH` [P\*] | **nein**: Pfad laut Forum nicht unterstützt [S], eigene Subdomain (Runde 1) | Pfad über `X-Forwarded-Prefix` nicht unterstützt (PR offen) [P\*] |
| RAM, CPU (K9) | **rund 1,25 GB** Grundbedarf mit Caches und 10 000 Sitzungen [P\* selbst, `perf_recommendations.adoc`; O, Sizing-Guide auf keycloak.org]; Heap 70 % der Grenze plus rund 300 MB; **1 vCPU je 15 Passwort-Logins pro Sekunde**, 150 % Reserve [P\* selbst] | mindestens 2 CPU, 2 GB [P\*] | rund 512 MB für den Dienst, Hash-Spitzen brauchen Kerne [P\*] | nicht belegt |
| Wartung, Updates (K1, K6) | vier Minor-Releases im Jahr [S]; Patches alle 1–3 Wochen; 26.8.2 vom 05.11.2026 mit 33 Sicherheitskorrekturen [P\*, Releases] | Quartalstakt, zwei Fassungen unterstützt [P\*] | Patches wöchentlich, v4.21.0 vom 01.12.2026 [P\*] | Sicherheitskorrekturen nur für die neueste Fassung [P\*] |
| Sicherheitsmeldungen (K6) | 2026 mindestens 19, davon 1 kritisch (19.11.2026: Kontoübernahme über „Reset Credentials“) und rund 10 hoch; drei zum SAML-Broker [P\*, Advisories Seiten 1–3] | mindestens 30 von Mai bis November 2026, mehrere kritisch, viele zur SAML-Source [P\*] | mindestens 30 von Juli bis Dezember 2026, mehrere kritisch [P\*] | 1 hoch (03/2026) [P\*] |
| Sprachen | Deutsch für Login, E-Mail und Konto-Konsole vorhanden [M, Dateien `messages_de.properties`] | nicht geprüft | nicht geprüft | Oberfläche selbst bauen |

### 4.4 Befunde: Bibliothek und Dienste

| | L1 fastapi-users | L2 SuperTokens | D1 ZITADEL Cloud | D2 Hanko Cloud | D3 Cloud-IAM |
|---|---|---|---|---|---|
| Stand | 15.0.5 vom 27.03.2026, MIT; **„This project is now in maintenance mode“**, ein Nachfolger ist angekündigt [P\*] | Core 12.5.1 (Apache-2.0, `ee/` mit eigener Lizenz), Python-SDK 0.31.4 vom 21.10.2026 [P\*] | Dienst [S] | Dienst [S] | Keycloak als Dienst [S] |
| Passwort, Bestätigung, Zurücksetzen | Routen dafür; Argon2 über `pwdlib`; **Mails und Ablauf in `api`** [P\*] | eingebaut [P\*] | eingebaut [S] | eingebaut [S] | wie A1 |
| Sperre nach Fehlversuchen | nicht gefunden [P\*, README und Doku] | nicht eingebaut, Eigenbau empfohlen [S] | Lockout Policy [S] | nicht gefunden [S] | wie A1 |
| Passkeys | nicht gefunden | seit SDK 0.30.0; MFA kostenpflichtig [P\*, S] | ja [S] | ja [S] | wie A1 |
| SAML (eduGAIN) | nein | Rezept seit SDK 0.31.0, Lizenz offen [P\*] | ja [S] | Zusatz je Verbindung [S] | wie A1 |
| Sitz, Datenschutz (K3) | eigener Server | eigener Server | Region Schweiz wählbar [S]; DPA vom 08.05.2025 mit **ZITADEL Inc.** als Vertragspartei, Unterauftrag Google Cloud [S] | Kiel; DPA vom 11.08.2026; **AGB nur für Geschäftskunden** [S] | Frankreich; Gratis-Stufe nur auf AWS [S] |
| Kosten (K4) | 0 € | Core frei; MFA rund 0,01 USD je MAU, mindestens 100 USD je Monat [S] | 100 DAU frei, Pro 100 USD je Monat [S] | 10 000 MAU frei [S] | 100 Nutzer frei, sonst rund 110–225 € je Monat [S] |
| Passkeys beim Wechsel | bleiben (unsere Domain) | bleiben | an die Domain des Anbieters gebunden, außer mit eigener Domain (Subdomain, F7) [A] | wie D1 | wie D1 |

**Rechtsfolge je Option [A, kein Rechtsrat]:** A und L halten die Konten auf dem eigenen Server; Hetzner ist schon Auftragsbearbeiter (M6-12 Z7). D fügt einen Auftragsbearbeiter für alle Konten hinzu (T3), bei D1 mit US-Vertragspartei und Bekanntgabe ins Ausland (revDSG Art. 16 [S]). Den Versanddienst für E-Mails (§7.6) brauchen alle Optionen außer D.

### 4.5 Spätere Anbieter als Stufen (I2, nicht bauen)

Zum Start nur eigene Konten (Otto, Runde 2). Die Stufen kommen je als eigene Aufgabe nach Stufe 3 der Registrierung (§5.2); jede ändert nur die Konfiguration des IdP, nicht `api` [A].

| Stufe | Was | Befund | Voraussetzung [A] |
|---|---|---|---|
| **L1 Social-Login** | Google, Microsoft, GitHub, ORCID | In Keycloak eingebaut außer ORCID [P\*]; ORCID über generisches OIDC; ORCID gibt per OIDC keine E-Mail heraus, eine Erweiterung dafür ist nur bis Keycloak 22 als verträglich genannt [P\*, README `keycloak-orcid`]. ORCID Public API nur nicht-kommerziell [S, Runde 1] | je Anbieter eine Registrierung durch Otto; bei ORCID fragt Keycloak beim ersten Login nach der E-Mail und bestätigt sie; Reihenfolge nach Bedarf der Nutzer |
| **L2 SWITCH edu-ID (OIDC)** | Schweizer Hochschulen und alle edu-ID-Konten | OIDC mit Scopes `openid` und `https://eduid.ch/scope/userinfo.read`; MFA erzwingt der Dienst über einen `acr`-Claim [S; Seiten O]. Aufnahme als „Federation Partner Basic“ für Organisationen außerhalb der SWITCH-Gemeinschaft, mit **Mehrwert für die Hochschulen**, Vertrag aus Service Description, Bedingungen und Antrag; Basic derzeit gebührenfrei, ab 2027 mit Gebühr [S] | Antwort von SWITCH, ob ein privates, nicht-gewerbliches Projekt aufgenommen wird, mit Vertrag und Preis (§13, Otto). In Keycloak ein OIDC-Anbieter |
| **L3 eduGAIN (SAML via SWITCH)** | Hochschulen weltweit | Ein Dienst kommt über genau eine Föderation in eduGAIN [S]; SWITCH bietet Interfederation für Dienste an, für Basic als kostenpflichtige Option [S; Preise unklar]. Keycloak liest kein Metadaten-Aggregat und hat keinen Discovery-Dienst; üblich ist ein SAML-Vermittler (z. B. SATOSA mit pyFF), den Keycloak als **einen** IdP sieht [S, Foren]. 2026 betrafen drei Keycloak-Advisories den SAML-Broker [P\*] | L2 und Antwort von SWITCH; dann eigener ADR-Nachtrag für den Vermittler (weiterer Dienst, Discovery, Pflichten der Föderation wie Sirtfi und Code of Conduct, nicht geprüft) |

**Verknüpfen:** Meldet sich jemand später über einen Anbieter an, dessen E-Mail schon ein Konto hat, verknüpft der IdP **nur nach Nachweis** (Anmeldung mit dem Passwort des Kontos oder Bestätigung per Mail), nie automatisch über die gleiche Adresse (Kontoübernahme, §8 T14) [A; Einstellung des „First Broker Login“ prüft der Bau]. Keycloak-Organisationen können später einer Mail-Domain der Hochschule ihren IdP zuordnen, so dass die Anmeldeseite nach der Adresse den Weg wählt („wie bei Overleaf“) [P\* Funktion, A Einsatz].

### 4.6 Passkeys (I3)

- WebAuthn Level 3 ist W3C Recommendation vom 25.08.2026; die RP-ID ist die Domain des Ursprungs oder ein registrierbarer Suffix davon [P\*, Runde 1]. Ein Passkey gilt nur für die Domain, unter der er angelegt wurde.
- Keycloak führt Passkeys seit 26.4 als unterstützt, mit passwortlosem Login und Vorschlag im Formular (Conditional UI) [P\*]. Bei A1 hängen Passkeys an `EARTHX_DOMAIN` und überleben einen Wechsel der Software, bei D an der Domain des Anbieters.
- **Entschieden (I3 = 1) [A]:** Passkeys **ab dem Start als freiwilliger Weg**: nach der Registrierung mit Passwort kann man in der Konto-Konsole einen Passkey anlegen und sich danach ohne Passwort anmelden. Kein Zwang, weil nicht jedes Gerät sie kann. Für die Rolle `operator` **Pflicht**: Passkey oder TOTP als zweiter Faktor.
- Passkey **statt** Passwort bei der Registrierung (ohne Passwort) erst später, wenn sich der freiwillige Weg bewährt hat.
- **Nachtrag M6-17a (05.12.2026, F6 = 1):** „Registrierung mit Passwort“ heißt: Das Formular fragt nur die E-Mail; das Passwort setzt man nach dem Link der Bestätigungsmail, mit derselben Richtlinie. So macht es Keycloak 26 mit `verifyEmail`; kein Konto hat ein Passwort vor bestätigter Adresse.

### 4.7 Empfehlung und Entscheidung (I1 = 1)

**A1 Keycloak** (entschieden, I1 = 1) [A]:

1. **Alles, was Otto für den Start verlangt, ist eingebaut** und belegt: Argon2, Bestätigung, Zurücksetzen, Sperre nach Fehlversuchen, Selbstlöschung, Passkeys, Deutsch. `api` fasst kein Passwort an (K5).
2. **Spätere Stufen ohne Umbau:** Social-Login eingebaut, edu-ID als OIDC-Anbieter, eduGAIN über einen Vermittler als ein SAML-Anbieter. `api` sieht immer nur Keycloak (K8).
3. **Ein Ursprung:** Betrieb unter `/auth/` ist dokumentiert, mit klarer Liste, was nach außen darf (K2).
4. **Daten auf dem eigenen Server**, kein Auftragsbearbeiter für Konten (K3); Apache-2.0 ohne Enterprise-Teile.
5. **Ressourcen passen:** Grenze 2 GB und 2 CPU [A aus P\*]; die Summe der Grenzen steigt von rund 50 auf 52 GB der 64 GB. Bei 15 Logins pro Sekunde reicht eine vCPU; so viele erwartet die Plattform nicht.

**Was A1 kostet:** ein weiterer Dienst mit hoher Dichte an Sicherheitsmeldungen. Darum, als **Pflicht für Go-Live und Betrieb** (Otto, I1 = 1; Regel in `docs/betrieb.md` §4.2):

- **Image per Digest gepinnt** in `compose.prod.yaml`, wie heute Caddy.
- **Update-Weg über Renovate oder Dependabot:** ein PR je neuer Fassung mit neuem Digest; Review und Deploy wie jeder PR. Einrichten in M6-17 PR 0 (berührt `.github/`, braucht dort Ottos Freigabe).
- **Kritische Sicherheitslücken binnen 7 Tagen gepatcht**; hohe mit dem nächsten Release. Gibt es keinen Patch, wird `/auth/` am Proxy gesperrt (§7.4). Otto abonniert die Advisories von Keycloak (M6-09 nennt den Weg).
- Nach außen nur `/auth/realms/<realm>/`, `/auth/resources/` und `/.well-known/` (Proxy); Admin-Konsole und Realm `master` nur über einen SSH-Tunnel.
- Realm-Konfiguration als Datei im Repo ohne Secrets, beim Start importiert (`kc.sh import` [P\*]); Änderungen im Review.
- Sperre nach Fehlversuchen an (temporär), Grenzen je IP am Proxy für `/auth/` (M6-12 §6.3), Mindestlänge des Passworts 12 und Blacklist häufiger Passwörter [A].
- Probebetrieb vor dem Bau von M6-17: Keycloak unter `/auth/` hinter Caddy mit Registrierung, Mail und Passkey auf einem Testserver oder lokal (§10, M6-17 PR 0).

**Zweite Wahl A2 authentik**, falls Keycloak im Probebetrieb scheitert: Die Sperre nach Fehlversuchen fehlt in der freien Fassung; sie müsste durch die Reputation Policy und die Grenze am Proxy ersetzt werden, was K5 nur teilweise erfüllt, und neue Passwörter hasht es mit PBKDF2. **Nicht empfohlen:**

- A3 ZITADEL (eigener Hostname, F7);
- A4 Kratos (keine Sperre, keine Selbstlöschung, eigene Oberfläche, SAML nur mit Enterprise-Lizenz);
- L1 und L2: Passwörter und Abläufe in `api` bzw. ein Java-Dienst mit Lizenzteilen, ohne eingebaute Sperre. L1 widerspricht „kein eigenes Passwort-Handling in `api`“.
- D1–D4: neuer Auftragsbearbeiter für alle Konten, Passkeys an fremder Domain, Kosten ab einigen hundert aktiven Nutzern bzw. AGB nicht für Privatpersonen; bei D1 US-Vertragspartei. D3 wäre der Ausweg, wenn Otto Keycloak später nicht mehr selbst betreiben will: dieselbe Software, Export und Import ohne Umbau [A].

---
## 5. Punkt 2: Registrierungspflicht

**Antwort Otto (03.12.2026): I4 = 1, I5 = 1.** Der Abschnitt gilt wie vorgeschlagen; Runde 2 passt nur die Stufen an den IdP an.

### 5.1 Was ohne Konto geht und was ein Konto braucht

| Funktion | ohne Konto | mit Konto | heute bzw. nach S9 |
|---|---|---|---|
| Katalog, Data catalogue, Suche (`/stac`, `/catalogue`, `/listed`), Ortssuche, Coverage, Seiten unter `/datasets/` | **ja**, mit Grenzen je IP (M6-12 §6.3) | ja | offen nach dem Go-Live |
| Karte: Kacheln, Darstellung, Kartenbilder und Vektorkacheln gelisteter Einträge, Vorschau eines Operators als Kachel | **ja**, Grenzen je IP | ja | offen |
| Ergebnis-Link und Permalink **lesen** | **ja** | ja | offen |
| AOI zeichnen, Ortssuche, letzte AOI | **ja** (im Browser) | ja | offen |
| AOI hochladen (`/aoi/upload`) | **nein** (I5 = 1) | ja | Basic Auth |
| Jobs: Processing, Zuschnitt und Export, Bündel (`POST`/`DELETE` unter `/processing`) | nein | **ja**, im Kontingent (§6) | Basic Auth |
| Job-Status und Ergebnisse eines Jobs (`GET /processing/jobs/{id}`) | nur über einen geteilten Ergebnis-Link | **nur der Eigentümer** | Job-ID ist das Recht |
| Permalink **anlegen** und löschen | nein | **ja** | Basic Auth |
| Keys der Nutzer (`adr/0034`) | **nein** (I7 = 1) | ja, an Konto und Gerät gebunden (§7.2) | noch nicht gebaut |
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
| 2 Konten für Otto | `accounts` | offen | **Sitzung** statt Basic Auth; Registrierung im IdP aus, Otto legt Konten in der Admin-Konsole an; `api` nimmt nur Konten aus der Liste in Ottos Konfiguration an | Otto (Rolle `operator`), auf Wunsch einzelne Testpersonen |
| 3 Konten für alle | `accounts` mit `EARTHX_SIGNUP=open` | offen | Sitzung, Kontingent Free; Registrierung im IdP an | jeder mit bestätigter E-Mail |

- **Doppelte Sperre [A]:** In Stufe 2 sind Registrierung im IdP **und** die Liste in `api` zu; ein Fehler an einer Stelle öffnet die Plattform nicht.
- **Stufe 2** kommt mit M6-17 PR 2 (§10). In demselben Release fällt die Basic Auth für die schreibenden Routen; `api` antwortet ohne Sitzung `401` mit `WWW-Authenticate` ohne Basic, damit der Browser keinen Dialog zeigt. Die Prüfung liegt dann in `api`, nicht mehr am Proxy (der Proxy kennt keine Konten).
- **Stufe 3** erst, wenn gilt: Datenschutzerklärung erweitert (T1), Nutzungsbedingungen mit Zustimmung (T4), Rechtsrat zu R1/R2 erneut (T5, T6), M6-16 gebaut (T7), Kontingente aktiv (§6.4), Sicherung mit WAL (§7.5), Versanddienst mit AV-Vertrag und SPF, DKIM, DMARC der Domain (§7.6).
- **Rückweg:** `EARTHX_ACCESS=public` und Release; der Proxy legt die Basic Auth wieder vor die schreibenden Routen (Sekunden, wie M6-12 G10), die Registrierung im IdP geht aus. Konten und Sitzungen bleiben in der Datenbank, werden aber nicht mehr angenommen.
- **Frontend:** Statt der Datei `/about/access.json` aus dem Vorschlag in M6-12 §6.4 fragt das Frontend `GET /account` (`200` mit Konto, `401` ohne, `404` wenn die Stufe keine Konten kennt). Gesperrte Knöpfe zeigen den Grund im Tooltip („Sign in to run jobs“, Wortlaut Vorschlag).
- **Jobs aus Stufe 0 und 1** (Otto über Basic Auth) haben keinen Eigentümer. Sie laufen nach 7 Tagen ab; eine Übernahme lohnt nicht [A].

---

## 6. Punkt 3: Kontingente für Free

**Antwort Otto (03.12.2026): I8 = 1 (Werte wie §6.2), I9 = 1 (schlichte Grenzen in Teil 2).**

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

- **Entschieden (I9 = 1):** Die Grenzen aus §6.2 kommen **schlicht in Teil 2** (M6-17 PR 2): Eigentümer am Job, Slot-Sekunden am Lauf, Summen per Abfrage, eine Zeile mit den Werten. Kein Ledger, keine Processing Units, keine Preise. Teil 3 ersetzt die Abfrage später durch den Ledger mit derselben Schnittstelle. Das ändert F16 nur im Schnitt, nicht im Ziel.
- **Fairness in der Queue:** Heute nimmt der Worker die ältesten Läufe zuerst. Mit „1 laufender Lauf je Konto“ kommt ein Konto nie zweimal dran, bevor ein anderes wartet; eine Rundenfolge je Konto ist damit für Teil 2 nicht nötig [A].

---

## 7. Punkt 4: Sitzung, Keys am Konto, Löschen, Rückweg, E-Mail

### 7.1 Sitzung und Konto

**Muster:** `api` ist **Backend for Frontend (BFF)**: Es führt den Login als vertraulicher Client des IdP (Authorization Code mit PKCE) und hält danach nur eine eigene Sitzung. Der Browser sieht nie ein Token des IdP. Das ist die Empfehlung der IETF-Arbeitsfassung „OAuth 2.0 for Browser-Based Applications“ für Anwendungen mit eigenem Backend [P\*]: Der BFF ist vertraulicher Client, Tokens bleiben im Backend, eine XSS-Lücke kann keine Tokens mitnehmen, nur Anfragen über die Seite stellen. Für das Cookie nennt sie `Secure` und `HttpOnly` (MUST), `SameSite=Strict`, `Path=/`, kein `Domain`, Präfix `__Host-` (SHOULD) [P\*]. Das passt zu `adr/0034` §5.2 und zum einen Ursprung: Das Cookie erreicht auch die Kacheln.

| Teil | Vorschlag [A] |
|---|---|
| Cookie | `__Host-earthx-session`: `Secure`, `HttpOnly`, `SameSite=Strict`, `Path=/`, ohne `Domain`; Inhalt 256 Bit Zufall; in Postgres nur als Hash |
| Login-Vorgang | eigenes kurzes Cookie `__Host-earthx-login` (`SameSite=Lax`, 10 min) mit `state`, `nonce` und PKCE-Verifier, weil die Rückkehr vom IdP eine Navigation ist, bei der ein `Strict`-Cookie fehlen kann |
| Fristen in `api` | 14 Tage ohne Nutzung, höchstens 30 Tage; neue Sitzungskennung bei jedem Login (gegen Session Fixation) |
| Fristen im IdP | Sitzung des IdP kurz (30 min ohne Nutzung, höchstens 10 h): Sie dient nur dem Login, danach trägt die Sitzung von `api` |
| Tokens des IdP | **werden nicht gespeichert.** `api` prüft beim Login das `id_token` (Signatur, `iss`, `aud`, `nonce`, `exp`) und verwirft es. Kein Refresh-Token, nichts zu stehlen |
| Abmelden | löscht die Sitzungszeile und beendet die Sitzung im IdP (RP-initiated Logout) [A; ob Keycloak ohne `id_token_hint` eine Bestätigung zeigt, prüft der Bau] |
| frische Anmeldung | „Konto löschen“ und Änderung der E-Mail verlangen einen Login, der höchstens 10 Minuten alt ist (`max_age`) |
| CSRF | `SameSite=Strict` und Pflicht-Kopfzeile `Content-Type: application/json` bei schreibenden Anfragen, wie `adr/0034` §5.2 |
| mehrere Instanzen | Sitzung in Postgres (Schema `identity`); Cache im Prozess höchstens 60 s wie `adr/0034` §5.3 |
| Aufruf von `api` zum IdP | Tausch des Codes, Schlüssel des IdP, Admin-API zum Löschen: ein schmaler HTTP-Client in `identity`, nur zur internen Adresse des IdP aus der Konfiguration (I14 = 1). Der IdP nennt nach außen die öffentliche Adresse als `iss`, `api` erreicht ihn intern über das Docker-Netz (Keycloak: getrennte Adresse für den Rückkanal; Einstellung prüft der Bau) [A] |

**Was wo liegt (K10):**

| Ort | Daten |
|---|---|
| IdP (Datenbank `keycloak`) | E-Mail (Pflicht, bestätigt), Passwort-Hash (Argon2), Passkeys, Zeitpunkte, Zähler der Fehlversuche. **Kein Vor- und Nachname**: Die Felder kommen aus dem Benutzerprofil des Realms heraus [A; Einstellung prüft der Bau]. Ereignisse des IdP („Save events“) bleiben aus, weil sie IP-Adressen tragen [A; Feldliste nicht geprüft] |
| `api` (Schema `identity`) | interne Kennung (Zufall), `(iss, sub)` des IdP, Erstellungszeit, letzte Anmeldung, Rolle (`user`, `operator`), Zustimmung zu den Nutzungsbedingungen mit Fassung und Zeitpunkt (T4). **Keine E-Mail, kein Name, keine IP** |
| Versanddienst | Empfängeradresse und Inhalt der Mails (Bestätigung, Zurücksetzen, Vorwarnung), so lange wie der Dienst Logs hält (§7.6) |

`api` braucht die E-Mail nicht; wer sie zeigen will (Konto-Seite), fragt den IdP oder liest sie aus dem `id_token` beim Login, ohne sie zu speichern.

**Rolle `operator`:** Otto. Gesetzt über eine Liste von Konto-Kennungen in Ottos Konfiguration (`compose.env`, nicht im Repo), nicht über die Oberfläche. Für diese Rolle verlangt der IdP einen zweiten Faktor (Passkey oder TOTP, §4.6). Der Operator hat kein Kontingent (§6.2) und später die Freigabe-Oberfläche (`adr/0033` A3); er sieht nie einen Key. Die Admin-Konsole des IdP ist ein eigener Zugang im Realm `master`, nur über SSH-Tunnel.

**Audit-Log** (`architekturplan.md` 10, `adr/0034` §10): Ereignis, Zeitpunkt, Konto-Kennung, Anbieter eines Keys, Lauf-ID; **nie** Inhalt eines Keys, keine AOI, keine IP, keine E-Mail. Ereignisse: Login, Abmelden, Konto angelegt, gelöscht, exportiert; Key gespeichert, entfernt, abgelehnt; Lauf mit Key; Aktion des Operators. Frist 90 Tage [A, M6-14 prüft].
### 7.2 Keys am Konto (`adr/0034` §10)

**Antwort Otto (03.12.2026): I6 = 1, I7 = 1.**

`adr/0034` A3 bindet einen Key an eine anonyme Sitzung: Datenschlüssel = HKDF(Instanzschlüssel ‖ Schlüsselteil aus dem Cookie `__Host-earthx-keys`). Mit Konten gibt es drei Wege:

| | Bindung | Key auf anderem Gerät | Abfluss der Datenbank (T1) | Aufwand |
|---|---|---|---|---|
| **V1 Konto und Gerät (entschieden)** | Zeile bekommt den Eigentümer; entschlüsseln nur mit **Sitzung des Eigentümers und** Gerätecookie (Schlüsselteil) | nein, dort neu eingeben | wie `adr/0034` A3: Datenbank und Instanzschlüssel reichen nicht | klein: eine Spalte, eine Prüfung mehr |
| V2 nur Konto | Schlüsselteil liegt unter dem Instanzschlüssel in der Datenbank | ja | schwächer, wie `adr/0034` A4: Datenbank und Instanzschlüssel öffnen alle Keys | klein |
| V3 Passkey | Schlüsselteil aus der PRF-Erweiterung des Passkeys | ja, mit synchronisiertem Passkey | stark | entfällt mit A1: Die Passkeys hält der IdP, `api` sieht die PRF-Ausgabe nicht |

**V1 (entschieden) [A]:** Sie hält die Eigenschaft, für die Otto `adr/0034` A3 gewählt hat (Datenbank allein nutzlos), und kostet fast nichts. Der Nachteil (neu eingeben am zweiten Gerät) ist bei einem Key je Anbieter klein. Abmelden lässt die Zeile liegen, sie ist aber ohne Sitzung des Eigentümers nicht nutzbar. Freigaben je Lauf (`adr/0034` §5.4) bleiben, wie sie sind, und tragen die Konto-Kennung.

*Nachtrag Otto (19.12.2026, Review M5-45 PR 2, §13d):* **Keys hängen am Konto, nicht am Browser.** Die Bindung ist jetzt „nur Konto“ (wie V2, aber ohne Schlüsselteil in der Datenbank): Der Datenschlüssel entsteht nur aus dem Instanzschlüssel, gebunden an Konto, Anbieter, Art und Fassung; kein Gerätecookie. Jeder Browser des Kontos sieht und nutzt denselben Key. Datenbank plus Instanzschlüssel öffnen damit alle Keys (`adr/0034` §9, T13).

**Keys nur mit Konto (I7 = 1):** Im öffentlichen Betrieb gibt es keine anonyme Key-Sitzung. Weil M5-45 nach dem Plan ohnehin nach M6-17 kommt (M6-Plan §6), gibt es nie anonyme Zeilen, und die Übernahme „beim ersten Login, auf Bestätigung“ aus `adr/0034` §10 entfällt [A]. Sie bleibt nur nötig, falls Otto M5-45 vor M6-17 baut.

**Instanzschlüssel (`adr/0034` F2: „in der Cloud aus einem KMS (M6)“):** Hetzner bietet für den dedizierten Server kein KMS an [S, Vorwissen]. Optionen:

1. **Datei** unter den Secrets des Servers (Compose `secrets:`, 0600) wie alle anderen (`adr/0042` §6.3), mit Fassungsnummer, im Notfallpaket, Rotation jährlich **(entschieden, I6 = 1)**. Wer den Server übernimmt, hat ihn; das war mit T2 in `adr/0034` schon hingenommen.
2. KMS eines zweiten Anbieters (z. B. Scaleway Key Manager [S, nicht geprüft]): ein weiterer Dienst mit Netzweg bei jedem Entschlüsseln; schützt nicht gegen einen übernommenen Server, der das KMS ja aufrufen darf.
3. OpenBao oder Vault auf dem Server: ein weiterer Dienst, der denselben Server teilt; kein Gewinn gegen T2 [A].

### 7.3 Konto löschen

„Delete account“ auf der Konto-Seite der Plattform, nach frischer Anmeldung (§7.1). `api` löscht in **einer** Transaktion bei sich und danach das Konto im IdP über dessen Admin-API (Dienstkonto mit dem einzigen Recht, Nutzer zu verwalten). Scheitert der zweite Schritt, steht die Kennung in der Löschliste, und ein Wiederholungslauf erledigt ihn [A]. Die eigene Löschfunktion der Konto-Konsole des IdP bleibt aus, damit es nur einen Weg gibt.

| Was | wie |
|---|---|
| Konto, Sitzungen | gelöscht; alle Sitzungen des Kontos enden sofort |
| Konto im IdP (E-Mail, Passwort-Hash, Passkeys) | über die Admin-API gelöscht |
| Keys und Freigaben je Lauf | gelöscht (*Nachtrag 19.12.2026, §13d:* ohne Gerätecookie; Freigaben je Lauf entfallen) |
| laufende und wartende Jobs | abgebrochen (`DELETE` wie heute) |
| Jobs, Ergebnisse, Bündel | Zeilen gelöscht; die Objekte im Speicher löscht die Aufräumrunde (`jobs/cleanup.py`), höchstens 7 Tage ohnehin |
| Permalinks des Kontos | gelöscht |
| Zähler der Kontingente | gelöscht |
| Audit-Log | Zeilen des Kontos gelöscht bis auf eine Zeile „Konto gelöscht“ mit Hash der Kennung und Zeitpunkt [A, M6-14 prüft] |
| Versanddienst | nichts zu tun; seine Logs laufen nach der Frist des Dienstes ab (§7.6). Die Datenschutzerklärung nennt sie |
| Sicherungen | Dumps liegen 30 Tage unter Object Lock (`adr/0042` §6.4) und lassen sich nicht löschen. Darum: **Löschliste** mit Hash der gelöschten Konto-Kennungen und der `sub` des IdP; jede Wiederherstellung spielt sie nach dem Restore ab, **in `api` und im IdP**. Die Datenschutzerklärung nennt die 30 Tage (T1) |

**Auskunft und Export:** `GET /account/export` liefert JSON mit Konto, E-Mail und angelegten Passkeys (Name, Datum) aus dem IdP, Jobs, Permalinks, Status der Keys (nie die Keys) und Zähler (revDSG Art. 25 [S]; DSGVO Art. 15, 20 [S], falls anwendbar). Der Passwort-Hash gehört nicht dazu [A].

**Fristen (I10, neu mit E-Mail) [A, M6-14 prüft]:**

| Was | Frist |
|---|---|
| Konto ohne bestätigte E-Mail | gelöscht nach **7 Tagen** (Aufräumrunde über die Admin-API; ob Keycloak das selbst kann, ist nicht belegt) |
| Link zur Bestätigung | **24 h** gültig |
| Link zum Zurücksetzen | **30 min** gültig, einmal nutzbar |
| Sitzung in `api` | 14 Tage ohne Nutzung, höchstens 30 (§7.1) |
| Sitzung im IdP | 30 min ohne Nutzung, höchstens 10 h (§7.1) |
| Sperre nach Fehlversuchen | temporär; Wartezeit wächst ab 1 min bis 15 min, Zähler zurück nach 12 h (Vorgaben von Keycloak [P\*]); Schwelle 10 statt 30 Fehlversuche |
| Audit-Log | 90 Tage |
| ruhendes Konto | gelöscht nach **24 Monaten** ohne Login; **Vorwarnung per Mail 30 Tage vorher** (neu mit E-Mail) |
| Logs des Versanddienstes | Frist des Dienstes, im AV-Vertrag zu prüfen (§7.6) |

### 7.4 Rückweg

| Fall | Weg |
|---|---|
| Konten abschalten (Fehler, Rechtsrat) | `EARTHX_ACCESS=public`, Release; Basic Auth wieder vor den schreibenden Routen, Registrierung im IdP aus (§5.2). Daten bleiben bis zur Entscheidung |
| Konten ganz zurücknehmen | Down-Migration löscht das Schema `identity`; der Dienst des IdP und seine Datenbank fallen weg; Jobs verlieren den Eigentümer und laufen nach 7 Tagen ab; zurück zu S9 |
| IdP fällt aus | Neue Logins scheitern; bestehende Sitzungen in `api` laufen bis zu ihrer Frist weiter, weil `api` den IdP danach nicht mehr fragt [A]. Der Herzschlag aus M6-09 bekommt den IdP dazu |
| Sicherheitslücke im IdP ohne Patch | Registrierung und Login im IdP aus (Proxy sperrt `/auth/`), bestehende Sitzungen bleiben; im Notfall `EARTHX_ACCESS=public` |
| Wechsel des IdP | Konten in `api` tragen `(iss, sub)`; der neue IdP braucht die Konten mit Passwort-Hashes. `kc.sh export` schreibt Nutzer in Dateien, bei gestopptem Server [P\*]; ob die Hashes dabei sind, sagt die Doku nicht [P\*] → vor einem Wechsel prüfen. Am einfachsten ist ein Wechsel zu Keycloak als Dienst (D3): dieselbe Software [A]. Passkeys bleiben gültig, solange die Domain bleibt |
| Versanddienst fällt aus oder wird gewechselt | Bestätigung und Zurücksetzen gehen nicht; Login mit Passwort geht weiter. Wechsel = SMTP-Zugang und DNS-Einträge (SPF, DKIM) tauschen, keine Codeänderung |
| Daten verloren (Restore) | Konten verlieren höchstens den Stand seit der Sicherung (RPO); mit WAL Minuten. Die Datenbank des IdP liegt im selben Postgres und hat dieselbe Sicherung; danach Löschliste abspielen (§7.3) |

### 7.5 WAL (`adr/0042` F9)

**Antwort Otto (03.12.2026), I11:** pgBackRest mit WAL-Archiv **vor der Öffnung** (Stufe 3), nicht schon vor Stufe 2 (dort hat nur Otto ein Konto). Die Datenbank des IdP ist im selben Cluster und damit dabei. Die Frage nach ECC-Speicher ist eine Entscheidung über die Hardware **vor der Bestellung** (Phase 0 der Go-Live-Anleitung, M6-13a) und gehört nicht in dieses ADR.

**Nachtrag M6-23 (18.12.2026):** Gebaut in M6-23 (`docs/plans/m6/m6-23-sicherung-wal.md`; `adr/0042` §6.4). Der Schalter `EARTHX_WAL_ARCHIVE` bleibt bis zum Go-Live aus; `check-secrets.sh` lehnt `EARTHX_SIGNUP=open` ohne `EARTHX_WAL_ARCHIVE=on` ab, so hängt Stufe 3 technisch an I11. Die Datenbank `keycloak` lässt sich allein zurückholen (W8 = 1: Teil-Wiederherstellung in einen Wegwerf-Container, dann Dump und Einspielen nur dieser Datenbank; mit M6-23 PR 2). Go-Live: `docs/go-live.md` P9.

### 7.6 E-Mail (I10)

**Wozu:** Bestätigung der Adresse, Zurücksetzen des Passworts, Vorwarnung vor dem Löschen ruhender Konten. Absender ist der IdP (SMTP mit StartTLS, Zugangsdaten als Secret [P\*]), nicht `api`. Menge anfangs unter 1 000 Mails je Monat [A].

**Eigener Versand vom Server scheidet aus:** Ob Hetzner Port 25 und 465 bei dedizierten Servern sperrt, ist **nicht geprüft**: Nutzerberichte nennen die Sperre für Cloud-Server, für dedizierte Server ist es nicht sicher [S; Korrektur Otto 03.12.2026; `docs.hetzner.com` nicht erreichbar]. **Die Begründung hängt nicht daran:** Zustellbarkeit über eine eigene IP (Ruf, Blocklisten, Reverse-DNS) ist ein eigener Betriebsaufwand. Also ein Relay über SMTP auf Port 587.

| Dienst | Sitz, Daten | frei | Preis | SMTP | AV-Vertrag | Beleg |
|---|---|---|---|---|---|---|
| **Scaleway Transactional Email** | Frankreich; nur Region `fr-par` [P\*]; Betrieb nur in der EU, ohne Unterauftragsbearbeiter außerhalb der EU [O] | 300 Mails je Monat [O] | 0,25 € je 1 000 darüber [O] | ja [P\*] | ja [O] | Doku als Quelltext [P\*]; Preis und Bedingungen [O] |
| Lettermint | Niederlande; Daten in der EU nach eigener Aussage [S] | 300 je Monat [S] | rund 10 € für 10 000 [S] | ja [S] | eigene DPA [S] | [S] |
| Brevo | Frankreich [S] | 300 je Tag [S] | ab rund 9 USD für 5 000 [S] | nicht belegt | Teil der Bedingungen [S] | [S] |
| Mailjet, Mailgun EU | Gruppe Sinch [S] | 200 je Tag bzw. 100 je Tag [S] | ab 9 bzw. 35 USD [S] | ja [S] | DPA mit SCC [S] | [S] |
| Amazon SES | USA; Region Zürich ohne SMTP-Endpunkt [S] | keine Gratis-Stufe mehr für neue Konten [S] | rund 0,10–0,16 USD je 1 000 [S] | ja, nicht in Zürich [S] | nicht geprüft | [S] |
| Infomaniak (Schweiz) | Schweiz | — | kein Produkt für Transaktions-Mails gefunden; nur Postfächer mit Tageslimit [S] | Postfach-SMTP | nicht geprüft | [S] |

**Entschieden (I10 = 1):** **Scaleway Transactional Email**. Die Doku belegt SMTP und die Region [P\*]; Otto hat Kontingent, Preis und Betrieb nur in der EU an der Quelle geprüft [O]. Das freie Kontingent deckt den Start; bei 10 000 Mails je Monat rund 2,43 € [A]. Ein Schweizer Dienst für Transaktions-Mails fand sich nicht. Die Logfrist des Dienstes prüft M6-14 im AV-Vertrag.

**Folgen [A]:**

- **Neuer Auftragsbearbeiter**, in M6-14 nachgetragen (§2.3 K10, §4 A15): Empfängeradresse, Inhalt der Mails, Logs; Bekanntgabe nach Frankreich (EU, Staatenliste [S]). Die Datenschutzerklärung nennt ihn (T1).
- **DNS der Domain:** SPF und DKIM für den Dienst, DMARC (M6-04/M6-05, Otto). Absender eine Funktionsadresse unter der Domain (`EARTHX_MAIL_FROM`, Variable), Antworten an `EARTHX_CONTACT`.
- **Zugang** als Secret (M6-06); der IdP verbindet sich selbst zum Relay. Das ist ein Weg nach außen, der nicht über `gateway` geht; Otto hat ihn eng begrenzt freigegeben (I13 = 1, §11).
- **Inhalt** der Mails knapp, ohne Tracking-Pixel und ohne umgeschriebene Links (bei Diensten mit „Click Tracking“ ausschalten) [A].

---
## 8. Bedrohungen (Ergänzung zu `adr/0034` §9)

Die Nummern setzen `adr/0034` §9 (T1–T12) fort; jene gelten weiter. Nicht zu verwechseln mit den Pflichten T1–T8 aus M6-12 §4.3, die dieses ADR sonst meint.

| # | Bedrohung | Maßnahme [A] |
|---|---|---|
| T13 | **Passwort erraten, Credential Stuffing** | Sperre nach Fehlversuchen im IdP (temporär, §7.3) mit derselben Meldung wie bei falschem Passwort [P\*]; Grenzen je IP am Proxy für `/auth/` (eigene Gruppe in M6-12 §6.3, Vorschlag 10 je Minute); Mindestlänge 12 und Blacklist häufiger Passwörter; Passkeys als Angebot; Rolle `operator` nur mit zweitem Faktor |
| T14 | **Übernahme über Verknüpfung** (später: gleiche E-Mail bei einem Anbieter) | nie automatisch verknüpfen; nur nach Anmeldung mit dem bestehenden Konto oder Bestätigung per Mail (§4.5) |
| T15 | **Login-CSRF, offene Weiterleitung** | `state`, `nonce`, PKCE; im IdP genau eine erlaubte Rücksprung-Adresse; Rücksprung in der App nur auf relative Pfade; `iss` und `aud` des `id_token` prüfen |
| T16 | **Kontingent-Farming, Spam-Registrierungen** (viele Mail-Adressen) | Bestätigung der E-Mail vor dem ersten Job; Grenzen je IP für Registrierung am Proxy; unbestätigte Konten nach 7 Tagen weg; Registrierung abschaltbar (Stufe 2); Läufe des Betriebs vor Free in der Queue. Ein CAPTCHA kommt erst bei Bedarf, und dann keines eines US-Anbieters (eigene Frage) |
| T17 | **Sitzungsklau über XSS** | `HttpOnly`; CSP erzwingen **spätestens vor Stufe 3**, mit M5-45 oder M6-18, was zuerst kommt; die Seiten des IdP unter `/auth/` bekommen die CSP des Proxys mit (Theme prüft der Bau gegen den Test aus M6-12 Z13). **Erfüllt** mit M6-18 PR 2 (App) und M6-34 (`/auth/`, §13a) |
| T18 | **Code oder Token im Log** | Rücksprung `/account/callback?code=…`: der Proxy schneidet die Query schon heute ab (`Caddyfile`, Snippet `redacted`) [P]; `api` loggt den Pfad ohne Query; Logs des IdP ohne Query und ohne IP; Fangwert-Test aus M6-16 deckt Code, Sitzungs-Cookie und Logs des IdP ab |
| T19 | **Diebstahl von Secrets** (Client-Secret `api`↔IdP, Dienstkonto für die Admin-API, SMTP-Zugang, Admin des IdP) | Secrets als Dateien wie `adr/0042` §6.3; Dienstkonto nur mit dem Recht, Nutzer zu verwalten; Admin-Konsole und Realm `master` nicht über den Proxy erreichbar [P\*, Keycloak-Empfehlung] |
| T20 | **Missbrauch der Mail-Funktionen** (Mail-Bombing über „Passwort vergessen“, Abfrage, ob eine Adresse ein Konto hat) | Pause zwischen Mails je Konto (Keycloak: 30 s [P\*]); Grenzen je IP am Proxy; gleiche Antwort für bekannte und unbekannte Adressen [A; Verhalten von Keycloak prüft der Bau] |
| T21 | **Lücke im IdP** (2026 eine kritische Meldung zur Kontoübernahme über „Reset Credentials“ [P\*]) | Patch bei kritisch und hoch binnen 7 Tagen (§4.7); im Notfall `/auth/` am Proxy sperren, bestehende Sitzungen bleiben (§7.4); nur die nötigen Pfade nach außen; SAML erst mit L3 und dann über einen Vermittler |
| T22 | **Gefälschte Mails im Namen der Plattform** | SPF, DKIM, DMARC der Domain (§7.6); Mails ohne Links außer dem einen zur Bestätigung bzw. zum Zurücksetzen |

---

## 9. Optionen im Überblick

| Option | Was | Betrieb | Konten bei | Passwort in `api` | Später SSO, edu-ID, eduGAIN | Empfehlung |
|---|---|---|---|---|---|---|
| **A1** | Keycloak unter `/auth/` | ein Java-Dienst, 2 GB, Patch-Takt | uns | nein | eingebaut bzw. über Vermittler | **ja** (entschieden) |
| A2 | authentik | ein Dienst (Server, Worker), 2 GB | uns | nein | Sources je IdP | zweite Wahl |
| A3 | ZITADEL selbst | eigener Hostname | uns | nein | ja | nein (F7) |
| A4 | Kratos + Hydra | zwei Dienste, eigene Oberfläche | uns | nein | SAML nur Enterprise | nein |
| L1 | fastapi-users | keiner | uns | **ja** | nur OAuth | nein |
| L2 | SuperTokens | ein Java-Dienst | uns | Abläufe im SDK | SAML-Rezept, Lizenz offen | nein |
| D1–D4 | ZITADEL Cloud, Hanko, Cloud-IAM, Auth0 u. a. | keiner | Anbieter | nein | je nach Plan | nein; D3 als späterer Ausweg |

---

## 10. Punkt 5: Folgen für M6-16 bis M6-18 und M5-44 bis M5-48

Ohne zu bauen; Stufen, PRs und Modelle wie im M6-Plan §6, ergänzt um das, was aus §4–§7 folgt. „FE“ = Frontend-Anteil.

| Aufgabe | Inhalt nach diesem ADR | hängt ab von | FE |
|---|---|---|---|
| **M6-16** Logs ohne Kennungen | wie Plan; **dazu**: Job-, Lauf-, Permalink- und Bündel-IDs im Pfad sind Rechte und gehören wie `gateway_path` pseudonymisiert (HMAC mit täglich wechselndem Schlüssel, M6-14 D2); nie Sitzungskennung, Cookie, Konto-Kennung oder E-Mail im Klartext; Logs des IdP ohne IP und Query; Fangwert-Test um Sitzungs-Cookie und Logs des IdP erweitert | — | nein |
| **M6-17 PR 0** IdP im Betrieb (neu, Stufe B) | Dienst `auth` (Keycloak) in `compose.prod.yaml`, **Image per Digest**, Grenze 2 GB und 2 CPU; **Renovate oder Dependabot** für das Image (`.github/`, mit Ottos Freigabe in dieser Aufgabe); Datenbank `keycloak` mit eigener Rolle im vorhandenen Postgres und in der Sicherung (M6-08); Proxy: `/auth/realms/<realm>/`, `/auth/resources/`, `/.well-known/` nach außen, Rest gesperrt; **eigenes Docker-Netz für Keycloak mit Liste erlaubter Ziele** in `deploy/firewall/docker-user.sh` (nur das Relay, Port 587; I13 = 1) und Prüfung in `check.sh` bzw. einem Test; Realm als Datei im Repo ohne Secrets (Registrierung aus, Bestätigung an, Sperre an, Passwortregeln, Profil ohne Namen, Fristen §7.3, Deutsch und Englisch); Secrets (Client, Dienstkonto, SMTP, Admin) in M6-06; Herzschlag (M6-09); Handbuch nach `docs/betrieb.md` §4.2; Probebetrieb mit Registrierung, Mail und Passkey | — | Theme der Anmeldeseiten (einfach, Farben und Logo) |
| **M6-17 PR 1** `identity` | Schema `identity` mit eigener Rolle; Konto, Sitzung, Audit-Log, Löschliste; Routen `/account/login`, `/account/callback`, `/account/logout`, `GET`/`DELETE /account`, `GET /account/export`; schmaler HTTP-Client zum IdP in `earthx.identity.idp_client` mit eigenem Vertrag in `.importlinter` wie beim Objektspeicher und Test, dass nur die interne Adresse des IdP geht (I14 = 1); Nachtrag `architekturplan.md` 9 und 10; Rolle `operator` aus der Konfiguration; Stufe `EARTHX_ACCESS=accounts` mit Liste; Tests mit einem Fixture-IdP (OIDC) statt Keycloak in CI; Importregel: `api → identity`, `identity` importiert nichts Fachliches. `/auth/` gehört dem IdP, `/account/` der `api` [A] | PR 0 | nein |
| **M6-17 PR 2** Jobs am Konto | Eigentümer an Job, Permalink, Bündel; `GET /processing/jobs` für das eigene Konto; Status nur für den Eigentümer; Slot-Sekunden je Lauf; Grenzen aus §6.2 als Abfrage (I9 = 1); Basic Auth für die schreibenden Routen fällt (Proxy, `access-public.caddy`); erster Job erst mit bestätigter E-Mail | PR 1 | nein |
| **M6-18** Login im Frontend | Anmelden und Registrieren (Weiterleitung zum IdP), Abmelden, Konto-Seite (E-Mail, Passkey anlegen über die Konsole des IdP, Export, Löschen mit Bestätigung), Verbrauch im Kontingent („12 of 60 min today“, Wortlaut Vorschlag), Liste der Jobs vom Server statt `localStorage`, gesperrte Knöpfe mit Grund im Tooltip; Zustimmung zu den Nutzungsbedingungen beim ersten Login (T4) | M6-17 PR 2 | **ja** |
| Stufe 3 (kein PR, Schritt Ottos) | `EARTHX_SIGNUP=open` und Registrierung im IdP an, nach T1–T7, WAL (§7.5), Versanddienst mit AV-Vertrag und DNS (§7.6) | M6-16, M6-17, M6-18, M6-14, Rechtsrat | — |
| L1–L3 (später, je eigene Aufgabe) | Social-Login, SWITCH edu-ID, eduGAIN über Vermittler (§4.5); nur Konfiguration des IdP, L3 mit ADR-Nachtrag | Stufe 3; bei L2 und L3 Antwort von SWITCH | Knöpfe auf der Anmeldeseite (Theme) |
| **M5-44** Registry, Schloss | unverändert nach `adr/0034` §10; hängt nicht am Login | Entscheidung zu `adr/0034` (gefallen) | **ja** |
| **M5-45** Ablage der Keys | nach **V1** (§7.2): Spalte Eigentümer, Prüfung „Sitzung des Eigentümers und Gerätecookie“ (*Nachtrag 19.12.2026, §13d:* ohne Gerätecookie); keine anonymen Zeilen (I7 = 1), damit keine Übernahme beim ersten Login; Instanzschlüssel als Datei (I6 = 1); Audit „Key gespeichert, entfernt, abgelehnt“; CSP erzwingen (T3); Formular nur angemeldet | M5-44, M6-17 PR 1 | **ja** |
| **M5-46** `gateway` | unverändert (`adr/0034` §10) | M5-45; Messpunkte M1–M3 | nein |
| **M5-47** Kacheln mit Key | dazu: `tiler`-Routen lesen die Sitzung (60-s-Cache), `403` mit `X-EarthX-Locked` ohne Sitzung des Eigentümers | M5-45, M5-46 | ja (Schloss, Status) |
| **M5-48** Jobs mit Key | dazu: Freigabe je Lauf mit Konto-Kennung; Audit „Lauf mit Key“; Lauf mit Key zählt ins Kontingent wie jeder andere | M5-47 | nein |
| **M6-20** Abnahme | §9.2 Punkt 2 präzisiert: Konto löschen entfernt Konto in `api` und im IdP, Sitzungen, Keys, Jobs, Permalinks; Löschliste wirkt nach einem Restore in beiden | alle | nein |

**Reihenfolge [A]:**

```mermaid
flowchart LR
  ADR[ADR 0043 Antworten] --> P0[M6-17 PR 0 IdP im Betrieb]
  P0 --> P1[M6-17 PR 1 identity]
  P1 --> P2[M6-17 PR 2 Jobs am Konto]
  P2 --> FE[M6-18 Frontend]
  K44[M5-44 Registry] --> K45[M5-45 Keys am Konto]
  P1 --> K45
  K45 --> K46[M5-46] --> K47[M5-47] --> K48[M5-48]
  M16[M6-16 Logs] --> S3[Stufe 3 offen]
  FE --> S3
  M14[M6-14 Datenschutz] --> S3
  S3 --> L1[L1 Social-Login]
  L1 -.-> L2[L2 edu-ID]
  L2 -.-> L3[L3 eduGAIN]
```

- **M5-44 kann sofort** nach diesem ADR (oder schon jetzt) laufen; es braucht keinen Login.
- **M6-17 PR 0 braucht keinen Server:** Der Probebetrieb läuft lokal mit Compose; auf dem Server kommt der Dienst mit dem nächsten Deploy. Ohne Versanddienst kann PR 0 mit einem lokalen Mail-Fänger getestet werden [A].
- **M5-45 hängt nur an M6-17 PR 1** (Konto und Sitzung), nicht an PR 2 oder M6-18; das Formular für Keys braucht aber den Anmelde-Knopf aus M6-18, also in M5-45 PR 2 (Frontend) nach M6-18 [A].
- **Frontend-Anteil insgesamt:** M6-18 (ein PR), Theme des IdP (in PR 0), M5-44, M5-45 PR 2, M5-47; dazu der Schalter der Sperre aus M6-12 §6.4, der mit M6-18 durch `GET /account` ersetzt wird. Absprache mit der A-Reihe wegen App-Rahmen und Processing-Panel (M6-Plan §7).
- **Betrieb kommt dazu** (gegenüber Runde 1): ein Dienst in `compose.prod.yaml` (M6-03), Pfade im Proxy und in der CSP (M6-04, M6-12 Z13), eine Datenbank in der Sicherung (M6-08), ein Herzschlag (M6-09), Secrets (M6-06), DNS-Einträge für Mail (M6-04/M6-05), Update-Weg im Handbuch.

---

## 11. Widersprüche zu bestehenden Regeln

Dieses ADR schlägt nur Wortlaut vor; Nachträge macht M6-17 PR 0 bzw. PR 1 nach Ottos Antworten.

| Regel | heute | Vorschlag |
|---|---|---|
| `KLAERUNGEN.md` B8, `CLAUDE.md` „Unverrückbar“ | Ausgehende Requests nur über `gateway`, einzige Ausnahme der eigene Objektspeicher | **Freigegeben (Otto, I13 = 1), Nachtrag in B8:** Der IdP darf nur zum SMTP-Relay (Port 587) und ab L1 nur zu den eingetragenen Login-Anbietern verbinden; technisch gesichert durch ein eigenes Docker-Netz und eine Liste erlaubter Ziele in `deploy/firewall/docker-user.sh` (M6-17 PR 0). `CLAUDE.md` nennt die Ausnahme nicht; ändern nur mit Ottos Freigabe (Rangfolge: `KLAERUNGEN.md` vor `CLAUDE.md`) |
| `.importlinter` `http-only-in-gateway` | HTTP-Client nur in `gateway`; Ausnahme `earthx.objectstore.client -> botocore` | **Freigegeben (Otto, I14 = 1), Nachtrag in B8:** nur `earthx.identity.idp_client`, nur zur internen Adresse von Keycloak, nie nach außen; eigener Vertrag in `.importlinter` wie beim Objektspeicher, mit Test (M6-17 PR 1) |
| `architekturplan.md` 9 | „OIDC-basierter Login (selbst gehosteter Identity-Provider oder verwalteter Dienst). Das Backend prüft nur signierte Tokens und bleibt zustandslos.“ | passt zu A1; Ergänzung: `api` als BFF, signierte Tokens beim Login, danach Sitzung in Postgres; Prozesse ohne Zustand (§4.1) |
| `architekturplan.md` 10 | Identität: `user`, `api_key`, `quota_ledger`, `audit_log` | Teil 2: Konto, Sitzung, Audit-Log, Löschliste, Grenzen; E-Mail und Passwort im IdP; `api_key` und `quota_ledger` in Teil 3 |
| `architekturplan.md` 15.3, `projektuebersicht.md` §16 | Identity-Provider offen; Registrierungspflicht offen | entschieden nach I1, I4 |
| `projektuebersicht.md` §6 | Registrierungspflicht „Entscheidung offen“ | Tabelle §5.1 |
| `adr/0034` §10 | Übernahme der Sitzungszeilen beim ersten Login, auf Bestätigung | entfällt (I7 = 1); Bindung V1 |
| `adr/0034` F2 | Instanzschlüssel „in der Cloud aus einem KMS (M6)“ | Datei unter den Secrets des Servers (I6 = 1) |
| `adr/0042` §5.5 | Wiedervorlage ECC vor dem ersten Konto | gehört zur Phase 0 der Go-Live-Anleitung (M6-13a), vor der Bestellung (Otto, I11) |
| `adr/0042` §11 | Kosten ohne Mail | plus Versanddienst, beim Start 0 € (freies Kontingent), bei 10 000 Mails rund 2,50 € je Monat [S] |
| `adr/0042` §12 (F16 = 1) | Grenzen je Nutzer in Teil 3 | einfache Grenzen je Konto in Teil 2, Ledger und Processing Units in Teil 3 (I9 = 1) |
| M6-12 §4.3 T3 | Auftragsbearbeiter laut Liste | plus Versanddienst (§7.6) |
| M6-12 §6.4 | Vorschlag `/about/access.json` | `GET /account` meldet Stufe und Anmeldung (§5.2) |
| M6-Plan §6 | M6-15 hängt von M6-14 ab; M6-17 in zwei PRs | vorgezogen (Otto, 03.12.2026); Vorbehalt M6-14 (§1); M6-17 bekommt PR 0 für den IdP |

---
## 12. Rückfragen an Otto

### 12.1 Runde 1: Antworten (Otto, 03.12.2026)

| Frage | Antwort |
|---|---|
| I4 Registrierungspflicht und Stufen | **1** (§5) |
| I5 AOI-Upload | **1**, mit Konto |
| I6 Instanzschlüssel | **1**, Datei unter den Secrets; Rotation durch die Aufräumrunde in Stapeln (Nachtrag 19.12.2026, §13d) |
| I7 Keys am Konto | **1**, Konto und Gerät (V1), keine Übernahme; seit 19.12.2026 nur Konto, ohne Gerät (§13d) |
| I8 Kontingente Free | **1**, Werte wie §6.2 |
| I9 Durchsetzung | **1**, schlichte Grenzen in Teil 2 |
| I11 WAL und ECC | WAL mit pgBackRest vor der Öffnung **ja**; ECC ist eine Hardware-Entscheidung vor der Bestellung (Phase 0, M6-13a), nicht in diesem ADR |
| I1, I2, I3, I10 | neu aufgerollt (Runde 2, unten) |
| I12 | nach Runde 2 |

### 12.2 Runde 2: Antworten (Otto, 03.12.2026)

| Frage | Antwort |
|---|---|
| I1 Eigene Konten womit | **1, Keycloak**, mit Pflicht: Image per Digest gepinnt, Update-Weg über Renovate oder Dependabot, kritische Sicherheitslücken binnen 7 Tagen gepatcht; als Regel für Go-Live und Betrieb in `docs/betrieb.md` §4.2 |
| I2 Anmeldewege | **1:** zum Start nur eigene Konten; später L1 Social-Login, L2 SWITCH edu-ID, L3 eduGAIN über SAML-Vermittler (§4.5) |
| I3 Passkeys | **1:** freiwillig ab Start, Pflicht als zweiter Faktor für `operator` (§4.6) |
| I10 E-Mail und Fristen | **1:** Scaleway Transactional Email; von Otto im M6-Chat geprüft: 300 Mails je Monat frei, danach 0,25 € je 1 000, Betrieb nur in der EU ohne Unterauftragsbearbeiter außerhalb der EU; neue Auftragsbearbeitung in M6-14 nachgetragen; Fristen wie §7.3 |
| I13 B8 für den IdP | **1**, ausdrücklich freigegeben, eng begrenzt: nur Keycloak zum SMTP-Relay (später nur zu den eingetragenen Login-Anbietern), technisch durch eine Liste erlaubter Ziele gesichert; Nachtrag in `KLAERUNGEN.md` B8 |
| I14 HTTP von `identity` | **1**, ausdrücklich freigegeben, eng begrenzt: nur `identity` zur internen Adresse von Keycloak, nie nach außen, mit Vertrag in `.importlinter` wie beim Objektspeicher; Nachtrag in `KLAERUNGEN.md` B8 |
| I12 Weiter | **1:** ADR auf „vorgeschlagen“ |
| Korrektur | Port 25: Nutzerberichte nennen die Sperre für Cloud-Server, für dedizierte Server nicht sicher; „nicht geprüft, Begründung unabhängig“ (§7.6) |
| Beleg | Keycloak-Speicher im M6-Chat geprüft: Grundbedarf 1 250 MB mit 10 000 Sitzungen (Sizing-Guide auf keycloak.org) [O] |

---

## 13. Was offen bleibt

- **SWITCH (Otto, vor L2 und L3):** Fragen, ob ein privates, nicht-gewerbliches Projekt als Dienst in edu-ID bzw. der Föderation aufgenommen wird, mit welchem Vertrag („Contractual Preparation“) und zu welchem Preis (SWITCH nennt Preise je Kundengruppe und eine Gebühr für Basic ab 2027 [S]). Bis dahin L2 und L3 nur geplant; der Start geht ohne sie.
- **Versanddienst:** Kontingent, Preis und Betrieb in der EU hat Otto geprüft [O]; offen bleiben die Logfrist und der Wortlaut des AV-Vertrags (M6-14, A15).
- **`CLAUDE.md`:** Der Satz „einzige Ausnahme ist der eigene Objektspeicher“ nennt die Ausnahmen aus I13 und I14 nicht; ändern nur mit Ottos Freigabe.
- **Probebetrieb Keycloak (M6-17 PR 0):** unter `/auth/` hinter Caddy mit Registrierung, Bestätigung, Zurücksetzen, Sperre, Passkey; Liste erlaubter Ziele (nur das Relay; wie sie bei wechselnden Adressen des Relays nachgeführt wird); Adresse für den Rückkanal; gleiche Antwort für unbekannte Adressen; Abmelden ohne `id_token_hint`; Profil ohne Namen; Löschen unbestätigter Konten; Export mit oder ohne Hashes; Theme mit der CSP.
- **M6-14:** Felder (E-Mail im IdP), Fristen (§7.3), Löschliste, Auftragsbearbeiter Versanddienst, Datenhaltung in der Schweiz (`adr/0022` F7).
- **Rechtsrat (M6-12 R1, R2, R13):** Vertreter in der EU und DSA mit Konten (T5, T6); Nutzungsbedingungen mit Zustimmung (T4).
- **Messung nach Stufe 2:** Verteilung der Slot-Sekunden je Job; Werte aus §6.2 anpassen.
- **Vor L1:** ORCID-Bedingungen der Public API im Wortlaut (`info.orcid.org` nicht erreichbar); bei Google Testmodus und Verifizierung [S, Runde 1].
- **Vor L3:** SAML-Vermittler (SATOSA oder anderer), Discovery, Pflichten der Föderation (Sirtfi, Data Protection Code of Conduct, REFEDS R&S), alles nicht geprüft.
- **Nicht belegt** und für die Empfehlung nicht tragend: Preise und DPA der Dienste D1–D4 aus Primärquellen; Supportdauer einer Keycloak-Fassung; ob Keycloak unbestätigte Konten selbst löscht.

---

## 13a. Nachtrag M6-17a (05.12.2026)

Gebaut in M6-17a (= PR 0 aus §10; Plan `docs/plans/m6/m6-17a-idp-betrieb.md`, Antworten Ottos K1–K10 vom 05.12.2026). PR 1 und PR 2 heißen jetzt **M6-17b**. Abweichungen von §10 und Präzisierungen:

- **Sprache (K1 = 1):** nur Englisch. Die Projektregel „Oberflächentexte nur Englisch“ (UI-01 §4) geht vor „Deutsch und Englisch“ in §10 (PR 0) und der Zeile „Sprachen“ in §4; der Realm hat keine Übersetzungen.
- **`/.well-known/` (K4 = 1):** offen sind nur `/auth/realms/earthx/` (mit der Discovery des Realms) und `/auth/resources/`; `/auth/.well-known/`, die Admin-Konsole und der Realm `master` antworten `404`.
- **Admin (K6 = 1):** nur über `127.0.0.1:18081` und einen SSH-Tunnel, wie Beszel. Der zweite Faktor für `operator` (I3) steht im Realm als eigener Anmelde-Ablauf (Security Key oder TOTP nach der Rolle).
- **Image (K10 = 1):** `quay.io/keycloak/keycloak`, Tag und Digest; der Digest stammt aus Ottos Pull von `quay.io` (gepinnt 05.12.2026). Update-Weg über Dependabot für Keycloak und Caddy (K9 = 2).
- **Blacklist (K7 = 1):** SecLists `10k-most-common.txt` (MIT). Befund: nur 10 Einträge haben 12 oder mehr Zeichen. F2 = 2 (Otto, 05.12.2026): Die größere, auf 12 Zeichen gefilterte Liste aus SecLists kommt mit M6-17b; Quelle, Fassung und Lizenz in dessen Plan.
- **Herzschlag (§10, PR 0):** kein eigener externer Check, solange `/auth/` hinter der Basic Auth liegt; der Wächter (M6-09) prüft den Dienst und warnt, wenn die Firewall keine Adresse des Relays erlaubt.
- **SMTP:** nicht in der Realm-Datei; Otto trägt das Relay in Phase P8 der Go-Live-Anleitung ein (`docs/go-live.md`).
- **Ausgang (I13; F4 = 1, Otto 05.12.2026):** dazu UDP und TCP 53 nur zu den Resolvern des Servers, aus der Konfiguration des Rechners, solange eine Adresse des Relays erlaubt ist (`KLAERUNGEN.md` B8, Nachtrag 05.12.2026).
- **Update von Keycloak (F5 = 1):** `release.sh` sichert vor jedem Wechsel des Images die Datenbank `keycloak` lokal (höchstens zwei Dumps, 14 Tage); der Rückweg lässt `auth` auf seinem Image. Rückweg nach einem fehlerhaften Update: Image zurück plus diesen Dump (`docs/betrieb.md` §4.2).
- **Registrierung (F6 = 1):** Passwort erst nach der Bestätigung der Adresse (§4.6, Nachtrag).
- **Adresse ändern (F8 = 1):** über die Aktion `UPDATE_EMAIL` von Keycloak, mit Bestätigung an die neue Adresse; die App verlinkt sie mit M6-17b. Ein eigenes Theme für die Konto-Konsole kommt mit M6-17b (F9 = 1).
- **Vorgabe Otto 05.12.2026:** vor `UPDATE_EMAIL` immer eine neue Anmeldung (`max_auth_age` `0` der Aktion); die Adresse wird bei Registrierung und Änderung zweimal eingegeben, verglichen im Browser durch ein Skript des Themes `earthx` (keine Erweiterung, kein Inline-Skript). Zweck des zweiten Felds ist Schutz vor Tippfehlern; die Sicherheit tragen Passwort und Bestätigungsmail. Antworten 07.12.2026 (M6-17a §7a): F13 = 1, die neue Anmeldung geht mit Passwort oder Passkey; F14 = 1, den Hinweis an die alte Adresse (in Keycloak 26.8.2 ohne Java nicht vorhanden) schickt mit M6-17b die App. Der Mailversand der App ist ein neuer ausgehender Weg und braucht vorher Ottos Freigabe in `KLAERUNGEN.md` B8; M6-17b legt ihn als Frage mit Optionen vor und baut ihn nicht ohne Freigabe.
- **CSP der Seiten unter `/auth/` (F10 = 1, zu T17):** eine eigene CSP am Proxy statt der allgemeinen, weil keycloak.v2 Inline-Skripte und -Handler hat: Hashes der festen Teile, `'unsafe-hashes'` für die festen Handler, ein überschriebenes `template.ftl` für das Skript mit Wert je Sitzung. Die Frist aus T17 bleibt: erzwungen spätestens vor Stufe 3, mit M5-45 oder M6-18, was zuerst kommt; keine Voraussetzung für Stufe 2.
- **Nachtrag M6-18 (17.12.2026, F7 = 1, Otto):** T17 ist geteilt. M6-18 PR 2 erzwingt die CSP des Proxys auf allen Seiten außer `/auth/` (`Content-Security-Policy`; einziges Inline-Stück ist der feste Stil der Datensatz-Seite, erlaubt über seinen Hash). Unter `/auth/` bleibt sie berichtend, bis die eigene CSP der Seiten von Keycloak steht: Aufgabe **M6-34**, vor M5-45 und vor Stufe 3.
- **Nachtrag M6-34 (17.12.2026, Otto F1–F8 = 1; Plan `docs/plans/m6/m6-34-csp-auth.md`, [#573](https://github.com/oscipal/earthX/pull/573)):** T17 ist erfüllt. Unter `/auth/` erzwingt der Proxy eine eigene CSP (Snippet `csp_auth`): `script-src 'self' 'unsafe-hashes'` mit acht Hashes (drei feste Skripte der Kopie von `template.ftl`, `toggleOTP`, vier feste Handler), kein `'unsafe-inline'`, `style-src 'self'`, `frame-ancestors 'none'`; sie ersetzt Keycloaks eigene CSP und ist in jeder ihrer drei Direktiven gleich oder enger. Alles mit Werten je Sitzung, Anfrage, Domain oder Datenbank steht in sechs Kopien im Theme `earthx` als `data-`Attribut, der Code in `js/earthx-csp.js`. Keycloaks Skript für den Verlauf nach einem abgeschickten Formular landet in einem HTML-Kommentar der Kopie von `template.ftl`. Die Liste aller Inline-Teile (`deploy/auth/csp/inline.tsv`) und ein Test machen jedes Update von Keycloak rot, bis sie nachgezogen sind (`docs/betrieb.md` §4.2). Die App-Seiten behalten ihre CSP.
- **Nachtrag M6-37 (22.12.2026, Otto F1 = 1, F2 = 1; Plan `docs/plans/m6/m6-37-operator-reset.md`, [#609](https://github.com/oscipal/earthX/pull/609)):** I3 gilt jetzt auch für „Forgot password?“. Keycloaks eigener Ablauf meldete einen Operator allein mit dem Postfach an; der Realm hat dafür den Ablauf `earthx reset credentials`, der für die Rolle `operator` nach dem Link der Mail mit „Access denied“ endet. Passwort und Faktor eines Operators richtet nur eine Mail aus der Admin-Konsole ein, deren Link niemanden anmeldet (`docs/betrieb.md` §4.2). Verworfen: den vorhandenen Faktor im Reset abfragen und sonst einen Key einrichten lassen (bis zum ersten Key genügte das Postfach).

## 13b. Nachtrag M6-17b PR 1 (08.12.2026)

Gebaut in M6-17b PR 1 (Plan `docs/plans/m6/m6-17b-konten-backend.md`, Antworten Ottos A1–A14 vom 08.12.2026). Abweichungen von §7 und §10 und Präzisierungen:

- **JOSE (A2 = 1):** `PyJWT[crypto]` im Lock; nur `RS256`, Schlüssel nach `kid` aus dem internen `certs`-Endpunkt, `iss`, `aud`, `azp`, `nonce`, `exp`, `iat` und `auth_time` geprüft, danach verworfen.
- **Stufen (A3 = 1 mit Einschränkung):** `EARTHX_ACCESS` kennt `locked` und `accounts`; `public` baut M6-12 Teil B und startet erst mit gesetzten Rechtstexten. Der Schalter am Proxy kommt mit PR 2.
- **Datenbank (A5 = 1):** Schema `identity` in der Datenbank der Plattform, eigene Rolle `earthx_identity`, Passwort aus S24 bei jedem Release (`deploy/identity/db.sh`).
- **Rolle `operator` (A6 = 1):** nur mit Eintrag in `EARTHX_OPERATORS` und Realm-Rolle im `id_token` (Claim `earthx_roles`).
- **Konto-Konsole (A7 = 1):** nicht verlinkt, am Proxy `404`; Passwort, Adresse und Passkeys über `kc_action` (`delete_credential:<Kennung>` für das Entfernen eines Passkeys).
- **Mail der App (A8 = 1, I15):** `identity.mailer` schickt den Hinweis an die alte Adresse nach `UPDATE_EMAIL` (Keycloak speichert dafür nur dieses Ereignis, 7 Tage) und die Vorwarnung 30 Tage vor dem Löschen ruhender Konten; ohne eigenen Zugang am Relay keine Mail und keine Löschung ruhender Konten.
- **Blacklist (A9 = 1):** `xato-net-1000000-min12.txt` aus SecLists (Sammlung von Mark Burnett, gemeinfrei), 46 146 Zeilen ab 12 Zeichen.
- **Löschliste (A12 = 1):** in `identity.deletion` als Hash der `sub`; die tägliche Runde löscht danach erneut, auch nach einer Wiederherstellung; dazu ein Schritt im Handbuch (`docs/betrieb.md` §12.4).
- **Abmelden (A13 = 1):** `api` beendet die Sitzung beim IdP über die Admin-API (`sid` aus dem `id_token`), ohne Tokens zu speichern.
- **Listen (A14 = 1):** `EARTHX_ACCOUNTS` und `EARTHX_OPERATORS` nennen die `sub` von Keycloak.
- **Fangwerte:** Tests der App mit Fangwerten für Sitzung, Konto, `sub` und E-Mail; die Logs von Keycloak prüft eine Probe auf Ottos Rechner (A11, Plan §5.1).

## 13c. Nachtrag M5-45 PR 1 (19.12.2026)

Gebaut in M5-45 PR 1 (Plan `docs/plans/m5/m5-45-keys-am-konto.md`, Antworten Ottos F1–F8 = 1 vom 19.12.2026). Präzisierungen zu §7.2 (V1), I6 und I7:

- **Ablage:** `identity.user_key`, eine Zeile je Konto und Anbieter (Eigentümer als Fremdschlüssel, I7 = 1), die Felder des Keys als ein Chiffrat (AES-256-GCM); kein Key, kein Hash eines Keys, keine IP, kein User-Agent, keine AOI.
- **Bindung V1** (*überholt durch §13d*)**:** Der Datenschlüssel entsteht mit HKDF-SHA256 aus dem Instanzschlüssel und dem Schlüsselteil des Gerätecookies `__Host-earthx-keys`, gebunden an Konto, Anbieter, Art und Fassung. Ein zweiter Browser desselben Kontos sieht den Status, kann den Key aber nicht nutzen; eine Eingabe dort ersetzt ihn (F1 = 1). Abmelden lässt Zeile und Cookie (F2 = 1); „Delete account“ löscht beide.
- **Instanzschlüssel (I6 = 1):** S29 `identity/user_keys` mit nummerierten Fassungen; leer = Keys aus, `api` startet. Rotation (*überholt durch §13d*) ohne Stapellauf: ein Key der alten Fassung wird beim nächsten Lesen neu verschlüsselt, nach 30 Tagen fällt die alte Zeile (`docs/betrieb.md` §9.3).
- **Audit:** `key_stored`, `key_removed`, `key_rejected` mit der Spalte `provider`; `key_rejected` schreibt erst die Prüfung aus M5-46.
- **Grenzen:** 5 Eingaben je Konto und Stunde, 60 über alle Konten in `api`; je IP am Proxy mit M6-12 Teil B, spätestens vor Stufe 3 (`docs/go-live.md` P9.10a).
- **CSP:** nichts Neues; erzwungen seit M6-18 PR 2 und M6-34 (§13a).

## 13d. Nachtrag Otto (19.12.2026, Review M5-45 PR 2): Keys am Konto

Entscheidung Ottos im Review von M5-45 PR 2; ersetzt die Bindung V1 aus §7.2 und §13c. Gebaut in M5-45 PR 2 (Plan `docs/plans/m5/m5-45-keys-am-konto.md` §9b).

- **Bindung:** kein Gerätecookie mehr. Der Datenschlüssel entsteht mit HKDF-SHA256 nur aus dem Instanzschlüssel (S29), mit Salz und der Bindung an Konto, Anbieter, Art und Fassung wie bisher. `__Host-earthx-keys` entfällt überall. Jeder Browser des Kontos sieht denselben Key; der Hinweis „Key stored in another browser“ entfällt. Entschlüsselt wird weiter nur für das Konto, dem die Zeile gehört (Sitzung des Eigentümers, ab M5-47 an der Kachel).
- **Folge für T1:** Die Datenbank allein bleibt nutzlos. Neu: Datenbank plus S29 oder ein übernommener Server öffnen alle Keys (`adr/0034` §9, T13). Das ist die Abwägung aus der Tabelle in §7.2 (V2), die Otto zugunsten der Nutzbarkeit trifft.
- **Frist:** Die 30 Tage ohne Nutzung entfallen. Ein Key bleibt, bis `expires_at` überschritten ist, bis der Nutzer ihn entfernt oder bis das Konto gelöscht wird; ohne Ablaufdatum unbegrenzt. Meldet die Prüfung ab M5-46 einen Key als ungültig, wird er gelöscht.
- **Rotation (I6):** Die Aufräumrunde (alle 5 Minuten, unter dem Advisory Lock der Konten) verschlüsselt alle Zeilen älterer Fassungen in Stapeln neu. Danach darf die alte Zeile aus S29; die 30 Tage Wartezeit in `docs/betrieb.md` §9.3 entfallen.
- **Schema:** unverändert (Migration 059). `last_used_at` bleibt als Zeitpunkt des Gebrauchs (bis M5-47 der des Speicherns), zählt aber für keine Frist mehr.
- **Abmelden, Löschen, Export:** Abmelden lässt den Key am Konto; „Delete account“ löscht ihn mit dem Konto; „Export my data“ nennt weiter nur den Status.

## 14. Quellen

**Im Repo (P, 03.12.2026):** wie unter „Grundlage“.

**M — in dieser Sitzung geprüft (03.12.2026):** Erreichbarkeit der Hosts mit `curl` (siehe Methode); Dateien `messages_de.properties` für Login, E-Mail und Konto-Konsole im Repo von Keycloak vorhanden (`themes/src/main/resources-community/theme/base/login/messages/`, `…/email/messages/`, `js/apps/account-ui/maven-resources-community/theme/keycloak.v3/account/messages/`).

**P\* — Quelltext auf GitHub bzw. PyPI, selbst gelesen (03.12.2026):**
- IETF OAuth WG, „OAuth 2.0 for Browser-Based Applications“ (Abschnitte BFF, Cookie Security): https://raw.githubusercontent.com/oauth-wg/oauth-browser-based-apps/main/draft-ietf-oauth-browser-based-apps.md
- W3C Web Authentication Level 3 (Status REC, 25.08.2026; RP-ID): https://raw.githubusercontent.com/w3c/webauthn/main/index.bs
- Keycloak: https://raw.githubusercontent.com/keycloak/keycloak/main/docs/guides/high-availability/partials/concepts/perf_recommendations.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/threat/brute-force.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/authentication/password-policies.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/guides/server/reverseproxy.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/guides/server/hostname.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/authentication/webauthn.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/LICENSE.txt
- authentik: https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/enterprise/enterprise-features.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/add-secure-apps/flows-stages/stages/password/index.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/authentik/root/settings.py
- Scaleway Transactional Email: https://raw.githubusercontent.com/scaleway/docs-content/main/pages/transactional-email/reference-content/tem-capabilities-and-limits.mdx
- Lizenzen (Runde 1): https://raw.githubusercontent.com/zitadel/zitadel/main/LICENSE · https://raw.githubusercontent.com/goauthentik/authentik/main/LICENSE · https://raw.githubusercontent.com/kanidm/kanidm/master/LICENSE.md · https://raw.githubusercontent.com/pocket-id/pocket-id/main/README.md

**P\* — über Hilfsagenten gelesen (03.12.2026), sinngemäß:**
- Keycloak (Stand `main`, Entwicklungsfassung 27.0.0; für 26.8 sinngemäß): https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/release_notes/topics/25_0_0.adoc · …/26_0_0.adoc · …/26_4_0.adoc · …/26_8_0.adoc (unter `docs/documentation/release_notes/topics/`) · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/users/con-user-registration.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/users/proc-enabling-user-registration.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/login-settings/forgot-password.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/realms/email.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/users/proc-allow-user-to-delete-account.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/account.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/authentication/passkeys.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/identity-broker/social-login.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/identity-broker/saml.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/organizations/intro.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/guides/server/db.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/guides/server/importExport.adoc · https://raw.githubusercontent.com/keycloak/keycloak/main/docs/documentation/server_admin/topics/realms/themes.adoc · https://github.com/keycloak/keycloak/releases · https://github.com/keycloak/keycloak/security/advisories (Seiten 1–3) · https://raw.githubusercontent.com/loculus-project/keycloak-orcid/main/README.md
- authentik: https://raw.githubusercontent.com/goauthentik/authentik/main/authentik/enterprise/LICENSE · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/customize/policies/types/reputation.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/add-secure-apps/flows-stages/stages/authenticator_webauthn/index.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/users-sources/sources/protocols/saml/index.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/install-config/configuration/configuration.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/install-config/install/docker-compose.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/website/docs/releases/2025/v2025.10.mdx · https://raw.githubusercontent.com/goauthentik/authentik/main/SECURITY.md · https://github.com/goauthentik/authentik/security/advisories
- ZITADEL: https://raw.githubusercontent.com/zitadel/zitadel/main/LICENSING.md · https://raw.githubusercontent.com/zitadel/zitadel/main/cmd/defaults.yaml · https://raw.githubusercontent.com/zitadel/zitadel/main/apps/docs/content/guides/manage/console/default-settings.mdx · https://raw.githubusercontent.com/zitadel/zitadel/main/apps/docs/content/concepts/features/passkeys.mdx · https://raw.githubusercontent.com/zitadel/zitadel/main/apps/docs/content/self-hosting/manage/custom-domain.mdx · https://raw.githubusercontent.com/zitadel/zitadel/main/apps/docs/content/guides/manage/user/self-deletion.mdx · https://github.com/zitadel/zitadel/security/advisories
- Ory: https://raw.githubusercontent.com/ory/kratos/master/LICENSE · https://raw.githubusercontent.com/ory/kratos/master/README.md · https://raw.githubusercontent.com/ory/kratos/master/embedx/config.schema.json · https://raw.githubusercontent.com/ory/docs/master/docs/kratos/concepts/security.mdx · https://raw.githubusercontent.com/ory/docs/master/docs/self-hosted/oel/index.mdx · https://raw.githubusercontent.com/ory/kratos/master/SECURITY.md · https://github.com/ory/kratos/pull/4555 · https://github.com/ory/kratos/security/advisories
- Bibliotheken: https://pypi.org/pypi/fastapi-users/json · https://raw.githubusercontent.com/fastapi-users/fastapi-users/master/README.md · https://raw.githubusercontent.com/fastapi-users/fastapi-users/master/docs/configuration/password-hash.md · https://raw.githubusercontent.com/supertokens/supertokens-core/master/README.md · https://raw.githubusercontent.com/supertokens/supertokens-core/master/ee/LICENSE.md · https://raw.githubusercontent.com/supertokens/supertokens-python/master/CHANGELOG.md · https://pypi.org/pypi/webauthn/json · https://pypi.org/pypi/Authlib/json
- Scaleway: https://raw.githubusercontent.com/scaleway/docs-content/main/pages/transactional-email/faq.mdx
- Runde 1 (GitHub-Login, CDSE-Kontingente u. a.): https://raw.githubusercontent.com/github/docs/main/content/apps/oauth-apps/building-oauth-apps/differences-between-github-apps-and-oauth-apps.md · https://raw.githubusercontent.com/eu-cdse/documentation/publish/Quotas.qmd · https://raw.githubusercontent.com/eu-cdse/documentation/publish/APIs/openEO/credit_usage.qmd

**O — von Otto im M6-Chat geprüft (03.12.2026), aus der Sitzung nicht erreichbar:** https://help.switch.ch/eduid/docs/services/openid-connect/ · https://help.switch.ch/eduid/service/ · https://help.switch.ch/eduid/service/guide/start/ · wiki.geant.org, „How to join eduGAIN as Service Provider“. Die Aussagen in §4.5 zu SWITCH stammen aus Suchtreffern zu diesen und benachbarten Seiten [S]; Otto kann sie gegen seine Lektüre halten.

**S — Suchtreffer, Wortlaut nicht geprüft (Seiten aus der Sitzung nicht erreichbar):**
- SWITCH: https://help.switch.ch/eduid/docs/services/start · https://help.switch.ch/eduid/federation/participants/partners/join/ · https://help.switch.ch/eduid/docs/gen/pricing · https://help.switch.ch/eduid/docs/services/openid-connect/scopes/ · https://help.switch.ch/eduid/docs/services/openid-connect/mfa · https://help.switch.ch/aai/interfederation · https://wiki.geant.org/x/vACLKg
- Keycloak: https://www.keycloak.org/2024/10/release-updates · https://forum.keycloak.org/t/integrating-keycloak-with-the-incommon-federation/11061
- ZITADEL: https://questions.zitadel.com/m/1315978451215192064 · https://zitadel.com/pricing · https://zitadel.com/docs/legal/data-processing-agreement · https://help.zitadel.com/where-is-zitadel-cloud-data-stored
- Dienste: https://hanko.io/pricing · https://www.hanko.io/dpa · https://www.hanko.io/terms · https://cloud-iam.com/pricing · https://www.ory.sh/pricing · https://logto.io/terms/dpa · https://auth0.com/pricing · https://supertokens.com/pricing
- Versand: https://scaleway.com/transactional-email-tem · https://lettermint.co/pricing · https://lettermint.co/dpa · https://help.brevo.com/hc/en-us/articles/208589409 · https://www.mailjet.com/plans-and-pricing/ · https://www.mailgun.com/pricing · https://docs.aws.amazon.com/general/latest/gr/ses.html · https://aws.amazon.com/about-aws/whats-new/2026/07/amazon-ses-pricing-plans/ · https://postmarkapp.com/pricing · https://www.infomaniak.com/en/support/faq/2065/outgoing-e-mail-limits
- Hetzner: https://docs.hetzner.com/de/robot/dedicated-server/faq/faq/ · https://meta.discourse.org/t/ports-blocked-hetzner-cloud-server/225146
- Runde 1: https://info.orcid.org/public-client-terms-of-service/ · https://support.google.com/cloud/answer/10311615 · https://developers.google.com/earth-engine/guides/noncommercial_tiers
- Recht: revDSG Art. 6, 16, 25 und DSGVO Art. 15, 20 wie M6-12 §8 (nicht geprüft): https://www.fedlex.admin.ch/eli/cc/2022/491/de · https://eur-lex.europa.eu/eli/reg/2016/679/oj

**Nicht geprüft (Host aus der Sitzung nicht erreichbar):** https://www.keycloak.org · https://docs.goauthentik.io · https://zitadel.com/docs · https://help.switch.ch · https://wiki.geant.org · https://www.infomaniak.com · https://www.brevo.com · https://lettermint.co · https://docs.hetzner.com · https://www.w3.org/TR/webauthn-3/
