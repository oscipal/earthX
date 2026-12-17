# UI-13 — UI-Sammellauf: Suche → Szene → Ansicht

**Stand:** 09.12.2026, Auftrag Otto (vorgezogen, Stufe B, Frontend; Punkt 2 mit Backend-Teil). Nachtrag Otto vom selben Tag: Punkt 10 (Linie der AOI). Plan mit Fragen F1–F11; **Antworten Otto vom 09.12.2026 in §8, alle = 1.**
**Grundlage:** `docs/plans/nach-m4-backlog.md` (Zeilen „UI 1“ bis „UI 5“ vom 30.11.2026, „Suchpanel bei 1280×360“, „Browser-Check `dem-layers.cjs`“), Entscheidungslog 27./28.11.2026 (Kalender), `docs/ui/leitfaden.md`, Vorbild `docs/plans/vp3/ui-12-sammellauf.md`.
**Regeln:** Oberflächentexte nur Englisch, kein Zusatztext, Panels scrollen nie (Ausnahme nur die Seitenleiste rechts), Symbole aus Lucide, Schließen nur mit dem roten x. Wo ein Punkt einer Regel des Leitfadens widerspricht, steht er als Frage da (außer Punkt 4, den Otto als Ausnahme entschieden hat).

## 1. Punkte und Aufteilung

| # | Punkt | PR | Frage |
|---|---|---|---|
| 1 | „Search and area“: Bereiche klar abgrenzen | 1 | F1 |
| 2 | Suche mit Szenennamen ohne Datensatz (Backend-Teil) | 1 | F2, F3 |
| 3 | „Crop to AOI“ blendet die Suchergebnisse ganz aus | 2 | F4 |
| 4 | Aktionen der Ansicht als Panel unten; nach „Crop to AOI“ „Download full scene“ und „Whole scene“ ausgeblendet; „Back to search results“ | 2 | F5, F6 |
| 5 | Suchergebnisse nie im Layer-Manager, immer zuoberst, ausblendbar | 2 | F7 (Widerspruch zum Leitfaden) |
| 6 | Suchpanel bei 1280×360: kein Scrollen | 1 | F8 (nach der Browserprüfung ersetzt, §8) |
| 7 | Kalender der Datumsfelder bei 1280×360 | 1 | F9 |
| 8 | Trefferliste der Szenen in Seiten wie „WMS“ | 2 | F10 |
| 9 | Browser-Check `frontend/e2e/dem-layers.cjs` im schmalen Fenster | 1 und 2 | — (A5) |
| 10 | AOI auf allen Basiskarten gut sichtbar (Nachtrag Otto, 09.12.2026); dieselbe Linie beim Umriss eines K5-WMS | 1 | F11 |

**Schnitt in zwei Draft-PRs:**
- **PR 1 „Suche“:** Punkte 1, 2, 6, 7, 10, dazu der Teil von Punkt 9, der am Suchpanel hängt. Enthält den Backend-Teil von Punkt 2 (Modul `earthx.api`, nur wenn F2 = 1). Richtwert unter 400 Zeilen ohne Tests: Umbau `ControlPanel` und Einklappen etwa 250, Namenssuche Frontend etwa 60, Backend etwa 40, Linie der AOI etwa 30.
- **PR 2 „Szene → Ansicht“:** Punkte 3, 4, 5, 8 und der Rest von Punkt 9. Der Eintrag „Search results“ im Layer-Manager und `ResultsToTop` fallen weg (weniger Zeilen), dazu kommen das Panel der Ansicht unten und die Seiten der Szenen.
- Leitfaden und Log führt jeder PR für seine Punkte nach.

## 2. Ist-Zustand je Punkt

Dateien unter `frontend/src/`, wenn nicht anders genannt. Befunde im Browser am 09.12.2026 auf `main` (Dev-Server mit den Attrappen der Browser-Checks).

**Punkt 1 — Panel „Search and area“** (`components/ControlPanel.tsx`, `ControlPanel`; Symbol in `components/AppRail.tsx`): Kopf mit dem Namen der Plattform und Untertitel (`.brand`), dann im Bereich `.control-scroll` untereinander: „Scene name“ (`SceneNameField`), „Area of interest“ mit Ortssuche, Zeile Point/Rectangle/Polygon, „Clear AOI“ über die ganze Breite (`components/Toolbar.tsx`), Zeile „Upload AOI“/„Last AOI“; „Datasets“ mit `Pager`, „Select multiple datasets“, Kacheln (`DatasetPicker`), „Coverage“/„Hide coverage“; „Acquisition date“. Darunter fest `.control-footer` mit „Advanced search“ und „Search“. Die Gruppen sind nur durch kleine Beschriftungen (`.field-label`) getrennt, gleicher Abstand, keine Linie; die vier Reihen Knöpfe der AOI und die zwei der Datensätze sehen gleich aus. Das macht den Eindruck „durcheinander“.

**Punkt 2 — Szenenname** (`store.ts::findSceneByName`, `api.ts::fetchItem`, `ControlPanel.tsx` `canSearch`):
- Frontend: Mit Text in „Scene name“ ist „Search“ nur mit gewähltem Datensatz frei, sonst gesperrt mit „Choose a dataset to search“. Gesucht wird je gewähltem Datensatz mit `GET /stac/collections/{id}/items/{name}`, also nur der genaue Name. Kein Treffer: Fehler in der Statuszeile (`No scene named "…" in …`), die alten Ergebnisse bleiben (M2-17 F4).
- Backend: Einen Weg „Name in allen Datensätzen“ gibt es nicht als eigene Route. `POST /stac/search` ohne `collections` nimmt alle vollen Einträge (`api/federating_client.py::_dispatch_search`, `_all_collection_ids`) und kennt `ids`; materialisierte Datensätze fragt es in pgstac, föderierte live über `gateway` (`_partition_sources`, `adapters/federated_search.py`). Heute 9 volle Datensätze, davon 2 föderiert (Sentinel-2 L2A, Sentinel-1 GRD). **Kein Test** deckt `ids` ohne `collections` und ohne `bbox`/`datetime` über mehrere Quellen ab; ob der Weg so antwortet, ist ungeprüft. **Der Backend-Teil gehört darum zu dieser Aufgabe** (F2).

