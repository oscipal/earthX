# M5-45 — Keys am Konto: Plan

**Stand:** 19.12.2026, **Fassung 4: Antworten Ottos (§9a), PR 1 gebaut (§12), PR 2 gebaut (§13), Review Ottos zu PR 2: Keys am Konto (§9b)**.
**Aufgabe:** M5-45 aus `adr/0034` §10 (Zeile M5-45) und `adr/0043` §10 (Zeile M5-45: Bindung V1, keine anonymen
Zeilen, Instanzschlüssel als Datei, Audit „Key gespeichert, entfernt, abgelehnt“, CSP, Formular nur angemeldet); M6-Plan
§6 (Zeile M5-45). Auftrag Otto 19.12.2026, **Stufe B**, zwei Bau-PRs (Backend, Frontend); dieser Plan-PR zählt nicht.

**Grundlage (Rang beachten):** `adr/0034` §5.2, §5.3, §5.5, §6.3, §9 (T1–T12), §10, F2; `adr/0043` §5.1, §7.1, §7.2
(V1, I6 = 1, I7 = 1), §7.3, §10, §13a, §13b; `docs/plans/m6/m6-28-key-arten-clms-aws.md` §7, §9a (K1 = 1, K5 = 1, K7 = 1);
`docs/plans/m6/m6-14-datenschutz.md` (§2.3 K3, §5.2 F3, F4, E11); `docs/plans/m5/m5-44-registry-schloss.md`;
`docs/plans/m6/m6-18-login-frontend.md` §2.1, §2.3, §2.4; `docs/plans/m6/m6-35-lokale-gesamtprobe.md` §2.8;
`docs/lokale-pruefung.md` („Gesamtprobe“); `docs/ui/leitfaden.md` („Unlock“, „Account“, §4); `docs/betrieb.md` §9.1.

**Code [P], Stand `main` dcfe421:** `backend/catalog/providers.yaml` (leer), `earthx/catalog/providers.py`;
`earthx/identity/` (`config.py`, `sessions.py`, `store.py`, `accounts.py`, `sweep.py`); `earthx/api/account_route.py`,
`account_sweep.py`, `dependencies.py` (Muster S23); Migrationen `051_identity.sql`, `056_account_terms.sql`;
`.importlinter`; `deploy/check-secrets.sh`, `compose.prod.yaml`, `docker-compose.yml`, `.env.prod.example`,
`deploy/proxy/Caddyfile`, `deploy/probe/compose.yaml`, `scripts/stack-probe.ps1`; `.github/workflows/ci.yml` (nur
gelesen); `backend/tests/test_release_workflow.py` (`h4_problems`); `frontend/src/catalogue.ts`,
`components/DataCatalogue.tsx`, `accountStore.ts`, `components/AccountPanel.tsx`, `vite.config.ts`.

**Grenzen:** Modulgrenzen nach `architekturplan.md` 3.1, keine neue Importkante (§2.9). Der Key verlässt `api` nie;
nach außen geht er erst mit M5-46 und nur über `gateway`. Keine Secrets, IPs, Hostnamen, Domains, Konto-IDs oder
Adressen im Repo oder PR; Fangwerte nur im Testcode, erkennbar unecht. Keine Anfrage an eine Quelle (`adr/0002`), kein
Prüfweg zu CDSE. Keine Änderung an `.github/` ohne Ottos Freigabe (F4). Oberflächentexte nur Englisch.

**Belegstufen:** **P** im Repo gelesen, **S** Vorwissen, Wortlaut nicht geprüft, **A** eigene Ableitung. Gemessen
wurde nichts.

---

## 0. Kurzfassung

1. **Ablage (§2):** neue Tabelle `identity.user_key`, eine Zeile je (Konto, Anbieter), Art als eigene Spalte, die Felder
   des Keys als **ein** verschlüsseltes JSON-Objekt (AES-256-GCM). Kein Klartext, kein Hash des Keys, keine IP, kein
   User-Agent, keine AOI. Migration 059, additiv.
2. **Schlüssel (§2.3; überholt, §9b: nur Instanzschlüssel, kein Gerätecookie):** Datenschlüssel = HKDF-SHA256 aus Instanzschlüssel und Schlüsselteil des **Gerätecookies**
   `__Host-earthx-keys`, gebunden an Konto, Anbieter und Fassung; entschlüsseln nur mit Sitzung des Eigentümers **und**
   Cookie (V1). Das Cookie entsteht beim ersten Speichern.
3. **Instanzschlüssel (§3):** neues Secret **S29** `identity/user_keys` mit Fassungsnummern je Zeile; Rotation ohne
   Neuverschlüsseln im Stapel (beim nächsten Gebrauch, spätestens nach 30 Tagen erledigt; überholt, §9b: die
   Aufräumrunde verschlüsselt im Stapel neu). Ohne Datei oder leer: Routen
   `/keys` antworten `404`, `api` startet sonst normal; mit kaputter Datei startet `api` nicht.
4. **Routen (§4):** `PUT`/`DELETE /keys/{provider}`, `GET /keys`; Body nur JSON, höchstens 2 KiB; Antworten nur Status.
   Bis M5-46 wird **nicht geprüft**: gespeichert mit Status `unchecked` (F5); die Schnittstelle für den Prüfweg
   `s3_head` steht.
5. **Grenzen (§5):** je Konto 5 Eingaben je Stunde, dazu eine Grenze über alle Konten; je IP am Proxy (F6). Fehlertexte
   nennen höchstens den Namen eines Felds, nie einen Wert. Audit `key_stored`, `key_removed`, `key_rejected` mit Anbieter,
   ohne Inhalt.
6. **Frontend (§6):** Formular „Unlock“ speichert, zeigt den Status am Schloss und im Formular, „Remove key“ mit
   Rückfrage; Panel „Account“ bekommt den Abschnitt „Keys“ mit den hinterlegten Anbietern.
7. **Fangwert (§7):** ein Testschlüssel läuft durch Speichern, Fehler, Abbruch, Export, Löschen; danach steht er (auch
   nicht als Hash, Hex oder Base64) in keinem Log, keiner Antwort, URL, Zeile der Datenbank, keinem Cookie und keinem
   Speicher des Browsers.
8. **Lokale Prüfung (§8):** Gesamtprobe mit Overlay `deploy/probe/compose.keys.yaml`, synthetischer Anbieter `probe`
   (F7), Blöcke `m5-45-start` und `m5-45-end` und Browser-Schritte K1–K11 mit PR 2.
9. **Schnitt (§10):** PR 1 Backend (dieser Branch, F8), PR 2 Frontend und Probe auf einem zweiten `claude/`-Branch.

---

## 1. Befund [P]

| Thema | heute | Folge für M5-45 |
|---|---|---|
| Schema `identity` | `account`, `session`, `login`, `audit`, `deletion`, `notice` (051), Zustimmung (056); Rolle `earthx_identity` mit Rechten nur auf den Tabellen von 051 | neue Tabellen brauchen eigene `GRANT`s in der Migration |
| Audit | `identity.audit` ohne Spalte für den Anbieter; Ereignisse fest per `CHECK` | Spalte `provider` und drei Ereignisse dazu (§2.6) |
| Löschen | `start_deletion` setzt `deleting` und löscht Sitzungen; `finish_deletion` löscht das Konto | Keys schon in Schritt 1 löschen (§2.7) |
| Export | `Accounts.export` liefert Konto, E-Mail, Passkeys, Audit; `api` hängt Jobs und Verbrauch an | Abschnitt `keys` nur mit Status (§2.7) |
| Aufräumen | `account_sweep.py`: tägliche Runde und alle 5 min Hinweise und Logins, je unter `pg_try_advisory_lock` | Keys und Versuche in der 5-min-Runde (§2.5) |
| Anbieter | `providers.yaml` leer; `KeyProvider` mit `fields`, `credential` (nur `s3`), `check` (`s3_head`) | Formular und Prüfung der Felder lesen dort; im Repo gibt es bis M5-47 keinen Anbieter (§8.2) |
| Krypto | `cryptography` 51.0.1 im Lock, nur über `pyjwt[crypto]` | wird direkte Abhängigkeit in `requirements.txt` (§2.9) |
| Secrets | S23 (`geocode/cache_key`) ist das Muster: Datei, Form in `check-secrets.sh`, Mount in `compose.prod.yaml` | S29 wie S23, aber mit Fassungen (§3) |
| CI | `test_ci_checks_the_overlay_and_the_frontend_image_before_the_merge` verlangt für jede Datei aus `compose.prod.yaml` einen Platzhalter in `ci.yml` | ein neues Secret braucht eine Zeile in `.github/workflows/ci.yml` (F4) |
| CSP | erzwungen auf den App-Seiten (M6-18 PR 2) und unter `/auth/` (M6-34); `adr/0034` T3 und `adr/0043` T17 erfüllt | nichts zu bauen; die Probe prüft die Kopfzeile (§8) |
| Proxy | `/account` in `@api`, hinter der Basic Auth bis M6-12 Teil B; nur vor `auth` entfernt der Proxy `X-Forwarded-For`, vor `api` setzt Caddy ihn wie üblich [S], `api` wertet ihn nicht aus | `/keys` in `@api` und in `vite.config.ts`; keine IP in `api` (§5) |
| Frontend | Formular „Unlock“ ganz gesperrt mit „Sign in to store a key“ bzw. „Storing keys comes later“ (M6-18 §2.4) | Sperre fällt für Angemeldete, Status kommt dazu |
| FastAPI | ein Body als Pydantic-Modell gibt bei `422` den Eingabewert im Feld `input` zurück [S] | der Body wird von Hand gelesen und geprüft, nie als Modell (§4.2) |

---

## 2. Ablage

### 2.1 Tabelle `identity.user_key` (Migration 059)

