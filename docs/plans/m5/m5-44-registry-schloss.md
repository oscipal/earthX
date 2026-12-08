# M5-44 — Registry für Keys und Schloss: Plan

**Stand:** 08.12.2026, **Fassung 2:** R1–R8 = 1 (Otto, 08.12.2026, §7a); gebaut nach §8. **Stufe B mit Frontend**, ein Draft-PR [#541](https://github.com/oscipal/earthX/pull/541).
**Aufgabe:** M5-44 aus `adr/0034` §10 (Zeile M5-44); M6-Plan §6 (Zeile M5-44, hängt von M6-15 ab, erledigt); `adr/0043` §10 (Zeile M5-44: „unverändert nach `adr/0034` §10; hängt nicht am Login“).
**Grundlagen:** `adr/0034` (§4 W3, §8, §10, §12, Antworten F1–F10), `adr/0027` (§4.4 W3, §6.1, R-Z), `adr/0043` (§7.2, §10, §11, §13a: I6 = 1, I7 = 1, Bindung V1), M6-Plan §6, M5-Plan §2 Punkte 3, 6, 9, 10 und §6.2 (Zeile M5-44 bis M5-48), `plans/m5/m5-36-grenzen-je-host.md` (G1), `plans/querschnitt/takt-je-adresse.md` (§3.3, §4 PR 2), `docs/ui/leitfaden.md` (§2, §3, §4, §8a), `adr/0002`.

Belegstufen: **P** am Quelltext bzw. Dokument gelesen (Stand `main` e471369), **A** eigene Ableitung. Keine Anfrage an eine Quelle; Hosts und Anbieter in Tests nur synthetisch (`example.org`, Anbieter `example`).

---

## 1. Umfang

Was M5-44 baut (nach `adr/0034` §10, §8):

1. **Erster Commit (F10):** die Sätze für `ENTSCHEIDUNGEN` §1/§3 im Wortlaut aus `adr/0034` §12 als „Nachtrag Otto“, dazu die Doku-Nachträge aus `adr/0034` §10. Wo ein Satz vom heutigen Stand abweicht, steht er in §6 und als Frage R6/R7, nicht still angepasst.
2. **Backend, Registry:**
   - neue Datei `backend/catalog/providers.yaml` und Lader `earthx/catalog/providers.py` mit Startcheck (Format §3.1);
   - Feld `credential` in `hosts.yaml` (optional je Host) und im Lader `catalog/hosts.py`;
   - Startcheck zwischen beiden Dateien und den Einträgen (`adr/0034` §8.1, §8.2): jeder `key_hosts`-Eintrag hat eine Zeile mit passendem `credential` und umgekehrt;
   - `W3` in `account_paths` freigegeben, mit den Regeln aus `adr/0034` §8.1 in `DatasetConfig._check_access` und `DatasetRegistry`;
   - `earthx:access` in der Collection: Anbieter und Weg für das Schloss (§3.3, R3).
   - **Echte Zeilen erst mit M5-47:** Eine Host-Zeile ohne vollen Eintrag ist ein Ladefehler (M5-36 G1). Geprüft wird an Fixtures.
3. **Frontend, Data catalogue:**
   - Schloss statt Marke „Account“ an Datensätzen mit `W3`, Zustand „zu“ (Status kommt erst mit M5-45);
   - Klick auf das Schloss oder „Unlock“ öffnet ein kleines Formular beim Datensatz: Felder nach dem Anbieter, Link „Create a key at <provider>“, „Unlock“ gesperrt mit Grund im Tooltip (R5). Nichts wird gespeichert oder gesendet;
   - Oberflächentexte nur Englisch, nach `docs/ui/leitfaden.md`; Leitfaden §2 und §3 werden nachgetragen.

Was M5-44 **nicht** baut: Ablage, Routen `/keys`, Cookie, CSP (M5-45); `gateway`, `Credential`, `/vsis3/`, Prüfweg (M5-46, `gateway` bleibt unverändert); Kacheln mit Key, `403` mit `X-EarthX-Locked`, erster CDSE-Datensatz (M5-47); Jobs (M5-48); `.importlinter` (`jobs → identity` kommt mit M5-48); nichts unter `.github/`.

## 2. Befund am Code [P]

- **`earthx:access` gibt es schon** (`catalog/collection.py`): `token_free_checked_at`, `method`, `cors`, `account`, `account_provider`, `account_paths`. Anbieter und Weg stehen also bereits in der Collection; M5-44 ergänzt nur, was das Formular braucht (R3), und lässt `W3` zu. `architekturplan.md` 5.1 sagt „in M5 immer leer“ zu `account_paths`; das wird nachgetragen.
- **`_check_access`** (`catalog/registry.py`) lehnt jeden Wert in `account_paths` ab und hält jede Konto-Quelle auf der B11-Stufe „catalog“. Alle neun vollen Einträge haben `account: none`.
- **`account_provider`** ist heute ein freier Name „für Hinweis und Link“; bei gelisteten Einträgen z. B. „EU Login“, „Amazon Web Services“ (`catalog/listed.py`). Mit `W3` muss er ein Schlüssel aus `providers.yaml` sein (`adr/0034` §8.1); ohne `W3` bleibt er frei. Gelistete Einträge bleiben unverändert (`adr/0034` §8.3: kein Schloss).
- **`hosts.yaml`** (`catalog/hosts.py`): genau ein Schlüssel `hosts`, je Host `connections`, `reason`, optional `interval_s`, `timeout_s`; jedes weitere Feld ist ein Ladefehler. `DatasetRegistry._check_hosts` verlangt je Host eines Eintrags oder einer Harvest-Quelle eine Zeile und umgekehrt (G1). Der Prototyp-Ordner darf ein eigenes `hosts.yaml` haben (`catalog/datasets.py`).
- **Frontend:** `catalogue.ts` (`accountOf`) und `components/DataCatalogue.tsx` zeigen die Marke „Account“ und statt „Add“ den Link „Source“ mit Tooltip „Needs an account at the source“. Der Browser-Check `frontend/e2e/data-catalogue.cjs` hat schon eine erfundene Konto-Collection. Symbole nur über `components/icons.ts` (Leitfaden §3); `lock` und `lock-open` sind noch nicht eingetragen.

## 3. Entwurf

### 3.1 `providers.yaml`

Format nach `adr/0034` §8.2, ein Eintrag je Anbieter, ein Key je Anbieter:

```yaml
providers:
  example:                              # nur in Fixtures; der Schlüssel ist account_provider im Eintrag
    title: Example Space Agency
    credential: s3                      # Art des Keys; bekannt ist nur s3 (adr/0034 §6.1, F4)
    fields: [access_key_id, secret_access_key, expires_on]
    check: s3_head                      # Name des Prüfwegs; gebaut in M5-46, hier nur als Name geprüft
    key_hosts: [data.example.org]
    connections_per_key: 4
    create_key_url: https://www.example.org/keys
    terms_url: https://www.example.org/terms
    results_shareable: true             # Pflicht, ohne Vorgabe (F6); setzt Otto je Anbieter
    path_checked_at: null               # Datum des letzten Prüflaufs; Pflicht über „catalog“ (R4)
```

Startcheck des Laders (wie `catalog/hosts.py`, Fehler mit Datei, Anbieter und Feld):

- Schlüssel des Anbieters: Kleinbuchstaben, Ziffern, `_`; genau diese Felder, alle Pflicht (R4 zu einem Prüfdatum);
- `credential` aus einer festen Liste je Art, `fields` genau die Felder dieser Art (für `s3`: `access_key_id`, `secret_access_key`, optional `expires_on`), `check` aus der Liste der Prüfwege dieser Art;
- `key_hosts` nicht leer, je Host in der Schreibweise von `gateway` (`normalize_host`), kein Host bei zwei Anbietern;
- `connections_per_key` ganze Zahl von 1 bis zur Grenze je Host (`MAX_CONNECTIONS_PER_HOST`);
- `create_key_url`, `terms_url` nur `https`, ohne Query mit Werten (keine Kennung im Repo);
- `results_shareable` echtes `true`/`false`, kein Vorgabewert;
- kein Feld, das wie ein Key aussieht: Der Lader kennt keine Werte-Felder, nur Namen.

### 3.2 `hosts.yaml`: Feld `credential`

- Optionales Feld je Host: `credential: <anbieter>`. `HostLimit` bekommt `credential: str | None = None`; sonst ändert sich am Format nichts (kein neuer Schlüssel auf oberster Ebene).
- Startcheck in `DatasetRegistry` (`adr/0034` §8.2): jeder Host aus `key_hosts` hat eine Zeile mit `credential` desselben Anbieters, jede Zeile mit `credential` steht in den `key_hosts` dieses Anbieters. Ein Anbieter ohne Datensatz mit `W3` ist ein Fehler (seine Key-Hosts hätten nach G1 keinen Leser).
- Der Prototyp-Ordner bekommt kein eigenes `providers.yaml`; `credential` in seinem `hosts.yaml` ist ein Ladefehler (R8).
- `gateway` liest `hosts.yaml` nie (`catalog/hosts.py`, Docstring); `credential` wirkt erst mit M5-46.

### 3.3 `W3` in der Registry (`adr/0034` §8.1)

- `account_paths` darf `W3` enthalten, sonst weiter nichts (W2a, W2b, W4 bleiben gesperrt).
- `W3` nur mit `account: free_account` (R1 zu `requester_pays`) und einem `account_provider`, den `providers.yaml` kennt.
- Jeder Host aus `source.asset_hosts` ist Key-Host desselben Anbieters; der Host von `source.endpoint` ist es nicht, solange der Katalog anonym gelesen wird.
- Mit `W3` darf die B11-Stufe über „catalog“ hinaus; die Stufe selbst bleibt Ottos Einstufung. Ohne `W3` bleibt alles wie heute (W0).
- `token_free_checked_at` bleibt bei `free_account` leer (heutige Regel).
- `earthx:access` (R3): bei `W3` zusätzlich `provider` mit `id`, `title`, `fields`, `create_key_url`; nichts davon bei Einträgen ohne `W3`. `key_hosts`, `connections_per_key`, `check` und `results_shareable` bleiben intern.

### 3.4 Frontend

- `catalogue.ts`: `lockOf(collection)` liefert den Anbieter (aus `earthx:access.provider`), wenn `account_paths` `W3` enthält, sonst `null`. `accountOf` bleibt für Einträge ohne `W3`.
- `DataCatalogue.tsx`:
  - statt `<Badge>Account</Badge>` ein Knopf nur mit Symbol `lock` (`aria-label` „Unlock“, Tooltip „Needs a key from <provider title>“), Platz und Größe wie die Marke;
  - Klick öffnet unter der Zeile ein Formular: je Feld aus `fields` ein Eingabefeld (Beschriftung „Access key ID“, „Secret access key“, „Expires on“; Secret als `type="password"`, `autocomplete="off"`), Link „Create a key at <provider title>“ (neuer Tab, `noopener noreferrer`), Knopf „Unlock“;
  - Felder und „Unlock“ gesperrt mit `aria-disabled` und Grund im Tooltip (R5); kein `fetch`, kein `localStorage`, kein Wert verlässt das Formular;
  - „Source“ statt „Add“ bleibt bis M5-47 (R2).
- Leitfaden: §2 Begriffe (Schloss, „Unlock“, Formular), §3 Tabelle (`lock`, `lock-open` für M5-45), Zeile „Data catalogue“ (Marke „Account“ nur noch ohne `W3`).

### 3.5 Überschneidung mit „Takt je Adresse“ (#529, A-Reihe)

Der Plan `plans/querschnitt/takt-je-adresse.md` ändert in PR 2 `hosts.yaml` und `catalog/hosts.py`: neue Liste `address_separate` auf oberster Ebene, Lader dafür, Tests in §5.2. Noch kein PR dazu offen (Stand 08.12.2026).

- **Format:** M5-44 fügt nur ein optionales Feld in einer Host-Zeile hinzu und ändert die oberste Ebene nicht. `address_separate` und `credential` berühren sich inhaltlich nicht: Key-Hosts haben eine eigene Zeile und werden nach §3.3 dort nie gruppiert.
- **Textkonflikte:** dieselben Stellen in `catalog/hosts.py` (`_FIELDS`, `HostLimit`, Prüfung der obersten Ebene `set(data) != {"hosts"}`) und in den Tests des Laders. Wer zweiter kommt, löst sie in wenigen Zeilen; M5-44 schreibt `credential` als eigene kleine Funktion, damit der Konflikt nur an `_FIELDS` und am Rückgabewert hängt.
- **Infoseite:** PR 2 dort liest nur die Tabelle der Hosts aus; `credential` zeigt sie nicht (es ist kein Takt). Falls sie alle Felder einer Zeile ausgibt, wäre das ein Folgepunkt dort.
- **`ReadSlots`/Politiken:** M5-44 ändert sie nicht; `connections_per_key` wird erst mit M5-47 durchgesetzt.

## 4. Dateien

| Datei | Änderung |
|---|---|
| `docs/ENTSCHEIDUNGEN_2026-09-18.md` | §1, §3: „Nachtrag Otto“ im Wortlaut aus `adr/0034` §12 (erster Commit) |
| `docs/adr/0027-quellen-mit-konto.md`, `docs/projektuebersicht.md`, `docs/KLAERUNGEN.md`, `docs/architekturplan.md`, `docs/plans/m5/m5-discovery-und-suche.md` | Doku-Nachträge (erster Commit, §6) |
| `backend/catalog/providers.yaml` | neu, ohne Anbieter (R4) |
| `backend/earthx/catalog/providers.py` | neu: Lader und Startcheck |
| `backend/earthx/catalog/hosts.py` | Feld `credential` |
| `backend/earthx/catalog/registry.py` | `_check_access` mit `W3`, Abgleich Anbieter ↔ Hosts ↔ Einträge |
| `backend/earthx/catalog/datasets.py` | `providers.yaml` lesen und an die Registry geben |
| `backend/earthx/catalog/collection.py` | `earthx:access.provider` bei `W3` |
| `backend/catalog/hosts.yaml` | nur der Kopfkommentar (Feld `credential`), keine Zeile |
| `backend/tests/catalog/…`, `backend/tests/fixtures/…` | Tests und synthetische Fixtures (§5) |
| `frontend/src/catalogue.ts`, `types.ts`, `components/DataCatalogue.tsx`, `components/icons.ts`, CSS | Schloss und Formular |
| `frontend/src/*.test.ts(x)`, `frontend/e2e/data-catalogue.cjs` | Tests, Browser-Check |
| `docs/ui/leitfaden.md`, `docs/ENTSCHEIDUNGSLOG.md` | Begriffe, Symbole; Log-Zeilen |

Richtwert [A]: Code ohne Tests und Doku etwa 250 Zeilen (Backend rund 150, Frontend rund 100); mit Tests über 400. Die Doku des ersten Commits kommt dazu. Liegt der PR deutlich darüber, nennt er es.

## 5. Tests

**Backend** (Fehlerfälle, falsche Eingaben, zweckfremde Nutzung):

- `providers.yaml`: leere Datei bzw. leere Abbildung (R4), fehlendes und überzähliges Feld, `results_shareable` fehlt oder ist `"yes"`, unbekannte Art und unbekannter Prüfweg, `fields` passt nicht zur Art, Host falsch geschrieben (Großbuchstaben, Port, IP, Schema), Host bei zwei Anbietern, `connections_per_key` 0, zu groß, `true`, Gleitzahl, URL mit `http` oder Query, Anbieter-Schlüssel mit Großbuchstaben oder Leerzeichen.
- `hosts.yaml`: `credential` leer, keine Zeichenkette, unbekannter Anbieter; Key-Host ohne `credential`, Zeile mit `credential` außerhalb `key_hosts`, `credential` eines anderen Anbieters; `credential` im Prototyp-`hosts.yaml`.
- `_check_access`: `W3` mit `none`, `anonymous_token`, `requester_pays` (nach R1), `paid`; unbekannter Anbieter; Asset-Host kein Key-Host; Endpunkt ist Key-Host; Stufe über „catalog“ mit und ohne `W3`; W2a, W2b, W4 weiter abgelehnt; `W3` doppelt; Prototyp-Eintrag mit `W3` (R8).
- Collection: `earthx:access.provider` nur bei `W3`, ohne interne Felder; keine Werte, die wie ein Key aussehen.
- Bestand: Die Registry aus `backend/catalog` lädt unverändert (`test_registry_smoke_offline.py`), `providers.yaml` ohne Anbieter.

**Frontend:** `catalogue.test.ts` (`lockOf`), `DataCatalogue.test.tsx` (Schloss statt „Account“, Formular mit Feldern des Anbieters, gesperrt mit Tooltip, kein Netz und kein `localStorage` beim Klick auf „Unlock“, „Account“ bleibt ohne `W3`, gelistete Einträge ohne Schloss); Browser-Check `e2e/data-catalogue.cjs` mit einer erfundenen `W3`-Collection.

**Läufe in der Sitzung** (nacheinander, nie zwei gleichzeitig): `pytest` für `backend/tests/catalog` und die geänderten Testdateien, `test_module_boundaries.py`, `test_registry_smoke_offline.py`, `test_plans_layout.py`, `test_decision_log_format.py`; `ruff check backend`; `lint-imports --config .importlinter`; im Frontend `npx tsc -b --pretty false`, `npm run lint`, `vitest` der geänderten Dateien, Browser-Check `data-catalogue.cjs`. Die volle Suite läuft in der CI.

**Lokal bei Otto:** kein Block. Nach R8 = 1 lehnt der Lader nur `W3` und `credential` im Prototyp-Ordner ab; beides kann dort heute nicht stehen, weil der Lader `credential` bisher gar nicht kannte und `account_paths` leer sein musste.

## 6. Abweichungen zwischen `adr/0034` (November) und heute

| Stelle | `adr/0034` | heute | Folge für M5-44 |
|---|---|---|---|
| Bindung des Keys | anonyme Sitzung des Browsers, nach M6 an das Konto (§5.2, §8.1 W3, §10 M6) | **Keys nur mit Konto, an Konto und Gerät gebunden (V1), keine anonymen Zeilen, keine Übernahme** (`adr/0043` I7 = 1, Nachtrag M6-17a in `adr/0034` §5.2, §10) | Doku-Nachträge zu W3, Prinzip 2 und `projektuebersicht.md` §6 sagen das nach heutigem Stand (R6) |
| `projektuebersicht.md` §6, Vorschlag §12 | „vor dem Login an die Sitzung gebunden“ | wie oben | Wortlaut-Frage R6 |
| M6-Plan §6, Absatz „M5-44 bis M5-48“ | „beim ersten Login übernimmt das Konto die Zeilen der Sitzung, auf Bestätigung“ | entfällt (I7 = 1) | Nachtrag im M6-Plan (R6) |
| Anbieter | nur CDSE mit S3-Schlüssel (§6.1, F4) | **M5-Plan §6.2: drei Anbieter zugleich** (CDSE; CLMS mit API-Schlüssel des EU-Login-Kontos; Landsat C2 L2 mit eigenem AWS-Zugang, Requester Pays); „M5-44 erster Commit zusätzlich: Nachtrag zu `adr/0034` §5/F4 für die Key-Arten von CLMS und AWS“ | Key-Arten von CLMS und AWS sind nicht untersucht; `W3` mit `requester_pays` widerspricht §8.1. R1 |
| Formular | Status und Speichern nach M5-45 mit anonymer Sitzung | M5-45: „Formular nur angemeldet“ (`adr/0043` §10) | Grund im Tooltip von „Unlock“ (R5) |
| Instanzschlüssel | KMS (F2) | Datei (I6 = 1); in `adr/0034` schon nachgetragen | keine; nicht Teil von M5-44 |
| `adr/0034` §12 | Zeilen `ENTSCHEIDUNGEN` §2 und `architekturplan.md` 1.2, 6.1, 13 | §10 „Doku-Nachträge“ nennt sie nicht, F10 nur §1/§3 | R7 |
| §8.1 Prüfdatum | `providers.yaml` trägt „den letzten erfolgreichen Prüflauf des Wegs mit Fixture-Server“ | das Beispiel in §8.2 hat kein solches Feld | R4 |

**Wortlaut, den der erste Commit einträgt** (unverändert aus `adr/0034` §12, kein Widerspruch zu `adr/0043` gefunden):

- `ENTSCHEIDUNGEN` §1, nach „Die fertige Plattform enthält nichts, was einen Token braucht“: „*Nachtrag Otto:* Ausnahme (Otto, 11.11.2026): Datensätze, die der Nutzer mit seinem eigenen Key freischaltet (`adr/0034`). Die Plattform hat keinen eigenen Key.“
- `ENTSCHEIDUNGEN` §3, nach dem Satz zur Token-Logik: „*Nachtrag Otto:* Token pro Connector nach `adr/0034`, Nachweis des Nutzers je Lesevorgang an GDAL (nie prozessweit); `auth.py` und MAAP-OIDC bleiben ausgeschlossen.“

**Doku-Nachträge** (aus `adr/0034` §10 und §12, Vorschlag nach heutigem Stand; jeder als „Nachtrag M5-44 (`adr/0034`)“ gekennzeichnet):

| Dokument | Vorschlag |
|---|---|
| Prinzip 2 | „Token-freie Quellen zuerst; Quellen mit Key nur mit dem Key des Nutzers (`adr/0034`).“ (wörtlich §12) |
| `projektuebersicht.md` §6 | Token-Verwaltung vorgezogen nach `adr/0034`; Keys nur mit Konto, an Konto und Gerät gebunden (`adr/0043` §7.2, I7 = 1) — statt „vor dem Login an die Sitzung gebunden“ (R6) |
| `KLAERUNGEN` B8 | „`gateway` setzt den Nachweis des Nutzers nur für Key-Hosts aus der Registry; es holt und speichert keinen.“ (wörtlich §12) |
| `adr/0027` | F6 erledigt durch `adr/0034`; §4.4 W3: Bedeutung nach `adr/0034` §8.1, Bindung nach `adr/0043` V1; §6.1: mit `W3` Kartenlayer und Processing für Nutzer mit gültigem Key, Startcheck nach `adr/0034` §8.1; R-Z: Auslegung für S3 nach F4 |
| `architekturplan.md` 3.1 | Zeile `identity`: dazu Keys der Nutzer (`adr/0034`, `adr/0043`); Zeile `jobs`: `identity` (nur Freigaben je Lauf, F3), umgesetzt mit M5-48 |
| `architekturplan.md` 5.1 | `earthx:access.account_paths`: `W3` freigegeben (`adr/0034`), `provider` bei `W3` |
| `architekturplan.md` 6.5, 11, 12.3 | 6.5 `/vsis3/` für Key-Hosts aus der Registry, weiter `https`; 11 „Reader ohne Secrets“ gilt für Key-Daten nicht, Ausgleich nach `adr/0034` §9 T2; 12.3 Regeln je Ebene nach `adr/0034` §7.2 |
| M5-Plan §2 Punkte 3, 6, 9 und §6.2 | 3 und 6: geändert durch Punkt 10 und `adr/0034`; 9: Ausnahme Coverage nach F7; §6.2: M5-44 erledigt mit Verweis auf diesen Plan |

## 7. Fragen an Otto

**R1 — Drei Anbieter oder zuerst CDSE?** M5-Plan §6.2 nennt CDSE, CLMS (API-Schlüssel des EU-Login-Kontos) und Landsat mit Requester Pays und verlangt im ersten Commit einen Nachtrag zu `adr/0034` §5/F4 für die Key-Arten von CLMS und AWS. Untersucht sind sie nicht; `W3` erlaubt `adr/0034` §8.1 nur mit `free_account`, Landsat wäre `requester_pays`.
1. M5-44 baut das Format offen für weitere Arten, bekannt ist nur `s3` und `W3` nur mit `free_account`; die Key-Arten von CLMS und AWS (samt `W3` mit `requester_pays` und Kostenanzeige) als eigene kleine Recherche der Stufe C vor M5-45 **(Empfehlung)**
2. M5-44 recherchiert CLMS und AWS selbst und legt den Nachtrag zu `adr/0034` im ersten Commit als Vorschlag vor; Bau erst danach
3. Nur CDSE; CLMS und Landsat aus M5-44 bis M5-48 streichen

**R2 — „Add“ bei einem Datensatz mit `W3` bis M5-47?**
1. „Source“ bleibt statt „Add“ wie heute bei Konto-Quellen; das Hinzufügen mit Coverage, Footprints und gesperrtem Raster (`adr/0034` §8.4) kommt mit M5-47 **(Empfehlung)**
2. Schon jetzt „Add“ mit Coverage und Footprints, Raster und Processing gesperrt (mehr Umfang, überschneidet M5-47)

**R3 — Wo stehen Titel, Felder und Link des Anbieters für das Formular?**
1. In `earthx:access` der Collection als `provider` (`id`, `title`, `fields`, `create_key_url`) nur bei `W3`; keine neue Route **(Empfehlung)**
2. Eigene Route `GET /keys/providers` in `api` (kommt mit M5-45 ohnehin unter `/keys`)

**R4 — `providers.yaml` vor dem ersten Datensatz und das Prüfdatum (§8.1)?**
1. Datei im Repo mit `providers: {}` und Kopfkommentar zum Format; Beispiel nur in Fixtures. Feld `path_checked_at` (Datum des letzten erfolgreichen Prüflaufs mit Fixture-Server) jetzt im Format, Pflicht als Datum, sobald ein Eintrag des Anbieters mit `W3` über „catalog“ hinausgeht; davor `null` erlaubt **(Empfehlung)**
2. Wie 1, aber das Prüfdatum erst mit M5-46, das den Prüfweg baut
3. Keine Datei bis M5-47; der Lader liest sie nur, wenn es sie gibt

**R5 — Was zeigt das gesperrte Formular in M5-44?**
1. Felder und „Unlock“ gesperrt, Tooltip „Sign in to store a key“; der Link zum Anbieter geht. Der Satz stimmt nach M5-45 („Formular nur angemeldet“) für Abgemeldete weiter; vorher sieht ihn niemand, weil es bis M5-47 keinen echten `W3`-Datensatz gibt **(Empfehlung)**
2. Tooltip „Keys can't be stored yet“, nach M5-45 ersetzt
3. Kein Formular in M5-44, nur das Schloss; das Formular kommt ganz mit M5-45

**R6 — Doku-Nachträge, die `adr/0043` überholt hat** (Prinzip 2 und B8 passen wörtlich; `projektuebersicht.md` §6, `adr/0027` W3 und der Absatz „M5-44 bis M5-48“ im M6-Plan nicht)?
1. Nach heutigem Stand schreiben: „Keys nur mit Konto, an Konto und Gerät gebunden (`adr/0043` V1, I7 = 1)“ statt „an die Sitzung gebunden“, mit Verweis auf beide ADRs; im M6-Plan die Übernahme beim ersten Login als entfallen vermerken **(Empfehlung)**
2. Wörtlich nach `adr/0034` §12 und daneben ein zweiter Satz „überholt durch `adr/0043` I7 = 1“

**R7 — Zeilen aus `adr/0034` §12, die §10 nicht nennt** (`ENTSCHEIDUNGEN` §2, `architekturplan.md` 1.2, 6.1, 13)?
1. `ENTSCHEIDUNGEN` nur §1/§3 (F10); der Inhalt der Zeile §2 steht im Nachtrag zu B8; `architekturplan.md` 1.2, 6.1, 13 bekommen Nachträge wie §1/§3 **(Empfehlung)**
2. Zusätzlich `ENTSCHEIDUNGEN` §2 als „Nachtrag Otto“ im Wortlaut aus §12
3. Nur die Liste aus §10

**R8 — Prototyp-Einträge mit `W3`?**
1. Nein: Der Startcheck lehnt `W3` und `credential` im Prototyp-Ordner ab; Prototypen lesen mit Ottos Konto über W5 (`adr/0027`, `adr/0024`) **(Empfehlung)**
2. Ja, mit den Anbietern der freigegebenen `providers.yaml`

## 7a. Antworten Otto (08.12.2026)

- **R1 = 1:** Format offen für weitere Arten, vorerst nur `s3`, `W3` nur mit `free_account`. Die Key-Arten von CLMS und AWS (samt `W3` mit `requester_pays`) untersucht die eigene Recherche **M6-28**, Stufe C, vor M5-45. Vermerkt im M5-Plan §6.2 und im M6-Plan §6.
- **R2 = 1, R3 = 1, R4 = 1, R5 = 1, R7 = 1, R8 = 1:** jeweils die Empfehlung.
- **R6 = 1:** Nachträge nach heutigem Stand (`adr/0043` I7 = 1); der Absatz „M5-44 bis M5-48“ im M6-Plan wird mit nachgezogen.
- **Zu #529:** `credential` optional, oberste Ebene von `hosts.yaml` unverändert. Wer später gemergt wird, holt `main` und löst die Textkonflikte im Lader.

## 8. Umsetzung

Nach den Antworten, in kleinen Commits: (1) Nachträge F10 und Doku, (2) `providers.yaml` und Lader, (3) `credential` in `hosts.yaml` und Abgleich, (4) `W3` in `_check_access` und `earthx:access`, (5) Frontend Schloss und Formular, (6) Leitfaden und Log.
