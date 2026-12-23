# M6-39 — Ebenen überleben das Neuladen der Seite

**Stand:** 23.12.2026, **Fassung 2: J1–J16 = 1 (Otto, 23.12.2026), J5 mit Ergänzung zu „Sign in“ (§9a).** Noch nichts gebaut.
**Aufgabe:** Auftrag Otto vom 23.12.2026 nach M5-47 H32 = 2 (`docs/plans/m5/m5-47-kacheln-mit-key.md` §7, §9a). Ändert die
Entscheidung vom 28.10.2026 (`docs/plans/nach-m4-backlog.md` Nr. 46: „Ein Neuladen ohne Projekt bleibt wie heute (Auswahl
weg); kein eigenes Wiederherstellen der Sitzung im Browser“) **nur für die Ebenen des Layer-Managers**. Stufe B: erst
Antworten, dann höchstens zwei Bau-PRs (§7). Basis `main` nach dem Merge von #608 (M5-47 PR 2).

**Grundlage:** `docs/ui/leitfaden.md` §4 (Sperren, Raster der Zeile, ⚠ links neben dem Stift), §6 (Apply/Save);
`docs/plans/m6/m6-14-datenschutz.md` §2.2 (P28–P31, E7); `docs/plans/m6/m6-18-login-frontend.md` §2.4, §2.5;
`docs/plans/m4/m4-19-teilen-und-beschreiben.md` (Permalink); `docs/plans/vp3/ui-01-app-rahmen.md` §6.4 (Muster `jobShelf`).

**Belegstufen:** **P** im Quelltext gelesen, **A** eigene Ableitung. In dieser Sitzung nichts gemessen.

## 0. Kurzfassung

- Heute beginnt `layers` nach dem Laden leer; nichts schreibt Ebenen in den Browser [P, `store.ts` `layers: []`].
- **Vorschlag:** Ein Schlüssel `earthx.layers` im `localStorage` mit Formatversion 1 hält jede Ebene als bereinigte Kopie
  ihres `MapLayer`, in der Reihenfolge der Liste. Beim Laden der Seite wird jede Ebene einzeln geprüft und kommt zurück,
  sobald die Datensätze (`/stac/collections`) da sind. Am Konto wird nichts gespeichert; das kommt mit „Projects“ (M7 7h).
- Was nicht mehr zu zeigen ist, bleibt als Zeile mit ⚠ und Grund stehen, wo der Leitfaden das schon so vorsieht
  (abgelaufenes Ergebnis, Key); ein Datensatz, den es nicht mehr gibt, und ein gelöschter Job fallen weg, wie heute in
  der laufenden Sitzung.
- Keine Keys, keine Werte von Secrets, keine signierten Adressen im Speicher. Die AOI nur bei Ebenen, die ohne sie nicht
  stimmen (Zuschnitt), mit Frist.

## 1. Befund am Code [P]

### 1.1 Was eine Ebene ist (`frontend/src/layers.ts`)

| Art | `derived` | Was sie trägt | Was nach dem Neuladen fehlt |
|---|---|---|---|
| Szenen eines Datensatzes: Quicklook | — | `overlays[].kind = 'image'`: Adresse des Quicklooks bei der Quelle, `coords`, `nodataMax`, `clipRings` (AOI in Pixeln des Bildes) | nichts, die Adresse ist die der Quelle |
| Szenen: volle Auflösung, Zuschnitt, Stitch, Index | — | `overlays[].kind = 'raster'`: Kachel-Vorlage der eigenen `api` (`/collections/…/tiles/…`, mit `/keyed/` bei Key), `restore` mit `downloaded` (je Szene Vorlage, Asset, Bounds), `appliedRender` (Band, Index, Colormap, Bereich), `aoi`, `cropToAoi`, `itemIds`, `groupItemIds`, `datasetId` | die Zuordnung Ebene → AOI für den Zuschnitt im Browser (`aoiClip.ts`: Register nach Identität des Objekts, nur im Speicher) |
| Mosaik (Zeitschritt) | — | Kachel-Vorlage mit der Kennung einer **Auswahl** beim tiler | die Liste, aus der `mosaicSelection.ts` eine abgelaufene Auswahl (7 Tage, `410`) neu anlegt: nur im Speicher |
| Ergebnis eines Jobs | `result` | `result.jobID`, `expires`, `expired`, `deleted`, Look (`band`, `percent`, `stats`, `preset`, `look` …), Kachel-Vorlage des Ergebnisses | nichts; Ablauf und Löschung prüft der Store schon heute laufend (`expireResultLayers`, `syncDeletedResults`) |
| Vorschau des Processing-Panels | `preview` | Kachel der Operator-Vorschau | das Panel mit dem Entwurf, zu dem sie gehört |
| Gelistete Einträge | `map_image`, `vector`, `listed_raster` | `entryId`, Kachel- bzw. Bildadresse auf der eigenen Route, Legende, Stil (`vector`: `null`, bis `api` antwortet) | Stil und Legende: kommen neu von `api` |
| Datensatz mit Key | — (wie Szenen) | Vorlage unter `/keyed/`; der Key selbst liegt am Konto (`HttpOnly`-Cookie, M5-45), **nie** in der Ebene | ⚠ hängt an `GET /keys` (M5-47 PR 2) |

