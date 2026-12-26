# UI-14 — UI-Sammellauf nach M6-39

**Stand:** 25.12.2026, Auftrag Otto (Stufe B, Frontend; die Punkte 9 und 12 haben einen Backend-Teil). Plan mit den
Fragen U1–U27 in §5, **noch nichts gebaut**. Nachtrag Otto vom 26.12.2026 (aus der Gesamtprobe M5-48): Punkt 17
(„Download crop“, wenn nur der Job geht; Fragen U23–U27).
**Bau erst nach dem Merge des WMS-Rückbaus der A-Reihe** (Otto 25.12.2026: WMS fällt ganz raus). Bis dahin gibt es
keinen Bau-PR. Der Rückbau fasst dieselben Bauteile an wie UI-14 (`MapLegend.tsx`, `mapLegend.ts`, `Inspector.tsx`,
`ResultsPanel.tsx`, `ControlPanel.tsx`, `DataCatalogue.tsx`, `LayerManager.tsx`, `mapLayers.ts`, `store.ts`; 28 Dateien
nennen heute `mapImage`). Die Ist-Befunde in §2 sind daher nach dem Rückbau noch einmal kurz zu prüfen (§7, Schritt 0).
**Grundlage:** `docs/ui/leitfaden.md` sowie die Vorbilder `docs/plans/vp3/ui-12-sammellauf.md` und
`docs/plans/vp3/ui-13-sammellauf.md`. Außerdem `docs/plans/m6/m6-39-ebenen-nach-reload.md` §11.4 (Punkt 16),
`docs/plans/m5/m5-69-punkt-als-punkt.md` (Punkt 9), `docs/plans/anzeige/a14-raster-dateien.md` F-A14b-4 (Punkt 12),
`docs/plans/anzeige/a21f-statistik-at-eu.md` §5.2 Nr. 3 (Grenze zu A21f) und
`docs/plans/anzeige/a27-download-gelisteter-raster.md` (Grenze zu A27; Punkt 17 baut auf A27 PR 2 und auf M5-48 PR 2,
[#620](https://github.com/oscipal/earthX/pull/620), auf; A27 PR 2 ist gemergt, #620 noch offen, der Bau wartet auf ihn).
**Regeln:** Oberflächentexte nur Englisch, kein Zusatztext, Symbole aus `icons.ts`, Schließen nur mit dem roten x.
Wo ein Punkt einer Regel des Leitfadens oder einem Dokument höheren Rangs widerspricht, steht das als Frage da.

Belegstufen: **P** am Quelltext gelesen (`main` bei `53d6ea6`), **A** eigene Ableitung. In dieser Sitzung habe ich
nichts im Browser gemessen. Wo eine Zahl fehlt, misst der Bau-PR sie zuerst (§7).

## 1. Punkte und Aufteilung

| # | Punkt | PR | Fragen |
|---|---|---|---|
| 1 | Panels unten überlappen nie; fester Platz auf einer Ebene mit „Legend“ | 1 | U1, U2 |
| 2 | Legende verschiebbar (Grenzen, Ort merken, Rückweg) | 1 | U3, U4 |
| 3 | Seitenleiste rechts scrollt bei den Standardgrößen nie: Stufen kleinerer Bauteile bis zu einer Untergrenze | 1 | U5, U6, U7 |
| 4 | „Search and area“ ebenso, links und rechts dieselben Stufen | 1 | U5, U6 |
| 5 | Layer löschen: „Remove“ vorausgewählt, Enter bestätigt, Esc = „Cancel“ | 1 | U8 |
| 7 | Outlines als Overlay über jeder Basiskarte | 2 | U9 |
| 8 | Vorschaubilder in „Settings“ (Basiskarten, Overlays, Projektionen) | 2 | U10, U11 |
| 9 | AOI „Point“ entfernen (Frontend, gespeicherte Stände, Backend M5-69, Leitfaden, Checks) | 2 | U12, U13, U14 |
| 11 | „Show on map“ → „Add to layers“ mit grünem Haken | 2 | U15 |
| 12 | „Apply“ für Raster gelisteter Einträge, Legende folgt der Farbskala | 2 | U16, U17 |
| 13 | Leere Suche nennt die AOI, optional (i) | 1 | U18 |
| 14 | Offenes Schloss deutlicher offen | 1 | U19 |
| 15 | „Add preview to layers“ entfernen | 1 | — |
| 16 | Kein „Stop“ bei der Prüfung in der AOI; wie eine lange Prüfung endet | 1 | U20 |
| 17 | „Download crop“, wenn nur der Job geht: „Start job and download“, kein gesperrtes „Download“ ohne Grund (Nachtrag 26.12.) | 1 | U23–U27 |
| — | Schnitt und Umfang der zwei PRs | — | U21, U22 |

Die Punkte 6 und 10 kommen im Auftrag nicht vor. Die Nummern folgen dem Auftrag.

**Schnitt in zwei Draft-PRs (Vorschlag, U21):**
- **PR 1 „Layout“** (Branch `claude/kind-planck-cyo8rx`) umfasst die Punkte 1–5 und 13–17. Es ist nur Frontend:
  Ebene unten, Legende, Stufen, Rückfragen und Download-Dialog, Texte, Schloss und zwei Rückbauten. PR 1 beginnt erst,
  wenn #620 gemergt ist (Punkt 17). Grobe Schätzung ohne Tests:

  | Teil | Zeilen |
  |---|---|
  | Ebene unten und Legende | 200 |
  | Stufen | 120 |
  | Punkte 5, 13, 14 | zusammen 30 |
  | Punkt 17 | 130 |
  | Rückbau 15 und 16 | −120 |

- **PR 2 „Karte und Einträge“** (zweiter Branch `claude/ui-14-map-and-entries`) umfasst die Punkte 7, 8, 9, 11 und 12,
  dazu den Backend-Teil von 9 und 12. Grobe Schätzung ohne Tests:

  | Teil | Zeilen |
  |---|---|
  | Overlay Outlines | 60 |
  | Vorschaubilder | 150 |
  | „Add to layers“ | 60 |
  | „Apply“ für Raster, davon Backend 90 | 250 |
  | Rückbau Punkt im Frontend | −250 |
  | Rückbau Punkt im Backend | −350 |

  Ohne die Löschungen liegt PR 2 bei rund 520 Zeilen und damit über dem Richtwert, darum U22.
- Leitfaden, Entscheidungslog und, wo nötig, der Nachtrag in `ENTSCHEIDUNGEN_2026-09-18.md` (U12) führt jeder PR für
  seine Punkte nach.

## 2. Ist-Zustand je Punkt

Dateien unter `frontend/src/`, wenn nicht anders genannt. Alles **[P]**.

**Punkt 1 — Was unten auf der Karte steht.**
- **Auswahlblock, Panel der Ansicht und Zeitleiste** sind ein Bauteil, `components/SelectionBlock.tsx`. Die Modi
  stehen in `selectionBlockMode.ts`: beim Blättern `ViewBar` und `TimeSlider`, in der Ansicht `ViewActions` und
  `ViewSteps`.
  - Der Block steht in `.overlay.bottom` (`App.tsx` 160–162) und ist in `Draggable id="selection"` gefasst.
  - Seinen Ort merkt sich `bandPositions.ts` nur im Speicher der Sitzung. Er ist frei verschiebbar, `Draggable` hält
    ihn nur 8 px im Fenster.
  - `.bottom` (`index.css` 90–110) steht mittig zwischen der Leiste und `--map-right`, über der Attribution
    (`--attribution-height`), ist höchstens 760 px breit und lässt rechts die Spalte der Kartenknöpfe frei
    (`--map-controls-room`).
- **Die Legende** besteht aus `components/MapLegend.tsx` und `mapLegend.ts::legendPlace`, das `open`, `folded` oder
  `docked` liefert.
  - Sie steht unten links an `--map-left` + 16 px (`index.css` 4803–4846).
  - Sie **weicht nur nach oben aus**: `liftOver()` misst `.preview-badge-dock` und `.overlay.bottom > *`, und wo beide
    sich waagerecht überschneiden, hebt sie sich mit `--legend-lift` darüber. `roomAt()` misst den Platz bis zu den
    Knöpfen oben.
  - `docked` setzt den eingeklappten Titel an das linke Ende der Statuszeile.
- **„Search results“** steht nicht unten, sondern im Dock links (`#dock-results`, 340 px). Unter 900 px deckt das
  Dock die Karte bis zum rechten Rand.
- **Überlappungen heute:** Ein verschobener Auswahlblock kann über der Legende, den Marken (`PreviewBadge`) und unter
  900 px über dem Blatt liegen. Die Legende rückt nur auf, nie zur Seite. Eine Ebene mit festen Plätzen gibt es nicht.
- Prüfungen heute: `e2e/ui-12-layout.cjs` (nichts deckt sich gegenseitig, ohne verschobenen Block), `map-legend.cjs`,
  `selection-block.cjs`, `ui-13-view.cjs`.

**Punkt 2 — Legende verschieben:** Die Legende ist nicht verschiebbar. `legendStore.ts` hält nur Wahl, eingeklappt und
verborgen, alles im Speicher. Es gibt keinen Schlüssel im `localStorage` für Orte von Panels. Das einzige Bauteil zum
Ziehen ist `Draggable.tsx`.

**Punkt 3 — Seitenleiste rechts:**
- Aufbau: `components/Inspector.tsx`, `index.css` 525–595; 320 px breit, Kopf fest, `.insp-body` mit
  `overflow-y: auto`.
- Einzige Anpassung ist `useQuickRows` (`inspectorFit.ts`): Solange der Körper überläuft, verliert „Quick processing“
  je Seite eine Reihe, bis auf eine.
- Keine Medienabfrage nach der Höhe, keine Stufen.
- Unter 900 px ist die Seitenleiste ein Blatt von unten, höchstens 55 % der Karte, und scrollt.
- Abschnitte der Ansicht: „Display“, „Quick processing“, „Actions“ (`ViewerControls.tsx`). Beim Ergebnis „Display“ und
  „Actions“ (`ResultControls.tsx`). Dazu `FeatureAttributes`.
- Der Leitfaden §9 erlaubt das Scrollen ausdrücklich („Die Seitenleiste darf scrollen“, Otto 25.11.2026, UI-12 F3).
  Punkt 3 hebt diese Ausnahme für die Standardgrößen auf.

**Punkt 4 — „Search and area“:**
- `.control-body` hat `overflow-y: auto`. Einziger Hebel sind die Seiten von „Datasets“ (`datasetPages.ts::rowsThatFit`,
  gemessen, mindestens eine Reihe).
- Leitfaden §9: kein Scrollen bei 1920×1080, 1536×864, 1366×768, 1280×720 und 360×740 (geprüft in
  `e2e/ui-13-search-panel.cjs`). Darunter dürfen die Abschnitte scrollen.

**Größen der Bauteile heute:** Steuerhöhe 28 px (`--control-height`), klein 22 px (`--control-height-sm`), Touch 44 px
(`--control-height-touch`). Schriftgrade 10, 11, 12, 13, 15 und 17 px, Abstände 2–32 px (`tokens.css`). Einziger
Schalter ist `@media (pointer: coarse), (max-width: 899px)`, der die Steuerhöhe auf 44 px setzt.

**Punkt 5 — Rückfrage beim Löschen:** `components/RemoveLayerButton.tsx`, `RemoveDialog`.
- Titel „Remove this layer?“, Knöpfe „Cancel“ und „Remove“ (`btn danger`).
- Der Fokus liegt beim Öffnen **absichtlich auf „Cancel“** (Kommentar: „so that a slip of the Enter key removes
  nothing“; Test in `RemoveLayer.test.tsx`). Enter löst den Knopf mit Fokus aus.
- Esc bricht ab, Tab bleibt zwischen den zwei Knöpfen, ein Klick daneben bricht ab.
- Genutzt in der Layer-Zeile (`LayerManager.tsx`) und in der Leiste der Einstellungen (`LayerActions.tsx`).
- Andere Rückfragen haben ihre eigene Kopie desselben Musters: `RemoveKeyButton.tsx`, `ResamplingDialog.tsx`,
  `DeleteAccountDialog.tsx`.

**Punkt 7 — Outlines:**
- „Outlines“ ist heute eine **Basiskarte** (`basemaps.ts`, `outlinesStyle()`) aus Vektorkacheln von OpenFreeMap:
  Wasser als blasse Fläche, Grenzen der Regionen (gestrichelt, ab Zoom 4) und der Länder. Darunter liegt nur `--map-bg`.
- Overlays gibt es schon: Labels, Graticule, Relief (`overlays.ts`, Präfix `ov-`, Reihenfolge in
  `mapStyles.ts::composeStyle`). Labels sind die `symbol`-Ebenen der Basiskarte und fehlen darum bei Satellite.

**Punkt 8 — Settings:** `components/SettingsPanel.tsx`.
- Abschnitte Basemap (Satellite, Streets, Grey, Outlines), Overlays (Labels, Graticule, Relief), Projection (Mercator,
  Globe).
- Jede Wahl ist ein Segment-Knopf nur mit Text, in Reihen zu vier gleich großen Boxen (Leitfaden §9). Keine Bilder.
- Leitfaden §3: „Eigene Zeichnungen gibt es nicht“. Ausnahmen sind das Histogramm, die Kompassnadel und der Drehknopf.

**Punkt 9 — AOI „Point“:**
- Frontend:
  - Werkzeug in `components/Toolbar.tsx` (`map-pin`) mit `TerraDrawPointMode` in `MapView.tsx` und `DRAW_POINT_STYLES`
    (`aoiLine.ts`).
  - Ebene `aoi-point` in `mapLayers.ts`; `aoiFile.ts` nimmt `Point` beim Upload an.
  - `pixelClip.ts`: Umriss und Zoom des Pixels; dazu `api.ts::fetchPixelOutline`.
  - `processingOrder.ts` (`holdsPoint`), `processingStore.ts`, `underlay.ts`, `mapImageInfo.ts`, `store.ts` (`viewAoi`,
    `loadPixelOutline`).
  - Gespeicherte Stände: `layerStore.ts::geometryOf` nimmt `Point` für die gespeicherte AOI der Suche (M6-39 PR 2)
    und für Ebenen mit Zuschnitt. „Last AOI“ liegt nur im Speicher.
- Backend aus M5-69:
  - `access/download.py::parse_aoi_geometry`, `processing/recipe.py::Aoi`, `api/aoi_cloud_filter.py`,
    `access/aoi_clouds.py`, `access/outlines.py` (`is_point`), `access/crop_rules.py`, `processing/plan.py::crop_window`.
  - `processing/methods.py`, `processing/core.py`, `access/radar.py`, `access/aoi_upload.py`.
  - Route `POST /collections/{dataset}/pixel` (`api/tiler.py::pixel_of_point`); sie dient nur dem Punkt.
- Tests: Frontend `store.aoiPoint.test.ts`, `pixelClip.test.ts` und rund ein Dutzend weitere, die M5-69 nennen, dazu
  Prozess-Fixtures. Backend `test_recipe.py`, `test_area_statistics.py`, `test_core_run.py`, `test_export.py`,
  `test_download_route.py`, `test_tiler.py`, `test_aoi_pass.py`, `test_download_forms.py`, `test_aoi_clouds.py`,
  `test_download_zarr.py`.
- Browser-Checks:
  - UI-12 F4/F5: `e2e/m5-69-point.cjs` und der Teil 6 von `ui-12-search-panel.cjs`.
  - Mit dem Werkzeug: `within-aoi.cjs`, `evaluate-coverage.cjs`, `terrain-3d.cjs`, `map-gl6.cjs`.
- Leitfaden: §9 „AOI ‚Point‘“ (nennt noch `bufferPointToPolygon`, das es seit M5-69 nicht mehr gibt), §9 „Ein Werkzeug
  endet …“, §3 „AOI-Werkzeuge `map-pin`“, §9 „Abschnitte von ‚Search and area‘“ (Point · Rectangle · Polygon).
- **Rang:** `ENTSCHEIDUNGEN_2026-09-18.md` §2 nennt „AOI-Auswahl: Punkt, Rechteck, Polygon, …“ unter dem, was vom
  Prototyp erhalten bleiben soll. Der Auftrag steht dem entgegen (U12).

**Punkt 11 — „Show on map“:**
- Nur im Data catalogue (`DataCatalogue.tsx::ShowOnMap`, Text `mapImage.ts::SHOW_ON_MAP`), für Raster, Vektoren und
  Kartenbilder. Symbol `layers`.
- Ein Klick legt eine Ebene an oder zeigt die schon vorhandene und meldet `"<name>" is in layers.`
  (`store.ts::showListedRaster`, `showVectorLayer`, `showMapImage`). Ein zweiter Klick nimmt nichts heraus.
- Ob eine Ebene des Eintrags da ist, prüfen die drei Aktionen je für sich. Einen gemeinsamen Selektor gibt es nicht;
  `keptLayers.ts` und `layerStore.ts` haben je ein privates `entryIdOf`.
- **Das „Add“ des Data catalogue hat keinen grünen Haken.** Es wird zu „Remove“ mit `trash-2`. Grün mit Haken ist
  „Add to layers“ und „Add all to layers“ der Ansicht (`ViewActions.tsx`, `.btn.done[aria-pressed='true']`, Otto
  10.12.2026): Ein zweiter Druck nimmt die Ebene ohne Rückfrage heraus, Tooltip `REMOVE_FROM_LAYERS`. Siehe A3.

**Punkt 12 — Raster gelisteter Einträge:**
- Backend: `api/listed_raster_route.py`.
  - Die Kachel nimmt **nur `bidx`, `rescale` (min,max in physikalischen Werten) und `colormap_name`** an
    (`_asked`, `access/listed_raster.py::look_request`). **Perzentile nimmt sie nicht an.** Eine Route für die
    Statistik eines gelisteten Rasters gibt es nicht.
  - Ein Look `colormap` oder `classes` lehnt jede Angabe mit `400` ab („drawn as it is“); `rgb` verlangt `bidx`.
  - Die Vorgabe grau ist 2–98 % aus dem Block (`RasterLook.rescale`).
  - **Das TileJSON gibt `earthx:legend` nur aus dem Standard-Look** (`legend_of(look)`), auch wenn `rescale` oder
    `colormap_name` gefragt sind. Kopie (`_draw_copy`, `display/…/data.tif`) und direkter COG (`_draw_direct` über
    Policy und Plätze) gehen dabei denselben Weg.
- Frontend:
  - `listedRaster.ts::listedRasterLayer` hat eine feste Kachel-Adresse ohne Angaben („nothing to set but its
    opacity“).
  - `selectLayer` endet für `listed_raster` früh (`store.ts` 3275), die Zeile hat keinen Platz „Process“.
  - `mapLegend.ts::listedRasterLegend` setzt `colormap: ''`, die Legende ist also immer ein grauer Balken.
- Sentinel-2 hat dagegen:
  - `ViewerControls.tsx` „Display“ mit `RenderFields` (Band, vmin/vmax, Werte oder %, Colormap), `ScaleHistograms`,
    `AutoScaleButton`, „Apply“, „Apply to all“ und „Save“, `OpacityRow`.
  - `ColormapField.tsx` mit der kurzen Liste und „More…“.
  - Die Perzentile kommen aus der Messung (`viewMeasure.ts`, `percentRange.ts`).
- Plan A14b, F-A14b-4 = 1: „Apply“ kommt später, nach A14d, als eigener PR. UI-14 zieht das vor (Auftrag).

**Punkt 13 — Leere Suche:**
- `dateFallback.ts::NO_FALLBACK_MESSAGE` = „No results in the chosen time range, nor within ±90 days.“
- Dazu kommt die Fassung mit dem nächsten Tag: „No results in the chosen time range — nearest scene: <date>“, auch mit
  Stichprobe.
- Gezeigt als Notiz des Abschnitts in `ResultsPanel.tsx::SectionSummary` und bei einem Datensatz in der Statuszeile
  (`store.ts::runFallback`).
- Mit Wolken in der AOI (DS-03b) gibt es keinen Rückfall.
- Tests: `dateFallback.test.ts`, `store.sections.test.ts`.

**Punkt 14 — Schloss:** `components/icons.ts` 120–126, `LockOpenIcon`.
- Seit 23.12.2026 eine eigene Zeichnung über `createLucideIcon`: der Körper von Lucides `lock`, der Bügel um 4
  angehoben (`M7 11V6a5 5 0 0 1 10 0v1`).
- Im Knopf „Unlock“ bzw. „Update key“ mit 14 px (`DataCatalogue.tsx::UnlockAction`).
- Der Bügel bleibt auf beiden Seiten geschlossen. Nur die rechte Seite endet kurz über dem Körper, darum wirkt er bei
  14 px kaum offen.

**Punkt 15 — „Add preview to layers“:**
- Der Knopf steht in `ProcessingPanel.tsx` 569–578 und ruft `processingStore.ts::pinPreview` auf; die Ebene ist
  `derived: 'preview'`, M6-39 behält sie nie.
- Tests: `ProcessingPreview.test.tsx`, `ProcessingTerrainProduct.test.tsx`, `store.stack.test.ts`; `e2e/computed-every-level.cjs`
  ruft `pinPreview()` direkt auf.
- Leitfaden §2, Zeile „Add preview to layers“.

**Punkt 16 — „Stop“:**
- „Stop“ steht in der Statuszeile (`StatusBar.tsx`, `.aoi-stop`, Tooltip „Stop checking. What is found stays.“),
  solange die Prüfung in der AOI läuft und noch keine Liste da ist („Checking scenes · n found / m checked…“).
- Ein zweites „Stop“ steht im Kopf der Liste (`ResultsPanel.tsx::AoiProgress`).
- Beide rufen `stopSearch` → `stopWalk` (`AbortController`, `store.ts` 805).
- Heute endet die Prüfung auch ohne „Stop“:
  - bei 300 Treffern und am Ende der Seiten;
  - bei einer neuen Suche, „Clear search results“ und keinem Treffer (`forgetSearch`: neue Generation, Abbruch);
  - bei neuer oder gelöschter AOI, „Last AOI“, anderem Datum, anderen Filtern, „Within AOI“ und „Evaluate“
    (`dropPageToken`: Abbruch, Marke weg).
- Im zweiten Fall bleibt die Generation gleich. Darum zeigt das `finally` von `walkAoiSearch` das Gefundene, oder
  „Search stopped.“, wenn noch nichts zu sehen war.
- Tests: `ResultsPanel.aoi.test.tsx`, `StatusBar.mapLoading.test.tsx`, `store.withinAoi.test.ts`, `e2e/within-aoi.cjs`.

**Punkt 17 — Zuschnitt, der nur als Job geht** (Stand Branch von #620 bei `16d0208`, noch nicht gemergt; nach dem Merge
noch einmal lesen):
- **Dialog „Download crop“** (`components/DownloadDialog.tsx`):
  - Der Knopf heißt immer „Download“. Erst nach dem Klick zeigt sich, ob der Zuschnitt nur als Job geht.
  - Dann erscheint im Körper der Abschnitt `ExportJobOffer` mit eigenem Knopf „Export as job“: Schätzung „About … ·
    …“, bei Daten mit Key die Zeile „Reads about … at <Anbieter> with your key“, danach die Zeile des Jobs (`JobRow`).
  - Der Job steht in „Jobs“ und bleibt dort, wenn der Dialog zugeht (M4-11b-2 K7). **Er lädt nichts selbst
    herunter**; das Ergebnis holt man über seine Zeile in „Jobs“.
  - Das „Download“ unten bleibt daneben stehen. Ein zweiter Klick legt das Angebot neu an.
- **Fälle, in denen heute nur der Job geht:**
  1. **Daten mit eigenem Key** (M5-48 J8, #620, `store.ts::confirmDownload`): Der Zuschnitt ist immer ein Export-Job.
     Das Frontend weiß das vor jedem Klick (`lockOf(collection)`); der `tiler` würde ablehnen. Überschrift „Export as
     job“, Text „Data that needs your own key is cut by a job on the platform, with your key.“ (`KEYED_EXPORT_NOTE`).
  2. **Größe** (M4-11 K5, `api/tiler.py`):
     - Grund ist der Zuschnitt über der Grenze der direkten Antwort (`check_output_size_cap`) oder über 60 s
       geschätzter Dauer (`MAX_CROP_SECONDS`). Der `tiler` antwortet mit `413` und `X-Export-Job: available`.
     - Über der Grenze eines Jobs (5 GB, `MAX_JOB_BYTES`) kommt `too-large`; dann geht auch der Job nicht
       (`TOO_LARGE_FOR_A_JOB`).
     - Nur COG: Bei Zarr fehlt der Kopf, dann gibt es keinen Job, nur den Fehler.
     - Das Frontend erfährt den Fall erst aus dem `413`.
  3. **A27 (Raster gelisteter Einträge, K1/K2): kein Fall.** „AOI crop“ ist eine direkte Antwort (`POST …/download`).
     Über 100 MB aus einem direkten COG bzw. 500 MB aus einer Kopie (oder über 60 s) antwortet die Route `413`
     „Choose a smaller AOI or download the whole file“ (`api/listed_raster_download.py`, `CropTooLarge`). Einen
     Export-Job für gelistete Raster gibt es nicht. Bei K3/K4 bietet `download.json` keinen Zuschnitt an.
  4. **Schon heute Job mit eigenem Download, unter dem Namen „Download“:**
     - Der Index eines Layers (NM4-14b, `indexDownload.ts::downloadIndexCrop`).
     - Ganze Szenen als „One file per resolution“ oder „One multi-band file“ (NM4-75, `downloadJob.ts::downloadSceneJob`).
     - Beide stellen den Job, warten mit Stand im Dialog („Preparing…“, „Computing…“) und laden dann selbst herunter
       (`indexDownload.ts::saveFrom`, ein Link mit `download`, `a.click()`). Sie stehen **nicht** in „Jobs“.
     - Das x des Dialogs bricht ab und verwirft den Job („Close. This stops a download that is still running.“).
     - Wird der Tab geschlossen, verwirft niemand den Job [A]: Er läuft auf dem Server zu Ende, ohne Zeile in diesem
       Browser. Mit Konten zeigt ihn die Liste des Kontos.
- **Gesperrte Knöpfe ohne Grund heute [P]:**
  - Das „Download“ des Zuschnitts ist gesperrt ohne `data-tip`, wenn:
    - die Lizenz keinen Export erlaubt (der Grund steht nur als Absatz darüber);
    - nichts mehr zuzuschneiden ist;
    - die Bänder laden;
    - die Form nicht passt (`layoutBlock`);
    - Bänder gemischt sind;
    - die Schätzung des Index nicht fertig ist.
  - Das „Download“ ganzer Szenen ist ebenso gesperrt ohne Grund, solange geschätzt wird oder die Schätzung ablehnt.
  - Im A27-Dialog (`RasterFileDialog.tsx`) ist „Download“ nach einem Fehler ohne `retry` gesperrt, ohne Tooltip.
- **Ein Download ohne Klick des Nutzers:** Die Wege aus Fall 4 tun das schon, nach einer Wartezeit von Sekunden bis
  Minuten, ohne gemeldete Probleme. In dieser Sitzung gemessen [M]: Chromium (Playwright, headless) startet zwei solche
  Downloads 1,5 s und 3 s nach dem Laden ohne jede Geste. Nicht gemessen ist ein Browser mit Oberfläche. Chrome
  lässt nach meiner Kenntnis [A] einen Download ohne Geste zu und fragt erst bei mehreren nacheinander („Automatic
  downloads“); bei Firefox und Safari ist das ungeprüft. Der Vorschlag hat darum einen Rückweg mit Klick (U26).

## 3. Vorschläge (Skizzen in Worten)

**Punkte 1 und 2 — eine Ebene unten (U1 = 1, U2 = 1, U3 = 1, U4 = 1):**
- Unten auf der Karte, über der Attribution, gibt es **eine Reihe mit festen Plätzen**. Sie reicht von `--map-left`
  bis zur Spalte der Kartenknöpfe, im breiten Fenster:

  | links | Mitte | rechts |
  |---|---|---|
  | Legende (Ort der Vorgabe) | Block: Auswahl mit Zeitleiste, oder Panel der Ansicht mit `ViewSteps` | Kartenknöpfe |

  Die Marken (`PreviewBadge`) sitzen im Platz der Legende über ihr wie heute.
- Die Plätze teilen die Breite: Die Legende nimmt ihre Breite (höchstens 440 px wie heute), der Block den Rest bis zu
  seinen 760 px, mittig im Rest. Bei zu wenig Breite für beide klappt die Legende auf ihren Titel ein (die Box geht
  von dort nach oben auf, über der Karte, nicht über dem Block). Unterschreitet der Block dann noch seine Mindestbreite
  (die breiteste Reihe Knöpfe; Messung im Bau), steht der Titel „Legend“ links in der Statuszeile wie heute bei
  `docked`.
- **Der Block wird fest:** Ziehen, sein Griff (`grip-horizontal`) und `bandPositions.ts` entfallen (U2).
- Unter 900 px bleibt alles, wie es ist: Der Block steht über dem Blatt (Aktionen oben im Blatt), die Legende links in
  der Statuszeile, solange ein Panel die Karte deckt.
- **Nichts überlappt:** Ein Check misst alle Rechtecke der Ebene gegeneinander und gegen Dock, Seitenleiste, Blatt,
  Statuszeile, Attribution, Kartenknöpfe und Knöpfe oben. Das gilt mit und ohne Panel, Ansicht und Seitenleiste, bei
  1280×800 und 360×740, hell und dunkel. `liftOver()` entfällt; aus dem Ausweichen wird die Reihe.
- **Legende verschieben (Punkt 2):**
  - Der Kopf der Legende ist ihr Griff (`grip-vertical` vor dem Titel, Ziehen am Kopf, im Fokus Pfeiltasten in
    Schritten von 16 px).
  - Grenzen: die Karte zwischen Dock, Seitenleiste, Knöpfen oben und der Reihe unten. Sie kann weder Bedienelemente
    noch die Plätze der Reihe decken; sie hält an deren Kante.
  - Verschoben räumt sie ihren Platz in der Reihe, und der Block nimmt die Breite.
  - Der Ort wird je Browser gemerkt (`earthx.legend.place`, Abstand zur nächsten Ecke der Karte in px, wie
    `preferences.ts` mit gesperrtem Speicher). Passt der Ort nach einer Größenänderung nicht, rückt sie an die
    nächste Grenze, ohne den gemerkten Ort zu überschreiben.
  - Rückweg: ein Knopf im Kopf, nur sichtbar, solange sie nicht am Standardort steht. Symbol `undo-2`, Tooltip
    „Back to its place“. Unter 900 px ist sie nicht verschiebbar (der Ort ist die Statuszeile), der gemerkte Ort gilt
    wieder ab 900 px.
- **Grenze zu A21f:** UI-14 ändert nur die Hülle und den Ort der Legende (`MapLegend.tsx` außen, `mapLegend.ts::legendPlace`,
  CSS `.map-legend`), nie den Inhalt (`LegendBody.tsx`, Zeilen und Vermerke). A21f/A21d fügt in den Inhalt die Zeile
  „Some values are flagged“ und den Vermerk von GISCO ein und im Inspector das Wort hinter dem Wert
  (`FeatureAttributes`). Berührungspunkte:
  1. Die Höhe der Legende wächst um eine bis zwei Zeilen. Die Reihe misst die Legende und nimmt keine feste Höhe an.
  2. `MapLegend.tsx` ist eine gemeinsame Datei. UI-14 zieht die Hülle in ein eigenes Bauteil (`LegendFrame`), damit
     die zwei Änderungen sich nicht im selben Block treffen.
  3. Die Stufen aus Punkt 3 gelten auch für `FeatureAttributes`. Ein Wert mit Kennzeichen und `Tip` muss in der
     kleinsten Stufe in seine Zeile passen; der Check von UI-14 prüft das mit einem synthetischen Wert, sobald A21f
     gemergt ist, sonst prüft es der Bau von A21f.

  Wer zuerst gemergt wird, ist gleich; der andere zieht `main` nach.

**Punkte 3 und 4 — Stufen (U5 = 1, U6 = 1, U7 = 1):**
- Drei Stufen, gewählt **nach der Höhe des Fensters**, links und rechts dieselbe. Eine Klasse an `.app` setzt die
  Tokens um:

  | Stufe | Fensterhöhe | Steuerhöhe | Text der Bedienelemente | Abstände | Histogramm unter „Scale“ |
  |---|---|---|---|---|---|
  | S0 | ab 1000 px | 28 px | wie heute | wie heute | wie heute |
  | S1 | 800–999 px | 24 px | 12 px | eine Stufe kleiner | 3/4 |
  | S2 (Untergrenze) | unter 800 px | 22 px (`--control-height-sm`) | 11 px | zwei Stufen kleiner | 1/2 |

- Symbole bleiben 16 bzw. 14 px, der Strich bleibt 1.5 px.
- Schwellen und Werte sind Vorschläge; der Bau misst bei den Standardgrößen und passt nur die Schwellen an.
- Danach greifen wie heute die gemessenen Hebel: „Datasets“ (Reihen je Seite) links und „Quick processing“ (Reihen je
  Seite) rechts.
- Reicht auch das bei einer Standardgröße nicht, hält der Bau an und meldet, was überläuft. Er führt keine weitere
  Stufe ein.
- **Unter 900 px und bei Touch** bleibt die Steuerhöhe 44 px (Zielgröße für Finger). Dort wirken nur Abstände und
  Histogramm, und das Blatt darf bis unter die Knöpfe oben wachsen statt höchstens 55 % (U7).
- **Unter den Standardgrößen** (z. B. 1280×360, 740×360) bleibt das Scrollen als letzte Stufe, links wie heute (der Fuß
  scrollt nie), rechts im Körper.
- Leitfaden §9: „Die Seitenleiste darf scrollen“ wird auf Fenster unter den Standardgrößen beschränkt. Neu ist der
  Abschnitt „Stufen der Bauteile“ in §7.

**Punkt 5 (U8 = 1):** Beim Öffnen liegt der Fokus auf „Remove“. Enter löst es aus, Esc und ein Klick daneben sind
„Cancel“, Tab bleibt zwischen den zwei Knöpfen. Das gilt nur für „Remove this layer?“, in der Layer-Zeile und in der
Leiste der Einstellungen. Die Begründung im Kommentar und der Test drehen sich um.

**Punkt 7 (U9 = 1):**
- Neues Overlay **„Outlines“**: Grenzen der Länder und Regionen aus denselben Vektorkacheln, ohne Wasserfläche, als
  Linie mit hellem Kern über dunklem Rand. Es ist auf Satellite, Streets und Grey wie auf hellem und dunklem
  Hintergrund zu sehen und anders als die Linie der AOI: weiß bzw. hellgrau statt Cyan, dünner.
- Es liegt unter den eigenen Ebenen und über Relief.
- Die Basiskarte „Outlines“ heißt dann **„Blank“**: nur `--map-bg`, Wasser wie heute als blasse Fläche, ohne Grenzen.
- Ein Browser mit `earthx.basemap = outlines` öffnet einmalig mit „Blank“ und dem Overlay „Outlines“ (wie bei
  „relief“). Ein alter Permalink mit `outlines` öffnet so, ohne etwas zu speichern.
- Overlays dann: Labels · Graticule · Relief · Outlines (vier Boxen, eine Reihe); Basiskarten: Satellite · Streets ·
  Grey · Blank.

**Punkt 8 (U10 = 1, U11 = 1):**
- Jede Box in „Basemap“, „Overlays“ und „Projection“ bekommt über dem Text ein Bild, 16:9, so breit wie die Box.
- **Basiskarten und Overlays:** zur Laufzeit gezeichnet.
  - Eine unsichtbare zweite MapLibre-Karte (einmal, 160×90 px, gleicher Ausschnitt für alle: Alpen um Zoom 6) zeichnet
    beim ersten Öffnen von „Settings“ nacheinander jede Wahl und legt sie als Bild im Speicher ab.
  - Die Overlays zeichnet sie auf der gewählten Basiskarte; danach wird die Karte entfernt (ein WebGL-Kontext, nur
    kurz).
  - Nichts kommt ins Repo, und es gibt keinen neuen Host: Es sind dieselben Kacheln wie die der Karte (CSP
    unverändert, geprüft mit `csp-foreign-hosts.cjs`).
  - Bis das Bild da ist, steht eine leere Fläche in `--input-bg`. Kann der Browser nicht zeichnen (kein WebGL), bleibt
    sie leer.
  - Hell und dunkel werden getrennt gezeichnet (Blank und Outlines folgen `--map-bg`).
- **Projektionen:** Mercator und Globe als eigene Zeichnungen (ein Gitter im Rechteck, ein Gitter auf einer Kugel), als
  Strich in `--muted` auf `--input-bg`, in `icons.ts` wie die anderen eigenen Knoten. Das braucht eine vierte Ausnahme
  von „Eigene Zeichnungen gibt es nicht“ (Leitfaden §3).
- **Platz:** Die Bilder machen das Panel höher. Es scrollt nicht (Leitfaden §9); in Stufe S2 und unter 900 px fallen
  die Bilder weg, die Boxen sind dann wie heute.

**Punkt 9 (U12 = 1, U13 = 1, U14 = 1):**
- **Frontend:**
  - Das Werkzeug „Point“ entfällt; die Reihe ist Rectangle · Polygon, zwei gleich breite Knöpfe.
  - `TerraDrawPointMode`, `aoi-point`, `pixelClip.ts`, `fetchPixelOutline`, `holdsPoint` und die Zweige für den Punkt
    in Store, Processing, `underlay.ts` und `mapImageInfo.ts` entfallen. `MapPinIcon` entfällt aus `icons.ts`, wenn
    sonst niemand es nutzt.
  - Upload: Eine Datei, die nur Punkte enthält, wird abgelehnt mit „A point has no area: upload a polygon or draw a
    rectangle“. Das ist ein Fehler mit Handlung und kommt in die Statuszeile; Polygone neben Punkten werden genommen,
    die Punkte nicht.
  - Ein Rezept (Datei) mit Punkt-AOI wird beim Laden mit demselben Satz abgelehnt.
- **Gespeicherte Stände:**
  - Eine gespeicherte AOI der Suche mit Punkt (M6-39) fällt beim Laden ohne Meldung weg. Die gespeicherte Suche
    läuft dann nicht neu, weil sie ohne AOI etwas anderes fände.
  - Eine Ebene mit Zuschnitt auf einen Punkt fällt weg, mit „Some layers could not be restored.“ wie jede andere
    unlesbare Ebene.
  - „Last AOI“ liegt nur im Speicher, nichts zu tun.
- **Backend (M5-69 zurück):**
  - `POST /collections/{dataset}/pixel` entfällt.
  - Download, Annahme eines Jobs, Rezept, `aoi_cloud_filter` und der Upload einer AOI lehnen einen Punkt mit `422`
    ab, mit demselben Wortlaut wie vor M5-69 („needs an area“).
  - Die Zweige für den Punkt in `outlines.py`, `aoi_clouds.py`, `crop_rules.py`, `plan.py`, `methods.py`, `core.py`
    und `radar.py` entfallen samt ihren Tests.
  - Ein schon gespeicherter Job mit Punkt bleibt lesbar (Liste, Ergebnis bis zum Ablauf). „Run again“ scheitert dann
    mit dem `422` und seinem Satz.
  - Kein Schema, keine Migration.
- **Leitfaden:** Die Regel „AOI ‚Point‘“ entfällt, die übrigen Stellen werden ohne Punkt gefasst.
- **Checks:** `m5-69-point.cjs` und Teil 6 von `ui-12-search-panel.cjs` entfallen. `within-aoi.cjs`,
  `evaluate-coverage.cjs`, `terrain-3d.cjs` und `map-gl6.cjs` nehmen ein Rechteck statt des Punkts.
- **Einträge:** Ein Nachtrag in `ENTSCHEIDUNGEN_2026-09-18.md` §2 („Punkt“ entfällt, Otto 25.12.2026) und eine Zeile
  im Entscheidungslog, die UI-12 F4/F5 und M5-69 als ersetzt nennt.

**Punkt 11 (U15 = 1):**
- In den Zeilen gelisteter Einträge des Data catalogue (Raster, Vektoren und nach dem WMS-Rückbau, was von den Blöcken
  bleibt) heißt der Knopf **„Add to layers“** mit `plus`.
- Solange eine Ebene des Eintrags im Layer-Manager ist, ist er gedrückt, grün mit `check`, wie „Add to layers“ der
  Ansicht (`.btn.done`, `aria-pressed`). Ein zweiter Druck nimmt die Ebene(n) des Eintrags heraus, ohne Rückfrage,
  Tooltip „Remove from layers“ (`REMOVE_FROM_LAYERS`).
- Ein gemeinsamer Selektor `layerOfEntry(layers, entryId)` ersetzt die drei eigenen Prüfungen und die zwei privaten
  `entryIdOf`.
- Die Meldung `"<name>" is in layers.` entfällt, weil der Knopf es zeigt. `Added "<name>" to layers.` bleibt.
- „Source“ und der Download der Raster (A27) bleiben unverändert an ihrem Platz.

**Punkt 12 (U16 = 1, U17 = 1):**
- **Frontend:**
  - Die Ebene eines gelisteten Rasters mit Look `grey` (ein Band) oder `rgb` (mehrere) bekommt beim Wählen die
    Seitenleiste mit „Display“ wie eine Ergebnis-Ebene: Band (bei `rgb` die Bänder einzeln, dazu „RGB“ wie
    veröffentlicht), Bereich mit Histogramm, vmin/vmax mit Werte/%, „Auto-scale“ (auf 2–98 % des Blocks), Colormap
    (kurze Liste, „More…“, „Reverse“), „Apply“ und „Save“, Opacity.
  - Bei „RGB“ gilt die Darstellung des Blocks, ohne Bereich und Colormap (die Route nimmt dort nur `bidx`).
  - Ein Look `colormap` oder `classes` bleibt, wie er ist: nur Opacity, mit dem (i) „A layer of classes is drawn as it
    is: …“ wie bei Ergebnissen.
  - Die Kachel-Adresse trägt `bidx`, `rescale` und `colormap_name`; M6-39 speichert den gespeicherten Look wie bei den
    anderen Ebenen.
- **Backend:**
  1. Neue Route `GET /rasters/{id}/statistics?bidx=` (Histogramm, min, max und die Perzentile 2/98 des Bands) aus der
     gröbsten Übersicht der Datei, eine Lesung je Block-Fassung, gemerkt wie die Kacheln. Direkte COG lesen über
     denselben Weg wie die Kacheln (Policy, Plätze, `gateway`), Kopien aus `display/`.
  2. Perzentile rechnet das Frontend wie bei Ergebnissen aus dem Histogramm in Werte um (`percentRange.ts`). Die
     Kachel bleibt bei `rescale`.
  3. `earthx:legend` im TileJSON folgt `rescale` und `colormap_name`, wenn sie gefragt sind (`legend_of(look, asked)`),
     für Kopien und direkte COG gleich.
  4. `mapLegend.ts::listedRasterLegend` liest die Colormap aus der Adresse wie `legendOfTile`.
- **Nicht berührt:** Download-Dialog und Download-Knopf (A27).

**Punkt 13 (U18 = 1):**
- Mit AOI heißt der Text „No results in the AOI for the chosen time range, nor within ±90 days.“, dahinter (i) „Try a
  larger AOI or another time range.“.
- Die Fassung mit dem nächsten Tag wird gleich gebaut: „No results in the AOI for the chosen time range — nearest
  scene: <date>“, ohne (i).
- Ohne AOI (Szenenname, Suche ohne Fläche) bleiben die Texte, wie sie sind.
- Das (i) steht als `Tip` hinter der Notiz im Abschnitt von „Search results“ und hinter dem Text der Statuszeile. In der
  Statuszeile ist es neu, darum steht es in §9 des Leitfadens: ein (i) hinter dem Text, vor „Stop“ und x, kein
  Klickziel außer dem Tooltip.

**Punkt 14 (U19 = 1):** Eigener Knoten in `icons.ts`: Lucides Körper. Der Bügel schwingt nach rechts auf: Das linke
Bein steckt im Körper, das rechte endet frei über dem Körper, mit mindestens 3 Einheiten Abstand, und der ganze Bogen
ist zur Seite gekippt. Das ist bei 14 px eindeutig offen. Farben bleiben (Warnfarbe unbestätigt, grün gültig); die
Herkunft steht im Kommentar wie heute.

**Punkt 15:** Knopf, `pinPreview`, die Zeile im Leitfaden und die Tests entfallen. `computed-every-level.cjs` legt die
Ebene über „Add current view to layers“ eines Ergebnisses an statt über `pinPreview()`. `derived: 'preview'` bleibt,
solange Code es liest; sonst fällt es mit weg (der Bau prüft das).

**Punkt 16 (U20 = 1):**
- „Stop“ entfällt in der Statuszeile und im Kopf der Liste (`AoiProgress` zeigt nur noch „n found / m checked“).
- Eine Prüfung endet:
  - bei 300 Treffern;
  - am Ende der Seiten;
  - bei einer neuen Suche;
  - bei „Clear search results“;
  - bei neuer, gelöschter oder letzter AOI, anderem Datum, anderen Filtern, „Within AOI“ und „Evaluate“.
- Neu: In den Fällen der letzten Gruppe gehen auch die bisher gefundenen Treffer weg, denn sie passen nicht mehr zur
  Suche. Die Liste leert sich ohne „Search stopped.“; der Knopf „Search“ ist der Weg weiter.
- Damit die Prüfung nicht unbegrenzt läuft, endet sie zusätzlich nach **2 000 geprüften Szenen**. Der Kopf zeigt dann
  „n found / 2,000 checked“, und „Load more“ setzt mit der Marke fort. Die Zahl ist ein Vorschlag, die Messung von
  DS-03b gibt den Takt einer Seite.
- Leitfaden §9 „Statuszeile“ und §3 nennen „Stop“ für die Prüfung dann nicht mehr; „Stop“ für einen laufenden Download
  (§2) bleibt. „Load more“ nach einem Ende ohne Marke bleibt, wie
  es ist.

**Punkt 17 (U23 = 1, U24 = 1, U25 = 1, U26 = 1, U27 = 1):**
- **Wenn schon vorher klar ist, dass nur der Job geht** (Daten mit Key):
  - Der Knopf unten heißt von Anfang an **„Start job and download“** (`cog`; Tooltip „Run the crop as a job on the
    platform and download the result when it is ready“).
  - Der Körper zeigt die Überschrift „Export as job“, den Satz von M5-48, die Schätzung und die Zeile mit dem Key wie
    heute, sobald der Dialog offen ist.
  - Ein „Download“ gibt es in diesem Dialog nicht, ebenso keinen zweiten Knopf „Export as job“.
- **Wenn es erst der `413` sagt** (Größe):
  - Der erste Klick heißt „Download“ wie heute. Antwortet der `tiler` mit `available`, wird derselbe Knopf zu „Start
    job and download“.
  - Darüber steht „Too large for a direct download“ mit Satz und Schätzung wie heute. Der Knopf „Export as job“ im
    Abschnitt entfällt.
  - Bei `too-large` ist der Knopf gesperrt mit dem Grund `TOO_LARGE_FOR_A_JOB`. Ohne Kopf (Zarr) steht der Satz des
    `413` als Fehler da, und „Download“ ist gesperrt mit demselben Satz.
  - Ändert man Bänder oder Form, wird der Knopf wieder „Download“ (das Angebot gilt nur für die Wahl).
- **Was der Knopf tut:**
  - Er stellt den Export-Job wie heute „Export as job“ (`placeOrder`, mit Rückfrage „Values are resampled“, wo nötig).
    Der Job steht in „Jobs“.
  - Im Dialog folgt `JobRow` dem Stand. Der Knopf zeigt „Starting…“, dann gesperrt „Running…“ mit dem Grund „The job
    is running; the download starts when it is ready“.
  - Bei Erfolg lädt die Seite die ZIP einmal selbst herunter (`saveFrom` auf die Adresse des Ergebnisses). Die
    Statuszeile meldet `Downloaded "<name>".`, und der Dialog geht zu, wenn er noch offen war.
- **Dialog zu, Tab zu, andere Seite (U24):**
  - Das x schließt nur den Dialog. Der Job läuft weiter, Tooltip „Close. The job keeps running under Jobs.“.
  - Solange die Seite offen ist, lädt sie das Ergebnis trotzdem einmal herunter, sobald der Job fertig ist. Gemerkt
    wird das im Speicher für die Kennung des Jobs.
  - Nach dem Schließen des Tabs, einem Neuladen oder dem Wechsel der Seite gibt es **keinen automatischen Download
    mehr**. Der Job läuft auf dem Server zu Ende, sein Ergebnis steht unter „Jobs“ und wird dort mit dem Knopf der Zeile
    geladen.
  - Nichts davon wird gespeichert; M6-39 bleibt unberührt.
- **Fehlschlag (U25):**
  - Der Dialog zeigt unter der Zeile des Jobs „The job failed: <Grund>“ als Fehler (`role="alert"`). Der Grund ist der
    Satz des Jobs, sonst „The files could not be prepared.“ wie bei den Szenen.
  - Der Knopf heißt wieder „Start job and download“ und stellt einen neuen Job.
  - Der gescheiterte Job bleibt in „Jobs“ mit seinem „Run again“.
  - Lehnt der Server schon das Stellen ab (Key nicht bestätigt, Kontingent, `422`), steht sein Satz dort, und der Knopf
    ist gesperrt mit demselben Satz.
  - Scheitert der Download selbst, macht das der Browser sichtbar, ohne Meldung der Seite.
- **Rückweg ohne automatischen Download (U26):**
  - Ist der Job fertig und der Dialog noch offen, steht im Dialog zusätzlich der Link „Download result“ (`download`),
    ein Klick des Nutzers.
  - Hat der Browser den Download ohne Geste unterdrückt, bleibt so ein Weg. Ist der Dialog zu, bleibt die Zeile in
    „Jobs“.
  - Mehrere fertige Jobs nacheinander lösen höchstens die Rückfrage des Browsers aus; die Seite fragt nichts.
- **Kein gesperrtes „Download“ ohne Grund:**
  - Jede Sperre der Knöpfe „Download“ und „Start job and download“ in „Download crop“, „Download full scene(s)“ und
    „Download file“ (A27) bekommt ihren Grund als Tooltip, mit `aria-disabled` (Leitfaden §4).
  - Die Gründe sind kurz und ohne Wiederholung des Knopfs:
    - „This dataset's licence does not permit a data export“
    - „Nothing left to crop“
    - „Loading the bands…“
    - der Satz von `layoutBlock`
    - der Satz von `mixedBandsNote`
    - „Estimating…“
    - der Satz der Ablehnung
  - Ein Test geht alle Sperren der drei Dialoge durch.
- **Umfang (U27):** nur der Zuschnitt (Fälle 1 und 2). Die Wege aus Fall 4 behalten Namen und Verhalten.
- **A27-Dialog:** Nur in diesem Punkt angefasst, nur der Tooltip der Sperre nach einem Fehler ohne `retry` („Choose a
  smaller AOI or download the whole file“, sonst der Satz des Fehlers). Weg, Wahl und Zeilen bleiben.
- **Leitfaden §2:**
  - Neue Zeile „Start job and download“: der Knopf eines Downloads, der nur als Job geht; stellt den Export-Job, lädt
    das Ergebnis selbst herunter, solange die Seite offen ist, sonst unter „Jobs“.
  - Die Zeile „Download crop / …“ bekommt den Verweis darauf.
  - In §4 („Sperren des Kontos“) wird „Export as job“ durch „Start job and download“ ersetzt.

## 4. Auslegungen

- **A1 (Punkt 1):** „Suchergebnisse“ unten verstehe ich so: Das Panel „Search results“ steht im Dock links und gehört
  nicht in die Reihe. Es darf aber nichts aus der Reihe decken und von ihr nicht gedeckt werden; die Reihe beginnt an
  `--map-left`. Meinst du ein anderes Element unten (etwa die Marke „Preview“), sag es in U1.
- **A2 (Punkte 3, 4):** Die Standardgrößen sind die aus dem Leitfaden §9: 1920×1080, 1536×864, 1366×768, 1280×720 und
  360×740, dazu 1280×800 aus dem Auftrag. Für diese zwei Punkte misst der Check alle sechs. Die übrigen Browser-Checks
  laufen wie beauftragt bei 1280×800 und 360×740, hell und dunkel.
- **A3 (Punkt 11):** „wie das bestehende ‚Add‘“ lese ich als „Add to layers“ der Ansicht (grün mit Haken, zweiter Druck
  nimmt heraus). Das „Add“ des Data catalogue hat keinen Haken; es wird zu „Remove“ und bleibt so.
- **A4 (Punkt 12):** Die Route nimmt min/max und die Farbskala schon an, nicht aber Perzentile. Für die Legende fehlt
  das Backend. Beides gehört darum zu PR 2.
- **A5 (Punkt 1, Grenze):** Der Layer-Manager, sein gespeicherter Stand (M6-39) und das ⚠ links neben dem Stift bleiben.
  Die Stufen aus Punkt 3 ändern im Layer-Manager nichts, er ist ein Panel links, aber nicht „Search and area“. Soll er
  mitgehen, ist das eine neue Frage.
- **A6 (Grenzen):** Der Katalog als eigene Ansicht (UI-15) ist nicht im Umfang. Der Data catalogue bekommt in UI-14 nur
  den neuen Knopf aus Punkt 11 und das Schloss aus Punkt 14.
- **A7 (Punkt 17):** „Ein gesperrtes ‚Download‘ ohne Grund darf es nicht geben“ gilt für alle Download-Dialoge (Zuschnitt,
  ganze Szenen, A27), nicht nur für den Fall des Jobs. Es geht nur um den Tooltip; was gesperrt ist, ändert sich nicht.

## 5. Fragen an Otto

**U1 – Ebene unten (Punkt 1)**
1. Eine Reihe fester Plätze: links die Legende, in der Mitte der Block (Auswahl mit Zeitleiste bzw. Panel der Ansicht),
   rechts die Kartenknöpfe. Bei Platzmangel klappt erst die Legende auf ihren Titel ein, dann geht der Titel in die
   Statuszeile. Unter 900 px wie heute. **Empfehlung.**
2. Wie 1, aber die Legende rechts neben dem Block, vor den Kartenknöpfen.
3. Wie 1, aber bei Platzmangel steht der Block über der Legende (zwei Reihen) statt die Legende einzuklappen.

**U2 – Block der Auswahl verschiebbar? (Punkt 1)**
1. Nein: fester Platz. Griff, Ziehen und `bandPositions.ts` entfallen. **Empfehlung** (ein verschobener Block ist
   heute die einzige Quelle von Überlappungen unten).
2. Ja, er bleibt verschiebbar, aber nur innerhalb der Karte, und er weicht den anderen Plätzen aus.

**U3 – Grenzen der verschobenen Legende (Punkt 2)**
1. Die Karte zwischen Dock, Seitenleiste, Knöpfen oben und der Reihe unten. Sie deckt keine Bedienelemente und keinen
   Platz der Reihe und hält an deren Kanten. Unter 900 px nicht verschiebbar. **Empfehlung.**
2. Überall auf der Karte, auch über dem Block; sie liegt dann obenauf.

**U4 – Rückweg zum Standardort (Punkt 2)**
1. Ein Knopf im Kopf der Legende (`undo-2`, Tooltip „Back to its place“), nur solange sie verschoben ist. Der Ort wird je
   Browser als `earthx.legend.place` gemerkt. **Empfehlung.**
2. Doppelklick auf den Kopf, kein eigener Knopf.
3. Ein Knopf „Reset legend position“ im Panel „Settings“.

**U5 – Wie die Stufe gewählt wird (Punkte 3, 4)**
1. Nach der Fensterhöhe (S0 ab 1000 px, S1 800–999 px, S2 darunter), links und rechts immer dieselbe Stufe; danach die
   gemessenen Reihen von „Datasets“ und „Quick processing“ wie heute. **Empfehlung** (ruhig: die Größe ändert sich nur
   mit dem Fenster, nicht mit dem Inhalt).
2. Gemessen: Die Stufe sinkt, solange linkes oder rechtes Panel überläuft; beide nehmen die kleinere.
3. Wie 1, aber erst „Quick processing“ und „Datasets“ auf eine Reihe, dann kleinere Bauteile.

**U6 – Untergrenze (Punkte 3, 4)**
1. Steuerhöhe 22 px, Text 11 px, Symbole 16 bzw. 14 px, Histogramm halb so hoch. Was bei einer Standardgröße dann noch
   überläuft, meldet der Bau, statt weiter zu verkleinern. **Empfehlung.**
2. Steuerhöhe 24 px und Text 12 px als Untergrenze (nur zwei Stufen).
3. Steuerhöhe 20 px, Text 10 px.

**U7 – Schmales Fenster und Touch (Punkt 3; 360×740 ist Standardgröße)**
1. Steuerhöhe bleibt 44 px. Es wirken nur Abstände und Histogramm, und das Blatt darf bis unter die Knöpfe oben wachsen
   (statt höchstens 55 % der Karte), damit es bei 360×740 nicht scrollt. Reicht das nicht, scrollt es. **Empfehlung.**
2. Wie 1, aber das Blatt bleibt bei 55 % und scrollt bei 360×740 weiter (Ausnahme bleibt für schmale Fenster).
3. Auch unter 900 px die Stufen S1/S2 (Knöpfe unter 44 px auf Touch).

**U8 – Rückfrage „Remove this layer?“ (Punkt 5)**
1. Nur diese Rückfrage: Fokus auf „Remove“, Enter löscht, Esc und Klick daneben sind „Cancel“. **Empfehlung.**
2. Ebenso für „Remove key“.

**U9 – Outlines (Punkt 7)**
1. Overlay „Outlines“ (Grenzen als heller Strich mit dunklem Rand, ohne Wasser); die Basiskarte „Outlines“ heißt
   „Blank“ (Hintergrund und Wasser). Gemerkte Wahl und alte Permalinks werden umgeschrieben wie bei „relief“.
   **Empfehlung.**
2. Overlay „Outlines“ dazu, die Basiskarte „Outlines“ bleibt unter ihrem Namen.
3. Overlay „Outlines“, die Basiskarte entfällt ganz (dann drei Basiskarten).

**U10 – Vorschaubilder (Punkt 8)**
1. Basiskarten und Overlays zur Laufzeit von einer unsichtbaren zweiten Karte gezeichnet, gleicher Ausschnitt (Alpen,
   Zoom 6), hell und dunkel, nur im Speicher; Projektionen als zwei eigene Zeichnungen in `icons.ts` (vierte Ausnahme
   von „Eigene Zeichnungen gibt es nicht“). **Empfehlung.**
2. Alles als eigene Zeichnungen (stilisiert), keine zweite Karte.
3. Nur Satellite als Kachel zur Laufzeit, alles Übrige als eigene Zeichnung.

**U11 – Bilder bei wenig Platz (Punkt 8)**
1. In Stufe S2 und unter 900 px ohne Bilder; „Settings“ scrollt nie. **Empfehlung.**
2. Immer mit Bildern; „Settings“ darf in kleinen Fenstern scrollen.

**U12 – AOI „Point“ gegen `ENTSCHEIDUNGEN_2026-09-18.md` §2 (Punkt 9)**
1. Entfernen und als Nachtrag Otto vom 25.12.2026 in §2 vermerken („Punkt“ entfällt aus der AOI-Auswahl); UI-12 F4/F5
   und M5-69 im Log als ersetzt. **Empfehlung.**
2. Nur das Werkzeug ausblenden, die Annahme von Punkten (Upload, Rezept, API) bleibt.

**U13 – Gespeicherte Stände mit Punkt (Punkt 9)**
1. Gespeicherte AOI mit Punkt fällt ohne Meldung weg, die Suche läuft dann nicht neu. Eine Ebene mit Zuschnitt auf
   einen Punkt fällt weg mit „Some layers could not be restored.“; Upload und Rezept mit nur Punkten werden mit „A point
   has no area: upload a polygon or draw a rectangle“ abgelehnt. **Empfehlung.**
2. Ein Punkt wird beim Laden und Upload zu einem kleinen Quadrat (wie vor M5-69), mit Meldung.

**U14 – Backend aus M5-69 (Punkt 9)**
1. Ganz zurück: Route `…/pixel` weg, ein Punkt gibt überall `422` „needs an area“, die Zweige und Tests des Punkts
   entfallen. Alte Jobs bleiben lesbar, „Run again“ scheitert mit dem `422`. **Empfehlung.**
2. Nur die Annahme sperren (`422`), die Zweige bleiben vorerst als totes Wissen.

**U15 – „Add to layers“ gelisteter Einträge (Punkt 11)**
1. Wie „Add to layers“ der Ansicht: Text „Add to layers“ mit `plus`, gedrückt grün mit `check`, solange eine Ebene des
   Eintrags im Layer-Manager ist; ein zweiter Druck nimmt sie ohne Rückfrage heraus (Tooltip „Remove from layers“).
   **Empfehlung.**
2. Wie 1, aber der zweite Druck tut nichts (der Haken zeigt nur den Stand), herausnehmen nur im Layer-Manager.

**U16 – Bedienung für gelistete Raster (Punkt 12)**
1. „Display“ wie bei einer Ergebnis-Ebene: Band, Bereich mit Histogramm, Werte/%, „Auto-scale“ auf die 2–98 % des
   Blocks, Colormap, „Apply“, „Save“, Opacity. Bei „RGB“ nur die Wahl des Bands; Looks `colormap` und `classes` nur
   Opacity mit (i). **Empfehlung.**
2. Wie 1, aber ohne Histogramm (keine neue Statistik-Route): Perzentile nur 2/98 aus dem Block, sonst Werte.

**U17 – Statistik für Perzentile (Punkt 12, Backend)**
1. Neue Route `GET /rasters/{id}/statistics?bidx=` aus der gröbsten Übersicht, je Block-Fassung gemerkt, direkt über
   Policy, Plätze und `gateway` wie die Kacheln; die Kachel bleibt bei `rescale`. **Empfehlung.**
2. Die Kachel nimmt `p_min,p_max` und rechnet selbst je Kachel (Perzentile änderten sich dann von Kachel zu Kachel).

**U18 – Leere Suche (Punkt 13)**
1. Mit AOI „No results in the AOI for the chosen time range, nor within ±90 days.“ mit (i) „Try a larger AOI or another
   time range.“ in Abschnitt und Statuszeile; „— nearest scene: …“ ebenso mit „in the AOI“, ohne (i); ohne AOI wie
   heute. **Empfehlung.**
2. Wie 1, ohne (i).
3. Wie 1, das (i) nur im Abschnitt von „Search results“, nicht in der Statuszeile.

**U19 – Offenes Schloss (Punkt 14)**
1. Eigener Knoten in `icons.ts`: Bügel nach rechts aufgeschwungen, rechtes Bein frei über dem Körper, ≥ 3 Einheiten
   Lücke. **Empfehlung.**
2. Lucides `lock-keyhole-open`.
3. Der heutige Knoten mit noch höherem Bügel (um 6 statt 4 angehoben).

**U20 – Ende einer langen Prüfung ohne „Stop“ (Punkt 16)**
1. „Stop“ in Statuszeile und Kopf der Liste weg. Neue Suche und „Clear search results“ beenden wie heute; neue AOI,
   Datum, Filter, „Within AOI“ und „Evaluate“ beenden und leeren die Treffer (ohne „Search stopped.“). Zusätzlich endet
   eine Prüfung nach 2 000 geprüften Szenen, „Load more“ setzt fort. **Empfehlung.**
2. Wie 1, aber ohne Grenze von 2 000 (Ende nur bei 300 Treffern, Seitenende oder Änderung).
3. Wie 1, aber die bisherigen Treffer bleiben bei einer Änderung stehen (wie heute).

**U21 – Schnitt (alle Punkte)**
1. PR 1 „Layout“ mit den Punkten 1–5 und 13–17 (nur Frontend), PR 2 „Karte und Einträge“ mit 7, 8, 9, 11 und 12
   (Frontend und Backend). **Empfehlung.**
2. PR 1 mit den Punkten 1–5, 7, 8 (alles, was Platz und Aussehen betrifft), PR 2 mit 9, 11–17.

**U22 – Richtwert 400 Zeilen (PR 2)**
1. PR 2 darf darüber liegen; der PR-Text nennt Hinzugefügtes und reine Löschungen (Rückbau Punkt) getrennt. **Empfehlung.**
2. Der Backend-Rückbau von Punkt 9 wird eine eigene Folgeaufgabe (UI-14b); UI-14 sperrt nur die Annahme (`422`).

**U23 – Knopf, wenn der Zuschnitt nur als Job geht (Punkt 17)**
1. Ein Knopf „Start job and download“ an der Stelle von „Download“: bei Daten mit Key von Anfang an, bei Größe nach dem
   `413` mit `available`. Kein zweiter Knopf „Export as job“; Schätzung und Zeile des Jobs im Dialog wie heute.
   **Empfehlung.**
2. Wie 1, aber bei Größe fragt der Dialog schon beim Öffnen die Schätzung, damit der Knopf vor dem ersten Klick richtig
   heißt (eine Anfrage mehr je Dialog).
3. Zwei Knöpfe wie heute, „Export as job“ nur umbenannt.

**U24 – Dialog oder Tab zu, Seite gewechselt (Punkt 17)**
1. Das x schließt nur den Dialog, der Job läuft weiter. Solange die Seite offen ist, lädt sie das Ergebnis einmal
   selbst herunter. Nach dem Schließen des Tabs, einem Neuladen oder dem Wechsel der Seite lädt sie nichts mehr selbst;
   das Ergebnis steht unter „Jobs“. **Empfehlung.**
2. Wie 1, aber der automatische Download nur, solange der Dialog offen ist; nach dem x nur unter „Jobs“.
3. Das x bricht den Job ab und verwirft ihn (wie heute beim Index und bei ganzen Szenen).

**U25 – Fehlschlag (Punkt 17)**
1. „The job failed: <Grund>“ als Fehler im Dialog, der Knopf heißt wieder „Start job and download“ und stellt einen
   neuen Job; der gescheiterte bleibt in „Jobs“. Lehnt der Server das Stellen ab, steht sein Satz da und der Knopf ist
   gesperrt mit demselben Satz. **Empfehlung.**
2. Wie 1, aber statt eines neuen Jobs „Run again“ desselben Jobs im Dialog.

**U26 – Download ohne Klick (Punkt 17)**
1. Die Seite startet den Download selbst (wie heute beim Index und bei ganzen Szenen). Ist der Dialog noch offen, steht
   zusätzlich der Link „Download result“ für den Fall, dass der Browser ihn unterdrückt. **Empfehlung.**
2. Kein Download ohne Klick: Bei Erfolg wird der Knopf zu „Download result“ (Text der Statuszeile „The job is ready“).
   Der Name „Start job and download“ wäre dann nicht ganz wahr; er hieße „Start job“.

**U27 – Umfang von „Start job and download“ (Punkt 17)**
1. Nur der Zuschnitt (Key, Größe). Index und ganze Szenen in einer Datei je Auflösung bzw. Mehrband behalten „Download“,
   ihr Verhalten bleibt (nicht in „Jobs“, das x bricht ab). Alle Sperren der drei Dialoge bekommen ihren Grund.
   **Empfehlung** (kleinster Umbau; die Wege sind schon „ein Klick, dann die Datei“).
2. Auch Index und ganze Szenen heißen „Start job and download“, stehen in „Jobs“ und laufen nach dem x weiter (eine
   Regel für jeden Download, der ein Job ist; etwa 80 Zeilen mehr).

## 6. Nicht im Umfang

- Inspector-Inhalt und Legenden-Inhalt (A21f/A21d), Download-Dialog und -Knopf gelisteter Raster (A27) außer dem
  Tooltip aus Punkt 17, Layer-Manager,
  gespeicherter Stand (M6-39) und das ⚠ neben dem Stift, der Katalog als eigene Ansicht (UI-15).
- Was der WMS-Rückbau entfernt; UI-14 baut auf dessen Stand auf und baut nichts für WMS.
- [#620](https://github.com/oscipal/earthX/pull/620) (M5-48 PR 2) ist Voraussetzung für Punkt 17; PR 1 beginnt erst
  nach seinem Merge.

## 7. Prüfungen

**Schritt 0 vor dem Bau (beide PRs):** nach dem Merge des WMS-Rückbaus von `main` abzweigen, die Befunde aus §2 für die
Dateien des PR kurz nachlesen und Abweichungen im PR-Text nennen. PR 1 misst zuerst den Überlauf von „Search and area“
und Seitenleiste (Ansicht Sentinel-2, Ergebnis-Ebene, `FeatureAttributes`) bei den sechs Größen aus A2 und legt die
Schwellen von U5 fest.

**In der Sitzung, je PR** (nie zwei Läufe gleichzeitig, nur die betroffenen Pfade, sortiert):
- Frontend: `npx tsc -b --pretty false`, `npm run lint` und `npx vitest run` mit den Dateien der geänderten Bauteile.
- Backend (PR 2): `pytest` mit den Pfaden aus §2 Punkt 9 und den Tests von `listed_raster_route`, dazu
  `ruff check backend` und `lint-imports --config .importlinter` mit `PYTHONPATH=backend`. Unter `deploy/` ändert sich
  nichts; sonst liefe `test_deploy_setup.py` mit.
- Die volle Suite prüft die CI.

**Browser-Checks** bei 1280×800 und 360×740, hell und dunkel (Punkte 3 und 4 zusätzlich bei den Standardgrößen aus A2):

| PR | Checks |
|---|---|
| PR 1 | neu `ui-14-layout.cjs` (Punkte 1–4: nichts überlappt, Legende ziehen, Grenzen, Ort nach dem Neuladen, Rückweg, kein Scrollbalken links und rechts bei den Standardgrößen, gleiche Stufe beidseits); angepasst `ui-12-layout.cjs`, `map-legend.cjs`, `selection-block.cjs`, `ui-13-view.cjs`, `ui-13-search-panel.cjs`, `narrow-windows.cjs`, `within-aoi.cjs` (kein „Stop“), `computed-every-level.cjs`; neu `ui-14-export-job.cjs` (Punkt 17 mit Attrappe des Jobs: Key von Anfang an, Größe nach `413`, Erfolg mit Download ohne Klick, Fehlschlag, x während des Laufs, Neuladen ohne Download, jede Sperre mit Tooltip); Vitest `DownloadDialog.test.tsx`, `ExportJobOffer.test.tsx`, `store.confirmDownload.test.ts`, `RasterFileDialog`-Tests |
| PR 2 | neu `ui-14-map-entries.cjs` (Overlay Outlines auf allen Basiskarten, Vorschaubilder ohne fremde Hosts, kein Werkzeug „Point“, Upload eines Punkts abgelehnt, „Add to layers“ mit Haken und Herausnehmen, „Apply“ auf einem gelisteten Raster mit Legende in der Farbskala); angepasst `settings-panel.cjs`, `csp-foreign-hosts.cjs`, `raster-layer.cjs`, `vector-layer.cjs`, `data-catalogue.cjs`, `evaluate-coverage.cjs`, `terrain-3d.cjs`, `map-gl6.cjs`, `ui-12-search-panel.cjs`; `m5-69-point.cjs` entfällt |

Die Checks nutzen nur die Attrappen unter `frontend/e2e` und `tests/fixtures`, keine echte Quelle.

**Ottos Browserprüfung nach dem Bau** (1920×1080, 1280×800, 1280×720 und 360×740, hell und dunkel):
1. Suchen, Szene ankreuzen, „Crop to AOI“, Ebenen mit Legende anheften, die Seitenleiste öffnen. Unten überlappt nichts;
   mit Panel links offen und zu.
2. Legende an den Kopf fassen und ziehen: Sie hält an Panels, Knöpfen und der Reihe unten. Neu laden: Sie steht am
   gemerkten Ort. „Back to its place“ bringt sie zurück.
3. „Search and area“ und die Seitenleiste (Ansicht Sentinel-2, Ergebnis-Ebene) bei allen Größen ohne Scrollbalken;
   links und rechts gleich große Knöpfe.
4. Layer löschen: Enter löscht, Esc nicht.
5. Overlay „Outlines“ auf Satellite, Streets, Grey und Blank, hell und dunkel; Vorschaubilder in „Settings“.
6. Kein Werkzeug „Point“; eine GeoJSON-Datei mit einem Punkt hochladen: abgelehnt mit Satz.
7. Data catalogue: „Add to layers“ an einem Raster und an einem Vektor, Haken, zweiter Druck nimmt heraus; Schloss
   „Update key“ deutlich offen.
8. Raster eines gelisteten Eintrags wählen: Bereich und Colormap setzen, „Apply“, Legende folgt; einmal mit einer Kopie,
   einmal mit einem direkten COG.
9. Leere Suche mit AOI: neuer Text mit (i). Lange Prüfung in der AOI ohne „Stop“; neue AOI beendet sie.
10. Daten mit Key (Gesamtprobe M5-48 mit Silo): „Download crop“ zeigt gleich „Start job and download“, nach dem Job
    kommt die ZIP von selbst. Ein zweites Mal: während des Laufs das x drücken, die Datei kommt trotzdem. Ein drittes
    Mal: während des Laufs neu laden, es kommt keine Datei, das Ergebnis steht unter „Jobs“. Ein zu großer Zuschnitt
    Sentinel-2: erst „Download“, dann „Start job and download“. Über jedem gesperrten Download steht ein Grund.

Einen Prüfblock für `scripts/local-check.ps1` braucht dieser Plan nicht: Es gibt keine Migration, keine Datenbank und
keine Quelle. Kommt einer dazu, steht er im Bau-PR mit Marker nach `docs/lokale-pruefung.md`.

## 8. Antworten Otto

*offen*
