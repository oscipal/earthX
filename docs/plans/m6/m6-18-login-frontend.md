# M6-18 — Login im Frontend

**Stand:** 17.12.2026, **Fassung 6: Abweichungen von PR 2 angenommen, CSP für Bilder und Originale fremder Hosts ergänzt (§2.12, §5).** Fassung 5: PR 2 gebaut. Fassung 4: PR 1 fertig; F9 = 1 (Otto, 17.12.2026): Teil B der lokalen Prüfung entfällt, D1–D10 stehen als P8.13a in `docs/go-live.md` (§6, §8c). Fassung 3 trug den Bau von PR 1 (§2.11) mit der Frage F9, Fassung 2 trug die Antworten Ottos zu F1–F8 (§8a), Fassung 1 war der Plan mit den Fragen (§8, Git-Verlauf des PR).
**Aufgabe:** M6-18 laut `docs/adr/0043-identitaet-und-konten.md` §10 (Zeile „M6-18“), mit M6-21 (Jobliste im Browser, E7 aus M6-14), das in M6-18 aufgeht (Otto, 05.12.2026). Auftrag Otto 17.12.2026, **Stufe B**, Frontend, höchstens zwei Draft-PRs auf `claude/`-Branches. PR 1 ([#562](https://github.com/oscipal/earthX/pull/562)) trägt diesen Plan.

**Grundlage:** `adr/0043` (§5.1, §5.2, §6.2, §7.1, §7.3, §8 T15, T17, §10, §13a, §13b); `docs/plans/m6/m6-17a-idp-betrieb.md` (§7a F8, F10, F13); `docs/plans/m6/m6-17b-konten-backend.md` (§3.3 Routen, §3.8, §4.2–§4.6, §5.1 Probe, §8 Hinweis für M6-18, §9a, §9b); `docs/plans/m6/m6-14-datenschutz.md` (§2.2 P29–P31, §6 E7); `docs/plans/m6/m6-12-oeffentlicher-betrieb.md` (§4.3 T4, Z22, §6.4); `docs/plans/m5/m5-44-registry-schloss.md`; `docs/ui/leitfaden.md` (§1, §4, §5, §8a); `docs/lokale-pruefung.md`. Code [P]: `backend/earthx/api/account_route.py`, `backend/earthx/identity/accounts.py` (`profile`, `export`, `safe_return_to`), `backend/earthx/api/processing_route.py` (`GET /processing/jobs`, `_limit_reached`, `_may_run`), `backend/earthx/api/viewer.py`, `backend/earthx/jobs/limits.py`, `backend/earthx/jobs/owners.py`, `deploy/proxy/Caddyfile`, `deploy/auth/compose.probe.yaml`, `frontend/` (Befund §1).

**Grenzen:** Oberflächentexte nur Englisch (Leitfaden §1 Punkt 6). Keine Adressen, Domains, Konten oder Kennungen im Repo; Wegwerfwerte nur in der Probe auf Ottos Rechner. Keine Änderung an `.github/`, `CLAUDE.md`, `.claude/`. Unter `EARTHX_ACCESS=locked` bleibt die Oberfläche, wie sie ist. Der Browser bekommt nie ein Token des IdP; er kennt nur das Cookie `__Host-earthx-session` (`HttpOnly`, für Skripte unsichtbar).

**Belegstufen** wie `adr/0042`: **M** gemessen, **P** im Repo gelesen, **P\*** Primärquelle als Quelltext gelesen, **S** Vorwissen, Wortlaut nicht geprüft, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **Stufe:** Das Frontend fragt beim Start `GET /account`: `404` heißt „keine Konten“ (`locked`), alles bleibt wie heute; `401` heißt „Konten an, abgemeldet“; `200` heißt „angemeldet“ (F2).
2. **Anmelden und Abmelden:** Ein neues Symbol „Account“ in der Leiste öffnet ein linkes Panel „Account“ (F3). Abgemeldet steht dort „Sign in“, eine Navigation zu `/account/login?return_to=<aktuelle Seite>`; die Anmeldeseite von Keycloak bietet die Registrierung an, sobald sie an ist. Angemeldet: Adresse, „Change email“, „Change password“, Passkeys mit „Add passkey“ und „Remove“, Verbrauch, „Export my data“, „Sign out“, „Delete account“ mit Rückfrage und frischer Anmeldung. Die Konto-Konsole von Keycloak bleibt unverlinkt (A7).
3. **Passkey wirklich gespeichert?** Nach dem Rücksprung vergleicht das Panel die Liste aus `GET /account` mit der Liste vor dem Sprung und sagt ausdrücklich, wenn kein neuer Passkey dazugekommen ist (C4, Log 08.12.2026).
4. **Verbrauch und Grenzen:** „12 of 60 min today“ und die übrigen Zähler im Panel, die Zeile für heute auch im Processing-Panel neben der Schätzung; `429` mit Grund und Zeitpunkt in Ortszeit. Dafür bekommt das Problem-Dokument zwei maschinenlesbare Felder (F5, kleine Backend-Änderung).
5. **Jobliste vom Server (M6-21):** Unter `accounts` bestimmt `GET /processing/jobs`, welche Jobs das Panel „Jobs“ zeigt; `localStorage` hält nur noch, was der Server nicht kennt (Titel, Gruppe, Darstellung, Kopie des Auftrags), unter eigenem Schlüssel, und wird beim Abmelden geleert. Die Liste aus der Zeit vor den Konten bleibt unberührt (F4).
6. **Gesperrte Knöpfe** nennen den Grund im Tooltip („Sign in to run jobs“, „Confirm your email address to run jobs“ …); eine `401` mitten im Besuch beendet die Anmeldung in der Oberfläche mit einer Meldung.
7. **Nutzungsbedingungen (T4):** Mechanik mit Schalter `EARTHX_TERMS_VERSION` (leer = aus): Zustimmung je Fassung in `identity.account`, Dialog nach der Anmeldung, Jobs erst danach. Der Text kommt mit M6-12 Teil B; bis dahin Platzhalter (F6).
8. **CSP:** Die CSP der App-Seiten wird in M6-18 erzwungen; die eigene CSP für `/auth/` (Hashes, `template.ftl`) ist Aufgabe **M6-34**, vor M5-45 und vor Stufe 3 (F7 = 1).
9. **Schnitt:** PR 1 = Plan, Stufe, Anmelden, Konto-Panel, Sperren, Vite- und Proxy-Zeile; PR 2 = Jobliste, Verbrauch und `429`, Nutzungsbedingungen, CSP der App (F1). Beide voraussichtlich über 400 Zeilen, vor allem Tests.
10. **Lokale Prüfung:** Ohne Keycloak mit `npm run dev` gegen den lokalen Stack (Stufe `locked`: nichts ändert sich); mit Keycloak über das Wegwerf-Projekt aus M6-17b §5.1, erweitert um `api` und die gebaute Oberfläche des Branches (F8, braucht wieder die Ausnahme „up/down nur im Wegwerf-Projekt“).

---

## 1. Ist-Zustand [P]

### 1.1 Frontend

| Thema | heute | Beleg |
|---|---|---|
| Sitzung | Kein Code kennt `/account`, Login, Cookies, `401`, `403`, `WWW-Authenticate` oder `EARTHX_ACCESS`. Alle `fetch` laufen mit der Vorgabe `credentials: 'same-origin'`, schicken also ein Cookie desselben Ursprungs mit; die Originale fremder Quellen mit `'omit'` | `frontend/src/api.ts` (Basis `VITE_API_BASE`, leer); `originalsRun.ts`, `originalsZip.ts` |
| Basic Auth | Otto meldet sich beim Proxy an; der Browser schickt die Basic Auth mit. Das Frontend weiß davon nichts | `deploy/proxy/Caddyfile` (`access-locked`) |
| Jobliste | `localStorage` `earthx.processing.manager`, Format `{v: 1, jobs, batches, groups}`. Je Job u. a. `jobID`, `expires`, `title`, `groupId`, `batchId`, Darstellung (`range`, `bandRanges`, `shownBand`), **Kopie des Auftrags samt Fläche** (`order`, bis 64 KiB), `deletedUntil`, `lost`. Keine Obergrenze der Zahl, **keine Frist** (M6-14 P29, E7); nur bei vollem Speicher fallen zuerst die ältesten Auftragskopien. Ein fremdes `v` bleibt unangetastet. Alte Liste in `sessionStorage` `earthx.processing.jobs` wird einmal übernommen | `jobShelf.ts` |
| Wer liest sie | `processingStore.ts` (`resumeJobs`, hört auch auf das Ereignis `storage` anderer Tabs); `App.tsx` ruft `resumeJobs` beim Start | `processingStore.ts`, `App.tsx` |
| Status eines Jobs | `EventSource` auf `/processing/jobs/{id}/events`; nach drei Fehlern Abfrage von `GET /processing/jobs/{id}` alle 2 s, `Retry-After` bis 60 s beachtet. `404` heißt „weg“: Job bekommt `lost`, wird nie wieder gefragt | `jobTracker.ts`, `jobShelf.ts` |
| Permalinks | `localStorage` `earthx.permalinks`: Kennung → Löschschlüssel; `DELETE` mit `X-Delete-Key` | `permalink.ts` |
| Fehler | `HttpError` mit `status`, `detail`, `title`, `type`, `retryAfter` aus dem Problem-Dokument; Sonderfälle je Aufrufer (`413`, `422`, `410`; bei Bündeln `429`/`503` als „The server is busy. Try again in a moment.“). Keine Behandlung von `401`/`403`; `429` mit Grund und Zeitpunkt des Kontingents gibt es noch nicht | `api.ts` (`httpErrorOf`), `processingStore.ts`, `components/jobView.ts` |
| Anzeige von Fehlern | Statusleiste unten (`StatusBar`: „busy“, Fehler mit `role="alert"`, Hinweis); in Zeile und Details eines Jobs | `components/StatusBar.tsx`, `JobRow.tsx`, `JobDetails.tsx` |
| Schreibende Aufrufe | `POST …/estimate` und `…/execution` (Processing-Panel, Export-Angebot, Download-Dialog), `POST /processing/bundles`, `POST`/`DELETE /processing/permalinks`, `DELETE`/`restore` eines Jobs, `POST /aoi/upload` | `processing.ts`, `permalink.ts`, `api.ts`, `aoiFile.ts` |
| Sperren mit Grund | ein Tooltip-Weg (`TipLayer` über `data-tip`), `aria-disabled` für neue Sperren; Gründe aus Funktionen wie `processBlockReason` (Datensatz, Lizenz, Szene) und `layerProcessBlock` | `components/TipLayer.tsx`, `processingOrder.ts`, `processingStore.ts` |
| Schlüssel eines Anbieters (M5-44) | Formular „Unlock“ im Data catalogue, ganz gesperrt mit „Sign in to store a key“; nichts wird gespeichert | `catalogue.ts` (`STORE_KEY_LOCK`), `components/DataCatalogue.tsx` |
| App-Rahmen | kein Router; Tiefe Links über die Query (`?permalink=`, `?dataset=`). Leiste mit sechs Symbolen (Search and area, Data catalogue, Layers, Jobs, Search results, Settings unten); linke Panels schalten über ihr Symbol, Fenster (Data catalogue) mit rotem x, Blätter und Dialoge | `App.tsx`, `components/AppRail.tsx` |
| Dev-Server | Proxy für `/stac`, `/coverage`, `/aoi`, `/geocode`, `/catalogue`, `/listed`, `/processing`, `/datasets`, `/sitemap.xml`, `/sitemaps`, `/robots.txt` an `api`, `/collections`, `/results`, `/colormaps` an `tiler`; **kein `/account`** | `frontend/vite.config.ts` |
| Tests | `vitest` (`src/**/*.test.{ts,tsx}`), `oxlint`, `tsc -b`; Browser-Checks `frontend/e2e/*.cjs` mit dem vorinstallierten Playwright gegen `npm run dev`, Backend als Stand-in über `page.route` (z. B. `jobs-dock.cjs`: unbekannte Aufrufe `404`, Jobs per `setState` in den Store) | `frontend/package.json`, `frontend/e2e/` |
| CSP-Bezug | `index.html` lädt nur `<script type="module" src=…>`, kein Inline-Skript, kein Inline-Stil; kein `eval`, kein `new Function`, kein `innerHTML` im Code der App; `style`-Eigenschaften setzt React über das DOM; Worker von MapLibre und für Originale, `blob:`-URLs; fremde Hosts nur Basiskarten und Relief (stehen in der CSP) | `frontend/index.html`, `components/MapView.tsx`, `originalsClient.ts`, `basemaps.ts` |

### 1.2 Backend und Proxy (gebaut mit M6-17b, #542 und #552)

| Schnittstelle | Verhalten |
|---|---|
| Stufe | `EARTHX_ACCESS` = `locked` (Vorgabe) oder `accounts`. Ohne `accounts` antwortet jede Route unter `/account` mit `404` und `GET /processing/jobs` ebenso |
| `GET /account/login?return_to=…&action=…&fresh=1` | Weiterleitung zum IdP; `return_to` nur relativer Pfad (mit Query erlaubt, ohne `//`, `\`, `/../`, höchstens 512 Zeichen); `action` nur `UPDATE_EMAIL`, `UPDATE_PASSWORD`, `webauthn-register-passwordless`, `delete_credential:<Kennung>`; abgebrochene Aktion kommt ohne neue Sitzung zurück. Fehler: kleine HTML-Seite der `api` mit festem Text |
| `POST /account/logout` | nur mit `Content-Type: application/json`; `204`, beendet auch die Sitzung beim IdP (A13) |
| `GET /account` | `200`: `role`, `email`, `email_verified`, `created`, `last_login`, `access`, `passkeys` (`name`, `created`, `remove`), `links` (`change_email`, `change_password`, `add_passkey`, `delete_account`), `usage` (je Zähler `used` und `limit`, beim Operator `null`); `401` ohne Sitzung (`WWW-Authenticate: Session`). Jede Antwort liest Adresse und Passkeys über die Admin-API beim IdP |
| Links in `GET /account` | alle mit `return_to=/account`: Nach dem Rücksprung landet der Browser auf dem JSON der `api`, nicht in der App (§2.3) |
| `DELETE /account` | `Content-Type: application/json`; ohne Anmeldung der letzten 10 min `401` mit `reauth` = `/account/login?return_to=/account&fresh=1`; sonst `204` |
| `GET /account/export` | JSON als Anhang `account.json` |
| `GET /processing/jobs?limit=1..100` | eigene Jobs, neueste zuerst, **ohne** gelöschte, verworfene und abgelaufene; je Job `statusInfo` wie `GET /processing/jobs/{id}` (`jobID`, `status`, `created`, `expires`, `recipeID`, `links` …), kein Titel, keine Gruppe |
| Jobs schreiben unter `accounts` | ohne Sitzung `401`; ohne bestätigte Adresse `403` „Confirm your email address to run jobs“; über einer Grenze `429` Typ `urn:earthx:limit-reached`, Text „<Grund>; possible again from <ISO-Zeit>“, dazu `Retry-After`; fremde Jobs dieselbe `404` wie unbekannte |
| Proxy unter `accounts` | ohne Basic Auth nur `/health`, `/about/crawler`, `/processing`, `/aoi/upload`, `/auth/`; Karte, Katalog, Kacheln und `/account` bleiben hinter der Basic Auth bis M6-12 Teil B. `/account` hat einen eigenen Block wie `/health`, weil der Dev-Server die Route nicht hat (A4 = 1: wechselt mit M6-18 in `@api`) |
| CSP | `Content-Security-Policy-Report-Only` auf allen Antworten, auch auf `/auth/`; erzwungen erst nach `adr/0043` T17 bzw. `adr/0034` T3 |

---

## 2. Vorschlag

Skizzen in Worten; Wortlaute der Oberfläche in §2.10.

### 2.1 Stufe erfahren (F2)

- Beim Start einmal `GET /account` (mit `Cache-Control: no-store` der Antwort):
  - `404` → Zustand **`off`**: keine Konten. Kein Symbol „Account“, Jobliste aus `localStorage` wie heute, keine neuen Sperren. So bleibt unter `locked` (und später unter `public` ohne Konten) alles wie heute.
  - `401` → **`signedOut`**.
  - `200` → **`signedIn`** mit dem Dokument (Rolle, Adresse, Passkeys, Verbrauch).
  - anderes (Netz, `5xx`) → **`unknown`**: verhält sich wie `off`, fragt beim nächsten Fokus des Fensters neu, höchstens einmal je Minute [A].
- Danach neu gefragt: bei Fokus des Fensters, wenn das Panel „Account“ aufgeht, nach dem Rücksprung vom IdP, höchstens alle 30 s nach Start oder Ende eines eigenen Jobs (für den Verbrauch) [A].
- **Eine `401` irgendeiner Route** mit `WWW-Authenticate: Session` setzt den Zustand auf `signedOut` und zeigt in der Statusleiste „Your session has ended. Sign in again.“ mit dem Knopf „Sign in“. Eine `401` ohne diese Kopfzeile (Basic Auth des Proxys) ändert nichts.
- Ein eigenes Modul `account.ts` hält den Zustand im Store (`account: {state, profile}`); kein Token, keine Kennung des Kontos im Browser außer dem, was `GET /account` zeigt.

### 2.2 Anmelden, Registrieren, Abmelden

- **„Sign in“** ist eine Navigation der ganzen Seite zu `/account/login?return_to=<Pfad und Query der Seite>`. Die Seite verlässt die App; was der Arbeitsstand in `localStorage` hält (Einstellungen; Ebenen, AOI und letzte Suche erst seit M6-39, vorher nicht; berichtigt 26.12.2026), ist danach wieder da; die Ebenen ohne Konto übernimmt das Konto beim „Sign in“ (M6-39 §9a). Ein offener, nicht gestarteter Auftrag im Processing-Panel geht verloren, wenn er nicht schon gemerkt wird; der Bau prüft das und merkt ihn sonst in `sessionStorage` bis zum Rücksprung [A].
- **Registrieren:** kein eigener Knopf. Die Anmeldeseite von Keycloak zeigt „Register“, sobald die Registrierung im IdP an ist (Stufe 3, `EARTHX_SIGNUP=open`); in Stufe 2 legt Otto Konten an. Der Tooltip von „Sign in“ sagt „Sign in, or create an account on the sign-in page“ (advanced).
- **„Sign out“** im Panel: `POST /account/logout` mit `Content-Type: application/json`, danach Zustand `signedOut`, Panel zeigt wieder „Sign in“, die Jobliste des Kontos verschwindet aus diesem Browser (§2.5). Keine Rückfrage.
- **Fehlerseiten** des Callbacks („This account is not enabled on this platform yet.“ …) bleiben die HTML-Seite der `api` mit „Back to the map“; das Frontend fängt sie nicht ab.
- **Basic Auth in Stufe 2:** Der Rücksprung `/account/callback` liegt unter `accounts` noch hinter der Basic Auth; der Browser schickt die gemerkte Basic Auth für denselben Ursprung mit [S]. Die lokale Prüfung (§6) zeigt es.

### 2.3 Panel „Account“ (F3)

Ein linkes Panel wie „Settings“: öffnet und schließt über sein Symbol in der Leiste, kein x (Leitfaden §5). Symbol `circle-user` aus Lucide, neu in `components/icons.ts` und in der Tabelle von Leitfaden §3; Platz in der Leiste **unter** „Settings“ (Otto, 17.12.2026, F3 geändert). Nur in den Zuständen `signedOut` und `signedIn`.

**Abgemeldet:** Titel „Account“, ein Knopf „Sign in“. Sonst nichts.

**Angemeldet**, von oben nach unten, Abschnitte mit den Überschriften der Panels:

1. **Email:** die Adresse (gekürzt mit vollem Text im Tooltip nur bei Abschneiden, Leitfaden §8a c), bei `email_verified = false` die Marke „Not confirmed“. Knöpfe „Change email“ und „Change password“.
2. **Passkeys:** je Passkey eine Zeile mit Name und Datum („31 Oct, 14:02“, `formatMoment`) und dem Mülleimer „Remove passkey“; darunter „Add passkey“. Leer: „No passkeys yet“.
3. **Usage:** die Zähler nach §2.6; beim Operator (`usage: null`) eine Zeile „No limits (operator)“.
4. **Your data:** „Export my data“ (Link auf `/account/export` mit `download`, die Datei `account.json`).
5. Unten: „Sign out“; darunter, rot abgesetzt wie andere zerstörende Aktionen, „Delete account“.

**Links mit `kc_action`:** Das Panel nimmt die Links aus `GET /account` und ersetzt darin nur `return_to` durch `/?account=<Anlass>` (über `URLSearchParams`), damit der Rücksprung in der App landet statt auf dem JSON (§1.2) [A; ohne Änderung der `api`]. Anlass: `email`, `password`, `passkey-add`, `passkey-remove`, `delete`. Beim Start liest die App `?account=…`, entfernt den Parameter mit `history.replaceState` und öffnet das Panel mit der passenden Meldung.

**Nach dem Rücksprung:**

| Anlass | Prüfung | Meldung (Statusleiste bzw. Zeile im Panel) |
|---|---|---|
| `passkey-add` | Vor dem Sprung merkt das Panel die Kennungen der Passkeys (aus den `remove`-Links) in `sessionStorage`; danach neues `GET /account`. Eine Kennung mehr → ok | „Passkey added: <Name>“; **sonst ausdrücklich** „No new passkey was saved. Try again; on a phone, finish all steps there before you close the page.“ als Fehler, der stehen bleibt, bis das Panel schließt (C4) |
| `passkey-remove` | die entfernte Kennung fehlt | „Passkey removed“; sonst „The passkey is still there.“ |
| `email` | nur Hinweis; die Adresse ändert sich erst mit dem Link der Mail | „Confirm the change with the link sent to the new address. Until then the old address stays.“ |
| `password` | — | „Password changed“ nur, wenn die Rückkehr ohne Fehler war; abgebrochene Aktionen kommen ohne Meldung zurück |
| `delete` | siehe unten | — |

**„Delete account“:** Rückfrage im Muster von „Remove this layer?“: „Delete this account?“, Text „Your jobs, results, permalinks and passkeys go for good. This cannot be undone.“, „Cancel“ (Fokus) und „Delete account“; Esc und Klick daneben = „Cancel“. Dann `DELETE /account`:

- `204` → Zustand `signedOut`, Jobliste des Kontos aus dem Browser, Meldung „Account deleted.“
- `401` mit `reauth` → Hinweis im Dialog „For safety, sign in once more first.“ und Knopf „Sign in again“: Navigation zu `reauth` mit `return_to=/?account=delete`. Nach dem Rücksprung öffnet die App dieselbe Rückfrage noch einmal; erst die zweite Bestätigung löscht (die frische Anmeldung gilt 10 min).

### 2.4 Gesperrte Knöpfe

Neue Sperrgründe nur in den Zuständen `signedOut` und `signedIn`; unter `off`/`unknown` keine. Reihenfolge der Prüfung: erst die heutigen Gründe (Datensatz, Lizenz, Szene), dann diese:

| Zustand | betroffen | Grund im Tooltip |
|---|---|---|
| `signedOut` | Start eines Jobs (Processing-Panel, Export-Angebot, Download-Dialog), Schätzung | „Sign in to run jobs“ |
| `signedOut` | „Upload AOI“ | „Sign in to upload an AOI“ |
| `signedOut` | Permalink anlegen („Share“) | „Sign in to share a link“ |
| `signedOut` | Bündel aus eigenen Jobs, Löschen und Wiederherstellen eines Jobs | entfällt: abgemeldet zeigt das Panel „Jobs“ keine Jobs des Kontos (§2.5) |
| `signedIn`, Adresse nicht bestätigt | Start und Schätzung | „Confirm your email address to run jobs“ (Wortlaut der `api`) |
| `signedIn`, Nutzungsbedingungen offen (F6) | Start, Schätzung, Upload, Share | „Accept the terms of use first“ |
| `signedIn`, Grenze ganz erreicht (§2.6) | Start | „Daily compute used up: possible again from 01:00“ bzw. die anderen Gründe aus §2.6 |
| `signedIn` | Formular „Unlock“ (M5-44) | „Storing keys comes later“ statt „Sign in to store a key“, bis M5-45 die Ablage baut [A] |

Gesperrt wird mit `aria-disabled` (Leitfaden §4), der Grund ist auch per Tastatur lesbar. Was ohne Konto weiter geht (`adr/0043` §5.1, A10 = 1): Karte, Katalog, Suche, AOI zeichnen, Ergebnis-Link und Permalink lesen.

Eine Antwort `403` mit anderem Text zeigt die Statusleiste mit dem `detail` der `api`; eine `401` siehe §2.1.

### 2.5 Jobliste vom Server (M6-21, E7; F4)

**Vorschlag (F4 = 1):**

- **Unter `signedIn`** ist `GET /processing/jobs?limit=100` die Liste: Das Panel „Jobs“ zeigt genau die Jobs daraus, dazu aus dem Browser die eigenen gelöschten, noch wiederherstellbaren Jobs (`deletedUntil` in der Zukunft) und die abgelaufenen, deren Ergebnis-Layer noch liegt (für die Warnung ⚠). Die Liste wird beim Öffnen des Panels, bei Fokus und nach jedem eigenen Start neu geholt; der Status je Job läuft weiter über `events` bzw. Abfrage wie heute.
- **Was der Server nicht kennt** (Titel, Umbenennung, Gruppe, Stapel, Darstellung, Kopie des Auftrags für „Start again“) bleibt in `localStorage`, aber unter **eigenem Schlüssel** `earthx.processing.account` und nur für Jobs, die der Server gemeldet hat. Ein Job vom Server ohne Eintrag (anderes Gerät) bekommt den Standardtitel aus Prozess und Zeit; „Start again“ ist dort gesperrt mit „The order of this job is in another browser“ [A].
- **Abmelden und „Delete account“** leeren `earthx.processing.account` in diesem Browser (geteilte Rechner: keine Fläche eines Kontos bleibt liegen). Nach der nächsten Anmeldung kommen die Jobs vom Server zurück, Titel und Darstellung nicht.
- **E7 (Frist der Fläche; Auflage b, Otto 17.12.2026):** Für beide Listen gilt dieselbe Frist aus M6-14 E7: Die Kopie des Auftrags (`order`) eines abgelaufenen oder endgültig gelöschten Jobs wird **30 Tage** nach Ablauf bzw. Löschen geleert, die Zeile bleibt. Das gilt für den eigenen Schlüssel `earthx.processing.account` und für die alte Liste `earthx.processing.manager`, die für den Rückweg nach `locked` bleibt; geprüft wird bei jedem Laden der Liste, gleich in welcher Stufe. Unter `signedIn` zeigt das Panel eine Zeile, die der Server nicht mehr meldet, nur noch, solange sie wiederherstellbar ist oder ihr abgelaufenes Ergebnis als Layer liegt. Abmelden leert den eigenen Schlüssel ganz. Einen Knopf „Clear list“ gibt es heute nicht; er kommt nicht dazu [A, Leitfaden „wenig Text“; das Löschen je Job reicht].
- **Die alte Liste `earthx.processing.manager`** bleibt unter `accounts` unangetastet und ungenutzt: Ihre Jobs haben keinen Eigentümer und laufen nach 7 Tagen ab (`adr/0043` §5.2: keine Übernahme); geht die Plattform zurück auf `locked` (Rückweg), gilt sie wieder. Abgemeldet zeigt „Jobs“ den Leerzustand „Sign in to see your jobs“.
- **Permalinks:** unter `accounts` löscht der Eigentümer ohne Schlüssel; `earthx.permalinks` bleibt für ältere Links, wie es ist.

### 2.6 Verbrauch und `429` (F5)

**Zähler aus `usage`** (Werte in Sekunden und Bytes, Anzeige gerundet, Zahlen nach `numberFormat`):

| Zeile im Panel | aus | Beispiel |
|---|---|---|
| Compute | `slot_seconds_today` | „12 of 60 min today“ (Minuten, aufgerundet) |
| | `slot_seconds_window` | „2.5 of 10 h in 30 days“ |
| Jobs | `running_jobs`, `waiting_jobs` | „0 of 1 running · 1 of 3 waiting“ |
| Results | `result_bytes` | „1.2 of 10 GB kept“ |
| Downloads | `egress_bytes_window` | „3.1 of 50 GB in 30 days“ |
| Permalinks | `permalinks` | „4 of 50“ |

Ein Balken je Zeile in der Farbe der Fortschrittsanzeigen, voll ab 100 % in `--warn` [A]. Im **Processing-Panel** steht die Zeile „12 of 60 min today“ hinter der Schätzung, mit dem (i) „Compute counts the time a job holds a slot of the server, from start to end.“.

**Vorab sperren** nur, wenn eine Grenze ganz erreicht ist (Rechenzeit heute bzw. im Fenster `used >= limit`, wartende Jobs am Limit, Ergebnisse voll): Dann scheitert jeder Start, auch ein Treffer im Lauf-Cache (#552 Frage 2 = 1). Sonst entscheidet der Server; die Schätzung ist nur eine Schätzung.

**`429`:** Heute steht der Grund nur im englischen Text („the compute time of today (3600 s) would be exceeded; possible again from 2026-12-18T00:00:00+00:00“). Vorschlag (F5 = 1): Das Problem-Dokument bekommt zwei Felder, `limit` (`compute_today`, `compute_window`, `waiting`, `results`, `downloads`, `permalinks`) und `until` (ISO-Zeit oder fehlt); Text und `Retry-After` bleiben. Die Oberfläche zeigt dann:

| `limit` | Meldung |
|---|---|
| `compute_today` | „Daily compute used up (60 min). Possible again from 18 Dec, 01:00.“ |
| `compute_window` | „Compute of 30 days used up (10 h). Possible again from 4 Jan, 15:12.“ |
| `waiting` | „3 jobs are waiting already. Start this one when one of them runs.“ |
| `results` | „Your results take 10 GB. Delete a job to make room.“ |
| `downloads` | „Downloads of 30 days used up (50 GB). Possible again from 4 Jan, 15:12.“ |
| `permalinks` | „You have 50 links. Delete one first.“ |
| fehlt | `detail` der `api` |

Zeiten in Ortszeit mit `formatMoment`, die UTC-Grenze des Tages steht im (i) der Zeile „Compute“ („A day ends at 00:00 UTC.“). Die Meldung steht in der Statusleiste und, beim Start im Processing-Panel, unter dem Knopf wie heutige Fehler des Starts; ein `429` beim Ergebnis-Link (Downloads) zeigt der Download.

### 2.7 Nutzungsbedingungen beim ersten Login (T4; F6)

Vorschlag (F6 = 1), Mechanik ohne Text:

- **Schalter** `EARTHX_TERMS_VERSION` in `api` (z. B. `2027-01`); leer = aus, dann gibt es keine Zustimmung und nichts ändert sich. Bis M6-12 Teil B den Text bringt, bleibt er leer.
- **Backend:** Migration (nächste freie Nummer; #561 belegt 053) mit `terms_version text NULL` und `terms_accepted_at timestamptz NULL` in `identity.account` und dem Ereignis `terms_accepted` im Audit; `GET /account` meldet `terms: {"version": "<aktuell>", "accepted": true|false}` (fehlt bei leerem Schalter); `POST /account/terms` mit `{"version": "<aktuell>"}` (JSON-Pflicht, falsche Fassung `409`); Export nennt Fassung und Zeitpunkt. Solange die aktuelle Fassung fehlt, antworten Start, Schätzung, Permalink und Upload mit `403` „Accept the terms of use first“.
- **Frontend:** Nach der Anmeldung mit `accepted: false` ein Dialog „Terms of use“: ein Satz „To use your account, accept the terms of use.“, Link „Read the terms“ auf `/terms` (M6-12 Teil B, neuer Tab), Knöpfe „Sign out“ und „Accept“. Kein Klick daneben, kein Esc (Leitfaden §5: Dialoge schließen nicht von selbst). Neue Fassung → derselbe Dialog beim nächsten Besuch.
- **Platzhalter:** Solange `/terms` nicht gebaut ist, führt der Link ins Leere; zum Probieren setzt die lokale Prüfung eine Wegwerf-Fassung. Im Repo steht kein Text der Bedingungen.

### 2.8 CSP (T17, F10 aus M6-17a; F7)

T17: erzwungene CSP „spätestens vor Stufe 3, mit M5-45 oder M6-18, was zuerst kommt“. M6-18 kommt vor M5-45. Zwei Teile mit verschiedenem Aufwand:

- **App-Seiten:** Die Oberfläche hält die CSP schon heute ein (§1.1: kein Inline-Skript, kein `eval`, Hosts in der Liste, Test `test_proxy_csp_hosts.py`). Erzwingen heißt: im `Caddyfile` `Content-Security-Policy` statt `-Report-Only` für alles außer `/auth/`; `check.sh` und die Proxy-Tests prüfen die Kopfzeile; Otto prüft im Browser, dass die Konsole auf allen Wegen von §6 keine Verletzung meldet. Ein kleiner Teil, der zu M6-18 passt.
- **Seiten von Keycloak unter `/auth/`:** eigene CSP mit Hashes der festen Inline-Skripte, `'unsafe-hashes'` für die festen Handler, überschriebenes `template.ftl` im Theme `earthx`; die Hashes misst die Probe bei jedem Update von Keycloak (M6-17a §7a F10). Das ist Arbeit an Proxy, Theme und Probe, nicht am Frontend, und braucht einen eigenen Lauf mit Keycloak.

**Entschieden F7 = 1 (Otto, 17.12.2026):** App-Seiten in M6-18 PR 2 erzwingen; die CSP für `/auth/` ist die Aufgabe **M6-34** (Stufe B, vor M5-45 und vor Stufe 3; Auflage c). T17 bekommt mit PR 2 einen Nachtrag mit dieser Teilung.

### 2.9 Dev-Server und Proxy

- `frontend/vite.config.ts`: Zeile `'/account': { target: apiTarget, changeOrigin: true }`.
- `deploy/proxy/Caddyfile`: `/account` aus dem eigenen Block in `@api` (A4 = 1: „wechselt dann in `@api`“); `test_proxy.py` (`OWN_PATHS`, gleiche Pfade wie der Dev-Server) und `check.sh` nachgeführt. Die Basic Auth unter `accounts` bleibt, wie sie ist.
- Gegen den lokalen Stack (`docker-compose.yml`, ohne Keycloak, `locked`) antwortet `/account` mit `404`: Der Dev-Server zeigt die Oberfläche wie heute.
- Cookies mit `__Host-` und `Secure` setzt Chromium auch auf `http://localhost` [S]; die lokale Prüfung mit Keycloak (§6) läuft darum über `http://localhost:18080`.

### 2.10 Wortlaute (Englisch, Vorschlag)

| Stelle | Text |
|---|---|
| Symbol der Leiste, Titel des Panels | „Account“ |
| Knopf abgemeldet | „Sign in“ (Tooltip advanced: „Sign in, or create an account on the sign-in page“) |
| Abschnitte | „Email“, „Passkeys“, „Usage“, „Your data“ |
| Knöpfe | „Change email“, „Change password“, „Add passkey“, „Remove passkey“ (Mülleimer), „Export my data“, „Sign out“, „Delete account“ |
| Marke | „Not confirmed“ |
| Leerzustände | „No passkeys yet“; im Panel „Jobs“ abgemeldet „Sign in to see your jobs“ |
| Sitzung zu Ende | „Your session has ended. Sign in again.“ |
| Meldungen nach dem Rücksprung | §2.3 |
| Rückfrage Löschen | „Delete this account?“ · „Your jobs, results, permalinks and passkeys go for good. This cannot be undone.“ · „Cancel“ · „Delete account“ · „For safety, sign in once more first.“ · „Sign in again“ · danach „Account deleted.“ |
| Sperrgründe | §2.4 |
| Verbrauch und `429` | §2.6 |
| Nutzungsbedingungen | „Terms of use“ · „To use your account, accept the terms of use.“ · „Read the terms“ · „Accept“ · „Sign out“ |

Neue Begriffe („Account“, „Sign in“, „Sign out“, „passkey“, „Usage“) und das Panel „Account“ kommen mit PR 1 in den Leitfaden (§2, §5, §7), mit Prüfungen in §10.

### 2.11 Befunde beim Bau von PR 1

- **Zustand und Panel** liegen in `src/account.ts` (reine Funktionen) und `src/accountStore.ts` (Store, Start, Rücksprung, Abmelden, Löschen); das Panel nutzt die Abschnitte von „Settings“ mit eigener Klasse `account-panel` [M: `e2e/settings-panel.cjs` fand die geteilte Klasse doppelt].
- **„Usage“ kommt mit §2.6 in PR 2** (Schnitt §3); das Panel in PR 1 hat die Abschnitte „Email“, „Passkeys“, „Your data“. Der Zähler in D2 entfällt bis dahin.
- **„Password changed“ entfällt:** Der Rücksprung von Keycloak über `api` sagt nicht, ob die Aktion durchlief oder abgebrochen wurde [P: `account_route.callback`]. Nach `?account=password` zeigt das Panel darum nichts statt einer Erfolgsmeldung, die nicht belegt ist; die Adresse zeigt nach `email` den Hinweis aus §2.3.
- **Passkey nach dem Rücksprung (C4):** ohne gemerkte Liste (anderer Tab, Speicher gesperrt) sagt das Panel „It is not clear whether a passkey was saved. Check the list below.“ als Fehler, nie „done“; ohne jeden Passkey „No new passkey was saved. …“.
- **`DELETE /account` mit `reauth`** trägt ebenfalls `WWW-Authenticate: Session` [P]. Der Store liest diese Antwort selbst und beendet die Sitzung in der Seite nicht; nur eine `401` ohne `reauth` tut das.
- **Entwurf im Processing-Panel** liegt nur im Speicher [P: `processingStore.ts`] und geht bei „Sign in“ verloren. Abgemeldet ist der Start ohnehin gesperrt, der Verlust trifft nur einen Entwurf, den man ohne Konto nicht starten konnte. Sichern in `sessionStorage` bis zum Rücksprung kommt mit PR 2 [A].
- **Download-Dialog:** Die Schätzung eines Downloads, der ein Job ist, fragt der Store weiter; abgemeldet zeigt der Dialog statt ihrer den Grund, und „Download“ bleibt gesperrt. Die `401` der Schätzung ändert nichts, weil die Seite nicht angemeldet ist. Das Angebot „Export as job“ fragt abgemeldet gar nicht erst.
- **Retry** in der Jobliste und in den Details behält seinen Namen („Run again“) und nennt den Grund nur im Tooltip.
- **Proxy:** `/account` ist ein Pfad von `@api` (eigener Block entfernt), Vite reicht ihn an `api` weiter; `check.sh` prüft ihn mit den Pfaden von `@api`.

Die Abweichungen „Usage“ und Entwurf in PR 2 sowie keine Meldung „Password changed“ hat Otto am 17.12.2026 angenommen (§8c).

### 2.12 Befunde beim Bau von PR 2

- **Woher die Liste kommt** (`processingStore.ts`, `jobSource`): `locked` und eine Stufe ohne Antwort (`unknown`) zeigen die Liste dieses Browsers wie bisher; `signedIn` die des Servers; `signedOut` keine. Die Liste wartet auf die erste Antwort von `GET /account`, damit nicht erst die Browserliste und dann die des Kontos erscheint [A]. Neu gefragt wird beim Fokus des Fensters und beim Öffnen von „Jobs“, höchstens alle 30 s.
- **Zusammenführen:** Jeder Job, den der Server listet, bekommt aus `earthx.processing.account` Titel, Gruppe, Darstellung und Auftrag; ein Job ohne Eintrag heißt „Job of <Zeit>“ und hat „Run again“ gesperrt mit „The order of this job is in another browser“. Eine Zeile, die der Server nicht mehr listet, bleibt nur, solange sie wiederherstellbar ist oder ihr Ergebnis als Layer liegt. Der Schlüssel wird danach ganz ersetzt, nicht vereinigt, sonst kämen gegangene Jobs zurück. Ohne Antwort des Servers bleibt, was der Browser hielt, und nichts wird überschrieben.
- **E7:** `expireOrders` leert `order` 30 Tage nach dem früheren von `expires` und `deletedUntil`, beim Laden beider Schlüssel, und schreibt nur dann zurück. Ein Wert anderer Version bleibt unberührt wie bisher.
- **Verbrauch:** Minuten bis unter zwei Stunden Grenze, darüber Stunden; Bytes in der Einheit der Grenze. Die Balken sind `<progress>`-Elemente, keine Inline-Stile (CSP §2.8). Vorab gesperrt wird nur der Start (Rechenzeit des Tages und der 30 Tage, wartende Jobs, Ergebnisse), nicht Upload, Download oder Link. Nach einem `429` fragt die Seite `GET /account` neu, damit die Zähler stimmen.
- **`429` in der Oberfläche:** Start, Schätzung, „Run again“, Stapel und „Share“ zeigen den Satz der Grenze; ohne Zähler fehlt die Menge („Daily compute used up.“). **Abweichung:** Ein `429` beim Download eines Ergebnisses (`downloads`) zeigt die Seite nicht. Der Download ist ein Link mit `download` [P: `components/JobRow.tsx` `DownloadZip`], seine Antwort liest die Seite nicht; der Browser meldet einen fehlgeschlagenen Download. Die Zeile „Downloads“ in „Usage“ zeigt den Stand. Den Download über `fetch` zu holen, damit die Seite die Antwort liest, wäre ein eigener Umbau (§9) [A]. **Angenommen (Otto, 17.12.2026):** bleibt offener Punkt in §9.
- **Nutzungsbedingungen:** Im `api` prüft die Sperre zuerst die Adresse, dann die Zustimmung, wie im Frontend (`accountBlock`). Eine Antwort `409` (neue Fassung inzwischen) fragt das Konto neu und sagt „The terms have changed since this page asked. Read them again.“. Der Dialog liest die Taste Esc nicht: Er schließt ohnehin nicht, und die Regel „Esc schließt nichts“ (Leitfaden §5) bleibt ohne neue Ausnahme.
- **Entwurf über „Sign in“** (`signInDraft.ts`): Gesichert wird ein **fertiger** einzelner Auftrag mit der Ansicht der Karte, so wie ein Permalink ihn hält, und nach dem Rücksprung einmal über `restoreOrder` geladen. Ein unfertiger Entwurf und ein Stapel haben keinen Auftrag und gehen weiter verloren [A]. **Angenommen (Otto, 17.12.2026).**
- **CSP:** `Caddyfile` mit Snippet `(csp)`, erzwungen für alles außer `/auth/*`, dort weiter Report-Only. Die eine Inline-Angabe der Seite eines Datensatzes (`discoverability_route._STYLE`) steht als Hash in `style-src`; ein Test rechnet ihn nach. `check.sh` prüft je Pfad die richtige Kopfzeile und dass es nur eine CSP gibt. **Fremde Hosts** (Nachfrage Otto 17.12.2026; der erste Stand von PR 2 hielt sie nicht ein): `img-src 'self' data: blob: https:` nach M6-12 §6.1a, weil Quicklooks, Vorschaubilder und Legenden auf den Hosts der Quellen liegen (D14); `connect-src` bleibt eng: `'self'`, `data:` (MapLibre holt das Quicklook, das `mapLayers.ts` als Data-URL übergibt, per `fetch`), die Hosts der Grundkarten, Stile und des Reliefs, die Asset-Hosts der Datensätze mit `access.cors: true` (deren Originale holt die Seite selbst, `originalsRun.ts`, `originalsZip.ts`) und der Platzhalter der signierten Links. Kacheln eigener und fremder Dienste (WMS, WMTS, OGC API) laufen über die eigene Kachel-Route. `test_proxy_csp_hosts.py` liest die Asset-Hosts aus `backend/catalog/datasets`, `check.sh` ebenso aus dem eingehängten Katalog; `https:` ist nur in `img-src` erlaubt. Browser-Check `e2e/csp-foreign-hosts.cjs`: Quicklook von einem fremden Host auf der Karte, Vorschaubild in der Liste, Originale von jedem Asset-Host mit cors, Gegenproben.

---

## 3. Schnitt (F1)

| PR | Branch | Inhalt | hängt ab von |
|---|---|---|---|
| **PR 1** Konto | `claude/sharp-heisenberg-2xqwyi` ([#562](https://github.com/oscipal/earthX/pull/562)) | dieser Plan; §2.1–§2.4, §2.9, §2.10; Leitfaden; Log | M6-17b (gemergt) |
| **PR 2** Jobs und Grenzen | `claude/m6-18-pr2-179752134215991` ([#570](https://github.com/oscipal/earthX/pull/570)) | §2.5, §2.6 (mit den Feldern `limit`/`until` in `api`), §2.7 (mit Migration und Route in `api`), §2.8 App-Seiten; Leitfaden; Log | PR 1 |

PR 1 berührt am Backend nur den Proxy (`Caddyfile`, `check.sh`, `test_proxy.py`). PR 2 berührt `api` und `identity` (Problem-Dokument, Migration, Route, Sperre der schreibenden Routen) und den Proxy (CSP).

---

## 4. Dateien (Vorschau)

| PR | Frontend | Backend, Proxy, Dokumente |
|---|---|---|
| PR 1 | neu `src/account.ts` (Zustand, Abruf, Rücksprung, Links), `components/AccountPanel.tsx`, `components/DeleteAccountDialog.tsx`; `AppRail.tsx` und `components/icons.ts` (Symbol), `App.tsx` (Panel, Start), `api.ts` (`401` mit `Session`), `processingOrder.ts`/`processingStore.ts` (Sperrgründe), `components/ControlPanel.tsx` (Upload), `permalink.ts` bzw. der Share-Knopf, `catalogue.ts` (Grund im Formular „Unlock“), `index.css` (Panel mit Tokens), `vite.config.ts` | `deploy/proxy/Caddyfile`, `deploy/proxy/check.sh`, `backend/tests/compose/test_proxy.py`; `docs/ui/leitfaden.md`; `docs/ENTSCHEIDUNGSLOG.md`; dieser Plan |
| PR 2 | `jobShelf.ts` (zweiter Schlüssel, E7), `processingStore.ts` (Liste vom Server), `components/ProcessingManager.tsx`, `components/ProcessingPanel.tsx` (Zeile Verbrauch), `components/TermsDialog.tsx`, `api.ts`/`processing.ts` (`429` mit `limit`, `until`) | `backend/earthx/jobs/limits.py` (Code je Grenze), `api/processing_route.py` (Felder, Sperre ohne Zustimmung), Migration, `identity/store.py`, `identity/accounts.py`, `api/account_route.py` (`terms`), `identity/config.py` (Schalter); `Caddyfile` (CSP), `check.sh`, Proxy-Tests; `adr/0043` §13b bzw. Nachtrag T17; `docs/betrieb.md` (Schalter); Leitfaden; Log |

**Gebaut in PR 2:** Frontend neu `src/accountUsage.ts`, `src/signInDraft.ts`, `components/TermsDialog.tsx`, `e2e/account-jobs.cjs`; geändert `jobShelf.ts`, `processing.ts` (`listJobs`), `processingStore.ts`, `jobState.ts`, `account.ts`, `accountStore.ts`, `api.ts`, `App.tsx`, `components/ProcessingManager.tsx`, `components/jobView.ts`, `components/ProcessingPanel.tsx`, `components/AccountPanel.tsx`, `components/ShareLink.tsx`, `index.css`. Backend `jobs/limits.py`, `api/processing_route.py`, `api/aoi_upload_route.py`, `api/account_route.py`, `api/viewer.py`, `identity/accounts.py`, `identity/store.py`, `identity/sessions.py`, `identity/config.py`, Migration `056_account_terms.sql` mit `down/`; `compose.prod.yaml`, `.env.prod.example`, `deploy/check-secrets.sh`; `deploy/proxy/Caddyfile`, `deploy/proxy/check.sh`. Dokumente `adr/0043` (Nachtrag T17), `docs/betrieb.md`, `docs/go-live.md` (P8.13a), Leitfaden, Log.

**Gebaut in PR 1** (Abweichung von der Vorschau): neu `src/account.ts`, `src/accountStore.ts`, `src/fixtures/account.ts`, `components/AccountPanel.tsx`, `components/DeleteAccountDialog.tsx`, `e2e/account-sign-in.cjs`; geändert `App.tsx`, `api.ts`, `store.ts` (Panel `account`), `components/AppRail.tsx`, `components/icons.ts`, `components/StatusBar.tsx`, `index.css`, die Sperren in `components/ProcessingPanel.tsx`, `ExportJobOffer.tsx`, `DownloadDialog.tsx`, `ShareLink.tsx`, `ControlPanel.tsx`, `ProcessingManager.tsx`, `JobDetails.tsx`, `DataCatalogue.tsx` und `catalogue.ts`; `vite.config.ts`; `deploy/proxy/Caddyfile`, `deploy/proxy/check.sh`, `backend/tests/compose/test_proxy.py`, `backend/tests/integration/test_account_routes.py` (§8b). `processingOrder.ts` und `permalink.ts` blieben unverändert: Die Sperren sitzen an den Knöpfen.

---

## 5. Tests

Ich lasse laufen (nie zwei Läufe gleichzeitig; die volle Suite prüft die CI): `npx tsc -b --pretty false`, `npm run lint`, `npx vitest run`, die betroffenen Browser-Checks unter `frontend/e2e/` und die neuen; bei Backend-Änderungen deren Tests, `backend/tests/test_module_boundaries.py`, `ruff check backend`, `lint-imports --config .importlinter` mit `PYTHONPATH=backend`.

| Datei | was |
|---|---|
| `src/account.test.ts` | `404`/`401`/`200`/`5xx`/Netzfehler → `off`/`signedOut`/`signedIn`/`unknown`; `401` mit und ohne `WWW-Authenticate: Session`; `return_to` ersetzt, nie absolut, Query der Seite bleibt, Länge ≤ 512; `?account=` wird gelesen und entfernt; fremde Anlässe ignoriert; Passkey-Vergleich (neu, keiner, entfernter noch da, gemerkte Liste fehlt oder kaputt) |
| `components/AccountPanel.test.tsx` | Abschnitte und Wortlaute; Operator ohne Zähler; „Not confirmed“; Mülleimer je Passkey; Export als Link mit `download`; kein Link zur Konto-Konsole (`/auth/realms/…/account`) |
| `components/DeleteAccountDialog.test.tsx` | Cancel hat Fokus; Esc und Klick daneben = Cancel; `204`; `401` mit `reauth` → Knopf „Sign in again“; zweite Rückfrage nach dem Rücksprung; `5xx` zeigt Fehler, Konto bleibt |
| Sperrgründe (`processingOrder.test.ts` u. a.) | jeder Grund aus §2.4 je Zustand; unter `off` keiner; Reihenfolge der Gründe |
| `uiRules.test.ts` | kein `title`, kein x im Kopf des Panels „Account“ |
| PR 2: `jobShelf.test.ts`, `processingJobs.test.ts` | Liste vom Server, Zusammenführen mit lokalen Einträgen, fremde Jobs nie gezeigt, gelöschte bis `deletedUntil`, Abmelden leert den Schlüssel, alte Liste unberührt, E7-Fristen (Uhr gestellt), `limit` > 100 nie angefragt |
| PR 2: `api.test.ts`, Verbrauch | Zahlenformat der Zähler (Aufrunden der Minuten, GB), `429` je `limit`, ohne `limit` das `detail`, `until` in Ortszeit, `Retry-After` |
| PR 2 Backend | `limits`/`processing_route`: Code und `until` je Grenze; `terms`: Schalter aus = keine Felder, keine Sperre; falsche Fassung `409`; ohne JSON `415`; Sperre der schreibenden Routen; Export; Migration auf und ab; Audit |
| Browser-Checks neu | `e2e/account-sign-in.cjs`: Stand-in für `/account` und `/account/login` über `page.route` (`404` → kein Symbol, alles wie heute; `401` → „Sign in“ führt zu `/account/login?return_to=…`; Rücksprung mit `?account=passkey-add` und unveränderter Liste → Fehlermeldung; „Sign out“ schickt `POST` mit JSON-Kopf; `401` mitten im Besuch → Meldung); `e2e/account-jobs.cjs` (PR 2): Liste vom Stand-in `GET /processing/jobs`, Abmelden leert, `429` mit Zeit |
| Browser-Checks betroffen | `jobs-dock.cjs`, `processing-panel.cjs`, `settings-panel.cjs`, `ui-12-layout.cjs`, `narrow-windows.cjs`, `tooltips.cjs` (neues Symbol in der Leiste, neue Sperren) |
| PR 1 Proxy | `test_proxy.py`: `/account` in `@api` und im Dev-Server; `check.sh` |

**Gelaufen für PR 2 (17.12.2026, je ein Lauf):** Backend `pytest backend/tests/earthx/jobs/test_limits.py backend/tests/earthx/api` 3 708 bestanden; `test_account_routes.py`, `test_identity_schema.py`, `test_migrations.py`, `test_account_sweep.py` 130; `backend/tests/earthx/identity`, `test_processing_owner.py`, `test_aoi_upload_route.py`, `test_module_boundaries.py` 228; `test_deploy_check_secrets.py` mit `backend/tests/compose` 653; `test_proxy.py` und `test_proxy_csp_hosts.py` 87; `ruff check backend` ohne Befund; `lint-imports` 19 Verträge eingehalten. `caddy adapt` liest das `Caddyfile` (v2.11.9); `check.sh` braucht Docker und lief hier nicht (CI). Frontend `npx tsc -b --pretty false` und `npm run lint` ohne Befund; `npx vitest run` 291 Dateien, 7 907 Tests grün (im Lauf davor 1 rot: die Regel „Esc nur an den Ausnahmen“ fand den Dialog, der Esc darum nicht mehr liest); Browser-Checks gegen `npm run dev`: neu `account-jobs.cjs` (38 Prüfungen), dazu `account-sign-in.cjs` (40), `jobs-dock.cjs`, `processing-panel.cjs`, `settings-panel.cjs` (209), `ui-12-layout.cjs`, `narrow-windows.cjs`, `tooltips.cjs`, alle ohne Befund. **CSP:** die gebaute Oberfläche (`vite build`) mit der Kopfzeile aus dem `Caddyfile` in Chromium, Stufe `locked`, abgemeldet, angemeldet mit „Usage“ und mit dem Dialog „Terms of use“, die Panels „Jobs“, „Account“, „Settings“ und „Layers“ geöffnet: keine Verletzung (`securitypolicyviolation` und Konsole); die Gegenprobe mit `style-src 'none'` meldet Verletzungen, die Prüfung greift also. **Nachtrag fremde Hosts (17.12.2026):** `e2e/csp-foreign-hosts.cjs` gegen `npm run dev` mit `img-src` und `connect-src` aus dem `Caddyfile`: im ersten Lauf 4 Befunde (das Quicklook fehlte auf der Karte, `connect-src` sperrte `data:`), mit `data:` 13 Prüfungen ohne Befund (Quicklook vom Asset-Host von Sentinel-2 auf der Karte, Vorschaubild geladen, HEAD und GET zu allen 4 Asset-Hosts mit cors, Gegenproben: nicht genannter Host in `connect-src` und Bild über `http://` gemeldet, sonst nichts); `test_proxy.py`, `test_proxy_csp_hosts.py` und `test_crawler_page.py` 110 bestanden, `ruff check backend` ohne Befund.

**Gelaufen für PR 1 (17.12.2026, je ein Lauf, nie zwei zugleich):** `npx tsc -b --pretty false` ohne Fehler; `npm run lint` ohne Befund; `npx vitest run` zuletzt 288 Dateien, 7 823 Tests grün (im ersten Lauf 2 erwartungsgemäß rot und angepasst: neuer Slot `dock-account`, `GET /account` beim Start); Browser-Checks gegen `npm run dev`: neu `account-sign-in.cjs` (40 Prüfungen), dazu `settings-panel.cjs` (209), `jobs-dock.cjs`, `processing-panel.cjs`, `ui-12-layout.cjs`, `narrow-windows.cjs`, `tooltips.cjs`, alle ohne Befund; Backend `pytest backend/tests/compose/test_proxy.py` 69 bestanden, `pytest backend/tests/integration/test_account_routes.py -k return` 15 bestanden, `ruff check backend` ohne Befund, `backend/tests/test_module_boundaries.py` 49 bestanden, `lint-imports` 19 Verträge eingehalten (kein Modul des Backends geändert, nur Tests und Proxy).

---

## 6. Lokale Prüfung für Otto (F8)

**Teil A, ohne Keycloak (jede Stufe des Baus):** `npm run dev` in `frontend/` gegen den lokalen Stack. Erwartet: kein Symbol „Account“, Jobs wie bisher aus diesem Browser, keine neuen Sperren, keine Meldung in der Konsole (Stufe `locked`, `/account` = `404`).

**Teil B, mit Keycloak (F8 = 1, Otto 17.12.2026; Ausnahme von „kein up/down“ nur für das Wegwerf-Projekt dieser Prüfung, wie A11 in M6-17b, im Kopf jedes Blocks):** das Wegwerf-Projekt `earthx-auth-probe` aus M6-17b §5.1, erweitert um

- einen Dienst `api` aus dem Image des Branches mit `EARTHX_ACCESS=accounts`, Rückkanal zu `auth`, Wegwerf-Secrets (Client, Dienstkonto, Rolle), Migrationen nur in der Datenbank der Probe (Schritt `catalog-load` im Wegwerf-Projekt, nie im lokalen Stack);
- die gebaute Oberfläche des Branches im Proxy der Probe (`/srv`), alles unter `http://localhost:18080`.

Jobs laufen dort nicht (kein `worker`, keine Quelle); die Jobliste ist leer, Jobs und Grenzen prüfen die Browser-Checks mit Stand-ins.

**Entfällt in M6-18 (F9 = 1, Otto 17.12.2026, §8c).** Grund, beim Bau gefunden: Die `api` startet mit `EARTHX_ACCESS=accounts` nur mit `EARTHX_PUBLIC_URL` der Form `https://<name mit Punkt>` [P: `identity/config.py` `_PUBLIC_URL`]; `http://localhost:18080` der Probe fällt doppelt durch (Schema und Name ohne Punkt). Dazu braucht die `api` in der Probe das Image `search` (Modell der Datensatzsuche), die Migrationen von pgstac und den eigenen in der Datenbank der Probe und Werte für den Objektspeicher [P: `docker-compose.yml`, `compose.prod.yaml`, Dienst `api`]. Beides geht über „Probe erweitern“ hinaus; das eine wäre eine Lockerung einer Sicherheitsregel, das andere ein eigener Umbau der Probe. Es gibt daher keine Blöcke `m6-18-probe-*` und keine Ausnahme von „kein up/down“; `identity/config.py` bleibt unverändert.

**Statt Teil B:** Otto prüft D1–D10 am Server in Stufe 2 als Schritt **P8.13a** in `docs/go-live.md`, nach P8.13 und vor dem ersten fremden Eintrag in `EARTHX_ACCOUNTS`. Weil die Registrierung in Stufe 2 aus ist (`adr/0043` §5.2), legt er dafür ein zweites eigenes Testkonto in der Admin-Konsole an (D2 heißt dort „Sign in“ mit diesem Konto statt Registrierung mit Mailpit); D9 löscht es wieder. Eine lokale HTTPS-Gesamtprobe (Option 2 von F9) ist als mögliche eigene Aufgabe **M6-35** vorgemerkt (§9).

Schritte im Browser (am Server in P8.13a; den Zähler in D2 gibt es ab PR 2):

| # | Otto tut | erwartet |
|---|---|---|
| D1 | Seite öffnen, Basic Auth der Probe; Panel „Account“ | „Sign in“; Processing-Knöpfe gesperrt mit „Sign in to run jobs“; Upload mit „Sign in to upload an AOI“ |
| D2 | „Sign in“, Registrierung mit Wegwerf-Adresse, Bestätigung in Mailpit | zurück in der App, Panel mit Adresse, keine Passkeys, Zähler „0 of 60 min today“ |
| D3 | „Add passkey“, Vorgang **abbrechen** | „No new passkey was saved …“ |
| D4 | „Add passkey“, durchführen | „Passkey added: …“, Zeile mit Datum |
| D5 | Mülleimer am Passkey, bei Keycloak bestätigen | „Passkey removed“ |
| D6 | „Change email“ | Rückfrage nach Passwort bzw. Passkey, danach Hinweis auf die Bestätigung |
| D7 | „Export my data“ | Datei `account.json` |
| D8 | „Sign out“, dann „Sign in“ | Panel abgemeldet, wieder angemeldet ohne Registrierung |
| D9 | „Delete account“ später als 10 min nach der Anmeldung | „For safety, sign in once more first.“, nach der Anmeldung zweite Rückfrage, danach „Account deleted.“ |
| D10 | Konsole (F12) auf allen Seiten der App, dazu eine Suche in Sentinel-2 mit Quicklooks auf der Karte und der Liste der Ergebnisse | keine CSP-Meldung der App-Seiten (die von `/auth/` sind bekannt, M6-17a B13); Quicklooks und Vorschaubilder sichtbar |

---

## 7. Größe

Schätzung [A], ohne generierte Dateien:

| PR | Code | Tests | Dokumente |
|---|---|---|---|
| PR 1 | ~550 (Zustand ~150, Panel und Dialog ~250, Sperren ~80, Leiste, Proxy, Vite) | ~550 (davon Browser-Checks ~200) | Plan, Leitfaden, Log |
| PR 2 | ~600 Frontend (Liste ~250, Verbrauch und `429` ~150, Dialog ~80) + ~200 Backend (Felder, Migration, Route, Sperre) + CSP ~20 | ~700 | Leitfaden, Log, Nachträge |

Beide über dem Richtwert von 400 Zeilen; Commits thematisch getrennt.

---

## 8. Fragen an Otto

Antwort je Frage mit der Nummer genügt („F1 = 1“). Empfehlung jeweils als erste Option.

**F1 — Schnitt.** Beide PRs über 400 Zeilen (§7).
1. **Zwei PRs wie §3:** PR 1 Konto, PR 2 Jobs, Grenzen, Nutzungsbedingungen, CSP der App (Empfehlung).
2. Nutzungsbedingungen (§2.7) aus M6-18 lösen und mit M6-12 Teil B bauen, wenn der Text steht; PR 2 wird kleiner.
3. Ein PR für alles (über 1 500 Zeilen).

**F2 — Wie erfährt das Frontend die Stufe?**
1. **`GET /account` beim Start: `404` = keine Konten, `401` = abgemeldet, `200` = angemeldet; Fehler = wie keine Konten, neue Frage beim nächsten Fokus** (Empfehlung; `adr/0043` §5.2, kein neuer Endpunkt).
2. Datei `/about/access.json` vom Proxy (Vorschlag M6-12 §6.4, ersetzt durch `adr/0043`).
3. Wert beim Bau des Frontends (Variable): kein Aufruf, aber ein Wechsel der Stufe braucht ein neues Image.

**F3 — Wo sitzt das Konto in der Oberfläche?**
1. **Symbol „Account“ in der Leiste über „Settings“, öffnet ein linkes Panel wie „Settings“** (Empfehlung: ein bekanntes Muster, kein neues Bauteil).
2. Fenster wie der Data catalogue (mehr Platz, aber ein Fenster für wenige Zeilen).
3. Knopf „Sign in“ bzw. Adresse oben rechts über der Karte mit Menü (neues Bauteil, ändert den App-Rahmen; Absprache mit der A-Reihe).

**F4 — Jobliste und `localStorage` unter Konten** (§2.5).
1. **Server bestimmt die Liste; im Browser nur, was der Server nicht kennt, unter eigenem Schlüssel; Abmelden leert ihn; alte Liste bleibt unberührt für den Rückweg; E7-Fristen in beiden** (Empfehlung).
2. Unter Konten gar nichts im Browser: Titel, Gruppen, Darstellung und „Start again“ gelten nur bis zum Neuladen.
3. Alte Liste weiter nutzen und um Jobs vom Server ergänzen (zeigt auf einem geteilten Rechner die Fläche eines anderen Kontos; nicht empfohlen).

**F5 — `429` maschinenlesbar.** Die `api` nennt die Grenze heute nur im englischen Text.
1. **Zwei Felder `limit` und `until` im Problem-Dokument (Backend in PR 2), die Oberfläche formuliert danach** (Empfehlung).
2. Oberfläche zeigt den Text der `api` und daraus nur die Zeit (`possible again from …` in Ortszeit umgerechnet); kein Backend, aber an den Wortlaut gebunden.
3. Text der `api` unverändert.

**F6 — Zustimmung zu den Nutzungsbedingungen (T4).** Der Text kommt mit M6-12 Teil B (Anwalt).
1. **Mechanik jetzt in `api` und Frontend (§2.7), Schalter `EARTHX_TERMS_VERSION` leer = aus; Text bleibt bei M6-12 Teil B** (Empfehlung: Zustimmung mit Fassung und Zeitpunkt in `api` wie `adr/0043` §7.1).
2. Pflichtaktion „Terms and Conditions“ von Keycloak: Text im Theme, Zeitpunkt als Attribut im IdP, ohne Fassung [S], keine Änderung an `api`.
3. Erst mit dem Text bauen (siehe F1 = 2).

**F7 — CSP in M6-18?** (T17: „mit M5-45 oder M6-18, was zuerst kommt“; M6-18 kommt zuerst.)
1. **App-Seiten in M6-18 PR 2 erzwingen; `/auth/` (Hashes, `template.ftl`, Probe) als eigene kleine Aufgabe vor M5-45 und vor Stufe 3; Nachtrag zu T17** (Empfehlung: der Teil am Frontend ist klein und hier prüfbar, der Teil an Keycloak braucht die Probe und ist kein Frontend).
2. Beides in M6-18 (dritter PR oder PR 2 deutlich größer; wieder die Ausnahme für die Probe).
3. Nichts in M6-18; beides mit M5-45.

**F8 — Lokale Prüfung mit Keycloak** (§6).
1. **Wegwerf-Projekt `earthx-auth-probe` aus M6-17b, erweitert um `api` des Branches und die gebaute Oberfläche; Ausnahme „up/down nur in diesem Projekt“ wie A11, nur für diese Aufgabe** (Empfehlung).
2. Ohne Keycloak: nur Teil A und Browser-Checks mit Stand-ins; der echte Login erst am Server (P8.13).
3. Wie 1, aber `api` gegen den lokalen Stack (verletzt „der Block wendet keine Migrationen an“; nicht empfohlen).

---

## 8a. Antworten Ottos (17.12.2026)

| Nr. | Antwort | umgesetzt in |
|---|---|---|
| F1 | 1: zwei PRs wie §3 | §3 |
| F2 | 1: Stufe aus `GET /account` | §2.1, `frontend/src/account.ts` |
| F3 | 1, **geändert:** Symbol „Account“ **unter** „Settings“, Panel sonst wie vorgeschlagen | §2.3, `AppRail.tsx` |
| F4 | 1, mit **Auflage b:** was im Browser bleibt (eigener Schlüssel), bekommt die Frist aus M6-14 E7; die alte Liste für den Rückweg nach `locked` ebenso | §2.5 (PR 2) |
| F5 | 1: Felder `limit` und `until` | §2.6 (PR 2) |
| F6 | 1: Mechanik hinter `EARTHX_TERMS_VERSION` | §2.7 (PR 2) |
| F7 | 1, mit **Auflage c:** CSP für `/auth/` wird Aufgabe **M6-34** (vor M5-45 und vor Stufe 3) | §2.8 (PR 2: App-Seiten) |
| F8 | 1, mit **Auflage d:** Ausnahme von „kein up/down“ nur für das Wegwerf-Projekt dieser Prüfung (Otto, 17.12.2026), wie A11 in M6-17b; im Kopf jedes Blocks | §6 |
| Auflage a | Das Frontend setzt den Rücksprung; die `api` nimmt nur relative Pfade an (beginnt mit `/`, nicht `//`, kein Schema); prüfen und, falls nötig, in PR 1 absichern, mit Test | §8b |

## 8b. Auflage a: Rücksprung nur auf relative Pfade

**Befund [P]:** `identity.accounts.safe_return_to` nimmt nur einen Wert an, der mit `/` beginnt und nicht mit `//`, ohne `\`, ohne Steuerzeichen (auch Tab und Zeilenumbruch), ohne `/../`, höchstens 512 Zeichen; alles andere wird `/`. Ein Schema ist damit ausgeschlossen: Ein Wert mit Schema (`https:`, `javascript:`) beginnt nicht mit `/`. `begin_login` speichert nur den so geprüften Wert, der Callback leitet auf ihn weiter. Der Test `test_a_return_address_that_leaves_the_origin_becomes_the_start_page` deckte absolute Adresse, `//`, `\`, `/../`, Pfad ohne `/`, Zeilenumbruch und Überlänge ab.

**Absicherung in PR 1:** Kein neuer Code in der `api` nötig. Der Test bekommt die fehlenden Formen dazu (`javascript:`, Schema ohne `//` wie `https:/x`, Tab nach dem ersten `/`, führendes Leerzeichen), und ein zweiter Test prüft, dass die Rücksprünge der App (`/?account=passkey-add`, Pfad mit Query der Seite) unverändert ankommen. Im Frontend baut `account.ts` `return_to` nur aus `location.pathname` und `location.search` (nie aus `href`), mit eigenem Test.

## 8c. Frage beim Bau von PR 1

**F9 — Teil B der lokalen Prüfung (§6).** F8 = 1 setzt `api` des Branches in die Probe; das scheitert an `EARTHX_PUBLIC_URL` (nur `https://` mit Punkt im Namen) und braucht den ganzen Unterbau der `api`.
1. **Teil B entfällt in M6-18; D1–D10 prüft Otto am Server in Stufe 2, bevor ein fremdes Konto freigeschaltet wird (P8.13), mit dem Image dieses Stands; lokal bleiben Teil A und die Browser-Checks mit Stand-ins** (Empfehlung: keine Lockerung, kein Umbau der Probe; die Wege über Keycloak hat die Probe von M6-17b schon gezeigt, die Oberfläche zeigen die Stand-ins).
2. Probe über HTTPS: Proxy der Probe mit eigener Zertifizierungsstelle von Caddy unter `https://earthx.localhost:18443`, Otto vertraut ihr einmal in Windows (Änderung an seinem Rechner), Keycloak und `api` auf diesen Namen; dazu `api` mit Image `search`, Migrationen nur in der Probe, Objektspeicher als Stand-in. Eigener PR, geschätzt 250–350 Zeilen Block und Compose.
3. Eine Ausnahme in `identity/config.py`: `http://localhost:<port>` nur mit einem eigenen Schalter der Probe (Lockerung einer Sicherheitsregel; nicht empfohlen).

**Entschieden F9 = 1 (Otto, 17.12.2026):** Teil B entfällt in M6-18; D1–D10 kommen als Prüfschritt in `docs/go-live.md` (P8.13a, Stufe 2, bevor ein fremdes Konto freigeschaltet wird). Keine Lockerung in `identity/config.py`. Die lokale HTTPS-Gesamtprobe ist als mögliche eigene Aufgabe **M6-35** vorgemerkt. Die Abweichungen aus §2.11 sind angenommen: „Usage“ und das Sichern des Entwurfs bis zum Rücksprung kommen mit PR 2, eine Meldung „Password changed“ gibt es nicht.

## 9. Offen, nicht in M6-18

- **Keys am Konto** (M5-45): Formular „Unlock“ bleibt gesperrt (§2.4); M5-45 PR 2 baut es mit dem Zustand aus `account.ts`.
- **Text der Nutzungsbedingungen, `/terms`, `/privacy`** (M6-12 Teil B, Anwalt).
- **Grenzen je IP für `/auth/` und `/account/`** (M6-12 Teil B).
- **CSP für `/auth/`:** Aufgabe M6-34 (F7 = 1), vor M5-45 und vor Stufe 3.
- **Lokale HTTPS-Gesamtprobe** mit Keycloak und `api` (Option 2 von F9): mögliche eigene Aufgabe **M6-35**, vorgemerkt (Otto, 17.12.2026); bis dahin prüft P8.13a in `docs/go-live.md` die Oberfläche der Konten am Server.
- **Registrierung offen** (Stufe 3): Schritt Ottos nach `adr/0043` §5.2.
- **`429` beim Download eines Ergebnisses in der Seite zeigen** (§2.12): Download über `fetch` statt Link; offen, ohne Aufgabe.
- **Umstellung aller gesperrten Knöpfe auf `aria-disabled`** (Leitfaden §4, M6 Barrierefreiheit): neue Sperren dieser Aufgabe nutzen es schon.
