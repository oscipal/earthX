# A13 — Klick auf ein Kartenbild: Attribute über GetFeatureInfo

- **Aufgabe:** Wunsch von Otto vom 02.12.2026 zur A-Reihe (`adr/0039`). Ein Klick auf ein WMS-Bild auf der Karte zeigt
  die Attribute an dieser Stelle (WMS `GetFeatureInfo`). Sie erscheinen im selben Inspector wie bei Vektordateien aus A4,
  wo der Dienst es anbietet. Viele WMS haben keine Legende und sind ohne Abfrage schwer zu lesen.
- **Nummer:** A13. `adr/0039` §10.2 vergibt A0 bis A12 mit A2a, A3b, A4b und A12a–A12d. In der A-Reihe nutzt niemand
  A13; die Treffer „A13“ in `docs/plans/m5/` sind Punkte anderer Pläne. Offen sind nur #503 und #504, beide nicht aus der
  A-Reihe.
- **Autonomiestufe dieses Plans:** C, nur Dokumente.
  - Geändert sind nur dieser Plan und eine Zeile im Entscheidungslog.
  - Unverändert bleiben `backend/`, `frontend/`, `scripts/`, Migrationen, Registry, Fixtures, `adr/0039`, der Leitfaden,
    die Pläne A3, A4 und A12, `.github/`, `.claude/` und `CLAUDE.md`.
  - Die Aufgaben in §10 sind Stufe B.