Dazu je Ebene `name`, `visible`, `opacity`, `date`, `note`, `saved` (ungespeicherte Änderung, solange die Einstellungen
offen sind). Die Reihenfolge ist die des Arrays (oben = oben auf der Karte).

### 1.2 Was schon im Browser liegt

- `earthx.processing.manager` bzw. `.account`: Jobs mit **Kopie des Auftrags samt Fläche** (M6-14 P29, Frist E7: 30 Tage
  nach Ablauf). Muster für Format, Version, Teilschreiben und vollen Speicher: `jobShelf.ts`.
- `earthx.mapimages`, `earthx.wms`, `earthx.datasets`: Kennungen und Titel (P28).
- `earthx.permalinks`: Löschschlüssel (P30). Der Permalink selbst hält Auftrag und Ansicht, **keine Ebenen** (M4-19).
- `earthx.processing.signInDraft` (`sessionStorage`): ein vollständiger Auftrag über „Sign in“.

### 1.3 Nebenbefunde

- `m6-18-login-frontend.md` Z. 86 sagt, der `localStorage` halte schon „Layer, letzte AOI“. Das stimmt nicht: weder
  Ebenen noch `lastAoi` werden gespeichert. Wird mit Bau-PR 2 berichtigt (Nachtrag dort, Satz unverändert lassen).
- Heute verliert auch **„Sign in“** alle Ebenen, weil die Seite zum IdP geht und neu lädt. M6-39 behebt das mit.

## 2. Was gespeichert wird (Entwurf)

- **Je Ebene:** die Felder aus §1.1, ohne die in §2.1. `saved` wird vor dem Schreiben angewendet: gespeichert ist immer
  der **gespeicherte** Stand (nach „Save“), nie ein nur mit „Apply“ gezeichneter (Leitfaden §6: ohne „Save“ gibt das
  Schließen den gespeicherten Layer zurück; ein Neuladen ist ein Schließen). J3.
- **Je Liste:** Reihenfolge; dazu nichts anderes (keine offene Ansicht, keine Suche, kein Panel, keine Auswahl, kein
  Kartenausschnitt). J2.
- **Mosaik:** zusätzlich die Liste der Auswahl (Datensatz, Assets, sortierte Szenen-IDs), damit `mosaicSelection.ts`
  nach dem Laden eine abgelaufene Auswahl wieder anlegen kann.

### 2.1 Was nie gespeichert wird

- Keys, Werte von Secrets, Cookies, Löschschlüssel (die bleiben in `earthx.permalinks`).
- Adressen mit Signatur oder Token in der Query (etwa `X-Amz-Signature`, `sig`, `se`, `token`): eine solche Ebene wird
  ohne diese Adresse gespeichert und beim Laden aus dem Item neu gebaut, oder gar nicht (J9).
- `data:`- und `blob:`-Adressen (das bearbeitete Quicklook-Bild entsteht beim Laden neu aus der Adresse der Quelle).
- Statistiken einer AOI sind Zahlen ohne Ort und dürfen bleiben (`result.stats`).

## 3. Wo gespeichert wird

