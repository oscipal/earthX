# Nach der M4-Abnahme: gesammelte Punkte

**Pflege:** Dieses Backlog pflegt nur der Planungs-Chat bzw. Otto. Sessions ändern es nicht; Erledigtes tragen sie als Log-Zeile mit PR-Nummer in `docs/ENTSCHEIDUNGSLOG.md` ein (Otto, 26.10.2026).

Stand: 27.10.2026. Otto hat entschieden, zuerst alles bis zur M4-Abnahme (M4-20) fertig zu machen. Danach werden diese Punkte der Reihe nach aufgegriffen. Reihenfolge laut Log vom 24.10.2026: DOC-01, dann UI-01 und UI-02; NM4-01 und NM4-02 als Stufe A daneben. Für die übrigen Punkte entscheidet Otto die Reihenfolge.

> **Regel für alle Pläne (Otto, 30.10.2026):** Screenshots und andere Bilder der Browserprüfung kommen nicht ins Repo; die Prüfung wird im PR beschrieben.

## Übersicht (Stand 01.11.2026, vor dem Wechsel zu M5)

Otto (01.11.2026): erst das Backlog abschließen, dann M5. Die ADR-Sessions M5-01, M5-02, M5-05 laufen bereits; ihre PRs bleiben bis dahin liegen.

**Offen vor M5:**