| Spalte | Typ | Inhalt |
|---|---|---|
| `account_id` | `text COLLATE "C"`, FK `identity.account` `ON DELETE CASCADE` | Eigentümer (V1) |
| `provider` | `text`, `CHECK (provider ~ '^[a-z][a-z0-9_]{0,31}$')` | Schlüssel aus `providers.yaml` |
| `kind` | `text`, `CHECK (kind IN ('s3'))` | Art des Keys (M6-28 §7); eine neue Art braucht nur eine Zeile im `CHECK` |
| `sealed` | `bytea`, `CHECK (length(sealed) BETWEEN 17 AND 2064)` | Chiffrat mit GCM-Tag: das JSON der Felder, nichts sonst |
| `nonce` | `bytea`, `CHECK (length(nonce) = 12)` | zufällig je Schreiben |
| `salt` | `bytea`, `CHECK (length(salt) = 32)` | zufällig je Schreiben, Salz des HKDF |
| `key_version` | `smallint`, `CHECK (key_version BETWEEN 1 AND 9999)` | Fassung des Instanzschlüssels |
| `status` | `text`, `CHECK (status IN ('valid','invalid','expired','unchecked'))` | Stand der letzten Prüfung; bis M5-46 immer `unchecked` |
| `checked_at` | `timestamptz` | letzte Prüfung, bis M5-46 leer |
| `expires_at` | `timestamptz` | Ablauf aus „Expires on“ (Ende des Tages, UTC), leer ohne Angabe |
| `stored_at`, `last_used_at` | `timestamptz NOT NULL DEFAULT now()` | Speichern; Gebrauch (bis M5-47 nur das Speichern) |

- `PRIMARY KEY (account_id, provider)`: **ein Key je Anbieter und Konto** (`adr/0034` §8.2, M6-28 §7). Index auf
  `last_used_at` und `expires_at` für das Aufräumen.
- **Keine Spalte je Feld:** Access-Key-ID und Secret liegen gemeinsam im Chiffrat; eine neue Art braucht keine Migration
  (M6-28 §7). Der Ablauf liegt im Klartext, weil das Aufräumen und die Anzeige ihn brauchen; er ist kein Teil des Keys.
- **Kein Hash des Keys,** auch nicht für „derselbe Key wie vorher“: Ein Hash eines Keys ist durch Ausprobieren prüfbar
  (`adr/0034` §5.5, Zeile Hash). Keine Kennung des Geräts (§2.2).
- Tabelle `identity.key_attempt (account_id FK CASCADE, at timestamptz)` für die Grenzen (§5); Zeilen leben eine Stunde.
- `identity.audit`: Spalte `provider text` (gleicher `CHECK`), Ereignisse `key_stored`, `key_removed`, `key_rejected`;
  `provider` genau bei diesen gesetzt.
- `GRANT SELECT, INSERT, UPDATE, DELETE` auf beide Tabellen an `earthx_identity`, `USAGE` auf die Sequenz nichts Neues.
  Rückweg `down/059_user_keys.sql`: beide Tabellen, Spalte und `CHECK` wie in 056. Additiv: Ein Image ohne 059 läuft
  auf dem neuen Schema (neue Spalte darf leer sein, alte Ereignisse gehen weiter).

### 2.2 Gerätecookie

*Überholt durch das Review Ottos vom 19.12.2026 (§9b).* Es gibt kein Gerätecookie.

- Name `__Host-earthx-keys`, Attribute `Secure; HttpOnly; SameSite=Strict; Path=/`, ohne `Domain` (`adr/0034` §5.2),
  gesetzt über `sessions.set_cookie` wie das Sitzungs-Cookie.
- Inhalt: **nur der Schlüsselteil**, 256 Bit Zufall, base64url (43 Zeichen). Eine eigene Kennung des Geräts braucht es
  nicht: Ob ein Key „hier“ nutzbar ist, zeigt das Entschlüsseln (GCM-Tag). So steht in der Datenbank nichts, was ein
  Gerät wiedererkennt [A].
- **Gesetzt** erst beim ersten erfolgreichen `PUT` in diesem Browser, wenn kein plausibles Cookie da ist; nie beim
  Besuch, nie beim Anmelden (Datenminimierung, `adr/0034` §5.2). Ein vorhandenes Cookie wird weiterbenutzt, auch für ein
  zweites Konto im selben Browser; die Bindung an das Konto trägt der Kontext des HKDF (§2.3).
- **Lebensdauer** `Max-Age` 30 Tage wie die Frist; jedes `PUT` setzt es neu, ab M5-47 auch der Gebrauch (höchstens
  einmal am Tag).
- **Gelöscht** mit `DELETE /account` (`adr/0043` §7.3). Beim Abmelden: F2. Bei „Remove key“ nicht, weil es Keys anderer
  Anbieter oder Konten in diesem Browser tragen kann.

### 2.3 Ableitung und Verschlüsselung

*Überholt durch das Review Ottos vom 19.12.2026 (§9b).* `ikm` ist nur der Instanzschlüssel der Fassung, der Kontext `earthx/user-key/2`; Salz, Bindung und AAD wie unten.

```
ikm      = Instanzschlüssel[Fassung] (32 Byte) ‖ Schlüsselteil aus dem Cookie (32 Byte)
info     = "earthx/user-key/1" ‖ 0x00 ‖ account_id ‖ 0x00 ‖ provider ‖ 0x00 ‖ kind ‖ 0x00 ‖ Fassung
Datenschl. = HKDF-SHA256(ikm, salt = salt der Zeile, info, Länge 32)
sealed   = AES-256-GCM(Datenschl., nonce, Klartext = JSON der Felder, AAD = info)
```

- Bibliothek `cryptography` (`AESGCM`, `HKDF`), nichts Eigenes [A, `adr/0034` §4.2].
- Salz und Nonce neu bei jedem Schreiben; damit ist jeder Datenschlüssel einmalig und eine Wiederholung der Nonce
  unter demselben Schlüssel ausgeschlossen [A].
- Die AAD bindet das Chiffrat an Konto, Anbieter, Art und Fassung: Eine kopierte Zeile gilt unter keinem anderen Konto
  oder Anbieter (`adr/0034` §5.2).
- Der Klartext lebt nur im Speicher des Aufrufs, in einem Typ `Secret` in `identity` (`__repr__`/`__str__` maskiert,
  nicht picklebar, kein JSON; Muster `SecretStr`, `adr/0034` §4.4). M5-45 hält keinen Cache entschlüsselter Keys; den
  60-s-Cache bringt M5-47, wenn Kacheln ihn brauchen (`adr/0034` §5.3).

### 2.4 Ablauf und Status

- „Expires on“ ist freiwillig (`adr/0034` §6.1). Ein Datum in der Vergangenheit lehnt `PUT` ab (`422`).
- `GET /keys` meldet `expired`, sobald `expires_at` vorbei ist, gleich was in `status` steht. `invalid` setzt erst
  M5-46 (Ablehnung bei der Prüfung) bzw. M5-47 (`401`/`403` der Quelle).
- Status nach außen: `none` (keine Zeile), `unchecked`, `valid`, `invalid`, `expired`; dazu `here` (im Browser
  nutzbar, F1).

### 2.5 Frist und Aufräumen

*Überholt durch das Review Ottos vom 19.12.2026 (§9b).* Keine Frist ohne Nutzung: die Runde löscht nur Keys nach `expires_at` und Fassungen, die die Datei nicht mehr
führt; zuerst verschlüsselt sie Zeilen älterer Fassungen neu (§3.2).

- In der 5-Minuten-Runde von `account_sweep.py` unter ihrem Advisory Lock (wie M5-35 B2): Zeilen mit
  `last_used_at < now() - 30 days` oder `expires_at <= now()` löschen, `key_attempt` älter als eine Stunde löschen. Das
  Log nennt nur Zahlen (`keys_expired`, `keys_unused`).
- Die tägliche Runde liest nichts von Keys. Löschen durch die Frist schreibt kein Audit (nur das Konto und der Nutzer
  sind Ereignisse, `adr/0043` §7.1); die Zahl steht im Log.

### 2.6 Audit

| Ereignis | wann | Felder |
|---|---|---|
| `key_stored` | `PUT` gespeichert (auch Ersetzen) | Zeit, Konto, Anbieter |
| `key_removed` | `DELETE /keys/{provider}` mit Zeile | Zeit, Konto, Anbieter |
| `key_rejected` | Prüfung sagt „ungültig“ (ab M5-46) | Zeit, Konto, Anbieter |

Nie Inhalt, Teil, Länge oder Hash des Keys, keine IP, keine E-Mail (`adr/0043` §7.1). Frist 90 Tage wie das übrige
Audit; beim Löschen des Kontos wie dort.

### 2.7 Löschen des Kontos, Abmelden, „Export my data“

*Überholt durch das Review Ottos vom 19.12.2026 (§9b).* Ohne Gerätecookie löscht `DELETE /account` nur die Zeilen; Abmelden lässt den Key am Konto, nach dem Anmelden in
jedem Browser nutzbar; ein Key aus einer Sicherung ist mit S29 lesbar (`adr/0034` T13).

| Fall | was passiert |
|---|---|
| `DELETE /account` | Schritt 1 (`start_deletion`) löscht alle Zeilen in `user_key` und `key_attempt` des Kontos in derselben Transaktion wie die Sitzungen; die Antwort löscht neben dem Sitzungs-Cookie auch `__Host-earthx-keys` (`adr/0043` §7.3). `ON DELETE CASCADE` fängt den Rest |
| Abmelden | die Zeilen bleiben (`adr/0043` §7.2 V1: ohne Sitzung des Eigentümers nicht nutzbar); das Gerätecookie nach F2 |
| „Export my data“ | Abschnitt `keys`: je Zeile `provider`, `kind`, `status`, `stored`, `checked`, `expires_on`, `last_used`; nie Chiffrat, Nonce, Salz, Fassung oder ein Teil des Keys (`adr/0043` §7.3) |
| Löschliste nach einem Restore | nichts Neues: Die Zeilen hängen am Konto; ein zurückgeholtes Konto löscht die Runde wieder, mit ihm seine Keys. Ein Key aus einer Sicherung ist ohne Cookie nutzlos (M6-14 §1 Punkt 1, D3) |

### 2.8 Mehrere Instanzen

