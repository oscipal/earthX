# M6-17b — Login und Konten im Backend

**Stand:** 08.12.2026, **Fassung 2: Antworten Ottos zu A1–A14 vom 08.12.2026 (§9a), PR 1 im Bau.** Fassung 1 war der Plan mit den Fragen (§9, Git-Verlauf des PR).
**Aufgabe:** M6-17b = M6-17 PR 1 und PR 2 laut `docs/adr/0043-identitaet-und-konten.md` §10 (Nachtrag §13a). **Stufe B**, höchstens zwei Draft-PRs auf `claude/`-Branches: PR 1 (`identity`, [#542](https://github.com/oscipal/earthX/pull/542)) trägt diesen Plan, PR 2 (Jobs am Konto) folgt auf eigenem Branch nach PR 1.

**Grundlage:** `adr/0043` (§4.1, §4.6, §5.1, §5.2, §6.2–§6.4, §7.1, §7.3, §7.4, §7.6, §8 T13–T22, §10 Zeilen „M6-17 PR 1“ und „M6-17 PR 2“, §11, §13a); `KLAERUNGEN.md` B8 (Nachtrag 2026-12-03, I13 und I14; Nachtrag 2026-12-05); `architekturplan.md` 3.1, 9, 10; `docs/plans/m6/m6-17a-idp-betrieb.md` (§3, §7a F2, F8, F9, F13, F14, §8); `docs/plans/m6/m6-14-datenschutz.md` (K1–K9, D3, E5, E11); `docs/plans/m6/m6-16-logs-ohne-kennungen.md` §3.4 (Platzhalter `LATER`); `docs/plans/m6/m6-12-oeffentlicher-betrieb.md` §6.4, §7; `deploy/auth/`, `compose.prod.yaml`, `deploy/proxy/Caddyfile`, `.importlinter`, `docs/betrieb.md` §4.2, §9, §12.4, `docs/go-live.md` P7, P8; Code [P]: `backend/earthx/api/processing_route.py`, `backend/earthx/jobs/` (`submit.py`, `queue.py`, `permalinks.py`, `bundles.py`, `cleanup.py`), Migrationen `006`, `012`, `014`, `backend/tests/test_log_canaries.py`, `backend/tests/compose/test_proxy.py`.

**Grenzen:** `frontend/` bleibt unberührt (M6-18). Kein Konto, kein Server, kein kostenpflichtiger Dienst; keine reale Quelle (`adr/0002`). Keine Secrets, IPs, Hostnamen, Domain, Konto-IDs, E-Mail-Adressen oder Namen im Repo oder PR, nur Variablen. Nie Sitzungskennung, Cookie, Token, Konto-Kennung oder E-Mail im Klartext in Logs. Ausgehend aus `identity` nur zur internen Adresse von Keycloak (I14). Unter `.github/` nur Platzhalter neuer Secrets an die Liste im Schritt „Production overlay resolves“ von `.github/workflows/ci.yml` (Freigabe im Auftrag). Mailversand der App nur nach I15 (A8 = 1, Freigabe Otto 08.12.2026): nur `identity`, nur zum SMTP-Relay auf Port 587, eigener Zugang, nur feste Vorlagen.

**Belegstufen** wie `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Primärquelle als Quelltext gelesen, **S** Vorwissen oder Suchtreffer, Wortlaut nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **PR 1 `identity`:** Schema `identity` mit eigener Rolle (Konto, Sitzung, Audit-Log, Löschliste), Routen `/account/login`, `/account/callback`, `/account/logout`, `GET`/`DELETE /account`, `GET /account/export`; `api` ist BFF nach `adr/0043` §7.1 (Code-Flow mit PKCE, `id_token` beim Login geprüft und verworfen, danach nur die eigene Sitzung im Cookie `__Host-earthx-session`). Schmaler Client `earthx.identity.idp_client` nur zur internen Adresse von Keycloak, eigener Vertrag in `.importlinter`. `EARTHX_ACCESS=accounts` mit Liste zugelassener Konten, Rolle `operator` aus der Konfiguration, Aufräumrunde, Platzhalter im Fangwert-Test gefüllt, größere Blacklist, Realm-Änderungen. Tests gegen einen Fixture-IdP (OIDC) in Python, ohne Keycloak.
2. **PR 2 Jobs am Konto:** Eigentümer an Job, Lauf, Permalink, Bündel; `GET /processing/jobs` für das eigene Konto; Status nur für den Eigentümer; Slot-Sekunden je Lauf; Grenzen aus `adr/0043` §6.2 als Abfrage über eine Zeile mit den Werten (I9 = 1); unter `accounts` keine Basic Auth mehr vor den schreibenden Routen, `api` prüft die Sitzung; erster Job erst mit bestätigter E-Mail.
3. **Befunde, die Fragen auslösen:** Der Schalter `EARTHX_ACCESS` am Proxy (M6-12 Teil B) ist **nicht gebaut** (A3). `/account` als Route der `api` verlangt nach `test_proxy.py` dieselbe Route in `frontend/vite.config.ts` (A4). Für die Prüfung des `id_token` fehlt eine JOSE-Bibliothek; `cryptography` steht nur im Dev-Lock (A2). Die Vorwarnung vor dem Löschen ruhender Konten (`adr/0043` §7.3) hat wie der Hinweis an die alte Adresse (F14) **keinen Absender**: Keycloak 26.8.2 verschickt keine freie Mail (A8). Die Löschliste liegt in derselben Datenbank, die eine Wiederherstellung zurückspielt (A12). Abmelden ohne `id_token_hint` zeigt eine Rückfrage von Keycloak (Probe B10); `adr/0043` speichert keine Tokens (A13).
4. **Größe:** Beide PRs liegen deutlich über 400 Zeilen, vor allem durch Tests (§7, A1).

---

## 1. Befund [P]

- **`identity`** ist leer (`backend/earthx/identity/__init__.py`); `.importlinter` verbietet ihm jeden Import aus `earthx` (Vertrag `identity`), `jobs → identity` ist verboten (Vertrag `jobs`) und bleibt es: `jobs` bekommt die Konto-Kennung als Text von `api`, ohne `identity` zu importieren [A].
- **HTTP-Clients** nur in `gateway`; einzige Ausnahme `earthx.objectstore.client -> botocore` (`ignore_imports` im Vertrag `http-only-in-gateway`). `test_no_outbound_outside_gateway.py` prüft dasselbe über den Syntaxbaum.
- **Datenbank:** Alle Dienste verbinden als `POSTGRES_USER` (Superuser des Containers) über `PGPASSFILE`. Eigene Rollen gibt es nur für Keycloak (`deploy/auth/db.sh`, dort auch `REVOKE CONNECT ON DATABASE <plattform> FROM PUBLIC`). Migrationen laufen über `earthx.catalog.schema` aus `catalog/migrations/` (zuletzt `050`), angewandt von `catalog-load`.
- **Realm** (`deploy/auth/realm/earthx-realm.json`): Client `earthx-api` vertraulich, PKCE `S256`, eine Rücksprung-Adresse `https://${EARTHX_DOMAIN}/account/callback`, Abmelde-Rücksprung `https://${EARTHX_DOMAIN}/`; Client `earthx-admin-api` nur Dienstkonto. `verifyEmail` an: Keycloak lässt keinen Login vor bestätigter Adresse zu. `UPDATE_EMAIL` an mit `max_auth_age` `0`. Ereignisse aus. Konto-Konsole mit Standard-Theme. `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true` ist gesetzt (Rückkanal von `api` intern).
- **Netze:** `auth` ist `internal`; darin `auth`, `postgres`, `proxy`. `api` hängt nur an `default`.
- **Proxy:** Basic Auth vor allem außer `/health` und `/about/crawler`; `/auth/realms/earthx/*` und `/auth/resources/*` gehen zu Keycloak, der Rest von `/auth/` ist `404`. Die Stufen `locked`/`public`/`accounts` gibt es nicht: `access-locked.caddy`, `access-public.caddy` und die Variable `EARTHX_ACCESS` sind in M6-12 §6.4 nur geplant (Teil B, nicht gebaut).
- **`test_proxy.py`** verlangt für jede Route von `@api` dieselbe Route in `frontend/vite.config.ts` (`test_the_proxy_passes_on_the_same_paths_as_the_dev_server`); eigene Pfade des Proxys stehen in `OWN_PATHS` (heute nur `/health`) bzw. als `handle /auth/*`.
- **Jobs** (`processing_route.py`): Die Job-ID (128 Bit) ist das einzige Recht. `GET /processing/jobs/{id}/results/{name}` antwortet `303` mit einer für 15 min signierten URL (der „Ergebnis-Link“). Läufe werden geteilt (`run_key`, `cache_key`); `earthx_run` hat `started_at`, `finished_at` je Lauf, nicht je Versuch. Grenzen nur global (`earthx_job_limits`: 4 Läufe, 2 je Host).
- **Fangwert-Test** (`backend/tests/test_log_canaries.py`): `LATER = {"session cookie", "account id", "email", "keycloak log"}` mit „M6-17b“.
- **Blacklist:** SecLists `10k-most-common.txt` (Tag `2026.2`, Commit `145f1f45…`), nur 10 Einträge mit 12 oder mehr Zeichen (M6-17a F2).
- **JOSE:** Kein Paket für JWT/JWS in `requirements.txt`; `cryptography` 50.0.2 steht nur in `requirements-dev.lock` (über ein Werkzeug der Entwicklung) [P].
- **Secrets:** S21 `auth/client_secret`, S22 `auth/service_secret` sind in `docs/betrieb.md` §9.1 vergeben, leer, ab M6-17b für `api`; S23 hat M6-16 vergeben.

---

## 2. Schnitt

| PR | Branch | Inhalt | hängt ab von |
|---|---|---|---|
| **PR 1** `identity` | `claude/amazing-darwin-jl1yeu` (dieser) | dieser Plan; §3 | M6-17a (gemergt) |
| **PR 2** Jobs am Konto | neuer `claude/…`-Branch von `main` nach dem Merge von PR 1 | §4 | PR 1 |

PR 1 ändert am Verhalten der Plattform nichts, solange `EARTHX_ACCESS` nicht `accounts` ist: `/account` antwortet `404`, alle Processing-Routen bleiben wie heute. PR 2 schaltet unter `accounts` die Prüfung der Sitzung an den schreibenden Routen ein. Live geht beides erst mit Ottos Schritten in §6.

---

## 3. PR 1 — `identity`

### 3.1 Dateien

| Teil | Dateien |
|---|---|
| Modul | `backend/earthx/identity/`: `config.py` (Einstellungen, Listen, Stufe), `store.py` (SQL auf Schema `identity`, eigene Verbindung), `sessions.py` (Kennung, Hash, Fristen, Cache ≤ 60 s), `oidc.py` (Login-Vorgang: `state`, `nonce`, PKCE, Prüfung des `id_token`), `idp_client.py` (HTTP zur internen Adresse), `admin.py` (Admin-API: Nutzer lesen, Credentials, Ereignisse, löschen, Sitzung beenden), `mailer.py` (I15, §3.12), `audit.py` |
| Routen | `backend/earthx/api/account_route.py` (`/account/…`), `backend/earthx/api/account_sweep.py` (Aufräumrunde und Löschweg, setzt `identity` und `jobs` zusammen), Einbindung in `api/main.py` |
| Migration | `backend/earthx/catalog/migrations/051_identity.sql` (+ `down/`), README-Zeile |
| Importregeln | `.importlinter` (Vertrag `identity` bleibt; neuer Vertrag `http-in-identity-only-in-idp-client`, `ignore_imports` `earthx.identity.idp_client -> httpx`); `backend/tests/test_module_boundaries.py` |
| Abhängigkeit | `backend/requirements.txt`, Locks (A2) |
| Betrieb | `compose.prod.yaml` (`api` ins Netz `auth`, Secrets S21, S22, S24 und S25, Variablen); `docker-compose.yml` unverändert (auf dem Laptop ohne Keycloak, also `locked`; die Rolle legt Migration 051 an); `deploy/identity/db.sh` (Passwort der Rolle, aus `release.sh` wie `deploy/auth/db.sh`, A5); `deploy/release.sh`; `deploy/check-secrets.sh`; `.env.prod.example`; `deploy/proxy/Caddyfile` und `check.sh` (Route `/account`, A4; Konto-Konsole `404`, A7) |
| Realm | `deploy/auth/realm/earthx-realm.json` und `kcadm`-Schritt im Handbuch (K5): Mapper für die Rolle (A6), Ereignis `UPDATE_EMAIL` 7 Tage (A8), `view-events` für das Dienstkonto; Blacklist nach A9 |
| CI | `.github/workflows/ci.yml`: Platzhalter `auth/client_secret`, `auth/service_secret`, `identity/db_password`, `identity/smtp_password` an die Liste des Schritts „Production overlay resolves“ |
| Tests | §5 |
| Dokumente | `architekturplan.md` 9, 10 (Nachträge); `docs/betrieb.md` §4.2, §9.1–§9.3, §12.4; `docs/go-live.md` P8 (neue Zeilen); `adr/0043` §13a (Nachtrag M6-17b); M6-Plan Zeile M6-17b; `KLAERUNGEN.md` B8 (I15) und `CLAUDE.md` „Unverrückbar“ (Auftrag Otto, A8); `docs/ENTSCHEIDUNGSLOG.md` |

### 3.2 Datenmodell (Schema `identity`, Migration 051)

Keine E-Mail, kein Name, keine IP (`adr/0043` §7.1, M6-14 K1).

| Tabelle | Spalten | Anmerkung |
|---|---|---|
| `identity.account` | `account_id text PK` (`secrets.token_urlsafe(16)`), `issuer text`, `subject text`, `UNIQUE (issuer, subject)`, `role text CHECK (role IN ('user','operator'))`, `email_verified boolean`, `state text CHECK (state IN ('active','deleting'))`, `created_at`, `last_login_at`, `warned_at timestamptz NULL` | `role` und `email_verified` je Login neu gesetzt; `warned_at` für die Vorwarnung (A8) |
| `identity.session` | `session_hash bytea PK` (SHA-256 der 256-Bit-Kennung), `account_id → account ON DELETE CASCADE`, `created_at`, `last_seen_at`, `expires_at` (höchstens 30 Tage), `auth_time` (aus dem `id_token`), `idp_session text NULL` (A13) | Frist 14 Tage ohne Nutzung; `last_seen_at` höchstens alle 5 min geschrieben |
| `identity.login` | `login_hash bytea PK`, `nonce`, `verifier`, `return_to`, `retried boolean`, `expires_at` (10 min) | Alternative zum Cookie-Inhalt: im Cookie `__Host-earthx-login` steht nur eine Kennung, `state`/`nonce`/Verifier liegen hier [A]; so trägt der Browser nichts, was den Tausch des Codes erlaubt |
| `identity.audit` | `audit_id bigint identity`, `at`, `account_id text NULL`, `event text CHECK (…)`, `provider text NULL`, `run_id bigint NULL` | Ereignisse nach `adr/0043` §7.1; Frist 90 Tage; kein Inhalt, keine AOI |
| `identity.deletion` | `account_hash bytea`, `subject_hash bytea`, `deleted_at`, `idp_subject_pending text NULL` | Löschliste (§7.3): Hash der Kennung und der `sub`; die `sub` im Klartext nur, bis die Löschung im IdP gelungen ist |

**Rolle (A5):** `earthx_identity`, `NOLOGIN` in der Migration angelegt (idempotent), `USAGE` und Tabellenrechte nur auf `identity`; kein Recht auf `public` oder `pgstac`. `LOGIN` und Passwort setzt `deploy/identity/db.sh` aus S24 bei jedem Release (wie `deploy/auth/db.sh`, weil eine Wiederherstellung Rollen ohne Passwort zurückbringt). **Grenze der Trennung [A]:** Sie schützt die Plattform vor `identity` (eine Lücke dort erreicht keine anderen Tabellen), nicht `identity` vor dem Rest von `api`: Der verbindet weiter als Superuser. Das zu ändern wäre eine eigene Aufgabe über alle Dienste.

### 3.3 Routen

Alle unter `/account`; ohne `EARTHX_ACCESS=accounts` antwortet jede `404` (`adr/0043` §5.2). Antworten mit `Cache-Control: no-store`. Schreibende Anfragen verlangen `Content-Type: application/json` (CSRF, `adr/0043` §7.1).

| Route | Verhalten |
|---|---|
| `GET /account/login?return_to=<relativer Pfad>` | legt den Login-Vorgang an, setzt `__Host-earthx-login` (`Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/` (Pflicht für `__Host-`), 10 min) und leitet mit `302` zur Anmeldeseite (`response_type=code`, `scope=openid`, `state`, `nonce`, `code_challenge` S256). `return_to` nur relative Pfade ohne `//` und ohne `\` (T15). Mit `?fresh=1`: `max_age=0` und `prompt=login` für die frische Anmeldung vor dem Löschen |
| `GET /account/callback` | prüft Cookie und `state`, tauscht den Code über `idp_client` (Client-Secret S21), prüft das `id_token` (Signatur über die Schlüssel des Realms, `iss` = öffentliche Adresse des Realms, `aud` = `earthx-api`, `azp`, `nonce`, `exp`, `iat`, `auth_time`), verwirft es; legt das Konto beim ersten Login an, neue Sitzungskennung bei jedem Login (Session Fixation), Audit `login`; `302` auf `return_to`. **Rücksprung mit Fehler:** `error=temporarily_unavailable` mit `error_description=authentication_expired` startet die Anmeldung einmal neu (Vorgang mit `retried`), ein zweiter solcher Rücksprung zeigt eine Fehlerseite statt einer Schleife (M6-17a §8). Jeder andere Fehler: Fehlerseite ohne Wert aus der Query |
| `POST /account/logout` | löscht die Sitzungszeile, das Cookie und beendet die Sitzung im IdP (A13); Audit `logout`; `204` |
| `GET /account` | `200` mit Rolle, E-Mail und Bestätigung (beim IdP gelesen, nie gespeichert), Anlage, letzte Anmeldung, Stufe, Passkeys (Name, Datum) über die Admin-API, Links für „Change email“ (`kc_action=UPDATE_EMAIL`, F8), „Change password“ (`kc_action=UPDATE_PASSWORD`), „Add passkey“ (`kc_action=webauthn-register-passwordless`) und je Passkey „Remove“ (`kc_action=delete_credential:<Kennung>`, A7); kein Link zur Konto-Konsole; `401` ohne Sitzung (`WWW-Authenticate: Session`, nie `Basic`); `404` ohne Stufe `accounts` |
| `DELETE /account` | nur mit einer Anmeldung, die höchstens 10 min alt ist (`auth_time`), sonst `401` mit `"reauth": "/account/login?fresh=1"`; Löschweg §3.6; `204`, Cookie gelöscht |
| `GET /account/export` | JSON nach `adr/0043` §7.3: Konto, E-Mail und Passkeys (Name, Datum) aus dem IdP, Audit-Zeilen des Kontos; mit PR 2 Jobs, Permalinks, Bündel, Zähler. Kein Passwort-Hash, keine Credential-Daten. Audit `exported`. `Content-Disposition: attachment` |

**Links mit `kc_action`:** Der Link geht über `/account/login?action=<name>` (gleicher Code-Flow mit `kc_action`), damit der Rücksprung wieder beim Callback landet. Die frische Anmeldung vor `UPDATE_EMAIL` erzwingt der Realm (`max_auth_age` `0`, F13 = 1). Das erste Feld der Seite „E-Mail ändern“ ist leer und heißt „New email“ (gebaut in M6-17a nach Probe 5, Theme-Skript; M6-17b ändert daran nichts und prüft es mit der Probe aus A11).

### 3.4 `idp_client` und Vertrag (I14)

- Einzige Datei mit `import httpx` in `identity`. Basis ist `EARTHX_IDP_INTERNAL_URL` (Vorgabe `http://auth:8080/auth`); die Funktionen nehmen **Pfade**, nie URLs: Token (`/realms/earthx/protocol/openid-connect/token`), Schlüssel (`…/certs`), Admin (`/admin/realms/earthx/…`). Kein Lesen der Discovery für den Rückkanal: Eine Adresse aus einer Antwort wird nie aufgerufen [A, gegen SSRF].
- Keine Weiterleitungen (`follow_redirects=False`), Zeitgrenzen (2 s verbinden, 5 s gesamt), Antwort höchstens 1 MB, nur `http` zu genau diesem Host und Port; jede andere Basis ist ein Fehler beim Start. Kein Proxy aus der Umgebung (`trust_env=False`).
- Logzeilen nur mit Pfad-Art (`token`, `certs`, `admin-user`), Status und Dauer; nie Query, Body, Kopfzeilen, `sub` oder E-Mail.
- **Vertrag:** neuer Vertrag `identity-http-only-to-idp` (forbidden, Quelle `earthx.identity`, verboten `httpx`, `requests`, `urllib`, `aiohttp`, … wie `http-only-in-gateway`) mit `ignore_imports = earthx.identity.idp_client -> httpx`; dieselbe Zeile in `ignore_imports` von `http-only-in-gateway`. `test_module_boundaries.py` prüft: genau diese zwei Ausnahmen, keine zweite Datei in `identity` mit HTTP; `test_no_outbound_outside_gateway.py` lässt nur diese Datei zu.
- **Importregel:** `api → identity` (erlaubt, `api` darf alles); `identity` importiert nichts aus `earthx` (Vertrag `identity` unverändert), auch nicht `earthx.logging` (eigener Logger nach Namen) [A].

### 3.5 Konfiguration

| Variable | Wert | Herkunft |
|---|---|---|
| `EARTHX_ACCESS` | `locked` (Vorgabe) oder `accounts`; `public` kommt mit M6-12 Teil B | `compose.env`; dieselbe Variable wie M6-12 (A3) |
| `EARTHX_SIGNUP` | leer oder `open` (Stufe 3) | `compose.env`; `open` erst nach den Bedingungen von `adr/0043` §5.2 (Schritt Ottos) |
| `EARTHX_ACCOUNTS` | Liste von `sub` des IdP, Komma | `compose.env`, nicht im Repo; ohne `EARTHX_SIGNUP=open` nimmt `api` nur diese Konten an (doppelte Sperre, §5.2) |
| `EARTHX_OPERATORS` | Liste von `sub` | `compose.env`; Rolle `operator` nach A6 |
| `EARTHX_IDP_INTERNAL_URL` | `http://auth:8080/auth` | fest in `compose.prod.yaml` |
| `EARTHX_IDP_PUBLIC_URL` | `https://${EARTHX_DOMAIN}/auth` | aus `EARTHX_DOMAIN` |
| `EARTHX_SMTP_HOST`, `EARTHX_MAIL_FROM` | dieselben Werte wie für Keycloak (M6-17a) | `compose.env` |
| `EARTHX_IDENTITY_SMTP_USER` | eigener Zugang beim Versanddienst (I15) | `compose.env` |
| Secrets | S21 `auth/client_secret`, S22 `auth/service_secret`, neu S24 `identity/db_password` (A5), neu S25 `identity/smtp_password` (A8) | Dateien unter `EARTHX_SECRETS_DIR`, nur in `api` |

Die Listen nennen `sub` statt der internen Kennung, weil Otto ein Konto vor dem ersten Login in der Admin-Konsole anlegt und dort nur die `sub` sieht (Stufe 2). `check-secrets.sh` prüft Form (UUID), nicht Werte. Die Listen gelten bei jedem Lesen einer Sitzung, nicht nur beim Login: Wer aus `EARTHX_ACCOUNTS` fällt, hat nach dem Neustart von `api` keine Sitzung mehr, wer aus `EARTHX_OPERATORS` fällt, ist wieder `user` (höchstens 60 s Cache).

### 3.6 Löschen und Löschliste (`adr/0043` §7.3)

`identity` und die Tabellen von `jobs` liegen unter zwei Rollen; „eine Transaktion“ aus §7.3 geht damit nicht. Stattdessen in dieser Reihenfolge, jeder Schritt wiederholbar [A]:

1. `identity`: Konto auf `deleting`, alle Sitzungen gelöscht (keine neue Anfrage mehr mit diesem Konto).
2. `jobs` (ab PR 2): laufende und wartende Jobs abbrechen, Jobs, Permalinks, Bündel, Zähler des Kontos löschen; Objekte räumt `jobs/cleanup.py` wie heute.
3. `identity` in einer Transaktion: Audit-Zeilen des Kontos gelöscht bis auf `account deleted` mit Hash, Konto gelöscht, Zeile in `identity.deletion` mit `idp_subject_pending`.
4. IdP über die Admin-API (`DELETE /admin/realms/earthx/users/{sub}`, Dienstkonto S22 mit `manage-users`); danach `idp_subject_pending` leer.

Scheitert ein Schritt, nimmt die Aufräumrunde (§3.7) Konten in `deleting` und offene `idp_subject_pending` wieder auf. Die eigene Löschfunktion der Konto-Konsole bleibt aus (`delete_account` aus, M6-17a). **Löschliste nach einer Wiederherstellung:** Die Runde gleicht jeden Tag ab: Konten in `api` und Nutzer im IdP, deren Hash in `identity.deletion` steht, werden gelöscht. Wo die Liste liegt: A12.

### 3.7 Aufräumrunde (offener Punkt M6-17a §8)

Einmal am Tag in `api` (Hintergrundaufgabe im Lebenszyklus, nur eine Instanz zugleich über `pg_try_advisory_lock`, wie der stündliche Aufräumer im `worker`) [A]:

| Was | Regel | Quelle |
|---|---|---|
| unbestätigte Konten im IdP | `emailVerified = false` und älter als 7 Tage → im IdP gelöscht (Admin-API, Liste seitenweise) | `adr/0043` §7.3, I10 |
| ruhende Konten | letzte Anmeldung (in `api`, sonst Anlage im IdP) vor mehr als 24 Monaten weniger 30 Tagen → Vorwarnung per Mail (§3.12), `warned_at`; nach 24 Monaten und mindestens 30 Tagen seit `warned_at` → Löschweg §3.6. Ohne gelungene Vorwarnung keine Löschung | §7.3 |
| Sitzungen, Login-Vorgänge | abgelaufene gelöscht | §7.1 |
| Audit | älter als 90 Tage gelöscht | §7.1 |
| Löschliste | offene Schritte §3.6 wiederholt, Abgleich nach Wiederherstellung | §7.3 |
| Hinweis an die alte Adresse | Ereignisse `UPDATE_EMAIL` seit der letzten Runde über die Admin-API, je Ereignis eine Mail an `previous_email`; alle 5 min, Kennung des Ereignisses in `identity.notified` gegen doppelte Mails | F14, §3.12 |

Logzeile der Runde nur mit Zahlen. Ein Fehler beim IdP bricht die Runde nicht ab, sondern zählt.

### 3.8 Stufe `accounts` in PR 1

- `api` liest `EARTHX_ACCESS`; nur bei `accounts` sind `/account/*` und die Runde aktiv.
- Login eines Kontos außerhalb von `EARTHX_ACCOUNTS` (ohne `EARTHX_SIGNUP=open`): keine Zeile, keine Sitzung, Fehlerseite „This account is not enabled“; Audit nur als Zähler ohne Kennung [A].
- `email_verified = false` im `id_token` (sollte mit `verifyEmail` nicht vorkommen): Konto wird angelegt, Sitzung ja, Jobs nein (PR 2).
- Was der Proxy unter `accounts` tut: A3.

### 3.9 Logs und Fangwerte (M6-16 Platzhalter)

`LATER` in `test_log_canaries.py` wird durch Fälle ersetzt; jeder Fangwert enthält `fangwert`:

| Fall | Weg | darf nicht ins Log |
|---|---|---|
| Sitzungs-Cookie | Login gegen den Fixture-IdP, dann `GET /account`, `DELETE /account`, `POST /account/logout` mit Cookie; dazu ein gefälschtes Cookie | Wert des Cookies, Hash als Hex, Login-Cookie, `code`, `state` |
| Konto-Kennung | Konto mit festem `account_id` und `sub` als Fangwert | `account_id`, `sub`, ihre Hashes |
| E-Mail | Fixture-IdP liefert `fangwert@example.invalid` im `id_token` und über die Admin-API, auch in Fehlerantworten | Adresse, lokaler Teil |
| Logs von Keycloak | Probe §5.1 (A11), Fangwert-Adressen und falsches Passwort | Adresse, Passwort, `code`, Cookies |

Dazu: Pfad `/account/callback?code=…&state=…` im Access-Log ohne Query (Snippet `redacted`, schon heute) und in der Logzeile von `api` (Pfad ohne Query, `logging.py`); Regel in `deploy/proxy/log-paths.txt`, falls nötig.

### 3.10 Realm und Theme

Nach K5 (M6-17a): Datei und `kcadm`-Schritt im selben PR, im Handbuch §4.2.

- **Rolle `operator` im Token** (A6): Mapper „realm roles“ nur für `earthx-api`, Claim im `id_token`.
- **Ereignis `UPDATE_EMAIL`** (A8 = 1): `eventsEnabled: true`, `enabledEventTypes: ["UPDATE_EMAIL"]`, `eventsExpiration` 7 Tage, Listener weiter leer; Ereignisse tragen laut Keycloak die IP des Absenders, hier die des Proxys (Caddy entfernt `X-Forwarded-For` für `/auth/`, M6-17a §3.3) [P\*, A]. Die Details eines Ereignisses enthalten laut Probe vom 08.12.2026 außer `previous_email` und `updated_email` auch `previous_username`, `updated_username`, `token_id`, `code_id`, `redirect_uri` und weitere Angaben des Ablaufs [M]. `identity` liest davon nur `previous_email` und `updated_email` (`identity/admin.py`, `email_changes`; `updated_email` nur zum Vergleich im Speicher) und vom Ereignis selbst `id`, `userId` und `time`, nur als Schlüssel gegen doppelte Mails, gespeichert als SHA-256 in `identity.notice`. Nichts davon kommt in ein Log oder eine Tabelle im Klartext. Das ganze Ereignis samt Details löscht Keycloak nach `eventsExpiration` (7 Tage) selbst; Admin-Ereignisse sind aus.
- **Konto-Konsole** (A7): bleibt im Realm, wird nicht verlinkt; der Proxy antwortet für `/auth/realms/earthx/account/*` mit `404`.
- **Blacklist** (A9): `xato-net-1000000-min12.txt`.
- **Dienstkonto** `earthx-admin-api`: `manage-users`, `view-users`, `view-events`; nichts sonst.

### 3.12 Mails der App (I15, A8 = 1)

- `earthx.identity.mailer` ist die einzige Stelle mit `smtplib` (Vertrag in `.importlinter`, `smtplib` in den Verbotslisten aller anderen Module). Ziel nur `EARTHX_SMTP_HOST`, Port fest `587`, `STARTTLS` Pflicht (ohne Angebot des Servers kein Versand), Prüfung des Zertifikats mit dem Standard-Kontext, Zeitgrenze 10 s; Anmeldung mit `EARTHX_IDENTITY_SMTP_USER` und S25.
- **Nur zwei feste Vorlagen**, Text im Code, kein Feld aus einer Anfrage: `email_changed` (an die alte Adresse: Adresse geändert, wenn nicht du, melde dich unter der Adresse des Betreibers) und `dormant_warning` (Konto wird in 30 Tagen gelöscht, Anmelden verhindert es). Einzige Variable ist die Adresse der Plattform aus `EARTHX_DOMAIN`. Empfänger ist die Adresse aus der Admin-API, nie aus einer Anfrage an `api`.
- Logzeilen nur mit Vorlage, Ergebnis und Dauer; nie Adresse oder Text.
- Test: Der Mailer öffnet genau eine Verbindung zu `(EARTHX_SMTP_HOST, 587)`; ein anderer Port, ein Host aus der Umgebung eines Proxys, ein Server ohne `STARTTLS` und eine Vorlage außerhalb der zwei sind Fehler; kein anderes Modul importiert `smtplib`.

### 3.11 Nachträge in PR 1

| Dokument | Nachtrag |
|---|---|
| `architekturplan.md` 9 | `api` als BFF: signierte Tokens beim Login, danach Sitzung in Postgres; Prozesse ohne Zustand; `idp_client` als einzige HTTP-Stelle in `identity` |
| `architekturplan.md` 10 | Tabellen von §3.2 mit Rolle `earthx_identity`; Grenzen je Konto in `jobs` (PR 2) |
| `adr/0043` §13a | Nachtrag M6-17b: Abweichungen aus den Antworten (§9) |
| M6-Plan, Zeile M6-17b | Stand und PR-Nummern |
| `docs/betrieb.md` | §4.2 (Realm-Schritte, Konten zulassen, Operator), §9.1–§9.3 (S21, S22, S24, S25), §12.4 (nach jeder Wiederherstellung: Löschanfragen seit der letzten Sicherung prüfen und erneut ausführen, A12) |
| `KLAERUNGEN.md` B8, `CLAUDE.md` | Nachtrag I15 (A8) |
| `docs/go-live.md` | P8.10 ff. (§6) |
| `docs/ENTSCHEIDUNGSLOG.md` | Plan; Antworten A1–A14 |

---

## 4. PR 2 — Jobs am Konto

### 4.1 Datenmodell (Migration 052, Schema `public`, Tabellen von `jobs`)

| Tabelle | Änderung |
|---|---|
| `earthx_job` | `owner text NULL` (interne Konto-Kennung; `NULL` = Job aus Stufe 0/1), Index |
| `earthx_run` | `owner text NULL` (Konto des Jobs, der den Lauf angelegt hat), `slot_seconds integer NOT NULL DEFAULT 0` (Wanduhr aller Versuche, beim Ende jedes Versuchs addiert) |
| `earthx_permalink`, `earthx_bundle` | `owner text NULL`, Index |
| neu `earthx_account_limits` | eine Zeile wie `earthx_job_limits`: `running` 1, `waiting` 3, `daily_slot_seconds` 3600, `window_slot_seconds` 36000, `window_days` 30, `result_bytes` 10 GB, `egress_bytes` 50 GB, `permalinks` 50 (`adr/0043` §6.2, I8 = 1); Werte nur per SQL, nicht im Code (§6.3) |
| neu `earthx_egress` | `owner`, `at`, `bytes`; eine Zeile je ausgestelltem Ergebnis-Link; Frist 30 Tage (Aufräumer) |

Kein Fremdschlüssel nach `identity` (anderes Schema, andere Rolle, `jobs` kennt `identity` nicht).

### 4.2 Verhalten unter `accounts`

| Route | Regel |
|---|---|
| `POST /processing/processes/{id}/execution`, `…/estimate` | Sitzung nötig (`401` ohne); `403` ohne bestätigte E-Mail („Confirm your email address to run jobs“); Grenzen vor dem Start (§4.3), `429` mit Grund und Zeitpunkt |
| `GET /processing/jobs` (neu) | Liste der Jobs des eigenen Kontos (OGC API – Processes „Job list“, `limit`, neueste zuerst); ohne Stufe `accounts` `404` |
| `GET /processing/jobs/{id}`, `/events`, `DELETE`, `POST …/restore` | nur der Eigentümer; fremde und unbekannte Jobs dieselbe `404` (K8); Jobs ohne Eigentümer nur für `operator` |
| `GET /processing/jobs/{id}/results`, `…/results/{name}`, `GET /processing/bundles/{id}`, `GET /processing/permalinks/{id}` | nach A10 |
| `POST /processing/bundles` | Sitzung; nur eigene Jobs |
| `POST /processing/permalinks` | Sitzung; höchstens 50 aktive; `DELETE` durch den Eigentümer ohne Löschschlüssel, ältere Permalinks weiter mit Schlüssel |
| `POST /aoi/upload` | Sitzung (I5 = 1) |

Unter `locked` und `public` bleibt alles wie heute (die Basic Auth am Proxy schützt). Ohne Sitzung antwortet `api` `401` mit `WWW-Authenticate: Session`, damit der Browser keinen Dialog zeigt (`adr/0043` §5.2).

### 4.3 Grenzen als Abfrage (I9 = 1)

- **Gleichzeitig:** höchstens 1 laufender Lauf je Konto: `jobs.queue.claim` überspringt Läufe, deren `owner` schon einen Lauf in `running` hat; höchstens 3 wartende Jobs je Konto beim Annehmen.
- **Rechenzeit:** Summe `slot_seconds` der Läufe mit `owner` = Konto seit 00:00 UTC bzw. in 30 Tagen; Treffer im Lauf-Cache zählen nicht (der Lauf gehört dem, der ihn angelegt hat). Vor dem Start muss die Schätzung (`estimate_order`) in den Rest des Tages und des Fensters passen.
- **Ergebnisse:** Summe der Größen der nicht abgelaufenen Ergebnisse der Jobs des Kontos ≤ 10 GB; ein geteilter Lauf zählt bei jedem Eigentümer eines Jobs darauf [A].
- **Ausgang:** beim Ausstellen eines Ergebnis-Links die Größe des Objekts in `earthx_egress` für den Eigentümer des Jobs; über 50 GB in 30 Tagen keine neuen Links (`429`). Bei A10 = 1 zählt ein geteilter Link beim Eigentümer.
- **Operator:** ohne Kontingent, mit derselben Grenze je Host (§6.2).
- Eine Schnittstelle `jobs.limits.usage(conn, owner)` / `check(conn, owner, estimate)`, die Teil 3 durch den Ledger ersetzt.

### 4.4 Proxy

A3 = 1 mit Einschränkung (Otto, 08.12.2026): Der Schalter kennt nur die Stufen `locked` (wie heute) und `accounts`. `public` baut M6-12 Teil B; es startet erst mit gesetzten Rechtstexten. PR 2: `deploy/proxy/access-locked.caddy`, `access-accounts.caddy` (keine Basic Auth vor `/processing`, `/aoi/upload` und `/auth/`); `Caddyfile` mit `import access-{$EARTHX_ACCESS}.caddy`; `check.sh` prüft beide; `check-secrets.sh` lehnt jeden anderen Wert ab.

### 4.4a Ausgang von `api` auf Port 587 (I15, Otto 08.12.2026)

Seit PR 1 hängt `api` im Netz `auth` und hat ihren normalen Weg nach außen; dass `identity.mailer` nur das Relay erreicht, sichern bisher nur `.importlinter` (`smtp-only-in-identity-mailer`) und die Tests. PR 2 begrenzt Ziele auf TCP 587 aus dem Container `api` per Firewall auf die Adressen von `EARTHX_SMTP_HOST`, mit derselben Liste und Nachführung wie für Keycloak (I13, `docs/betrieb.md` Ausgang nur zum Relay): eigene Regeln in der Kette aus `DOCKER-USER`, aufgelöst beim Start von Docker und alle 15 min durch denselben Timer, neue Freigaben zuerst, alte danach; leerer oder nicht auflösbarer Host → kein Ziel auf 587. Anderer Verkehr von `api` bleibt unberührt. Tests wie bei Keycloak (`test_deploy_auth.py`: Regeln, Reihenfolge, leerer Host, kein Host oder keine Adresse im Lauf); Handbuch-Prüfung in `docs/betrieb.md` ergänzt.

### 4.4b Login-Vorgänge in jeder Runde löschen (Otto 08.12.2026)

PR 1: Ein Login-Vorgang (`identity.login`) gilt 10 min (`LOGIN_LIFETIME`); `take_login` löscht ihn beim Rückweg und lehnt einen abgelaufenen ab. Ein nie abgeschlossener Vorgang bleibt aber bis zur Tagesrunde liegen (`store.expire`, §3.7). PR 2 löscht abgelaufene Login-Vorgänge in jeder 5-Minuten-Runde (eigene Abfrage in `store`, aus `sweep.notices` bzw. einem eigenen Schritt der Runde), sodass ein nicht abgeschlossener Login spätestens nach 15 min weg ist. Test: Login anlegen, Uhr über die Frist, eine Runde ohne Tagesteil → Zeile weg, ein nicht abgelaufener Vorgang bleibt; Zählwert in der Logzeile der Runde.

### 4.5 Dateien

`backend/earthx/jobs/` (`submit.py`, `queue.py`, `permalinks.py`, `bundles.py`, `cleanup.py`, neu `limits.py`), Migration `052_job_owner.sql` (+ `down/`), `backend/earthx/api/processing_route.py`, `aoi_upload_route.py`, `account_route.py` (Export, Verbrauch in `GET /account`), `account_sweep.py` (Schritt 2 des Löschwegs), Proxy nach §4.4, Tests §5, `docs/betrieb.md` (Werte ändern), Nachträge.

### 4.6 Umsetzung PR 2: Abweichungen und Annahmen

Was beim Bau anders oder genauer wurde als oben; [A] = Annahme, Otto kann sie im Review kippen.

| Punkt | Umsetzung |
|---|---|
| Proxy (§4.4) | Zwei Snippets `(access-locked)` und `(access-accounts)` im `Caddyfile` statt zweier Dateien `access-*.caddy`: kein neuer Mount für Server, Check und Probe. `import access-{$EARTHX_ACCESS:locked}`; ein anderer Wert lässt Caddy nicht starten („File to import not found“), `check.sh` prüft das mit `public`, `check-secrets.sh` lehnt ihn schon seit PR 1 ab. Unter `accounts` bleibt die Basic Auth vor `/account`-fremden Seiten (Karte, Katalog, Kacheln); offen sind nur `/health`, `/about/crawler`, `/processing`, `/aoi/upload` und `/auth/`. |
| Port 587 (§4.4a) | **Entschieden (Otto, 16.12.2026, #552 Frage 1 = 1):** Die Regel gilt für alle Container in den Docker-Netzen, nicht nur für `api`. Die Firewall sieht nur Netz und Adresse, und die Adresse von `api` wechselt mit jedem Start. Kein anderer Dienst braucht 587; Keycloak hat seine eigene Kette (I13). Ein anderer Container erreicht zwar das Relay, kann aber ohne Zugangsdaten nichts darüber versenden (S25 liegt nur in `api`, S20 nur in `auth`); im Code begrenzt die Importregel `smtp-only-in-identity-mailer` SMTP auf `identity.mailer`. Ketten `EARTHX-SMTP` und `EARTHX-SMTP-BLOCKED` (Log `earthx-smtp-blocked:`), Nachführung mit `--relay` wie bei Keycloak. |
| Login-Vorgänge (§4.4b) | `store.expire_logins` in jeder 5-Minuten-Runde (`sweep.logins`), nicht mehr in der Tagesrunde; Zählwert `logins` in der Logzeile der Runde. |
| `earthx_job.counted` | Neue Spalte in Migration 052: ob der Job gegen die Grenzen eines Kontos zählt. Ein Operator-Job hat einen Eigentümer (er sieht ihn in seiner Liste), zählt aber nicht; so braucht `jobs` keine Rolle aus `identity`. |
| Operator [A] | Ohne Kontingent: `earthx_run.owner` bleibt `NULL`, `counted` ist `false`, kein Eintrag in `earthx_egress`, keine Grenze für Permalinks; die Grenze je Host der Queue gilt weiter. `GET /account` zeigt `usage: null`. |
| Grenzen [A] | Geprüft wird beim Starten (`execution`), nicht bei der Schätzung: `estimate` braucht nur Sitzung und bestätigte Adresse. Prüfung und neuer Job in einer Transaktion unter einer Sperre je Konto. Wartende Läufe zählen erst mit ihrer Rechenzeit, nicht vorab. Die Größe eines Ergebnisses kommt aus `result->>'bytes'`. Rechenzeit zählt am Tag von `finished_at`, sonst `started_at`, sonst `created_at`. |
| Cache-Treffer | **Entschieden (Otto, 16.12.2026, #552 Frage 2 = 1):** Ein Treffer im Lauf-Cache wird nicht von der Prüfung ausgenommen. Er kostet keine Rechenzeit, wird bei aufgebrauchtem Kontingent aber abgelehnt wie jeder andere Auftrag: einfacher und vorhersehbar. |
| `429` | Typ `urn:earthx:limit-reached`; der Text nennt den Grund und, wo bekannt, den Zeitpunkt („possible again from …“), dazu `Retry-After` in Sekunden. Ohne bekannten Zeitpunkt (wartende Jobs) kein `Retry-After`. |
| Ausgang [A] | Gezählt wird beim Ausstellen eines Links (`303` für `result.tif`, `mask.tif`, `export.zip`) mit der Größe aus `files_meta`, sonst `result.bytes`; `recipe.json` und `methods.txt` zählen nicht. Die ZIP-Antworten (`result.zip`, Bundles) zählen die Bytes, die `api` sendet, je Anfrage auch bei einem Bereich. Wer dem Link folgt, ist egal: Es zählt beim Eigentümer des Jobs (A10 = 1). |
| Fremde Jobs | `GET`, `/events`, `/results`, `DELETE`, `restore`: die `404` eines unbekannten Jobs, Wort für Wort gleich. Ein Job ohne Eigentümer ist nur für `operator` sichtbar, ein Job eines Kontos auch für `operator` nicht. |
| Bundles | Unter `accounts` nur aus eigenen Jobs; ein fremder und ein unbekannter Job geben dieselbe `422` („every job of the list is one of your own“). Lesen über die Kennung wie bisher (A10). |
| Permalinks | Unter `accounts` mit Sitzung; `DELETE` ohne `X-Delete-Key` mit der Sitzung des Eigentümers; ohne Schlüssel und ohne Sitzung `400` wie bisher; mit Schlüssel ohne Sitzung wie bisher. |
| `GET /processing/jobs` | `limit` 1 bis 100 (sonst `400`), neueste zuerst, ohne gelöschte, verworfene und abgelaufene Jobs; ohne Stufe `accounts` `404`. |
| Löschweg Schritt 2 | `owners.forget` auf dem Pool der Jobs, als `accounts.jobs_step` aus `api.main` und aus `python -m earthx.api.account_sweep`: wartende und laufende Läufe abbrechen, Jobs mit abgelaufener Frist löschen (der stündliche Aufräumer nimmt sie mit den Ergebnissen wie jeden gelöschten Job, NM4-27), Permalinks, Bundles und Ausgangszeilen des Kontos löschen, `owner` der Läufe leeren. Ein Ergebnis, an dem noch ein anderer Job hängt, bleibt für diesen. |
| Export und `GET /account` | `usage` (je Zähler `used` und `limit`); im Export dazu `jobs`, `permalinks` und `bundles` mit Kennung und Zeiten, ohne Gebiet und ohne Rezept. |
| Tests | `tests/earthx/api/test_processing_owner.py` statt `tests/integration/…`: Dort steht der Aufbau der Job-API mit echter Queue-Datenbank (`rig`). |

---

## 5. Tests

Alle ohne Netz und ohne Keycloak; der **Fixture-IdP** ist ein kleiner OIDC-Anbieter in Python im Testcode (`backend/tests/earthx/identity/oidc_idp.py`): eigener RSA-Schlüssel je Testlauf (über `cryptography` aus dem Dev-Lock bzw. der Bibliothek nach A2), Endpunkte Token, Schlüssel und Admin als `httpx.MockTransport`, mit Schaltern für jeden Fehlerfall. Datenbank wie die anderen Integrationstests.

| Datei | was |
|---|---|
| `tests/earthx/identity/test_oidc.py` | `id_token`: falsche Signatur, fremder Schlüssel, `alg=none`, `HS256` mit öffentlichem Schlüssel, falsches `iss`/`aud`/`azp`/`nonce`, abgelaufen, `iat` in der Zukunft, fehlendes `auth_time`, zu groß; PKCE-Verifier falsch |
| `tests/earthx/identity/test_idp_client.py` | nur die interne Basis; absolute URL, fremder Host, anderes Schema, Weiterleitung, Zeitgrenze, Antwort > 1 MB, Basis aus einer Antwort; keine Logzeile mit Query, Body, `sub` oder E-Mail |
| `tests/earthx/identity/test_sessions.py` | Cookie-Attribute (`__Host-`, `Secure`, `HttpOnly`, `SameSite=Strict`, `Path=/`, kein `Domain`); nur Hash in der Tabelle; Fristen 14/30 Tage; neue Kennung je Login; Cache ≤ 60 s; gelöschte Sitzung sofort ungültig (bis 60 s im Cache, dokumentiert) |
| `tests/integration/test_account_routes.py` | ganzer Login gegen den Fixture-IdP; `state` fehlt, fremd, doppelt benutzt; Login-Cookie fehlt; `return_to` absolut, `//host`, `\`; `authentication_expired` einmal neu, beim zweiten Mal Fehlerseite; Konto nicht in der Liste; `EARTHX_SIGNUP=open`; Stufen `locked`/`public` → `404`; `DELETE` ohne frische Anmeldung `401`; `DELETE` mit IdP-Fehler → Löschliste, Runde holt nach; Export ohne Hash und ohne Credential-Daten; CSRF: `POST`/`DELETE` ohne JSON-Kopf `415`; Operator nach A6 |
| `tests/integration/test_account_sweep.py` | unbestätigt 7 Tage; ruhend mit Vorwarnung und Frist (Uhr gestellt); Audit 90 Tage; Wiederholung offener Löschungen; Abgleich mit der Löschliste nach „Wiederherstellung“ (Zeilen zurückgespielt) |
| `tests/test_log_canaries.py` | §3.9 statt `LATER` |
| `tests/test_module_boundaries.py`, `tests/earthx/test_no_outbound_outside_gateway.py` | neuer Vertrag, genau eine Ausnahme in `identity` |
| `tests/compose/test_compose_prod.py` | `api` im Netz `auth`; Secrets S21, S22, S24 nur in `api`; keine Werte in der Umgebung |
| `tests/compose/test_proxy.py`, `deploy/proxy/check.sh` | Route `/account` nach A4; bei PR 2 die drei Stufen nach A3 |
| `tests/test_deploy_check_secrets.py`, `test_deploy_release.py`, `test_release_workflow.py` | S21, S22, S24; `identity/db.sh` vor dem Tausch; Platzhalter in `ci.yml` |
| `tests/test_deploy_auth.py` | Realm: Mapper, Ereignisse nur nach A8, Konsole nach A7, Blacklist nach A9 (Datei, Länge ≥ 12, Herkunft, Lizenz) |
| PR 2: `tests/earthx/jobs/test_limits.py`, `tests/integration/test_processing_owner.py` | jede Grenze am Rand und darüber; Cache-Treffer zählt nicht; 1 laufender Lauf je Konto im `claim`; fremder Job `404` wie unbekannter; Jobs ohne Eigentümer; unbestätigte E-Mail `403`; `GET /processing/jobs` nur eigene; Ausgang beim Ausstellen; Operator ohne Kontingent; Löschweg Schritt 2 |

### 5.1 Probe gegen Keycloak (A11)

Die Tests oben laufen ohne Keycloak. Was nur der echte Keycloak 26.8.2 zeigen kann, prüft eine Probe auf Ottos Rechner: Fangwerte in den Logs von Keycloak und Proxy (Platzhalter „Logs von Keycloak“ aus §3.9), das Entfernen eines Passkeys über `kc_action=delete_credential:<Kennung>` (A7), das leere erste Feld von „E-Mail ändern“ (M6-17a §8) und die gespeicherten Ereignisse `UPDATE_EMAIL` mit den Feldern `previous_email` und `updated_email` (A8). Rahmen wie M6-17a §5: eigenes Projekt `earthx-auth-probe` aus `deploy/auth/compose.probe.yaml`, Ports nur auf `127.0.0.1` (18080 Proxy, 18025 Mailpit), Wegwerf-Secrets, am Ende `down -v`. Neu ist nur `deploy/auth/probe/fangwert.sh` (im Container `auth`, gibt Zahlen und die Namen der Felder aus, nie Werte; `passkey` gibt die Kennung für den Link, die der Block nur in eine Datei schreibt).

**Ausnahme von „kein up/down“ (A11 = 1, Otto 08.12.2026, nur für diese Aufgabe):** wie M6-17a: nur das Projekt `earthx-auth-probe` (und der Proxy-Check `earthx-auth-probe-check`), Compose über die Variable `$dc` mit festem Projektnamen; das steht im Kopf jedes Blocks.

Die Probe hat keine `api`: Der Rücksprung nach `/account/callback` endet mit `502` (seit PR 1 geht `/account` an `api`); die Adresszeile zählt als angemeldet. Fangwerte: die Adressen `fangwert@probe.invalid` und `fangwert-neu@probe.invalid`, das falsche Passwort `fangwert-falsch-1234`.

Aufruf Teil 1:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 542 -Name m6-17b-probe-start
```

<!-- local-check:m6-17b-probe-start -->
```powershell
# M6-17b Probe, Teil 1 von 4 (Plan 5.1): startet das Wegwerf-Projekt earthx-auth-probe mit dem Realm und dem
# Caddyfile dieses PR und prueft beide.
# AUSNAHME von kein up (A11 = 1, Otto 08.12.2026, nur fuer diese Aufgabe): eigener Projektname earthx-auth-probe,
# eigene Ports nur auf 127.0.0.1 (18080 Proxy, 18025 Mailpit), eigene Volumes und Netze, Mailpit statt Relay. Ottos
# Stack bleibt unberuehrt. Compose laeuft ueber die Variable $dc mit festem Projektnamen; darum greift die Vorpruefung
# nicht. Der Check des Proxys laeuft im Wegwerf-Projekt earthx-auth-probe-check. Teil 4 (m6-17b-probe-end) entfernt
# beide mit down -v. Die Dateien kommen nach $out\probe; die Secrets dort sind Wegwerfwerte.
$fails = 0
function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $script:Lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
}
function Show([string]$Pattern) { $script:Lines | Where-Object { $_ -match $Pattern } | ForEach-Object { Write-Host $_ } }

foreach ($project in @('earthx-auth-probe', 'earthx-auth-probe-check')) {
    foreach ($kind in @(@('ps', '-aq'), @('volume', 'ls', '-q'), @('network', 'ls', '-q'))) {
        Run (@('docker') + $kind + @('--filter', "label=com.docker.compose.project=$project"))
        if ($script:Code -ne 0) { throw 'Docker antwortet nicht.' }
        if (@($script:Lines | Where-Object { $_ }).Count) { throw "Vom Projekt $project ist noch etwas da ($($kind[0])); erst Teil 4 (m6-17b-probe-end)." }
    }
}

$probe = Join-Path $out 'probe'
if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe -Recurse -Force }
$auth = Join-Path $probe 'deploy\auth'
$proxy = Join-Path $probe 'deploy\proxy'
New-Item -ItemType Directory -Force -Path $proxy | Out-Null
Copy-Item -Recurse -Path deploy\auth -Destination $auth
Copy-Item -Path deploy\proxy\Caddyfile -Destination $proxy
$file = Join-Path $auth 'compose.probe.yaml'
$images = @(Get-Content -LiteralPath $file | ForEach-Object { if ($_ -match '^\s+image: (\S+)$') { $Matches[1] } })
$caddy = @($images | Where-Object { $_ -like 'caddy:*' })[0]

$secrets = Join-Path $auth 'probe-secrets'
New-Item -ItemType Directory -Force -Path $secrets | Out-Null
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$noBom = New-Object System.Text.UTF8Encoding $false
function Put([string]$Name, [string]$Value) { [System.IO.File]::WriteAllText((Join-Path $secrets $Name), $Value, $noBom) }
function Hex { $bytes = New-Object byte[] 32; $rng.GetBytes($bytes); -join ($bytes | ForEach-Object { $_.ToString('x2') }) }
Put 'postgres_password' (Hex)
Put 'auth_db_password' (Hex)
Put 'auth_admin_password' (Hex)
Put 'auth_smtp_password' ''
Run @('docker', 'run', '--rm', '--network', 'none', $caddy, 'caddy', 'hash-password', '--plaintext', 'probe')
$hash = @($script:Lines | Where-Object { $_ -match '^\$2[aby]\$' })[0]
if ($script:Code -ne 0 -or -not $hash) { throw 'caddy hash-password ist gescheitert (docker.txt).' }
Put 'proxy_basic_auth' ("probe $hash`n")

$dc = @('compose', '-p', 'earthx-auth-probe', '-f', $file)
$started = Get-Date
Run (@('docker') + $dc + @('up', '-d', '--wait', '--wait-timeout', '180', 'postgres'))
if ($script:Code -ne 0) { throw 'Postgres der Probe wurde nicht gesund (docker.txt); danach Teil 4.' }
Run (@('docker') + $dc + @('exec', '-T', 'postgres', 'bash', '/earthx/db.sh'))
Show '^auth db:'
if ($script:Code -ne 0) { throw 'db.sh ist gescheitert (docker.txt); danach Teil 4.' }
Run (@('docker') + $dc + @('up', '-d', '--wait', '--wait-timeout', '420'))
$seconds = [int]((Get-Date) - $started).TotalSeconds
if ($script:Code -ne 0) { throw "Das Projekt wurde nach $seconds s nicht gesund (docker.txt); danach Teil 4." }
Write-Host "ok      Start bis gesund: $seconds s"

# setup.sh prueft den Realm dieses PR (Mapper earthx_roles, nur UPDATE_EMAIL gespeichert, 7 Tage, neue Blacklist).
Run (@('docker') + $dc + @('exec', '-T', 'auth', 'bash', '/probe/setup.sh'))
Show '^(ok|FEHLER|setup:)'
if ($script:Code -ne 0) { $fails++ }
Run (@('docker') + $dc + @('exec', '-T', 'proxy', 'sh', '/probe/check.sh'))
Show '^(ok|FEHLER|check:)'
if ($script:Code -ne 0) { $fails++ }
# Der Check des Proxys mit Stand-ins: /account geht an api, die Konto-Konsole ist 404 (A4, A7).
Run @('docker', 'compose', '-p', 'earthx-auth-probe-check', '-f', 'deploy/proxy/compose.check.yaml', 'run', '--rm', '--no-deps', 'check')
Show '^FEHLER |alles ok|Abweichung|account|Konto-Konsole'
if ($script:Code -ne 0) { $fails++ }

$query = 'client_id=earthx-api&response_type=code&scope=openid&code_challenge=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA&code_challenge_method=S256&redirect_uri=http://localhost:18080/account/callback'
$login = "http://localhost:18080/auth/realms/earthx/protocol/openid-connect/auth?$query"
$urls = @(
    "U1 Anmelden:        $login",
    "U2 Passkey anlegen: $login&kc_action=webauthn-register-passwordless",
    "U6 E-Mail aendern:  $login&kc_action=UPDATE_EMAIL",
    'U4 Abmelden:        http://localhost:18080/auth/realms/earthx/protocol/openid-connect/logout?client_id=earthx-api',
    'U5 Konto-Konsole:   http://localhost:18080/auth/realms/earthx/account',
    'Mailpit:            http://localhost:18025',
    'Basic Auth:         probe / probe'
)
$urls | Set-Content -Path (Join-Path $out 'urls.txt') -Encoding UTF8
$urls | ForEach-Object { Write-Host $_ }
if ($fails -gt 0) { throw "$fails Schritt(e) mit FEHLER; das Projekt laeuft weiter, Ende mit Teil 4 (m6-17b-probe-end)." }
Write-Host 'Probe laeuft. Weiter mit C1-C5 (Plan 5.1), dann Teil 3 (m6-17b-probe-passkey).'
```
<!-- /local-check -->

**Teil 2: Otto im Browser.** Privates Fenster, Adressen aus `$out\urls.txt` von Teil 1; „angemeldet“ heißt: Adresszeile `http://localhost:18080/account/callback?…` (Seite `502`, die Probe hat keine `api`).

| # | Otto tut | erwartet | Zeile zurück |
|---|---|---|---|
| C1 | U1, Basic Auth `probe`/`probe`; „Register“ mit zweimal `fangwert@probe.invalid`; in Mailpit den Link; ein eigenes gutes Passwort | angemeldet | `C1 registered: ja/nein` |
| C2 | U4, „Logout“; U1 mit `fangwert@probe.invalid` und dem Passwort `fangwert-falsch-1234`; dann mit dem richtigen | erst „Invalid username or password“, dann angemeldet | `C2 wrong-password-refused: ja/nein; login: ja/nein` |
| C3 | U6; Passwort; im Formular erst nur hinsehen, dann zweimal `fangwert-neu@probe.invalid`, „Submit“; Link der Mail in Mailpit | „New email“ und „Confirm new email“ sind beide leer (M6-17a §8); eine Mail an die neue Adresse; danach angemeldet | `C3 first-field: leer/<was drinsteht, ohne Adresse>; mail-to-new: <anzahl>; login: ja/nein` |
| C4 | U2: Passkey anlegen (Windows Hello) | angemeldet | `C4 passkey-created: ja/nein` |
| C5 | U5 (Konto-Konsole) | `404` vom Proxy (A7) | `C5 console: 404/<status>` |

Danach Teil 3; er schreibt den Link zum Entfernen des Passkeys in eine Datei, nicht auf den Bildschirm:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 542 -Name m6-17b-probe-passkey
```

<!-- local-check:m6-17b-probe-passkey -->
```powershell
# M6-17b Probe, Teil 3 von 4 (Plan 5.1): liest die Kennung des Passkeys aus C4 und schreibt den Link
# kc_action=delete_credential:<Kennung> nach $out\passkey-url.txt (A7). Nur exec im laufenden Wegwerf-Projekt
# earthx-auth-probe (Compose ueber $dc mit festem Projektnamen); kein up, kein down. Die Kennung kommt nicht auf den
# Bildschirm und nicht ins Protokoll.
$start = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'probe-passkey$', 'probe-start')
$file = Join-Path $start 'probe\deploy\auth\compose.probe.yaml'
if (-not (Test-Path -LiteralPath $file)) { throw 'Keine Dateien von Teil 1 (m6-17b-probe-start) gefunden.' }
$dc = @('compose', '-p', 'earthx-auth-probe', '-f', $file)
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$lines = @(& docker @dc exec -T auth bash /probe/fangwert.sh passkey 2>&1 | ForEach-Object { "$_" })
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
if ($code -ne 0) { $lines | Where-Object { $_ -match '^fangwert:' } | ForEach-Object { Write-Host $_ }; throw 'Kein Passkey gefunden (C4 wiederholen).' }
$id = @($lines | ForEach-Object { if ($_ -match '^passkey ([0-9a-f-]{36})$') { $Matches[1] } })[0]
if (-not $id) { throw 'Die Antwort von fangwert.sh hat keine Kennung.' }
$query = 'client_id=earthx-api&response_type=code&scope=openid&code_challenge=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA&code_challenge_method=S256&redirect_uri=http://localhost:18080/account/callback'
"U7 Passkey entfernen: http://localhost:18080/auth/realms/earthx/protocol/openid-connect/auth?$query&kc_action=delete_credential:$id" |
    Set-Content -Path (Join-Path $out 'passkey-url.txt') -Encoding UTF8
Write-Host "ok      Link in $(Join-Path $out 'passkey-url.txt'). Weiter mit C6, dann Teil 4 (m6-17b-probe-end)."
```
<!-- /local-check -->

| # | Otto tut | erwartet | Zeile zurück |
|---|---|---|---|
| C6 | U7 aus `passkey-url.txt` (Teil 3) öffnen; bestätigen | Rückfrage mit dem Namen des Passkeys; danach angemeldet, der Passkey ist weg (Teil 4 zählt ihn) | `C6 confirm-page: ja/nein; login: ja/nein` |

Danach Teil 4: zählt die Mails in Mailpit, ruft `fangwert.sh report` (Passkeys `0`, Ereignisse `UPDATE_EMAIL` mit den Feldern `previous_email` und `updated_email`), durchsucht die Logs von `auth` und `proxy` und Caddys Access-Log nach `fangwert` und den Mustern aus M6-17a (`code=`, `session_state`, Cookies von Keycloak, Basic-Auth-Wert, Query im Pfad) und gibt nur Zahlen aus; danach, auch nach einem Fehler, `down -v` beider Projekte, Kontrolle, dass nichts übrig ist, und Löschen der Kopie.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 542 -Name m6-17b-probe-end
```

<!-- local-check:m6-17b-probe-end -->
```powershell
# M6-17b Probe, Teil 4 von 4 (Plan 5.1): wertet Mails, Konto, Ereignisse und Logs aus und entfernt das Wegwerf-Projekt.
# AUSNAHME von kein down (A11 = 1, Otto 08.12.2026, nur fuer diese Aufgabe): nur die Projekte earthx-auth-probe und
# earthx-auth-probe-check; am Ende down -v und die Kontrolle, dass nichts davon uebrig ist. Ottos Stack bleibt
# unberuehrt. Compose laeuft ueber die Variable $dc mit festem Projektnamen; darum greift die Vorpruefung nicht.
$fails = 0
function Run([string[]]$Cmd) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $script:Lines = @(& $Cmd[0] $Cmd[1..($Cmd.Count - 1)] 2>&1 | ForEach-Object { "$_" })
    $script:Code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $script:Lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
}
function Line([bool]$Good, [string]$Text) {
    if ($Good) { Write-Host "ok      $Text" } else { Write-Host "FEHLER  $Text"; $script:fails++ }
}

$start = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'probe-end$', 'probe-start')
$probe = Join-Path $start 'probe'
$file = Join-Path $probe 'deploy\auth\compose.probe.yaml'
$haveFiles = Test-Path -LiteralPath $file
if ($haveFiles) { $dc = @('compose', '-p', 'earthx-auth-probe', '-f', $file) } else { $dc = @('compose', '-p', 'earthx-auth-probe') }
$dcCheck = @('compose', '-p', 'earthx-auth-probe-check')
try {
    if (-not $haveFiles) { throw 'Keine Dateien von Teil 1 (m6-17b-probe-start) gefunden; das Projekt wird nur entfernt.' }
    $list = Invoke-RestMethod -Uri 'http://127.0.0.1:18025/api/v1/messages?limit=200' -TimeoutSec 20
    Write-Host "mails: $($list.messages_count)"
    foreach ($m in @($list.messages)) {
        $to = @($m.To | ForEach-Object { $_.Address }) -join ','
        Write-Host ('mail an {0}: {1}' -f $to, $m.Subject)
    }

    Run (@('docker') + $dc + @('exec', '-T', 'auth', 'bash', '/probe/fangwert.sh', 'report'))
    $script:Lines | Where-Object { $_ -match '^(fangwert|events)' } | ForEach-Object { Write-Host $_ }
    Line ($script:Code -eq 0) 'Konto und Ereignisse gelesen'
    Line (@($script:Lines | Where-Object { $_ -match 'neue-adresse=yes passkeys=0 ' }).Count -eq 1) 'neue Adresse, Passkey entfernt (A7)'
    Line (@($script:Lines | Where-Object { $_ -match '^events UPDATE_EMAIL: [1-9].*previous_email.*updated_email|^events UPDATE_EMAIL: [1-9].*updated_email.*previous_email' }).Count -eq 1) 'UPDATE_EMAIL mit previous_email und updated_email (A8)'

    Run (@('docker') + $dc + @('logs', '--no-color', 'auth', 'proxy'))
    $logs = $script:Lines
    Run (@('docker') + $dc + @('exec', '-T', 'proxy', 'cat', '/var/log/caddy/access.log'))
    $access = $script:Lines
    ($logs + $access) | Set-Content -Path (Join-Path $out 'logs.txt') -Encoding UTF8
    $patterns = [ordered]@{
        'Fangwert' = '(?i)fangwert'
        'code=' = 'code='
        'session_state' = 'session_state'
        'Cookie von Keycloak' = 'KEYCLOAK_(SESSION|IDENTITY)|AUTH_SESSION_ID|KC_RESTART'
        'Wert der Basic Auth' = 'cHJvYmU6cHJvYmU'
        'Mail-Adresse' = '@probe\.invalid'
        'Query im Pfad' = '"uri":"[^"]*\?[^"]'
    }
    foreach ($source in @(@{ Name = 'logs auth+proxy'; Lines = $logs }, @{ Name = 'access.log'; Lines = $access })) {
        foreach ($key in $patterns.Keys) {
            $hits = @($source.Lines | Where-Object { $_ -match $patterns[$key] }).Count
            Line ($hits -eq 0) "$($source.Name): $key $hits Treffer"
        }
    }
} finally {
    Run (@('docker') + $dc + @('down', '-v', '--remove-orphans'))
    Line ($script:Code -eq 0) 'down -v earthx-auth-probe'
    Run (@('docker') + $dcCheck + @('down', '-v', '--remove-orphans'))
    Line ($script:Code -eq 0) 'down -v earthx-auth-probe-check'
    $left = 0
    foreach ($project in @('earthx-auth-probe', 'earthx-auth-probe-check')) {
        $label = "label=com.docker.compose.project=$project"
        Run @('docker', 'ps', '-aq', '--filter', $label)
        $containers = @($script:Lines | Where-Object { $_ }).Count
        Run @('docker', 'volume', 'ls', '-q', '--filter', $label)
        $volumes = @($script:Lines | Where-Object { $_ }).Count
        Run @('docker', 'network', 'ls', '-q', '--filter', $label)
        $networks = @($script:Lines | Where-Object { $_ }).Count
        $left += $containers + $volumes + $networks
        Line (($containers + $volumes + $networks) -eq 0) "$project, nichts uebrig: Container $containers, Volumes $volumes, Netze $networks"
    }
    if ($left -eq 0 -and (Test-Path -LiteralPath $probe)) { Remove-Item -LiteralPath $probe -Recurse -Force }
    Line (-not (Test-Path -LiteralPath $probe)) 'Kopie mit Wegwerf-Secrets geloescht'
}
if ($fails -gt 0) { throw "$fails Pruefung(en) mit FEHLER." }
Write-Host 'Probe beendet: alles ok.'
```
<!-- /local-check -->

**Ergebnis der Probe (Otto, 08.12.2026, Stand `45c80367`):** alle drei Teile grün, kein FEHLER. C1 ja; C2 falsches Passwort abgewiesen, dann angemeldet; C3 erstes Feld leer, eine Mail an die neue Adresse; den Link der Mail im zweiten Tab geöffnet zeigte Keycloak die Seite „email updated“ statt des `502` der Probe ohne `api` (der Link ist ein Aktions-Token und braucht die Sitzung des ersten Tabs nicht, erwartet); C4 ja, erst im zweiten Versuch (Handy über QR): der erste Versuch zeigte keinen Fehler, Teil 3 fand aber 0 Passkeys; C5 `404`; C6 Rückfrage, dann angemeldet, Passkey weg. Zusatz: „Forgot password?“ mit alter und neuer Adresse gibt nur eine Mail, an die neue (Teil 4: 3 Mails, keine an die alte). Teil 4: Ereignis `UPDATE_EMAIL` mit `previous_email` und `updated_email`, alle Fangwerte 0 Treffer, nichts übrig.

**Rückgabe:** die Zeilen C1–C6 und die Ausgabe der Teile 1, 3 und 4 (ohne `logs.txt`, `docker.txt` und `passkey-url.txt`; die bleiben auf Ottos Rechner). „Grün“ heißt: kein `FEHLER`, C1–C6 wie erwartet.

Vor „fertig“ laufen: die Tests der geänderten Module, `test_module_boundaries.py`, `test_release_workflow.py`, die Compose-Tests (`tests/compose/`), `ruff check backend`, `lint-imports --config .importlinter` (mit `PYTHONPATH=backend`), `shellcheck` 0.9.0 über geänderte Skripte; nie zwei Läufe gleichzeitig. Die volle Suite läuft in der CI.

### 5.2 Prüflauf PR 2: Proxy mit beiden Stufen

Die CI führt `deploy/proxy/check.sh` nicht aus. Lokal geprüft (ohne Docker, mit Caddy 2.11.9) liefen 111 Prüfungen ohne `FEHLER`; ein absichtlich zu weit geöffneter Pfad wurde erkannt. Auf Ottos Rechner im Wegwerf-Projekt `earthx-proxy-check` wie bei M6-04: Stufe `locked` wie bisher, ein anderer Wert (`public`) startet nicht, Stufe `accounts` lässt nur `/processing`, `/aoi/upload` und `/auth/` ohne Basic Auth durch. Die Firewall für Port 587 (§4.4a) prüft erst der Server (P8.15).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 552 -Name m6-17b-proxy-stufen
```

<!-- local-check:m6-17b-proxy-stufen -->
```powershell
# M6-17b PR 2 (Plan 5.2): die Caddyfile des Branches mit Caddy gegen Stand-ins, beide Stufen von EARTHX_ACCESS.
# Nur run --rm --no-deps im Wegwerf-Projekt earthx-proxy-check; kein Stack, keine Datenbank, nichts geht nach aussen.
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$lines = & docker compose -f deploy/proxy/compose.check.yaml run --rm --no-deps check 2>&1 | ForEach-Object { "$_" }
$code = $LASTEXITCODE
$ErrorActionPreference = $previous
$lines | Set-Content -Path (Join-Path $out 'proxy-check.txt') -Encoding UTF8
$lines | Where-Object { $_ -match '^FEHLER ' -or $_ -match '^alles ok|Abweichung|EARTHX_ACCESS|accounts' } | ForEach-Object { Write-Host $_ }
if ($code -ne 0) { throw "Pruefung des Proxys mit Exit $code; Einzelheiten in proxy-check.txt" }
```
<!-- /local-check -->

Zurück: die Zeilen mit `FEHLER` (keine erwartet) und die letzte Zeile (`alles ok`).

**Ergebnis (Otto, 16.12.2026, Stand `0df3726`):** keine Zeile mit `FEHLER`, die drei Prüfungen der Stufen ok (`locked`, ein anderer Wert startet nicht, `accounts`), letzte Zeile „alles ok“.

---

## 6. Go-Live-Schritte (neu in `docs/go-live.md`, P8)

| # | Schritt | Wann |
|---|---|---|
| P8.10 | S21: in der Admin-Konsole (Tunnel) Client `earthx-api` → *Credentials → Regenerate*, Wert über die verdeckte Eingabe in `auth/client_secret`; S22 ebenso für `earthx-admin-api`; S24 mit `openssl rand -hex 32`; `check-secrets.sh` | nach PR 1 auf dem Server |
| P8.11 | Realm-Schritte aus §3.10 mit `kcadm` (Handbuch §4.2) | nach PR 1 |
| P8.12 | Otto legt sein Konto in der Admin-Konsole an (E-Mail, Pflichtaktionen Passwort und Passkey oder TOTP, Rolle `operator`), trägt die `sub` in `EARTHX_ACCOUNTS` und `EARTHX_OPERATORS` ein | vor `accounts` |
| P8.13 | `EARTHX_ACCESS=accounts`, Release; Probe: `GET /account` `401`, Login, `GET /account` `200` mit Rolle `operator`, Abmelden; mit PR 2 ein Job ohne Basic Auth | nach PR 2; nach den Pflichten aus `docs/betrieb.md` §4.2 (Image per Digest, Update-Weg, Frist 7 Tage) |
| Rückweg | `EARTHX_ACCESS=locked`, Release; Konten und Sitzungen bleiben, werden nicht angenommen | jederzeit |

---

## 7. Größe

Schätzung [A], ohne generierte Dateien und ohne die Blacklist:

| PR | Code und Konfiguration | Tests | Dokumente |
|---|---|---|---|
| PR 1 | ~1 100 (`identity` ~600, Routen und Runde ~350, Migration, Compose, Deploy, Realm) | ~1 300 (davon ~250 Fixture-IdP) | Plan, Nachträge |
| PR 2 | ~550 (`jobs` ~250, Routen ~200, Migration, Proxy ~100) | ~700 | Nachträge |

Beide deutlich über dem Richtwert von 400 Zeilen (A1). Commits bleiben thematisch getrennt (Migration, Modul, Client und Vertrag, Routen, Runde, Betrieb, Realm, Tests je Teil, Dokumente).

---

## 8. Offen, nicht in M6-17b

- **Passkey wirklich gespeichert?** (Probe 08.12.2026, C4; Otto): Ein Versuch mit dem Handy über QR endete ohne Fehler, ohne dass Keycloak einen Passkey gespeichert hatte. M6-18: Nach dem Rücksprung aus `kc_action=webauthn-register-passwordless` zeigt die Oberfläche, ob ein neuer Passkey in der Liste aus `GET /account` steht, und sagt es sonst ausdrücklich; nie nur „fertig“.
- **CSP für `/auth/`** (M6-17a F10): erzwungen mit M5-45 oder M6-18; keine Voraussetzung für `accounts`.
- **Zustimmung zu den Nutzungsbedingungen** (T4): Felder und Route mit M6-18, wenn der Text steht (M6-12).
- **Keys am Konto** (M5-45): Spalte Eigentümer, Prüfung „Sitzung und Gerätecookie“; baut auf der Sitzung aus PR 1.
- **Grenzen je IP für `/auth/` und `/account/`** am Proxy (M6-12 §6.3, T13, T20): mit M6-12 Teil B.
- **Login über die Liste hinaus** (Stufe 3): Schritt Ottos nach `adr/0043` §5.2.

---

## 9. Fragen an Otto

Antwort je Frage mit der Nummer genügt („A1 = 1“). Empfehlung jeweils als erste Option.

**A1 — Größe und Schnitt.** Beide PRs liegen über 400 Zeilen (§7), PR 1 bei ~2 400 mit Tests.
1. **So lassen:** zwei PRs wie §2, Commits thematisch getrennt (Empfehlung; der Auftrag erlaubt höchstens zwei).
2. PR 1 teilen: erst Schema, Sitzung und Client mit Vertrag; Routen, Runde und Betrieb danach (dann drei PRs, braucht deine Freigabe).
3. Aufräumrunde und Blacklist aus PR 1 in PR 2 schieben.

**A2 — Prüfung des `id_token`: welche Bibliothek?** Keine im Lock; Keycloak signiert mit RS256.
1. **`PyJWT[crypto]`** (MIT; bringt `cryptography` ins Image), nur `jwt.decode` mit fester Algorithmenliste `["RS256"]` und Schlüsseln aus `…/certs` über `idp_client` (Empfehlung: verbreitet, schmal, `PyJWKClient` wird nicht benutzt, weil er selbst lädt).
2. `joserfc` (BSD-3, Authlib-Autor; ebenfalls mit `cryptography`).
3. Nur `cryptography` und eigener Code für JWS (weniger Abhängigkeit, mehr eigener Krypto-Code).
4. Keine Signaturprüfung, weil der Token direkt vom Token-Endpunkt kommt (OIDC Core 3.1.3.7 erlaubt das nur mit TLS; intern ist es HTTP) — nicht empfohlen.

**A3 — Schalter `EARTHX_ACCESS` am Proxy (M6-12 Teil B nicht gebaut).** PR 2 soll die Basic Auth vor den schreibenden Routen fallen lassen; den Schalter gibt es noch nicht.
1. **PR 2 baut nur den Schalter mit drei Dateien** (`locked` wie heute, `public` nach M6-12 §6.4, `accounts`); Rechtstexte, Grenzen je IP und die Pflichtwerte für `public` bleiben M6-12 Teil B; `accounts` erst nach `public` (Empfehlung).
2. PR 2 baut am Proxy nichts; `api` prüft unter `accounts` nur zusätzlich; die Basic Auth fällt mit M6-12 Teil B.
3. Wie 1, dazu eine Teststufe `locked` + Konten (Basic Auth vor allem, `api` verlangt zusätzlich die Sitzung), damit du Konten vor dem Go-Live am Server probieren kannst.

**A4 — Route `/account` am Proxy ohne Änderung des Frontends.** `test_proxy.py` verlangt jede Route von `@api` auch in `frontend/vite.config.ts`, das M6-17b nicht anfasst.
1. **Eigener Block `handle /account /account/*` im `Caddyfile` wie `/health`** (Eintrag in `OWN_PATHS`); `vite.config.ts` bekommt die Route mit M6-18 und wechselt dann in `@api` (Empfehlung).
2. Ausnahme: diese eine Zeile in `vite.config.ts` in PR 1 (Frontend-Datei, braucht deine Freigabe).

**A5 — Eigene Rolle für `identity`.** `adr/0043` verlangt sie; Passwort und Anmeldung brauchen einen Weg.
1. **Rolle `earthx_identity` in der Migration (`NOLOGIN`), Passwort aus neuem Secret S24 `identity/db_password` durch `deploy/identity/db.sh` beim Release (wie `deploy/auth/db.sh`), eigene Verbindung in `api` mit eigener `pgpass`-Datei nur für `api`** (Empfehlung; Grenze der Trennung §3.2).
2. Zweite Zeile in der gemeinsamen `postgres/pgpass` statt eigener Datei (weniger Dateien, aber jeder Dienst mit `pgpass` könnte sich als `earthx_identity` anmelden).
3. Ohne eigene Rolle, nur eigenes Schema (weicht von `adr/0043` und `architekturplan.md` 10 ab).

**A6 — Rolle `operator`.** `adr/0043` §7.1: aus der Konfiguration; den zweiten Faktor erzwingt Keycloak nur für Konten mit der Realm-Rolle `operator`.
1. **Beides verlangt:** `sub` in `EARTHX_OPERATORS` **und** Realm-Rolle `operator` im `id_token`; fehlt eines, Rolle `user` und eine Warnung im Log ohne Kennung (Empfehlung: kein Operator ohne zweiten Faktor durch einen vergessenen Schritt).
2. Nur die Liste (wie `adr/0043`).
3. Nur die Realm-Rolle.

**A7 — Konto-Konsole von Keycloak (F9).**
1. **Nicht verlinken und am Proxy sperren (`/auth/realms/earthx/account/*` → `404`); alles über Links mit `kc_action` von der Konto-Seite der App** (E-Mail, Passwort, Passkey anlegen; Passkey entfernen über `delete_credential` [S], prüft eine Probe; Liste der Passkeys über die Admin-API in `GET /account`); kein eigenes Theme nötig (Empfehlung: eine Oberfläche weniger mit Inline-Skripten unter der CSP, T17).
2. Eigenes Theme `earthx` für die Konsole (Eltern `keycloak.v3`, nur Farben und Logo) und Link von der Konto-Seite.
3. Konsole ohne eigenes Theme verlinken.

**A8 — Mails der App (F14 und Vorwarnung).** Zwei Mails haben heute keinen Absender: der Hinweis an die alte Adresse nach „E-Mail ändern“ (F14 = 1) und die Vorwarnung 30 Tage vor dem Löschen ruhender Konten (`adr/0043` §7.3). Keycloak 26.8.2 verschickt keine freie Mail [P\*, M6-17a F14]. Jeder Weg aus der App ist ein **neuer ausgehender Weg** und braucht deine Freigabe in `KLAERUNGEN.md` B8. **Gebaut wird nichts davon ohne Freigabe.**
1. **App über das SMTP-Relay (Port 587, StartTLS):** ein Modul `earthx.identity.mailer` mit `smtplib`, nur zu `EARTHX_SMTP_HOST` aus der Konfiguration, eigener Zugang beim Versanddienst (eigenes Secret, nicht das von Keycloak), Vertrag in `.importlinter` (`smtplib` nur dort); neue Ausnahme I15 in B8. Keycloak speichert dafür nur das Ereignis `UPDATE_EMAIL` 7 Tage (§3.10); `identity` liest es über die Admin-API. Texte knapp, ohne Link außer zur Plattform (Empfehlung, wenn es die Mails geben soll).
2. App über die HTTP-API des Versanddienstes durch `gateway` (Host in einer eigenen Liste, API-Schlüssel als Secret): kein neuer Client, aber `gateway` bekommt einen Zweck außerhalb der Datenquellen und einen Schlüssel (`KLAERUNGEN.md` B8: „Token-Logik ist nicht Teil des Gateways“).
3. **Keine Mails aus der App:** kein Hinweis an die alte Adresse (F14 wie Option 2 in M6-17a); ruhende Konten werden **nicht** gelöscht, bis ein Mailweg entschieden ist (§3.7).
4. Nur die Vorwarnung über Keycloak: `execute-actions-email` der Admin-API mit einem eigenen Text im Theme [S, ob eine leere Aktionsliste geht, prüft eine Probe]; kein Hinweis an die alte Adresse.

**A9 — Größere Blacklist (F2 = 2).** Aus SecLists am selben Commit wie heute (`145f1f45…`, Tag `2026.2`, MIT), auf 12 und mehr Zeichen gefiltert, klein geschrieben, ohne Doppel [M, 08.12.2026]:

| Datei in SecLists | Zeilen | davon ≥ 12 Zeichen | SHA-256 der Quelle | Herkunft der Daten |
|---|---|---|---|---|
| `Passwords/Common-Credentials/xato-net-10-million-passwords-1000000.txt` | 1 000 000 | 46 146 | `424a3e03…caf51` | Sammlung von Mark Burnett (2015) [S] |
| `Passwords/Common-Credentials/100k-most-used-passwords-NCSC.txt` | 99 840 | 1 259 | `c2e56968…576e0` | Liste des NCSC (UK) aus Have I Been Pwned [S] |

1. **`xato-net-…-1000000.txt`, gefiltert, als neue Datei neben der alten; der Realm nennt die neue** (Empfehlung; ~46 000 Zeilen, ~0,7 MB; Lizenz der Sammlung selbst [S], die Einstufung liegt bei dir).
2. NCSC-Liste, gefiltert (~1 300 Zeilen; Herkunft amtlich, Lizenz der Daten [S]).
3. Beide zusammen.
4. Bei der alten Liste bleiben (F2 = 1 rückwirkend).

**A10 — Was ohne Konto über die Kennung lesbar bleibt.** `adr/0043` §5.1: Status nur für den Eigentümer, „Ergebnis-Link und Permalink lesen: ja“.
1. **Nur der Eigentümer:** Status, Ereignisse, `DELETE`, `restore`, Ergebnisdokument (`/results`). **Mit Kennung lesbar:** Ergebnis-Link (`/results/{name}`, `303` zur signierten URL), Bündel (`GET /bundles/{id}`), Permalink (`GET`), Kacheln unter `/results/` (tiler). Der Ausgang zählt beim Eigentümer (Empfehlung: so teilt das Frontend heute).
2. Alles unter `/jobs/{id}` nur für den Eigentümer; geteilt wird nur über Permalinks und Kacheln.
3. Wie heute: die Kennung ist das Recht; nur `DELETE` und `restore` verlangen den Eigentümer.

**A11 — Fangwert für Logs von Keycloak (Platzhalter „keycloak log“).** In der CI läuft kein Keycloak.
1. **Erweiterung der Probe aus M6-17a** als `local-check`-Block in diesem Plan: Login mit einer Fangwert-Adresse, falsches Passwort, „E-Mail ändern“; Teil 3 sucht die Fangwerte in `docker logs` von `auth` und `proxy`. Braucht wieder die Ausnahme „Compose über `$dc` mit eigenem Projekt `earthx-auth-probe`“ wie in M6-17a, nur für diese Aufgabe (Empfehlung; prüft zugleich A7 `delete_credential` und, bei A8 = 4, `execute-actions-email`).
2. Der Platzhalter verweist auf die Probe Teil 3 von M6-17a (IP, Query, Code, Cookie), ohne Fangwert für E-Mail und Konto.
3. Platzhalter bleibt mit Verweis auf eine spätere Aufgabe.

**A12 — Wo liegt die Löschliste?** `adr/0043` §7.3: Nach jeder Wiederherstellung wird sie abgespielt. Sie liegt aber in derselben Datenbank, also kommt mit einem älteren Satz auch eine ältere Liste zurück.
1. **Nur in der Datenbank; die Runde gleicht täglich ab; die Lücke (Löschungen nach dem zurückgespielten Satz) steht im Handbuch §12.4 und schrumpft mit WAL vor Stufe 3 auf Minuten** (Empfehlung; in Stufe 2 hat nur Otto ein Konto).
2. Zusätzlich je Löschung eine kleine Datei mit den Hashes im Objektspeicher unter eigenem Präfix mit eigener Frist (≥ 30 Tage, Regel im Bucket durch Otto); die Runde liest sie nach einer Wiederherstellung mit.
3. Zusätzlich in einer Datei auf dem Server außerhalb der Sicherung (geht bei Verlust des Servers mit).

**A13 — Abmelden im IdP.** `adr/0043` §7.1: RP-initiated Logout; ohne `id_token_hint` zeigt Keycloak eine Rückfrage (Probe B10), und Tokens speichern wir nicht.
1. **`api` merkt sich die Sitzungskennung des IdP (`sid` aus dem `id_token`, kein Token) und beendet genau diese Sitzung über die Admin-API**; keine Weiterleitung, keine Rückfrage (Empfehlung).
2. Weiterleitung zur Abmeldeseite von Keycloak mit `client_id`; die Rückfrage bleibt.
3. Nur die Sitzung in `api` beenden; die des IdP läuft nach 30 min ohne Nutzung ab.

**A14 — Stufe-2-Liste `EARTHX_ACCOUNTS`.**
1. **Nach `sub` des IdP**, eingetragen von dir nach dem Anlegen in der Admin-Konsole (Empfehlung, §3.5).
2. Nach E-Mail-Adresse (lesbarer, aber eine Adresse ist änderbar und läge in `compose.env`).

---

## 9a. Antworten Ottos (08.12.2026)

| Nr. | Antwort | umgesetzt in |
|---|---|---|
| A1 | 1: zwei PRs wie §2 | §2 |
| A2 | 1: `PyJWT[crypto]`, nur `jwt.decode` mit `["RS256"]`, Schlüssel über `idp_client` | `identity/oidc.py`, `requirements.txt` |
| A3 | 1 mit Einschränkung: Der Schalter am Proxy kennt nur die Stufen **gesperrt** und `accounts`; `public` baut M6-12 Teil B, das erst mit gesetzten Rechtstexten startet. Otto schrieb „closed“; gelesen als die gesperrte Stufe, die in M6-12 und `adr/0043` `locked` heißt (Name bleibt `locked`, Rückfrage im PR); **bestätigt: `locked` (Otto, 08.12.2026)** | §3.5, §4.4 (PR 2) |
| A4 | 1: eigener Block `/account` im `Caddyfile` wie `/health` | `Caddyfile`, `test_proxy.py` |
| A5 | 1: Rolle `earthx_identity`, S24 `identity/db_password`, eigene `pgpass` nur für `api` | Migration 051, `deploy/identity/db.sh`, Compose |
| A6 | 1: Liste **und** Realm-Rolle | `identity/oidc.py`, Realm-Mapper |
| A7 | 1: Konsole nicht verlinken, am Proxy `404`; alles über `kc_action`. **Beleg zum Entfernen eines Passkeys** unten | `Caddyfile`, `GET /account` |
| A8 | 1: **I15 freigegeben (Otto, 08.12.2026)**, eng: nur `identity`, nur zum SMTP-Relay Port 587, eigener Zugang als Secret, nur feste Vorlagen ohne freien Text (Hinweis an die alte Adresse, Vorwarnung vor dem Löschen ruhender Konten); Nachtrag in `KLAERUNGEN.md` B8 und `CLAUDE.md` „Unverrückbar“; Test, dass `identity` nur dieses eine Ziel erreicht | `identity/mailer.py`, `.importlinter`, §3.12 |
| A9 | 1: Sammlung von Mark Burnett; Quelle unten | `deploy/auth/blacklist/` |
| A10 | 1 | PR 2 |
| A11 | 1: Erweiterung der Probe aus M6-17a mit der Ausnahme `$dc` | §5.1 (Block) |
| A12 | 1, dazu ein Schritt im Handbuch nach jeder Wiederherstellung: Löschanfragen seit der letzten Sicherung prüfen und erneut ausführen | `docs/betrieb.md` §12.4 |
| A13 | 1: `sid` und Admin-API | `identity/admin.py`, `POST /account/logout` |
| A14 | 1: nach `sub` | §3.5 |

**Beleg A7 — Passkey entfernen ohne Konsole** [P\*, Quelltext von Keycloak am Tag `26.8.2`, selbst gelesen 08.12.2026]:

- `AuthorizationEndpoint.performActionOnParameters`: ein `kc_action` mit Doppelpunkt wird geteilt, der Teil danach wird `kc_action_parameter` (`Constants.KC_ACTION_PARAMETER`). Der Link heißt also `kc_action=delete_credential:<Kennung des Credentials>`.
- `DeleteCredentialAction` (`PROVIDER_ID = "delete_credential"`, `InitiatedActionSupport.SUPPORTED`) liest diese Kennung, zeigt die Rückfrage `delete-credential.ftl` mit dem Namen des Passkeys und löscht ihn erst nach Bestätigung über `CredentialDeleteHelper.removeCredential`. Fehlt die Kennung oder gehört sie nicht dem Nutzer, bricht die Aktion ohne Löschung ab (`MISSING_CREDENTIAL_ID`, `CREDENTIAL_NOT_FOUND`).
- `CredentialDeleteHelper` löscht nur, was der Anbieter als entfernbar meldet; `WebAuthnPasswordlessCredentialProvider` meldet `removeable(true)`. Wer eine Stufe der Anmeldung (LoA) für den Typ braucht, muss mit dieser Stufe angemeldet sein; im Ablauf `earthx browser` ist keine Stufe gesetzt.
- Die Aktion `delete_credential` ist im Realm an (M6-17a). Die Kennungen und Namen der Passkeys liest `api` über die Admin-API (`GET /admin/realms/earthx/users/{sub}/credentials`) und baut je Passkey einen Link. Am echten Keycloak prüft es die Probe (§5.1, A11).

**Quelle A9 — Blacklist:** SecLists, Tag `2026.2`, Commit `145f1f45ba7bc5fd6b3966d3a79bf95654deb20e` (derselbe wie die Liste aus M6-17a), Datei `Passwords/Common-Credentials/xato-net-10-million-passwords-1000000.txt`, 1 000 000 Zeilen, SHA-256 `424a3e03a17df0a2bc2b3ca749d81b04e79d59cb7aeec8876a5a3f308d0caf51` [M]. Die Daten sind die Sammlung von Mark Burnett, 2015 von ihm als gemeinfrei veröffentlicht („Today I Am Releasing Ten Million Passwords“, Medium) [O, Angabe Otto 08.12.2026]; nur Passwörter, keine Benutzernamen. SecLists selbst steht unter MIT (Lizenztext schon im Ordner). Eingebunden als `xato-net-1000000-min12.txt`: nur Zeilen mit mindestens 12 Zeichen, klein geschrieben, ohne Doppel, in der Reihenfolge der Quelle; 46 146 Zeilen, SHA-256 `463363d6be260dec0b2bb9cbad7a808811cfadc55436afb245312f3c336528a1` [M]; keine Zeile mit der Form einer E-Mail- oder Web-Adresse [M]. Die alte Liste `10k-most-common.txt` bleibt für einen Release liegen, weil der Realm auf dem Server sie nennt, bis der `kcadm`-Schritt (§6) die neue einträgt; danach entfernt ein späterer PR sie.

## 9b. Antworten Ottos zu #552 (16.12.2026)

| Nr. | Antwort | umgesetzt in |
|---|---|---|
| Frage 1 | 1: Kette `EARTHX-SMTP` für alle Container; ohne Zugangsdaten kein Versand über das Relay, der Code ist durch `smtp-only-in-identity-mailer` begrenzt | §4.6, `deploy/firewall/docker-user.sh` |
| Frage 2 | 1: Cache-Treffer bei aufgebrauchtem Kontingent abgelehnt | §4.6, `jobs/limits.py` |