- **Browser** (`localStorage`, Schlüssel `earthx.layers`), unter `accounts` getrennt je Konto in `earthx.layers.account`
  und beim „Sign out“ geleert, wie die Jobliste (M6-18 §2.5). J4, J5. Beim „Sign in“ wandern die Ebenen aus
  `earthx.layers` nach `earthx.layers.account` (§9a, J5).
- **Nicht am Konto.** Ein Speicher am Server bräuchte eine Tabelle in `identity` oder `jobs`, „Export my data“ und
  „Delete account“ müssten ihn mitnehmen, dazu Kontingent und Datenschutz-Zeile K-Nummer; das ist der Kern von
  „Projects“ (M7 7h, Backlog 46). **Verhältnis zu „Projects“:** Das Format aus §4 wird so gebaut, dass ein Projekt später
  genau diese Liste übernehmen kann (dieselbe Prüfung beim Laden). Wird ein Projekt geöffnet, ersetzt es die Ebenen; die
  Ebenen ohne Projekt bleiben der Stand „kein Projekt“.
- **Permalink:** unverändert, ohne Ebenen. Öffnet jemand einen Permalink, kommen seine Auswahl und sein Auftrag wie heute
  dazu, die gespeicherten Ebenen bleiben darunter stehen (J6). Ebenen in den Permalink aufzunehmen ist eine eigene
  Aufgabe (Backend-Modell, Frist 30 Tage, Ebenen fremder Jobs).

## 4. Format, Größe, Version, Rückweg

```text
earthx.layers = { "v": 1, "saved": "<ISO-Zeit>", "layers": [ <Ebene>, … ] }   // oben zuerst
```

- **Schreiben:** nach jeder Änderung von `layers`, gebündelt (höchstens einmal je 500 ms, und beim `pagehide`). Ist
  Speicher gesperrt oder voll (`setItem` wirft), arbeitet die Seite weiter wie heute und sagt es einmal in der
  Statuszeile: „This browser does not keep your layers.“ (J10).
- **Größe:** höchstens **256 KiB** für den Schlüssel [A: eine Ebene mit 50 Szenen sind rund 15–20 KiB, der Speicher hat
  rund 5 MiB je Herkunft, die Jobliste nimmt bis 64 KiB je Auftrag]. Passt die Liste nicht, fallen die **untersten**
  Ebenen aus dem Speicher (nicht aus der Liste), die Meldung nennt die Zahl: „3 layers are not kept after a reload.“ (J10).
- **Version:** `v` ist eine ganze Zahl. Ein höheres `v` als bekannt (neuerer Stand in einem anderen Tab) wird nicht
  überschrieben, die Seite arbeitet im Speicher. Ein älteres `v` wird beim Lesen angehoben (Funktion je Schritt, Test je
  Schritt), wie `recipeUpgrade.ts`.
- **Kaputter Stand:** kein JSON oder kein Objekt → Schlüssel wird beim nächsten Schreiben ersetzt, keine Ebene kommt
  zurück. Jede Ebene wird **einzeln** geprüft (Typen, Längen, Zahlen endlich, Bounds im Bereich, Kachel-Vorlage nur
  relativ zur eigenen `api` oder `https://`, keine fremden Schemata); eine fehlerhafte fällt weg, die anderen bleiben.
  Sind beim Laden Ebenen weggefallen, sagt die Statuszeile einmal „Some layers could not be restored.“ (J11).
- **Mehrere Tabs:** jeder Tab hat seine Liste; der zuletzt schreibende gewinnt. Kein Abgleich über das `storage`-Ereignis
  (J12).
- **Beim Laden:** erst wenn `/stac/collections` geantwortet hat (wie `earthx.datasets`); vorher zeigt der Layer-Manager
  die Liste noch nicht. Keine Ebene lädt eine Kachel, bevor sie geprüft ist (§5).

## 5. Was beim Laden mit Ebenen geschieht, die nicht mehr gehen

