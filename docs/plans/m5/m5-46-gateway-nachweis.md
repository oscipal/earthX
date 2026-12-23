# M5-46 — gateway mit Nachweis des Nutzers, Prüfweg und Prüfung der Keys: Plan

**Stand:** 20.12.2026, **Fassung 5: PR 1 gemergt (§10, Draft-PR [#595](https://github.com/oscipal/earthX/pull/595)); PR 2 gebaut (§11), Draft-PR [#598](https://github.com/oscipal/earthX/pull/598), Prüfblöcke in §11.3**.
**Aufgabe:** M5-46 aus `adr/0034` §10 (Zeile M5-46) mit den Nachträgen Ottos vom 19.12.2026 (Keys am Konto ohne
Gerätecookie; „ungültig heißt löschen“); Auftrag Otto 19.12.2026, **Stufe B**, höchstens zwei Bau-PRs, der zweite auf
einem zweiten `claude/`-Branch. Dieser Plan-PR zählt nicht.

**Grundlage (Rang beachten):** `adr/0034` §5.4, §5.5, §6.1, §6.3 (mit Nachtrag), §9 (T6, T7, T8, T13), §10 (Zeile M5-46),
§14 (M1, M4); `adr/0043` §13d; `docs/plans/m5/m5-44-registry-schloss.md` (Format `providers.yaml`, `credential` in
`hosts.yaml`); `docs/plans/m5/m5-45-keys-am-konto.md` (§2 Ablage, §4 Routen, §4.3 Schnittstelle `KeyCheck`, §5 Grenzen,
§7 Fangwerte, §9b, §13); `KLAERUNGEN` B8 (Nachtrag M5-44), B9; `docs/lokale-pruefung.md` („Gesamtprobe“); `adr/0007` §6
Punkt 2 (Zarr-Store über `gateway`).

**Messung M1 von Otto (19.12.2026, CDSE, Region „default“, Pfad-Stil), aus dem Auftrag:** `HEAD` mit ungültigem Key
liefert nur `403` ohne Code; `GET` mit `Range: bytes=0-0` liefert den Code im XML. Unbekannter Key: `InvalidAccessKeyId`.
Gerade gelöschter Key: `SignatureDoesNotMatch`. Beide gelten als ungültig. Das XML enthält nur `Code` und `RequestId`,
keine Key-ID.

**Grenzen:** Modulgrenzen nach `architekturplan.md` 3.1, **keine neue Importkante** (`jobs → identity` gehört zu M5-48).
Keine Anfrage an eine echte Quelle aus der Sitzung (`adr/0002`). Keine Secrets, Keys, Adressen, Hostnamen, Konto- oder
Item-IDs im Repo oder PR; nur Variablen und erkennbar unechte Fangwerte. Ausgehend nur über `gateway`. Die echte Zeile
`cdse` in `providers.yaml` und das Prüfobjekt kommen mit M5-47; hier nur Fixtures. Nichts unter `.github/` (§8.4).

**Belegstufen:** **P** im Repo bzw. im Quelltext gelesen (Stand `main` 8bac0fc; GDAL 3.12.2 aus dem Tag `v3.12.2`),
**M** in dieser Sitzung gemessen, nur gegen Fixture-Server auf `127.0.0.1` und `127.0.0.2`, **A** eigene Ableitung.

---

## 0. Kurzfassung

1. **`Credential` (§3.1):** neuer Typ in `readers` (Anbieter, Art, Werte), `repr`/`str` nur „Credential(<provider>)“,
   nicht picklebar, nicht kopierbar, kein JSON, Gleichheit nur Identität. `gateway` bekommt nur Host und nackte Werte.
2. **`gateway` (§3.2):** neue Angabe `key_hosts` (Host → Anbieter) in `Policy`, aus `credential` in `hosts.yaml`.
   Signatur V4 je Anfrage, Pfad-Stil, nur ohne Query, nie vorsigniert. Ein Nachweis für einen anderen Host fällt still
   weg; nach jeder Weiterleitung fällt er weg, auch innerhalb der Allowlist. Für signierte Anfragen kein Auszug der
   Antwort im Fehler, nur ein geprüfter S3-Code.
3. **GDAL (§2, §3.3):** **Befund:** `/vsis3/` folgt einer S3-Weiterleitung mit `<Endpoint>` im XML zu **jedem** Host,
   signiert dort neu (Key-ID geht mit) und merkt sich den neuen Endpunkt **prozessweit je Bucket**; danach lesen alle
   Nutzer dieses Buckets dort. Ein Schalter dagegen fehlt (GDAL 3.12.2). Und GDAL schreibt `<Message>` der Quelle in
   seine Fehlermeldung. Vorschlag deshalb (**G1**): Key-Hosts liest GDAL **nicht selbst**, sondern über einen Opener von
   rasterio, dessen Bereichslesen `gateway` signiert und schickt, wie der Zarr-Store (`adr/0007` §6). `/vsis3/` und
   `/vsicurl/` mit Kopfzeile wären die Alternativen (G1, Optionen 2 und 3).
4. **Prüfweg (§4):** `GET` mit `Range: bytes=0-0` auf ein festes Prüfobjekt statt `HEAD` (M1). Name und neue Felder in
   `providers.yaml` sind **G3**, die Wertung von `AccessDenied`, `404`, `429`, `5xx` **G4**.
5. **Prüfung (§5):** `PUT /keys` prüft synchron, speichert nur gültige Keys; `GET /keys` prüft neu ab 6 h; höchstens eine
   Prüfung je Key und 10 min (**G5**); ungültig → Zeile löschen, Audit `key_rejected`; gültig → `valid`, `checked_at`.
6. **Fehler und Fangwerte (§6):** kein Auszug, keine Key-ID, keine Signatur, keine URL mit Query in Fehlern, Logs,
   Antworten; Filter am Root-Logger für aktive Nachweise; Fangwert-Tests mit `backend/tests/canaries.py` für Logs,
   Fehler (samt Kette), Antworten, Datenbank, Provenienz und Hashes, dazu zwei Fäden mit zwei Fangwerten (T7) und eine
   Weiterleitung auf einen fremden Host (T8).
7. **Gesamtprobe (§7):** Overlay `keys` mit einem S3-Fixture-Dienst im Netz der Probe ohne Weg nach außen (**G7**:
   Silo), dafür zwei eng begrenzte Schalter der Probe in `gateway` (**G8**). Browser-Schritte N1–N8, Blöcke mit PR 2.
8. **Schnitt (§8):** PR 1 `gateway`, `readers`, `Credential`, Prüfweg als Funktion, T7/T8; PR 2 Prüfung in `api` und
   `identity`, Frontend-Texte, Probe (**G10**). Keine neue Abhängigkeit.

---

## 1. Befund am Code [P]

| Thema | heute | Folge für M5-46 |
|---|---|---|
| `gateway.Gateway._send` | folgt Weiterleitungen selbst und gibt **dieselben `headers`** an jedes Ziel weiter (`client.py`, Schleife in `_send`) | Nachweis nur am ersten Hop, nach jeder Weiterleitung neu entscheiden: nichts (§3.2) |
| `UpstreamError` | bekommt bis zu `EXCERPT_CHARS` = 500 Zeichen der Fehlerantwort in den Text (`client.py`) | für signierte Anfragen kein Auszug, nur ein geprüfter Code (§3.2, G6) |
| `Policy` | Allowlist, Grenzen je Host, kein Feld für Key-Hosts (`policy.py`) | neues Feld `key_hosts: Mapping[str, str]` (Host → Anbieter), nur Zeichenketten (§3.2) |
| `hosts.yaml` | optionales `credential: <anbieter>` je Host, geprüft gegen `providers.yaml` (M5-44); `gateway` liest die Datei nie | der Bau der `Policy` aus den Grenzen trägt `credential` als `key_hosts` mit (§3.2) |
| `providers.yaml` | leer; `KeyProvider` mit `credential` (nur `s3`), `check` (nur `s3_head`), `key_hosts`, `connections_per_key`, `path_checked_at` | Prüfweg braucht Region und Prüfobjekt (G3) |
| `readers/cog.py` | `asset_path` baut nur `/vsicurl/` aus einer `CheckedUrl`; `CogReader` öffnet nur `AssetPath` | neuer Weg für Key-Hosts (§3.3, G1) |
| `readers/zarr_reader.py` | `GatewayStore`: jedes `get` ist eine Anfrage über `gateway`, aus den Fäden von rio-tiler | Vorbild für den Opener (G1) |
| `gateway/gdal.py` | GDAL-Optionen als `dict`, `rasterio.Env` je Faden; `counting_gdal_lines` setzt `CPL_DEBUG` und fängt die Zeilen | `CPL_CURL_VERBOSE`, `CPL_DEBUG` aus für Key-Lesevorgänge (§3.3) |
| `rasterio.Env` | lehnt `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` als Option ab („handled exclusively by boto3“); nimmt sie nur über eine `Session` (`rasterio/env.py`, 1.5.2) | für G1 Option 2/3: eigene `Session` in `readers` |
| `identity/keys.py` | `KeyCheck`-Protokoll, `CheckOutcome` (`valid`, `invalid`, `unavailable`); `put` prüft, wenn ein Prüfer gesetzt ist, `key_rejected` bei `invalid`; `statuses` prüft nie | Prüfer einsetzen, Neuprüfung und Löschen in `statuses` (§5) |
| `identity.user_key` | `status`, `checked_at`, kein Zeitpunkt des letzten Versuchs (Migration 059) | Sperre 10 min (G5) |
| `backend/tests/canaries.py` | `spellings`, `found_in`, `database_text` | weiterverwendet (§6) |
| Probe | Overlay `keys` mit Anbieter `probe`, Hosts unter `.invalid`, kein Gegenüber (`deploy/probe/compose.keys.yaml`) | S3-Fixture-Dienst im Netz der Probe (§7) |
| `gateway` und private Adressen | `check_addresses` lässt nur globale Adressen zu; Vertrauen über die Zertifikate von `httpx` | ein Dienst im Docker-Netz der Probe ist privat und hat ein eigenes Zertifikat (G8) |

## 2. Messung in der Sitzung [M]

Nur gegen eigene Fixture-Server auf der Loopback-Adresse; keine Quelle, kein Netz nach außen. Eine kleine COG (64 × 64,
Blöcke 16 × 16), Fangwerte als Key, GDAL 3.12.2 aus dem Rasterio-Rad 1.5.2.

| Versuch | Ergebnis |
|---|---|
| `/vsis3/` mit `rasterio.Env(AWS_ACCESS_KEY_ID=…)` | `EnvError`: rasterio nimmt Keys nur über eine `Session` |
| `/vsis3/` mit eigener `Session`, Pfad-Stil, Region `default`, `AWS_HTTPS=NO` | liest; jede Anfrage trägt `AWS4-HMAC-SHA256 Credential=<Key-ID>/<Tag>/default/s3/aws4_request` |
| `403` mit S3-XML, dessen `<Message>` einen Fangwert trägt | Die Ausnahme von rasterio trägt den Text der `<Message>` wörtlich. Danach eine zweite Anfrage: eine Auflistung `?delimiter=/&prefix=<datei>/`, trotz `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR` |
| `302` mit `Location` auf `127.0.0.2` | `/vsis3/` folgt nicht (Fehler „HTTP response code: 302“) |
| `301` mit S3-XML `PermanentRedirect` und `<Endpoint>127.0.0.2:…` | GDAL **folgt**, signiert für den fremden Host neu und schickt die Key-ID dorthin |
| danach `307 TemporaryRedirect` und ein gewöhnlicher Lesevorgang einer anderen Datei desselben Buckets in einem **neuen** `rasterio.Env` | beide gehen **direkt** an den fremden Host: Der Endpunkt ist prozessweit je Bucket gespeichert |
| `/vsicurl/` mit Signatur als `GDAL_HTTP_HEADERS` (Secret nie bei GDAL) und `302` auf `127.0.0.2` | `Authorization` ging an den fremden Host mit; dort nutzlos (Signatur gilt für den ersten Host), aber am echten Host rund 15 min für diesen Pfad wiederholbar [A] |
| Opener von rasterio (Python-Dateiobjekt, das Bereiche selbst holt) | liest dieselbe COG in 3 Anfragen; GDAL öffnet keine Verbindung |

**Am Quelltext [P, GDAL 3.12.2, `port/cpl_aws.cpp`, `VSIS3HandleHelper::CanRestartOnError`]:** Bei `PermanentRedirect`
und `TemporaryRedirect` übernimmt GDAL `<Endpoint>` ohne Prüfung, wenn virtuelles Hosting aus ist (Pfad-Stil), und
schreibt ihn bei `PermanentRedirect` mit `VSIS3UpdateParams::UpdateMapFromHandle` in eine Tabelle des Prozesses. Einen
Schalter dagegen gibt es nicht. `CPL_VSIL_CURL_AUTHORIZATION_HEADER_ALLOWED_IF_REDIRECT=IF_SAME_HOST` wirkt nur auf
Weiterleitungen, die GDAL als URL zwischenspeichert, und auf `CURLOPT_UNRESTRICTED_AUTH` (`cpl_vsil_curl.cpp`,
`cpl_http.cpp`), nicht auf diesen Weg.

**Folge [A]:** Mit `/vsis3/` gilt T8 für GDAL nicht, auch nicht mit `IF_SAME_HOST`: Eine Antwort des Key-Hosts (oder
eines Angreifers, der sich dazwischen schiebt) leitet Key-ID und Signaturen aller späteren Lesevorgänge des Prozesses
und aller Nutzer an einen fremden Host. Das ist auch ein T7-Fall, weil der Zustand prozessweit ist. `adr/0034` §5.4
hatte genau diesen Test vorgesehen, um zu sehen, ob GDAL es hält; es hält nicht. Darum G1.

---

## 3. Entwurf

### 3.1 `Credential` in `readers`

```python
class Credential:
    __slots__ = ("_provider", "_kind", "_values")
    # Credential(provider: str, kind: str, values: Mapping[str, str])
    # provider, kind: öffentlich lesbar; values nur über reveal(name) für readers selbst
```

- `__repr__`, `__str__`, `__format__`: nur `Credential(<provider>)`.
- `__reduce__`, `__reduce_ex__`, `__getstate__`, `__copy__`, `__deepcopy__`: `TypeError`; damit nicht picklebar, nicht
  über die Pipe eines Kindes, nicht in `multiprocessing`, nicht kopierbar. `json.dumps` scheitert ohnehin (kein
  `__dict__`, kein Dataclass, damit auch kein `dataclasses.asdict`).
- `__eq__`/`__hash__` nach Identität: kein Vergleich von Werten, nichts, was in einem Cache-Schlüssel landen könnte.
- `kind` nur `s3` (M6-28 §7); die Felder einer Art fest: `access_key_id`, `secret_access_key`. `expires_on` gehört nicht
  zum `Credential` (kein Teil des Keys).
- **Wer baut ihn:** `api` aus dem entschlüsselten Klartext von `identity` (Bytes bzw. `dict`, `adr/0034` §5.4); in M5-48
  das Kind eines Laufs. `identity` kennt den Typ nicht (keine Kante `identity → readers`).
- **`access`** reicht ihn nur durch, wie die Lese-Grenzen (`readers.limits`): ein Parameter `credential: Credential |
  None`, kein Zugriff auf die Werte (Test über den Syntaxbaum: kein `reveal` außerhalb von `readers`). Wann die
  Durchreichung kommt, ist G9.
- **`gateway`** bekommt nur Zeichenketten: einen eigenen schmalen Wert `S3Signing(provider, access_key_id,
  secret_access_key, region)` aus `gateway`, gebaut von `readers` je Anfrage, mit derselben Maskierung in `repr`.
  `gateway` importiert nichts von oben (Vertrag `gateway` in `.importlinter` unverändert).
- `processing` reicht ihn erst mit M5-48 weiter (Kind eines Laufs).

### 3.2 `gateway`: Key-Hosts, Signatur, Weiterleitung, Fehler

- **`Policy.key_hosts: Mapping[str, str]`** (Host → Anbieter), Vorgabe leer. Gebaut dort, wo heute `Policy` aus den
  Grenzen von `hosts.yaml` entsteht, aus dem Feld `credential`. `gateway` liest weiter keine Datei.
- **`Gateway.get(…, signing: S3Signing | None = None)`** (und `head`, `download` mit demselben Parameter; `post_json`
  nicht). Gesetzt wird die Signatur nur, wenn
  1. der Host der Anfrage in `key_hosts` steht **und** dort derselbe Anbieter eingetragen ist wie in `signing.provider`,
  2. die Anfrage der erste Hop ist (keine Weiterleitung davor),
  3. die URL keine Query trägt (kein vorsignierter Weg, keine Auflistung) und das Schema `https` ist.

  Fehlt eine Bedingung, geht die Anfrage **ohne** Nachweis, ohne Fehler an den Aufrufer (still, Auftrag Punkt 2). Die
  Logzeile bekommt nur `gateway_signed: true|false`, nie Werte.
- **Signatur V4 je Endpunkt, Pfad-Stil:** `host`, `x-amz-date`, `x-amz-content-sha256: UNSIGNED-PAYLOAD` signiert,
  Region aus `signing.region`, Dienst `s3`. `Range` bleibt unsigniert (wie GDAL und botocore). Die Kopfzeilen entstehen
  in `_once` unmittelbar vor dem Senden, für die geprüfte Adresse und je Versuch neu (Uhrzeit). Wie signiert wird: G2.
- **Weiterleitung:** `_send` gibt die Signatur nur an den ersten Hop. Jeder weitere Hop geht ohne `Authorization`,
  `x-amz-*`, auch auf demselben Host (Auftrag Punkt 2). Ein `3xx` auf eine signierte Anfrage wird also unsigniert
  weiterverfolgt; der fremde Host sieht nie Key-ID oder Signatur. Kopfzeilen des Aufrufers mit diesen Namen werden in
  `_once` immer verworfen, wie heute `Host` und `User-Agent`.
- **Fehler (G6):** Für eine signierte Anfrage (und jede Anfrage an einen Key-Host) trägt `UpstreamError` keinen Auszug,
  sondern nur den Status und, wenn vorhanden, den S3-Code: aus den ersten 4 KiB per regulärem Ausdruck
  `<Code>([A-Za-z]{1,64})</Code>` gelesen, kein XML-Parser (kein XXE), nichts sonst aus der Antwort. Neues Feld
  `UpstreamError.code: str | None`.
- **Log:** wie heute Host, Pfad (wenn `log_paths`), Hash der Query; dazu `gateway_signed`. Nie Kopfzeilen.

### 3.3 GDAL und Lesevorgänge mit Key (G1)

**Empfehlung (G1 = 1): Opener über `gateway`.** Für ein Asset auf einem Key-Host baut `readers` statt `/vsicurl/`
einen Pfad, den rasterio über einen **Opener** liest (`rasterio.open(path, opener=…)`, rasterio 1.5.2 wie im Lock, gemessen [M]). Das
Dateiobjekt des Openers holt jeden Bereich mit `Gateway.get(url, headers={"Range": …}, signing=…)`, aus dem Faden von
GDAL über die Schleife des Gateways, wie `GatewayStore` (`readers/zarr_reader.py`). Größe einmal je Öffnen mit `GET
bytes=0-0` (`Content-Range`), wie der Prüfweg.

- GDAL öffnet zu keinem Key-Host eine Verbindung und kennt das Secret nicht. Alles aus §3.2 gilt dann auch für Kacheln
  und Jobs: Adressbindung, private Adressen, Weiterleitung ohne Nachweis, Grenzen je Host, Log, später die Grenze je Key
  (`connections_per_key`, M5-47).
- `rasterio.Env` je Lesevorgang mit den Optionen aus `gateway.gdal` und ausdrücklich `CPL_CURL_VERBOSE=NO`,
  `CPL_DEBUG=OFF`; nie global, nie `VSISetPathSpecificOption`.
- Fehler aus GDAL bei einem Key-Lesevorgang werden in `readers` auf eine feste Meldung je Art abgebildet
  (`credential_rejected` bei `401`/`403` mit Code `InvalidAccessKeyId`, `SignatureDoesNotMatch`; sonst die Arten aus
  `readers/failures.py`), **ohne** Text der Ausnahme und mit `from None`, damit weder `__cause__` noch `__context__` den
  Text in einen Traceback tragen.
- **Kosten [A]:** kein `/vsicurl/`-Bereichscache für Key-Daten (der Prozesspuffer aus `adr/0034` C1a fehlt dort) und
  kein paralleles `MULTIRANGE`. PR 1 misst Anfragen und Bytes je Kachel gegen `/vsicurl/` am Fixture-Server; liegt der
  Opener um mehr als das Doppelte darüber, meldet PR 1 das, bevor M5-47 Kacheln baut.

Die Alternativen stehen in G1. Für beide gilt der Fangwert- und Weiterleitungstest unverändert; Option 3 würde ihn für
die S3-Weiterleitung als „bekannte Lücke bis M6“ markieren müssen, weil er nach §2 scheitert.

### 3.4 Was `access`, `processing`, `jobs` nicht bekommen

Keine Kachel mit Key (M5-47), kein Job mit Key (M5-48), keine neue Importkante. `api` baut den `Credential` nur für den
Prüfweg (§4).

---

## 4. Prüfweg

### 4.1 Anfrage

- `readers.key_check.check(credential, url, gateway) -> CheckOutcome`-artig, aber ohne Typ aus `identity`: Rückgabe
  `valid`, `invalid`, `unavailable` als eigene Aufzählung in `readers`; `api` übersetzt in `identity.keys.CheckOutcome`.
- **`GET` mit `Range: bytes=0-0`** auf das Prüfobjekt des Anbieters am ersten Key-Host, signiert, `retry=False`
  (ein Versuch, damit eine Prüfung genau eine Anfrage von 2000 je Minute kostet, `adr/0034` §6.1), Zeitlimit 5 s.
  Die Antwort wird höchstens bis 4 KiB gelesen (für den Code); ein Body bei `206` wird verworfen.
- Kein `HEAD` mehr: Es liefert bei ungültigem Key nur `403` ohne Code (M1).
- Prüfobjekt und Region kommen aus `providers.yaml` (G3); echte Werte mit M5-47, hier nur Fixtures.

### 4.2 Wertung (Vorschlag, G4)

| Antwort | Wertung | Folge bei `PUT` | Folge bei einem gespeicherten Key |
|---|---|---|---|
| `200`/`206` | `valid` | speichern, `valid`, `checked_at` | `valid`, `checked_at` |
| `403` mit `InvalidAccessKeyId` oder `SignatureDoesNotMatch` (M1) | `invalid` | nicht speichern, `422` „Key rejected by <provider>“, Audit `key_rejected` | Zeile löschen, Audit `key_rejected` |
| `403` mit `AccessDenied` | `unavailable` | nicht speichern, `503` | bleibt, Log `key_check_denied` (Prüfobjekt nicht lesbar?) |
| `403` ohne oder mit anderem Code, `401`, `400` (etwa falsche Region) | `unavailable` | `503` | bleibt, Log mit Status und Code |
| `404` (`NoSuchKey`, `NoSuchBucket`) | `unavailable` | `503` | bleibt, Log `key_check_object_missing` |
| `429`, `5xx`, Zeitüberschreitung, keine Verbindung, Weiterleitung, Gateway-Fehler (Allowlist, Pause, Stopp) | `unavailable` | `503` | bleibt |

Grund für „im Zweifel nicht löschen“ [A]: Löschen ist für den Nutzer nicht umkehrbar (er muss den Key neu erzeugen, das
Secret zeigt der Anbieter nur einmal). Ein Fehler auf unserer Seite (Prüfobjekt verschoben, Region falsch) darf keine
Keys löschen; er zeigt sich bei jedem `PUT` als `503` und im Log.

Offen bleibt der **abgelaufene** Key bei CDSE (Ottos M1 nennt unbekannt und gelöscht). Liefert er `AccessDenied`, bliebe
er nach der Tabelle gespeichert; `expires_on` fängt das für Nutzer, die das Datum angeben (`GET /keys` meldet dann
`expired`). Messpunkt für Otto in G4.

*Nachtrag Otto (21.12.2026, M5-47 H11):* Gemessen: Ein abgelaufener CDSE-Key antwortet mit `SignatureDoesNotMatch`, wie
ein gerade gelöschter Key. Er fällt damit in die Zeile `invalid` der Tabelle: nicht speichern bzw. Zeile löschen, Audit
`key_rejected`. Abgelaufen, gelöscht und Tippfehler sind nicht unterscheidbar; ein eigenes Audit `key_expired` gibt es
nicht. Hat der Nutzer `expires_on` angegeben und liegt es in der Vergangenheit, darf die Oberfläche „expired“ statt
„rejected“ sagen.


*Nachtrag Otto (21.12.2026, M5-47 H22–H24; Umsetzung mit M5-47 PR 2):* Die Zeile `invalid` der Tabelle gilt nicht mehr
für eine einzelne Antwort. Eine Prüfung sind bis zu 5 Versuche über je eine neue Verbindung. `InvalidAccessKeyId` heißt
„noch nicht oder gerade nicht bekannt“: bei `PUT` speichern als unbestätigt, bei einem bestätigten Key nie löschen.
`SignatureDoesNotMatch` lehnt bei `PUT` sofort ab; einen bestätigten gespeicherten Key löscht es erst nach mindestens
3 Prüfungen über mindestens 30 min mit nur dieser Antwort, bei vergangenem `expires_on` sofort. Ein unbestätigter Key
ohne `206` binnen 24 h wird bei der nächsten Nutzung oder Prüfung gelöscht. Das Audit `key_rejected` trägt den Code.
Einzelheiten: Plan M5-47 §3.11.
---

## 5. Prüfung in `api` und `identity` (`adr/0034` §6.3 mit Nachtrag)

- **Prüfer:** `api` setzt `Keys(check=…)` mit einer Funktion, die aus den Werten von `identity` den `Credential` baut,
  das Prüfobjekt aus `providers.yaml` nimmt und `readers.key_check` mit dem Gateway von `api` ruft (Policy mit den
  Key-Hosts aus der Registry). Ohne Prüfobjekt beim Anbieter (G3) gibt es keinen Prüfer für ihn: `PUT` antwortet `503`
  „the key can't be checked …“ statt ungeprüft zu speichern. `unchecked` entsteht damit nicht mehr.
- **`PUT /keys/{provider}`:** wie heute, jetzt immer mit Prüfer (Code in `identity/keys.py` steht schon): nur `valid`
  wird gespeichert. Die Grenzen aus M5-45 (5 je Konto und Stunde, 60 über alle) zählen weiter **vor** der Prüfung.
- **`GET /keys`:** je Zeile prüft `api` neu, wenn `status` `unchecked` ist (Zeilen aus M5-45) oder `checked_at` älter
  als 6 h, **und** der letzte Versuch älter als 10 min (G5). Synchron mit 5 s Zeitlimit je Prüfung; mehrere Anbieter
  nebeneinander. Dafür öffnet `GET /keys` die Zeile (bisher nie, M5-45 §9b): nur im Speicher des Aufrufs, nie im Cache.
- **Ungültig:** Zeile löschen und Audit `key_rejected` mit dem Anbieter in **einer** Transaktion; die Antwort meldet den
  Anbieter als `none` (G11 zum Hinweis an den Nutzer).
- **Gültig:** `status = valid`, `checked_at = now()`. **Nicht erreichbar:** nichts am Status, nur der Versuch zählt (G5).
- **Abgelaufen:** Eine Zeile mit `expires_at` in der Vergangenheit wird nicht geprüft; sie meldet `expired` und wird
  wie bisher von der Aufräumrunde gelöscht.
- **Mehrere Instanzen:** Die Sperre von 10 min liegt in Postgres (`UPDATE … WHERE tried_at < now() - 10 min RETURNING`),
  so prüft auch bei zwei `api` nur eine (G5, Option 1).
- **Keine Prüfung ohne den Nutzer:** nur in `PUT` und `GET` des angemeldeten Kontos; die Aufräumrunde prüft nichts.
- **Frontend (PR 2):** Texte nach `docs/ui/leitfaden.md` §2: nach `PUT` „Key stored.“ statt „… not checked yet“; Schloss
  `lock-open` mit „Key for <provider> is valid“; `422` „Key rejected by <provider>“ im Formular, ohne Feld; `503` „The key
  can't be checked at <provider> right now. Try again later.“; der Hinweis aus G11. `unchecked` bleibt als Zustand für
  Zeilen aus M5-45, bis `GET` sie prüft.

---

## 6. Fehler, Logs, Fangwerte

- **Fehlertexte nach außen:** nur die festen Texte aus §4.2 und §5; nie Auszug der Quelle, Key-ID, Signatur, URL mit
  Query, Pfad des Prüfobjekts.
- **Filter am Root-Logger** (`adr/0034` §5.5, M5-45 §11): Solange ein `Credential` in einem Lesevorgang oder einer
  Prüfung aktiv ist, ersetzt ein Filter an den Handlern seine Werte in Nachricht, Argumenten und Traceback durch
  `[credential]`. Liste der aktiven Werte im Speicher des Prozesses, eingetragen und ausgetragen in einem
  Kontextmanager von `readers`; leer, wenn nichts aktiv ist. Er ist das Netz unter dem Netz: Die Tests verlangen, dass
  der Fangwert auch **ohne** Filter nicht auftaucht (Test mit abgeschaltetem Filter).
- **Fangwert-Tests** mit `backend/tests/canaries.py` (alle Schreibweisen), Logger auf `DEBUG` samt `rasterio` und
  `earthx.gateway`:

| Weg | geprüft |
|---|---|
| `gateway.get` signiert: `206`, `403` mit Fangwert in `<Message>`, `403` ohne Code, `500`, Zeitüberschreitung, `302` auf fremden Host, `301` mit S3-`<Endpoint>` | Ausnahme samt `__cause__`/`__context__` und `traceback.format_exception`, Logzeilen, `GatewayResponse`; der fremde Host bekam keine Anfrage mit `Authorization` oder `x-amz-*` |
| Signatur gegen einen Host ohne `credential`, eines anderen Anbieters, mit Query | still unsigniert, Logfeld `gateway_signed=false` |
| Lesevorgang mit Key (G1) in **zwei Fäden mit zwei Fangwerten**, je eine eigene und eine gemeinsame Datei; der Fixture-Server prüft jede Signatur gegen das Secret des Keys, dem die Datei gehört, und lehnt den anderen ab | keine Anfrage mit dem falschen Key, kein Fangwert in der Meldung des anderen Fadens, in Optionen von `rasterio.Env` nach dem Ende, im Logger von GDAL; danach ein Lesevorgang ohne Key auf denselben Pfad: abgelehnt bzw. ohne Nachweis |
| Weiterleitung beim Lesen mit Key auf einen fremden Host (`302` und S3-XML) | wie oben; der fremde Host sah keinen Nachweis, ein späterer Lesevorgang geht wieder an den Key-Host |
| Prüfweg: alle Zeilen aus §4.2 | Rückgabe, Antworten von `api`, Audit, Zeilen in `identity.user_key` |
| `PUT`, `GET` mit Neuprüfung, Löschen nach `invalid`, `DELETE`, Export, Fehler mitten in der Prüfung (`monkeypatch`) | Antworten und Kopfzeilen, Logs, `database_text` aller Schemata |
| Provenienz und Hashes | `Credential` lässt sich nicht in Rezept, Auswahl-ID, Hash der Kachel oder Provenienz bringen: `json.dumps`, `pickle.dumps`, `copy.deepcopy`, `hash` auf Werte scheitern bzw. geben nichts preis; `repr` in einem f-String nur `Credential(<provider>)` |

- **Gegenprobe** wie in M5-45: ein eingeschobenes `LOGGER.info(secret)` lässt den Test scheitern; danach zurück.

---

## 7. Gesamtprobe mit S3-Fixture-Dienst (G7, G8)

### 7.1 Aufbau (Vorschlag)

- Overlay `deploy/probe/compose.keys.yaml` (aus M5-45) bekommt einen Dienst `s3`: **Silo** (`pgsty/silo`, dieselbe
  Fassung per Digest wie `deploy/pgbackrest/compose.check.yaml`), nur im internen Netz `probe`, Alias
  `data.probe.invalid`, kein Port nach außen, kein Netz mit Weg nach außen.
- TLS: ein Einmal-Schritt (Image der Probe, ohne Netz) erzeugt ein selbst signiertes Zertifikat für
  `data.probe.invalid` in ein Volume des Projekts (wie `certs` im WAL-Test); `api` vertraut ihm nur über den Schalter
  aus G8.
- Ein Einmal-Schritt `s3-setup` legt mit `mc` im Container von Silo einen Bucket, ein Prüfobjekt (1 KiB Zufall) und zwei
  Nutzer mit Leserecht an, deren Key-ID und Secret **erkennbar unechte Fangwerte im Repo** sind (z. B. Key-ID
  `AKIAPROBEGUELTIG0001`, Secret `probe-gueltig-secret-0000-0000`; zweiter Nutzer `…0002`). Das Root-Passwort von Silo
  ist ein Wegwerfwert unter `$out\probe`, nie angezeigt.
- `prepare.py` (M5-45) trägt beim Anbieter `probe` Region, Prüfobjekt und `credential` für `data.probe.invalid` ein.
- Neue Schritte des Skripts: `stack-probe.ps1 -Action step -Step <name>` ruft den Dienst `step-<name>` des Overlays
  (Profil `setup`, im Netz `probe`): `revoke` (zweiter Nutzer in Silo gelöscht, `checked_at` und letzter Versuch aller Keys
  um 7 h zurück), `outage` (Silo gestoppt, beide Zeiten zurück), `restore` (Silo wieder an). So sieht Otto Neuprüfung und
  Löschen, ohne 6 h zu warten; die Fristen im Code bleiben fest.

### 7.2 Browser-Schritte (Entwurf, endgültig mit PR 2)

| # | Otto tut | erwartet |
|---|---|---|
| N1 | registrieren wie D2 (M6-35 §10.2), Data catalogue, „Unlock“ bei „Probe keyed dataset“, Key-ID `AKIAPROBEUNBEKANNT01` mit beliebigem Secret | „Key rejected by Probe Space Agency“; nichts gespeichert, Schloss zu |
| N2 | erster gültiger Nutzer (…0001) | „Key stored.“; Schloss offen, „Key for Probe Space Agency is valid“ |
| N3 | Seite neu laden | Status gültig, keine neue Prüfung (Silo-Log: keine neue Anfrage; Zählung im Endblock) |
| N4 | „Remove key“, dann zweiter gültiger Nutzer (…0002) | gültig |
| N5 | Block `m5-46-keys-revoke`, dann Seite neu laden | Schloss zu, „Needs a key from Probe Space Agency“, Hinweis nach G11; Panel „Account“ ohne Abschnitt „Keys“ |
| N6 | erster Nutzer erneut, gültig; Block `m5-46-keys-outage`, Seite neu laden | Status bleibt gültig (nicht erreichbar löscht nicht) |
| N7 | Block `m5-46-keys-restore`; sofort neu laden, dann erneut „Unlock“ mit Secret mit Tippfehler | keine zweite Prüfung binnen 10 min; „Key rejected …“, der gespeicherte Key bleibt (die Eingabe ersetzt erst bei Erfolg) |
| N8 | „Delete account“ | `/keys` antwortet `401` |

Endblock wie `m5-45-keys-end`, dazu: die Fangwerte in den Logs von `api`, `auth`, `proxy` (nicht in denen von Silo, das
ist die Quelle) und in der Datenbank; Zahl der Anfragen an Silo je Schritt aus dessen Log (nur Zahlen); Audit
`key_rejected` genau dreimal (N1, N5, N7); `identity.user_key` 0 Zeilen.

### 7.3 Blöcke (Entwurf, Marker und PR-Nummer mit PR 2)

`m5-46-keys-start` (wie `m5-45-keys-start`, dazu Silo und Zertifikat), `m5-46-keys-revoke`, `m5-46-keys-outage`,
`m5-46-keys-restore`, `m5-46-keys-end`. Jeder Kopf nennt die Ausnahme (F7, 18.12.2026) und nach G7 die Erweiterung um
das Image von Silo.

---

## 8. Dateien, Tests, Schnitt

### 8.1 Dateien

| Datei | Änderung | PR |
|---|---|---|
| `backend/earthx/readers/credential.py` (neu) | `Credential`, aktive Werte, Filter am Root-Logger | 1 |
| `backend/earthx/gateway/sigv4.py` (neu, nach G2) | Signatur V4 | 1 |
| `backend/earthx/gateway/policy.py`, `client.py`, `errors.py`, `__init__.py` | `key_hosts`, `S3Signing`, erster Hop, Code statt Auszug, Logfeld | 1 |
| `backend/earthx/gateway/gdal.py` | `CPL_CURL_VERBOSE`, `CPL_DEBUG` aus für Key-Lesevorgänge | 1 |
| `backend/earthx/readers/keyed.py` (neu, nach G1) | Opener über `gateway`, Abbildung der Fehler | 1 |
| `backend/earthx/readers/key_check.py` (neu) | Prüfweg | 1 |
| `backend/earthx/catalog/providers.py`, `hosts.py` bzw. Bau der `Policy` | Felder nach G3, `credential` → `key_hosts` | 1 |
| `backend/earthx/catalog/migrations/060_…sql`, `down/` (nach G5) | Spalte des letzten Versuchs, additiv | 2 |
| `backend/earthx/identity/keys.py`, `store.py` | Neuprüfung, Sperre, Löschen bei `invalid` | 2 |
| `backend/earthx/api/keys_route.py`, `main.py` | Prüfer einsetzen | 2 |
| `frontend/src/userKeys.ts`, `components/DataCatalogue.tsx`, `AccountPanel.tsx`, Tests, `e2e/data-catalogue.cjs` | Texte §5 | 2 |
| `deploy/probe/compose.keys.yaml`, `deploy/probe/keys/*`, `scripts/stack-probe.ps1` | Silo, Schritte (§7) | 2 |
| `backend/tests/…` | §6 und Fixture-Server (TLS mit `cryptography`, Signaturprüfung mit `botocore` als unabhängigem Orakel) | 1, 2 |
| `docs/…` | `adr/0034` Nachtrag (§5.4 GDAL-Befund, §6.1 Prüfweg), `KLAERUNGEN` B8 (Nachtrag nur, falls G1 = 1 den Weg von GDAL ändert), `architekturplan.md` 6.5, Leitfaden, Log, dieser Plan | 1, 2 |

### 8.2 Tests (Fehlerfälle, falsche Eingaben, zweckfremde Nutzung)

Neben §6: `Policy` mit `key_hosts` für einen Host außerhalb der Allowlist (Fehler beim Bau), Anbieter leer;
`S3Signing` mit leeren oder zu langen Werten; Signatur gegen botocore für Pfade mit Leerzeichen, `+`, `%`, Unicode,
doppeltem `/`; Uhrzeit an der Tagesgrenze; Region mit falscher Form; `providers.yaml` mit den neuen Feldern (leer, Query,
Schema, `..`, zu lang); Opener bei kurzer Antwort, falschem `Content-Range`, `200` statt `206` (ganze Datei abgelehnt),
Größe 0; Prüfweg bei Antwort ohne Body, mit 10 MB Body, mit XML-Entität; `GET /keys` mit zwei Anbietern, einer
`invalid`, einer `unavailable`; gleichzeitige `GET` in zwei Tasks (eine Prüfung); `DELETE` während einer Prüfung.

### 8.3 Läufe in der Sitzung

Nacheinander, Pfade sortiert, nie zwei Läufe gleichzeitig: die neuen und geänderten Tests unter
`backend/tests/earthx/gateway/`, `backend/tests/earthx/readers/`, `backend/tests/catalog/`,
`backend/tests/earthx/identity/`, `backend/tests/integration/` (Keys, Fangwerte, Schema, Migrationen),
`backend/tests/earthx/test_no_outbound_outside_gateway.py`, `backend/tests/test_module_boundaries.py`; bei Dateien unter
`deploy/` immer auch `backend/tests/test_deploy_setup.py` und `test_deploy_probe.py`; `test_plans_layout.py`,
`test_decision_log_format.py`; `ruff check backend`; `PYTHONPATH=backend lint-imports --config .importlinter`; im
Frontend `npx tsc -b --pretty false`, `npm run lint`, Vitest der geänderten Dateien, `e2e/data-catalogue.cjs`. Die volle
Suite prüft die CI.

### 8.4 Abhängigkeiten und `.github/`

- **Keine neue Abhängigkeit.** Signatur mit `hmac`/`hashlib` (G2 = 1) oder mit `botocore` (G2 = 2, steht schon in
  `requirements.txt`); TLS der Fixture-Server mit `cryptography` (direkt seit M5-45); `botocore` nur in Tests als Orakel.
  Silo ist ein Image der Probe, kein Paket.
- **Nichts unter `.github/`:** Die Fixture-Server laufen in `pytest` ohne Docker; die Probe läuft nur bei Otto.

### 8.5 Schnitt

| PR | Inhalt | Richtwert [A] |
|---|---|---|
| **PR 1** | `Credential`, `gateway` (Key-Hosts, Signatur, erster Hop, Code statt Auszug, Log), Lesevorgang mit Key (G1), Prüfweg als Funktion in `readers`, Felder in `providers.yaml` (G3), Filter am Root-Logger, Fangwert-Tests T7/T8, Messung Opener gegen `/vsicurl/`, Doku-Nachträge | Code ~450, Tests ~700 |
| **PR 2** (zweiter `claude/`-Branch) | Prüfer in `api`, Neuprüfung, Sperre, Löschen bei `invalid` (Migration nach G5), Frontend-Texte, Probe mit Silo und Schritten, Blöcke, Browser-Schritte N1–N8 | Code ~350, Tests ~450 |

Beide über dem Richtwert 400; die Tests machen den Großteil aus.

---

## 9. Fragen an Otto

**G1 — Wie liest GDAL Dateien auf Key-Hosts?** `/vsis3/` folgt einer S3-Weiterleitung mit `<Endpoint>` zu jedem Host,
signiert dort neu und merkt sich den Endpunkt prozessweit je Bucket; ein Schalter fehlt (§2).
1. **Opener über `gateway`:** GDAL liest Key-Hosts über ein Dateiobjekt von rasterio, jede Bereichsanfrage geht
   signiert über `gateway`; GDAL öffnet keine Verbindung zu Key-Hosts und kennt das Secret nicht. Muster `GatewayStore`
   (Zarr). Preis: kein GDAL-Bereichscache für Key-Daten, kein paralleles Lesen; PR 1 misst und meldet **(Empfehlung)**
2. `/vsis3/` wie in `adr/0034`, dazu ein kleiner CONNECT-Proxy von `gateway` im Prozess (`GDAL_HTTP_PROXY` je
   Lesevorgang), der nur Key-Hosts des Anbieters über geprüfte Adressen durchlässt. Key-ID geht nie an einen fremden
   Host; nach einer bösen Weiterleitung scheitern Lesevorgänge dieses Buckets bis zum Neustart des Prozesses
3. `/vsis3/` wie in `adr/0034`, Lücke dokumentiert bis zum Egress-Proxy in M6; der Test markiert die S3-Weiterleitung
   als bekannte Lücke

**G2 — Signatur V4 in `gateway`?**
1. Eigener Code in `gateway/sigv4.py` mit `hmac`/`hashlib` (rund 80 Zeilen), in den Tests gegen botocore als Orakel
   geprüft; das Kind eines Laufs lädt kein botocore **(Empfehlung)**
2. Signierer von botocore in `gateway` (erlaubt nach `.importlinter`, `http-only-in-gateway`); mehr Speicher je Prozess,
   der Kern liest künftig über botocore

**G3 — Prüfweg in `providers.yaml`?** Heute heißt er `s3_head` und hat weder Region noch Prüfobjekt.
1. Umbenennen in `s3_range` (nur der Name; `providers.yaml` ist leer); neue Pflichtfelder `s3_region` und
   `check_object` (`<bucket>/<schlüssel>`, Pfad-Stil, ohne Query, ohne `..`), Prüfobjekt am ersten Key-Host; echte
   Werte mit M5-47 **(Empfehlung)**
2. Name `s3_head` bleiben lassen, Felder wie 1
3. Felder erst mit M5-47; M5-46 prüft nur mit Fixture-Anbietern im Test

**G4 — Wertung der Antworten der Prüfung?**
1. Wie §4.2: nur `InvalidAccessKeyId` und `SignatureDoesNotMatch` sind ungültig (löschen); `AccessDenied`, anderer oder
   kein Code, `401`, `400`, `404`, `429`, `5xx`, Zeit und Netz sind „nicht erreichbar“ (nicht speichern bzw. behalten, Log).
   Dazu Messpunkt für dich: Code bei einem **abgelaufenen** Key **(Empfehlung)**
2. Wie 1, aber `AccessDenied` gilt auch als ungültig
3. Jedes `401`/`403` gilt als ungültig

**G5 — Sperre „eine Prüfung je Key und 10 min“, auch wenn die Prüfung nicht durchkam?**
1. Migration 060 (additiv): Spalte `check_tried_at` in `identity.user_key`; die Sperre zählt jeden Versuch, gesetzt mit
   einem bedingten `UPDATE`, damit von mehreren `api` nur eine prüft **(Empfehlung)**
2. Ohne Migration: Sperre nur über `checked_at`; ist die Quelle nicht erreichbar, prüft jedes `GET /keys` erneut
3. Ohne Migration: Sperre im Speicher je Prozess (bei mehreren Instanzen ungenau)

**G6 — Auszug der Antwort in `UpstreamError`?**
1. Weg für signierte Anfragen und jede Anfrage an einen Key-Host, ersetzt durch den geprüften S3-Code; sonst bleibt der
   Auszug wie heute (`adr/0034` §5.5) **(Empfehlung)**
2. Weg für alle Anfragen (ändert Meldungen von Harvest, Suche und Linkprüfung)

**G7 — S3-Fixture-Dienst der Probe?**
1. Silo (`pgsty/silo`, Digest wie im WAL-Test) im Netz `probe`; dafür erweiterst du die Ausnahme F7 um Ziehen und
   Entfernen genau dieses Images im Projekt `earthx-stack-probe` **(Empfehlung)**
2. Eigener kleiner S3-Fixture-Server in Python (derselbe wie in den Tests) im Image `earthx-stack-probe-*`; bleibt in der
   Ausnahme, prüft Signaturen aber mit unserem eigenen Testcode
3. Kein Gegenüber; Browser-Schritte nur für `503` „can't be checked“

**G8 — Zwei Schalter der Probe in `gateway`** (ein Dienst im Docker-Netz hat eine private Adresse und ein eigenes
Zertifikat)?
1. `EARTHX_GATEWAY_PROBE_HOSTS`: nur Hosts unter `.invalid` dürfen auf private Adressen auflösen; dazu
   `EARTHX_GATEWAY_PROBE_CA_FILE` als zusätzliches Vertrauen nur für diese Hosts. Ohne beide Variablen unverändert; ein
   Host außerhalb `.invalid` ist ein Startfehler; ein Test verlangt, dass `compose.prod.yaml` und `docker-compose.yml`
   sie nie setzen **(Empfehlung)**
2. Keine Schalter; die Probe ersetzt in `api` den Prüfer durch einen Prüfer ohne `gateway` (zeigt den Ablauf, nicht den
   Weg)
3. Wie G7 Option 3

**G9 — Durchreichung in `access` jetzt oder mit den Kacheln?**
1. M5-46 baut `Credential`, den Lesevorgang in `readers` und den Prüfweg; den Parameter in `access` bringt M5-47 mit der
   Kachel, die ihn braucht (kein ungenutzter Parameter) **(Empfehlung)**
2. Schon jetzt in `access.tiles` und `access.mosaic_tiles` als Parameter ohne Aufrufer mit Key

**G10 — Schnitt und Branches?**
1. PR 1 auf diesem Branch im selben Draft-PR wie der Plan (wie M5-45); PR 2 auf einem zweiten `claude/`-Branch, abgezweigt
   von PR 1 **(Empfehlung)**
2. Plan-PR allein; PR 1 und PR 2 je auf einem eigenen neuen `claude/`-Branch

**G11 — Was sieht der Nutzer, wenn `GET /keys` seinen Key als ungültig löscht?**
1. Die Antwort meldet den Anbieter einmal als `none` mit `"rejected": true`; das Formular zeigt dann „Key rejected by
   <provider>. Enter a new one.“, das Schloss danach „Needs a key from <provider>“ (`adr/0034` §6.3) **(Empfehlung)**
2. Nur `none`, ohne Hinweis

---

## 9a. Antworten (Otto, 19.12.2026)

**G1–G11 = 1** (Empfehlung), mit diesen Ergänzungen:

- **G1:** PR 1 prüft, ob der Opener über `rasterio.abc.MultiByteRangeResourceContainer` mehrere Bereiche in einer
  Anfrage holen kann (rasterio 1.5.2). Die Messung Opener gegen `/vsicurl/` (Anfragen, Bytes und Zeit je Kachel am
  Fixture-Server) steht im Bericht. Liegt der Opener um mehr als das Doppelte darüber, meldet PR 1 das vor dem Merge,
  mit G1 Option 2 als Ausweg. **Kein gemeinsamer Bereichscache für Key-Daten in M5-46.**
- **G2:** Der eigene Signierer wird zusätzlich gegen die offiziellen Testvektoren von AWS SigV4 geprüft, soweit sie ohne
  Netz verfügbar sind (etwa aus botocore), nicht nur gegen botocore als Orakel.
- **G4:** Den Code eines abgelaufenen CDSE-Keys misst Otto selbst vor M5-47. Bis dahin gilt die Tabelle aus §4.2.
- **G7:** Otto erweitert die Ausnahme F7 (`docs/lokale-pruefung.md`, „Gesamtprobe“): Laden und Entfernen genau des
  Silo-Images per Digest wie im WAL-Test, nur im Projekt `earthx-stack-probe` (eingetragen mit „Otto 19.12.2026“).
- **G8:** Zusätzlich bricht `deploy/check-secrets.sh` mit `FAIL` ab, wenn `EARTHX_GATEWAY_PROBE_HOSTS` oder
  `EARTHX_GATEWAY_PROBE_CA_FILE` in `compose.env` oder in der Umgebung am Server gesetzt sind. `gateway` schreibt beim
  Start eine Warnzeile, wenn einer der Schalter aktiv ist (nur der Name des Schalters, kein Wert). Gebaut mit PR 2, weil
  die Schalter nur der Probe dienen.

---

## 10. Bericht PR 1 (19.12.2026)

PR 1 liegt im Draft-PR [#595](https://github.com/oscipal/earthX/pull/595) neben dem Plan (G10 = 1). PR 2 (Prüfung in `api`
und `identity`, Migration 060, Frontend, Probe mit Silo, G8) folgt auf einem zweiten `claude/`-Branch.

### 10.1 Gebaut

| Teil | Datei | Stand |
|---|---|---|
| Signatur V4 (G2 = 1) | `backend/earthx/gateway/sigv4.py` | eigener Code mit `hmac`/`hashlib`; `S3Signing` mit `repr` nur des Anbieters, nicht picklebar, nicht kopierbar |
| Key-Hosts, erster Hop, Code statt Auszug | `gateway/policy.py`, `client.py`, `errors.py` | `Policy.key_hosts`; `get`/`head`/`download(signing=…)`; Logfeld `gateway_signed`; `UpstreamError.code` |
| Key-Hosts aus `hosts.yaml` | `api/dependencies.py` (`policy_from_registry`) | `credential` → `key_hosts`, nur für Hosts der Allowlist |
| `providers.yaml` (G3 = 1) | `catalog/providers.py`, `providers.yaml`, `deploy/probe/keys/prepare.py` | `s3_range`, `s3_region`, `check_object`; Prüfobjekt am ersten Key-Host (`check_host`, `check_url`) |
| `Credential`, Schutz im Log | `readers/credential.py` | wie §3.1; Schutz siehe 10.3 |
| Lesevorgang mit Key (G1 = 1) | `readers/keyed.py` | Opener über `gateway`, `MultiByteRangeResourceContainer`, Fehler nur als `KeyedReadFailed(kind)` |
| Prüfweg | `readers/key_check.py` | `GET` `bytes=0-0`, ein Versuch, 5 s; Wertung nach §4.2 |

### 10.2 Mehrere Bereiche in einer Anfrage (G1, Ergänzung Otto)

rasterio 1.5.2 setzt den Rückruf für Mehrfachbereiche nur, wenn der Opener eine `MultiByteRangeResourceContainer` ist;
dann übergibt GDAL die Blöcke einer Leseoperation zusammen an `get_byte_ranges` (gemessen: ein Fenster über drei
Blockreihen kommt als ein Aufruf mit drei Bereichen, Test `test_gdal_hands_its_blocks_over_together`). S3 beantwortet
je Anfrage nur **einen** Bereich. Der Opener legt deshalb Bereiche, die höchstens 16 KiB auseinander liegen, zu einer
Anfrage zusammen (höchstens 4 MiB) und schickt die übrigen gleichzeitig über `gateway`. Mehrere getrennte Bereiche in
**einer** Anfrage gibt es bei S3 nicht.

Ein Fehler in `get_byte_ranges` geht über rasterio als ausgedruckter Traceback nach `stderr`; darum trägt jede Ausnahme
dort nur den festen Text von `KeyedReadFailed` (Test mit `capfd`).

### 10.3 Abweichungen vom Plan

- **Größe und Kopf in einer Anfrage:** Statt `bytes=0-0` für die Größe und danach den Kopf holt das Öffnen sofort die
  ersten 16 KiB; `Content-Range` nennt die Größe. Spart eine Anfrage je Kachel (die erste Messung lag sonst auch bei
  den Anfragen über dem Doppelten). Der Prüfweg bleibt bei `bytes=0-0`.
- **Schutz im Log:** nicht als Filter an den Handlern (§6), sondern in `logging.Logger.makeRecord`: Dort erhält jeder
  Datensatz auch seine `extra`-Felder, und Handler, die später dazukommen (Test, Uvicorn), sind mit erfasst. Ein
  Traceback geht dann nur als bereinigter Text mit (`exc_text`, im JSON-Log `exc_redacted`).
- **GDAL-Optionen:** `CPL_CURL_VERBOSE=NO`, `CPL_DEBUG=OFF`, `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR` stehen in
  `readers.keyed` (`KEYED_GDAL_OPTIONS`), nicht in `gateway/gdal.py`: GDAL verbindet sich für Key-Hosts nicht selbst,
  die Optionen von `/vsicurl/` gelten dort nicht.
- **Ein Faden je Datensatz:** rasterio findet den Opener im Kontext des Fadens, der öffnet. Ein Datensatz aus
  `keyed_dataset` wird in diesem Faden gelesen; das ist für die Kachel in M5-47 zu beachten.
- **Fehler und `__context__`:** `KeyedReadFailed` wird außerhalb des `except` geworfen und hat keinen `__cause__`. Weil
  `keyed_dataset` ein Kontextmanager ist, kann Python die Ausnahme aus dem Körper des `with` als `__context__` anhängen;
  der Traceback zeigt sie nicht (`__suppress_context__`), und sie enthält selbst nichts (Fehler von `gateway` ohne
  Auszug, GDAL kennt weder URL noch Key). Die Tests prüfen die ganze Kette.

### 10.4 Messung Opener gegen `/vsicurl/` (G1)

Aufbau: `backend/tests/earthx/readers/measure_keyed_cost.py` (kein Test, Aufruf aus `backend/` mit
`python -m tests.earthx.readers.measure_keyed_cost`). Eine synthetische COG (2048 px, Blöcke 256 px, drei Übersichten),
derselbe S3-Fixture-Server auf der Loopback-Adresse für beide Wege; der Opener über `gateway` mit Key, `/vsicurl/`
ohne Key mit den Kacheloptionen aus `gateway.gdal`. Je Kachel der Median aus sechs Lesevorgängen, rio-tiler `tile`.
**kalt:** eine Datei, die noch niemand gelesen hat. **warm:** `/vsicurl/` hat den Kopf derselben Datei schon gelesen
(sein Cache im Prozess); der Opener hat keinen solchen Zustand (G1: kein gemeinsamer Bereichscache), für ihn ist warm
gleich kalt.

| Kachel z/x/y | kalt `/vsicurl/` Anfr. / Bytes / ms | kalt Opener | warm `/vsicurl/` | warm Opener |
|---|---|---|---|---|
| 12/2048/2046 | 4 / 163 840 / 19,7 | 3 / 120 368 / 25,3 | 2 / 131 072 / 14,1 | 3 / 120 368 / 27,7 |
| 12/2049/2046 | 3 / 262 144 / 14,8 | 2 / 224 325 / 21,6 | 1 / 229 376 / 12,6 | 2 / 224 325 / 21,1 |
| 12/2048/2047 | 3 / 98 304 / 17,2 | 2 / 68 368 / 19,6 | 1 / 65 536 / 11,7 | 2 / 68 368 / 18,7 |
| 12/2049/2047 | 3 / 147 456 / 13,5 | 2 / 120 343 / 22,9 | 1 / 114 688 / 12,1 | 2 / 120 343 / 22,6 |
| 11/1024/1023 | 3 / 98 304 / 16,6 | 2 / 60 105 / 24,3 | 1 / 16 384 / 12,6 | 2 / 60 105 / 20,6 |
| 10/512/511 | 3 / 49 152 / 19,3 | 2 / 60 105 / 28,6 | 1 / 16 384 / 15,0 | 2 / 60 105 / 21,2 |

**Verhältnis Opener zu `/vsicurl/`:**

| | Anfragen | Bytes | Zeit |
|---|---|---|---|
| kalt | 0,67–0,75× (weniger) | 0,6–1,2× | 1,1–1,7× |
| warm | 1,5–2,0× | 0,9–1,05× bei vollen Kacheln, **3,7×** bei Übersichtskacheln | 1,4–2,0× |

**Ergebnis:** Über dem Doppelten liegt **ein** Wert: die Bytes warmer Übersichtskacheln (60 KB statt 16 KB), weil der
Opener je Kachel den Kopf (16 KiB) neu holt und `/vsicurl/` ihn samt den kleinen Übersichtsblöcken im Prozess hält.
Anfragen liegen warm genau beim Doppelten, die Zeit knapp darunter. Am echten Netz zählt jede Anfrage mit einer
Umlaufzeit; eine Kachel mit Key kostet warm also eine Umlaufzeit mehr als ohne Key. Die Zeiten hier sind Loopback und
nur untereinander vergleichbar.

**Meldung nach G1 (vor dem Merge):** Der Ausweg wäre G1 Option 2 (`/vsis3/` hinter einem CONNECT-Proxy von `gateway`),
der den Prozesscache von GDAL wieder nutzt, aber §2 nur abmildert: Nach einer bösen Weiterleitung scheitern die
Lesevorgänge des Buckets bis zum Neustart. Innerhalb von G1 = 1 gäbe es zwei kleinere Wege, die beide Ottos
Entscheidung brauchen: (a) ein Kopfcache je Nutzer und Datei für die Dauer einer Kartensitzung (kein gemeinsamer
Cache, aber ein Cache); (b) eine kleinere erste Anfrage (etwa 4 KiB) bei Übersichtskacheln. Empfehlung [A]: bei G1 = 1
bleiben und die Kosten mit dem ersten echten Datensatz in M5-47 messen (Kacheln am echten Netz), dann über (a)
entscheiden.

**Entscheidung Otto (20.12.2026):** Wir bleiben beim Opener (G1 = 1), kein Wechsel auf Option 2. Folgen für M5-47:

1. **Kopfcache für Key-Lesevorgänge** im Prozess, hinter der Key-Prüfung (C1a, `adr/0034` §7.1): Schlüssel ist die
   Datei plus ihr ETag, die Lebensdauer ist kurz, und der Cache hält nichts außer dem Kopf.
2. **Messung mit echten Daten:** Otto misst Opener gegen `/vsicurl/` lokal mit echten Daten, bevor über einen Ausweg
   entschieden wird.

**Nachtrag (Otto, 22.12.2026, M5-47 Lauf 4):** Der Ausweg G1 Option 2 entfällt. Mit echten Daten von CDSE ist der
Opener kalt schneller als `/vsicurl/` bei gleich vielen Anfragen; die Warmwerte von `/vsicurl/` kommen aus dem Cache von
GDAL und sind nicht vergleichbar (`docs/plans/m5/m5-47-kacheln-mit-key.md` §9.3, H29). Es bleibt bei G1 = 1.

### 10.5 Läufe in der Sitzung

Nacheinander, nie zwei gleichzeitig (Ergebnis im PR-Text): die neuen und geänderten Tests unter
`backend/tests/earthx/gateway/`, `backend/tests/earthx/readers/`, `backend/tests/catalog/test_user_keys.py`,
`backend/tests/earthx/api/test_registry_policy.py`, `backend/tests/integration/test_user_key_routes.py`,
`backend/tests/earthx/test_no_outbound_outside_gateway.py`, `backend/tests/test_module_boundaries.py`,
`backend/tests/test_deploy_probe.py`, `backend/tests/test_deploy_setup.py` (wegen `deploy/probe/keys/prepare.py`),
`test_plans_layout.py`, `test_decision_log_format.py`; `ruff check backend`; `lint-imports`. Die volle Suite prüft die CI.

### 10.6 Prüfblöcke

PR 1 hat **keinen** Prüfblock für Otto: Es ändert nichts, was die Gesamtprobe oder ein Dienst zeigt (`providers.yaml`
bleibt leer, `api` prüft noch nicht). Die Blöcke `m5-46-keys-*` und die Browser-Schritte N1–N8 kommen mit PR 2 (§7).


---

## 11. Bericht PR 2 (20.12.2026)

PR 2 liegt auf dem zweiten Branch `claude/m5-46-key-check-1797772412`, abgezweigt von `main` nach dem Merge von PR 1
(#595), im Draft-PR [#598](https://github.com/oscipal/earthX/pull/598).

### 11.1 Gebaut

| Teil | Datei | Stand |
|---|---|---|
| Sperre der Prüfung (G5 = 1) | `catalog/migrations/060_key_check_tried.sql` (mit `down/`) | Spalte `check_tried_at` in `identity.user_key`, additiv |
| Prüfung bei `PUT` und `GET` (§5) | `identity/keys.py`, `identity/store.py` | `PUT`: gültig speichern, ungültig `422` „Key rejected by <provider>“ mit Audit `key_rejected`, sonst `503`; `GET`: neu prüfen nach 6 h, je Key höchstens alle 10 min über ein bedingtes `UPDATE`; ungültig löscht die Zeile mit Audit in einer Transaktion und meldet einmal `"rejected": true` (G11) |
| Prüfer in `api` | `api/key_checker.py`, `api/main.py` | baut den `Credential` aus den Werten von `identity` und ruft `readers.key_check` mit dem Gateway von `api`; Log `key checked` nur mit Anbieter, Grund und Ergebnis |
| Schalter der Probe (G8 = 1 mit Ergänzung) | `gateway/policy.py`, `resolver.py`, `checks.py`, `client.py` | `EARTHX_GATEWAY_PROBE_HOSTS` (nur Hosts unter `.invalid`, sonst Startfehler), `EARTHX_GATEWAY_PROBE_CA_FILE` (nur mit Hosts); Warnzeile je Schalter beim ersten Bau einer Policy, nur mit dem Namen |
| Abbruch am Server (G8) | `deploy/check-secrets.sh` | `FAIL`, wenn einer der Schalter in der Umgebung oder in `compose.env` steht |
| Texte (§5, G11) | `frontend/src/userKeys.ts`, `components/DataCatalogue.tsx`, `docs/ui/leitfaden.md` | „Key stored.“, `422`, `503`, Hinweis nach G11 |
| Gesamtprobe (G7 = 1) | `deploy/probe/compose.keys.yaml`, `deploy/probe/keys/*`, `scripts/stack-probe.ps1`, `docs/lokale-pruefung.md` | Silo als `data.probe.invalid`; Schritte nach `steps.psd1`; `check-keys` zählt die Prüfungen |

### 11.2 Abweichungen vom Plan

- **Vertrauen der Probe (G8):** `EARTHX_GATEWAY_PROBE_CA_FILE` ist für die Hosts der Probe das **einzige** Vertrauen,
  nicht ein zusätzliches neben dem System: Ein Zertifikat, das nicht von der Datei kommt, scheitert dort. Für alle anderen
  Hosts bleibt alles wie bisher. Private Adressen sind für Hosts der Probe erlaubt, Loopback, Link-Local, Multicast und
  reservierte Adressen weiter nicht.
- **Warnzeile (G8):** `gateway` schreibt sie, wenn eine Policy mit einem aktiven Schalter entsteht, einmal je Schalter und
  Prozess. In `api` geschieht das beim Start (`policy_from_registry`).
- **Zählung der Prüfungen (§7.2):** nicht aus dem Log von Silo, sondern aus den Zeilen `key checked` von `api` (Ergebnis
  und Grund, ohne Wert). Das Audit `key_rejected` lässt sich am Ende nicht zählen: N8 löscht das Konto und mit ihm seine
  Audit-Zeilen (adr/0043). Die Integrationstests prüfen das Audit.
- **Fangwerte der Nutzer von Silo:** Die Secrets enden auf `…0001` und `…0002`, nicht auf `…0000` wie im Entwurf §7.1.
- **Schritte der Probe:** Statt eines Dienstes je Schritt liest das Skript `deploy/probe/keys/steps.psd1` als Daten; ein
  Eintrag ist `run`, `stop` oder `start` mit einem Dienst des Overlays. `outage` stoppt den Dienst `s3`, `restore` startet
  ihn wieder (Daten bleiben im Volume). Beschrieben in `docs/lokale-pruefung.md`, „Schritte für Browser-Schritte“.
- **`mc` ohne `--insecure`:** Die Schritte in Silo vertrauen dem Zertifikat der Probe über den Ordner der CAs von `mc`.
- **Grenze der Eingaben:** N1, N2, N4, N6 und N7 sind fünf Eingaben in einer Stunde, genau die Grenze aus M5-45. Eine
  zusätzliche Eingabe ergibt „Too many tries“; dann nach einer Stunde weiter.

### 11.3 Lokale Prüfung (Gesamtprobe mit Overlay `keys` und Silo)

**Nachtrag 23.12.2026 (M5-47 PR 2):** Seit H22 und H23 wird ein unbekannter Key unbestätigt gespeichert, und ein
entfernter Nutzer von Silo löscht einen bestätigten Key nicht mehr. Für das Overlay `keys` gelten deshalb die Schritte
K1–K9 aus `docs/plans/m5/m5-47-kacheln-mit-key.md` §4.3; N1–N8 unten beschreiben den Stand von M5-46.

Voraussetzung: Zertifikat der Probe aus `m6-35-ca` (PR 581) vorhanden und vertraut. Die Probe erreicht keine Quelle:
`api` prüft die Keys an Silo im internen Netz der Probe unter `data.probe.invalid`, ohne Weg nach außen. Fangwerte zum
Eintippen, erkennbar unecht:

| Wofür | Key-ID | Secret |
|---|---|---|
| unbekannter Key (N1) | `AKIAPROBEUNBEKANNT01` | `probe-unbekannt-secret-0000-0000` |
| erster Nutzer von Silo (N2, N6, N7) | `AKIAPROBEGUELTIG0001` | `probe-gueltig-secret-0000-0001` |
| zweiter Nutzer von Silo (N4) | `AKIAPROBEGUELTIG0002` | `probe-gueltig-secret-0000-0002` |
| Tippfehler (N7) | `AKIAPROBEGUELTIG0001` | `probe-gueltig-secret-0000-0010` |

**Start** (wie `m5-45-keys-start`, dazu Silo mit Zertifikat, Bucket, Prüfobjekt und den beiden Nutzern):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 598 -Name m5-46-keys-start
```

<!-- local-check:m5-46-keys-start -->
```powershell
# M5-46 PR 2, Gesamtprobe mit Overlay keys und Silo (Plan 11.3): wie m5-45-keys-start; prepare-keys (ohne Netz)
# schreibt dazu ein Wegwerf-Zertifikat fuer data.probe.invalid in Volumes des Projekts. s3 ist Silo im internen Netz
# probe, ohne Port und ohne Weg nach aussen; nach dem up legt setup-keys Bucket, Pruefobjekt und die zwei Nutzer der
# Browser-Schritte an. api prueft Keys ueber gateway mit den zwei Schaltern der Probe (nur in compose.keys.yaml).
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-*, das Image
# pgsty/silo per Digest (wird geladen) und der Ordner probe-ca neben $out (hier nur gelesen). Eigene Volumes und Netze,
# kein Wert aus .env. Ottos Stack bleibt unberuehrt. Ende mit m5-46-keys-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys
```
<!-- /local-check -->

**Browser-Schritte N1–N8** (Chrome oder Edge, nach dem Start; App `https://earthx.localhost`, Basic Auth `probe` /
`probe`; Mailpit `http://127.0.0.1:18026`; Wegwerf-Adresse `konto@probe.invalid`). „Expires on“ bleibt leer.

| # | Otto tut | erwartet |
|---|---|---|
| N1 | registrieren wie D2 (M6-35 §10.2), Data catalogue, Gruppe des Eintrags „Probe keyed dataset“, „Unlock“; unbekannter Key aus der Tabelle, „Unlock“ | „Key rejected by Probe Space Agency“ ohne Wert; Felder leer; Schloss „Needs a key from Probe Space Agency“; Panel „Account“ ohne Abschnitt „Keys“ |
| N2 | „Unlock“ mit dem ersten Nutzer | „Key stored.“; Schloss offen mit „Key for Probe Space Agency is valid“; im Panel „Account“ der Abschnitt „Keys“ mit „Probe Space Agency“ |
| N3 | Seite neu laden | Status bleibt gültig; keine neue Prüfung (zählt der Endblock) |
| N4 | Panel „Account“, Mülleimer bei „Probe Space Agency“ → „Remove key“; dann „Unlock“ mit dem zweiten Nutzer | nach „Remove key“ „Needs a key …“; danach „Key stored.“ und gültig |
| N5 | Block `m5-46-keys-revoke`, dann Seite neu laden, „Unlock“; danach noch einmal neu laden, „Unlock“ | nach dem ersten Laden Schloss „Needs a key from Probe Space Agency“, Panel ohne Abschnitt „Keys“, im Formular über den Feldern „Key rejected by Probe Space Agency. Enter a new one.“; nach dem zweiten Laden das Formular ohne diesen Hinweis |
| N6 | „Unlock“ mit dem ersten Nutzer (gültig); dann Block `m5-46-keys-outage`, Seite neu laden | erst „Key stored.“ und gültig; nach dem Ausfall bleibt der Status gültig (nicht erreichbar löscht nicht) |
| N7 | Block `m5-46-keys-restore`; sofort neu laden; dann „Unlock“ mit dem Tippfehler | nach dem Laden gültig, keine Prüfung binnen 10 min (zählt der Endblock); nach dem Tippfehler „Key rejected by Probe Space Agency“, der gespeicherte Key bleibt gültig |
| N8 | Panel „Account“ → „Delete account“ (wie D9); dann `https://earthx.localhost/keys` | `/keys` antwortet `401` |

Rückmeldung je Schritt: `N<n>: ok` oder `N<n>: FEHLER <Kurzfassung>`, dazu `$out\lauf.txt` von Start, Schritten und Ende.
Eine zusätzliche Eingabe ergibt nach der fünften „Too many tries“ (11.2); ein zusätzliches Neuladen ändert nichts.

**Schritte während N5–N7** (laufendes Projekt; je ein Block):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 598 -Name m5-46-keys-revoke
```

<!-- local-check:m5-46-keys-revoke -->
```powershell
# M5-46 PR 2, Schritt revoke vor N5 (Plan 11.3): step-revoke entfernt in Silo den zweiten Nutzer (sein Key ist Silo
# danach unbekannt), age-keys stellt checked_at und den letzten Versuch jedes Keys in der Datenbank der Probe um 7 h
# zurueck, damit das naechste Laden sofort prueft. Die Fristen im Code bleiben fest.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur Schritte im laufenden Projekt earthx-stack-probe, mit den Images earthx-stack-probe-* und pgsty/silo per
# Digest. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step revoke -Out $out
```
<!-- /local-check -->

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 598 -Name m5-46-keys-outage
```

<!-- local-check:m5-46-keys-outage -->
```powershell
# M5-46 PR 2, Schritt outage in N6 (Plan 11.3): stoppt den Dienst s3 (Silo) des Projekts und stellt checked_at und den
# letzten Versuch jedes Keys um 7 h zurueck; das naechste Laden prueft und erreicht Silo nicht.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur Schritte im laufenden Projekt earthx-stack-probe, mit den Images earthx-stack-probe-* und pgsty/silo per
# Digest. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step outage -Out $out
```
<!-- /local-check -->

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 598 -Name m5-46-keys-restore
```

<!-- local-check:m5-46-keys-restore -->
```powershell
# M5-46 PR 2, Schritt restore in N7 (Plan 11.3): startet den Dienst s3 (Silo) des Projekts wieder; Bucket und Nutzer
# bleiben im Volume. Keine Zeit wird verstellt: die Sperre von 10 min aus N6 gilt.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur Schritte im laufenden Projekt earthx-stack-probe, mit dem Image pgsty/silo per Digest. Ottos Stack bleibt
# unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step restore -Out $out
```
<!-- /local-check -->

**Ende** (auch nach einem Fehler beim Start): wie `m5-45-keys-end`; `check-keys` sucht dazu die Fangwerte der Tabelle oben
in den Logs von `api`, `auth`, `proxy` und in der Datenbank, zählt die Prüfungen von `api` (erwartet: gültig 3, ungültig
3, davon 2 unbekannter Key und 1 Signatur, nicht erreichbar 1) und die Warnzeilen beider Schalter, und erwartet
`identity.user_key: 0 Zeilen`. Danach entfernt das Ende auch das Image von Silo.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 598 -Name m5-46-keys-end
```

<!-- local-check:m5-46-keys-end -->
```powershell
# M5-46 PR 2, Ende der Gesamtprobe (Plan 11.3): wie m5-45-keys-end; check-keys im internen Netz der Probe sucht die
# Fangwerte von N1-N8 und der Nutzer von Silo in den Logs und in der Datenbank, zaehlt die Pruefungen von api und die
# Warnzeilen der Schalter und die Zeilen von identity.user_key; es gibt nur Zahlen und Namen aus. Danach down -v (mit den
# Wegwerf-Secrets, dem Zertifikat von Silo und der Katalogkopie unter $out\probe), Entfernen der Images
# earthx-stack-probe-* und des Images pgsty/silo per Digest, Kontrolle nichts uebrig.
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-* und das Image
# pgsty/silo per Digest. Zertifikat und Wurzel der Probe bleiben. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->

### 11.4 Läufe in der Sitzung

Nacheinander, nie zwei gleichzeitig; alle grün:

- pytest über `backend/tests/catalog/test_user_keys.py`, `compose/test_compose_prod.py`,
  `earthx/api/test_one_registry_per_app.py`, `earthx/api/test_registry_policy.py`, `earthx/gateway/`, `earthx/identity/`,
  `earthx/readers/test_key_check.py`, `earthx/test_no_outbound_outside_gateway.py`, `integration/test_api_one_registry.py`,
  `integration/test_identity_schema.py`, `test_migrations.py`, `test_user_key_canaries.py`, `test_user_key_check.py`,
  `test_user_key_routes.py`, `test_decision_log_format.py`, `test_deploy_check_secrets.py`, `test_deploy_probe.py`,
  `test_deploy_setup.py`, `test_local_check_script.py`, `test_module_boundaries.py`, `test_plans_layout.py`:
  **3432 passed, 3 skipped**
- `ruff check backend deploy`: ohne Befund; `lint-imports`: 19 Verträge eingehalten, 0 verletzt
- Frontend: `vitest` (`userKeys`, `accountStore`, `DataCatalogue`, Fixture): 174 passed; `e2e/data-catalogue.cjs` gegen
  `npm run dev` in allen vier Varianten (hell/dunkel, breit/schmal): PASS; `npx tsc -b`: ohne Befund; `npm run lint`: Exit 0
- Silo per Digest mit einem lokalen Docker in der Sitzung, ohne Port nach außen: `docker compose config` mit `compose.yaml`
  und `compose.keys.yaml`; `s3`, `setup-keys` und `step-revoke` aus dem Overlay mit einem Zertifikat aus `prepare.py`;
  `readers.key_check` über `gateway` mit beiden Schaltern: erster und zweiter Nutzer gültig, unbekannter Key
  `invalid_key_id`, Tippfehler `signature`, fehlendes Objekt `object_missing`, nach `revoke` der zweite Nutzer
  `invalid_key_id`, nach `stop s3` `unreachable`, nach `start s3` wieder gültig. Projekt danach mit `down -v` entfernt.
- `scripts/stack-probe.ps1` mit PowerShell 7.4 unter Linux: Parser ohne Fehler; `steps.psd1` mit
  `Import-PowerShellDataFile` gelesen; `Overlay-Steps` und `Run-Steps` mit einem Ersatz für `Run`: Befehle wie erwartet,
  ein fremdes Verb bricht ab. Windows PowerShell 5.1 läuft nur bei Otto.