**Punkt 3 — „Crop to AOI“** (`components/ViewBar.tsx` im Block unten `components/SelectionBlock.tsx`; `store.ts::enterFocus`): Die Ansicht öffnet sich, die Suchergebnisse bleiben auf der Karte (Umrisse, Quicklooks) und im Panel „Search results“; `ResultsPanel.test.tsx` prüft, dass Liste und Titel bleiben. Der Block unten zeigt in der Ansicht die Zeitleiste und, solange Szenen neben der Ansicht angekreuzt sind, wieder die Knöpfe der Auswahl.

**Punkt 4 — Aktionen der Ansicht** (`components/ViewerControls.tsx`, Abschnitt „Actions“ in der Seitenleiste `components/Inspector.tsx`): „Change image“ (`arrow-left`; `store.ts::changeImage`: nimmt die Ansicht weg, zeigt die Ergebnisse, öffnet ihr Panel), „Process“, „Add to layers“, „Add all to layers“, „Download crop“, „Download full scene“. „Whole scene“ im Processing-Panel (`components/ProcessingPanel.tsx`, `AreaChoice`) ist nach einem Zuschnitt frei. Der Block unten (`SelectionBlock`, `ViewBar`) gehört zur Auswahl in den Suchergebnissen: „Crop to AOI“, „View whole scene“, „Download crop“, „Download full scene“, Process, darunter die Zeitleiste.

**Punkt 5 — Layer-Manager** (`components/LayerManager.tsx`, `ResultsRow`; `resultsEntry.ts`; `components/ResultsToTop.tsx`; Zeichenreihenfolge `mapLayers.ts`, `restackAll`): Ein Eintrag „Search results“ fasst Ergebnisse, Ansicht und Vorschau zusammen, mit Griff, Auge und Pfeilen, und lässt sich unter Layer schieben (`resultsAt`); „Put search results on top of the layers“ (`arrow-up-to-line`) holt ihn zurück. Sein Tooltip nennt den Grund, wenn die Ergebnisse unter ihrer Zoomstufe nichts zeigen (`zoomFloorHint`), und die Notiz einer Pyramide (`overviewNoteOf`). Das Auge gibt es zweimal, hier und im Kopf von „Search results“ (`components/ResultsEye.tsx`). Die Legende reiht die Ansicht „an der Stelle von ‚Search results‘“ ein (`mapLegend.ts`).

**Punkt 6 — Höhe des Suchpanels** (`index.css` `.control-panel`, `.control-scroll` mit `overflow-y: auto`): Das Panel **scrollt**. Gemessen bei 1280×360: Platz 332 px, davon 91 px Fuß, Inhalt 465 px in 241 px sichtbar; „Scene name“ und der Kopf liegen oben außerhalb, darum wirkt „Clear AOI“ abgeschnitten. Auch bei 360×740 läuft es knapp über (577 px Inhalt in 573 px), mit zwei Reihen Datensätzen deutlich.