Jede Instanz liest die Zeile aus Postgres und entschlüsselt mit Cookie und Instanzschlüssel; kein Zustand im Prozess
außer dem Instanzschlüssel aus der Datei (`adr/0034` §5.3). Die Grenzen zählen in Postgres (§5).

### 2.9 Module und Abhängigkeiten

- `earthx.identity.user_keys` (neu): `Secret`, Laden der Datei, Ableitung, Verschlüsseln, Entschlüsseln, Rotation.
  `earthx.identity.store`: SQL der beiden Tabellen. `earthx.identity.accounts`: Löschen und Export um Keys erweitert.
- `earthx.api.keys_route` (neu): Routen; `api` liest den Anbieter aus `catalog.providers` und reicht Felder und
  Prüfweg an `identity` weiter (`identity` importiert weiter nichts der Plattform).
- **Keine neue Importkante.** `api → identity` und `api → catalog` gibt es; `.importlinter` bleibt unverändert.
- `cryptography` als direkte Abhängigkeit in `backend/requirements.txt` (heute nur über `pyjwt[crypto]`), dieselbe
  Fassung im Lock, Eintrag in `backend/THIRD_PARTY_NOTICES.md`, falls die Datei direkte Abhängigkeiten führt.

---

## 3. Instanzschlüssel (S29)

### 3.1 Datei und Form (F3)

- Datei `$EARTHX_SECRETS_DIR/identity/user_keys`, Modus 0600 wie alle (`adr/0042` §6.3, `adr/0043` I6 = 1), gelesen von
  `api` über `EARTHX_USER_KEYS_FILE=/run/secrets/identity/user_keys`.
- Inhalt: eine bis drei Zeilen `<fassung> <64 Zeichen 0-9a-f>`, Fassung 1–9999, jede höchstens einmal, kein Schlüssel
  doppelt. **Die höchste Fassung verschlüsselt**, alle entschlüsseln. Leer = Keys aus.
- Erzeugen: `printf '1 %s\n' "$(openssl rand -hex 32)"` über die verdeckte Eingabe nach `docs/betrieb.md` §9.2. Im
  Notfallpaket (§9.4) wie S23 (`adr/0043` I6 = 1). Nie in der Datenbank, nie im Repo, nie mit Vorgabewert (`adr/0034` T12).
- **Verlust** heißt: Alle hinterlegten Keys sind unbrauchbar; die Nutzer geben sie neu ein. Das ist der Preis der
  Trennung von Datenbank und Schlüssel und im Handbuch genannt [A].

### 3.2 Rotation

*Überholt durch das Review Ottos vom 19.12.2026 (§9b).* Ohne Gerätehälfte verschlüsselt die Aufräumrunde alle Zeilen älterer Fassungen in Stapeln zu 200 neu
(`Keys.reseal`, unter dem Advisory Lock der Konten); danach darf die alte Zeile aus der Datei. Die 30 Tage entfallen,
ebenso das Neuverschlüsseln bei `GET /keys`. Schritte: `docs/betrieb.md` §9.3, Zeile S29.

Ein Chiffrat lässt sich ohne den Schlüsselteil im Cookie nicht neu verschlüsseln; der Server hat ihn nur während
einer Anfrage des Nutzers. Darum:

1. Neue Zeile mit der nächsten Fassung in die Datei, `check-secrets.sh`, `api` neu starten.
2. Jedes Entschlüsseln mit einer älteren Fassung (ab M5-47 bei jedem Gebrauch; in M5-45 bei `GET /keys` mit Cookie)
   verschlüsselt die Zeile unter der neuesten Fassung neu, mit neuem Salz und neuer Nonce.
3. Nach 30 Tagen sind alle Zeilen der alten Fassung neu verschlüsselt oder durch die Frist gelöscht. Dann die alte
   Zeile aus der Datei; `api` meldet beim Start, wie viele Zeilen noch eine Fassung brauchen, die die Datei nicht mehr
   führt, und das Aufräumen löscht sie (unbrauchbar).
4. Bei Verdacht auf Abfluss: neue Fassung **und** alte Zeile sofort entfernen; alle Keys sind dann weg (wie Verlust).

Takt: jährlich (`adr/0043` §7.2, `adr/0042` §6.3); Schritte in `docs/betrieb.md` §9.3 als Zeile S29.

### 3.3 Ohne Datei, leer, kaputt

