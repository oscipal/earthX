# M6-39 — Ebenen überleben das Neuladen der Seite

**Stand:** 23.12.2026, **Fassung 2: J1–J16 = 1 (Otto, 23.12.2026), J5 mit Ergänzung zu „Sign in“ (§9a); Fassung 3: PR 1 gebaut ([#615](https://github.com/oscipal/earthX/pull/615), §10); Fassung 4: Auslegungen 1 und 3 bestätigt, Bindung des Konto-Schlüssels für PR 2 (Otto, 24.12.2026, §9a).**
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

## 7. Schnitt (J16 = 1; J5 und J13 aus PR 2 nach PR 1 vorgezogen, damit von der ersten gespeicherten Ebene an Konto und Frist gelten)

| PR | Branch | Inhalt | Umfang [A] |
|---|---|---|---|
| **PR 1** | `claude/m6-39-layers-reload-1`, von `main` | `layerStore.ts`: Format v1, Bereinigen (§2.1), Prüfen je Ebene, Größe, voller und gesperrter Speicher, gebündeltes Schreiben; Laden nach `/stac/collections` und der ersten Antwort zum Konto; alle Arten aus J1; Mosaik-Liste an `mosaicSelection.ts`; Konto-Schlüssel, Übernahme beim „Sign in“ und „Sign out“ (J5, §9a); AOI gerundet und Frist (J13); Meldungen der Statuszeile; Nachträge M6-14 P37 und Leitfaden §6 | gebaut (§10) |
| **PR 2** | `claude/m6-39-layers-reload-2`, von `main` nach dem Merge von PR 1 | ⚠ für nicht gespeicherte Ebenen und Berichtigung §10.4 (§9a, Nachtrag 26.12.2026); Prüfung beim Laden nach §5 (Datensatz, Eintrag, Job unbekannt, signierte Adressen J9 aus dem Item neu bauen statt weglassen); Bindung von `earthx.layers.account` an eine zufällige Kennung des Kontos aus `GET /account` (Spalte in `identity`, Migration; §9a, Nachtrag 24.12.2026), mit Test und Browser-Schritt; AOI und Parameter der letzten Suche speichern, Suche beim Laden neu (§9a, Nachtrag 25.12.2026), mit Tests und Browser-Schritt; Nachträge M6-18 Z. 86, Backlog 46 | gebaut (§11) |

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

**Nachtrag (Otto, 24.12.2026, zu PR 1 #615):**

- **Auslegungen §10.2 Nr. 1 und Nr. 3 gelten so:** „Sign out“ nimmt die Ebenen auch von der Seite. Ohne Bindung (Nr. 3)
  gilt das nur bis PR 2.
- **Bindung des Konto-Schlüssels, Bau in PR 2:**
  - Das Konto bekommt eine eigene **zufällige Kennung**, nur für diesen Zweck. Es ist weder die E-Mail noch das `sub` von
    Keycloak. `GET /account` liefert sie.
  - Die Seite speichert sie mit `earthx.layers.account`.
  - Passt sie beim Laden nicht zum angemeldeten Konto, wird die Liste **verworfen und nicht gezeigt**. Es kommt keine
    Meldung, die etwas über den Inhalt sagt.
  - Dazu ein Test und ein Browser-Schritt in PR 2.

**Nachtrag (Otto, 25.12.2026), Änderung zu J2 und J13, Bau in PR 2:**

- Zusätzlich zu den Ebenen werden gespeichert:
  - die **AOI** („Search area“);
  - die **Parameter der letzten Suche**: Datensatz, Zeitraum, Filter.
- Beim Laden **läuft die Suche neu**. Die Treffer selbst werden nicht gespeichert.
- Die AOI wird damit **immer** gespeichert, nicht nur bei Ebenen mit Zuschnitt:
  - gerundet wie bei den Ebenen (J13), Frist 30 Tage wie J13;
  - unter Konten im Konto-Schlüssel und an die Kennung des Kontos gebunden wie die Ebenen (Nachtrag 24.12.2026).
- Gilt ab PR 2. In PR 1 bleibt es bei J13: AOI nur bei Ebenen mit Zuschnitt.

**Nachtrag (Otto, 25.12.2026, zu PR 1 #615, Teil A, zweiter Lauf):**

- Eine wiederhergestellte Ebene muss **ohne Suche voll bearbeitbar** sein (Band, Colormap, „Process“).
  - Die Seite holt dafür die Angaben des Items selbst nach, über `api`; nichts Signiertes wird gespeichert (J9).
  - Gebaut in PR 1, mit Test und Browser-Schritt (§10.3b, R2a).
- Ohne Konten (`/account` mit `404`) muss Processing wie bisher gehen.

**Nachtrag (Otto, 26.12.2026, Teil A und B von PR 1 grün, #615 gemergt), Bau in PR 2:**

- **§10.4 berichtigen:** Die Seite schreibt bei `pagehide` ihren Stand zurück. Jede Änderung im `localStorage` (R3, R4,
  R12) nur mit geschlossenen Tabs der App, in einem Tab mit `/favicon.svg` derselben Adresse, dann die App neu öffnen.
  R11/R12 über einen Zwischenschlüssel statt Kopieren. R5 mit halbierten Stücken bis 1 Zeichen füllen.
- **⚠ für Ebenen, die nicht gespeichert werden** (Speicher voll oder gesperrt, J10), links neben dem Stift:
  - „Not kept after a reload – this browser's storage is full“ bzw.
  - „Not kept after a reload – this browser does not keep layers“.
  - Ein anderes ⚠ (abgelaufenes Ergebnis, Key) hat Vorrang; der Satz zum Speicher kommt dann als zweite Zeile in den
    Tooltip. Die Statuszeile bleibt. Leitfaden und Test nachziehen.

## 9. Nicht in M6-39

- Speicher am Konto, „Projects“, Teilen von Ebenen (M7 7h).
- Wiederherstellen von Ansicht, Auswahl, AOI-Werkzeugen und Panels (bleibt wie am 28.10.2026 entschieden). AOI und
  Parameter der letzten Suche kommen seit PR 2 zurück (§9a, Nachtrag 25.12.2026).
- Eigene Dateien als Ebene (Backlog 46, Stufe 1, M7).

## 10. Stand PR 1 (23.12.2026, [#615](https://github.com/oscipal/earthX/pull/615))

### 10.1 Gebaut

- `frontend/src/layerStore.ts`: Lesen, Prüfen, Bereinigen und Schreiben; `keptLayers.ts` hängt es an den Store;
  `App.tsx` startet es nach den Datensätzen und der ersten Antwort zum Konto; `accountStore.ts` leert bei „Sign out“
  und „Delete account“; vor „Sign in“ wird geschrieben, was noch wartet.
- `store.ts`: `restoreKeptLayers` (unter die Ebenen der Seite; eine Vektor-Ebene ohne Stil und ein gelistetes Raster ohne
  Legende fragen neu) und `clearLayers`.
- `mosaicSelection.ts`: `selectionListOf`, `adoptSelectionList`; eine gespeicherte Ebene bringt die Liste ihrer Auswahl
  mit, ein `410` wird danach wie sonst erneuert.
- **Was schon die laufende Sitzung tut und nach dem Laden greift [P]:** abgelaufenes Ergebnis (`expireResultLayers`),
  gelöschter Job (`syncDeletedResults` über die Jobliste), ⚠ eines Keys (`keyLayerNote` nach `GET /keys`).

### 10.2 Auslegungen (gelten, bis Otto widerspricht)

1. **„Sign out“ nimmt die Ebenen auch von der Seite** (bestätigt, Otto 24.12.2026), nicht nur aus dem Schlüssel, wie die Jobliste des Kontos (M6-18
   §2.5). Sonst schriebe die Seite sie danach in `earthx.layers`, und der nächste Nutzer dieses Browsers hätte sie.
2. **Abgelaufene Sitzung ohne „Sign out“** (`sessionLost`): Die Ebenen bleiben und werden weiter in den Konto-Schlüssel
   geschrieben; die nächste Anmeldung findet sie dort.
3. **Der Konto-Schlüssel kennt das Konto in PR 1 noch nicht.** Ein zweites Konto nach dem ersten ohne „Sign out“ sähe
   dessen Ebenen. **Otto, 24.12.2026:** gilt so bis PR 2. PR 2 bindet den Schlüssel an eine eigene zufällige Kennung des
   Kontos aus `GET /account`; passt sie nicht, wird die Liste verworfen (§9a, Nachtrag).
4. **Frist (J13):** gezählt ab dem letzten Schreiben; jedes Laden der Seite schreibt einmal.
5. **Zwei Ebenen gleicher Kennung beim „Sign in“:** die aus dem Browser bekommt ein `r` angehängt.

### 10.3 Läufe in der Sitzung

- Vitest: `layerStore.test.ts`, `keptLayers.test.ts`, `accountStore.test.ts`, dazu `mosaicSelection.test.ts`,
  `store.test.ts`, `AppRail.test.tsx`, `AppTopBar.test.tsx`, `ResultsDock.test.tsx`, `mapEdges.test.tsx`,
  `components/StatusBar.test.tsx`, `uiRules.test.ts`: alle grün. `npm run lint`, `npx tsc -b --pretty false`: ohne Befund.
  Die volle Suite prüft die CI.

### 10.3a Teil A, erster Lauf (Otto, 24.12.2026): rot

- **Befund:** Es entstand nie `earthx.layers`, nach F5 waren keine Ebenen da. `GET /account` antwortete im Stack ohne
  Konten mit `404`, und das mehrfach.
- **Ursache [M, in der Sitzung nachgestellt]:** nicht das Konto. Bei `404`, `401`, `5xx` und Netzfehler ist der Store
  des Kontos schon nach der ersten Antwort fertig, und die Seite speichert in `earthx.layers`.
  - Verworfen wurden die Ebenen selbst: Bei einem Zuschnitt auf die AOI im Browser trägt die Kachel-Adresse die Form
    `earthx-clip://<Schlüssel>/…`. Der Schlüssel lebt nur in der Seite, und die Prüfung lässt kein fremdes Schema zu.
  - Damit fiel jede Ebene mit Zuschnitt weg, und ohne eine andere Ebene blieb der Schlüssel leer.
  - Die Testebenen von PR 1 hatten keinen Zuschnitt.
  - Gefunden mit einer Prüfung aller Ebenen, die die Tests des Stores mit echten Aktionen bauen. Danach scheitert keine
    mehr; es scheitern nur noch Testebenen, die von Hand und unvollständig gebaut sind.
- **Behoben:**
  - Die Adresse wird ohne Zuschnitt gespeichert, dazu die Plätze der zugeschnittenen Kacheln (`clipped`).
  - Beim Laden wird sie wieder auf die AOI der Ebene zugeschnitten. Eine zugeschnittene Ebene behält dafür ihre AOI.
  - Beim „Sign in“ gelten zwei solche Ebenen als gleich, auch wenn ihr Schlüssel ein anderer ist.
- **`/account` mehrfach:** In `npm run dev` läuft React im StrictMode, der jeden Effekt zweimal startet. Jetzt fragt
  die Seite einmal je Laden; im Build war es schon einmal. Danach fragt sie nur bei einem Fokus des Fensters wieder,
  und nur ohne Antwort (frühestens nach 60 s), nie bei `404`.
- **`vite.config.ts`:** leitet `/account` an `api` weiter (seit M6-18). Die `404` kommen von `api` ohne Konten, wie
  gewollt.
- **Tests:** `404`, `401`, `503` und Netzfehler, je bis zum Schreiben in `earthx.layers`; dazu Rundreise, AOI, Ebene
  ohne AOI und „Sign in“ für eine zugeschnittene Ebene.
- **In der Sitzung im Browser:** Vite-Dev-Server mit StrictMode, `/account` mit `404`, `401` und `503`. Eine Ebene mit
  Zuschnitt steht danach in `earthx.layers` und kommt nach F5 zurück; `/account` lief einmal je Laden.

### 10.3b Teil A, zweiter Lauf (Otto, 25.12.2026): zwei Befunde

- **Befund 2, Band und Colormap erst nach einer Suche [M, in der Sitzung nachgestellt]:**
  - Die Ansicht einer Ebene liest Bänder und Standardbild aus den Items, und die kennt die Seite nur aus der Suche.
    Nach F5 gibt es keine Suche; „Band“ hatte einen einzigen, gesperrten Eintrag.
  - Behoben: Wählt man eine Ebene, holt die Seite die Items, die keine Suche hält, einzeln über `api`
    (`/stac/collections/<Datensatz>/items/<Item>`). Sie liegen in `layerScenes` getrennt von den Suchergebnissen; die
    Liste der Treffer bleibt leer.
  - Jedes Item wird höchstens einmal je Laden geholt, nach einem Netzfehler noch einmal. Ein Item, das der Katalog nicht
    mehr hat, fehlt, ohne Meldung.
  - Gespeichert wird davon nichts.
  - Das hilft auch in der laufenden Sitzung bei einer Ebene aus einer früheren Suche.
- **Befund 1, „Process“ gesperrt [M, nicht nachgestellt]:**
  - In der Nachstellung mit `/account` = `404` (Stufe locked), Sentinel-2 und der Beschreibung der Operatoren aus den
    Fixtures sind „Process“ der Ebene und der Ansicht frei, und das Panel öffnet.
  - Bei `404` gilt kein Konto; `accountBlock` sperrt nur bei `signedOut` (`401`) und bei angemeldeten Konten.
  - Gesperrt ist im offenen Panel nur „Start job“ mit „Choose at least one band for the output.“, bis ein Band gewählt
    ist, wie vor M6-39.
  - Test: `off` und `unknown` sperren „Process“ einer wiederhergestellten Ebene nicht.
  - Offen: Ottos Tooltip-Text. Steht dort etwas anderes, ist das ein eigener Befund.

### 10.4 Browser-Schritte für Otto

Rückmeldung je Schritt: `R<n>: ok` oder `R<n>: FEHLER <Kurzfassung>`. Werte im `localStorage` liest man in den
Entwicklerwerkzeugen (F12) unter „Application“ → „Local Storage“ → Adresse der App.

**Ändern im `localStorage` (berichtigt mit PR 2, Otto 26.12.2026):** Die App schreibt beim Verlassen der Seite
(`pagehide`, also auch bei F5) ihren Stand zurück und überschreibt damit, was man von Hand eingetragen hat. Darum:

1. alle Tabs der App schließen;
2. einen Tab mit `<Adresse der App>/favicon.svg` öffnen (gleiche Adresse, also derselbe Speicher, aber ohne App) und dort
   in F12 → „Console“ oder „Application“ ändern;
3. diesen Tab schließen und die App neu öffnen.

Das gilt für R3, R4 und R12 und für die Schritte von PR 2 in §11.4.

**Teil A: eigener Stack ohne Konten** (wie üblich, Branch des PR ausgecheckt, Oberfläche mit `npm run dev`).

| # | Otto tut | erwartet |
|---|---|---|
| R1 | Sentinel-2 suchen; eine Szene als Quicklook „Add to layers“; eine Szene „Crop to AOI“ und „Add to layers“; einen Mosaik-Zeitschritt „Add to layers“; einen kleinen Job starten und sein Ergebnis in die Ebenen; einen WMS oder Vektor-Eintrag aus dem Data catalogue „Add“; eine Ebene umbenennen, eine ausblenden (Auge), bei einer die Deckkraft auf 50 %, bei einer ein anderes Band mit „Apply“ und „Save“, bei einer zweiten nur „Apply“ (Einstellungen offen lassen); die Processing-Vorschau einschalten | Ebenen wie gewohnt |
| R2 | F5 | nach dem Laden der Datensätze dieselben Ebenen in derselben Reihenfolge, Namen, Auge, 50 %, gespeichertes Band; die nur mit „Apply“ geänderte Ebene im gespeicherten Look; die Zuschnitt-Ebene weiter zugeschnitten; keine Vorschau-Ebene; keine Meldung |
| R2a | ohne Suche (Search-Panel nicht anfassen): die Zuschnitt-Ebene im Layer-Manager anklicken; „Band“ öffnen, ein anderes Band, „Apply“; Colormap ändern, „Apply“; dann „Process“ in den Aktionen der Ansicht unten | „Band“ bietet die Bänder der Szene, die Karte zeigt das neue Band und die Colormap; „Process“ ist frei und öffnet das Panel mit der Szene; die Liste der Suchergebnisse bleibt leer |
| R3 | App-Tabs schließen; im Tab `/favicon.svg` in `earthx.layers` beim Ergebnis `"expires"` auf gestern setzen (Datum im selben Format); App neu öffnen | die Ergebnis-Ebene mit ⚠ links neben dem Stift, Tooltip „Expired: start the job again“; Download und ＋ fehlen |
| R4 | App-Tabs schließen; im Tab `/favicon.svg` in der Konsole `localStorage.setItem('earthx.layers', '{oops')`; App neu öffnen; dann eine Ebene hinzufügen und F5 | nach dem ersten F5 keine Ebenen, Statuszeile „Some layers could not be restored.“; nach dem zweiten die neue Ebene, keine Meldung |
| R5 | in der Konsole der App (F12 → „Console“) füllen, mit halbierten Stücken bis 1 Zeichen, damit kein Byte frei bleibt: `let n = 0; for (let size = 1 << 22; size >= 1; size >>= 1) { try { for (;;) localStorage.setItem('fill' + n++, 'x'.repeat(size)); } catch {} }`; eine Ebene hinzufügen | Statuszeile „This browser does not keep your layers.“; die Ebene ist in der Liste, ab PR 2 mit ⚠ links neben dem Stift, Tooltip „Not kept after a reload – this browser's storage is full“ |
| R6 | in der Konsole `Object.keys(localStorage).filter((k) => k.startsWith('fill')).forEach((k) => localStorage.removeItem(k))`; die Deckkraft einer Ebene ändern; F5 | nach der Änderung kein ⚠ mehr; nach F5 alle Ebenen, auch die aus R5, keine Meldung |

**Teil B: Gesamtprobe mit Konten und Key** (wie M5-47 §4.3, Overlay `keys`, Silo, Anbieter `probe`; Zertifikat aus
`m6-35-ca` vertraut; App `https://earthx.localhost`, Basic Auth `probe` / `probe`; Mailpit `http://127.0.0.1:18026`;
Wegwerf-Adresse `konto@probe.invalid`). Key des ersten Nutzers von Silo: `AKIAPROBEGUELTIG0001` /
`probe-gueltig-secret-0000-0001` (Fangwerte der Probe, erkennbar unecht). Die Probe hat keine Quelle außer der Szene mit
Key; Jobs gibt es dort nicht, darum stehen R3–R6 in Teil A.

Start:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 615 -Name m6-39-probe-start
```

<!-- local-check:m6-39-probe-start -->
```powershell
# M6-39 PR 1, Teil B (Plan 10.4): Gesamtprobe wie m5-47-keys-start mit Overlay keys, Silo und der synthetischen Szene mit
# Key, gebaut aus dem ausgecheckten Branch. Kein echter Key, keine echte Quelle: im Konto erscheint auch CDSE, dort keinen
# Key eingeben.
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-*, das Image
# pgsty/silo per Digest und der Ordner probe-ca neben $out (hier nur gelesen). Ottos Stack bleibt unberuehrt. Ende mit
# m6-39-probe-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys
```
<!-- /local-check -->

| # | Otto tut | erwartet |
|---|---|---|
| R7 | registrieren (wie D2, M6-35 §10.2); Data catalogue, „Probe keyed dataset“ → „Add“, „Unlock“ mit dem Key oben; AOI als Rechteck über 0,9° bis 2,2° O und 0,9° bis 2,2° N, Zeitraum 01.06.2024 bis 02.06.2024, Suche; „View whole scene“, „Add to layers“; Ebene umbenennen in `probe layer` | Schachbrett auf der Karte, Ebene `probe layer` |
| R8 | F5 | `probe layer` wieder da, ohne ⚠, Schachbrett lädt |
| R9 | Panel „Account“, Mülleimer bei „Probe Space Agency“ → „Remove key“; F5 | `probe layer` bleibt, ⚠ mit „No key for Probe Space Agency – add one in the Data catalogue“, keine Kacheln |
| R10 | „Unlock“ mit demselben Key; dann Block `m6-39-key-renew` (unten); F5 | nach „Unlock“ ohne ⚠; nach dem Block und F5 bleibt die Ebene, ⚠ mit „Key for Probe Space Agency not accepted – update it in the Data catalogue“ |
| R11 | in der Konsole der App `localStorage.setItem('m639.copy', localStorage.getItem('earthx.layers.account'))`; Panel „Account“ → „Sign out“ | Layer-Manager leer; `earthx.layers.account` fehlt, `earthx.layers` fehlt oder ist leer; `m639.copy` steht da |
| R12 | App-Tabs schließen; im Tab `/favicon.svg` in der Konsole `localStorage.setItem('earthx.layers', localStorage.getItem('m639.copy')); localStorage.removeItem('m639.copy')`; App neu öffnen | `probe layer` als Ebene ohne Konto, ⚠ „No key for Probe Space Agency – add one in the Data catalogue“ |
| R13 | „Sign in“ mit `konto@probe.invalid` | zurück in der App: `probe layer` genau einmal; `earthx.layers` fehlt, `earthx.layers.account` enthält die Ebene |
| R14 | noch einmal F5 | `probe layer` genau einmal |

Schritt vor R10 (laufendes Projekt):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 615 -Name m6-39-key-renew
```

<!-- local-check:m6-39-key-renew -->
```powershell
# M6-39 PR 1, Schritt vor R10 (Plan 10.4): wie m5-47-keys-renew; step-renew gibt in Silo dem ersten Nutzer ein anderes
# Secret (der gespeicherte Key signiert danach falsch), age-keys stellt die Zeiten der Pruefung in der Datenbank der Probe
# um 7 h zurueck, damit das naechste Laden prueft. Kein Wert eines Keys wird ausgegeben.
# AUSNAHME (F7 = 1, Otto 18.12.2026, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung Otto 19.12.2026, M5-46
# G7): nur Schritte im laufenden Projekt earthx-stack-probe, mit den Images earthx-stack-probe-* und pgsty/silo per
# Digest. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action step -Step renew -Out $out
```
<!-- /local-check -->

Ende (auch nach einem Fehler beim Start):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 615 -Name m6-39-probe-end
```

<!-- local-check:m6-39-probe-end -->
```powershell
# M6-39 PR 1, Ende der Gesamtprobe (Plan 10.4): wie m5-47-keys-end; check-keys sucht die Fangwerte in den Logs und in der
# Datenbank der Probe und gibt nur Zahlen und Namen aus; danach down -v, Entfernen der Images earthx-stack-probe-* und
# des Images pgsty/silo per Digest, Kontrolle nichts uebrig. Die Zaehlung der Pruefungen von api weicht von M5-47 ab
# (andere Schritte); massgeblich sind hier nur die Fangwerte und "nichts uebrig".
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-* und das Image
# pgsty/silo per Digest. Zertifikat und Wurzel der Probe bleiben. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->

## 11. Stand PR 2 (26.12.2026, [#621](https://github.com/oscipal/earthX/pull/621))

### 11.1 Gebaut

- **⚠ für nicht gespeicherte Ebenen** (§9a, Nachtrag 26.12.2026): `layerStore.ts` merkt sich, was zuletzt im Speicher
  stand, und markiert jede Ebene, die ein volles (`full`) oder gesperrtes (`off`) `localStorage` nicht hält, sowie die
  untersten über 256 KiB (`full`). `LayerManager.tsx` setzt den Satz als zweite Zeile unter ein anderes ⚠. Die Marke
  verschwindet beim nächsten gelungenen Schreiben.
- **Kennung des Kontos** (§9a, Nachtrag 24.12.2026): Spalte `identity.account.browser_tag` (Migration 068, 32 zufällige
  Hex-Zeichen aus `gen_random_uuid()`, für bestehende Konten beim Einspielen gefüllt). `GET /account` liefert sie als
  `browser_tag`, der Export des Kontos auch. Die Seite schreibt sie als `owner` in `earthx.layers.account`.
- **Prüfungen beim Laden** (§5), bevor eine Ebene zurückkommt; bis dahin schreibt die Seite nichts:
  - Ergebnis eines Jobs, den die erste Jobliste nicht kennt: fällt weg (J8). Ohne Antwort der Jobliste bleibt es.
  - Ebene eines Datensatzes, den `/stac/collections` nicht mehr nennt: fällt weg (J7). Ohne Datensätze bleibt sie.
  - Gelisteter Eintrag (WMS, Vektor, Raster): `GET /stac/collections/<id>` je Eintrag; nur `404` und `410` nehmen ihn weg.
  - Quicklook mit einer Adresse, die nicht gespeichert wird (Signatur, fremder Token): ohne Adresse gespeichert, beim
    Laden aus den Items neu gebaut (`GET …/items/<id>` über `api`, höchstens 100 Szenen); kommt keine zurück, fällt die
    Ebene weg (J9).
  - Was wegfällt, meldet einmal „Some layers could not be restored.“.
- **AOI und letzte Suche** (§9a, Nachtrag 25.12.2026): Feld `search` im gespeicherten Wert, mit `aoi` (Punkt, Polygon,
  Multipolygon, höchstens 20 000 Positionen, gerundet auf 6 Stellen) und `last` (Datensätze, Zeitraum, Filter, „Within
  AOI“ je Datensatz, Bewertung). Die Treffer werden nie gespeichert. Beim Laden setzt die Seite die AOI und startet die
  Suche neu.

### 11.2 Auslegungen (gelten, bis Otto widerspricht)

1. **Ein Konto-Schlüssel ohne `owner`** (geschrieben von PR 1) gilt als der des angemeldeten Kontos und wird beim
   nächsten Schreiben gebunden. Sonst verlöre jedes Konto beim ersten Laden nach PR 2 seine Ebenen.
2. **Passt `owner` nicht**, löscht die Seite den Schlüssel sofort, nicht erst beim nächsten Schreiben, und sagt nichts.
3. **Die Suche läuft nur, wo die Seite noch nichts sucht:** Ein Permalink mit Suche, eine gewählte Datensatz-Auswahl
   oder schon vorhandene Treffer gehen vor (J6). Eine AOI des Permalinks bleibt; die gespeicherte kommt dann nicht.
4. **Datensätze der Suche, die nicht mehr in „Search and area“ stehen oder nicht mehr anzeigbar sind,** fallen aus der
   Suche weg; bleibt keiner, wird nur die AOI gesetzt.
5. **„Sign out“ nimmt auch AOI und Treffer von der Seite**, wie die Ebenen (§10.2 Nr. 1), sonst gingen sie danach in
   `earthx.layers`.
6. **Eine Suche, die nicht in 256 KiB passt** (sehr große AOI), wird ohne Meldung weggelassen; die Ebenen gehen vor.
7. **Eine kaputte Suche** fällt still weg und zählt nicht zu „Some layers could not be restored.“.

### 11.3 Läufe in der Sitzung

- Backend: `ruff check backend`; pytest `test_identity_schema.py`, `test_migrations.py`, `test_account_routes.py`,
  `test_account_log_canaries.py`, `test_account_sweep.py`, `test_api_account_lifespan.py`, `test_user_key_routes.py`.
- Frontend: Vitest `layerStore`, `keptLayers`, `account`, `accountStore`, `layerScenes`, `searchOnce`,
  `components/LayerManager*`, `components/AccountPanel*`, `store*`, `processingStore*`, `App*`; `npm run lint`,
  `npx tsc -b --pretty false`.
- Nachstellung im Browser (Vite-Dev-Server, nachgebaute Antworten): Suche, F5, AOI und Suche zurück, eine Suchanfrage;
  voller Speicher nach R5 mit ⚠ „…storage is full“, nach dem Leeren und einer Änderung ohne ⚠.

### 11.4 Browser-Schritte für Otto (PR 2)

Ändern im `localStorage` wie in §10.4 beschrieben: App-Tabs schließen, im Tab `/favicon.svg` ändern, App neu öffnen.
Rückmeldung je Schritt: `S<n>: ok` oder `S<n>: FEHLER <Kurzfassung>`.

**Teil A: eigener Stack ohne Konten** (Branch des PR ausgecheckt, Oberfläche mit `npm run dev`).

| # | Otto tut | erwartet |
|---|---|---|
| S1 | Sentinel-2 in „Search and area“; AOI als Rechteck; Zeitraum über einen Monat; in „Advanced search“ eine Wolkengrenze; „Search“; eine Szene „Add to layers“; F5 | nach dem Laden dieselbe AOI, Sentinel-2 gewählt, derselbe Zeitraum, dieselbe Wolkengrenze; die Suche läuft von selbst und zeigt dieselben Treffer; die Ebene ist da |
| S2 | in F12 → „Application“ `earthx.layers` ansehen | ein Feld `search` mit `aoi` und `last`; keine Szenen-IDs der Treffer außer denen der Ebene; keine Adresse mit `Signature`, `token` oder `X-Amz` |
| S3 | App-Tabs schließen; im Tab `/favicon.svg` in `earthx.layers` bei einer Ebene `"datasetId"` (in `restore`) auf `"gibt-es-nicht"` setzen; App neu öffnen | diese Ebene fehlt, die anderen sind da; Statuszeile „Some layers could not be restored.“ |
| S4 | einen kleinen Job starten, sein Ergebnis in die Ebenen; App-Tabs schließen; im Tab `/favicon.svg` in `earthx.layers` beim Ergebnis `"jobID"` (in `result`) ein Zeichen ändern; App neu öffnen | die Ergebnis-Ebene fehlt, Statuszeile „Some layers could not be restored.“ |
| S5 | R5 aus §10.4 (füllen, Ebene hinzufügen) | ⚠ links neben dem Stift der neuen Ebene, Tooltip „Not kept after a reload – this browser's storage is full“; Statuszeile wie bisher |
| S6 | R6 aus §10.4 | ⚠ weg; nach F5 alle Ebenen |
| S7 | in einer zweiten Ebene ein abgelaufenes Ergebnis wie R3 erzeugen; dann R5 und an dieser Ebene die Deckkraft ändern; Maus auf ⚠; danach R6 | Tooltip in zwei Zeilen: „Expired: start the job again“, darunter „Not kept after a reload – this browser's storage is full“ |

**Teil A, erster Lauf (Otto, 26.12.2026):** S1, S2, S5–S7 ok. Zwei Befunde:

1. **S3, S4:** Die Ebene fehlte richtig, die Meldung „Some layers could not be restored.“ aber nicht. Ursache: Die
   gespeicherte Suche aus S1 lief beim Laden neu und setzte ihre eigene Meldung („… scenes in … time steps.“) über die
   der Ebenen. Behoben: Die Meldung kommt nach der neu gestarteten Suche, genau einmal, für jede Ebene, die beim Lesen
   oder in den Prüfungen aus §5 wegfällt. Test mit gespeicherter Suche für fehlenden Datensatz, unbekannten Job und
   unlesbare Ebene.
2. **„Searching STAC catalog…“ mit „Stop“:** nicht neu mit #621. Der Text steht bei jeder Suche in der Statuszeile
   (UI-12); „Stop“ kommt bei jeder Suche, die die Wolken in der AOI Seite für Seite prüft (DS-03b, „Within AOI“ mit
   Filter), wie in S1. Geht nach Otto in die UI-Runde UI-14; in M6-39 unverändert.

**Teil B: Gesamtprobe mit Konten** (wie §10.4 Teil B: App `https://earthx.localhost`, Basic Auth `probe` / `probe`,
Mailpit `http://127.0.0.1:18026`). Zwei Wegwerf-Adressen: `konto@probe.invalid` und `zweites@probe.invalid`.

Start:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 621 -Name m6-39b-probe-start
```

<!-- local-check:m6-39b-probe-start -->
```powershell
# M6-39 PR 2, Teil B (Plan 11.4): Gesamtprobe wie m6-39-probe-start mit Overlay keys, gebaut aus dem ausgecheckten
# Branch, damit die Migration 068 und GET /account mit browser_tag laufen. Kein echter Key, keine echte Quelle.
# AUSNAHME von kein up (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-*, das Image
# pgsty/silo per Digest und der Ordner probe-ca neben $out (hier nur gelesen). Ottos Stack bleibt unberuehrt. Ende mit
# m6-39b-probe-end.
& .\scripts\stack-probe.ps1 -Action start -Out $out -Overlay keys
```
<!-- /local-check -->

| # | Otto tut | erwartet |
|---|---|---|
| S8 | mit `konto@probe.invalid` registrieren; „Probe keyed dataset“ → „Add“; AOI als Rechteck über 0,9° bis 2,2° O und 0,9° bis 2,2° N, Zeitraum 01.06.2024 bis 02.06.2024, „Search“; eine Szene „Add to layers“; F5 | Ebene, AOI und Suche wieder da; in `earthx.layers.account` steht `owner` mit 32 Zeichen aus 0–9 und a–f, nicht die E-Mail |
| S9 | in der Konsole der App `localStorage.setItem('m639.copy', localStorage.getItem('earthx.layers.account'))`; „Sign out“ | Layer-Manager leer, keine AOI, keine Treffer; `earthx.layers.account` fehlt |
| S10 | mit `zweites@probe.invalid` registrieren; App-Tabs schließen; im Tab `/favicon.svg` in der Konsole `localStorage.setItem('earthx.layers.account', localStorage.getItem('m639.copy')); localStorage.removeItem('m639.copy')`; App neu öffnen | keine Ebene, keine AOI, keine Suche, keine Meldung in der Statuszeile; `earthx.layers.account` fehlt danach oder hat ein anderes `owner` |

Ende (auch nach einem Fehler beim Start):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\local-check.ps1 -Pr 621 -Name m6-39b-probe-end
```

<!-- local-check:m6-39b-probe-end -->
```powershell
# M6-39 PR 2, Ende der Gesamtprobe (Plan 11.4): wie m6-39-probe-end; check-keys sucht die Fangwerte in den Logs und in
# der Datenbank der Probe und gibt nur Zahlen und Namen aus; danach down -v, Entfernen der Images earthx-stack-probe-*
# und des Images pgsty/silo per Digest, Kontrolle nichts uebrig.
# AUSNAHME von kein down (F7 = 1, Otto 18.12.2026, dauerhaft, docs/lokale-pruefung.md Gesamtprobe, mit der Erweiterung
# Otto 19.12.2026, M5-46 G7): nur das Projekt earthx-stack-probe, seine Images earthx-stack-probe-* und das Image
# pgsty/silo per Digest. Zertifikat und Wurzel der Probe bleiben. Ottos Stack bleibt unberuehrt.
& .\scripts\stack-probe.ps1 -Action end -Out $out
```
<!-- /local-check -->