**Punkt 7 — Kalender** (`components/DateField.tsx`, `popover.ts` `keepWhole`, seit #454): Auf `main` **nicht nachzustellen.** Bei 1280×360 mit Maus steht der Monat neben dem Feld und scrollt nicht (`ui-12-search-panel.cjs`, Teil Kalender grün), ebenso mit Touch bei 1280×360 und 740×360 (eigene Messung mit `hasTouch`, Tage 44 px). Um das Datumsfeld bei 1280×360 überhaupt zu erreichen, muss man heute aber das Panel scrollen (Punkt 6). Siehe F9.

**Punkt 8 — Trefferliste** (`components/ResultsPanel.tsx`, `ResultsList`; `index.css` `.results-list` mit `overflow-y: auto`): Gruppen je Zeitschritt (aufklappbar, eine offen), darin die Szenen; die Liste scrollt. Darunter „More scenes may be available.“ mit „Load more“ bzw. „No more results available.“ und „Clear search results“. Die Liste „WMS“ hat dagegen Seiten (`components/MapImagesList.tsx`, `Pager`, `datasetPages.ts::rowsThatFit`, Nachladen beim Blättern).

**Punkt 9 — `dem-layers.cjs`** (Lauf auf `main`, 09.12.2026, ohne `ONLY`: 1280×800 alles grün; 1280×360 und 360×740 brechen ab, „dem“ bei 1280×360 grün):
- `order` und `ticks` (1280×360, 360×740) und `s2` (1280×360) brechen schon vor „Crop to AOI“ ab: Die Kachel „Sentinel-2 L2A“ steht auf Seite 2 von „Datasets“. Seit der festen Kachel „WMS“ (A12e, 02.12.2026) passen im niedrigen und im schmalen Fenster nur zwei Kacheln auf eine Seite, und der Check blättert nicht.
- `dem` bei 360×740 (nur mit `ONLY`, ohne läuft der Fall schmal gar nicht): bricht bei „Crop to AOI“ ab. Das Panel „Search results“ deckt im schmalen Fenster die ganze Karte und damit den Block unten mit „Crop to AOI“ (Leitfaden §9: unter 900 px deckt ein offenes Panel die Karte). Ein Nutzer schließt das Panel über sein Symbol; der Check tut es nicht.

**Punkt 10 — Linie der AOI** (`mapLayers.ts`, `ensureBaseLayers` und `AOI_LINE_PAINT`): Strich `#19e0ff` (derselbe Wert wie `--accent`), 1.6 px, gestrichelt `[3, 2]` (`aoi-line`); Füllung `#19e0ff` mit Deckkraft 0.06 (`aoi-fill`); AOI „Point“ als Kreis `#19e0ff`, Radius 5, mit dunklem Rand `#04070a` 1.5 px (`aoi-point`). Der Umriss eines K5-WMS (`display_unmodified`, A12 F6) nimmt dieselbe `AOI_LINE_PAINT` (`mapLayers.ts`, Ebene `outlineLyr`). Beim Zeichnen gelten die Vorgaben von terra-draw (`components/MapView.tsx`: die Modi bekommen keine eigenen Styles), nicht die Farbe der AOI.
- **Kontrast** (Leuchtdichte nach WCAG, gerechnet): Cyan hat gegen Weiß 1.6:1, gegen fast Weiß 1.4:1, gegen Mittelgrau 2.8:1, gegen Grau einer Stadt 2.1:1, gegen Wüste 1.4:1; erst ab einem Hintergrund dunkler als relative Leuchtdichte 0.17 erreicht es 3:1 (dunkle Karte 12.6:1, dunkles Wasser 10.4:1). Damit verfehlt die heutige Linie 3:1 auf „Grey“ und „Streets“, auf „Outlines“ hell und überall, wo das Satellitenbild hell oder mittel ist (Fels, Siedlung, Acker, Schnee). Die Strichstärke 1.6 px mit Lücken verstärkt das.
- **Beispielpixel der Basiskarten konnte ich nicht messen:** Die Sitzung erreicht `server.arcgisonline.com` (Satellite) und `tiles.openfreemap.org` (Streets, Grey) nicht (Proxy 403); die Hintergründe oben sind darum Beispielfarben, nicht gemessen: `#04070a` und `#ffffff` sind `--map-bg` hinter „Outlines“ (dunkel, hell), die übrigen typische Farben (Schnee `#f2f2f2`, Wasser `#0d1f33`, Wald `#26331f`, Acker `#6b7a45`, Stadt `#8c8c8c`, Wüste `#c9a877`, Mittelgrau `#767676`). Für eine Messung an echten Pixeln fehlt der Zugriff auf diese zwei Hosts in der Cloud-Umgebung (F11, letzter Satz).

**Nebenbefund:** `frontend/e2e/ui-12-search-panel.cjs` scheitert auf `main` in jedem Fenster an Punkt 7 von UI-12: Der Data catalogue fragt beim Öffnen erst ohne `entry` und dann zweimal mit `entry=full` (der Check erwartet nur `full`). Der Teil zu „Add dataset“ ist veraltet oder das Frontend fragt einmal zu viel; das klärt PR 1, weil es denselben Check anfasst.

## 3. Vorschläge (Skizzen in Worten)

**Punkt 1 (F1 = 1):** Das Panel hat vier Abschnitte, jeder mit Überschrift in Großbuchstaben (wie heute die Beschriftungen) und einer feinen Linie (`--line-soft`) darüber, gleicher Abstand zwischen den Abschnitten, größer als innerhalb:
- **Scene name** — das Feld.
- **Area of interest** — Ortssuche; Reihe Point · Rectangle · Polygon; Reihe Upload AOI · Last AOI · Clear AOI (drei gleich breite Knöpfe, „Clear AOI“ rückt aus seiner eigenen Reihe, spart eine Reihe).
- **Datasets** — Überschrift mit `Pager` und „Select multiple datasets“ wie heute, Kacheln, „Coverage“ · „Hide coverage“.
- **Acquisition date** — die zwei Felder.
- Fuß wie heute: „Advanced search“ über „Search“.

**Punkt 2 (F2 = 1, F3 = 1):** Mit Text in „Scene name“ und ohne gewählten Datensatz ist „Search“ frei. Gesucht wird mit einer Anfrage `POST /stac/search` mit `ids: [name]`, ohne `collections`, AOI und Datum. Jeder Datensatz mit dem Namen bekommt in „Search results“ seinen Abschnitt im Umschalter wie heute bei mehreren gewählten Datensätzen; der erste ist offen. Mit gewählten Datensätzen sucht der Name wie heute nur in ihnen. Ein Datensatz, dessen Quelle nicht antwortet, bekommt die Notiz in seinem Abschnitt wie heute, die übrigen Treffer bleiben. Backend: Tests für `ids` ohne `collections` (materialisiert und föderiert gemischt, ohne `bbox` und `datetime`, ein Treffer, mehrere, keiner, ungültiger Name, eine Quelle fällt aus); was dabei nicht antwortet, wird im Modul `earthx.api` behoben. Höchstens ein Name je Anfrage aus dieser Suche; föderierte Quellen nur über `gateway`.

**Punkt 3 (F4 = 1):** „Crop to AOI“ und „View whole scene“ öffnen die Ansicht und blenden die Suchergebnisse ganz aus: keine Umrisse und Quicklooks auf der Karte, das Panel „Search results“ geht zu, der Block der Auswahl unten wird zum Panel der Ansicht (Punkt 4). Liste, Häkchen, Seite und offene Gruppe bleiben im Speicher. Das Symbol der Ergebnisse in der Leiste öffnet das Panel wieder; ihr Auge steht dann auf „aus“, bis man es einschaltet.

**Punkt 4 (F5 = 1, F6 = 1):** Unten, am Platz des Blocks der Auswahl und mit demselben Bauteil (Griff, gleiche Breite, gleiche Form), steht in der Ansicht eine Reihe:
`← Back to search results` · `Process` · `+ Add to layers` · `+ Add all to layers` · `↓ Download crop` · `↓ Download full scene`
darunter, wo die Ansicht Zeitschritte hat, die Zeitleiste wie heute. Der Abschnitt „Actions“ der Seitenleiste entfällt; dort bleiben Kopf, „Display“ und „Quick processing“. Nach „Crop to AOI“ fehlen „Download full scene“ hier und „Whole scene“ im Processing-Panel (dort steht „AOI only“ allein und gewählt); nach „View whole scene“ sind beide da. „Back to search results“ (Tooltip „Close this view and show the search results“) tut, was „Change image“ heute tut: Die Ansicht geht von der Karte, angeheftete Layer bleiben, die Ergebnisse kommen zurück, ihr Panel geht auf. Kein rotes x am Panel; die Ansicht schließt mit dem x der Seitenleiste. Unter 900 px steht das Panel über dem Blatt der Seitenleiste, die Knöpfe in zwei Reihen zu drei.

**Punkt 5 (F7 = 1):** Der Eintrag „Search results“ und „Put search results on top of the layers“ entfallen. Ergebnisse, Ansicht und Vorschau liegen immer über allen Layern (heute `resultsAt = 0`, fest). Ausblenden mit dem Auge im Kopf von „Search results“ (Ergebnisse) und dem Auge im Kopf der Seitenleiste (Ansicht), wie heute. Der Grund „unter der Zoomstufe“ und die Notiz der Pyramide stehen im Tooltip des Auges im Kopf von „Search results“, in beiden Stufen, solange er gilt. Die Legende zeigt die Ansicht zuoberst.

**Punkt 6 (F8 = 1; nach Ottos Browserprüfung ersetzt, siehe §8):** Das Panel scrollt nie. Die vier Abschnitte aus Punkt 1 klappen über ihren Kopf (Chevron, wie die Legenden im Layer-Manager); reicht die Höhe nicht, klappen sie von unten her von selbst ein, der zuletzt geöffnete zuletzt, der Fuß mit „Search“ nie. Ein eingeklappter Kopf zeigt seinen Wert klein in `--muted` („Acquisition date · 2026-03-15 → 2026-04-01“, „Datasets · 2“, „Area of interest · Rectangle“). Bei geringer Höhe stehen „Advanced search“ und „Search“ nebeneinander (spart etwa 40 px). Rechnung bei 1280×360: Kopf 33 + vier Köpfe etwa 100 + Fuß etwa 50 lässt etwa 150 px für einen offenen Abschnitt; jeder passt allein.

**Punkt 7 (F9 = 1):** Nach Punkt 6 liegt das Datumsfeld ohne Scrollen im Panel; der Kalender behält `keepWhole`. Der Check des Kalenders läuft zusätzlich mit Touch bei 1280×360 und 740×360.

**Punkt 10 (F11 = 1):** Die Linie der AOI wird zweifarbig: ein dunkler Rand `#04070a` von 4 px Breite unter einem Kern in Cyan `#19e0ff` von 2 px, beide durchgehend (keine Striche mehr). Rechnung: Cyan erreicht 3:1 bis zu einem Hintergrund der Leuchtdichte 0.17, der dunkle Rand ab 0.106. Die Bereiche überlappen, also hat **jeder** Hintergrund gegen Kern oder Rand mindestens 3:1, und Kern gegen Rand stehen 12.6:1. Die Füllung bleibt Cyan mit 0.06 (sie trägt keinen Kontrast, die Linie zeigt die Grenze). Der Punkt hat den Rand schon; er wird 2 px statt 1.5 px. Dieselben zwei Ebenen bekommt der Umriss eines K5-WMS, und terra-draw zeichnet beim Zeichnen mit derselben Farbe und Breite. Die Farben kommen aus `tokens.css` (`--accent`, `--map-bg` des dunklen Themas) über eine Stelle im Code, nicht als neues `#hex`. 3D ändert nichts: die Linie liegt auf dem Gelände, ihre Breite bleibt in Pixeln.

**Punkt 8 (F10 = 1):** Wie „WMS“: rechts neben „Scenes by time step“ der `Pager` „‹ 1 / n ›“; eine Seite hat so viele Zeilen, wie ohne Scrollen passen (`rowsThatFit`), Köpfe der Zeitschritte zählen als Zeile. Setzt sich eine offene Gruppe auf der nächsten Seite fort, steht ihr Kopf dort noch einmal, und ein Kopf steht nie allein am Ende einer Seite (dieselbe Regel wie `headedPages` bei „Attributes“). Eine Gruppe aufklappen oder eine Szene auf der Karte wählen springt auf ihre Seite. Wer über die geladenen Szenen hinaus blättert, lädt die nächsten (wie „WMS“); „More scenes may be available.“, „Load more“ und „No more results available.“ entfallen. „Select all …“ und „Clear search results“ bleiben, wo sie sind.

## 4. Auslegungen

- **A1 (Punkt 2):** „Ohne gewählten Datensatz“ heißt: kein Datensatz und keine WMS-Kachel gewählt. Gesucht wird in den vollen Datensätzen der Plattform, nicht in gelisteten Einträgen (sie haben keine Szenen).
- **A2 (Punkt 4):** „Ausgeblendet“ gilt nur für eine auf die AOI zugeschnittene Ansicht. Die Ausnahme von §1 Punkt 5 und §4 des Leitfadens („gesperrt mit Grund statt ausblenden“) wird dort mit Datum und Wortlaut vermerkt.
- **A3 (Punkt 4):** Die übrigen Knöpfe behalten Wortlaut, Symbol, Sperren und Tooltips; nur ihr Ort ändert sich.
- **A4 (Punkt 6):** Der Kopf mit dem Namen der Plattform bleibt; er klappt nicht ein.
- **A5 (Punkt 9):** Das Frontend ist in beiden Befunden richtig (Seiten der Datensätze, Panel deckt im schmalen Fenster die Karte); der Check wird angepasst: Er blättert zur Kachel seines Datensatzes und schließt im schmalen Fenster das Panel „Search results“ über sein Symbol, bevor er „Crop to AOI“ drückt. Dazu folgt er der neuen Bedienung (kein Eintrag „Search results“ im Layer-Manager, Aktionen unten, Ergebnisse nach „Crop to AOI“ aus), und die Fälle „dem“ und „s2“ laufen auch schmal ohne `ONLY`. PR 1 richtet das Blättern, PR 2 den Rest.

## 5. Fragen an Otto

**F1 – Aufbau von „Search and area“ (Punkt 1)**
1. Vier Abschnitte in der heutigen Reihenfolge Scene name · Area of interest · Datasets · Acquisition date, je Überschrift und feine Linie darüber; „Clear AOI“ in die Reihe von „Upload AOI“ und „Last AOI“. **Empfehlung.**
2. Wie 1, aber in der Reihenfolge der Suche: Datasets · Area of interest · Acquisition date, „Scene name“ zuletzt direkt über „Search“ (als zweiter Weg).
3. Wie 1, Abschnitte als Kästen mit Rahmen statt Linien.

**F2 – Wo der Name ohne Datensatz sucht (Punkt 2)**
1. In allen vollen Datensätzen der Plattform, mit einer Anfrage `POST /stac/search` mit `ids`; der Backend-Teil (Tests, nötige Korrekturen in `earthx.api`) ist Teil von PR 1. **Empfehlung.**
2. In allen vollen Datensätzen, aber das Frontend fragt jeden einzeln wie heute (`GET …/items/{name}`, heute 9 Anfragen, mit jedem Datensatz eine mehr); kein Backend.
3. Nur in den Datensätzen in „Search and area“ (den Kacheln), nur Frontend.

**F3 – Kein Treffer (Punkt 2)**
1. Die bisherigen Ergebnisse gehen weg, das Panel „Search results“ ist leer und zu, die Statuszeile meldet `No scene named "<name>"` (ersetzt M2-17 F4). **Empfehlung.**
2. Wie heute: die alten Ergebnisse bleiben, nur die Meldung.

**F4 – Umfang von „ganz ausblenden“ (Punkt 3)**
1. Karte und Panel: Umrisse und Quicklooks aus, Panel „Search results“ zu, Block der Auswahl weg; gilt für „Crop to AOI“ und „View whole scene“. **Empfehlung.**
2. Wie 1, aber nur nach „Crop to AOI“; „View whole scene“ lässt die Ergebnisse stehen.
3. Nur die Karte; das Panel bleibt offen.

**F5 – Wortlaut und Wirkung von „Back to search results“ (Punkt 4)**
1. „Back to search results“ mit `arrow-left`, Tooltip „Close this view and show the search results“; schließt die Ansicht wie heute „Change image“. **Empfehlung.**
2. Wortlaut „Search results“ mit `arrow-left`, Wirkung wie 1.
3. Wortlaut wie 1, aber die Ansicht bleibt offen, die Ergebnisse kommen über sie.

**F6 – Panel der Ansicht unten (Punkt 4)**
1. Am Platz und mit dem Bauteil des Blocks der Auswahl, eine Reihe Knöpfe mit Text, darunter die Zeitleiste; ohne rotes x; unter 900 px über dem Blatt der Seitenleiste in zwei Reihen. **Empfehlung.**
2. Wie 1, aber die Knöpfe nur als Symbole mit Tooltip (eine Reihe auch unter 900 px).
3. Wie 1, mit rotem x, das das Panel ausblendet wie heute beim Block der Auswahl.

**F7 – Suchergebnisse nicht im Layer-Manager (Punkt 5; widerspricht Leitfaden §2 „Search results“, §3 Auge und `arrow-up-to-line`, §4 „Zeilen gleich behandelt“ und Tooltips, §7 `MapLegend`, §9 Zoomstufe)**
1. Eintrag und „Put search results on top of the layers“ entfallen; Ergebnisse, Ansicht und Vorschau immer zuoberst; Grund der Zoomstufe und Notiz der Pyramide im Tooltip des Auges im Kopf von „Search results“; Leitfaden an allen fünf Stellen nachgeführt. **Empfehlung.**
2. Wie 1, aber der Grund der Zoomstufe als Meldung in der Statuszeile, solange er gilt.

**F8 – Suchpanel scrollt nie (Punkt 6)** — *nach Ottos Browserprüfung von #548 ersetzt, siehe §8.*
1. Abschnitte klappen über ihren Kopf, bei Platzmangel von unten her von selbst; eingeklappt mit ihrem Wert im Kopf; bei geringer Höhe „Advanced search“ und „Search“ nebeneinander. **Empfehlung.**
2. Wie 1, aber ohne Wert im eingeklappten Kopf.
3. Breites, niedriges Fenster (ab 900 px): zwei Spalten (680 px), Scene name und AOI links, Datensätze, Datum und Fuß rechts; darunter wie 1.

**F9 – Kalender (Punkt 7)**
1. Als erledigt führen (#454); was bei 1280×360 stört, war das Scrollen des Panels (Punkt 6). Der Check bekommt die Fälle mit Touch dazu. **Empfehlung.**
2. Es scrollt bei dir trotzdem: dann bitte Browser, Zoom und ob Touch; der Punkt bleibt bis dahin angehalten.

**F10 – Seiten der Szenen (Punkt 8)**
1. Wie „WMS“: `Pager`, Zeilen nach Platz, Kopf eines Zeitschritts auf der Folgeseite wiederholt, Nachladen beim Blättern; „Load more“ und seine zwei Texte entfallen. **Empfehlung.**
2. Seiten wie 1, aber „Load more“ bleibt als Knopf unter der Liste.

**F11 – Linie der AOI (Punkt 10)**
1. Kern Cyan 2 px über dunklem Rand 4 px, durchgehend; Füllung wie heute; gleich beim Umriss eines K5-WMS und beim Zeichnen. Jeder Hintergrund hat gegen Kern oder Rand mindestens 3:1. **Empfehlung.**
2. Wie 1, aber Kern Weiß statt Cyan (gegen den Rand 20:1, gegen helle Flächen trägt der Rand); die AOI verliert ihre Farbe.
3. Eine Farbe ohne Rand, die je Basiskarte und Thema wechselt (Cyan auf dunklen, dunkles Blau auf hellen Karten); auf dem Satellitenbild mit mittleren Tönen bleibt sie unter 3:1.

Sollen die Werte an echten Pixeln belegt werden, braucht die Cloud-Umgebung Zugriff auf `server.arcgisonline.com` und `tiles.openfreemap.org`; sonst misst der Browser-Check von PR 1 nur gegen die Hintergründe aus §2 und gegen `--map-bg` (Antwort: so, §8).

## 6. Nicht im Umfang

- „Sieben Browser-Checks nur in der Cloud-Umgebung rot“ (Backlog, „UI-Sammellauf“) steht nicht im Auftrag und bleibt offen.

## 7. Prüfungen

**In der Sitzung, je PR** (nie zwei Läufe gleichzeitig): `npx tsc -b --pretty false`, `npm run lint`, `npx vitest run` (frontend); Browser-Checks bei 1280×800, 1280×360 und 360×740, hell und dunkel: `dem-layers.cjs`, `ui-12-search-panel.cjs`, `ui-12-layout.cjs`, `narrow-windows.cjs`, `dataset-pages.cjs`, `advanced-search.cjs`, `within-aoi.cjs`, `map-images-search.cjs` (PR 1); `dem-layers.cjs`, `selection-block.cjs`, `layer-rows.cjs`, `layer-order.cjs`, `layer-tooltips.cjs`, `results-layer.cjs`, `map-legend.cjs`, `many-scenes.cjs`, `group-heads.cjs`, `process-crop.cjs`, `view-steps.cjs` (PR 2); neu `ui-13-search-panel.cjs` (Punkte 1, 2, 6, 7, 10: Kontrast der Linie an Pixeln der Karte) und `ui-13-view.cjs` (Punkte 3, 4, 5, 8). Mit Backend (PR 1, F2 = 1): Tests von `backend/tests/integration/test_api_federating.py` und der neuen Tests, `test_module_boundaries.py`, `ruff check backend`, `lint-imports --config .importlinter` mit `PYTHONPATH=backend`.

**Ottos Browserprüfung nach dem Bau** (je Fenster 1920×1080, 1280×360, 360×740, hell und dunkel):
1. „Search and area“ öffnen: vier Abschnitte mit Linien, alle offen, „Clear AOI“ und der Kopf ganz zu sehen; bei 1920×1080, 1536×864, 1366×768, 1280×720 und 360×740 kein Scrollbalken, „Datasets“ mit so vielen Reihen, wie passen; bei 1280×360 darf das Panel scrollen, „Datasets“ hat mindestens eine Reihe.
2. Ohne Datensatz einen Szenennamen eingeben (z. B. eine Sentinel-2-Szene) und „Search“: Treffer im passenden Datensatz; ein erfundener Name: keine Ergebnisse, Meldung unten.
3. Datumsfeld: Kalender ganz, ohne Scrollen.
4. Suchen, Szene ankreuzen, Seiten der Trefferliste blättern (bis über die geladenen hinaus).
5. „Crop to AOI“: Ergebnisse und ihr Panel weg, unten das Panel der Ansicht ohne „Download full scene“; „Process“: kein „Whole scene“.
6. „Back to search results“: Ansicht weg, Ergebnisse und Panel zurück.
7. „View whole scene“: „Download full scene“ und „Whole scene“ da.
8. Layer-Manager: kein Eintrag „Search results“; einen Layer anheften: Ergebnisse liegen darüber; Auge im Kopf von „Search results“ blendet sie aus und ein.
9. AOI zeichnen und auf dem Satellitenbild, einer hellen und einer dunklen Basiskarte („Grey“, „Outlines“ hell und dunkel) und in 3D ansehen: die Linie ist überall klar zu sehen, auch über hellem Fels, Schnee und Siedlung; ein K5-WMS zeigt seinen Umriss in derselben Linie. Die echte Sichtbarkeit beurteilt Otto; der Browser-Check prüft nur gegen die Beispielfarben aus §2.

## 8. Antworten Otto (09.12.2026)

- **F1–F11 = 1.** Gebaut wird nach den Empfehlungen in §3, PR 1 zuerst, PR 2 auf PR 1 aufbauend.
- **F7:** Leitfaden §2, §3, §4, §7 und §9 im selben PR (PR 2) nachführen; die Ausnahme von „gesperrt mit Grund statt ausblenden“ (Punkt 4) mit Datum und „Otto 09.12.“.
- **F11 / Punkt 10:** Keine Messung an echten Kacheln, keine Änderung der erlaubten Hosts. Der Browser-Check prüft gegen die Beispielfarben aus §2; die echte Sichtbarkeit beurteilt Otto (§7, Schritt 9).
- **Nebenbefund `ui-12-search-panel.cjs`:** In PR 1 mit beheben, wenn es am Check liegt; liegt es am Frontend, im Bericht melden.
- **Vorrang Punkte 3 und 4 (Otto, 09.12.2026):** Punkte 3 und 4 kommen als eigener PR 2a auf PR 1 vorweg; Punkte 5, 8 und der Rest von 9 folgen in PR 2b. Die Leitfaden-Stellen von Punkt 4 (§1, §2, §3, §4, §7, §9, §10) führt PR 2a nach, die von F7 (Punkt 5) PR 2b.
- **Schmales Fenster (Otto, 09.12.2026, Rückfrage beim Bau von PR 2a):** Bei 360×740 ist über dem Blatt der Seitenleiste nur etwa 226×200 px Platz; sechs Aktionen in zwei Reihen und die Zeitleiste bräuchten etwa 265 px und deckten „Zoom to selection“. Unter 900 px stehen die Aktionen darum oben im Blatt unter seinem Kopf, zwei Reihen zu drei, das Symbol über dem Text; der Block über dem Blatt behält die Zeitleiste, solange die Ergebnisse gezeigt werden (ändert F6 für schmale Fenster).
- **Browserprüfung von #549 (Otto, 10.12.2026):** (1) Nach „Crop to AOI“ fällt im Processing-Panel die Zeile „Area“ ganz weg; „AOI only“ allein ist keine Wahl. (2) Der Griff des Panels unten liegt zu nah an den Knöpfen: Er bekommt einen eigenen Kopf wie der Block mit dem x. (3) Hält die Ansicht mehrere Szenen oder Datensätze, stehen in der zweiten Reihe des Panels unten ein Dropdown der Datensätze und eine Zeitleiste der Bilder. Rückfragen, alle wie empfohlen: Dropdown und Pfeile fallen im Kopf der Seitenleiste weg (dort bleibt das Datum); die Zeitleiste ist dieselbe wie die der Ergebnisse, mit Play; in einer Ansicht erscheint die Zeitleiste der Überflüge der Ergebnisse nie; unter 900 px steht die zweite Reihe im Block über dem Blatt, die Aktionen bleiben oben im Blatt. Danach: Die Zeitleiste der zweiten Reihe darf niedriger sein; mit der Maus ist sie jetzt 59 statt 87 px hoch.
- **Browserprüfung von #548 (Otto, 09.12.2026), F8 ersetzt:** Einklappen gefällt nicht; alle Abschnitte immer offen und klar getrennt (Linie, Überschrift). Bei den Standardgrößen 1920×1080, 1536×864, 1366×768, 1280×720 und 360×740 scrollt das Panel nicht; Platz schafft „Datasets“ mit so vielen Datensätzen je Seite, wie in die verbleibende Höhe passen, der Rest auf weiteren Seiten (Seitenpfeile wie heute). Nur kleinere Fenster (z. B. 1280×360, 740×360) dürfen scrollen, mit mindestens einer Reihe Datensätze je Seite. Im Leitfaden als Ausnahme von „Panels scrollen nie“ mit der Liste der Größen. Frage 1 entfällt; die halbierten Abstände unter 480 px nur, wenn noch nötig. Browser-Checks auf allen fünf Standardgrößen: Panel ohne Scrollbalken.

## 9. Stand PR 1 (09.12.2026)

- Gebaut: Punkte 1, 2, 6, 7 (nur Check), 10 und das Blättern aus Punkt 9; PR 2 (Punkte 3, 4, 5, 8, Rest von 9) folgt auf PR 1.
- **Nach der Browserprüfung (F8 ersetzt, §8):** Kein Einklappen mehr; die Abschnitte sind immer offen, `panelSections.ts` und der Wert im eingeklappten Kopf sind weg. Bei 1280×720 bleiben unter dem letzten Abschnitt weniger als eine Reihe Kacheln frei; die halbierten Abstände unter 480 px Höhe und „Advanced search“ neben „Search“ sind darum nicht mehr nötig und entfallen. Gemessen mit `ui-13-search-panel.cjs` bei allen fünf Standardgrößen und bei 1280×360 und 740×360, hell und dunkel.
- **Nebenbefund `ui-12-search-panel.cjs`:** lag am Check. Die Anfrage ohne `entry` stellt die Gruppe „WMS“ (`display: ['wms']`), die „Addable only“ absichtlich nicht filtert (A12e F5). Der Check zählt jetzt nur die Anfragen der Datensätze.
- **#548 Frage 1 = 2 (Otto, 09.12.2026):** entfällt mit der Browserprüfung (kein Einklappen).

## 10. Stand PR 2a (09.12.2026)

- Gebaut: Punkte 3 und 4 (F4, F5, F6 mit dem schmalen Fenster aus §8), dazu die Browserprüfung von #549 (§8).
- **Auslegungen:** Die Häkchen bleiben nach „Crop to AOI“; das rote x der Seitenleiste lässt die Ergebnisse ausgeblendet, nur „Back to search results“ zeigt sie wieder. „Whole scene“ fehlt nur in der zugeschnittenen Ansicht der Suche; die Einstellungen einer angehefteten Zuschnitt-Ebene behalten es gesperrt mit Grund. In einer Ansicht steht die Zeitleiste der Überflüge der Ergebnisse nie; an ihrer Stelle die Zeitleiste der Bilder der Ansicht (§8, Browserprüfung von #549). Play der Bilder geht im Takt der Zeitleiste der Ergebnisse (1,4 s) reihum, ohne wie dort zu warten, bis das nächste Bild geladen ist. Nach „Crop to AOI“ teilen sich die fünf Knöpfe die Breite des Blocks.
- **Nachträge Otto (10.12.2026):** (1) Nach „Add to layers“ steht im Knopf ein Häkchen statt des Plus, er wird grün. (2) Ein zweiter Druck nimmt die Ebene ohne Rückfrage wieder heraus. (3) Ein Look aus „Quick processing“ gibt eine Ebene wie ohne (nicht mehr nur den Index, UI-03d). (4) Was in der Ansicht angewandt wird, während das Bild eine Ebene ist, geht in diese Ebene. (5) „Add all to layers“ fügt ein Bild, das schon eine Ebene ist, nicht noch einmal hinzu. **Auslegungen:** Der Knopf ist grün, solange die Ebene des gezeigten Bilds da ist und die Ansicht offen; ein anderes Bild zeigt sein eigenes Plus oder Häkchen. „Add all to layers“ wird grün, wenn alle Bilder ihre Ebene haben, und nimmt dann mit einem Druck alle heraus. „Angewandt“ heißt alles, was den Look eines Bilds ändert („Apply“, „Apply to all“, „Save“, „Quick processing“, „Enhance contrast“), nicht Felder ohne „Apply“ und nicht die Deckkraft. Auch die Kopie einer Ebene mit Index („Add current view to layers“) ist eine normale Ebene. Der Download einer solchen Ebene bietet die Bänder und, wo es geht, den Index.
- Offen für PR 2b: Punkte 5 und 8, der Rest von Punkt 9 (`dem-layers.cjs` ohne Eintrag „Search results“).

## 11. Stand PR 2b (10.12.2026, Punkt 8 geändert 17.12.2026)

- Gebaut: Punkte 5 (F7) und 8 und der Rest von Punkt 9. **Änderung Otto (17.12.2026) zu Punkt 8:** Die Trefferliste scrollt wieder, keine Seiten (F10 entfällt); am Ende der Liste laden die nächsten Szenen von selbst nach, ohne „Load more“; der Kopf der Gruppe bleibt beim Scrollen oben. Ausnahme von „Panels scrollen nie“ im Leitfaden, „Otto 17.12.“.
- **Punkt 5:** Der Eintrag „Search results“ im Layer-Manager, seine Pfeile und sein Griff, `resultsAt` und „Put search results on top of the layers“ (`arrow-up-to-line`) entfallen; die Ergebnisse liegen immer über allen Layern, nur die Ansicht gewählter WMS liegt darüber wie bisher. ▲, ▼ und der Griff verschieben nur Layer (`layerOrder.ts`). Der Tooltip des Auges im Kopf von „Search results“ nennt nach dem, was ein Klick tut, den Grund „unter der Zoomstufe“ (dann in beiden Stufen) und die Notiz einer Pyramide.
- **Punkt 8 (17.12.):** Die Seiten (`scenePages.ts`, `Pager`) sind wieder heraus, die Liste scrollt wie vor PR 2b. Der Kopf des offenen Zeitschritts bleibt oben stehen; das konnte die Liste schon (NM4-09, `position: sticky`), es kostete nichts. Neu ist nur das Ende der Liste (`LoadOnScroll` in `ResultsPanel.tsx`): Hat die Quelle mehr Szenen, lädt es die nächsten („Loading…“), sobald man an ihm scrollt, das Mausrad dreht oder wischt. „Load more“, „More scenes may be available.“ und „No more results available.“ entfallen; ein Fehler beim Nachladen steht am Ende der Liste und hält das Nachladen an.
- **Punkt 9:** `dem-layers.cjs` sucht keine Zeile „Search results“ mehr, und läuft jetzt auch im schmalen Fenster (360×740): Die Ergebnisse schließt er vor „Crop to AOI“ über die Leiste, das Blatt der Ansicht klappt er zum Zählen ein. `group-heads.cjs` (angeheftete Köpfe, NM4-09) bleibt und prüft das Ende nur noch auf Erreichbarkeit; `ui-13-scene-pages.cjs` prüft die scrollende Liste (keine Seiten, kein „Load more“, Kopf oben, Nachladen am Ende einmal je Token). `within-aoi.cjs` und `large-selection.cjs` laden über das Ende der Liste statt über „Load more“. Zwei Checks, die #549 im schmalen Fenster gebrochen hatte, sind dort angepasst (`results-layer.cjs` klappt das Blatt ein, `band-look.cjs` holt das Histogramm in Sicht); sie fehlten in meiner Prüfliste von #549.
- **Auslegungen (17.12.):** Nachgeladen wird nur auf eine Geste am Ende (Scrollen, Mausrad nach unten, Wischen), nicht schon, weil das Ende zu sehen ist. Sonst ginge eine kurze Liste nach „Stop“ (Wolkengrenze in der AOI, Otto 31.10.2026) sofort von selbst weiter; so geht sie erst weiter, wenn man am Ende weiterscrollt. Eine kurze Liste, die nicht scrollt, lädt mit Mausrad oder Wischen, mit der Tastatur allein nicht. Während eine Suche mit Wolkengrenze in der AOI von selbst weiterfragt (DS-03b), lädt das Ende nicht.