| Reihenfolge | Punkt | Aufgabe | Stand |
|---|---|---|---|
| 1 | 29 | NM4-29b 512er-Kacheln | **erledigt**, PR #270 (gemergt) |
| 2 | 72 | UI-03 Seitenleiste, Processing-Panel, Processing-Manager, Quick processing, Messung über die AOI | **erledigt** (#277, #279 – Fenster durch #283 ersetzt –, #280, #282, #283; 03.11.2026) |
| 4c | 75 | NM4-75 Download mit Wahl der Bänder und der Form (je Band, je Auflösung, ein mehrbandiges TIF; `exports/`, `BANDS.txt`) | **erledigt**, PR #284 (gemergt 03.11.2026; adr/0028; Form-Frage nur bei gemischten Auflösungen; Ausgabe in der Projektion der Quelle; kein Auflösungsfaktor im Dialog; Ottos Skript-Prüfung grün) |
| 3 | 44, 70 | NM4-44 `npm audit` und veraltete Browser-Skripte | **erledigt**, PR #278 (7 von 8 Meldungen behoben, alle sechs Skripte grün; Node ≥ 22.22.2, `engines`) |
| 4 | 68, 63 | NM4-68 Backend aufräumen: drei wacklige Tests, Zielraster von `reproject` einmal berechnen | ohne Plan-Datei, Auftrag als Text (Otto, 01.11.2026); **erledigt**, PR #276 |
| 4b | 74 | NM4-44b maplibre-gl 5.24 → 6.x (kritische Lücke im Attributionstext) mit Sichtprüfung der Karte und e2e-Lauf | **erledigt** (gemergt 03.11.2026); nach dem Wechsel im Ordner `frontend` `npm install` nötig |
| 6 | 77 | DS-03c Suche je Überflug (alle Filter, Vorgabe per pass) und Filter „AOI coverage ≥ n %“ | **erledigt**, PR #293 (gemergt 06.11.2026; erledigt Punkt 67 mit) |
| 5 | 73 | UI-04 Einheitlichkeit (mit 21, 22, 58) | **erledigt** (#285, #286, #287, #288, #289, #290, #291, #292; 05.11.2026) – Leitfaden `docs/ui/leitfaden.md` |
| – | – | Runner-Image neu bauen (Otto) | **erledigt** 01.11.2026: `earthx-runner:0.5.0+g9cc8d863`, Rezept mit `normalize` Version 4 bitgleich zur Plattform (`runner-pruefung.ps1`) |

**Auf Ottos Wunsch (sonst nach M5):** 60 gleiche Normalize-Werte je Stapel, 69 Warnung bei anderer Pixelgröße.

**Stand 06.11.2026:** Alles vor M5 ist erledigt. Nächste Schritte: `live-smoke` von Hand, Browsertest mit der Checkliste, dann M5 (geparkte ADR-PRs M5-01, M5-02, M5-05).

**Für M6 vorgemerkt:** 3, 35, 46, 47, 48 (Rechenort), 49, 61, 76, 78, 79; dazu „Offen im Entscheidungslog“ unten.

Alle übrigen Punkte sind erledigt, aufgegangen oder entfallen (je Punkt vermerkt).

## Neu (Plan-Dateien unter `docs/plans/querschnitt/`)

1. **Jahr in der Copernicus-Attribution** (Fund vom 20.10.2026, `provenance.json` des Runners).
   - **Plan:** `querschnitt/nm4-01-attribution-jahr.md`
   - **Erledigt:** NM4-01, PR #190 (25.10.2026).
   - **Befund:** Dort steht „Contains modified Copernicus Sentinel data 2026“, die Szene ist aber vom 29.07.2025.
   - **Vermutung:** Das Jahr kommt aus dem aktuellen Datum statt aus der Aufnahme.
   - **Aufgabe (Stufe A):**
     - zuerst den Wortlaut der Copernicus Sentinel Data Terms mit Quelle prüfen,
     - dann das Jahr aus dem Aufnahmedatum ableiten, bei mehreren Jahren als Spanne, etwa „2024–2025“,
     - eine Stelle für alle Downloads (Zuschnitt, Export, Job, Runner, Linkliste der Originale) und für `citation.bib`.
2. **Zuschnitt und Export auf die Sortierung des Mosaik-Jobs angleichen** (M4-17, Frage 2, 20.10.2026).
   - **Plan:** `querschnitt/nm4-02-sortierung-zuschnitt.md`
   - **Erledigt:** NM4-02, PR #192 (25.10.2026); Version 0.4.3.
   - **Befund:** Die Regel „erstes gültiges Pixel“ ist überall dieselbe, die Reihenfolge der Szenen aber nicht:
     - Mosaik-Job und Mosaik-Kachel sortieren nach Ziel-CRS und Item-ID,
     - Zuschnitt und Export folgen der Reihenfolge der Auswahl.
   - **Folge:** In schmalen Überlappungen kann die Vorschau eine andere Szene zeigen als der Zuschnitt.
   - **Aufgabe (Stufe A):** dieselbe Sortierfunktion für Zuschnitt und Export verwenden. Weil sich dadurch die Bytes des Zuschnitts ändern, gehört die Änderung in die Versionierung.
3. **Absolute URL für den Link `tiles`** im Ergebnisdokument (M4-13c-5). Heute ist der Link relativ, ein API-Client ohne den gemeinsamen Proxy findet den `tiler` damit nicht. Spätestens mit der öffentlichen API in M6 nötig.
   - **Plan:** `querschnitt/nm4-03-tiles-url-absolut.md`
   - **Erledigt:** NM4-03, 25.10.2026, Draft-PR [#193](https://github.com/oscipal/earthX/pull/193); `EARTHX_TILER_URL`.
   - **Vermerk für M6 (Otto, 25.10.2026):** Die übrigen Links des Ergebnisdokuments und des Auftrags bleiben relativ. Sie liegen auf `api` selbst und lösen sich gegen die Dokument-URL auf. Mit der öffentlichen API (M6) neu prüfen; ein mögliches `EARTHX_API_URL` nach dem Muster von `EARTHX_TILER_URL` wäre dann eine eigene Entscheidung.
4. **Mosaik mit Operator im Kachel-Pfad,** also eine Vorschau des Mosaik-Jobs mit Band math (M4-17, Frage 4).
   - **Plan:** `querschnitt/nm4-04-mosaik-mit-operator.md`
   - **Backend erledigt:** PR #215 (gemergt 28.10.2026; Otto: §11 Fragen 1–6 Option 1, Frage 7 Option 3). Mosaik-Kachel nimmt `op`/`params` wie die Item-Kachel, rechnet wie der Job (erst Mosaik, dann Schritte), ab z8, höchstens 4 Assets mit Schritten, URL bis 7 168 Byte (sonst `414`). Messskripte unter `scripts/tile-bench/`. Otto-Messung 28.10.2026 (lokal, echte Quelle, 4 Szenen über die UTM-Grenze 31/32, `red`+`nir`, NDVI, z10, 512 px): kalt 6,0 s, warm 0,16 s.
   - **Frontend erledigt:** NM4-04b, PR #221 (gemergt 28.10.2026), mit Ottos Regeln: Live-Vorschau über angehakten Szenen, „Hide results“ blendet auch die Auswahl aus (Haken bleiben), Anhaken bei „Hide“ schaltet auf „Show“, zuletzt angehakte Szene oben.
5. **Processing auf einem Ergebnis** (Otto, 20.10.2026), also ein Job-Ergebnis als Eingabe eines neuen Rezepts.
   - **Otto, 31.10.2026:** „gerechnete layer sollen auch wieder prozessiert werden können“ – das ist NM4-05b; in der Frontend-Reihe nach vorne gezogen.
   - **Erledigt (NM4-05b mit NM4-06, PR #263, 31.10.2026):** Ergebnis als eigene Entität (Bandvorrat = Ausgabebänder des Jobs, oben „From result: …“, Kette im Tooltip; technisch adr/0019 Option 2, „Nachtrag NM4-05b“ ändert F2/F3); ⚙ ohne Auftragskopie ausgeblendet; Zuschnitt über mehrere Überflüge mit „This pass only“ (Vorgabe) / „All passes (n jobs)“, ohne „Run as“; mehrere Datensätze: nur der Datensatz des Kopfes.
   - **Plan:** `querschnitt/nm4-05-processing-auf-ergebnis.md`
   - **Vorlage:** `adr/0019` (PR #204, 26.10.2026), Empfehlung Option 2: ⚙ am Ergebnis-Layer öffnet das Panel mit dem Auftrag des Jobs, bisherige Schritte gesperrt vorn, neue dahinter, alles als ein Auftrag neu gerechnet; nur Frontend. Entschieden: F1–F5 je Option 1 (Otto, 26.10.2026). Umsetzung: `querschnitt/nm4-05b-processing-auf-ergebnis.md`.
   - **Warum eine Vorlage nötig ist:** Das ist eine neue Art von Eingabe neben Datensatz und Item. Sie berührt „Eingaben per Referenz“ (S3), B8, Herkunft und Ablauf nach 7 Tagen.
   - **Aufgabe:** zuerst eine Entscheidungsvorlage (Stufe C), dann die Umsetzung.
   - **Abgrenzung zu UI-01:** UI-01 sperrt bis dahin den Processing-Knopf bei Ergebnis-Layern mit Grund (UI-01 §1 Punkt 11).
6. **Gemergter Zuschnitt als ein Objekt im Panel** (Otto, 20.10.2026).
   - **Zusammengelegt (29.10.2026):** wird mit NM4-05b umgesetzt; nicht einzeln starten.
   - **Erledigt** mit NM4-05b, PR #263 (31.10.2026).
   - **Geändert (Otto, 31.10.2026, mit #264):** „Area“ beim Process aus einem gemergten Zuschnitt nicht mehr fest: „AOI only“ (Vorgabe) oder „Full scene“; „Run as“ bleibt weg, mehrere Überflüge mit „This pass only / All passes“. „Process“ aus der Ansicht öffnet die Originalbänder, nicht den Index.
   - **Plan:** `querschnitt/nm4-06-zuschnitt-als-ein-objekt.md`
   - **Heute:** Wird Processing aus einem Layer gestartet, der schon gemergt und auf die AOI zugeschnitten ist, bietet das Panel trotzdem „Run as: One job / per pass / per scene“ an.
   - **Soll:**
     - kein „Run as“,
     - „Area“ fest auf „AOI only“,
     - genau ein Auftrag (Mosaik des Überflugs mit AOI).
   - **Sonderfall:** Bei Szenen mehrerer Überflüge sagt das Panel mit Grund, dass ein einzelner Auftrag nicht geht.
   - **Aufgabe:** Stufe A, nur Frontend. Der frühere Entwurf (M4-33, nie im Repo) ist in NM4-06 aufgegangen.
7. **Bandauswahl im Panel** (Otto, 22.10.2026).
   - **Plan:** `querschnitt/nm4-07-bandauswahl.md`
   - **Ein Band:** Hat das Item bzw. Asset nur ein Band (etwa DEM `data` oder ein Ergebnis), ist es beim Öffnen des Panels automatisch gewählt.
   - **Alle Bänder:** Mit einem Knopf „Select all bands“ (und „Clear“) werden alle Bänder gewählt.
   - **Grenze:** Je Auftrag gilt die Obergrenze von 16 Assets bzw. Bändern (M4-07b F5). Hat ein Datensatz mehr, wählt „Select all“ keine stille Teilmenge, sondern sagt es mit Grund. Welche Assets dabei als Bänder zählen, prüft die Aufgabe; Hilfs-Assets wie `visual`, `thumbnail` oder `scl` zählen eher nicht. Bei Unklarheit ist das eine Frage an Otto.
   - **Aufgabe:** Stufe A, nur Frontend. Bänder aus dem Ausdruck kommen weiter automatisch dazu (M4-13c).
   - **Erledigt:** NM4-07, PR #216 (27.10.2026). Neues Registry-Pflichtfeld `auxiliary_assets` (S2 L2A: `visual`, `preview`), `adr/0014` §15s.
   - **Folge (Otto, 27.10.2026):** Die Grenze von 16 und die Auswahl oben entfallen mit Punkt 43.
8. **Methodentext ins Rezept, `methods.txt` entfällt** (Otto, 22.10.2026).
   - **Plan:** `querschnitt/nm4-08-methodentext-ins-rezept.md`
   - **Erledigt:** NM4-08, PR #201 (26.10.2026). Text in `recipe.json` → `provenance.methods`; ZIPs ohne `methods.txt`; Link `methods` der API bleibt; Runner schreibt den Text in `provenance.json`. `adr/0014` §15r, `adr/0016` §12c.
   - **Soll:** `recipe.json` trägt den Methodentext im Block `provenance` als Feld `methods`. Dieser Block geht nicht in den Hash ein, und der Runner trennt ihn beim Einlesen ab (M4-16 F3). Die eigene Datei `methods.txt` entfällt im ZIP und im Runner.
   - **Folgen:**
     - die Definition der Download-Inhalte aus M4-30 und `TEXT_FILES` (M4-19a) anpassen,
     - der Runner schreibt den Text ebenfalls in seine `recipe.json`,
     - Link und Ausgang `methods` in der API: im Plan klären, ob sie bleiben oder entfallen,
     - Nachtrag in `adr/0014`.
   - **Kein Knopf zum Kopieren,** nirgends im Frontend (Otto, 22.10.2026). Die Einträge „Methods“ und „Copy“ der Jobliste entfernt UI-01 (§1 Punkt 12).
   - **Aufgabe:** Stufe A, Backend und Runner.
9. **Feste Gruppenköpfe in den Suchergebnissen** (Otto, 22.10.2026).
   - **Erledigt** mit NM4-55, PR #242.
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-55 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-09-feste-gruppenkoepfe.md`
   - **Soll:** Beim Scrollen durch die Suchergebnisse bleibt der Kopf der aktuellen Gruppe oben stehen, solange Einträge dieser Gruppe sichtbar sind. Der Kopf der nächsten Gruppe schiebt ihn dann hinaus („sticky header“).
   - **Gilt mit allem, was im Kopf steht:** Name der Gruppe, Anzahl („loaded (of N)“), „Select all“ der Gruppe (M4-29) und Auf- und Zuklappen.
   - **Zu prüfen:** Der Kopf verdeckt keinen Eintrag, das Nachladen weiterer Treffer am Listenende greift weiter, und das Verhalten passt auch auf schmalen Bildschirmen.
   - **Aufgabe:** Stufe A, nur Frontend. Weil UI-01 die Leisten und Panels neu ordnet, kommt der Punkt nach UI-01 oder wird dort mit aufgenommen.
10. **Laufnummer und Band-Chips für Ergebnisse von Schritten** (Otto, 22.10.2026).
   - **Erledigt** mit NM4-43 (adr/0020, #236–#255).
   - **Stand 27.10.2026:** geht in Punkt 43 (NM4-43, `adr/0020`) auf; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-10-schritt-namen-und-chips.md`
   - **Format (Otto):** Schritt-Titel „1. Band_Math_1“, „2. Normalize_2“ usw. Die Nummer steckt auch im Namen des Ergebnisbands: Schritt 1 gibt das Band `Band_Math_1` aus, nicht mehr `band_math`.
   - **Eigener Name (Otto):** Der Name des Ergebnisbands lässt sich je Schritt umbenennen, etwa `ndvi`. `Band_Math_1` ist nur die Vorgabe. Der eigene Name steht im Rezept, erscheint als Chip und im Titel und gilt in den folgenden Schritten. Im Plan zu klären: erlaubte Zeichen und Länge, keine Doppel innerhalb der Kette, keine Kollision mit Bandnamen des Datensatzes, Umbenennen nachdem spätere Schritte den alten Namen schon nutzen (mitziehen oder Hinweis).
   - **Gleiches Format wie die Bänder:** Das Ergebnisband eines Schritts erscheint in den folgenden Schritten als Chip im selben runden Format wie die Bänder des Datensatzes (M4-13c). Ein Klick fügt es in den Ausdruck ein, wie bei den Band-Chips. So ist klar, womit man weiterarbeiten kann.
   - **Nur verfügbare Bänder:** Ein späterer Schritt zeigt nur die Chips, die nach den vorigen Schritten noch vorhanden sind (nach Band math nur dessen Ergebnisband, nach `mask` die Bänder ohne die Schicht). Die Regel kommt aus dem Backend, das Frontend baut sie nicht nach (wie in M4-18b).
   - **Folgen, im Plan zu klären:**
     - Der Bandname ändert Rezept, Hash und Bytes des Ergebnisses (Bandbeschreibung in `result.tif`), gehört also in die Versionierung (`op_version` bzw. `earthx.__version__`), mit Nachtrag in `adr/0014`.
     - Woher die Laufnummer kommt (Platz in der Kette, ab 1), und ob alte Rezepte mit `band_math` weiter angenommen werden.
     - Groß- und Kleinschreibung sowie erlaubte Zeichen gegen die bestehenden Regeln für Bandnamen im Ausdruck prüfen; bei Konflikt Frage an Otto.
     - Kachel-Pfad (M4-18b), Runner und Methodentext ziehen mit.
   - **Aufgabe:** Stufe B (ändert Ergebnis-Bytes), Backend und Frontend.
11. **Normalize klarer und mit mehreren Methoden** (Otto, 22.10.2026).
   - **Backend erledigt:** NM4-11, PR #244 (31.10.2026): `normalize` Version 3 mit `method` (linear, Perzentile, Z-Score, robust) und gemessenen Werten im Rezept (Messung vorher über die Statistik-Route aus NM4-19), bitgleich Kachel/Job/Runner. Frontend: NM4-11b (Plan im Abschnitt), nach NM4-43e. Wiedervorlage „gleiche Werte für alle Aufträge“ (Punkt 60).
   - **Frontend erledigt:** NM4-11b, PR #269 (gemergt 01.11.2026): Feld „Method“ mit vier Methoden, Messung über die Statistik-Route (höchstens vier zugleich im Stapel), Zielbereich-Vorgabe 0–1, messende Methoden ohne AOI und hinter `reproject` gesperrt; `NORMALIZE_V3` gelistet. Otto, 01.11.2026: Normalize wirkt im Bandvorrat an Ort und Stelle (danach ist z. B. „red“ das normalisierte Band); ⚙ am Ergebnis behält die gespeicherten Werte. Exakte Messung im Job: Punkt 71.
   - **Stand 27.10.2026:** wartet auf die Entscheidung zu Punkt 43.
   - **Plan:** `querschnitt/nm4-11-normalize-methoden.md`
   - **Klarer:** Im Panel steht kurz, was der Schritt tut, mit Beispiel (etwa „NDVI −1…1 → 0…1“) und der Formel der gewählten Methode. Die Felder tragen verständliche Namen und Hilfetexte (Englisch).
   - **Methoden, Vorschlag:**
     - linear von einem festen Bereich auf einen anderen (heute, `normalize` v1),
     - Z-Score: (x − Mittelwert) / Standardabweichung,
     - über Perzentile, etwa 2–98 %, auf einen Zielbereich, mit Clip,
     - eventuell robust über Median und Interquartilsabstand.
   - **Kern der Sache, im Plan zu klären:** Z-Score und Perzentile brauchen Statistik über die ganze Eingabe.
     - Im Job heißt das zwei Durchgänge oder eine Statistik vorab; Rechenzeit, Speicher (500 MB) und Bitgleichheit (zweimal gerechnet, Cloud gegen Runner) müssen halten.
     - In der Kachel-Vorschau darf die Statistik nicht je Kachel gerechnet werden, sonst passen Kacheln nicht zusammen und die Vorschau weicht vom Job ab. Optionen: Statistik einmal je Auftrag vorab, oder Vorschau nur für die lineare Methode.
     - Ob die Werte (Mittelwert, Perzentile) im Rezept stehen, damit Rezept und Ergebnis eindeutig sind, oder erst im Lauf entstehen.
     - Perzentile deterministisch wie in M4-32 (festes Histogramm), Weg wiederverwenden.
     - Je Band oder ein Bereich für alle Bänder.
   - **Vorher:** Stand der Technik mit Quellen recherchieren (Compute-Relevanz), etwa rio-tiler/GDAL-Statistik, scikit-learn-Skalierer, übliche Verfahren in der Fernerkundung.
   - **Aufgabe:** Stufe B, Backend und Frontend; neue `op_version` bzw. neuer Parameter `method`, Nachtrag in `adr/0014`, Kostenfaktor messen.
12. **Anheften ohne zweiten Klick** (Otto, 22.10.2026, aus M4-17c).
   - **Erledigt** mit NM4-54, PR #272 (Code war schon da, Randfälle getestet).
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-54 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-12-anheften-ohne-zweiten-klick.md`
   - **Heute:** „Add to layers“ bei einer Teilauswahl, deren Mosaik noch lädt, weist ab („The mosaic of this time step is still loading — add it to the layers in a moment.“); erst ein zweiter Klick heftet an.
   - **Soll:** Der Knopf zeigt „Loading…“ und heftet den Layer automatisch an, sobald das TileJSON da ist. Bei einem Fehler bleibt die bestehende Meldung.
   - **Aufgabe:** Stufe A, nur Frontend; Test, der am heutigen Code scheitert.
13. **`docs/plans/` je Meilenstein aufräumen** (Otto, 22.10.2026).
   - **Erledigt:** DOC-01 (`querschnitt/doc-01-plaene-je-meilenstein.md`), 24.10.2026.
   - **Soll:** ein Unterordner je Meilenstein, etwa `docs/plans/m0/` … `docs/plans/m4/`, `docs/plans/vp3/` (UI-01, UI-02); Dateinamen bleiben.
   - **Zeitpunkt:** nach M4-20 und vor dem Start von UI-01, wenn keine Session läuft. Grund: Startsätze und Verweise laufender Sessions zeigen auf die alten Pfade.
   - **Umfang:**
     - Verschieben mit `git mv`, damit die Historie erhalten bleibt.
     - Alle Verweise nachziehen: Pläne untereinander, `adr/`, `ENTSCHEIDUNGSLOG.md`, `KLAERUNGEN.md`, `projektplan.md`, `architekturplan.md`, README, Kommentare im Code und in Tests. Verweise in `CLAUDE.md`, `.github/` und `.claude/` nur mit Ottos Erlaubnis; die Session listet sie im PR.
     - Prüfung, dass kein Verweis auf `docs/plans/<datei>` ohne Unterordner übrig ist (Suche im PR belegen), am besten als kleiner Test.
     - Neue Startsätze lauten dann etwa „Führe Aufgabe UI-01 aus `docs/plans/vp3/ui-01-app-rahmen.md` aus.“
   - **Zu klären im PR:** wohin Querschnittsdateien ohne Meilenstein gehören (etwa Zusätze über mehrere Aufgaben); Vorschlag: zum Meilenstein, in dem sie entstanden sind.
   - **Aufgabe:** Stufe A, nur Doku, Sonnet mittel.
14. **Schnellrechnungen (Index-Knöpfe)** (Otto, 22.10.2026; Grundlage `projektuebersicht.md` §8: „datensatzspezifische Presets … bauen auf Band-Math auf“).
   - **Backend erledigt:** NM4-14, PR #251 (30.10.2026): Registry-Feld `index_presets` (S2: NDVI, NDWI, NDSI, NBR, EVI nach Awesome Spectral Indices; DEM leer), Prüfung beim Start; ein Knopf legt denselben `band_math`-Schritt an wie von Hand. Frontend: NM4-14b nach NM4-43e PR 2.
   - **Frontend (Otto, 31.10.2026, Review #264):** nicht im Processing-Panel, sondern Schnellrechnung in der Ansicht: Dropdown „Index“ (none + Presets), sofort über die Kachel mit Operator, ohne Job; Look aus dem Preset; zu weit herausgezoomt bzw. zu groß → Hinweis „Zoom in to compute …“ statt Rohband; gilt mit „Apply to all“ und „Add to layers“. Umgesetzt in PR #264.
   - **Erledigt (PR #264, 31.10.2026):** Dropdown „Index“ in der Ansicht, Hinweis bei zu kleinem Zoom; angehefteter Index-Layer mit gesperrtem Index; ⇩ am Index-Layer lädt denselben Zuschnitt wie ein Job (serverseitig ein gewöhnlicher, in der Oberfläche unsichtbarer Job; nur AOI-Zuschnitt).
   - **Stand 27.10.2026:** wartet auf die Entscheidung zu Punkt 43 (Index-Knopf fügt ein neues Band hinzu?).
   - **Plan:** `querschnitt/nm4-14-index-knoepfe.md`
   - **Soll:** An einem Layer eines passenden Datensatzes (etwa „Crop & merge to AOI“ von Sentinel-2) gibt es Knöpfe für häufige Indizes, etwa NDVI, NDWI, NDSI, NBR, EVI. Ein Klick erzeugt einen ganz normalen Band-math-Schritt mit Vorschau; Start als Job wie gewohnt.
   - **Kein zweiter Weg:** Die Knöpfe füllen nur das Rezept. Vorschau, Job, Cache, Runner, Methodentext und `recipe.json` bleiben dieselben.
   - **Je Datensatz, nicht im Code:** Die Bandnamen unterscheiden sich je Quelle (COG gegen Zarr; der EOPF-Zarr-Datensatz entfällt mit NM4-15b, die Presets bleiben je Datensatz). Die Presets stehen deshalb als Daten in der Registry je Datensatz (Name, Ausdruck, Wertebereich, Colormap-Vorgabe, Quelle der Formel); nur Datensätze mit passenden Bändern zeigen sie. Kein datensatzspezifischer Code.
   - **Quellen:** Formeln mit Beleg, etwa Awesome Spectral Indices (Montero et al., 2023, *Scientific Data*) oder Index DataBase; bei Indizes mit Konstanten (EVI) die Werte mit Quelle.
   - **Zu klären im Plan:** Welche Indizes zuerst; ob die Knöpfe am Layer, im Panel oder an beiden Stellen sitzen (Abstimmung mit UI-01); ob ein Preset die Bänder automatisch wählt (Punkt 7) und den Ergebnisnamen setzt (Punkt 10, etwa `NDVI`); Verhalten bei Mosaik (Punkt 4) und mit `mask` davor („NDVI cloud-free“ als Preset-Kette?).
   - **Aufgabe:** Stufe B (Registry-Feld, Panel), Backend und Frontend.
15. **Nur ein Sentinel-2-L2A-Datensatz sichtbar** (Otto, 22.10.2026).
   - **Plan:** `querschnitt/nm4-15-ein-sentinel-2-datensatz.md` (Vorlage, `adr/0017`); Umsetzung `querschnitt/nm4-15b-eopf-datensatz-entfernen.md`
   - **Entschieden:** `adr/0017` angenommen, PR #189 (25.10.2026), Fragen 1–6 je Option 1.
   - **Erledigt:** NM4-15b, 25.10.2026, Draft-PR [#195](https://github.com/oscipal/earthX/pull/195); `sentinel-2-l2a-zarr3` verließ Registry, Katalog und Oberfläche, die ID antwortet mit `410`.
   - **Wiedervorlage (Otto, 25.10.2026):** Anfang 2027 oder früher, sobald EOPF operative Zarr-Produkte meldet (FAQ des Dienstes: „late 2026 or early 2027“). Dann eine operative, token-freie Zarr-Quelle prüfen; bis dahin ist die Formatachse (Prinzip 3, Checkliste Punkt 5) nur synthetisch belegt (`projektuebersicht.md` §5).
   - **Wunsch:** Die Plattform bietet nicht mehrere Datensätze an, die dasselbe zeigen. Heute gibt es `sentinel-2-c1-l2a` (Earth Search, COG) und `sentinel-2-l2a-zarr3` (EOPF, Zarr). Otto will den Zarr-Datensatz loswerden.
   - **Warum zuerst eine Vorlage (Stufe C):** Der Zarr-Datensatz trägt Belege und Entscheidungen: zweites Format (`adr/0007`), Zarr-Vergleich T1 ↔ T2 (`adr/0014` §15d, Kriterium 1 der M4-Abnahme), Tests und Fixtures, Prüfanleitungen, `SCL_20m:scl` in der Maske (M4-18c).
   - **Optionen für die Vorlage:**
     1. EOPF-Datensatz aus Katalog und Registry entfernen; der Zarr-Reader bleibt als generische Fähigkeit mit synthetischen Tests für künftige Zarr-Quellen (`ADDING_ESA_DATASETS.md`).
     2. Ein sichtbarer Datensatz „Sentinel-2 L2A“ mit zwei Quellen dahinter (eine primär, eine als Rückfall, `adr/0005` föderierte Suche); der Nutzer sieht nur einen Eintrag.
     3. Earth Search entfernen und EOPF behalten.
   - **Vorher recherchieren, mit Quellen:** Betriebsstatus des EOPF-Zarr-Dienstes (Muster oder operativ), Zeitplan von Earth Search v2 (Punkt „Earth Search v2“ unten), Abdeckung und Aktualität beider Quellen, Unterschiede bei Skalierung (Zarr-Item ohne `raster:scale`), Bandnamen und Prüfsummen (`adr/0014` §3.1, Cache-Fähigkeit).
   - **Folgen in jedem Fall:** Abnahmebelege aus M4 bleiben gültig (sie belegen den Stand von M4); Registry, Fixtures, Tests, Prüfanleitungen und Doku nachziehen; bestehende Permalinks und `recipe.json` mit dem alten Datensatz: abweisen mit Grund oder umleiten (im Plan klären).
   - **Aufgabe:** Stufe C (Entscheidungsvorlage), danach Umsetzung.
16. **Einheiten für die übrigen Sentinel-2-Assets** (aus M4-19b, 23.10.2026).
   - **Plan:** `querschnitt/nm4-16-einheiten-uebrige-assets.md`
   - **Erledigt:** NM4-16, PR #199 (26.10.2026): `aot` "1", `wvp` "cm", `cloud` und `snow` "%", `preview` bewusst ohne Einheit; Quellen: Sen2Cor-L2A-IODD Tab. 6, 7, 16, 20.
   - **Heute:** `aot`, `wvp`, `cloud`, `snow` und `preview` haben in der Registry keine Einheit (`earthx:band_units`), weil die Session keine Quelle dafür gelesen hat.
   - **Aufgabe (Stufe A):** Einheiten mit Quelle nachtragen (Produktspezifikation Sentinel-2 L2A bzw. Item-Metadaten); wo keine Einheit sinnvoll ist (etwa `preview`), das bewusst vermerken. Hinweis: Eine Korrektur der Einheit ändert den Hash (`adr/0014` §15n), also einmal kein Cache-Treffer.
17. **„Clear all“ wird „Clear search results“** (Otto, 24.10.2026).
   - **Plan:** `querschnitt/nm4-17-clear-search-results.md`
   - **In UI-01g aufgenommen (Otto, 26.10.2026, zweite Fassung):** Statt „Clear all“ gibt es den Umschalter „Show/Hide results“; zusätzlich unter „Load more“ ein Knopf mit rotem ✕ „Clear search results“ (löscht nur die Liste, Einstellungen bleiben, Control-Menü öffnet sich). Erledigt mit UI-01g (#209).
   - **Soll:** Der Knopf in den Suchergebnissen heißt „Clear search results“ und löscht nur die Ergebnisliste. Danach öffnet sich wieder das Control-Panel.
   - **Bleibt bestehen:** alle Sucheinstellungen, also AOI, Zeitraum, Datensatzwahl, Filter (etwa Wolkenbedeckung). Ein neuer Klick auf „Search“ sucht mit denselben Einstellungen.
   - **Im Plan zu klären:** was mit angehefteten Layern, offener Ansicht (Mosaik aus M4-17) und Jobs passiert (Vorschlag: angeheftete Layer und Jobs bleiben, die offene Ansicht schließt); wo man AOI und Einstellungen künftig zurücksetzt (eigener Knopf im Control-Panel, falls es keinen gibt); Abstimmung mit UI-01 (linke Leiste, Control-Menü).
   - **Aufgabe:** Stufe A, nur Frontend; Test, dass nach dem Löschen alle Einstellungen erhalten sind.
18. **Abspielen in der Timeline ohne Lücken** (Otto, 24.10.2026).
   - **Erledigt** mit NM4-55, PR #242.
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-55 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-18-timeline-ohne-luecken.md`
   - **Soll:** Bei „Play“ wechselt die Karte erst zum nächsten Zeitschritt, wenn dessen Kacheln für den sichtbaren Ausschnitt geladen sind. Zwischen zwei Bildern ist nie die Basemap zu sehen.
   - **Beschriftung:** Während des Abspielens steht nur das Datum der Gruppe (des Überflugs), kein Szenenname.
   - **Im Plan zu klären:**
     - Vorladen des nächsten Schritts im Hintergrund (unsichtbarer Layer oder Kachel-Cache der Kartenbibliothek), Speicher- und Anfrage-Grenzen, Wirkung auf den `tiler` (Mosaik-Kacheln aus M4-17).
     - Mindestdauer je Bild und was bei langsamem Laden passiert (das aktuelle Bild bleibt stehen; Hinweis „Loading…“).
     - Verhalten bei einem Schritt, der nicht lädt (Zeitlimit, überspringen mit Hinweis).
     - Verhalten beim Zoomen oder Verschieben während des Abspielens.
   - **Aufgabe:** Stufe A, nur Frontend; Test, dass der Wechsel erst nach dem Laden erfolgt (mit verzögerten Kacheln).
19. **Auto stretch der Vorschau über die AOI** (Otto, 24.10.2026).
   - **Erledigt:** NM4-19b, PR #230 (30.10.2026): Vorschau misst bei „AOI only“ über die Route aus #218 (POST, AOI nur im Body), Rückfall auf die erste Szene mit Konsolenzeile nur mit Statuscode; Index-Regel nach Perzentilen in Vorschau und Ergebnis (nur Frontend, keine neue Version). Von Otto im Browser geprüft.
   - **Backend erledigt:** PR #218 (28.10.2026): `POST /collections/{dataset}/statistics` im `tiler`, Body = Auftrag, Zählung mit dem Code des Jobs, exakt bis 2048² Pixel, darüber `exact: false`; Cache 7 Tage. Frontend und Index-Regel nach Perzentilen: NM4-19b (§15 des Plans), nach dem Merge in neuer Session.
   - **Plan:** `querschnitt/nm4-19-auto-stretch-ueber-aoi.md`
   - **Heute (M4-19c):** Die Messung für die Farbskala der Vorschau gilt für die erste Szene der Karte, auch bei „AOI only“ für die ganze Szene. Das Job-Ergebnis nimmt dagegen die Statistik über die AOI-Maske (M4-32). Vorschau und Ergebnis können sich deshalb unterscheiden.
   - **Soll:** Bei „AOI only“ misst auch die Vorschau über die AOI, damit Vorschau und Ergebnis dieselbe Farbskala zeigen.
   - **Harte Grenze:** Keine AOI in URLs oder Logs. Die AOI geht nur im Body an den `tiler` (etwa `POST /statistics` wie bei rio-tiler, mit der Geometrie als GeoJSON), nie als Query; Caching dann über einen Hash im Body, der nicht geloggt wird.
   - **Im Plan zu klären:** Schnittstelle (POST-Route, Größen- und Punktgrenze der Geometrie wie bei der Annahme), Cache-Schlüssel ohne AOI im Klartext, Messung über mehrere Szenen bzw. Mosaik eines Überflugs, gleiche Methode wie im Job (festes Histogramm, M4-32a) damit die Werte übereinstimmen, Kosten.
   - **Aufgabe:** Stufe B (neue Route im `tiler`, Datenschutz), Backend und Frontend.
20. **Processing-Panel klarer gegliedert** (Otto, 24.10.2026).
   - **Aufgegangen in UI-03 Teil 2 (Otto, 01.11.2026):** nicht einzeln starten; siehe Punkt 72.
   - **Stand 27.10.2026:** wartet auf die Entscheidung zu Punkt 43 (Ausgabe am Ende des Panels).
   - **Plan:** `querschnitt/nm4-20-panel-gliederung.md`
   - **Soll:** Die Bereiche „Bands“, „Processing steps“, „Output“ und „Preview“ sind deutlich voneinander abgesetzt (etwa eigene Karten oder Abschnitte mit Überschrift, Abstand, Trennlinie, ggf. einklappbar).
   - **Im Plan zu klären:** Gestaltung in Hell- und Dunkelmodus, Reihenfolge, schmale Bildschirme; Abstimmung mit UI-01 (größeres Fenster, linke Leiste) und mit den Punkten 7, 10 und 14 (Bandauswahl, Band-Chips der Schritte, Index-Knöpfe).
   - **Aufgabe:** Stufe A, nur Frontend; Prüfung im echten Browser (Playwright), nicht nur jsdom.
21. **Einheitliches Zahlenformat in der ganzen Web-App** (Otto, 24.10.2026).
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-56 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-21-zahlenformat.md`
   - **Soll:** Angezeigte Zahlen haben höchstens drei Nachkommastellen. Sehr kleine (und sehr große) Beträge erscheinen wissenschaftlich, etwa 0.000000052 → `5.2e-8`.
   - **Eine Stelle:** eine gemeinsame Formatierfunktion im Frontend für alle Anzeigen (Min/Max der Vorschau und des Ergebnisses, Statistik, Pixelwerte, Schätzung, Auflösung usw.), keine verstreuten `toFixed`.
   - **Im Plan zu klären:**
     - Schwellen für die wissenschaftliche Form (Vorschlag: Betrag < 0.001 außer 0, und ≥ 1e6) und Anzahl gültiger Stellen dort (Vorschlag: bis zu drei, ohne nachgestellte Nullen).
     - Eingabefelder: Was angezeigt wird, ist auch der angewandte Wert (keine versteckte Genauigkeit), oder intern bleibt der volle Wert. Vorschlag: Vorgaben aus der Statistik werden gerundet übernommen; was der Nutzer tippt, gilt genau so.
     - Ausnahmen: Koordinaten, IDs, Daten, Zählungen, Dateigrößen und Werte in `recipe.json`/API bleiben unberührt (nur die Anzeige ändert sich).
   - **Aufgabe:** Stufe A, nur Frontend; Tests für die Grenzfälle (0, negative Werte, 0.001, 0.0009, 1e6, NaN).
22. **Weniger Text in der Oberfläche** (Otto, 24.10.2026).
   - **Otto, 31.10.2026:** Erklärungen hinter kleinen (i)-Symbolen, lesbar beim Hovern; keine Funktionen entfernen (siehe 30). Im Plan ergänzt.
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-56 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-22-weniger-text.md`
   - **Grundsatz:** Die Oberfläche zeigt so wenig Text wie möglich. Erklärungen, Hinweise und Gründe stehen im Tooltip (Hover und Tastaturfokus, für Screenreader erreichbar), nicht als Absatz unter Knöpfen oder Feldern – wie bei „Share processing“ (M4-19e).
   - **Sichtbar bleiben nur:** Beschriftungen, Werte, Fehlermeldungen, die eine Handlung verlangen, und Pflichtangaben (Attribution, Lizenz, Datenschutzhinweis).
   - **Umfang:** Durchgang durch Panel, Suchergebnisse, Layer-Manager, Control-Panel; Liste der gekürzten bzw. verschobenen Texte im PR.
   - **Aufgabe:** Stufe A, nur Frontend, zusammen mit Punkt 20 oder in UI-01; gilt ab sofort als Regel für jede neue Oberfläche.
23. **Backend-Tests schneller** (Otto, 24.10.2026).
   - **Plan:** `querschnitt/nm4-23-backend-tests-schneller.md`
   - **Erledigt:** NM4-23, PR #207 (27.10.2026): `pytest-xdist` (Dev), `-n auto --dist worksteal`, Datenbank je Worker; Session 989–1009 s → 280–284 s (3× grün), seriell 850 s; CI-Schritt pytest 4:10 min. 9 wackelige Tests stabilisiert (u. a. Shutdown-Test in `jobs/test_worker.py`), Live-Smokes bleiben seriell; Nachtrag `adr/0002` §6. Offen als möglicher kleiner Punkt: Wartezeit bis 1 s je Test beim Worker-Stopp (`WorkerConfig.listen_seconds`, Produktcode).
   - **Befund (CI-Lauf auf `main`, 24.10.2026):** Job „Backend — lint and tests“ 14,2 min, davon `pytest` 13,2 min; Installation 0,5 min, Ruff und Migration je unter 0,1 min. Frontend 0,7 min, Modulgrenzen 0,7 min, compose-topology 1,9 min.
   - **Schritt 1 – messen:** `pytest --durations=30` (lokal in der Session und einmal in der CI-Ausgabe), Tabelle der langsamsten Tests im PR. Erwartete Kandidaten: Speichertests bei 4096² (`VmHWM`), Vergleiche in `spawn`-Prozessen (Runner, Worker, Import), Tests gegen Postgres. Abhilfe ohne Verlust an Aussage: kleinere synthetische Raster, wo die Größe nicht der Prüfgegenstand ist; teure Fixtures mit Geltungsbereich `module`/`session`; doppelte Prüfungen zusammenlegen. Speicher- und Bitgleich-Tests bleiben in voller Größe.
   - **Schritt 2 – parallel (nur nach Ottos Freigabe):** `pytest-xdist` (neue Abhängigkeit). Vorher mit Quellen klären: Verträglichkeit mit `spawn`-Kindprozessen und Speichermessungen (`VmHWM` je Prozess), eigene Datenbank je xdist-Worker für Postgres-Tests, Zahl der Kerne der GitHub-Runner für öffentliche Repos. Einstellung über die pytest-Konfiguration, nicht über `.github/`.
   - **Grenze:** keine Tests streichen oder überspringen, um Zeit zu sparen; `.github/` bleibt unverändert.
   - **Aufgabe:** Stufe B (Schritt 2 ist eine Abhängigkeit und rechenrelevant), nur Tests und Testkonfiguration.
24. **Stapelung im Rückfall „Szene für Szene“ wie das Mosaik** (aus NM4-02, 25.10.2026).
   - **Erledigt** mit NM4-54, PR #272 (Route `scene-order`).
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-54 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-24-rueckfall-stapelung.md`
   - **Befund:** Seit NM4-02 nutzen Zuschnitt, Export, Mosaik-Job und Mosaik-Kachel dieselbe Reihenfolge (`mosaic_order`, Kachel liefert `earthx:order`). Fällt die Ansicht auf Einzelszenen zurück (Überflug über 64 Szenen, abgelehnte Mosaik-Kachel), stapelt das Frontend weiter nach Auswahl. In Überlappungen kann dann eine andere Szene oben liegen.
   - **Soll:** Auch der Rückfall stapelt nach derselben Reihenfolge, ohne die Sortierregel im Frontend nachzubauen (etwa Reihenfolge vom Server holen).
   - **Bekannte Grenze, nicht Teil davon:** Bei Überflügen mit gemischten CRS ordnet der Job nur die Szenen, die die AOI berühren, die Kachel die ganze Liste (die Kachel kennt keine AOI). Steht als Grenze in `adr/0014` §15p.
   - **Aufgabe:** Stufe A, Frontend (ggf. kleine Route im Backend), nach UI-01.
25. **Quicklook nach „Crop & merge to AOI“ sofort zuschneiden** (Otto, 25.10.2026).
   - **Erledigt** mit NM4-54, PR #272.
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-54 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-25-quicklook-nach-zuschnitt.md`
   - **Heute:** Nach „Crop & merge to AOI“ bleibt der Quicklook der ganzen Szene noch eine Weile sichtbar, auch außerhalb der AOI.
   - **Soll:** Außerhalb der AOI verschwindet der Quicklook sofort. Innerhalb der AOI bleibt er stehen, bis die Kacheln des Zuschnitts geladen sind, dann wird er ersetzt – ohne Aufblitzen der Basemap (Vorgabe „Bild verschwindet nie“, UI-01a).
   - **Aufgabe:** Stufe A, nur Frontend (gemeinsame Layer-Logik), nach UI-01.
26. **Kacheln schneller: Durchsatz von `tiler` und `gateway`** (Otto, 25.10.2026; hohe Priorität). **Erledigt (#197, 26.10.2026).**
   - **Plan:** `querschnitt/nm4-26-kachel-leistung.md`
   - **Befund:** NDVI-Vorschau rund 40 s für 325 Anfragen; Kacheln 1,7–6,5 s mit steigenden Zeiten (Warteschlange), auch reine `visual`-Kacheln 2,6–4,2 s. Gleich schon vor UI-01a (`745ecb2`), also keine Regression daraus. Dazu: Suche dreifach geladen (je 1,9 MB), `statistics` mit `op` einmal `400`.
   - **Aufgabe:** Stufe B mit Messung und Recherche (Gleichzeitigkeit im `tiler`, GDAL-Einstellungen, Verbindungen über `gateway`), Backend und Frontend.
   - **Erledigt (26.10.2026, #197):** GDAL-Profil der Kacheln `SERIAL` + 256 MiB Cache, Zuschnitt unverändert, Item-Abrufe gebündelt. NDVI-Ansicht mit 13 Szenen 45,6 → 27,9 s, bei 100 Mbit/s 145,3 → 38,8 s, Kacheln byte-identisch. Suche: jede Seite einmal, mit Test. Probe auch vor einer einstufigen Statistik. Plan §19.
27. **Jobs löschen mit einem Tag Frist und „Restore“** (Otto, 26.10.2026; erweitert die Entscheidung „nicht löschbar“ vom 12.10.2026).
   - **Plan:** `querschnitt/nm4-27-job-loeschen-mit-frist.md`
   - **Soll:** Delete (Kürzel D) löscht das Ergebnis nach einem Tag (oder früher, wenn es vorher abläuft); innerhalb des Tages „Restore“; keine Rückfrage. Reiter „Active | Expired | Deleted | All“. Geteilte Ergebnisse verschwinden nur für den gelöschten Job.
   - **Aufgabe:** Stufe B, Backend und Frontend, nach UI-01c.
   - **Erledigt:** NM4-27, PR #214 (gemergt 28.10.2026): Migration 015 (`deleted_until`), `DELETE` mit einem Tag Frist (nie über den Ablauf), `POST …/restore`, `404` innerhalb der Frist, Cache und Aufräumer; Reiter „Deleted“, Kürzel `D`, Restore im Menü und als ↺, gesperrter Layer mit Tooltip; Fix „gone“ nach `404`. `adr/0013` §10c, `adr/0015` §14g, `adr/0014` §9.

28. **Suchergebnisse links angedockt** (Otto, 26.10.2026).
   - **Plan:** `vp3/ui-01g-suchergebnisse-angedockt.md` (Teil von UI-01, nach UI-01f).
   - **Erledigt:** UI-01g, PR #209 (26.10.2026), mit den Ergänzungen unter „In UI-01 aufgenommen“.
29. **512er-Kacheln im Frontend** (Otto, 26.10.2026, aus NM4-26 Frage 3).
   - **Plan:** `querschnitt/nm4-29-kacheln-512.md`
   - **Befund (NM4-26 §8.2, §10 S3):** Mit `tileSize: 512` braucht dieselbe Fläche ein Drittel der Anfragen (325 → 117). Die Ansicht wird gemessen 18 % schneller (28,3 → 23,0 s), bei gleichen Bytes von der Quelle.
   - **Berührt:** Zuordnung Kartenzoom → Kachelstufe (`TILE_LEVEL_AHEAD`, `previewMaxZoom`, `zoomHint`), die freigegebenen Stufen je Datensatz (`earthx:viewer`, `adr/0007` §12.10) und die Grenzen der Mosaik-Kachel (M4-17 §5).
   - **Aufgabe:** Stufe B, Frontend und `tiler`; nach NM4-26.
   - **Backend erledigt:** NM4-29, PR #227 (Plan dort freigegeben). Frontend: NM4-29b (gestartet 01.11.2026).
   - **Frontend:** NM4-29b, PR #270 (01.11.2026): 512 px nur für Mosaik und Mosaik-Vorschau, Größe aus der Kachel-URL; Mosaik ab Kartenzoom 7,5. Messung (12 Szenen, Zoom 11,5): Anfragen 77 → 24; letzte Kachel unbegrenzt −52/−55 %, bei 100 Mbit/s −9/−6 %, **erste Kachel bei 100 Mbit/s 6 → 13 s**. Otto-Test abends (01.11.2026, eigene Leitung, kalt): 512er gefällt besser. **Erledigt**, PR #270 gemergt.
   - **Für M5 vormerken:** Gröbere Daten (z. B. 300 m, Wetterraster 1 km) bekommen mit 512 px und Mosaik ab Stufe 8 eher keine Mosaik-Vorschau mehr (Szene für Szene). Beim Onboarding grober Raster prüfen (`earthx:viewer`, `MIN_MOSAIC_ZOOM` je Datensatz?).
30. **Nicht Mögliches ausblenden statt ausgrauen** (Otto, 26.10.2026).
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-56 umgesetzt; nicht einzeln starten.
   - **Entfällt (Otto, 31.10.2026):** „bin eigentlich grade happy mit den sachen wie sie sind“ – kein Durchgang über die ältere Oberfläche; aus NM4-56 gestrichen. Die Regel unten gilt weiter für Neues.
   - **Plan:** `querschnitt/nm4-30-nicht-moegliches-ausblenden.md`
   - **Regel:** Was für Datensatz oder Layer grundsätzlich nicht geht, erscheint nicht; was nur im Moment nicht geht, bleibt gesperrt mit Grund im Tooltip. Gilt ab sofort für alles Neue.
31. **Toter Zweig „Einmal-Produkt mit Extent-Antwort“ in der Coverage-Route** (aus NM4-15b, Otto, 26.10.2026).
   - **Befund:** Mit dem Ausscheiden von `CoverageProvider.SAMPLE` ist der Zweig `single_coverage_product` ohne Flächenweg in `api/coverage_route.py` (`extent_result`) nicht mehr erreichbar: `_check_coverage` verbietet `single_coverage_product` mit Aggregation, `local-sql` nimmt den Flächenweg. Ebenso wirkungslos ist `and not config.capabilities.single_coverage_product` in `check_adapter_specs` (`adapters/spec.py`) samt `_required` in `tests/earthx/adapters/test_spec.py`.
   - **Berührt:** `adr/0004` (Einmal-Produkte: Ausdehnung allein).
   - **Aufgabe (Stufe A, eigener PR):** prüfen, ob der Zweig für eine künftige Quelle ohne Aggregation gebraucht wird; sonst mit seinen Tests entfernen.
   - **Erledigt:** NM4-31, PR #203 (26.10.2026): `extent_result`, Zweig in `coverage_route.py` und die Klausel in `check_adapter_specs` entfernt; Feld `extent` der Antwort bleibt; Nachtrag `adr/0004`.
32. **Paket „Datensatzabhängige Suche und Prozessierung“ (DS)** (Otto, 26.10.2026). DS-02, DS-03, DS-06 nach VP3 und vor M5; DS-04 und DS-05 (Sentinel-1) erst mit oder nach M5.
   - **DS-03a1 erledigt** (PR #235, 30.10.2026): Grundlagen der Wolkenmessung in der AOI (SCL, Klassen 8/9/10, Stufe mit ≥ 10 000 Pixeln), `adr/0021` „§6 Nachtrag DS-03“. Offen: DS-03a2 (Filter „Within AOI“ in der Suche, nur mit AOI und Zeitraum), DS-03b (Oberfläche).
   - **DS-03b erledigt** (PR #265, gemergt 31.10.2026, Review Otto): Schalter „Filter within AOI only“ ganz oben in „Advanced search“, gilt für alle flächenabhängigen Filter (Cloud cover aus SCL 8/9/10, No data neu als 100 − data_percent derselben Lesung); keine Sortierung nach Wolken, keine Anzeige „☁ n %“; schrittweise Suche mit „n found / m checked“, „Stop“/„Load more“.
   - **DS-06 Backend erledigt** (PR #254, 31.10.2026): Operator `mask_values` (lt, gt, between, eq; blendet aus, wo die Bedingung zutrifft), Flag `value_masking`, noch nicht gelistet. Frontend: DS-06b (Plan §15), Knöpfe „＋ Mask by class“ und „＋ Mask by value“.
   - **DS-06b erledigt** (PR #268, 31.10.2026): Knöpfe aus der Auflistung (`mask` heißt „Mask by class“, `mask_values` gelistet; DEM nur „Mask by value“), Felder „Band“ (ohne Klassenschichten und Hilfs-Assets) und „Hide where“ (below, above, between, equal to), Zahlenliste als Feldtyp in `schemaForm.ts`, Komma wird gemeldet („Use . for decimals“).
   - **DS-03a2 erledigt** (PR #240, 30.10.2026): Filter „Within AOI“ in der Suche, nur mit AOI und Zeitraum, höchstens 500 geprüfte Szenen; Live-Test im Job `earth-search` (Ausnahme `.github/`, Otto).
   - **DS-02c erledigt** (PR #239, 30.10.2026; mit Popup über „Search“ und allen filterbaren Feldern von Earth Search): „Advanced search“ im Control-Menü, Filter je Datensatz aus `earthx:search_filters`, Umschalter wie „Showing dataset“, Filter nicht im Permalink und nicht gemerkt.
   - **Otto, 30.10.2026:** „Advanced search“ wird ein eigener Knopf über „Search“, der ein Popup öffnet (Umbau in #239). Filter: alles, wonach Earth Search filtern kann, je Feld an der Quelle belegt und im Live-Test – ebenfalls in #239 (keine eigene Aufgabe, Otto).
   - **DS-02a erledigt** (PR #217, gemergt 28.10.2026): Filter je Datensatz in der Registry (`earthx:search_filters`; S2: Cloud cover, No data, Satellite), `query_by_collection`, `adr/0021`; Live-Abgleich `tests_live/test_search_filters_live.py`, eingetragen im Job `earth-search` von `live-smoke.yml` (ausdrückliche Ausnahme für `.github/`, Otto 28.10.2026). Orbit-Richtung und relative Umlaufbahn tragen S2-Items nicht, kommen mit DS-04 für S1. Offen: DS-02b (Coverage), DS-02c (Oberfläche, Umschalter je Datensatz).
   - **DS-02b erledigt** (PR #226, 28.10.2026): `GET /coverage/{id}` nimmt `query` wie die Suche, `max_cloud_cover` entfällt; Prüfung gegen die Registry, Fehler der Quelle nur als Status.
   - **DS-01 erledigt:** `adr/0018` Fassung 2 (PR #200): keine regionale Quelle; Earth Search `sentinel-1-grd` als Level-1-Datensatz mit TPS-Georeferenz überall und Hinweisen „Approximate geolocation“/„Uncalibrated (DN)“; Planetary Computer RTC nur nach positiver Messung durch Otto (anonymes Token zulässig unter Bedingungen, Originale per Klick); eigene Geländekorrektur als eigenes ADR nach DS-04.
   - **Pläne:** `ds/ds-00-paket.md` (Übersicht) und `ds/ds-01` bis `ds/ds-06`: Sentinel-1-Quelle (C), „Advanced search“ (B), Wolken in der AOI (B), S1 anbinden (A), SAR-Operatoren (B), Maske nach Werten (B).

33. **Originale mit einem Klick herunterladen** (Otto, 26.10.2026: „einfach einen Download-Button drücken ohne extra Steps“).
   - **Erledigt:** NM4-33, PR #233 (31.10.2026): „⇩ Download full scene(s)“ lädt je Szene ein ZIP, im Browser per Service Worker gestreamt (client-zip 2.5.1, STORE), Assets aus der Registry, `ATTRIBUTION.txt`, `item.json`; ohne CORS (DEM) Einzeldateien; Chrome fragt einmal je Website nach „mehrere Dateien“.
   - **Otto, 01.11.2026:** keine Größenangabe im Tooltip des Download-Knopfs.
   - **Freigegeben (Otto, 29.10.2026, PR #233):** A2 – ein Klick lädt `ATTRIBUTION.txt` und die Originale nacheinander direkt von der Quelle (mit CORS per `fetch` unter `<Szene>_<Asset>.tif`, ohne CORS als normaler Browser-Download), kein Byte über das Backend; Grenze 500 MB je Datei (Wiedervorlage DS-04 wegen S1 um 1 GB). Offen: ob der Browser einmalig nach „mehrere Dateien“ fragt (Prüfung bei Otto).
   - **Plan:** `querschnitt/nm4-33-originale-ein-klick.md`
   - **Benennung (UI-01g, Otto 26.10.2026):** Der Knopf heißt „Download full scene“ bzw. bei mehreren Szenen „Download full scenes“ (Originale, nicht gemergt).
   - **Entscheidet mit:** den offenen Punkt „Originale als ZIP über die Plattform“ (unten). Wege: direkte Downloads nacheinander, ZIP über die Plattform, ZIP im Browser (CORS je Quelle).
   - **Aufgabe:** Stufe B mit Recherche und Messung, nach UI-01.

34. **Job neu starten („Retry“) und Umbenennen im Processing-Fenster** (Otto, 26.10.2026).
   - **Erledigt:** NM4-34, PR #225 (28.10.2026): ↻ bei gescheiterten, abgebrochenen, abgelaufenen und „No longer available“-Jobs (mit Auftragskopie), auch `disk_space` und `source_429`; nicht bei `source_4xx`/`runtime_exceeded` („Open in panel“). Neuer Job an derselben Stelle, alter als „Superseded“ archiviert; „Retry failed parts“; Umbenennen per Klick auf den Titel.
   - **Plan:** `querschnitt/nm4-34-job-neu-starten.md`
   - **Soll:** Ein kleines Symbol (↻, kein Tastenkürzel) startet einen gescheiterten, abgebrochenen oder abgelaufenen Job mit demselben Auftrag neu; bei einem Batch nur die gescheiterten Teile. Der neue Job ersetzt den alten in der Zeile, der alte wird archiviert. Wo es nicht geht (keine Auftragskopie, Datensatz ausgeschieden), erscheint das Symbol nicht. Dazu: Titel direkt in den Details im Processing-Fenster umbenennen.
   - **Aufgabe:** Stufe A, nur Frontend, nach UI-01f, nicht gleichzeitig mit NM4-27.

35. **Relief (Schummerung) als Overlay und optional als Basemap** (Otto, 27.10.2026; Vorschlag aus UI-02).
   - **Plan:** `querschnitt/nm4-35-relief.md`
   - **Soll:** Schalter „Relief“ bei den Overlays des Basemap-Menüs, über jeder Basemap; optional Basemap „Relief“. Erste Option: MapLibre zeichnet `hillshade` im Browser aus freien Höhenkacheln (etwa AWS Terrain Tiles), ohne Backend und Pyramide; Alternative: eigenes Copernicus DEM.
   - **Aufgabe:** Stufe B mit Recherche, nach UI-02a.
   - **Erledigt (PR #222, 28.10.2026):** Option A (MapLibre `hillshade`, AWS Terrain Tiles, bis Zoom 12), Basemap „Relief“ allein, nur die Basemap im Permalink. Attribution: Kurzform „Terrain: USGS, NOAA, EU-DEM (Copernicus) and others“ als Link auf die Joerd-Liste; Rest-Risiko bei CC BY 3.0 AT/NZ, OGL Canada, EU-DEM, INEGI von Otto in Kauf genommen, **vor dem öffentlichen Betrieb (M6) rechtlich prüfen**.
43. **Ausgabe-Bänder statt Bandauswahl, Band-Math-Ergebnisse als eigene Bänder, keine Bandgrenze** (Otto, 27.10.2026).
   - **Plan:** `querschnitt/nm4-43-ausgabe-baender.md`
   - **Soll (Otto):** keine Obergrenze für die Zahl der Bänder; ein `band_math`-Ergebnis wird ein eigenes Band; oben keine Auswahl mehr, nur Info und Namenshilfe; am Ende des Panels alle Bänder des Datensatzes und alle neu gerechneten, per Klick in die Ausgabe. Standardmäßig ist nur das Band-Math-Ergebnis in der Ausgabe; mehrere `band_math`-Schritte hintereinander mit unterschiedlichen Bändern sind möglich.
   - **Aufgabe:** Stufe C, ADR-Entwurf `adr/0020` mit Messung und Recherche (Schutz ohne Bandgrenze, Ausgabedatei mit gemischten Typen, Vorschau, Hash, alte Rezepte). Nimmt NM4-10 in sich auf; NM4-11, NM4-14, NM4-20, DS-06 warten auf die Entscheidung.
   - **Entschieden (Otto, 28.10.2026, PR #219):** `adr/0020` angenommen, F1–F13 Option 1 außer F7 Option 2 (ohne `band_math` alle wählbaren Bänder angehakt). Aufgaben in §6 des Plans: NM4-43a (Schätzung nach feinstem Asset; erledigt #224, `adr/0014` §15v) und NM4-43b (`reproject` Version 4 je Band; erledigt #229, band-Interleave für Zwischendateien, Version 0.4.4, „§15 Nachtrag NM4-43b“) sofort und unabhängig; dann NM4-43c (Kern, zwei PRs; PR 1 erledigt #236, PR 2 erledigt #241; NM4-43d erledigt #245; NM4-43e PR 1 erledigt #250 – Panel mit Bandvorrat, Namen, Ausgabe am Ende; NM4-43e PR 2 erledigt #255: Dropdown „Show“ in der Vorschau, Dropdown „Band“ im Ergebnis-Layer, „Save“ je Band: keine Bandgrenze, Speicherschätzung 1,5 GB je Kindprozess, `units` je Schritt nach eigenen Bändern), NM4-43d (Kachel), NM4-43e (Frontend). Runner liest Rezept-Version 1 dauerhaft; `api` bis 30 Tage nach dem Deploy von NM4-43e. NM4-11, NM4-14, NM4-20, DS-06 nach NM4-43c.
44. **Schwachstellen der Frontend-Pakete prüfen (`npm audit`)** (Otto, 27.10.2026; 8 Meldungen bei `npm install`, dazu Node-Version für `jsdom`).
   - **Dazu (31.10.2026):** veraltete Browser-Skripte aus Punkt 70 in derselben Session aufräumen.
   - **Plan:** `querschnitt/nm4-44-npm-audit.md`
   - **Aufgabe:** Stufe A, nach UI-02a (#211). Gezielt aktualisieren, kein `npm audit fix --force`; Hauptversionssprung nur nach Ottos Freigabe.
45. **Einzelne Bänder in der Vollauflösungs-Ansicht per Dropdown** (Otto, 27.10.2026).
   - **Erledigt** mit NM4-54, PR #272 (ein Dropdown „Band“ mit RGB, Bändern, Presets).
   - **Otto, 31.10.2026:** Bei Sentinel-2 ist „RGB“ (Echtfarben aus red/green/blue) oberster Eintrag und Vorgabe in der Ansicht; ersetzt `visual`. Bei RGB keine Colormap. In Vorschau und Ergebnis-Layer (NM4-43e PR 2, #255) ist RGB die Vorgabe nur ohne Band-Math und nur, wenn red, green, blue in der Ausgabe sind; mit Band-Math bleibt das neueste Ergebnis die Vorgabe.
   - **Zusammengelegt (29.10.2026):** wird mit Paket NM4-54 umgesetzt; nicht einzeln starten.
   - **Plan:** `querschnitt/nm4-45-band-in-ansicht.md`
   - **Soll:** Dropdown „Band“ in der Ansicht, Vorgabe `visual`, dazu jedes Band aus der Registry; bei einem Band Colormap, vmin/vmax, „auto-scale“; Anheften behält das Band. Nur Einzelbänder.
   - **Aufgabe:** Stufe A, Frontend, nach NM4-53 (beide ändern die Leiste der Ansicht).

46. **Eigene Dateien hochladen** (Otto, 28.10.2026: „dass ich eigene dateien hochladen kann“).
   - **Stand heute:** Nur AOIs lassen sich hochladen (GeoJSON, KML, Shapefile als ZIP; M3-06a/b), nichts wird gespeichert. Eigene Rasterdaten gibt es nicht.
   - **Geplant:** `projektplan.md` M7 Paket 7h „eigene Daten per URL“, Voraussetzung M6 (Login, Quotas, Speicher je Nutzer).
   - **Offen (Otto):** welche Dateien (eigene GeoTIFF/COG zum Ansehen und Rechnen, Vektoren als Overlay, Ergebnisse anderer Tools); Upload der Datei oder Verweis per URL; privat oder teilbar; Aufbewahrung.
   - **Zu beachten:** Härtung der Dateiverarbeitung (projektuebersicht §4: Größenlimits, Timeouts, Treiber-Allowlist), Datenschutz, Lizenz der eigenen Daten, Speicherkosten. Erst als ADR (Stufe C), frühestens mit M6.
   - **Otto, 28.10.2026:** bleibt in M7. Zwei Stufen für den ADR: (1) lokale Datei bleibt auf dem Rechner und ist ein normaler Layer, gerendert im Browser (eigene Kachelquelle in MapLibre, etwa geotiff.js): Anzeige, Band, Colormap, vmin/vmax, Zuschnitt-Download, kleine Band-Math-Vorschau; keine Server-Jobs, kein Teilen per Permalink. (2) Upload oder URL für Jobs und Teilen (M6/M7). Ganz ohne Unterschied nur mit lokalem tiler im Runner (M7 Paket 7f). Recherche: Bibliotheken, Browser-Unterstützung (File System Access nur Chromium), Dateigrößen, COG gegen GeoTIFF ohne Übersichten.
   - **Otto, 28.10.2026:** Für Einzelnutzer ist Stufe 1 (lokal) gut. Zusätzlich gewünscht: Projekte, für die mehrere Nutzer freigeschaltet sind, mit geteilten Dateien. Gehört zu `projektplan.md` M7 Paket 7h (Arbeitsbereiche, Voraussetzung M6). Im ADR mitdenken: Dateien eines Projekts liegen im Objektspeicher des Projekts (Stufe 2); eine lokale Datei lässt sich mit einem Klick ins Projekt hochladen; Rollen (lesen/bearbeiten), Kontingent je Projekt, Lizenz beim Teilen abgeleiteter Daten, Löschen beim Austritt.
   - **Otto, 28.10.2026:** Ein Reiter „Projects“ speichert alles Nutzerspezifische (Arbeitsstand: AOI, Zeitraum, Datensätze, Filter, Kartenausschnitt, Layer, Auswahl, offene Rezepte). Ein Neuladen ohne Projekt bleibt wie heute (Auswahl weg); kein eigenes Wiederherstellen der Sitzung im Browser.
   - **Otto, 23.12.2026 (M5-47 H32 = 2), ändert den Punkt davor für Ebenen:** Ebenen sollen einen Reload überleben, für
     jeden Datensatz. Eigene Aufgabe M6-39 nach dem Merge von #608 (`docs/plans/m5/m5-47-kacheln-mit-key.md` §9a).
   - **Plan M6-39:** `m6/m6-39-ebenen-nach-reload.md` (J1–J16 = 1, Otto 23.12.2026, J5 mit Übernahme beim „Sign in“; §9a).
   - **Gebaut:** PR 1 [#615](https://github.com/oscipal/earthX/pull/615) (Ebenen in `earthx.layers` bzw. `earthx.layers.account`), PR 2 (Prüfungen beim Laden, Bindung an die Kennung des Kontos, AOI und letzte Suche, ⚠ für nicht gespeicherte Ebenen; Plan §11). Die Entscheidung vom 28.10.2026 gilt damit nur noch für Ansicht, Auswahl, Werkzeuge und Panels.
47. **Item-IDs in Logs** (aus NM4-19, #218, 28.10.2026). Abgelehnte Annahmen und der Item-Abruf loggen die Item-ID; die Regel verbietet AOI, Job-/Bündel-/Permalink-Kennungen, Hashes, `href` und signierte URLs, aber keine Item-IDs. Eine Item-ID verrät grob den Ort des Interesses (MGRS-Kachel, rund 110 km).
   - **Aufgabe:** Mit der Datenschutzprüfung von M6 entscheiden (alle Routen einheitlich: behalten, kürzen oder entfernen). Bis dahin unverändert.
48. **Datennähe: eine Hauptquelle, Rechnen und Rendern dort, wo die Daten liegen** (Otto, 28.10.2026).
   - **Plan:** `querschnitt/nm4-48-datennaehe.md` (Stufe C, ADR).
   - **Angenommen (Otto, 30.10.2026, PR #248):** `adr/0022` F1–F7 wie empfohlen – Rechnen in der EU (Raum Frankfurt), Quellen föderiert, `data_region` als Registry-Feld und Kriterium im M5-Plan, CDSE nur als Katalog, Sentinel-2 Wiedervorlage EOPF-Zarr (bis dahin Earth Search mit Cache), Planetary Computer nur S1-RTC; EU reicht (Rechtsfrage CH bis M6 offen). Messung Stufe 1 (Otto, 30.10.2026, ~22 Uhr, ohne VPN): Q1/Q2/Q3 ES-S2 Oregon 1226 ms / 305 ms / 1 MB/s; EU-Quellen (S1, DEM, S2-JP2, EOPF, PC) 135–188 ms / 39–49 ms / 8–12 MB/s; **S2-JP2 in Frankfurt anonym lesbar (206)**; Q4 EOPF 61, PC 97, CDSE 553, Earth Search 682 ms. P1 kalte Mosaik-Kachel 26,5/21,7/18,5 s (28.10.: 6,0 s), P2 warm 503 ms (28.10.: 160 ms), P3 Zuschnitt 10,7 s, P4 Job 12,5 s. A/B mit Stand von #215 (Otto, 30.10., schlechtes Netz): Kachel bei beiden ähnlich langsam (Netz), Job und evtl. Zuschnitt auf main langsamer – Punkt 62. Stufe 2 (Test-VMs) nur nach ausdrücklicher Freigabe.
   - **Messung tagsüber (Otto, 01.11.2026, Skript `nm4-48-messung.ps1`, ohne VPN):** Q1 kalt / Q2 warm / Q3 Durchsatz: ES-S2 us-west-2 1057 ms / 232 ms / 3,6 MB/s; ES-S1 eu-central-1 157/49/11,6; DEM eu-central-1 130/44/12; S2-JP2 eu-central-1 148/45/10; EOPF Wien 173/36/10,2; PC West Europe 148/40/7,8. Suche Q4: Earth Search 640 ms, EOPF 53, PC 97, CDSE 1108. Plattform lokal: Mosaik-Kachel kalt 6,7–7,3 s, warm 0,27 s, Zuschnitt 4,3 s, Job-Skript 8,2 s (Lauf 3,8 s). Bestätigt die Abend-Messung: Oregon ~7× mehr Latenz und ~3× weniger Durchsatz als EU; kalte Kachel vor allem Weg nach Oregon. EU-Kandidaten für S2: EOPF-Zarr (Wien), PC-COG (West Europe, anonymes Token), S2-JP2 (Frankfurt).
   - **Anlass:** Lokal gemessen (28.10.2026) braucht die erste Mosaik-Kachel kalt 6,0 s, fast alles ist Weg über das Netz. Sentinel-2 von Earth Search liegt in AWS `us-west-2` (Oregon); die Plattform soll in EU/CH laufen (projektuebersicht §4).
   - **Kandidaten:** (A) Earth Search mit Rechnern in AWS `us-west-2` (schnell, aber außerhalb der EU); (B) Copernicus Data Space Ecosystem mit CloudFerro bzw. Open Telekom Cloud (EU, alle Copernicus-Daten, S3-Zugang mit kostenlosem Konto); (C) Planetary Computer mit Azure West Europe (EU, viele Datensätze, Token anonym).
   - **Aufgabe:** Stufe C, ADR mit Recherche und Messung (Latenz und Durchsatz je Region, Kosten, Abdeckung der Datensätze, Lizenz, Ausfall, Bindung an einen Anbieter; Föderation bleibt). Vor der Wahl des Cloud-Anbieters in M6, am besten zu Beginn von M5 (Auswahl der Quellen). Messung braucht Ottos Rechner oder Test-VMs, aus Cloud-Sessions sind die Quellen nicht erreichbar (adr/0002).
49. **Unbekannte Query-Parameter abweisen** (aus DS-02b, #226, 28.10.2026). Heute ignorieren Routen unbekannte Parameter still; ein alter Client mit `max_cloud_cover` bekäme eine ungefilterte Coverage-Karte. Solange das eigene Frontend der einzige Client ist, bleibt es so (Otto). Mit der öffentlichen API (M6) einheitlich entscheiden: unbekannte Parameter mit `400` und Namen des Parameters (ohne Wert) abweisen.
50. **DEM: Layer-Manager und Ergebnisse wie bei Sentinel-2; Augen-Symbol** (Otto, 28.10.2026). Beim DEM wird ein Layer nicht immer ausgeblendet, Colormap und Skala werden nicht gespeichert, Show/Hide results verhält sich anders als bei S2. Der Sichtbarkeits-Schalter im Layer-Manager wird ein Auge. Die Vorschau eines DEM-Ergebnisses zeigt die ganze Kachel statt des Zuschnitts (ersetzt teilweise die Entscheidung vom 26.09.2026, M3-12).
   - **Erledigt:** NM4-50, PR #234 (30.10.2026): eigener DEM-Weg (`searchCrops`) ausgebaut, Vorschau ganze Kachel, Haken über Datensätze, Auge im Layer-Manager, „Apply“/„Save“, „auto-scale“ einheitlich, offener Datensatz liegt oben.
   - **Zusatz (Otto, 29.10.2026, an #234):** Layer-Manager mit „Apply“ (zeigt auf der Karte) und „Save“ (speichert für den Layer dauerhaft); ungespeicherte Änderungen verfallen beim Schließen der Einstellungen ohne Rückfrage.
   - **Plan:** `querschnitt/nm4-50-dem-layer-und-ergebnisse.md`
   - **Aufgabe:** Stufe A, Frontend, Vorrang vor neuen Funktionen. Ein Weg für alle Datensätze, keine Zweige je Datensatz.
51. **Hinweis „resampled to common grid“ nur, wenn Werte betroffen sind** (Otto, 28.10.2026). Kein Hinweis, wenn nur die Maskenschicht (`scl`, nächster Nachbar) auf das Raster gebracht wird; Hinweis bleibt, wenn Wertebänder umgerechnet werden (verschiedene Auflösungen oder CRS/UTM-Zonen). Grund nur im Tooltip.
   - **Erledigt** mit NM4-65 Teil 7, PR #266 (Warnung „Continue / Cancel“).
   - **Ersetzt (Otto, 31.10.2026):** statt Hinweis eine Warnung zum Bestätigen mit genauer Beschreibung, in NM4-65 Teil 7.
   - **Aufgabe:** mit NM4-43e (Panel-Umbau), Stufe A; vorher prüfen, ob die Annahme im Backend beide Fälle schon unterscheidet. Der NM4-43e-Session beim Start mitgeben.
52. **Tooltips liegen immer über allem und bleiben im Fenster** (Otto, 28.10.2026; Anlass: Tooltip am Rufzeichen wird von anderen Kästen verdeckt).
   - **Erledigt:** NM4-52, PR #238 (30.10.2026): Tooltips über eine Schicht in `App`, außerhalb jedes Panels, Platzierung mit Ausweichen, `Esc`.
   - **Plan:** `querschnitt/nm4-52-tooltips-ueber-allem.md`
   - **Aufgabe:** Stufe A, Frontend, klein.
53. **Ansicht nach „Crop & merge“ über mehrere Gruppen und Datensätze: Zeitschritte durchschalten** (Otto, 28.10.2026). Kleine Zeile `‹ Datum · S2A ›` in der Leiste der Ansicht, Dropdown für den Datensatz, „Add to layers“ nur der angezeigte Zeitschritt, neu „Add all to layers“. „Apply“ wirkt auf das angezeigte Bild, „Save“ für alle Bilder des Datensatzes in der Ansicht (nicht dauerhaft), §2.1 des Plans (Otto, 29.10.2026).
   - **Plan:** `querschnitt/nm4-53-ansicht-mehrere-zeitschritte.md`
   - **Aufgabe:** Stufe B, Frontend, nach NM4-50; danach NM4-45 (beide ändern die Leiste der Ansicht). Der Fehler „Haken verschwinden beim Wechsel der Gruppe/des Datensatzes“ geht an NM4-50.
   - **Erledigt (PR #257, 31.10.2026)** mit Ottos Review: „Save“ heißt „Apply to all“, immer da, gesperrt mit Grund bei nur einem Bild (auch DEM), gilt auch für RGB; Kopf der Ansicht ohne Datum (angeheftete Layer behalten es); kompakter Kopf mit kleinem Dropdown für den Datensatz und `‹ Datum ›` zwischen Titel und Auge, eigene Zeile entfällt.
54. **Paket Ansicht und Anheften** = NM4-12, NM4-25, NM4-24, NM4-45 in einer Session (Otto, 29.10.2026: kleine Sessions zusammenlegen). Plan: `querschnitt/nm4-54-paket-ansicht.md`. Nach NM4-53.
   - **Vermerk (aus NM4-14b, #264):** In der Ansicht gibt es seit #264 ein eigenes Dropdown „Index“ (Schnellrechnung ohne Job). Kommt mit NM4-45 das Band-Dropdown in die Ansicht, wandern die Presets dorthin unter eine Trennlinie; das eigene Dropdown entfällt.
   - **Dazu (Otto, 01.11.2026):** Teil 5 gleiche Einstellungsbox für Job-Layer, angeheftete Ansicht und Ansicht der Suche, Form unabhängig vom gewählten Band. Im Plan ergänzt. Der Fehler „Apply“ bei reiner Änderung der Farbskala im Processing-Panel geht an NM4-11b (#269).
   - **Erledigt (PR #272, 01.11.2026):** NM4-12 (Randfälle), NM4-25 (Quicklook sofort zugeschnitten), NM4-24 (neue Route `POST /collections/{dataset}/scene-order`, bis 500 Szenen), NM4-45 (ein Dropdown „Band“: RGB, Einzelbänder, Linie, Presets; Zarr-Datensätze ohne Bänder), Teil 5 (eine Box für alle Layer-Arten). Dazu nach Ottos Browsertest: „Add to layers“ heftet die ganze Ansicht an, nur die Darstellung wird übernommen, Dropdown am Layer frei (auch Index-Layer); am Layer heißt der Knopf „Save“, Änderungen ohne „Save“ werden beim Schließen verworfen; Bandwechsel ändert denselben Layer statt einen neuen anzulegen. Weitere Antworten Otto direkt an die Session (01.11.2026, umgesetzt): (1) am Layer wird ein anderes Band erst mit „Apply“ sichtbar; (2) in der Ansicht steht zwischen Titel und Datum ein Hinweis „Temporary“ im Stil des Zeichens „Preview“ im Processing-Panel; er verschwindet, wenn die Ansicht bzw. der Zeitschritt unverändert angeheftet ist, und erscheint bei jeder Änderung wieder; nach „Add all to layers“ zeigen unveränderte Zeitschritte ihn nicht (sofort, nicht erst nach Wechsel); (3) Colormap bei RGB zeigt „none“.
55. **Paket Suchergebnisse und Zeitleiste** = NM4-09, NM4-18. Plan: `querschnitt/nm4-55-paket-suchergebnisse.md`. Sofort möglich, nicht gleichzeitig mit DS-03b.
   - **Erledigt:** PR #242.
56. **Paket Oberfläche** = NM4-21, NM4-22 und schmale Fenster (Punkt 58); NM4-30 entfällt (31.10.2026). **Aufgegangen in UI-04 (Otto, 01.11.2026):** nicht einzeln starten; siehe Punkt 73. Plan: `querschnitt/nm4-56-paket-oberflaeche.md`. Als letzte Frontend-Aufgabe vor M5, allein.
   - Außerdem: NM4-06 wird mit NM4-05b zusammen umgesetzt (Vermerk im Plan von NM4-05b).
57. **Keine AOI in URLs, keine Dateiadressen in Logs** (erweitert 30.10.2026 um GDAL-Meldungen mit voller Adresse, Fund aus DS-03a2, #240) (Fund aus DS-02c, #239, 30.10.2026). `GET /coverage` trägt mit AOI deren Umriss als `bbox` in der URL (seit M3-19). Das verstößt gegen die feste Regel „keine AOI in URLs oder Logs“ (M4 Q8). Soll: Coverage mit AOI als `POST`, AOI im Body; ohne AOI (Kartenausschnitt) darf `GET` bleiben. Prüfen, ob Logs oder Cache-Schlüssel die bbox tragen.
   - **Erledigt:** NM4-57, PR #247 (30.10.2026): Coverage mit AOI als `POST` (AOI nur im Body, Box für `/aggregate` auf das Gitter gerundet, sofern verlustfrei), `GET` nur noch für den Kartenausschnitt; AOI-Upload sendet nur die Dateiendung; GDAL-/URL-Adressen in `api`, `tiler`, `worker` werden im Log zu `<address>`; Cache-Einträge mit AOI höchstens einen Tag. Von Otto geprüft (Browser, Logs, `ds-02-filters.ps1` 19/19).
   - **Plan:** `querschnitt/nm4-57-coverage-ohne-aoi-in-url.md`
   - **Aufgabe:** Stufe A, Backend und Frontend, Vorrang vor neuen Funktionen.
58. **Toolbar des Control-Menüs bei 320 px etwa 8 px zu breit** (Fund aus DS-02c, #239). Wird mit Paket NM4-56 erledigt.
   - **Dazu (Fund aus NM4-05b, #263):** Bei 360 px verdeckt die Ebenenliste die Statusleiste; Fehler aus dem Layer-Manager sind dort unsichtbar. Ebenfalls in NM4-56.
   - **Dazu (Fund aus DS-03b, #265):** Bei schmalem Fenster ragt die Statusmeldung nach jeder Suche über den Rand, sobald ein Panel offen ist. Ebenfalls in NM4-56.
59. **Suchergebnisse als Eintrag „Results“ im Layer-Manager** (Otto, 30.10.2026). Mit Reihenfolge und Auge statt „Show/Hide results“; die Ebenenlogik der Suchergebnisse stützt sich auf den Layer-Manager. Dazu Fehler: nach Hide/Show erscheinen angehakte Ergebnisse nicht immer wieder.
   - **Erledigt:** NM4-59, PR #249 (31.10.2026): eine Ebenenfolge aus Layer-Liste und Platz von „Results“ (sechs von sieben Markern entfernt), Zeile „Results“ mit Auge und ▲/▼, neue Suche legt „Results“ nach oben, neuer Layer direkt darunter, Ansicht unten in „Results“, Umrisse unter AOI über Overlays, Knopf in der Ergebnisliste ist dasselbe Auge.
   - **Plan:** `querschnitt/nm4-59-results-als-layer.md`
   - **Nachtrag (Otto, 01.11.2026, mit #272):** Zeile heißt „Search results“; ist sie ausgeblendet, ist auch der Block aus Auswahl- und Zeitleiste unsichtbar (Haken und Zeitschritt bleiben).
   - **Aufgabe:** Stufe B, Frontend; Code nach NM4-55 (#242), vor NM4-53 und NM4-54.
60. **Normalize je Batch mit gleichen Werten** (Wiedervorlage aus NM4-11, #244): Option „gleiche Werte für alle Aufträge“, damit normalisierte Zeitreihen vergleichbar sind.
61. **Annahme von Rezept-Version 1 befristen** (aus NM4-43e, #250, 30.10.2026): `intake.VERSION_1_ACCEPTED_UNTIL` beim ersten öffentlichen Deploy (M6) auf Deploy-Datum + 30 Tage setzen. Bis dahin nimmt `api` Version 1 an; der Runner liest Version 1 dauerhaft (adr/0020 F9).
62. **Leistungsvergleich alter Stand gegen main** (Otto, 30.10.2026; aus der Messung zu Punkt 48). Job-Skript auf main 12–16 s gegen 2,8 s auf dem Stand von #215, Zuschnitt 15,6 gegen 10,5 s; Kachel bei beiden gleich (Netz). Gegen die nachgebaute Quelle messen, Ursache suchen.
   - **Plan:** `querschnitt/nm4-62-leistungsvergleich.md`
   - **Aufgabe:** Stufe A, Backend, Opus.
   - **Erledigt (PR #253, 30.10.2026):** keine Regression; gegen die nachgebaute Quelle main/#215 = 0,98–1,03 (Kachel kalt/warm, Zuschnitt, Job). P4-Unterschied kommt aus NM4-27 (gelöschter Job ist kein Cache-Treffer mehr); Ottos 2,8 s waren ein Cache-Treffer. `try-job.ps1` zeigt künftig die Job-Laufzeit und Cache-Treffer. Vergleichsskript `scripts/tile-bench/compare.sh`.
63. **Annahme von `reproject` 0,2 s langsamer** (aus NM4-62, #253): Zielraster wird seit NM4-43 je Auftrag fünfmal statt zweimal berechnet (je ~16 ms). Später einmal berechnen und als Argument durchreichen (kein Zustand im Worker-Kern). Niedrige Priorität.
64. **„RGB“ in Vorschau und Ergebnis-Layer** (Otto, 31.10.2026; aus #255 herausgelöst). Registry-Feld `earthx:true_color`, bis zu drei `band=` an den Kachel-Routen, Eintrag „RGB“ oben im Dropdown, ohne Colormap.
   - **Plan:** `querschnitt/nm4-64-rgb.md`
   - **Aufgabe:** Stufe A, Backend und Frontend in einer Session, nach #255, vor NM4-54.
   - **Erledigt (PR #258, 31.10.2026):** `earthx:true_color` (S2 red/green/blue, DEM leer); Kachel, TileJSON und Statistik nehmen ein oder drei `band=` (zwei → `400`), bei drei Bändern ein `rescale` für alle, Colormap → `400`; gemeinsame Skala aus kleinstem p2 und größtem p98. „RGB“ oben im Dropdown, Vorgabe ohne Band-Math-Ergebnis. Otto-Prüfung 31.10.2026: Kacheln 200/400/400 wie erwartet.
65. **Paket Darstellung und Layer-Manager** (Otto, 31.10.2026): Ziehgriff (2×3 Punkte), Band als eigener Layer, Aufnahmedatum bei jedem Layer, vmin/vmax wahlweise als Perzentile, Fehler Opacity-Regler, überall Reihenfolge Band · vmin · vmax · colormap mit gleichen Namen, Warnung zum Bestätigen statt Rufzeichen „Resampled to a common grid“; alle Schließen-Knöpfe als kleines rotes „x“ (auch „‹ Close“ beim Layer); Umschalter „Flip through layers“ (gewählter Layer oben gezeichnet, ↑/↓ oder Mausrad über der Liste).
   - **Plan:** `querschnitt/nm4-65-paket-darstellung-und-layer.md`
   - **Aufgabe:** Stufe A, Frontend, nach #255, nicht neben NM4-64.
   - **Erledigt (PR #266, 01.11.2026):** alle neun Teile; Backend für Teil 4 (alle ganzen Perzentile der AOI-Messung, neue Route `GET /results/{id}/statistics`, Kennung im Zugriffslog maskiert) und Teil 7 (Kostenschätzung liefert `resampling`, „Start job“ fragt „Continue / Cancel“, einmal je Auftrag bzw. Stapel); Blättern überspringt ausgeblendete Layer; Reihenfolge Band · Index · vmin · vmax · Colormap; Opacity-Fehler kam aus `.vc-field input`. Funde: Punkte 68–70.
66. **Auswahlleiste und Zeitleiste als ein Block** (Otto, 31.10.2026): gleiche Breite, Datumszeile erstes · < vorheriges · aktuelles · nächstes > · letztes, „x“ zum Schließen, erscheint beim Anklicken einer Szene oder Öffnen einer Gruppe wieder. Dazu (Otto, 31.10.2026): Kästen weichen dem linken Panel nicht mehr aus (Regel aus M2 V-10 und UI-01 entfällt).
   - **Plan:** `querschnitt/nm4-66-auswahl-und-zeitleiste.md`
   - **Aufgabe:** Stufe A, Frontend, nicht neben NM4-53/NM4-54.
   - **Erledigt (PR #267, 31.10.2026):** ein Kasten mit einem Griff, Zeitleiste so breit wie die Knopfzeile; Datumszeile erstes · vorheriges < aktuelles > nächstes · letztes (fehlender Nachbar: Platz bleibt leer); rotes „x“ oben rechts schließt nur den Block, er kommt bei Klick auf eine Szene, offener Gruppe, „Select all“ und neuen Ergebnissen wieder; „x“ und </> beenden das Abspielen; Kästen weichen nicht mehr aus (unter 900 px liegt ein offenes Panel über dem Block); `CloseButton.tsx` gemeinsam mit NM4-65.
67. **Weitere Klassenanteile in der AOI als Filter** (Vorschlag aus DS-03b, #265): Snow and ice, Water, Vegetation usw. aus derselben SCL-Lesung (Zählung je Klasse, kaum Mehraufwand). Erst auf Ottos Wunsch; passt zu den Eigenheiten je Datensatz (M5-Plan §2 Punkt 7).
   - **Erledigt** mit DS-03c, PR #293 (06.11.2026): mit „Filter within AOI only“ messen alle Filter mit SCL-Klasse aus derselben Lesung (Cloud cover 8/9/10, Thin cirrus 10, Cloud shadow 3, Snow 11, Water 6, Vegetation 4, Not vegetated 5, No data); Degraded bleibt beim Metadatenwert.
68. **Wackliger Zeittest der Job-Queue** (Fund aus NM4-65, #266): `jobs/test_queue.py::TestRetry::test_each_attempt_waits_twice_as_long` schlägt im vollen Lauf gelegentlich fehl, allein grün. Ebenso `test_the_item_is_fetched_once` (unter Last rot, Fund aus NM4-11b, #269). Dazu der Replay-Test des Wolkenfilters (rot im ersten CI-Lauf von #273, lokal 5/5 grün). Drei wacklige Tests: vorziehen.
   - **NM4-68, PR #276 (02.11.2026):** Ursachen: Jitter des Backoffs an der Testgrenze (Datenbankuhr vor/nach `finish_failed`), 30-ms-Schlaf statt Synchronisation (Quelle antwortet erst bei allen sechs Anfragen), geteilter Zustand `_DETACHED` (`settle()` vor dem Zähler); Gegenproben alt 12/60, 2/60, 6/40 rot, neu 20/20 grün im vollen Lauf. Dazu Punkt 63 (Zielraster einmal je Einstiegspunkt, Hash und Bytes gleich; neue optionale Operator-Felder `place`, `transform_on` nur für `reproject`). Ohne echte Wartezeit prüfen (Uhr einspeisen). Stufe A, Backend, klein; vorziehen, sobald er die CI rot macht.
69. **Warnung „Resampled“ auch bei gleicher Projektion mit anderer Pixelgröße** (offene Frage aus NM4-65, #266): Die Kostenschätzung erkennt aus den Item-Metadaten nicht sicher, wenn der Job eine Szene im selben CRS mit anderer Pixelgröße warpt. Später über `proj:transform`/`proj:shape` bzw. `proj:bbox` mitmelden. Niedrige Priorität.
70. **Veraltete Browser-Skripte unter `frontend/e2e/`** (Fund aus NM4-65, #266): Auf main scheitern `area-range`, `band-select`, `mosaic-preview`, `no-aoi-in-url`, `zoom-layers` an veralteten Erwartungen; `preview-probe` braucht ein echtes Backend (502 von der Attrappe). Mit NM4-44 aufräumen.
71. **Normalize: Vorschau ohne AOI geschätzt, Job immer exakt** (Otto, 01.11.2026): Die messenden Methoden gehen für die Vorschau auch ohne AOI und über 2048² (Messung auf Overview); ein gestarteter Job nimmt immer die exakten Werte über die ganze Fläche.
   - **Plan:** `querschnitt/nm4-71-normalize-exakt-im-job.md`
   - **Aufgabe:** Stufe B, Backend und Frontend, nach NM4-11b (#269).
   - **Entschieden (Otto, 01.11.2026, PR #273):** alle sechs Fragen Option 1 – exakte Messung im Job über eine Arbeitsdatei (Quellen einmal gelesen, kein Zustand zwischen Jobs), `normalize` Version 4 ohne Zahlen (exakte Werte im Ergebnis; Version 3 bleibt für Vorschau, alte Rezepte und ⚙), ⚙ behält die exakten Zahlen des Ergebnisses, Perzentile exakt zweistufig, Vorschau bis 2048² auch ohne AOI, ein PR; KE1–KE10 wie vorgeschlagen. Messung: Job mit exakter Messung 27–52 % länger (ganze Szene, 4 Bänder 269 → 409 s), Speicher ≤ 483 MB. Auflagen: Plattenplatz der Arbeitsdatei messen, Grenze in der Schätzung, Löschen auch bei Abbruch/Fehler/DELETE; Runner liest Version 4 bitgleich; Tooltip „Z-score“ mit Hinweis auf Ausreißer und „Robust“. **Runner-Image erst nach diesem Merge neu bauen.** Erledigt, PR #273 (gemergt 01.11.2026; Ottos Prüfskript `nm4-71-normalize.ps1` 16/16): Plattenplatz gemessen (ganze Szene, 4 Bänder 5,3 GB gegen 4,8 GB heute, Schätzung 12,7 GB), Arbeitsdatei bei Erfolg/Fehler/Abbruch/DELETE gelöscht, Runner bitgleich; Antworten A1 (Platz prüft der Worker vor dem Start, feste Obergrenze erst M6) und B1 (Methodentext ohne Zahlen, Zahlen in `earthx:normalize`).
72. **Seitenleiste rechts, aufgeräumtes Processing, einheitliches Erscheinungsbild** (Otto, 01.11.2026): Einstellungen von Ansicht und Layer als Seitenleiste rechts (öffnet bei Klick, rotes „x“), Layer-Manager und Leiste unten bleiben; Processing-Panel und -Manager breiter, Gruppen übersichtlich, „apple mäßiges design dass alles einheitlich seinen platz hat“. Nimmt NM4-20 auf.
   - **Plan:** `vp3/ui-03-seitenleiste-und-processing.md`
   - **Aufgabe:** Stufe B (Konzept zuerst), dann Teil 1 in derselben Session; Teile 2 und 3 je neue Session. Nach NM4-54 (#272), vor NM4-56.
   - **Entschieden (Otto, 02.11.2026, #277):** eine Spalte rechts (Processing deckt die Seitenleiste ab und gibt sie zurück), 320 px, bündig, System-Schrift mit gleich breiten Ziffern, unter 900 px Blatt von unten (≤ 55 %), ⇩ zusätzlich unter „Actions“; Processing-Manager wird ein frei schwebendes Fenster (verschiebbar, Größe änderbar, ≥ ~420 px, Position je Browser gemerkt). Esc schließt nirgends etwas (siehe 73). Touch: Steuerhöhe 40–44 px bei grobem Zeiger bzw. unter 900 px.
   - **Browsertest Otto (02.11.2026) an #277:** Zeitleiste gleich breit mit/ohne gewählte Szene, ohne Szene „Select a scene“ darüber; „Search results“ bleibt oben, außer der Nutzer schiebt sie (Ansichten/Vorschauen darüber); „Change image“ schaltet „Search results“ sichtbar und nach oben; Seitenleiste zweispaltig („Band“ ganze Breite, „Scale“ mit vmin/vmax nebeneinander und absolute/percentile); Opacity und Auge auch in der Ansicht der Suche; Actions paarweise „Change image | Process“, „Add to layers | Add all to layers“, „Download crop | Download full scene“, kein „Clear“ (rotes x verwirft); „Temporary“ nach Werten verglichen; Dropdown „Band“ nur Originalbänder und RGB.
   - **UI-03b erledigt (#283, 03.11.2026), mit Ottos Zusätzen:** Jobs wieder links angedockt, 340 px, ✎ und ＋ in der Zeile, Spaltentitel je offener Gruppe, Datum „08OCT-12:34“, „Expires“ statt „until/expired“, Fortschrittslinie unter dem Titel, „Run again“ in der Spalte des Downloads, „Open in panel“ bei allen Jobs, „+ Add to layers“ statt „Show on map“; gelöschte Jobs: „Expires“ = einen Tag nach der Löschung, außer schon abgelaufen bzw. früher ablaufend; „Archived“/„Superseded“ neben dem Titel statt darüber; ✎ neben dem Titel im Format der Layer; „No longer available“ in der Spalte „Expires“.
   - **UI-03d (Otto, 02.11.2026), nach #277, als Text-Auftrag:** Abschnitt „Quick processing“ über „Actions“ mit Index-Knöpfen (3 je Reihe, 2 Reihen) und „Enhance contrast“ (Strecken/Abschneiden je RGB-Kanal, nur Darstellung; ggf. Kachel-Route mit Bereich je Band). Index angeheftet = nur der Index als Layer; Kontrast angeheftet = ganze Ansicht. Dazu (Otto, 02.11.2026): Histogramm in der Zeile „Scale“ mit Schiebern für vmin/vmax, bei RGB drei Histogramme mit eigenen Bereichen je Kanal (ersetzt die gemeinsame RGB-Skala aus NM4-64; Kachel-Route, Ergebnis-Layer und „Save“ erweitern). Weiter an 03d (Otto, 02.11.2026): am Layer unter „Actions“ „Process“, „Remove layer“ (kleiner Mülleimer) und „Add current view to layers“ (Kopie mit der aktuell eingestellten Darstellung als neuer Layer, Original unverändert); Layer umbenennen im Kopf der Seitenleiste; keine Pfeile ‹ › neben dem Datum, wenn nur ein Datum verfügbar ist (Layer und Ansicht). Colormaps (Otto, 02.11.2026): Dropdown mit kleiner Auswahl und „More…“ (alle Colormaps des tiler mit Verlaufs-Vorschau, gruppiert, Suchfeld), Knopf „Reverse“ (`_r`); Liste und Farbwerte vom tiler, ein gemeinsames Bauteil. Umgesetzt in #280 (03.11.2026): Bereich je RGB-Kanal an der Operator-Kachel (1 oder 3 `rescale`), Histogramm (64 Klassen) auch für Ergebnisse, Route `GET /colormaps` (mit `_r`), Rocket und Mako aus seaborn ergänzt (BSD-3-Clause); Antworten Otto: ein PR, gleiche ColorBrewer-Namen, Esc im Namensfeld bricht ab. **UI-03e (Folge):** „Enhance contrast“, Histogramm und „auto-scale“ der Ansicht über die AOI messen (POST-Statistik-Route aus NM4-19, Antwort in Rohwerte der Kacheln zurückrechnen, Histogramm in der Antwort); heute über die ganze erste Szene; Beschreibung in `vp3/ui-03-…` §7.12, keine eigene Plan-Datei (Otto).
73. **Einheitlichkeit von Stil, Namen und Bedienung** (Otto, 01.11.2026): „ähnlich sachen sollen den gleichen style haben; gleiche sachen sollen gleich heissen und gleich verwendbar sein (zB keine verschiedenen symbole oder wege zum exiten)“. Bestandsaufnahme über die ganze Oberfläche, Begriffsliste, Leitfaden `docs/ui/leitfaden.md`, automatische Prüfungen gegen Rückfälle; nimmt NM4-56 (21, 22, schmale Fenster) auf.
   - **Plan:** `vp3/ui-04-einheitlichkeit.md`
   - **Regel (Otto, 02.11.2026):** Esc schließt nirgends etwas (keine Ansicht, Seitenleiste, Processing-Panel, schwebendes Fenster). Ausnahmen nur, wo nichts verloren geht: Esc = „Cancel“ in Bestätigungsdialogen, Esc beendet „Flip through layers“ (NM4-65). Schließen nur mit rotem „x“ bzw. „Clear“.
   - **Dazu (aus UI-03e, #282, Otto 03.11.2026):** RGB je Kanal (Bereich und absolute/percentile) auch in den Einstellungen eines Job-Ergebnisses und im Permalink der Processing-Vorschau. Ausnahme von „nur Frontend“: Permalink-Schema im Backend erweitern (alte Permalinks weiter lesbar).
   - **Regel (Otto, 04.11.2026):** Panels der linken Leiste haben nie ein rotes x; sie schließen über ihr Symbol. Datum überall „10 Nov, 20:15“, auch im Jobs-Manager (ersetzt „08OCT-12:34“ aus #283; Otto 04.11.2026). Das rote x bleibt für Seitenleiste rechts, Dialoge, Blätter und Meldungen. `POST /coverage` bleibt im Backend (Schnittstelle, M6), das Frontend nutzt nur noch `GET` über den Ausschnitt.
   - **Dazu (Otto, 03.11.2026):** Symbole einheitlich aus einer Quelle (Lucide, `lucide-react`, ISC – freigegeben von Otto, 03.11.2026), Download überall als Pfeil nach unten in eine offene Schale (Ottos Vorlage) statt „⇩“; Schrift überall aus `tokens.css`, Monospace nur im Band-Math-Feld, Test gegen fremde Schriftangaben.
   - **Dazu (Otto, 03.11.2026):** Relief nur noch als Overlay (nicht mehr als Basemap; ersetzt UI-02a); „Zoom to selection“ zoomt auf AOI, offene Ansicht und sichtbare Layer zusammen (heute gewinnt die AOI); Einstellungsmenü unten in der linken Seitenleiste mit Basemap und Light/Dark/System.
   - **Fehler, vorab in UI-04 als eigener Commit (Otto, 03.11.2026):** Coverage-Karte nach Suche bzw. Ansicht/Layer: „lädt ewig“, Bild wie bei Zoom 0 (ein Viertel der Welt, eine Kachel), wiederholte `POST /coverage/…` mit 200 und gleicher Größe (4,4 kB); nach frischem Laden in Ordnung.
   - **Aufgabe:** Stufe B, Frontend, nach allen Teilen von UI-03, als letzte Frontend-Aufgabe vor M5, allein.
74. **maplibre-gl auf 6.x** (Fund aus NM4-44, #278, 02.11.2026): kritische Lücke im Attributionstext der Karte, nur in 6.x behoben (5.24.0 → 6.16.0, Hauptversionssprung). In EarthX kaum erreichbar (Attribution nur aus eigenen Konstanten; nur über bösartiges HTML in fremder TileJSON), liegt aber im Bundle.
   - **Aufgabe (Otto, 02.11.2026):** NM4-44b, Stufe A, Frontend, nach UI-03 und vor UI-04; Sichtprüfung der Karte (Basemaps, Relief, Layer, Ansicht, Mosaik, Zeichnen der AOI), alle e2e-Skripte, `npm audit` danach ohne kritische Meldung.
75. **Download je Band** (Otto, 03.11.2026): „ein tiff pro band in einem exports … ordner. und beim download soll ich auswählen was für bänder ich will. Im download ordner soll auch eine beschreibung sein welches tif welches band ist.“ Gilt für „Download crop“ und „Download full scene“; Bänder in eigener Auflösung (keine Umrechnung, Otto: ein GeoTIFF braucht ein gemeinsames Raster, darum je Band eine Datei); Dialog mit Häkchen (Spektralbänder und SCL vorgewählt); `exports/BANDS.txt`. Ganze Szene weiter im Browser aus der Quelle (NM4-33, Punkt 37), Zuschnitt serverseitig je Band.
   - **Dazu (Otto, 03.11.2026):** im Dialog wahlweise alle gewählten Bänder als **ein** mehrbandiges GeoTIFF in einer gemeinsamen Auflösung (Wahl 10/20/60 m; Umrechnung nach Art des Bandes); bei der ganzen Szene serverseitig als unsichtbarer Job (ab M6 neu bewerten, Punkt 37). Dritte Form (Otto, 03.11.2026): „One file per resolution“ – je Auflösung (10/20/60 m) ein mehrbandiges TIF, ohne Umrechnung.
   - **Aufgabe:** Stufe A, Backend und Frontend, als Text-Auftrag ohne Plan-Datei.
   - **Dazu (Otto, 03.11.2026):** Jobs-Fenster (UI-03c, #279) wieder links angedockt statt schwebend; innere Ordnung bleibt – an UI-03b.
76. **Barrierefreiheit: Grund gesperrter Knöpfe auch per Tastatur und Screenreader** (aus UI-04 Teil 3a, #289, Otto 04.11.2026): heute `disabled`, Tooltip nur mit der Maus. Umstellung auf `aria-disabled` (rund 250 Testprüfungen, etwa 600 Zeilen Tests) mit weiteren Prüfungen nach WCAG vor dem öffentlichen Betrieb (M6).
77. **Suche je Überflug und Abdeckung der AOI** (Otto, 04.11.2026): Heute wird „Filter within AOI only“ je Szene ausgewertet (Ausschnitt der Szene in der AOI). Neu: Umschalter „Evaluate: per scene / per pass“ (per pass über den gemergten Ausschnitt nach `mosaic_order`, Überlappung einmal gezählt, Überflug bleibt oder fällt als Ganzes) und Filter „AOI coverage ≥ n %“ aus den Umrissen (je Szene bzw. Vereinigung je Überflug), z. B. „nur Überflüge mit ≥ 80 % Abdeckung“.
   - **Aufgabe:** DS-03c, Stufe A, Backend und Frontend, als Text-Auftrag nach UI-04.
   - **Otto, 05.11.2026:** Vorgabe „per pass“; der Umschalter gilt für alle Filter in „Advanced search“ (nicht nur Cloud cover und No data); (i)-Box bei „Evaluate“ und bei „AOI coverage“.
   - **Erledigt (PR #293, 06.11.2026):** Überflug = Schlüssel `results_group_by` der Registry wie Ergebnisliste und Mosaik-Job; Zeitgrenze je Überflug wächst mit der Szenenzahl, paralleles Lesen, eine Wiederholung, erst danach „skipped“; eigenes Feld `earthx:search_capabilities`; Vorgabe per pass nur in der Oberfläche (API ohne Angabe je Szene); adr/0021 §10.
78. **Pixelwerte mit der Maus abfragen** (Otto, 04.11.2026): Umschalter „Inspect values“ auf der Karte; beim Stillstehen der Maus Tooltip mit den Werten aller sichtbaren Ansichten und Layer an der Stelle (physikalische Werte, RGB drei Werte, Index), Coverage aus den geladenen Daten; Punkt nur im Body, Werte bitgleich zum Job.
   - **Verschoben nach M6 (Otto, 04.11.2026):** nicht vor M5; zusammen mit Punkt 79 (Rohwert-Kacheln) bewerten – mit Rohwerten im Browser bräuchte die Abfrage keine eigene Route.
79. **Rohwert-Kacheln für die Ansicht in Bearbeitung prüfen** (Otto, 04.11.2026): Heute liefert der tiler für die Karte eingefärbte PNG-Kacheln; Werte kennt der Browser nicht. Idee: Mischform – PNG für alles, was nur angesehen wird; Rohwert-Kacheln (uint16 bzw. float32, gepackt, z. B. LERC oder DEFLATE) nur für die eine Ansicht bzw. den einen Layer mit offener Seitenleiste, Einfärben im Browser (WebGL), damit vmin/vmax, Colormap und Pixelwerte sofort ohne Anfrage wirken. Grobe Schätzung (nicht gemessen): je Bildschirm 6–10 MB (uint16) bzw. 10–18 MB (float32) statt 2–5 MB PNG, RGB dreifach. Grundsatz „ein Rechenweg“ bleibt: Rechnung weiter im tiler, nur das Einfärben im Browser.
   - **Aufgabe (M6):** Stufe C mit Messung (Kachelgrößen, Ladezeit, Speicher im Browser, Einfärben per WebGL), Stand der Technik mit Quellen (z. B. LERC, Zarr/COG im Browser, deck.gl, MapLibre-Custom-Layer), Kosten für Bandbreite.
## In UI-01 aufgenommen (20.–22.10.2026)

- Reihenfolge im Layer-Manager greift manchmal nicht (UI-01 §1 Punkt 10, Diagnose mit Test zuerst; Otto liefert die Schritte zum Nachstellen).
- Klick auf einen Ergebnis-Layer öffnet die Darstellung: vmin, vmax, Colormap, Vorgabe aus M4-32 (UI-01 §1 Punkt 11).
- Gleiche Breite der Layer-Zeilen mit festen Knopfpositionen (Punkt 8).
- Download eines Ergebnisses aus dem Layer-Manager (Punkt 9).
- Je fertigem Job nur „Download (ZIP)“, kein „Methods“, kein „Copy“ (Punkt 12).
- Handbereich der Farbskala je Job dauerhaft speichern (§3 Punkt 1).
- Stapelung zwischen Überflügen: Ansicht und angeheftete Layer stapeln verschieden (bekannte Grenze aus M4-17c §15), Prüffall in UI-01 §1 Punkt 10.
- In UI-01g aufgenommen (Otto, 26.10.2026, direkt an die Session): Umschalter „Show results / Hide results“ statt „Clear all“ (Ergebnisse auf der Karte immer über allen Layern; Auswahl bei verborgener Kartenanzeige erscheint trotzdem mit den normalen Steuerelementen); Anzahl in Klammern neben „Results“; Steuerleiste einer Auswahl ohne „Full resolution“-Titel, gleich große Felder, kein „Clear“; Zeitleiste ohne „Add to layers“ und „Select all frames“; Benennung (Otto, 26.10.2026): eine Szene „Crop to AOI“, „View whole scene“, „Download crop“, „Download full scene“; mehrere Szenen „Crop & merge to AOI“, „View merged scenes“ (die ganzen Szenen werden in der Ansicht gemergt), „Download merged crop“, „Download full scenes“. „Clear search results“ mit rotem ✕ unter „Load more“. Ein Klick auf einen angehefteten Layer (Zuschnitt, Ergebnis) wählt nichts in den Suchergebnissen aus – Layer und Suchergebnisse sind vollständig entkoppelt.
- Fehler nach UI-01g (Otto, 27.10.2026), Auftrag an die UI-02a-Session (#211, eigener Commit): Zuschnitt lässt sich nicht entfernen; nach dem Verlassen der Ansicht erscheint der Quicklook trotz „Hide results“. Regel: „Hide results“ gilt immer, einzige Ausnahme ist die Auswahl; nur der Umschalter ändert den Zustand. Dazu: Knopf „Clear“ in der Steuerleiste der Ansicht (ersetzt „kein Clear“ aus UI-01g), weniger Text im Kopf, Knopfzeilen gleich breit, Text nicht breiter als die Knopfzeilen. Erledigt mit #211 (28.10.2026).

## Offen im Entscheidungslog (bewusst nach M4)

36. Earth Search v2: `sentinel-2-c1-l2a` wird durch `sentinel-2-l2a` ersetzt (Termin offen, Quelle im Log von M4-12a).
37. Originale als ZIP über die Plattform: **entschieden nein** (Otto, 29.10.2026, NM4-33, #233). Das kostet Bandbreite und gibt Daten über die Plattform weiter, und ein Abbruch lässt sich nicht fortsetzen (M4-11b-2).
38. Festes nodata je Ganzzahltyp für Quellen ohne nodata, dazu die Kollision gültiger Werte mit nodata nach dem Klemmen (M4-26).
39. Triage-Routine bei rotem Live-Smoke (projektplan §6, nicht eingerichtet; M4-27 §4).
40. Punkte aus S3 (M4-Plan Fassung 3):
    - Export-Job für Zarr blockweise,
    - schnelleres COG-Profil,
    - Laufzeitdeckel an echten Läufen kalibrieren,
    - Zähler der Verbindungen je Lauf,
    - Job-Schnittstelle in eigenem Prozess,
    - Eingaben per Referenz (siehe Punkt 5),
    - Datei-Cache des Runners.
41. CI: Umstellung von `ubuntu-latest` auf Ubuntu 26, Node-20-Warnungen der Actions, kein `cancel-in-progress`. Entschieden, `.github/` nicht zu ändern (19.10.2026). Neu entscheiden, sobald die CI ohne Codeänderung an Systempaketen scheitert.

## Danach geplant

- **M5 Discovery und Suche:** Plan `m5/m5-discovery-und-suche.md` Fassung 1.1 (Otto, 31.10.2026): DACH-Behörden und Satellitendaten, nur frei ohne Schlüssel (anonyme Tokens ja, kostenlose Konten später über ADR E), Prototyp-Quellen markiert im Repo, nur Raster, feste Quellenliste plus STAC Index und DACH-Portale. Entscheidungsvorlagen M5-01 bis M5-05 (`adr/0023`–`adr/0027`).

42. VP3: UI-01 (App-Rahmen, Processing-Manager, Batch, „Download all“, Layer-Manager mit den Punkten 8–12), dann UI-02 (Basemap, Projektion). Siehe `projektplan.md` v1.5. **UI-01 abgeschlossen** mit UI-01a bis UI-01g (#188, #191, #196, #202, #206, #208, #209; 26.10.2026). **UI-02a erledigt** (#211, gemergt 28.10.2026; mit Ottos Zusätzen zu Ergebnissen auf der Karte, Ansicht, festen Plätzen der Leisten). **UI-02b erledigt** (#220, gemergt 28.10.2026; Labels global, Vorgabe aus). Offen: UI-02c (Permalink), Schnitt in `vp3/ui-02-basemap-projektion.md` §6.9.

## Offene Punkte nach M5 (Stand 30.11.2026)

Übertragen aus dem M5-Plan §6.2 (Doku-Runde 30.11.2026, Aufgabe DOKU-2026-11-30). Otto hat die Änderung am Backlog dafür ausdrücklich erlaubt (30.11.2026); die Pflegeregel oben bleibt unverändert. Der M5-Plan ist abgeschlossen und verweist hierher. Die Zeilen übernehmen Stand und Wortlaut des M5-Plans, ergänzt um die Punkte der Abnahme (`m5/m5-27-abnahme.md` §15.3) und der Doku-Runde.

| Punkt | Inhalt | Stand |
|---|---|---|
| Kalender bei 1280×360 | Der eigene Kalender der Datumsfelder (UI-12 F7) scrollt bei einem Fenster von 1280×360 (Befund aus UI-12) | erledigt am 28.11.2026: der Kalender weicht bei Platzmangel neben das Feld aus, statt zu scrollen (`popover.ts`, `keepWhole`); `ui-12-search-panel.cjs` bei 1280×360 hell und dunkel grün |
| Onboarding V5, V7 nach `adr/0031` | Kandidaten des vollen Wegs liegen seit dem Lauf 27.11. unter `backend/catalog/candidates/` (45; #439); erledigt V1–V4, V6, V8, V9 (M5-Plan §6.1); Otto (28.11.2026): der volle Weg wird nicht weiter mit Einzel-Onboardings gefüttert, V5 und V7 werden für M5 fertig gebaut | V5 und V7 erledigt (#458, #463). Offen bleibt, ob PRs der GitHub-App den Prüflauf auslösen (`adr/0031` §6.2); das zeigt der erste Onboarding-PR. Die geplante Aufgabe wird erst eingerichtet, wenn `queue` volle Kandidaten zeigt (V7 F1 = 1) |
| „—“ bei fehlender Ausdehnung | Zeile „Spatial extent“ eines gelisteten Eintrags ohne Fußabdruck zeigt „—“ statt des Rechtecks der Region (Log 25.11.; M5-20 A7, A40); Stufe A, Frontend | offen |
| M5-69 | Punkt als echter Punkt; gemergt 27.11. (#422, #423) | erledigt; F1–F5 = 1 (Otto, 28.11.2026) |
| F20 (govdata-Ernte, `robots`) | wurde nicht behoben (Otto 27.11.2026, F20 = 3, `m5-67-harvest-automatisch.md` §22b.3); der Stopp trat im Lauf vom 27.11. nicht wieder auf (Befund Otto, 28.11.2026); tritt er wieder auf, schickt Otto die Zeilen aus `harvest-govdata.txt` | erledigt als Beobachtung; Wiedervorlage nur bei neuem Auftreten |
| Browser-Checks `frontend/e2e/s1-pass.cjs` und `frontend/e2e/processing-panel.cjs` | veraltet (Otto, 28.11.2026); repariert mit weiteren Skripten in #453 | erledigt (#453, 28.11.2026); der Rest steht in der Zeile „Sieben Browser-Checks“ |
| Suche mit Region DE | seit M5-23 langsamer, 0,65–0,69 s (Otto, 28.11.2026); zum Vergleich nennt M5-66 F1 für breite Wörter mit Filter unter 0,5 s | offen; Ursache und Ziel zu klären |
| Lizenzhinweis der OGC-Schemas | `backend/tests/fixtures/ogc-schemas/`: alle sechs Schemadateien (SLD 1.0.0, Filter 1.0.0, GML 2.1.2) tragen einen Kopfvermerk mit Verweis auf die Rechtsseite der OGC; Otto (28.11.2026): der Kopfvermerk genügt, keine Lizenzdatei nötig (`m5/m5-64-qgis-stil.md` §12.5, A10) | erledigt |
| Suchpanel bei 1280×360 | die obere Kante („Clear AOI“) wirkt abgeschnitten; prüfen, ob das Panel scrollt (Panels scrollen nie) | offen; UI-Sammellauf |
| Sieben Browser-Checks nur in der Cloud-Umgebung rot | `computed-every-level`, `settings-box`, `tile-size-measure`, `map-gl6`, `no-aoi-in-url`, `terrain-3d`, `zoom-layers`: dort fehlen die GPU, die Basiskarte ist gesperrt und es fehlen API-Fixtures; lokal nicht als rot gemeldet | offen; ohne Code-Fehler belegt; UI-Sammellauf |
| Browser-Check `frontend/e2e/dem-layers.cjs` (Fälle dem und s2) im schmalen Fenster | bricht bei „Crop to AOI“ ab, auch auf `main` | offen; UI-Sammellauf |
| Ausweis je Quelle im Lauf-Bericht | Abweichung zu M5-Plan §7 Punkt 3 (Abnahme, F2): `scripts/harvest-cycle.ps1` schreibt je Quelle „Anfragen, davon 304, unverändert“ in die `README.md` des Laufs; nur auf Ottos Auftrag | offen; Stufe A |
| Linkprüfung: Obergrenze je Host | Obergrenze an Links je Host und Lauf, weil ein langsamer Host den ganzen Lauf bremst | offen |
| Datenschutzprüfung des `gateway` | das `gateway` loggt Pfade mit Kennungen, deshalb eine Datenschutzprüfung | offen; M6, nach dem Server-Teil |
| Gelistete Einträge mit eigenem Kartenbild in JSON-LD und Sitemap | Folge aus M5-25 F1 = 1 (Otto, 29.11.2026): mit dem Weg „Anzeige“ prüfen, ob Einträge mit eigenem Kartenbild in JSON-LD und Sitemap kommen | offen; steht in `adr/0039` §14 |
| SLD mit GeoServer-Erweiterungen oder `.lyrx` | Stil-Formate über den heutigen SLD- und QML-Export hinaus | später; nur bei Bedarf |
| BEV-Katalog im Smoke langsam | der Katalog von `data.bev.gv.at` brauchte im ersten Lauf von V4 13,8 s; `timeout_s: 30` seit M5-24 | beobachten |
| Hosts und Kandidaten ohne CRS für einen CKAN-Adapter | die Hosts `ge.ch` und `gdi.bsh.de` stehen in keinem Eintrag, und 21 Kandidaten haben in der Probe kein CRS (`v6-warteschlange.md` §2, §9); beides ist erst relevant, sobald ein CKAN-Adapter kommt | später; wartet auf einen CKAN-Adapter (Hosts `ge.ch`, `gdi.bsh.de`) |
| Bänder mit gemessenem Look ohne Darstellungsangaben | z. B. Sentinel-2 `blue`, Sentinel-1 `vh`: Kachel nur mit `asset` bleibt ohne Bild (Otto, 29.11.2026, `adr/0041`); Folge für die API | offen; M6: API für Bänder mit gemessenem Look ohne Darstellungsangaben (Projektplan §4) |

## Neue Punkte nach A3, A3b und M6-06 (Stand 01.12.2026)

Aus den Plänen von A3 und A3b, dem Plan M6-06 und Ottos Befunden (Doku-Runde 01.12.2026). Die fünf UI-Punkte stammen aus Ottos Entscheidung vom 30.11.2026 zum Ablauf Suche → Szene → Ansicht (Wortlaut von Otto, 01.12.2026). Die offenen UI-Punkte „Suchpanel bei 1280×360“, „Sieben Browser-Checks nur in der Cloud-Umgebung rot“ und `dem-layers.cjs` im schmalen Fenster sowie „Linkprüfung: Obergrenze je Host“ und „Ausweis je Quelle im Lauf-Bericht“ stehen schon in „Offene Punkte nach M5“ und sind nicht doppelt eingetragen. Otto hat die Änderung am Backlog dafür ausdrücklich erlaubt (01.12.2026); die Pflegeregel oben bleibt unverändert.

| Punkt | Inhalt | Stand |
|---|---|---|
| Test-Wackler `test_display_check.py` | Der Test scheitert nach `backend/tests/test_migrations_stay_unchanged.py` im selben Lauf, auch auf `main` (Befund Otto). Es gibt zwei Dateien dieses Namens (`backend/tests/earthx/discovery/`, `backend/tests/integration/`). In der Cloud-Sitzung der Doku-Runde liefen beide Paare, jeweils nach `test_migrations_stay_unchanged.py`, grün (75 bzw. 58 Tests); die Ursache ist nicht gefunden | offen; Stufe A |
| `local-check.ps1`: Block ohne Ausgabe gilt als Erfolg | Ein Block, der ohne Ausgabe endet, etwa nach einem Abbruch von außen (Strg+C, geschlossenes Fenster; Anlass: der Lauf von A3 um 14:58, `plans/anzeige/a3-kartendienste.md` §15), gilt dem Skript als Erfolg. Der Block `a3-probe` prüft deshalb selbst, ob `display.txt` fehlt oder leer ist. Denkbar: Das Skript prüft nach dem Block, ob in `$out` etwas Neues steht, und meldet sonst einen Fehler | offen; Stufe A; Änderung an `scripts/local-check.ps1` und `docs/lokale-pruefung.md` nur auf Ottos Auftrag |
| Blöcke eines ruhenden Hosts nach der Pause einmal neu fragen | Ein Host ruht nach 3 Fehlschlägen 5 min (Unterbrecher, `adr/0025` §6.2). Die Prüfung startet bis zu 32 Blöcke zugleich; alle Blöcke des Hosts stehen früh in der Reihe, bekommen sofort `host_resting` und kommen erst im nächsten Lauf wieder. Anlass: `inspire.brandenburg.de` (126 Proben ungeprüft, Host geschützt; `plans/anzeige/a3b-stichprobe-uebersicht.md` §10). Denkbar: Blöcke eines ruhenden Hosts ans Ende des Laufs stellen und nach der Pause einmal neu fragen | beobachten; ein PR nur, falls sich das wiederholt (Otto, 01.12.2026) |
| „Show on map“ bei K4 bis zum nächsten `catalog-load` | `earthx:display` im Lesepfad folgt `paid_offer` erst mit dem nächsten `catalog-load`. Bis dahin kann „Show on map“ bei einem Eintrag der Klasse K4 erscheinen, den die Route schon nicht mehr ausliefert; sie antwortet `404` (`plans/anzeige/a3-kartendienste.md` §12). Kleinigkeit | offen; Stufe A |
| Container laufen als root | Alle Dienste der Plattform laufen im Container als root (`plans/m6/m6-06-secrets.md` §2.1; `postgres` wechselt erst nach dem Entrypoint zu seinem Benutzer). Für M6 Teil 2, vor Konten und Schlüsseln der Nutzer: Härtung auf eigene Benutzer je Dienst prüfen. Der Test `test_every_reader_of_the_password_file_runs_as_root` wird rot, sobald ein Dienst eine andere UID bekommt; dann braucht er eine Kopie der Secret-Datei mit seiner UID (M6-06 §2.1) | offen; M6 Teil 2 |
| UI 1: Panel „Search and area“ | Bereiche klarer voneinander abgrenzen; das Panel wirkt heute durcheinander (Otto, 30.11.2026, Ablauf Suche → Szene → Ansicht, entschieden) | offen; nächster UI-Sammellauf |
| UI 2: Suche mit Szenennamen ohne Datensatz | Mit eingegebenem Szenennamen direkt suchen können, ohne vorher einen Datensatz zu wählen. Passt der Name zu mehreren Datensätzen, zeigen die Ergebnisse alle Treffer; passt er zu keinem, zeigen sie keine Ergebnisse (Otto, 30.11.2026) | offen; nächster UI-Sammellauf |
| UI 3: „Crop to AOI“ blendet die Suchergebnisse aus | „Crop to AOI“ blendet die Suchergebnisse ganz aus (Otto, 30.11.2026) | offen; nächster UI-Sammellauf |
| UI 4: Aktionen der Ansicht als Panel unten | Die Aktionen der Ansicht stehen unten im Bildschirm, als Panel wie die Suchergebnisse. Nach „Crop to AOI“ sind „Download full scene“ und „Whole scene“ im Processing-Menü nicht sichtbar (ausgeblendet, nicht gesperrt). Das ist eine Ausnahme von der Leitfaden-Regel „gesperrt mit Grund statt ausblenden“ und wird im Leitfaden (`docs/ui/leitfaden.md`) vermerkt. „Change image“ heißt neu „Back to search results“ (Wortlaut im Lauf festlegen) und öffnet die Suchergebnisse wieder (Otto, 30.11.2026) | offen; nächster UI-Sammellauf |
| UI 5: Suchergebnisse und Layer-Manager | Suchergebnisse erscheinen nie im Layer-Manager, liegen sichtbar immer zuoberst und bleiben ausblendbar (Otto, 30.11.2026) | offen; nächster UI-Sammellauf |

## Neue Punkte nach der Richtung der A-Reihe (Stand 05.12.2026)

Aus der Restliste zu WMS (Otto, 03.12.2026 14:46 bis 14:51: WMS abschließen, Vektoren auf denselben Stand, Schwerpunkt Raster; `adr/0039` §16) und aus den Plänen A4 bis A14 (Doku-Runde 05.12.2026). Die Richtung selbst steht im Projektplan §4 und im Entscheidungslog (Zeile „Richtung der A-Reihe“). Otto hat die Änderung am Backlog dafür ausdrücklich erlaubt (05.12.2026); die Pflegeregel oben bleibt unverändert. Schon eingetragene Punkte sind nicht doppelt aufgenommen: SLD mit GeoServer-Erweiterungen oder `.lyrx`, Hosts `ge.ch` und `gdi.bsh.de`, Bänder mit gemessenem Look, Blöcke eines ruhenden Hosts neu fragen (oben, Stand 01.12.2026).

**Vor dem Abschluss von WMS**

| Punkt | Inhalt | Stand |
|---|---|---|
| Abnahme: Klick ins Bild | Die Nachprobe von A13a (#511, #518, #520) markiert erst im nächsten Harvest, welche WMS abfragbar sind; vorher zeigt ein Klick (A13b, #521) nichts. Danach Kette einmal durchklicken (Otto). Suche und Data catalogue sind abgenommen (05.12.2026) | offen; nach dem nächsten Harvest; Abnahme Otto |
| Prüflauf `a12e-links` nach dem nächsten Harvest | Aus der gespeicherten `block.ps1`; `resolver` muss 0 sein. Dazu `display.json` und `timeouts.txt` auswerten: Zeilen mit `"gateway_error": "timeout"` nach `gateway_host` und `gateway_kind` zählen (Vermutung: Übersichtsbilder mit 512 px, `plans/anzeige/a3b-stichprobe-uebersicht.md` §12) | offen; nach dem nächsten Harvest |

**Vor dem täglichen Harvest auf dem Server (M6)**

| Punkt | Inhalt | Stand |
|---|---|---|
| Takt je Adresse in `gateway` | Viele Hostnamen auf einer Adresse bekommen heute je Name einen eigenen Takt: 23 Brandenburger Hosts `www.geoportal-*.de`, dichteste Minute 147 Anfragen (A13 F13, `docs/go-live.md` V7) | Plan-Session (Stufe C) am 05.12.2026 gestartet; Bau spätestens vor H8 |
| Freigabe der Anzeige auf dem Server | Wer gibt dort `decision: approved` frei: nach den Regeln aus M5-67 automatisch oder weiter Otto? (`docs/go-live.md` V6; Empfehlung M6-Chat: nach Regeln wie lokal) | offen; mit dem M6-Chat klären, vor H8 |
| `robots.txt` beim Namenswechsel | Die Prüfung soll auch Gruppen für das alte Token beachten (EarthX → MuninEarth), weil der lokale Harvest heute ein anderes Token sendet. Folgeaufgabe aus M6-11 Q1 (`plans/m6/m6-11-ausgehende-ip.md` §7f, §9); betrifft den Code von A3b und `gateway` | offen; Stufe B |
| Aufträge des `worker` an `hosts.yaml` binden | Ausschnitte und Berechnungen lesen heute ohne Grenze je Host und ohne Abstand (bis 6 Verbindungen je Host und Auftrag); vor dem öffentlichen Betrieb (`plans/m6/m6-11-ausgehende-ip.md` §7c, §9) | offen; vor dem öffentlichen Betrieb |
| Sofortsperre eines Hosts | Es gibt keinen Schalter, der einen Host für alle Abrufe sperrt; `blocked.yaml` blendet nur Einträge aus, `hosts.yaml` wirkt mit bis zu 300 s Abstand (`plans/m6/m6-11-ausgehende-ip.md` §9) | offen |

**WMS: bewusst liegen gelassen (nur auf Wunsch oder bei Fehlern)**

| Punkt | Inhalt | Stand |
|---|---|---|
| WMTS | 52 Dienste warten, meist ohne EPSG:3857 (Harvest 01.12.2026); A13c (Klick bei WMTS) ruht | ruht |
| A11 Umprojektion | 153 Dienste ohne EPSG:3857, davon 110 mit EPSG:2056 (Schweiz); K1/K2: 152 von 1 880, unter der Schwelle von `adr/0039` §4.1. Folge: In der Schweiz (z. B. Fribourg) gibt es heute kaum WMS-Treffer, was Otto am 05.12.2026 als richtig bestätigt hat | bewusst liegen gelassen |
| PNG-Export der WMS-Ansicht | Mit Quellenangabe, nur für Lizenzen, die es erlauben (nicht K5); nicht beauftragt | nur auf Wunsch |
| `display` zusammen mit `q` | Textsuche plus WMS-Filter als eigener kleiner PR (A12a-F1 = 1); bis dahin `400` | später |
| Grenzen von A12b | „Zoom to layer“ über den Antimeridian; kein Test für die Lage der Ansicht über „Search results“ in `MapView` | später |
| Neu-Messung der Suche | Ab 10 000 sichtbaren Kartenbildern oder rund 300 000 veröffentlichten Einträgen (Deutschland heute 160 ms mit Seq Scan über rund 91 000 Einträge, `a12a-index`) | beobachten |
| Regel für „Source“ über den End-Host | Statt einer Liste von Auflösern eine Regel über den End-Host der Linkprüfung (z. B. alles, was bei `gdk.gdi-de.org` endet); Grundlage `redirects.csv` aus `a12e-links` | später |
| Unerreichbare Hosts beim Anbieter | `geodaten.statistik.rlp.de` (TLS, `robots.txt` nicht lesbar) und `mdi.niedersachsen.de` (503); beim Anbieter, nicht bei uns | bewusst liegen gelassen |
| GetFeatureInfo | 42 Exceptions im Bestand (40 von `sh.xplanboxcloud.dataport.de`), 16 Blöcke mit GetFeatureInfo auf anderem Host (A13a F16 = 3: nichts bauen, nur gezählt); zeigt der volle Harvest Ausnahmen bei vielen Hosts, wird Code und Fassung zählen nachgeholt | beobachten |
| `ckan.py` merkt die Lizenz je Ressource | Aus A2a F8 = 1: 5 489 wartende Kartendienste bei govdata mit gemischter Lizenz bleiben bis dahin gesperrt (`adr/0039` §14, `plans/anzeige/a2a-lizenzregeln.md` §9) | offen; Stufe B; Otto plant |

**Kleinkram und Test-Wackler aus derselben Arbeit**

| Punkt | Inhalt | Stand |
|---|---|---|
| Trefferliste der Szenen scrollt | Widerspruch zum Leitfaden (kein Panel scrollt); Seiten wie bei „WMS“ (`plans/anzeige/a12-anzeige-in-der-suche.md` §12). Die Session hat es bewusst nicht eingetragen | offen; eigene kleine UI-Aufgabe |
| `local-check.ps1` bei gemergtem PR | `gh pr checkout` scheitert, wenn der Branch nach dem Merge gelöscht ist (`couldn't find remote ref`); Notlösung am 02.12.2026: gespeicherte `block.ps1` direkt ausführen. Fällt der Checkout weg, den Block aus dem Plan auf `main` nehmen, mit Hinweis im Kopf der Ausgabe | erledigt (A18, 08.12.2026): gemergter PR nimmt den Block von `origin/main` ohne Checkout; `docs/lokale-pruefung.md` nachgeführt |
| Zombie-Container bei `docker compose up` | Am 02.12.2026 verhinderte ein Zombie-Container das Neuerstellen („PID … is zombie and can not be killed“); gelöst mit `docker compose down`, `wsl --shutdown`, Docker Desktop neu. Docker rät zu `--init`: prüfen, welche Dienste `init: true` brauchen, zusammen mit „Container laufen als root“ (oben) | offen |
| Test-Wackler: Name der Test-Datenbank | `test_startup` und die API-Tests bekommen in dieser Reihenfolge denselben Namen für die Test-Datenbank (auch auf `main`, 83 Fehler); in der CI ist die Reihenfolge anders, deshalb grün. Zusammen mit dem Wackler `test_display_check.py` (oben) | offen; Stufe A |
| Test-Wackler: geteilte Daten | Tests dürfen geteilte Daten (Regionen) nicht umschreiben: Tests von `test_display_search_area.py` löschten Regionen (Fremdschlüssel `earthx_municipality_canton_fkey`), behoben in #507 (A12e) | behoben; Regel für neue Tests |
| Test-Wackler: `test_deploy_release.py` | Einmal rot in der CI (`test_the_owner_of_the_images_is_the_owner_of_the_repository_in_lower_case`, „s3-jobs/secret_key: form“, 1 Problem in 37 Prüfungen), danach grün. Nicht reproduziert (60 Läufe); alle Werte der Fixtures sind jetzt fest (#504). **Tritt er wieder auf: das Log des roten Jobs sofort sichern („View raw logs“), bevor ein Re-run es ersetzt** | behoben (#504, gemergt 02.12.2026); Wiedervorlage bei Wiederkehr |

## Verworfen bzw. nur bei Bedarf

- Zarr im Viewer generell durch COG ersetzen (Daten umwandeln): nein. Davon getrennt steht Punkt 15 (Zarr-Datensatz als Doppel entfernen). Jeder Datensatz bleibt bei seiner Quelle. Nur falls Zarr im Viewer langsam auffällt, folgt eine Messung (Stufe C) zu GeoZarr-Multiscales und Quicklooks.
- „Replace source layer“ für Vorschau und Job-Ergebnis: von Otto entfernt (20.10.2026).
- Knopf zum Kopieren des Methodentexts: von Otto abgelehnt (22.10.2026).
- QGIS-Stildatei (`result.qml`) im Job-ZIP: von Otto verworfen (25.10.2026), weil bei Analyse-Rastern nicht üblich; die Statistik steht als GDAL-Tags in `result.tif` (M4-32).
- Equal Earth (und andere Projektionen außer Mercator/Globe) in der Kartenansicht: von Otto zurückgestellt (27.10.2026); MapLibre kann es nicht, ein Wechsel der Kartenbibliothek lohnt nicht.
- CI bei reinen Plan-Änderungen verkürzen (Filter im Job oder zweiter Workflow): von Otto verworfen (24.10.2026); `.github/` bleibt unverändert.
