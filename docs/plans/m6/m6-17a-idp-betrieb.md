# M6-17a — Identity-Provider im Betrieb

**Stand:** 07.12.2026, **Fassung 2**: gebaut nach Ottos Antworten zu K1–K10 (§7) und F1–F5 (§7a, F4 und F5 nachgebaut); Probe 5 grün, Hinweis zu B5 behoben, CI grün: fertig (§5.4); F6–F14 sind beantwortet (§7a; F13 und F14 zu Ottos Vorgabe vom 05.12.2026, beantwortet 07.12.2026); der Digest von `quay.io` ist gepinnt. Fassung 1 vom selben Tag war der Plan mit den Fragen. **Aufgabe:** M6-17a = M6-17 PR 0 laut `docs/adr/0043-identitaet-und-konten.md` §10. **Stufe B**, genau ein Draft-PR ([#525](https://github.com/oscipal/earthX/pull/525)).

**Grundlage:** `adr/0043` (§4.3, §4.7, §5.2, §7.1, §7.3, §7.4, §7.6, §8, §10, §11, §12, §13 „Probebetrieb“); `KLAERUNGEN.md` B8 (Nachtrag 2026-12-03, I13); `CLAUDE.md` „Unverrückbar“; M6-Plan `docs/plans/m6/m6-server-und-konten.md` §6; `docs/plans/m6/m6-14-datenschutz.md` (K9, K10, E11); `adr/0042` (§6.3, §6.4, §7.2, §11); `docs/betrieb.md` §4, §4.2, §9; `docs/go-live.md`; `compose.prod.yaml`; `deploy/proxy/` (`Caddyfile`, `check.sh`, `compose.check.yaml`); `deploy/firewall/docker-user.sh`; `deploy/check-secrets.sh`; `deploy/backup/`; `deploy/monitoring/watch.sh`; `deploy/release.sh`; `docs/lokale-pruefung.md`; Tests unter `backend/tests/` (`compose/test_compose_prod.py`, `compose/test_proxy.py`, `compose/test_proxy_csp_hosts.py`, `test_deploy_setup.py`, `test_deploy_check_secrets.py`, `test_deploy_backup.py`, `test_deploy_release.py`, `test_deploy_watch.py`).

**Grenzen:** kein Konto, kein Server, kein kostenpflichtiger Dienst; keine reale Quelle (`adr/0002`). Kein Secret, keine IP, kein Hostname des Servers, keine Domain, keine Konto-ID, keine E-Mail-Adresse, kein Name im Repo oder PR, nur Variablen. Keine IP, Query, Token oder Cookies in Logs. Keycloak verbindet sich nach außen nur zum Relay (I13). Nicht angefasst: `backend/earthx/` (`identity` kommt in M6-17b), `frontend/`, `CLAUDE.md`, `.importlinter`; unter `.github/` nur die neue Datei `.github/dependabot.yml` (Freigabe im Auftrag, bestätigt mit K9) und drei Platzhalter in `.github/workflows/ci.yml` (F7 = 1).

**Änderungen gegenüber Fassung 1** (beim Bau und nach dem Review, keine neue Entscheidung außer F1–F5 in §7a, beantwortet 05.12.2026):

- **`auth-db` ist kein Compose-Dienst**, sondern das Skript `deploy/auth/db.sh`, das `release.sh` mit `dc exec -T postgres bash -s` im laufenden Postgres-Container ausführt. Dort liegt die Datei des Passworts schon, `psql` verbindet über den lokalen Socket; kein weiterer Dienst, kein Netz, kein Image. `REVOKE CONNECT … FROM PUBLIC` auf beiden Datenbanken; ein eigenes `GRANT CONNECT` braucht es nicht, der Besitzer darf verbinden.
- **`auth` läuft als `user: "0"`** wie jeder Leser einer Secret-Datei von `earthx` (Modus 0600); Keycloak liest die Passwörter über `start.sh`, nie aus der Umgebung.
- **Admin:** K6 = 1 umgesetzt als Port `127.0.0.1:18081` und `KC_HOSTNAME_ADMIN=http://localhost:18081/auth`; der Bootstrap-Admin heißt fest `bootstrap-admin` (keine Einstellung `EARTHX_AUTH_ADMIN_USER`). Für `operator` verlangt der eigene Anmelde-Ablauf `earthx browser` nach dem Passwort einen zweiten Faktor, Security Key (WebAuthn) oder TOTP (`adr/0043` I3, K6).
- **Healthcheck nur mit `bash`:** das Image hat kein `curl` und nicht sicher `grep`; geprüft wird die Statuszeile (`200`), nicht ein Wort im Rumpf.
- **Ein Knoten:** `KC_CACHE=local`. Mit `start` bildete Keycloak sonst einen Cluster-Cache, öffnete einen Port dafür und schriebe die Adressen der Container ins Log [S].
- **Herkunft des Images (K10 = 1):** `quay.io/keycloak/keycloak:26.8.2@sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3`, gepinnt am 05.12.2026 nach Ottos Pull von `quay.io` (erster Start der Probe). Der Digest ist derselbe wie der in Fassung 1 von Docker Hub gelesene: Ein Digest ist der Hash des Inhalts, und Keycloak veröffentlicht denselben Index in beiden Registries [A]. Maßgeblich ist der Pull von `quay.io`; die Quelle im Compose ist `quay.io`.
- **Sicherung:** die Zeilen der zweiten Datenbank stehen im selben Manifest mit Präfix `keycloak:`; dazu `meta auth_parts` und `auth_toc_entries`. Ein Set ohne diese Zeilen (vor M6-17a) bleibt lesbar, eines, dessen Manifest Teile nennt, die fehlen, gilt als unvollständig. Eine Datenbank `keycloak` ohne Tabelle (nach `auth-db`, vor dem ersten Start von Keycloak) bleibt aus dem Satz, statt die ganze Sicherung scheitern zu lassen. `restore` lehnt jede schon vorhandene Datenbank `keycloak` ab: ihre Rolle hielte das Einspielen der Rollen an.
- **`release.sh`** zieht `auth` mit dem Proxy, führt `db.sh` vor `pgstac-migrate` aus und tauscht `auth` mit den Dauerläufern, aber nur, wenn die `compose.prod.yaml` des Checkouts `auth` kennt: Der Rückweg zu einem Release vor M6-17a bleibt möglich (den verwaisten Container `auth` entfernt Otto dann, `docs/betrieb.md` §4.2). `defines` liest nur den Block `services:`, ein Netz `auth` zählt nicht. Ohne die Statusdatei der Firewall (`setup.sh` seit M6-17a nicht gelaufen) bricht der Deploy vor jedem Pull ab, damit Keycloak nie unter den allgemeinen Regeln läuft.
- **Wächter:** die Statusdatei `/run/earthx-auth-egress` schreibt `docker-user.sh --relay`; der Wächter warnt, wenn sie fehlt, nicht lesbar, älter als 60 min ist oder 0 Adressen meldet, solange `EARTHX_SMTP_HOST` gesetzt ist. Die Datei wird nur ersetzt, wenn sie eine normale Datei ist (ein Test hatte `/dev/null` der Sitzung ersetzt; behoben). Antwortet der Name des Relays beim Nachführen gar nicht, bleiben die Freigaben der letzten Antwort stehen; eine geänderte oder geleerte Einstellung entfernt sie. Nach F4 meldet die Datei auch `resolvers=<zahl>`; der Wächter warnt bei 0 Resolvern.
- **Speicher:** Die Summe der Grenzen samt größtem Einmal-Schritt steigt auf 56,5 GB, es bleiben 7,5 GB statt der 8 GB, die der Test bisher für System und Page-Cache forderte. Der Test fordert jetzt 7 GB (F1 = 1).
- **DNS für Keycloak (F4 = 1):** `EARTHX-AUTH` lässt, solange eine Adresse des Relays erlaubt ist, zusätzlich UDP und TCP 53 zu den Resolvern des Servers zu, nichts sonst. Die Resolver liest `docker-user.sh` wie Docker aus `/etc/resolv.conf`, hinter dem Stub `127.0.0.53` von systemd-resolved aus `/run/systemd/resolve/resolv.conf`; nur öffentliche IPv4-Adressen, nie aus dem Repo. Nachgeführt mit dem Relay (beim Start von Docker und alle 15 min). Nachtrag `KLAERUNGEN.md` B8 zu I13; Tests in `test_deploy_setup.py`.
- **Dump vor neuem Image von Keycloak (F5 = 1):** Unterscheidet sich das Image von `auth` zwischen laufender und neuer Fassung, schreibt `release.sh deploy` vor `auth-db` einen `pg_dump -Fc` der Datenbank `keycloak` in den eigenen Ordner `/var/lib/earthx/release/dumps/keycloak/`, Name `<JJJJMMTT>T<hhmmss>Z_<commit>.dump` (beim Schreiben `….dump.partial`), also genau das Muster von `deploy/dump-prune.sh` aus M6-16 ([#527](https://github.com/oscipal/earthX/pull/527), L8); ohne Dump kein Release. Höchstens zwei solche Dumps, keiner älter als 14 Tage, getrennt gezählt von den Dumps vor Migrationen in `dumps/` (darum der eigene Ordner: im selben Ordner zählte `dump-prune.sh` beide Arten zusammen, und am Namen wäre nicht zu sehen, welche Datenbank ein Dump enthält). `release.sh` räumt den Ordner bei jedem Deploy; die tägliche Frist ohne Deploy hält der zweite Aufruf von `dump-prune.sh` mit `EARTHX_DUMPS=/var/lib/earthx/release/dumps/keycloak` in `earthx-harvest-prune.service` (F12, §7a; mit #527 in `main`). `release.sh rollback` und der automatische Rückweg lassen `auth` auf seinem Image, wenn der Rückweg über einen Wechsel des Images ginge. Rückweg nach einem fehlerhaften Update im Handbuch (`docs/betrieb.md` §4.2): `auth` stoppen, diesen Dump einspielen, dann das alte Image per Revert-PR.
- **Update-Weg (K9 = 2):** Keycloak und Caddy; Dependabot liest die Compose-Dateien in `/`, `/deploy/auth` (Probe) und `/deploy/proxy` (`compose.check.yaml`).
- **Probebetrieb:** drei Teile statt zwei (§5); Keycloak bekommt in der Probe keinen Port, `kcadm` läuft im Container; drei Hilfsskripte unter `deploy/auth/probe/`. Der Passkey wird über `kc_action` angelegt statt über die Konto-Konsole, weil diese hinter der Basic Auth vermutlich nicht geht (B12, F3). Nach dem Review: Teil 1 prüft auch Volumes und Netze; der Check des Proxys läuft im eigenen Wegwerf-Projekt `earthx-auth-probe-check`, das Teil 3 mit entfernt; Teil 3 räumt auch ohne die Dateien von Teil 1 auf und löscht die Kopie erst, wenn nichts übrig ist.
- **Nach dem zweiten Probestart (05.12.2026):**
  - *Registrierung:* Keycloak 26.8.2 zeigt mit `verifyEmail: true` kein Passwortfeld im Formular; das Passwort setzt man nach dem Link der Mail auf der Seite „Update password“, mit derselben Richtlinie [P\*, `RegistrationPassword`]. Die Probe prüft jetzt diesen Ablauf (`probe/check.sh`, B2–B4); ob er so bleibt, fragt F6 (§7a).
  - *Sicherheits-Kopfzeilen:* Antworten, die Caddy für einen Fehler einer Route selbst schreibt (401 der Basic Auth, 404 einer fehlenden Datei, 502 ohne Dienst), liefen am Block `header { defer … }` vorbei, ohne Kopfzeilen und mit `Server: Caddy` [P\*, `server.go`]. Die Kopfzeilen stehen jetzt in einem Snippet, das die Site zweimal setzt: früh vor jeder Route und verzögert beim Schreiben, damit ein gleichnamiger Kopf von `api`, `tiler` oder Keycloak ersetzt und nicht verdoppelt wird. Kein `handle_errors`: Caddy protokolliert einen behandelten 502 nur auf Debug-Stufe.
  - *Stand-in für Keycloak im Proxy-Check:* Die Site hieß nach ihrer Adresse (`http://127.0.0.4:8080`); der Proxy reicht aber `Host: localhost` weiter, keine Route passte, und Caddy antwortete mit leerem 200 [P\*, `routes.go`]. Daher die vier Zeilen „200 statt auth“ und „bekommen []“ in Probe 2. Stand-in und Relay bedienen jetzt jeden Host auf ihrem Port, gebunden an ihre Adresse; ein Test hält das fest.
  - *Proxy-Check:* busybox `wget` bricht bei Status ab 400 ab, bevor es die Kopfzeilen liest [P\*, `wget.c`]; die Prüfung der Kopfzeilen auf `/auth/admin/` (404) konnte so nie bestehen. `deploy/proxy/check.sh` liest Kopfzeilen jetzt über ein Relay (eine weitere Caddy im Container, gibt Status und Kopfzeilen der geprüften Antwort als 200 weiter) und prüft sie auch auf 401, 404 einer fehlenden Datei, 404 unter `/auth/` und 502.
- **Nach dem dritten Probestart (05.12.2026):**
  - *Sicherheits-Kopfzeilen, zweiter Anlauf:* Die 12 Abweichungen auf 401, 404 und 502 blieben, weil Caddy jeden `header`-Block mit einer Löschung (`-Server`) von selbst verzögert [P\*, `headers/caddyfile.go`]; der „frühe“ Block war damit auch verzögert. Das Snippet enthält jetzt nur die Kopfzeilen, `-Server` steht allein im verzögerten Block. Auf den Fehlerantworten, die Caddy selbst schreibt, bleibt damit `Server: Caddy` (ohne Fassung): Caddy setzt den Kopf vor jedem Handler [P\*, `server.go`], und ohne Verzögerung lässt die Caddyfile keine Löschung zu (F11). Der Proxy-Check sah den Kopf bisher gar nicht, weil das Relay ihn mitlöschte; es meldet ihn jetzt in `X-Check-Server`.
  - *IP-Treffer in den Logs:* Teil 3 zählte 29 Adressen in den Logs von `auth` und `proxy` (0 im Access-Log), ohne zu zeigen, wo. Teil 3 beschreibt jetzt jede Fundstelle ohne Adresse (§5.3). Vermutung [A], nicht belegt: Fehlermeldungen von Caddy zu Upstreams, die es in der Probe nicht gibt (`api`, `tiler`), mit der Adresse des DNS von Docker oder eines Containers; die zählen jetzt als „Dienst“, nicht als FEHLER.
  - *Theme:* Name in der Schreibweise der App (keycloak.v2 setzt die Überschrift in Großbuchstaben, B1); Rot nur noch für Fehlermeldungen (die Erfolgsmeldung war rot, B7). Test in `test_deploy_auth.py`.
  - *E-Mail ändern (B5):* Keycloak 26.8.2 hat die Aktion `UPDATE_EMAIL` standardmäßig an (Feature `update-email`, Typ DEFAULT [P\*, `Profile$Feature`]); deshalb zeigt „Update profile“ die Adresse nicht. Die Probe prüft sie jetzt mit U6 (B5); ob M6-17b sie anbietet, fragt F8.
  - *Dumps von Keycloak (Abstimmung mit M6-16, [#527](https://github.com/oscipal/earthX/pull/527)):* eigener Ordner `dumps/keycloak/`, Namen im Muster von `deploy/dump-prune.sh` (Zeile F5 oben, F12).
- **Nach dem vierten Probestart (05.12.2026):**
  - *Relay des Proxy-Checks:* Fehlt der Kopf `Server` in der Antwort, ersetzt Caddy den Platzhalter `{rp.header.Server}` nicht, und das Relay meldete ihn wörtlich (6 FEHLER) [P\*, `replacer.go`: `ReplaceKnown` lässt Unbekanntes stehen]. Das Relay hat jetzt zwei Handler, einen für Antworten ohne `Server` (Antwort-Matcher `header !Server`) und einen mit, und meldet `X-Check-Server-Present: no/yes`; fehlt diese Meldung, ist das FEHLER. Tests in `test_proxy.py` führen `secure` aus `check.sh` mit fehlendem, vorhandenem, falschem und wörtlichem Kopf aus.
  - *`UPDATE_EMAIL` war aus (B5, U6 kam mit `kc_action_status=error` zurück):* Ohne Liste im Realm legt Keycloak seine Pflichtaktionen beim Import selbst an, `UPDATE_EMAIL` aber ausgeschaltet; mit Liste nimmt es nur die Liste [P\*, `DefaultRequiredActions`, `DefaultExportImportManager`]. Der Realm führt jetzt alle Pflichtaktionen von 26.8.2 mit Keycloaks eigenen Namen, Prioritäten und Zuständen, nur `UPDATE_EMAIL` an (F8 = 1). `setup.sh` der Probe prüft die Aktionen, auf die sie baut; Test in `test_deploy_auth.py`.
  - *IP-Treffer:* Alle 29 waren Versionsnummern, keine Adressen: der Pfad von Java im Feld `processName` (`…openjdk-21.0.9.0.10…`, 28-mal) und die Fassung von Quarkus in der Startmeldung. Teil 3 zählt vier Zahlen mitten in einer längeren Kette nicht mehr und wertet die nach `Quarkus` als Version (kein FEHLER, beschrieben).
- **Nach Ottos Vorgabe vom 05.12.2026 (Adresse zweimal, frische Anmeldung vor dem Ändern):**
  - *Frische Anmeldung vor `UPDATE_EMAIL`:* Der Realm setzt in der Konfiguration der Aktion `max_auth_age` auf `0`. Keycloak 26.8.2 liest den Wert je Aktion (`RequiredActionProvider.getMaxAuthAge`, Javadoc: „0 means that re-authentication is always requested“) und verlangt beim Aufruf mit `kc_action` eine neue Anmeldung, wenn `auth_time + max_auth_age` vor jetzt liegt (`OIDCLoginProtocol.isReAuthRequiredForKcAction`, geprüft in `CookieAuthenticator`) [P\*]; die anderen Aktionen behalten Keycloaks 300 s. Die neue Anmeldung läuft durch `earthx browser`: Formular mit Passwort, der Benutzername steht fest. Wer einen Passkey hat, bekommt dort auch den Passkey angeboten [P\*, `UsernamePasswordForm.isConditionalPasskeysEnabled`]; „nur mit Passwort“ fragte F13; Antwort 1: so gelassen. `setup.sh` der Probe liest den Wert über die Admin-API zurück; Test in `test_deploy_auth.py`.
  - *Adresse zweimal (Registrierung und `UPDATE_EMAIL`):* ein Skript als Datei des Themes, `deploy/auth/theme/earthx/login/resources/js/earthx-email-confirm.js`, eingebunden über `scripts=` in `theme.properties`; keycloak.v2 lädt es als `<script src>` aus den Ressourcen des Themes [P\*, `template.ftl`], kein Inline-Skript (T17), kein überschriebenes Template, keine Erweiterung in Java. Es fügt auf den Formularen `kc-register-form` und `kc-update-email-form` nach dem Feld Email ein Feld „Confirm email“ ein und hält das Absenden bei ungleicher Eingabe an, mit der Meldung „Email addresses do not match“ (Groß- und Kleinschreibung und Leerzeichen am Rand zählen nicht; Keycloak speichert Adressen klein). Das Feld hat keinen `name`, der Browser schickt es nicht, Keycloak sieht es nie; „Cancel“ auf der Seite von `UPDATE_EMAIL` vergleicht nicht. Bestätigung per Link bei der Registrierung und an die neue Adresse bei `UPDATE_EMAIL` bleiben wie gebaut. **Zweck des zweiten Felds ist Schutz vor Tippfehlern; die Sicherheit tragen Passwort und Bestätigungsmail.** Ohne JavaScript fehlt das zweite Feld, die Formulare gehen wie bisher. Tests in `test_deploy_auth.py` (Datei, Einbindung, kein Template, keine Erweiterung, Feld ohne Namen, Meldung); im Browser geprüft mit Chromium an Nachbauten beider Formulare im Markup von keycloak.v2 (die CI der Tests hat keinen Browser), am echten Keycloak in Probe 5 (B2, B5). `probe/check.sh` prüft, dass die Registrierung das Skript lädt.
  - *Hinweis an die alte Adresse:* geht in Keycloak 26.8.2 ohne Erweiterung in Java nicht. `UPDATE_EMAIL` schickt nur den Link an die neue Adresse (`EmailTemplateProvider.sendEmailUpdateConfirmation`); Keycloaks Listener `email` kennt `UPDATE_EMAIL` nicht (`EmailEventListenerProviderFactory.SUPPORTED_EVENTS`: Anmeldefehler, Passwort, OTP, Credentials) und schriebe ohnehin an die aktuelle Adresse [P\*]. Nicht gebaut; F14 = 1: der Hinweis kommt mit M6-17b aus der App (§8).
- **Nach dem fünften Probestart (07.12.2026):**
  - *E-Mail ändern (B5):* Keycloak füllt das Feld von `UPDATE_EMAIL` mit der aktuellen Adresse (oder der noch nicht bestätigten neuen) [P\*, `UpdateEmail.requiredActionChallenge`]; neben dem leeren zweiten Feld las sich das wie „alte Adresse bestätigen“. Das Skript des Themes leert das Feld dort und beschriftet die Felder „New email“ und „Confirm new email“ (Otto: leer lassen oder als „New email“ beschriften; beides, weil es zusammen klarer ist). Schickt Keycloak die Seite mit einem Fehler zur eingegebenen Adresse zurück (`input-error-email`), bleibt die Eingabe stehen. Die Registrierung bleibt unverändert. Test in `test_deploy_auth.py`, Chromium an den Nachbauten wie oben; am echten Keycloak nicht mehr geprüft (klein, Otto: „gern in diesem PR“).

**Belegstufen** wie `adr/0042`: **M** in dieser Sitzung gemessen, **P** im Repo gelesen, **P\*** Primärquelle als Quelltext gelesen, **S** Vorwissen oder Suchtreffer, **A** eigene Ableitung. `quay.io` ist aus der Sitzung nicht erreichbar [M]; Docker Hub und Maven Central schon [M].

---

## 0. Kurzfassung

1. **Dienst `auth`** (Keycloak 26.8.2, neueste Fassung laut Maven Central [M]) nur in `compose.prod.yaml`, Image von `quay.io` mit Digest (gepinnt nach Ottos Pull, 05.12.2026), Grenzen 2 GB und 2 CPU, Healthcheck über die Management-Schnittstelle. Secrets kommen als Dateien; ein kleines Startskript schreibt Datenbank- und Admin-Passwort in eine Konfigurationsdatei im `tmpfs` des Containers, nie in die Umgebung (`adr/0042` §6.3). Das SMTP-Passwort liest Keycloak über seinen Datei-Vault.
2. **Datenbank `keycloak`** mit Rolle `keycloak` im vorhandenen Postgres, angelegt und mit Passwort versehen durch das idempotente Skript `deploy/auth/db.sh`, das `release.sh` bei jedem Release im Postgres-Container ausführt; die Rolle darf nur ihre Datenbank. Die Sicherung aus M6-08 nimmt die Datenbank als zweiten Dump mit, der Restore-Test spielt beide ein.
3. **Proxy:** nach außen nur `/auth/realms/earthx/` und `/auth/resources/`; alles andere unter `/auth/` antwortet `404`, auch Realm `master` und `/auth/admin/`. Keycloak bekommt keine IP des Besuchers (Caddy entfernt `X-Forwarded-For` für `/auth/`). Kopfzeilen und CSP wie überall; der CSP-Test aus M6-12 Z13 bleibt grün.
4. **Netz und Firewall (I13):** zwei Netze. `auth` ist `internal` (Keycloak, Postgres, Proxy; später `api`), `auth-out` hat einen festen Bridge-Namen und nur Keycloak. `docker-user.sh` lässt aus `auth-out` nur TCP 587 zu den aufgelösten Adressen des Relays durch, alles andere wird protokolliert und abgewiesen (IPv4 und IPv6). Test im Netz-Namespace wie heute.
5. **Realm `earthx` als Datei** ohne Secrets: Registrierung aus, Bestätigung an, Sperre nach 10 Fehlversuchen (temporär, 1 bis 15 min, 12 h), Passwort ab 12 Zeichen mit Blacklist, nicht Benutzername oder E-Mail, Argon2; Profil nur E-Mail; Fristen nach §7.3 (Bestätigung 24 h, Zurücksetzen 30 min, IdP-Sitzung 30 min bzw. 10 h); Ereignisse aus; Clients `earthx-api` und `earthx-admin-api` ohne Secret; Passkeys freiwillig.
6. **Theme `earthx`** für Anmeldung und Mails: Farben der HUD-Tafeln, Logo aus `frontend/public/favicon.svg`, Name aus `EARTHX_PUBLIC_NAME` (über den Anzeigenamen des Realms).
7. **Secrets** (Datenbank, Admin, SMTP, Client, Dienstkonto) nur als Namen in `check-secrets.sh`, `docs/betrieb.md` §9.1 und den Compose-`secrets:`.
8. **Überwachung:** `auth` in die Dienstliste des Wächters und von `release.sh`; ein Befund „auth nicht gesund“ geht auf den kritischen Herzschlag (M6-09).
9. **Update-Weg:** `.github/dependabot.yml`, Ökosystem `docker-compose`, Keycloak und Caddy (K9 = 2); Handbuch `docs/betrieb.md` §4.2 mit Update-Weg, 7-Tage-Frist und Sperre von `/auth/` als Notweg.
10. **Probebetrieb** (`adr/0043` §13) als zwei `local-check`-Blöcke mit Browser-Schritten dazwischen, mit eigenem Wegwerf-Projekt `earthx-auth-probe` (eigene Ports nur auf `127.0.0.1`, Mail-Fänger statt Relay, nichts aus Ottos Stack, am Ende `down -v`); Otto prüft im Browser Registrierung, Bestätigung, Zurücksetzen, Sperre, Passkey, Abmelden ohne `id_token_hint`, gleiche Antwort für unbekannte Adressen und Profil ohne Namen (§5).
11. **Nachträge** nach `adr/0043` „Betroffen“ und §11 (§3.11); `adr/0043` auf „angenommen“; M6-Plan §6: M6-17 geteilt in M6-17a und M6-17b.

---

## 1. Umfang

| Teil | Dateien |
|---|---|
| Plan, Log | dieser Plan; Zeilen in `docs/ENTSCHEIDUNGSLOG.md` |
| Dienst | `compose.prod.yaml` (Dienst `auth`, Netze `auth`, `auth-out`, Secrets); neu `deploy/auth/start.sh` (Startskript), `deploy/auth/db.sh` (Rolle und Datenbank, aus `release.sh`) |
| Realm, Theme | neu `deploy/auth/realm/earthx-realm.json`, `deploy/auth/blacklist/` (K7), `deploy/auth/theme/earthx/` (`login/`, `email/`) |
| Proxy | `deploy/proxy/Caddyfile`; `deploy/proxy/check.sh` und `compose.check.yaml` (Pfade unter `/auth/`, Stand-in für Keycloak) |
| Firewall | `deploy/firewall/docker-user.sh`; Timer zum Nachführen nach K3 (`deploy/systemd/earthx-auth-egress.{service,timer}`, `deploy/setup.sh` installiert sie) |
| Secrets | `deploy/check-secrets.sh`; `.env.prod.example` (neue Einstellungen ohne Werte) |
| Sicherung | `deploy/backup/earthx-backup.sh`, `deploy/backup/pg-steps.sh` (zweite Datenbank, K8) |
| Betrieb | `deploy/release.sh` (`auth-db`, `auth` in der Liste), `deploy/monitoring/watch.sh` (`auth` in der Liste) |
| Update-Weg | neu `.github/dependabot.yml` (Keycloak und Caddy) |
| Probebetrieb | neu `deploy/auth/compose.probe.yaml` (Projekt `earthx-auth-probe`), `deploy/auth/probe/` (`setup.sh`, `check.sh`, `accounts.sh`); Blöcke in §5 dieses Plans |
| Tests | §4 |
| Handbuch | `docs/betrieb.md` §4, §4.2 (neu ausgeführt), §9.1, §9.2, §9.3, §12 (Sicherung: zweite Datenbank), §13 (Wächter); `docs/go-live.md` (§6 dieses Plans) |
| Nachträge | §3.11 |

**Größe:** Der Richtwert von 400 Zeilen wird deutlich überschritten: gebaut rund 2 400 Zeilen außerhalb von `docs/` und der Blacklist (davon gut die Hälfte Tests, rund 250 Zeilen Realm und Theme als Daten, rund 250 Zeilen Probe), dazu die Dokumente und die Blacklist (K7, 10 001 Zeilen, eingebunden, nicht geschrieben). Die Schätzung der Fassung 1 lag zu tief, vor allem bei Tests, Sicherung und Probe. Otto hat genau einen PR verlangt; die Commits bleiben thematisch getrennt (Dienst, Datenbank und Sicherung, Proxy, Firewall, Realm und Theme, Secrets, Betrieb, Update-Weg, Probebetrieb, Dokumente).

---

## 2. Befund [P]

- `compose.prod.yaml`: ein eigener Dienst (`proxy`) außerhalb von `docker-compose.yml` ist vorgesehen (`OWN_SERVICES` in `test_compose_prod.py`); jeder Dienst mit Grenzen und Journal-Log; Secrets als Dateien unter `EARTHX_SECRETS_DIR`; Summe der Grenzen der Dauerläufer rund 50 GB. Die Tests verbieten heute Bridges mit eigenem Namen (`test_every_network_is_a_plain_bridge`), damit `br-+` in `docker-user.sh` jeden Container trifft.
- `deploy/proxy/Caddyfile`: alles außer `/health` und `/about/crawler` hinter Basic Auth; Kopfzeilen mit `defer`, CSP berichtend; Access-Log ohne Query, IP gekürzt. `check.sh` prüft, dass jeder Pfad außer den beiden offenen `401` gibt.
- `deploy/firewall/docker-user.sh`: aus `docker0` und `br-+` sind private Netze gesperrt, öffentliche Ziele offen (für `gateway`); eingehend nur 80/443. Test in `unshare -rn` (`test_deploy_setup.py`); `unshare -rn` geht in dieser Sitzung [M].
- `deploy/backup/`: ein Dump von `POSTGRES_DB` plus `pg_dumpall --globals-only --no-role-passwords`; der Restore-Test spielt genau diese eine Datenbank ein. Rollen kommen ohne Passwort zurück, darum setzt `auth-db` das Passwort bei jedem Lauf neu.
- `deploy/release.sh`: `LONG_RUNNING=(postgres api tiler worker harvester proxy)` mit `up --no-deps`; Einmal-Schritte `pgstac-migrate`, `catalog-load` vor dem Tausch. `watch.sh` hält dieselbe Liste (`test_deploy_watch.py`).
- `CLAUDE.md` nennt die Ausnahmen I13 und I14 schon; keine Änderung nötig.
- Keycloak 26.8.2 ist die neueste Fassung auf Maven Central [M]; auf Docker Hub zeigt `keycloak/keycloak:26.8.2` auf `sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3` (Repository `keycloak/keycloak` auf Docker Hub, Stand 19.11.2026; der Tag wurde viermal neu gebaut, darum der Digest) [M]. Nach K10 = 1 gilt `quay.io`; dieser Digest wird nicht verwendet. `quay.io`, der Ort aus der Doku von Keycloak, ist aus der Sitzung nicht erreichbar [M]; den Digest liefert Teil 1 der Probe.

---

## 3. Entwurf

### 3.1 Dienst `auth`

- **Image:** `quay.io/keycloak/keycloak:26.8.2` mit Digest aus Ottos Pull von `quay.io` (K10 = 1). Kein eigenes Image: Ein Build in der CI hieße eine Änderung am Workflow `Release` (`.github/`, nicht freigegeben). Darum startet Keycloak mit `start` statt `start --optimized`; die Build-Optionen (`db=postgres`, `health-enabled`, `http-relative-path=/auth`) wendet der erste Start selbst an (rund 20–40 s länger [S]; prüft der Probebetrieb).
- **Grenzen:** `memory: 2g`, `cpus: "2"`; Heap nach Vorgabe von Keycloak 70 % der Grenze [P\*]. Summe der Grenzen samt größtem Einmal-Schritt 56,5 GB (`test_the_limits_fit_the_server`, F1).
- **Start:** `deploy/auth/start.sh` (eingebunden, `entrypoint`) liest `/run/secrets/auth-db-password` und `/run/secrets/auth-admin-password`, schreibt `db-password=…` und `bootstrap-admin-password=…` mit `umask 077` in `/run/earthx-kc/keycloak.conf` (`tmpfs`) und startet `kc.sh --config-file=… start --import-realm` (`--config-file` gehört vor den Befehl; dahinter bricht Keycloak mit „Unknown option“ ab, Probe 05.12.2026). Kein Secret in der Umgebung, in `docker inspect` oder in einer Befehlszeile. Der Bootstrap-Admin ist vorübergehend; Otto legt den dauerhaften Admin mit zweitem Faktor an und löscht ihn (§6).
- **Einstellungen** (Umgebung, keine Secrets): `KC_DB=postgres`, `KC_DB_URL_HOST=postgres`, `KC_DB_URL_DATABASE=keycloak`, `KC_DB_USERNAME=keycloak`, `KC_HTTP_RELATIVE_PATH=/auth`, `KC_HTTP_ENABLED=true` (TLS endet am Proxy), `KC_HOSTNAME=https://${EARTHX_DOMAIN}/auth`, `KC_HOSTNAME_BACKCHANNEL_DYNAMIC=true` (für `api` intern, M6-17b), `KC_PROXY_HEADERS=xforwarded`, `KC_HEALTH_ENABLED=true`, `KC_VAULT=file`, `KC_VAULT_DIR=/run/secrets/auth-vault`, `KC_LOG_CONSOLE_OUTPUT=json` ohne HTTP-Access-Log, `KC_BOOTSTRAP_ADMIN_USERNAME=bootstrap-admin`, `KC_HOSTNAME_ADMIN=http://localhost:18081/auth` (K6 = 1).
- **Healthcheck:** nur `bash` über `/dev/tcp` gegen `127.0.0.1:9000/health/ready`, gewertet wird die Statuszeile `200` (das Image hat kein `curl` und nicht sicher `grep` [S]); `KC_CACHE=local` (ein Knoten); `restart: unless-stopped`; `depends_on: postgres` (gesund). Port 8080 nur in den Netzen und auf `127.0.0.1:18081` des Servers für den SSH-Tunnel (K6 = 1).
- **Logs:** Journal wie alle Dienste. Keycloak bekommt keine Besucher-IP (§3.3); Ereignis-Listener aus (§3.5). Den Fangwert-Test für Logs des IdP erweitert M6-16; hier prüft der Probebetrieb die Logs auf IP, Query, Code und Cookie (§5).

### 3.2 Datenbank und Sicherung (K8)

- **`deploy/auth/db.sh`** (läuft im Postgres-Container, `psql` über den lokalen Socket): legt Rolle `keycloak` (`LOGIN`, nicht Superuser) und Datenbank `keycloak` (Besitzer `keycloak`) an, wenn sie fehlen; setzt das Passwort aus der Datei neu (nach einer Wiederherstellung fehlt es, §2); `REVOKE CONNECT … FROM PUBLIC` auf beiden Datenbanken; die Rolle verbindet als Besitzer nur zu `keycloak`. Das Passwort liest `psql` selbst aus der Datei (`\set` mit Backticks), nie über die Befehlszeile; davor `SET log_min_error_statement = panic` und `VERBOSITY sqlstate`, damit ein Fehler den Wert weder ins Server-Log noch auf den Bildschirm schreibt.
- **`release.sh`:** Schritt `auth-db` nach dem Start von Postgres und vor `pgstac-migrate` (`dc exec -T postgres bash -s < deploy/auth/db.sh`); `auth` in `LONG_RUNNING`; beides nur, wenn der Checkout `auth` kennt.
- **Sicherung:** `earthx-backup.sh` schreibt neben `db.dump.age.*` einen zweiten Satz `keycloak.dump.age.*`, wenn die Datenbank existiert (`pg-steps.sh exists`); Manifest mit Zeilenzahlen je Datenbank (Präfix `keycloak:`); Restore-Test und `restore` spielen beide ein, zählen und prüfen beide (`pg_amcheck`). Sets ohne zweiten Dump (vor M6-17a) bleiben lesbar.
- **Später (`adr/0043` §7.5):** Mit pgBackRest und WAL vor Stufe 3 sichert der Cluster beide Datenbanken; der zweite Dump bleibt bis dahin.
  **Nachtrag M6-23 (18.12.2026, W6 = 1):** Der zweite Dump bleibt **dauerhaft**, auch mit pgBackRest: Der nächtliche Dump ist der
  zweite Weg neben dem WAL-Archiv, mit eigenem Werkzeug, eigenem Schlüssel und eigenem Bucket (`docs/plans/m6/m6-23-sicherung-wal.md` §6).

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
- **Resolver (F4 = 1, §7a):** solange eine Adresse des Relays erlaubt ist, je öffentlichem IPv4-Resolver des Servers `-p udp` und `-p tcp --dport 53 -j RETURN`; gelesen aus der Konfiguration des Rechners, nachgeführt wie die Adressen des Relays.
- **Test** (`unshare -rn`, `getent` per `PATH` ersetzt, Adressen aus `203.0.113.0/24`): Regeln für Docker-Start und Nachführen; zweimal gleiche Kette; private Antwort abgewiesen; leerer Host; Reihenfolge vor `EARTHX-EGRESS`; IPv6 weist ab.

### 3.5 Realm `earthx`

Datei `deploy/auth/realm/earthx-realm.json`, beim ersten Start importiert (`--import-realm` überspringt einen vorhandenen Realm [P\*]); spätere Änderungen nach K5. Platzhalter aus der Umgebung (`${EARTHX_DOMAIN}`, `${EARTHX_PUBLIC_NAME}` [P\*, Import-Doku]); kein Secret.

| Bereich | Wert | Quelle |
|---|---|---|
| Anmeldung | `registrationAllowed: false`, `registrationEmailAsUsername: true`, `loginWithEmailAllowed: true`, `duplicateEmailsAllowed: false`, `verifyEmail: true`, `resetPasswordAllowed: true`, `rememberMe: false`, `editUsernameAllowed: false` | §5.2 Stufe 2, K5 |
| Sperre | `bruteForceProtected: true`, `permanentLockout: false`, `failureFactor: 10`, `waitIncrementSeconds: 60`, `maxFailureWaitSeconds: 900`, `maxDeltaTimeSeconds: 43200` | §7.3 |
| Passwort | `length(12) and notUsername and notEmail and passwordBlacklist(10k-most-common.txt) and hashAlgorithm(argon2)` | §4.7, K7 |
| Blacklist (K7 = 1) | SecLists, Tag `2026.2` (Commit `145f1f45ba7bc5fd6b3966d3a79bf95654deb20e`), Datei `Passwords/Common-Credentials/10k-most-common.txt`, MIT-Lizenz (Copyright (c) 2018 Daniel Miessler), SHA-256 `68782d6a4a19a4768d5f15dd66bd534e7a33055cc755411e33f16d18c50fdcce`, 10 001 Zeilen; Lizenztext daneben in `LICENSE-SecLists.txt`. Nur 10 Einträge haben 12 oder mehr Zeichen (F2) | K7 |
| Fristen | Bestätigungslink 24 h, Link zum Zurücksetzen 30 min (je Aktion), `ssoSessionIdleTimeout` 30 min, `ssoSessionMaxLifespan` 10 h, Access-Token 5 min | §7.1, §7.3 |
| Profil | nur `username` (= E-Mail) und `email`; `firstName`, `lastName` entfernt | §7.1, K10 |
| Ereignisse | `eventsEnabled: false`, `adminEventsEnabled: false`, `eventsListeners: []` (der Standard-Listener `jboss-logging` schreibt IPs ins Log [S]) | §7.1, T18 |
| Pflichtaktionen | `VERIFY_EMAIL`, `UPDATE_PASSWORD`, Passkey anlegen an; `delete_account` aus (ein Löschweg über `api`, §7.3); `UPDATE_EMAIL` an mit `max_auth_age` `0` (F8 = 1, Vorgabe 05.12.2026) | §4.6, §7.3 |
| Passkeys | WebAuthn passwortlos mit Vorschlag im Formular, RP-ID = Domain; freiwillig | §4.6 |
| `operator` | Anmelde-Ablauf `earthx browser`: Cookie, sonst Formular; danach für die Rolle `operator` (Bedingung `conditional-user-role`) ein zweiter Faktor, Security Key oder TOTP | I3, K6 |
| Clients | `earthx-api`: vertraulich, Code-Flow mit PKCE `S256`, eine Rücksprung-Adresse `https://${EARTHX_DOMAIN}/account/callback`, Abmelde-Rücksprung `https://${EARTHX_DOMAIN}/`, keine Direct Grants, kein Implicit. `earthx-admin-api`: nur Dienstkonto mit `manage-users` und `view-users`. Beide **ohne Secret** in der Datei; die Werte setzt Otto mit M6-17b (§6) | §7.1, §7.3, T15, T19 |
| Sprache | nur Englisch (K1 = 1): `internationalizationEnabled: false`, `supportedLocales: [en]` | K1, Projektregel |
| Theme | `loginTheme`, `emailTheme`: `earthx`; Konto-Konsole Standard | §3.6 |
| SMTP | nicht in der Datei: Otto trägt Host, Benutzer, Absender aus `compose.env` und `${vault.smtp_password}` mit einem `kcadm`-Schritt ein (§6), Port 587, StartTLS | §7.6 |

Nicht in Keycloak, sondern in M6-17b (Aufräumrunde über die Admin-API): unbestätigte Konten nach 7 Tagen löschen, ruhende Konten nach 24 Monaten mit Vorwarnung (§7.3).

### 3.6 Theme `earthx`

`deploy/auth/theme/earthx/login/` (Eltern-Theme `keycloak.v2`): eine CSS-Datei mit den Farbtoken der HUD-Tafeln (dunkel, aus `frontend/src/index.css`), das Logo als Kopie von `frontend/public/favicon.svg`, die Überschrift aus dem Anzeigenamen des Realms (= `EARTHX_PUBLIC_NAME`). `email/` (Eltern-Theme `base`): Betreff und Text knapp, ein Link, kein Bild, kein Tracking (§7.6, T22). Ein Skript als Datei des Themes, `js/earthx-email-confirm.js`: das zweite Feld für die Adresse bei Registrierung und `UPDATE_EMAIL` (Vorgabe 05.12.2026, oben). Zweck des zweiten Felds ist Schutz vor Tippfehlern; die Sicherheit tragen Passwort und Bestätigungsmail. Kein Inline-Skript, keine fremde Quelle; die CSP berichtet, Verstöße zeigt der Probebetrieb in der Konsole des Browsers.

### 3.7 Secrets

| # | Datei unter `EARTHX_SECRETS_DIR` | Form | leer erlaubt | liest |
|---|---|---|---|---|
| S18 | `auth/db_password` | 32+ Zeichen `0-9a-f` | nein | `auth`, `auth-db` |
| S19 | `auth/admin_password` | 32+ Zeichen `0-9a-f`; nur für den ersten Start | nein | `auth` |
| S20 | `auth-vault/earthx_smtp__password` | eine Zeile (Schlüssel des Versanddienstes) | ja = keine Mail | `auth` (Vault) |
| S21 | `auth/client_secret` | 32+ Zeichen, ab M6-17b | ja | ab M6-17b `api` |
| S22 | `auth/service_secret` | 32+ Zeichen, ab M6-17b | ja | ab M6-17b `api` |

Neue Einstellungen in `compose.env` (keine Secrets): `EARTHX_SMTP_HOST`, `EARTHX_SMTP_USER`, `EARTHX_MAIL_FROM` (leer = keine Mail; alle drei mit S20 zusammen oder keiner; der Absender gehört zur Domain). `check-secrets.sh` prüft Form, Rechte, „zusammen oder keiner“ und dass S18 ≠ Postgres-Passwort.

### 3.8 Überwachung

`auth` in `SERVICES` von `watch.sh` (gleiche Liste wie `release.sh`, Test hält sie gleich): nicht laufend oder nicht gesund = kritischer Befund auf `watch_critical` (M6-09). Dazu eine Warnung, wenn `EARTHX_SMTP_HOST` gesetzt ist, `EARTHX-AUTH` aber keine Erlaubnis hält (Relay nicht auflösbar) — der Wächter läuft als `earthx` und liest die Kette nicht; darum schreibt der Timer aus §3.4 eine Statusdatei, die der Wächter liest. Kein externer Monitor auf `/auth/`, solange es hinter Basic Auth liegt.

### 3.9 Update-Weg (K9)

`.github/dependabot.yml`: `package-ecosystem: docker-compose`, Verzeichnisse `/`, `/deploy/auth` (Probe) und `/deploy/proxy` (`compose.check.yaml`), täglich, `allow` nur `*keycloak/keycloak` und `caddy` (K9 = 2), ein PR je Fassung mit Tag und Digest. Dependabot liest Compose-Dateien mit Namen wie `compose.prod.yaml` [S]; ob es die Datei findet, sieht Otto nach dem Merge unter *Insights → Dependency graph → Dependabot* (§6). Tests halten das Image in `compose.prod.yaml` und `compose.probe.yaml` gleich und die Verzeichnisse gleich den Compose-Dateien, die Keycloak oder Caddy nennen.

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
| `compose/test_compose_prod.py` | `auth` als eigener Dienst; Digest und Tag; Grenzen 2 GB/2 CPU, Summe passt; Journal; kein Secret in der Umgebung; Secrets nur als Dateien; Netze: `auth` intern, `auth-out` mit genau dem Namen `br-earthx-kc` und nur `auth` darin; kein anderer Dienst in `auth-out`; `proxy` und `postgres` in `auth`; `auth` nur in diesen beiden Netzen; Image gleich in der Probe-Datei; Fehlerfälle: zweiter Dienst in `auth-out`, Bridge-Name ohne `br-`, Tag ohne Digest |
| `compose/test_proxy.py` | Pfade unter `/auth/` (nur die zwei offen), `X-Forwarded-For` entfernt, Gleichlauf mit `check.sh` |
| `test_deploy_setup.py` | `docker-user.sh` im Namespace (§3.4) samt Fehlerfällen; Timer und Unit; `setup.sh` installiert sie |
| `test_deploy_check_secrets.py` | S18–S22 und die drei Einstellungen: fehlt, leer, Form, Rechte, „zusammen oder keiner“, gleiches Passwort wie Postgres, Wert in `compose.env` |
| `test_deploy_backup.py` | zweiter Dump mit und ohne Datenbank `keycloak`; alte Sets ohne zweiten Dump; Manifest |
| `test_deploy_release.py`, `test_deploy_watch.py` | Listen gleich, `auth-db` vor dem Tausch; Checkout ohne `auth`; Warnung zum Relay |
| neu `test_deploy_auth.py` | `start.sh` mit Stub für `kc.sh`: Werte nur in der Datei (0600), nie in Umgebung oder Argumenten, fehlende Datei bricht ab; `db.sh`: Passwort nicht in der Befehlszeile, `log_min_error_statement`; Realm-Datei: Werte der Tabelle §3.5, kein Secret, keine Adresse, kein Name, Platzhalter nur aus einer erlaubten Liste, Profil ohne Namen, Listener leer, Clients ohne Secret und mit genau einer Rücksprung-Adresse; Theme ohne fremde Hosts und ohne Inline-Skript, ein Skript des Themes für das zweite Feld (kein Name, Meldung, kein Template, keine Erweiterung); `max_auth_age` `0` nur auf `UPDATE_EMAIL`; `dependabot.yml` nur Keycloak und Caddy |

Dazu `ruff check backend`, `lint-imports`, `test_module_boundaries.py`, `shellcheck` 0.9.0 über alle geänderten Skripte (wie die CI).

---

## 5. Probebetrieb (`adr/0043` §13)

**Rahmen:** Ottos Rechner, Docker Desktop, PowerShell 5.1. Eigenes Projekt `earthx-auth-probe` aus `deploy/auth/compose.probe.yaml`: Postgres (`postgres:16-alpine`, Digest), Keycloak (Image wie `compose.prod.yaml`), Caddy mit der echten `Caddyfile` (Domain `http://localhost:18080`, Basic Auth `probe`/`probe` als Wegwerfwert), Mailpit als Mail-Fänger (`axllent/mailpit` v1.34.1, Digest). Ports nur auf `127.0.0.1`: 18080 (Proxy) und 18025 (Mailpit). Keycloak, Postgres und der Proxy hängen am internen Netz `probe` ohne Weg nach außen; Proxy und Mailpit zusätzlich an `front` für ihre Ports. Keycloak bekommt in der Probe keinen Port: `kcadm` läuft im Container. Keine Datei, kein Volume, kein Netz aus Ottos Stack; die Firewall prüft nur der Test (§4), unter Docker Desktop gibt es `DOCKER-USER` nicht.

**Über `http://localhost`:** Der Browser behandelt `localhost` als sicheren Kontext; Passkeys gehen dort ohne Zertifikat [S]. RP-ID ist `localhost`. Mit Caddys eigenem Zertifikat für `https://localhost` würde Chrome WebAuthn wegen des Zertifikatsfehlers verweigern [S].

**Ausnahme von „kein up“ (Auftrag Otto, nur für diese Aufgabe):** Nur diese zwei Blöcke starten bzw. beenden ein Projekt, und nur `earthx-auth-probe`. Die Vorprüfung von `local-check.ps1` lehnt Zeilen mit `compose … up/down` ab; die Blöcke rufen Compose darum über die Variable `$dc` mit festem Projektnamen auf. Das steht im Kopf jedes Blocks, damit Otto es vor dem J/N sieht. Damit das Projekt nach dem Rückweg des Skripts weiterläuft, kopiert der erste Block `deploy/auth` und die `Caddyfile` nach `$out\probe` und startet von dort; dort liegen auch die Wegwerf-Secrets (zufällige Hex-Werte, Hash von `probe`). Der zweite Block entfernt diese Kopie wieder.

**Hilfsskripte** (`deploy/auth/probe/`, nur in der Probe): `setup.sh` (im Container `auth`: Realm-Werte aus §3.5 per `kcadm get`, dann Registrierung an, SMTP auf Mailpit, Rücksprung auf `http://localhost:18080`, Konto `op@probe.invalid` mit Rolle `operator` ohne Passwort), `check.sh` (im Container `proxy`: Pfade, Kopfzeilen, Theme, Registrierungsformular durch die echte `Caddyfile`), `accounts.sh` (im Container `auth`: Zustand der Probekonten). Alle geben je Prüfung eine Zeile `ok`/`FEHLER` oder Zahlen aus, keine Secrets.

### 5.1 Teil 1: `m6-17a-probe-start`

Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 525 -Name m6-17a-probe-start
```

Was er tut: prüft, dass das Projekt nicht schon läuft; kopiert die Dateien; schreibt die Wegwerf-Secrets; zieht das Keycloak-Image von `quay.io` und gibt seinen Digest aus (K10); startet Postgres, legt mit `db.sh` Rolle und Datenbank `keycloak` an (wie `release.sh`), startet den Rest mit `--wait` und misst die Zeit bis „gesund“; dann `setup.sh`, `check.sh` und die Prüfung des Proxys mit Stand-ins (`m6-04-proxy`); zuletzt schreibt er die Adressen für den Browser nach `$out\urls.txt`. Das Projekt läuft danach weiter.

<!-- local-check:m6-17a-probe-start -->
```powershell
# M6-17a Probebetrieb, Teil 1 von 3 (Plan 5.1): startet das Wegwerf-Projekt earthx-auth-probe und prueft es.
# AUSNAHME von kein up (Auftrag Otto, nur fuer diese Aufgabe): eigener Projektname earthx-auth-probe, eigene Ports nur
# auf 127.0.0.1 (18080 Proxy, 18025 Mailpit), eigene Volumes und Netze, Mailpit statt Relay. Ottos Stack bleibt
# unberuehrt. Compose laeuft ueber die Variable $dc mit festem Projektnamen; darum greift die Vorpruefung nicht.
# Der Check des Proxys laeuft im Wegwerf-Projekt earthx-auth-probe-check.
# Am Ende entfernt Teil 3 (m6-17a-probe-end) beide Projekte mit down -v.
# Die Dateien kommen nach $out\probe, damit das Projekt nach dem Rueckweg des Skripts weiterlaeuft; die Secrets dort
# sind Wegwerfwerte (zufaellige Hex-Werte, Hash von probe).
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
        if (@($script:Lines | Where-Object { $_ }).Count) { throw "Vom Projekt $project ist noch etwas da ($($kind[0])); erst Teil 3 (m6-17a-probe-end)." }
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
$keycloak = @($images | Where-Object { $_ -like 'quay.io/keycloak/keycloak:*' })[0]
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

# K10: der Digest des Images von quay.io, fuer das Pinning nach der Probe.
Run @('docker', 'pull', '--quiet', $keycloak)
if ($script:Code -ne 0) { throw "Pull von $keycloak ist gescheitert (docker.txt)." }
Run @('docker', 'image', 'inspect', '--format', '{{json .RepoDigests}}', $keycloak)
$digests = @(($script:Lines -join '') | ConvertFrom-Json | ForEach-Object { $_ } | Where-Object { $_ -like 'quay.io/keycloak/keycloak@sha256:*' })
Write-Host "image   $keycloak"
foreach ($digest in $digests) { Write-Host "digest  $digest" }
if (-not $digests) { Write-Host 'FEHLER  kein Digest von quay.io'; $fails++ }

$dc = @('compose', '-p', 'earthx-auth-probe', '-f', $file)
$started = Get-Date
Run (@('docker') + $dc + @('up', '-d', '--wait', '--wait-timeout', '180', 'postgres'))
if ($script:Code -ne 0) { throw 'Postgres der Probe wurde nicht gesund (docker.txt); danach Teil 3.' }
Run (@('docker') + $dc + @('exec', '-T', 'postgres', 'bash', '/earthx/db.sh'))
Show '^auth db:'
if ($script:Code -ne 0) { throw 'db.sh ist gescheitert (docker.txt); danach Teil 3.' }
Run (@('docker') + $dc + @('up', '-d', '--wait', '--wait-timeout', '420'))
$seconds = [int]((Get-Date) - $started).TotalSeconds
if ($script:Code -ne 0) {
    Run (@('docker') + $dc + @('logs', '--no-color', '--tail', '60', 'auth'))
    $script:Lines | Where-Object { $_ -match 'ERROR|FATAL' } | Select-Object -First 5 | ForEach-Object { Write-Host $_.Substring(0, [Math]::Min(300, $_.Length)) }
    throw "Das Projekt wurde nach $seconds s nicht gesund (docker.txt); danach Teil 3."
}
Write-Host "ok      Start bis gesund: $seconds s"

Run (@('docker') + $dc + @('exec', '-T', 'auth', 'bash', '/probe/setup.sh'))
Show '^(ok|FEHLER|setup:)'
if ($script:Code -ne 0) { $fails++ }
Run (@('docker') + $dc + @('exec', '-T', 'proxy', 'sh', '/probe/check.sh'))
Show '^(ok|FEHLER|check:)'
if ($script:Code -ne 0) { $fails++ }
# Der Check des Proxys (M6-04) in einem eigenen Wegwerf-Projekt, das Teil 3 mit entfernt.
Run @('docker', 'compose', '-p', 'earthx-auth-probe-check', '-f', 'deploy/proxy/compose.check.yaml', 'run', '--rm', '--no-deps', 'check')
Show '^FEHLER |alles ok|Abweichung'
if ($script:Code -ne 0) { $fails++ }

$query = 'client_id=earthx-api&response_type=code&scope=openid&code_challenge=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA&code_challenge_method=S256&redirect_uri=http://localhost:18080/account/callback'
$login = "http://localhost:18080/auth/realms/earthx/protocol/openid-connect/auth?$query"
$urls = @(
    "U1 Anmelden:        $login",
    "U2 Passkey anlegen: $login&kc_action=webauthn-register-passwordless",
    "U3 Profil:          $login&kc_action=UPDATE_PROFILE",
    "U6 E-Mail aendern:  $login&kc_action=UPDATE_EMAIL",
    'U4 Abmelden:        http://localhost:18080/auth/realms/earthx/protocol/openid-connect/logout?client_id=earthx-api',
    'U5 Konto-Konsole:   http://localhost:18080/auth/realms/earthx/account',
    'Mailpit:            http://localhost:18025',
    'Basic Auth:         probe / probe'
)
$urls | Set-Content -Path (Join-Path $out 'urls.txt') -Encoding UTF8
$urls | ForEach-Object { Write-Host $_ }
if ($fails -gt 0) { throw "$fails Schritt(e) mit FEHLER; das Projekt laeuft weiter, Ende mit Teil 3 (m6-17a-probe-end)." }
Write-Host 'Probe laeuft. Weiter mit den Browser-Schritten B1-B13 (Plan 5.2), dann Teil 3 (m6-17a-probe-end).'
```
<!-- /local-check -->

### 5.2 Teil 2: Otto im Browser

Adressen nur `localhost`, die langen Adressen U1–U6 stehen in `$out\urls.txt` von Teil 1. Mail-Adressen `a@probe.invalid`, `b@probe.invalid`, `c@probe.invalid` und `op@probe.invalid` gibt es nirgends. Ein privates Fenster des Browsers hält alte Sitzungen fern. „Angemeldet“ heißt: der Browser landet auf `http://localhost:18080/account/callback?…` (Seite `404`, weil die Probe kein Frontend hat; die Adresszeile zählt).

| # | Otto tut | erwartet | Zeile zurück |
|---|---|---|---|
| B1 | U1 öffnen, Basic Auth `probe`/`probe` | Anmeldeseite mit Logo, dunklen Farben, Name `Probe.Name` in dieser Schreibweise (Probe 3: in Großbuchstaben, behoben); nur Englisch, keine Sprachwahl | `B1 theme: ja/nein; language-switch: none/<welche>` |
| B2 | „Register“: erst `a@probe.invalid` und darunter `a@probe.invaild`, „Register“; dann zweimal `a@probe.invalid` | Formular mit Email und „Confirm email“, ohne Passwort- und Namensfelder (§7a F6); bei ungleicher Eingabe bleibt die Seite stehen, unter „Confirm email“ steht „Email addresses do not match“ (Vorgabe 05.12.2026); bei gleicher Seite „Verify email“ | `B2 fields: email+confirm/<felder>; mismatch-blocked: ja/nein; verify-page: ja/nein` |
| B3 | `http://localhost:18025`: Mail öffnen, Link klicken | eine Mail, ein Link, danach Seite „Update password“ | `B3 mail: <anzahl>; links: <anzahl>; update-password-page: ja/nein` |
| B4 | Passwort `kurz`; dann `a@probe.invalid`; dann `unbelievable` (12 Zeichen, auf der Liste, K7); dann ein eigenes gutes | erst Fehler (Mindestlänge), dann Fehler (gleich E-Mail), dann Fehler (Blacklist), danach angemeldet. Wurde der Link der Mail in einem neuen Tab geöffnet, landet der Browser stattdessen auf `/account/callback?error=temporarily_unavailable&error_description=authentication_expired`: Die Anmeldung des ersten Tabs ist abgelaufen, die Sitzung steht aber; der Client startet die Anmeldung neu und ist ohne Eingabe angemeldet [S] (Pflicht für M6-17b, §8). Beides zählt als ja | `B4 policy: ja/nein; notEmail: ja/nein; blacklist: ja/nein; logged-in: ja/expired/nein` |
| B5 | U3; dann U6: Passwort von `a`; im Formular erst `c@probe.invalid` und `c@probe.invaild`, „Submit“; dann zweimal `c@probe.invalid`; Link der Mail in Mailpit; dann U4, „Logout“, U1 als `c@probe.invalid` | U3: Seite ohne Felder (die Adresse ist der Benutzername und wird nur über U6 geändert; Probe 3: leer, so gewollt); U6: erst die Anmeldeseite mit festem Benutzernamen und Passwortfeld, obwohl `a` angemeldet ist (`max_auth_age` `0`); dann Formular mit leerem „New email“ und leerem „Confirm new email“ (Probe 5: die alte Adresse stand im ersten Feld, behoben) (Probe 4: kein Formular, `kc_action_status=error`, weil `UPDATE_EMAIL` aus war; behoben); ungleich: „Email addresses do not match“, nichts gesendet; gleich: eine Mail an `c`; an `a` keine (F14 = 1: der Hinweis kommt mit M6-17b); nach dem Link ist `c` die Adresse und der Benutzername (F8) | `B5 profile: empty/<felder>; reauth-password: ja/nein; fields: email+confirm/<felder>; mismatch-blocked: ja/nein; mail-to-new: <anzahl>; mail-to-old: <anzahl>; login-new: ja/nein` |
| B6 | U2: Passkey anlegen (Windows Hello); U4 und „Logout“; U1: mit Passkey anmelden, ohne Passwort; dann U6 öffnen, nur ansehen, Tab schließen | Anmeldung ohne Passwort; U6 verlangt die neue Anmeldung und bietet neben dem Passwort den Passkey an (F13) | `B6 passkey-created: ja/nein; passkey-login: ja/nein; reauth-offers-passkey: ja/nein` |
| B7 | U4, „Logout“; U1, „Forgot password?“ für `b@probe.invalid`, dann für `a@probe.invalid` | dieselbe Meldung für beide; Mailpit zeigt nur eine neue Mail (an `a`) | `B7 same-text: ja/nein; mails-b: <anzahl>` |
| B8 | Link aus der Mail, neues Passwort setzen | danach angemeldet | `B8 reset: ja/nein` |
| B9 | U4, „Logout“; U1: elfmal falsches Passwort für `a@probe.invalid`, dann das richtige; dann gut 1 min warten und noch einmal das richtige | ab dem 11. Versuch dieselbe Meldung wie bei falschem Passwort, auch mit richtigem Passwort; nach der Wartezeit geht es | `B9 lock-text-same: ja/nein; unlock-after-wait: ja/nein` |
| B10 | U4 (ohne `id_token_hint`) | Seite mit Rückfrage „Do you want to log out?“, nach „Logout“ abgemeldet | `B10 logout-confirm: ja/nein` |
| B11 | U1, „Forgot password?“ für `op@probe.invalid`, Link aus Mailpit, Passwort setzen; Security Key anlegen (Windows Hello); U4, „Logout“; U1 als `op@probe.invalid` mit Passwort | nach dem Passwort die Frage nach dem Security Key; mit Windows Hello angemeldet. `a@probe.invalid` wurde in B8 nicht gefragt | `B11 op-key-registered: ja/nein; op-second-factor: ja/nein` |
| B12 | U5 (Konto-Konsole) | vermutlich **geht nicht** hinter der Basic Auth: die Konsole schickt ihre Anfragen mit eigenem `Authorization`-Kopf, den die Basic Auth des Proxys abweist (§7a, F3) | `B12 account-console: geht/geht-nicht (<was zu sehen ist, ohne Adressen>)`; Probe 3: geht nicht, Standard-Design mit Logo von Keycloak (F3, F9) |
| B13 | F12 → Konsole auf den Seiten B1–B11 | CSP-Meldungen (berichtend); Probe 3: 7 auf der Anmeldeseite, alle `script-src 'self'` (6 Inline-Skripte, 1 Inline-Handler), erwartet, solange F10 offen ist. Seit M6-34 erzwungen, erwartet 0 | `B13 csp-reports: <anzahl>` und die Direktiven, ohne Adressen |

### 5.3 Teil 3: `m6-17a-probe-end`

Aufruf:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 525 -Name m6-17a-probe-end
```

Was er tut: liest über die API von Mailpit jede Mail (Empfänger, Betreff, Zahl der Links, fremde Links, Bilder); `accounts.sh` gibt je Probekonto Bestätigung, Art der Anmeldedaten, gezählte Fehlversuche, offene Pflichtaktionen und Rollen aus; durchsucht die Logs von Keycloak und Caddy (dazu Caddys Access-Log) nach IP, `code=`, `session_state`, Cookies von Keycloak, dem Basic-Auth-Wert und Mail-Adressen und gibt nur Zahlen aus. Jede gefundene Adresse beschreibt er, ohne sie zu nennen: Dienst, Logger, JSON-Feld, Art (privat, Loopback, Dokumentation, öffentlich) und das Feld mit Platzhaltern statt Adressen, Mail-Adressen, Query und langer Zeichenfolgen. Eine Adresse in einer Fehlermeldung zum Upstream (`dial tcp`) oder zum DNS (`lookup … on`) gehört einem Dienst oder Resolver, vier Zahlen nach `Quarkus` sind dessen Fassung; sie werden gezählt, sind aber kein FEHLER. Vier Zahlen mitten in einer längeren Kette (Pfad von Java) zählen nicht (Probe 3 und 4: 29 Treffer, alle Versionsnummern, §5.4). Danach, auch nach einem Fehler: `down -v --remove-orphans` für `earthx-auth-probe` und das Projekt des Proxy-Checks `earthx-auth-probe-check`, Kontrolle, dass kein Container, Volume oder Netz der beiden übrig ist, und erst dann Löschen der Kopie samt Wegwerf-Secrets im Ausgabeordner von Teil 1. Fehlen die Dateien von Teil 1, entfernt er das Projekt nur über seinen Namen. Die vollen Logs bleiben in `$out\logs.txt` nur auf Ottos Rechner.

<!-- local-check:m6-17a-probe-end -->
```powershell
# M6-17a Probebetrieb, Teil 3 von 3 (Plan 5.3): wertet Mails, Konten und Logs aus und entfernt das Wegwerf-Projekt.
# AUSNAHME von kein down (Auftrag Otto, nur fuer diese Aufgabe): nur das Projekt earthx-auth-probe mit eigenem Namen,
# eigenen Ports und eigenen Volumes; am Ende down -v und die Kontrolle, dass nichts davon uebrig ist. Ottos Stack
# bleibt unberuehrt. Compose laeuft ueber die Variable $dc mit festem Projektnamen; darum greift die Vorpruefung nicht.
# Die Dateien liegen seit Teil 1 im Ausgabeordner von m6-17a-probe-start; dieser Block loescht die Kopie am Ende.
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
# Adressen in den Logs: 0.0.0.0, 127.0.0.1 und die auf /24 gekuerzten (enden auf .0) zaehlen nicht, auch keine vier
# Zahlen mitten in einer laengeren Kette (Java-Pfad openjdk-21.0.9.0.10, Probe 4). Jede andere wird nur beschrieben,
# nie ausgegeben: Dienst, Logger, JSON-Feld, Art der Adresse und das Feld mit Platzhaltern. Eine Adresse in einer
# Fehlermeldung von Go zum Upstream (dial tcp ADRESSE:PORT) oder zum DNS (lookup NAME on ADRESSE:53) gehoert einem
# Dienst oder Resolver, vier Zahlen nach Quarkus sind dessen Version: gezaehlt und beschrieben, aber kein FEHLER.
$ipPattern = '(?<!\d)(?<!\d\.)(?:\d{1,3}\.){3}\d{1,3}(?!\.?\d)'
function IpCounts([string]$Ip) { $Ip -ne '0.0.0.0' -and $Ip -ne '127.0.0.1' -and $Ip -notlike '*.0' }
function IpKind([string]$Ip) {
    $o = @($Ip.Split('.') | ForEach-Object { [int]$_ })
    if (@($o | Where-Object { $_ -gt 255 }).Count) { return 'keine-adresse' }
    if ($o[0] -eq 127) { return 'loopback' }
    if ($o[0] -eq 10 -or ($o[0] -eq 172 -and $o[1] -ge 16 -and $o[1] -le 31) -or ($o[0] -eq 192 -and $o[1] -eq 168)) { return 'privat' }
    if (@('192.0.2', '198.51.100', '203.0.113') -contains ('{0}.{1}.{2}' -f $o[0], $o[1], $o[2])) { return 'doku' }
    return 'oeffentlich'
}
function Counted([string]$Text) { @([regex]::Matches($Text, $ipPattern) | Where-Object { IpCounts $_.Value }).Count }
function Masked([string]$Text) {
    $Text = [regex]::Replace($Text, $ipPattern, [System.Text.RegularExpressions.MatchEvaluator] {
        param($m) if (IpCounts $m.Value) { '<' + (IpKind $m.Value) + '>' } else { '<ip>' } })
    $Text = [regex]::Replace($Text, '\S+@\S+', '<mail>')
    $Text = [regex]::Replace($Text, '\?\S*', '?<query>')
    $Text = [regex]::Replace($Text, '[A-Za-z0-9_+/=-]{20,}', '<lang>')
    if ($Text.Length -gt 160) { $Text = $Text.Substring(0, 160) + '...' }
    return $Text
}
function IpFields($Node, [string]$Path) {
    if ($null -eq $Node) { return }
    if ($Node -is [string]) {
        if ((Counted $Node) -gt 0) { [pscustomobject]@{ Path = $Path; Value = $Node } }
    } elseif ($Node -is [array]) {
        foreach ($v in $Node) { IpFields $v $Path }
    } elseif ($Node -is [pscustomobject]) {
        foreach ($p in $Node.PSObject.Properties) { IpFields $p.Value ($Path + '>' + $p.Name).TrimStart('>') }
    }
}
function IpHits([string[]]$Lines) {
    foreach ($line in $Lines) {
        if ((Counted $line) -eq 0) { continue }
        $service = '-'
        $text = $line
        if ($line -match '^([\w-]+)\s+\|\s?(.*)$') { $service = $Matches[1]; $text = $Matches[2] }
        $entry = $null
        try { $entry = $text | ConvertFrom-Json -ErrorAction Stop } catch { $entry = $null }
        if ($entry -is [pscustomobject]) {
            $logger = '{0}{1}' -f $entry.logger, $entry.loggerName
            $found = @(IpFields $entry '')
        } else {
            $logger = '-'
            $found = @([pscustomobject]@{ Path = 'Text'; Value = $text })
        }
        foreach ($f in $found) {
            $rest = [regex]::Replace($f.Value, "(dial tcp |lookup \S+ on |Quarkus )$ipPattern(:\d+)?", '')
            [pscustomobject]@{ Service = $service; Logger = $logger; Path = $f.Path; Infra = ((Counted $rest) -eq 0); Text = (Masked $f.Value) }
        }
    }
}

$start = Join-Path (Split-Path $out -Parent) ((Split-Path $out -Leaf) -replace 'probe-end$', 'probe-start')
$probe = Join-Path $start 'probe'
$file = Join-Path $probe 'deploy\auth\compose.probe.yaml'
$haveFiles = Test-Path -LiteralPath $file
# Ohne die Dateien von Teil 1 kennt Compose das Projekt nur am Namen; dann wird es nur entfernt.
if ($haveFiles) { $dc = @('compose', '-p', 'earthx-auth-probe', '-f', $file) } else { $dc = @('compose', '-p', 'earthx-auth-probe') }
$dcCheck = @('compose', '-p', 'earthx-auth-probe-check')
try {
    if (-not $haveFiles) { throw 'Keine Dateien von Teil 1 (m6-17a-probe-start) gefunden; das Projekt wird nur entfernt.' }
    $api = 'http://127.0.0.1:18025/api/v1'
    $list = Invoke-RestMethod -Uri "$api/messages?limit=200" -TimeoutSec 20
    Write-Host "mails: $($list.messages_count)"
    foreach ($m in @($list.messages)) {
        $to = @($m.To | ForEach-Object { $_.Address }) -join ','
        $one = Invoke-RestMethod -Uri "$api/message/$($m.ID)" -TimeoutSec 20
        $html = [string]$one.HTML
        $links = @([regex]::Matches($html + ' ' + [string]$one.Text, 'https?://[^\s<>]+') | ForEach-Object { $_.Value.TrimEnd([char]34, [char]39) } | Sort-Object -Unique)
        $foreign = @($links | Where-Object { $_ -notlike 'http://localhost:18080/*' }).Count
        $images = [regex]::Matches($html, '<img\b', 'IgnoreCase').Count
        Write-Host ('mail an {0}: {1}; links {2} (fremd {3}); bilder {4}' -f $to, $m.Subject, $links.Count, $foreign, $images)
    }

    Run (@('docker') + $dc + @('exec', '-T', 'auth', 'bash', '/probe/accounts.sh'))
    $script:Lines | Where-Object { $_ -match '^kont' } | ForEach-Object { Write-Host $_ }
    Line ($script:Code -eq 0) 'Zustand der Konten gelesen'

    Run (@('docker') + $dc + @('logs', '--no-color', 'auth', 'proxy'))
    $logs = $script:Lines
    Run (@('docker') + $dc + @('exec', '-T', 'proxy', 'cat', '/var/log/caddy/access.log'))
    $access = $script:Lines
    ($logs + $access) | Set-Content -Path (Join-Path $out 'logs.txt') -Encoding UTF8
    $patterns = [ordered]@{
        'code=' = 'code='
        'session_state' = 'session_state'
        'Cookie von Keycloak' = 'KEYCLOAK_(SESSION|IDENTITY)|AUTH_SESSION_ID|KC_RESTART'
        'Wert der Basic Auth' = 'cHJvYmU6cHJvYmU'
        'Mail-Adresse' = '@probe\.invalid'
    }
    foreach ($source in @(@{ Name = 'logs auth+proxy'; Lines = $logs }, @{ Name = 'access.log'; Lines = $access })) {
        foreach ($key in $patterns.Keys) {
            $hits = @($source.Lines | Where-Object { $_ -match $patterns[$key] }).Count
            Line ($hits -eq 0) "$($source.Name): $key $hits Treffer"
        }
        # Caddys Access-Log kuerzt jede IP auf /24 (endet auf .0); jede andere Adresse wird beschrieben (IpHits oben).
        $hits = @(IpHits $source.Lines)
        $infra = @($hits | Where-Object { $_.Infra }).Count
        Line (($hits.Count - $infra) -eq 0) "$($source.Name): IP $($hits.Count - $infra) Treffer"
        if ($infra -gt 0) { Line $true "$($source.Name): $infra Fundstelle(n) ohne Besucher (dial tcp, lookup on, Quarkus)" }
        $hits | Group-Object { '{0} | {1} | {2} | {3} | {4}' -f $_.Service, $_.Logger, $_.Path, $(if ($_.Infra) { 'Dienst' } else { 'Treffer' }), $_.Text } |
            Sort-Object Count -Descending | Select-Object -First 20 | ForEach-Object { Write-Host ('        {0}x {1}' -f $_.Count, $_.Name) }
        $queries = @($source.Lines | Where-Object { $_ -match '"uri":"[^"]*\?[^"]' }).Count
        Line ($queries -eq 0) "$($source.Name): Query im Pfad $queries Treffer"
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
    # Die Kopie bleibt, solange etwas uebrig ist: ein zweiter Lauf von Teil 3 braucht sie fuer down.
    if ($left -eq 0 -and (Test-Path -LiteralPath $probe)) { Remove-Item -LiteralPath $probe -Recurse -Force }
    Line (-not (Test-Path -LiteralPath $probe)) 'Kopie mit Wegwerf-Secrets geloescht'
}
if ($fails -gt 0) { throw "$fails Pruefung(en) mit FEHLER." }
Write-Host 'Probe beendet: alles ok.'
```
<!-- /local-check -->

### 5.4 Rückgabe und „grün“

**Rückgabe an die Sitzung:** die Zeilen B1–B13 und die Datei `lauf.txt` beider Blöcke (nur `ok`/`FEHLER`, Zahlen, Betreffzeilen, Digest). Keine Screenshots, keine Adressen außer `localhost`, keine Passwörter. Die Dateien `docker.txt`, `urls.txt` und `logs.txt` bleiben auf Ottos Rechner.

**Grün** heißt: alle Zeilen `ok`, ein Digest von `quay.io`, B1–B11 wie erwartet, B12 und B13 notiert (B12 entscheidet F3 in §7a; die CSP wird erst vor Stufe 3 erzwungen, `adr/0043` T17, F10, Verstöße kommen als Aufgabe dorthin). Danach pinne ich den Digest in `compose.prod.yaml` und `compose.probe.yaml`; der dann einzige rote Test (`test_keycloak_runs_the_image_of_its_project_by_tag_and_digest`) wird grün. Erst dann ist M6-17a „fertig“.

**Probe 3 (05.12.2026), Ergebnis:** Teil 1 mit 12 FEHLER (Kopfzeilen auf 401/404/502, behoben, F11), Teil 3 mit 1 FEHLER (29 IP-Treffer ohne Zuordnung, Prüfung jetzt beschreibend). Browser: B1 Name in Großbuchstaben (behoben); B2 email-only; B3 eine Mail, ein Link, bestätigt; B4 alle drei Fehler, gutes Passwort ok, danach `authentication_expired` (Link im neuen Tab, Erwartung angepasst); B5 Profilseite leer (Erklärung oben, F8); B6 Passkey ok; B7 gleicher Text, keine Mail an `b`, Erfolgsmeldung rot (behoben); B8 ok; B9 gleicher Text, Entsperren nach der Wartezeit ok; B10 Rückfrage ok; B11 Schlüssel angelegt, zweiter Faktor verlangt; B12 geht nicht, Standard-Design (F3, F9); B13 7 Meldungen `script-src` (F10). Nächster Lauf: Teile 1–3 wie oben, B1, B4, B5 und B7 neu ansehen.

**Probe 4 (05.12.2026), Ergebnis:** Teil 1: `setup.sh` und `probe/check.sh` alles ok, die 12 Abweichungen der Kopfzeilen weg; 6 FEHLER im Proxy-Check, alle „Server-Kopf: bekommen [{http.reverse_proxy.header.Server}]“ auf Antworten ohne `Server` (Relay, behoben). Teil 3: 1 FEHLER, die 29 IP-Treffer, alle Versionsnummern (behoben). Browser: B1 `Probe.Name` ok; B4 Richtlinie ok, Link im selben Tab, Rücksprung mit `code` ok; B5 U3 leer (gewollt), U6 ohne Formular mit `kc_action_status=error` (`UPDATE_EMAIL` aus, behoben); B7 Farbe noch offen. Nächster Lauf: Teile 1–3, im Browser B5 mit U6 und B7.

**Probe 5 (nach Ottos Vorgabe vom 05.12.2026):** Teile 1–3 wie oben; im Browser B2 (zwei Felder, ungleiche Eingabe abgelehnt), B5 (U6: Passwort verlangt, zwei Felder, Mail an die neue Adresse, keine an die alte, F14 = 1), B6 (nur die letzte Spalte, F13) und B7. Grün wie oben; F13 = 1 und F14 = 1 (07.12.2026) halten „fertig“ nicht auf.

**Probe 5 (07.12.2026), Ergebnis:** Teil 1: `setup.sh`, `probe/check.sh` und Proxy-Check alles ok, kein FEHLER. Browser: B2 zwei Felder, ungleiche Eingabe abgelehnt mit „Email addresses do not match“, Registrierung mit dem Link im selben Tab und Passwort ok; B5 Passwort verlangt, zwei Felder, Mail an `c`; Hinweis: das erste Feld war mit der alten Adresse gefüllt (behoben, „Änderungen“ oben); B7 Erfolgsmeldung nicht mehr rot. F13 = 1, F14 = 1. Otto: nach dem Hinweis zu B5 und grüner CI „fertig“. Der Hinweis ist behoben; die CI lief nach dem Merge von `main` auf `c3fc489` grün (ein Test aus M6-16 las `release.sh` noch in der Form vor M6-17a, angepasst). **M6-17a ist fertig** (07.12.2026); gemergt wird nur von Otto.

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

## 7. Antworten Ottos (05.12.2026)

Die Fragen K1–K10 mit allen Optionen stehen in Fassung 1 dieses Plans (Git-Verlauf des PR); hier nur, was gilt.

| # | Frage | Antwort | umgesetzt in |
|---|---|---|---|
| K1 | Sprache des Realms | 1: nur Englisch; die Projektregel „Oberflächentexte nur Englisch“ geht vor `adr/0043` | Realm (§3.5); Nachtrag `adr/0043` |
| K2 | Ab wann läuft `auth` | 1: ab dem nächsten Deploy immer; `/auth/` bleibt hinter der Sperre bis `accounts` | `compose.prod.yaml`, `release.sh`, Wächter |
| K3 | Liste erlaubter Ziele | 1: Auflösen beim Start von Docker und alle 15 min per Timer | `docker-user.sh`, `earthx-auth-egress.{service,timer}` |
| K4 | `/.well-known/` | 1: nur `/auth/realms/earthx/` und `/auth/resources/` offen | `Caddyfile`, `check.sh` |
| K5 | Änderungen am Realm | 1: Import beim ersten Start, danach Datei plus `kcadm`-Schritt im selben PR | `docs/betrieb.md` §4.2 |
| K6 | Admin-Zugang | 1: wie Beszel nur `127.0.0.1` und SSH-Tunnel; zweiter Faktor für `operator` nach I3 im Realm | `compose.prod.yaml` (Port 18081), Realm (Ablauf `earthx browser`) |
| K7 | Blacklist | 1: SecLists im Repo; Quelle, Fassung und Lizenz im Plan (§3.5) | `deploy/auth/blacklist/` |
| K8 | Datenbank | 1: eigene Datenbank und Rolle, zweiter Dump | `db.sh`, Sicherung |
| K9 | Dependabot | 2: Keycloak und Caddy; unter `.github/` nur die neue Datei `dependabot.yml` | `.github/dependabot.yml` |
| K10 | Herkunft des Images | 1: `quay.io`; den Digest von Docker Hub nicht verwenden; Teil 1 der Probe gibt den Digest von `quay.io` aus | §5.1; gepinnt 05.12.2026 (Digest aus Ottos Pull von `quay.io`) |

Zu den Probe-Blöcken (Otto): Compose über eine Variable aufzurufen ist für diese Aufgabe in Ordnung, weil das Wegwerf-Projekt einen eigenen Namen hat; der Kopf jedes Blocks sagt es.

## 7a. Neue Fragen (Fassung 2)

**Antworten Otto, 05.12.2026:**

| Nr. | Antwort | umgesetzt in |
|---|---|---|
| F1 | 1: 7 GB Reserve behalten | Test der Grenzen (unverändert seit Fassung 2) |
| F2 | 2, aber ohne eigene Aufgabe: die größere, auf die Mindestlänge des Realms (12) gefilterte Liste aus SecLists kommt mit M6-17b; Quelle, Fassung und Lizenz in dessen Plan | offener Punkt §8; M6-Plan, Zeile M6-17b; `adr/0043` §13a |
| F3 | 1: nichts ändern; Konten erst mit `accounts` | Nachtrag M6-12 §6.4 (stand schon) |
| F4 | 1, ausdrücklich freigegeben, eng begrenzt: aus dem Netz von Keycloak nur UDP/TCP 53 zu den Resolvern des Servers (aus der Konfiguration des Rechners, nie fest im Repo), nichts sonst; Nachtrag B8 neben I13, Test in der Firewall-Prüfung | `docker-user.sh`, `watch.sh`, Tests; `KLAERUNGEN.md` B8; `docs/betrieb.md` §4.2, §13; `docs/go-live.md` P4.19, P8.6, P8.8 |
| F5 | 1, dazu: `release.sh` sichert vor jedem Wechsel des Keycloak-Images die Datenbank `keycloak` (wie der lokale Dump vor Migrationen, höchstens 14 Tage und höchstens zwei Dumps, abgestimmt mit M6-16 L8); Handbuch: Rückweg = Image zurück plus diesen Dump einspielen | `release.sh`, Tests; `docs/betrieb.md` §4.1, §4.2, §12.4 |
| F6 | 1 (Otto, 05.12.2026, nach dem zweiten Probestart): Passwort erst nach der Bestätigung der Adresse, wie Keycloak es mit `verifyEmail` macht; B2 der Probe bestätigt es | Nachtrag `adr/0043` §4.6, §13a; Probe B2–B4, `probe/check.sh` |
| F7 | 1 (Otto, 05.12.2026): Freigabe für `.github/workflows/ci.yml`, nur die drei Platzhalter `auth/db_password`, `auth/admin_password`, `auth-vault/earthx_smtp__password` an die bestehende Liste, sonst nichts unter `.github/` | `ci.yml`, Schritt „Production overlay resolves (compose config)“ |
| F8 | 1 (Otto, 05.12.2026, nach der dritten Probe): Adresse ändern über `UPDATE_EMAIL` mit Bestätigung an die neue Adresse; die App verlinkt es mit M6-17b | Probe B5 mit U6; offener Punkt M6-17b §8; `adr/0043` §13a |
| F9 | 1: eigenes Theme der Konto-Konsole mit M6-17b | offener Punkt M6-17b §8; `adr/0043` §13a |
| F10 | 1, mit der Frist aus `adr/0043` T17: eigene CSP für `/auth/` (Hashes der festen Inline-Teile, `'unsafe-hashes'` für die festen Handler, überschriebenes `template.ftl` für das Skript mit Wert je Sitzung), erzwungen spätestens vor Stufe 3 (Öffnung), mit M5-45 oder M6-18, was zuerst kommt (`adr/0043` T17); keine Voraussetzung für Stufe 2 (`accounts`) | §8 M5-45; M6-Plan, Nachtrag bei M5-44 bis M5-48; `adr/0043` §13a |
| F11 | 1: `Server: Caddy` auf Caddys eigenen Fehlerantworten (401, 404, 502) bleibt; der Proxy-Check erwartet ihn dort und sonst keinen | `deploy/proxy/Caddyfile`, `check.sh` (so gebaut) |
| F12 | 1: `earthx-harvest-prune.service` aus [#527](https://github.com/oscipal/earthX/pull/527) ruft `dump-prune.sh` ein zweites Mal mit `EARTHX_DUMPS=/var/lib/earthx/release/dumps/keycloak`; Otto gibt das an #527 | mit #527 in `main` (`deploy/systemd/earthx-harvest-prune.service`); hier `release.sh` (eigener Ordner, so gebaut) |
| F13 | 1 (Otto, 07.12.2026): die neue Anmeldung vor `UPDATE_EMAIL` geht mit Passwort oder Passkey | Realm wie gebaut (`max_auth_age` `0`); Probe B6 |
| F14 | 1 (Otto, 07.12.2026): Hinweis an die alte Adresse mit M6-17b durch die App, in M6-17a keiner. Der Mailversand der App ist ein neuer ausgehender Weg und braucht vorher Ottos Freigabe in `KLAERUNGEN.md` B8; M6-17b legt ihn als Frage mit Optionen vor und baut ihn nicht ohne Freigabe | §8; M6-Plan, Zeile M6-17b; `adr/0043` §13a |

Die Fragen, wie sie gestellt waren:

**F1 — Reserve für System und Page-Cache.** Mit `auth` (2 GB) ergeben die Grenzen der Dauerläufer 52,5 GB, mit dem größten Einmal-Schritt (4 GB) 56,5 GB; von 64 GB bleiben 7,5 GB. Der Test forderte bisher 8 GB, jetzt 7 GB.
1. **7 GB als Reserve behalten** (Empfehlung): Postgres nutzt seinen Page-Cache ohnehin innerhalb und außerhalb der 28 GB; die Grenzen sind Obergrenzen, keine Belegung.
2. `worker` von 8 auf 7,5 GB, die Reserve bleibt 8 GB.
3. `postgres` von 28 auf 27,5 GB, die Reserve bleibt 8 GB.

**F2 — Die Blacklist wirkt kaum.** Von den 10 001 Einträgen haben nur 10 mindestens 12 Zeichen (z. B. `unbelievable`); kürzere lehnt schon `length(12)` ab. Die Liste kostet nichts, schützt aber fast nur vor diesen 10.
1. So lassen und den Befund in `adr/0043` festhalten.
2. **Folge-PR mit einer größeren Liste aus SecLists (MIT), beim Einbinden auf 12 und mehr Zeichen gefiltert** (Empfehlung; Datei, Größe und Lizenz nennt der Folge-PR, Otto entscheidet dort).
3. Blacklist ganz weg, nur `length(12)`, `notUsername`, `notEmail`.

**F3 — Konto-Konsole hinter der Basic Auth** (bestätigt oder widerlegt B12). Die Konto-Konsole von Keycloak holt ihre Daten mit `Authorization: Bearer …`; die Basic Auth des Proxys (bis M6-12) sieht diesen Kopf und antwortet `401`. Passkeys legt man laut `adr/0043` I3 in der Konto-Konsole an.
1. **Nichts ändern** (Empfehlung): Konten gehen erst mit `EARTHX_ACCESS=accounts` live, und dann fällt die Basic Auth für `/auth/` ohnehin (K2); bis dahin reicht `kc_action` für Tests. Nachtrag in M6-12 §6.4, dass `/auth/` mit `accounts` aus der Basic Auth fällt.
2. `/auth/realms/earthx/account/*` schon jetzt von der Basic Auth ausnehmen (öffnet einen Pfad vor M6-12).

**F4 — DNS für Keycloak** (Review, blockierend für Mail; [S], am Server erst in P8.7 sichtbar). Docker fragt externe Namen für einen Container aus dessen eigenem Netz [S]; die Anfragen von Keycloak an Port 53 gingen damit über `br-earthx-kc` und landeten in `EARTHX-AUTH-BLOCKED`. Ohne Namen keine Mail (StartTLS prüft den Namen des Relays). Die Probe zeigt das nicht (Docker Desktop hat kein `DOCKER-USER`).
1. **In `EARTHX-AUTH` zusätzlich UDP und TCP 53 nur zu den Resolvern des Servers** (aus `/run/systemd/resolve/resolv.conf`, nur öffentliche Adressen, nachgeführt vom selben Timer); Nachtrag in `KLAERUNGEN.md` B8 zu I13 (Empfehlung; ~30 Zeilen mit Test, in diesem PR).
2. Keine Namensauflösung für Keycloak: der Deploy schreibt die Adressen des Relays als `extra_hosts` in den Container; nach einem Wechsel der Adressen fehlt die Mail bis zum nächsten Deploy.
3. Erst in P8.7 am Server prüfen, dann 1 oder 2 als eigener PR.

**F5 — Rückweg über ein Update von Keycloak** (Review). Keycloak migriert sein Schema beim Start und startet danach nicht mehr in der alten Fassung [S]. `release.sh rollback` und der automatische Rückweg nach einem roten Deploy starten aber das alte Keycloak und enden rot (Exit 2 bzw. 3), auch wenn die Plattform läuft.
1. **Der Rückweg lässt `auth` laufen, wie es ist**, wenn sich das Image von `auth` zwischen den beiden Releases unterscheidet: `release.sh` nimmt `auth` dann aus dem Tausch und meldet es (Empfehlung; klein, in diesem PR). Zurück zu einer alten Fassung von Keycloak nur mit einer Sicherung.
2. So lassen: kein Rückweg, vorwärts mit einem Fix-PR (steht so in `docs/betrieb.md` §4.2).
3. Eigener Schritt, der nur die Datenbank `keycloak` aus der Sicherung zurückspielt (eigene Aufgabe).

**F6 — Passwort erst nach der Bestätigung der Adresse** (zweiter Probestart, 05.12.2026). Keycloak 26.8.2 zeigt bei `verifyEmail: true` im Formular der Registrierung kein Passwortfeld; das Passwort setzt man nach dem Link der Mail auf der Seite „Update password“, mit derselben Richtlinie (Länge, Blacklist, nicht E-Mail). Keycloak nennt das die sicherere Wahl; die Option für das Passwort im Formular (`always_set_password_on_register_form`) ist als veraltet markiert und kann wegfallen [P\*, `RegistrationPassword`]. `adr/0043` §4.6 spricht von „Registrierung mit Passwort“, ohne die Reihenfolge festzulegen.
1. **So lassen** (Empfehlung): kein Konto mit Passwort vor bestätigter Adresse; nichts zu bauen, die Probe prüft schon diesen Ablauf (B2–B4); Nachtrag in `adr/0043`.
2. Passwort im Formular: eigener Ablauf der Registrierung im Realm mit der veralteten Option; Probe zurück auf den alten Ablauf.

**F7 — Platzhalter der CI für die Secrets von Keycloak** (beim Lauf der Tests nach dem zweiten Probestart gefunden). Der Schritt „Production overlay resolves (compose config)“ in `.github/workflows/ci.yml` legt für jede Secret-Datei von `compose.prod.yaml` eine Wegwerf-Datei an; `backend/tests/test_release_workflow.py` (`test_ci_checks_the_overlay_and_the_frontend_image_before_the_merge`) verlangt das. Es fehlen `auth/db_password`, `auth/admin_password` und `auth-vault/earthx_smtp__password`; der Test ist darum rot. Die Änderung läge unter `.github/`, wo dieser PR nur `dependabot.yml` anlegen darf.
1. **Freigabe, in `ci.yml` nur diese drei Pfade an die Liste `for file in …` des Schritts anzuhängen** (Empfehlung; eine Zeile, sonst nichts unter `.github/`).
2. Otto ändert `ci.yml` selbst.

**Neue Fragen nach der dritten Probe (05.12.2026):**

**F8 — Wie ändert jemand seine Adresse?** (B5) Mit `registrationEmailAsUsername` ist die Adresse der Benutzername; `editUsernameAllowed` ist aus, darum zeigt „Update profile“ kein Feld. Keycloak 26.8.2 bringt die Aktion `UPDATE_EMAIL` standardmäßig mit [P\*]: neue Adresse eingeben, Keycloak schickt den Link an die neue Adresse und ändert sie erst nach dem Klick (Benutzername folgt). Die nächste Probe prüft das mit U6 (B5).
1. **`UPDATE_EMAIL` mit Bestätigung an die neue Adresse; M6-17b bietet in der App „E-Mail ändern“ als Link mit `kc_action=UPDATE_EMAIL`** (Empfehlung; in M6-17a nichts zu bauen, nur die Probe; Hinweis an die alte Adresse prüft M6-17b).
2. Nur der Betreiber ändert die Adresse auf Anfrage (Admin-Konsole im Tunnel); `UPDATE_EMAIL` im Realm aus.
3. Benutzername im Profil änderbar (`editUsernameAllowed`), ohne Bestätigung der neuen Adresse (nicht empfohlen: Konto an eine fremde Adresse bindbar).

**F9 — Design der Konto-Konsole** (B12). Die Konsole hat das Standard-Design mit Logo von Keycloak; das Theme `earthx` gibt es nur für Anmeldeseiten und Mails. Erreichbar wird die Konsole erst mit `accounts` (F3 = 1).
1. **Eigenes Theme für `account` mit M6-17b**, wenn die Konsole erreichbar wird; dort auch, ob die App die Konsole überhaupt verlinkt oder Passkeys nur über `kc_action` anbietet (Empfehlung).
2. Jetzt in M6-17a, ohne dass jemand die Konsole sehen kann.

**F10 — Anmeldeseiten unter erzwungener CSP** (B13, T17; Otto: „Bitte im Plan festhalten, wie …“). Befund [P\*, keycloak.v2 `template.ftl`, `login.ftl`, `password-validation.ftl`]: Die Seiten haben feste Inline-Skripte (Import-Map, Abfrage nach Anmeldung in anderen Tabs, Klick auf Einmal-Links, Firefox-Behelf, Prüfung der Passwortregeln) und Inline-Handler (`onsubmit="login.disabled = true; return true;"`, auf Seiten mit Codes auch `onclick`). Bis auf eines sind sie je Fassung von Keycloak und Realm gleich; das Skript `checkAuthSession(…)` trägt einen Wert je Anmelde-Sitzung, dafür passt kein Hash. Keycloak kennt keinen Nonce für das Theme. Keycloak setzt selbst eine erzwungene CSP nur mit `frame-src`, `frame-ancestors`, `object-src`.
1. **Eigene CSP für `/auth/` am Proxy, gebaut und erzwungen mit M5-45, nicht in M6-17a** (Empfehlung; Antwort: 1 mit der Frist aus T17, siehe Tabelle oben): `script-src 'self'` plus Hashes der festen Inline-Skripte und `'unsafe-hashes'` für die festen Handler; das eine Skript mit Wert je Sitzung holt eine überschriebene `template.ftl` im Theme `earthx` in eine Datei des Themes (Wert als `data-`Attribut). Die Hashes misst die Probe (Teil 1 rechnet sie aus den Seiten); jeder PR von Dependabot für Keycloak läuft durch die Probe, eine Abweichung ist FEHLER. M5-45 muss vor `accounts` liegen. Bis dahin berichtet die CSP nur; in M6-17a ist kein Konto offen.
2. Alle Inline-Skripte und -Handler über überschriebene Templates in Dateien des Themes; dann `script-src 'self'` ohne Hashes. Mehr Templates zu pflegen (Kopf und etwa zehn Seiten), bei jedem Update nachzuziehen.
3. `/auth/` mit `script-src 'self' 'unsafe-inline'`: nichts zu überschreiben, schützt aber nicht gegen eingeschleuste Inline-Skripte.
4. `/auth/` von der erzwungenen CSP ausnehmen; dort gilt nur Keycloaks eigene.

**Nachtrag M6-34 (17.12.2026): erfüllt.** Der Befund oben war zu eng: Werte je Sitzung, Anfrage, Domain oder Datenbank stehen auch in den Skripten für Passkeys und Security Keys, im Knopf „Restart login“, in der Abfrage nach Anmeldungen in anderen Tabs und auf der Fehlerseite von WebAuthn; der Pfad der Ressourcen trägt eine Kennung der Datenbank, und nach jedem Formular schreibt Keycloak selbst ein Skript mit einer Adresse je Anfrage. F10 = 1 trägt das: sechs Kopien im Theme statt einer, Hashes nur für feste Teile, kein `'unsafe-inline'`. Gebaut und gemessen in `docs/plans/m6/m6-34-csp-auth.md` (§1.4, §1.5, §11); B13 erwartet seitdem 0 Meldungen.

**F11 — `Server: Caddy` auf Fehlerantworten.** Auf Antworten, die Caddy für einen Fehler einer Route selbst schreibt (401 der Basic Auth, 404 einer fehlenden Datei, 502 ohne Dienst), lässt sich der Kopf `Server` mit der Caddyfile nicht entfernen: Caddy setzt ihn vor jedem Handler, und jede Löschung in einem `header`-Block wird verzögert und greift dort nicht [P\*]. Er nennt das Produkt, keine Fassung. Alle anderen Antworten tragen ihn nicht.
1. **So lassen; der Proxy-Check erwartet auf diesen drei Antworten `Caddy` und sonst keinen Kopf** (Empfehlung; so gebaut).
2. `handle_errors` nur für 401 und 404, das den Kopf entfernt; der 502 behält ihn (sonst landete er nur auf Debug-Stufe im Log).
3. Den Kopf früh auf einen leeren Wert setzen (Ersetzen statt Löschen); eine leere Zeile `Server:` widerspricht der Form des Kopfs in RFC 9110.

**F12 — Tägliche Frist für die Dumps von Keycloak** (Abstimmung mit M6-16, [#527](https://github.com/oscipal/earthX/pull/527)). Otto: Dump so ablegen, dass `deploy/dump-prune.sh` ihn erfasst. Das Skript nimmt nur Dateien direkt in seinem Ordner, im Muster `<JJJJMMTT>T<hhmmss>Z_<commit>.dump(.partial)`, und behält zwei über alle zusammen. Im selben Ordner hießen die Dumps von Keycloak so wie die der Plattform: nicht zu unterscheiden, beim selben Deploy derselbe Name, und ein Dump von Keycloak verdrängte den der Migration. Darum (gebaut): eigener Ordner `/var/lib/earthx/release/dumps/keycloak/`, Namen genau im Muster. Damit der tägliche Lauf ihn erfasst, braucht es eine Zeile in #527.
1. **`earthx-harvest-prune.service` aus #527 ruft `dump-prune.sh` ein zweites Mal mit `EARTHX_DUMPS=/var/lib/earthx/release/dumps/keycloak`** (Empfehlung; eine Zeile `ExecStart` in #527, das Skript bleibt gleich; Otto gibt das an die Sitzung von #527).
2. `dump-prune.sh` geht auch in Unterordner und zählt je Ordner (Änderung am Skript in #527).
3. Bis M6-16 gemergt ist nichts tun; `release.sh` räumt den Ordner bei jedem Deploy (ohne Deploy bleibt ein Dump länger als 14 Tage).

**Neue Fragen nach Ottos Vorgabe vom 05.12.2026** (Otto: „Wenn etwas davon in Keycloak 26.8.2 so nicht geht, frag mich mit Optionen, statt es anders zu bauen.“):

**F13 — Frische Anmeldung „mit Passwort“.** `max_auth_age` `0` erzwingt die neue Anmeldung serverseitig (gebaut). Sie läuft durch denselben Ablauf wie jede Anmeldung; hat jemand einen Passkey angelegt, bietet das Formular ihn neben dem Passwort an [P\*, `UsernamePasswordForm`], und der Passkey genügt (B6 zeigt es). Für `kc_action` wählt Keycloak keinen eigenen Ablauf, und keine der Bedingungen von 26.8.2 erkennt eine neue Anmeldung als solche (`conditional-user-configured`, `-user-role`, `-user-attribute`, `-client-scope`, `-level-of-authentication`, `-sub-flow-executed`, `-credential`) [P\*]. Einzig über die Stufe der Anmeldung (Level of Authentication) könnte die App für diesen einen Aufruf eine höhere Stufe verlangen, deren Teilablauf das Passwort fordert; ob das Passwortformular dort den Passkey weglässt, ist offen (`PasswordForm` bietet ihn ebenfalls an, wenn Passkeys an sind) [A], und der Ablauf `earthx browser` müsste umgebaut werden.
1. **So lassen: neue Anmeldung mit Passwort oder Passkey** (Empfehlung; Antwort: 1, 07.12.2026; der Passkey ist mindestens so stark wie das Passwort und an Gerät und Domain gebunden; nichts weiter zu bauen).
2. Passkeys als Weg der Anmeldung im Realm ausschalten (`webAuthnPolicyPasswordlessPasskeysEnabled: false`); dann verlangt jede Anmeldung das Passwort, Passkeys blieben nur zweiter Faktor für `operator`. Widerspricht `adr/0043` §4.6 (Passkey als freiwilliger zweiter Weg).
3. Stufen der Anmeldung: M6-17b ruft `kc_action=UPDATE_EMAIL` mit einer höheren Stufe auf, der Ablauf bekommt dafür einen Teilablauf mit Passwort; vorher eine Probe, ob der Passkey dort wirklich nicht genügt. Mehr Ablauf zu pflegen, Ausgang offen.
4. Eigener Authenticator in Java (ausgeschlossen durch die Vorgabe).

**F14 — Hinweis an die alte Adresse.** Keycloak 26.8.2 schickt beim Ändern nur den Link an die neue Adresse; einen Hinweis an die alte gibt es weder als Mail noch als Listener, und Templates bestimmen den Empfänger nicht [P\*, `EmailTemplateProvider`, `EmailEventListenerProviderFactory`]. Keycloak schreibt aber ein Ereignis `UPDATE_EMAIL` mit der alten Adresse (`previous_email`), wenn Ereignisse gespeichert werden [P\*, `UpdateEmail`, `EventAuditingAttributeChangeListener`]; im Realm sind sie aus.
1. **In M6-17a ohne Hinweis; der Hinweis kommt mit M6-17b aus der App** (Antwort: 1, 07.12.2026, mit Ottos Zusatz zur Freigabe des Mailwegs, §8): Keycloak speichert dann nur das Ereignis `UPDATE_EMAIL` (kurze Frist), `identity` liest es über die Admin-API (I14) und schickt den Hinweis an die alte Adresse. Welchen Weg die Mail der App nimmt, ist heute nicht entschieden (I13 und I14 erlauben ihn nicht); M6-17b legt Optionen vor (Empfehlung).
2. Kein Hinweis an die alte Adresse; es bleiben Passwort (F13) und Bestätigung an die neue Adresse, die Adresse wechselt erst nach dem Link.
3. Event-Listener in Java im Image von Keycloak (ausgeschlossen durch die Vorgabe; eigener Code im IdP, bei jedem Update zu prüfen).

**Bitte zurückgeben** (kein Entscheid): die Zeile `digest  quay.io/keycloak/keycloak@sha256:…` aus Teil 1, die Zeilen B1–B13 und `lauf.txt` beider Blöcke.

---

## 8. Offen, nicht in diesem PR

- **M6-17b:** `identity`, Routen `/account/…`, Client-Secrets in `api`, Vertrag in `.importlinter` (I14), `api` ins Netz `auth`, Aufräumrunde (unbestätigt 7 Tage, ruhend 24 Monate), Stufe `accounts`.
- **M6-17b, Rücksprung mit `authentication_expired`:** `/account/callback` startet die Anmeldung einmal neu, wenn Keycloak `error=temporarily_unavailable` mit `error_description=authentication_expired` schickt (Link der Mail in einem anderen Tab, B4 der Probe 3); mit stehender Sitzung ist der Nutzer dann ohne Eingabe angemeldet [S]. Ein zweiter solcher Rücksprung in Folge zeigt eine Fehlerseite statt einer Schleife.
- **M6-17b, F8 = 1 und F9 = 1:** „E-Mail ändern“ als Link mit `kc_action=UPDATE_EMAIL` (Bestätigung an die neue Adresse, vorher frische Anmeldung mit Passwort oder Passkey, F13 = 1, Adresse zweimal) und ein eigenes Theme `earthx` für die Konto-Konsole.
- **M6-17b, Hinweis an die alte Adresse (F14 = 1):** Keycloak speichert nur das Ereignis `UPDATE_EMAIL` mit kurzer Frist, `identity` liest es über die Admin-API (I14) und schickt den Hinweis an die alte Adresse. Der Mailversand der App ist ein neuer ausgehender Weg und braucht vorher Ottos Freigabe in `KLAERUNGEN.md` B8; M6-17b legt ihn als Frage mit Optionen vor und baut ihn nicht ohne Freigabe.
- **M6-16:** Fangwert-Test über die Logs des IdP.
- **CSP für `/auth/` (F10 = 1):** eigene CSP am Proxy nach §7a F10, erzwungen spätestens vor Stufe 3 (Öffnung), mit M5-45 oder M6-18, was zuerst kommt (`adr/0043` T17); keine Voraussetzung für Stufe 2 (`accounts`). Bis dahin berichtet sie nur. Befund der Inline-Skripte in §7a F10. Erzwungen seit M6-34 (Nachtrag in §7a F10).
- **Ob Keycloak beim Export Passwort-Hashes mitnimmt** (`adr/0043` §13): nicht für den Betrieb nötig; prüft ein späterer Wechsel.
- **M6-17b, Blacklist (F2 = 2):** die größere Liste aus SecLists, beim Einbinden auf die Mindestlänge des Realms (12 Zeichen) gefiltert; Quelle, Fassung und Lizenz nennt der Plan von M6-17b, Otto entscheidet dort.
- **Nur die Datenbank `keycloak` aus einem Satz der Sicherung zurückspielen:** `earthx-backup restore` spielt nur alles zusammen in eine leere Plattform ein. Nach einem Update von Keycloak reicht der lokale Dump vor dem Wechsel des Images (F5, `docs/betrieb.md` §4.2); ein Schritt aus der Sicherung kommt erst mit pgBackRest (`adr/0043` §7.5).
- **M6-16 L8 ([#527](https://github.com/oscipal/earthX/pull/527)):** die tägliche Löschung abgelaufener Dumps baut M6-16 als `deploy/dump-prune.sh` (Muster `^<JJJJMMTT>T<hhmmss>Z_<commit 7–40 hex>.dump(.partial)?$`, nur direkt im Ordner, höchstens zwei, 14 Tage). Die Dumps von Keycloak liegen in `/var/lib/earthx/release/dumps/keycloak/` im selben Muster; damit der tägliche Lauf sie erfasst, ruft die Unit von M6-16 das Skript ein zweites Mal mit `EARTHX_DUMPS=/var/lib/earthx/release/dumps/keycloak` auf (F12 = 1). Erledigt: mit #527 in `main`, nach dem Merge von `main` in diesen Branch am 07.12.2026 hier enthalten.
- **`kcadm` mit zweitem Faktor:** ob der dauerhafte Admin mit TOTP sich über `kcadm` anmelden kann, prüft Otto in P8 (`docs/betrieb.md` §4.2); sonst gehen Realm-Änderungen nach K5 über die Admin-Konsole im Tunnel.
- **Versanddienst:** Konto, DNS und AV-Vertrag macht Otto (Phase P8); Logfrist prüft M6-14 (A15).
