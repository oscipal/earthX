# M6-17a — Identity-Provider im Betrieb

**Stand:** 05.12.2026, **Fassung 1** (Plan mit Fragen K1–K10 an Otto; noch nichts gebaut). **Aufgabe:** M6-17a = M6-17 PR 0 laut `docs/adr/0043-identitaet-und-konten.md` §10. **Stufe B**, genau ein Draft-PR ([#525](https://github.com/oscipal/earthX/pull/525)). Gebaut wird erst nach Ottos Antworten (§7).

**Grundlage:** `adr/0043` (§4.3, §4.7, §5.2, §7.1, §7.3, §7.4, §7.6, §8, §10, §11, §12, §13 „Probebetrieb“); `KLAERUNGEN.md` B8 (Nachtrag 2026-12-03, I13); `CLAUDE.md` „Unverrückbar“; M6-Plan `docs/plans/m6/m6-server-und-konten.md` §6; `docs/plans/m6/m6-14-datenschutz.md` (K9, K10, E11); `adr/0042` (§6.3, §6.4, §7.2, §11); `docs/betrieb.md` §4, §4.2, §9; `docs/go-live.md`; `compose.prod.yaml`; `deploy/proxy/` (`Caddyfile`, `check.sh`, `compose.check.yaml`); `deploy/firewall/docker-user.sh`; `deploy/check-secrets.sh`; `deploy/backup/`; `deploy/monitoring/watch.sh`; `deploy/release.sh`; `docs/lokale-pruefung.md`; Tests unter `backend/tests/` (`compose/test_compose_prod.py`, `compose/test_proxy.py`, `compose/test_proxy_csp_hosts.py`, `test_deploy_setup.py`, `test_deploy_check_secrets.py`, `test_deploy_backup.py`, `test_deploy_release.py`, `test_deploy_watch.py`).

**Grenzen:** kein Konto, kein Server, kein kostenpflichtiger Dienst; keine reale Quelle (`adr/0002`). Kein Secret, keine IP, kein Hostname des Servers, keine Domain, keine Konto-ID, keine E-Mail-Adresse, kein Name im Repo oder PR, nur Variablen. Keine IP, Query, Token oder Cookies in Logs. Keycloak verbindet sich nach außen nur zum Relay (I13). Nicht angefasst: `backend/earthx/` (`identity` kommt in M6-17b), `frontend/`, `CLAUDE.md`, `.importlinter`; unter `.github/` nur die neue Datei `.github/dependabot.yml` (Freigabe im Auftrag).

**Belegstufen** wie `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Primärquelle als Quelltext gelesen, **S** Vorwissen oder Suchtreffer, **A** eigene Ableitung. `quay.io` ist aus der Sitzung nicht erreichbar [M]; Docker Hub und Maven Central schon [M].

---

## 0. Kurzfassung

1. **Dienst `auth`** (Keycloak 26.8.2, neueste Fassung laut Maven Central [M]) nur in `compose.prod.yaml`, Image mit Tag und Digest, Grenzen 2 GB und 2 CPU, Healthcheck über die Management-Schnittstelle. Secrets kommen als Dateien; ein kleines Startskript schreibt Datenbank- und Admin-Passwort in eine Konfigurationsdatei im `tmpfs` des Containers, nie in die Umgebung (`adr/0042` §6.3). Das SMTP-Passwort liest Keycloak über seinen Datei-Vault.
2. **Datenbank `keycloak`** mit Rolle `keycloak` im vorhandenen Postgres, angelegt und mit Passwort versehen durch einen idempotenten Einmal-Schritt `auth-db` bei jedem Release; die Rolle darf nur ihre Datenbank. Die Sicherung aus M6-08 nimmt die Datenbank als zweiten Dump mit, der Restore-Test spielt beide ein.
3. **Proxy:** nach außen nur `/auth/realms/earthx/` und `/auth/resources/`; alles andere unter `/auth/` antwortet `404`, auch Realm `master` und `/auth/admin/`. Keycloak bekommt keine IP des Besuchers (Caddy entfernt `X-Forwarded-For` für `/auth/`). Kopfzeilen und CSP wie überall; der CSP-Test aus M6-12 Z13 bleibt grün.
4. **Netz und Firewall (I13):** zwei Netze. `auth` ist `internal` (Keycloak, Postgres, Proxy; später `api`), `auth-out` hat einen festen Bridge-Namen und nur Keycloak. `docker-user.sh` lässt aus `auth-out` nur TCP 587 zu den aufgelösten Adressen des Relays durch, alles andere wird protokolliert und abgewiesen (IPv4 und IPv6). Test im Netz-Namespace wie heute.
5. **Realm `earthx` als Datei** ohne Secrets: Registrierung aus, Bestätigung an, Sperre nach 10 Fehlversuchen (temporär, 1 bis 15 min, 12 h), Passwort ab 12 Zeichen mit Blacklist, nicht Benutzername oder E-Mail, Argon2; Profil nur E-Mail; Fristen nach §7.3 (Bestätigung 24 h, Zurücksetzen 30 min, IdP-Sitzung 30 min bzw. 10 h); Ereignisse aus; Clients `earthx-api` und `earthx-admin-api` ohne Secret; Passkeys freiwillig.
6. **Theme `earthx`** für Anmeldung und Mails: Farben der HUD-Tafeln, Logo aus `frontend/public/favicon.svg`, Name aus `EARTHX_PUBLIC_NAME` (über den Anzeigenamen des Realms).
7. **Secrets** (Datenbank, Admin, SMTP, Client, Dienstkonto) nur als Namen in `check-secrets.sh`, `docs/betrieb.md` §9.1 und den Compose-`secrets:`.
8. **Überwachung:** `auth` in die Dienstliste des Wächters und von `release.sh`; ein Befund „auth nicht gesund“ geht auf den kritischen Herzschlag (M6-09).
9. **Update-Weg:** `.github/dependabot.yml`, Ökosystem `docker-compose`, nur das Keycloak-Image (K9); Handbuch `docs/betrieb.md` §4.2 mit Update-Weg, 7-Tage-Frist und Sperre von `/auth/` als Notweg.
10. **Probebetrieb** (`adr/0043` §13) als zwei `local-check`-Blöcke mit eigenem Wegwerf-Projekt `earthx-auth-probe` (eigene Ports nur auf `127.0.0.1`, Mail-Fänger statt Relay, nichts aus Ottos Stack, am Ende `down -v`); Otto prüft im Browser Registrierung, Bestätigung, Zurücksetzen, Sperre, Passkey, Abmelden ohne `id_token_hint`, gleiche Antwort für unbekannte Adressen und Profil ohne Namen (§5).
11. **Nachträge** nach `adr/0043` „Betroffen“ und §11 (§3.11); `adr/0043` auf „angenommen“; M6-Plan §6: M6-17 geteilt in M6-17a und M6-17b.

---

## 1. Umfang

| Teil | Dateien |
|---|---|
| Plan, Log | dieser Plan; Zeilen in `docs/ENTSCHEIDUNGSLOG.md` |
| Dienst | `compose.prod.yaml` (Dienste `auth`, `auth-db`, Netze `auth`, `auth-out`, Secrets); neu `deploy/auth/start.sh` (Startskript), `deploy/auth/db.sh` (Einmal-Schritt) |
| Realm, Theme | neu `deploy/auth/realm/earthx-realm.json`, `deploy/auth/blacklist/` (K7), `deploy/auth/theme/earthx/` (`login/`, `email/`) |
| Proxy | `deploy/proxy/Caddyfile`; `deploy/proxy/check.sh` und `compose.check.yaml` (Pfade unter `/auth/`, Stand-in für Keycloak) |
| Firewall | `deploy/firewall/docker-user.sh`; Timer zum Nachführen nach K3 (`deploy/systemd/earthx-auth-egress.{service,timer}`, `deploy/setup.sh` installiert sie) |
| Secrets | `deploy/check-secrets.sh`; `.env.prod.example` (neue Einstellungen ohne Werte) |
| Sicherung | `deploy/backup/earthx-backup.sh`, `deploy/backup/pg-steps.sh` (zweite Datenbank, K8) |
| Betrieb | `deploy/release.sh` (`auth-db`, `auth` in der Liste), `deploy/monitoring/watch.sh` (`auth` in der Liste) |
| Update-Weg | neu `.github/dependabot.yml` |
| Probebetrieb | neu `deploy/auth/compose.probe.yaml` (Projekt `earthx-auth-probe`); Blöcke in §5 dieses Plans |
| Tests | §4 |
| Handbuch | `docs/betrieb.md` §4, §4.2 (neu ausgeführt), §9.1, §9.2, §9.3, §12 (Sicherung: zweite Datenbank), §13 (Wächter); `docs/go-live.md` (§6 dieses Plans) |
| Nachträge | §3.11 |

**Größe:** Der Richtwert von 400 Zeilen wird überschritten: geschätzt rund 300 Zeilen Code und Konfiguration, 250 Zeilen Tests, 200 Zeilen Realm und Theme (Daten), 250 Zeilen Dokumente und Nachträge, dazu die Blacklist (K7, eingebunden, nicht geschrieben). Otto hat genau einen PR verlangt; die Commits bleiben thematisch getrennt (Dienst, Datenbank und Sicherung, Proxy, Firewall, Realm und Theme, Secrets, Betrieb, Update-Weg, Probebetrieb, Dokumente).

---

## 2. Befund [P]

- `compose.prod.yaml`: ein eigener Dienst (`proxy`) außerhalb von `docker-compose.yml` ist vorgesehen (`OWN_SERVICES` in `test_compose_prod.py`); jeder Dienst mit Grenzen und Journal-Log; Secrets als Dateien unter `EARTHX_SECRETS_DIR`; Summe der Grenzen der Dauerläufer rund 50 GB. Die Tests verbieten heute Bridges mit eigenem Namen (`test_every_network_is_a_plain_bridge`), damit `br-+` in `docker-user.sh` jeden Container trifft.
- `deploy/proxy/Caddyfile`: alles außer `/health` und `/about/crawler` hinter Basic Auth; Kopfzeilen mit `defer`, CSP berichtend; Access-Log ohne Query, IP gekürzt. `check.sh` prüft, dass jeder Pfad außer den beiden offenen `401` gibt.
- `deploy/firewall/docker-user.sh`: aus `docker0` und `br-+` sind private Netze gesperrt, öffentliche Ziele offen (für `gateway`); eingehend nur 80/443. Test in `unshare -rn` (`test_deploy_setup.py`); `unshare -rn` geht in dieser Sitzung [M].
- `deploy/backup/`: ein Dump von `POSTGRES_DB` plus `pg_dumpall --globals-only --no-role-passwords`; der Restore-Test spielt genau diese eine Datenbank ein. Rollen kommen ohne Passwort zurück, darum setzt `auth-db` das Passwort bei jedem Lauf neu.
- `deploy/release.sh`: `LONG_RUNNING=(postgres api tiler worker harvester proxy)` mit `up --no-deps`; Einmal-Schritte `pgstac-migrate`, `catalog-load` vor dem Tausch. `watch.sh` hält dieselbe Liste (`test_deploy_watch.py`).
- `CLAUDE.md` nennt die Ausnahmen I13 und I14 schon; keine Änderung nötig.
- Keycloak 26.8.2 ist die neueste Fassung auf Maven Central [M]; auf Docker Hub zeigt `keycloak/keycloak:26.8.2` auf `sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3` (Stand 19.11.2026; der Tag wurde viermal neu gebaut, darum der Digest) [M]. `quay.io`, der Ort aus der Doku von Keycloak, ist aus der Sitzung nicht erreichbar [M].

---

## 3. Entwurf

### 3.1 Dienst `auth`

- **Image:** `quay.io/keycloak/keycloak:26.8.2@sha256:…` (K10). Kein eigenes Image: Ein Build in der CI hieße eine Änderung am Workflow `Release` (`.github/`, nicht freigegeben). Darum startet Keycloak mit `start` statt `start --optimized`; die Build-Optionen (`db=postgres`, `health-enabled`, `http-relative-path=/auth`) wendet der erste Start selbst an (rund 20–40 s länger [S]; prüft der Probebetrieb).
- **Grenzen:** `memory: 2g`, `cpus: "2"`; Heap nach Vorgabe von Keycloak 70 % der Grenze [P\*]. Summe der Dauerläufer von rund 50 auf 52 GB (`test_the_limits_fit_the_server` rechnet mit).
- **Start:** `deploy/auth/start.sh` (eingebunden, `entrypoint`) liest `/run/secrets/auth-db-password` und `/run/secrets/auth-admin-password`, schreibt `db-password=…` und `bootstrap-admin-password=…` mit `umask 077` in `/run/earthx-kc/keycloak.conf` (`tmpfs`) und startet `kc.sh start --config-file=… --import-realm`. Kein Secret in der Umgebung, in `docker inspect` oder in einer Befehlszeile. Der Bootstrap-Admin ist vorübergehend; Otto legt den dauerhaften Admin mit zweitem Faktor an und löscht ihn (§6).
- **Einstellungen** (Umgebung, keine Secrets): `KC_DB=postgres`, `KC_DB_URL_HOST=postgres`, `KC_DB_URL_DATABASE=keycloak`, `KC_DB_USERNAME=keycloak`, `KC_HTTP_RELATIVE_PATH=/auth`, `KC_HTTP_ENABLED=true` (TLS endet am Proxy), `KC_HOSTNAME=https://${EARTHX_DOMAIN}/auth`, `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true` (für `api` intern, M6-17b), `KC_PROXY_HEADERS=xforwarded`, `KC_HEALTH_ENABLED=true`, `KC_VAULT=file`, `KC_VAULT_DIR=/run/secrets/auth-vault`, `KC_LOG_CONSOLE_OUTPUT=json` ohne HTTP-Access-Log, `KC_BOOTSTRAP_ADMIN_USERNAME` aus `compose.env` (K6).
- **Healthcheck:** `bash` über `/dev/tcp` gegen `127.0.0.1:9000/health/ready` (das Image hat kein `curl` [S]); `restart: unless-stopped`; `depends_on: postgres` (gesund). Port 8080 nur in den Netzen; den Admin-Zugang regelt K6.
- **Logs:** Journal wie alle Dienste. Keycloak bekommt keine Besucher-IP (§3.3); Ereignis-Listener aus (§3.5). Den Fangwert-Test für Logs des IdP erweitert M6-16; hier prüft der Probebetrieb die Logs auf IP, Query, Code und Cookie (§5).

### 3.2 Datenbank und Sicherung (K8)

- **`auth-db`** (Image `EARTHX_IMAGE_POSTGRES`, hat `psql`; Einmal-Schritt wie `catalog-load`): legt Rolle `keycloak` (`LOGIN`, nicht Superuser) und Datenbank `keycloak` (Besitzer `keycloak`) an, wenn sie fehlen; setzt das Passwort aus der Datei neu (nach einer Wiederherstellung fehlt es, §2); `REVOKE CONNECT … FROM PUBLIC` auf beiden Datenbanken, `GRANT CONNECT` an die Rolle nur auf `keycloak`. Das Passwort liest `psql` selbst aus der Datei (`\set` mit Backticks), nie über die Befehlszeile; davor `SET log_min_error_statement = panic` und `VERBOSITY sqlstate`, damit ein Fehler den Wert weder ins Server-Log noch auf den Bildschirm schreibt.
- **`release.sh`:** `auth-db` nach dem Start von Postgres und vor dem Tausch (`dc run --rm --no-deps auth-db`); `auth` in `LONG_RUNNING`.
- **Sicherung:** `earthx-backup.sh` schreibt neben `db.dump.age.*` einen zweiten Satz `keycloak.dump.age.*`, wenn die Datenbank existiert; Manifest mit Zeilenzahlen je Datenbank; Restore-Test und `restore` spielen beide ein und vergleichen beide. Sets ohne zweiten Dump (vor M6-17a) bleiben lesbar.
- **Später (`adr/0043` §7.5):** Mit pgBackRest und WAL vor Stufe 3 sichert der Cluster beide Datenbanken; der zweite Dump bleibt bis dahin.

### 3.3 Proxy

```text
@auth_public path /auth/realms/earthx/* /auth/resources/*
handle @auth_public { reverse_proxy auth:8080 { header_up -X-Forwarded-For } }
handle /auth/* { respond 404 }   # auch /auth/admin/*, /auth/realms/master/*, /auth/.well-known/*
```

- Die Discovery liegt unter dem Realm (`/auth/realms/earthx/.well-known/openid-configuration`) und ist damit offen. Zu `/.well-known/` aus dem Auftrag: K4.
- **Ohne Besucher-IP:** Keycloak sieht als Absender den Proxy. Seine Sperre nach Fehlversuchen zählt je Konto, nicht je IP [P\*]; die Grenze je IP bleibt am Proxy (M6-12 §6.3). So landet keine IP in Sitzungen oder Logs des IdP (K10 in M6-14, T18). `X-Forwarded-Proto` und `-Host` bleiben.
- **Sperre:** `/auth/` liegt wie alles hinter der Basic Auth von heute. Für die Stufen aus M6-12 (`EARTHX_ACCESS`, noch nicht gebaut) folgt aus K2: `/auth/` bleibt zu bis `accounts` (M6-17b); Nachtrag in M6-12 §6.4.
- **Kopfzeilen:** HSTS, `nosniff`, Referrer, CSP (berichtend) setzt der Proxy auch auf `/auth/`; die eigene, erzwungene CSP von Keycloak (`frame-ancestors 'self'` u. a. [S]) bleibt daneben. `check.sh` bekommt einen Stand-in `auth` und prüft: offene Pfade erreichen ihn, `/auth/admin/`, `/auth/realms/master/`, `/auth/.well-known/`, `/auth/` und `/authx` nicht; `X-Forwarded-For` kommt nicht an; Kopfzeilen auf `/auth/`; der CSP-Teil (Z13) bleibt unverändert grün.

### 3.4 Netz und Firewall (I13, K3)

- **Netze:** `auth` mit `internal: true` (keine Route nach außen) für `auth`, `postgres`, `proxy`, ab M6-17b `api`; `auth-out` mit `com.docker.network.bridge.name: br-earthx-kc` nur für `auth`. Weil `auth` keinen Ausgang hat, kann der Gateway eines anderen Dienstes nie dort landen. Der Name beginnt mit `br-`, `br-+` deckt ihn weiter; der Test der Netze erlaubt genau diesen Namen.
- **`docker-user.sh`:** neue Kette `EARTHX-AUTH`, angesprungen aus `DOCKER-USER` für `-i br-earthx-kc` **vor** den allgemeinen Regeln: `-p tcp --dport 587 -d <adresse> -j RETURN` je Adresse des Relays, sonst Kette `EARTHX-AUTH-BLOCKED` (`LOG` mit Präfix `earthx-auth-blocked: `, 6/min, dann `REJECT`). IPv6: `auth-out` hat kein IPv6, die Kette weist dort alles ab.
- **Adressen des Relays** (K3, Empfehlung 1): `EARTHX_SMTP_HOST` aus `compose.env`; das Skript löst ihn beim Start von Docker auf (`getent ahostsv4`), nimmt nur öffentliche Adressen (keine aus `BLOCKED_V4`), und ein Timer (alle 15 min, als root) führt nur `EARTHX-AUTH` nach: neue Adressen zuerst einfügen, alte danach löschen, so fehlt nie eine gültige Regel. Leerer Host oder keine Antwort: Kette ohne Erlaubnis (Mail aus), Zeile ins Journal, der Rest der Firewall läuft weiter. Kein Hostname im Repo.
- **Test** (`unshare -rn`, `getent` per `PATH` ersetzt, Adressen aus `203.0.113.0/24`): Regeln für Docker-Start und Nachführen; zweimal gleiche Kette; private Antwort abgewiesen; leerer Host; Reihenfolge vor `EARTHX-EGRESS`; IPv6 weist ab.

### 3.5 Realm `earthx`

Datei `deploy/auth/realm/earthx-realm.json`, beim ersten Start importiert (`--import-realm` überspringt einen vorhandenen Realm [P\*]); spätere Änderungen nach K5. Platzhalter aus der Umgebung (`${EARTHX_DOMAIN}`, `${EARTHX_PUBLIC_NAME}` [P\*, Import-Doku]); kein Secret.

| Bereich | Wert | Quelle |
|---|---|---|
| Anmeldung | `registrationAllowed: false`, `registrationEmailAsUsername: true`, `loginWithEmailAllowed: true`, `duplicateEmailsAllowed: false`, `verifyEmail: true`, `resetPasswordAllowed: true`, `rememberMe: false`, `editUsernameAllowed: false` | §5.2 Stufe 2, K5 |
| Sperre | `bruteForceProtected: true`, `permanentLockout: false`, `failureFactor: 10`, `waitIncrementSeconds: 60`, `maxFailureWaitSeconds: 900`, `maxDeltaTimeSeconds: 43200` | §7.3 |
| Passwort | `length(12) and notUsername and notEmail and passwordBlacklist(…) and hashAlgorithm(argon2)` | §4.7, K7 |
| Fristen | Bestätigungslink 24 h, Link zum Zurücksetzen 30 min (je Aktion), `ssoSessionIdleTimeout` 30 min, `ssoSessionMaxLifespan` 10 h, Access-Token 5 min | §7.1, §7.3 |
| Profil | nur `username` (= E-Mail) und `email`; `firstName`, `lastName` entfernt | §7.1, K10 |
| Ereignisse | `eventsEnabled: false`, `adminEventsEnabled: false`, `eventsListeners: []` (der Standard-Listener `jboss-logging` schreibt IPs ins Log [S]) | §7.1, T18 |
| Pflichtaktionen | `VERIFY_EMAIL`, `UPDATE_PASSWORD`, Passkey anlegen an; `delete_account` aus (ein Löschweg über `api`, §7.3) | §4.6, §7.3 |
| Passkeys | WebAuthn passwortlos mit Vorschlag im Formular, RP-ID = Domain; freiwillig | §4.6 |
| Clients | `earthx-api`: vertraulich, Code-Flow mit PKCE `S256`, eine Rücksprung-Adresse `https://${EARTHX_DOMAIN}/account/callback`, Abmelde-Rücksprung `https://${EARTHX_DOMAIN}/`, keine Direct Grants, kein Implicit. `earthx-admin-api`: nur Dienstkonto mit `manage-users` und `view-users`. Beide **ohne Secret** in der Datei; die Werte setzt Otto mit M6-17b (§6) | §7.1, §7.3, T15, T19 |
| Sprache | K1 | — |
| Theme | `loginTheme`, `emailTheme`: `earthx`; Konto-Konsole Standard | §3.6 |
| SMTP | nicht in der Datei: Otto trägt Host, Benutzer, Absender aus `compose.env` und `${vault.smtp_password}` mit einem `kcadm`-Schritt ein (§6), Port 587, StartTLS | §7.6 |

Nicht in Keycloak, sondern in M6-17b (Aufräumrunde über die Admin-API): unbestätigte Konten nach 7 Tagen löschen, ruhende Konten nach 24 Monaten mit Vorwarnung (§7.3).

### 3.6 Theme `earthx`

`deploy/auth/theme/earthx/login/` (Eltern-Theme `keycloak.v2`): eine CSS-Datei mit den Farbtoken der HUD-Tafeln (dunkel, aus `frontend/src/index.css`), das Logo als Kopie von `frontend/public/favicon.svg`, die Überschrift aus dem Anzeigenamen des Realms (= `EARTHX_PUBLIC_NAME`). `email/` (Eltern-Theme `base`): Betreff und Text knapp, ein Link, kein Bild, kein Tracking (§7.6, T22). Kein Skript, keine fremde Quelle; die CSP berichtet, Verstöße zeigt der Probebetrieb in der Konsole des Browsers.

### 3.7 Secrets

| # | Datei unter `EARTHX_SECRETS_DIR` | Form | leer erlaubt | liest |
|---|---|---|---|---|
| S18 | `auth/db_password` | 32+ Zeichen `0-9a-f` | nein | `auth`, `auth-db` |
| S19 | `auth/admin_password` | 32+ Zeichen `0-9a-f`; nur für den ersten Start | nein | `auth` |
| S20 | `auth-vault/earthx_smtp__password` | eine Zeile (Schlüssel des Versanddienstes) | ja = keine Mail | `auth` (Vault) |
| S21 | `auth/client_secret` | 32+ Zeichen, ab M6-17b | ja | ab M6-17b `api` |
| S22 | `auth/service_secret` | 32+ Zeichen, ab M6-17b | ja | ab M6-17b `api` |

Neue Einstellungen in `compose.env` (keine Secrets): `EARTHX_SMTP_HOST`, `EARTHX_SMTP_USER`, `EARTHX_MAIL_FROM` (leer = keine Mail; alle drei mit S20 zusammen oder keiner) und nach K6 `EARTHX_AUTH_ADMIN_USER`. `check-secrets.sh` prüft Form, Rechte, „zusammen oder keiner“ und dass S18 ≠ Postgres-Passwort.

### 3.8 Überwachung

`auth` in `SERVICES` von `watch.sh` (gleiche Liste wie `release.sh`, Test hält sie gleich): nicht laufend oder nicht gesund = kritischer Befund auf `watch_critical` (M6-09). Dazu eine Warnung, wenn `EARTHX_SMTP_HOST` gesetzt ist, `EARTHX-AUTH` aber keine Erlaubnis hält (Relay nicht auflösbar) — der Wächter läuft als `earthx` und liest die Kette nicht; darum schreibt der Timer aus §3.4 eine Statusdatei, die der Wächter liest. Kein externer Monitor auf `/auth/`, solange es hinter Basic Auth liegt.

### 3.9 Update-Weg (K9)

`.github/dependabot.yml`: `package-ecosystem: docker-compose`, Verzeichnisse `/` und `/deploy/auth` (Probe-Datei), täglich, `allow` nur `quay.io/keycloak/keycloak`, ein PR je Fassung mit Tag und Digest. Dependabot liest Compose-Dateien mit Namen wie `compose.prod.yaml` [S]; ob es die Datei findet, sieht Otto nach dem Merge unter *Insights → Dependency graph → Dependabot* (§6). Ein Test hält das Image in `compose.prod.yaml` und `compose.probe.yaml` gleich.

### 3.10 Handbuch und Go-Live

`docs/betrieb.md` §4.2 bekommt: Update-Weg (PR von Dependabot → Review → CI → Deploy wie §4.1), Frist kritisch 7 Tage ab Meldung, hoch mit dem nächsten Release; Notweg ohne Patch (`/auth/` am Proxy sperren per PR, bestehende Sitzungen laufen weiter); Admin-Zugang (K6); Realm ändern (K5); Liste erlaubter Ziele lesen (`iptables -S EARTHX-AUTH`, Journal `earthx-auth-blocked`); Sicherung und Wiederherstellung der zweiten Datenbank. §9.1–§9.3: S18–S22 mit Anlegen und Rotation. Go-Live: §6.

### 3.11 Nachträge (`adr/0043` „Betroffen“, §11)

| Dokument | Nachtrag |
|---|---|
| `adr/0043` | Status „angenommen“ (Otto, Datum der Antworten); Verweis auf M6-17a/b |
| `architekturplan.md` 9, 10, 15.3 | `api` als BFF, Konten im IdP (Keycloak unter `/auth/`), Tabellen in Teil 2; IdP und Registrierungspflicht entschieden |
| `projektuebersicht.md` §6, §16 | Registrierungspflicht nach `adr/0043` §5.1; IdP entschieden |
| `adr/0034` §5.2, §10, F2 | Bindung V1, keine Übernahme anonymer Zeilen; Instanzschlüssel als Datei |
| `adr/0042` §5.5, §6.3, §11 | ECC vor der Bestellung (Verweis); Secrets S18–S22; Kosten plus Versanddienst und 2 GB für `auth` |
| M6-Plan §6 | M6-17 geteilt: M6-17a (dieser PR), M6-17b (= PR 1 und PR 2 aus `adr/0043` §10) als neue Zeilen |
| M6-12 §6.4 | `/auth/` bleibt bis `accounts` hinter der Sperre; `GET /account` statt `/about/access.json` |
| `docs/ENTSCHEIDUNGSLOG.md` | eine Zeile je Entscheidung (Plan; Antworten K1–K10) |

---

## 4. Tests

Alle ohne Netz und ohne Docker (die Sitzung hat keine Images); Keycloak selbst prüft nur der Probebetrieb.

| Datei | was |
|---|---|
| `compose/test_compose_prod.py` | `auth` und `auth-db` als eigene Dienste; Digest und Tag; Grenzen 2 GB/2 CPU, Summe passt; Journal; kein Secret in der Umgebung; Secrets nur als Dateien; Netze: `auth` intern, `auth-out` mit genau dem Namen `br-earthx-kc` und nur `auth` darin; kein anderer Dienst in `auth-out`; `proxy` und `postgres` in `auth`; `auth` nur in diesen beiden Netzen; Image gleich in der Probe-Datei; Fehlerfälle: zweiter Dienst in `auth-out`, Bridge-Name ohne `br-`, Tag ohne Digest |
| `compose/test_proxy.py` | Pfade unter `/auth/` (nur die zwei offen), `X-Forwarded-For` entfernt, Gleichlauf mit `check.sh` |
| `test_deploy_setup.py` | `docker-user.sh` im Namespace (§3.4) samt Fehlerfällen; Timer und Unit; `setup.sh` installiert sie |
| `test_deploy_check_secrets.py` | S18–S22 und die drei Einstellungen: fehlt, leer, Form, Rechte, „zusammen oder keiner“, gleiches Passwort wie Postgres, Wert in `compose.env` |
| `test_deploy_backup.py` | zweiter Dump mit und ohne Datenbank `keycloak`; alte Sets ohne zweiten Dump; Manifest |
| `test_deploy_release.py`, `test_deploy_watch.py` | Listen gleich, `auth-db` vor dem Tausch |
| neu `test_deploy_auth.py` | `start.sh` mit Stub für `kc.sh`: Werte nur in der Datei (0600), nie in Umgebung oder Argumenten, fehlende Datei bricht ab; `db.sh`: Passwort nicht in der Befehlszeile, `log_min_error_statement`; Realm-Datei: Werte der Tabelle §3.5, kein Secret, keine Adresse, kein Name, Platzhalter nur aus einer erlaubten Liste, Profil ohne Namen, Listener leer, Clients ohne Secret und mit genau einer Rücksprung-Adresse; Theme ohne fremde Hosts und ohne Skript; `dependabot.yml` nur Keycloak |

Dazu `ruff check backend`, `lint-imports`, `test_module_boundaries.py`, `shellcheck` 0.9.0 über alle geänderten Skripte (wie die CI).

---

## 5. Probebetrieb (`adr/0043` §13)

**Rahmen:** Ottos Rechner, Docker Desktop, PowerShell 5.1. Eigenes Projekt `earthx-auth-probe` aus `deploy/auth/compose.probe.yaml`: Postgres (`postgres:16-alpine`, Digest), Keycloak (Image wie `compose.prod.yaml`), Caddy mit der echten `Caddyfile` (Domain `http://localhost:18080`, Basic Auth `probe`/`probe` als Wegwerfwert), Mailpit als Mail-Fänger (`axllent/mailpit`, Digest). Ports nur auf `127.0.0.1`: 18080 (Proxy), 18025 (Mailpit), 18081 (Admin, falls K6 = 1). Keine Datei, kein Volume, kein Netz aus Ottos Stack; die Firewall prüft nur der Test (§4), unter Docker Desktop gibt es `DOCKER-USER` nicht.

**Über `http://localhost`:** Der Browser behandelt `localhost` als sicheren Kontext; Passkeys gehen dort ohne Zertifikat [S]. RP-ID ist `localhost`.

**Ausnahme von „kein up“:** Nur diese zwei Blöcke starten bzw. beenden ein Projekt, und nur `earthx-auth-probe` (Auftrag Otto). Die Vorprüfung von `local-check.ps1` lehnt Zeilen mit `compose … up/down` ab; die Blöcke rufen Compose darum über eine Variable mit festem Projektnamen auf. Das steht im Block als Kommentar, damit Otto es vor dem J/N sieht. Damit der Stack nach dem Rückweg des Skripts auf `main` weiterläuft, kopiert der erste Block die nötigen Dateien nach `$out` und startet von dort.

**Blöcke** (kommen mit dem Bau in diesen Abschnitt, Aufruf dann mit PR-Nummer):

1. `m6-17a-probe-start`: Dateien nach `$out\probe`, Digests von `quay.io` und Docker Hub vergleichen (K10), `up -d --wait`, Realm mit `kcadm` für die Probe öffnen (Registrierung an, SMTP auf Mailpit ohne TLS), dann automatische Prüfungen mit je einer Zeile `ok`/`FEHLER`: Startdauer; Discovery `200` mit `issuer` `…/auth/realms/earthx`; `/auth/resources/…` `200`; `404` für `/auth/admin/`, `/auth/realms/master/`, `/auth/.well-known/`, `/auth/`; Kopfzeilen; Realm-Werte aus §3.5 per `kcadm get` (Fristen, Sperre, Passwortregel, Listener, Profil ohne Namen). Der Stack läuft danach weiter.
2. Otto im Browser (unten).
3. `m6-17a-probe-end`: Mailpit-API (Anzahl Mails je Empfänger, Links je Mail, keine Bilder), Sperrstatus des Probekontos, Logs von Keycloak und Caddy nach IP, Query, `code=`, `session_state`, Cookie und Passwort durchsuchen, dann `down -v` und Kontrolle, dass kein Container, Volume oder Netz des Projekts übrig ist.

**Browser, Schritt für Schritt** (Adressen nur `localhost`; Mail-Adressen `a@probe.invalid` und `b@probe.invalid`, die es nirgends gibt):

| # | Otto tut | erwartet | Zeile zurück |
|---|---|---|---|
| B1 | `http://localhost:18080/auth/realms/earthx/account` öffnen, Basic Auth `probe`/`probe` | Anmeldeseite mit Logo, Farben, Name `Probe.Name` | `B1 theme: ja/nein` |
| B2 | „Register“: `a@probe.invalid`, Passwort `kurz` | Fehler Mindestlänge; Formular ohne Vor- und Nachname | `B2 policy: ja/nein; name-fields: none/<welche>` |
| B3 | Passwort mit 12+ Zeichen, das die E-Mail enthält; dann `password12345` (Blacklist, K7); dann ein gutes | erst Fehler (E-Mail), dann Fehler (Blacklist), dann Seite „Verify email“ | `B3 notEmail: ja/nein; blacklist: ja/nein; verify-page: ja/nein` |
| B4 | `http://localhost:18025`: Mail öffnen, Link klicken | eine Mail, ein Link, Konto-Konsole öffnet | `B4 mail: <anzahl>; links: <anzahl>; verified: ja/nein` |
| B5 | Konto-Konsole „Personal info“ | nur E-Mail, kein Name | `B5 profile: email-only/<felder>` |
| B6 | „Signing in“ → Passkey anlegen (Windows Hello), abmelden, mit Passkey anmelden | Anmeldung ohne Passwort | `B6 passkey: ja/nein` |
| B7 | abmelden; „Forgot password“ für `b@probe.invalid`, dann für `a@probe.invalid` | dieselbe Meldung für beide; Mailpit zeigt nur eine neue Mail (an `a`) | `B7 same-text: ja/nein; mails-b: 0/<n>` |
| B8 | Link aus der Mail, neues Passwort setzen, anmelden | geht | `B8 reset: ja/nein` |
| B9 | abmelden; elfmal falsches Passwort für `a@probe.invalid`, dann das richtige | ab dem 11. Versuch dieselbe Meldung wie bei falschem Passwort, auch mit richtigem Passwort; nach rund 1 min geht es wieder | `B9 lock-text-same: ja/nein; unlock-after-wait: ja/nein` |
| B10 | `http://localhost:18080/auth/realms/earthx/protocol/openid-connect/logout?client_id=earthx-api` (ohne `id_token_hint`) | Seite mit Rückfrage „Do you want to log out?“, nach „Logout“ abgemeldet | `B10 logout-confirm: ja/nein` |
| B11 | F12 → Konsole auf den Seiten B1–B9 | CSP-Meldungen (berichtend) | `B11 csp-reports: <anzahl>` und die Direktiven, ohne Adressen |

**Rückgabe an die Sitzung:** die Zeilen B1–B11 und die Datei `lauf.txt` beider Blöcke (nur `ok`/`FEHLER`, Zahlen, Fassung, Digests). Keine Screenshots, keine Adressen außer `localhost`, keine Passwörter.

**Grün** heißt: alle Zeilen `ok`, B1–B10 wie erwartet, B11 notiert (die CSP wird erst mit M5-45 erzwungen; Verstöße kommen als Aufgabe dorthin). Erst dann ist M6-17a „fertig“.

---

## 6. Go-Live-Schritte (neu in `docs/go-live.md`)

| Phase | Schritt |
|---|---|
| P3 (Secrets) | S18, S19 mit `openssl rand -hex 32`; S20–S22 leer anlegen; `EARTHX_SMTP_*`, `EARTHX_MAIL_FROM` leer; `check-secrets.sh` |
| P4 (erster Deploy) | `auth-db` und `auth` laufen mit (K2 = 1); `dc ps auth` gesund; `iptables -S EARTHX-AUTH` endet mit dem Sprung zur Sperre; durch den Proxy `/auth/admin/` `404` |
| P5 (Sicherung) | erster Satz enthält `keycloak.dump.age.*`; Restore-Test meldet beide Datenbanken |
| nach dem Merge | Dependabot findet `compose.prod.yaml` (*Insights → Dependency graph → Dependabot*); Advisories von Keycloak abonnieren (GitHub *Watch → Custom → Security alerts* am Repo von Keycloak) |
| neu P8 (Teil 2, vor M6-17b live) | Admin über den Weg aus K6: dauerhaften Admin mit TOTP anlegen, Bootstrap-Admin löschen; Versanddienst: Konto, Domain mit SPF, DKIM, DMARC (§7.6), Werte in `compose.env` und S20, SMTP mit `kcadm` eintragen, Testmail an die eigene Funktionsadresse; Timer der Liste erlaubter Ziele aktiv, Zeile `earthx-auth-blocked` nur bei Absicht; Client-Secrets S21, S22 mit M6-17b |

Rückweg je Schritt: Dienst stoppen (`dc stop auth`) lässt die Plattform unberührt; Datenbank bleibt.

---

## 7. Fragen an Otto

Antwort genügt als Zahl je Frage, z. B. „K1 = 1, K2 = 1 …“.

**K1 — Sprache des Realms.** Projektregel „Oberflächentexte nur Englisch“ (Log 22.09.2026, 08.10.2026; Rechtstexte S6 = 2); `adr/0043` §10 nennt für den Realm Englisch und Deutsch.
1. **Nur Englisch** (Empfehlung): wie die übrige Oberfläche und die Rechtstexte; keine Sprachwahl auf der Anmeldeseite, Mails englisch. Nachtrag in `adr/0043` §10.
2. Englisch und Deutsch mit Sprachwahl (Keycloak bringt Deutsch mit); weicht von der Projektregel ab.
3. Englisch, Deutsch erst mit den deutschen Rechtstexten (falls der Rechtsrat sie verlangt).

**K2 — Ab wann läuft `auth` auf dem Server?**
1. **Ab dem nächsten Deploy immer** (Empfehlung): `/auth/` bleibt bis `EARTHX_ACCESS=accounts` (M6-17b) hinter der Sperre, also für Besucher unerreichbar; Go-Live Teil 1 bekommt vier kurze Schritte (§6). Einfach, im Betrieb laufend geprüft; kostet 2 GB Grenze.
2. Schalter `EARTHX_AUTH=on|off` in `compose.env`, Vorgabe `off`: `release.sh`, Wächter und `check-secrets.sh` richten sich danach. Go-Live Teil 1 unverändert, dafür mehr Bedingungen im Code.

**K3 — Liste erlaubter Ziele nachführen** (Adressen des Relays können wechseln).
1. **Auflösen beim Start von Docker und alle 15 min per Timer** (Empfehlung): Host als Einstellung, nur öffentliche Adressen; ein Wechsel stört Mails höchstens 15 min.
2. Feste Netze des Anbieters als Liste in `compose.env`, von Otto gepflegt; ein Wechsel sperrt Mails, bis Otto nachträgt.
3. Port 587 zu jeder öffentlichen Adresse (einfach, aber nicht „nur zum Relay“ wie I13).

**K4 — `/.well-known/` aus dem Auftrag.** Keycloak unter `/auth` bedient `/auth/.well-known/` (Metadaten nach RFC 8414 mit eingeschobenem Pfad) [P\*, `reverseproxy.adoc`]; die OIDC-Discovery liegt unter `/auth/realms/earthx/`. Die Wurzel `/.well-known/` gehört dem Proxy (ACME, später `security.txt`).
1. **Nur `/auth/realms/earthx/` und `/auth/resources/` offen**, `/auth/.well-known/` `404` (Empfehlung): `api` und Browser brauchen es nicht.
2. Dazu `/auth/.well-known/` offen.
3. Wurzel `/.well-known/` an Keycloak (nicht empfohlen).

**K5 — Änderungen am Realm nach dem ersten Import.** `--import-realm` überspringt einen vorhandenen Realm; `--override` würde ihn samt Konten neu anlegen.
1. **Import beim ersten Start; jede spätere Änderung ändert die Datei und bringt im selben PR einen `kcadm`-Schritt für `docs/betrieb.md` §4.2**, den Otto nach dem Deploy ausführt (Empfehlung für jetzt: wenige Änderungen erwartet, kein weiterer Dienst).
2. Eigenes Skript mit `kcadm` bei jedem Release, das Einstellungen, Profil, Clients und Pflichtaktionen aus Dateien angleicht (Datei bleibt Wahrheit; rund 120 Zeilen mehr in diesem PR).
3. `keycloak-config-cli` als Einmal-Schritt (weiteres Image mit Digest und Update-Weg).

**K6 — Admin-Zugang** (Realm `master`, nie über den Proxy).
1. **Port 8080 von `auth` nur auf `127.0.0.1:18081` des Servers, Zugang über SSH-Tunnel** (Empfehlung, wie `adr/0043` §4.7); Admin-Konsole im Browser; der Test erlaubt genau diese Ausnahme vom „kein Port“.
2. Kein Port; nur `kcadm.sh` im Container (`dc exec auth …`). Kleinere Fläche, aber keine Konsole.

**K7 — Blacklist häufiger Passwörter** (Keycloak bringt keine Liste mit [S]).
1. **Liste der 10 000 häufigsten Passwörter aus SecLists (MIT-Lizenz) im Repo** unter `deploy/auth/blacklist/` mit Lizenzhinweis (Empfehlung; rund 80 KB).
2. Ohne Blacklist, nur Länge 12, nicht Benutzername und nicht E-Mail.
3. Andere Liste nach Ottos Wahl.

**K8 — Wo liegt die Datenbank von Keycloak?**
1. **Eigene Datenbank `keycloak` mit eigener Rolle, Sicherung mit zweitem Dump** (Empfehlung, wie `adr/0043`): getrennt von der Plattform; ein Restore der Plattform nach einer Migration (`docs/betrieb.md` §4.1, Stufe 3) setzt keine Konten zurück.
2. Schema `keycloak` in der Datenbank der Plattform: Sicherung unverändert, aber jeder Restore der Plattform setzt auch die Konten zurück.

**K9 — Welche Images bekommt Dependabot?**
1. Nur Keycloak (Auftrag).
2. **Keycloak und Caddy** (Empfehlung): Caddy steht als einziger Dienst im Netz; dieselbe Datei, eine Zeile mehr in `allow`; `compose.check.yaml` zieht mit.
3. Alle Images mit Digest (dazu Beszel, Mailpit, Postgres der Probe).

**K10 — Herkunft des Images.**
1. **`quay.io/keycloak/keycloak`** (Empfehlung; Ort laut Doku von Keycloak). Der Digest stammt von Docker Hub [M]; der Block `m6-17a-probe-start` vergleicht beide und bricht bei Ungleichheit ab.
2. `docker.io/keycloak/keycloak` (aus der Sitzung geprüft; Konto `keycloak` auf Docker Hub).

---

## 8. Offen, nicht in diesem PR

- **M6-17b:** `identity`, Routen `/account/…`, Client-Secrets in `api`, Vertrag in `.importlinter` (I14), `api` ins Netz `auth`, Aufräumrunde (unbestätigt 7 Tage, ruhend 24 Monate), Stufe `accounts`.
- **M6-16:** Fangwert-Test über die Logs des IdP.
- **M5-45:** CSP erzwingen, dabei die Seiten unter `/auth/` (T17).
- **Ob Keycloak beim Export Passwort-Hashes mitnimmt** (`adr/0043` §13): nicht für den Betrieb nötig; prüft ein späterer Wechsel.
- **Versanddienst:** Konto, DNS und AV-Vertrag macht Otto (Phase P8); Logfrist prüft M6-14 (A15).