- **Status:** **Angenommen** von Otto am 2026-12-03: F1–F12 jeweils Option 1 (Empfehlung). Damit hebt Otto den
  Ausschluss von `GetFeatureInfo` in `adr/0039` §4.3 auf; der Nachtrag kommt mit A13a PR 1. Ottos Prüflauf
  `a13-bestand` vom 03.12.2026 ist in §8.1a ausgewertet, die Prüfung von Budget und Abständen an den größten Hosts steht
  in §15. F13 = 1 (Otto, 03.12.2026, §15.3). Draft-PR [#505](https://github.com/oscipal/earthX/pull/505).
- **Grundlage:**
  - `ENTSCHEIDUNGEN_2026-09-18.md` §2 („Asset-Proxy mit Host-Allowlist“) und §4; `KLAERUNGEN.md` B8, B9, B11 (Nachtrag
    29.11.2026), B13 (Nachtrag 29.11.2026).
  - `adr/0002`; `adr/0039` §3, §4.2–§4.4, §7, §8.4–§8.7, §10.2, §13.
  - Pläne `docs/plans/anzeige/a3-kartendienste.md` (§2, §5, §6, §13–§17), `a4-vektor.md` (§7, §11 F5, §16) und
    `a12-anzeige-in-der-suche.md` (§5); `docs/ui/leitfaden.md` §1, §2, §4, §7, §9; `docs/lokale-pruefung.md`.
  - `projektplan.md` 1.2, 3.2; Entscheidungslog bis 02.12.2026.
  - Code auf `main` (f7658ad) wie in §1.2.
- **Keine Quelle abgerufen** (`adr/0002`). Kein Dienst, keine Capabilities, keine `robots.txt`. Die Aussagen zum Stand der
  Technik stammen aus einer Websuche nach Dokumentation (§1.3, Quellen in §14).

---

## Methode und Belegstufen

Belegstufen wie in `adr/0039`:

- **M:** in dieser Sitzung gemessen. Hier nichts: Es gibt keinen Code zu messen, und Quellen rufe ich nicht ab.
- **P:** im Repo gelesen, mit Pfad und Zeile.
- **S:** Suchtreffer oder Herstellerdokumentation, Wortlaut der Primärquelle nicht geprüft. Die Texte der OGC-Standards
  (WMS 1.1.1 OGC 01-068r3, WMS 1.3.0 OGC 06-042, WMTS 1.0.0 OGC 07-057r7) habe ich in dieser Sitzung **nicht** gelesen.
  Was ich über sie sage, stammt aus Herstellerdokumentation und aus meinem Wissen. Es ist im Bau an den Texten zu prüfen,
  bevor Code danach entsteht (§10, A13a PR 1).
- **A:** eigene Ableitung, ein Argument und kein Beleg.

---

## 0. Kurzfassung

1. **Was dagegen steht:** `adr/0039` §4.3 sagt „Klick: nur Bild, keine Attribute. GetFeatureInfo ist nicht vorgesehen“.
   A3 §6, A12 §5.4 und der Leitfaden (Begriff „Map image“) wiederholen das. Ottos Wunsch vom 02.12.2026 hebt diesen
   Punkt auf. Die Nachträge kommen mit dem Bau (§9). [P]
2. **Erkennen (§2):** Die Probe `map-wms` liest außerdem `GetFeatureInfo` unter `Capability/Request`, die Formate dort und
   das Attribut `queryable` der gewählten Layer. Der Block bekommt drei Felder: Adresse, abfragbare Layer und gewähltes
   Format. Fehlt eines, gibt es keinen Klick, das Bild bleibt. Bestehende sichtbare Blöcke werden bei der Nachprüfung
   nicht neu geprobt. Für sie braucht es eine **Nachprobe** im Harvest-Lauf (F9).
3. **Formate (§3):** Vorrang hat GeoJSON, dann GML, dann bekannte XML-Formen (QGIS Server, Esri), dann `text/plain` mit
   `name = value`. **HTML** kommt nur als letzte Wahl in Frage und wird **nie als HTML an den Browser gegeben**. Der Server
   macht daraus Textzeilen aus Tabellen (F2). Alles wird zu Zeilen aus Name und Wert, als Text, mit festen Grenzen.
4. **Abruf (§4):** Die Route ist `GET /listed/{id}/info/{z}/{x}/{y}/{i}/{j}`. Die Adresse kommt nur aus dem Block, die
   Anfrage aus Kachel und Pixel. Der Abruf geht über denselben Reader und dieselbe Allowlist wie die Kacheln, mit
   `robots.txt` und Unterbrecher. Der Browser schickt immer nur eine Anfrage, frühestens 500 ms nach der letzten. Der
   Server hält 1 s Abstand je Host über alle Nutzer (F6). Es gibt keinen eigenen Cache. Die Anzeige-Prüfung bekommt eine
   Probeanfrage je Block (F7).
5. **Lizenz (§5):** K1–K4 wie das Bild, K4 mit `paid_offer`. Für **K5** empfehle ich keinen Klick (F1).
6. **Ohne Antwort (§7):** Ohne Treffer kommt ein Leerzustand. Ohne Antwort oder bei einem Fehler kommt eine Meldung mit
   „Retry“. Eine Fehlermeldung der Quelle geht nie an den Browser. Ein nicht abfragbares Bild bleibt beim Klick still,
   wie heute.
7. **Zählung (§8):** `a13-bestand` zählt schon jetzt nur lesend die sichtbaren Kartenbilder (psql). `a13-abfragbar`
   kommt mit A13a PR 1: ein Trockenlauf der Nachprobe, der zählt, wie viele sichtbare WMS abfragbar sind und mit welchem
   Format.
8. **Schnitt (§10):** A13a Backend in zwei PRs (Probe und Zählung, dann Route und Umwandlung), A13b Frontend in einem PR,
   alle Stufe B, Sonnet mit Effort high. Der Review von A13a PR 2 läuft mit Opus und Effort high, weil dort fremde
   Antworten gelesen werden. WMTS ruht als A13c (F11).

---

## 1. Befund

### 1.1 Regeln, die heute dagegen stehen [P]

| Stelle | Wortlaut bzw. Inhalt | Folge |
|---|---|---|
| `adr/0039` §4.3, letzter Punkt | „**Klick:** nur Bild, keine Attribute. GetFeatureInfo ist nicht vorgesehen (Vorgabe „nur als Bild“).“ | Nachtrag mit Ottos Wunsch vom 02.12.2026 (§9) |
| `adr/0039` §2.1, Kopf „Betroffen“ | „Frontend: … Attribute per Klick“ war für Vektoren gemeint | unverändert |
| `a3-kartendienste.md` §6 | „Kein Klick auf Attribute.“ | Plan einer erledigten Aufgabe; bleibt als Stand von A3, Verweis hierher |
| `a12-anzeige-in-der-suche.md` §5.4 | „Werte per Klick: kein GetFeatureInfo (`adr/0039` §4.3)“ | Zeile bekommt einen Verweis auf A13 (§9) |
| `docs/ui/leitfaden.md` §2, Begriff „Map image“ | „… kein Process, keinen Download, keine Werte per Klick“ | ändert sich mit A13b vor dem Bau (§9) |
| `frontend/src/mapImage.ts:1-2` | Kommentar „a click shows no values (adr/0039 §4.3)“ | ändert sich mit A13b |

### 1.2 Code [P]

| Teil | Ort | Heute | Für A13 |
|---|---|---|---|
| Lesen der Capabilities | `backend/earthx/discovery/map_capabilities.py` `read_wms` (Z. 385–445), `_Layer`, `_Inherited` (Z. 259–282) | liest Layer, CRS, Formate von `GetMap`, Stile, Legende, Attribution, Maßstäbe und `Dimension` `time` (nur gezählt); `queryable` und `GetFeatureInfo` liest es nicht | Felder für die Abfrage dazu (§2) |
| Synthetische Capabilities | `backend/tests/fixtures/display/wms-1.3.0.xml:43,47` | Layer mit `queryable="1"`, nicht ausgewertet | Fixtures erweitern |
| Block | `catalog/display_tiles.py` `BlockAddress` (Z. 74–88), Tabelle `earthx_listed_display` (`catalog/migrations/042_listed_display.sql`) | `endpoint` mit `REQUEST=GetMap`, `layer`, `style`, `format`, `legend` … | drei Spalten in einer Migration (§2.3) |
| Fassung | `map_capabilities._version(...)` über Adresse, Layer, Stil, Format, Legende, Ausdehnung, Stufen, Attribution | eine neue Fassung verlangt neue Prüfung | die Abfrage **nicht** in die Fassung (F7) |
| Anfrage einer Kachel | `catalog/display_tiles.py` `WmsRequest` (Z. 140–165), `TILE_REQUESTS` | `tile`, `image`, `legend` | `info(block, tile, i, j, size)` dazu (§4.1) |
| Nachprüfung | `catalog/display_checks.py` `apply_rechecks` (Z. 185–209) | prüft Kacheln erneut, **liest die Capabilities nicht neu**; ein Block mit unveränderter Fassung kommt nicht wieder in die Probe (`discovery/display_queue.py`) | bestehende Blöcke brauchen eine Nachprobe (§2.4, F9) |
| Route | `api/map_image_route.py` (`/listed/{id}/map/…`, `/legend`), `servable_block`, `servable_hosts` | Kachel und Legende; Allowlist aus den bedienbaren Blöcken, 60 s je Prozess | dritte Route `…/info/…` (§4.1) |
| Annahme der Antwort | `access/map_images.py` (`_image`, `cache_control`), `catalog/display_tiles.accept_image` | nur Bilder, `ServiceException` geht nie durch | eigene Annahme und Umwandlung für Text (§3) |
| Reader | `readers/mapimage.py` `map_image_policy` | 2 Verbindungen je Host, kein Abstand, `robots.txt`, höchstens 2 MB, 15 s, kein zweiter Versuch bei `429`, `log_paths=False` | derselbe Reader, andere Grenze für die Größe (§4.2) |
| Feld an den Browser | `catalog/display_store.py` `LISTED_DISPLAY` (Z. 22–33) | `kind`, `tier`, `attribution`, `legend` (ja/nein), `bounds`, `min_zoom`, `max_zoom` | `info: true`, ohne Adresse |
| Klick auf die Karte | `frontend/src/components/MapView.tsx:372-383` | erst Vektor (`vectorFeatureAt`, `mapLayers.ts:1193`, `queryRenderedFeatures` über alle sichtbaren Vektorebenen), sonst Szene wählen | Kartenbild als dritter Fall (§7.1, F5) |
| Tafel „Attributes“ | `frontend/src/components/FeatureAttributes.tsx`, `featureAttributes.ts`, `store.ts:1772,2676` (`featureHit`), `inspectorKind.ts` | Kopf mit Namen der Ebene, Abschnitt „Attributes“, 12 Zeilen je Seite mit `Pager`, Werte als Text | Zustände „leer“ und „Fehler“ dazu (§7.2) |

**Folgerungen [A]:**

- Keine Importregel ändert sich. Was hinzukommt, liegt dort, wo es heute schon für Kacheln liegt:
  - Probe in `discovery`;
  - Aufbau der Anfrage in `catalog` (`display_tiles`);
  - Umwandlung der Antwort in `access` (rein, ohne Netz; `defusedxml`, `json` und `html.parser` der Standardbibliothek
    sind kein HTTP-Client, `.importlinter` Vertrag `http-only-in-gateway`);
  - Abruf in `readers`, Route in `api`.
- Der Leitfaden kennt die Tafel „Attributes“ aus A4 noch nicht als Bauteil. In §7 („Bauteile“) fehlt `FeatureAttributes`.
  A13b trägt sie mit ein.

### 1.3 Stand der Technik [S]

| Thema | Befund | Quelle (§14) |
|---|---|---|
| WMS 1.3.0, Operation | `GetFeatureInfo` ist **optional**. Die Anfrage trägt fast alle Parameter von `GetMap` (`LAYERS`, `STYLES`, `CRS`, `BBOX`, `WIDTH`, `HEIGHT`, `FORMAT`) und dazu `QUERY_LAYERS`, `INFO_FORMAT`, `I`, `J` (Pixel, Ursprung oben links), optional `FEATURE_COUNT` (Vorgabe 1) und `EXCEPTIONS` | Esri-WMS-Hilfe; GeoServer, WMS reference; SuperMap; GeoTools |
| WMS 1.1.1 | statt `I`/`J` die Parameter `X`/`Y`, sonst gleich; `SRS` statt `CRS` | GeoServer, WMS reference; SuperMap 1.1.1 |
| abfragbar | Layer-Attribut `queryable` in den Capabilities; nur solche Layer sind für `QUERY_LAYERS` gedacht. Ein Layer erbt `queryable` von seinem Eltern-Layer, und ein eigener Wert ersetzt den geerbten; Vorgabe `0` (**an den Texten von 06-042 und 01-068r3 geprüft, §16.1**) | 06-042 §7.2.4.7.1, §7.2.4.8; 01-068r3 §7.1.4.6, §7.1.4.7; GeoTools („Layer must have queryable set to true“); IDL |
| Formate | Die angebotenen `INFO_FORMAT` stehen unter `Capability/Request/GetFeatureInfo/Format`; der Standard schreibt keines vor | Oracle MapViewer; Esri-WMS-Hilfe |
| GeoServer | `text/plain` (Vorgabe), `application/vnd.ogc.gml` (GML 2), `application/vnd.ogc.gml/3.1.1`, `text/html` (FreeMarker-Vorlagen), `application/json` (GeoJSON). GeoServer empfiehlt selbst WFS statt GetFeatureInfo, wo es WFS gibt | GeoServer, WMS reference; Tutorials „HTML output format“, „GeoJSON output format“ |
| MapServer | `text/plain`, `application/vnd.ogc.gml` (`msGMLOutput`), `text/html` über Vorlagen. Attribute erscheinen in `text/plain` nur mit `wms_include_items`/`ows_include_items`; GML 2 enthält die Geometrie in der Vorgabe nicht | MapServer, WMS Server; mapserver-users 2015 |
| QGIS Server | `text/xml`, `text/html`, `text/plain`, `application/vnd.ogc.gml`; eigene Parameter `FI_POINT_TOLERANCE`, `FI_LINE_TOLERANCE`, `FI_POLYGON_TOLERANCE`, `WITH_GEOMETRY`. Ob `application/json` angeboten wird, hat die Suche nicht bestätigt | QGIS-Doku 2.18 und 3.44 (WMTS); QGIS-Issues #19383, #21172 |
| ArcGIS Server | XSLT-Vorlagen für GeoJSON, `application/vnd.esri.wms_featureinfo_xml`, `application/vnd.ogc.wms_xml`, HTML, `text/plain`, XML; dazu `application/vnd.esri.wms_raw_xml`. Ein Bericht: `application/geojson` mit WMS 1.3.0 abgelehnt (10.9.1) | Esri, „Customizing a WMS GetFeatureInfo response“; Esri Community #1165466 |
| WMTS 1.0.0 | `GetFeatureInfo` optional, `InfoFormat` je Layer, `I`/`J` im Pixel der Kachel, `TileRow`/`TileCol`; REST-Vorlage mit `resourceType="FeatureInfo"` (nach meinem Wissen, nicht bestätigt) | QGIS-Doku WMTS 3.44; GDAL, Treiber WMTS |
| Clients | OpenLayers baut mit `getFeatureInfoUrl` nur die Adresse aus BBOX und Größe des Bilds bzw. der Kachel und dem Pixel; das Lesen der Antwort ist Sache der Anwendung. Das Beispiel nutzt `text/html`. OpenLayers 2 hatte einen Leser für `msGMLOutput` und GML | OpenLayers, „getfeatureinfo-tile“; OpenLayers 2, `Format/WMSGetFeatureInfo.js` |
| HTML sicher zeigen | `srcdoc` ohne `sandbox` hat die Rechte der Seite. `sandbox` ohne `allow-scripts` sperrt Skripte. `allow-scripts` mit `allow-same-origin` hebt den Schutz auf. Bilder und Stile im HTML lädt der Browser trotzdem von außen, wenn keine CSP es verbietet. Säubern mit DOMPurify oder der Sanitizer-API ist eine zweite Schicht | MDN `srcdoc`; Joshua Rogers 2025; DOMPurify; Chrome-Leitfaden „Sanitize untrusted HTML“ |

**Was daraus folgt [A]:**

- Ein Kartenbild bleibt eine Kachel von 256 × 256 px in EPSG:3857 (`tile_size`). Die Abfrage nimmt **dieselbe Kachel**
  als `BBOX`, `WIDTH` und `HEIGHT` und den Pixel darin als `I`/`J`. So macht es OpenLayers bei gekachelten WMS, und die
  Quelle sieht genau das Bild, das der Nutzer angeklickt hat.
- Die Formate sind je Server verschieden. JSON ist am leichtesten sicher zu lesen; GML und XML gehen mit `defusedxml`.
  `text/plain` hat keine feste Form. HTML ist das häufigste und das gefährlichste Format.

---

## 2. Erkennen, ob ein Layer abfragbar ist (Probe `map-wms`)

### 2.1 Regeln

Die Probe liest die Capabilities ohnehin (A3 §2). Neu liest sie, ohne weitere Anfrage:

| Schritt | Regel | Ergebnis ohne Abfrage (gezählt, **keine** Notiz, das Bild bleibt) |
|---|---|---|
| Operation | `Capability/Request/GetFeatureInfo` vorhanden | `info_none` |
| Adresse | `DCPType/HTTP/Get/OnlineResource` von `GetFeatureInfo`, sonst die von `GetMap`. Sie muss dieselben Regeln wie `GetMap` erfüllen (`_unsafe`: `https`, kein Nutzer, kein Schlüssel, Host keine IP) **und denselben Host** haben wie `GetMap` (F8) | `info_address`, `info_other_host` |
| Layer | `QUERY_LAYERS` sind die gewählten Layer des Blocks (bei `whole_service` bis zu 10), die abfragbar sind (`queryable="1"`, geerbt wie unter §1.3 angenommen), in der Reihenfolge des Blocks. Ist keiner abfragbar, gibt es keine Abfrage | `info_not_queryable` |
| Format | das erste Format aus der Reihenfolge in §3.1, das unter `GetFeatureInfo/Format` steht (ohne Groß-/Kleinschreibung, Parameter wie `; charset=` oder `; subtype=` erlaubt) | `info_no_format` |

- `queryable` an einem Layer, den der Block nicht zeigt, zählt nicht. Ein benannter Gruppen-Layer ist nur abfragbar, wenn
  er selbst (oder geerbt) `queryable="1"` trägt. Ob ein Server dann seine Kinder abfragt, ist seine Sache [A].
- **Keine neue Abbruchregel.** Die Abfrage ist ein Zusatz; ein Dienst ohne sie bekommt sein Bild wie bisher (`adr/0039`
  §8.5 bleibt unverändert).
- **WMTS** liest die Probe nur zum Zählen: `InfoFormat` am Layer bzw. `ResourceURL` mit `resourceType="FeatureInfo"`
  (`wmts_info`). Gebaut wird es nicht (A13c ruht, F11).

### 2.2 Zählung je Lauf

`display.json` bekommt unter `info` je Profil und Lizenzklasse (wie `probed`, A3 §4) eine Zahl je Ergebnis: `offered`
mit dem gewählten Format als Klasse (`json`, `gml`, `xml`, `plain`, `html`) und die Gründe aus §2.1. Dazu je Klasse, wie oft
sie **angeboten** wurde (ein Dienst bietet meist mehrere), damit F2 und F3 mit Zahlen entschieden werden können.
`anzeige.md` zeigt die Tabelle „GetFeatureInfo“. Weder Kennung noch Host noch Adresse erscheinen.

### 2.3 Felder im Block (Migration in A13a PR 1)

Nächste freie Nummer beim Bau, heute 047 (046 ist die letzte auf `main`; #503 und #504 sind beim Bau zu prüfen).
Additiv, mit Rückweg in `down/`:

| Spalte | Inhalt | Prüfung |
|---|---|---|
| `info_endpoint` | Adresse von `GetFeatureInfo` mit `SERVICE`, `VERSION`, `REQUEST=GetFeatureInfo` und `CRS` bzw. `SRS` wie `endpoint` | `~ '^https://[^/?#\s@]+([/?#]|$)'`, nur bei `kind = 'map_wms'` |
| `info_layers` | `QUERY_LAYERS`, durch Komma getrennt | nicht leer; nur mit `info_endpoint` |
| `info_format` | gewähltes `INFO_FORMAT` | nur mit `info_endpoint` |
| `info_checked_at` | Zeitpunkt der letzten Probeanfrage (§6) | |
| `info_state` | `offered`, `failed` | `offered` nur nach bestandener Probeanfrage |

- Die Felder gehören **nicht** zur Fassung (`version`). Die Fassung beschreibt das Bild, und eine neue Fassung verlangt
  eine neue Prüfung des Bilds (`adr/0039` §8.4, „Nach der Freigabe“). Sonst würde die Abfrage jeden sichtbaren Block neu
  prüfen lassen (F7).
- `earthx:display` bekommt `info: true`, nur bei `info_state = 'offered'` und nur, wenn die Stufe die Abfrage erlaubt
  (§5). Adresse, Layer und Format bleiben beim Server (B8).

### 2.4 Bestehende Blöcke: Nachprobe (F9)

Ein sichtbarer Block mit unveränderter Fassung kommt nicht mehr in die Probe (§1.2). Ohne Nachprobe hätte nur ein Dienst,
der neu dazukommt oder sich ändert, einen Klick [P, `display_queue.py`].

- **Schritt `info` in `harvest-display`** nach der Warteschlange, im selben `budget_minutes`:
  - Eingang: sichtbare Blöcke `map_wms` ohne `info_checked_at` oder mit `info_checked_at` älter als `recheck_days` (30).
  - Ablauf: einmal `GetCapabilities` wie die Probe, die Felder aus §2.1, dann die Probeanfrage (§6), also 2 Anfragen je
    Block. Stimmen Adresse von `GetMap`, Layer oder Format nicht mehr mit dem Block überein, schreibt der Schritt nichts.
    Die Fassung ändert die Nachprobe nie; das bleibt Sache der Probe.
  - Grenzen: höchstens `info_per_run` (2 000) Blöcke je Lauf und `max_per_host` (500) je Host, nach Abstand gerechnet wie
    A3 F10.
- Für neue Blöcke kostet die Abfrage nur die Probeanfrage: **8 statt 7 Anfragen je Eintrag** im Budget je Host
  (`adr/0039` §8.7 Punkt 1). Im 1-s-Takt sinkt die Grenze je Host damit von 500 auf 450 Einträge je Lauf (§15.1).
- Ein Trockenlauf (`--dry-run --info-only`) zählt nur und rollt zurück. Das ist der Prüfblock `a13-abfragbar` (§8.2).

---

## 3. Formate und Umwandlung in Zeilen

### 3.1 Reihenfolge der Formate

| Rang | `INFO_FORMAT` (ohne Parameter) | Leser | Zeilen |
|---|---|---|---|
| 1 | `application/json`, `application/geo+json`, `application/geojson`, `application/vnd.geo+json` | `json` mit Grenze für die Tiefe | `FeatureCollection` → je Feature die `properties` in ihrer Reihenfolge; `geometry` fällt weg; ein Wert, der selbst Objekt oder Liste ist, wird als JSON-Text gezeigt (wie `attributeText` bei Vektoren) |
| 2 | `application/vnd.ogc.gml`, `application/vnd.ogc.gml/3.1.1`, `text/xml; subtype=gml/…` | `defusedxml`, allgemeiner Leser für einfache Features | je Element unter `featureMember`/`featureMembers` bzw. je `<…_feature>` unter `<…_layer>` (`msGMLOutput`) eine Zeile je Kind-Element, das nur Text hat: lokaler Name und Text. Elemente im GML-Namensraum (`boundedBy`, Geometrien) und Elemente mit Kindern fallen weg |
| 3 | `text/xml`, `application/vnd.ogc.wms_xml`, `application/vnd.esri.wms_featureinfo_xml` | `defusedxml`, bekannte Formen [S]: QGIS `GetFeatureInfoResponse/Layer[@name]/Feature/Attribute[@name][@value]`; Esri `FeatureInfoResponse/FIELDS` mit Attributen; Esri `FeatureInfoCollection[@layername]/FeatureInfo/Field` mit `FieldName`/`FieldValue`; sonst der Leser aus Rang 2 | wie die Form es vorgibt |
| 4 | `text/plain` | Zeilen | Zeilen der Form `name = value` (GeoServer, MapServer [S]) werden zu Zeilen. Eine Kopfzeile wie `Layer 'x'` oder `Results for FeatureType 'x':` beginnt ein neues Feature; Trenner (`----`) und andere Zeilen fallen weg. Ohne eine passende Zeile: F3 |
| 5 | `text/html` | `html.parser` der Standardbibliothek, im Server | **nur, wenn keines der Formate 1–4 angeboten wird** (F2). Tabellen mit zwei Zellen je Zeile (`th`/`td`) ergeben Name und Wert. Eine Tabelle mit Kopfzeile und Datenzeilen ergibt je Datenzeile ein Feature, die Kopfzellen sind die Namen. Text in `script`, `style`, `head` fällt weg, Bilder, Links und Formulare auch. Nichts davon geht als HTML an den Browser |

- Ein Server, der ein anderes Format schickt als angefragt, wird nach dem **Typ der Antwort** gelesen, wenn er in dieser
  Liste steht. Sonst kommt `info_type`.
- Eine Ausnahme der Quelle (Wurzel `ServiceExceptionReport` bzw. `ServiceException`, auch unter `text/xml` oder in einem
  Typ, der etwas anderes nennt) ist nie ein Ergebnis: `service_exception`. Sie geht nie an den Browser, wie bei den
  Kacheln (`adr/0039` §4.2 Punkt 3).
- Nie angenommen werden Bilder, `application/vnd.ogc.se_xml`, `application/octet-stream` und alles andere.

### 3.2 Grenzen und Säubern

| Grenze | Wert (Vorschlag [A], in `display_rules.yaml`) | Grund |
|---|---|---|
| Größe der Antwort | `max_info_bytes` 1 MB | GeoJSON und GML von GeoServer tragen die Geometrie mit; eine Fläche kann groß sein |
| `FEATURE_COUNT` | `info_feature_count` 5, und nur so viele werden gelesen | F4 |
| Zeilen je Feature | 100 | wie die Spalten bei Vektoren (`a4-vektor.md` F5) |
| Name, Wert | 100 bzw. 1 000 Zeichen, danach gekürzt mit `…` | die Tafel zeigt den vollen Text per `data-tip-cut` |
| Tiefe von JSON | 20 | gegen tief geschachtelte Antworten |
| Zeichen | Steuerzeichen und Zeichen zur Schreibrichtung (U+202A–U+202E, U+2066–U+2069) entfernt, Leerraum zusammengefasst | ein Wert darf die Tafel nicht verstellen |
| Zeichensatz | `charset` der Antwort, sonst die Angabe im XML, sonst UTF-8, bei `text/plain` und HTML ersatzweise Latin-1 | Behörden-Server schicken oft Latin-1 [A] |

- Ein Wert, der wie eine Adresse aussieht, bleibt **Text** und ist kein Link (F12).
- Die Werte stehen im Wortlaut der Quelle, auch auf Deutsch. Sie sind Inhalt, keine Oberfläche (wie die Attribution,
  `adr/0039` §4.3).

### 3.3 Antwort der Route an den Browser

```json
{"features": [{"layer": "Flurstuecke", "rows": [{"name": "gemarkung", "value": "…"}]}]}
```

- `layer` ist der Name des Layers aus der Antwort, wenn sie einen nennt (QGIS, Esri, `msGMLOutput`, Präfix der Kennung
  bei GeoServer-JSON [S]). Sonst fehlt `layer`.
- `features: []` heißt: Die Quelle hat geantwortet, an dieser Stelle ist nichts. Das ist etwas anderes als „nicht lesbar“
  (`502`).
- Kopf `X-EarthX-Source: service`, `Cache-Control` wie bei den Kacheln (§4.4).

---

## 4. Abruf nur über `gateway`

### 4.1 Route

`GET /listed/{dataset_id}/info/{z}/{x}/{y}/{i}/{j}`:

1. **Bereich:** `z` 0–24, `x`/`y` in der Stufe, `i`/`j` 0 bis `tile_size − 1`. Sonst kommt `404` ohne Anfrage.
2. **Block:** aus `servable_block`, dieselbe Regel wie für Kachel und Legende: Grabstein `410`; ohne bedienbaren Block,
   bei einer anderen Art als `map_wms`, ohne `info_state = 'offered'` oder bei einer Stufe ohne Abfrage (§5) `404`.
3. **Außerhalb:** außerhalb von `min_zoom`–`max_zoom` oder der Ausdehnung `204`, ohne Anfrage an die Quelle (wie
   `map_tile`).
4. **Anfrage** (`WmsRequest.info` in `catalog/display_tiles.py`): `info_endpoint` mit `LAYERS`, `STYLES`, `FORMAT`,
   `TRANSPARENT` wie die Kachel, `WIDTH`/`HEIGHT` = `tile_size`, `BBOX` der Kachel in EPSG:3857, `QUERY_LAYERS` =
   `info_layers`, `INFO_FORMAT` = `info_format`, `I`/`J` (1.3.0) bzw. `X`/`Y` (1.1.1, nach `VERSION` der Adresse),
   `FEATURE_COUNT`, `EXCEPTIONS` (`XML` bzw. `application/vnd.ogc.se_xml`).
   - Die Adresse kommt nur aus dem Block. Aus der Anfrage des Browsers kommen nur die sechs Zahlen.
   - Herstellerparameter wie `FI_POINT_TOLERANCE` (QGIS) schicken wir nicht: Wir kennen den Server nicht [A]. Ein Klick
     auf eine dünne Linie oder einen Punkt trifft deshalb manchmal nichts; das zeigt der Leerzustand (§7.2).
5. **Annahme und Umwandlung** in `access/feature_info.py` (rein): Status `200`, Typ aus §3.1, Größe, dann der Leser. Ein
   Status ungleich `200`, eine Ausnahme der Quelle oder eine Antwort, die kein Leser versteht, ergibt `502` mit einem
   Grund als Code, nie mit einer Adresse.

### 4.2 Gateway, Grenzen je Host, `robots.txt`

- **Derselbe Reader** wie für die Kacheln (`readers/mapimage.py`). Die Allowlist ist `servable_hosts`; weil die Adresse
  der Abfrage denselben Host hat wie `GetMap` (F8), ändert sie sich nicht.
- **Geteilt mit den Kacheln** sind die 2 Verbindungen je Host, der Unterbrecher nach 3 Fehlschlägen und die Plätze in
  Postgres (M5-37, A3 F3). Kein zweiter Versuch bei `429`. Eine Zeile in `hosts.yaml` gilt auch hier.
- **Eigene Grenzen der Abfrage:** höchstens `max_info_bytes` statt 2 MB, Lesezeit 10 s statt 15 s.
- **`robots.txt`** prüft `gateway` für die Adresse der Abfrage mit Pfad und Abfrage. Verbietet sie `GetFeatureInfo`,
  kommt `502` mit dem Grund `robots`; in der Probeanfrage (§6) heißt das `failed`, und der Block bietet keinen Klick an.
  Ein `Crawl-delay` über 1 s heißt schon heute kein Bild (`adr/0039` §8.7 Punkt 5).
- **Log:** Das Zugriffslog schreibt `/listed/{listedID}/info/{z}/{x}/{y}/{i}/{j}` mit Platzhaltern (`earthx/logging.py`
  wie bei Kachel und Vektor). `gateway` schreibt keinen Pfad (`log_paths=False`). Die Stelle eines Klicks steht damit in
  keinem Log der Plattform; die Quelle sieht sie, wie sie bei jeder Kachel den Ausschnitt sieht, aber nicht die IP des
  Nutzers.

### 4.3 Abstand zwischen Klicks (F6)

Eine Abfrage kostet die Quelle mehr als eine Kachel aus ihrem Cache: Der Server sucht Objekte an einer Stelle [A]. Und
ein Mensch kann schnell hintereinander klicken.

- **Im Browser:**
  - Es läuft immer höchstens eine Abfrage. Ein neuer Klick bricht die laufende ab (`AbortController`).
  - Die nächste geht frühestens `INFO_MIN_GAP_MS` (500 ms) nach dem Start der letzten.
  - Ein Doppelklick ist Zoom der Karte, keine zweite Abfrage.
- **Im Server, je Host über alle Nutzer:**
  - Abfragen halten `info_interval_s` (1 s) Abstand, über den gemeinsamen Takt in Postgres (wie M5-37) unter einem
    eigenen Schlüssel, damit Kacheln nicht warten.
  - Wer länger als `info_max_wait_s` (2 s) warten müsste, bekommt `429` mit `Retry-After`, ohne Anfrage an die Quelle.
  - Je Prozess laufen höchstens `info_concurrent` (8) Abfragen zugleich, sonst ebenso `429`.

### 4.4 Cache

- **Kein eigener Cache im Server** (Prinzip 1, `adr/0039` §4.2 Punkt 4, A3 F4).
- `Cache-Control` der Antwort wie bei den Kacheln (`access/map_images.cache_control`): nie länger als die Quelle erlaubt
  und höchstens 24 h; ohne Angabe `no-cache`. Ein Browser darf die Antwort also nur halten, wenn die Quelle es erlaubt.
- Der Store hält nur die letzte Antwort (`featureHit`). Ein zweiter Klick auf denselben Pixel derselben Kachel fragt
  erneut, im Rahmen von §4.3.

### 4.5 Budget im Harvest-Lauf

| | Anfragen | Wann |
|---|---|---|
| neuer oder geänderter WMS | +1 (Probeanfrage), also 8 je Eintrag | mit der Probe |
| sichtbarer WMS ohne Abfrage-Felder | 2 (Capabilities, Probeanfrage) | Nachprobe, höchstens `info_per_run` je Lauf |
| Nachprobe nach `recheck_days` | 2 | etwa einmal im Monat |

Die Zahlen gelten je Host unter `max_per_host` und dem Abstand, wie A3 F10 [A].

---

## 5. Lizenz [A, kein Rechtsrat]

| Klasse | Stufe | Klick | Begründung |
|---|---|---|---|
| K1, K2 | `display` | ja | Weitergabe und Bearbeitung erlaubt; Attribution der Ebene bleibt auf der Karte |
| K3 | `display` | ja | Anzeige erlaubt (F7 von `adr/0039`); Attribute sind Anzeige, kein Export. Die Tafel bietet weder Kopieren noch Download |
| K4 | `display` | ja, solange `paid_offer: false` | wie das Bild; `servable_block` prüft den Schalter je Anfrage, bei `true` kommt `404` |
| K5 | `display_unmodified` | **Empfehlung: nein** (F1) | Für K5 ist nur das unveränderte Kartenbild erlaubt (B11, Nachtrag 29.11.2026). Wir wandeln die Antwort (HTML, XML, Text) in Zeilen. Das ist eine Änderung der Form; ob sie als Bearbeitung zählt, ist offen. Im Zweifel gilt die engere Auslegung |
| K6, K7 | — | nie | ohne Block kein Bild und keine Abfrage |

- Die Lizenz des Dienstes deckt nach unserer Annahme auch seine Antworten auf `GetFeatureInfo` [A]. Ein Dienst mit
  abweichender Lizenz für die Daten hinter dem Bild ist nicht erkennbar; das ist dasselbe Risiko wie beim Bild.
- Die Attribution bleibt die der Ebene. Die Tafel trägt keinen eigenen Vermerk; Pflichtangaben stehen schon auf der Karte
  (Leitfaden §1 Punkt 4).

---

## 6. Probeanfrage vor dem Angebot (F7)

Ein Dienst, der `GetFeatureInfo` nennt, beantwortet es nicht immer brauchbar. Häufig kommt eine leere Vorlage oder eine
Ausnahme [A]. Damit ein Klick nicht ins Leere geht, prüft die Maschine wie bei den Kacheln (`adr/0039` §8.4):

- **Wann:** nach bestandener Prüfung des Bilds (Probe) bzw. in der Nachprobe.
- **Wo:** die erste der drei geprüften Kacheln, die etwas zeigt (A3b: Mitte, Südwest, Nordost aus dem Übersichtsbild),
  am Pixel mit der größten Deckung in ihrer Mitte (ein Fenster von 32 × 32 px) [A].
- **Bestanden:** `200`, Typ aus §3.1, keine Ausnahme der Quelle, und der Leser versteht die Antwort. Auch `features: []`
  besteht, denn an der Stelle kann zu Recht nichts sein.
- **Ergebnis:** `info_state = 'offered'` bzw. `failed` mit dem Grund im Lauf-Bericht. Ein `failed` verbirgt **nie** das
  Bild, zählt nicht für den Schutz je Host und Profil und kommt mit der nächsten Nachprobe (30 Tage) wieder.
- **Keine Freigabedatei:** Die Abfrage hängt am freigegebenen Block derselben Quelle und Lizenz. Die Freigabe nach Regeln
  (`adr/0039` §8.4 Regel 5) bleibt beim Bild (F7).
- Ohne Antwort (Zeitüberschreitung, `429`, `5xx`, ruhender Host) gibt es kein `failed`, sondern `unchecked`, ohne
  Versuch. Wie bei der Probe (A3 F10) hält uns dann nur der eigene Takt auf.

---

## 7. Was der Nutzer sieht (Frontend)

### 7.1 Welche Ebene antwortet (F5)

Empfehlung: **die oberste sichtbare Ebene an der Stelle**, und je Klick genau eine Anfrage.

1. Geprüft werden die Ebenen der Liste von oben nach unten, dazu die vorläufige Ansicht der Suche (A12b), die über den
   Ebenen liegt.
2. **Vektor:** Er trifft, wenn `queryRenderedFeatures` dort ein Objekt dieser Ebene findet (wie heute).
3. **Kartenbild:** Es trifft, wenn
   - `earthx:display.info` gesetzt ist,
   - die Stelle in `bounds` liegt und die Zoomstufe innerhalb von `min_zoom`–`max_zoom`,
   - und bei einer auf die AOI zugeschnittenen Ebene (`cropToAoi`) die Stelle in der AOI liegt.

   Ob das Bild an der Stelle durchsichtig ist, weiß der Browser nicht. Ein Kartenbild deckt deshalb seine ganze
   gezeichnete Fläche.
4. Die erste Ebene, die trifft, antwortet. Bleibt ihre Antwort leer, wird **nicht** die nächste gefragt.
5. Trifft keine Ebene, bleibt alles wie heute: Ist eine Tafel offen, schließt sie, und der Klick wählt eine Szene.

- **Kachel und Pixel:** die Kachel, die die Rasterquelle der Ebene an dieser Stelle gerade zeigt (`tileSize` 256, Stufe
  wie MapLibre sie für die Quelle wählt, begrenzt auf `min_zoom`–`max_zoom`), und der Pixel des Klicks darin. Die genaue
  Rechnung belegt ein Einheitstest gegen die Kachel-URL, die MapLibre anfragt.

### 7.2 Zustände der Tafel

Begriffe und Texte sind Vorschläge; sie kommen vor dem Bau in den Leitfaden §2 (A13b), wie es der Leitfaden verlangt.

| Zustand | Was erscheint |
|---|---|
| Anfrage läuft | „Loading data“ in der Statuszeile (Leitfaden §9, „Statuszeile“). Eine offene Tafel bleibt, bis die Antwort kommt |
| Zeilen | die Tafel aus A4: Kopf mit dem Namen der Ebene und rotem x, Abschnitt „Attributes“, Name und Wert als Text, Seiten mit `Pager` „1 / n“, so viele Zeilen, wie ohne Scrollen passen. Mehrere Features nach F4 |
| leer (`features: []`) | Leerzustand im Abschnitt „Attributes“, der sagt, was zu tun ist: „No features at this point — click on something the image shows“ |
| keine Antwort (`502`, Zeitüberschreitung, Netz) | Fehler im Abschnitt mit „Retry“: „The source gave no attributes“. Retry fragt denselben Pixel noch einmal, im Rahmen von §4.3 |
| zu viele Klicks (`429`) | wie „keine Antwort“; „Retry“ ist gesperrt, bis `Retry-After` vorbei ist, und nennt den Grund im Tooltip („The source is busy — try again in a moment“) |
| Eintrag weg (`404`, `410`) | Fehler ohne „Retry“: „This map image is no longer available“; die Ebene verhält sich wie heute bei einer Kachel mit `404` |
| außerhalb (`204`) | kommt nicht vor, weil der Browser außerhalb nicht fragt (§7.1); falls doch: wie „leer“ |
| Ebene ohne Abfrage | keine Tafel, kein Text; der Klick geht weiter wie heute (Szene wählen). Es gibt keinen Knopf, der gesperrt sein müsste (Leitfaden §1 Punkt 5) |

- Kein Hinweistext, keine Farben von Hand, kein Panel scrollt; nur Englisch.
- Die Tafel zeigt nicht, aus welchem Format die Zeilen stammen. Das zählt der Lauf (§2.2).

---

## 8. Zählung bei Otto (`local-check`)

### 8.1 `a13-bestand`: sichtbare Kartenbilder, jetzt

Nur lesend, aus der laufenden Datenbank, ohne Quelle. Der Block liefert den Nenner für §8.2 und zeigt, wie viele Dienste
1.1.1 (`X`/`Y`) und wie viele 1.3.0 (`I`/`J`) sprechen. Er braucht nur den Stand von `main` mit Migration 042.

- `bestand.csv`: Blöcke je Art, Zustand, Stufe (`display` bzw. `display_unmodified` = K5), ganzer Dienst (Layer mit
  Komma) und WMS-Fassung aus der Adresse.
- `hosts.csv`: sichtbare WMS-Blöcke je Host, die 30 größten.

Aufruf aus dem Wurzelverzeichnis:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 505 -Name a13-bestand
```

<!-- local-check:a13-bestand -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('bestand.csv', 'hosts.csv')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
$bestand = @"
SELECT kind, state, coalesce(tier, '-') AS tier,
       CASE WHEN layer LIKE '%,%' THEN 'whole_service' ELSE 'one_layer' END AS layers,
       coalesce(substring(endpoint from '(?i)[?&]version=([0-9.]+)'), '-') AS wms_version,
       count(*) AS blocks
FROM public.earthx_listed_display
WHERE kind IN ('map_wms', 'map_wmts')
GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4, 5;
"@
$hosts = @"
SELECT lower(substring(endpoint from '^https://([^/:?#]+)')) AS host, count(*) AS blocks
FROM public.earthx_listed_display
WHERE kind = 'map_wms' AND state = 'display_visible'
GROUP BY 1 ORDER BY 2 DESC LIMIT 30;
"@
foreach ($pair in @(@('bestand.csv', $bestand), @('hosts.csv', $hosts))) {
    Write-Host ('Lese {0} (psql) ...' -f $pair[0])
    $lines = $pair[1] | docker compose exec -T postgres sh -c 'psql -X -q -v ON_ERROR_STOP=1 -U $POSTGRES_USER -d $POSTGRES_DB -A -F , -P footer=off'
    if ($LASTEXITCODE -ne 0) { throw "psql endete mit Exit-Code $LASTEXITCODE bei $($pair[0])" }
    $lines | Out-File -Encoding utf8 (Join-Path $out $pair[0])
}
Get-Content (Join-Path $out 'bestand.csv')
Get-Content (Join-Path $out 'hosts.csv') -TotalCount 12
```
<!-- /local-check -->

Erwartet: Zeilen je Art, Zustand und Stufe mit Zahlen, die WMS-Fassungen `1.3.0` und `1.1.1`, Hosts mit Zahl der Blöcke.
Keine Kennung, keine Adresse.

### 8.1a Ergebnis von `a13-bestand` (Otto, 03.12.2026, Stand 6864b57f) [M, Ottos Lauf]

| Zustand | Stufe | Layer | WMS | Blöcke |
|---|---|---|---|---|
| `display_visible` | `display` | einer | 1.1.1 | 50 |
| `display_visible` | `display` | einer | 1.3.0 | 502 |
| `display_visible` | `display` | ganzer Dienst | 1.3.0 | 494 |
| `display_visible` | `display_unmodified` (K5) | ganzer Dienst | 1.3.0 | 4 |
| **sichtbar zusammen** | | | | **1 050** |
| `display_review` | `display` | einer | 1.1.1 | 955 |
| `display_review` | `display` | einer | 1.3.0 | 485 |
| `display_review` | `display` | ganzer Dienst | 1.3.0 | 288 |
| **wartend zusammen** | | | | **1 728** |

**Größte Hosts der sichtbaren WMS** (`hosts.csv`, die 30 größten mit zusammen 878 von 1 050 Blöcken):

| Host | Blöcke |
|---|---|
| `kommisdd.dresden.de` | 144 |
| `geoserver.digitale-mrn.de` | 142 |
| `sh.xplanboxcloud.dataport.de` | 113 |
| `isk.geobasis-bb.de` | 66 |
| `geoservice.norderstedt.de` | 50 |
| `geowebdienste.frankfurt.de` | 41 |
| `www.gdi-inspireumsetzer.de` | 37 |
| übrige 23 der 30 | 8–26 je Host |

- Darunter liegen 14 Brandenburger Hosts `www.geoportal-*.de` mit zusammen 163 Blöcken (8–26 je Host). Nach A3 §15 laufen
  sie auf derselben Adresse. Weitere unter Platz 30 sind wahrscheinlich [A].

**Was daraus folgt [A aus M]:**

- **Nachprobe (F9):** 1 050 sichtbare Blöcke brauchen sie sofort. Die 1 728 wartenden wurden ebenfalls vor A13
  geprobt; sie bekommen die Nachprobe, sobald sie sichtbar werden. Zusammen sind es 2 778 Blöcke und rund 5 600 Anfragen.
- **1.1.1 (`X`/`Y`) ist nicht selten:** 50 von 1 050 sichtbaren Blöcken (5 %), aber 955 von 1 728 wartenden (55 %).
  Beide Fassungen brauchen Tests und Fixtures in gleichem Maß (§11).
- **Ganzer Dienst:** 498 der sichtbaren Blöcke (47 %) zeigen mehrere Layer. `QUERY_LAYERS` mit mehreren Layern ist
  also der Regelfall, nicht die Ausnahme, und F4 (bis zu 5 Features untereinander mit Kopfzeile) trifft fast jeden
  zweiten Klick.
- **K5:** 4 sichtbare Blöcke bleiben nach F1 = 1 ohne Klick.
- **WMTS:** kein einziger Block, weder sichtbar noch wartend. F11 = 1 (A13c ruht) passt dazu.

### 8.2 `a13-abfragbar`: wie viele sichtbare WMS abfragbar sind (kommt mit A13a PR 1)

Dieser Block braucht den Schritt `info` aus §2.4 und gilt ab A13a PR 1 (Marker gesetzt).

- **Was er tut:** einen Trockenlauf der Nachprobe, höchstens 200 sichtbare WMS, 20 min Budget, mit 1 s
  Abstand und `robots.txt`.
- **Was er liest:** je Block `GetCapabilities` und, wo angeboten, eine Probeanfrage.
- **Was er schreibt:** nichts in die Datenbank (zurückgerollt) und nichts ins Repo, nur `info.json`, `info.txt` und
  `dauer.txt` nach `$out`.
- **Was er zählt:**
  - `GetFeatureInfo` angeboten ja/nein;
  - abfragbare Layer alle, einige, keine;
  - angebotene Formate je Klasse;
  - gewähltes Format;
  - andere Adresse bzw. anderer Host;
  - Ergebnis der Probeanfrage (`offered`, `failed` mit Grund, `unchecked`);
  - Anteil von `features: []`.

Aufruf aus dem Wurzelverzeichnis (die Nummer ist die des PR 1 von A13a):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 511 -Name a13-abfragbar
```

<!-- local-check:a13-abfragbar -->
```powershell
$ErrorActionPreference = 'Continue'
foreach ($name in @('info.txt', 'info.json', 'dauer.txt')) {
    Remove-Item -LiteralPath (Join-Path $out $name) -ErrorAction SilentlyContinue
}
Write-Host 'Trockenlauf der Nachprobe GetFeatureInfo, höchstens 200 sichtbare WMS, 20 min; die Ausgabe folgt Zeile für Zeile ...'
$utf8 = New-Object System.Text.UTF8Encoding $false
$log = Join-Path $out 'info.txt'
$mount = $out + ':/run'
$start = Get-Date
docker compose --profile harvest run --rm --no-deps -T --build -v $mount harvest-display --dry-run --info-only --max-per-profile 200 --minutes 20 --json /run/info.json 2>&1 | ForEach-Object {
    $text = "$_"
    [System.IO.File]::AppendAllText($log, $text + "`
", $utf8)
    $text
}
$code = $LASTEXITCODE
'Dauer: {0:N0} s' -f ((Get-Date) - $start).TotalSeconds | Out-File -Encoding utf8 (Join-Path $out 'dauer.txt')
if ($code -ne 0) { throw "harvest-display endete mit Exit-Code $code" }
if (-not (Test-Path -LiteralPath $log) -or (Get-Item -LiteralPath $log).Length -eq 0) { throw 'info.txt fehlt oder ist leer' }
if (-not (Test-Path -LiteralPath (Join-Path $out 'info.json'))) { throw 'info.json fehlt' }
Get-Content -LiteralPath $log | Select-String -Pattern 'GetFeatureInfo|Höchste Last|^    (new|recheck) ' | Select-Object -First 80
```
<!-- /local-check -->

Erwartet: Zahlen je Format und Grund (`info.txt` unter „GetFeatureInfo“), die höchste Last je Adresse als drei Zahlen, keine
Kennung, keine Adresse, kein Host. Der Lauf schreibt nichts in die Datenbank (`--dry-run`) und nichts ins Repo. Die
Zeilen der Anfragen im Protokoll nennen den Host des Dienstes wie bei `a3-probe`; sie gehen mit `info.txt` nur an Otto.


### 8.2a Ergebnis von `a13-abfragbar` (Otto, 03.12.2026, nach dem Merge von #511 und #518) [M, Ottos Lauf]

200 sichtbare WMS, Trockenlauf der Nachprobe, nichts gespeichert (`info.json`, `info.txt`).

| Ergebnis der Nachprobe | Blöcke |
|---|---|
| **lesbar (`offered`)** | **127**: 81 GML, 45 JSON, 1 plain; davon 13 ohne Treffer an der Stelle (`features: []`) |
| `failed_service_exception` | **42** (alle Profil `map-wms`, Klasse K2) |
| `address_changed` (Dienst passt nicht mehr zum Block) | 16 (K1 3, K1+K2 13) |
| `info_not_queryable` | 6 |
| `failed_too_large` | 3 |
| `unchecked_http_500` (kein `failed`, kommt wieder) | 3 |
| `no_spot` (keine Kachel mit Deckung) | 2 |
| `failed_info_unparsed` | 1 |

- **Angebotene Formatklassen** (ein Dienst bietet meist mehrere), alle 200 Blöcke: plain 184, html 183, gml 144, json 97, xml 75 (Summen aus `info_offered`).
- **Abfragbare Layer:** alle 106, einige 72, keine 6 (`info_layers`). Bei „einige“ fragt der Klick nur die abfragbaren Layer (§2.1).
- **Höchste Last je Adresse (F13):** 23 Hosts, 256 Anfragen im Lauf, 147 in der dichtesten Minute.

#### Die Hosts hinter der Adresse mit 23 Namen [A aus M]

`info.json` nennt keinen Host (F13). Das Protokoll `info.txt` nennt ihn je Anfrage. Genau 23 Hosts mit dem Namensmuster `www.geoportal-*` haben dort zusammen **256** Anfragen, so viele wie „Anfragen im Lauf“ der höchsten Last, und in der dichtesten Minute 150 (Uhrzeitminute; die 147 sind ein gleitendes Fenster). Das passt zu A3 §15.2 und §8.1a (Brandenburger Hosts auf derselben Adresse). **Die Adresse selbst wurde nicht aufgelöst; die Zuordnung folgt aus den Zahlen, nicht aus einer Abfrage.**

`www.geoportal-amt-brueck.de`, `www.geoportal-amt-neustadt-dosse.de`, `www.geoportal-amt-odervorland.de`, `www.geoportal-barnim-oderbruch.de`, `www.geoportal-baruth-mark.de`, `www.geoportal-beeskow.de`, `www.geoportal-bernau.de`, `www.geoportal-biesenthal-barnim.de`, `www.geoportal-grossbeeren.de`, `www.geoportal-grossraeschen.de`, `www.geoportal-gruenheide.de`, `www.geoportal-lenzenelbe.de`, `www.geoportal-neuzelle.de`, `www.geoportal-petershagen-eggersdorf.de`, `www.geoportal-rhinow.de`, `www.geoportal-rietz-neuendorf.de`, `www.geoportal-schoenwalde-glien.de`, `www.geoportal-schwedt.eu`, `www.geoportal-teltow.de`, `www.geoportal-trebbin.de`, `www.geoportal-wandlitz.de`, `www.geoportal-werder-havel.de`, `www.geoportal-wriezen.de`

Mit 1 s Abstand je Host (nicht je Adresse) trafen alle 23 zusammen die eine Adresse mit bis zu 150 Anfragen in einer Minute. Ob die Quelle das auf Dauer duldet, ist die Frage von F13 (Takt je Adresse in `gateway`), sie bleibt bei Otto.

#### Die 42 `service_exception` [A aus M, Ursache offen]

Was die Dateien hergeben: `info.json` zählt nur nach Profil und Klasse; `info.txt` nennt je Anfrage Host, Status und **Größe der Antwort**, aber weder Fassung (`VERSION`) noch Text noch Code der Ausnahme. Eine Aufschlüsselung der 42 nach Fassung ist deshalb **nicht möglich**; nach Host nur mittelbar:

| Host | Abfragen | Befund |
|---|---|---|
| `sh.xplanboxcloud.dataport.de` | 40 (alle Status 200) | **alle 40 Antworten sind genau 268 Byte groß.** Eine echte Treffer-Antwort hat je Layer und Wert eine andere Größe; 13 leere Antworten gab es im ganzen Lauf, und 40 gleich große Antworten sind keine Treffer. Es sind sehr wahrscheinlich 40 der 42 Ausnahmen, mit demselben Text. |
| `kommisdd.dresden.de` | 22 | 18 Antworten ab 1 kB (Treffer), 4 unter 1 kB (leer oder Ausnahme) |
| `isk.geobasis-bb.de` | 4 | 3 × `500` (gezählt als `unchecked_http_500`), 1 × 876 Byte |
| übrige Hosts | 110 | höchstens ein oder zwei kleine Antworten je Host (204 bis 964 Byte); sie machen die übrigen 2 Ausnahmen, 13 leeren Antworten und die 1 `info_unparsed` aus |

**Kann unsere Anfrage schuld sein?** Am Code geprüft (`catalog/display_tiles.py` `WmsRequest.info`, `discovery/map_capabilities.py` `_info_offer`, `catalog/display_info.py`):

| Verdacht | Befund |
|---|---|
| Achsenfolge bei 1.3.0 mit EPSG:4326 | **Entfällt:** Blöcke gibt es nur mit EPSG:3857 (sonst `no_3857`, A3); dort stehen Ost und Nord in beiden Fassungen in der Reihenfolge `BBOX=west,süd,ost,nord` (`WmsRequest._map`). Dieselbe Zeichenkette fragt die Kachel, die die Prüfung bestanden hat. |
| `I`/`J` gegen `X`/`Y` | **Entfällt:** nach `VERSION` der Abfrage-Adresse (`startswith("1.3")`), die aus `version` der Capabilities kommt; beide Fassungen sind in `tests/catalog/test_display_tiles.py` und `tests/earthx/discovery/test_map_capabilities_info.py` geprüft. |
| `INFO_FORMAT` | Nur Formate, die der Dienst selbst in `GetFeatureInfo` nennt, im Wortlaut des Dienstes. Ein Dienst, der ein Format nennt und nicht liefert, wäre der Fehler des Dienstes. |
| `QUERY_LAYERS` | Teilmenge von `LAYERS`, nur Layer mit `queryable` nach den Regeln von 06-042 (§16.1). Nennt der Dienst einen Layer abfragbar und antwortet `LayerNotQueryable`, liegt es am Dienst. |
| `STYLES` | Wie in der Kachel, die denselben Dienst fehlerfrei malt. |
| `EXCEPTIONS` | `XML` (1.3.0) bzw. `application/vnd.ogc.se_xml` (1.1.1): die einzigen Werte, die der Standard für `GetFeatureInfo` kennt (§16.1). **Einziger Unterschied zur Kachel, den wir nicht belegen können:** die Kachel schickt `EXCEPTIONS` nicht. |
| Falsch erkannte Ausnahme | `_EXCEPTION` sucht `ServiceException`, `ServiceExceptionReport` und `ExceptionReport` als Element in den ersten Bytes; Treffer-Antworten tragen das nicht. 40 gleich große Antworten sprechen nicht für Zufall. |

**Ergebnis:** Aus Dateien und Code lässt sich ein Fehler bei uns weder belegen noch ausschließen. Nichts spricht für einen Fehler in Achsenfolge, `I`/`J`, `QUERY_LAYERS`, `STYLES`; am ehesten bleibt eine Eigenheit eines einzelnen Dienstes (XPlanBox: 40 Blöcke desselben Hosts mit gleicher Antwort). Es wurde **nichts gebaut**. Offen als **F16** (siehe unten).

**F16 — wie klären wir die 42 Ausnahmen? Antwort Otto (03.12.2026): 3** (die Optionen unten)
1. Der Lauf zählt künftig den **Code** der Ausnahme (nur die Werte des Standards: `LayerNotQueryable`, `InvalidFormat`, `InvalidPoint`, `InvalidCRS`, `LayerNotDefined`, `StyleNotDefined`, `OperationNotSupported`, `MissingParameterValue`, `InvalidParameterValue`, `NoApplicableCode`, sonst `other`) und die Fassung, je Host und nur in der Ausgabe an Otto, nie der Text der Quelle. Ein kleiner PR mit Test; Otto lässt danach nur `--info-only` für die 40 + 2 Blöcke laufen **(Empfehlung)**
2. Otto holt von Hand eine Antwort von `sh.xplanboxcloud.dataport.de` (eine Abfrage) und nennt Code und Fassung; ich baue nichts
3. Nichts tun: Die 42 bleiben `failed` ohne Klick, die Zahl steht im Plan; A13b baut für 127 von 200 Blöcken (63 %)


**Antworten Ottos (03.12.2026):**

- **F16 = 3:** Die 40 Ausnahmen kommen von einem Dienst (`sh.xplanboxcloud.dataport.de`); wir bauen nichts. **Nachholen:** Zeigt der volle Harvest Service-Exceptions bei vielen Hosts, wird Option 1 nachgeholt (Code der Ausnahme und Fassung zählen, je Host, nie den Text der Quelle).
- **F13 bestätigt:** Die 23 Brandenburger Hosts auf einer Adresse mit 147 Anfragen in der dichtesten Minute bestätigen die Entscheidung. Der **Takt je Adresse in `gateway`** kommt als **eigene Aufgabe** (alle Schritte: Probe, Prüfung, Kachelroute, Abfrage, Harvest) und **vor dem täglichen Harvest auf dem Server** (M6-10), wie in §15.3 vorgesehen. Sie ist noch nicht geplant (kein Plan, keine ADR-Fassung); das ist der nächste Schritt, nicht dieser PR.

---

## 9. Regeln und Dokumente, die sich ändern

| Dokument | Änderung | wann |
|---|---|---|
| `adr/0039` §4.3 „Klick“ | Nachtrag: Ottos Wunsch vom 02.12.2026, Abfrage über `GetFeatureInfo` nach A13; §0 Punkt 3 und §10.2 (Zeile A13) | A13a PR 1, mit Ottos Antworten |
| `adr/0039` §8.7 Punkt 1 | Budget 8 statt 7 Anfragen je Eintrag | A13a PR 1 |
| `KLAERUNGEN.md` B11 | nur bei F1 = 2 oder 3: Nachtrag zur Abfrage bei K5 | mit der Antwort |
| `a12-anzeige-in-der-suche.md` §5.4 | Zeile „Werte per Klick“: Verweis auf A13 | A13b |
| `docs/ui/leitfaden.md` §2, §7 | Begriff „Map image“ ohne „keine Werte per Klick“; Texte aus §7.2; Bauteil `FeatureAttributes` (fehlt seit A4) | A13b, vor dem Bau |
| `backend/catalog/display_rules.yaml` | `max_info_bytes`, `info_feature_count`, `info_interval_s`, `info_max_wait_s`, `info_concurrent`, `info_per_run` | A13a |
| Migration (047 oder die nächste freie) | Spalten aus §2.3 | A13a PR 1 |
| `docs/ENTSCHEIDUNGSLOG.md` | eine Zeile je Antwort und je PR | laufend |
| `projektplan.md` §4 (Block nach M5) | A13 in „Inhalt“ und „Stand“ | durch Otto oder die nächste Doku-Runde, nicht hier |

Keine Importregel ändert sich (§1.2).

---

## 10. Schnitt in Aufgaben

| | Aufgabe | Inhalt | PRs | Stufe | Modell, Effort | hängt ab von |
|---|---|---|---|---|---|---|
| **A13a** | Backend | **PR 1:** Texte von 01-068r3 und 06-042 zu `GetFeatureInfo` und `queryable` prüfen und Abweichungen hier nachtragen; Probe liest `GetFeatureInfo`, `queryable`, Formate (§2.1); Migration (§2.3); Probeanfrage (§6); Nachprobe `info` mit `--info-only` (§2.4); Zählung `info` in `display.json` und `anzeige.md` (§2.2); höchste Last je Adresse ohne Adresse und Host (F13, §15.3); Werte in `display_rules.yaml`; Nachträge `adr/0039`; Marker für `a13-abfragbar`. **PR 2** (gestapelt): `WmsRequest.info`, `access/feature_info.py` mit allen Lesern (§3), Route `…/info/…` (§4.1), Takt und `429` (§4.3), Log mit Platzhaltern, `earthx:display.info` | 2 | B | Sonnet, high (Umsetzung nach Plan; `projektplan.md` 3.2). Review von PR 2 mit dem Subagenten `reviewer` (Opus, high): fremde Antworten, XML, HTML | Antworten F1–F13 (03.12.2026); PR 2 ohne Schwelle nach `a13-abfragbar` (F10 = 1) |
| **A13b** | Frontend | Leitfaden §2 und §7 zuerst; Treffer nach §7.1 in `MapView.tsx`/`mapLayers.ts`; Store mit Zustand der Abfrage, Abbruch und Abstand; Tafel mit leer, Fehler, `429`; Einheitstests; Browser-Check `frontend/e2e/map-image-info.cjs` mit nachgestellter Route (hell und dunkel, 1280×800 und 360×740) | 1 | B | Sonnet, high (Frontend-Komponenten) | A13a PR 2; F4, F5 |
| **A13c** | WMTS `GetFeatureInfo` | nur bei Bedarf nach der Zählung `wmts_info` (§2.1) | — | ruht | — | F11 |

- **Ergebnis A13b (03.12.2026):** gebaut, Draft-PR offen; Abweichungen und die Antworten zu F17 und F18 in §18.
- **Reihenfolge:** A13a PR 1, dann Ottos `a13-abfragbar`, dann A13a PR 2, dann A13b. `a13-bestand` ist gelaufen
  (§8.1a).
- **Größe [A]:**
  - A13a PR 1 rund 350–450 Zeilen mit Tests und Fixtures.
  - A13a PR 2 rund 450–550 Zeilen. Die Leser und ihre Fixtures für bösartige Antworten machen den größten Teil aus.
  - A13b rund 300–400 Zeilen.
  - Liegt ein PR über dem Richtwert, steht die Abweichung im PR.
- **Parallel:** A13a berührt `map_capabilities.py`, `display_tiles.py`, `display_run.py`, `display_store.py` und die
  Route der Kartenbilder. Die offenen #503 (M6-10, Harvest auf dem Server) und #504 berühren davon nach ihrem Titel
  nichts. Beim Bau mit `git diff` prüfen.

## 11. Tests (beim Bau)

Alle mit synthetischen Fixtures unter `backend/tests/fixtures/display/info/`, Hosts unter `example.org`, nichts aus
einer echten Quelle (`adr/0002`, `CLAUDE.md`).

- **Probe:**
  - `GetFeatureInfo` fehlt;
  - Layer mit `queryable="0"` und `"1"`, geerbt und überschrieben, Gruppen-Layer;
  - `whole_service` mit teilweise abfragbaren Layern;
  - Formate in jeder Schreibweise, mit Parametern, keines passend, nur HTML;
  - andere Adresse und anderer Host, `http`, Schlüssel in der Abfrage;
  - 1.1.1 und 1.3.0;
  - WMTS nur gezählt.
- **Anfrage:** `I`/`J` vs. `X`/`Y`, `REQUEST` ersetzt, Parameter des Herstellers bleiben, `QUERY_LAYERS` in der Reihenfolge,
  BBOX der Kachel.
- **Leser, gutartig:** GeoJSON (mit und ohne Geometrie, verschachtelte Werte, `null`), GML 2/3 im Stil von GeoServer,
  `msGMLOutput`, QGIS `text/xml`, beide Esri-Formen, `text/plain` von GeoServer und MapServer, HTML-Tabelle mit zwei
  Spalten und mit Kopfzeile, 0 Features, Latin-1.
- **Leser, bösartig und kaputt:**
  - `ServiceExceptionReport` unter jedem Typ;
  - Entitäten und externe DTD (`defusedxml`);
  - JSON zu tief, zu groß, kein JSON;
  - HTML mit `script`, `img onerror`, `iframe`, `style`, Kommentaren;
  - Zeichen zur Schreibrichtung, Steuerzeichen, überlange Namen und Werte;
  - falscher `Content-Type`, Bild statt Text.
- **Route:**
  - jeder Zustand des Eintrags (A1 §5): Grabstein, gesperrter Host, K4 bei beiden Stellungen von `paid_offer`, K5 nach F1;
  - `info_state` `failed`;
  - außerhalb von Stufe und Ausdehnung (`204` ohne Anfrage);
  - `i`/`j` außerhalb;
  - `robots.txt` verbietet;
  - `429` aus dem Takt;
  - `Cache-Control`;
  - Zugriffslog ohne Kennung und ohne Zahlen der Stelle.
- **Lauf:** Probeanfrage bestanden, leer bestanden, `failed`, `unchecked`; Nachprobe mit `info_per_run` und `max_per_host`;
  Trockenlauf rollt zurück; Zählung ohne Kennung.
- **Frontend:**
  - Wahl der Ebene nach §7.1, auch unter einer Vektorebene, über einer zugeschnittenen Ebene außerhalb der AOI und in der
    vorläufigen Ansicht;
  - Kachel und Pixel;
  - Abbruch und 500 ms;
  - jeder Zustand aus §7.2;
  - Browser-Check.
- **Laufen lassen:** Tests der geänderten Module, `test_module_boundaries.py`, `test_no_outbound_outside_gateway.py`,
  `ruff check backend`, `lint-imports`, im Frontend `npm run lint`, `npx tsc -b`, die Einheitstests und der Browser-Check.

## 12. Risiken und Grenzen

- **Last an den Quellen:** Eine Abfrage löst beim Dienst eine Suche aus. Gegenmittel: höchstens eine Anfrage je Browser,
  1 s je Host über alle Nutzer, Unterbrecher, kein Vorab-Laden, keine Abfrage beim Überfahren mit der Maus [A].
- **HTML ist das häufigste Format** (GeoServer, MapServer und ArcGIS nennen es zuerst bzw. als Vorlage [S]). Wird es nach
  F2 = 1 nur als letzte Wahl gelesen, fallen Dienste mit eigener HTML-Vorlage und ohne andere Formate auf Tabellen zurück
  oder auf `info_unparsed`. Wie viele das sind, zeigt `a13-abfragbar`.
- **`text/plain` ohne feste Form:** MapServer liefert Attribute nur mit `include_items` [S]. Viele Antworten werden leer
  oder unlesbar sein. Gezählt, nicht geraten.
- **Treffergenauigkeit:** Ohne Toleranz des Herstellers trifft ein Klick neben eine dünne Linie oder einen Punkt; der
  Leerzustand sagt, was zu tun ist.
- **Antwort ≠ Bild:** Ein Dienst kann andere Daten abfragen, als er malt (andere Layer, andere Zeit). Die Probeanfrage
  prüft nur, dass die Antwort lesbar ist, nicht, dass sie zum Bild passt [A].
- **Personenbezug:** Attribute können Namen oder Adressen enthalten (`adr/0039` §13). Die Plattform zeigt nur, was die
  Quelle öffentlich ausgibt, und speichert nichts. Der Weg zur Entfernung ist die Sperrliste (`adr/0033` §9).
- **Standardtexte nicht gelesen:** Erbfolge von `queryable` und die genauen Werte von `EXCEPTIONS` sind [S]. A13a PR 1
  prüft sie an 01-068r3 und 06-042, bevor der Code danach entsteht.
- **Stufe C:** Alle Werte in §3.2, §4.3 und §4.5 sind Vorschläge [A].

## 13. Fragen an Otto — beantwortet am 2026-12-03

**Antworten (Otto, 03.12.2026): F1–F12 jeweils Option 1 (Empfehlung).** F13 steht in §15 und ist ebenfalls mit 1
beantwortet (§15.3).

**F1 — Klick bei K5 (`display_unmodified`, §5)?**
1. Kein Klick bei K5; die Abfrage gibt es nur für K1–K4. B11 bleibt unverändert **(Empfehlung)**
2. Klick auch bei K5: Die Werte stehen im Wortlaut, nur die Form ändert sich (Nachtrag in B11)
3. Klick bei K5 nur, wenn die Quelle JSON oder GML liefert (geringste Änderung der Form); Nachtrag in B11

**F2 — HTML-Antworten (§3.1 Rang 5)?**
1. Nur, wenn der Dienst nichts anderes anbietet. Der Server macht daraus Textzeilen aus Tabellen; HTML geht nie an den
   Browser, ohne Tabelle `info_unparsed` **(Empfehlung)**
2. HTML gar nicht annehmen; solche Dienste bekommen keinen Klick (gezählt)
3. HTML in einem `iframe` mit `sandbox` ohne Rechte und einer CSP, die nichts von außen lädt. Das braucht eine Ausnahme im
   Leitfaden (fremdes Aussehen in der Tafel) und eine Prüfung der Sicherheit

**F3 — `text/plain` ohne Zeilen `name = value`?**
1. Nicht lesbar (`info_unparsed`), gezählt; nach der Zählung entscheidest du neu **(Empfehlung)**
2. Die ersten 12 nicht leeren Zeilen als Werte ohne Namen zeigen

**F4 — Mehrere Features an einer Stelle (§3.2, §7.2)?**
1. `FEATURE_COUNT` 5. Die Zeilen stehen untereinander, und jedes Feature beginnt mit einer Kopfzeile (Layer bzw.
   „Feature 2“). Ein `Pager` blättert durch alle Zeilen, wie bei Vektoren **(Empfehlung)**
2. `FEATURE_COUNT` 1: nur das oberste Feature, wie bei Vektoren
3. `FEATURE_COUNT` 5, eine Seite je Feature

**F5 — Welche Ebene antwortet auf einen Klick (§7.1)?**
1. Die oberste sichtbare Ebene an der Stelle (Vektor mit Treffer oder abfragbares Kartenbild in seiner gezeichneten
   Fläche), genau eine Anfrage, kein Weiterreichen nach unten **(Empfehlung)**
2. Vektor zuerst wie heute, egal wo er liegt, danach das oberste abfragbare Kartenbild
3. Alle abfragbaren Kartenbilder an der Stelle, höchstens 3 Anfragen, Ergebnisse untereinander

**F6 — Abstand zwischen Klicks (§4.3)?**
1. Im Browser höchstens eine Anfrage zugleich und 500 ms Abstand. Im Server je Host 1 s über alle Nutzer, höchstens
   2 s Wartezeit, sonst `429`; je Prozess höchstens 8 zugleich **(Empfehlung)**
2. Nur im Browser; der Server teilt nur Verbindungen und Unterbrecher mit den Kacheln
3. Wie 1, aber 2 s je Host

**F7 — Prüfung, bevor ein Block den Klick anbietet (§6)?**
1. Eine Probeanfrage je Block. Der Klick kommt nur nach bestandener Probe; keine neue Freigabedatei; die Fassung des Bilds
   bleibt unverändert **(Empfehlung)**
2. Ohne Probeanfrage: Klick, sobald die Capabilities ihn nennen
3. Probeanfrage, und die Abfrage gehört zur Fassung: Jeder sichtbare Block wird neu geprüft und neu freigegeben

**F8 — `GetFeatureInfo` auf einem anderen Host als `GetMap` (§2.1)?**
1. Zählen, kein Klick; nach der Zählung entscheidest du neu **(Empfehlung)**
2. Annehmen; der Host kommt mit dem Block in die Allowlist

**F9 — Sichtbare Blöcke, die vor A13 entstanden sind (§2.4)?**
1. Nachprobe im Harvest-Lauf: 2 Anfragen je Block, höchstens 2 000 je Lauf und 500 je Host, danach alle 30 Tage
   **(Empfehlung)**
2. Nur neue und geänderte Blöcke bekommen den Klick

**F10 — Wann wird weitergebaut?**
1. A13a PR 1 bauen, dann `a13-abfragbar`; PR 2 und A13b folgen ohne Schwelle. Die Zahlen bestimmen nur F2, F3 und F8
   neu **(Empfehlung)**
2. Mit Schwelle: Sind weniger als 10 % der sichtbaren WMS abfragbar und lesbar, ruht A13 nach PR 1

**F11 — WMTS (§2.1)?**
1. Nur zählen (`wmts_info`); A13c ruht. Heute sind es 52 WMTS, von denen im Probelauf 38 von 40 kein EPSG:3857 hatten
   (A3 §13) **(Empfehlung)**
2. Gleich mitbauen

**F12 — Werte, die wie Adressen aussehen (§3.2)?**
1. Als Text, nicht klickbar. Ein Link führte den Nutzer an `gateway` vorbei zu einem fremden Host **(Empfehlung)**
2. Klickbar, nur `https`, in einem neuen Fenster mit `rel="noopener noreferrer"`

**F17 — Was zeigt die Tafel, wenn die Route `502` gibt (§7.2, §17.1)? Antwort Otto 05.12.2026: 2.** Die Route nennt keinen Grund (A13 §17.1); der Browser kann „Quelle gab keine Attribute“ und „Netz oder Antwort kaputt“ nur nach Status trennen.
1. Ein Zustand „The source gave no attributes“ mit „Retry“, wie gebaut und wie §7.2
2. Zwei Zustände nach dem, was der Browser weiß: `502` = „The source gave no attributes“, Netzfehler oder Antwort ohne die Form = neuer Text „Attributes could not be loaded“, beide mit „Retry“; kein Eingriff am Backend **(Empfehlung)**
3. Die Route schickt einen Grund im Körper von `502` (neuer PR in A13a); „nicht lesbar“ bekommt dann kein „Retry“

**F18 — Kopfzeilen der Features und Seiten (§7.2)? Antwort Otto 05.12.2026: 3.**
1. Wie gebaut: Die Kopfzeile ist eine fette Zeile über beiden Spalten und zählt als Zeile; eine Seite kann mitten in einem Feature beginnen
2. Die Kopfzeile steht auf einer Folgeseite noch einmal
3. Wie 2, und eine Kopfzeile bleibt nie allein am Ende einer Seite **(Empfehlung)**

## 14. Quellen

**Im Repo [P]:** `CLAUDE.md`; `docs/ENTSCHEIDUNGEN_2026-09-18.md`; `docs/KLAERUNGEN.md` B8, B9, B11, B13;
`docs/adr/0039-alles-anzeigbare-auf-die-karte.md`; `docs/plans/anzeige/a3-kartendienste.md`, `a4-vektor.md`,
`a12-anzeige-in-der-suche.md`; `docs/ui/leitfaden.md`; `docs/lokale-pruefung.md`; `docs/projektplan.md` 1.2, 3.2.

Code (`main`, f7658ad):

- Backend: `backend/earthx/discovery/map_capabilities.py`, `catalog/display_tiles.py`, `catalog/display_store.py`,
  `catalog/display_checks.py`, `catalog/migrations/042_listed_display.sql`, `access/map_images.py`,
  `readers/mapimage.py`, `api/map_image_route.py`, `gateway/policy.py`; `backend/catalog/display_rules.yaml`;
  `backend/tests/fixtures/display/wms-1.3.0.xml`; `.importlinter`; `docker-compose.yml` (`harvest-display`).
- Frontend: `frontend/src/components/MapView.tsx`, `Inspector.tsx`, `FeatureAttributes.tsx`; `frontend/src/mapLayers.ts`,
  `featureAttributes.ts`, `inspectorKind.ts`, `store.ts`, `mapImage.ts`.

**Stand der Technik [S]** (Websuche vom 02.12.2026; Primärtexte der OGC nicht gelesen):

- OGC WMS 1.3.0 (06-042): [portal.ogc.org/files/14416](https://portal.ogc.org/files/14416)
- GeoServer: [WMS reference](https://docs.geoserver.org/main/en/user/services/wms/reference.html),
  [WMS output formats](https://docs.geoserver.org/main/en/user/services/wms/outputformats.html),
  [GetFeatureInfo HTML output](https://docs.geoserver.org/main/en/user/tutorials/GetFeatureInfo/html.html),
  [GetFeatureInfo GeoJSON output](https://geoserver.org/geoserver/en/user/tutorials/GetFeatureInfo/geojson)
- MapServer: [WMS Server](https://mapserver.org/ogc/wms_server.html);
  [mapserver-users, 2015-06, text/plain ohne Attribute](https://lists.osgeo.org/pipermail/mapserver-users/2015-June/077958.html)
- QGIS Server: [Services 2.18](https://docs.qgis.org/2.18/fi/docs/user_manual/working_with_ogc/server/services.html),
  [WMTS 3.44](https://docs.qgis.org/3.44/en/docs/server_manual/services/wmts.html),
  [Issue #19383](https://trac.qgis.org/issues/19383), [Issue #21172](https://issues.qgis.org/issues/21172.pdf)
- Esri: [Customizing a WMS GetFeatureInfo response](https://enterprise.arcgis.com/de/server/11.1/publish-services/windows/customizing-a-wms-getfeatureinfo-response.htm),
  [ArcIMS WMS Connector, GetFeatureInfo](https://webhelp.esri.com/arcims/9.3/General/mergedProjects/wms_connect/wms_connector/get_featureinfo.htm),
  [Community: GeoJSON aus WMS 10.9.1](https://community.esri.com/discussion/1165466/unable-to-output-geojson-from-wms-on-arcgis-server-10-9-1)
- Weitere Implementierungen: [SuperMap WMS 1.3.0 GetFeatureInfo](https://help.supermap.com/iPortal/en/API/WMS/WMS130/GetFeatureInfo/GetFeatureInfo_request.htm),
  [SuperMap WMS 1.1.1](https://help.supermap.com/iPortal/en/API/WMS/WMS111/GetFeatureInfo/GetFeatureInfo_Request.htm),
  [GeoTools GetFeatureInfoRequest](https://docs.geotools.org/latest/javadocs/org/geotools/ows/wms/request/GetFeatureInfoRequest.html),
  [Oracle MapViewer, WMS-Konzepte](https://docs.oracle.com/en/database/oracle/oracle-database/23/jimpv/wms-specification-and-corresponding-map-visualization-component-concepts.html)
- WMTS: [GDAL, Treiber WMTS](https://gdal.org/en/stable/drivers/raster/wmts.html)
- Clients: [OpenLayers, GetFeatureInfo mit gekacheltem WMS](https://openlayers.org/en/latest/examples/getfeatureinfo-tile.html),
  [OpenLayers 2, Format/WMSGetFeatureInfo.js](https://sources.debian.org/src/openlayers/2.11%2Bds1-1/lib/OpenLayers/Format/WMSGetFeatureInfo.js)
- HTML: [MDN, HTMLIFrameElement.srcdoc](https://developer.mozilla.org/docs/Web/API/HTMLIFrameElement/srcdoc),
  [Joshua Rogers, Sandboxing arbitrary HTML](https://joshua.hu/rendering-sandboxing-arbitrary-html-content-iframe-interacting),
  [DOMPurify](https://github.com/cure53/DOMPurify/),
  [Chrome, Sanitizing untrusted HTML](https://developer.chrome.com/docs/modern-web-guidance/guides/security/sanitize-untrusted-html)

## 15. Budget und Abstände an den größten Hosts (nach `a13-bestand`, 03.12.2026)

Auftrag Otto (03.12.2026): prüfen, ob Budget und Abstände je Host aus F6, F7 und F9 zu den größten Hosts passen.

**Grundlage:**
- Zahlen aus §8.1a [M].
- Regeln aus `display_rules.yaml` und dem Code [P]:
  - Probe mit einer Verbindung und 1 s Abstand je Host;
  - 32 Blöcke zugleich (`discovery/display_run.py` `PARALLEL`);
  - `budget_minutes` 60, `max_per_host` 500;
  - Takt, Plätze und Unterbrecher je **Hostname** (`catalog/source_hosts.py` `reserve`, `gateway/slots.py`), nicht je
    Adresse.

### 15.1 Rechnung [A]

| Prüfung | Rechnung | Ergebnis |
|---|---|---|
| F9, größter Host (`kommisdd.dresden.de`, 144) | 144 × 2 Anfragen × 1 s ≈ 290 s | rund 5 min von 60; weit unter `max_per_host` 500 **passt** |
| F9, alle 1 050 sichtbaren | 2 100 Anfragen; über die Hosts verteilt bestimmt der größte die Dauer (Dresden 288 s, `geoserver.digitale-mrn.de` 284 s, `sh.xplanboxcloud.dataport.de` 226 s) | ein Lauf; `info_per_run` 2 000 ≥ 1 050 **passt** |
| F9 mit den 1 728 wartenden | 2 778 Blöcke, höchstens 2 000 je Lauf | zwei Läufe, sobald alle sichtbar sind **passt** |
| F7, 8 statt 7 Anfragen je Eintrag | Grenze je Host im 1-s-Takt = min(500, 3 600 s ÷ Anfragen je Eintrag): bei 7 sind es 514, also 500; bei 8 sind es 450 | Die Grenze sinkt von 500 auf 450 Einträge je Lauf. Die größten sichtbaren Hosts liegen weit darunter. `www.geoportal.rlp.de` aus A3 (6 723 Dienste) braucht 15 statt 14 Läufe. Hinnehmbar; `max_per_host` bleibt 500 |
| Nachprobe und Warteschlange im selben Budget je Host | Die Warteschlange geht vor, die Nachprobe nimmt, was je Host übrig bleibt | Füllt ein Host sein Budget mit neuen Einträgen, kommt seine Nachprobe im nächsten Lauf. Kein Eintrag verliert dadurch einen Versuch **passt** |
| F6, Route mit 1 s je Host über alle Nutzer | Bei Dresden teilen sich 144 Ebenen eine Abfrage je Sekunde. Mit höchstens 2 s Wartezeit stehen bis zu 2 weitere an, die nächste bekommt `429` | Für heute passt es (ein Nutzer, in M6 wenige). Bei vielen Nutzern ist die Grenze eng, weil sie alle Ebenen eines Hosts zusammen trifft. Nachzusehen, wenn M6 Nutzerzahlen hat: Zahl der `429` mit Grund `busy` je Tag, ohne Host, Kennung oder Stelle |
| F6, Kacheln und Abfrage teilen 2 Verbindungen je Host | Ein Kartenausschnitt lädt 12–20 Kacheln; die Abfrage wartet, bis eine Verbindung frei ist, Lesezeit 10 s | **passt** |

### 15.2 Wo es nicht passt: viele Hosts auf einer Adresse

- **Was es ist:** Die Brandenburger `www.geoportal-*.de` sind viele Hostnamen auf derselben Adresse (A3 §15: rund
  2 450 WMS). Unter den 30 größten Hosts in §8.1a sind es 14 mit 163 sichtbaren Blöcken.
- **Nachprobe:** Bei 32 Blöcken zugleich können alle 14 Hosts gleichzeitig an der Reihe sein. Jeder hält seinen
  1-s-Takt, der Server dahinter bekommt aber bis zu 14 Anfragen je Sekunde statt einer.
- **Unterbrecher:** Fällt dieser Server aus, zählt jeder Hostname seine Fehlschläge selbst. Bis alle 14 ruhen, gehen
  bis zu 42 Anfragen an ihn statt 3.
- **Einordnung:** Das Muster ist nicht neu mit A13.
  - Die Prüfung der Kacheln aus A3 belastet dieselbe Adresse seit dem 30.11.2026 stärker: 2 Verbindungen je Host ohne
    Abstand, also bis zu 28 Anfragen zugleich.
  - Die Nachprobe kommt mit 2 Anfragen je Block dazu.
  - Die Klicks betrifft es nur, wenn Nutzer zugleich auf Ebenen verschiedener Gemeinden klicken.
- **Ergebnis:** Die Abstände je Host passen zu den größten Hosts. Für eine Gruppe von Hosts auf einer Adresse halten
  sie die Last nicht, und das gilt schon für A3.

**F13 — Takt für Hosts auf derselben Adresse?** (beantwortet, §15.3)
1. A13 übernimmt die Regel von heute, also je Hostname. Der Lauf zählt zusätzlich, wie viele Hosts und Anfragen im Lauf
   höchstens auf eine Adresse fielen; Adresse und Host erscheinen in der Ausgabe nicht. Dafür gibt `gateway` dem Lauf die
   aufgelöste Adresse je Host, nur im Speicher. Nach der Zahl entscheidest du, ob `gateway` einen Takt je Adresse
   bekommt, als eigene Aufgabe für alle Schritte **(Empfehlung)**
2. Vor A13a eine eigene Aufgabe: `gateway` führt Takt, Plätze und Unterbrecher je aufgelöster Adresse statt je Hostname.
   Das betrifft Probe, Prüfung, Kachelroute und Harvest. Es ist ein Eingriff in ein Sicherheitsmodul und braucht einen
   eigenen Plan
3. Nur die Nachprobe arbeitet Hosts derselben Adresse nacheinander ab; die Prüfung der Kacheln bleibt, wie sie ist

### 15.3 Antwort F13 (Otto, 03.12.2026): 1

- **In A13 bleibt der Takt je Hostname.** Takt, Plätze und Unterbrecher in `gateway` ändern sich mit A13 nicht.
- **Der Lauf zählt die höchste Last je Adresse:**
  - Zahl der Hosts, die im Lauf auf dieselbe aufgelöste Adresse fielen;
  - Zahl der Anfragen an diese Adresse, im ganzen Lauf und in der dichtesten Minute.
  - In `display.json` und `anzeige.md` steht nur der höchste Wert je Zahl. Adresse und Host erscheinen in keiner Ausgabe
    und in keinem Log.
  - Dafür gibt `gateway` dem Lauf die aufgelöste Adresse je Host, nur im Speicher. Sie wird weder gespeichert noch
    ausgegeben.
  - Gebaut in A13a PR 1 (§10), mit Tests für die Zählung und dafür, dass keine Adresse in die Ausgabe kommt.
- **Entscheidung danach:** Nach dem ersten Lauf mit A13 entscheidet Otto anhand der Zahl, ob `gateway` einen Takt je
  Adresse bekommt. Das wäre eine eigene Aufgabe für alle Schritte (Probe, Prüfung, Kachelroute, Abfrage, Harvest).
- **Spätester Zeitpunkt:** vor dem täglichen Harvest auf dem Server (M6-10).
- **Bestätigt (Otto, 03.12.2026, §8.2a):** 23 Hosts auf einer Adresse, 147 Anfragen in der dichtesten Minute; der Takt je Adresse kommt als eigene Aufgabe vor dem Harvest auf dem Server.

---

## 16. Bau von A13a PR 1: geprüfte Texte und Abweichungen vom Plan

### 16.1 Die OGC-Texte (Auftrag Otto, 03.12.2026)

Gelesen wurden WMS 1.3.0 (06-042) und WMS 1.1.1 (01-068r3) als PDF von `docs.ogc.org` [P]. Ergebnis, mit den Stellen:

| Frage | WMS 1.3.0 (06-042) | WMS 1.1.1 (01-068r3) |
|---|---|---|
| Erbt ein Layer `queryable`? | **Ja, und ein eigener Wert ersetzt den geerbten.** §7.2.4.7.1: Die Attribute (darunter `queryable`) können von Kind-Layern „inherited or replaced“ werden; Table 7 in §7.2.4.8: „Attributes listed in Table 6“ = `replace`; §7.4.1: die Operation gilt nur für Layer, für die `queryable="1"` „defined or inherited“ ist. Vorgabe `0` | **Ja, ebenso.** §7.1.4.6: „Each of these attributes can be inherited or replaced by subsidiary layers“, Vorgabe `0`; §7.1.4.6.1; Table 7 (Beginn der Tabelle bei §7.1.4.7). §7.3.1: „defined or inherited (Section 7.1.4.6.1)“ |
| Schreibweise | `0`, `false`, `1`, `true` (Table 6 in §7.2.4.7.1; Schema: `xs:boolean`, Vorgabe `0`) | nur `0` und `1` (Table 6; DTD: `queryable (0 \| 1) "0"`) |
| `EXCEPTIONS` bei `GetFeatureInfo` | nur **`XML`** (§7.4.3.8: „No other values are defined … for the WMS GetFeatureInfo request“; MIME `text/xml`, Annex E.2). `INIMAGE` und `BLANK` gelten nur für `GetMap` (§7.3.3.11) | nur **`application/vnd.ogc.se_xml`** (§7.3.3.9, Vorgabe; „not other values are defined“). Die Bildformen gelten nur für `GetMap` |
| `INFO_FORMAT` | **Pflicht** (§7.4.3.5) | optional (§7.3.3.6) |
| `FEATURE_COUNT` | je **Layer** (§7.4.3.6), Vorgabe 1 | Vorgabe 1 (§7.3.3.7), ohne den Zusatz „je Layer“ |
| Pixel | `I`, `J` (§7.4.3.3) | `X`, `Y` |

Folgen für den Bau [P]:
- Die Annahme aus §1.3 und §2.1 stimmt: `queryable` wird geerbt, ein eigener Wert (auch `0`) ersetzt ihn. Zusätzlich liest der Code `true` und `false` bei 1.3.0.
- Die Abfrage schickt `EXCEPTIONS=XML` (1.3.0) bzw. `EXCEPTIONS=application/vnd.ogc.se_xml` (1.1.1), also den einen Wert, den die Fassung für diese Operation kennt, damit eine Ausnahme als XML kommt und `service_exception` sie erkennt.
- `INFO_FORMAT` hat bei 1.1.1 keine Pflicht; die Abfrage schickt es immer, weil sonst die Antwort nicht lesbar vorhersagbar ist.
- Ein Dienst, dessen Capabilities kein `Format` unter `GetFeatureInfo` nennen, hat nach beiden Fassungen keine Abfrage in einer uns bekannten Form: `info_no_format`.

### 16.2 Abweichungen und Ergänzungen beim Bau

- **F14 = 1: die Leser liegen in `catalog/display_info.py`, nicht in `access/feature_info.py`.** Probe und Route müssen dieselben Leser benutzen, damit besteht, was der Klick zeigt. `discovery` darf `access` nicht importieren (`.importlinter`, `architekturplan.md` 3.1), beide dürfen `catalog`. PR 2 bekommt `access/feature_info.py` nur als dünne Schicht über `readers` und `catalog.display_info`.
- **F15 = 1: die Nachprobe holt eine Kachel.** Die Probeanfrage braucht einen Pixel, der etwas zeigt (§6); ein bestehender Block hat keinen gemerkten. Die Nachprobe holt `GetCapabilities`, bis zu drei Kacheln (Mitte zuerst, bis zur ersten, die etwas zeigt) und die Abfrage: **höchstens 5 statt 2 Anfragen je Block**. Die Grenze je Host rechnet mit 5 (`display_info.REQUESTS_PER_BLOCK`).
- **Neue Blöcke: 8 Anfragen je Eintrag** (`REQUESTS_PER_ENTRY` 7 → 8, Grenze je Host im 1-s-Takt 450). Die Probeanfrage läuft nach bestandener Prüfung mit dem Pixel der Prüfung (`BlockCheck.spot`), mit einer Verbindung und 1 s Abstand.
- **`info_state` bleibt leer, bis die Probeanfrage lief.** `write_block` schreibt Adresse, Ebenen und Format der Abfrage mit; der Zustand `offered` oder `failed` und `info_checked_at` kommen erst mit der Anfrage. Kein Zustand heißt: kein Klick.
- **K5 (`display_unmodified`) wird nicht gefragt** (F1 = 1), weder in der Prüfung noch in der Nachprobe.
- **Ohne Antwort bleibt der Block, wie er war.** `unchecked` (ruhender Host, Zeitüberschreitung, `429`, `5xx`) schreibt nichts, auch kein Datum, und kommt im nächsten Lauf wieder. Eine Verweigerung durch `robots.txt` ist dagegen `failed` mit dem Grund `robots`.
- **Stimmt der Dienst nicht mehr mit dem Block überein** (Layer weg, Bildformat weg, `GetMap` woanders), schreibt die Nachprobe nichts (`layer_changed`, `format_changed`, `address_changed`); die Prüfung des Bilds urteilt.
- **Größe:** PR 1 liegt über dem Richtwert von 400 Zeilen. Es sind drei Teile, die zusammen die Zählung bilden (Probe und Migration, Schritt `info`, Adresslast); die Tests machen den größten Teil aus. Die Zahl steht im PR-Text.

## 17. Bau von A13a PR 2: Abweichungen und Ergänzungen

- **Ein zweiter Reader mit eigener Richtlinie statt eines Parameters je Anfrage.** `Gateway.get` kennt keine Grenze je Anfrage; die Richtlinie gilt je Gateway. Die Route hält deshalb neben dem Reader der Kacheln einen zweiten (`MapImages.info_reader`) mit `max_info_bytes` und 10 s Lesezeit (`readers.mapimage.INFO_READ_TIMEOUT_S`). Beide bauen ihr Gateway mit demselben Koordinator in Postgres: Plätze, Unterbrecher und Takte der Hosts bleiben geteilt (§4.2). Zeilen aus `hosts.yaml` gelten für beide, auch eine längere Lesezeit.
- **Schlüssel des Takts: `<host>.info.invalid`.** `.invalid` ist eine Domain, die es nach RFC 6761 nie gibt; der Schlüssel kann also keinem Host einer Quelle gleichen und liegt in derselben Tabelle `earthx_source_host`, ohne Migration. Die Zeile nennt nur den Host, wie bisher.
- **`429` hat zwei Gründe:** Takt (`rhythm`, `Retry-After` = die Wartezeit, aufgerundet, mindestens 1 s) und Zahl der Abfragen im Prozess (`busy`, `Retry-After: 1`). In beiden Fällen geht nichts an die Quelle. Fällt der Koordinator aus, kommt `502` mit dem Grund `coordinator`, wie bei Kacheln. Kein zweiter Versuch bei `429` der Quelle: sie ist `502` `http_429`.
- **Zu große Antwort:** `ResponseTooLarge` des Gateways wird als Grund `too_large` gemeldet (vorher `gateway`, auch bei Kacheln). Der Grund steht in `Refused.reason` für spätere Zahlen; heute zählt ihn nichts.
- **`servable_block` gibt die Felder der Abfrage nur heraus, wenn** `info_state = 'offered'`, die Stufe `display` ist (K5 nie, F1 = 1) und der Block `map_wms` ist. Eine Quelle, die später `failed` meldet oder deren Lizenz die Stufe senkt, verliert damit den Klick, nicht das Bild.
- **`earthx:display.info`** ist `true` unter denselben Bedingungen und fehlt sonst. Adresse, Ebenen und Format der Abfrage stehen nie im Dokument (B8).
- **Fixtures** liegen unter `backend/tests/fixtures/display/info/` (synthetisch, `example.org`); die Leser prüfen ihre bösartigen Fälle in `tests/catalog/test_display_info.py` mit Texten im Test.
- **Nach dem Review von PR 2 (Subagent `reviewer`, Opus, high):**
  - **Leser unter Last:** Das Muster für `name = value` brauchte bei einer Zeile mit langem Leerraum quadratische Zeit (40 kB: 6,5 s, 1 MB: über eine Stunde, in der Event-Loop). Die Muster der Zeilen sind jetzt auf gestrippte Zeilen und ein Ende mit `.*` bzw. Zeilenende umgestellt, und `read_info` läuft in der Route in einem Thread (`asyncio.to_thread`). Die Probe aus PR 1 benutzt dieselben Leser und hat damit den Fehler ebenfalls verloren.
  - **Zeichensatz:** Ein `charset` wie `utf-7` konnte beim Umkodieren eine Ausnahme werfen (`500` statt `502`). `_in_utf8` fängt `UnicodeError`; die Route macht aus jeder Ausnahme des Lesers `502 info_unparsed`.
  - **Keine Wiederholung, eine Frist:** Der Reader der Abfrage versucht nach `5xx` oder Zeitüberschreitung nicht noch einmal (`retry=False`), sonst unterliefe die Wiederholung den Takt von §4.3. Die ganze Abfrage, das Warten auf den geteilten Takt im Gateway eingeschlossen, darf `INFO_DEADLINE_S` (15 s) dauern; danach `502 timeout`, und der Platz im Prozess ist wieder frei.
  - **`Cache-Control: private`** für die Antwort: Die Stelle eines Klicks gehört in keinen Cache, den Nutzer teilen.
  - **Host der Abfrage:** `servable_block` gibt die Abfrage nur heraus, wenn ihr Host der von `GetMap` ist (F8) — auch wenn eine spätere Änderung der Probe es nicht mehr sichert.
  - **Log:** Der Platzhalter nimmt alles hinter `/info` mit (auch zu viele oder doppelte Segmente); `/information/…` bleibt, wie es ist, und trifft keine Route.

### 17.1 Antworten Ottos zu PR 2 (03.12.2026) und Folgepunkte

- **`a13-abfragbar`:** Otto lässt die Zählung nach dem Merge beider PRs und dem nächsten Harvest laufen (Migration 048 und Nachprobe sind nötig). PR 2 wartet nicht darauf (F10 = 1).
- **8 Anfragen je Eintrag, Grenze 450 je Host:** bleibt.
- **Gründe der Route** (`Refused.reason`) werden weder gezählt noch geloggt; **A13b** entscheidet, ob der Browser einen Grund braucht.
- **`422` statt `404`** für eine Zahl, die keine ist: bleibt (wie bei Kachel und Vektor).
- **Folgepunkte** (Kleinigkeiten des Reviews, bewusst nicht in PR 2):
  1. `422`/`404`: Wollen wir für Kachel, Vektor und Klick gemeinsam `404` für Pfadzahlen, die keine Zahlen sind? FastAPI antwortet `422` und gibt die Eingabe im Körper zurück. Betrifft alle drei Routen, nicht nur den Klick.
  2. Ausdehnung je Kachel statt je Pixel: Ein Klick am Rand einer Kachel, die die Ausdehnung schneidet, geht an die Quelle. Ein Prüfen je Pixel spart nur wenige Anfragen; erst bei Last durch solche Klicks neu bewerten.
  3. `too_large` und die übrigen Gründe werden nicht gezählt (siehe oben, A13b).
  4. Testhilfe: `_shown` in `tests/integration/test_map_image_route.py` wird von `test_map_info_route.py` importiert; bei der nächsten Änderung nach `tests/integration/listed_rows.py` verschieben.

## 18. Bau von A13b: Abweichungen und Antworten

Gebaut nach §7 und den Antworten in §13; das Backend ist unverändert. Neu: `mapImageInfo.ts` (Treffer, Kachel und Pixel, Antwort lesen), `mapImageAsk.ts` (Abstand, eine Abfrage, Abbruch), Zustand und Aktionen im Store, `FeatureAttributes.tsx` mit allen Zuständen, Prüfung gegen die Kacheln der Karte im Browser (`frontend/e2e/map-image-info.cjs`).

- **Abstand:** Der Browser fragt 500 ms nach dem **letzten Klick** (Entprellung). Das schließt den Wortlaut von §4.3 („500 ms nach Beginn der letzten Abfrage“) ein; ein Klick in Folge ersetzt die wartende Abfrage, ein Doppelklick verwirft sie.
- **Begriff:** „WMS“ statt „map image“ in „This WMS is no longer available“, wie der Leitfaden es nennt (§2).
- **Zustände:** `204` und `features: []` = leer; `429` = ausgelastet mit gesperrtem „Retry“ bis `Retry-After`; `404`/`410` = weg, ohne „Retry“; `502`, Netzfehler und Antwort in falscher Form = „The source gave no attributes“ mit „Retry“ (F17).
- **Größe:** rund 1700 geänderte Zeilen, davon rund 1200 Tests und Browser-Check, rund 500 Code, Styles und Dokumente. Der Richtwert von 400 ist damit überschritten (Code etwa 500, Tests 1200); geteilt wurde nicht, weil Treffer, Store und Tafel ohne einander nicht prüfbar sind. Otto liest die Abweichung im PR.
- **Geprüft:** `npx tsc -b`, `npm run lint`, alle Einheitstests des Frontends, `e2e/map-image-info.cjs` (hell und dunkel) samt Gegenprobe, die den Kachelvergleich bricht. Nicht gelaufen: `ruff`, `lint-imports`, `test_module_boundaries.py` (Backend unberührt).
- **Antworten Otto (05.12.2026):** F17 = 2, F18 = 3, die drei Abweichungen angenommen. Umgesetzt: `502` = „The source gave no attributes“ (`refused`); Netzfehler, Antwort ohne die Form und jeder andere Status außer 204, 404, 410, 429 = „Attributes could not be loaded“ (`unavailable`), beide mit „Retry“. Eine Folgeseite wiederholt die Kopfzeile ihres Features, eine Kopfzeile steht nie allein am Seitenende (`headedPages`, mindestens zwei Zeilen je Seite, wo es Kopfzeilen gibt).
- **Browser-Check dazu:** `map-image-info.cjs` prüft `502`, abgebrochenes Netz, Antwort ohne die Form und `503` (je Text und „Retry“) sowie je Seite Kopf am Anfang, keinen am Ende und die Zeilen in der Reihenfolge der Quelle; 6 von 6 Läufen. Eine Gegenprobe für die neuen Prüfungen ist nicht gelaufen.
- **Offen:** nichts.
