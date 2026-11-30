# M5-16 — Klassenanteile in der AOI

**Stand:** 29.11.2026, Plan **angenommen** (Otto, 29.11.2026: F1 = 1, F2 = 1, F3 = 1, Auslegungen gelten; §10), gebaut wie in §9. Keine CSV.
**Stufe B.** Höchstens zwei Draft-PRs.
**Aufgabe (Otto, 29.11.2026; M5-Plan §6.2, `adr/0030` F9):**

> Für Landbedeckung (Profil `land-cover`, heute WorldCover 2020/2021) zeigt die Statistik je Klasse den Anteil an der AOI, z. B. „Tree cover 34 %, Permanent water bodies 12 %“: nodata zählt nicht mit, Fläche in km² und Prozent. Gilt für die Vorschau-Statistik der Ansicht und für die Statistik eines Job-Ergebnisses, auch nach Maskieren oder Zuschnitt (Klassen bleiben seit M5-62 erhalten). Namen und Farben aus `band_classes`, keine Farben von Hand. Darstellung passend zum Klassen-Histogramm aus M5-62; Panels scrollen nie, keine Hinweistexte, Texte nur Englisch. Export der Anteile als CSV im bestehenden Download, wenn es dort passt (als Frage an mich). Bei AOI „Point“ (M5-69) zeigt die Statistik die Klasse des Pixels.

**Grundlagen:** `adr/0030` F9 (Antwort Otto 06.11.2026: Anteile aus der vorhandenen Ergebnis-Statistik), M5-62 (`band_classes`, Klassen je Band §14, Klassen-Histogramm), M5-69 (Punkt-AOI), NM4-19 (Statistik der Fläche), NM4-65 (Statistik eines Ergebnisses), `docs/ui/leitfaden.md`.