| Zustand | Verhalten |
|---|---|
| `EARTHX_ACCESS` nicht `accounts` | `/keys` `404` wie `/account`; die Datei wird nicht gelesen |
| `accounts`, `EARTHX_USER_KEYS_FILE` nicht gesetzt oder Datei leer | Keys aus: `/keys` `404`, `GET /account` meldet `"keys": false`; `api` startet; das Formular bleibt gesperrt („Keys can't be stored here“, §6.4) |
| Datei gesetzt, aber unlesbar oder falsche Form | `ConfigError` beim Start mit dem Namen der Variablen, nie Pfad oder Wert; `api` startet nicht (wie S21/S22) |
| Zeilen in der Datenbank mit einer Fassung, die die Datei nicht führt | `api` startet; diese Keys gelten als nicht hier nutzbar, das Aufräumen löscht sie |

### 3.4 Dateien des Betriebs

| Datei | Änderung |
|---|---|
| `deploy/check-secrets.sh` | `identity/user_keys` in `SECRET_FILES` und `EMPTY_ALLOWED`; Prüfung der Form (Zeilen, Fassungen, Hex, keine Doppelten), Meldung ohne Wert; `ok`/`empty, off` |
| `compose.prod.yaml` | Secret `identity-user-keys` aus `${EARTHX_SECRETS_DIR:?…}/identity/user_keys`, gemountet nur in `api`, `EARTHX_USER_KEYS_FILE` gesetzt. `tiler` und `worker` bekommen es erst mit M5-47 bzw. M5-48 |
| `docker-compose.yml` | `EARTHX_USER_KEYS_FILE: ${EARTHX_USER_KEYS_FILE:-}` an `api`, leer = aus; lokal ist die Stufe `locked`, ein erzeugter Schlüssel brächte nichts. Die Gesamtprobe bringt ihren eigenen (§8) |
| `.env.prod.example` | keine neue Variable; ein Satz im Kommentar zu `EARTHX_ACCESS`: Keys brauchen zusätzlich S29 |
| `.github/workflows/ci.yml` | **nur mit Freigabe (F4):** `identity/user_keys` in die Liste der Platzhalter im Schritt „Production overlay resolves“ |
| `backend/tests/test_release_workflow.py` | keine Änderung nötig: `h4_problems` liest die Dateien aus `compose.prod.yaml` und verlangt den Platzhalter; ohne F4 = 1 schlägt der Test fehl (§9, F4) |
| `backend/tests/test_deploy_check_secrets.py`, `backend/tests/compose/test_compose_prod.py` | Form von S29, Mount nur in `api` |
| `docs/betrieb.md` | S29 in §9.1, Anlegen in §9.2, Rotation in §9.3, Notfallpaket in §9.4, Verlust in §9.5 |
| `docs/go-live.md` | Schritt in P8 (Stufe `accounts`): S29 erzeugen, bevor ein Key gespeichert wird |

---

## 4. Routen

### 4.1 Überblick

Alle unter `/keys`, Routenklasse wie `_AccountRoute`: `404` ohne Konten oder ohne Keys, Problem-Dokumente,
`Cache-Control: no-store` auf jeder Antwort. Ohne Sitzung `401` mit `WWW-Authenticate: Session`. Proxy: `/keys` und
`/keys/*` in `@api` (hinter der Basic Auth wie `/account` bis M6-12 Teil B); Dev-Server: `/keys` in `vite.config.ts`.

| Route | Body | Antwort |
|---|---|---|
| `PUT /keys/{provider}` | JSON mit den Feldern des Anbieters, z. B. `access_key_id`, `secret_access_key`, `expires_on` | `200` `{"provider","status","here":true,"expires_on","checked_at"}`, `Set-Cookie` des Geräts bei Bedarf |
| `GET /keys` | — | `200` `{"keys":[…]}`: je Anbieter aus `providers.yaml` `provider`, `title`, `status`, `here`, `expires_on`, `checked_at`, `stored` |
| `DELETE /keys/{provider}` | leer, aber `Content-Type: application/json` | `204`, auch ohne Zeile |

### 4.2 Eingabe

- **CSRF:** `SameSite=Strict` beider Cookies und Pflicht `Content-Type: application/json` bei `PUT` und `DELETE`
  (`415` sonst), wie `/account` (`adr/0034` §5.2).
- **Größe:** `Content-Length` über 2 KiB → `413` ohne Lesen; ohne Länge wird höchstens 2 KiB + 1 Byte gelesen, dann
  `413`. Für `s3` reicht 1 KiB bei Weitem; der Rest ist Reserve für spätere Arten (M6-28 §7).
- **Form:** Der Body wird von Hand geparst, nie als Pydantic-Modell (§1, Zeile FastAPI). Genau die Felder aus `fields`
  des Anbieters, Pflichtfelder der Art (`KeyProvider`), nur Zeichenketten. Für `s3`: Key-ID `[A-Za-z0-9]{16,128}`,
  Secret 16–256 sichtbare ASCII-Zeichen ohne Leerzeichen, `expires_on` als `YYYY-MM-DD`, nicht vor heute (UTC).
- **Fehlertexte** nennen höchstens den Namen eines Felds, nie einen Wert, eine Länge oder ein Zeichen:
  `422` „access_key_id: not the form of a key ID“, „expires_on: the key has expired“, „unknown field“ (ohne Namen, weil
  der Name vom Nutzer kommt); `404` „no such provider“ für einen Anbieter, den `providers.yaml` nicht kennt.

### 4.3 Prüfung bis M5-46 (F5)

- `api` ruft vor dem Speichern eine **Schnittstelle des Prüfwegs** auf: ein Protokoll `KeyCheck` in `identity`
  (`async check(provider_id, kind, values: Mapping[str, Secret]) -> CheckOutcome` mit `valid`, `invalid`, `unavailable`).
  `api` setzt bis M5-46 **keinen** Prüfer ein: Ohne Prüfer wird mit `unchecked` gespeichert.
- M5-46 baut den Prüfer für `s3_head` in `api` (über `access`/`readers` zu `gateway`, `adr/0034` §5.4) und setzt ihn
  ein: `valid` → speichern mit `checked_at`; `invalid` → nicht speichern, `422` „Key rejected by <provider>“ und Audit
  `key_rejected`; `unavailable` → nicht speichern, `503`. Die Grenzen aus §5 zählen schon heute jede Eingabe, damit
  M5-46 nur den Prüfer einsetzt.
- In M5-45 verwendet nichts den Key: kein Lesen, kein Prüfen, keine Übergabe an `gateway`, kein Hash.
- „Bei jedem Öffnen der Seite, höchstens alle 6 h“ (`adr/0034` §6.3) gehört zu M5-46: `GET /keys` prüft dann neu,
  wenn `checked_at` älter ist.

---

## 5. Grenzen gegen das Prüforakel (F6)

- **Je Konto:** höchstens 5 `PUT` je Stunde, gezählt in `identity.key_attempt` vor jeder Prüfung, auch für abgelehnte
  Formen (`adr/0034` §6.3, T6). Darüber `429` „Too many tries; try again later“ mit `Retry-After`.
- **Über alle Konten:** höchstens 60 `PUT` je Stunde zusammen (Vorschlag); schützt den Anbieter und das Kontingent der
  Plattform-IP vor vielen Konten (T10) [A]. Darüber `429` wie oben.
- **Je IP:** `api` kennt keine IP und soll keine kennen (M6-14, `adr/0043` §7.1). Die Grenze je IP gehört an den Proxy
  als eigene Gruppe von `caddy-ratelimit` in M6-12 Teil B (Vorschlag 10 je Stunde für `PUT /keys/*`). Bis dahin liegt
  `/keys` hinter der Basic Auth, und nur Konten aus `EARTHX_ACCOUNTS` kommen an (Stufe 2).
- **Gleiche Antwort** für jeden Grund, aus dem M5-46 einen Key ablehnt; in M5-45 gibt es keine Ablehnung durch eine
  Prüfung, nur Formfehler.
- Ab M5-46 zusätzlich: höchstens eine Prüfung je Zeile und 10 min (`adr/0034` §6.3), ohne Hash des Keys: gezählt an der
  Zeile, nicht am Wert.

---

## 6. Frontend

### 6.1 Formular „Unlock“

- Nur angemeldet und nur, wenn `GET /keys` antwortet (`adr/0043` §10). Abgemeldet bleibt „Sign in to store a key“; mit
  Konten, aber ohne Keys (S29 leer) „Keys can't be stored here“; „Storing keys comes later“ entfällt.
- Felder nach `provider.fields` wie heute, jetzt bedienbar; Secret als `type="password"`, `autocomplete="off"`,
  `spellCheck=false`; „Expires on“ mit dem eigenen Kalender, frühestens heute.
- „Unlock“ schickt `PUT /keys/{provider}` mit `credentials: 'same-origin'`, Body JSON; danach werden alle Felder
  geleert, auch nach einem Fehler. Die Werte stehen nur im Zustand der Komponente, nie im Store, in `localStorage`,
  `sessionStorage`, URL oder Konsole.
- Ist ein Key hinterlegt: eine Zeile mit dem Status über den Feldern, „Unlock“ ersetzt ihn, dazu „Remove key“ mit
  Rückfrage im Muster „Remove this layer?“: „Remove the key for <provider>?“, Text „Its datasets stay locked until you
  enter a key again.“, „Cancel“ (Fokus) und „Remove key“.
- Ein Key schaltet alle Datensätze des Anbieters: Schlösser und Formulare desselben Anbieters wechseln gemeinsam (aus
  dem Store, §6.3).

### 6.2 Status am Schloss

| Status | Symbol | Tooltip / Zeile im Formular |
|---|---|---|
| `none` | `lock` | „Needs a key from <provider>“ |
| `unchecked` | `lock` | „Key stored, not checked yet“ |
| `valid` | `lock-open` | „Key for <provider> is valid“ |
| `invalid` | `lock`, Warnfarbe | „Key rejected – click to renew“ |
| `expired` | `lock`, Warnfarbe | „Key expired – click to renew“ |
| `here: false` (F1) | `lock` | „Key stored in another browser – enter it here to use it“ |

`unchecked` bleibt bewusst zu: Bis M5-47 öffnet ein Key nichts, ein offenes Schloss wäre falsch (Prinzip 9). „Expires
on“ steht in der Zeile als „Expires 31 Mar 2027“ (`formatMoment`). Symbol `lock-open` kommt neu in `components/icons.ts` (`LockOpenIcon`)
und in Leitfaden §3.

### 6.3 Store und Abläufe

- `accountStore` bekommt `keys: Record<provider, KeyStatus>`, gefüllt mit `GET /keys` nach dem Anmelden, beim Öffnen
  des Data catalogue oder des Panels „Account“ und nach `PUT`/`DELETE`; leer beim Abmelden. Eine `401` nimmt den Weg
  aus M6-18 §2.1.
- Meldungen: nach `PUT` „Key stored. It is not checked yet.“ (bis M5-46); `422` die Feldbeschriftung aus
  `KEY_FIELD_LABELS` mit „doesn't look like a key from <provider>“ bzw. „This key has expired“; `429` „Too many tries.
  Try again in <n> min.“; sonst „The key could not be stored. Try again later.“ Alle im Formular, nicht in der
  Statusleiste.

### 6.4 Panel „Account“

Neuer Abschnitt „Keys“ zwischen „Usage“ und „Your data“, nur wenn mindestens ein Key hinterlegt ist: je Anbieter eine
Zeile mit Titel, Status (Wortlaut §6.2, kurz) und dem Mülleimer „Remove key“ mit derselben Rückfrage. Kein Feld zum
Eingeben dort: Eingabe nur beim Datensatz (`adr/0034` §8.3, F8 = 1). Ohne Key kein Abschnitt (Leitfaden: kein Zusatztext).

### 6.5 Leitfaden

§2 „Unlock“ (Speichern, Status, Rückfrage, „Keys can't be stored here“, Wegfall von „Storing keys comes later“),
„Account“ (Abschnitt „Keys“), neuer Begriff „Remove key“; §3 `lock-open`; §4 Sperrgründe; §10 Prüfungen.

---

## 7. Fangwert-Test

Fangwerte nur im Testcode, erkennbar unecht: Key-ID `AKIAEARTHXFANGWERT01`, Secret
`fangwert-secret-0000-earthx-0000-0000` (S3-Form), zweites Paar für „zwei Konten mischen sich nie“.

| Weg | geprüft |
|---|---|
| `PUT` gültig, ersetzt, zu groß, falsche Form je Feld, unbekanntes Feld, falscher `Content-Type`, ohne Sitzung, über der Grenze | Antwortkörper und Kopfzeilen |
| Fehler mitten im Speichern (Datenbank wirft, `monkeypatch`) | Antwort `500`, Log mit Traceback |
| `GET /keys` mit und ohne Cookie, nach Rotation; `DELETE`; `GET /account`, `GET /account/export`; `DELETE /account` | Antworten, `Set-Cookie` (nur der Schlüsselteil) |
| Aufräumrunde | Log der Runde |
| alles | **Logs** aller Logger auf `DEBUG` über `JsonFormatter` (Muster `test_account_log_canaries.py`); **Datenbank**: jede Text-, `bytea`- und `jsonb`-Spalte jeder Tabelle aller Schemata (auch `public` mit Jobs, Rezepten und Provenienz) |

Gesucht wird nach dem Wert selbst und nach SHA-256 (roh und hex), Base64, base64url, Hex und URL-Kodierung des Werts;
`sealed` darf ihn naturgemäß nicht im Klartext tragen. Die Hilfsfunktion `assert_no_canary` liegt in einem
neuen Modul `backend/tests/canaries.py` und ist für M5-46 bis M5-48 gedacht (`recipe.json`, `provenance.json`, GDAL-Meldungen).

**Frontend:** Nach „Unlock“, nach einem Fehler und nach „Remove key“ steht der Fangwert nicht in `localStorage`,
`sessionStorage`, im Store, in einer URL eines Aufrufs und nicht im DOM; der Aufruf ist genau `PUT /keys/<provider>` mit
dem Wert nur im Body.

---

## 8. Lokale Prüfung mit der Gesamtprobe

### 8.1 Overlay

`deploy/probe/compose.keys.yaml` nach `docs/lokale-pruefung.md` „Gesamtprobe“ (Ausnahme F7, Otto 18.12.2026):

- an `api`: `EARTHX_USER_KEYS_FILE`, Secret aus einem Volume des Projekts, das ein Einmal-Dienst `keys-secret` (Image
  der Probe, `network_mode: none`) mit einer Wegwerf-Zeile `1 <64 hex>` füllt; `api` wartet auf ihn
  (`service_completed_successfully`). Kein neuer Wert in `stack-probe.ps1`.
- an `api` und `catalog-load`: der synthetische Anbieter nach F7.
- Kein Dienst erreicht eine Quelle; der Prüfweg zu CDSE bleibt draußen (in M5-45 gibt es ohnehin keinen).

### 8.2 Synthetischer Anbieter (F7)

Ohne einen Eintrag mit `W3` gibt es kein Schloss und kein Formular. `providers.yaml` bleibt bis M5-47 leer (M5-44 R4).
Vorschlag: Ein Vorbereitungsschritt der Probe (`deploy/probe/keys/prepare.py`, im Image der Probe ohne Netz) schreibt
eine Kopie von `/app/catalog` nach `$out\probe\catalog-keys\` mit einem Anbieter `probe` (Titel „Probe Space Agency“,
`credential: s3`, Key-Host `data.probe.invalid`), der passenden Zeile in `hosts.yaml` und einem Eintrag
`probe-keyed` mit `W3`. Das Overlay mountet die Kopie über `/app/catalog` von `api` und `catalog-load`. Dafür bekommt
`stack-probe.ps1` einen allgemeinen Haken: Hat ein Overlay `deploy/probe/<name>/prepare.py`, läuft es nach dem Bau mit
`docker run --rm --network none` im Image `earthx-stack-probe-search:local`, Ausgabe nur unter `$out\probe\`. Das bleibt
in den Grenzen der Ausnahme (Projekt, Images, `$out`).

### 8.3 Blöcke (Entwurf, Marker und PR-Nummer mit PR 2)

- **`m5-45-start`:** Kopf mit der Ausnahme (F7, 18.12.2026, Projekt, Images, `probe-ca` nur gelesen), dann
  `& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys`. Das Skript prüft zusätzlich: `GET /keys`
  abgemeldet `401`, mit dem Prüfkonto `200` und Anbieter `probe` mit `none`; `PUT` mit `text/plain` `415`; Body über
  2 KiB `413`.
- **`m5-45-end`:** `& .\scripts\stack-probe.ps1 -Action end -Out $out -Overlay keys`. Vor dem Abbau sucht das Skript in
  den Logs von `api`, `auth` und `proxy` und in einem Auszug aller Spalten der Datenbank der Probe nach den Fangwerten
  der Browser-Schritte (Datei `deploy/probe/keys/canaries.txt`, Haken wie `prepare.py`) samt SHA-256 und Base64; es
  gibt nur Zahlen aus.

### 8.4 Browser-Schritte (nach `m5-45-start`)

Fangwerte zum Eintippen: Key-ID `AKIAPROBEFANGWERT001`, Secret `probe-fangwert-secret-0000-0000`.

| # | Otto tut | erwartet |
|---|---|---|
| K1 | Seite öffnen (Basic Auth `probe`/`probe`), abgemeldet, Data catalogue, Zeile „Probe keyed dataset“ | Schloss, „Unlock“; Formular gesperrt mit „Sign in to store a key“ |
| K2 | anmelden bzw. registrieren wie D2 (M6-35 §10.2), „Unlock“ | Felder bedienbar, Link „Create a key at Probe Space Agency“ |
| K3 | Fangwerte, „Expires on“ in drei Monaten, „Unlock“ | „Key stored. It is not checked yet.“; Felder leer; Schloss mit „Key stored, not checked yet“ |
| K4 | F12 → Application: Cookies, Local Storage, Session Storage; Network: der Aufruf von K3 | Cookie `__Host-earthx-keys` mit `HttpOnly`, `Secure`, `SameSite=Strict`; Fangwert nirgends gespeichert; `PUT /keys/probe`, Wert nur im Body, Antwort nur Status |
| K5 | Seite neu laden; Panel „Account“ | Status bleibt; Abschnitt „Keys“ mit „Probe Space Agency“ und „Not checked yet“ |
| K6 | „Expires on“ gestern bzw. Secret mit Leerzeichen | „This key has expired“ bzw. Hinweis am Feld „Secret access key“, ohne Wert |
| K7 | sechs Eingaben in einer Stunde (K3 und K6 zählen mit) | ab der sechsten „Too many tries. Try again in … min.“ |
| K8 | zweites Browserprofil, dasselbe Konto | nach F1, Option 1: „Key stored in another browser – enter it here to use it“ |
| K9 | „Sign out“, dann „Sign in“ | abgemeldet Formular gesperrt; danach nach F2 |
| K10 | „Export my data“ | `account.json` mit Abschnitt `keys` nur mit Status und Zeiten |
| K11 | „Remove key“ (Rückfrage), dann neu speichern, dann „Delete account“ | Schloss zu, Abschnitt „Keys“ weg; nach dem Löschen kein `__Host-earthx-keys` mehr |

Danach `m5-45-end`: erwartet 0 Treffer für alle Fangwerte, 0 Zeilen in `identity.user_key`.

---

## 9. Fragen an Otto

**F1 — Key in einem zweiten Browser desselben Kontos?** Eine Zeile je (Konto, Anbieter) nach M6-28 §7; der andere
Browser kann sie nicht entschlüsseln (V1).
1. Status bleibt sichtbar mit dem Hinweis „Key stored in another browser – enter it here to use it“; eine Eingabe
   dort ersetzt den Key, der erste Browser sieht dann denselben Hinweis **(Empfehlung)**
2. Im zweiten Browser wie `none`; eine Eingabe ersetzt still
3. Eine Zeile je (Konto, Anbieter, Browser), mehrere Browser zugleich (braucht eine Kennung des Geräts in der Datenbank)

**F2 — Gerätecookie beim Abmelden?**
1. Bleibt; nach erneuter Anmeldung im selben Browser ist der Key wieder nutzbar. Die Zeile ohne Sitzung des Eigentümers
   ist nutzlos (`adr/0043` §7.2) **(Empfehlung)**
2. Wird gelöscht; nach jeder Anmeldung den Key neu eingeben (sicherer an geteilten Rechnern, die Zeile verfällt nach
   30 Tagen)

**F3 — Instanzschlüssel S29?**
1. Eine Datei `identity/user_keys` mit ein bis drei Zeilen `<fassung> <hex>`, die höchste verschlüsselt; Rotation beim
   Gebrauch, nach 30 Tagen alte Zeile entfernen (§3.2); leer = Keys aus, kaputt = `api` startet nicht **(Empfehlung)**
2. Eine Datei mit einem Schlüssel, Fassung in einer Variablen `EARTHX_USER_KEYS_VERSION`; Rotation heißt alle Keys
   verwerfen
3. Wie 1, aber ohne Datei startet `api` mit `EARTHX_ACCESS=accounts` gar nicht

**F4 — Platzhalter in `.github/workflows/ci.yml`?** `test_release_workflow.py` verlangt für jede Datei aus
`compose.prod.yaml` einen Platzhalter im Schritt „Production overlay resolves (compose config)“.
1. Freigabe für genau diese Änderung: `identity/user_keys` in die Liste der Platzhalter-Dateien, sonst nichts an
   `.github/` **(Empfehlung)**
2. Keine Freigabe; S29 kommt erst mit einer späteren Aufgabe in `compose.prod.yaml`, bis dahin keine Keys am Server

**F5 — Speichern ohne Prüfung bis M5-46?** `adr/0034` §6.3 speichert nur nach bestandener Prüfung; der Prüfweg kommt
mit M5-46.
1. Speichern mit Status `unchecked`, Schnittstelle `KeyCheck` ohne Prüfer; M5-46 setzt den Prüfer ein und prüft dann
   auch vorhandene Zeilen beim nächsten `GET /keys`. Bis M5-47 öffnet ein Key nichts **(Empfehlung)**
2. Routen und Formular bauen, aber `PUT` antwortet bis M5-46 `503` „Keys can't be checked yet“; gespeichert wird erst
   mit Prüfung
3. M5-45 erst nach M5-46 bauen

**F6 — Grenzen gegen das Prüforakel?**
1. Je Konto 5 je Stunde und 60 je Stunde über alle Konten in `api` (Postgres); je IP am Proxy als eigene Gruppe in
   M6-12 Teil B; bis dahin schützt die Basic Auth vor `/keys` **(Empfehlung)**
2. Wie 1, dazu je IP in `api` über `X-Forwarded-For` (IP nur im Speicher, eine Stunde)
3. Nur je Konto

**F7 — Synthetischer Anbieter für die Gesamtprobe?**
1. Anbieter `probe` und Eintrag `probe-keyed` mit `W3` nur in der Probe, über `deploy/probe/keys/prepare.py` und einen
   allgemeinen Haken in `stack-probe.ps1` (§8.2); Browser-Schritte K1–K11 mit PR 2 **(Empfehlung)**
2. Keine Browser-Schritte in M5-45; die Routen prüft der Startblock mit `curl`, das Formular nur der Browser-Check im
   Repo (`page.route`); Browser-Schritte mit dem ersten CDSE-Eintrag in M5-47
3. Anbieter und Eintrag als Fixture im Image (nur mit `EARTHX_PROFILE=local`)

**F8 — Schnitt und Branches?**
1. PR 1 Backend auf diesem Branch, im selben Draft-PR wie der Plan (wie M6-18); PR 2 Frontend mit Overlay, Blöcken und
   Browser-Schritten auf einem zweiten `claude/`-Branch, abgezweigt von PR 1 **(Empfehlung)**
2. Plan-PR allein; PR 1 und PR 2 je auf einem eigenen neuen `claude/`-Branch

---

## 9a. Antworten (Otto, 19.12.2026)

**F1–F8 = 1** (Empfehlung).

- **F4 = 1, eng:** Freigabe nur für PR 1 und nur dafür, den einen Pfad `identity/user_keys` in der Liste der Platzhalter
  im Schritt „Production overlay resolves“ von `.github/workflows/ci.yml` zu ergänzen. Sonst nichts unter `.github/`.
- **Auflage zu F6:** Die Grenze je IP für `PUT /keys/*` am Proxy hängt an M6-12 Teil B und damit am Anwalt. Sie steht
  zusätzlich als eigener Schritt vor Stufe 3 in `docs/go-live.md` (P9.10a, mit Verweis auf diesen Plan), damit sie nicht
  an Teil B allein hängt. Bis dahin reichen die Grenzen je Konto und über alle Konten in `api`, weil in Stufe 2 nur
  freigeschaltete Konten Keys speichern.

---

## 9b. Review Ottos zu PR 2 (19.12.2026): Keys am Konto

**Entscheidung Otto:** Keys hängen am Konto, nicht am Browser. Damit sind **F1 und F2 überholt** (es gibt kein
Gerätecookie mehr, also keinen „anderen Browser“ und nichts, was beim Abmelden bleibt oder geht).

1. **Kein Gerätecookie.** Der Datenschlüssel entsteht mit HKDF-SHA256 nur aus dem Instanzschlüssel S29, mit Salz und der
   Bindung an Konto, Anbieter, Art und Fassung wie bisher (Kontext neu `earthx/user-key/2`). `__Host-earthx-keys`
   entfällt überall: Routen, Löschen des Kontos, Frontend, Probe, Fangwert-Test. Jeder Browser des Kontos sieht
   denselben Key; das Feld `here` und der Hinweis „Key stored in another browser“ entfallen. `GET /keys` öffnet keinen
   Key mehr.
2. **Keine Frist ohne Nutzung.** Ein Key bleibt, bis `expires_at` überschritten ist, bis der Nutzer ihn entfernt oder
   bis das Konto gelöscht wird; ohne Ablaufdatum unbegrenzt. **Für M5-46:** Meldet die Prüfung einen Key als ungültig,
   wird er gelöscht (`adr/0034` §6.3, Nachtrag); hier nicht gebaut.
3. **Rotation von S29:** Die Aufräumrunde verschlüsselt alle Zeilen älterer Fassungen in Stapeln neu; danach darf die
   alte Zeile aus der Datei. Die 30 Tage Wartezeit in `docs/betrieb.md` §9.3 entfallen. Eine Zeile, die die alte Fassung
   nicht öffnet, bleibt und wird gezählt (`keys_unopened`), bis ihre Fassung die Datei verlässt (`keys_retired`).
4. **Schema:** unverändert, keine Migration 060. `last_used_at` und sein Index bleiben ungenutzt für Fristen (bis M5-47
   der Zeitpunkt des Speicherns, Export `last_used`). Die Spalte zu entfernen wäre nicht additiv (das Image von PR 1
   liest sie, `adr/0042` §6.2); der Index allein stört nicht.
5. **Doku:** Nachträge in `adr/0034` (§5.2, §5.3, §5.4, §6.3, T13, Datenschutz), `adr/0043` (§7.2, §7.3, I6, I7, §13d),
   `docs/plans/m6/m6-14-datenschutz.md` (K3, F1, F2, F7), `docs/betrieb.md` (S29 in §9.1, §9.3, §9.5), Leitfaden, Log.
6. **Prüfung:** K1–K11 und die Blöcke in §13.3 angepasst; K8: das zweite Fenster zeigt denselben Status.
7. **Nachtrag Otto (19.12.2026, zweites Review):** Einstufung in `m6-14-datenschutz.md` bleibt: F1 „gering“, F2
   „mittel“ (der Server wird nicht leichter übernommen, nur der Schaden ist größer; Keys begrenzt und widerrufbar, T9).
   Maßnahme in `docs/betrieb.md` §9.5, Zeile S29: bei Verdacht auf S29 und Datenbank zusammen alle Nutzer mit Key per
   Mail zum Widerruf auffordern und Art. 33/34 DSGVO prüfen. Ob der Worker-Container S29 halten darf, entscheidet der
   Plan von M5-48 (`adr/0034` §5.4).

---

## 10. Schnitt und Umfang

| PR | Inhalt | Richtwert [A] |
|---|---|---|
| **PR 1 Backend** | erster Commit: Nachtrag `adr/0034` §6.2 (CLMS und AWS vorerst nicht, Verweis auf M6-28; K7 = 1); Migration 059 und Rückweg; `identity.user_keys`, `store`, Löschen, Export, Audit, Aufräumen; `api/keys_route.py`, `GET /account` mit `keys`; Config S29; `check-secrets.sh`, `compose.prod.yaml`, `docker-compose.yml`, Caddyfile (`/keys`), `.env.prod.example`, `ci.yml` (nach F4); Tests mit Fangwert; Doku `betrieb.md`, `go-live.md`, `m6-14-datenschutz.md` (K3: Cookie, Versuche), `architekturplan.md` 10, `adr/0043` §13c, Log | Code ~500 Zeilen, Tests ~800, Doku ~100: deutlich über 400; die Tests machen den Großteil aus |
| **PR 2 Frontend** (zweiter `claude/`-Branch) | Formular mit Speichern, Status, „Remove key“, Schloss-Zustände, Panel „Keys“, `vite.config.ts`, Leitfaden, Vitest und Browser-Check `data-catalogue.cjs`; Overlay, `prepare.py`, Haken in `stack-probe.ps1`, Blöcke und Browser-Schritte | Code ~350, Tests ~450 |

Commits je Sache: Doku-Nachtrag; Migration; Krypto und Config; Store, Löschen und Export; Routen und Grenzen; Aufräumen;
Betrieb (Secrets, Compose, Proxy); Fangwert-Tests; Doku und Log.

**Läufe in der Sitzung** (nacheinander, Pfade sortiert): die neuen und geänderten Tests unter `backend/tests/earthx/identity/`,
`backend/tests/integration/` (Konten, Keys, Fangwerte), `backend/tests/compose/test_compose_prod.py`,
`backend/tests/test_deploy_check_secrets.py`, `backend/tests/test_deploy_setup.py` (Dateien unter `deploy/`),
`backend/tests/test_release_workflow.py`, `backend/tests/test_module_boundaries.py`, `backend/tests/test_plans_layout.py`,
`backend/tests/test_decision_log_format.py`; `ruff check backend`; `lint-imports --config .importlinter`; im Frontend
`npx tsc -b --pretty false`, `npm run lint`, Vitest der geänderten Dateien, Browser-Check `data-catalogue.cjs`. Die volle
Suite läuft in der CI.

## 11. Nicht in M5-45

Prüfweg `s3_head`, `Credential`, Filter am Root-Logger für aktive Nachweise, Fehlerauszug weg (M5-46); 60-s-Cache,
Kacheln, `403` mit `X-EarthX-Locked`, Verlängerung bei Gebrauch, erster CDSE-Eintrag (M5-47); Freigabe je Lauf,
`jobs → identity` (M5-48); Grenze je IP am Proxy (M6-12 Teil B); CLMS und AWS (M6-28 K1 = 1, K5 = 1).

---

## 12. Bericht PR 1 (Backend, 19.12.2026)

PR 1 liegt im selben Draft-PR wie der Plan (F8 = 1), Branch `claude/kind-lamport-lcqnff`. PR 2 (Frontend, Overlay mit
Anbieter `probe`, K1–K11) folgt auf einem zweiten `claude/`-Branch nach deinem Review.

### 12.1 Gebaut

| Teil | Dateien |
|---|---|
| Schema | `backend/earthx/catalog/migrations/059_user_keys.sql`, `down/059_user_keys.sql`, README der Migrationen: `identity.user_key` und `identity.key_attempt` nach §2.1 und §5, Ereignisse `key_stored`, `key_removed`, `key_rejected` mit Spalte `provider` in `identity.audit` |
| Krypto, S29 | `earthx/identity/user_keys.py` (Form der Datei, Gerätecookie, HKDF, AES-256-GCM, `Secret` ohne Klartext in `repr`, `str` und Pickle); `identity/config.py` liest `EARTHX_USER_KEYS_FILE` |
| Ablage, Grenzen | `identity/keys.py` (Prüfung der Eingabe von Hand, Grenzen je Konto 5/h und über alle Konten 60/h, Schnittstelle `KeyCheck` für M5-46), `identity/store.py`, `identity/accounts.py` (Export nur mit Status), `identity/sweep.py`, `api/account_sweep.py` |
| Routen | `api/keys_route.py` (`GET /keys`, `PUT` und `DELETE /keys/{provider}`), `api/account_route.py` (`"keys"` in `GET /account`, Cookie weg beim Löschen), `api/main.py` |
| Betrieb | `compose.prod.yaml`, `deploy/check-secrets.sh`, `.env.prod.example`, `deploy/proxy/Caddyfile`, `.github/workflows/ci.yml` (nur der Platzhalter `identity/user_keys`, F4), `requirements.txt` und Locks (`cryptography`) |
| Probe | `deploy/probe/compose.keys.yaml` (§12.3) |
| Doku | `adr/0034` §6.2, `adr/0043` §13c, `architekturplan.md` 10, `betrieb.md` §9.1–9.5 (S29), `go-live.md` P8.16, P8.17, P9.10a, `m6-14-datenschutz.md` (K3, E11), Log |

### 12.2 Abweichungen vom Plan

1. **Fangwert-Hilfe** liegt in `backend/tests/canaries.py`, nicht unter `tests/support/` (das Paket gibt es nicht; §7
   ist angepasst).
2. **Rotation, §3.2 Punkt 3:** `api` meldet beim Start nichts. Das Aufräumen löscht in jeder Runde Zeilen, deren
   Fassung die Datei nicht mehr führt, und loggt ihre Zahl als `keys_retired`. Das passt zu Punkt 4 und braucht keinen
   eigenen Startpfad.
3. **`docker-compose.yml` bleibt unverändert** (§3.4): Der lokale Stack läuft in der Stufe `locked`, ohne Konten gibt
   es keine Keys. Die Gesamtprobe bringt ihren eigenen Schlüssel (§12.3).
4. **`frontend/vite.config.ts`** bekommt den Pfad `/keys` schon in PR 1: Der Test, der Caddyfile und Vite abgleicht,
   verlangt beide zusammen.
5. **Overlay ohne Einmal-Dienst** (§8.1): Statt eines Dienstes `keys-secret` schreibt der vorhandene Schritt
   `secrets-init` (ohne Netz, vor `api`) nach seinen Passdateien eine Wegwerf-Zeile `1 <64 hex>` mit Modus 0600 in das
   Volume `pgpass`, das `api` schon lesend einbindet. So gibt es keinen neuen Dienst, kein neues Volume und keine
   Abhängigkeit, an der `up --wait` hängen könnte. `stack-probe.ps1` bleibt unverändert.
6. **`THIRD_PARTY_NOTICES`** bleibt unverändert; `cryptography` steht mit Kommentar in `requirements.txt`.

### 12.3 Lokale Prüfung (Gesamtprobe mit Overlay `keys`)

Voraussetzung: Zertifikat der Probe aus `m6-35-ca` (PR 581) ist vorhanden und vertraut. In PR 1 gibt es noch keinen
Anbieter mit Key und kein Formular. Die Probe zeigt also nur, dass `api` mit einem Instanzschlüssel startet, die Routen
unter `/keys` hinter dem Proxy antworten und Export und Löschen mit eingeschalteten Keys laufen.

**Start** (wie `m6-35-probe-start`, dazu S29 in `api`; Dauer wie dort):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 589 -Name m5-45-start
```

<!-- local-check:m5-45-start -->
```powershell
# M5-45 PR 1, Gesamtprobe mit Overlay keys (Plan 12.3): wie m6-35-probe-start, dazu deploy\probe\compose.keys.yaml.
# Der Schritt secrets-init (ohne Netz) schreibt einen Wegwerf-Instanzschluessel S29 ins Volume pgpass des Projekts,
# api liest ihn ueber EARTHX_USER_KEYS_FILE. Kein Anbieter, keine Quelle, kein neuer Port, kein neues Volume.
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur das Projekt
# earthx-stack-probe, seine Images earthx-stack-probe-* und der Ordner probe-ca neben $out (hier nur gelesen). Eigene
# Volumes und Netze, kein Wert aus .env. Ottos Stack bleibt unberuehrt. Ende mit m5-45-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys
```
<!-- /local-check -->

**Browser-Schritte** (nach dem Start; Basic Auth `probe`/`probe`; Adressen in `$out\urls.txt`):

| # | Otto tut | erwartet |
|---|---|---|
| P1 | abgemeldet `https://earthx.localhost/keys` öffnen | `401` als Problem-Dokument (JSON) |
| P2 | anmelden bzw. registrieren wie D2 (M6-35 §10.2), dann `https://earthx.localhost/account` öffnen | JSON mit `"keys": true` |
| P3 | `https://earthx.localhost/keys` öffnen | `{"keys": []}` (noch kein Anbieter mit Key) |
| P4 | im Panel „Account“ „Export my data“ | `account.json` mit `"keys": []` |
| P5 | im Panel „Account“ „Delete account“ | Konto weg; danach `/keys` wieder `401` |

**Ende** (auch nach einem Fehler beim Start): wie `m6-35-probe-end`. Das Skript findet das Overlay über das Label des
Projekts, der Aufruf braucht kein `-Overlay`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 589 -Name m5-45-end
```

<!-- local-check:m5-45-end -->
```powershell
# M5-45 PR 1, Ende der Gesamtprobe (Plan 12.3): wie m6-35-probe-end. Zaehlt Mails und Konten, sucht in den Logs nach
# Wegwerf-Adressen, Codes, Cookies und Basic Auth, dann down -v (mit dem Volume pgpass samt Wegwerf-S29), Entfernen
# der Images, Kontrolle nichts uebrig, Loeschen der Kopie mit den Wegwerf-Secrets.
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur das Projekt
# earthx-stack-probe und seine Images earthx-stack-probe-*. Zertifikat und Wurzel bleiben. Ottos Stack bleibt
# unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->

### 12.4 Läufe in der Sitzung

Nacheinander, Pfade sortiert; alle grün:

- `backend/tests/earthx/identity/` (mit `test_config.py`, `test_key_form.py`, `test_user_keys.py`),
  `backend/tests/integration/test_account_log_canaries.py`, `test_account_routes.py`, `test_account_sweep.py`,
  `test_api_account_lifespan.py`: 278 passed
- `backend/tests/integration/test_identity_schema.py`, `test_migrations.py`: 61 passed
- `backend/tests/integration/test_user_key_canaries.py`, `test_user_key_routes.py`: 2 und 24 passed
- `backend/tests/compose/test_compose_prod.py`, `backend/tests/test_deploy_setup.py`, `backend/tests/test_release_workflow.py`: 550 passed, 3 skipped
- `backend/tests/compose/test_proxy.py`, `backend/tests/test_deploy_setup.py`: 278 passed, 3 skipped
- `backend/tests/test_deploy_check_secrets.py`: 218 passed
- `backend/tests/test_deploy_probe.py`, `backend/tests/test_deploy_setup.py`: 246 passed, 3 skipped
- `backend/tests/test_decision_log_format.py`, `backend/tests/test_local_check_script.py`, `backend/tests/test_plans_layout.py`: 111 passed
- `ruff check backend`; `PYTHONPATH=backend lint-imports --config .importlinter` (19 kept, 0 broken)
- im Frontend (wegen `vite.config.ts`): `npx tsc -b --pretty false`, `npm run lint`, beide ohne Befund
- Gegenprobe Fangwert: Ein eingeschobener Log des SHA-256 im Code ließ `test_user_key_canaries.py` scheitern; danach
  zurückgenommen.
- `docker compose config` mit `compose.yaml` und `compose.keys.yaml` (nur Zusammenführen, kein Start).

### 12.5 Umfang

Gegen `main` rund 2550 hinzugefügte Zeilen ohne Locks: Plan rund 650, Tests rund 1000, Code mit Migration rund 800,
Betrieb, Probe und übrige Doku rund 110. Das liegt deutlich über dem Richtwert 400, wie in §10 angekündigt.

---

## 13. Bericht PR 2 (Frontend und Probe, 19.12.2026)

Draft-PR #591 auf dem Branch `claude/m5-45-keys-frontend-179770474832354` gegen `main` (PR 1, #589, ist gemergt). Mit
dem Review Ottos vom 19.12.2026 (§9b) enthält er auch die Umstellung auf Keys am Konto im Backend.

### 13.1 Gebaut

| Teil | Dateien |
|---|---|
| Keys im Browser | `frontend/src/userKeys.ts` (`GET /keys`, `PUT` und `DELETE /keys/{provider}`, Texte nach §6.2 und §6.3); `accountStore.ts` (`keys` je Anbieter, nur Status; fragt nur mit `"keys": true` aus `GET /account`, nach dem Anmelden, beim Öffnen von Data catalogue und Panel; leer beim Abmelden, Verlust der Sitzung und Löschen); `account.ts` (`keys` im Profil); `numberFormat.ts` (`formatDayLong`: „31 Mar 2027“) |
| Formular „Unlock“ | `components/DataCatalogue.tsx`: Speichern, Felder sofort leer, Status über den Feldern, Schloss mit Status (`lock-open` nur für `valid`), „Remove key“; `components/RemoveKeyButton.tsx` (Rückfrage, über dem Formular); `components/icons.ts` (`LockOpenIcon`); `catalogue.ts` (`STORE_KEY_OFF` statt „Storing keys comes later“); `index.css` |
| Panel „Account“ | `components/AccountPanel.tsx`: Abschnitt „Keys“ zwischen „Usage“ und „Your data“, nur mit hinterlegtem Key |
| Probe | `deploy/probe/compose.keys.yaml` (Schritte `prepare-keys` und `check-keys`, Kopie des Katalogs für `catalog-load` und `api`); `deploy/probe/keys/prepare.py`, `probe-keyed.yaml`, `check.py`; Haken in `scripts/stack-probe.ps1`: `prepare-<name>` vor `catalog-load`, `check-<name>` vor `down -v`, je nur, wenn das Overlay die Datei mitbringt; Regel in `docs/lokale-pruefung.md` |
| Tests | `userKeys.test.ts`, `accountStore.test.ts`, `DataCatalogue.test.tsx`, `AccountPanel.test.tsx`, `uiRules.test.ts` (Esc in der Rückfrage); `frontend/e2e/data-catalogue.cjs` (angemeldet speichern, Rückfrage); `backend/tests/test_deploy_probe.py`, `test_deploy_setup.py` (Hosts der Probe unter `.invalid`) |
| Doku | `docs/ui/leitfaden.md` §2, §3, §4, §10; dieser Abschnitt; Log |
| Review §9b (Keys am Konto) | Backend: `earthx/identity/user_keys.py` (ohne Gerätehälfte, Kontext `/2`), `keys.py` (kein Cookie, kein `here`, keine Frist, `Keys.reseal` in Stapeln), `store.py` (`older_key_rows`, `expire_keys` ohne Frist), `sweep.py` (erst neu verschlüsseln, dann aufräumen; Log `user keys`), `api/keys_route.py`, `api/account_route.py` (kein Cookie); Tests `test_user_keys.py`, `integration/test_user_key_routes.py`. Frontend: `userKeys.ts` ohne `here` und ohne „another browser“, Tests, e2e. Doku: §9b, `adr/0034`, `adr/0043` §13d, `m6-14-datenschutz.md`, `betrieb.md`, Leitfaden |
| WAL-Test | `backend/tests/test_deploy_wal.py`: ein pgBackRest-Befehl, der seine Sperre nicht bekommt (Exit 50), versucht es erneut, Warnungen gehen nach stderr. Der Test war in der CI von #589 einmal so gescheitert; nach Ottos Vorgabe in #589 nur neu gestartet, hier behoben (eigener Commit) |

### 13.2 Abweichungen vom Plan

1. **Haken der Probe als Compose-Dienste** statt `docker run` (§8.2): `prepare-keys` und `check-keys` stehen im Overlay
   mit Profil `setup`, `prepare-keys` ohne Netz, `check-keys` nur im internen Netz `probe`. Das Skript ruft sie wie die
   anderen Schritte mit `run --rm --no-deps` auf; das Ende braucht kein `-Overlay`, es findet die Dateien über das Label.
2. **Fangwerte in `check.py`** statt in einer eigenen `canaries.txt` (§8.3): eine Quelle für Prüfung und Schreibweisen,
   die ein Test gegen `backend/tests/canaries.py` abgleicht.
3. **Keine zusätzlichen curl-Prüfungen von `/keys` im Start** (§8.3: `401`, `415`, `413`): Die Integrationstests von
   PR 1 decken sie ab, K1 sieht `401` im Browser. PowerShell gibt es in der Sitzung nicht; jede weitere Zeile im Skript
   wäre ungeprüft.
4. **„Expires on“ ab heute:** Der Kalender und das Feld lassen keinen vergangenen Tag zu; „This key has expired“ kommt
   nur von `api` (Test in `userKeys.test.ts`). K6 prüft darum den Secret mit Leerzeichen.
5. **K11 ohne erneutes Speichern:** Nach K7 gilt die Grenze von fünf Eingaben noch bis zum Ende der Stunde.
6. **`probe-keyed` in der Stufe `catalog`** mit `path_checked_at: null`: Mehr braucht das Schloss nicht, und ein Eintrag
   darüber verlangte einen geprüften Weg (`adr/0034` §8.1).
7. **Rückfrage über dem Formular** (`.dialog-backdrop.over-popover`): Die Browserprüfung fand sie im schmalen Fenster
   unter dem Pop-up von „Unlock“.

### 13.3 Lokale Prüfung (Gesamtprobe mit Overlay `keys` und Anbieter `probe`)

Voraussetzung: Zertifikat der Probe aus `m6-35-ca` (PR 581) vorhanden und vertraut. Die Probe erreicht keine Quelle; der
Anbieter `probe` und alle seine Hosts enden auf `.invalid`, kein Key wird geprüft (M5-46).

**Start** (wie `m6-35-probe-start`, dazu S29, die Katalogkopie mit `probe` und `probe-keyed`; Dauer wie dort):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 591 -Name m5-45-keys-start
```

<!-- local-check:m5-45-keys-start -->
```powershell
# M5-45 PR 2, Gesamtprobe mit Overlay keys (Plan 13.3, Fassung nach dem Review vom 19.12.: Key am Konto, kein
# Geraetecookie): wie m6-35-probe-start, dazu deploy\probe\compose.keys.yaml.
# secrets-init (ohne Netz) schreibt einen Wegwerf-Instanzschluessel S29 ins Volume pgpass des Projekts; prepare-keys
# (ohne Netz) kopiert den Katalog des Images nach $out\probe\catalog-keys und fuegt den synthetischen Anbieter probe
# (Hosts unter .invalid) und den Eintrag probe-keyed hinzu; das Laden des Katalogs und api lesen diese Kopie.
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur das Projekt
# earthx-stack-probe, seine Images earthx-stack-probe-* und der Ordner probe-ca neben $out (hier nur gelesen). Eigene
# Volumes und Netze, kein Wert aus .env. Ottos Stack bleibt unberuehrt. Ende mit m5-45-keys-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys
```
<!-- /local-check -->

**Browser-Schritte K1–K11** (Chrome oder Edge, nach dem Start; App `https://earthx.localhost`, Basic Auth `probe` /
`probe`; Mailpit `http://127.0.0.1:18026`; Wegwerf-Adresse `konto@probe.invalid`). Fangwerte zum Eintippen, erkennbar
unecht: Key-ID `AKIAPROBEFANGWERT001`, Secret `probe-fangwert-secret-0000-0000`, mit Leerzeichen
`probe-fangwert-secret 0000-0000`.

| # | Otto tut | erwartet |
|---|---|---|
| K1 | abgemeldet: Data catalogue, Gruppe des Eintrags „Probe keyed dataset“; „Unlock“; in einem zweiten Tab `https://earthx.localhost/keys` | Schloss mit „Needs a key from Probe Space Agency“, „Unlock“ und „Source“; Felder und „Unlock“ gesperrt mit „Sign in to store a key“; `/keys` antwortet `401` |
| K2 | registrieren wie D2 (M6-35 §10.2), zurück im Data catalogue „Unlock“ | Felder bedienbar, Link „Create a key at Probe Space Agency“, „Expires on“ mit Kalender ab heute |
| K3 | Key-ID und Secret (ohne Leerzeichen), „Expires on“ in drei Monaten, „Unlock“ | „Key stored. It is not checked yet.“; alle Felder leer; über den Feldern „Key stored, not checked yet · Expires …“; Schloss mit „Key stored, not checked yet“, weiter zu |
| K4 | F12 → Application: Cookies, Local Storage, Session Storage; Network: der Aufruf von K3 | **kein** Cookie `__Host-earthx-keys` (nur das Sitzungs-Cookie); kein Fangwert im Speicher; `PUT /keys/probe`, Werte nur im Body, Antwort nur Status ohne Wert und ohne `Set-Cookie` |
| K5 | Seite neu laden; Panel „Account“ | Status bleibt; Abschnitt „Keys“ zwischen „Usage“ und „Your data“ mit „Probe Space Agency“ und „Key stored, not checked yet · Expires …“, ohne Eingabefeld |
| K6 | „Unlock“: Secret mit Leerzeichen, Key-ID wie in K3, „Unlock“; dann im Feld „Expires on“ den gestrigen Tag tippen und das Feld verlassen | „Secret access key doesn't look like a key from Probe Space Agency“, ohne Wert; Felder leer; der Status bleibt der von K3; das Feld setzt den Tag auf heute |
| K7 | weitere Eingaben, bis es die sechste in dieser Stunde ist (K3 und K6 zählen mit) | ab der sechsten „Too many tries. Try again in … min.“ |
| K8 | InPrivate- bzw. Inkognito-Fenster, Basic Auth, mit `konto@probe.invalid` anmelden, Data catalogue und Panel „Account“ | **derselbe Status wie im ersten Fenster:** Schloss mit „Key stored, not checked yet“, über den Feldern „Key stored, not checked yet · Expires …“, im Panel der Abschnitt „Keys“ mit „Probe Space Agency“; kein Hinweis auf einen anderen Browser. Fenster danach schließen |
| K9 | im ersten Fenster „Sign out“, Data catalogue, dann „Sign in“ | abgemeldet Formular gesperrt mit „Sign in to store a key“, kein Abschnitt „Keys“; nach dem Anmelden wieder „Key stored, not checked yet“ (der Key hängt am Konto, §9b) |
| K10 | Panel „Account“ → „Export my data“ | `account.json` mit `keys`: Anbieter, Status und Zeiten, kein Fangwert; danach Datei löschen |
| K11 | Mülleimer bei „Probe Space Agency“ im Panel → „Cancel“, dann noch einmal → „Remove key“; danach „Delete account“ (wie D9) | nach „Cancel“ bleibt der Key; nach „Remove key“ kein Abschnitt „Keys“, Schloss „Needs a key from Probe Space Agency“; nach dem Löschen antwortet `https://earthx.localhost/keys` mit `401` |

Rückmeldung je Schritt: `K<n>: ok` oder `K<n>: FEHLER <Kurzfassung>`, dazu `$out\lauf.txt` von Start und Ende.

**Ende** (auch nach einem Fehler beim Start): wie `m6-35-probe-end`, dazu vor `down -v` der Schritt `check-keys`: die
drei Fangwerte in allen Schreibweisen (wie `backend/tests/canaries.py`) in den Logs von `api`, `auth` und `proxy` und in
jeder Zeile jeder Tabelle der Datenbank der Probe; erwartet `0 Treffer` und `identity.user_key: 0 Zeilen`.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 591 -Name m5-45-keys-end
```

<!-- local-check:m5-45-keys-end -->
```powershell
# M5-45 PR 2, Ende der Gesamtprobe (Plan 13.3, Fassung nach dem Review vom 19.12.): wie m6-35-probe-end, dazu vor down -v der Schritt check-keys im
# internen Netz der Probe: sucht die Fangwerte der Browser-Schritte K1-K11 in den Logs und in der Datenbank der Probe und
# zaehlt die Zeilen von identity.user_key; er gibt nur Zahlen aus. Danach down -v (mit dem Wegwerf-S29 und der
# Katalogkopie unter $out\probe), Entfernen der Images, Kontrolle nichts uebrig.
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe): nur das Projekt
# earthx-stack-probe und seine Images earthx-stack-probe-*. Zertifikat und Wurzel bleiben. Ottos Stack bleibt
# unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->

### 13.4 Läufe in der Sitzung

Nacheinander; alle grün:

- `backend/tests/test_deploy_probe.py`, `backend/tests/test_deploy_setup.py`: 256 passed, 3 skipped
- `backend/tests/test_deploy_wal.py`: 111 passed, 1 skipped (der Docker-Test braucht einen Daemon, den die Sitzung nicht hat;
  die Wiederholung bei Exit 50 lief in einem Trockenlauf mit einem nachgebauten `pgbackrest`)
- `backend/tests/integration/test_identity_schema.py`, `test_migrations.py`, `test_user_key_routes.py`,
  `backend/tests/test_decision_log_format.py`, `backend/tests/test_plans_layout.py` nach dem Merge von `main` in PR 1: 94 passed
- echter `python -m earthx.catalog.load` mit der Kopie aus `prepare.py` gegen eine Wegwerf-Datenbank im Postgres der
  Sitzung: durchgelaufen, `probe-keyed` mit Anbieter `probe` in `pgstac.collections`; Datenbank danach gelöscht
- `docker compose config` mit `compose.yaml` und `compose.keys.yaml` (nur Zusammenführen)
- Vitest: `account.test.ts`, `accountStore.test.ts`, `catalogue.test.ts`, `numberFormat.test.ts`, `uiRules.test.ts`,
  `userKeys.test.ts`, `components/AccountPanel.test.tsx`, `components/DataCatalogue.test.tsx`
- Browser: `frontend/e2e/data-catalogue.cjs` (hell und dunkel, 1280×800 und 360×740: PASS), `frontend/e2e/account-sign-in.cjs`
  (40 Prüfungen, 0 Probleme)
- `npx tsc -b --pretty false`, `npm run lint`, `ruff check backend deploy/probe/keys`,
  `PYTHONPATH=backend lint-imports --config .importlinter`

Nach dem Review (§9b), nacheinander, alle grün:

- `backend/tests/catalog/test_user_keys.py`, `backend/tests/earthx/identity`, `backend/tests/integration/test_account_log_canaries.py`,
  `test_account_routes.py`, `test_account_sweep.py`, `test_api_account_lifespan.py`, `test_identity_schema.py`,
  `test_user_key_canaries.py`, `test_user_key_routes.py`: 421 passed; nach dem Umbenennen der Log-Zeile
  `test_account_sweep.py`, `test_user_key_canaries.py`, `test_user_key_routes.py`: 47 passed
- `backend/tests/test_decision_log_format.py`, `test_deploy_probe.py`, `test_deploy_setup.py`,
  `test_local_check_script.py`, `test_plans_layout.py`: 367 passed, 3 skipped
- Vitest `userKeys.test.ts`, `accountStore.test.ts`, `components/DataCatalogue.test.tsx`,
  `components/AccountPanel.test.tsx`, `uiRules.test.ts`: 510 passed; `frontend/e2e/data-catalogue.cjs`: PASS (hell und
  dunkel, breit und schmal)
- `npx tsc -b --pretty false`, `npm run lint`, `ruff check backend deploy/probe/keys`, `lint-imports` (19 kept)