| Fall | Erkannt an | Verhalten (Vorschlag) |
|---|---|---|
| Ergebnis abgelaufen | `result.expires` (bestehende Regel, eine Minute vorher) | bleibt als Zeile mit ⚠ „Expired: start the job again“, Download und ＋ fehlen, wie in der laufenden Sitzung |
| Job gelöscht, noch wiederherstellbar | Jobliste (`deletedUntil`) | gesperrt mit „Job deleted: restore it first“, wie heute |
| Job gelöscht und Frist vorbei, oder dem Server unbekannt (`404`) | Jobliste bzw. Antwort | fällt weg, wie heute in `syncDeletedResults` |
| Ergebnis eines Jobs, den dieser Browser nicht kennt (andere Konto-Liste, Jobliste geleert) | fehlt in der Jobliste | fällt weg (J8) |
| Datensatz gibt es nicht mehr (unbekannt oder `RETIRED`) | fehlt in `/stac/collections` | fällt weg, Meldung „Some layers could not be restored.“ (J7) |
| Gelisteter Eintrag gibt es nicht mehr | `entryId` fehlt in den Einträgen | fällt weg, wie oben |
| Key fehlt, abgelehnt, abgelaufen | `GET /keys` (M5-47 PR 2) | bleibt; ⚠ links neben dem Stift mit den Tooltips aus M5-47 §9a, Kacheln gesperrt; vor der Antwort von `/keys` kein ⚠ und keine Kachel |
| Abgemeldet, Datensatz mit Key | `/keys` ohne Konto | wie „No key“ |
| Mosaik-Auswahl abgelaufen (`410`) | Kachel bzw. TileJSON | wird aus der gespeicherten Liste neu angelegt (§2) |
| Szene der Quelle nicht mehr da (`404` der Kachel) | Kachel | bestehende Fehleranzeige der Kachel; die Ebene bleibt (J7) |
| Vorschau des Processing-Panels | `derived = 'preview'` | wird **nicht** gespeichert (J1) |

## 6. Fragen an Otto

**Beantwortet:** J1–J16 = 1 (Otto, 23.12.2026), J5 mit Ergänzung (§9a).

**J1 — Welche Arten von Ebenen?**
1. Alle aus §1.1 außer der Vorschau des Processing-Panels (die gehört zum offenen Entwurf, der nach dem Laden fehlt)
   **(Empfehlung)**
2. Alle, auch die Vorschau
3. Nur Ergebnisse und gelistete Einträge (klein, ohne AOI)

**J2 — Was je Ebene und Liste?**
1. Reihenfolge, Name, Sichtbarkeit, Deckkraft, Band, Index, Colormap, Bereich (auch in Perzentilen), Look; nicht, ob die
   Legende auf- oder zugeklappt ist, und sonst nichts vom Arbeitsstand (keine Ansicht, Suche, Auswahl, Kartenausschnitt) **(Empfehlung)**
2. Dazu der Kartenausschnitt
3. Dazu die offene Ansicht und die Suche (das wäre „Projects“ ohne Projekt)

**J3 — Gespeichert oder gezeichnet?**
1. Der gespeicherte Stand (nach „Save“); was nur mit „Apply“ gezeichnet war, geht beim Neuladen wie beim Schließen
   **(Empfehlung)**
2. Der gezeichnete Stand

**J4 — Wo?**
1. Nur im Browser (`localStorage`); am Konto erst mit „Projects“ (M7 7h) **(Empfehlung)**
2. Am Konto, im Browser nur als Zwischenstand
3. An beiden Orten mit Abgleich

**J5 — Konten und „Sign out“?**
1. Unter `accounts` ein eigener Schlüssel `earthx.layers.account`, beim „Sign out“ geleert; abgemeldet und unter `locked`
   `earthx.layers` (wie die Jobliste, M6-18 §2.5) **(Empfehlung)**
2. Ein Schlüssel für alle; „Sign out“ lässt die Ebenen stehen
3. Ein Schlüssel; „Sign out“ leert ihn

**J6 — Permalink öffnen bei gespeicherten Ebenen?**
1. Der Permalink kommt wie heute dazu, die Ebenen bleiben **(Empfehlung)**
2. Der Permalink ersetzt die Ebenen (sie gehen verloren)
3. Ebenen auch im Permalink (eigene Aufgabe mit Backend)