Belegstufen: **M** in dieser Session gemessen, **P** am Quelltext gelesen (Stand `main` nach #458), **A** eigene Ableitung.

---

## 1. Ausgangslage [P]

| Stelle | Heute |
|---|---|
| Vorschau der Ansicht | `ViewerControls.tsx` zeigt bei einer Klassenebene `ClassHistogram` (64 Balken in den Klassenfarben, ohne Regler). Die Zahlen kommen aus `viewMeasure.ts::measureView`: mit AOI über `POST /collections/{id}/statistics` (`api/area_statistics.py` → `processing/core.py::area_statistics`), ohne AOI aus der Statistik der ersten Szene (Tiler). Das Auftragsband ist immer `float32` (`areaQuestionOf`). |
| Statistik eines Ergebnisses | `ResultControls.tsx` zeigt `ClassHistogram`, wo das Ergebnis Klassen nennt (`info.legend`). Die Zahlen kommen aus `GET /results/{id}/statistics` (`api/result_tiles.py::result_statistics`): die Pixel, die `mask.tif` markiert, ab 4096 × 4096 auf einem gröberen Raster. |
| Zählung | `processing/statistics.py::BandStatistics` hält für Ganzzahlen bis 16 Bit ein Histogramm mit einem Fach je Wert, also die genaue Zahl jedes Werts. Ausgegeben werden nur Kennzahlen und 64 gezeichnete Fächer. |
| Klassen | `band_classes` der Registry (Wert, Name, Farbe); im Frontend `bandClasses.ts` (Ansicht über `classesOfBand`, Ergebnis über `classification:classes` der Bänder). |
| Punkt-AOI | Ein Pixel (M5-69); die Statistik hat `count` 1 oder 0. |

## 2. Lösung

### 2.1 Backend: Zahl je Wert und Fläche je Pixel

1. `BandStatistics.value_counts()` gibt für Ganzzahl-Bänder bis 16 Bit die Werte mit ihrer Zahl aus dem vorhandenen Histogramm, nichts wird neu gelesen. Gibt es mehr als `MAX_VALUE_COUNTS` (64) verschiedene Werte, oder ist das Band kein Ganzzahl-Band bis 16 Bit, fehlt die Liste. 64 reicht für alle Klassenlisten in Sicht (WorldCover 11, SCL 12, CORINE 44).
2. Beide Routen schreiben die Liste als `value_counts` (`[[value, count], …]`) neben `histogram` in die Statistik des Bands, dazu `pixel_area_m2`: die Fläche eines gezählten Pixels in der Mitte des gelesenen Rasters (auf dem gröberen Raster dessen Pixel), aus den vier Ecken in EPSG:4326 auf der flächentreuen Kugel (Radius 6 371 007,2 m). Das gilt für jedes CRS, auch Web Mercator.
3. Die Routen kennen keine Klassen. Die Liste ist allgemein, das Frontend ordnet sie den Klassen zu. So braucht die Ergebnis-Route keinen neuen Parameter, und die Klassen bleiben eine Wahrheit (Registry bzw. Ergebnis-Dokument).
4. Der Cache-Schlüssel der Flächen-Statistik steigt auf `area-statistics/v5`, sonst kämen alte Antworten ohne die Liste.

### 2.2 Frontend

1. **Ansicht:** Ein Klassenband fragt die Fläche in seinem eigenen Ganzzahl-Typ (`raster:bands` des Items, bei WorldCover `uint8`) statt in `float32`; sonst gäbe es keine Zahl je Wert. Andere Bänder bleiben bei `float32`.
2. **Anteile** (`classShares.ts`, rein rechnend, mit Tests): je Klasse mit mindestens einem Pixel Zahl, Anteil an den gültigen Pixeln (nodata zählt nicht) und Fläche (`count × pixel_area_m2`). Ein Wert ohne Klasse in der Registry zählt mit und erscheint mit seinem Wert als Name, ohne Farbfeld. Sortiert nach Anteil, absteigend.
3. **Darstellung** (in `ClassHistogram.tsx`, direkt unter dem Klassen-Histogramm, gleiche Breite, gleiche Farbfelder wie die Legende): je Zeile Farbfeld, Name, Prozent, km². Passen nicht alle Zeilen ohne Scrollen, fasst die letzte sichtbare Zeile den Rest als „Other“ zusammen; dessen Klassen stehen im Tooltip. Ermittelt wie die Zeilen von „Quick processing“ (`useQuickRows`): Höhe messen, so viele Zeilen weniger, bis nichts mehr überläuft. Kann das Zusammenfassen den Überlauf nicht beenden, bleiben alle Zeilen (A6).
4. **Ein Pixel** (Punkt-AOI, oder eine Fläche mit genau einem Pixel): eine Zeile mit Farbfeld, Name und Wert, ohne Prozent und km². Ist das Pixel nodata, keine Zeile.
5. **Ohne Zuschnitt auf die AOI** (Statistik der ersten Szene): keine Anteile, das Klassen-Histogramm bleibt wie heute (F3).

### 2.3 Zahlenformat (A1)

Nach der Zahlenregel der Oberfläche (`numberFormat.ts`, NM4-21): Prozent ganzzahlig und ohne Leerzeichen („34%“), unter einem halben Prozent „<1%“; km² mit drei geltenden Stellen und höchstens drei Nachkommastellen („12.3 km²“, „0.041 km²“, „1230 km²“), unter 0,01 km² in m² („4120 m²“), damit eine kleine Klasse nicht als „0 km²“ oder in wissenschaftlicher Schreibweise erscheint.

## 3. Was sich nicht ändert

- Keine neue Route, kein neues Feld in Rezept oder Ergebnis-Dokument; der Worker bleibt unverändert. Die Statistik im Ergebnis-Dokument (`earthx:statistics`) bekommt die Liste nicht (nur die Routen).
- Keine Farben von Hand: Farbfelder nur aus `band_classes` bzw. `classification:classes`.
- Klassen nach Schritten: wie M5-62 §14. Wo ein Ergebnis keine Klassen mehr nennt (Band math, `bilinear`), gibt es keine Anteile.

## 4. Genauigkeit [A]

- Die Fläche je Pixel gilt in der Mitte des gelesenen Rasters. Über eine AOI von 100 km Nord-Süd ändert sich die Pixelfläche in EPSG:4326 um etwa 1–2 %; der Anteil in Prozent ist davon nicht betroffen (gezählt werden Pixel).
- Auf dem gröberen Raster (Fläche > `MAX_AREA_PIXELS`, Ergebnis > 4096²) sind Zahl und Fläche geschätzt (`nearest` bzw. Übersicht); die Anteile bleiben gut, die Summe der km² weicht um Randpixel ab.
- `mask.tif` und der Zuschnitt rastern mit `all_touched`: Die Summe der km² ist etwas größer als die Fläche der AOI.

## 5. Schnitt

- **Ein Draft-PR** ([#464](https://github.com/oscipal/earthX/pull/464), Branch `claude/serene-pasteur-6dvklz`): Plan, Backend (§2.1), Frontend (§2.2), Tests, Browser-Check `frontend/e2e/class-shares.cjs`, Entscheidungslog. Geplant waren zwei PRs. Die Sitzung ging davon aus, nur auf diesen einen Branch pushen zu dürfen, deshalb liegt alles in einem PR. Das stimmt nicht: Eine Sitzung kann für einen zweiten PR einen weiteren `claude/`-Branch anlegen (A2, [#471](https://github.com/oscipal/earthX/pull/471); Berichtigung Doku-Runde 30.11.2026). Er liegt mit den Tests über dem Richtwert von 400 Zeilen; die Commits sind nach Backend und Frontend getrennt.
- **CSV** (F1): erst nach Ottos Antwort, als zweiter PR.

## 6. Tests

- `test_statistics.py`: `value_counts` für `uint8`/`uint16`/`int16`, mehr als 64 Werte, `float32`, leeres Band; Reihenfolge der Blöcke egal.
- `test_area_statistics*` bzw. `test_core*`: eine Klassen-Fläche mit nodata (nodata nicht in der Liste, Summe = `count`), `pixel_area_m2` in EPSG:4326 und in einem metrischen CRS, Punkt-AOI (ein Pixel).
- `test_result_tiles.py`: Ergebnis mit Klassen, maskiert (ausgeblendete Klasse fehlt), gröberes Raster; `float32` ohne Liste.
- Frontend: `classShares.test.ts` (Anteile, nodata, unbekannter Wert, ein Pixel, Format), Komponenten-Test, Browser-Check.

## 7. Was Otto lokal ausführt

Nichts Neues. Die Items von WorldCover brauchen `raster:bands` mit `uint8` (seit M5-62 §13.1); wer die Items damals nicht neu erzeugt hat, holt das nach (`docker compose run --build --rm materialize esa-worldcover-2020 --force`, ebenso `-2021`).

## 8. Fragen an Otto

**F1 — CSV der Anteile im Download**
1. Kein CSV jetzt; die Anteile stehen nur im Panel. Der Download (Zuschnitt und Export-Job) bleibt wie er ist. **(Empfehlung)** Begründung: Der Download rechnet heute keine Statistik der AOI; eine CSV dort hieße, die Zählung in `access/download.py` und `processing/export.py` nachzubauen (zweiter Rechenweg), oder sie im Browser aus der Vorschau-Statistik zu schreiben, die auf gröberem Raster geschätzt sein kann und dann nicht zur Datei im ZIP passt.
2. `CLASSES.csv` (value, class, colour, pixels, percent, km2) im ZIP von „Download crop“ und Export-Job, gezählt aus der geschriebenen Datei (genau, nach Maske/Zuschnitt). Etwa 120–150 Zeilen mehr, eigener PR.
3. CSV als Knopf am Panel der Anteile, aus den angezeigten Zahlen im Browser.

**F2 — Darstellung bei wenig Platz**
1. Liste unter dem Klassen-Histogramm; was nicht passt, wird zur Zeile „Other“ (Tooltip nennt die Klassen). **(Empfehlung)**
2. Das Klassen-Histogramm wird durch die Liste ersetzt (je Klasse ein waagrechter Balken in ihrer Farbe mit Prozent und km²); spart Höhe.
3. Anteile nur als Tooltip auf den Balken des Klassen-Histogramms.

**F3 — Ansicht ohne Zuschnitt auf die AOI**
1. Keine Anteile; sie gelten „in der AOI“. Das Klassen-Histogramm bleibt. **(Empfehlung)**
2. Anteile der ersten Szene (Statistik des Tilers mit Zahl je Klasse).

### 8.1 Auslegungen (gelten, wenn du nicht widersprichst)

- **A1:** Zahlenformat wie §2.3.
- **A2:** Ein Wert ohne Klasse in der Registry zählt mit, als Zeile mit dem Wert als Name und ohne Farbfeld (kommt bei WorldCover nicht vor).
- **A3:** Ein Klassen-Ergebnis in `float32` (M5-62 A3, heute nur bei Items ohne Datentyp) hat keine Anteile; die Routen zählen Werte nur bei Ganzzahlen bis 16 Bit.
- **A4:** „Ein Pixel“ heißt: die gezählte Fläche hat genau ein Pixel. Das trifft jede Punkt-AOI und eine winzige Fläche gleich.
- **A5:** Die Anteile gelten für jedes Band mit Klassen, nicht nur für das Profil `land-cover` (z. B. SCL als Ergebnis-Band): dieselbe Regel wie Legende und Histogramm aus M5-62.
- **A6:** Im schmalen Sheet (unter 900 px) scrollt der Inhalt der Einstellungen schon auf `main`, ohne die Anteile (gemessen bei 360 × 740: 482 px Inhalt in 241 px). Dort hilft „Other“ nicht; die Liste bleibt vollständig, statt auf eine nichtssagende Zeile „Other 100%“ zu schrumpfen.

## 9. Stand der Umsetzung (29.11.2026)

| Teil | Stelle |
|---|---|
| Zahl je Wert aus dem Histogramm | `backend/earthx/processing/statistics.py::BandStatistics.value_counts` |
| Fläche eines Pixels, Felder der Routen | `backend/earthx/processing/core.py::pixel_area_m2`, `class_figures`; `api/area_statistics.py` (Schlüssel v5), `api/result_tiles.py::result_statistics` |
| Lesen der Felder | `frontend/src/histogram.ts::histogramOf` (`Histogram.values`) |
| Anteile, Format | `frontend/src/classShares.ts` |
| Anzeige, „Other“, ein Pixel | `frontend/src/components/ClassHistogram.tsx`, `index.css` (`.class-shares`) |
| Ansicht im Typ des Klassenbands | `frontend/src/viewMeasure.ts::areaQuestionOf` |

**Gemessen [M]:**
- Backend: `test_statistics.py::TestValueCounts`, `test_class_shares.py` (Zählung, nodata, ausgeblendete Klasse, gröberes Raster, Punkt auf einer Klasse und auf nodata, Pixelfläche in UTM, EPSG:4326, Web Mercator und über den Antimeridian), `test_result_class_shares.py` (Ergebnis-Route).
- Frontend: `classShares.test.ts`, `ClassHistogram.test.tsx`, `viewMeasure.test.ts` (Auftrag in `uint8`).
- Browser-Check `frontend/e2e/class-shares.cjs` (hell und dunkel, 1280 × 800 und 360 × 740): Ansicht mit AOI (Auftrag in `uint8`, zehn Klassen nach Anteil, Farben der Registry, nichts abgeschnitten), Punkt (Klasse des Pixels), Ergebnis nach „Mask by classes“ (Tree cover fehlt). Bei 1280 × 800 passen alle Zeilen, „Other“ prüft der Komponenten-Test.

## 10. Antworten von Otto (29.11.2026)

> F1 = 1, F2 = 1, F3 = 1, die Auslegungen (Prozent, km², alle Bänder mit Klassen inkl. SCL) gelten. Das Scrollen des Einstellungs-Sheets bei 360×740 ist erlaubt (rechte Leiste, Otto 25.11.).

- **F1 = 1:** keine CSV; die Anteile stehen nur im Panel. Der Download bleibt unverändert.
- **F2 = 1:** Liste unter dem Klassen-Histogramm mit Zeile „Other“, wie gebaut.
- **F3 = 1:** ohne Zuschnitt auf die AOI keine Anteile, wie gebaut.
- **A1–A5** gelten. **A6** ist damit bestätigt: Das schmale Sheet der rechten Leiste darf scrollen, die Liste bleibt dort vollständig.
