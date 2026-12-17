# M6-34 — Erzwungene CSP für die Seiten von Keycloak unter `/auth/`

**Stand:** 17.12.2026, **Fassung 1: Plan mit Fragen (§9).** Gebaut wird erst nach den Antworten.
**Aufgabe:** M6-34 laut `docs/plans/m6/m6-18-login-frontend.md` §2.8 (F7 = 1, Auflage c) und `adr/0043` T17 mit den
Nachträgen zu F10 und M6-18 F7. Auftrag Otto 17.12.2026, **Stufe B**, höchstens zwei Bau-PRs neben diesem Plan-PR
([#573](https://github.com/oscipal/earthX/pull/573)).

**Grundlage:** `docs/plans/m6/m6-17a-idp-betrieb.md` §7a F10 (Befund, Entscheidung F10 = 1), §5.2 B13; `adr/0043` T17
und §13a/§13b (Nachträge F10, M6-18 F7); `docs/plans/m6/m6-18-login-frontend.md` §2.8; `docs/plans/m6/m6-17b-konten-backend.md`
§5.1 (Probe, A11); `deploy/proxy/Caddyfile` (Snippet `csp`, Blöcke `header /auth/*`); `deploy/auth/theme/earthx`;
`deploy/auth/compose.probe.yaml`; `deploy/auth/probe/`; `deploy/auth/realm/earthx-realm.json`;
`backend/tests/compose/test_proxy.py`, `test_proxy_csp_hosts.py`; `backend/tests/test_deploy_auth.py`; `deploy/proxy/check.sh`;
`docs/lokale-pruefung.md`; **Quelltext von Keycloak 26.8.3** (Tag `26.8.3` des Repos keycloak/keycloak auf GitHub,
Commit `877a59c2`): `themes/.../theme/keycloak.v2/login/*.ftl`, `base/login/*.ftl`, `base/login/resources/js/`,
`services/.../forms/login/freemarker/model/UrlBean.java`, `services/.../Urls.java`, `common/.../Version.java`,
`server-spi-private/.../BrowserSecurityHeaders.java`, `ContentSecurityPolicyBuilder.java`, `UsernamePasswordForm.java`.

**Grenzen:** Modulgrenzen laut `architekturplan.md` 3.1 (es ändert sich nur `deploy/`, das Theme und Tests; kein Modul
des Backends). Keine Adressen, Domains, Konten oder Kennungen im Repo; nur Variablen und die Wegwerfwerte der Probe
(`localhost`, `*.probe.invalid`). Keine Änderung an `.github/`. Oberflächentexte nur Englisch. Die CSP der App-Seiten
bleibt unverändert.

**Belegstufen** wie `adr/0042`: **M** gemessen, **P** im Repo gelesen, **P\*** Primärquelle als Quelltext gelesen,
**S** Vorwissen, Wortlaut nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Der Befund aus F10 ist zu eng.** Nicht nur `checkAuthSession(…)` trägt einen Wert je Sitzung. Werte je Anfrage
   oder je Umgebung stehen auch in den Skripten für Passkeys und Security Keys (Challenge, Kennung, Adresse), im
   Neustart-Knopf der Anmeldung (`onclick` mit der vollen Adresse samt Domain), in der Abfrage nach Anmeldung in anderen
   Tabs (volle Adresse samt Domain) und auf der Fehlerseite von WebAuthn (Kennung der Ausführung aus der Datenbank von
   Keycloak). Für keinen davon passt ein Hash, der in der Probe und am Server gleich ist (§1) [P\*].
2. **Regel (Empfehlung F1 = 1):** Hash nur für Inline-Teile, deren Text an keiner Sitzung, Domain oder Datenbank hängt.
   Alles mit solchen Werten kommt in ein überschriebenes Template des Themes `earthx`: Werte als `data-`Attribute,
   Code in einer Datei des Themes. Das ergibt **6 überschriebene Templates** (`template.ftl`, `passkeys.ftl`,
   `password-validation.ftl`, `webauthn-register.ftl`, `webauthn-authenticate.ftl`, `webauthn-error.ftl`), **3 Hashes
   für Skripte** und **4 Hashes für feste Handler** mit `'unsafe-hashes'` (§2).
3. **Updates von Keycloak fallen auf** (Empfehlung F2 = 1): eine Liste aller Inline-Teile von `keycloak.v2` und `base`
   im Repo (`deploy/auth/csp/inline.tsv`, je Teil Template, Digest und Entscheidung), erzeugt von einem Skript aus dem
   Tag; ein Test macht jeden PR von Dependabot rot, bis die Liste zur neuen Fassung passt; die Probe vergleicht die
   Liste mit den Templates im echten Image; eine Zeile in `docs/betrieb.md` sagt, was bei rotem Test zu tun ist (§3).
4. **Eine Kopfzeile kommt an:** Der zurückgestellte `header` des Proxys ersetzt Keycloaks eigene CSP
   (`frame-src 'self'; frame-ancestors 'self'; object-src 'none'`). Die neue CSP für `/auth/` enthält alle drei
   Direktiven, gleich oder enger. `form-action 'self'` trägt alle Rücksprünge, weil App und Keycloak einen Ursprung
   haben; WebAuthn hängt an keiner Direktive (§4).
5. **Prüfung:** Wegwerf-Projekt `earthx-auth-probe` wie M6-17b §5.1 mit zwei Blöcken (Start, Ende) und 16
   Browser-Schritten; Ziel: 0 CSP-Meldungen in der Konsole, jeder Ablauf geht. Ein zweiter Durchgang darf die Hashes
   aus Chromes Meldungen nutzen (§7).
6. **Schnitt (Empfehlung F6 = 1):** ein Bau-PR; rund 1 450 Zeilen, davon rund 600 angepasste Kopien von Templates und
   rund 150 erzeugte Zeilen (§8).

---

## 1. Befund: Seiten unter `/auth/` und ihre Inline-Teile [P\*]

### 1.1 Was die Seiten von `keycloak.v2` gemeinsam haben (`template.ftl`)

Jede Seite des Login-Themes rendert `registrationLayout` aus `template.ftl` (die Seiten aus `base`, die `keycloak.v2`
nicht hat, importieren `template.ftl` ebenfalls und bekommen über die Theme-Kette dasselbe). Darin:

| # | Teil | Text hängt ab von | Folge |
|---|---|---|---|
| T1 | `<script type="importmap">` mit `${url.resourcesCommonPath}/vendor/rfc4648/rfc4648.js` | Fassung von Keycloak und `KC_HTTP_RELATIVE_PATH`: der Pfad ist `/auth/resources/26.8.3/common/keycloak` (`Urls.themeRoot` = `/resources/<Version.RESOURCES_VERSION>`, `RESOURCES_VERSION` = Fassung in Kleinbuchstaben; `UrlBean.getResourcesCommonPath` nimmt nur den Pfad, keine Domain) | Hash; wechselt mit **jeder** Fassung, ist aber ohne Keycloak berechenbar. Muss inline bleiben: eine Import-Map aus einer Datei gibt es nicht [S] |
| T2 | Skript für den dunklen Modus | nur bei `darkMode=true`; das Theme setzt `darkMode=false` [P] | nicht gerendert |
| T3 | `startSessionPolling(${url.ssoLoginInOtherTabsUrl?c})` | `UrlBean.getSsoLoginInOtherTabsUrl` = volle Adresse mit Domain (`Urls.realmLoginRestartPage(baseURI, …)`) | kein Hash möglich, der in Probe und Server gilt |
| T4 | Klick auf Einmal-Links (`a[data-once-link]`) | nichts | Hash |
| T5 | `checkAuthSession(${authenticationSession.authSessionIdHash?c})` | Anmelde-Sitzung | kein Hash möglich |
| T6 | `const isFirefox = true;` (Behelf für einen Fehler von Firefox) | nichts | Hash |
| T7 | Knopf `reset-login` mit `onclick="location.href='${url.loginRestartFlowUrl}'"` (im Makro `username`, sichtbar, sobald der Benutzer feststeht: neue Anmeldung vor „Change email“ und vor „Delete account“, zweiter Faktor) | volle Adresse mit Domain | kein Hash möglich |
| T8 | Sprachwahl `onchange="if (this.value) window.location.href=this.value"` | nichts | nicht gerendert: `internationalizationEnabled` ist aus [P] |
| T9 | „Try another way“: `href="javascript:document.forms['kc-select-try-another-way-form'].requestSubmit()"` | nichts | gerendert, sobald ein Konto zwei zweite Faktoren hat (Operator mit Security Key und OTP). Ob `'unsafe-hashes'` in Chrome auch `javascript:`-Adressen trägt, ist nicht sicher [S]; darum Knopf mit Datei |
| T10 | „Switch organization“, ebenfalls `javascript:` | Organisationen sind aus [S] | nicht gerendert |

Externe Skripte (`scripts=js/earthx-email-confirm.js`, `passwordVisibility.js`, `authChecker.js` u. a.) liegen unter
`/auth/resources/…` und sind `'self'`.

### 1.2 Seiten im Realm `earthx`, je Ablauf

Grundlage sind Realm (`earthx-realm.json`: Ablauf `earthx browser` mit Passwortformular und bedingtem zweiten Faktor
für `operator` aus `webauthn-authenticator` oder `auth-otp-form`; Passkeys an; Registrierung nur mit E-Mail;
`verifyEmail`, `resetPasswordAllowed`; i18n aus) und die Links der App (`identity/accounts.py`: `kc_action` für
`UPDATE_EMAIL`, `UPDATE_PASSWORD`, `webauthn-register-passwordless`, `delete_credential:<Kennung>`; „Delete account“
als frische Anmeldung mit `prompt=login`, `max_age=0`).

| Ablauf | Template(s) | Inline-Teile außer `template.ftl` |
|---|---|---|
| Anmeldung | `login.ftl` + `passkeys.ftl` (Passkeys an: `UsernamePasswordForm` setzt die Daten für „Conditional UI“) | Handler `onsubmit="login.disabled = true; return true;"`; Skript in `passkeys.ftl` mit `challenge`, `isUserIdentified`, `rpId`, `userVerification`, `createTimeout`, `mediation`, `authenticatorAttachment` und zwei Texten → **Challenge je Anfrage** |
| Registrierung | `register.ftl` (nur E-Mail, kein Passwortfeld) | Skript aus `password-validation.ftl` (wird immer gerendert, auch ohne Feld `password`): `${url.resourcesPath}` (Fassung), Werte der Passwortregel, Texte. Fest je Fassung und Realm, wechselt mit jeder Fassung. reCAPTCHA-Skript nur mit reCAPTCHA (aus) |
| Mail bestätigen | Link → `info.ftl` oder `login-update-password.ftl` (erstes Passwort) | `onsubmit="login.disabled = true; return true;"`; Skript aus `password-validation.ftl` |
| Passwort vergessen / setzen | `login-reset-password.ftl` → Mail → `login-update-password.ftl`; „Change password“ ebenso | wie oben; `login-reset-password.ftl` selbst hat nichts |
| Abmelden mit Rückfrage | `logout-confirm.ftl` (aus `base`) | `onsubmit="confirmLogout.disabled = true; return true;"` |
| Fehlerseiten | `error.ftl`, `info.ftl`, `login-page-expired.ftl` (aus `base`); `webauthn-error.ftl` | `error`, `info`, `login-page-expired`: nichts. `webauthn-error.ftl`: Skript `refreshPage` mit `${execution?c}` (Kennung der Ausführung aus der Datenbank von Keycloak, bei Probe und Server verschieden) und Handler `onclick="refreshPage()"` |
| Neue Anmeldung vor „Change email“ und „Delete account“ | `login.ftl` mit festem Benutzernamen | T7 (`reset-login`), `onsubmit` wie oben, `passkeys.ftl` |
| Passkey anlegen (`webauthn-register-passwordless`) | `webauthn-register.ftl` | Skript mit `challenge`, `userid`, `username` (Adresse), Algorithmen, `excludeCredentialIds` → **je Anfrage und Konto** |
| Passkey entfernen (`delete_credential`) | `delete-credential.ftl` | nichts |
| E-Mail ändern (`UPDATE_EMAIL`) | `update-email.ftl` | nichts (das zweite Feld kommt aus `earthx-email-confirm.js`) |
| Konto löschen | frische Anmeldung (oben); das Löschen selbst macht `api` | wie Anmeldung; `delete_account` ist aus [P] |
| Operator: Security Key anlegen | `webauthn-register.ftl` (Pflichtaktion `webauthn-register`) | wie Passkey anlegen |
| Operator: zweiter Faktor mit Security Key | `webauthn-authenticate.ftl` | Skript mit `challenge`, `isUserIdentified`, `rpId` → je Anfrage; bei Abbruch `webauthn-error.ftl` |
| Operator: OTP einrichten (`CONFIGURE_TOTP`) | `login-config-totp.ftl` | nichts; QR-Code als `data:`-Bild |
| Operator: zweiter Faktor mit OTP | `login-otp.ftl` | `onsubmit` wie oben; Skript `toggleOTP` (fester Text aus einer Eigenschaft des Themes); bei mehr als einem OTP-Gerät je Gerät `onclick="toggleOTP(<n>, '<Kennung>')"` → Kennung je Konto (F3) |
| Operator: „Try another way“ | `select-authenticator.ftl` | `onclick="document.forms[0].requestSubmit()"`, `…[1]…` (fester Text je Position) |

**Nicht erreichbar über die App, aber im Realm an oder als Template vorhanden** (bekommen keinen Hash; eine Hand-Adresse
mit `kc_action` kann `CONFIGURE_RECOVERY_AUTHN_CODES` noch aufrufen, dann sperrt die CSP die Knöpfe der Seite, mehr
nicht; F7): `login-recovery-authn-code-config.ftl` (Handler, Skript), `code.ftl` (nur OOB), `login-oid4vp.ftl`,
`login-passkeys-conditional-authenticate.ftl` (anderer Authenticator, nicht im Ablauf), `frontchannel-logout.ftl`
(Client ohne Frontchannel-Logout), `saml-post-form.ftl`, `select-organization.ftl`, `register.ftl` mit reCAPTCHA,
`terms.ftl` (`TERMS_AND_CONDITIONS` aus), `delete-account-confirm.ftl` (`delete_account` aus). OIDC-Antworten mit
`response_mode=form_post` und die Seiten für `keycloak-js` (`login-status-iframe.html`, `3p-cookies`) nutzt die
Plattform nicht.

### 1.3 Stile

In den erreichbaren Templates gibt es kein `style=`-Attribut und kein `<style>`; die Skripte von Keycloak setzen
Stile nur über das DOM (`element.style.…`), das fällt nicht unter `style-src` [P\*]. `style=` steht nur in
`login-oid4vp.ftl`, `login-passkeys-conditional-authenticate.ftl` und `frontchannel-logout.ftl` (nicht erreichbar).
Daher `style-src 'self'` ohne Hash (F4). Bilder: das Logo und PatternFly (`'self'`), der QR-Code und Grafiken aus
PatternFly als `data:`.

### 1.4 Korrektur zu F10

F10 nannte als einzigen Teil mit Wert je Sitzung `checkAuthSession`. Dazu kommen T3, T7, `passkeys.ftl`,
`webauthn-register.ftl`, `webauthn-authenticate.ftl` und `webauthn-error.ftl` (§1.1, §1.2). Die Entscheidung F10 = 1
(eigene CSP, Hashes, `'unsafe-hashes'`, Überschreiben für Werte je Sitzung) trägt das ohne Änderung; es werden nur mehr
Templates überschrieben als die eine `template.ftl`. `m6-17a` F10 bekommt beim Bau einen Nachtrag.

---

## 2. Hash oder Überschreiben

### 2.1 Was bei einem Update von Keycloak bricht

- **Hash:** bricht, sobald sich ein Zeichen des Teils ändert. Bei T1 und dem Skript aus `password-validation.ftl`
  sicher bei **jeder** Fassung (der Pfad trägt die Fassung). Bei festen Handlern (`login.disabled = true; return true;`
  steht seit vielen Fassungen so [S]) selten. Bricht ein Hash, sperrt der Browser den Teil; das fällt nur auf, wenn
  jemand hinsieht. Der Test aus §3 macht es vor dem Merge sichtbar.
- **Überschreiben:** bricht nicht an der CSP, aber an der Logik: Ändert Keycloak das Template oder die Werte, die es
  bekommt (neue Felder für WebAuthn, umbenannte Variablen), rendert die Kopie den alten Stand, im schlechtesten Fall
  mit einem Fehler von FreeMarker. Jede Kopie muss bei jedem Update mit dem neuen Original verglichen werden.
- **Hashes je Umgebung** (Domain, Kennungen aus der Datenbank) gehen nicht: Die Probe misst andere Werte als der Server,
  und eine Domain gehört nicht ins Repo.

### 2.2 Empfehlung (F1 = 1)

**Regel:** Ein Inline-Teil bekommt einen Hash, wenn sein Text an keiner Sitzung, Anfrage, Domain oder Datenbank hängt
und der Test ihn ohne Keycloak nachrechnen kann oder er seit Jahren gleich ist. Alles andere kommt in eine Kopie im
Theme `earthx`: Werte als `data-`Attribute (FreeMarker maskiert sie), der Code als Datei
`login/resources/js/earthx-csp.js` (ES-Modul, `'self'`). Die Kopien weichen vom Original nur an diesen Stellen ab und
tragen im Kopf die Fassung und den Digest des Originals; so bleibt der Vergleich bei einem Update klein.

Begründung: Die Teile mit Werten je Sitzung erzwingen Kopien ohnehin. Innerhalb einer Kopie behalten feste Teile, die
der Test aus der eigenen Datei nachrechnet (T1, T4, T6), ihren Hash: ein Unterschied zum Original weniger, kein
Risiko, weil der Test den Hash aus genau der Datei rechnet, die Keycloak rendert. Die festen Handler bleiben im
Original und bekommen `'unsafe-hashes'`: Fünf weitere Kopien (`login.ftl`, `login-update-password.ftl`,
`logout-confirm.ftl`, `login-otp.ftl`, `select-authenticator.ftl`) nur für je eine Zeile wären mehr Pflege als vier
Hashes, die sich selten ändern. `password-validation.ftl` wird kopiert statt gehasht, weil sein Hash bei jeder Fassung
bricht und der Test ihn ohne die Texte von Keycloak nicht nachrechnen kann.

| | Teil | Weg |
|---|---|---|
| O1 | `template.ftl`: T3, T5, T7, T9 | Kopie; Werte in `data-`Attributen eines leeren Elements, Code in `earthx-csp.js`; T7 und T9 werden `<button>` mit `data-`Adresse bzw. Formular |
| O2 | `passkeys.ftl` | Kopie; Werte in `data-`Attributen des Formulars `webauth`; `earthx-csp.js` importiert `webauthnAuthenticate.js` und `passkeysConditionalAuth.js` |
| O3 | `password-validation.ftl` | Kopie; Regeln und Texte als JSON in einem `data-`Attribut des `<template>`; Code in `earthx-csp.js` mit `password-policy.js` |
| O4 | `webauthn-register.ftl` | Kopie; Werte in `data-`Attributen des Knopfs; `earthx-csp.js` mit `webauthnRegister.js` |
| O5 | `webauthn-authenticate.ftl` | Kopie; wie O4 mit `webauthnAuthenticate.js` |
| O6 | `webauthn-error.ftl` | Kopie; Kennung der Ausführung als `data-`Attribut, Listener statt `onclick` |
| H1 | T1 Import-Map | Hash; der Test rechnet ihn aus O1, der Fassung im Image-Tag und `/auth` |
| H2 | T4 Einmal-Links | Hash; der Test rechnet ihn aus O1 |
| H3 | T6 `isFirefox` | Hash; der Test rechnet ihn aus O1 (inline gelassen, weil unklar ist, ob der Behelf als Datei noch wirkt [S]) |
| H4 | Skript `toggleOTP` in `login-otp.ftl` | Hash; gemessen in der Probe, Teil-Digest in der Liste (§3) |
| H5 | `login.disabled = true; return true;` | Hash mit `'unsafe-hashes'`; der Test rechnet ihn aus dem Text der Liste |
| H6 | `confirmLogout.disabled = true; return true;` | wie H5 |
| H7, H8 | `document.forms[0].requestSubmit()`, `document.forms[1].requestSubmit()` | wie H5 (zwei Faktoren des Operators) |

`script-src 'self' 'unsafe-hashes' <H1…H8>`, kein `'unsafe-inline'`, kein `'unsafe-eval'`, kein `'strict-dynamic'`.
`'unsafe-hashes'` erlaubt nur Handler mit genau diesem Text; ein eingeschleuster Handler mit demselben Text kann nur
einen Knopf sperren.

Die CRLF-Gefahr (Ottos Checkout unter Windows ändert Bytes, der Hash der Probe passt dann nicht zum Server) besteht
nicht: `.gitattributes` setzt `eol=lf` für alles [P].

---

## 3. Updates von Keycloak auffällig machen (F2)

Dependabot öffnet je Fassung einen PR mit neuem Tag und Digest in `compose.prod.yaml` und `deploy/auth/compose.probe.yaml`
(`docs/betrieb.md` §4.2) [P]. Drei Stufen, damit ein geänderter Inline-Teil nicht still eine Seite sperrt:

1. **Liste im Repo, Test in der CI** (`deploy/auth/csp/inline.tsv`, erzeugt von `deploy/auth/csp/inventory.py` aus
   einem Checkout des Tags; das Skript läuft in einer Sitzung, die CI holt nichts):
   - Kopfzeile mit der Fassung; je Template aus `keycloak.v2/login` und `base/login` der Digest der Datei; je
     Inline-Teil (Skript ohne `src`, Handler `on…=`, `javascript:`, `style=`) Art, Digest des Rohtexts und Entscheidung
     (`H<n>`, `O<n>` oder `unreachable: <Grund>`).
   - Test (neu `backend/tests/test_deploy_auth_csp.py`): Fassung der Liste = Tag von `auth` in beiden Compose-Dateien
     (ein PR von Dependabot wird **rot** mit dem Text, was zu tun ist); jeder Teil hat eine Entscheidung; die Hashes
     H1–H3 und H5–H8 rechnet der Test selbst nach (aus O1 bzw. dem Handler-Text), H4 steht in der Liste; die Menge der
     Hashes in der Liste ist genau die im `Caddyfile`; jede Kopie O1–O6 nennt im Kopf Fassung und Digest ihres Originals,
     und beide stimmen mit der Liste; die Kopien enthalten außer T1, T4, T6 kein Inline-Skript, keinen Handler, kein
     `javascript:` und kein `style=`; jedes `data-`Attribut, das `earthx-csp.js` liest, steht in einer Kopie.
   - Nach dem Erzeugen zeigt `git diff` der Liste genau, welche Teile sich geändert haben oder neu sind.
2. **Schritt in der Probe:** Teil 1 kopiert das Theme-JAR aus dem laufenden Image und vergleicht die Digests der
   Templates mit der Liste (PowerShell, `System.IO.Compression`); Abweichung = `FEHLER` mit dem Namen des Templates.
   Das prüft, dass die Liste zum echten Image passt, nicht nur zum Tag auf GitHub. Dazu rechnet `deploy/auth/probe/check.sh`
   die Hashes aller Inline-Teile der Seiten, die ohne Anmeldung erreichbar sind (Anmeldung, Registrierung, „Forgot
   password?“, Abmelden mit Rückfrage, Fehlerseite), und meldet jeden, der nicht in der Kopfzeile steht.
3. **Zeile in `docs/betrieb.md` §4.2** (Update-Weg): Ein PR von Dependabot für Keycloak ist erst fertig, wenn
   `test_deploy_auth_csp.py` grün ist: in einer Sitzung `inventory.py` gegen den neuen Tag, Diff der Liste lesen,
   geänderte Kopien O1–O6 nachziehen, neue Teile einordnen, Hashes im `Caddyfile`; danach die Probe aus §7 mit der
   neuen Fassung, auch bei Nebenfassungen. Merge erst nach grüner Probe.

Ohne Stufe 1 bliebe nur die Probe, und die läuft nur, wenn jemand daran denkt; mit Stufe 1 kann ein PR von Dependabot
nicht grün werden, ohne dass jemand die Liste ansieht.

---

## 4. Wechselwirkung mit Keycloaks CSP und dem Proxy

**Was Keycloak selbst sendet** [P\*]: Ohne `browserSecurityHeaders` im Realm (so `earthx-realm.json`) gelten die
Standards aus `BrowserSecurityHeaders`: `Content-Security-Policy: frame-src 'self'; frame-ancestors 'self'; object-src
'none';` (`ContentSecurityPolicyBuilder.create()`), `X-Frame-Options: SAMEORIGIN`, kein `…-Report-Only`.

**Was heute im Browser ankommt** [P]: Der Proxy setzt unter `/auth/*` `Content-Security-Policy-Report-Only` (früh und
zurückgestellt); Keycloaks erzwungene `Content-Security-Policy` geht unverändert durch. Zwei Kopfzeilen.

**Was nach M6-34 ankommt** [A, Caddy-Verhalten laut Kommentar im `Caddyfile` und M6-04 P]: Der zurückgestellte Block
`header /auth/* { defer … Content-Security-Policy … }` setzt die Kopfzeile, wenn die Antwort geschrieben wird, und
ersetzt damit die gleichnamige von Keycloak; es bleibt **genau eine** CSP. Der frühe Block deckt die Antworten, die
Caddy selbst schreibt (`404` des gesperrten Rests von `/auth/`, `401`, `502`). `check.sh` prüft „genau eine CSP, kein
`-Report-Only`“ je Pfad.

**Neue CSP für `/auth/`** (Snippet `csp_auth`, Vorschlag):

```text
default-src 'self'; script-src 'self' 'unsafe-hashes' <H1…H8>; style-src 'self'; img-src 'self' data:;
connect-src 'self'; font-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self';
frame-ancestors 'none'
```

| Direktive | Keycloak | neu | geht etwas verloren? |
|---|---|---|---|
| `frame-src` | `'self'` | `'self'` | nein (F5) |
| `frame-ancestors` | `'self'` | `'none'` wie die App | enger; nichts rahmt die Seiten ein (die Plattform nutzt `keycloak-js` nicht) |
| `object-src` | `'none'` | `'none'` | nein |
| `X-Frame-Options` | `SAMEORIGIN` | bleibt | nein |

**`form-action` und Weiterleitungen** [A; Chrome wendet `form-action` auch auf die Weiterleitung nach einem Absenden an, S]:
Alle Formulare posten an `/auth/realms/earthx/login-actions/…` oder `…/logout/logout-confirm` (`'self'`). Danach leitet
Keycloak an `redirect_uri` (`https://${EARTHX_DOMAIN}/account/callback`) oder `post.logout.redirect.uris`
(`https://${EARTHX_DOMAIN}/`) weiter, beide derselbe Ursprung (`adr/0042` §7.2, F7 = 1); in der Probe
`http://localhost:18080/…`, ebenso. Links aus Mails sind Navigationen per GET, keine Formulare; die Seiten dahinter
posten wieder an `'self'`. Später (Stufe L1, Login-Anbieter) sind die Knöpfe der Anbieter Links per GET auf
`/auth/realms/earthx/broker/…`; die Weiterleitung zum Anbieter fällt nicht unter `form-action` [S]; das prüft dann die
Probe von L1.

**WebAuthn:** `navigator.credentials` hängt an keiner Direktive; die Skripte dafür sind Dateien unter `'self'`
(`webauthnRegister.js`, `webauthnAuthenticate.js`, `passkeysConditionalAuth.js`, Import über die Import-Map H1). Der QR-Code
für ein Handy (Hybrid) zeichnet der Browser selbst.

**`connect-src 'self'`:** `authChecker.js` fragt nur bei OID4VP einen Status ab (nicht erreichbar); sonst kein `fetch`.

---

## 5. Bau (nach den Antworten)

| Datei | Änderung |
|---|---|
| `deploy/proxy/Caddyfile` | Snippet `(csp_auth)`; `header /auth/*` früh und zurückgestellt mit `Content-Security-Policy` aus `csp_auth`; Kommentar zum Snippet `csp` ohne „only reports“ |
| `deploy/auth/theme/earthx/login/` | Kopien O1–O6 (`*.ftl`), `resources/js/earthx-csp.js`; `theme.properties` unverändert bis auf den Kommentar |
| `deploy/auth/csp/inline.tsv`, `deploy/auth/csp/inventory.py` | Liste und Erzeuger (§3) |
| `backend/tests/test_deploy_auth_csp.py` (neu) | §3 Stufe 1; Fehlerfälle: fehlender Hash, überzähliger Hash, Kopie mit Handler, Kopie mit altem Digest, Fassung ungleich Tag, `data-`Attribut ohne Leser |
| `backend/tests/compose/test_proxy.py` | `/auth/*` erzwungen mit `csp_auth`, App-Seiten unverändert mit `csp`; kein `-Report-Only` mehr; `csp_auth` ohne `'unsafe-inline'`, `'unsafe-eval'`, `https:`, `*`; die drei Direktiven von Keycloak gleich oder enger |
| `backend/tests/compose/test_proxy_csp_hosts.py` | nur, falls er `/auth/` annimmt (beim Bau prüfen) |
| `deploy/proxy/check.sh` | je Pfad unter `/auth/` genau eine `Content-Security-Policy` gleich `csp_auth`, kein `-Report-Only` |
| `deploy/auth/probe/check.sh` | Kopfzeile wie oben; Hashes der Inline-Teile der anonymen Seiten (§3 Stufe 2) |
| `adr/0043` T17 | Nachtrag: erfüllt mit M6-34 |
| `m6-17a` §7a F10 | Nachtrag: Befund ergänzt (§1.4), erfüllt |
| `docs/betrieb.md` §4.2 | Zeile für Dependabot (§3 Stufe 3) |
| `docs/go-live.md` P8.13a D10 | keine Ausnahme mehr für `/auth/` |
| `docs/ENTSCHEIDUNGSLOG.md` | Zeile mit den Antworten |

Vor dem Lauf bei Otto rendere ich die Seiten in der Sitzung mit der Distribution 26.8.3 (Java 21 ist da) und Caddy
gegen das echte `Caddyfile`, rechne die Hashes nach und sehe die Konsole in Chromium an [geplant, M]. Das ersetzt die
Probe nicht (anderes Image, keine Mail, keine Passkeys).

Lokal laufen: `pytest` mit `backend/tests/compose/test_proxy.py`, `backend/tests/compose/test_proxy_csp_hosts.py`,
`backend/tests/test_deploy_auth.py`, `backend/tests/test_deploy_auth_csp.py` (sortiert, ein Lauf), `ruff check backend`,
`shellcheck` über die geänderten Skripte, `caddy adapt`. Die volle Suite prüft die CI.

---

## 6. Risiken und offene Punkte

- **Überschriebene Templates rendern still alt.** Gegenmittel: Digest des Originals im Kopf jeder Kopie (§3), Probe mit
  Prüfung der Logs von Keycloak auf Fehler von FreeMarker (Teil 3).
- **`isFirefox` (T6):** bleibt inline mit Hash, um den Behelf nicht zu verändern.
- **Hand-Adressen mit `kc_action`** für Aktionen ohne Weg in der App (Wiederherstellungscodes) zeigen eine Seite mit
  gesperrten Knöpfen (F7).
- **Mehrere OTP-Geräte** beim Operator (F3).
- **Meldungen von Chrome:** Ob Chrome bei einem gesperrten Handler den Hash in der Meldung nennt, ist [S]. Fehlt er,
  rechne ich ihn aus dem Quelltext der Seite (Template-Name aus E1–E15).

---

## 7. Prüfung auf Ottos Rechner (nach dem Bau)

Rahmen wie M6-17b §5.1: Wegwerf-Projekt `earthx-auth-probe` aus `deploy/auth/compose.probe.yaml`, Ports nur auf
`127.0.0.1` (18080 Proxy mit echtem `Caddyfile`, 18025 Mailpit), Wegwerf-Secrets, am Ende `down -v`. Keine `api`: der
Rücksprung nach `/account/callback` endet mit `502`; die Adresszeile zählt als angemeldet.

**Ausnahme von „kein up/down“** (wie A11 in M6-17b; **zur Freigabe in F8**): nur die Projekte `earthx-auth-probe` und
`earthx-auth-probe-check`, Compose über `$dc` mit festem Projektnamen; das steht im Kopf jedes Blocks.

Die PR-Nummer `<n>` setze ich beim Bau ein. Aufruf Teil 1:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr <n> -Name m6-34-probe-start
```

<!-- local-check:m6-34-probe-start -->
```powershell
# M6-34 Probe, Teil 1 von 3 (Plan 7): startet das Wegwerf-Projekt earthx-auth-probe mit Theme, Realm und Caddyfile
# dieses PR, prueft Kopfzeilen und Inline-Teile der Seiten ohne Anmeldung und vergleicht die Templates im Image mit
# deploy/auth/csp/inline.tsv.
# AUSNAHME von kein up (F8, wie A11 in M6-17b, nur fuer diese Aufgabe): eigener Projektname earthx-auth-probe, eigene
# Ports nur auf 127.0.0.1 (18080 Proxy, 18025 Mailpit), eigene Volumes und Netze, Mailpit statt Relay. Ottos Stack
# bleibt unberuehrt. Compose laeuft ueber die Variable $dc mit festem Projektnamen; darum greift die Vorpruefung
# nicht. Der Check des Proxys laeuft im Wegwerf-Projekt earthx-auth-probe-check. Teil 3 (m6-34-probe-end) entfernt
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
function Line([bool]$Good, [string]$Text) {
    if ($Good) { Write-Host "ok      $Text" } else { Write-Host "FEHLER  $Text"; $script:fails++ }
}

foreach ($project in @('earthx-auth-probe', 'earthx-auth-probe-check')) {
    foreach ($kind in @(@('ps', '-aq'), @('volume', 'ls', '-q'), @('network', 'ls', '-q'))) {
        Run (@('docker') + $kind + @('--filter', "label=com.docker.compose.project=$project"))
        if ($script:Code -ne 0) { throw 'Docker antwortet nicht.' }
        if (@($script:Lines | Where-Object { $_ }).Count) { throw "Vom Projekt $project ist noch etwas da ($($kind[0])); erst Teil 3 (m6-34-probe-end)." }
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
if ($script:Code -ne 0) { throw 'Postgres der Probe wurde nicht gesund (docker.txt); danach Teil 3.' }
Run (@('docker') + $dc + @('exec', '-T', 'postgres', 'bash', '/earthx/db.sh'))
Show '^auth db:'
if ($script:Code -ne 0) { throw 'db.sh ist gescheitert (docker.txt); danach Teil 3.' }
Run (@('docker') + $dc + @('up', '-d', '--wait', '--wait-timeout', '420'))
$seconds = [int]((Get-Date) - $started).TotalSeconds
if ($script:Code -ne 0) { throw "Das Projekt wurde nach $seconds s nicht gesund (docker.txt); danach Teil 3." }
Write-Host "ok      Start bis gesund: $seconds s"

Run (@('docker') + $dc + @('exec', '-T', 'auth', 'bash', '/probe/setup.sh'))
Show '^(ok|FEHLER|setup:)'
if ($script:Code -ne 0) { $fails++ }
# Kopfzeilen unter /auth/ und die Hashes der Inline-Teile der Seiten ohne Anmeldung (Plan 3, Stufe 2).
Run (@('docker') + $dc + @('exec', '-T', 'proxy', 'sh', '/probe/check.sh'))
Show '^(ok|FEHLER|check:)'
if ($script:Code -ne 0) { $fails++ }
Run @('docker', 'compose', '-p', 'earthx-auth-probe-check', '-f', 'deploy/proxy/compose.check.yaml', 'run', '--rm', '--no-deps', 'check')
Show '^FEHLER |alles ok|Abweichung|CSP'
if ($script:Code -ne 0) { $fails++ }

# Die Templates im Image gegen die Liste im Repo (Plan 3, Stufe 2): Digest je Datei.
Run (@('docker') + $dc + @('exec', '-T', 'auth', 'bash', '-c', 'echo /opt/keycloak/lib/lib/main/org.keycloak.keycloak-themes-*.jar'))
$jar = @($script:Lines | Where-Object { $_ -match '^/opt/keycloak/.+\.jar$' })[0]
Line ([bool]$jar) 'Theme-JAR im Image gefunden'
if ($jar) {
    $local = Join-Path $probe 'themes.jar'
    Run (@('docker') + $dc + @('cp', "auth:$jar", $local))
    Line ($script:Code -eq 0) 'Theme-JAR kopiert'
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $want = @{}
    $version = $null
    foreach ($row in Get-Content -LiteralPath (Join-Path $auth 'csp\inline.tsv') -Encoding UTF8) {
        $cells = $row -split "`t"
        if ($cells[0] -eq 'keycloak') { $version = $cells[1] }
        if ($cells[0] -eq 'file') { $want[$cells[1]] = $cells[2] }
    }
    Line ($jar -like "*-$version.jar") "Liste fuer Keycloak $version"
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $zip = [System.IO.Compression.ZipFile]::OpenRead($local)
    $seen = @{}
    try {
        foreach ($entry in $zip.Entries) {
            if ($entry.FullName -notmatch '^theme/(keycloak\.v2|base)/login/[^/]+\.ftl$') { continue }
            $stream = $entry.Open()
            try { $digest = -join ($sha.ComputeHash($stream) | ForEach-Object { $_.ToString('x2') }) } finally { $stream.Close() }
            $name = $entry.FullName.Substring(6)
            $seen[$name] = $true
            if (-not $want.ContainsKey($name)) { Line $false "Template $name fehlt in der Liste" }
            elseif ($want[$name] -ne $digest) { Line $false "Template $name im Image anders als in der Liste" }
        }
    } finally { $zip.Dispose() }
    foreach ($name in $want.Keys) { if (-not $seen.ContainsKey($name)) { Line $false "Template $name fehlt im Image" } }
    Line ($seen.Count -gt 0) "Templates im Image verglichen: $($seen.Count)"
}

$query = 'client_id=earthx-api&response_type=code&scope=openid&code_challenge=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA&code_challenge_method=S256&redirect_uri=http://localhost:18080/account/callback'
$login = "http://localhost:18080/auth/realms/earthx/protocol/openid-connect/auth?$query"
$urls = @(
    "U1 Anmelden:            $login",
    "U2 Passkey anlegen:     $login&kc_action=webauthn-register-passwordless",
    "U3 Passwort aendern:    $login&kc_action=UPDATE_PASSWORD",
    "U4 E-Mail aendern:      $login&kc_action=UPDATE_EMAIL",
    "U5 Frische Anmeldung:   $login&prompt=login&max_age=0",
    "U6 OTP einrichten:      $login&kc_action=CONFIGURE_TOTP",
    'U7 Abmelden:            http://localhost:18080/auth/realms/earthx/protocol/openid-connect/logout?client_id=earthx-api',
    "U8 Fehlerseite:         http://localhost:18080/auth/realms/earthx/protocol/openid-connect/auth?client_id=earthx-api&response_type=code&scope=openid&redirect_uri=http://localhost:18080/elsewhere",
    'Mailpit:                http://localhost:18025',
    'Basic Auth:             probe / probe'
)
$urls | Set-Content -Path (Join-Path $out 'urls.txt') -Encoding UTF8
$urls | ForEach-Object { Write-Host $_ }
if ($fails -gt 0) { throw "$fails Schritt(e) mit FEHLER; das Projekt laeuft weiter, Ende mit Teil 3 (m6-34-probe-end)." }
Write-Host 'Probe laeuft. Weiter mit E1-E16 (Plan 7), dann Teil 3 (m6-34-probe-end).'
```
<!-- /local-check -->

**Teil 2: Otto im Browser (Chrome).** Privates Fenster; F12 → Konsole offen lassen, „Preserve log“ an, Filter
`Content Security Policy`. Adressen aus `$out\urls.txt`. „angemeldet“ = Adresszeile `http://localhost:18080/account/callback?…`
(Seite `502`). In **jeder** Zeile zusätzlich: Anzahl der CSP-Meldungen seit der Zeile davor (erwartet `0`). Bei einer
Meldung: die Zeile mit dem Hash, den Chrome nennt (`sha256-…`), und das Template aus dem Kommentar
`<!-- template: … -->` der Seite (Quelltext, Strg+U), ohne Adressen.

| # | Otto tut | erwartet | Zeile zurück |
|---|---|---|---|
| E1 | U1, Basic Auth `probe`/`probe`; F12 → Netzwerk → erste Antwort → Kopfzeilen | Anmeldeseite wie bisher (Logo, dunkel); genau eine `content-security-policy` mit `'unsafe-hashes'`, keine `…-report-only` | `E1 page: ja/nein; one-csp: ja/nein; csp: <anzahl>` |
| E2 | „Register“; erst zwei verschiedene Adressen `a@probe.invalid`/`a@probe.invaild`, dann zweimal `a@probe.invalid` | zweites Feld da, „Email addresses do not match“, dann „Verify email“ | `E2 confirm-field: ja/nein; mismatch-blocked: ja/nein; csp: <anzahl>` |
| E3 | Mailpit: Link der Mail; Passwort `kurz`, dann ein eigenes gutes | Seite „Update password“; bei `kurz` Hinweis zur Länge schon beim Verlassen des Felds (Skript O3) und nach dem Absenden; dann angemeldet | `E3 live-hint: ja/nein; logged-in: ja/nein; csp: <anzahl>` |
| E4 | U7 | Rückfrage „Do you want to log out?“, „Logout“ geht (Handler H6) | `E4 logout: ja/nein; csp: <anzahl>` |
| E5 | U1, „Forgot password?“ für `a@probe.invalid`; Link der Mail; neues Passwort | angemeldet | `E5 reset: ja/nein; csp: <anzahl>` |
| E6 | U7, „Logout“; U1 mit falschem Passwort, dann mit dem richtigen | Fehlermeldung, dann angemeldet (Handler H5, Knopf wird beim Absenden grau) | `E6 login: ja/nein; csp: <anzahl>` |
| E7 | U2: Passkey anlegen (Windows Hello oder Handy) | Seite „Passkey registration“ (O4), Dialog des Browsers, danach angemeldet | `E7 passkey-created: ja/nein; csp: <anzahl>` |
| E8 | U7, „Logout“; U1: in das Feld Email klicken und den Passkey aus der Auswahl nehmen; noch einmal mit dem Knopf „Sign in with Passkey“ | beides meldet ohne Passwort an (O2) | `E8 autofill: ja/nein; button: ja/nein; csp: <anzahl>` |
| E9 | U5 (frische Anmeldung, wie „Delete account“), Passwort; dann noch einmal U5 und „Restart login“ | erst Seite mit fester Adresse und Knopf „Restart login“ (O1), nach dem Passwort angemeldet; nach dem Neustart leeres Anmeldeformular | `E9 reauth: ja/nein; restart: ja/nein; csp: <anzahl>` |
| E10 | U3 (Passwort ändern) | erst neue Anmeldung, dann „Update password“, angemeldet | `E10 change-password: ja/nein; csp: <anzahl>` |
| E11 | U4; im Formular zweimal `c@probe.invalid`; Link der Mail | „New email“ und „Confirm new email“ leer; eine Mail; danach angemeldet | `E11 update-email: ja/nein; csp: <anzahl>` |
| E12 | Teil 2b (unten) schreibt den Link „Passkey entfernen“; öffnen, bestätigen | Rückfrage, dann angemeldet | `E12 delete-credential: ja/nein; csp: <anzahl>` |
| E13 | U8 | Fehlerseite „Invalid parameter: redirect_uri“ ohne Meldung in der Konsole | `E13 error-page: ja/nein; csp: <anzahl>` |
| E14 | U7, „Logout“; U1, „Forgot password?“ für `op@probe.invalid`, Link, Passwort; Security Key anlegen; U7, „Logout“; U1 als `op@probe.invalid`; den Dialog des Security Keys einmal **abbrechen**, „Try again“, dann bestätigen | Seite „Security key registration“ (O4); beim Anmelden die Frage nach dem Key (O5); nach Abbruch Fehlerseite (O6), „Try again“ fragt neu; angemeldet | `E14 key-registered: ja/nein; second-factor: ja/nein; error-retry: ja/nein; csp: <anzahl>` |
| E15 | Nur mit einer Authenticator-App: U6 als `op@probe.invalid`; QR-Code scannen, Code eingeben; U7, „Logout“; U1 als `op`, „Try another way“, „Authenticator Application“, Code | QR-Code sichtbar; Auswahl der Faktoren (H7, H8, O1); OTP-Seite (H4, H5); angemeldet | `E15 otp: ja/nein/übersprungen; try-another-way: ja/nein; csp: <anzahl>` |
| E16 | Zusammenfassung | Summe aller `csp` = 0 | `E16 csp-total: <anzahl>` |

**Zweiter Durchgang:** Meldet Chrome in E1–E15 einen Hash, ordne ich den Teil nach §2.2 ein (fester Text → Hash;
Wert je Sitzung, Domain oder Datenbank → Kopie), ergänze Liste, Test und `Caddyfile` und Otto wiederholt nur die
betroffenen Schritte mit einem neuen Lauf von Teil 1.

**Teil 2b** (für E12, wie `m6-17b-probe-passkey`: liest die Kennung des Passkeys aus E7 mit `fangwert.sh passkey` und
schreibt nur den Link nach `$out\passkey-url.txt`). Der Block kommt beim Bau als `m6-34-probe-passkey` dazu, Text wie in
M6-17b §5.1 mit `probe-start`/`probe-passkey` statt der Namen von M6-17b.

Danach Teil 3: Logs von `auth` nach Fehlern von FreeMarker durchsuchen (Kopien, die nicht rendern), dann, auch nach
einem Fehler, `down -v` beider Projekte, Kontrolle, dass nichts übrig ist, und Löschen der Kopie.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr <n> -Name m6-34-probe-end
```

<!-- local-check:m6-34-probe-end -->
```powershell
# M6-34 Probe, Teil 3 von 3 (Plan 7): sucht in den Logs von Keycloak nach Fehlern beim Rendern der Templates und
# entfernt das Wegwerf-Projekt.
# AUSNAHME von kein down (F8, wie A11 in M6-17b, nur fuer diese Aufgabe): nur die Projekte earthx-auth-probe und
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
    if (-not $haveFiles) { throw 'Keine Dateien von Teil 1 (m6-34-probe-start) gefunden; das Projekt wird nur entfernt.' }
    Run (@('docker') + $dc + @('logs', '--no-color', 'auth'))
    $script:Lines | Set-Content -Path (Join-Path $out 'logs.txt') -Encoding UTF8
    $patterns = [ordered]@{
        'Fehler von FreeMarker' = 'FreeMarker|freemarker\.core|Failed to process template'
        'Theme nicht gefunden' = '(?i)theme.+not found|Failed to find theme'
    }
    foreach ($key in $patterns.Keys) {
        $hits = @($script:Lines | Where-Object { $_ -match $patterns[$key] }).Count
        Line ($hits -eq 0) "logs auth: $key $hits Treffer"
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

**Rückgabe:** die Ausgabe der Teile 1 und 3 und die Zeilen E1–E16 (ohne `docker.txt`, `logs.txt`, `passkey-url.txt`,
`themes.jar`; die bleiben auf Ottos Rechner). **Grün** heißt: kein `FEHLER`, E1–E15 wie erwartet (E15 darf
`übersprungen` sein), E16 `0`.

---

## 8. Schnitt und Umfang (F6)

| Teil | Zeilen (Schätzung) |
|---|---|
| Kopien O1–O6 (vom Original abweichend nur an den Stellen aus §2.2) | ~600 |
| `earthx-csp.js` | ~180 |
| `inline.tsv` (erzeugt) | ~150 |
| `inventory.py` | ~120 |
| Tests (`test_deploy_auth_csp.py`, `test_proxy.py`) | ~250 |
| `Caddyfile`, `deploy/proxy/check.sh`, `deploy/auth/probe/check.sh` | ~90 |
| Doku (ADR, m6-17a, betrieb, go-live, Log, Plan Fassung 2 mit Blöcken) | ~120 |
| **gesamt** | **~1 500**, ohne Kopien und Erzeugtes ~750 |

Über dem Richtwert von 400 Zeilen. Eine Teilung nach Bauteilen (Theme hier, Proxy dort) hilft wenig: beide brauchen
dieselbe Probe, und das Theme allein ändert unter der heutigen berichtenden CSP nichts Sichtbares.

---

## 9. Fragen an Otto

Antwort je Frage mit der Nummer genügt („F1 = 1“). Empfehlung jeweils als erste Option.

**F1 — Hash oder Überschreiben** (§2).
1. **Regel aus §2.2: Hash für feste Teile, Kopie für alles mit Werten je Sitzung, Domain oder Datenbank; 6 Kopien,
   3 Skript-Hashes, 4 Handler-Hashes mit `'unsafe-hashes'`** (Empfehlung).
2. Alles in Dateien: zusätzlich `login.ftl`, `login-update-password.ftl`, `logout-confirm.ftl`, `login-otp.ftl`,
   `select-authenticator.ftl` kopieren; kein `'unsafe-hashes'`, nur der Hash der Import-Map; 11 Kopien.
3. Hash, wo es irgend geht (auch `password-validation.ftl`); 5 Kopien, aber ein Hash, der bei jeder Fassung bricht und
   nur die Probe messen kann.

**F2 — Wie ein Update auffällt** (§3).
1. **Liste `inline.tsv` mit Erzeuger, Test gegen Tag und `Caddyfile`, Vergleich mit dem Image in der Probe, Zeile in
   `docs/betrieb.md`** (Empfehlung).
2. Statt der Liste die Templates von `keycloak.v2/login` und `base/login` der Fassung als Fixtures ins Repo
   (Apache-2.0, ~4 800 Zeilen); der Test liest die Inline-Teile selbst. Mehr Dateien, dafür kein Erzeuger.
3. Nur ein Test „Fassung = gemessene Fassung“ und die Probe; kein Inventar.

**F3 — Mehrere OTP-Geräte beim Operator** (`login-otp.ftl`: je Gerät `onclick` mit seiner Kennung).
1. **Regel in `docs/betrieb.md`: der Operator hält höchstens ein OTP-Gerät (zweiter Faktor sonst Security Key); mit
   mehreren sperrt die CSP nur die Auswahl, das Standardgerät geht weiter** (Empfehlung: keine siebte Kopie für einen
   Fall, den nur Otto selbst herbeiführt).
2. `login-otp.ftl` als siebte Kopie.

**F4 — Stile unter `/auth/`** (§1.3).
1. **`style-src 'self'` ohne Ausnahme** (Empfehlung; die erreichbaren Seiten haben keinen Inline-Stil; meldet die
   Probe einen, folgt er der Regel aus F1).
2. `style-src 'self' 'unsafe-inline'` als Vorsicht (Stile sind kein Skript, aber eine offene Tür für Gestaltungsangriffe).

**F5 — Rahmen** (§4).
1. **`frame-ancestors 'none'` wie die App, `frame-src 'self'` und `object-src 'none'` wie Keycloak** (Empfehlung).
2. Alle drei genau wie Keycloak (`frame-ancestors 'self'`).

**F6 — Schnitt** (§8).
1. **Ein Bau-PR mit allem (~1 500 Zeilen, davon ~750 Kopien und Erzeugtes), erzwungen direkt; eine Probe** (Empfehlung).
2. Zwei PRs: erst Theme, Liste, Tests und die neue CSP für `/auth/` noch als `-Report-Only` (Probe zeigt dieselben
   Meldungen, nichts bricht); dann die Umstellung auf erzwungen mit Doku und kurzem zweitem Lauf von Teil 1.

**F7 — Aktionen ohne Weg in der App** (`CONFIGURE_RECOVERY_AUTHN_CODES` u. a., §1.2).
1. **Unverändert lassen; per Hand-Adresse erreichbar, die CSP sperrt dort nur Knöpfe; in der Liste als
   `unreachable` mit Grund** (Empfehlung: keine Änderung am laufenden Realm in M6-34).
2. Im Realm abschalten (Datei und `kcadm`-Zeile in `docs/betrieb.md` für den Server, weil der Realm nur beim ersten
   Start importiert wird).

**F8 — Ausnahme von „kein up/down“** für Teil 1 und Teil 3 (§7).
1. **Wie A11 in M6-17b: nur die Wegwerf-Projekte `earthx-auth-probe` und `earthx-auth-probe-check`, `$dc` mit festem
   Projektnamen, Vermerk im Kopf jedes Blocks, nur für M6-34** (Empfehlung).
2. Keine Probe; nur die Messung in der Sitzung (§5) und P8.13a am Server.