**J7 — Datensatz oder Eintrag gibt es nicht mehr; Szene weg?**
1. Ebene eines fehlenden Datensatzes oder Eintrags fällt weg, eine Meldung in der Statuszeile; fehlt nur eine Szene
   (`404` der Kachel), bleibt die Ebene mit der bestehenden Kachel-Fehleranzeige **(Empfehlung)**
2. Ebene bleibt als Zeile mit ⚠ „Dataset no longer available“ und „Remove“ als einzigem Knopf
3. Still wegfallen, ohne Meldung

**J8 — Ergebnis eines Jobs, den die Jobliste dieses Browsers nicht kennt?**
1. Fällt weg (ohne Eintrag in der Jobliste gibt es weder Frist noch Löschung zu prüfen) **(Empfehlung)**
2. Bleibt; die Seite fragt den Status beim Server (`GET /processing/jobs/{id}`) und behandelt ihn wie die übrigen

**J9 — Adressen mit Signatur (etwa Quicklooks einer Quelle mit Token)?**
1. Nicht speichern; die Ebene wird beim Laden aus dem Item der Quelle neu gebaut (eine Anfrage je Ebene an die
   Suche über `api`); gelingt das nicht, fällt sie weg **(Empfehlung)**
2. Solche Ebenen gar nicht speichern
3. Die Adresse samt Signatur speichern (widerspricht §2.1)

**J10 — Voller oder gesperrter Speicher?**
1. Höchstgrenze 256 KiB; was nicht passt, sind die untersten Ebenen, und die Statuszeile sagt einmal „<n> layers are not
   kept after a reload.“ bzw. „This browser does not keep your layers.“ **(Empfehlung)**
2. Grenze nach Zahl (etwa 30 Ebenen), sonst wie 1
3. Ohne eigene Grenze, nur Fehler des Browsers abfangen

**J11 — Kaputter Stand oder fremde Version?**
1. Jede Ebene einzeln prüfen; fehlerhafte fallen weg mit einer Meldung „Some layers could not be restored.“; kein JSON →
   ersetzen; höhere Version → nicht überschreiben, Seite arbeitet im Speicher **(Empfehlung)**
2. Bei einem Fehler alles verwerfen
3. Wie 1, ohne Meldung

**J12 — Mehrere Tabs?**
1. Jeder Tab seine Liste, zuletzt schreibender gewinnt; kein Abgleich **(Empfehlung)**
2. Abgleich über das `storage`-Ereignis (die anderen Tabs übernehmen die Liste)
3. Vereinigung wie bei der Jobliste (entfernte Ebenen kämen zurück)

**J13 — AOI im Speicher?** Eine Zuschnitt-Ebene braucht die AOI für den Zuschnitt im Browser, den Download und
„Process layer“; ein Quicklook auf die AOI zugeschnitten trägt sie als Pixelringe.
1. Gespeichert nur bei Ebenen, die sie brauchen (`cropToAoi`, `clipRings`, Download mit Fläche), **gerundet auf
   6 Nachkommastellen**; ohne Zuschnitt nie. Frist: 30 Tage ohne Öffnen der Seite, dann fällt die ganze Liste weg (wie
   E7). Neue Zeile P37 in M6-14 §2.2 **(Empfehlung)**
2. Nie die AOI; Zuschnitt-Ebenen kommen ohne Zuschnitt (ganze Szenen) zurück und sagen es im Tooltip
3. Nie die AOI; Zuschnitt-Ebenen werden nicht gespeichert

**J14 — „Clear“ für den gespeicherten Stand?**
1. Kein eigener Knopf: das Entfernen der Ebenen entfernt sie auch aus dem Speicher; „Sign out“ wie J5 **(Empfehlung)**
2. Ein Eintrag in „Settings“: „Forget layers in this browser“

**J15 — Vor der Antwort von `/stac/collections`?**
1. Der Layer-Manager zeigt seinen Leerzustand, danach die Liste; keine Kachel vorher **(Empfehlung)**
2. Die Liste sofort, Kacheln erst nach der Prüfung (Ebenen könnten danach verschwinden)

**J16 — Schnitt in Bau-PRs?**
1. Zwei PRs (§7) **(Empfehlung)**
2. Ein PR (größer als der Richtwert)

## 7. Schnitt (Vorschlag, J16 = 1)

