# M6-37 — „Forgot password?“ für Operatoren sperren

**Stand:** 23.12.2026, **gebaut** ([#609](https://github.com/oscipal/earthX/pull/609)), Probe auf Ottos Rechner grün (§5.1).
**Aufgabe:** Auftrag Otto vom 22.12.2026 nach dem roten E14 der Probe zu [#605](https://github.com/oscipal/earthX/pull/605); F1 = 1, F2 = 1. **Stufe A mit Bericht.** Muss vor Stufe 2 (`EARTHX_ACCESS=accounts`, P8.13) gemergt und am Server nachgezogen sein (P8.11b).

**Grundlage:** `docs/adr/0043-identitaet-und-konten.md` I3 (zweiter Faktor für `operator`), §13a; `docs/plans/m6/m6-34-csp-auth.md` §7; `docs/betrieb.md` §4.2.

**Rahmen (Otto):** Ein Operator ohne zweiten Faktor kommt nie ohne Faktor hinein. Sicher einrichten muss er ihn trotzdem können.

**Belegstufen:** **P** im Quelltext gelesen, **M** in der Sitzung gemessen (Distribution 26.8.4 mit PostgreSQL, Caddy, Mailpit; nicht das Image), **A** eigene Ableitung.

## 1. Befund

- **Lücke (schon mit 26.8.3) [M]:** Der eingebaute Ablauf `reset credentials` meldet nach dem neuen Passwort an, ohne nach dem Faktor zu fragen. Wer das Postfach eines Operators hat, ist damit Operator.
- **Sackgasse [M, P]:** Ein Operator mit Passwort, aber ohne Faktor bekommt „We are sorry… Invalid username or password“. Beide Faktoren im Ablauf `earthx operator second factor` sind `ALTERNATIVE`; ohne eingerichteten Faktor scheitert er, bevor eine Pflichtaktion an die Reihe kommt (`DefaultAuthenticationFlow`). Das ist gewollt: Ein Passwort allein darf keinen neuen Faktor einrichten.

## 2. Lösung (F1 = 1)

Der Realm bekommt einen eigenen Ablauf `earthx reset credentials`, wie Keycloaks eigener, mit einem Schritt mehr:

| Priorität | Schritt | Anforderung |
|---|---|---|
| 10 | `reset-credentials-choose-user` | `REQUIRED` |
| 20 | `reset-credential-email` | `REQUIRED` |
| **30** | **`earthx operator reset`: Bedingung Rolle `operator`, dann `deny-access-authenticator`** | **`CONDITIONAL`** |
| 40 | `reset-password` | `REQUIRED` |
| 50 | `earthx reset OTP`: Bedingung OTP eingerichtet, dann `reset-otp` | `CONDITIONAL` |

- Die Sperre steht **hinter** dem Link: Die Seite „Forgot password?“ zeigt für alle dieselbe Meldung und verrät keinen Operator. Der Link endet mit „Access denied“ (`401`).
- Für alle übrigen Konten bleibt der Ablauf gleich.
- Einrichten und Zurücksetzen eines Operators: Mail aus der Admin-Konsole (`docs/betrieb.md` §4.2 „Operatoren“). Ihr Link setzt Passwort und Key und meldet niemanden an.

**Laufender Realm (K5):** `deploy/auth/reset-flow.sh` baut denselben Ablauf mit `kcadm`, liest ihn zurück und bindet ihn erst dann. Bricht es ab, gilt der alte Ablauf weiter; ein neuer Lauf beginnt von vorn. Ein Skript statt einzelner Befehle, weil jeder Schritt die Kennung des vorigen braucht.

## 3. Test (F2 = 1)

- **CI** (`backend/tests/test_deploy_auth.py`): Aufbau der Abläufe in der Realm-Datei; `reset-flow.sh` baut genau diesen Aufbau, bindet zuletzt und bindet nie, wenn die Sperre fehlt, ausgeschaltet ist oder eine andere Rolle nennt.
- **Probe, echtes Image** (`deploy/auth/probe/check.sh`, läuft in `m6-34-probe-start` mit, ohne Browser): Operator ohne Faktor → Fehlerseite; mit OTP → Frage nach dem Code, falscher Code nein, richtiger ja; „Forgot password?“ → gesperrt, für ein normales Konto das Formular; Mail des Admins → Passwort, dann die Seite für den Key, nie angemeldet, **auch nach einem gesperrten Reset** im selben Fenster, beim zweiten Öffnen in einem neuen und noch einmal, solange der Key fehlt. Die Konten legt `deploy/auth/probe/operators.sh` an.
- **Nur im Browser:** Anlegen und Abfragen des Keys (WebAuthn), E14. Kein CI-Job mit Image (Otto).

## 4. Messung in der Sitzung [M]

- `check.sh` mit der busybox des gepinnten Caddy-Image: alles ok. **Gegenprobe** mit dem Realm vor M6-37: genau die zwei Zeilen „gesperrt“ rot. Nach `reset-flow.sh`: alles ok.
- Der Ablauf aus dem Skript und der aus dem Import der Realm-Datei sind gleich (bis auf Kennungen).
- Im Browser (Chromium, virtueller Authenticator), 0 CSP-Meldungen: neuer Operator, vergessenes Passwort und verlorener Key je per Mail des Admins; E14 (neu) und E15; „Access denied“ nach „Forgot password?“.
- **Ungeklärt** bleibt, warum in Ottos Lauf vom 22.12. nach dem neuen Passwort keine Seite für den Key kam. `check.sh` prüft diese Stelle jetzt gegen das Image.

### 4.1 E14 rot am 23.12.2026: „Access denied“ auch beim zweiten Link

Otto meldete „Access denied“ auch für den Link aus „Update Your Account“. **In der Sitzung nicht nachzustellen**; Klassen und Zeilen aus dem Tag 26.8.4:

- **Zwei Mails, zwei Wege [P]:** `LoginActionsService.handleActionToken` (Z. 615, 724) wählt nach der Art des Links. „Reset password“ geht an `ResetCredentialsActionTokenHandler.handleToken` (Z. 67–73) und durch `resetCredentialsFlow`, also in die Sperre. „Update Your Account“ geht an `ExecuteActionsActionTokenHandler.handleToken` (Z. 87–125): Seite mit den Aktionen, dann die Pflichtaktionen, **kein Ablauf**.
- **„Access denied“ hat eine Quelle [P]:** Den Text setzt nur `DenyAccessAuthenticator.authenticate` (Z. 43–53), und der steht im Realm nur in `earthx operator reset`. Ein Link aus „Update Your Account“ kommt dort nicht hin.
- **Verbraucht [P, M]:** erst, wenn alle Aktionen fertig sind (`AuthenticationManager.finishedRequiredActions`, Z. 1172–1182). Öffnen und Abbrechen verbraucht nichts; danach zeigt der Link „Action expired“, nicht „Access denied“. Der gesperrte Link aus „Reset password“ zeigt bei jedem Öffnen wieder „Access denied“.
- **Fehlversuche [M]:** Jedes Öffnen des gesperrten Links zählt als Fehlversuch. Zehn, oder zwei binnen einer Sekunde, sperren nach den Werten der Realm-Datei die Anmeldung mit Passwort für 1 bis 15 min; am Formular steht dann auch beim richtigen Passwort „Invalid username or password“. Die Mail des Admins geht auch dann. `op-mail.sh` löscht die Fehlversuche von `op`, `op-links.sh` öffnet diese Links nicht.
- **Ottos Reihenfolge [M]:** gesperrter Reset, dann der Link vom Start der Probe im selben Fenster, dann in einem neuen: jedes Mal „Perform the following action(s)“ und das Formular für das Passwort.
- **Keine neuen Mails [P, M]:** „Forgot password?“ schickt je Konto höchstens alle 30 s eine (`EmailCooldownManager`); „Update Your Account“ kommt nur, wenn ein Admin sie auslöst.
- **Vermutung [A]:** Im Tab stand beide Male der Link aus „Reset password“, etwa aus der Zwischenablage. Der Block `m6-37-op-mail` klärt es am echten Image: Er zeigt je Mail, ob sie gelesen ist (beim ersten Lauf aussagekräftig, danach sind alle gelesen) und wohin ihr Link führt, und gibt eine Adresse aus, die nur die neue Mail zeigt.

Der Realm bleibt darum unverändert.

## 5. Prüfung auf Ottos Rechner

Branch des PR auschecken und dort bleiben (Teil 1 und 4 nehmen den ausgecheckten Code), dann nacheinander:

1. Start und automatische Prüfung (rund 3 min): `scripts/local-check.ps1 -Pr 573 -Name m6-34-probe-start`. Erwartet: kein `FEHLER`.
2. **E14** im Browser, Fassung vom 23.12.2026 in `docs/plans/m6/m6-34-csp-auth.md` §7; Zeile zurück wie dort. Darin die neue Mail für `op` (rund 1 min, beliebig oft, auch in einer schon laufenden Probe): `scripts/local-check.ps1 -Pr 609 -Name m6-37-op-mail`. Erwartet: je Mail an `op` eine Zeile, die neueste „Update Your Account“ mit `Seite mit den Aktionen`; `check: alles ok`; zuletzt die Adresse „Mail fuer E14“.
3. Realm-Schritt: `scripts/local-check.ps1 -Pr 609 -Name m6-37-realm-step`. Erwartet: `Realm wie vor M6-37`, `reset flow: built and bound`, `check: alles ok`, `reset flow: already bound, as expected`.
4. Ende: `scripts/local-check.ps1 -Pr 573 -Name m6-34-probe-end`.

<!-- local-check:m6-37-op-mail -->
```powershell
# M6-37 (Plan 5, Schritt 2): schickt op@probe.invalid in der laufenden Probe eine neue Mail "Update Your Account", zeigt
# zu jeder Mail an op, wohin ihr Link fuehrt, und prueft die Reihenfolge "gesperrter Reset, dann Mail des Admins" gegen
# das echte Image. Beliebig oft, ohne neuen Start der Probe. Bringt die Skripte aus dem ausgecheckten Branch in die
# Probe; sonst nur exec im Projekt earthx-auth-probe (Compose ueber $dc mit festem Projektnamen); kein up, kein down.
$start = Join-Path (Split-Path $out -Parent) '573-m6-34-probe-start'
$file = Join-Path $start 'probe\deploy\auth\compose.probe.yaml'
if (-not (Test-Path -LiteralPath $file)) { throw 'Keine Dateien von Teil 1 (m6-34-probe-start) gefunden.' }
if (-not (Test-Path -LiteralPath 'deploy\auth\probe\op-mail.sh')) { throw 'op-mail.sh fehlt: erst den Branch des PR auschecken und pullen.' }
Copy-Item -Path 'deploy\auth\probe\*.sh' -Destination (Join-Path $start 'probe\deploy\auth\probe') -Force
$dc = @('compose', '-p', 'earthx-auth-probe', '-f', $file)
function Step([string]$Service, [string[]]$Cmd, [string]$Show, [string]$Want) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $lines = @(& docker @dc exec -T $Service @Cmd 2>&1 | ForEach-Object { "$_" })
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
    $lines | Where-Object { $_ -match $Show } | ForEach-Object { Write-Host $_ }
    if ($code -ne 0 -or -not @($lines | Where-Object { $_ -like $Want }).Count) { throw "Schritt gescheitert: $($Cmd -join ' ') (docker.txt)" }
}
Step 'auth' @('bash', '/probe/op-mail.sh') '^(ok|FEHLER) ' '*neue Mail an op@probe.invalid*'
Step 'proxy' @('sh', '/probe/op-links.sh') '^(Mail|ok|FEHLER) ' 'Mail fuer E14: *'
Step 'auth' @('bash', '/probe/operators.sh') '^(ok|FEHLER) ' '*neu angelegt'
Step 'proxy' @('sh', '/probe/check.sh') '^(FEHLER|check:|ok +Mail des Admins)' 'check: alles ok'
Write-Host 'Weiter mit E14: die Adresse "Mail fuer E14" im Tab mit dem Security Key oeffnen und dort auf den Link klicken. Hat op schon einen Key, braucht der neue einen anderen Namen.'
```
<!-- /local-check -->

<!-- local-check:m6-37-realm-step -->
```powershell
# M6-37 (Plan 5, Schritt 3): der Schritt fuer einen schon importierten Realm, gegen das echte Image. Nimmt im laufenden
# Wegwerf-Projekt earthx-auth-probe den Ablauf von M6-37 heraus, zieht ihn mit deploy/auth/reset-flow.sh nach und prueft
# die Operatoren noch einmal. Nur exec im Projekt der Probe (Compose ueber $dc mit festem Projektnamen); kein up, kein
# down. Ottos Stack bleibt unberuehrt.
$start = Join-Path (Split-Path $out -Parent) '573-m6-34-probe-start'
$file = Join-Path $start 'probe\deploy\auth\compose.probe.yaml'
if (-not (Test-Path -LiteralPath $file)) { throw 'Keine Dateien von Teil 1 (m6-34-probe-start) gefunden.' }
$dc = @('compose', '-p', 'earthx-auth-probe', '-f', $file)
function Step([string]$Service, [string[]]$Cmd, [string]$Show, [string]$Want) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $lines = @(& docker @dc exec -T $Service @Cmd 2>&1 | ForEach-Object { "$_" })
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $lines | Add-Content -Path (Join-Path $out 'docker.txt') -Encoding UTF8
    $lines | Where-Object { $_ -match $Show } | ForEach-Object { Write-Host $_ }
    if ($code -ne 0 -or -not @($lines | Where-Object { $_ -like $Want }).Count) { throw "Schritt gescheitert: $($Cmd -join ' ') (docker.txt)" }
}
Step 'auth' @('bash', '/probe/old-realm.sh') '^ok ' '*Realm wie vor M6-37'
Step 'auth' @('bash', '/earthx/reset-flow.sh') '^reset flow:' 'reset flow: built and bound'
Step 'auth' @('bash', '/probe/operators.sh') '^ok ' '*neu angelegt'
Step 'proxy' @('sh', '/probe/check.sh') '^(FEHLER|check:)' 'check: alles ok'
Step 'auth' @('bash', '/earthx/reset-flow.sh') '^reset flow:' 'reset flow: already bound, as expected'
Write-Host 'Realm-Schritt: alles ok. Ende der Probe mit m6-34-probe-end.'
```
<!-- /local-check -->

### 5.1 Ergebnis (Otto, 23.12.2026, 15:44–15:50, Stand `264eeab`): grün

- `m6-37-op-mail`: Die Mail des Admins führt nach der Sperre zur Seite mit den Aktionen, im selben und im neuen Fenster und beim zweiten Öffnen.
- E14 im Browser durch; „Passkey Error“ mit „Try again“ beim gelöschten Key; E16: `csp 0`. `m6-37-realm-step`: alles ok.
- Zum Rot davor (§4.1): Otto hat vermutlich den falschen Link eingefügt.
- Danach geändert, ohne neue Probe (Otto): Die Mail „Update Your Account“ nennt `webauthn-register` „Register a security key“ statt des Schlüssels; ebenso haben die übrigen Pflichtaktionen des Realms einen Text (`deploy/auth/theme/earthx/email/messages/messages_en.properties`).

## 6. Am Server

Nach Merge und Deploy P8.11b (`docs/go-live.md`), vor P8.12 und P8.13. `resetPasswordAllowed` bleibt an: Bis Stufe 2 liegt `/auth/` hinter der Basic Auth (Otto, 22.12.2026).
