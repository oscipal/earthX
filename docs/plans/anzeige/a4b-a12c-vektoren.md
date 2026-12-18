# A4b und A12c — Vektoren auf den Stand von WMS

- **Aufgabe:** Auftrag von Otto vom 03.12.2026. Für Vektordaten soll es dieselbe fertige Kette geben wie für WMS, ohne
  Ausbau darüber hinaus:
  1. Harvest prüft und gibt frei;
  2. eigene Kategorie im Data catalogue (eigene Bezeichnung, nicht „WMS“) mit kurzer Beschreibung, „Add“, „Show on
     map“, „Source“;
  3. Suche über die AOI mit Zuschnitt;
  4. Klick zeigt die Attribute im Inspector;
  5. monatliche Nachprüfung.

  Betroffen sind die Vektordateien aus A4 (PMTiles) und die Vektordienste WFS und OGC API Features (OAPIF, gut 7 000
  Einträge).
- **Nummern:** **A4b** und **A12c** sind schon vergeben, und zwar genau für diesen Inhalt. A4b steht für die Dienste
  WFS/OAPIF (A4 F6 = 1, Otto 01.12.2026; `projektplan.md` §4). A12c steht für die Vektoren in der Suche
  (`a12-anzeige-in-der-suche.md` §6, §8). Beide sind bisher ohne Plan. Dieser Plan füllt beide; eine neue Nummer
  braucht es nicht. A14 ist inzwischen für die Raster-Dateien vergeben (`a14-raster-dateien.md`).
- **Stand 03.12.2026:** Otto hat F1–F9 beantwortet, alle mit 1; F1 und F2 mit Zusatz (§13a). Die Zahlen aus
  `a4b-bestand` stehen in §9a (fünf von acht Dateien). Noch ist kein Vektor importiert: Der erste Harvest nach A4 steht aus.