| PR | Branch | Inhalt | Umfang [A] |
|---|---|---|---|
| **PR 1** | `claude/…` dieser Sitzung, von `main` | `layerStore.ts`: Format v1, Bereinigen (§2.1), Prüfen je Ebene, Anheben der Version, Größe, voller und gesperrter Speicher, gebündeltes Schreiben; Laden nach `/stac/collections`; alle Arten aus J1; Mosaik-Liste an `mosaicSelection.ts` übergeben; Zuschnitt-AOI wieder im Register von `aoiClip.ts`; Meldungen der Statuszeile | Code ~300, Tests ~400 |
| **PR 2** | zweiter `claude/`-Branch, von `main` nach dem Merge von PR 1 | Prüfung beim Laden nach §5 (Datensatz, Eintrag, Job unbekannt, signierte Adressen J9), Konto-Schlüssel, Übernahme beim „Sign in“ und „Sign out“ (J5, §9a), Frist (J13), Nachträge: M6-14 §2.2 (P37), Leitfaden §6 (Reload = Schließen), M6-18 Z. 86, Backlog 46 | Code ~200, Tests ~300 |

## 8. Tests (Fehlerfälle, falsche Eingaben, zweckfremde Nutzung)

- Rundreise je Art aus J1: speichern, neu laden, gleiche Liste, gleiche Reihenfolge, gleiche Vorlage und gleicher Look.
- Nur „Apply“: nach dem Laden der gespeicherte Look (J3).
- Kaputt: kein JSON, `null`, Array statt Objekt, `v` als Text, `v` = 2, eine Ebene mit `__proto__`/`constructor`-Feldern,
  `NaN`/`Infinity` in Bounds und Deckkraft, Vorlage mit `javascript:`, `data:`, fremdem Host über `http:`, Adresse mit
  Signatur; jede Ebene fällt einzeln, die übrigen bleiben.
- Speicher gesperrt (Zugriff wirft), voll (`QuotaExceededError`), 257 KiB Liste: untere Ebenen fallen aus dem Speicher,
  nicht aus der Liste; Meldung genau einmal.
- §5 je Zeile, dazu: kein Key, keine Kachel vor `/keys`; nie ein Key, Cookie oder Token im geschriebenen Wert (Test liest
  den Wert und sucht danach).
- AOI: ohne Zuschnitt nie im Wert; mit Zuschnitt gerundet; Frist abgelaufen → Liste leer (J13).
- „Sign out“ leert den Konto-Schlüssel, `earthx.layers` bleibt (J5).
- „Sign in“: Ebenen aus `earthx.layers` hinten an `earthx.layers.account`, Doppelte einmal, Grenze 256 KiB, danach
  `earthx.layers` leer; eine zweite Anmeldung übernimmt nichts doppelt (§9a).
- Lokal nur Vitest der betroffenen Dateien; die volle Suite prüft die CI.

## 9a. Antworten (Otto, 23.12.2026)

**J1–J16 = 1** (Empfehlung), mit dieser Ergänzung:

- **J5, Ergänzung:** Beim „Sign in“ übernimmt die Seite die Ebenen aus `earthx.layers` in `earthx.layers.account`.
  - Sie werden **hinten angehängt**, unter die Ebenen, die das Konto in diesem Browser schon hat.
  - **Doppelte nur einmal:** gleiche Quelle (Datensatz, gelisteter Eintrag oder Job), gleiches Item (dieselben Szenen) und
    gleicher Look; die schon im Konto-Schlüssel stehende bleibt.
  - Die Grenze von 256 KiB gilt wie J10: was nicht passt, sind die untersten, mit derselben Meldung.
  - Danach wird `earthx.layers` geleert.
  - „Sign out“ leert `earthx.layers.account` wie vorgeschlagen.
  - Damit verliert auch „Sign in“ keine Ebenen mehr (Befund §1.3).

## 9. Nicht in M6-39

- Speicher am Konto, „Projects“, Teilen von Ebenen (M7 7h).
- Wiederherstellen von Suche, Ansicht, Auswahl, AOI-Werkzeugen und Panels (bleibt wie am 28.10.2026 entschieden).
- Eigene Dateien als Ebene (Backlog 46, Stufe 1, M7).
