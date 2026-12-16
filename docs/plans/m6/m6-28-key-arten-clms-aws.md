# M6-28 — Key-Arten von CLMS und AWS Requester Pays: Bericht

**Stand:** 08.12.2026, **Fassung 2: fertig.** Otto hat K1–K9 am 08.12.2026 beantwortet, alle = 1 (§9a); K2–K4 entfallen damit und bleiben für später stehen. Fassung 1 war der Bericht mit den Fragen (Draft-PR [#544](https://github.com/oscipal/earthX/pull/544)). **Aufgabe:** M6-28 laut M5-44 R1 = 1 (`docs/plans/m5/m5-44-registry-schloss.md` §7a, [#541](https://github.com/oscipal/earthX/pull/541), gemergt) und dem Nachtrag im M6-Plan §6 dort; vor M5-45. **Stufe C:** nur Doku, kein Code, ein Draft-PR auf einem `claude/`-Branch.

**Anlass:** M5-44 lässt das Format von `providers.yaml` offen für weitere Arten, baut aber nur die Art `s3`, und `W3` nur mit `free_account`. Der M5-Plan §6.2 (Otto, 16.11.2026) nennt neben CDSE auch CORINE über den Copernicus Land Monitoring Service (CLMS, „API-Schlüssel des EU-Login-Kontos“) und Landsat C2 L2 mit eigenem AWS-Zugang für Requester Pays („Kosten trägt der Nutzer, vor dem Freischalten klar angezeigt“). Bevor M5-45 die Ablage baut, soll klar sein, welche Nachweise diese Anbieter verlangen.

**Grundlage:** `adr/0034` (§4, §5.2, §5.4, §6, §7, §8.1, §8.2, §9, §10, §12, §14); `adr/0027` (§3.1, §3.4, §3.7, §4 Wege W0–W5, §6.1, §6.4 R-Z); `adr/0043` (§7.2 V1, I6, I7, §10); `docs/plans/m5/m5-44-registry-schloss.md` (R1–R8) mit `backend/catalog/providers.yaml` und `backend/earthx/catalog/providers.py` (seit #541 auf `main`); M5-Plan `docs/plans/m5/m5-discovery-und-suche.md` §6.2 (Zeile M5-44 bis M5-48); `backend/catalog/listed/corine-land-cover.yaml`, `backend/catalog/listed/landsat-c2-l2.yaml`; `backend/earthx/catalog/registry.py` (`AccountKind`, `_check_access`); `adr/0018` (Teil B, anonymes Token), `adr/0022` §4.2, `adr/0023` §6.2; `architekturplan.md` 6.4; `projektplan.md` 1.1; `KLAERUNGEN.md` B8; `ENTSCHEIDUNGEN_2026-09-18.md` §1, §3. Die Wege W0–W5 stehen in `adr/0027` §4; `adr/0034` §4 ist der Stand der Technik, §8.1 gibt W3 seine heutige Bedeutung.

**Grenzen:** kein Code, kein Konto, kein Key, keine Anfrage an eine Datenquelle (`adr/0002`). Keine Adresse eines Token- oder Daten-Endpunkts, keine Konto-ID, kein Name im Text. Nichts unter `.github/`. Geändert sind dieser Bericht, eine Zeile im Entscheidungslog und, nach K9 = 1, zwei Fragen in der Agenda für den Anwalt (`docs/plans/m6/m6-12-oeffentlicher-betrieb.md` §5, R26, R27).

---

## Methode und Belegstufen

Belegstufen wie in `adr/0034`:

- **P:** am Primärdokument selbst gelesen; im Repo mit Pfad.
- **P\*:** Primärdokument über das Abrufwerkzeug eines Hilfsagenten gelesen. Das Werkzeug fasst Seiten zusammen; Zitate sind sinngemäß und vor einer Annahme an der Quelle zu prüfen.
- **S:** Suchtreffer, Zusammenfassung oder Vorwissen, Wortlaut nicht geprüft. Alles mit S steht zusätzlich in §11 („im Chat prüfen“).
- **A:** eigene Ableitung, ein Argument und kein Beleg.

**Wie gelesen wurde:** Zwei Hilfsagenten lasen am 08.12.2026 öffentliche Doku-, Bedingungs- und Registry-Seiten, ausdrücklich ohne API-, Token- und Datenhosts. Erreichbar waren `raw.githubusercontent.com`, `github.com` und `dataspace.copernicus.eu`; die Doku von AWS (`awsdocs/*`) und die API-Doku des CLMS (`eea/clms-api-docs`) lagen dort als Quelltext, Stand der Spiegel nicht geprüft. Nicht erreichbar (DNS außerhalb der erlaubten Domains): `docs.aws.amazon.com`, `aws.amazon.com` (Preise, Customer Agreement), `www.usgs.gov`, `planetarycomputer.microsoft.com`, `learn.microsoft.com`, `land.copernicus.eu` (Datenpolitik, Bedingungen, Datenschutz), `eea.github.io`, `www.eea.europa.eu`, `eur-lex.europa.eu` (§12). Bewusst nicht aufgerufen: alle API-Pfade und der CSV-Katalog von CDSE. **Gemessen wurde nichts.**

---

## 0. Kurzfassung

1. **Drei verschiedene Arten Nachweis** (§3):
   - **CDSE:** S3-Schlüsselpaar, signiert je Anfrage, nur Lesen in `eodata`, Ablauf selbst gewählt, kostenlos mit Kontingent (`adr/0034` §6.1).
   - **AWS Requester Pays:** technisch **dieselbe Art** (S3-Schlüsselpaar, Signatur V4 je Anfrage, dazu Kopfzeile `x-amz-request-payer: requester`), aber mit zwei harten Unterschieden: **jede Anfrage kostet den Nutzer Geld**, und ein AWS-Key kann weit mehr als Lesen, bis zum ganzen Cloud-Konto des Nutzers.
   - **CLMS:** ein Dienstschlüssel des Kontos (JSON mit privatem RSA-Schlüssel, nur einmal angezeigt, ohne dokumentierten Ablauf und ohne dokumentierte Scopes), aus dem der Client mit einem signierten JWT ein kurzlebiges Bearer-Token **holt** (JWT-Bearer-Grant); Daten als **Auftrag** mit Download-Link für 72 h statt Bereichslesen [P\*].
2. **Requester Pays heißt: Der Nutzer zahlt jeden Abruf, den die Plattform mit seinem Key macht** — Kacheln beim Verschieben der Karte, Jobs, Prüfanfragen, Wiederholungen nach Fehlern. AWS kennt nach dem Gelesenen keinen harten Kostendeckel; Budgets warnen verzögert [S]. Die Plattform verursacht also Kosten auf einem fremden Konto, die der Nutzer nicht im Einzelnen sieht (§4).
3. **Format:** Die Art `s3` aus M5-44 trägt AWS nur mit drei Zusätzen je Anbieter (Region, Adressierung, Kostenmodell). CLMS braucht eine neue Art mit Token-Austausch und einem eigenen Anmelde-Host. Der Lader aus #541 kennt eine feste Feldmenge je Anbieter; ein Unterblock je Art und ein Block `billing` passen ohne Bruch hinein (§6).
4. **M5-45** sollte die Nachweise als undurchsichtiges Objekt je Art ablegen (keine Spalten je Feld), damit neue Arten keine Migration brauchen; dazu bei Requester Pays die Zustimmung zu den Kosten und den Deckel des Nutzers (§7).
5. **CLMS stößt an zwei Grenzen, die AWS nicht hat:** Der Token-Austausch ist „Token-Logik“ (`ENTSCHEIDUNGEN` §3, Nachtrag B8 „es holt und speichert keinen“), und der Auftragsweg liefert keine Kacheln. Für CORINE (eine feste Karte, Copernicus-Lizenz) liegt ein anderer Weg näher (`adr/0027` §3.7): CDSE nimmt bis Ende 2026 alle CLMS-Produkte als COG auf [P\*]; liegt CORINE dort, reicht der schon entschiedene S3-Key von CDSE [A].
6. **Landsat** hat mit dem anonymen Token des Planetary Computer (`adr/0018` Teil B, `anonymous_token`) einen Weg ohne Kosten und ohne Key, der an Ottos Messung hängt; der Planetary Computer gibt für `landsat-c2-l2` weiter anonyme SAS-Tokens aus [P\*, im Chat geprüft] (§5).
7. **Entschieden** (Otto, 08.12.2026, K1 = 1, K5 = 1): Requester Pays und CLMS-Key **vorerst nicht** über `W3`, also nicht in M5-45 bis M5-48; zuerst die Wege ohne neue Art: Landsat anonym über den Planetary Computer, CORINE über CDSE. Die Leitplanken K2–K4 (nur Jobs, Bestätigung mit Kostenschätzung, Deckel je Key, Key nur mit Lese-Policy) bleiben für später stehen, falls K1 neu entschieden wird.
8. **Nachträge zu `adr/0034`** (§8): §6.2 um CLMS und AWS, §8.1 und `adr/0027` §6.1 zu `W3` mit `requester_pays`, §8.2 Format, §6.3 Prüfung, §7 Cache, §9 zwei neue Bedrohungen (Kostenschaden, zu breiter Key).

---

## 1. Frage

Welche Nachweise verlangen CLMS und AWS (für Landsat in Requester Pays), verglichen mit CDSE: Art, Lebensdauer, Rechte, Kosten für den Nutzer, Bedingungen für die Nutzung über eine fremde Plattform? Wie ordnen sie sich in W0–W5 und `account` ein? Was folgt für `providers.yaml`, für M5-45 bis M5-48 und für `adr/0034`?

**Nicht Gegenstand:** welche Datensätze kommen und ihre Lizenz-Einstufung (immer Otto); Ablage, `gateway` und Kacheln selbst (M5-45 bis M5-47); Preise verbindlich festzulegen.

## 2. Befund im Repo [P]

- **`providers.yaml` und Lader (#541):** Die Datei ist leer (`providers: {}`). `load_providers` verlangt **genau** die Felder `title`, `credential`, `fields`, `check`, `key_hosts`, `connections_per_key`, `create_key_url`, `terms_url`, `results_shareable`, `path_checked_at` (`_FIELDS`, `set(value) != _FIELDS` ist ein Ladefehler). `CredentialKind` kennt nur `S3`; `_KINDS` legt je Art Pflichtfelder, freiwillige Felder und Prüfwege fest (`s3`: `access_key_id`, `secret_access_key`, optional `expires_on`; Prüfweg `s3_head`). Der Docstring nennt M6-28 als Quelle weiterer Arten. Neue Arten sind also vorgesehen; **anbieterweite Zusätze je Art** (Region, Kostenmodell, Anmelde-Host) sieht das Format noch nicht vor.
- **`AccountKind`** (`catalog/registry.py`) kennt `none`, `anonymous_token`, `free_account`, `requester_pays`, `paid`. Nach `adr/0027` §6.1 bleibt `account_paths` bei `requester_pays` **leer**, „weil jeder Leseweg ein kostenpflichtiger Dienst ist (nie ohne Otto, Projektplan 1.1)“; der Startcheck erzwingt das. M5-44 R1 = 1 hält `W3` nur mit `free_account`.
- **Gelistete Einträge (M5-17):**
  - `corine-land-cover`: `account: free_account`, `account_provider: EU Login`, `delivery: download`, Lizenz „Copernicus data and information policy“ mit Weitergabe und Bearbeitung, `legal_status: cleared`.
  - `landsat-c2-l2`: `account: requester_pays`, `account_provider: Amazon Web Services`, Lizenz „U.S. Public Domain (USGS)“, Kommentar „The bucket `usgs-landsat` in us-west-2 is Requester Pays“.
  - Mit `W3` müsste `account_provider` ein Schlüssel aus `providers.yaml` sein (M5-44 §2). „EU Login“ ist der Identitätsdienst, nicht der Anbieter des Keys [A].
- **M5-Plan §6.2:** CORINE und Landsat „werden damit von gelistet zu vollen Datensätzen“; Vorbedingung bei Otto: „Konten bei CDSE, EU Login (CLMS) und AWS; Messpunkte … entsprechende für CLMS und AWS“.
- **`projektplan.md` 1.1:** „kostenpflichtige Dienste“ nur mit Otto. Gemeint sind nach dem Zusammenhang Dienste, die das Projekt bezahlt [A]; Requester Pays mit dem Konto des Nutzers ist darin nicht geregelt (K1).
- **`architekturplan.md` 6.4:** Rohdaten nur als Link zur Quelle, „Kein Byte läuft durch das eigene Backend“; Lesen in Kachel und Job über `gateway` ist davon nicht betroffen (B9).
- **`.importlinter`:** `botocore` und weitere S3-Clients sind außerhalb von `earthx.objectstore.client` verboten (`KLAERUNGEN` B8, Nachtrag 2026-10-05). Ein Signieren außerhalb von GDAL braucht also eigenen Code in `gateway` oder eine Ausnahme (betrifft CDSE schon heute, §7).

## 3. Je Anbieter

### 3.1 CDSE (Vergleich, aus `adr/0034` §6.1)

- **Art:** S3-Schlüsselpaar (Access-Key-ID und Secret), vom Nutzer im S3-Keys-Manager erzeugt; jede Anfrage signiert (Signatur V4) an `eodata` [P\* in `adr/0034`].
- **Lebensdauer:** Ablaufdatum selbst gewählt; widerrufbar; Secret nur einmal sichtbar [P\* in `adr/0034`].
- **Rechte:** Lesen in `eodata`; nichts sonst am Konto [P\* in `adr/0034`].
- **Kosten für den Nutzer:** keine; Kontingent je Konto (4 Verbindungen, 20 MB/s, 12 TB in 30 Tagen, danach Drosselung, keine Sperre) [P\* in `adr/0034`].
- **Bedingungen zu fremden Plattformen:** nicht geregelt; Mehrfachkonten verboten; FAQ: öffentliche Anwendungen brauchen eine eigene Anmeldung [P\* in `adr/0027` §3.1].
- **Einordnung:** `free_account`, `W3` (entschieden, `adr/0034` F4 = 1), Bereichslesen, also Kacheln und Jobs.

### 3.2 CLMS (für CORINE Land Cover)

Gelesen in den Quelltexten der API-Doku (`eea/clms-api-docs`, Branch `master`, letzte sichtbare Änderungen Januar 2025; die Doku nennt noch einen älteren Basis-Host, ob sie aktuell ist, ist offen) [P\*].

- **Art [P\*]:** ein **Dienstschlüssel** („API token“), im Profil unter „API Tokens“ angelegt und **nur einmal angezeigt**; der Nutzer sichert ihn selbst als Datei. Das Konto ist ein EU-Login-Konto; die Website des CLMS speichert kein Passwort. Die Beispieldatei hat die Felder `client_id`, `ip_range`, `issued`, `key_id`, `private_key` (RSA, PEM), `title`, `token_uri`, `user_id`.
  - Der Client baut ein JWT (`iss` = `client_id`, `aud` = `token_uri`, `sub` = `user_id`, `iat`, `exp`), signiert es mit RS256 und schickt es als `assertion` mit dem JWT-Bearer-Grant an `token_uri`; zurück kommt ein Access-Token für `Authorization: Bearer`.
  - In den Begriffen des Auftrags: **OAuth mit signierter Anfrage an den Token-Endpunkt**, danach Bearer-Token an die API. Der private Schlüssel verlässt den Client nie; an den Token-Endpunkt geht nur das signierte JWT.
- **Lebensdauer [P\*]:** Für den Dienstschlüssel nennt die Doku **keinen Ablauf** (die Datei hat nur `issued`); Löschen in der Liste der Tokens im Profil [P\*, aus der Zusammenfassung]. Ein JWT gilt höchstens 1 h ab Ausstellung; das Access-Token ist „short-lived“ ohne Zahl, der Client holt bei „Access token expired“ ein neues. Zahl der Schlüssel je Konto: nicht dokumentiert, offen. Folge [A]: Die Plattform muss den privaten Schlüssel halten, um jede Stunde ein neues JWT zu signieren; ein Token allein lässt sich nicht hinterlegen.
- **Rechte [P\*]:** Keine Scopes, Rechte oder Kontingente dokumentiert. Der Schlüssel gehört zum Nutzer (`user_id`); die Doku zeigt ihn nur für Downloads. Ein JWT darf in `sub` einen beliebigen anderen Nutzer nennen, „if the service key user is allowed to impersonate other users“ — für gewöhnliche Konten nicht beschrieben. Wozu `ip_range` dient (eine Bindung an Adressen?), ist offen. Folge [A]: Was ein abgeflossener Schlüssel kann, begrenzt die Doku nicht; er gilt, bis der Nutzer ihn löscht.
- **Leseweg [P\*]:** **Auftrag statt Datei:** Suche (ohne Anmeldung), dann Datenauftrag mit Format, Projektion, Gebiet (NUTS oder Rechteck in EPSG:4326), Zeitraum und Ebene; zurück eine Auftrags-ID; Benachrichtigung per E-Mail oder Abfrage des Status; der fertige Auftrag nennt eine Download-Adresse, verfügbar „for the next 72 hours“. Ob der Link einen Nachweis braucht, ist offen. Für EEA-Datensätze gibt es zusätzlich vorgepackte ganze Dateien in fester Form. Bereichslesen in einer COG mit dem Key beschreibt die Doku nicht. Folge [A]: keine Kacheln mit diesem Key; ein Job müsste Auftrag stellen, warten, ZIP laden und entpacken.
- **Kosten für den Nutzer:** keine; die Daten sind kostenlos [S]. Kontingente oder Rate Limits nennt die API-Doku nicht [P\*].
- **Bedingungen zu fremden Plattformen:** Die API-Doku sagt nichts zu Drittanwendungen, Handeln im Auftrag oder Weitergabe des Schlüssels; sie verlangt nur, den privaten Schlüssel an einem sicheren Ort abzulegen, den die Client-Anwendung erreicht [P\*]. Die Nutzungsbedingungen des Portals sind nicht gelesen, **offen** [S]. Lizenz der Daten: Copernicus-Datenpolitik (Delegierte VO (EU) 1159/2013), „full, open and free access“, Weitergabe mit Quellenangabe und Kennzeichnung von Änderungen [S]; im gelisteten Eintrag mit Weitergabe und Bearbeitung eingestuft [P]. Zugang ≠ Lizenz wie bei CDSE (`adr/0034` §4.5) [A].
- **Anonyme Wege für CORINE:**
  - CDSE nimmt die Produkte des CLMS auf: „We expect the entire CLMS portfolio to be available on the CDSE by the end of 2026“, Raster als COG, Vektoren als FlatGeobuf, mit STAC (CDSE-Meldung vom 23.03.2026) [P\*]. Als erste nennt die Meldung Urban Atlas, Straßenbäume und Vegetationsmerkmale, **nicht CORINE**; ob CORINE heute dort liegt, ist offen. Auch dort brauchen Downloads ein CDSE-Konto (`adr/0034` §6.1); CORINE käme dann mit dem schon entschiedenen S3-Key von CDSE, ohne neue Art [A].
  - Die Bedingungen von CDSE (§3) behandeln Inhalte außer Sentinel als für nicht-kommerzielle Nutzung und gewähren kein Recht zur Weitergabe [P\*]. Ob das für CLMS-Produkte auf CDSE gilt, ist ein eigener Prüfpunkt [A].
  - Den Stand der Migration führt die EEA wöchentlich auf einer Statusseite („CLMS → CDSE Migration Status“, `library.land.copernicus.eu`) [Quelle genannt von Otto, 08.12.2026]; **der Stand für CORINE dort ist offen.**
  - Kartendienste und Datenkatalog der EEA ohne Konto: nicht gelesen, offen [S].
- **Einordnung [A]:** `free_account`, Anbieter `clms` (nicht „EU Login“, das ist der Identitätsdienst). `W3` ginge nur für Jobs und nur mit Token-Austausch (§5); `W4` (lokaler Runner, Nutzer gibt den Schlüssel selbst) wäre regelkonform, braucht aber denselben Austausch im Runner. Liegt CORINE auf CDSE, fällt der Datensatz unter den Anbieter `cdse` und braucht keine eigene Art.

### 3.3 AWS Requester Pays (für Landsat C2 L2, Bucket `usgs-landsat`)

- **Art:** S3-Schlüsselpaar eines AWS-Kontos des Nutzers; jede Anfrage authentisiert und signiert, mit Kopfzeile `x-amz-request-payer: requester`, die **in die Signatur eingeht**. Anonyme Anfragen gehen nicht; ohne die Kopfzeile antwortet S3 `403` [P\*, AWS-Doku „Requester Pays“ als GitHub-Spiegel]. Signatur V4 als Pflicht steht dort nicht wörtlich [S]. GDAL: `AWS_REQUEST_PAYER=requester` (ab 2.2, „acknowledge associated charges“), dazu `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, ggf. `AWS_SESSION_TOKEN` [P\*, GDAL-Doku].
- **Requester Pays ist für den Bucket bestätigt:** Registry of Open Data, `usgs-landsat`, Präfix `collection02/`, Region `us-west-2`, `requester_pays: enabled` [P\*].
- **Lebensdauer:**
  - Schlüssel eines IAM-Nutzers sind „long-term credentials“, höchstens zwei je IAM-Nutzer; ein automatischer Ablauf ist nicht genannt, Rotation wird empfohlen [P\*, IAM-Doku]. Dass sie nie selbst ablaufen, ist Ableitung [A].
  - Temporäre Nachweise (STS) mit Session-Token: `GetSessionToken` 15 min bis 36 h (Vorgabe 12 h), `AssumeRole` ab 15 min, Vorgabe 1 h [P\*, IAM-Doku]. Für eine Ablage über Tage taugen sie nicht; der Nutzer müsste sie je Sitzung neu eingeben [A].
- **Rechte:** Ein AWS-Key hat die Rechte seines IAM-Nutzers. Eine Policy kann ihn auf Aktionen und Ressourcen beschränken [P\*]; dass `s3:GetObject` auf `arn:aws:s3:::usgs-landsat/*` genügt (und ob `s3:ListBucket` nötig ist), ist Vorwissen [S]. **Die Plattform kann die Rechte eines Keys nicht feststellen, ohne Aktionen auszuprobieren** [A]. Ein Key mit breiten Rechten öffnet bei Abfluss das ganze Cloud-Konto des Nutzers, mit unbegrenzten Kosten (Rechner starten, Daten laden) [A]. Das ist ein anderer Schaden als bei CDSE (nur Lesen, kein Geld).
- **Kosten für den Nutzer:** siehe §4.
- **Bedingungen zu fremden Plattformen:**
  - AWS: „Do not provide your access keys to unauthorized parties“; für Dritte empfiehlt AWS temporäre Nachweise über eine Rolle (mit External ID gegen den „confused deputy“) statt Weitergabe langlebiger Keys [P\*, IAM-Doku]. Eine Rolle anzunehmen braucht ein **eigenes AWS-Konto der Plattform** [A]; das widerspricht „Die Plattform hat keinen eigenen Key“ (`adr/0034`, Vorgabe Otto).
  - AWS Customer Agreement: nicht gelesen; ob es die Eingabe von Keys in Drittdienste regelt, ist offen [S].
  - USGS: Registry nennt „There are no restrictions on Landsat data downloaded from the USGS“ mit Bitte um Quellenangabe [P\*]; die Seite der USGS zum Cloud-Zugang ist nicht gelesen [S].
- **Einordnung:** `requester_pays`. Heute nur W0 (`adr/0027` §6.1). `W3` verlangt eine Änderung dieser Regel durch Otto (K1); `W4` ist der Weg, auf dem der Nutzer selbst handelt und die Plattform keine Kosten auslöst [A].

### 3.4 Übersicht

| | CDSE | CLMS | AWS Requester Pays |
|---|---|---|---|
| Nachweis | S3-Schlüsselpaar, signiert je Anfrage | Dienstschlüssel (JSON, privater RSA-Schlüssel) → JWT (RS256) → Bearer-Token [P\*] | S3-Schlüsselpaar, signiert je Anfrage, Kopfzeile „requester“ [P\*] |
| Lebensdauer | selbst gewählt | Schlüssel ohne dokumentierten Ablauf, JWT ≤ 1 h, Token „short-lived“ [P\*] | IAM-Key ohne Ablauf [P\*/A]; STS ≤ 36 h [P\*] |
| Rechte | nur Lesen `eodata` | keine Scopes dokumentiert [P\*]; Reichweite offen | was die Policy erlaubt, im schlimmsten Fall das ganze Konto [P\*/A] |
| Kosten Nutzer | keine (Kontingent) | keine [S]; keine Kontingente dokumentiert [P\*] | **jeder Abruf: Anfragen und Datentransfer** [P\*], Beträge [S] |
| Leseweg | Bereichslesen: Kacheln, Jobs | Auftrag, Link für 72 h: nur Jobs [P\*] | Bereichslesen: Kacheln, Jobs |
| fremde Plattform | nicht geregelt | API-Doku schweigt [P\*]; Bedingungen offen [S] | Weitergabe von Keys unerwünscht; Rolle braucht Plattform-Konto [P\*/A] |
| R-Z (`adr/0027` §6.4) | Signatur an Key-Host (F4) | JWT nur an `token_uri` (Anmelde-Host), Token nur an den API-Host; Link ohne Nachweis, falls er keinen braucht [A] | Signatur an Key-Host, nur bucket-eigener Host (§6) [A] |
| `account` | `free_account` | `free_account` | `requester_pays` |
| Wege heute | W0, `W3` entschieden | W0 | W0 |

## 4. Kosten bei Requester Pays

**Wer zahlt was [P\*]:** Der Lesende zahlt „the cost of the request and the data download from the bucket“, der Eigentümer nur die Speicherung. Bei einer angenommenen Rolle zahlt das Konto der Rolle. Ohne Kopfzeile oder bei fehlgeschlagener Anmeldung lehnt S3 mit `403` ab und belastet den Eigentümer.

**Preise [S, Vorwissen, Preisseite nicht erreichbar]:** GET in `us-west-2` rund 0,0004 USD je 1 000 Anfragen; Datentransfer ins Internet rund 0,09 USD/GB für die ersten 10 TB im Monat, darunter ein Freikontingent je Konto (rund 100 GB/Monat über alle Dienste), ob es für Requester Pays gilt, ist offen. Die Plattform läuft auf einem Server in der EU außerhalb von AWS (`adr/0042`); jeder Abruf ist also Transfer ins Internet [A].

**Größenordnung [A, Annahmen offen gelegt, nicht gemessen]:**

| Vorgang | Annahme | Transfer | Kosten bei 0,09 USD/GB ohne Freikontingent |
|---|---|---|---|
| eine Kartenansicht | 20 Kacheln × 3 Bänder × 2 Bereichsanfragen × 0,2 MB | ~24 MB, 120 GET | ~0,002 USD |
| eine Stunde Arbeit an der Karte | 100 Ansichten | ~2,4 GB | ~0,22 USD |
| ein Job über 50 Szenen | 3 Bänder je ~100 MB, ganz gelesen | ~15 GB | ~1,35 USD |
| Fehler der Plattform | Schleife liest 1 TB | 1 TB | ~90 USD |

**Was daraus folgt [A]:**

- **Kacheln kosten bei jedem Verschieben der Karte**, in kleinen, für den Nutzer unsichtbaren Beträgen. Eine Anzeige „vor dem Freischalten“ (Otto 16.11.) deckt das nur als Pauschale ab.
- **Jobs** sind die großen Posten; sie lassen sich vorher schätzen (`adr/0032` §10.3 „Kostenschätzung statt Grenze“) und bestätigen.
- **Fehler der Plattform kosten fremdes Geld:** Wiederholungen nach Fehlern, doppelte Lesevorgänge, eine Schleife. Damit haftet die Plattform faktisch für ihr Verhalten auf dem Konto des Nutzers; das ist eine Rechtsfrage für den Rechtsrat (K9).
- **Kein harter Deckel bei AWS:** Budgets warnen und können Rechte entziehen, aber verzögert (Daten einige Male am Tag); AWS bietet seit 2026 „Spend Limits“, die bei Erreichen Ressourcen pausieren [P\*, im Chat geprüft, Otto 08.12.2026; Doku „create-spend-limit“ im Account-Handbuch von AWS]; ob das auch Abrufe aus **fremden** Requester-Pays-Buckets stoppt, ist **nicht belegt** [S]. Ein Deckel muss also bei der Plattform liegen (Bytes je Key und Tag).
- **Cache:** Ein Treffer im Lesepuffer kostet niemanden; eine Lücke zahlt, wer fragt (`adr/0034` §7.3). Fragen zwei Nutzer gleichzeitig dieselbe Lücke, darf die Plattform die Anfragen **nicht** zu einer zusammenlegen, die mit dem Key des einen für beide liest, sonst zahlt A für B (Ergänzung zu T7).
- **Prüfung kostet:** Die Prüfung `s3_head` ist eine bezahlte Anfrage (Bruchteile eines Cents), ebenso jede Prüfung nach 6 h (`adr/0034` §6.3). Vernachlässigbar, aber ein Prüforakel für gestohlene AWS-Keys ist wertvoller als für CDSE (T6).
- **Preise ändern sich:** Eine Kostenschätzung braucht eine Preistabelle mit Datum und Quelle, die jemand pflegt (Feld `billing` in §6), und den Satz „Schätzung; es gilt die Rechnung von AWS“.

## 5. Einordnung in W0–W5 und `account`

| Weg (`adr/0027` §4) | CLMS (`free_account`) | AWS Requester Pays (`requester_pays`) |
|---|---|---|
| W0 Katalogeintrag mit Link | heute so (gelistet) | heute so (gelistet) |
| W1 Betreiberkonto | gegen „Plattform hat keinen eigenen Key“ | dazu: Betreiber zahlt alle Abrufe; ausgeschlossen |
| W2a/W2b im Browser | W2a: Download im Portal nach eigener Anmeldung ist schon „Link“ [A]; W2b nicht dokumentiert [P\*, Schweigen der Doku] | nein: Signatur braucht das Secret im Browser |
| **W3** auf der Plattform | nur Jobs, nur mit Token-Austausch (Regeländerung `ENTSCHEIDUNGEN` §3, B8) | technisch wie CDSE; Regeländerung `adr/0027` §6.1 und Leitplanken (K1–K4) |
| W4 lokaler Runner | regelkonform, Austausch im Runner (berührt §3 nur, wenn der Runner das Token holt, `adr/0027` §4.5) | regelkonform: Nutzer gibt `AWS_*` und `AWS_REQUEST_PAYER` selbst; Plattform löst keine Kosten aus |
| W5 Ottos Konto | lokal wie BIOMASS | lokal |
| Weg ohne neue Art | CDSE (alle CLMS-Produkte bis Ende 2026 [P\*], CORINE offen) mit dem S3-Key von CDSE; EEA-Dienste ohne Konto offen [S] | Planetary Computer, anonymes SAS-Token (`anonymous_token`, `adr/0018` Teil B, nach Ottos Messung); weiter angeboten für `landsat-c2-l2`, „you don't have to be a registered Planetary Computer user“ [P\*, im Chat geprüft]; Region Azure West Europe [S]; `adr/0022` F6 erlaubt PC bisher nur für S1 RTC [P in `adr/0023` §6.3] |

**`free_account` gegen `requester_pays` [A]:** Die Unterscheidung bleibt richtig und wird wichtiger: `free_account` heißt „Konto, kein Geld“, `requester_pays` heißt „Konto und Geld je Abruf“. `W3` mit `requester_pays` sollte nie still erlaubt sein, sondern nur zusammen mit einem Block `billing` beim Anbieter (§6), den der Startcheck verlangt.

## 6. Folgen für `providers.yaml`

**Vorschlag [A]** (Erweiterung des Formats aus #541, nicht gebaut; Namen der Anbieter offen):

```yaml
providers:
  aws_landsat:                          # Name offen (K6); ein Key je Anbieter
    title: Amazon Web Services (Requester Pays)
    credential: s3
    fields: [access_key_id, secret_access_key]
    check: s3_head
    key_hosts: [usgs-landsat.s3.us-west-2.amazonaws.com]   # bucket-eigener Host, nie der Host der Region
    connections_per_key: 4
    create_key_url: <Doku-Seite zum Anlegen eines IAM-Nutzers>
    terms_url: <Bedingungen>
    results_shareable: true             # setzt Otto (Landsat: Public Domain)
    path_checked_at: null
    s3:                                 # nur bei credential s3; sonst Ladefehler
      region: us-west-2
      addressing: virtual               # CDSE: path
      request_payer: requester          # nur mit billing.model requester_pays
    billing:                            # Pflicht für jeden Anbieter
      model: requester_pays             # CDSE und CLMS: none
      currency: USD
      per_gb_out: 0.09
      per_1000_get: 0.0004
      prices_url: <Preisseite>
      prices_checked_at: 2026-12-08     # zu alt → Schätzung mit Warnung
  clms:
    title: Copernicus Land Monitoring Service
    credential: jwt_service_key         # neue Art (K5)
    fields: [service_key]               # ein JSON, mehrzeilig
    check: token_exchange
    token_host: <Anmelde-Host>          # R-Z: Anmelde-Host
    key_hosts: [<API-Host>]             # Bearer-Token nur hierhin; Download-Links ohne Nachweis
    ...
    billing: {model: none}
```

Begründungen und Regeln für den Startcheck:

- **Unterblock je Art statt flacher Felder:** Der Lader prüft heute eine feste Menge; ein Unterblock `s3` bzw. `jwt` mit eigener Feldmenge je Art hält die oberste Ebene gleich und lässt neue Arten zu, ohne dass jeder Anbieter Felder anderer Arten trägt.
- **Bucket-eigener Host:** Bei Pfad-Adressierung teilen sich alle Buckets einer Region einen Host. Ein manipuliertes Item mit einem fremden Bucket derselben Region bekäme dann die Signatur des Nutzers und liefe auf seine Kosten. Deshalb `addressing: virtual` und `key_hosts` nur mit Bucket im Namen; Startcheck: bei `request_payer` kein reiner Host der Region. CDSE bleibt bei Pfad-Adressierung mit eigenem Host (`adr/0034` §5.4).
- **`billing` Pflicht, ohne Vorgabe (B10):** `model: none` für CDSE und CLMS; `requester_pays` verlangt Preise, Quelle und Datum und `s3.request_payer`. `access.account: requester_pays` mit `W3` nur bei einem Anbieter mit `billing.model: requester_pays`, und umgekehrt.
- **`token_host`** nur bei Arten mit Token-Austausch: Er ist der Anmelde-Host im Sinne von R-Z; das Access-Token geht nur an `key_hosts`, das langlebige Material (privater Schlüssel) verlässt den Prozess nie, nur das signierte JWT geht an `token_host`. Die Datei des Nutzers nennt selbst einen `token_uri`; die Plattform nimmt ihn nie als Ziel, sondern verlangt, dass er auf `token_host` zeigt, sonst Ablehnung bei der Eingabe (sonst ginge das JWT an einen Host, den der Nutzer oder ein Angreifer wählt).
- **`expires_on` für AWS nicht anbieten:** IAM-Keys haben kein Ablaufdatum; ein Feld „Ablauf“ würde Sicherheit vortäuschen. Stattdessen Tooltip „Use a key that can only read this bucket“ (Wortlaut Vorschlag) und Verweis auf die Policy (§7, M5-45).
- **`connections_per_key`** bei AWS ist keine Grenze des Anbieters, sondern eine Bremse der Plattform; Vorgabe 4 wie CDSE [A].

## 7. Folgen für M5-45 bis M5-48

| Aufgabe | Folge [A] |
|---|---|
| **M5-45** Ablage | Nachweis je (Konto, Anbieter) als **undurchsichtiges Objekt** (JSON, verschlüsselt nach V1), Art als eigene Spalte, keine Spalte je Feld: eine neue Art braucht keine Migration. Größe: ein privater RSA-Schlüssel ist größer als ein S3-Paar (Grenze im Body). Bei `requester_pays` zusätzlich: **Zustimmung zu den Kosten** mit Zeitpunkt und Fassung des Hinweises (Audit), **Deckel des Nutzers** (GB je Tag, Vorgabe klein, K3), Formular mit Text zur Lese-Policy und Link „Create a read-only key“. Grenzen gegen das Prüforakel für AWS strenger (T6). `expires_at` bleibt leer, wo der Anbieter keinen Ablauf kennt. Wenn K1 und K5 „vorerst nicht“ lauten, baut M5-45 nur `s3`, aber schon mit dem undurchsichtigen Objekt. |
| **M5-46** `gateway` | `Credential` je Art: für `s3` zusätzlich Region, Adressierung und `AWS_REQUEST_PAYER=requester` je Lesevorgang über `rasterio.Env`, nie global. Prüfweg `s3_head` mit der Kopfzeile; ohne sie zahlt der Eigentümer und es gibt `403` (falscher Befund „Key ungültig“). Fehlerarten trennen: `403` ohne gültige Signatur → `credential_rejected`; `403 AccessDenied` bei gültiger Signatur → „Key darf diesen Bucket nicht lesen“. Signieren: entweder über GDAL (`/vsis3/`-Stat, keine neue Importkante) oder SigV4 in `gateway` von Hand; `botocore` bleibt verboten. Für CLMS: Token-Austausch mit JWT-Signatur (Krypto-Bibliothek in `gateway` oder `identity`), Token im Speicher je Lauf; nur nach K5. |
| **M5-47** Kacheln | Für AWS nur, wenn K2 Kacheln zulässt: Zähler der gelesenen Bytes je Key (Deckel), Hinweis an der Ebene („Tiles are paid by your AWS account“, Wortlaut Vorschlag), keine zusammengelegten Lücken über Keys hinweg. Landsat-COGs haben nach Vorwissen innere Übersichten [S] (Messpunkt N6); F7 sonst wie CDSE. CLMS: keine Kacheln (Auftragsweg). |
| **M5-48** Jobs | Kostenschätzung vor dem Job um Bytes bei AWS und den Betrag in USD erweitern, mit Datum der Preise; **ausdrückliche Bestätigung** je Job über einer Schwelle; neue Fehlerart `cost_ceiling_reached` (Deckel der Plattform, nicht `RETRYABLE`); Wiederholungen bei Key-Daten nur für Fehler, die nichts gelesen haben. CLMS: Job mit Auftrag, Warten und ZIP; lange Wartezeiten passen schlecht zu `max_seconds` (offen). |
| **M5-31 Radar** | unberührt: hängt an CDSE, nicht an CLMS oder AWS. |

## 8. Nachträge zu `adr/0034` (und `adr/0027`)

Vorschlag, eingetragen erst nach Ottos Antworten (K7):

| Stelle | Nachtrag |
|---|---|
| `adr/0034` §6.2 | Zeilen CLMS (Dienstschlüssel → JWT → Token, Auftragsweg, nur Jobs) und AWS Requester Pays (S3-Paar mit `request_payer`, Kosten beim Nutzer, Rechte des Keys) mit Verweis auf diesen Bericht |
| `adr/0034` §8.1 | `W3` auch mit `requester_pays`, nur wenn der Anbieter `billing.model: requester_pays` führt und Otto den Anbieter freigibt (nach K1) |
| `adr/0034` §8.2 | Format: Unterblock je Art, `billing`, `token_host`; bucket-eigene Key-Hosts bei Requester Pays |
| `adr/0034` §6.3 | Prüfung kostet bei Requester Pays; strengere Grenzen gegen das Prüforakel |
| `adr/0034` §7.1, §7.3 | keine über Keys zusammengelegten Lücken bei Requester Pays; Deckel je Key |
| `adr/0034` §9 | **T13 Kostenschaden beim Nutzer** (Fehler, Schleife, Missbrauch eines gestohlenen Keys über die Plattform; Maßnahme: Deckel, Bestätigung, Wiederholungsregel); **T14 Key mit zu weiten Rechten** (Abfluss öffnet das Cloud-Konto; Maßnahme: nur Lese-Policy verlangen, Hinweis, kurze Frist) |
| `adr/0034` §12 | `projektplan.md` 1.1 „kostenpflichtige Dienste“: Auslegung für Kosten auf dem Konto des Nutzers (K1); bei CLMS `ENTSCHEIDUNGEN` §3 und B8 („holt keinen“) für den Token-Austausch (K5) |
| `adr/0027` §6.1 | Zeile `requester_pays`: „`account_paths` bleibt leer“ ändern, falls K1 = 2 oder 3 |

## 9. Fragen an Otto

Beantwortet am 08.12.2026, alle = 1 (§9a). K2–K4 entfallen mit K1 = 1; sie stehen **für später, falls K1 neu entschieden wird**.

**K1 — Requester Pays überhaupt anbieten?**
1. Vorerst **nicht über W3**. Landsat zuerst über den anonymen Weg (Planetary Computer, `anonymous_token`) prüfen, nach Ottos Messung (`adr/0018` Teil B) und einer Antwort zu `adr/0022` F6 (PC bisher nur für S1 RTC); bis dahin bleibt Landsat gelistet. Requester Pays nur über W4 (lokaler Runner, Nutzer handelt selbst) **(Empfehlung)**
2. Ja, über W3 wie am 16.11. festgelegt, mit den Leitplanken aus K2–K4
3. Gar nicht, auch nicht im Runner

**K2 — Falls Requester Pays über W3: was schaltet der Key frei?** *(für später, falls K1 neu entschieden wird)*
1. Nur Jobs, mit Kostenschätzung und Bestätigung je Job; Karte mit Coverage und Footprints, kein Raster **(Empfehlung)**
2. Jobs und Kacheln, Kacheln mit Hinweis an der Ebene und Deckel
3. Nur Zuschnitt (Download), keine Jobs

**K3 — Kostendeckel bei Requester Pays?** *(für später, falls K1 neu entschieden wird)*
1. Deckel der Plattform je Key in GB je Tag, vom Nutzer gesetzt, Vorgabe 5 GB; darüber Ablehnung mit eigenem Text; Bestätigung je Job über 1 GB **(Empfehlung)**
2. Nur Hinweis vor dem Freischalten (Stand 16.11.), kein Deckel
3. Fester Deckel für alle, nicht einstellbar

**K4 — Welche AWS-Nachweise nimmt die Plattform an?** *(für später, falls K1 neu entschieden wird)*
1. Schlüssel eines eigenen IAM-Nutzers mit reiner Lese-Policy für den Bucket; das Formular zeigt die Policy zum Kopieren und verlangt ein Häkchen „This key can only read usgs-landsat“; Frist 30 Tage wie `adr/0034` **(Empfehlung)**
2. Nur temporäre Nachweise (STS, mit Session-Token, höchstens 36 h), je Sitzung neu einzugeben
3. Rolle mit External ID (Muster von AWS) — braucht ein eigenes AWS-Konto der Plattform, also gegen „kein eigener Key“

**K5 — CLMS (CORINE) mit dem Key des Nutzers?**
1. Vorerst **nicht**: Der Token-Austausch ist Token-Logik (`ENTSCHEIDUNGEN` §3, B8), der Dienstschlüssel hat weder Ablauf noch Scopes, und der Auftragsweg bringt keine Kacheln. CORINE kommt, sobald es auf CDSE liegt, als Datensatz des Anbieters `cdse` (S3-Key, keine neue Art; vorher die Bedingungen von CDSE §3 für Nicht-Sentinel-Inhalte prüfen); bis dahin bleibt CORINE gelistet **(Empfehlung)**
2. Ja, nur für Jobs, neue Art `jwt_service_key` mit Austausch in `gateway`; Satz in `ENTSCHEIDUNGEN` §3 und B8 nachtragen
3. Nur W4 (Runner), keine Ablage auf der Plattform

**K6 — Format von `providers.yaml`?**
1. Unterblock je Art (`s3`, später `jwt`), Pflichtblock `billing` für jeden Anbieter, `token_host` nur bei Austausch-Arten; eingeführt mit dem ersten Anbieter, der es braucht, `billing.model: none` schon mit dem ersten CDSE-Eintrag (M5-47) **(Empfehlung)**
2. Flache, je Art freiwillige Felder auf oberster Ebene
3. Eine eigene Datei je Art

**K7 — Wann die Nachträge zu `adr/0034` und `adr/0027` (§8)?**
1. Im ersten Commit der Aufgabe, die den ersten Anbieter außer CDSE baut; bei K1 = 1 und K5 = 1 nur §6.2 als kurzer Nachtrag mit M5-45 **(Empfehlung)**
2. Jetzt als eigener kleiner Doku-PR nach den Antworten
3. Gar nicht; dieser Bericht genügt als Verweis

**K8 — Messpunkte für Otto (§10) vor M5-46?**
1. Ja, N1–N6 mit eigenen Konten, lokal, nie in CI oder Cloud-Sitzungen; N4–N6 nur bei K1 = 2, N1–N3 nur bei K5 = 2 **(Empfehlung)**
2. Nur die AWS-Punkte
3. Keine; die Umsetzung misst mit Fixture-Servern

**K9 — Rechtsrat?**
1. Die Fragen an den Anwalt (vor dem öffentlichen Betrieb, `adr/0034` F9) um zwei Punkte erweitern: Kosten auf dem Konto des Nutzers durch die Plattform (Haftung bei Fehlern, Transparenz) und Nutzung von AWS- und CLMS-Nachweisen über eine fremde Plattform **(Empfehlung)**
2. Erst, wenn Requester Pays über W3 gebaut wird
3. Nicht nötig

## 9a. Antworten Otto (08.12.2026)

| Frage | Antwort | Folge |
|---|---|---|
| K1 | **1:** Requester Pays vorerst nicht über `W3`; Landsat über den Planetary Computer prüfen; Requester Pays nur im lokalen Runner (W4) | Landsat bleibt gelistet bis zur Messung (`adr/0018` Teil B) und einer Antwort zu `adr/0022` F6; Punkt 11 in §11 im Chat geprüft (P\*) |
| K2–K4 | entfallen mit K1 = 1 | stehen in §9 für später, falls K1 neu entschieden wird |
| K5 | **1:** CLMS-Key vorerst nicht; CORINE über CDSE, sobald es dort liegt | CORINE bleibt gelistet; Stand auf der Statusseite der EEA (§3.2), für CORINE offen |
| K6 | **1:** Unterblock je Art, Pflichtblock `billing`, `token_host` nur bei Austausch-Arten; `billing.model: none` mit dem ersten CDSE-Eintrag (M5-47) | Nachtrag zum Format mit M5-47 (§6) |
| K7 | **1:** Nachträge zu `adr/0034` und `adr/0027` im ersten Commit der Aufgabe, die den ersten Anbieter außer CDSE baut; mit K1 = 1 und K5 = 1 nur §6.2 als kurzer Nachtrag mit M5-45 | M5-45 trägt `adr/0034` §6.2 nach (CLMS und AWS: vorerst nicht, Verweis auf diesen Bericht) |
| K8 | **1;** mit K1 = 1 und K5 = 1 entfallen die Messpunkte N1–N6 vorerst | §10 ruht |
| K9 | **1:** zwei Fragen auf die Agenda für den Anwalt | `m6-12-oeffentlicher-betrieb.md` §5, R26 (Kosten auf dem Konto des Nutzers) und R27 (Nachweise von AWS und CLMS über eine fremde Plattform) |

## 10. Messpunkte für Otto

**Ruhen vorerst** (K8 = 1 mit K1 = 1 und K5 = 1); sie gelten wieder, wenn K1 oder K5 neu entschieden wird.

Mit eigenen Konten, lokal, nie in CI oder Cloud-Sitzungen; keine Adresse, keine Item-ID, keine Konto-ID und kein Key ins Repo.

- **N1 CLMS-Schlüssel:** Dienstschlüssel anlegen: Ablauf wählbar, Zahl je Konto, Widerruf wirkt sofort? Wozu dient `ip_range`? Lebensdauer des Access-Tokens. Zuerst: Liegt CORINE schon auf CDSE (STAC von CDSE, anonym durchsuchbar)? Dann entfallen N1–N3.
- **N2 CLMS-Auftrag:** CORINE (Raster 100 m) über die API bestellen: Dauer bis zum Link, Größe, braucht der Link einen Nachweis, auf welchem Host liegt er.
- **N3 CLMS-Bedingungen:** Was sagen die Nutzungsbedingungen des Portals zur Nutzung über eine fremde Anwendung? Ggf. Anfrage an den Servicedesk des CLMS (Otto).
- **N4 AWS-Prüfweg:** Mit einem IAM-Nutzer mit reiner Lese-Policy: `HEAD` auf ein kleines Objekt in `usgs-landsat` mit Kopfzeile → `200`? Ohne Kopfzeile, mit falschem Secret, mit gelöschtem Key → welche Codes? Steht die Access-Key-ID im Fehlertext?
- **N5 AWS-Kosten:** Nach einem bekannten Abruf (z. B. 1 GB) den Posten im Cost Explorer ablesen: Satz je GB, Satz je Anfrage, gilt das Freikontingent?
- **N6 Landsat-COGs:** innere Übersichten und Kachelgröße (`gdalinfo`) einer Szene; Zahl der Bereichsanfragen je Kachel bei z10.

## 11. Im Chat prüfen

Alles mit S, vor einer Annahme an der Quelle zu lesen:

1. CLMS: Ist die API-Doku (`eea/clms-api-docs`, Stand Januar 2025) noch aktuell; Ablauf, Zahl und Reichweite der Dienstschlüssel; Bedeutung von `ip_range`; braucht der Download-Link einen Nachweis (§3.2).
2. CLMS: Nutzungsbedingungen des Portals zu fremden Anwendungen; Datenschutz-Hinweis (Protokolle, IP) (§3.2).
3. CLMS: Datenpolitik und Delegierte VO (EU) 1159/2013 im Wortlaut zu Weitergabe und Bearbeitung; kostenlos für alle (§3.2).
4. CORINE ohne neue Art: liegt es auf CDSE (Migrationsstand laut Statusseite der EEA, Katalog), gelten dort die Bedingungen von CDSE §3 für Nicht-Sentinel-Inhalte; Kartendienste und Datenkatalog der EEA ohne Konto (§3.2, §5).
5. AWS: Signatur V4 als Pflicht für Requester Pays (§3.3).
6. AWS: genügt `s3:GetObject` auf `arn:aws:s3:::usgs-landsat/*`, braucht es `s3:ListBucket`, lässt die Bucket-Policy fremde Konten zu (§3.3).
7. AWS: Preise in `us-west-2` (GET, Transfer ins Internet, Freikontingent und ob es für Requester Pays gilt) mit Datum (§4).
8. AWS: Customer Agreement zu Nachweisen in Drittdiensten (§3.3).
9. AWS: Budgets und Budget Actions als harter Stopp; „Spend Limits“ gibt es seit 2026 und pausieren Ressourcen (im Chat geprüft, P\*), ob sie Abrufe aus fremden Requester-Pays-Buckets stoppen, ist nicht belegt (§4).
10. USGS: Seite „Landsat Commercial Cloud Data Access“, Bedingungen und Hinweise zu Drittplattformen (§3.3).
11. ~~Planetary Computer: wird `landsat-c2-l2` mit anonymem SAS-Token weiter angeboten~~ **P\*, im Chat geprüft (Otto, 08.12.2026):** ja, anonyme SAS-Tokens, „you don't have to be a registered Planetary Computer user“. Offen bleiben die Bedingungen für Drittplattformen und das Verhältnis zu „Planetary Computer Pro“ (§5).
12. Landsat-COGs mit inneren Übersichten (§7, N6).

## 12. Quellen

**P\* (über das Abrufwerkzeug gelesen, 08.12.2026):**

- AWS S3, Requester Pays (GitHub-Spiegel der Doku, Stand nicht geprüft):
  - https://raw.githubusercontent.com/awsdocs/amazon-s3-userguide/main/doc_source/RequesterPaysBuckets.md
  - https://raw.githubusercontent.com/awsdocs/amazon-s3-userguide/main/doc_source/ObjectsinRequesterPaysBuckets.md
- AWS IAM (GitHub-Spiegel):
  - https://raw.githubusercontent.com/awsdocs/iam-user-guide/main/doc_source/id_credentials_access-keys.md
  - https://raw.githubusercontent.com/awsdocs/iam-user-guide/main/doc_source/id_credentials_temp_request.md
  - https://raw.githubusercontent.com/awsdocs/iam-user-guide/main/doc_source/access_policies.md
  - https://raw.githubusercontent.com/awsdocs/iam-user-guide/main/doc_source/best-practices.md
  - https://raw.githubusercontent.com/awsdocs/iam-user-guide/main/doc_source/id_roles_create_for-user_externalid.md
- Registry of Open Data on AWS:
  - https://raw.githubusercontent.com/awslabs/open-data-registry/main/datasets/usgs-landsat.yaml
  - https://raw.githubusercontent.com/awslabs/open-data-registry/main/README.md
- CLMS-API-Doku (`eea/clms-api-docs`, Branch `master`):
  - https://raw.githubusercontent.com/eea/clms-api-docs/master/source/authentication.md
  - https://raw.githubusercontent.com/eea/clms-api-docs/master/source/download.md
  - https://raw.githubusercontent.com/eea/clms-api-docs/master/source/basic.md
  - https://raw.githubusercontent.com/eea/clms-api-docs/master/source/introduction.md
  - https://raw.githubusercontent.com/eea/clms-api-docs/master/source/others/token.json (Beispiel ohne echten Schlüssel)
- CDSE:
  - https://raw.githubusercontent.com/eu-cdse/documentation/publish/Data/CopernicusServices/CLMS.qmd
  - https://raw.githubusercontent.com/eu-cdse/documentation/publish/Quotas.qmd
  - Meldung zur Aufnahme der CLMS-Produkte, 23.03.2026: https://dataspace.copernicus.eu/node/3136
  - Bedingungen: https://dataspace.copernicus.eu/node/10
- GDAL:
  - https://raw.githubusercontent.com/OSGeo/gdal/master/doc/source/user/virtual_file_systems.rst
  - https://raw.githubusercontent.com/OSGeo/gdal/master/doc/source/user/configoptions.rst

**P\* (im Chat geprüft, Otto, 08.12.2026):**

- Planetary Computer, SAS-Tokens: https://planetarycomputer.microsoft.com/docs/concepts/sas
- CDSE-Meldung zu CLMS, 23.03.2026: https://dataspace.copernicus.eu/node/3136 (auch oben)
- AWS Spend Limits: https://docs.aws.amazon.com/accounts/latest/reference/create-spend-limit.html (Wirkung auf fremde Requester-Pays-Buckets nicht belegt)

**Genannt als Quelle, Stand für CORINE offen:** Statusseite der EEA „CLMS → CDSE Migration Status“ (wöchentlich), https://library.land.copernicus.eu/products/CDSE_Migration_CLMS_CDSE_Migration_Status.html

**Nicht erreichbar aus der Sitzung (DNS, außerhalb der erlaubten Domains):** https://docs.aws.amazon.com/AmazonS3/latest/userguide/RequesterPaysBuckets.html, https://aws.amazon.com/s3/pricing/, https://aws.amazon.com/ec2/pricing/on-demand/, https://aws.amazon.com/agreement/, https://www.usgs.gov/landsat-missions/landsat-commercial-cloud-data-access, https://planetarycomputer.microsoft.com/docs/concepts/sas, https://learn.microsoft.com/en-us/azure/planetary-computer/get-collection-sas-token, https://eea.github.io/clms-api-docs/, https://land.copernicus.eu/en/data-policy, https://land.copernicus.eu/en/personal-data-protection, https://library.land.copernicus.eu/products/CDSE_Migration_CLMS_CDSE_Migration_Status.html, https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32013R1159, https://www.eea.europa.eu/en/about/privacy; `403`: https://dataspace.copernicus.eu/node/11.

**S:** Vorwissen und Suchtreffer zu Preisen, Budgets, Planetary Computer, Datenpolitik und Datenschutz des CLMS, Migrationsstand von CLMS auf CDSE (§11).

**Im Repo (P):** wie unter „Grundlage“.

## 13. Prüfung

`pytest backend/tests/test_plans_layout.py backend/tests/test_decision_log_format.py` aus der Repo-Wurzel: 9 bestanden (08.12.2026, Fassung 1 und Fassung 2). Kein Code geändert; Lint und weitere Tests betreffen diesen Bericht nicht.