- **Stand 17.12.2026, A4b PR 1:** Probe und Import der Dienste gebaut (§10a), Draft-PR [#564](https://github.com/oscipal/earthX/pull/564).
  Seit dem Plan gilt vor ihm: WMS ist aus der Oberfläche genommen (A20, `show_wms: false`), F2 ist damit für Einträge
  ohne Block überholt: Wo es einen WFS gibt, ist der Vektor die Anzeige. Die Website zeigt nur Anzeigbares (A22); ein
  Dienst wird sichtbar, sobald seine Anzeige die Prüfung bestanden hat. Takt je Adresse gilt (QS-1). F12–F14 hat
  Otto am 17.12.2026 beantwortet (§13c). Die Probeläufe `a4b-probe` und `a4b-probe-2` vom 17.12.2026 wertet
  §10b aus.
- **Stand 18.12.2026, A4b PR 2:** Höchstdauer, ein Auftrag je Adresse, Verwerfen von Objekten ohne Geometrie und die Zahlen
  im Bericht gebaut (§10c). A23 (zwei Blöcke je Eintrag, F12 = 2) und A23b sind gemergt; der Rückfall der Warteschlange
  entfällt damit. Offen: F17 bis F19 (§10c).
- **Autonomiestufe dieses Plans:** C, nur Dokumente. Draft-PR [#513](https://github.com/oscipal/earthX/pull/513).
  - Geändert sind nur dieser Plan und eine Zeile im Entscheidungslog.
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Migrationen, Registry, Fixtures, `adr/0039`, der
    Leitfaden, die Pläne A4, A12 und A13, `projektplan.md`, `.github/`, `.claude/` und `CLAUDE.md`.
  - Die Aufgaben in §10 sind Stufe B.
- **Grundlage:**
  - `ENTSCHEIDUNGEN_2026-09-18.md` §2 (AOI-Zuschnitt, „anklicken, auswählen, bestätigen“, Asset-Proxy mit Allowlist), §4;
  - `KLAERUNGEN.md` B8, B9, B11 (Nachträge 27.11. und 29.11.2026), B13 (Nachtrag 29.11.2026);
  - `adr/0002`; `adr/0039` §3, §5, §7, §8, §10, §13;
  - die Pläne `a4-vektor.md` (§3–§7, §12–§16), `a12-anzeige-in-der-suche.md` (§2, §4, §6, §8, §10d) und `a13-wms-klick.md`
    (§1, §7);
  - `docs/ui/leitfaden.md` §1, §2, §4, §7, §9; `docs/lokale-pruefung.md`; `projektplan.md` 1.2, 3.2;
  - Entscheidungslog bis 03.12.2026; Code auf `main` (419f6f0).
- **Keine Quelle abgerufen** (`adr/0002`): kein Dienst, keine Capabilities, keine `robots.txt`. Der Stand der Technik
  stammt aus Spezifikationen, Herstellerdokumentation und Issues (§8, Quellen in §14).

Belegstufen wie in `adr/0039`:

- **M:** in dieser Sitzung gemessen. Gemessen ist nur die Logik des Zählblocks aus §9, und zwar gegen erfundene Zeilen
  ohne Datenbank.
- **P:** im Repo gelesen, mit Pfad.
- **P\*:** Primärdokument außerhalb des Repos gelesen; der Abrufdienst liefert nur eine Zusammenfassung, nicht den
  Wortlaut.
- **S:** nur Suchtreffer.
- **A:** eigene Ableitung.

---

## 0. Kurzfassung

1. **Stand je Glied der Kette (§1):**
   - Vektordateien haben seit A4 (#482, #487) Prüfung, Freigabe, Nachprüfung, Ebene „Vector“ und Klick mit
     Attributen im Inspector.
   - Es fehlen eine eigene Kategorie, „Add“ und die Suche mit Zuschnitt.
   - Vektordienste haben nur Erkennung und Zählung; ihre Probe fehlt (Stopp `display_probe`, 7 107 Einträge am
     01.12.2026).
2. **Wiederverwendet (§2):** fast alles.
   - Aus A4: Import-Job, Kern mit `ogr2ogr` und `tippecanoe`, Prüfung, Frist, MVT-Route, Stil, Ebene, Inspector.
   - Aus A12/A12e: Collection Search mit `display`, Suchfläche mit Regionsbeschnitt, Rang, Gruppe mit „Add“, Kachel,
     Abschnitt, Ansicht.
   - Neu sind nur: Probe und Seitenleser für WFS/OAPIF (A4b), der Name `vector` im Filter, die Verallgemeinerung der
     WMS-Oberfläche auf eine zweite Art sowie der Zuschnitt von Vektorkacheln (A12c).
3. **Bezeichnung (§3, F1):** Empfehlung ist **eine gemeinsame Kategorie „Vector data“** für Dateien und Dienste, mit
   der vorhandenen Marke „Vector“. Für den Nutzer verhalten sich beide gleich (Kopie, Klick, gleiche Ebene). Der Weg
   zur Quelle steckt nur in „Source“.
4. **Ein Eintrag mit WMS und Vektor (§3.3, F2):**
   - Heute bekommt ein solcher Eintrag immer den WMS-Block; die Warteschlange nimmt das billigste Profil.
   - `adr/0039` §3 sagt dagegen „Daten vor Bild“. Das ist eine offene Frage.
   - Empfehlung: Das Bild bleibt, der Vektor kommt nur ohne Kartenbild-Block. Ist die WMS-Probe endgültig gescheitert,
     nimmt die Warteschlange das nächste Profil. Die Zählung in §9 sagt, wie viele das betrifft.
5. **WFS/OAPIF (§4):** Import nach PMTiles wie in `adr/0039` F3 = 1 entschieden, keine Abfrage zur Laufzeit (A7 bleibt
   außerhalb).
   - Seiten holt ein eigener Leser über `gateway`; `ogr2ogr` liest nur lokal.
   - WFS 2.0 mit `ImplementsResultPaging`, `sortBy` und `resultType=hits`; OAPIF über `next`-Links.
   - Grenzen: 500 000 Objekte, 1 GB, eine Anfrage je Sekunde und Host; dazu ein Budget je Host in Anfragen statt in
     Einträgen (F4, F5).
   - Mehrere Feature-Typen ohne Wahl bleiben gelistet und werden gezählt (F3).
6. **Nachprüfung (§4.6, F6):** Die Fassung eines Dienstes ergibt sich aus Typbeschreibung, Zahl und erster Seite.
   Nachgeprüft wird wie bei Dateien nach 20 Tagen; spätestens nach 180 Tagen wird neu importiert.
7. **Suche mit Zuschnitt (§5, F7):**
   - Suchfläche, Regionsbeschnitt und Rang aus A12a/A12e gelten unverändert; bei Vektoren ist `bounds` die echte
     Ausdehnung der Daten.
   - Zuschnitt: MapLibre kann keine Ebene maskieren, und `within` prüft keine Flächen [P\*].
   - Empfehlung: Schnitt im Browser in einem Kachelprotokoll wie `earthx-clip` (MVT lesen, an der AOI schneiden,
     neu schreiben). Die AOI verlässt den Browser nie.
8. **Lizenz (§6):** nichts Neues. Vektoren gibt es für K1–K4, K4 nur bei `paid_offer: false`; K5 bekommt keinen Vektor
   (`display_unmodified`). Export gibt es nicht (A8 bleibt außerhalb).
9. **Zählung (§9):** Der Block `a4b-bestand` liest nur und ruft keine Quelle ab. Er nutzt die echte Erkennung der
   Profile und zählt:
   - Kombinationen der Wege je Eintrag mit Lizenz und Block;
   - Form der WFS/OAPIF-Adressen;
   - Hosts;
   - Prüfungen und Importe aus A4.
10. **Schnitt (§10):**
    - **A12c** (Kategorie, Suche, Zuschnitt) zuerst, weil die Dateien schon da sind, mit zwei PRs;
    - **A4b** (WFS/OAPIF) daneben, ebenfalls mit zwei PRs.
    - Modell und Effort stehen je PR.
11. **Fragen F1–F9 (§13)**, jede mit Empfehlung. **Antworten Otto (03.12.2026, §13a):** alle 1, F1 mit Marke der
    Art je Zeile, F2 mit Begründung und Nachtrag zu `adr/0039` §3 im ersten Bau-PR.

---

## 1. Ottos Kette, Glied für Glied

| Glied | WMS (gebaut) | Vektordateien (A4, gemergt) | Vektordienste WFS/OAPIF |
|---|---|---|---|
| Harvest prüft und gibt frei | A2, A3, A3b: Probe, Block, maschinelle Prüfung, Stapel, Freigabe nach Regeln | **da:** Probe `HEAD`, Auftrag, Import im Worker, Prüfung an lokalen Dateien und Rücklesen, Stapel (`a4-vektor.md` §13) | **fehlt:** Profil `vector-service` erkennt nur; Stopp `display_probe` (`display_probe.py`, `PROBES` ohne `vector-service`) [P] |
| eigene Kategorie mit Beschreibung | Gruppe „WMS“ über den anderen, erste Zeile mit Beschreibung in den Angaben (A12e E3, F3) | **fehlt:** steht nur in der Gruppe seines Themas mit „Show on map“ (`DataCatalogue.tsx`) | **fehlt** |
| „Add“, „Show on map“, „Source“ | je Eintrag, auch in der Themengruppe (F4); Kachel einzelner WMS, `earthx.wms` | „Show on map“ und „Source“ da, **„Add“ fehlt** | **fehlt** |
| Suche über die AOI mit Zuschnitt | Kachel „WMS“, Abschnitt „WMS by fit“, Ansicht und Ebene mit `earthx-clip` (A12b) | **fehlt:** `display` kennt nur `map` und `wms` (`display_search.py`, `DISPLAY_GROUPS`) [P] | **fehlt** |
| Klick zeigt Attribute | A13 (GetFeatureInfo), geplant | **da:** Tafel „Attributes“ im Inspector (`FeatureAttributes.tsx`, A4 F5) | kommt mit dem Block von selbst |
| monatliche Nachprüfung | Rotation `recheck_days` 30 | **da:** `HEAD` nach 20 Tagen, Verlängern bzw. Neuimport (`display_vector.py`) | **fehlt:** kein `HEAD` bei Diensten (§4.6) |

## 2. Was wiederverwendet wird

| Aus | Teil | Für | Änderung |
|---|---|---|---|
| A4 | Auftrag `earthx_display_import`, Hülle `jobs/display_import.py`, Kind, Takt je Host aus Postgres | Dienste | keine; `profile` kennt schon `vector-service` (Migration 044) |
| A4 | Kern `processing/vector_import.py`: `ogr2ogr` ohne Netz → FlatGeobuf, `tippecanoe` → PMTiles, Stil, Prüfung von 3 Kacheln, Speichergrenze | Dienste | Eingang: ein Ordner mit Seiten statt einer Datei (§4.3) |
| A4 | `readers/vector_source.py` (über `gateway`, nur der Host der Quelle, `robots.txt`, 1 s, Crawl-delay) | Dienste | ein zweiter Einstieg `fetch_pages` (§4.3) |
| A4 | Probe-Logik `display_vector.py` (Fassung bestätigen, neuer Auftrag, Ergebnis übernehmen, `outside_extent`, `no_extent`) | Dienste | Probe je Profil statt fest `HEAD` |
| A4 | Route `…/vector/{z}/{x}/{y}.mvt`, `…/style`, Ebene „Vector“, Legende, Tafel „Attributes“ | beide | keine |
| A3 | `map_capabilities.py`: XML nur mit `defusedxml`, lokale Namen, Regeln für die Wahl eines Layers samt Titelabgleich (`_choose_wms`) | WFS-Probe | Vorbild für `feature_capabilities.py` |
| A3/A3b | Budget je Host (F10), Schutz je Host und Profil (F14), `robots.txt` mit Gedächtnis (F17), Crawl-delay (F11) | Dienste | Budget in Anfragen (F4) |
| A12a | Collection Search mit `display`, `ids`, Rang „fit“/„title“, Keyset, `servable_block` | beide | Name `vector` in `DISPLAY_GROUPS` |
| A12e | `search_area` mit Regionsbeschnitt, `region_only`, Puffer (E1, F1, F2) | beide | keine; gilt schon für jeden Block (`apply_search_extents`) [P] |
| A12e | Regel „Source“: kein Maschinen-Endpunkt, sondern Portalseite (`machine_endpoint`, auch `service=wfs`) | Dienste | keine [P] |
| A12b/A12e | Gruppe im Data catalogue, Kachel im Search panel, Abschnitt in „Search results“, Ansicht „Temporary“, „Add to layers“, Grenze 1 000, schmale Fenster | beide | Verallgemeinerung auf eine Art (§7) |
| A13 | Tafel „Attributes“ für WMS-Klicks | — | keine Berührung; beide nutzen dieselbe Tafel |

## 3. Bezeichnung, Kategorie, ein Block je Eintrag

### 3.1 Bezeichnung (F1)

Der Name „WMS“ beschreibt, was der Nutzer bekommt: das Bild des Anbieters, unverändert. Bei Vektoren bekommt er in
beiden Fällen dasselbe: eine Kopie der Daten als Vektorkacheln, mit eigenem Stil und Attributen per Klick. Ob die
Quelle eine Datei oder ein WFS war, merkt er nur am Link „Source“ [A].

| | Option | Folge |
|---|---|---|
| 1 | **Gemeinsam: „Vector data“** für Gruppe, Kachel und Abschnitt; Marke „Vector“ an Zeile, Kachel und Ebene, wie seit A4 an der Ebene | `display: ["vector"]` reicht, keine Migration; ein Abschnitt, eine Kachel |
| 2 | Getrennt: „Vector files“ und „WFS“ (OAPIF mit zwölf Einträgen darunter) | Die Art des Blocks unterscheidet beides nicht (`kind` ist für beide `vector`, Migration 042); es braucht eine neue Spalte für die Form (aus `earthx_display_check.profile` oder dem Auftrag) und eine Migration. „WFS“ wäre für OAPIF falsch |
| 3 | Getrennt: „Vector files“ und „Feature services“ | wie 2, ohne den falschen Namen |

- Texte nach Option 1 (Englisch, Leitfaden §2): „Vector data by fit“ / „Vector data by title“, „No vector data in the
  AOI — draw a larger AOI or change the dates“, „2 vector datasets“ in der Seitenleiste, „Added n vector datasets to
  layers.“ Grenze „At most 1,000 vector datasets in Search and area“.
- **Marke der Art (Otto, F1 = 1 mit Zusatz):** Jede Zeile trägt neben „Vector“ eine Marke mit der Art der Quelle,
  damit man sieht, was man vor sich hat: „WFS“, „OGC API“, „GeoPackage“, „Shapefile“, „GeoJSON“, „KML“, „GML“,
  „FlatGeobuf“, „CSV“, „FileGDB“, „GeoParquet“.
  - Quelle der Marke: Die Spalte `format` des Blocks ist bei Vektoren frei (Migration 042 prüft sie nur bei
    Kartenbildern) [P]. Der Import schreibt dort die Art: bei `vector-service` aus der Probe (WFS oder OAPIF), bei
    `vector-file` aus der Endung der gelesenen Datei, wie sie der Kern für `-if` schon kennt (`vector_import.py`,
    `_DRIVERS`) [P]. Keine Migration.
  - Die Suche gibt die Art als festen Code in `earthx:display` mit; die Anzeige übersetzt den Code in die Marke. Die
    Adresse der Quelle verlässt den Server dafür nicht.
  - Blöcke ohne Eintrag in `format` zeigen nur „Vector“, bis ihre nächste Prüfung die Art schreibt.
  - Leitfaden §2: die Namen der Marken kommen mit A12c PR 1 hinein.
- Abgelehnt: „Vectors“ und „Features“. Ein „Feature“ ist im Inspector schon ein einzelnes Objekt (Tafel „Attributes“).

### 3.2 Beschreibung der Gruppe (F8)

Sie steht wie bei „WMS“ in den Angaben, wenn man die erste Zeile der Gruppe anklickt (A12e F3). Vorschlag:

> Vector data are points, lines and areas with attributes, from files and feature services (WFS) of the providers.
> EarthX keeps a copy for the map: click a feature to see its attributes. For viewing only, without processing and
> without download; the full data stay with the provider (Source).

### 3.3 Ein Eintrag mit Kartenbild und Vektor (F2)

**Befund [P]:**

- Ein Eintrag hat höchstens einen Block (`earthx_listed_display`, Schlüssel `dataset_id`).
- Die Warteschlange nimmt nur Einträge ohne Block und wählt je Eintrag das billigste Profil mit Probe (`display_queue.py`,
  `_decide`; Kosten: Kartenbild 1, Datei 2, Raster, Dienst 3).
- Ein Eintrag mit WMS und WFS bekommt also immer den WMS-Block und nie einen Vektor.
- Scheitert die WMS-Probe (`no_3857`, `layer_ambiguous` …), wartet er `retry_days` und versucht wieder WMS, bis
  `max_attempts`. Danach ist er draußen, ohne dass sein WFS je geprobt wurde.
- `adr/0039` §3 sagt dagegen: „Daten vor Bild … Das Kartenbild ist der Rückfall.“ Das ist gebaut so nicht umgesetzt.

**Bei Geoportalen kommt das häufig vor** [A]: Hamburg und govconnect bieten WMS und WFS oft im selben Eintrag an
(`a4-vektor.md` §12: `geodienste.hamburg.de` hat 3 412 Einträge mit WFS). Wie viele es sind, zählt `wege.csv` in §9.

| | Option | Folge |
|---|---|---|
| 1 | **Bild bleibt; Vektor nur für Einträge ohne Kartenbild-Block.** Neu ist ein Rückfall: Ist die Notiz der WMS-Probe endgültig (`max_attempts` erreicht oder ein Grund, der sich ohne neue Fassung nicht ändert: `no_3857`, `layer_ambiguous`, `format`), nimmt die Warteschlange das nächste Profil | kein Umbau am Block; Nachtrag zu `adr/0039` §3 („Bild vor Daten, solange ein Bild sichtbar ist“); ein Eintrag steht in genau einer Gruppe |
| 2 | Daten vor Bild wie in `adr/0039` §3: Einträge mit sichtbarem WMS bekommen einen Vektor-Auftrag; besteht der Import, ersetzt der Vektor-Block das Bild | Der Eintrag wechselt von „WMS“ zu „Vector data“; Legende und Kartografie des Anbieters gehen verloren (A5 ist nicht gebaut), ebenso der Klick aus A13; ein einzeln aufgenommenes WMS (`earthx.wms`) verschwindet aus „Search and area“ |
| 3 | Zwei Blöcke je Eintrag (Schlüssel `dataset_id, kind`) | Der Eintrag steht in beiden Gruppen. Das bedeutet Migration und Umbau an Block, Prüfung, Stapel, Freigabedatei, `servable_block`, Suche und `earthx:display` (ein Objekt je Eintrag). Das ist ein Ausbau und nicht Teil von „dieselbe Kette“ |

**Empfehlung 1.** Option 3 wird erst dann eine eigene Aufgabe, wenn die Zählung zeigt, dass die meisten Vektoren
hinter einem sichtbaren WMS liegen.

**Entschieden (Otto, 03.12.2026): F2 = 1.** Das Bild bleibt. Ein Vektor kommt nur bei Einträgen ohne Kartenbild oder
nach endgültig gescheiterter WMS-Probe. Ottos Begründung:

- 855 der 1 050 sichtbaren WMS haben einen Vektor hinter sich.
- Mit A13 liefert der WMS Ansicht und Attribute.
- Ein zweiter Import würde die Last bei den Anbietern verdoppeln.

Option 3 entfällt damit. Der Nachtrag zu `adr/0039` §3 („Bild vor Daten, solange ein Bild sichtbar ist; Rückfall auf
Daten nach endgültiger Notiz“) kommt in den ersten Bau-PR, also A12c PR 1 (F9 = 1). Der Rückfall in der Warteschlange
selbst bleibt in A4b PR 2.

## 4. WFS und OAPIF (A4b)

### 4.1 Laufzeit oder Umwandlung: entschieden

`adr/0039` F3 = 1 (Otto, 28.11.2026) legt fest: Dateien und Dienste bis zur Grenze werden vorab importiert (FlatGeobuf
und PMTiles im Objektspeicher). Über der Grenze kommt das Kartenbild der Quelle, sonst live ab einem Mindestzoom.
Das Letzte ist A7 und gehört nicht zu Ottos Kette („ohne Ausbau darüber hinaus“). Ein Dienst über der Grenze bleibt
gelistet und bekommt die Notiz `too_many`.

Der Stand der Technik bestätigt diesen Weg (§8.5):

- Bei 1 Anfrage je Sekunde und Host erzeugt eine Live-Abfrage Last je Nutzer und Zoom.
- Ein Serverlimit schneidet je Ausschnitt still ab.
- MapLibre hat keinen WFS-Client.
- Die Werkzeuge für Live-Kacheln (TiPg, pg_featureserv, Martin) setzen PostGIS voraus, nicht einen fremden WFS [P\*].

### 4.2 Probe (`discovery`, Profil `vector-service`)

Neu ist ein reiner Leser `discovery/feature_capabilities.py` nach dem Vorbild von `map_capabilities.py`: XML nur mit
`defusedxml`, lokale Namen, keine Adresse im Log.

**WFS:**

1. **Capabilities**, eine Anfrage, höchstens 2 MB (`probe.max_bytes`). Gefragt wird `AcceptVersions=2.0.0,1.1.0` bzw.
   `VERSION` aus der Adresse.
2. **Feature-Typ:** wie bei WMS (A3 F13, `_choose_wms`):
   - `typeName`/`typeNames` in der Adresse, sonst genau ein Typ, sonst der Typ, dessen Titel dem Titel der Ressource
     gleicht;
   - sonst Notiz `type_ambiguous` mit der Zahl der Typen als Detail (F3).
3. **Adresse von GetFeature** aus `OperationsMetadata` (DCP Get):
   - Sie muss auf dem Host der Ressource liegen, sonst Notiz `endpoint_offhost`; die Allowlist des Imports kennt nur
     diesen Host (`adr/0039` §8.6, A4).
   - Nur `https`, ohne Nutzer oder Schlüssel (Regel 2).
4. **Paging:**
   - WFS 2.0 mit Constraint `ImplementsResultPaging = TRUE`: Seiten mit `startIndex`/`count`.
   - Ohne Paging: nur, wenn die Zahl der Objekte bekannt und höchstens `CountDefault` (bzw. eine Seite) ist; sonst
     Notiz `paging_missing`. WFS 1.x hat Paging nur als Erweiterung des Herstellers [P\*, GDAL `wfs.rst`].
5. **Zahl:** `GetFeature` mit `resultType=hits`.
   - `numberMatched` (2.0) bzw. `numberOfFeatures` (1.1); über 500 000 → `too_many`.
   - `unknown` ist ein normaler Fall [P\*, WFS 2.0 §7.7.4.2]: Dann begrenzt der Import selbst (§4.4).
6. **Ausgabeformat:** GeoJSON, wo `outputFormat` es anbietet (`application/json`, `application/geo+json`, `json`),
   sonst GML (Pflicht nach WFS 2.0 §7.6.3.7 [P\*]).
7. **CRS:** `DefaultCRS` des Typs. Umprojiziert wird lokal durch `ogr2ogr`, nicht beim Server. Ein unbekanntes CRS
   gibt Regel 11.
8. **Ausdehnung:** `WGS84BoundingBox`. Für die Lage ohne Fußabdruck gilt F11 = 1 aus `adr/0039`.

**OAPIF** (12 sichtbare Einträge, `adr/0039` §10.1):

1. Die Adresse wird nach ihrer Form gelesen: Landing Page, `/collections`, `/collections/{id}` oder
   `/collections/{id}/items`.
   - Bei Landing Page und `/collections` mit mehr als einer Collection gilt die Typwahl wie bei WFS.
2. `/collections/{id}` (JSON, höchstens 2 MB): `extent`, `crs`, `itemType = feature`, Link `items`.
3. Zahl: `items?limit=1` mit `numberMatched`. Das Feld ist optional [P\*, OGC 17-069r4]; fehlt es, ist die Zahl
   `unknown`.

**Ergebnis:**

- Ein Block-Entwurf `vector` mit Fassung (§4.6) und `legend = style`, dazu ein Auftrag in `earthx_display_import` wie
  bei Dateien.
- Die Probe kostet 2–3 Anfragen: Capabilities bzw. Collection, Hits und, nach F6, die erste Seite.

### 4.3 Import: Seiten über `gateway`, `ogr2ogr` nur lokal

Es bleibt bei A4 §2.3: `ogr2ogr` bekommt nie eine Adresse. Die GDAL-Treiber WFS und OAPIF werden nicht benutzt, weil
sie Folgeseiten selbst holen würden.

- **Seitenleser** `fetch_pages` in `readers/vector_source.py`:
  - **WFS 2.0:** `GetFeature` mit `typeNames`, `startIndex`, `count` = Seitengröße und `sortBy`. Sortiert wird auf
    einem eindeutigen Feld, wenn `DescribeFeatureType` eines nennt (gml:id genügt nicht). Ohne Sortierfeld laufen die
    Seiten ohne `sortBy`, und die Vollständigkeit wird danach geprüft (unten).
    - Paging ohne Sortierung gilt in Foren von GeoServer und MapServer als unzuverlässig [S].
  - **OAPIF:** `items?limit=…`, danach nur `next`-Links [P\*: `next` ist nur SHOULD, die Seite darf kleiner sein als
    `limit`]. Ein `next` auf einen anderen Host beendet den Import mit `redirect_offhost`.
  - **Seitengröße:** `min(CountDefault, 5 000)` [A]; ohne Angabe 1 000 (die Vorgabe von GDAL für OAPIF [P\*]). Eine
    Seite darf höchstens 64 MB groß sein.
  - **Ende:** die erste Seite mit weniger Objekten als angefragt, ein fehlendes `next` oder die Zahl erreicht.
  - **Takt:** dieselbe Anfrage über `gateway` wie bei Dateien: nur der Host der Quelle, eine Verbindung, 1 s Abstand,
    `robots.txt`, Unterbrecher, Pacer je Host im Worker.
  - Jede Seite liegt als Datei im Arbeitsverzeichnis (`page-00001.json` bzw. `.gml`).
- **Vollständigkeit:**
  - Ist die Zahl bekannt, muss die Summe der Objekte ihr gleichen. Auch die gml:id bzw. `id` müssen eindeutig sein.
    Sonst gibt es die Notiz `paging_unstable` und keinen Block.
  - Ist die Zahl `unknown` und endet der Import genau auf einer runden Zahl gleich dem Limit eines Servers (die
    Seitengröße oder `CountDefault`), heißt die Notiz `truncated`. Das gilt als Verdacht auf stilles Abschneiden [P\*
    WFS 2.0 §7.6.3.4: ohne `count` gelten die Grenzen des Servers; S zu GeoServer, MapServer und deegree].
- **Lesen:**
  - `ogr2ogr` hängt die Seiten nacheinander an `data.fgb` an (`-append`). GeoJSON liest der Treiber GeoJSON.
  - GML liest der Treiber GML mit den Sperren aus A4 §15: `-if GML`, kein Nachladen von Schemas (`DOWNLOAD_SCHEMA=NO`
    bzw. `GML_DOWNLOAD_SCHEMA=NO` ab GDAL 3.10 [P\*]), `GML_SKIP_RESOLVE_ELEMS=ALL`, keine Seite mit `<!DOCTYPE`.
  - Dass GDAL gespeicherte GetFeature-Seiten sauber liest, ist nicht belegt [P\*: `gml.rst` nennt WFS-Dokumente nur am
    Rand]. Das prüfen der erste Test mit synthetischen Seiten und der Probelauf (§10).
- **Ab dort ist alles A4:** Spalten nach §5.4 des ADR, `tippecanoe`, Stil, Prüfung, Upload, Block.

### 4.4 Größengrenzen (F5)

| Größe | Grenze | darüber |
|---|---|---|
| Objekte (`numberMatched`) | 500 000 (`adr/0039` §5.4) | Notiz `too_many` (Regel 8); A7 bleibt außerhalb |
| Objekte bei `unknown` | Abbruch beim 500 001. Objekt | `too_many` |
| Summe der Seiten | 1 GB (wie `MAX_SOURCE_BYTES` der Dateien) | `too_large` |
| eine Seite | 64 MB | `too_large` |
| Seiten je Import | 500 (500 000 / 1 000) | `too_many` |
| Zeit, Speicher | wie A4: 30 min je Werkzeug, 4 GB, Worker 6 GB | `timeout`, `memory_limit` |

**Rechnung [A]:**

- 500 000 Objekte in Seiten zu 5 000 sind 100 Anfragen mit mindestens 100 s Abstand. Dazu kommt die Übertragung von
  geschätzt 0,5–1 GB GML bzw. weniger GeoJSON.
- `tippecanoe` schafft das nach dem Spike in rund 1 min (A4 §2.4, 1 Mio. Punkte in 51 s).
- Der Engpass ist die Quelle, nicht der Worker.

### 4.5 Grenzen je Host (F4)

Die größten Hosts sind `geodienste.hamburg.de` mit 3 412 und `inspire.govconnect.de` mit 2 580 Einträgen mit WFS
(`a4-vektor.md` §12, Näherung).

- **Heute** begrenzt das Budget je Host die Einträge je Lauf: `host_cap` = Einträge, deren 7 Anfragen in
  `budget_minutes` passen, höchstens 500 (A3 F10, `display_queue.py`).
- **Bei einem Dienst** hängt die Last aber an der Zahl der Seiten: 1 bis 500 Anfragen je Eintrag.

**Vorschlag:**

- Die Probe kostet 3 Anfragen und zählt im Budget des Laufs wie bisher (`REQUESTS_PER_ENTRY` je Profil).
- Die Aufträge eines Laufs bekommen je Host ein Budget an Seiten: höchstens `service_pages_per_host` (1 800, das ist
  30 min bei 1 s).
  - Geschätzt wird aus Zahl und Seitengröße der Probe, bei `unknown` mit 50 Seiten.
  - Was nicht passt, wartet ohne Notiz auf den nächsten Lauf, wie heute.
- Der Worker hält 1 s je Host über alle Aufträge (Pacer, A4) und arbeitet Aufträge desselben Hosts nacheinander ab.

**Folge [A]:**

- Hamburg mit 3 412 Einträgen und im Mittel geschätzt 3 Seiten braucht rund 6 Läufe statt 7.
- Große Dienste stellen sich nicht mehr vor kleine; Kleines läuft schnell durch.
- Wie viele Seiten ein Lauf wirklich braucht, misst der Probelauf (§10, A4b PR 1).

### 4.6 Fassung und monatliche Nachprüfung (F6)

Ein Dienst hat kein `ETag` für den Datenbestand. Vorschlag für die Fassung: ein kurzer Hash aus

- der Beschreibung des Typs (das Element `FeatureType` der Capabilities bzw. die JSON der Collection, ohne Felder,
  die sich je Anfrage ändern, etwa `timeStamp`);
- `numberMatched`;
- dem Hash der ersten Seite mit 100 Objekten, sortiert wie beim Import.

**Nachprüfung wie bei Dateien** (`display_vector.py`):

- 20 Tage nach der letzten Bestätigung ist der Block fällig.
- Die Probe kostet 3 Anfragen.
  - Gleiche Fassung: bestätigen, der Worker verlängert die Dateien.
  - Neue Fassung: neuer Auftrag; der alte Block bleibt bis zum bestandenen Import.
  - Quelle weg: Die Dateien laufen ab, der Block wird `display_hidden` (`check_failed`).
- Neu ist eine Höchstdauer: Nach `service_max_age_days` (180) ohne neuen Import gibt es einen neuen Auftrag, auch bei
  gleicher Fassung. Der Grund: Die Fassung sieht eine Änderung mitten im Bestand nicht, wenn Zahl und erste Seite
  gleich bleiben [A].
- Schutz je Host und Profil, `robots.txt`-Gedächtnis und `Crawl-delay` gelten wie bei allen Blöcken.

### 4.7 Neue Notizen und Abbruchregeln

Alle stehen in `adr/0039` §8.5 schon als Regel; neu sind nur die Codes:

| Code | Regel | Fall |
|---|---|---|
| `type_ambiguous` | 5 sinngemäß | mehrere Feature-Typen bzw. Collections ohne Wahl (F3) |
| `endpoint_offhost` | 2 bzw. §8.6 | GetFeature liegt auf einem anderen Host als die Ressource |
| `paging_missing` | 8 | mehr als eine Seite, aber kein Paging |
| `paging_unstable` | 10 | Summe oder Kennungen passen nicht zur Zahl |
| `truncated` | 10 | Verdacht auf stilles Abschneiden (§4.3) |
| `too_many` | 8 | über 500 000 Objekte |
| `wfs_version` | 16 | nur WFS 1.0.0 ohne Zahl und ohne Paging, gezählt |

### 4.8 Sicherheit

- Fremde Antworten (XML, GML, JSON) liest nur der Kern im Kind des Workers, mit Zeit- und Speichergrenze, ohne Netz
  für GDAL (A4 §2.3: toter Proxy, keine erlaubte Endung).
- Capabilities liest `defusedxml`. JSON wird mit Größengrenze gelesen.
- Keine Adresse, kein Typname und keine Kennung in Log und Lauf-Bericht; nur Codes, Hosts und Zahlen (wie A4).
- **Review:** A4b PR 1 liest fremde Antworten. Das Review macht Opus mit Effort high (Subagent `reviewer`), wie bei
  A13a PR 2.

## 5. Suche über die AOI mit Zuschnitt (A12c)

### 5.1 Suche: aus A12a und A12e, unverändert

- `DISPLAY_GROUPS` bekommt `vector: ("vector",)`. Die OpenAPI-Beschreibung nennt den Namen; ein Test prüft `400` für
  unbekannte Namen weiter.
- **Fläche:**
  - `search_area` gilt schon für jeden Block (A12e E1).
  - Bei Vektoren ist `bounds` die Ausdehnung der importierten Daten, nicht die der Capabilities. Fall (a) aus A12e
    (Capabilities viel zu groß) tritt deshalb kaum auf.
  - Ein Eintrag ohne Fußabdruck wird über die Datenausdehnung, beschnitten mit seiner Region, gefunden [P,
    `display_store.py`].
- Rang „fit“/„title“, Keyset, `numberMatched`, Zeitraum des Eintrags, `ids` für einzelne Einträge und Grenze 1 000
  gelten wie bei WMS.
- K5 kommt nicht vor: `display_unmodified` erlaubt keinen Vektor (`DisplayTier.allows`) [P].

### 5.2 Zuschnitt einer Vektorebene (F7)

**Befund [P\*]:**

- MapLibre kann eine Ebene nicht auf ein Polygon maskieren. Die Issues dazu sind geschlossen, ohne Maske:
  maplibre-gl-js #7328, style-spec #1842 und #1661 (Blend-Modi ohne Maske).
- `within` wertet nur Punkte und Linien aus und gibt für Flächen und Multi-Geometrien `false`.
- `distance` kennt Punkt, Linie und Fläche, gibt aber für Multi-Geometrien `NaN`.
- Mapbox GL JS v3 hat eine experimentelle Ebene `clip` [S]; MapLibre hat sie nicht.
- **Im Repo** [P]:
  - `aoiClip.ts` schneidet Rasterkacheln im Browser in einem eigenen Protokoll `earthx-clip`.
  - `polyclip-ts` ist schon eine Abhängigkeit (`groupOutline.ts`).
  - `@mapbox/vector-tile` und `pbf` liegen als Abhängigkeiten von `maplibre-gl` in `node_modules`, aber nicht in
    `package.json`.

| | Option | Folge |
|---|---|---|
| Zv-a | **Schnitt im Browser im Kachelprotokoll:** Die Vektorquelle der Ebene zeigt auf `earthx-clip://…mvt`. Der Handler holt die Kachel, liest sie (`@mapbox/vector-tile`, `pbf`), schneidet Flächen mit `polyclip-ts` und Linien mit einem eigenen Schnitt an der AOI in Kachelkoordinaten, verwirft Punkte außerhalb und schreibt die Kachel neu (`pbf`, rund 150 Zeilen Schreiber oder `vt-pbf` [P\*, Lizenz nicht geprüft]). Kacheln außerhalb der Hülle der AOI werden nicht geholt, Kacheln ganz innen unverändert durchgereicht | echter Zuschnitt wie bei WMS; die AOI verlässt den Browser nie (wie Z-a, A12 F5); Attribute bleiben, der Klick zeigt sie; zwei Pakete werden direkte Abhängigkeiten (schon im Bundle über MapLibre [A]); Kosten je Randkachel im Browser, zu messen im Browser-Check |
| Zv-b | Kein Zuschnitt: der Umriss der AOI über der Ebene, Kacheln außerhalb der Hülle nicht geholt (wie K5, A12 F6 = 2) | billig; erfüllt „mit Zuschnitt“ nicht |
| Zv-c | Filter je Objekt (`distance` = 0 bzw. `within`): nur Objekte, die die AOI treffen, ganz und ungeschnitten | kein Schnitt, Objekte ragen über die AOI; Multi-Geometrien fallen ganz weg (`NaN`) [P\*]; Ergebnis je Geometrieart verschieden |
| Zv-d | Schnitt auf dem Server | AOI in der Anfrage und Zustand am Server; widerspricht `adr/0026` §4.5 und B9. **Scheidet aus** |

**Empfehlung Zv-a.** Zv-b bleibt der Rückfall: Kann der Browser eine Kachel nicht schneiden, zeichnet er sie ganz und
den Umriss darüber, ohne Meldung.

- **Datenschutz:** wie `aoiClip.ts`, die AOI liegt nur im Speicher (WeakMap) und nie in einer URL.
- **Lizenz:** Der Schnitt geschieht beim Nutzer an einer Kopie, die für K1–K4 ohnehin eine Bearbeitung ist
  (`adr/0039` §7.1) [A, kein Rechtsrat].

### 5.3 Zeile, Ansicht, Ebene

Wie WMS (A12 §5, A12e), mit Marke „Vector“:

- **Zeile:** Kästchen, Titel, Herausgeber, Zeitraum, „Vector“, „Source“; kein Vorschaubild und keine Marke „No
  legend“, denn die Legende kommt immer aus dem eigenen Stil.
- **Klick auf die Zeile:** wählt sie aus und zeigt die Hülle.
- **Gewählte Zeilen:** Ansicht „Temporary“, zugeschnitten nach F7.
- **„Add to layers“:** Ebene „Vector“ aus A4 mit `restore.aoi` und Zuschnitt.
- **Klick auf ein Objekt:** Tafel „Attributes“, unverändert (A4 F5).
- **Unter `min_zoom`:** Grund im Tooltip der Zeile (`zoomHint.ts`, Vektorkacheln 512 px).

## 6. Lizenzstufen

Es gibt nichts Neues zu entscheiden [P, `catalog/display.py`; `KLAERUNGEN.md` B11 mit Nachtrag 29.11.2026]:

| Klasse | Vektor (Dateien und Dienste) | Export |
|---|---|---|
| K1, K2 | ja | nein in dieser Kette; A8 (Zuschnitt und Export) bleibt außerhalb |
| K3 | ja, mit Vermerk der Lizenz (F7 = 1) | nein |
| K4 | ja, solange `paid_offer: false`; danach `licence_switch` | nein |
| K5 | **nein**, nur das unveränderte Kartenbild (`display_unmodified`) | nein |
| K6, K7, unbekannt | nein | nein |

- Zusammengesetzte Lizenzen tragen die Einschränkungen aller Teile (A2a F1 = 1).
- Am 01.12.2026 waren unter den erkannten Diensten 7 K4, 2 K3 und kein K5 (`docs/harvest/laeufe/2026-12-01/anzeige.md`).
- Die Klasse stuft weiter nur Otto ein; dieser Plan ändert keine Einstufung.

## 7. Frontend: eine Art mehr statt einer Kopie

Die Kette für WMS ist im Frontend namentlich gebaut [P]:

- `store.ts` hat rund 90 Stellen mit `mapImage…`/`wms`;
- dazu `DataCatalogue.tsx`, `ControlPanel.tsx`, `ResultsPanel.tsx`, `MapImagesList.tsx`, `MapImagesView.tsx`,
  `mapImagesSearch.ts` und `api.ts` (`display: ['wms']`).

Eine Kopie für Vektoren hieße, alles doppelt zu pflegen.

**Plan:** eine Beschreibung je Art, aus der dieselben Bauteile ihre Texte und Wege nehmen:

| Feld | WMS | Vector data |
|---|---|---|
| Name in `display` | `wms` | `vector` |
| Name der Kachel, der Gruppe, des Abschnitts | „WMS“ | „Vector data“ |
| Marke | „WMS“ | „Vector“ |
| Kopf der Liste | „WMS by fit/title“ | „Vector data by fit/title“ |
| Leerzustand, Zähler, Grenze | wie A12e | wie §3.1 |
| Schlüssel im Browser (Kachel, einzelne) | `earthx.mapimages`, `earthx.wms` (bleiben) | `earthx.vectordata`, `earthx.vector` |
| Ebene | `mapImageLayer` | `vectorLayer` |
| Zuschnitt | `earthx-clip` (Bild) | `earthx-clip` (MVT, F7) |
| Marke „No legend“ | ja | nein |

- Der Zustand in `store.ts` wird je Art geführt (ein Objekt je Art statt fester Felder). Die gespeicherten Schlüssel
  von WMS bleiben, damit bei Nutzern nichts verloren geht.
- Reihenfolge in „Search and area“: Datensätze, dann die Kachel „WMS“ bzw. einzelne WMS wie heute, dann „Vector data“
  bzw. einzelne Vektoren, vor „Add dataset“ (A12e F8 sinngemäß).
- Im Data catalogue: Gruppe „WMS“, dann „Vector data“, dann die Themen.
- Leitfaden §1/§2: neue Begriffe „Vector data“ (Kachel, Gruppe, Abschnitt), „Vector data by fit/title“; die Marke
  „Vector“ steht künftig auch an Zeile und Kachel. Die Begriffe kommen vor dem Bau in den Leitfaden.
- „Addable only“ zeigt die Gruppe „Vector data“ weiter, wie „WMS“ (A12e F5 sinngemäß).

## 8. Stand der Technik

Recherche am 03.12.2026 durch den Subagenten `researcher`. Nicht erreichbar waren gdal.org, maplibre.org,
docs.geoserver.org, mapserver.org und pro.arcgis.com. GDAL ist deshalb über den Quelltext der Doku auf GitHub (Branch
`master`) gelesen, nicht über die Fassung 3.10.

### 8.1 WFS 2.0 (OGC 09-025r2) [P\*]

- Paging mit `startIndex`/`count` (§7.6.3.4, §7.6.3.5). Server zeigen es mit dem Constraint `ImplementsResultPaging`
  an (§7.7.4.4.1); ein voreingestelltes `count` steht als `CountDefault` in den Capabilities.
- `resultType=hits` liefert nur die Zahl (§7.6.3.6). Kann der Server sie nicht bestimmen, steht `unknown` (§7.7.4.2).
- Sortiert wird vor der Begrenzung durch `count` (§7.9.2.5.4).
- Das Standardformat ist `application/gml+xml; version=3.2`; GML ist Pflicht (§7.1, §7.6.3.7), GeoJSON nur möglich.
- WFS 1.0/1.1 kennt Paging nur als Erweiterung des Herstellers (GDAL `wfs.rst` [P\*]; QGIS Server [S]).

### 8.2 Grenzen der Server [S]

| Server | Grenze |
|---|---|
| GeoServer | „Maximum number of features“, laut Suchtreffer vorgegeben auf 1 000 000; Paging auch für 1.x |
| MapServer | `wfs_maxfeatures`; bei 2.0 an der Grenze `unknown` |
| ArcGIS Server | `maxRecordCount` 1 000 bzw. 2 000; abgeschnitten heißt `exceededTransferLimit` |
| deegree | `QueryMaxFeatures` vorgegeben 15 000 (3.4), `EnableResponsePaging` aus |

Folgerung [A]: Grenzen schneiden still ab. Darum prüft der Import die Vollständigkeit selbst (§4.3) und verlässt sich
weder auf die Zahl noch auf eine Seitengröße.

### 8.3 OGC API Features Part 1 (OGC 17-069r4) [P\*]

- `limit` ist optional. Default und Maximum setzt der Server (Beispiel 10 bzw. 10 000). Eine Antwort darf weniger
  Objekte enthalten.
- `next` ist nur SHOULD. `numberMatched` und `numberReturned` darf der Server weglassen.
- Vorgabe-CRS ist CRS84. `extent` der Collection ist optional. GeoJSON und GML sind getrennte Konformanzklassen.

### 8.4 GDAL [P\*, `master`]

- Der Treiber WFS erkennt Paging bei 2.0 selbst, bei 1.x nur mit `OGR_WFS_PAGING_ALLOWED`. Ohne Angabe des Servers
  sind es Seiten zu 100.
- Der Treiber OAPIF arbeitet nur mit Adressen im Netz (`OAPIF:`), mit Seiten zu 1 000.
- Beide holen selbst nach. Deshalb liest A4b die Seiten über `gateway`, und `ogr2ogr` liest nur lokal (A4 §2.3).
- GML: `GML_SKIP_RESOLVE_ELEMS=ALL` ist die Vorgabe. Schemas lädt GDAL nur bei Antworten, die nach WFS aussehen; ab 3.10
  gibt es `GML_DOWNLOAD_SCHEMA` bzw. die Option `DOWNLOAD_SCHEMA`. Beides wird auf `NO` gesetzt.
- Dass gespeicherte GetFeature-Seiten sauber gelesen werden, ist nicht belegt und wird getestet.

### 8.5 Abfrage zur Laufzeit

- ldproxy liest einen WFS als Quelle und gibt OGC API Features aus [P\*].
- TiPg und pg_featureserv brauchen PostGIS [P\*]. GeoServer kachelt nur eigene Layer [S].
- OpenLayers lädt WFS je Ausschnitt [S]; MapLibre hat keinen WFS-Client [A].
- Bewertung [A]: Last je Nutzer und Zoom beim Anbieter, stilles Abschneiden je Ausschnitt, kein Takt über alle Nutzer.
  Bei 1 Anfrage je Sekunde und Host ist der Import der planbare Weg, wie `adr/0039` F3 = 1.

### 8.6 MapLibre [P\*]

- `within` gilt nur für Punkt und Linie (`within.ts`).
- `distance` gilt für Punkt, Linie und Fläche, nicht für Multi-Geometrien (`distance.ts`).
- Die Issues zu Maske und Clip sind geschlossen, ohne eine Maske einzuführen: #7328 am 05.09.2026 (Rat des Maintainers:
  Filter, `addProtocol` oder eigene Kacheln), style-spec #1842 am 27.08.2026, #1661 am 28.10.2026.
- `addProtocol` gibt `{data: ArrayBuffer}` zurück. `vt-pbf` schreibt Vektorkacheln; seine Lizenz ist nicht geprüft.

### 8.7 Nutzungsbedingungen

Eine Grenze für Massenabrufe aus WFS der GDI-DE ist nicht belegt [S]. Gegenmittel sind wie bei allen Hosts Takt,
`robots.txt`, Unterbrecher, Budget je Host und die Sperre in `blocked.yaml` (`adr/0039` §4.4, §8.6).

## 9. Bestand zählen: `a4b-bestand` (nur lesend)

- **Was der Block tut:**
  - Er liest die lokale Datenbank im Dienst `harvest-display`, mit dessen Image und Mounts (`docker compose --profile
    harvest run --rm --no-deps -T`, Verbindung `read_only`).
  - **Warum dieser Dienst (Berichtigung 03.12.2026, Ottos erster Lauf):** Die Profile unter
    `backend/catalog/profiles/display/` kommen nicht ins Image. `backend/Dockerfile` kopiert aus `catalog/` nur
    einzelne Dateien und Ordner, darunter `display_rules.yaml`, `sources` und `licenses`, nicht aber `profiles`. Im Image
    `worker` warf `read_display_profiles` deshalb „display: the directory cannot be read (FileNotFoundError)“.
    - Der Harvest liest die Profile aus dem Checkout: Der Dienst `harvest-display` in `docker-compose.yml` bindet
      `./backend/catalog/profiles/display` schreibgeschützt nach `/app/catalog/profiles/display` ein, ebenso
      `display_rules.yaml`, `onboarding.yaml` und `blocked.yaml`.
    - Dort sucht der Code: `DISPLAY_PROFILES_DIR = PROFILES_DIR / "display"` (`backend/earthx/catalog/display_profiles.py`)
      mit `PROFILES_DIR = …/catalog/profiles` neben dem Paket (`backend/earthx/catalog/profiles.py`), im Image also
      `/app/catalog/profiles/display`.
    - Der Block nimmt denselben Dienst, damit Erkennung und Regeln dieselben sind wie im Lauf.
    - Der einzige zusätzliche Mount ist `$out` nach `/run`, für die Ausgabe.
  - Er ruft keine Quelle ab, startet keinen Dienst und wendet keine Migration an (`docs/lokale-pruefung.md`).
  - Erkannt wird mit der echten Erkennung der Profile (`recognise`), denn die SQL-Näherung aus `a4-zaehlung` traf
    `vector-service` nicht (`a4-vektor.md` §12). Die Lizenz kommt aus `terms.yaml` des Images.
- **Ausgabe:** nur Codes, Hosts und Zahlen; keine Kennung, keine Adresse, kein Titel.

| Datei | Inhalt | wofür |
|---|---|---|
| `wege.csv` | `profiles; licence; block; entries`: je Eintrag die erkannten Profile (z. B. `map-wms+vector-service`), Lizenz (`vector`, `map_only` = K5, `none`), Block (`kind:state` oder `-`) | F2: wie viele Vektoren hinter einem sichtbaren WMS liegen; Zahl der Dateien und Dienste ohne Bild |
| `dienste.csv` | je Ressource `vector-service` (Lizenz `vector`): Dienst (`wfs`, `oapif`), `https`, `version`, `request`, `typename` ja/nein, Ausgabeformat (`json`, `gml`), Form der OAPIF-Adresse | F3, §4.2: wie oft die Adresse den Typ nennt, wie oft nur Capabilities |
| `je_eintrag.csv` | Einträge nach Zahl ihrer WFS-Ressourcen (1, 2–5, 6–20, >20) | F3 |
| `hosts.csv` | die 30 größten Hosts mit WFS: Einträge, davon mit WMS-Ressource, davon mit Kartenbild-Block | F4 |
| `host_groessen.csv` | Hosts nach Zahl der Einträge (1, 2–10, 11–100, 101–500, >500) | F4 |
| `bloecke.csv` | Blöcke je Art, Zustand, Grund | Stand von A4 |
| `pruefungen.csv` | Prüfungen der Profile `vector-*` je Ergebnis und Grund | Stand von A4 |
| `importe.csv` | Importe je Profil, Status, Grund: Zahl, Sekunden (Median, 90 %), Spitze in MB, größte Zahl der Objekte | §4.4 |

**Geprüft [M]:** Die Python-Logik lief in dieser Sitzung gegen erfundene Zeilen (WFS mit und ohne Typ, OAPIF,
Datei, K5, ohne Lizenz, WMS mit Block) und gab je Fall die erwartete Zeile. Die drei SQL-Abfragen am Ende
(`bloecke`, `pruefungen`, `importe`) liefen nicht gegen Postgres, und PowerShell gibt es in der Sitzung nicht.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 513 -Name a4b-bestand
```

<!-- local-check:a4b-bestand -->
```powershell
$ErrorActionPreference = 'Stop'
foreach ($name in @('wege.csv', 'dienste.csv', 'je_eintrag.csv', 'hosts.csv', 'host_groessen.csv', 'bloecke.csv', 'pruefungen.csv', 'importe.csv')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$script = @'
import csv
import os
import sys
from collections import Counter, defaultdict
from urllib.parse import parse_qsl, urlsplit

import psycopg

from earthx.catalog.display import DisplayKind, DisplayTier, read_display_rules
from earthx.catalog.display_profiles import format_token, read_display_profiles, recognise
from earthx.catalog.display_store import grant_of_ref
from earthx.catalog.licences import load_licences
from earthx.catalog.sources import read_sources
from earthx.discovery.display_queue import read_rows

OUT = sys.argv[1] if len(sys.argv) > 1 else '/run'
TOP_HOSTS = 30


def write(name, head, rows):
    with open(os.path.join(OUT, name), 'w', encoding='utf-8', newline='') as handle:
        out = csv.writer(handle, delimiter=';')
        out.writerow(head)
        out.writerows(rows)
    print(f'{name}: {len(rows)} Zeilen')


def licence(ref, terms, rules):
    tier = grant_of_ref(ref or '', terms, rules).tier
    if tier is None:
        return 'none'
    return 'vector' if tier.allows(DisplayKind.VECTOR) else 'map_only'


def service_of(resource, parts, query):
    if format_token(resource.get('format')) == 'OGCAPIFEATURES' or '/collections' in parts.path.lower():
        return 'oapif'
    return 'wfs' if query.get('service', '').lower() == 'wfs' or 'WFS' in format_token(resource.get('format')) else 'other'


def output_kind(value):
    value = value.lower()
    if not value:
        return '-'
    if 'json' in value:
        return 'json'
    if 'gml' in value or 'xml' in value:
        return 'gml'
    return 'other'


def oapif_path(path):
    steps = [step for step in path.lower().split('/') if step]
    if 'collections' not in steps:
        return 'landing'
    rest = steps[steps.index('collections') + 1:]
    return {0: 'collections', 1: 'collection'}.get(len(rest), 'items' if rest[1:2] == ['items'] else 'other')


def bucket(n, edges):
    for low, high, name in edges:
        if low <= n <= high:
            return name
    return edges[-1][2]


def main(conn):
    rules, profiles = read_display_rules(), read_display_profiles()
    terms = load_licences(read_sources()).terms
    with conn.cursor() as cur:
        cur.execute('SELECT dataset_id, kind, state FROM public.earthx_listed_display')
        blocks = {row[0]: f'{row[1]}:{row[2]}' for row in cur.fetchall()}
    ways, services, per_entry = Counter(), Counter(), Counter()
    host_entries, host_wms, host_map_block = Counter(), Counter(), Counter()
    for row in read_rows(conn):
        found = [(p.name, r) for r in row.resources if (p := recognise(r, profiles)) is not None]
        if not found:
            continue
        names = sorted({name for name, _ in found})
        lic = licence(row.license_ref, terms, rules)
        block = blocks.get(row.dataset_id, '-')
        ways[('+'.join(names), lic, block)] += 1
        wfs = [r for name, r in found if name == 'vector-service']
        if not wfs or lic != 'vector':
            continue
        per_entry[bucket(len(wfs), [(1, 1, '1'), (2, 5, '2-5'), (6, 20, '6-20'), (21, 10**9, '>20')])] += 1
        hosts = set()
        for resource in wfs:
            href = str(resource.get('href') or '').strip()
            parts = urlsplit(href)
            query = {k.lower(): v for k, v in parse_qsl(parts.query, keep_blank_values=True)}
            kind = service_of(resource, parts, query)
            services[(
                kind,
                'https' if parts.scheme.lower() == 'https' else 'other',
                query.get('version', '-') or '-',
                (query.get('request', '-') or '-').lower(),
                'yes' if {'typename', 'typenames'} & query.keys() else 'no',
                output_kind(query.get('outputformat', '')),
                oapif_path(parts.path) if kind == 'oapif' else '-',
            )] += 1
            if parts.hostname:
                hosts.add(parts.hostname.lower())
        for host in hosts:
            host_entries[host] += 1
            if 'map-wms' in names:
                host_wms[host] += 1
            if block.startswith('map_'):
                host_map_block[host] += 1
    write('wege.csv', ['profiles', 'licence', 'block', 'entries'],
          [[*key, n] for key, n in sorted(ways.items())])
    write('dienste.csv', ['service', 'scheme', 'version', 'request', 'typename', 'outputformat', 'oapif_path', 'resources'],
          [[*key, n] for key, n in sorted(services.items(), key=lambda kv: (-kv[1], kv[0]))])
    write('je_eintrag.csv', ['vector_service_resources', 'entries'], sorted(per_entry.items()))
    write('hosts.csv', ['host', 'entries', 'with_wms_resource', 'with_map_block'],
          [[h, n, host_wms[h], host_map_block[h]] for h, n in host_entries.most_common(TOP_HOSTS)])
    sizes = Counter(bucket(n, [(1, 1, '1'), (2, 10, '2-10'), (11, 100, '11-100'), (101, 500, '101-500'),
                               (501, 10**9, '>500')]) for n in host_entries.values())
    write('host_groessen.csv', ['entries_per_host', 'hosts'], sorted(sizes.items()))
    with conn.cursor() as cur:
        cur.execute("SELECT kind, state, coalesce(hidden_reason, '-'), count(*) FROM public.earthx_listed_display"
                    " GROUP BY 1, 2, 3 ORDER BY 1, 2, 3")
        write('bloecke.csv', ['kind', 'state', 'hidden_reason', 'blocks'], cur.fetchall())
        cur.execute("SELECT profile, outcome, reason, count(*) FROM public.earthx_display_check"
                    " WHERE profile LIKE 'vector-%' GROUP BY 1, 2, 3 ORDER BY 1, 4 DESC")
        write('pruefungen.csv', ['profile', 'outcome', 'reason', 'entries'], cur.fetchall())
        cur.execute("SELECT profile, status, coalesce(reason, coalesce(check_reason, '-')), count(*),"
                    " round(percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds)::numeric, 1),"
                    " round(percentile_cont(0.9) WITHIN GROUP (ORDER BY seconds)::numeric, 1),"
                    " round(max(peak_mb)::numeric), max(features)"
                    " FROM public.earthx_display_import GROUP BY 1, 2, 3 ORDER BY 1, 4 DESC")
        write('importe.csv', ['profile', 'status', 'reason', 'imports', 'seconds_p50', 'seconds_p90', 'peak_mb_max',
                              'features_max'], cur.fetchall())


if __name__ == '__main__':
    with psycopg.connect() as connection:
        connection.read_only = True
        main(connection)
    print('Fertig.')
'@
Write-Host 'Zaehle im Dienst harvest-display mit dessen Mounts der Profile (nur lesend, keine Quelle) ...'
$script | docker compose --profile harvest run --rm --no-deps -T -v "${out}:/run" --entrypoint python harvest-display - /run
if ($LASTEXITCODE -ne 0) { throw "Zaehlung endete mit Exit-Code $LASTEXITCODE" }
foreach ($name in @('wege.csv', 'dienste.csv', 'hosts.csv', 'bloecke.csv', 'importe.csv')) {
    $path = Join-Path $out $name
    if (-not (Test-Path -LiteralPath $path)) { throw "$name fehlt" }
    Write-Host "== $name"
    Get-Content -LiteralPath $path -TotalCount 25
}
```
<!-- /local-check -->

Erwartet: je Datei eine Zeile „<name>: n Zeilen“, am Ende „Fertig.“, dann die ersten Zeilen von fünf Dateien. Bitte
alle acht CSV anhängen.

## 9a. Ergebnis der Zählung (Lauf Otto, 03.12.2026)

Otto hat fünf der acht Dateien geschickt: `wege.csv`, `hosts.csv`, `je_eintrag.csv`, `pruefungen.csv` und
`importe.csv`. Es fehlen noch `dienste.csv` (Formen der Adressen), `host_groessen.csv` und `bloecke.csv`. Ihre Zahlen
werden nachgetragen.

**Noch kein Vektor importiert.** `pruefungen.csv` und `importe.csv` sind leer, denn der erste Harvest nach A4 steht noch
aus. Zu Laufzeit, Speicher und Gründen gibt es deshalb noch keine Zahlen. Sie kommen aus dem ersten Lauf (`anzeige.md`
des Laufs). Vor diesem Lauf kommt der Deckel für den Speicher unter `display/` (F10, F11, Otto 03.12.2026): die
Umgebungsvariable `EARTHX_DISPLAY_STORE_CAP_GB` im Dienst `worker`, lokal 10, auf dem Server 300, für alles unter
`display/` (auch die Raster-Kopien aus A14). Am Deckel bleiben Aufträge `queued` mit `store_full`; der Lauf-Bericht
zählt sie. Gebaut als eigener kleiner PR auf `main`.

**Bestand (`wege.csv`, Einträge mit mindestens einem erkannten Profil):**

| | Einträge |
|---|---|
| mit einem erkannten Profil der Anzeige | 36 323 |
| mit einem Vektor (Datei oder Dienst) | 25 978, davon 25 961 mit einer Lizenz, die Vektoren erlaubt |
| mit Vektordienst (`vector-service`) | 14 326, davon 14 320 mit Lizenz für Vektoren, 6 nur Kartenbild (K5) |
| nur Vektordienst, ohne anderes Profil | 7 128; das sind die „gut 7 000“ aus dem Auftrag |
| mit Vektordatei (`vector-file`) | 14 476, davon 14 464 mit Lizenz für Vektoren, 12 nur Kartenbild |
| mit Datei und Dienst zugleich | 2 824 |
| keine Lizenz für die Anzeige (`none`) | 0 |

**Vektor und Kartenbild im selben Eintrag (F2 = 1):**

- Sichtbare WMS-Blöcke: 1 050. Davon haben 859 einen Vektor im Eintrag; 855 dieser Einträge haben eine Lizenz, die
  Vektoren erlaubt (Ottos Zahl).
- WMS-Blöcke in Prüfung (`display_review`): 1 728. Davon haben 611 einen Vektor im Eintrag.
- Ohne Kartenbild (kein WMS, kein WMTS) und mit Lizenz für Vektoren:
  - 7 913 Einträge mit Vektordienst. Die bekommen nach F2 = 1 den Vektor; das ist der Bestand für A4b.
  - 10 676 Einträge mit Vektordatei. Die gehen über A4.
  - Zusammen sind es 17 808 Einträge, denn manche haben Datei und Dienst.
- Mit WMS-Adresse, aber noch ohne Block: 5 170 mit Vektordienst und 3 171 mit Vektordatei. Sie bekommen nach F2 = 1
  zuerst die WMS-Probe. Den Vektor bekommen sie nur, wenn diese Probe endgültig scheitert (A4b PR 2).

**Adressen je Eintrag (`je_eintrag.csv`, nur Vektordienste mit Lizenz für Vektoren):**

| Vektordienste im Eintrag | Einträge |
|---|---|
| 1 | 13 133 |
| 2–5 | 1 149 |
| 6–20 | 38 |

Ein Eintrag mit mehreren Adressen braucht die Wahl nach F3 (Typ in der Adresse, genau einer).

**Größte Hosts (`hosts.csv`):** Gezählt sind die Einträge mit Vektordienst und Lizenz für Vektoren. Die Spalte „mit
WMS“ zählt Einträge, die auch eine WMS-Adresse haben; die Spalte „mit Block“ zählt die Einträge, die schon einen
Kartenbild-Block haben.

| Host | Einträge | mit WMS | mit Block |
|---|---|---|---|
| `geodienste.hamburg.de` | 3 139 | 34 | 10 |
| `inspire.govconnect.de` | 2 575 | 0 | 0 |
| `vector.sitg.ge.ch` | 817 | 804 | 0 |
| `gdi.berlin.de` | 463 | 0 | 0 |
| `inspire.brandenburg.de` | 372 | 238 | 69 |
| `www.geoportal.rlp.de` | 347 | 347 | 121 |
| `kommisdd.dresden.de` | 342 | 342 | 167 |
| `www.imis.bfs.de` | 303 | 0 | 0 |
| `geoserver.digitale-mrn.de` | 264 | 263 | 149 |
| `geo.ur.ch` | 257 | 257 | 0 |

Auf den Plätzen 11–30 stehen Hosts mit 92 bis 243 Einträgen. Darunter sind viele Geoportale brandenburgischer Gemeinden
mit je rund 100 Einträgen; fast alle haben auch eine WMS-Adresse.

**Folgen für den Plan:**

- **Last:** Zwei Hosts, `geodienste.hamburg.de` und `inspire.govconnect.de`, haben fast nie einen WMS. Auf sie
  entfallen rund 5 700 der 7 913 Einträge, die nach F2 = 1 den Vektordienst bekommen, also rund 70 %. Mit 1 800 Seiten je Host und Lauf (F4) dauert der erste Durchgang dort
  mehrere Läufe. Der Bericht zeigt den Rest je Host. Auf diese beiden Hosts hin wird das Budget nach dem ersten Lauf
  geprüft.
- **F2 = 1 hält viele Einträge zurück:** Bei Hosts wie `vector.sitg.ge.ch`, `geo.ur.ch` und `www.ogd.stadt-zuerich.ch`
  hat fast jeder Eintrag auch einen WMS, aber noch keinen Block. Diese Einträge gehen zuerst den Weg über das
  Kartenbild.
- **Formen der Adressen** (WFS oder OAPIF, Fassung, `request`, `typeName`, Ausgabeformat): offen, bis `dienste.csv` da
  ist. Davon hängt ab, wie viel die Typwahl nach F3 entscheidet und wie viele Adressen auf `GetCapabilities`
  zurückgeführt werden müssen.

## 10. Schnitt in Aufgaben

| | PR | Inhalt | Stufe | Modell, Effort | hängt ab von |
|---|---|---|---|---|---|
| **A12c** | PR 1: Kategorie und „Add“ | Nachtrag `adr/0039` §3 (F2 = 1); Leitfaden (Begriffe und Marken der Art §3.1, §7); Art in `format` des Blocks und als Code in `earthx:display` (§3.1); `vector` in `DISPLAY_GROUPS` mit Tests (unbekannter Name, `entry=full`, K5 nie, K4 bei `paid_offer`); Frontend: Beschreibung je Art statt fester WMS-Felder (§7), Gruppe „Vector data“ mit Beschreibung (F8), „Add“/„Remove“, „Show on map“, „Source“ in Gruppe und Themengruppe; Kachel „Vector data“ und Kacheln einzelner Vektoren in „Search and area“, Grenze 1 000; Browser-Checks (`data-catalogue.cjs`, `dataset-pages.cjs`) und Einheitstests; WMS bleibt unverändert sichtbar | B | Sonnet, high (Frontend-Komponenten, Refactoring; Projektplan 3.2); Review Opus, high wegen des Umbaus von `store.ts` | F1, F8 |
| | PR 2: Suche und Zuschnitt | Abschnitt „Vector data“ in „Search results“ mit Seiten, Leerzustand, Fehler und „Retry“; Ansicht „Temporary“; „Add to layers“ mit `restore.aoi`; Zuschnitt nach F7 (Kachelprotokoll für MVT mit `polyclip-ts`, `@mapbox/vector-tile`, `pbf` als direkte Abhängigkeiten); Browser-Check `vector-search.cjs` mit synthetischen Kacheln (Fläche über dem Rand der AOI, Linie, Punkt, Multi-Fläche, Kachel ganz innen und ganz außen, AOI mit Loch); Messung der Zeit je Randkachel | B | Opus, high (neuer Weg: Kacheln im Browser lesen und schneiden) | PR 1, F7 |
| **A4b** | PR 1: Probe und Import | `feature_capabilities.py` (WFS 2.0/1.1, OAPIF; Typwahl F3; Paging; Zahl; Format; CRS); Probe `vector-service` in `PROBES`; `fetch_pages` in `readers/vector_source.py`; Kern liest Ordner mit Seiten; Vollständigkeit (§4.3); Grenzen (F5); Budget an Seiten je Host (F4); Notizen §4.7; Fixtures synthetisch unter `tests/fixtures/display/` (Capabilities 2.0 mit und ohne Paging, 1.1, mehrere Typen, GetFeature fremder Host, GML-Seiten mit `<!DOCTYPE` und XXE, GeoJSON-Seiten, OAPIF mit und ohne `next`/`numberMatched`, `next` auf fremden Host, Seiten mit doppelten Kennungen, stilles Abschneiden); Probebefehl `display_trial --profile vector-service` und Prüfblock `a4b-probe` (höchstens 10 Dienste, je Host einer, schreibt nichts) | B | Opus, high (fremde Antworten, `gateway`, Seitenleser); Review Opus, high | F3–F5; am besten nach `a4b-bestand` |
| | PR 2: Nachprüfung und Rückfall (gebaut 18.12.2026, §10c; der Rückfall entfällt mit A23) | Fassung und Höchstdauer (F6) in `display_vector.py`; ~~Rückfall der Warteschlange auf das nächste Profil nach endgültiger WMS-Notiz (F2 = 1)~~; Zahlen im Lauf-Bericht (`anzeige.md`: Notizen, Seiten je Host, `truncated`, `paging_unstable`); Nachtrag `adr/0039` §10.2 | B | Sonnet, high (Umsetzung nach Plan) | PR 1, F2, F6 |

- **Reihenfolge (F9):** Die beiden Aufgaben berühren sich nicht (A4b: `discovery`, `readers`, `processing`, `jobs`;
  A12c: `frontend`, `catalog/display_search.py`). Sie können nebeneinander laufen.
  - **A12c zuerst**, weil die Vektordateien aus A4 schon Blöcke haben: Mit A12c PR 1 sind sie sofort in der eigenen
    Kategorie zu finden.
  - Die Dienste aus A4b erscheinen danach von selbst in derselben Kategorie (F1 = 1).
- **Größe [A]:**
  - A12c PR 1 rund 400–500 Zeilen (der Umbau von `store.ts` ist der größte Teil); liegt er über dem Richtwert, steht
    die Abweichung im PR.
  - A12c PR 2 rund 350 Zeilen; A4b PR 1 rund 400 Zeilen ohne Fixtures; A4b PR 2 rund 200 Zeilen.
- **Höchstens zwei PRs je Aufgabe:** eingehalten. PR 2 liegt jeweils auf einem zweiten `claude/`-Branch auf PR 1
  (`projektplan.md` §1.3).
- **Tests und Lint vor „fertig“:** `ruff check backend`, `pytest`, `lint-imports --config .importlinter`,
  `npm run lint`, `npx tsc -b --pretty false`, Browser-Checks.
- **Importregeln:** Keine Regel ändert sich [P, `.importlinter`]. Der Seitenleser liegt in `readers` (darf `gateway`),
  die Probe in `discovery`, der Lesebaustein in `discovery`, der Kern in `processing`.

## 10a. Stand A4b PR 1 (17.12.2026)

**Gebaut [P, Branch `claude/gracious-cori-e5fbll`]:**

- `discovery/feature_capabilities.py`: liest Capabilities von WFS 2.0 und 1.1 und die Collections von OAPIF, wählt den
  Typ nach F3, nimmt `GetFeature` nur auf dem Host der Ressource, Paging nur bei WFS 2.0 mit
  `ImplementsResultPaging`, Seitengröße `min(CountDefault, 5 000)` sonst 1 000, GeoJSON wo angeboten, sonst GML.
  Fassung nach F6 aus Typbeschreibung, Zahl und erster Seite ohne `timeStamp`.
- Probe `vector-service` in `PROBES` (`display_probe.py`): Capabilities, `RESULTTYPE=hits`, erste Seite mit 100
  Objekten; 3 Anfragen, bei OAPIF 2. Notizen aus §4.7 (`too_many`, `paging_missing`, `type_ambiguous` mit Zahl der
  Typen, `endpoint_offhost`, `wfs_version`, `crs_unknown`).
- Budget an Seiten je Host und Lauf (F4): `service_pages_per_host` in `display_rules.yaml` (1 800), geschätzt aus der
  Probe, bei unbekannter Zahl 50 Seiten. Der erste Auftrag eines Hosts passt immer. Was nicht passt, wartet ohne
  Notiz (`pages_held` im Lauf gezählt) und wird im selben Lauf nicht noch einmal geprobt.
- Seiten im Worker: `PageSession` in `readers/vector_source.py`, ein Gateway je Import, jede Seite auf einem eigenen
  Takt des Hosts. Der Kern (`processing/vector_import.py`) holt Zahl und Seiten, prüft Vollständigkeit und Grenzen (F5),
  fügt die Seiten mit `ogr2ogr` zu einem GeoPackage zusammen und läuft ab dort wie eine Datei aus A4.
- Probelauf: `discovery.vector_service_trial_probe` und `jobs.display_trial --profile vector-service` (unten).

**Auslegungen, wo der Plan nichts festlegt [A]:**

- **Seitengröße, Höchstzahl, Dienste ohne GeoJSON, viele Typen:** stehen im Plan (§4.3, F5, F3); keine neue Frage.
  Ohne GeoJSON liest der Import GML mit den Sperren aus §4.3.
- **Adresse des Auftrags:** In `source` steht die Adresse, über die der Import blättert (GetFeature mit Typ, Format und
  `COUNT`, bzw. `items?limit=1000`). Es braucht keine Migration. Die Spalte `format` des Blocks (WFS oder OAPIF) setzt
  A12c, nicht dieser PR.
- **Die Zahl im Import:** Das Kind fragt `RESULTTYPE=hits` noch einmal (eine Anfrage), statt sie aus der Probe
  mitzunehmen. Das kostet eine Anfrage mehr, aber es braucht keine Spalte, und die Zahl ist die zum Zeitpunkt des
  Imports.
- **Ohne `sortBy`:** Es gibt keinen Abruf von `DescribeFeatureType`. Die Seiten laufen ohne Sortierung, die Prüfung
  der Vollständigkeit hält Lücken und Doppelte auf (F14).
- **Zusammenfügen:** `ogr2ogr` hängt die Seiten an ein GeoPackage an (`-append -addfields`), nicht an `data.fgb`.
  FlatGeobuf kennt keine Spalten, die erst auf einer späteren Seite auftauchen; die weiteren Schritte aus A4 bleiben
  gleich.
- **Nachprüfung fälliger Dienst-Blöcke:** Ein fälliger Block mit Profil `vector-service` wird schon in PR 1 mit der
  Probe des Dienstes geprüft und nicht mit `HEAD`. Sonst würde ein `HEAD` an eine GetFeature-Adresse gehen.
  Höchstdauer (180 Tage) und Bericht bleiben bei PR 2.
- **Profil der Prüfung:** Ein neuer Dienst-Block bekommt sofort eine Prüfung `import_pending` mit dem Profil
  `vector-service`. Sonst nähme ein Block ohne Prüfung sein Profil aus der Art (`vector` → `vector-file`).
- **Anfragen je Eintrag in der Warteschlange:** Es bleibt bei `REQUESTS_PER_ENTRY` = 8 für alle Profile. Die Probe
  eines Dienstes kostet 3; das Budget rechnet damit vorsichtig.
- **Hosts auf einer gemeinsamen Adresse:** Ihre Dienst-Aufträge warten (`address_shared` im Lauf gezählt). Der Worker
  hält heute nur den Takt je Host, fest 1 s (QS-1 F7, Folgeaufgabe), und Grenzen je Adresse werden nie umgangen (F13).
  Aus demselben Grund warten die Dienst-Aufträge von Hosts, deren Zeile in `hosts.yaml` mehr als 1 s verlangt
  (`host_interval`).
- **Stilles Abschneiden:** `truncated` gilt, wenn die Zahl fehlt und die Seiten auf einer vollen Seite enden, ohne
  dass eine weitere angefragt wurde (OAPIF ohne `next`). Eine volle Seite und danach eine leere zeigen, dass der Dienst
  blättert; das ist vollständig. Ein Server, der ohne Zahl bei einer kleineren Grenze als der Seitengröße abschneidet,
  bleibt unerkannt (§12).
- **Erste Seite in der Probe:** Ist sie keine Sammlung von Features (Ausnahme des Dienstes mit `200`, HTML statt
  JSON), gibt es die Notiz `format_error` mit `head:…` und keinen Auftrag. Ein `f=json` bzw. `f=geojson` der Adresse
  bleibt erhalten.
- **Abgelehnte Zahl im Import:** Ein `4xx` oder eine zu große Antwort auf `RESULTTYPE=hits` heißt „keine Zahl“, wie
  in der Probe. `5xx`, `429`, robots und Verbindungsfehler beenden den Import mit ihrem Code; ein `5xx` wird wie bei
  Dateien später neu versucht.
- **Das Seitenbudget ist eine Schätzung** aus der Probe (§4.5): Ein Dienst, der weniger je Seite liefert als
  angefragt, braucht mehr Seiten, als das Budget annimmt. Obergrenze je Import bleiben die 500 Seiten aus F5.
- **Pfade in den Logs:** Der Schritt loggt im Harvest Pfade (`EARTHX_GATEWAY_LOG_PATHS: on`, Entscheidung für alle
  Proben). Bei OAPIF steht dort die Kennung der Collection. Typnamen eines WFS stehen in der Query und werden nie
  geloggt. Der Worker und der Probelauf loggen keine Pfade.

**Probelauf `a4b-probe` (liest Quellen über `gateway`, schreibt nicht in Postgres oder den Objektspeicher):**

Die Probe wählt höchstens 20 Dienste aus veröffentlichten Einträgen, deren Lizenz Vektoren erlaubt (nie K5), je Host
einen. Sie probt sie wie der Schritt und gibt höchstens 10 Entwürfe mit höchstens 100 Seiten weiter, die kleinsten
zuerst. Die Entwürfe mit Adressen bleiben im Container (`/tmp`, nur für den Benutzer lesbar). Das Kind blättert jeden
Dienst durch, im Takt seines Hosts, und baut PMTiles in einem temporären Ordner, der danach gelöscht wird. Datenbank
nur lesend, kein Upload. Die Ausgabe nennt Hosts, Codes und Zahlen, keine Adresse, keinen Typ, keine Kennung.

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 564 -Name a4b-probe`

<!-- local-check:a4b-probe -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('dienste.txt', 'dienste.json', 'dienste-probe.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Dienst-Probelauf: erst die Probe wie im Schritt, dann hoechstens 10 Dienste durch das Kind; die Ausgabe folgt Zeile fuer Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'dienste.txt'
$steps = 'python -m earthx.discovery.vector_service_trial_probe --max-services 10 --max-probes 20 --max-pages 100 --drafts /tmp/service-drafts.json --json /run/dienste-probe.json && python -m earthx.jobs.display_trial --profile vector-service --drafts /tmp/service-drafts.json --json /run/dienste.json'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Dienst-Probelauf endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'dienste.txt fehlt oder ist leer' }
foreach ($name in @('dienste-probe.json', 'dienste.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartung [A]:**

- Kopfzeile mit der Zahl der gewählten Dienste und der wegen Lizenz ausgelassenen; danach je Probe eine Zeile mit Host,
  Art (`wfs`, `oapif`) und `Entwurf, <n> Seiten` oder Notiz.
- Unter den Notizen erwartet: `type_ambiguous` (viele Dienste ohne Typ in der Adresse, nach §9a häufig), `robots`,
  `capabilities_http`, `http_403`, `wfs_version` (WFS 1.0.0), einzelne `paging_missing` und `too_many`.
- Zwischen 3 und 10 Entwürfe. Je Dienst dann eine Zeile des Kinds: `passed` mit Objekten, Geometrie, MB der Seiten und
  der Kacheln, oder ein Code (`paging_unstable`, `truncated`, `format_error` mit `head:…`, `http_<status>`,
  `crawl_delay`). Ein `format_error` mit `head:xml` bei GML-Seiten wäre der in §4.3 offene Punkt (liest GDAL
  gespeicherte GetFeature-Seiten?).
- Dauer: Das Kind holt je Dienst höchstens 100 Seiten (`max_pages` im Auftrag des Probelaufs; ein Dienst mit mehr
  Seiten, als die Probe schätzte, endet als `too_many`). Das sind höchstens rund 10 × (100 Seiten zu 1 s + Werkzeuge),
  also unter 30 min; meist deutlich weniger, weil die kleinsten Dienste zuerst laufen.
- Bitte `dienste.txt`, `dienste-probe.json` und `dienste.json` anhängen.

**Für PR 2 bleibt (nach §13c):**

- Höchstdauer `service_max_age_days` (180) und Rückfall der Warteschlange (F2).
- Hosts auf einer geteilten Adresse: höchstens ein Dienst-Auftrag je Adresse und Lauf statt Zurückhalten (F13).
- Zahlen im Lauf-Bericht (`anzeige.md`):
  - Notizen;
  - `pages_held`, `address_shared`, `host_interval`;
  - je Host die Imports, die an der Prüfung der Vollständigkeit scheitern (`paging_unstable`, `truncated`; F14);
  - je Host `features_dropped` (F16).
- Objekte ohne Geometrie beim Wandeln verwerfen und als `features_dropped` zählen; der Import läuft weiter. Bleibt
  kein Objekt, gilt wie bisher `empty` (F16).
- Nachtrag `adr/0039` §8.5 und §10.2.

Zwei Blöcke je Eintrag (F12) sind eine eigene Aufgabe mit Migration (A23), nicht Teil von PR 2. PR 2 kommt nach A23.

## 10b. Probelauf `a4b-probe` (Otto, 17.12.2026): Auswertung

**Harvest 17.12.2026 (nachgetragen, 18.12.2026):** 95 WFS-Proben endeten als `type_ambiguous`; `blocks_made vector-service`
4. Weitere Notizen der Dienst-Proben: `host_resting` 51, `address_busy` 36, `capabilities_http` 5, `too_many` 3,
   `paging_missing` 3, `capabilities_invalid` 2, `redirect_offhost` 1. `type_ambiguous` ist damit mit Abstand der häufigste
   Grund ohne Block; die Folgeaufgabe A24 (F15) zählt erst die Typen je Dienst und baut nichts.

**Ergebnis:** 20 Proben, 4 Entwürfe, alle mit 1 Seite; 195 s. Die Kette läuft: `gateway` → GDAL → Prüfung.

| Host | Ergebnis im Kind | Befund |
|---|---|---|
| `ows.geo.tg.ch` | `passed`, 34 Punkte, `peak_mb 0.0` | Messung, siehe 3 |
| `www.geoportal-wandlitz.de` | `passed`, 1 Fläche, `peak_mb 0.0` | Messung, siehe 3 |
| `geodienste.hamburg.de` | `tool_failed` nach 6,2 s, `detail` leer | siehe 1 |
| `vector.sitg.ge.ch` | `check_empty`, 16 Linien, `tiles_mb 0.0`, `peak_mb 80.5` | siehe 2 |

Notizen der Probe: `type_ambiguous` 12, `wfs_version` 2, `redirect_offhost` 1, `host_resting` 1.

**1. Hamburg, `tool_failed` ohne `detail`.** Überholt durch `a4b-probe-2` (unten, 2): Hamburg scheitert beim
Wandeln, nicht an tippecanoe.

- Aus `dienste.txt` nicht ableitbar: Das Kind loggte nichts, und die Klasse eines Fehlers kam nur aus der Meldung des
  Werkzeugs, die nie gespeichert wird.
- Jetzt nennt `detail` bei einem Werkzeug, das mit einem Exit-Code ungleich 0 endet, `step:` (`formats`, `info`,
  `merge`, `convert`, `query`, `tiles`), `tool:` (Name des Programms), `exit:` (Exit-Code, negativ bei einem Signal) und
  `gdal:` (Nummer des ersten GDAL-Fehlers, falls einer da ist). Ist die Ausgabe einer Abfrage oder der Kopf der PMTiles
  nicht lesbar, steht nur `step:query` bzw. `step:header` da. `memory_limit`, `time_limit` und `tool_missing` bleiben
  ohne `step`.
- Das Kind loggt dazu eine Zeile `display child failed` mit den Feldern `code`, `step`, `tool`, `exit`, `gdal`. Keine
  Meldung, keine Adresse, keine Kennung, auch nicht die des Eintrags; feldweise getestet.
- **Wahrscheinliche Ursache, nachgestellt mit synthetischen Seiten:** Bögen. Ein `gml:Curve` mit `gml:Arc`, auch in
  einer `gml:MultiCurve` oder als einzelner Bogen zwischen Linien, kam als Kurve ins FlatGeobuf. tippecanoe bricht
  daran ab („unsupported geometry type 11“), und das ergibt genau `tool_failed` ohne mehr.
- Belegt ist das für Hamburg nicht. Der nächste Lauf zeigt es: `passed`, oder ein Code mit `step`/`tool`/`exit`.
- **Fix in PR 1:** `ogr2ogr -nlt CONVERT_TO_LINEAR` beim Schreiben des FlatGeobuf, für Dienste und für Dateien aus A4.
  Getestet mit echtem GDAL und tippecanoe an einer Seite in EPSG:2056 mit Bogen.

**2. Genf, `check_empty`.** Überholt durch `a4b-probe-2` (unten, 1): 25 Kacheln; die Prüfung wählte die falschen.

- **Der Verdacht EPSG:2056/Achsenfolge bestätigt sich nicht.** Die Versuche liefen mit Wegwerf-Skripten in der
  Sitzung (GDAL 3.8, tippecanoe 2.49), nicht als Tests im Repo; als Tests liegen nur Bogen und Linien ohne Länge vor.
  Synthetische WFS-2.0-Seiten mit 16 Linien in EPSG:2056
  kommen in allen drei Schreibweisen von `srsName` richtig über Genf an und bestehen die Prüfung:
  `urn:ogc:def:crs:EPSG::2056`, `http://www.opengis.net/def/crs/EPSG/0/2056` und `EPSG:2056`.
- Ebenso bestehen Linien
  - ohne `srsName` an der Geometrie, nur mit `boundedBy`;
  - mit einem Streupunkt weit draußen;
  - mit zwei Geometriefeldern;
  - verstreut als Ring ohne Teil in Mitte oder Ecken.
- **Reproduziert wird `check_empty` mit Kacheln von 0,6 KB nur von Linien ohne Länge** (alle Punkte gleich).
  tippecanoe verwirft sie und schreibt keine Kachel. Das passt zu 16 gelesenen Linien und `tiles_mb 0.0`.
- **Kein Fix:** Eine Linie ohne Länge hat nichts zu zeigen, `check_empty` ist dafür richtig. Belegt ist die Ursache für
  Genf nicht.
- Das Ergebnis nennt jetzt `tiles`, die Zahl der Kacheln aus dem Kopf der PMTiles (tippecanoe füllt sie; der Test
  der Linien ohne Länge zeigt `0`). Ist sie im nächsten Lauf `0`, hat tippecanoe nichts geschrieben. Ist sie größer,
  liegt der Fehler bei der Wahl der Prüfkacheln; das wäre ein neuer Befund für PR 1.
- **Nebenbefund, nicht gebaut:** Ein Server, der Länge/Breite unter `urn:ogc:def:crs:EPSG::4326` schreibt (falsche
  Achsenfolge), landet am falschen Ort und besteht die Prüfung. Die Prüfung sieht das nicht.
  - LV95-Werte als EPSG:4326 ausgezeichnet enden als `crs_unknown`.
  - Ein Abgleich mit der Ausdehnung des Eintrags wäre eine Folgeaufgabe (§12).

**3. `peak_mb`.**

- Gemessen wird der anonyme Speicher des Werkzeugs, wie für die Grenze. Er wurde zum ersten Mal nach 200 ms gelesen;
  ein kürzeres Werkzeug wurde nie gesehen, daher `0.0` bei TG und Wandlitz.
- Bei Genf lief ein Werkzeug länger, daher `80.5`.
- Jetzt kommt die erste Messung nach 5 ms, der Abstand verdoppelt sich bis 200 ms. Synthetisch mit 16 Linien: rund
  40 MB statt `0.0`.
- `ru_maxrss` des Kernels ist verworfen: Es zählt die geladenen Bibliotheken mit (rund 165 MB für 16 Linien) und misst
  damit etwas anderes als die Grenze.
- Ausgabe des Probelaufs: `source_kb` und `tiles_kb` mit einer Nachkommastelle statt MB, dazu `tiles`.

**4. `type_ambiguous` 12 von 20 (`no_title_match`): Vorschlag, nichts gebaut.**

- **Zahlen:**
  - 10 der 12 Dienste haben höchstens 10 Typen, 2 mehr als 50 (`wfs.geo.sh.ch`, `umweltgeodienste.schleswig-holstein.de`).
  - 8 der 12 Hosts sind kommunale bzw. brandenburgische Geoportale: sechs `www.geoportal-<ort>.de`, dazu
    `inspire.brandenburg.de` und `inspire.govconnect.de`.
  - Die übrigen 2 mit höchstens 10 Typen: `geoportal.saarland.de`, `mdi-sh.org`.
- **A23 (F15 = 1, Otto 17.12.2026):** A23 ist die Aufgabe „zwei Blöcke je Eintrag“ aus F12, vergeben und noch nicht
  gestartet. Sie ändert an `type_ambiguous` nichts: Auch dann gibt es je Eintrag höchstens einen Vektor-Block.
- **Folgeaufgabe A24 „Typwahl bei mehreren Typen“ (Otto 17.12.2026): erst zählen, nichts bauen.** Über alle Einträge
  mit WFS/OAPIF zählen,
  - wie viele Typen sie haben;
  - wie oft der Titel keinen Typ trifft;
  - welche Präfixe die Typnamen haben (nur gezählte Präfixe, keine Namen);
  - ob sie einem bekannten Schema folgen.
- Vermutung, ungeprüft: Die acht Geoportale sind Dienste nach XPlanung (`BP_…`, `FP_…`).
- Optionen nach der Zählung von A24, noch nicht entschieden:
  1. Regel je bekanntem Schema, etwa der Typ des Plans als Geltungsbereich **(Empfehlung, falls die Zählung ein
     Schema mit der Mehrheit zeigt)**
  2. ein Block je Typ (braucht mehrere Vektor-Blöcke je Eintrag, mehr als F12)
  3. bleibt Notiz

**5. Mehrere Seiten.**

- **Durch Tests gedeckt, mit Attrappen:**
  - Blättern mit `STARTINDEX` bis zur Zahl;
  - ohne Zahl bis zur kurzen oder leeren Seite;
  - eine volle und dann eine leere Seite;
  - ohne Paging eine Anfrage;
  - OAPIF über `next` mit `numberMatched` von der ersten Seite;
  - die Grenzen an Objekten, Seiten, Bytes und Zeit;
  - Doppelte als `paging_unstable`, stilles Abschneiden als `truncated`;
  - `max_pages` des Probelaufs (`test_vector_import_service.py`).
- Jede Seite auf einem eigenen Takt des Hosts, `Accept`, robots nur bei der ersten Seite, `next` auf einen fremden Host
  (`test_vector_source.py`). Drei Seiten über das echte Kind (`test_display_trial.py`).
- **Mit echtem ogr2ogr und tippecanoe:** drei GeoJSON-Seiten, neu drei GML-Seiten mit wechselnden Feldern. Diese Tests
  lassen sich mit GDAL und tippecanoe ausführen (hier lokal mit GDAL 3.8 ausgeführt), in der CI ohne die Werkzeuge
  werden sie übersprungen.
- **Was nur ein echter Lauf mit mehreren Seiten zeigt:**
  - ob reale Server bei `STARTINDEX` ohne `sortBy` stabil liefern (F14: Zahl der `paging_unstable` je Host);
  - ob `numberMatched` mit der Summe der Seiten übereinstimmt;
  - ob `next`-Links echter OAPIF-Server (relativ, mit `f=`) durchlaufen;
  - ob der Takt hält: rund 1 s je Seite, Dauer etwa Seiten mal 1 s;
  - ob GDAL echte GML-Seiten mit wechselnden Schemata und Feldtypen zusammenfügt;
  - Zeit und Speicher beim Zusammenfügen vieler Seiten (ein `ogr2ogr` je Seite).
- Das Seitenbudget je Host (`pages_held`) zeigt erst der Harvest, nicht der Probelauf.

**Probelauf `a4b-probe-2` (liest Quellen über `gateway`, schreibt nicht in Postgres oder den Objektspeicher):**

Zwei Durchgänge in einem Container:

- **A** wiederholt `a4b-probe` mit denselben Zahlen und derselben Auswahl, um die Fixes an denselben Diensten zu sehen.
- **B** probt höchstens 40 Dienste in anderer Reihenfolge (Seed `a4b-seiten`; Überschneidungen mit A sind möglich)
  und gibt nur Entwürfe mit 2 bis 100 Seiten an das Kind.

Sonst wie `a4b-probe`: höchstens 10 Dienste je Durchgang, je Host einer, Entwürfe nur im Container, Datenbank nur
lesend, kein Upload. Die Ausgabe nennt keine Adresse, keinen Typ und keine Kennung.

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 564 -Name a4b-probe-2`

<!-- local-check:a4b-probe-2 -->
```powershell
$ErrorActionPreference = 'Continue'
$files = @('dienste.txt', 'dienste.json', 'dienste-probe.json', 'seiten.json', 'seiten-probe.json', 'dauer.txt')
foreach ($name in $files) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Dienst-Probelauf 2: A wiederholt a4b-probe, B blaettert Dienste mit 2 bis 100 Seiten; die Ausgabe folgt Zeile fuer Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'dienste.txt'
$a = 'echo == A: a4b-probe noch einmal && python -m earthx.discovery.vector_service_trial_probe --max-services 10 --max-probes 20 --max-pages 100 --drafts /tmp/service-drafts.json --json /run/dienste-probe.json && python -m earthx.jobs.display_trial --profile vector-service --drafts /tmp/service-drafts.json --json /run/dienste.json'
$b = 'echo == B: Dienste mit 2 bis 100 Seiten && python -m earthx.discovery.vector_service_trial_probe --max-services 10 --max-probes 40 --min-pages 2 --max-pages 100 --seed a4b-seiten --drafts /tmp/service-drafts-pages.json --json /run/seiten-probe.json && python -m earthx.jobs.display_trial --profile vector-service --drafts /tmp/service-drafts-pages.json --json /run/seiten.json'
$steps = $a + '; a=$?; ' + $b + '; b=$?; exit $((a | b))'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Durchgang A oder B endete mit einem Fehler (Exit-Code $code)" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'dienste.txt fehlt oder ist leer' }
foreach ($name in @('dienste-probe.json', 'dienste.json', 'seiten-probe.json', 'seiten.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartung [A]:**

- **A:** dieselben 20 Proben und 4 Entwürfe wie am 17.12., sofern sich der Bestand nicht geändert hat.
  - Hamburg `passed`, wenn Bögen die Ursache waren. Sonst ein Code mit `detail step:… tool:… exit:…` (und `gdal:…`)
    und eine Logzeile `display child failed` mit denselben Feldern.
  - Genf wieder `check_empty`, mit `tiles 0`, wenn es Linien ohne Länge sind.
  - TG und Wandlitz `passed` mit `peak_mb` größer 0 (grob 10 bis 60) und Größen in KB.
- **B:** bis zu 10 Entwürfe mit 2 bis 100 Seiten. Gibt es unter 40 Proben weniger, nennt die Ausgabe, wie viele
  unter 2 Seiten nur geprobt wurden.
  - Ein Dienst ohne Zahl (`numberMatched` fehlt oder `unknown`) gilt in der Probe als 50 Seiten. Er liegt damit in der
    Spanne und läuft nach den Diensten mit Zahl, kann aber tatsächlich nur eine Seite haben. Für ihn gilt die nächste
    Zeile nicht.
  - Je Dienst mit Zahl `passed` mit Objekten etwa Seiten mal Seitengröße, `seconds` mindestens die Zahl der Seiten.
  - Oder ein Code: `paging_unstable` oder `truncated` (für F14 je Host zählen), `too_many` (mehr Seiten als geschätzt),
    `http_429`/`http_503`, `crawl_delay`.
- **Dauer:** A wie am 17.12. (rund 3 min). B höchstens 10 × 100 Seiten zu 1 s plus Werkzeuge, also unter 30 min.
- Bitte `dienste.txt` und die vier JSON-Dateien anhängen.

### Auswertung `a4b-probe-2` (Otto, 17.12.2026, 222 s)

**A:** dieselben 20 Proben. 3 Entwürfe; Wandlitz endete diesmal in der Probe als `gateway`.

| Host | Ergebnis | Befund |
|---|---|---|
| `geodienste.hamburg.de` | `tool_failed`, `step:convert tool:ogr2ogr exit:1 gdal:1` | siehe 2 |
| `vector.sitg.ge.ch` | `check_empty`, 16 Linien, `tiles 25`, `tiles_kb 26.5` | siehe 1 |
| `ows.geo.tg.ch` | `passed`, 34 Punkte, `peak_mb 81.8`, `tiles 117` | Messung greift |

**B:** 40 Proben, 1 Entwurf mit 2 Seiten: `map.stadtluzern.ch`, `passed`, 1 811 Punkte, 628,5 KB in 11,5 s. Notizen:
`type_ambiguous` 22, `address_busy` 4, `host_resting` 3, `capabilities_invalid` 2, `redirect_offhost` 2,
`wfs_version` 2, `paging_missing` 1, `type_missing` 1; 3 ohne Lizenz für Vektoren ausgelassen; 2 Entwürfe unter 2
Seiten nur geprobt.

**1. Genf: Die Prüfung kann gültige Daten verwerfen. Behoben in PR 1; nachgestellt, am Dienst nicht bestätigt.**

- Die Annahme „Linien ohne Länge, 0 Kacheln“ (oben) trifft nicht zu: Es gab 25 Kacheln.
- **Was `check_empty` prüft:** Der Import wählt die Zoomstufe, auf der die Ausdehnung mindestens 2 Kacheln breit ist
  (`check_tiles`, nur nach der Breite). Gelesen werden drei Kacheln: an der Mitte, an der SW- und an der NO-Ecke der
  Ausdehnung. Liegen in ihnen keine Objekte der Ebene, ist das Ergebnis `empty`.
- **Warum es bei vorhandenen Kacheln anschlagen kann:** Liegen die Objekte an anderen Stellen der Ausdehnung, etwa in zwei
  Gruppen im NW und im SO, sind Mitte und beide Ecken leer. tippecanoe schreibt keine leere Kachel; die Datei hat
  Kacheln, nur nicht dort.
- Nachgestellt mit 16 synthetischen Linien in zwei Gruppen: `check_empty`, obwohl das Archiv Kacheln hatte. Ob Mitte
  und Ecken beim Genfer Dienst leer waren, ist nicht belegt; ein neuer Probelauf ist nicht vorgesehen, der Harvest mit
  PR 2 zeigt es.
- **Fix:** Haben die drei Kacheln keine Objekte, liest die Prüfung bis zu drei Kacheln derselben Zoomstufe, die das
  Archiv in der Kachelabdeckung der Ausdehnung hat (sie reicht bis zu einer Kachel über den Rand), von der Mitte aus,
  höchstens 4 096 nachgeschlagene Stellen. Sie gehen wie
  bisher als `readback` mit Hash an die Nachprüfung nach dem Upload.
- Nur die Prüfung im Import (`processing/vector_import.py`) ändert sich. `check_tiles` für Kartendienste bleibt
  unverändert, dort kennt die Prüfung die Kacheln nicht im Voraus.
- Ein Archiv ohne Kachel (Linien ohne Länge) bleibt `empty`; eine gefundene Kachel, die sich nicht lesen lässt, ist
  `invalid_tile`. Tests ohne Werkzeuge mit synthetischen Archiven (`test_vector_import_check.py`, laufen in der CI) und
  mit echtem GDAL und tippecanoe (zwei Gruppen von Linien bestehen).

**2. Hamburg: Die Bogen-Annahme ist nicht belegt. Klasse in `detail`, kein Umbau.**

- `gdal:1` ist CPLE_AppDefined, die Klasse fast jedes Fehlers eines Treibers. Allein sagt sie nichts.
- Neu: `cause:` aus Wörtern der ersten GDAL-Fehlerzeile, nur als fester Name:
  - `null-geometry`, `geometry-type`, `encoding`, `field`;
  - Warnungen zählen nicht, der Text der Meldung wird nie gespeichert;
  - in `detail` und als Feld der Logzeile `display child failed`.
- **Eine mögliche Ursache, nachgestellt:** Objekte ohne Geometrie. Dass `step`, `tool`, `exit` und `gdal` übereinstimmen,
  belegt sie nicht (`gdal:1` ist zu allgemein); `cause:` zeigt sie beim nächsten Import des Dienstes. Der FlatGeobuf-Treiber nimmt sie mit räumlichem
  Index nicht an („NULL geometry not supported …“). Das ergibt genau `step:convert tool:ogr2ogr exit:1 gdal:1`, jetzt
  mit `cause:null-geometry`.
- Gemischte Geometrietypen (Punkte und Linien) ergeben dagegen `geometry_mixed`, nicht `tool_failed`.
- **Offen bis A4b PR 2:** Ein Dienst mit Objekten ohne Geometrie scheitert beim Wandeln. Otto hat F16 mit 1
  entschieden (§13c): verwerfen und als `features_dropped` zählen, in A4b PR 2.

**3. Wandlitz `gateway`:** beim Anbieter, kein Fix.

**4. Seiten:** Real geprüft ist nur ein Dienst mit 2 Seiten (Luzern, vollständig). Mehr als 2 Seiten prüft erst der
Harvest mit A4b PR 2 real. Lücken und Doppelte fängt dort die Prüfung der Vollständigkeit ab (`paging_unstable`,
`truncated`), und der Bericht zählt sie je Host (F14). Kein dritter Probelauf.

**5. `type_ambiguous` 22 von 40 in B:** bestätigt A24, nichts weiter.


## 10c. Stand A4b PR 2 (18.12.2026)

**Gebaut** (Branch `claude/compassionate-goldberg-09rvoa`, Draft-PR [#578](https://github.com/oscipal/earthX/pull/578); keine Migration, `059` bleibt frei):

- **F6, Höchstdauer (`display_vector.py`, `service_max_age_days: 180` in `display_rules.yaml`):**
  - Die Fassung eines Dienstes (Beschreibung, Zahl, erste Seite) sieht eine Änderung mitten in den Daten nicht. Ein
    bestandener Dienst-Import, der vor mehr als 180 Tagen **angefragt** wurde (`requested_at`; eine Bestätigung rückt
    ihn nicht), wird neu angefragt. Voraussetzung: Der Block steht schon auf den Dateien dieses Imports.
  - Der neue Import trägt die Version `<Fassung>r<n>` (`renewed_version`). Der Worker löscht vor dem Hochladen die Dateien
    einer Version; derselbe Name würde die Dateien unter dem sichtbaren Block überschreiben. Der Block behält seine alten
    Dateien, bis der neue Import bestanden ist und der Schritt ihn übernimmt (wie bei einer neuen Version). Die alten
    Dateien laufen über die Frist des Speichers aus.
  - Der Schritt vergleicht die Fassung des Anbieters mit den ersten 16 Zeichen der Version (`service_fassung`); das
    `r<n>` ändert die Fassung nicht. Das Seitenbudget gilt für eine Erneuerung wie für einen neuen Import. Der Lauf
    zählt sie als `renewed`.
- **F13, Option 3 (`PageBudget`):** Hosts auf einer geteilten Adresse bekommen höchstens **einen** Dienst-Auftrag je Adresse
  und Lauf (`address_shared` zählt die anderen); der Rest folgt im nächsten Lauf. Ein Host allein auf seiner Adresse
  ist nur durch das Seitenbudget begrenzt. Hosts mit längerem Abstand in `hosts.yaml` bleiben zurückgehalten
  (`host_interval`, bis QS-2). Der Worker hat einen Import-Faden, die Aufträge laufen also nacheinander. Offene
  Aufträge früherer Läufe sieht die Prüfung weiter nicht (Grenze aus PR 1).
- **F16, Objekte ohne Geometrie (`processing/vector_import.py`):**
  - Nur für Dienste (wie in F16 gefragt). Scheitert `ogr2ogr` bei einem Dienst mit `cause:null-geometry`, wiederholt der
    Import das Wandeln einmal mit `-skipfailures`; die Objekte, die der Treiber nicht annimmt (null oder leere
    Geometrie), fallen weg. Ein SQL-Filter auf `OGR_GEOMETRY` fängt leere Geometrien nicht, deshalb nicht er. Andere
    Ursachen werden nicht wiederholt; eine Datei endet wie bisher beim Wandeln (`tool_failed`, `cause:null-geometry`).
  - Verworfene Objekte zählt `dropped:<n>` (Quellebene minus geschriebene). Bleibt kein Objekt, endet der Import als
    `no_features` (mit `dropped`); hat die Ebene gar kein Geometriefeld (GML ohne Geometrie), bleibt es `no_geometry`.
    **Auslegung:** Das „`empty` wie bisher“ aus F16 heißt hier diese beiden Codes; `empty` ist die Prüfung der Kacheln
    und gilt nur für Daten mit Geometrie, die keine Kachel füllen. Die Zahl heißt `dropped` (Wort in `detail`), im
    Bericht „verworfen“; `features_dropped` ist der Name der Antwort.
- **F14, Zahlen aus dem Import:**
  - Der Seitenleser zählt `pages`, `read` (gelesene Objekte) und `matched` (die Zahl des Dienstes) und bei einer
    Doppelten `dup`. Er liest nach der ersten Seite mit Doppelten nicht weiter; `dup` ist dann mindestens die Zahl auf
    dieser Seite.
  - Sie stehen als Wörter `pages:<n>` usw. in `detail` der Zeile (`earthx_display_import.detail`, höchstens 16 Einträge),
    bei bestandenen wie bei gescheiterten (`paging_unstable`, `truncated`) Importen, und als Felder der Logzeile des
    Kindes. **Keine Adresse, keine Kennung, kein Hash** in Zeilen oder Logs; die Tests prüfen die Felder einzeln.
  - Der Bericht des Laufs (`anzeige.md`, Fenster, Log) hat zwei neue Abschnitte: die Aufträge des Laufs (`requested`,
    `confirmed`, `renewed`, `kept`, `taken`, `pages_held`, `address_shared`, `host_interval`, `store_full`) und je Host
    die Importe nach Zustand (`done`, `queued`, `failed:paging_unstable`, `failed:truncated` …) mit den Summen
    Seiten, gelesen, **Lücke** (Zahl des Dienstes minus gelesen), Doppelte und verworfene Objekte. Die Zahlen aus `detail`
    kommen nicht mehr als „Einzelheiten der Notizen“ vor.
  - Gezählt wird der Stand der Zeilen am Ende des Laufs: Ein neuer Auftrag setzt `detail` zurück. Ein Lauf zeigt also
    die Importe, wie sie jetzt stehen, nicht die Summe aller Läufe.
- **Rückfall der Warteschlange (F2 = 1): entfällt.** Mit A23/F12 = 2 hat ein Eintrag neben dem WMS-Block einen Vektor-Block;
  die Warteschlange plant den Vektor-Dienst für jeden Eintrag ohne Vektor-Block, auch mit WMS-Block. Ein Rückfall nach
  endgültiger WMS-Notiz ist nicht mehr nötig (`a23-block-je-art.md` §2).

**Frage F17 — Zahlen der Importe: in `detail` oder in eigenen Spalten?**

Gebaut ist die Lösung ohne Migration: Die Zahlen stehen als Wörter in `detail` (Muster `^(pages|read|matched|dup|dropped):[0-9]{1,12}$`,
nur diese Namen nimmt `finish_done` an). Der Bericht liest sie von dort.
1. Bleibt bei `detail`, keine Migration **(Empfehlung)**: reicht für den Bericht; die Zahlen gehören zu einem Import, nicht zu
   einer Reihe.
2. Eigene Spalten (`pages`, `features_read`, `features_matched`, `duplicates`, `features_dropped`) mit Migration `059`
   (die Nummer vor dem Merge neu prüfen): nur sinnvoll, wenn die Zahlen später abgefragt oder über mehrere Läufe
   summiert werden sollen.
3. Eine Reihe je Lauf (Zeitreihe je Host): eigene Aufgabe.

**Frage F18 — Erneuerung eines Dienst-Imports (F6): Was gilt, wenn sie nicht gelingt?**

Gebaut: Die Erneuerung läuft unter eigener Version `<Fassung>r<n>`; der Block behält die alten Dateien. Ein Fehler des
Laufs (`time_limit`, `http_503` …) wird unter derselben Version nach `retry_days` wiederholt. Eine Erneuerung hält das
Seitenbudget zurück, der Block wird dann weiter bestätigt. Offen:
- Die einzige Zeile des Eintrags wird auf die neue Version gesetzt; ab dann verlängert niemand die alten Dateien. Dauert
  die Erneuerung länger als ihre restliche Frist (rund 10 Tage nach der letzten Bestätigung: Warteschlange, `store_full`),
  räumt der Speicher sie ab, und der Block steht ohne Dateien, bis die Nachprüfung ihn verbirgt.
- Scheitert die Erneuerung endgültig (`paging_unstable`, Prüfung nicht bestanden), bekommt der Block bei jedem Lauf das
  Ergebnis `failed` und wird nach der Nachprüfung verborgen; neu angefragt wird erst bei neuer Fassung.
1. So lassen: Ein Dienst, der sich nicht mehr vollständig lesen lässt, verschwindet **(Empfehlung)**; die Last einer zweiten
   Zeile je Eintrag entfällt.
2. Erneuern erst, wenn der Import 20 bis 25 Tage vor dem Ablauf seiner Dateien steht und der Speicher Platz hat; sonst
   weiter bestätigen.
3. Zweite Zeile je Eintrag für die Erneuerung (Migration).

**F19 — Objekte ohne Geometrie auch bei Dateien verwerfen?** F16 betraf Dienste; der Code verwirft nur dort. Eine Datei
mit solchen Objekten scheitert weiter beim Wandeln.
1. Nur Dienste, bis eine Zählung Dateien mit `cause:null-geometry` zeigt **(Empfehlung)**
2. Auch Dateien (eine Zeile im Code)

**Probeblock `a4b-seiten` (Otto, nach dem Merge, schreibt nichts):**

Er probt wie `a4b-probe-2` B, aber mit **mindestens 3 Seiten** (bisher ist nur ein Dienst mit 2 Seiten real gelesen) und
einem anderen Seed (`a4b-pr2`), also anderen Diensten. Das Kind zeigt je Dienst die Zahlen `pages`, `read`, `matched`,
`dup` und `dropped`. Datenbank nur lesend, kein Upload; die Entwürfe mit Adressen bleiben im Container. Die Ausgabe
nennt Hosts, Codes und Zahlen, keine Adresse, keinen Typ und keine Kennung.

Aufruf: `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 578 -Name a4b-seiten`

<!-- local-check:a4b-seiten -->
```powershell
$ErrorActionPreference = 'Continue'
$files = @('dienste.txt', 'seiten-probe.json', 'seiten.json', 'dauer.txt')
foreach ($name in $files) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Dienst-Probelauf: Dienste mit 3 bis 100 Seiten, Zahlen je Dienst; die Ausgabe folgt Zeile fuer Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'dienste.txt'
$steps = 'python -m earthx.discovery.vector_service_trial_probe --max-services 10 --max-probes 60 --min-pages 3 --max-pages 100 --seed a4b-pr2 --drafts /tmp/service-drafts-pages.json --json /run/seiten-probe.json && python -m earthx.jobs.display_trial --profile vector-service --drafts /tmp/service-drafts-pages.json --json /run/seiten.json'
$start = Get-Date
docker compose run --rm --no-deps -T --build -v "${out}:/run" worker sh -c $steps 2>&1 | Where-Object { "$_" -notmatch 'earthx\.gateway' } | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`n", $utf8)
    $text
}
$code = $LASTEXITCODE
"Dauer: {0:N0} s" -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "Dienst-Probelauf endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'dienste.txt fehlt oder ist leer' }
foreach ($name in @('seiten-probe.json', 'seiten.json')) {
    if (-not (Test-Path -LiteralPath (Join-Path $out $name))) { throw "$name fehlt" }
}
Get-Content (Join-Path $out 'dauer.txt')
```
<!-- /local-check -->

**Erwartung [A]:**

- Kopfzeile mit der Zahl der Dienste (bis 10, je Host einer). Gibt es unter 60 Proben weniger Dienste mit 3 oder mehr
  Seiten, nennt die Ausgabe, wie viele nur geprobt wurden; dann sind es weniger Zeilen, kein Fehler.
- Je Dienst eine Zeile des Kinds. **Bestanden:** `passed` mit Objekten, Seiten (`detail pages:… read:… matched:…`), wobei
  `read` und `matched` übereinstimmen (Lücke 0) und `dup` fehlt oder 0 ist; `dropped:<n>` nur bei Diensten mit Objekten ohne
  Geometrie. `seconds` mindestens die Zahl der Seiten (Takt rund 1 s).
- **Gescheitert:** `paging_unstable` (mit `dup:` oder `read:` ungleich `matched:`) oder `truncated` (nur bei einem Dienst ohne
  Zahl, mit `pages:` und `read:`); das sind die Fälle, die F14 je Host zählt. Ein Dienst ohne Zahl (`matched` fehlt) zeigt
  nur `pages` und `read`. Bei `dup:` hört der Import nach der ersten Seite mit Doppelten auf; `read` ist dann klein und
  keine Lücke. Sonst `too_many`, `http_429`/`http_503`, `crawl_delay`, `format_error`.
- Ein `tool_failed` mit `cause:null-geometry` darf nicht mehr vorkommen: Der Import wiederholt dann ohne diese Objekte
  und meldet `dropped:`. Kommt es doch, bitte die Zeile melden.
- Dauer: höchstens 10 × 100 Seiten zu 1 s plus Werkzeuge, also unter 30 min; meist weniger.
- Bitte `dienste.txt`, `seiten-probe.json` und `seiten.json` anhängen.

**Im nächsten Harvest nach dem Merge** (kein Prüfblock): `anzeige.md` zeigt die Abschnitte „Vektor-Importe: Aufträge des
Laufs“ und „Vektor-Dienste je Host“. Erwartet: `address_shared` und `host_interval` zählen Dienste, die warten; `renewed`
bleibt 0, bis ein Import 180 Tage alt ist (erster Fall frühestens Mitte 2027). Nach den ersten echten Läufen über mehr als
2 Seiten lesen wir je Host Seiten, Lücke und Doppelte ab und entscheiden über `sortBy` (F14) als Folgeaufgabe.

## 11. Regeln und Dokumente, die sich ändern

| Dokument | Änderung | wann |
|---|---|---|
| `docs/ui/leitfaden.md` §2 | „Vector data“ (Kachel, Gruppe, Abschnitt), „Vector data by fit/title“, Marke „Vector“ an Zeile und Kachel, Marken der Art (F1), Grenze 1 000 | A12c PR 1, vor dem Bau |
| `adr/0026` §17 | Nachtrag: `display` kennt `vector` | A12c PR 1 |
| `adr/0039` §3 | Nachtrag F2 = 1: „Bild, solange eines sichtbar ist; Rückfall auf Daten nach endgültiger Notiz“ | A12c PR 1 (erster Bau-PR, Otto) |
| `adr/0039` §8.5, §10.2 | Codes aus §4.7; A4b und A12c gebaut | A4b PR 2 |
| `backend/catalog/display_rules.yaml` | `service_pages_per_host`, `service_max_age_days` | A4b PR 1 bzw. PR 2 |
| `projektplan.md` §4 | A4b und A12c im Stand | Otto oder die nächste Doku-Runde, nicht hier |
| `docs/ENTSCHEIDUNGSLOG.md` | eine Zeile je Antwort und PR | laufend |

## 12. Risiken und Grenzen

- **Last an kleinen Diensten:** Ein WFS einer Gemeinde ist nicht für 500 Seiten gebaut [A]. Gegenmittel sind Takt,
  Budget je Host, Unterbrecher und der Schutz je Host. Ein Anbieter, der Abrufe verbietet, steht in `robots.txt` bzw.
  `blocked.yaml`.
- **Stilles Abschneiden:** §4.3 erkennt es nur, wenn die Zahl bekannt ist oder das Ende auf einer Grenze des Servers
  liegt. Ein Dienst, der ohne Zahl bei einer unrunden Grenze abschneidet, zeigt zu wenig [A].
- **Veraltete Kopie:** Zwischen Nachprüfung und Änderung beim Anbieter liegen bis zu 20 Tage; eine Änderung ohne
  andere Zahl und erste Seite sieht erst die Höchstdauer (F6).
- **Personenbezug in Attributen:** wie `adr/0039` §13; Rücknahme über `blocked.yaml`.
- **Falsche Achsenfolge des Servers:** Länge/Breite unter `urn:ogc:def:crs:EPSG::4326` landen am falschen Ort und
  bestehen die Prüfung (§10b). Ein Abgleich mit der Ausdehnung des Eintrags wäre eine Folgeaufgabe [A].
- **Zuschnitt im Browser:** Kosten je Randkachel sind nicht gemessen. Sehr dichte Kacheln (Flurstücke) könnten das
  Zeichnen verzögern [A]; der Rückfall Zv-b greift bei Fehlern, nicht bei Langsamkeit.
- **F2 = 1** lässt einen Teil der Vektoren hinter dem Bild: nach Otto 855 der 1 050 sichtbaren WMS. Das ist gewollt
  (Last bei den Anbietern, A13 liefert die Attribute).
- **Belege:** Die Grenzen der Server und der Stand von GeoServer sind nur S; die OGC-Texte sind P\* als
  Zusammenfassung, nicht im Wortlaut geprüft. Vor Code nach §4.2/§4.3 liest der Bau die Abschnitte nach.

## 13. Fragen an Otto

**F1 — Bezeichnung und Kategorie (§3.1)?**
1. Eine gemeinsame Kategorie „Vector data“ für Dateien und Dienste, Marke „Vector“ **(Empfehlung)**
2. Getrennt „Vector files“ und „WFS“ (OAPIF darunter); braucht eine Spalte für die Form und eine Migration
3. Getrennt „Vector files“ und „Feature services“

**F2 — Ein Eintrag mit WMS und Vektor (§3.3)?**
1. Das Bild bleibt; Vektor nur ohne Kartenbild-Block, mit Rückfall auf das nächste Profil nach endgültiger WMS-Notiz;
   Nachtrag zu `adr/0039` §3 **(Empfehlung; nach der Zählung `a4b-bestand` neu ansehen)**
2. Daten vor Bild wie in `adr/0039` §3: Der Vektor ersetzt das Bild nach bestandenem Import
3. Zwei Blöcke je Eintrag, der Eintrag steht in beiden Gruppen (eigene Aufgabe, Ausbau)

**F3 — WFS mit mehreren Feature-Typen und ohne Typ in der Adresse (§4.2)?**
1. Wahl wie bei WMS (Typ in der Adresse, genau einer, Titel gleich), sonst gelistet lassen und `type_ambiguous` mit
   der Zahl der Typen zählen; danach entscheidest du, wie bei A3 F13 **(Empfehlung)**
2. Bis zu 10 Typen als Ebenen einer PMTiles-Datei
3. Den Typ mit den meisten Objekten nehmen

**F4 — Grenzen je Host beim Import (§4.5)?**
1. 1 s je Host wie bisher, dazu je Host und Lauf höchstens 1 800 Seiten (30 min), geschätzt aus der Zahl der Probe
   **(Empfehlung)**
2. Feste Zahl: höchstens 50 Dienste je Host und Lauf
3. Nur 1 s je Host, ohne Budget

**F5 — Größengrenzen der Dienste (§4.4)?**
1. Wie `adr/0039` §5.4: 500 000 Objekte, 1 GB, 64 MB je Seite, 500 Seiten; darüber `too_many` und gelistet
   **(Empfehlung)**
2. Niedriger: 100 000 Objekte, schont die Anbieter
3. Höher: 2 Mio. Objekte (passt nach A4 §2.4 in die Zeit)

**F6 — Fassung und Nachprüfung eines Dienstes (§4.6)?**
1. Hash aus Typbeschreibung, Zahl und erster Seite; Nachprüfung nach 20 Tagen wie bei Dateien; spätestens nach 180 Tagen
   neu importieren **(Empfehlung)**
2. Nur Typbeschreibung und Zahl, ohne Höchstdauer
3. Jeden Monat neu importieren

**F7 — Zuschnitt einer Vektorebene auf die AOI (§5.2)?**
1. Im Browser im Kachelprotokoll schneiden (Flächen, Linien, Punkte); Rückfall Umriss **(Empfehlung)**
2. Kein Schnitt, nur der Umriss der AOI darüber (wie K5)
3. Nur Objekte zeigen, die die AOI treffen, ungeschnitten (Multi-Geometrien fehlen dann)

**F8 — Beschreibung der Gruppe „Vector data“ (§3.2)?**
1. Der Text aus §3.2 **(Empfehlung)**
2. Kürzer: „Points, lines and areas with attributes, copied from the providers for viewing: no processing, no download.“

**F9 — Reihenfolge (§10)?**
1. A12c zuerst (Dateien sofort in der Kategorie), A4b daneben; die Dienste erscheinen danach von selbst
   **(Empfehlung)**
2. A4b zuerst, A12c danach
3. Nacheinander in einer Sitzung: A12c PR 1, A4b PR 1, A12c PR 2, A4b PR 2

## 13a. Antworten Otto (03.12.2026)

| Frage | Antwort | Folge im Plan |
|---|---|---|
| F1 | 1, dazu je Zeile eine Marke mit der Art („WFS“, „GeoPackage“, „Shapefile“ …) | §3.1; A12c PR 1 |
| F2 | 1: Bild bleibt, Vektor nur ohne Bild oder nach endgültig gescheiterter WMS-Probe; 855 der 1 050 sichtbaren WMS haben Vektoren dahinter, A13 liefert Ansicht und Attribute, ein zweiter Import verdoppelt die Last; Nachtrag `adr/0039` §3 im ersten Bau-PR | §3.3, §10, §11 |
| F3 | 1: Typwahl wie WMS, sonst gelistet mit `type_ambiguous` | §4.2 |
| F4 | 1: 1 s je Host, höchstens 1 800 Seiten je Host und Lauf | §4.5 |
| F5 | 1: Grenzen aus `adr/0039` §5.4 | §4.4 |
| F6 | 1: Fassung aus Typbeschreibung, Zahl und erster Seite; 20 Tage; höchstens 180 Tage | §4.6 |
| F7 | 1: Zuschnitt im Browser im Kachelprotokoll, Rückfall Umriss | §5.2 |
| F8 | 1: Text aus §3.2 | §3.2 |
| F9 | 1: A12c zuerst, A4b daneben | §10 |
| F10 | 1, korrigiert: Deckel für alles unter `display/` als `EARTHX_DISPLAY_STORE_CAP_GB` im `worker` (Compose 10, Server 300), eigener PR vor dem ersten Harvest mit A4 | §9a |
| F11 | 1: am Deckel bleiben Aufträge `queued` mit `store_full`, einmal protokolliert, im Lauf-Bericht gezählt | §9a |

Die Empfehlungen in §3–§10 gelten damit als entschieden; Bau in Stufe B nach §10.

## 13b. Neue Fragen aus A4b PR 1 (17.12.2026)

**F12 — Einträge, die schon einen (jetzt verborgenen) WMS-Block und einen WFS haben?** Seit A20 zeigt die Oberfläche
kein WMS mehr; Einträge ohne Block gehen schon heute zum Vektor. Ein Eintrag mit WMS-Block bleibt aber bei seinem Block
(ein Block je Eintrag), sein WFS wird nie geprobt.
1. Der Vektor ersetzt den WMS-Block nach bestandenem Import; bis dahin bleibt der WMS-Block. Gebaut in PR 2 zusammen
   mit dem Rückfall der Warteschlange **(Empfehlung)**
2. Zwei Blöcke je Eintrag (Migration, eigene Aufgabe)
3. Bleibt wie gebaut: nur Einträge ohne Block bekommen den Vektor

**F13 — Dienste auf Hosts, die sich eine Adresse teilen (QS-1)?** Der Worker hält beim Import heute nur den Takt je Host,
und zwar fest 1 s mit einer Verbindung. `interval_s` aus `hosts.yaml` übernimmt er nicht. Bei einer Datei war das eine
Anfrage, bei einem Dienst sind es bis zu 500. PR 1 hält Dienst-Aufträge zurück, wenn sich ihr Host im selben Lauf eine
Adresse mit einem anderen Host teilt (`address_shared`). Hosts mit offenen Aufträgen aus früheren Läufen sieht diese
Prüfung nicht. Hosts, deren Zeile in `hosts.yaml` mehr als 1 s verlangt, halten ihre Dienst-Aufträge ebenso zurück
(`host_interval`).
1. Zurückhalten, bis der Worker den Takt je Adresse und `interval_s` aus `hosts.yaml` hält (QS-1 F7, Folgeaufgabe
   als eigener PR vor A4b PR 2); bis dahin im Bericht zählen **(Empfehlung)**
2. Dauerhaft zurückhalten: Dienste auf geteilten Adressen bleiben ohne Vektor
3. Im Schritt höchstens einen Auftrag je Adresse und Lauf vergeben, ohne Takt je Adresse im Worker

**F14 — Sortierung der Seiten (§4.3)?** Der Plan sortiert auf einem eindeutigen Feld, wenn `DescribeFeatureType` eines
nennt. XML-Schemas von WFS nennen praktisch nie ein eindeutiges Feld.
1. Wie gebaut: kein `DescribeFeatureType`, Seiten ohne `sortBy`; Zahl und doppelte Kennungen fangen Lücken ab
   (`paging_unstable`) **(Empfehlung)**
2. `DescribeFeatureType` abrufen (eine Anfrage mehr) und auf einem Feld sortieren, das `id` oder `fid` heißt
3. Immer nach der Kennung des Servers sortieren (`sortBy` auf `@gml:id` bzw. Ressourcen-ID), wo der Dienst das
   annimmt

**F15 — A23 und `type_ambiguous` (§10b, 4): Welche Aufgabe ist A23?**
1. Die Aufgabe „zwei Blöcke je Eintrag“ aus F12: Sie ändert an `type_ambiguous` nichts; die Zählung kommt als
   Folgeaufgabe **(Empfehlung, falls es so ist)**
2. Eine andere Aufgabe: bitte nennen, dann prüfe ich sie gegen die Zahlen
3. A23 gibt es noch nicht; Folgeaufgabe „Typwahl bei mehreren Typen“ wie in §10b vorgeschlagen

**F16 — Objekte ohne Geometrie in einem Dienst (§10b, Auswertung `a4b-probe-2`, 2)?** Heute scheitert der Import
beim Wandeln (`tool_failed`, `cause:null-geometry`).
1. Beim Wandeln verwerfen und zählen wie `columns_dropped` (`features_dropped`); der Import läuft weiter, wenn
   Objekte mit Geometrie bleiben. In A4b PR 2 **(Empfehlung)**
2. Import endet mit eigenem Code `geometry_null` statt `tool_failed`
3. Bleibt wie heute

## 13c. Antworten Otto (17.12.2026)

| Frage | Antwort | Folge im Plan |
|---|---|---|
| F12 | 2: zwei Blöcke je Eintrag, ein WMS-Block und ein Vektor-Block | eigene Aufgabe mit Migration (ein Block je Eintrag ist heute der Primärschlüssel); nicht in A4b PR 2 |
| F13 | Mischung: Hosts, deren `hosts.yaml` mehr als 1 s verlangt, bleiben zurückgehalten (`host_interval`, wie in PR 1), bis der Worker `interval_s` einhält (QS-2, liegt beim M6-Chat). Hosts auf einer geteilten Adresse: höchstens ein Dienst-Auftrag je Adresse und Lauf (Option 3) | §10a; Option 3 in A4b PR 2; bis dahin hält PR 1 sie zurück (`address_shared`) |
| F14 | 1: ohne `DescribeFeatureType` und ohne `sortBy`; der Bericht zählt je Host die Imports, die an der Prüfung der Vollständigkeit scheitern. Sind es viele, kommt `sortBy` als Folgeaufgabe | §4.3, §10a; Zählung in A4b PR 2 |
| F15 | 1: A23 ist „zwei Blöcke je Eintrag“ (F12 = 2), vergeben, noch nicht gestartet; ändert an `type_ambiguous` nichts. Die Folgeaufgabe „Typwahl bei mehreren Typen“ heißt A24: erst zählen (Typen je Dienst, Präfixe der Typnamen), nichts bauen | §10b |
| F16 | 1: Objekte ohne Geometrie beim Wandeln verwerfen und als `features_dropped` zählen, der Import läuft weiter; bleibt kein Objekt, gilt wie bisher `empty`. `features_dropped` erscheint im Bericht des Harvest je Host | §10a; Bau in A4b PR 2, nach A23 |

## 14. Quellen

**Im Repo [P]:** `CLAUDE.md`; `docs/ENTSCHEIDUNGEN_2026-09-18.md`; `docs/KLAERUNGEN.md`; `docs/adr/0039-alles-anzeigbare-auf-die-karte.md`;
`docs/plans/anzeige/a4-vektor.md`, `a12-anzeige-in-der-suche.md`, `a13-wms-klick.md`; `docs/ui/leitfaden.md`;
`docs/lokale-pruefung.md`; `docs/projektplan.md` 1.2, 3.2, §4; `docs/harvest/laeufe/2026-12-01/anzeige.md`. Code:
`backend/earthx/discovery/display_probe.py`, `display_queue.py`, `display_vector.py`, `map_capabilities.py`;
`backend/earthx/readers/vector_source.py`; `backend/earthx/catalog/display.py`, `display_profiles.py`,
`display_search.py`, `display_store.py`, Migrationen 042–047; `backend/catalog/display_rules.yaml`,
`backend/catalog/profiles/display/vector-service.yaml`; `frontend/src/vector.ts`, `aoiClip.ts`, `store.ts`,
`components/DataCatalogue.tsx`, `ControlPanel.tsx`, `ResultsPanel.tsx`, `MapImagesList.tsx`; `frontend/package.json`;
`docker-compose.yml` (Dienste `worker`, `harvest-display`); `backend/Dockerfile`; `backend/earthx/catalog/profiles.py`.

**Außerhalb [P\* bzw. S, abgerufen am 03.12.2026]:**

- OGC: https://docs.ogc.org/is/09-025r2/09-025r2.html (WFS 2.0), https://docs.ogc.org/is/17-069r4/17-069r4.html (OAPIF Part 1)
- GDAL: https://raw.githubusercontent.com/OSGeo/gdal/master/doc/source/drivers/vector/wfs.rst, …/oapif.rst, …/gml.rst
- MapLibre: https://raw.githubusercontent.com/maplibre/maplibre-style-spec/main/src/expression/definitions/within.ts,
  …/distance.ts, https://github.com/maplibre/maplibre-gl-js/issues/7328,
  https://github.com/maplibre/maplibre-style-spec/issues/1842, https://github.com/maplibre/maplibre-style-spec/issues/1661,
  https://raw.githubusercontent.com/maplibre/maplibre-gl-js/main/src/index.ts, https://raw.githubusercontent.com/mapbox/vt-pbf/master/README.md,
  https://docs.mapbox.com/mapbox-gl-js/example/clip-layer/ (S)
- Laufzeit: https://raw.githubusercontent.com/interactive-instruments/ldproxy/master/README.md,
  https://raw.githubusercontent.com/developmentseed/tipg/main/README.md,
  https://raw.githubusercontent.com/CrunchyData/pg_featureserv/master/README.md,
  https://openlayers.org/en/latest/examples/vector-wfs.html (S), https://docs.geoserver.org/main/en/user/extensions/vectortiles/tutorial.html (S)
- Server-Grenzen (S): https://www.mail-archive.com/geoserver-users@lists.sourceforge.net/msg30421.html,
  https://discourse.osgeo.org/t/geoserver-users-wfs-query-with-limit-and-offset/47192, https://trac.osgeo.org/mapserver/ticket/4128,
  https://lists.osgeo.org/pipermail/gdal-dev/2023-November/057862.html, https://mapserver.gis.umn.edu/fr/development/rfc/ms-rfc-105.html,
  https://download.deegree.org/documentation/3.4.3/html/_sources/webservices.txt,
  https://support.esri.com/en-us/knowledge-base/how-to-return-more-than-1000-query-results-for-arcgis-s-000001159,
  https://docs.qgis.org/3.44/en/docs/server_manual/services/wfs.html
