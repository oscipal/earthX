# V6 — Warteschlange des Onboardings: Plan-Schritt

**Status (28.11.2026):** Plan angenommen (Otto, 28.11.2026: F1 = 2, F2–F7 = 1, §13a), umgesetzt im selben Draft-PR [#446](https://github.com/oscipal/earthX/pull/446) (§14, §14.2).
**Aufgabe:** Vorarbeit V6 aus `adr/0031` §12, Auftrag von Otto vom 28.11.2026. **Stufe B.** Rahmen ist `docs/plans/m5/m5-discovery-und-suche.md` §6.2 (Zeile „V1–V9“ mit der Vorgabe für V6 zu abweichenden Lizenzangaben), Grundlage `docs/plans/m5/v2-profile.md`.
**Grundlagen:**
- `adr/0031` §4 (Warteschlange), §8 (zwei Wege), §9 (Abbruchregeln), §12 (V6), mit den Nachträgen aus `adr/0033`;
- `adr/0039` §3, §8.2, §8.3, §8.6 (dritter Weg „Anzeige“, F10), angenommen am 28.11.2026;
- `adr/0033` §8.4, §9; M5-20 F15 = 1 (Freigabe des vollen Wegs nach Regeln); M5-36 (`hosts.yaml`);
- `KLAERUNGEN.md` B8, B10, B11 (Nachtrag 27.11.), B13.

Belegstufen wie in `adr/0031`:
- **P:** am Quelltext gelesen (Stand `main` 229f9e7);
- **M:** in dieser Sitzung gemessen (lokal, ohne Netz, an den 45 Kandidaten unter `backend/catalog/candidates/`);
- **A:** eigene Ableitung.

---

## 1. Ziel

1. **`backend/catalog/onboarding.yaml`:** Ottos Steuerung mit `pin`, `hold`, `way` und `hosts_confirmed` (`adr/0031` §4.2). Die Datei liegt nie im Image und wird streng gelesen.
2. **`python -m earthx.discovery.queue`:** liest nur Dateien und braucht kein Netz und keine Datenbank. Je Kandidat rechnet das Skript:
   - den Weg nach §8 (`full` oder `listed`) mit Grund;
   - die Abbruchregeln nach §9, soweit sie aus Dateien folgen, dazu die Vorgabe zu Lizenzangaben;
   - die Reihenfolge nach §4.3.

   Es gibt die Warteschlange als Text (für Otto) oder als JSON (für den Lauf) aus.
3. **Erweiterbar für `adr/0039`:** Der Weg „Anzeige“ kommt als weitere Weg-Regel dazu, ohne Umbau von Steuerung, Reihenfolge und Ausgabe (§8).
4. **Ein Befehl für Otto** (PowerShell 5.1, `docker compose`), der die Warteschlange auf seinem Checkout ausgibt (§7.3).

**Nicht in V6:**
- das Anbinden selbst (Lauf, V7);
- die Probe (V1, erledigt mit M5-20);
- allgemeine Prüfungen je Eintrag (V3);
- der Prüfschritt `harvest-display` (`adr/0039` A2);
- `withdraw` (`adr/0031` §10.3, gehört zum Lauf-Dokument V7).

---

## 2. Ausgangslage [P, M]

- **Kandidaten:** 45 unter `backend/catalog/candidates/`, je `<gelistete ID>.yaml` und `.probe.json`: 6 aus `fsdi-stac`, 19 aus `govdata`, 20 aus `opendata-swiss`.
  - Alle haben `legal_status: cleared`, `decided_by: rules`, Stufe `processing`, `account: none` und `listed_state: published`.
  - Der Block `onboarding` (`way`, `profile`, `notes`) ist überall leer.
- **Formate laut Verify:** 26 COG, 1 GeoTIFF ohne COG-Aufbau (`ch.are.siedlung`), 17 HDF5, 1 unbekannt.
- **Hosts der Dateien:** `data.geo.admin.ch` (FSDI, steht schon in `swissalti3d`), `ge.ch` (20), `gdi.bsh.de` (19). Die beiden letzten stehen in keinem Eintrag.
- **Adapter:** Voll angebunden über einen STAC-Dialekt sind die Endpunkte von Earth Search und FSDI (`adapters/stac_api.py`, `DIALECTS`). Für CKAN-Quellen (`opendata-swiss`, `govdata`, `data-gv-at`) gibt es keinen Adapter.
- **Profile:** `elevation` (3 Vorbilder) und `land-cover` (2), seit V2 (#443) auf `main`. Die Kategorien der Kandidaten sind `infrastructure` 19, `boundaries` 16, `other` 6, `nature` 3, `population` 1. Keine trifft ein Profil.
- **`onboarding.yaml`** gibt es noch nicht. Das `Dockerfile` kopiert aus `catalog/` nur einzelne Dateien und Ordner; eine neue Datei kommt also nicht ins Image.

### 2.1 Befund zur Lizenzangabe der Probe (Anlass der Vorgabe) [P, M]

- **Wer schreibt `proprietary`:** Bei genau den 28 Kandidaten, deren Lizenz keine SPDX-ID hat, steht in der Probe `collection.license: proprietary`. Bei den 17 mit `DL-DE-BY-2.0` steht in beiden dasselbe.
  - Die Collection der Probe ist der **gelistete Eintrag aus Postgres** (`probe_document` nimmt `row.content`). Sie ist keine Antwort der Quelle.
  - `proprietary` schreibt `discovery/report.py`, wenn die Lizenz keine SPDX-ID hat. Das ist das Wort von STAC 1.0 für „siehe Link `rel=license`“; STAC 1.1 sagt `other`. Der Link daneben ist die URL derselben Lizenz aus `terms.yaml`.
  - Probe und Kandidaten-Datei kommen also aus demselben Eintrag in `terms.yaml`. Beim Vergleich von `proprietary` mit `cleared` steht unsere eigene Schreibweise gegen unsere eigene Entscheidung.
- **Was die Quelle sagt:** Die Lizenzangaben der Quelle stehen wörtlich in der Kandidaten-Datei unter `harvested.licence_statements`, z. B. die URL der Nutzungsbedingungen von opendata.swiss. Genau diese Angabe hat Otto in `terms.yaml` eingestuft, und die Regel hat sie getroffen.
  - Bei STAC-Quellen behandelt `discovery/stac.py` das Wort `proprietary` der Quelle schon heute als „siehe Link“ (Otto, 20.11.2026).
- **Eigene Angaben der Quelle in der Probe:** Nur die Items einer STAC-Quelle. Keines der 9 Items der 6 FSDI-Kandidaten trägt eine Lizenz.
- **Abweichung in der Stufe:** Auch `earthx:license_flags.tier` weicht bei allen 45 ab: in der Probe `catalog`, in der Kandidaten-Datei `processing`. Das ist gewollt, denn gelistete Einträge sind immer `catalog` (B11, Nachtrag 27.11.). Der Vergleich lässt die Stufe deshalb aus (§5.2).
- **Korrektur zu `v2-profile.md` §7:** Die dortige Vermutung („vermutlich das Feld `license` der Quelle“) trifft nicht zu.

### 2.2 `harvest/`-Branches (Nachtrag `adr/0033` in V6) [P]

Laut `adr/0031` §12 soll `queue` offene `harvest/`-Branches mit Lauf-Freigaben vor den Kandidaten ausgeben. Seit M5-67 und M5-20 F15 öffnet `scripts/harvest-cycle.ps1` den Lauf-PR jedoch selbst und merged ihn nach grünen Pflicht-Checks. Auf `origin` liegt heute kein `harvest/`-Branch. Zudem kennt ein Skript, das nur Dateien liest, keine entfernten Branches. Siehe F5.

---

## 3. `onboarding.yaml`

```yaml
# Ottos Steuerung der Warteschlange (adr/0031 §4.2). Jede Zeile nennt die gelistete ID eines Kandidaten
# (= Dateiname unter candidates/<quelle>/ ohne .yaml).
pin:                              # vor allen anderen, in dieser Reihenfolge
- fsdi-stac.ch.agroscope.fokuskarte-voegel
hold:                             # wartet, mit Grund
- id: opendata-swiss.<...>
  reason: unit and sign of the heights unclear
  since: 2026-11-28
way:                              # Weg erzwingen (§4.3)
  govdata.<...>: listed
hosts_confirmed:                  # neue Hosts, von Otto bestätigt (adr/0031 §9 Fall 7, F11)
- host: ge.ch
  confirmed_on: 2026-11-28
```

- **Lesen:**
  - mit dem strengen YAML-Leser der Einträge (`entry_files.read_yaml`, ohne Anker und doppelte Schlüssel) und pydantic mit `extra="forbid"` (`ENTRY_FILE_CONFIG`);
  - ein fehlender oder unbekannter Schlüssel ist ein Fehler, ebenso eine leere Datei; wer nichts steuert, schreibt `pin: []` usw.
- **Prüfungen:**
  - eine ID nur einmal je Liste;
  - eine ID nicht zugleich in `pin` und `hold`;
  - `reason` als ein Satz in einer Zeile, nicht leer;
  - Datumsangaben nicht in der Zukunft;
  - Host klein geschrieben, ohne Schema und Port (`listed._HOST`);
  - URL nur `https`;
  - `way` nur `full` oder `listed`; `display` lehnt der Leser bis `adr/0039` A2 mit Verweis ab.
- **Nie hier:** Lizenzstufe, `legal_status`, Werte für `hosts.yaml`. Das bleibt bei `terms.yaml` und `hosts.yaml`.
- **ID unbekannt** (kein Kandidat mehr, etwa nach der Ablösung): kein Fehler, aber ein Hinweis „stale steering“ in der Ausgabe. Die Datei soll nicht rot werden, weil ein Kandidat voll angebunden wurde.
- **Kandidaten-Datei, Block `onboarding`** [A]:
  - Die Warteschlange liest daraus nur `profile`. Dort trägt der Lauf ein, nach welchem Profil er angebunden hat; so kann auch ein Kandidat mit anderer Kategorie ein Profil bekommen.
  - Ein gesetztes `way` dort wird nicht befolgt, sondern gemeldet („steer with onboarding.yaml“). So bleibt eine Wahrheit (`adr/0031` §4.2).

---

## 4. Weg je Kandidat (§8)

### 4.1 Ablauf

```mermaid
flowchart TD
  K[Kandidat] --> A{Abzug?}
  A -->|ja| R[removed, mit Grund]
  A -->|nein| H{hold von Otto?}
  H -->|ja| HO[held: Otto]
  H -->|nein| L{Recht: Lizenz, Konto, Prototyp}
  L -->|Stopp| HL[held, Notiz]
  L -->|frei| W[Weg-Regeln in Rangfolge: full, später display, listed]
  W -->|full möglich| S{technische Stopps: Host, Verify}
  S -->|Stopp| HT[held, Notiz]
  S -->|frei| F[full, in der Reihenfolge]
  W -->|full nicht möglich| G[listed, mit Grund]
```

- **Abzug** (`adr/0031` §4.2 mit Nachtrag):
  - ein voller Eintrag hat den Schlüssel der Ablösung schon (`takeover.key` unter den Schlüsseln der Registry, wie `propose`);
  - `proposed_id` ist in `datasets/` oder `retired.yaml` vergeben;
  - eine Zeile in `blocked.yaml` trifft (Bereich `entry`, `publisher`, `source` oder `host` des Links zur Quelle);
  - `listed_state` ist nicht `published`;
  - die ID steht in einem offenen Onboarding-PR (`--exclude <id>`; die Session gibt die IDs offener PRs mit, das Skript selbst fragt GitHub nicht).
- **Recht vor Technik** [A]: Lizenz und Konto halten einen Kandidaten an, gleich welcher Weg danach käme, denn die Kandidaten-Datei behauptet `cleared`. Technische Stopps (Host, Verify) gelten nur, wenn der volle Weg sonst möglich wäre. Bei einem gelisteten Kandidaten stehen sie als Hinweis daneben („also pending“), damit Otto keinen Host für einen Kandidaten bestätigt, der ohnehin keinen Adapter hat.

### 4.2 Regeln des vollen Wegs

| §8-Zeile | Prüfung aus Dateien | Grund (`code`) |
|---|---|---|
| Lizenzstufe `catalog` | `licence.license.tier` unter `processing` | `tier` |
| Format nicht gelesen | jede Datei aus Verify mit Format `cog` oder `zarr`. `netcdf`/`hdf5` liest ein voller Eintrag nur über Chunk-Referenzen eines eigenen Adapters (`adr/0029`, M5-11), `geotiff` ohne COG-Aufbau gar nicht | `format` |
| Quelle ohne Adapter | die Quelle ist `stac-api`, und ihr Endpunkt ist der `source.endpoint` eines vollen Eintrags mit einem Dialekt aus `stac_api.DIALECTS`. So gibt es keine zweite Liste von Quelle zu Adapter | `adapter` |
| kein Profil mit zwei Vorbildern | Profil = `onboarding.profile` des Kandidaten, sonst das Profil mit `fields.category` gleich der Kategorie aus der Probe; zwei Profile für eine Kategorie halten den Weg wie ein fehlendes Profil an (Grund `profile` mit beiden Namen); ein in `onboarding.profile` genanntes Profil muss ein Profil des vollen Wegs sein. Ohne Profil: `profile`; mit weniger als zwei Vorbildern (`derived_from`): `profile_models` | `profile`, `profile_models` |
| Teil einer Reihe | gleiche Quelle, gleicher Herausgeber, gleiche ersten zwei Wörter des Titels ohne Ziffern und Satzzeichen, mindestens zwei Kandidaten (F4) | `series` |
| `way: listed` von Otto | — | `way_listed` |

`way: full` von Otto übersteuert nur `series` und `profile_models`. Alles andere wäre Recht (Stufe) oder fehlender Code (Format, Adapter, Profil); dort meldet die Ausgabe „way full not possible“ mit Grund (F3).

### 4.3 Kein Code außerhalb von Dateien

Die Warteschlange urteilt nie über Inhalt (Einheit, Vorzeichen, Thema). Das bleibt §9 Fälle 1–3 und 10–12 im Lauf. Was der Lauf dort findet, hält er mit einer `hold`-Zeile in `onboarding.yaml` fest (ein Commit im Tages-PR). Was die Warteschlange selbst rechnet, rechnet sie bei jedem Aufruf neu und braucht keine `hold`-Zeile.

---

## 5. Abbruchregeln (§9) in der Warteschlange

### 5.1 Welche Fälle aus Dateien folgen

| §9 | in `queue` | Wirkung |
|---|---|---|
| 4 Prototyp-Quelle | Quelle unbekannt in `catalog/sources/` | held, Recht |
| 5 Konto | `verify.account` ist nicht `none` | held, Recht; mit `way: listed` gelistet (F11) |
| 6 Lizenz | Block leer, `legal_status` nicht `cleared`, `license_rule` fehlt; die Regel trifft heute nicht mehr dieselbe Lizenz (`LicenceCatalogue.match` auf `harvested.licence_statements` ergibt eine andere Regel oder einen anderen Block); **Lizenzangabe der Probe weicht ab** (§5.2) | held, Recht |
| 7 neuer Host | ein Host der Dateien (`href` und `final_host` aus Verify, Assets der Items) steht in keinem vollen Eintrag (`source.endpoint`, `asset_hosts`) und nicht in `hosts_confirmed` | held, nur beim vollen Weg |
| 9 Verify unvollständig | eine Datei nicht `passed`, kein `206`, kein Format, kein CRS (weder EPSG im TIFF-Kopf noch `proj:epsg`/`proj:code` am Asset); STAC ohne Item | held, nur beim vollen Weg |
| 1–3, 8, 10–12 | nur im Lauf erkennbar | — |

Ein bestätigter Host ohne Zeile in `hosts.yaml` ist kein Stopp. Die Ausgabe meldet aber „hosts.yaml row missing“, weil die Registry ohne die Zeile nicht lädt (M5-36). Wie die Zeile entsteht, regelt das Lauf-Dokument (V7); `queue` schreibt nichts.

### 5.2 Vorgabe: abweichende Lizenzangabe der Probe

Gebaut nach F1 = 2 (Otto, 28.11.2026): nach STAC gelesen. `proprietary`, `other` und `various` nennen keine Lizenz, sondern verweisen auf den Link `rel=license`; der Link ist die Angabe und kein Widerspruch zur Einstufung aus `terms.yaml`. Verglichen wird, was die Probe über die Lizenz sagt, mit dem Block der Kandidaten-Datei:

| Angabe der Probe | weicht ab, wenn |
|---|---|
| `collection.license` und `properties.license` jedes Items | eine SPDX-ID, die nicht der `spdx_id` des Blocks gleicht (ohne Rücksicht auf Groß- und Kleinschreibung); **oder** `proprietary`, `other` bzw. `various` ohne einen Link `rel=license`, den man prüfen könnte (ein Item ohne eigenen Link verweist auf den der Collection) |
| Links `rel=license` der Collection und der Items | ein Link, der weder `license.url` noch `terms_url` des Blocks ist (verglichen nach `normal_statement`) |
| `earthx:listing.license_rule` | ungleich `license_rule` des Blocks |
| `earthx:license_flags` | ein Flag, Name, URL oder Vermerk ungleich dem Block; `tier` ausgenommen (§2.1) |
| `earthx:legal_status` | nicht `cleared` |

Notiz je Kandidat: welche Angabe abweicht. Eine Abweichung gibt keine Zeile in `onboarding.yaml` frei; sie verlangt eine Korrektur in `terms.yaml` bzw. an der Quelle und einen neuen Lauf von `propose`. (Fassung vor F1 = 2: Freigabe je Link über `licence_links_checked`; entfallen.)

---

## 6. Reihenfolge (§4.3, F2 = 1)

Nur Kandidaten mit Weg `full` ohne Stopp bekommen einen Platz:

1. `pin` in seiner Reihenfolge. Ein angepinnter Kandidat, der hält oder gelistet bleibt, steht mit Hinweis bei seiner Gruppe.
2. Weg nach Rang: `full` vor (später) `display`.
3. Profil mit mindestens zwei Vorbildern. Heute trifft das jeder volle Kandidat, weil `profile_models` sonst zu `listed` führt; nur mit `way: full` kommt einer mit einem Vorbild durch und steht dann hinten.
4. Kategorien im Wechsel: reihum, die Kategorie mit dem ältesten Kandidaten zuerst.
5. Innerhalb einer Kategorie die älteste Freigabe (`licence.decided_on`) zuerst, dann `first_proposed`, dann die ID.

DACH-Behörde und Satellit sind gleichrangig (Punkt 5 in `adr/0031` §4.3); dafür gibt es keinen eigenen Schlüssel. Gehaltene und gelistete Kandidaten folgen nach ID; die Zusammenfassung zählt sie je Grund.

---

## 7. Ausgabe und Aufruf

### 7.1 Befehl

```text
python -m earthx.discovery.queue [--json] [--exclude <id> ...] [--catalog <ordner>] [--day YYYY-MM-DD]
```

- `--catalog`: der Ordner `catalog/`, Vorgabe der des Pakets; Tests geben einen eigenen.
- `--day`: Stichtag für die Datumsprüfungen; Vorgabe heute.
- Exit `0` mit Ausgabe. Exit `1`, wenn `onboarding.yaml`, ein Profil, `terms.yaml` oder die Registry nicht lesbar ist; die Meldung nennt Datei und Stelle, nie einen Wert. Eine unlesbare Kandidaten-Datei ist kein Abbruch, sondern `removed: unreadable` (wie `propose`).

### 7.2 Inhalt

- **Text:**
  - Kopf mit Zahl der Kandidaten;
  - Abschnitte `full (in this order)`, `held`, `listed`, `removed`;
  - je Kandidat die gelistete ID, `proposed_id`, Quelle, Profil und die Gründe;
  - **Zusammenfassung** nach Grund, darunter „waiting for an adapter“ und „waiting for a format“ je Quelle bzw. Format (`adr/0031` Ergänzung 1, §5.4);
  - Hinweise zur Steuerung (veraltete IDs, `way` im Kandidaten).
- **JSON:** dieselben Felder für den Lauf (`adr/0031` §5.1). Je Kandidat stehen `way`, `held`, `position`, `reasons[]` (`code`, `rule` aus §8/§9, `note`) und `also_pending[]`.
- **Nie in der Ausgabe:** `href` von Dateien, Item-IDs, Ausdehnungen (M5-Plan §10). Hosts und die URL der Lizenz stehen drin, denn sie sind Gegenstand der Entscheidung.

### 7.3 `docker compose` für Otto

Neuer Dienst `onboarding-queue` im Profil `harvest` (wie die übrigen Werkzeuge des Harvest-Laufs bei Otto; so prüft ihn auch `test_harvest_container_files.py`), ohne Datenbank und ohne Netz (`network_mode: none`). Er bindet `./backend/catalog` des Checkouts **nur lesend** an `/app/catalog`. So rechnet er auf Ottos Stand, auch mit Kandidaten und Profilen, die nie im Image liegen. Befehl für PowerShell 5.1 aus dem Repo-Wurzelverzeichnis:

```powershell
docker compose run --build --rm onboarding-queue
```

---

## 8. Ausbau für `adr/0039` (Weg „Anzeige“) ohne Umbau

| Teil | in V6 | mit `adr/0039` A2 |
|---|---|---|
| Wege | `Way` mit `full`, `listed`; Rangfolge als Tupel von Weg-Regeln `(full, listed)` | `display` als Wert und als Regel zwischen beiden: `(full, display, listed)` (Daten vor Bild, „ein Eintrag zeigt genau einen Weg“, `adr/0039` §3) |
| Weg-Regel | je Weg: `blockers()` (warum der Weg nicht geht → nächster Weg), `stops()` (warum er wartet), `order_key()`, `confirms_hosts` | neue Klasse `DisplayWay`: Stufe `display` (A1), Profil je Form aus `profiles/display/` (V2 F5), Abbruchregeln `adr/0039` §8.5, Reihenfolge nach Kosten (§8.3), `confirms_hosts = False` (F10) |
| Eingang | Kandidaten-Dateien → `QueueEntry` (ID, Quelle, Herausgeber, Kategorie, Lizenz, Hosts, Daten) | zweiter Lader: sichtbare gelistete Einträge aus Postgres im Harvest-Lauf (`adr/0039` §8.1) → derselbe `QueueEntry` |
| Steuerung | `onboarding.yaml`: `pin`, `hold`, `way` über gelistete IDs | dieselben Schlüssel; `way: display` wird erlaubt; `pin` gilt für beide Warteschlangen (`adr/0039` §8.3) |
| Ausgabe | Feld `way`, Abschnitt je Weg | ein Abschnitt mehr, gleiche Felder |

Kern, Steuerung, Reihenfolge und Ausgabe bleiben unverändert. Neu sind nur eine Regel, ein Lader und ein erlaubter Wert. Die gelistete ID als Schlüssel ist für beide Wege dieselbe.

---

## 9. Neue Hosts: `adr/0031` F11 und `adr/0039` F10

**Auslegung (F2):** Die Host-Regel gehört zum **Weg**, nicht zum Host. Sie folgt daraus, wer die Last trägt und wo die Allowlist herkommt.

| | voller Weg (F11) | Anzeige (F10) | gelistet |
|---|---|---|---|
| Was die Plattform beim Host tut | Range-Reads aus `tiler`, Jobs, `materialize`, Health; Grenzen für alle Instanzen in `hosts.yaml` | Kacheln bzw. Import über Reader und `gateway` mit Vorgabewerten (2 Verbindungen, 1 s Abstand bei Probe und Import) | nur Links, Linkprüfung |
| Allowlist von `gateway` | aus der Registry (Git, Image) | aus den sichtbaren Blöcken in Postgres | — |
| Zulassung | Otto: Zeile in `hosts_confirmed`, dazu die Zeile in `hosts.yaml` (M5-36) | Freigabe nach Regeln (`display_rules.yaml`), neue Hosts nur in den Laufdateien | — |
| Sperre | `blocked.yaml`, Bereich `host` (gilt für alle Wege) | dieselbe | dieselbe |

Folgen:

1. **Kein Widerspruch:** F10 nimmt nur den Anzeige-Weg aus der Einzelbestätigung. F11 gilt für den vollen Weg weiter. `adr/0039` §11 sagt das schon.
2. **Keine Vererbung von Anzeige nach voll:** Ein Host, den die Anzeige zugelassen hat, gilt für den vollen Weg nicht als bestätigt, weil die Last eine andere ist (Range-Reads ganzer Mosaike, Jobs). Umgekehrt braucht ein bestätigter Host für die Anzeige ohnehin nichts.
3. **Ein Host, zwei Wege:** Ein Kandidat, der auf dem vollen Weg wegen eines neuen Hosts wartet, kann mit A2 über die Anzeige schon auf der Karte stehen. Sein Eintrag ist ein sichtbarer gelisteter Eintrag und damit Eingang des Anzeige-Wegs. Mit `hosts_confirmed` wird er später voll; der volle Eintrag löst die gelistete Zeile ab (`adr/0033` §11), und mit ihr den Anzeige-Block.
4. **In `queue`:** Jede Weg-Regel trägt `confirms_hosts`. Der Stopp §9 Fall 7 entsteht nur bei `True`. Der Weg „Anzeige“ bringt mit A2 `False` mit, ohne Änderung am Kern.

---

## 10. Erwartetes Ergebnis auf den 45 Kandidaten [M, Abgleich nach dem Bau in §14]

- **Abzug:** 0. Kein Kandidat ist voll angebunden oder gesperrt, alle sind `published`.
- **Voll:** 0.
- **Gehalten:** mit F1 = 1 wären es 28 wegen der Lizenzangabe gewesen; mit F1 = 2 keiner.
- **Gelistet:** alle 45; die 20 aus `opendata-swiss` und die 19 aus `govdata` wegen Adapter, die 6 aus `fsdi-stac` wegen Profil (zwei dazu Format).

---

## 11. Tests

Neu sind `backend/tests/earthx/discovery/test_queue.py` und `test_steering.py`. Kandidaten entstehen synthetisch in `tmp_path` aus einer Vorlage; es gibt keine Netz- und keine Datenbankzugriffe.

| Test | prüft |
|---|---|
| `onboarding.yaml` im Repo | lädt; jede ID darin ist ein Kandidat oder erzeugt nur einen Hinweis |
| Steuerung, Fehlerfälle | fehlender oder fremder Schlüssel, leere Datei, doppelte ID, ID in `pin` und `hold`, Grund leer oder mehrzeilig, Datum in der Zukunft, Host mit Schema, URL mit `http`, `way: display` (Hinweis A2), `way: anything`; der Fehlertext nennt keinen Wert |
| je §8-Zeile | genau dieser Grund führt zu `listed`; `way: listed` und `way: full` (nur `series`, `profile_models`) |
| je §9-Fall | Konto, Lizenzblock leer, Regel geändert, neuer Host (nur bei vollem Weg, sonst `also_pending`), `hosts_confirmed` hebt ihn auf, Verify unvollständig, Quelle unbekannt |
| Lizenzangabe | SPDX ungleich; `proprietary`, `other`, `various` mit Link (hält nicht) und ohne Link (hält); Link fremd; Regel bzw. Flag ungleich; `tier` ungleich zählt nicht; Item mit Lizenz |
| Abzug | Schlüssel eines vollen Eintrags, ID vergeben, `blocked.yaml` je Bereich, `listed_state`, `--exclude`, unlesbare Datei |
| Reihenfolge | `pin` zuerst, Kategorien im Wechsel, älteste Freigabe, ID als letzter Schlüssel |
| Ausgabe | Text und JSON enthalten kein `href` der Dateien und keine Item-ID; Zusammenfassung „waiting for an adapter“ |
| Erweiterbarkeit | eine Test-Weg-Regel zwischen `full` und `listed` übernimmt Kandidaten, ohne Änderung am Kern (Muster für A2) |
| Bestand | auf den echten 45 Kandidaten: läuft, die Zahlen aus §10 |
| Compose | Dienst `onboarding-queue`: Katalog nur lesend, kein Netz, keine Datenbank |

Laufen lasse ich (nacheinander):
- `pytest backend/tests/discovery` und `backend/tests/catalog`;
- die Tests zu Compose und Plänen (`test_harvest_container_files.py` falls betroffen, `test_plans_layout.py`, `test_decision_log_format.py`, `test_module_boundaries.py`);
- `ruff check backend`;
- `lint-imports`.

---

## 12. Umfang und Schnitt

Ein Draft-PR mit Plan und Umsetzung, in Commits:

1. Plan und Logzeile;
2. Steuerung (`onboarding.yaml`, Lader);
3. `queue`;
4. Compose-Dienst;
5. Tests;
6. Nachführung M5-Plan §6.2.

Schätzung [A]: etwa 450 Zeilen Code, 450 Zeilen Tests, 30 Zeilen Daten und Compose. Das liegt über dem Richtwert. Die Steuerung allein wäre ein kleiner zweiter PR, aber ohne `queue` prüft nichts, was sie bewirkt. Deshalb bleibt es wie bei V2 bei einem PR.

---

## 13. Fragen an Otto

**F1 — Abweichende Lizenzangabe der Probe (§2.1, §5.2)?**
1. Deine Vorgabe wörtlich: `proprietary`/`other` in der Probe hält an, bis du die Lizenz-URL unter `licence_links_checked` einträgst; dazu SPDX, Link, Regel und Flags (heute 28 gehalten, 4 Links); zuerst gebaut, nach F1 = 2 ersetzt
2. Nach STAC gelesen: `proprietary`/`other` heißt „siehe Link“; es hält nur an, wenn SPDX, Link, Regel oder Flags abweichen oder der Link fehlt (heute 0 gehalten) **(Empfehlung)**: `proprietary` schreibt unser eigener Code aus derselben Lizenz, und den Link hast du in `terms.yaml` schon eingestuft
3. Wie 1, aber ohne Freigabe-Schlüssel; die 28 warten, bis sich der Harvest ändert

**F2 — Neue Hosts, F11 und F10 (§9)?**
1. Regel je Weg: voll mit deiner Bestätigung, Anzeige nach Regeln; eine Anzeige-Zulassung zählt nicht als Bestätigung für voll; `blocked.yaml` sperrt für alle Wege **(Empfehlung)**
2. Wie 1, aber ein Host, der seit 30 Tagen über die Anzeige ohne Befund läuft, gilt auch für voll als bestätigt
3. Auch für die Anzeige jeder neue Host einzeln (hebt `adr/0039` F10 auf)

**F3 — Was übersteuert `way: full` (§4.2)?**
1. nur „Reihe“ und „Profil mit einem Vorbild“; Stufe, Format, Adapter, fehlendes Profil und alle Stopps nicht **(Empfehlung)**
2. alles außer Lizenz und Konto
3. nichts; `way` dient nur dem Erzwingen von `listed`

**F4 — Was ist eine Reihe (§4.2)?**
1. gleiche Quelle, gleicher Herausgeber, gleiche ersten zwei Wörter des Titels ohne Ziffern und Satzzeichen, mindestens zwei Kandidaten **(Empfehlung)**
2. wie 1, aber die ersten drei Wörter
3. keine Reihen-Regel; jeder Kandidat einzeln

**F5 — Offene `harvest/`-Branches (Nachtrag in V6, §2.2)?**
1. entfällt: Seit M5-67 merged `harvest-cycle.ps1` die Lauf-PRs selbst; Vermerk in `adr/0031` §12 durch die nächste Doku-Runde **(Empfehlung)**
2. `queue` liest die lokalen Refs `origin/harvest/*` mit `git` und gibt sie zuerst aus

**F7 — Sperre nach Host in `blocked.yaml` (§4.1)?**
1. wie bei gelisteten Einträgen (`adr/0033` §9): Sie trifft den Host des Links zur Quelle; ein Host der Dateien hält über §9 Fall 7 an **(Empfehlung, gebaut)**
2. Sie trifft zusätzlich jeden Host der Dateien eines Kandidaten

**F6 — Aufruf für dich (§7.3)?**
1. eigener Compose-Dienst `onboarding-queue` (Profil `harvest`, Katalog nur lesend, kein Netz) **(Empfehlung)**
2. kein neuer Dienst; ein längerer `docker compose run` mit `--entrypoint` und `-v`

## 13a. Antworten Otto (28.11.2026)

- **F1 = 2:** nach STAC gelesen; `proprietary` heißt „siehe Link“ und ist kein Widerspruch zur Einstufung aus `terms.yaml`. Der Schlüssel `licence_links_checked` entfällt.
- **F2–F7 = 1**, wie gebaut.

---

## 14. Umsetzung (28.11.2026)

Gebaut nach den Empfehlungen F2–F6; bei F1 Option 1, also Ottos Vorgabe. Eine andere Antwort auf F1 ändert nur `_probe_licence` in `queue.py` und deren Tests; die Antworten auf F3 und F4 ändern nur `FullWay.overridable` bzw. `series_key`.

- **Code:**
  - `discovery/steering.py`: Lader für `onboarding.yaml`;
  - `discovery/queue.py`: Warteschlange, Weg-Regeln `FullWay` und `ListedWay` als Tupel `WAYS`, Befehl;
  - `discovery/propose.py`: Die Hilfsfunktion für den Lizenzblock heißt jetzt öffentlich `licence_document`, weil `queue` den Block mit dem Ergebnis der heutigen Regel vergleicht.
- **Daten:** `backend/catalog/onboarding.yaml` mit leeren Listen.
- **Compose:** Dienst `onboarding-queue`.
- **Auslegung beim Bau:**
  - `urllib` ist außerhalb von `gateway` verboten (B8). Den Host einer Adresse liest deshalb `gateway.host_of`, wie in `propose`.
  - Die Profilzeile der Textausgabe zeigt nur ein im Kandidaten gesetztes Profil, nicht das über die Kategorie gefundene.
  - Den Bestandstest auf den echten Kandidaten habe ich ohne feste Zahlen gebaut. Ein Harvest-Lauf ändert die Kandidaten, und der Lauf-PR soll davon nicht rot werden.
- **Ergebnis auf den 45 Kandidaten [M]**, gleich §10:
  - Abzug 0, voll 0;
  - gehalten 28 (`licence_probe`), 4 Links: opendata.swiss `terms_by` (4), `terms_open` (20), swisstopo (1) und Creative Commons (3, MeteoSchweiz und BSH);
  - gelistet 17.
  - Gründe über alle 45: `profile` 45, `adapter` 39 (19 `govdata`, 20 `opendata-swiss`), `series` 33, `format` 21 (je Datei: 20 HDF5, 1 GeoTIFF, 1 unbekannt).
  - Hinweise („also pending“): neuer Host `ge.ch` bzw. `gdi.bsh.de` bei allen 39 CKAN-Kandidaten; fehlendes CRS bei den HDF5-Dateien und bei einer COG-Datei aus Genf.
- **Umfang (nach dem Review):** rund 970 Zeilen Code (davon etwa ein Drittel Docstrings und Kommentare), 880 Zeilen Tests, 30 Zeilen Daten und Compose. Das liegt deutlich über der Schätzung aus §12 und über dem Richtwert; begründet in §12.

### 14.1 Nach dem Review (`reviewer`, 28.11.2026)

Behoben:
- Eine Kandidaten-Datei mit falschem Feldtyp (etwa `probe.collection: null`, `verify.files: ["x"]`) brach die ganze Warteschlange ab. Jetzt prüft `read_candidate` jeden gelesenen Pfad auf seine Art, und die Datei zählt als `unreadable` (§7.1). Eine fehlende Probe zählt ebenso, statt still als leer zu gelten.
- `way: full` steht jetzt in den Gründen, mit dem, was es übersteuert.
- Eine Reihe zählt nur Kandidaten, die in der Warteschlange bleiben.
- SPDX-IDs werden ohne Rücksicht auf Groß- und Kleinschreibung verglichen; `terms_url` gehört zum Vergleich der Flags.
- Das CRS gilt je Datei: TIFF-Kopf oder das Asset mit derselben Adresse, nicht irgendein Asset.
- Eine unbekannte Quelle ergibt nur den Grund `source`, nicht zusätzlich `licence_rule`.
- Ein Kandidat ohne Datum steht zuletzt.
- Eine Zeile der Steuerung, deren Kandidat abgezogen ist, steht als Hinweis da.
- Ohne Lizenz-URL nennt die Notiz das, statt „check None“.
- Die Notiz zur Lizenz über den Link nennt den Wortlaut der Quelle (§5.2).
- Muster für Host und URL kommen aus `catalog.listed`.

Bewusst so gelassen:
- `queue` importiert `licence_document` aus `propose` und damit `psycopg`, ohne es zu benutzen. Eine Verlegung nach `catalog` wäre ein Umbau von `propose` und `report` außerhalb von V6.
- `_full_keys` und die Prüfung der Sperrliste wiederholen je wenige Zeilen aus `report` bzw. `listed_store`. Deren Fassungen lesen die Registry des Prozesses bzw. Postgres, `queue` braucht sie für einen beliebigen `catalog/`-Ordner.
- Die Sperre nach Host trifft wie bei gelisteten Einträgen den Host des Links zur Quelle (F7).

### 14.2 Umbau nach den Antworten (28.11.2026)

- `_probe_licence` liest die Probe nach STAC (F1 = 2). Ein Wort, das auf den Link verweist, hält nur an, wenn es keinen Lizenz-Link gibt.
- `licence_links_checked` ist aus `onboarding.yaml`, dem Lader und den Tests entfernt. Ein solcher Schlüssel ist jetzt ein Fehler wie jeder fremde Schlüssel.
- **Ergebnis auf den 45 Kandidaten [M]:**
  - voll 0, angehalten 0, gelistet 45, Abzug 0;
  - wartet auf Adapter: 39 (19 `govdata`, 20 `opendata-swiss`);
  - die 6 aus `fsdi-stac` haben einen Adapter, aber kein Profil (Kategorie `other`); zwei davon auch ein Format, das ein voller Eintrag nicht liest (GeoTIFF ohne COG-Aufbau, HDF5);
  - Gründe über alle 45: `profile` 45, `adapter` 39, `series` 33, `format` 21;
  - Hinweise („also pending“, nur relevant, sobald ein Adapter kommt): neuer Host bei 39 (`ge.ch`, `gdi.bsh.de`), Verify unvollständig (fehlendes CRS) bei 21.
